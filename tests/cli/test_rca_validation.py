"""Offline incident evidence checks for root cause review."""

import json
from pathlib import Path
from typing import Any

import pytest

from core.agent.goals import GoalObservation
from core.llm.types import AgentLLMResponse, ToolCall
from integrations.metrics_endpoint import MetricsEndpoint
from surfaces.cli.investigation import scope, service
from surfaces.cli.investigation.evidence import EvidenceLedger
from surfaces.cli.investigation.hypotheses import Review, probable_cause
from tests.cli.test_investigate import ScriptedModel


@pytest.mark.parametrize(
    ("basis_time", "check_time"),
    [
        ("outside_window", "event"),
        ("event", "outside_window"),
        ("event", "baseline"),
        ("repeat", "event"),
    ],
)
def test_stale_evidence_cannot_confirm_or_dismiss_a_cause(basis_time: str, check_time: str) -> None:
    ledger = EvidenceLedger()
    ledger.records.append({"id": "E1", "tool": "logs", "status": "observed", "timing": basis_time})
    review = Review(ledger, {"logs", "metrics"})
    proposal = {
        "claim": "Queue saturation",
        "basis": ["E1"],
        "prediction": "Queue at capacity",
        "test_tool": "metrics",
    }
    draft = GoalObservation(json.dumps({"hypotheses": [proposal]}), 1, 1, 8)
    assert not review.verify(draft)
    review.nudge(draft)
    ledger.records.append(
        {"id": "E2", "tool": "metrics", "status": "observed", "timing": check_time}
    )
    for side in ("support", "against"):
        check = {"id": "H1", "support": [], "against": [], side: ["E2"]}
        rows = review.results(json.dumps({"checks": [check]}))
        assert rows[0]["status"] == "unverified"
        assert probable_cause(rows) is None


@pytest.mark.parametrize(
    ("stop", "down", "decision", "winner"),
    [
        pytest.param(True, False, "probable", "Writes blocked [E1] [E2]", id="write-block"),
        pytest.param(False, True, "probable", "Node down [E1] [E3]", id="node-loss"),
        pytest.param(True, True, "multiple_supported", None, id="two-signals"),
        pytest.param(False, False, "no_support", None, id="both-refuted"),
        pytest.param(True, None, "unresolved_alternatives", None, id="missing-node-data"),
        pytest.param(None, True, "unresolved_alternatives", None, id="missing-write-data"),
    ],
)
def test_export_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stop: bool | None,
    down: bool | None,
    decision: str,
    winner: str | None,
) -> None:
    """Replay a collector failing to deliver to an Aerospike-backed sink."""
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)

    def fetch(self: MetricsEndpoint, path: str, params: dict[str, str] | None = None) -> bytes:
        if "opentelemetry" in self.base_url:
            return b"otelcol_exporter_send_failed_spans 120\n"
        metrics = ["aerospike_cluster_size 3"]
        if stop is not None:
            metrics.append(f"aerospike_namespace_stop_writes {int(stop)}")
        if down is not None:
            metrics.append(f"aerospike_node_up {int(not down)}")
        return ("\n".join(metrics) + "\n").encode()

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    proposals = [
        {
            "claim": claim,
            "prediction": prediction,
            "basis": ["E1"],
            "test_tool": "aerospike_metrics",
        }
        for claim, prediction in [
            ("Writes blocked", "Stop writes active"),
            ("Node down", "Node up gauge is zero"),
        ]
    ]
    checks = [
        {"id": hid, "support": [eid] if signal else [], "against": [eid] if signal is False else []}
        for hid, eid, signal in [("H1", "E2", stop), ("H2", "E3", down)]
    ]
    summary = "Export failures recorded [E1]"
    turns = iter(
        [
            AgentLLMResponse(
                "",
                tool_calls=[ToolCall("delivery", "opentelemetry_metrics", {"focus": "delivery"})],
            ),
            AgentLLMResponse(json.dumps({"summary": summary, "hypotheses": proposals})),
            AgentLLMResponse(
                "",
                tool_calls=[
                    ToolCall("writes", "aerospike_metrics", {"focus": "writes"}),
                    ToolCall("node", "aerospike_metrics", {"metric": "aerospike_node_up"}),
                ],
            ),
            AgentLLMResponse(
                json.dumps(
                    {"summary": summary, "checks": checks, "remediation": "Review sink health [E1]"}
                )
            ),
        ]
    )

    class Replay(ScriptedModel):
        def invoke(
            self,
            messages: list[dict[str, Any]],
            *,
            system: str | None = None,
            tools: list[dict[str, Any]] | None = None,
        ) -> AgentLLMResponse:
            assert messages and system and tools
            return next(turns)

    monkeypatch.setattr(service, "default_llm_factory", Replay)
    catalog = {
        name: {"base_url": f"https://{name}.invalid"} for name in ("opentelemetry", "aerospike")
    }
    report = service.investigate(
        "Investigate telemetry delivery to the Aerospike sink",
        15,
        catalog,
        options=scope.Options(max_reads=3),
    )
    assert report["status"] == "reported", report
    assert report["metrics"]["rca_decision"] == decision
    missing = "Insufficient cited evidence."
    assert report["assessment"]["probable_cause"] == (winner or missing)
    assert report["assessment"]["remediation"] == ("Review sink health [E1]" if winner else missing)


def test_conflicting_rival_prevents_promotion() -> None:
    ledger = EvidenceLedger()
    ledger.records.append({"id": "E1", "tool": "logs", "status": "observed"})
    review = Review(ledger, {"logs", "metrics"})
    draft = GoalObservation(
        json.dumps(
            {
                "hypotheses": [
                    {
                        "claim": claim,
                        "basis": ["E1"],
                        "prediction": prediction,
                        "test_tool": "metrics",
                    }
                    for claim, prediction in [
                        ("Queue saturation", "Queue full"),
                        ("CPU overload", "CPU saturated across replicas"),
                    ]
                ]
            }
        ),
        1,
        1,
        8,
    )
    assert not review.verify(draft)
    review.nudge(draft)
    ledger.records.extend(
        {"id": eid, "tool": "metrics", "status": "observed"} for eid in ("E2", "E3", "E4")
    )
    rows = review.results(
        json.dumps(
            {
                "checks": [
                    {"id": "H1", "support": ["E2"], "against": []},
                    {"id": "H2", "support": ["E3"], "against": ["E4"]},
                ]
            }
        )
    )
    assert [row["status"] for row in rows] == ["supported", "conflicting"]
    assert probable_cause(rows) is None


@pytest.mark.parametrize(
    ("tool", "status", "gap"),
    [
        ("metrics", "partial", "partial_evidence"),
        ("logs", "observed", "fresh_test_required"),
    ],
)
@pytest.mark.parametrize("side", ["support", "against"])
def test_one_valid_read_cannot_legitimize_mixed_citations(
    tool: str, status: str, gap: str, side: str
) -> None:
    ledger = EvidenceLedger()
    ledger.records.append({"id": "E1", "tool": "logs", "status": "observed"})
    review = Review(ledger, {"logs", "metrics"})
    proposal = {
        "claim": "Queue saturated",
        "prediction": "Queue full",
        "test_tool": "metrics",
        "basis": ["E1"],
    }
    draft = GoalObservation(json.dumps({"hypotheses": [proposal]}), 1, 1, 8)
    assert not review.verify(draft)
    review.nudge(draft)
    ledger.records.extend(
        [
            {"id": "E2", "tool": "metrics", "status": "observed"},
            {"id": "E3", "tool": tool, "status": status},
        ]
    )
    check = {"id": "H1", "support": [], "against": [], side: ["E2", "E3"]}
    rows = review.results(json.dumps({"checks": [check]}))
    assert rows[0]["gap"] == gap and rows[0]["status"] == "unverified"
    assert probable_cause(rows) is None


@pytest.mark.parametrize("flags", [{"ok": False}, {"cancelled": True}, {}])
def test_unsuccessful_read_with_residual_data_is_excluded(flags: dict[str, bool]) -> None:
    from core.tool.execution import ToolExecutionRequest, ToolExecutionResult
    from tools.registry import get_registered_tool

    name = "kubernetes_list_pods"
    tool = get_registered_tool(name)
    assert tool is not None
    ledger = EvidenceLedger()
    request = ToolExecutionRequest(ToolCall("1", name, {}), tool, {}, "kubernetes", {})
    result = ToolExecutionResult(content="", details={"pods": [{"name": "demo-pod"}], **flags})
    patch = ledger.after(request, result)
    assert ledger.records[0]["status"] == ("unavailable" if flags else "observed")
    assert ("demo-pod" in str(patch.content)) == (not flags)
