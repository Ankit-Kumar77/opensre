"""Project only timestamped, structured fields from the redacted diagnostic payload."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

from core.domain.correlation.incident_event import Signal
from core.domain.correlation.incident_timeline import event_time

Row = dict[str, Any]


def _mapping(value: object) -> Row:
    return value if isinstance(value, dict) else {}


def _rows(data: Row, field: str) -> Iterator[Row]:
    items = data.get(field)
    if isinstance(items, list):
        yield from (item for item in items if isinstance(item, dict))


def _identifier(*values: object) -> str:
    for value in values:
        if (
            isinstance(value, str)
            and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,127}", value)
            and value.lower() not in {"unknown", "none", "null", "redacted", "undefined"}
        ):
            return value
    return ""


def _hex(value: object, lengths: tuple[int, ...]) -> str:
    if (
        isinstance(value, str)
        and len(value) in lengths
        and re.fullmatch("[a-fA-F0-9]+", value)
        and int(value, 16)
    ):
        return value.lower()
    return ""


def _dimensions(row: Row) -> dict[str, str]:
    labels = _mapping(row.get("labels"))
    k8s = _mapping(row.get("kubernetes"))
    return {
        "environment": _identifier(
            row.get("environment"),
            labels.get("environment"),
            labels.get("env"),
            row.get("deployment.environment.name"),
        ),
        "service": _identifier(
            row.get("service"),
            _mapping(row.get("service")).get("name"),
            row.get("service.name"),
            row.get("service_name"),
            row.get("root_service_name"),
            row.get("root_service"),
            labels.get("service"),
            labels.get("service_name"),
        ),
        "pod": _identifier(
            row.get("pod"),
            labels.get("pod"),
            row.get("kubernetes.pod.name"),
            _mapping(k8s.get("pod")).get("name"),
            k8s.get("pod_name"),
        ),
        "namespace": _identifier(
            row.get("namespace"),
            labels.get("namespace"),
            row.get("kubernetes.namespace"),
            k8s.get("namespace"),
        ),
        "cluster": _identifier(
            row.get("cluster"),
            labels.get("cluster"),
            labels.get("cluster_name"),
            row.get("kubernetes.cluster.name"),
            _mapping(k8s.get("cluster")).get("name"),
        ),
        "trace_id": _hex(
            row.get("trace_id")
            or row.get("trace.id")
            or _mapping(row.get("trace")).get("id")
            or labels.get("trace_id"),
            (16, 32),
        ),
    }


def _observations(data: Row) -> Iterator[tuple[str, object, object, dict[str, str]]]:
    for field in ("logs", "error_logs"):
        for row in _rows(data, field):
            yield "log", row.get("timestamp"), row.get("level"), _dimensions(row)
    for field, kind in (("traces", "trace_start"), ("spans", "span_start")):
        for row in _rows(data, field):
            yield kind, row.get("start_time_unix_nano"), "", _dimensions(row)
    for row in _rows(data, "alerts"):
        yield (
            "alert_start",
            row.get("starts_at"),
            _mapping(row.get("labels")).get("alertname"),
            _dimensions(row),
        )
    for row in _rows(data, "samples"):
        dimensions = {} if row.get("ambiguous_environment") else _dimensions(row)
        yield "metric", row.get("unix_seconds"), row.get("metric"), dimensions
    for row in _rows(data, "metrics"):
        point = row.get("value")
        metric = _mapping(row.get("metric"))
        if metric and isinstance(point, list) and len(point) == 2:
            yield "metric", point[0], metric.get("__name__"), _dimensions({"labels": metric})
    for row in _rows(data, "annotations"):
        yield "annotation", row.get("time"), "", {}
    for row in _rows(data, "events"):
        obj = _mapping(row.get("involved_object"))
        dims = {"namespace": _identifier(obj.get("namespace"), row.get("namespace"))}
        if obj.get("kind") in ("Pod", "Service"):
            dims[obj["kind"].lower()] = _identifier(obj.get("name"))
        yield (
            "kubernetes_event",
            row.get("last_timestamp") or row.get("first_timestamp"),
            row.get("reason"),
            dims,
        )
    for row in _rows(data, "pods"):
        dims = _dimensions(row)
        dims["pod"] = _identifier(row.get("name"))
        yield "pod_created", row.get("creation_timestamp"), "", dims
        for container in _rows(row, "containers"):
            term = _mapping(container.get("previous_termination"))
            yield "container_exit", term.get("finished_at"), term.get("reason"), dims
    alarm = _mapping(data.get("aws_alarm"))
    if alarm.get("transition_utc"):
        yield "alarm_transition", alarm["transition_utc"], alarm.get("state"), _dimensions(alarm)
    for item in _rows(data, "aws_activity"):
        yield "cloudtrail_attempt", item.get("at"), item.get("action"), _dimensions(item)
    plan = _mapping(data.get("terraform_plan"))
    if plan.get("planned_at"):
        yield (
            "terraform_plan",
            plan["planned_at"],
            "proposal",
            {"service": _identifier(plan.get("service"))},
        )
    for row in _rows(data, "commits"):
        yield "commit", row.get("committer_date"), "", {"revision": _hex(row.get("sha"), (40, 64))}
    for row in _rows(data, "recent_history"):
        app = _mapping(data.get("application"))
        dims = {
            "namespace": _identifier(app.get("destination_namespace")),
            "revision": _hex(row.get("revision"), (40, 64)),
        }
        yield (
            "deployment" if row.get("deployedAt") else "deployment_start",
            row.get("deployedAt") or row.get("deployStartedAt"),
            app.get("name"),
            dims,
        )
    for field in ("history", "releases"):
        for row in _rows(data, field):
            yield (
                "release_updated",
                row.get("updated"),
                row.get("name") or data.get("release"),
                {"namespace": _identifier(row.get("namespace"), data.get("namespace"))},
            )
    for row in _rows(data, "builds"):
        yield "build", row.get("timestamp"), row.get("status"), {}


def signals(payload: str) -> list[Signal]:
    """Ignore free text, missing event times and guardrail replacements."""
    try:
        data = _mapping(json.loads(payload))
    except (ValueError, RecursionError):
        return []
    return [
        Signal(
            at,
            kind,
            _identifier(detail),
            configured_service=bool(dims.get("service"))
            and kind in {"alarm_transition", "cloudtrail_attempt", "terraform_plan"},
            **dims,
        )
        for kind, value, detail, dims in _observations(data)
        if (at := event_time(value)) is not None
    ]
