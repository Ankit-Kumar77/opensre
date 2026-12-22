"""Exercise the real investigation loop with scripted tool decisions."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from click.testing import CliRunner

from core.llm.types import AgentLLMResponse, ToolCall
from integrations.metrics_endpoint import MetricsEndpoint
from surfaces.cli.commands.investigate import investigate_command
from surfaces.cli.investigation import service
from surfaces.cli.investigation.tools import diagnostic_tools
from tools.registry import get_registered_tool


class ScriptedModel:
    model_id = "scripted"
    turns = 0

    def tool_schemas(self, tools: list[Any]) -> list[dict[str, Any]]:
        return [
            {"name": t.name, "description": t.description, "parameters": t.public_input_schema}
            for t in tools
        ]

    @staticmethod
    def build_assistant_message(content: str, tool_calls: list[object]) -> dict[str, Any]:
        return {"role": "assistant", "content": content, "tool_calls": tool_calls}

    @staticmethod
    def build_tool_result_message(_calls: list[object], results: list[object]) -> dict[str, Any]:
        return {"role": "tool", "content": str(results)}

    def invoke(
        self,
        messages: list[dict[str, Any]],
        *,
        system: str | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> AgentLLMResponse:
        assert system and tools
        self.turns += 1
        if self.turns == 1:
            return AgentLLMResponse(
                "",
                tool_calls=[
                    ToolCall("1", "aerospike_metrics", {}),
                    ToolCall("2", "opentelemetry_metrics", {}),
                    ToolCall("3", "yugabytedb_metrics", {"metric": "absent"}),
                    ToolCall("4", "shell_run", {}),
                ],
            )
        assert "E1" in str(messages) and "sensitive" not in str(messages)
        return AgentLLMResponse(
            json.dumps(
                {
                    "summary": "Exporter up [E1]",
                    "probable_cause": "Failure [E2]",
                    "timeline": "Impossible [E99]",
                    "impact": "No impact [E3]",
                    "remediation": "Restart now",
                }
            )
        )


def test_read_loop_and_citations(monkeypatch: pytest.MonkeyPatch) -> None:
    def fetch(self: MetricsEndpoint, path: str, params: dict[str, str] | None = None) -> bytes:
        _ = path, params
        if "opentelemetry" in self.base_url:
            raise ValueError("sensitive")
        return b'aerospike_node_up{token="sensitive"} 1\n'

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    monkeypatch.setattr(service, "default_llm_factory", ScriptedModel)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)
    resolved = {
        s: {"base_url": f"https://{s}.invalid", "bearer_token": "sensitive"}
        for s in ("aerospike", "opentelemetry", "yugabytedb")
    }
    report = service.investigate("Investigate latency", 30, resolved)
    assert [r["status"] for r in report["evidence"]] == ["observed", "unavailable", "empty"]
    assert report["status"] == "reported"
    assert report["assessment"]["summary"] == "Exporter up [E1]"
    metrics = report["metrics"]
    assert metrics["model_requests"] == metrics["model_responses"] >= 2
    assert metrics["unavailable_reads"] == 1 and metrics["usage"]["input_tokens"] is None
    assert set(metrics["rejected_fields"]) == {
        "timeline",
        "impact",
        "probable_cause",
        "remediation",
    }
    assert all(row["duration_ms"] >= 0 for row in report["evidence"])
    assert report["evidence"][0]["timing"] == "no_event_time"
    assert not report["timeline"]["events"]
    assert "sensitive" not in str(report)
    for key in ("probable_cause", "timeline", "impact", "remediation"):
        assert report["assessment"][key] == "Insufficient cited evidence."


def test_local_policy_restricts_legacy_tools_without_mutating_registry() -> None:
    resolved = {
        "kubernetes": {"kubeconfig_path": "test"},
        "alertmanager": {"base_url": "https://alerts.invalid"},
        "opensearch": {"url": "https://logs.invalid"},
        "github": {"owner": "example", "repo": "test"},
    }
    tools = {t.name: t for t in diagnostic_tools(resolved, datetime.now(UTC), 17)}
    assert {
        "kubernetes_get_events",
        "alertmanager_alerts",
        "query_elasticsearch_logs",
        "get_git_deploy_timeline",
    } <= tools.keys()
    assert (
        not {"kubernetes_get_resource", "github_cli", "shell_run", "kubernetes_list_configmaps"}
        & tools.keys()
    )
    for tool in tools.values():
        assert not tool.parallel_safe
        assert tool.validate_public_input(
            {"url": "https://untrusted.invalid", "query": "*", "bearer_token": "sensitive"}
        )
    search = tools["query_elasticsearch_logs"]
    assert search.extract_params(resolved)["time_range_minutes"] == 17
    assert not search.validate_public_input({"query": "*"})
    original = get_registered_tool(search.name)
    assert original and original is not search and original.parallel_safe


def test_missing_sources_never_consult_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        service, "default_llm_factory", lambda: pytest.fail("unexpected model call")
    )
    assert service.investigate("why", 30, {})["status"] == "inconclusive"
    assert not service._assessment('{"summary":"Unsupported [E1]"}', [])
    assert not service._assessment("bad", [{"id": "E1", "status": "partial"}])
    runner = CliRunner()
    for args in [[" "], ["why", "--minutes", "1441"]]:
        assert runner.invoke(investigate_command, args).exit_code == 2


def test_guardrail_failure_cannot_fall_through_to_raw_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from core.tool.execution import ToolExecutionHooks, execute_tool_calls
    from surfaces.cli.investigation import evidence

    def reject(_text: str) -> str:
        raise ValueError("sensitive")

    assert "sensitive" not in evidence.clean("Authorization: Bearer sensitive")
    monkeypatch.setattr(evidence, "clean", reject)
    monkeypatch.setattr(
        MetricsEndpoint, "fetch", lambda *_args: b'aerospike_node_up{cluster="sensitive"} 1\n'
    )
    sources = {"aerospike": {"base_url": "https://metrics.invalid"}}
    ledger = evidence.EvidenceLedger()
    tools = diagnostic_tools(sources, datetime.now(UTC), 30)
    results = execute_tool_calls(
        [ToolCall(str(i), "aerospike_metrics", {}) for i in range(17)],
        list(tools),
        sources,
        hooks=ToolExecutionHooks(before_tool_call=ledger.before, after_tool_call=ledger.after),
    )
    assert len(ledger.records) == 16
    assert all(r.is_error and "sensitive" not in str(r) for r in results)
    assert "budget" in str(results[-1].content)


def test_reject_ambiguous_reports_and_redact_before_citation_validation() -> None:
    from surfaces.cli.investigation.evidence import _payload

    records = [{"status": "observed", "id": "E1"}]
    for text in (
        '{"summary":"one [E1]","summary":"other [E1]"}',
        '{"summary":"one [E1] [E2,E3]"}',
        '{"summary":"token=hidden[E1]"}',
    ):
        assert not service._assessment(text, records)
    payload, _ = _payload(
        {
            "logs": [
                {
                    "Bearer private-key": "value",
                    "message": '{"client_secret": "private value"} https://name:pass@internal.invalid/path',
                }
            ]
        }
    )
    assert json.loads(payload)["logs"] and "private" not in payload and "name:pass" not in payload
