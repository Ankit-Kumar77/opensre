"""Allowlist plan metadata. Resource addresses and value trees can contain secrets."""

import json
import re
from collections import Counter
from datetime import UTC, datetime
from typing import Any

_ACTIONS = {
    ("no-op",): "no_op",
    ("create",): "create",
    ("update",): "update",
    ("read",): "read",
    ("delete",): "delete",
    ("delete", "create"): "replace_destroy_first",
    ("create", "delete"): "replace_create_first",
    ("forget",): "forget",
    ("create", "forget"): "create_forget",
}
_DESTRUCTIVE = {"delete", "replace_destroy_first", "replace_create_first"}


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate plan field.")
    return obj


def _changes(rows: object) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not isinstance(rows, list):
        raise ValueError("Invalid resource change list.")
    counts: Counter[str] = Counter()
    listed = 0
    priority: list[dict[str, Any]] = []
    other: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or not isinstance(change := row.get("change"), dict):
            raise ValueError("Invalid resource change.")
        actions = change.get("actions")
        if (
            not isinstance(actions, list)
            or not actions
            or not all(isinstance(a, str) for a in actions)
        ):
            raise ValueError("Invalid action sequence.")
        action = _ACTIONS.get(tuple(actions), "unknown")
        counts[action] += 1
        moved = "previous_address" in row
        imported = change.get("importing") is not None
        if action == "no_op" and not moved and not imported:
            continue
        listed += 1
        if moved:
            counts["moved"] += 1
        if imported:
            counts["imported"] += 1
        bucket = priority if action in _DESTRUCTIVE or "delete" in actions else other
        if len(bucket) >= 20:
            continue
        kind = row.get("type")
        entry: dict[str, Any] = {
            "index": index,
            "action": action,
            "resource_type": kind
            if isinstance(kind, str) and re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]{0,95}", kind)
            else "unknown",
        }
        if moved:
            entry["moved"] = True
        if imported:
            entry["imported"] = True
        if action == "unknown" and "delete" in actions:
            entry["includes_delete"] = True
        bucket.append(entry)
    return {"rows": len(rows), "selected": listed, "counts": dict(counts)}, (priority + other)[:20]


def project(body: bytes, service: str) -> dict[str, Any]:
    plan = json.loads(body.decode("utf-8-sig"), object_pairs_hook=_unique)
    if (
        not isinstance(plan, dict)
        or not isinstance(plan.get("format_version"), str)
        or not re.fullmatch(r"1\.[0-9]+", plan["format_version"])
        or "values" in plan
    ):
        raise ValueError("Expected a version 1 Terraform plan export.")
    if "resource_changes" not in plan and not (
        isinstance(plan.get("configuration"), dict) and isinstance(plan.get("planned_values"), dict)
    ):
        raise ValueError("Missing plan evidence.")
    proposed, changes = _changes(plan.get("resource_changes", []))
    drift, observed = _changes(plan.get("resource_drift", []))
    counts = proposed["counts"]
    summary: dict[str, Any] = {
        "proposed": proposed,
        "destructive_proposals": sum(counts.get(a, 0) for a in _DESTRUCTIVE),
        "reported_drift": drift,
        "drift_section_present": "resource_drift" in plan,
        "application_confirmed": False,
    }
    for flag in ("complete", "errored", "applyable"):
        if flag in plan:
            if type(plan[flag]) is not bool:
                raise ValueError("Invalid plan flags.")
            summary[flag] = plan[flag]
    deferred = plan.get("deferred_changes", [])
    if not isinstance(deferred, list):
        raise ValueError("Invalid deferred changes.")
    summary["deferred_count"] = len(deferred)
    partial = bool(
        deferred
        or plan.get("errored")
        or plan.get("complete") is False
        or counts.get("unknown")
        or drift["counts"].get("unknown")
    )
    if service:
        summary["service"] = service
    if "timestamp" in plan:
        stamp = plan["timestamp"]
        if not isinstance(stamp, str) or not re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)", stamp
        ):
            raise ValueError("Invalid plan timestamp.")
        summary["planned_at"] = datetime.fromisoformat(stamp).astimezone(UTC).isoformat()
    return {
        "terraform_plan": summary,
        "proposals": changes,
        "drift": observed,
        "partial": partial,
        "truncated": proposed["selected"] > 20 or drift["selected"] > 20,
    }
