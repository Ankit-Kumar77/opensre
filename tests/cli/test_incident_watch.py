"""Run an authenticated delivery through the real scoped agent with offline transports."""

from __future__ import annotations

import json
from http import HTTPStatus
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from config.constants.alert_listener import ALERT_LISTENER_TOKEN_ENV
from integrations import slack, smtp
from integrations.metrics_endpoint import MetricsEndpoint
from surfaces.cli.commands import incidents
from surfaces.cli.investigation import incident_memory, scope, service, watch
from surfaces.cli.investigation.storage import alert_queue
from surfaces.cli.investigation.storage.entries import Store
from tests.cli.test_incident_recall import CATALOG, Reader

ARGS = [
    "--source",
    "aerospike",
    "watch",
    "--tool",
    "aerospike_metrics",
    "--match",
    "cluster=prod",
    "--port",
    "9099",
]


@pytest.fixture
def runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> CliRunner:
    monkeypatch.setattr(incident_memory, "session_home", lambda: tmp_path)
    monkeypatch.setattr(watch, "session_home", lambda: tmp_path)
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(incidents, "is_json_output", lambda: True)
    monkeypatch.setenv(ALERT_LISTENER_TOKEN_ENV, "test-only")
    monkeypatch.setattr(watch, "resolve_integrations", lambda: CATALOG)
    monkeypatch.setattr(watch, "agent_llm_is_cli_backed", lambda: False)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)
    monkeypatch.setattr(service, "default_llm_factory", lambda: pytest.fail("unexpected model"))
    monkeypatch.setattr(
        watch, "serve_asgi_in_thread", lambda *_args, **_kwargs: pytest.fail("unexpected bind")
    )
    return CliRunner()


def test_check_enforces_exact_operator_scope_without_side_effects(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    invoke = runner.invoke
    cmd = incidents.incidents_command
    result = invoke(cmd, [*ARGS, "--check"])
    assert result.exit_code == 0, result.output
    event = json.loads(result.output)
    assert (
        event["status"] == "checked"
        and event["group_wait"] == 5
        and event["pending_ttl_seconds"] == 600
        and event["sources"] == ["aerospike"]
        and event["tools"] == ["aerospike_metrics"]
    )
    for bad in (
        ARGS[2:],
        ARGS + ["--minutes", "1", "--group-wait", "56", "--check"],
        ARGS + ["--notify", "email"],
        ARGS + ["--tool", "opentelemetry_metrics"],
        ARGS + ["--match", "cluster=dev"],
        ARGS + ["--match", "query=read"],
    ):
        assert invoke(cmd, bad).exit_code != 0
    for rule in (
        "confirm_reads=true",
        "incident_memory=false",
        "allowed_sources=[]",
        "allowed_tools=[]",
        "max_reads=1",
        "enabled=false",
    ):
        (tmp_path / "investigation.toml").write_text(rule)
        assert invoke(cmd, ARGS).exit_code != 0
    (tmp_path / "investigation.toml").write_text("")
    monkeypatch.delenv(ALERT_LISTENER_TOKEN_ENV)
    assert invoke(cmd, [*ARGS, "--check"]).exit_code != 0
    assert not (tmp_path / "incident-memory").exists()


@pytest.mark.parametrize("mode", ["cited", "insufficient", "revoked"])
def test_watch_dispatch_and_shutdown(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    stopped = []
    now = 100
    monkeypatch.setattr(alert_queue, "time", lambda: now)
    monkeypatch.setattr(MetricsEndpoint, "fetch", lambda *_: b"aerospike_node_up 1\n")
    monkeypatch.setattr(
        service,
        "default_llm_factory",
        lambda: (
            Reader(read=mode == "cited", recall=False)
            if mode != "revoked"
            else pytest.fail("policy bypass")
        ),
    )

    def listen(app: FastAPI, *, host: str, port: int) -> Any:
        assert host == "127.0.0.1" and port == 9099
        with TestClient(app, headers={"Authorization": "Bearer test-only"}) as client:
            labels = {"cluster": "prod", "alertname": "NodesDown", "pod": "private-secret"}
            item = {
                "status": "firing",
                "labels": labels,
                "startsAt": "2026-01-01T00:00:00Z",
                "annotations": {"summary": "private-secret"},
                "tools": ["other"],
            }
            payload = {
                "alerts": [
                    item,
                    dict(item, labels=dict(labels, pod="other")),
                    dict(item, labels=dict(labels, cluster="dev")),
                ]
            }
            res = client.post("/alerts", json=payload)
            assert res.status_code == HTTPStatus.ACCEPTED and res.json() == {"queued": 2}
            assert client.post("/alerts", json=payload).json() == {"queued": 0}
        return SimpleNamespace(
            thread=SimpleNamespace(is_alive=lambda: True), stop=lambda: stopped.append(True)
        )

    def tick(seconds: int) -> None:
        nonlocal now
        now += seconds
        if mode == "revoked":
            (tmp_path / "investigation.toml").write_text("confirm_reads=true")
        if seconds == 30 or now > 120:
            raise KeyboardInterrupt

    monkeypatch.setattr(watch, "serve_asgi_in_thread", listen)
    monkeypatch.setattr(watch, "sleep", tick)
    messages: list[str] = []

    def receive(text: str) -> bool:
        messages.append(text)
        return True

    def unavailable(_text: str) -> bool:
        raise RuntimeError("private-secret")

    monkeypatch.setattr(slack, "incident_notice_sender", lambda _: unavailable)
    monkeypatch.setattr(smtp, "incident_notice_sender", lambda _: receive)
    result = runner.invoke(
        incidents.incidents_command,
        [*ARGS, "--group-wait", "15", "--notify", "slack", "--notify", "email"],
    )
    assert stopped == [True] and "private-secret" not in result.output, result.output
    events = [json.loads(line) for line in result.output.splitlines() if line.startswith("{")]
    assert events[0]["status"] == "listening"
    if mode == "cited":
        assert events.pop() == {
            "status": "notifications",
            "delivery": {"slack": "failed", "email": "sent"},
        }, result.output
        assert len(messages) == 1 and events[-1]["incident_id"] in messages[0]
        assert all(
            value not in messages[0]
            for value in ("private-", "Node up", "NodesDown", "prod", "aerospike")
        )
    else:
        assert not messages
    if mode == "revoked":
        assert events[-1]["status"] == "error" and "interactive" in events[-1]["message"]
    else:
        assert len(events) == 3 and events[1]["alerts"] == 2, result.output
        assert events[1]["queue_wait_seconds"] == 15 and events[1]["pending_episodes"] == 0
        last = events[-1]
        if mode == "cited":
            assert last["status"] == "reported" and last["save"] == "saved", result.output
            entry = Store(tmp_path).get(last["incident_id"])
            assert entry.sources == ("aerospike",) and entry.tools == ("aerospike_metrics",)
            assert (
                "NodesDown" in entry.title
                and "Node up [E1]" in entry.body
                and entry.confirmed_utc is None
            )
            return
        assert last["status"] == "inconclusive" and last["incident_id"] is None
    assert not Store(tmp_path).search()


def test_preview_groups_matched_episodes_without_dispatch_or_label_disclosure(
    runner: CliRunner, tmp_path: Path
) -> None:
    path = tmp_path / "delivery.json"
    cmd = incidents.incidents_command
    args = [*ARGS, "--preview-alerts", str(path)]

    def alert(
        pod: str, service: str = "private-service", status: str = "firing", cluster: str = "prod"
    ) -> dict[str, Any]:
        return {
            "startsAt": "2026-01-01T00:00:00Z",
            "status": status,
            "labels": {
                "alertname": "private-alert",
                "cluster": cluster,
                "service": service,
                "pod": pod,
            },
            "annotations": {"summary": "private-summary"},
        }

    path.write_text(
        json.dumps(
            {
                "alerts": [
                    alert("a"),
                    alert("a"),
                    alert("b"),
                    alert("c", "other"),
                    alert("d"),
                    alert("d", status="resolved"),
                    alert("e", cluster="dev"),
                ]
            }
        )
    )
    assert runner.invoke(cmd, args).exit_code == 2
    result = runner.invoke(cmd, [*args, "--check"])
    assert result.exit_code == 0 and "private" not in result.output, result.output
    assert json.loads(result.output)["preview"] == {
        "matching_firing": 3,
        "matching_resolved": 1,
        "firing_groups": 2,
        "max_diagnostic_reads": 8,
    }
    for bad in (
        "private-invalid",
        "x" * 1048577,
        json.dumps({"alerts": [alert("a")], "truncatedAlerts": 1}),
    ):
        path.write_text(bad)
        result = runner.invoke(cmd, [*args, "--check"])
        assert result.exit_code == 2 and "private" not in result.output
    assert not (tmp_path / "incident-memory").exists()
