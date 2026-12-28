"""Run explicit historical requests through the real registry, ledger and scoped transport."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from core.llm.types import AgentLLMResponse
from integrations.metrics_endpoint import MetricsEndpoint
from surfaces.cli.investigation import scope, service
from surfaces.cli.investigation.history_output import render_history
from surfaces.cli.investigation.scope import HistoryOptions, Options, ScopeError
from tests.cli.test_investigate import ScriptedModel

CATALOG = {"victoriametrics": {"base_url": "https://vm.invalid", "bearer_token": "private-token"}}
QUERY = 'avg(memory{job="internal-job"})'


@pytest.fixture
def requests_made(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)
    monkeypatch.setattr(service, "default_llm_factory", lambda: pytest.fail("unexpected model"))
    ends: list[int] = []

    def fetch(_self: MetricsEndpoint, path: str, params: dict[str, str] | None = None) -> bytes:
        assert path == "/api/v1/query_range" and params and params["query"] == QUERY
        end = int(params["end"])
        ends.append(end)
        times = range(int(params["start"]), end + 1, int(params["step"]))
        values = [[ts, str(i + (100 if len(ends) == 1 else 1))] for i, ts in enumerate(times)]
        series = {"metric": {"service": "cart", "secret": "private-label"}, "values": values}
        return json.dumps(
            {"status": "success", "data": {"resultType": "matrix", "result": [series]}}
        ).encode()

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    return ends


def test_fixed_windows_ledger_and_confirmation(requests_made: list[int], tmp_path: Path) -> None:
    (tmp_path / "investigation.toml").write_text("parallel_history=true")
    decisions = []

    def confirm(source: str, tool: str, args: str) -> bool:
        assert source == "victoriametrics" and tool == "victoriametrics_query_range"
        info = json.loads(args)
        decisions.append(info["period"])
        assert info["start_utc"] and info["end_utc"]
        return info["period"] != "day"

    report = service.investigate(
        "",
        30,
        CATALOG,
        options=Options(
            confirm_reads=True,
            max_reads=3,
            history=HistoryOptions(
                QUERY, ("day", "week"), memory=True, capacity_limit=200, only=True
            ),
        ),
        confirm=confirm,
    )
    assert report["status"] == "reported", report
    assert decisions == ["current", "day", "week"] and report["reads_used"] == 3
    assert len(requests_made) == 2 and requests_made[0] - requests_made[1] == 604800
    history = report["history"]
    assert history["status"] == "partial" and history["current"]["memory"]["possible_leak"]
    assert history["current"]["capacity"]["hours_remaining"] == pytest.approx(70 / 60)
    day, week = history["comparisons"]
    assert history["baseline_agreement"] == {"status": "insufficient"}
    assert day["status"] == "denied" and week["level"] == "high" and week["evidence"] == "E2"
    assert report["evidence"][1]["timing"] == "baseline"
    assert {e["evidence"] for e in report["timeline"]["events"]} == {"E1"}
    assert "private" not in str(report) and "internal-job" not in str(report)


def test_history_policy_and_budget_precede_reads(tmp_path: Path, requests_made: list[int]) -> None:
    path = tmp_path / "investigation.toml"
    for policy, options in [
        ("history_enabled=false", Options(history=HistoryOptions(QUERY))),
        ('history_periods=["day"]', Options(history=HistoryOptions(QUERY, ("week",)))),
        ('allowed_tools=["victoriametrics_lookup"]', Options(history=HistoryOptions(QUERY))),
        ("", Options(history=HistoryOptions(QUERY, ("week",)), max_reads=1)),
        ("", Options(history=HistoryOptions(QUERY, slo_target=100))),
        ("", Options(history=HistoryOptions(QUERY, change_at="2026-01-01T10:00:00"))),
        ("", Options(history=HistoryOptions(QUERY, capacity_limit=float("nan")))),
        ("", Options(history=HistoryOptions(QUERY), exclude=("victoriametrics",))),
    ]:
        path.write_text(policy)
        with pytest.raises(ScopeError):
            service.investigate("check", 30, CATALOG, options=options)
    assert not requests_made


def test_agent_receives_statistics_without_query_or_credentials(
    requests_made: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Model(ScriptedModel):
        def invoke(
            self,
            messages: list[dict[str, Any]],
            *,
            system: str | None = None,
            tools: list[dict[str, Any]] | None = None,
        ) -> AgentLLMResponse:
            assert system and "at most 1 reads" in system and tools
            assert (
                "baseline_median" in str(messages)
                and "internal-job" not in str(messages)
                and "private" not in str(messages)
            )
            return AgentLLMResponse(
                json.dumps({"summary": "Usage is elevated [E1] [E2]", "hypotheses": []})
            )

    monkeypatch.setattr(service, "default_llm_factory", Model)
    report = service.investigate(
        "Compare usage",
        30,
        CATALOG,
        options=Options(max_reads=3, history=HistoryOptions(QUERY, ("day",))),
    )
    assert report["status"] == "reported", report
    assert len(requests_made) == 2 and requests_made[0] - requests_made[1] == 86400
    assert report["history"]["status"] == "analyzed" and report["reads_used"] == 2


@pytest.mark.parametrize("failure", ["partial", "gap", "multi", "identity", "unavailable"])
def test_no_invented_baselines(
    monkeypatch: pytest.MonkeyPatch, requests_made: list[int], failure: str
) -> None:
    transport = MetricsEndpoint.fetch

    def broken(self: MetricsEndpoint, path: str, params: dict[str, str] | None = None) -> bytes:
        data = json.loads(transport(self, path, params))
        rows = data["data"]["result"]
        if failure == "partial":
            data["isPartial"] = True
        elif failure == "multi":
            rows.append(rows[0])
        elif failure == "gap":
            rows[0]["values"].pop(2)
        elif failure == "unavailable":
            raise ValueError("private")
        elif len(requests_made) > 1:
            rows[0]["metric"]["secret"] = "changed"
        return json.dumps(data).encode()

    monkeypatch.setattr(MetricsEndpoint, "fetch", broken)
    report = service.investigate(
        "", 30, CATALOG, options=Options(history=HistoryOptions(QUERY, ("day",), only=True))
    )
    history = report["history"]
    if failure == "identity":
        assert history["comparisons"][0]["status"] == "different_series"
        assert "delta" not in history["comparisons"][0]
    else:
        assert history["status"] == "insufficient" and len(requests_made) == 1
        assert not history["comparisons"] and "trend" not in history["current"]
    assert "private" not in str(report)


def test_cli_history_only_and_invalid_inputs(
    monkeypatch: pytest.MonkeyPatch, requests_made: list[int]
) -> None:
    from click.testing import CliRunner

    from infrastructure.harness_providers import integration_resolution
    from surfaces.cli.commands import investigate as command

    monkeypatch.setattr(integration_resolution, "resolve_integrations", lambda: CATALOG)
    monkeypatch.setattr(command, "is_json_output", lambda: True)
    runner = CliRunner()
    args = ["--history-only", "--history-query", QUERY, "--source", "victoriametrics"]
    for bad in [
        ["--history-only"],
        [*args, "ignored"],
        [*args, "--compare", "day", "--compare", "day"],
        [*args, "--memory", "--slo-target", "99.9"],
        [*args, "--minutes", "2"],
    ]:
        assert runner.invoke(command.investigate_command, bad).exit_code == 2
    assert not requests_made
    result = runner.invoke(
        command.investigate_command, [*args, "--compare", "day", "--compare", "week"]
    )
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["history_only"] and report["reads_used"] == 3
    assert report["history"]["current"]["samples"] == 31 and "internal-job" not in result.output
    monkeypatch.setattr(command, "is_json_output", lambda: False)
    result = runner.invoke(
        command.investigate_command,
        [*args, "--memory", "--capacity-limit", "200", "--compare", "day"],
    )
    assert result.exit_code == 0, result.output
    assert "Possible leak" in result.output and "hours remaining" in result.output
    assert "Previous day [E2]" in result.output and "Observed events" not in result.output


def test_concurrent_windows_preserve_budget_identity_and_failure_isolation(
    requests_made: list[int], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from threading import Barrier

    barrier = Barrier(2)
    original = MetricsEndpoint.fetch

    def fetch(endpoint: MetricsEndpoint, path: str, params: dict[str, str] | None = None) -> bytes:
        assert params
        if requests_made:
            barrier.wait(timeout=6)
            if requests_made[0] - int(params["end"]) == 604800:
                raise ValueError("sensitive")
        return original(endpoint, path, params)

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    (tmp_path / "investigation.toml").write_text("parallel_history=true")
    report = service.investigate(
        "",
        30,
        CATALOG,
        options=Options(history=HistoryOptions(QUERY, ("week", "day"), only=True), max_reads=3),
    )
    assert report["reads_used"] == 3 and "sensitive" not in str(report)
    assert [(r["id"], r["status"]) for r in report["evidence"]] == [
        ("E1", "observed"),
        ("E2", "unavailable"),
        ("E3", "observed"),
    ]
    assert [(r["period"], r["evidence"]) for r in report["history"]["comparisons"]] == [
        ("week", "E2"),
        ("day", "E3"),
    ]
    assert report["history"]["status"] == "partial"
    assert {e["evidence"] for e in report["timeline"]["events"]} == {"E1"}


def test_verify_after_change_without_model(
    requests_made: list[int], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    change = datetime.now(UTC) - timedelta(minutes=12)

    def fetch(_self: MetricsEndpoint, _path: str, params: dict[str, str] | None = None) -> bytes:
        assert params
        end = int(params["end"])
        requests_made.append(end)
        times = range(int(params["start"]), end + 1, int(params["step"]))
        values = [[t, "0.91" if t < change.timestamp() else "1"] for t in times]
        return json.dumps(
            {
                "status": "success",
                "data": {
                    "resultType": "matrix",
                    "result": [{"metric": {"service": "api"}, "values": values}],
                },
            }
        ).encode()

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    options = Options(
        history=HistoryOptions(
            "avg(api_success_fraction_1m)", slo_target=99.9, change_at=change.isoformat(), only=True
        )
    )
    report = service.investigate("", 30, CATALOG, options=options)
    assert report["status"] == "reported" and len(requests_made) == 1
    render_history(report["history"])
    assert "back on target" in capsys.readouterr().out


def test_negative_usage_baseline_is_not_a_capacity_reference(
    requests_made: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    original = MetricsEndpoint.fetch

    def fetch(endpoint: MetricsEndpoint, path: str, params: dict[str, str] | None = None) -> bytes:
        response = json.loads(original(endpoint, path, params))
        if len(requests_made) == 2:
            response["data"]["result"][0]["values"][0][1] = "-1"
        return json.dumps(response).encode()

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    report = service.investigate(
        "",
        30,
        CATALOG,
        options=Options(history=HistoryOptions(QUERY, ("day",), capacity_limit=200, only=True)),
    )
    history = report["history"]
    assert history["status"] == "partial" and len(requests_made) == 2
    assert history["comparisons"][0]["status"] == "invalid_usage"
    assert "level" not in history["comparisons"][0]


@pytest.mark.parametrize(
    ("last", "weekly", "expected"),
    [(3, 90, "sustained"), (1, 90, "short"), (3, 180, "mixed"), (0, 100, "within_both_bands")],
)
def test_daily_and_weekly_comparisons_share_only_the_observed_tail(
    requests_made: list[int],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    last: int,
    weekly: int,
    expected: str,
) -> None:
    from surfaces.cli.investigation.report import markdown

    original = MetricsEndpoint.fetch

    def fetch(endpoint: MetricsEndpoint, path: str, params: dict[str, str] | None = None) -> bytes:
        response = json.loads(original(endpoint, path, params))
        rows = response["data"]["result"][0]["values"]
        for i, row in enumerate(rows):
            row[1] = str(
                weekly
                if len(requests_made) == 3
                else 140
                if len(requests_made) == 1 and i >= len(rows) - last
                else 100
            )
        return json.dumps(response).encode()

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    report = service.investigate(
        "",
        30,
        CATALOG,
        options=Options(max_reads=3, history=HistoryOptions(QUERY, ("day", "week"), only=True)),
    )
    history = report["history"]
    assert len(requests_made) == report["reads_used"] == 3
    agreement = history["baseline_agreement"]
    assert agreement["status"] == expected
    if expected in {"sustained", "short"}:
        assert agreement["samples"] == last and agreement["span_seconds"] == (last - 1) * 60
        assert agreement["direction"] == "high"
    render_history(history)
    assert expected.replace("_", " ") in capsys.readouterr().out
    handoff = markdown(report)
    assert "[E1] [E2] [E3]" in handoff and "Historical metric context" in handoff
    assert "private" not in handoff and "internal-job" not in handoff
