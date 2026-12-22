"""Offline integration coverage for event time, scope and evidence links."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from config.constants.aws import AWS_DIAGNOSTICS_ENV
from core.domain.correlation.incident_timeline import IncidentTimeline
from core.llm.types import AgentLLMResponse, ToolCall
from integrations.alertmanager.client import AlertmanagerClient
from integrations.loki import LokiClient
from integrations.metrics_endpoint import MetricsEndpoint
from integrations.victoriametrics.client import VictoriaMetricsClient, VictoriaMetricsLookup
from surfaces.cli.investigation import scope, service
from surfaces.cli.investigation.evidence import _payload
from surfaces.cli.investigation.output import render_report
from surfaces.cli.investigation.signals import signals
from tests.cli.test_investigate import ScriptedModel


def test_structured_events_exclude_free_text_and_snapshot_times() -> None:
    at = "2026-01-01T00:00:00Z"
    trace = "ABCDEF0123456789"
    revision = "d" * 40
    data = {
        "snapshot_utc": at,
        "samples": [{"metric": "aerospike_node_up", "value": 1}],
        "logs": [
            {"timestamp": at, "message": "private", "service": {"name": "api"}, "trace.id": trace},
            {"timestamp": "invalid", "service": "api"},
        ],
        "traces": [{"start_time_unix_nano": "1767225600000000000", "trace_id": trace.lower()}],
        "events": [
            {
                "first_timestamp": at,
                "involved_object": {"kind": "Pod", "name": "app-1", "namespace": "live"},
            }
        ],
        "pods": [
            {
                "name": "app-1",
                "namespace": "live",
                "containers": [
                    {"previous_termination": {"reason": "OOMKilled", "finished_at": at}}
                ],
            }
        ],
        "commits": [{"sha": revision, "committer_date": at}],
        "recent_history": [{"deployedAt": at, "revision": revision}],
        "history": [{"updated": "2026-01-01 00:00:00 +0000 UTC", "revision": 1}],
        "metrics": [
            {
                "metric": {"__name__": "latency", "service": "private/path"},
                "value": [1767225600, "10"],
            }
        ],
        "lines": ["2026-01-01T00:00:00Z private"],
    }
    result = signals(json.dumps(data))
    events = {row.kind: row for row in result}
    assert len(result) == len(events) == 8
    assert events["log"].trace_id == events["trace_start"].trace_id == trace.lower()
    assert events["kubernetes_event"].pod == events["container_exit"].pod == "app-1"
    assert events["deployment"].revision == events["commit"].revision == revision
    assert events["release_updated"].revision == ""
    assert "private" not in repr(result)
    assert not signals("[redacted]")


def test_dense_evidence_stays_parseable_and_bounded() -> None:
    payload, shortened = _payload(
        {
            "logs": [
                {"timestamp": 1767225600 + i, "message": "x" * 250, "token": "private"}
                for i in range(100)
            ]
        }
    )
    assert shortened and len(payload) <= 12000 and "private" not in payload
    assert 0 < len(signals(payload)) == len(json.loads(payload)["logs"]) < 100


@pytest.mark.parametrize(
    ("allow_alert", "gap", "match", "domains"),
    [
        (True, 60, True, None),
        (False, 60, False, None),
        (True, 0, False, None),
        (True, 59, False, None),
        (True, 60, False, "split"),
        (True, 60, True, "same"),
    ],
)
def test_approved_reads_only_feed_links_to_review(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    allow_alert: bool,
    gap: int,
    match: bool,
    domains: str | None,
) -> None:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)
    if domains:
        (tmp_path / "investigation.toml").write_text(
            f'[correlation_domains]\nalertmanager="same"\nvictoriametrics="{domains}"\n',
            encoding="utf8",
        )
    now = datetime.now(UTC).replace(microsecond=0) - timedelta(seconds=5)
    calls = []

    def alerts(*args: Any, **kwargs: Any) -> dict[str, Any]:
        calls.append("alertmanager")
        return {
            "success": True,
            "alerts": [
                {
                    "starts_at": now.isoformat(),
                    "labels": {"service": "checkout", "alertname": "Slow", "token": "private"},
                }
            ],
        }

    def samples(*args: Any, **kwargs: Any) -> dict[str, Any]:
        calls.append("victoriametrics")
        return {
            "available": True,
            "samples": [
                {
                    "unix_seconds": int(now.timestamp()) - 60,
                    "metric": "latency",
                    "value": 1.5,
                    "labels": {"service": "checkout"},
                }
            ],
        }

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
            if self.turns == 1:
                return AgentLLMResponse(
                    "",
                    tool_calls=[
                        ToolCall("a", "alertmanager_alerts", {}),
                        ToolCall("b", "victoriametrics_query_range", {"query": "latency"}),
                    ],
                )
            assert ("related" in str(messages)) == match and "private" not in str(messages)
            return AgentLLMResponse(json.dumps({"summary": "Signal [E1]", "hypotheses": []}))

    monkeypatch.setattr(service, "default_llm_factory", Model)
    monkeypatch.setattr(AlertmanagerClient, "list_alerts", alerts)
    monkeypatch.setattr(VictoriaMetricsClient, "read", samples)
    resolved = {
        name: {"base_url": f"https://{name}.invalid"}
        for name in ("victoriametrics", "alertmanager")
    }
    report = service.investigate(
        "Check latency",
        30,
        resolved,
        options=scope.Options(confirm_reads=True, correlate_within=gap),
        confirm=lambda source, *_: allow_alert or source != "alertmanager",
    )
    assert report["status"] == "reported", report
    assert report["reads_used"] == 2 and "private" not in str(report)
    assert report["assessment"]["probable_cause"] == "Insufficient cited evidence."
    timeline = report["timeline"]
    assert timeline["within_seconds"] == report["scope"]["correlate_within"] == gap
    assert bool(timeline["links"]) == match
    if allow_alert:
        assert calls == ["alertmanager", "victoriametrics"]
        assert [event["evidence"] for event in timeline["events"]] == ["E2", "E1"]
    else:
        assert calls == ["victoriametrics"]
        assert len(timeline["events"]) == 1
    if match:
        assert len(timeline["links"]) == 1
        link = timeline["links"][0]
        assert link["match"] == "service" and link["gap_seconds"] == 60


def test_malformed_domain_policy_and_log_labels(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    for value in ('"loki:*"="east"', 'loki=""', 'loki="prod/staging"'):
        (tmp_path / "investigation.toml").write_text(
            "[correlation_domains]\n" + value, encoding="utf8"
        )
        with pytest.raises(scope.ScopeError):
            scope.load_policy()
    event = signals(
        json.dumps({"logs": [{"timestamp": 1767225600, "labels": {"environment": "prod"}}]})
    )[0]
    assert event.environment == "prod"


@pytest.mark.parametrize("approved", [True, False])
def test_plan_alarm_and_log_group(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, approved: bool
) -> None:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)
    at = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=2)
    plan = tmp_path / "private.json"
    plan.write_text(
        json.dumps({"format_version": "1.2", "timestamp": at.isoformat(), "resource_changes": []}),
        encoding="utf8",
    )
    monkeypatch.setenv(
        AWS_DIAGNOSTICS_ENV,
        json.dumps(
            {
                "account": "123456789012",
                "region": "us-west-2",
                "service": "api",
                "targets": {"cloudwatch": "latency"},
            }
        ),
    )
    resolved = {
        "terraform": {"plan_path": str(plan), "service_name": "api"},
        "aws": {
            "region": "us-west-2",
            "credentials": {"access_key_id": "fixture", "secret_access_key": "private"},
        },
        "loki": {"base_url": "https://logs.invalid", "labels": {"service": "api"}},
    }

    def logs(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {
            "available": True,
            "partial": True,
            "logs": [
                {
                    "timestamp": (at + timedelta(seconds=12)).isoformat(),
                    "labels": {"service": "api"},
                    "message": "slow",
                }
            ],
        }

    monkeypatch.setattr(LokiClient, "read", logs)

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
            if self.turns == 1:
                return AgentLLMResponse(
                    "",
                    tool_calls=[
                        ToolCall("a", "loki_logs", {}),
                        ToolCall("b", "terraform_plan_summary", {}),
                        ToolCall("c", "aws_alarm_state", {}),
                    ],
                )
            assert ("cross_source_groups" in str(messages)) == approved and "private" not in str(
                messages
            )
            return AgentLLMResponse(json.dumps({"summary": "Signal [E1]", "hypotheses": []}))

    monkeypatch.setattr(service, "default_llm_factory", Model)
    with patch("integrations.aws.diagnostics.verified_client") as factory:
        factory.return_value.describe_alarms.return_value = {
            "MetricAlarms": [
                {
                    "AlarmName": "latency",
                    "StateValue": "ALARM",
                    "StateTransitionedTimestamp": at + timedelta(seconds=24),
                }
            ]
        }
        report = service.investigate(
            "Check API latency",
            30,
            resolved,
            options=scope.Options(confirm_reads=True),
            confirm=lambda source, *_: approved or source != "aws",
        )
        assert factory.call_count == int(approved)
    assert report["status"] == "reported" and report["reads_used"] == 3
    assert report["assessment"]["probable_cause"] == "Insufficient cited evidence."
    groups = report["timeline"]["groups"]
    assert bool(groups) == approved
    if approved:
        assert (
            groups[0]["sources"] == ["terraform", "loki", "aws"] and groups[0]["span_seconds"] == 24
        )
        assert groups[0]["operator_service_evidence"] == ["E2", "E3"]
        assert groups[0]["partial_evidence"] == ["E1"]


def test_domain_preview_excludes_unselected_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    (tmp_path / "investigation.toml").write_text(
        '[correlation_domains]\nalertmanager="prod"\nterraform="hidden"\n', encoding="utf8"
    )
    resolved = {
        name: {"base_url": f"https://{name}.invalid"}
        for name in ("victoriametrics", "alertmanager", "terraform")
    }
    options = scope.Options(preview=True, sources=("alertmanager", "victoriametrics"))
    report = service.investigate("", 30, resolved, options=options)
    assert report["correlation_domains"] == {"alertmanager": "prod", "victoriametrics": None}
    render_report(report, 30)
    text = capsys.readouterr().out
    assert (
        "Correlation domain / prod" in text
        and "Excluded from automatic links" in text
        and "hidden" not in text
    )


@pytest.mark.parametrize("instant", [False, True])
def test_real_metric_projection_isolates_conflicting_environments(
    monkeypatch: pytest.MonkeyPatch, instant: bool
) -> None:
    at = datetime.now(UTC).replace(microsecond=0) - timedelta(seconds=2)

    def fetch(_endpoint: MetricsEndpoint, path: str, params: dict[str, str]) -> bytes:
        assert params["query"] == "up" and path.endswith("query" if instant else "query_range")
        point = [int(at.timestamp()), "1"]
        result = [
            {
                "metric": {"__name__": "up", "service": "api", "secret": "private", **labels},
                **({"value": point} if instant else {"values": [point]}),
            }
            for labels in (
                {"environment": "stage"},
                {"env": "prod", "environment": "stage"},
                {"environment": "private/path"},
                {"env": "prod"},
            )
        ]
        return json.dumps(
            {
                "status": "success",
                "data": {"resultType": "vector" if instant else "matrix", "result": result},
            }
        ).encode()

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    endpoint = MetricsEndpoint("https://vm.invalid")
    client = (
        VictoriaMetricsLookup(endpoint, "instant", "")
        if instant
        else VictoriaMetricsClient(endpoint)
    )
    payload = json.dumps(client.read("up"))
    assert "private" not in payload
    timeline = IncidentTimeline(at, at)
    log = {"timestamp": at.isoformat(), "labels": {"service": "api", "environment": "prod"}}
    timeline.add("E1", "loki", signals(json.dumps({"logs": [log]})))
    links = timeline.add("E2", "victoriametrics", signals(payload))
    assert len(links) == 1
    match = next(e for e in timeline.events if e.key == links[0]["events"][1])
    assert match.signal.environment == "prod"
