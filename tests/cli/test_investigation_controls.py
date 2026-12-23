"""Real-loop checks for scoped evidence collection and hypothesis review."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from core.llm.types import AgentLLMResponse, ToolCall
from integrations.metrics_endpoint import MetricsEndpoint
from surfaces.cli.commands.investigate import investigate_command
from surfaces.cli.investigation import scope, service
from surfaces.cli.investigation.scope import Options, ScopeError, select_scope
from tests.cli.test_investigate import ScriptedModel


@pytest.fixture(autouse=True)
def policy_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)


def _catalog() -> dict[str, Any]:
    return {
        name: {"base_url": f"https://{name}.invalid", "bearer_token": "hidden-token"}
        for name in ("aerospike", "opentelemetry", "yugabytedb")
    }


def _model_for_review(check: dict[str, Any]) -> ScriptedModel:
    responses = [
        AgentLLMResponse(
            "",
            tool_calls=[
                ToolCall("a", "aerospike_metrics", {"focus": "writes"}),
                ToolCall("denied", "yugabytedb_metrics", {}),
            ],
        ),
        AgentLLMResponse(
            json.dumps(
                {
                    "summary": "Writes stalled [E1]",
                    "hypotheses": [
                        {
                            "claim": "Backpressure",
                            "basis": ["E1"],
                            "test_tool": "opentelemetry_metrics",
                            "prediction": "Queue is full",
                        },
                        {
                            "claim": "invented",
                            "basis": ["E88"],
                            "test_tool": "opentelemetry_metrics",
                            "prediction": "no",
                        },
                        {
                            "claim": "unauthorized",
                            "basis": ["E1"],
                            "test_tool": "yugabytedb_metrics",
                            "prediction": "no",
                        },
                    ],
                }
            )
        ),
        AgentLLMResponse(
            "", tool_calls=[ToolCall("b", "opentelemetry_metrics", {"focus": "queues"})]
        ),
        AgentLLMResponse(
            json.dumps(
                {
                    "summary": "Writes stalled [E1]",
                    "probable_cause": "Invented [E1]",
                    "checks": [{"id": "H1", **check}],
                    "remediation": "Review load [E1]",
                }
            )
        ),
    ]

    class Reviewer(ScriptedModel):
        def invoke(
            self,
            messages: list[dict[str, Any]],
            *,
            system: str | None = None,
            tools: list[dict[str, Any]] | None = None,
        ) -> AgentLLMResponse:
            assert system and "hypotheses" in system
            assert tools and {tool["name"] for tool in tools} == {
                "aerospike_metrics",
                "opentelemetry_metrics",
            }
            assert "hidden-token" not in str(messages)
            if len(responses) == 2:
                assert "Validation stage" in str(messages)
            return responses.pop(0)

    return Reviewer()


@pytest.mark.parametrize(
    ("check", "expected", "separate"),
    [
        ({"support": ["E2"], "against": []}, "supported", False),
        pytest.param({"support": ["E2"], "against": []}, "unverified", True, id="separate-domains"),
        ({"support": [], "against": ["E2"]}, "challenged", False),
        ({"support": ["E1"], "against": []}, "unverified", False),
        ({"support": ["E2"], "against": ["E2"]}, "unverified", False),
        ({"support": ["E77"], "against": []}, "unverified", False),
    ],
)
def test_actual_read_after_prediction_required(
    monkeypatch: pytest.MonkeyPatch,
    check: dict[str, Any],
    expected: str,
    tmp_path: Path,
    separate: bool,
) -> None:
    if separate:
        (tmp_path / "investigation.toml").write_text(
            '[correlation_domains]\naerospike="prod"\nopentelemetry="stage"'
        )
    contacted = []

    def fetch(self: MetricsEndpoint, path: str, params: dict[str, str] | None = None) -> bytes:
        contacted.append(self.base_url)
        if "aerospike" in self.base_url:
            return b"aerospike_namespace_stop_writes 1\n"
        return b"otelcol_exporter_queue_size 9\n"

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    model = _model_for_review(check)
    monkeypatch.setattr(service, "default_llm_factory", lambda: model)
    report = service.investigate(
        "Investigate writes",
        15,
        _catalog(),
        options=Options(sources=("aerospike", "opentelemetry"), max_reads=2),
    )
    assert report["status"] == "reported", report
    assert contacted == ["https://aerospike.invalid", "https://opentelemetry.invalid"]
    assert [h["status"] for h in report["hypotheses"]] == [expected]
    assert report["reads_used"] == 2 and report["sources_used"] == ["aerospike", "opentelemetry"]
    assert "Invented" not in str(report) and "hidden-token" not in str(report)
    if expected == "supported":
        assert report["assessment"]["probable_cause"] == "Backpressure [E1] [E2]"
    else:
        assert report["assessment"]["probable_cause"] == "Insufficient cited evidence."
        assert report["assessment"]["remediation"] == "Insufficient cited evidence."
        assert "remediation" in report["metrics"]["rejected_fields"]


def test_policy_caps_apply_before_provider_and_no_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "default_llm_factory", lambda: pytest.fail("unexpected provider"))
    policy = tmp_path / "investigation.toml"
    policy.write_text(
        'allowed_sources=["aerospike"]\nrequire_source=true\nmax_reads=2\nmax_minutes=15'
    )
    for opts in (
        Options(),
        Options(sources=("yugabytedb",)),
        Options(sources=("aerospike",), max_reads=3),
        Options(sources=("aerospike",), exclude=("aerospike",)),
    ):
        with pytest.raises(ScopeError):
            service.investigate("check", 10, _catalog(), options=opts)
    with pytest.raises(ScopeError):
        service.investigate("check", 16, _catalog(), options=Options(sources=("aerospike",)))
    for invalid in (
        "enabled=false",
        "enabled=1",
        "max_read=5",
        "allowed_tools=['shell_run']",
        "allowed_sources=[",
    ):
        policy.write_text(invalid)
        with pytest.raises(ScopeError):
            service.investigate("check", 10, _catalog())
    policy.write_text("allowed_sources=[]")
    assert service.investigate("check", 10, _catalog())["status"] == "inconclusive"


def test_instance_isolation_and_tool_policy(tmp_path: Path) -> None:
    sources = _catalog()
    sources["_all"] = [{"credentials": {"other": "do-not-forward"}}]
    sources["_all_aerospike_instances"] = [
        {"name": n, "config": {"base_url": f"https://{n}.invalid"}} for n in ("east", "west")
    ]
    now = datetime.now(UTC)
    with pytest.raises(ScopeError):
        select_scope(sources, now, 10, Options())
    with pytest.raises(ScopeError):
        select_scope(sources, now, 10, Options(sources=("aerospike:bad",)))
    with pytest.raises(ScopeError, match="service:instance") as error:
        select_scope(sources, now, 10, Options(sources=("aerospike",)))
    assert "west" not in str(error.value)
    picked = select_scope(sources, now, 10, Options(sources=("aerospike:west",)))
    assert picked.configs == {"aerospike": {"base_url": "https://west.invalid"}}
    assert picked.names == {"aerospike": "aerospike:west"}
    assert "west.invalid" not in str(picked.public())
    (tmp_path / "investigation.toml").write_text(
        'allowed_sources=["aerospike:east","opentelemetry"]\nallowed_tools=["aerospike_metrics"]'
    )
    assert select_scope(sources, now, 10, Options()).configs == {
        "aerospike": {"base_url": "https://east.invalid"}
    }
    with pytest.raises(ScopeError):
        select_scope(sources, now, 10, Options(sources=("aerospike:west",)))


def test_cli_preview_is_offline_and_json_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    from infrastructure.harness_providers import integration_resolution
    from surfaces.cli.commands import investigate as command

    monkeypatch.setattr(integration_resolution, "resolve_integrations", _catalog)
    monkeypatch.setattr(
        service, "default_llm_factory", lambda: pytest.fail("model used in preview")
    )
    monkeypatch.setattr(
        MetricsEndpoint, "fetch", lambda *_args: pytest.fail("network read in preview")
    )
    runner = CliRunner()
    monkeypatch.setattr(command, "is_json_output", lambda: True)
    result = runner.invoke(
        investigate_command, ["--list-sources", "--exclude-source", "opentelemetry"]
    )
    assert result.exit_code == 0, result.output
    assert set(json.loads(result.output)["sources"]) == {"aerospike", "yugabytedb"}
    assert "hidden-token" not in result.output and "https://" not in result.output
    denied = runner.invoke(investigate_command, ["--source", "bogus", "incident"])
    assert denied.exit_code == 2 and json.loads(denied.output)["status"] == "invalid_scope"


def test_approval_denial_never_contacts_backend_or_leaks_arguments(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "investigation.toml").write_text("confirm_reads=true\nmax_reads=1")
    monkeypatch.setattr(
        service, "default_llm_factory", lambda: pytest.fail("provider called without terminal")
    )
    with pytest.raises(ScopeError):
        service.investigate("check", 10, _catalog())
    monkeypatch.setattr(service, "default_llm_factory", ScriptedModel)
    monkeypatch.setattr(MetricsEndpoint, "fetch", lambda *_args: pytest.fail("denied read"))
    decisions: list[tuple[str, str, str]] = []

    def deny(source: str, tool: str, args: str) -> bool:
        decisions.append((source, tool, args))
        return False

    report = service.investigate("check", 10, _catalog(), confirm=deny)
    assert decisions == [("aerospike", "aerospike_metrics", "{}")]
    assert report["evidence"] == [] and report["reads_used"] == 1
    assert report["denied_reads"] == [{"source": "aerospike", "tool": "aerospike_metrics"}]
    assert "hidden-token" not in str(report)


def test_operator_approval_and_tool_subset(monkeypatch: pytest.MonkeyPatch) -> None:
    def fetch(self: MetricsEndpoint, path: str, params: dict[str, str] | None = None) -> bytes:
        assert self.base_url == "https://aerospike.invalid"
        return b"aerospike_node_up 1\n"

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    monkeypatch.setattr(service, "default_llm_factory", ScriptedModel)
    opts = Options(confirm_reads=True, max_reads=1, tools=("aerospike_metrics",))
    report = service.investigate(
        "check",
        10,
        _catalog(),
        options=opts,
        confirm=lambda source, tool, args: (
            (source, tool, args) == ("aerospike", "aerospike_metrics", "{}")
        ),
    )
    assert report["scope"]["sources"] == ["aerospike"]
    assert report["scope"]["tools"] == ["aerospike_metrics"]
    assert report["status"] == "reported" and report["reads_used"] == 1
    assert report["hypotheses"] == []
    with pytest.raises(ScopeError):
        select_scope(_catalog(), datetime.now(UTC), 10, Options(tools=("shell_run",)))


def test_cli_rejects_noninteractive_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    from infrastructure.harness_providers import integration_resolution

    monkeypatch.setattr(integration_resolution, "resolve_integrations", _catalog)
    result = CliRunner().invoke(
        investigate_command, ["--source", "aerospike", "--confirm-reads", "incident"]
    )
    assert result.exit_code == 2 and "interactive terminal" in result.output


def test_partial_conflicting_and_repeated_checks_cannot_establish_cause() -> None:
    from surfaces.cli.investigation.evidence import EvidenceLedger
    from surfaces.cli.investigation.hypotheses import Review, probable_cause

    ledger = EvidenceLedger()
    ledger.records.extend(
        [
            {"id": "E1", "tool": "a", "status": "observed"},
            {"id": "E2", "tool": "b", "status": "partial"},
            {"id": "E3", "tool": "b", "status": "observed"},
        ]
    )
    ledger.repeated.add("E3")
    review = Review(ledger, {"a", "b"})
    review.boundary = 1
    review.challenged = True
    review.proposals = [{"id": "H1", "claim": "cause", "basis": ["E1"], "test_tool": "b"}]
    for support, against, status in [
        (["E2"], [], "unverified"),
        (["E3"], [], "unverified"),
        (["E2"], ["E3"], "conflicting"),
    ]:
        rows = review.results(
            json.dumps({"checks": [{"id": "H1", "support": support, "against": against}]})
        )
        assert rows[0]["status"] == status and probable_cause(rows) is None
    ledger.repeated.clear()
    rows = review.results(json.dumps({"checks": [{"id": "H1", "support": ["E3"], "against": []}]}))
    assert probable_cause(rows) == "cause [E1] [E3]"
    assert probable_cause(rows + rows) is None


def test_disabled_policy_prevents_resolution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from infrastructure.harness_providers import integration_resolution

    (tmp_path / "investigation.toml").write_text("enabled=false")
    monkeypatch.setattr(
        integration_resolution,
        "resolve_integrations",
        lambda: pytest.fail("disabled command accessed connectors"),
    )
    result = CliRunner().invoke(investigate_command, ["--list-sources"])
    assert result.exit_code == 2 and "disabled" in result.output


def test_matching_policy_bounds_preview_and_prevents_resolution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from infrastructure.harness_providers import integration_resolution
    from surfaces.cli.commands import investigate as command

    runner = CliRunner()
    monkeypatch.setattr(command, "is_json_output", lambda: False)
    monkeypatch.setattr(integration_resolution, "resolve_integrations", _catalog)
    policy = tmp_path / "investigation.toml"
    policy.write_text("max_correlation_seconds=75")
    preview = runner.invoke(investigate_command, ["--list-sources"])
    assert preview.exit_code == 0 and "within 75s" in preview.output
    disabled = runner.invoke(investigate_command, ["--list-sources", "--correlate-within", "0"])
    assert disabled.exit_code == 0 and "Automatic links disabled" in disabled.output
    monkeypatch.setattr(
        integration_resolution, "resolve_integrations", lambda: pytest.fail("unexpected resolution")
    )
    for args in (["--list-sources"], ["incident"]):
        denied = runner.invoke(investigate_command, [*args, "--correlate-within", "76"])
        assert denied.exit_code == 2 and "between 0 and 75" in denied.output
    policy.write_text("max_correlation_seconds=0")
    with pytest.raises(ScopeError):
        select_scope(_catalog(), datetime.now(UTC), 10, Options(correlate_within=1))
    for invalid in ("true", "-1", "3601"):
        policy.write_text(f"max_correlation_seconds={invalid}")
        with pytest.raises(ScopeError):
            select_scope(_catalog(), datetime.now(UTC), 10, Options())


def test_broken_confirmation_is_denied_without_leaking_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_args: str) -> bool:
        raise RuntimeError("private-confirmation-error")

    monkeypatch.setattr(service, "default_llm_factory", ScriptedModel)
    monkeypatch.setattr(MetricsEndpoint, "fetch", lambda *_: pytest.fail("unapproved read"))
    report = service.investigate(
        "inspect", 30, _catalog(), options=Options(confirm_reads=True), confirm=broken
    )
    assert (
        report["denied_reads"]
        and not report["evidence"]
        and "private-confirmation-error" not in str(report)
    )


def test_policy_revocation_during_confirmation_prevents_read_and_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def revoke(*_args: str) -> bool:
        (tmp_path / "investigation.toml").write_text("enabled=false")
        return True

    monkeypatch.setattr(service, "default_llm_factory", ScriptedModel)
    monkeypatch.setattr(MetricsEndpoint, "fetch", lambda *_: pytest.fail("permission revoked"))
    report = service.investigate(
        "inspect",
        30,
        _catalog(),
        options=Options(confirm_reads=True, remember="Review"),
        confirm=revoke,
    )
    assert report["status"] == "error" and report["denied_reads"] and not report["evidence"]
    assert report["memory"]["save"] == "skipped"
