"""Exercise investigation limits using offline connector responses."""

from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier, get_ident
from typing import Any

import pytest

from core import execute_tool_calls
from core.llm.types import AgentLLMResponse, ToolCall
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
        ledger = evidence.EvidenceLedger(max_reads=3, limits=control)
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


@pytest.mark.parametrize(("budget", "confirm"), [(2, False), (1, False), (2, True)])
def test_opt_in_pair_respects_context_and_controller_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, budget: int, confirm: bool
) -> None:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    (tmp_path / "investigation.toml").write_text("parallel_metrics=true")
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)

    class Pair(ScriptedModel):
        def invoke(
            self,
            messages: list[dict[str, Any]],
            *,
            system: str | None = None,
            tools: list[dict[str, Any]] | None = None,
        ) -> AgentLLMResponse:
            assert messages and system and tools
            self.turns += 1
            if self.turns == 1:
                return AgentLLMResponse(
                    "",
                    tool_calls=[
                        ToolCall("a", "aerospike_metrics", {}),
                        ToolCall("b", "opentelemetry_metrics", {}),
                    ],
                )
            return AgentLLMResponse('{"summary":"Sample collected [E1]","hypotheses":[]}')

    monkeypatch.setattr(service, "default_llm_factory", Pair)
    context = ContextVar("run", default=False)
    token = context.set(True)
    main_thread = get_ident()
    barrier = Barrier(2, timeout=5)
    workers = []
    parallel = budget == 2 and not confirm

    def fetch(self: MetricsEndpoint, *_args: object) -> bytes:
        workers.append((get_ident(), context.get()))
        if parallel:
            barrier.wait()
        if "aerospike" in self.base_url:
            return b"aerospike_node_up 1\n"
        return b"otelcol_exporter_queue_size 2\n"

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    sources = {
        name: {"base_url": f"https://{name}.invalid"} for name in ("aerospike", "opentelemetry")
    }
    try:
        report = service.investigate(
            "Inspect queues",
            15,
            sources,
            options=scope.Options(max_reads=budget, confirm_reads=confirm),
            confirm=lambda *_args: get_ident() == main_thread,
        )
    finally:
        context.reset(token)
    assert report["status"] == "reported", report
    assert report["reads_used"] == len(workers) == budget
    assert [row["id"] for row in report["evidence"]] == [f"E{i + 1}" for i in range(budget)]
    assert all(row["status"] == "observed" for row in report["evidence"])
    assert all(active for _, active in workers)
    if parallel:
        assert len(set(workers)) == 2
    else:
        assert workers == [(main_thread, True)] * budget


def test_denied_replay_preserves_last_slot_for_another_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)
    sources = {
        name: {"base_url": f"https://{name}.invalid"} for name in ("aerospike", "opentelemetry")
    }
    decisions: list[str] = []
    calls: list[str] = []

    def fetch(self: MetricsEndpoint, *_args: object) -> bytes:
        calls.append(self.base_url)
        return b"otelcol_exporter_queue_size 1\n"

    def confirm(source: str, _tool: str, _args: str) -> bool:
        decisions.append(source)
        return source == "opentelemetry"

    class Model(ScriptedModel):
        def invoke(
            self,
            messages: list[dict[str, Any]],
            *,
            system: str | None = None,
            tools: list[dict[str, Any]] | None = None,
        ) -> AgentLLMResponse:
            assert messages and system and tools
            self.turns += 1
            if self.turns == 1:
                return AgentLLMResponse(
                    "",
                    tool_calls=[
                        ToolCall("1", "aerospike_metrics", {}),
                        ToolCall("2", "aerospike_metrics", {}),
                        ToolCall("3", "opentelemetry_metrics", {}),
                    ],
                )
            return AgentLLMResponse('{"summary":"Queue observed [E1]","hypotheses":[]}')

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    monkeypatch.setattr(service, "default_llm_factory", Model)
    for _ in range(2):
        report = service.investigate(
            "Inspect queues",
            15,
            sources,
            options=scope.Options(max_reads=2, confirm_reads=True),
            confirm=confirm,
        )
        assert report["metrics"]["denial_replays_blocked"] == 1
        assert report["reads_used"] == 2 and report["sources_used"] == ["opentelemetry"]
        assert report["status"] == "reported" and len(report["denied_reads"]) == 1
    assert calls == ["https://opentelemetry.invalid"] * 2
    assert decisions == ["aerospike", "opentelemetry"] * 2
