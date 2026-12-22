"""Exercise investigation limits using offline connector responses."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from core import execute_tool_calls
from core.llm.types import ToolCall
from core.tool import ToolExecutionHooks
from integrations.metrics_endpoint import MetricsEndpoint
from surfaces.cli.investigation import evidence, limits, scope, service
from surfaces.cli.investigation.monitoring import RunMetrics
from surfaces.cli.investigation.tools import diagnostic_tools
from tests.cli.test_investigate import ScriptedModel


def test_slow_source_isolated_and_recovered_on_new_run(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [0.0]
    monkeypatch.setattr(evidence, "monotonic", lambda: clock[0])
    calls: list[str] = []

    def fetch(self: MetricsEndpoint, *_args: object) -> bytes:
        calls.append(self.base_url)
        if "aerospike" in self.base_url:
            clock[0] += 2
            return b'aerospike_node_up{cluster="late-private"} 1\n'
        return b"otelcol_exporter_queue_size 1\n"

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    sources = {
        name: {"base_url": f"https://{name}.invalid"} for name in ("aerospike", "opentelemetry")
    }
    tools = diagnostic_tools(sources, datetime.now(UTC), 30)
    for _ in range(2):
        control = limits.RunLimits(0.0, run_seconds=None, read_seconds=1, failures=2)
        ledger = evidence.EvidenceLedger(limits=control)
        results = execute_tool_calls(
            [
                ToolCall(str(i), name + "_metrics", {})
                for i, name in enumerate(["aerospike"] * 3 + ["opentelemetry"])
            ],
            list(tools),
            sources,
            hooks=ToolExecutionHooks(before_tool_call=ledger.before, after_tool_call=ledger.after),
        )
        assert "late-private" not in str(results)
        assert [row["status"] for row in ledger.records] == [
            "unavailable",
            "unavailable",
            "observed",
        ]
        assert control.summary()["circuit_skips"] == {"aerospike": 1}
        assert RunMetrics().summary(ledger.records)["by_source"]["aerospike"] == {
            "reads": 2,
            "unavailable": 2,
            "timed_out": 2,
            "total_ms": 4000,
            "max_ms": 2000,
        }
    assert len(calls) == 6


def test_deadline_cancels_batch_and_next_model_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    (tmp_path / "investigation.toml").write_text("max_run_seconds=1")
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)
    model = ScriptedModel()
    monkeypatch.setattr(service, "default_llm_factory", lambda: model)
    calls = []

    def fetch(self: MetricsEndpoint, *_args: object) -> bytes:
        calls.append(self.base_url)
        monkeypatch.setattr(limits, "monotonic", lambda: float("inf"))
        return b"aerospike_node_up 1\n"

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    sources = {
        name: {"base_url": f"https://{name}.invalid"}
        for name in ("aerospike", "opentelemetry", "yugabytedb")
    }
    report = service.investigate("Inspect queues", 15, sources)
    assert report["status"] == "inconclusive" and not report["assessment"]
    assert report["metrics"]["deadline_exceeded"] and model.turns == 1
    assert len(calls) == 1 and report["evidence"][0]["timed_out"]
