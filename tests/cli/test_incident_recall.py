"""Exercise explicit memory through the real investigation loop with offline transports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from core.llm.types import AgentLLMResponse, ToolCall
from integrations.metrics_endpoint import MetricsEndpoint
from surfaces.cli.commands import investigate as command
from surfaces.cli.investigation import incident_memory, scope, service
from surfaces.cli.investigation.scope import Options, ScopeError
from surfaces.cli.investigation.storage.database import IncidentError
from surfaces.cli.investigation.storage.entries import Store
from tests.cli.test_investigate import ScriptedModel

CATALOG = {
    s: {"base_url": f"https://{s}.invalid", "bearer_token": "private-auth"}
    for s in ("aerospike", "opentelemetry")
}


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Store:
    monkeypatch.setattr(incident_memory, "session_home", lambda: tmp_path)
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)
    monkeypatch.setattr(
        service, "default_llm_factory", lambda: pytest.fail("unexpected model call")
    )
    monkeypatch.setattr(
        MetricsEndpoint,
        "fetch",
        lambda *_: b'aerospike_node_up{cluster="raw-cluster",token="private-raw"} 1\n',
    )
    return Store(tmp_path)


class Reader(ScriptedModel):
    def __init__(self, *, read: bool, recall: bool) -> None:
        self.read = read
        self.recall = recall

    def invoke(
        self,
        messages: list[dict[str, Any]],
        *,
        system: str | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> AgentLLMResponse:
        self.turns += 1
        assert system and tools
        if self.turns == 1:
            text = str(messages)
            assert ("prior saturation" in text) == self.recall
            assert (
                "[E44]" not in text and "private-auth" not in text and "private-secret" not in text
            )
            if self.recall and self.read:
                assert "private-question" in text
            if self.recall:
                assert "[previous E44]" in text and "Raised limit" in text
            if self.read:
                return AgentLLMResponse("", tool_calls=[ToolCall("1", "aerospike_metrics", {})])
        return AgentLLMResponse(
            json.dumps(
                {"summary": "Node up [E1]", "hypotheses": [], "probable_cause": "stale [E1]"}
            )
        )


def test_explicit_recall_does_not_replace_evidence_or_relax_scope(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    from infrastructure.harness_providers import integration_resolution

    monkeypatch.setattr(integration_resolution, "resolve_integrations", lambda: CATALOG)
    monkeypatch.setattr(command, "is_json_output", lambda: True)
    entry = store.add(
        kind="incident",
        title="Archive",
        body="prior saturation [E44]\napi_key=private-secret",
        sources=("opentelemetry",),
        tools=("opentelemetry_metrics",),
    )
    store.confirm(entry.id, "Historical bottleneck", "Raised limit")
    monkeypatch.setattr(service, "default_llm_factory", lambda: Reader(read=False, recall=True))
    missing = service.investigate(
        "Why", 30, CATALOG, options=Options(recall=(entry.id,), remember="No evidence")
    )
    assert (
        missing["status"] == "inconclusive" and not missing["evidence"] and len(store.search()) == 1
    )
    monkeypatch.setattr(service, "default_llm_factory", lambda: Reader(read=True, recall=True))
    result = CliRunner().invoke(
        command.investigate_command,
        ["--max-reads", "2", "--remember", "Node check", "--recall", entry.id, "private-question"],
    )
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["reads_used"] == 2 and len(report["evidence"]) == 1
    assert report["memory"]["recalled"] == [entry.id]
    from surfaces.cli.investigation.report import markdown

    info = report["memory"]["context"][0]
    assert info["id"] == entry.id and info["confirmed"] and "body" not in info
    handoff = markdown(report)
    assert (
        entry.id in handoff and "prior saturation" not in handoff and "Raised limit" not in handoff
    )
    saved = store.get(report["memory"]["id"])
    assert saved.origin == "investigation" and not saved.cause and not saved.remediation
    assert (
        "Node up [E1]" in saved.body
        and "raw-cluster" not in saved.body
        and "private-" not in saved.body
    )
    assert set(saved.sources) == set(CATALOG)
    assert set(saved.tools) == {"opentelemetry_metrics", "aerospike_metrics"}
    assert "prior saturation" not in result.output and "Raised limit" not in result.output
    with pytest.raises(IncidentError):
        Store(store.home, frozenset({"aerospike"})).get(saved.id)


def test_no_implicit_storage_or_model_recall(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "default_llm_factory", lambda: Reader(read=True, recall=False))
    report = service.investigate("check", 30, CATALOG)
    assert report["status"] == "reported" and "memory" not in report
    assert not (store.home / "incident-memory").exists()
    store.add(kind="known-issue", title="Alert", body="prior saturation", sources=("aerospike",))
    report = service.investigate("check", 30, CATALOG)
    assert report["status"] == "reported" and len(store.search()) == 1


def test_recall_policy_and_denials_prevent_provider_access(store: Store) -> None:
    e = store.add(
        kind="incident",
        title="One",
        body="Restricted",
        sources=("aerospike",),
        tools=("aerospike_metrics",),
    )
    recall = (e.id,)
    for option in (
        Options(recall=recall, max_reads=1),
        Options(recall=recall, preview=True),
        Options(recall=recall, exclude=("aerospike",)),
        Options(recall=recall, tools=("opentelemetry_metrics",)),
        Options(recall=(e.id, e.id)),
        Options(recall=("invalid",)),
        Options(remember="  "),
    ):
        with pytest.raises(ScopeError):
            service.investigate("check", 30, CATALOG, options=option)
    prompts = []

    def deny(source: str, tool: str, args: str) -> bool:
        prompts.append((source, tool, json.loads(args)))
        return False

    with pytest.raises(ScopeError, match="denied"):
        service.investigate(
            "check", 30, CATALOG, options=Options(recall=recall, confirm_reads=True), confirm=deny
        )
    assert prompts == [("incident-memory", "send_to_model", {"id": e.id})]
    (store.home / "investigation.toml").write_text("memory_recall=false")
    with pytest.raises(ScopeError, match="disabled"):
        service.investigate("check", 30, CATALOG, options=Options(recall=recall))


def test_save_failure_keeps_cited_report(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "default_llm_factory", lambda: Reader(read=True, recall=False))
    (store.home / "incident-memory").write_text("occupied")
    report = service.investigate("check", 30, CATALOG, options=Options(remember="Check"))
    assert report["assessment"]["summary"] == "Node up [E1]"
    assert report["memory"]["save"] == "failed"


@pytest.mark.parametrize("verdict", ["incorrect", "unsupported"])
def test_rejected_findings_cannot_reenter_model_context(store: Store, verdict: str) -> None:
    entry = store.add(
        kind="incident",
        origin="investigation",
        title="Wrong",
        body="Stale assumption",
        sources=("aerospike",),
    )
    store.review(entry.id, verdict)
    with pytest.raises(ScopeError, match="Recall blocked"):
        service.investigate("check", 30, CATALOG, options=Options(recall=(entry.id,)))


def test_review_and_age_limits_apply_only_to_recall(store: Store) -> None:
    from surfaces.cli.investigation.storage.database import database

    (store.home / "investigation.toml").write_text(
        "memory_require_review=true\nmemory_max_age_days=30"
    )
    entry = store.add(
        kind="incident", title="Queue", body="Note", sources=("aerospike",), origin="investigation"
    )
    opts = Options(recall=(entry.id,), confirm_reads=True)
    store.confirm(entry.id, "Confirmed separately", None)
    with pytest.raises(ScopeError, match="accurate review"):
        service.investigate(
            "check",
            30,
            CATALOG,
            options=opts,
            confirm=lambda *_: pytest.fail("unexpected approval"),
        )
    store.review(entry.id, "accurate")
    with pytest.raises(ScopeError, match="denied"):
        service.investigate("check", 30, CATALOG, options=opts, confirm=lambda *_: False)
    with database(store.home, write=True) as conn:
        conn.execute(
            "UPDATE entries SET created_utc=? WHERE id=?", ("2000-01-01T00:00:00+00:00", entry.id)
        )
    with pytest.raises(ScopeError, match="recall age"):
        service.investigate("check", 30, CATALOG, options=opts, confirm=lambda *_: True)
    assert store.get(entry.id).verdict == "accurate"
    preview = service.investigate("", 30, CATALOG, options=Options(preview=True))
    assert preview["memory_require_review"] and preview["memory_max_age_days"] == 30


def test_recall_snapshot_invalidated_during_approval(store: Store) -> None:
    entry = store.add(
        kind="runbook", title="Queue", body="No longer available", sources=("aerospike",)
    )

    def remove(*_args: str) -> bool:
        store.forget(entry.id)
        return True

    result = service.investigate(
        "check",
        30,
        CATALOG,
        options=Options(recall=(entry.id,), confirm_reads=True),
        confirm=remove,
    )
    assert result["status"] == "error" and result["metrics"]["model_requests"] == 0
    assert "No longer available" not in str(result)
