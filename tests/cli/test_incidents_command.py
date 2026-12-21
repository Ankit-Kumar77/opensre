"""Use a private temporary database for local knowledge commands."""

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from surfaces.cli.commands import incidents
from surfaces.cli.investigation import scope, service


@pytest.fixture
def runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> CliRunner:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(incidents, "session_home", lambda: tmp_path)
    monkeypatch.setattr(incidents, "is_json_output", lambda: True)
    monkeypatch.setattr(service, "default_llm_factory", lambda: pytest.fail("unexpected model"))
    return CliRunner()


def test_manage_and_forget_one_entry(runner: CliRunner) -> None:
    cmd = incidents.incidents_command
    args = ["--source", "kubernetes:prod"]
    result = runner.invoke(
        cmd,
        [*args, "add", "--title", "Failed rollout", "--kind", "deployment-failure", "--body", "-"],
        input="Check the queue\npassword=private",
    )
    assert result.exit_code == 0, result.output
    item = json.loads(result.output)
    key = item["id"]
    assert item["origin"] == "operator" and "private" not in result.output
    assert not json.loads(runner.invoke(cmd, ["search", "--confirmed"]).output)
    confirmed = runner.invoke(
        cmd, ["confirm", key, "--cause", "Bad image", "--remediation", "Pinned a working version"]
    )
    assert confirmed.exit_code == 0 and json.loads(confirmed.output)["confirmed_utc"]
    matches = json.loads(runner.invoke(cmd, ["search", "pinned", "--confirmed"]).output)
    assert [row["id"] for row in matches] == [key] and "body" not in matches[0]
    assert runner.invoke(cmd, ["forget", key]).exit_code != 0
    assert "Bad image" in runner.invoke(cmd, ["show", key]).output
    assert runner.invoke(cmd, ["forget", key, "--yes"]).exit_code == 0
    assert runner.invoke(cmd, ["show", key]).exit_code != 0


def test_policy_is_rechecked_for_every_local_command(runner: CliRunner, tmp_path: Path) -> None:
    cmd = incidents.incidents_command
    args = ["add", "--kind", "runbook", "--title", "Recovery", "--body", "Use approved procedure"]
    assert runner.invoke(cmd, ["add", "--help"]).exit_code == 0
    assert runner.invoke(cmd, args).exit_code != 0
    result = runner.invoke(cmd, ["--source", "tempo", "--source", "kubernetes:prod", *args])
    key = json.loads(result.output)["id"]
    assert runner.invoke(cmd, ["confirm", key, "--cause", "Incorrect"]).exit_code != 0
    policy = tmp_path / "investigation.toml"
    policy.write_text('allowed_sources=["kubernetes:prod"]')
    assert not json.loads(runner.invoke(cmd, ["search"]).output)
    assert runner.invoke(cmd, ["show", key]).exit_code != 0
    assert runner.invoke(cmd, ["--source", "tempo", *args]).exit_code != 0
    policy.write_text("incident_memory=false")
    denied = runner.invoke(cmd, ["search"])
    assert denied.exit_code != 0 and "disabled" in denied.output
    policy.write_text("require_source=true")
    assert runner.invoke(cmd, ["search"]).exit_code != 0
    assert (
        runner.invoke(
            cmd, ["--source", "tempo", "--source", "kubernetes:prod", "show", key]
        ).exit_code
        == 0
    )
