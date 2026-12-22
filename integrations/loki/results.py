"""Project bounded stream evidence. Never forward extra labels, metadata or raw errors."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from infrastructure.safety.guardrails import get_guardrail_evaluator
from infrastructure.safety.masking import IdentifierKind, MaskingPolicy, MaskingRules
from infrastructure.safety.terminal_output import strip_terminal_controls

_SENSITIVE = re.compile(
    r"(?i)authorization|cookie|passwd|password|secret|token|api[ _-]?key|private key|\b(?:basic|bearer)\s|://[^/\s@]+@|\b(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{12,}"
)
_LABELS = (
    "cluster",
    "namespace",
    "pod",
    "service",
    "service_name",
    "container",
    "job",
    "app",
    "environment",
)


def _row(
    timestamp: int,
    message: str,
    labels: dict[str, Any],
    metadata: dict[str, Any],
    masker: MaskingRules,
) -> dict[str, Any]:
    safe = strip_terminal_controls(message, keep_whitespace=True)
    if _SENSITIVE.search(safe):
        safe = "[redacted]"
    else:
        safe = re.sub(r"\[E(\d+)\]", r"[external E\1]", safe)
    row: dict[str, Any] = {
        "timestamp": datetime.fromtimestamp(timestamp // 1_000_000_000, UTC)
        .replace(microsecond=(timestamp // 1000) % 1_000_000)
        .isoformat(),
        "message": masker.mask(get_guardrail_evaluator().apply(safe[:512]))[:512],
        "labels": {
            k: labels[k]
            for k in _LABELS
            if isinstance(labels.get(k), str)
            and re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,128}", labels[k])
            and not _SENSITIVE.search(labels[k])
        },
    }
    level = metadata.get("level") or labels.get("level") or metadata.get("detected_level")
    if isinstance(level, str) and level.lower() in (
        "trace",
        "debug",
        "info",
        "warn",
        "warning",
        "error",
        "fatal",
        "critical",
        "panic",
    ):
        row["level"] = level.lower()
    trace = metadata.get("trace_id") or metadata.get("traceID") or labels.get("trace_id")
    if (
        isinstance(trace, str)
        and re.fullmatch(r"[a-fA-F0-9]{16}(?:[a-fA-F0-9]{16})?", trace)
        and int(trace, 16)
    ):
        row["trace_id"] = trace.lower()
    return row


def project(
    body: bytes, selectors: dict[str, str], start: int, end: int, limit: int
) -> dict[str, Any]:
    payload = json.loads(body)
    data = payload.get("data") if isinstance(payload, dict) else None
    if (
        not isinstance(data, dict)
        or payload.get("status") != "success"
        or data.get("resultType") != "streams"
        or not isinstance(data.get("result"), list)
    ):
        raise ValueError
    rows: list[tuple[int, dict[str, Any]]] = []
    partial = bool(payload.get("warnings"))
    mask = MaskingRules(
        MaskingPolicy(enabled=True, kinds=(IdentifierKind.EMAIL, IdentifierKind.IP_ADDRESS))
    )
    for stream in data["result"]:
        labels = stream.get("stream") if isinstance(stream, dict) else None
        if (
            not isinstance(labels, dict)
            or any(labels.get(k) != v for k, v in selectors.items())
            or not isinstance(stream.get("values"), list)
        ):
            raise ValueError
        for item in stream["values"]:
            if (
                not isinstance(item, list)
                or len(item) not in (2, 3)
                or not isinstance(item[0], str)
                or not re.fullmatch(r"[0-9]{1,20}", item[0])
                or not isinstance(item[1], str)
            ):
                raise ValueError
            ns = int(item[0])
            extra = item[2] if len(item) == 3 else {}
            if not start <= ns < end or not isinstance(extra, dict):
                raise ValueError
            if len(rows) >= limit + 1:
                raise ValueError
            partial |= len(item[1]) > 512
            rows.append((ns, _row(ns, item[1], labels, extra, mask)))
    rows.sort(key=lambda pair: pair[0], reverse=True)
    return {
        "available": True,
        "logs": [row for _, row in rows[:limit]],
        "truncated": len(rows) > limit,
        "partial": partial,
    }
