"""Multi-turn investigation tests with controlled offline observations."""

import json
from pathlib import Path
from typing import Any

import pytest

from core.llm.types import AgentLLMResponse, ToolCall
from integrations.metrics_endpoint import MetricsEndpoint
from surfaces.cli.investigation import scope, service
from tests.cli.test_investigate import ScriptedModel


@pytest.mark.parametrize("reversal", [False, True])
def test_follow_up_keeps_counterevidence_and_restricts_advice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reversal: bool
) -> None:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)

    def fetch(self: MetricsEndpoint, *_args: object) -> bytes:
        if "opentelemetry" in self.base_url:
            return b"otelcol_exporter_queue_size 15\n"
        if "aerospike" in self.base_url:
            return b"aerospike_node_up 1\n"
        return b"yb_master_up 1\n"

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    sources = {
        name: {"base_url": f"https://{name}.invalid"}
        for name in ("opentelemetry", "aerospike", "yugabytedb")
    }

    def call(source: str) -> AgentLLMResponse:
        return AgentLLMResponse("", tool_calls=[ToolCall(source, source + "_metrics", {})])

    def report(**fields: Any) -> AgentLLMResponse:
        return AgentLLMResponse(json.dumps({"summary": "Queue observed [E1]", **fields}))

    turns = iter(
        [
            call("opentelemetry"),
            report(
                hypotheses=[
                    {
                        "claim": "Node down",
                        "prediction": "Node up is zero",
                        "basis": ["E1"],
                        "test_tool": "aerospike_metrics",
                    },
                    {
                        "claim": "Master online",
                        "prediction": "Master up is one",
                        "basis": ["E1"],
                        "test_tool": "yugabytedb_metrics",
                    },
                ]
            ),
            call("aerospike"),
            report(checks=[{"id": "H1", "support": [], "against": ["E2"]}]),
            call("yugabytedb"),
            report(
                checks=([{"id": "H1", "support": ["E2"], "against": []}] if reversal else [])
                + [{"id": "H2", "support": ["E3"], "against": []}],
                remediation="Change unrelated node [E2]",
            ),
        ]
    )

    class Model(ScriptedModel):
        def invoke(
            self,
            messages: list[dict[str, Any]],
            *,
            system: str | None = None,
            tools: list[dict[str, Any]] | None = None,
        ) -> AgentLLMResponse:
            assert system and tools
            self.turns += 1
            if self.turns == 5:
                assert "Unchecked candidates: H2" in str(messages)
            return next(turns)

    monkeypatch.setattr(service, "default_llm_factory", Model)
    result = service.investigate("Check queue", 15, sources, options=scope.Options(max_reads=3))
    assert result["status"] == "reported", result
    assert result["metrics"]["follow_up_candidates"] == ["H2"]
    assert result["metrics"]["evidence_strength"] == (
        "insufficient" if reversal else "multiple_sources"
    )
    assert result["hypotheses"][0]["against"] == ["E2"]
    assert result["assessment"]["remediation"] == "Insufficient cited evidence."
