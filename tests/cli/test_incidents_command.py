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


def test_scoped_review_and_retention(runner: CliRunner, tmp_path: Path) -> None:
    from surfaces.cli.investigation.storage.database import database
    from surfaces.cli.investigation.storage.entries import Store

    store = Store(tmp_path)
    cmd = incidents.incidents_command
    visible = ["--source", "kubernetes"]
    wrong, expired, verified, hidden, note = [
        store.add(
            kind="incident",
            origin="operator" if index == 4 else "investigation",
            title=str(index),
            body="Observation",
            sources=("tempo",) if index == 3 else ("kubernetes",),
        )
        for index in range(5)
    ]
    with database(tmp_path, write=True) as conn:
        conn.execute("UPDATE entries SET created_utc='2020-01-01T00:00:00+00:00'")
    store.confirm(verified.id, "Verified", None)
    for target in (hidden, note):
        assert (
            runner.invoke(cmd, [*visible, "review", target.id, "--verdict", "accurate"]).exit_code
            != 0
        )
    args = [*visible, "review", wrong.id, "--verdict", "incorrect"]
    assert json.loads(runner.invoke(cmd, args).output)["reviewed_utc"]
    assert runner.invoke(cmd, args).exit_code != 0
    assert json.loads(runner.invoke(cmd, [*visible, "quality"]).output) == {
        "accurate": 0,
        "incorrect": 1,
        "unsupported": 0,
        "unreviewed": 2,
    }
    overview = json.loads(runner.invoke(cmd, [*visible, "quality", "--rates"]).output)
    assert overview["review_coverage"] == pytest.approx(1 / 3)
    assert overview["reviewed_incorrect_rate"] == 1 and overview["reviewed_unsupported_rate"] == 0
    recent = json.loads(
        runner.invoke(cmd, [*visible, "quality", "--rates", "--since-days", "7"]).output
    )
    assert (
        recent["total"] == 0
        and recent["review_coverage"] is None
        and recent["reviewed_accurate_rate"] is None
    )
    backlog = json.loads(runner.invoke(cmd, [*visible, "search", "--unreviewed"]).output)
    assert {row["id"] for row in backlog} == {expired.id, verified.id}
    retention = [*visible, "prune", "--older-than-days", "30"]
    assert json.loads(runner.invoke(cmd, retention).output) == {"eligible": 1}
    assert store.get(expired.id)
    assert json.loads(runner.invoke(cmd, [*retention, "--yes"]).output) == {"deleted": 1}
    assert {r.id for r in store.search()} == {wrong.id, verified.id, hidden.id, note.id}


def test_benchmark_counts_failed_runs_and_requires_review(
    runner: CliRunner, tmp_path: Path
) -> None:
    manifest = tmp_path / "cases.json"
    cases = []
    for index, (expected, decision, correct) in enumerate(
        [
            ("cause", "probable", True),
            ("cause", "probable", False),
            ("cause", "no_support", None),
            ("abstain", "no_support", None),
            ("abstain", "probable", None),
            ("abstain", None, None),
        ]
    ):
        cases.append({"id": str(index), "expected": expected, "correct": correct})
        report = {
            "scope": {"sources": ["aerospike"], "tools": ["aerospike_metrics"]},
            "status": "reported" if decision else "inconclusive",
            "reads_used": 2,
            "assessment": {
                "summary": "observed [E1]",
                "probable_cause": "private detail [E1]"
                if decision == "probable"
                else "Insufficient cited evidence.",
            }
            if decision
            else {},
            "metrics": {"duration_ms": index * 10, "rca_decision": decision},
        }
        (tmp_path / f"{index}.json").write_text(json.dumps(report))
    manifest.write_text(json.dumps(cases))
    args = ["benchmark", str(manifest)]
    result = runner.invoke(incidents.incidents_command, args)
    assert result.exit_code == 1 and "private" not in result.output
    data = json.loads(result.output)
    assert data["cases"] == 6 and data["pass_rate"] == data["known_cause_recall"] == data[
        "false_positive_rate"
    ] == pytest.approx(1 / 3)
    assert data["failed_runs"] == data["wrong_causes"] == data["missed_causes"] == 1
    assert data["p95_duration_ms"] == 50
    assert (
        runner.invoke(incidents.incidents_command, ["--source", "kubernetes", *args]).exit_code == 2
    )
    manifest.write_text(json.dumps([cases[0], cases[3]]))
    assert runner.invoke(incidents.incidents_command, args).exit_code == 0
    manifest.write_text('[{"id":"0","expected":"cause"}]')
    assert runner.invoke(incidents.incidents_command, args).exit_code == 2


def test_ranked_search_filters_before_limiting_and_never_exports_notes(
    runner: CliRunner, tmp_path: Path
) -> None:
    from surfaces.cli.investigation.storage.database import database
    from surfaces.cli.investigation.storage.entries import Store

    store = Store(tmp_path)

    def add(title: str, source: str = "kubernetes", tool: str = "kubernetes_list_pods") -> str:
        return store.add(
            title=title,
            kind="incident",
            origin="investigation",
            body="private-detail",
            sources=(source,),
            tools=(tool,),
        ).id

    fixed = add("Checkout")
    store.confirm(fixed, "Queue saturated", "Rollback verified")
    recent = add("checkout queue")
    wrong = add("Checkout queue rollback")
    store.review(wrong, "unsupported")
    add("Checkout queue rollback", "other")
    add("Checkout queue rollback", tool="denied")
    stale = add("Checkout queue rollback")
    with database(tmp_path, write=True) as conn:
        conn.execute(
            "UPDATE entries SET created_utc=? WHERE id=?", ("2000-01-01T00:00:00+00:00", stale)
        )
    (tmp_path / "investigation.toml").write_text('allowed_tools=["kubernetes_list_pods"]')
    base = ["--source", "kubernetes", "search"]
    cmd = incidents.incidents_command
    result = runner.invoke(
        cmd, [*base, "--ranked", "QUEUE checkout", "--since-days", "30", "--limit", "2"]
    )
    assert result.exit_code == 0, result.output
    assert [item["id"] for item in json.loads(result.output)] == [fixed, recent]
    assert "private-detail" not in result.output and "Rollback verified" not in result.output
    assert (
        json.loads(runner.invoke(cmd, [*base, "--ranked", "rollback", "--confirmed"]).output)[0][
            "id"
        ]
        == fixed
    )
    assert runner.invoke(cmd, [*base, "--ranked", "..."]).exit_code == 2
    assert wrong in runner.invoke(cmd, [*base, "checkout queue"]).output


def test_paired_benchmark_catches_offsetting_changes_and_scope_drift(
    runner: CliRunner, tmp_path: Path
) -> None:
    def manifest(name: str, success: str, ms: int) -> Path:
        folder = tmp_path / name
        folder.mkdir()
        cases = []
        for key in ("checkout", "payments"):
            cases.append({"id": key, "expected": "cause", "correct": key == success})
            report = {
                "scope": {"sources": ["kubernetes"], "tools": ["kubernetes_list_pods"]},
                "status": "reported",
                "reads_used": 2,
                "assessment": {"summary": "private", "probable_cause": "private cause"},
                "metrics": {"duration_ms": ms, "rca_decision": "probable"},
            }
            (folder / f"{key}.json").write_text(json.dumps(report))
        path = folder / "cases.json"
        path.write_text(json.dumps(cases))
        return path

    old = manifest("prior", "checkout", 100)
    new = manifest("current", "payments", 75)
    args = ["benchmark", str(new), "--baseline", str(old)]
    result = runner.invoke(incidents.incidents_command, args)
    assert result.exit_code == 1 and "private" not in result.output, result.output
    compare = json.loads(result.output)["comparison"]
    assert compare["delta"]["pass_rate"] == 0 and compare["delta"]["p95_duration_ms"] == -25
    assert compare["delta"]["false_positive_rate"] is None
    assert [c["id"] for c in compare["regressions"]] == ["checkout"]
    assert [c["id"] for c in compare["improvements"]] == ["payments"]
    path = old.parent / "payments.json"
    path.write_text(path.read_text().replace("kubernetes_list_pods", "kubernetes_get_events"))
    assert runner.invoke(incidents.incidents_command, args).exit_code == 2
    old.write_text(json.dumps(json.loads(old.read_text())[:1]))
    assert runner.invoke(incidents.incidents_command, args).exit_code == 2
