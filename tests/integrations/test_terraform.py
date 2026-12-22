"""Offline plan evidence and confidential data boundaries."""

import json
from pathlib import Path
from typing import Any

import pytest

from integrations.terraform import TerraformClient, TerraformConfig


def _row(*actions: str) -> dict[str, Any]:
    return {
        "address": "private",
        "type": "terraform_data",
        "change": {"actions": actions, "before": {"secret": "private"}, "after": {"id": "private"}},
    }


def test_plan_scope_and_privacy(tmp_path: Path) -> None:
    path = tmp_path / "private.json"
    rows = [_row("update") for _ in range(30)] + [
        _row("delete", "create"),
        _row("create", "delete"),
        _row("delete"),
        _row("forget"),
    ]
    plan = {
        "format_version": "1.2",
        "timestamp": "2026-04-01T11:00:00+01:00",
        "variables": {"private": {}},
        "resource_changes": rows,
        "resource_drift": [_row("delete")],
    }
    path.write_text(json.dumps(plan), encoding="utf8")
    client = TerraformClient(TerraformConfig.parse({"plan_path": str(path), "service_name": "api"}))
    report = client.read()
    assert report["available"] and report["truncated"] and "private" not in str(report)
    summary = report["terraform_plan"]
    assert summary["planned_at"] == "2026-04-01T10:00:00+00:00"
    assert summary["destructive_proposals"] == 3 and summary["reported_drift"]["counts"] == {
        "delete": 1
    }
    assert summary["proposed"]["counts"]["update"] == 30 and not summary["application_confirmed"]
    assert len(report["proposals"]) == 20 and [r["index"] for r in report["proposals"][:3]] == [
        30,
        31,
        32,
    ]
    plan.update(resource_changes=[_row("no-op") for _ in range(40)], errored=True, complete=False)
    path.write_text(json.dumps(plan), encoding="utf8")
    report = client.read()
    assert report["partial"] and not report["truncated"] and not report["proposals"]
    path.write_text(
        json.dumps({"format_version": "1.0", "values": {"private": True}}), encoding="utf8"
    )
    assert not client.read()["available"] and not client.probe_access().ok


def test_failed_read_is_sanitized(tmp_path: Path) -> None:
    path = tmp_path / "private.json"
    client = TerraformClient(TerraformConfig.parse({"plan_path": str(path)}))
    for body in (
        "private",
        '{"format_version":"2.0","resource_changes":[]}',
        '{"format_version":"1.0","resource_changes":[],"resource_changes":[]}',
        '{"format_version":"1.2","resource_changes":[{}]}',
    ):
        path.write_text(body, encoding="utf8")
        report = client.read()
        assert not report["available"] and "private" not in str(report)
    with path.open("wb") as stream:
        stream.truncate(16 * 1024 * 1024 + 1)
    assert not client.read()["available"]
    for raw in ("relative.json", str(tmp_path / "state.tfstate"), "//host/plan.json"):
        with pytest.raises(ValueError):
            TerraformConfig.parse({"plan_path": raw})
