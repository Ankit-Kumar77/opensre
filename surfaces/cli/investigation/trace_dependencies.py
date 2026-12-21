"""Direct calls and backend types from timestamped OpenTelemetry spans."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from core.domain.correlation.dependency_graph import DependencyGraph, identifier, resource
from core.domain.correlation.incident_timeline import event_time

_SPAN_FIELDS = (
    "name",
    "start_time_unix_nano",
    "span_id",
    "parent_span_id",
    "trace_id",
    "service_name",
    "duration_ms",
    "status_code",
    "kind",
)
_DATABASES = frozenset(
    {
        "postgresql",
        "mysql",
        "mariadb",
        "mongodb",
        "redis",
        "cassandra",
        "elasticsearch",
        "aerospike",
        "yugabytedb",
        "clickhouse",
        "oracle",
        "mssql",
        "dynamodb",
        "sqlite",
    }
)
_MESSAGING = frozenset(
    {"kafka", "rabbitmq", "nats", "pulsar", "aws_sqs", "gcp_pubsub", "activemq", "redis"}
)


def project_span(row: dict[str, Any], enabled: bool) -> dict[str, Any]:
    """Allow only known system types. Never pass span attributes or connection strings."""
    result = {key: row[key] for key in _SPAN_FIELDS if isinstance(row.get(key), (str, int, float))}
    attrs = row.get("attributes")
    if enabled and isinstance(attrs, dict):
        db = attrs.get("db.system.name") or attrs.get("db.system")
        if isinstance(db, str) and db in _DATABASES:
            result["database_type"] = db
        broker = attrs.get("messaging.system")
        if isinstance(broker, str) and broker in _MESSAGING:
            result["messaging_type"] = broker
    return result


def _key(value: object) -> str:
    if isinstance(value, str) and re.fullmatch("[A-Fa-f0-9]{16}", value) and int(value, 16):
        return value.lower()
    return ""


def _kind(span: dict[str, Any]) -> str:
    value = str(span.get("kind", "")).upper().removeprefix("SPAN_KIND_")
    return {"2": "SERVER", "3": "CLIENT", "4": "PRODUCER", "5": "CONSUMER"}.get(value, value)


def trace_edges(
    graph: DependencyGraph,
    source: str,
    evidence: str,
    spans: object,
    start: datetime,
    end: datetime,
) -> None:
    """Resolve a parent only within its trace, source and read, rejecting ambiguous IDs."""
    if not isinstance(spans, list):
        return
    indexed: dict[tuple[str, str], dict[str, Any] | None] = {}
    for row in spans:
        if not isinstance(row, dict):
            continue
        trace = row.get("trace_id")
        span = _key(row.get("span_id"))
        if (
            not span
            or not isinstance(trace, str)
            or not re.fullmatch(r"[a-fA-F0-9]{16}(?:[a-fA-F0-9]{16})?", trace)
            or not int(trace, 16)
        ):
            continue
        key = (trace.lower(), span)
        at = event_time(row.get("start_time_unix_nano"))
        indexed[key] = row if key not in indexed and at and start <= at <= end else None
    for (trace, _), child in indexed.items():
        if not child:
            continue
        name = identifier(child.get("service_name"))
        node = resource(source, "-", "service", name)
        kind = _kind(child)
        if kind == "CLIENT" and child.get("database_type") in _DATABASES:
            graph.connect(
                node,
                "uses_type",
                resource(source, name, "database_type", child["database_type"]),
                evidence,
            )
        if kind in ("PRODUCER", "CONSUMER") and child.get("messaging_type") in _MESSAGING:
            graph.connect(
                node,
                "uses_type",
                resource(source, name, "messaging_type", child["messaging_type"]),
                evidence,
            )
        parent = indexed.get((trace, _key(child.get("parent_span_id"))))
        if not parent:
            continue
        relation = {("CLIENT", "SERVER"): "calls", ("PRODUCER", "CONSUMER"): "sends_to"}.get(
            (_kind(parent), kind)
        )
        if relation:
            graph.connect(
                resource(source, "-", "service", parent.get("service_name")),
                relation,
                node,
                evidence,
            )


def project_traces(rows: list[Any], enabled: bool) -> tuple[list[dict[str, Any]], bool]:
    """Apply the same span projection to nested and standalone trace results."""
    result = []
    partial = False
    for trace in rows:
        if not isinstance(trace, dict):
            continue
        item: dict[str, Any] = {
            k: v
            for k, v in trace.items()
            if k
            in {
                "trace_id",
                "root_service",
                "root_service_name",
                "root_trace_name",
                "start_time_unix_nano",
                "duration_ms",
                "span_count",
                "matched_spans",
                "span_count_total",
            }
            and isinstance(v, (str, bool, int, float))
        }
        spans = trace.get("spans")
        if isinstance(spans, list):
            item["spans"] = [
                project_span(row, enabled) for row in spans[:24] if isinstance(row, dict)
            ]
            partial = partial or len(spans) > 24 or bool(trace.get("span_count_total"))
        if item:
            result.append(item)
    return result, partial
