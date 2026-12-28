"""Collect bounded, redacted observations for one investigation."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from hashlib import sha256
from threading import Lock
from time import monotonic
from typing import Any

from core.domain.correlation.incident_timeline import IncidentTimeline
from core.llm.types import ToolCall
from core.tool import (
    BeforeToolCallResult,
    ToolExecutionPatch,
    ToolExecutionRequest,
    ToolExecutionResult,
)
from infrastructure.observability.trace.redaction import redact_sensitive
from infrastructure.safety.guardrails import get_guardrail_evaluator
from infrastructure.safety.terminal_output import strip_terminal_controls
from surfaces.cli.investigation.dependencies import DependencyMap
from surfaces.cli.investigation.kubernetes_dependencies import project_ingresses
from surfaces.cli.investigation.limits import RunLimits
from surfaces.cli.investigation.signals import signals
from surfaces.cli.investigation.tools import DIAGNOSTICS, Diagnostic
from surfaces.cli.investigation.trace_dependencies import project_span, project_traces

_SECRET = re.compile(
    r"(?i)\b(?:(?:bearer|basic)\s+|(?:password|passwd|api[_-]?key|authorization|secret|token)\s*[:=]\s*(?:(?:bearer|basic)\s+)?)[^\s,;]+"
)


_CREDENTIALS = re.compile(
    r"""(?ix)
    -----BEGIN\s+[\w ]*PRIVATE\s+KEY-----.*?(?:-----END\s+[\w ]*PRIVATE\s+KEY-----|\Z)
    |\b[a-z][a-z0-9+.-]*://[^/\s@]+@[^\s]+
    |\b(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{12,}
    |["']?[\w.-]{0,96}(?:password|passwd|api[_-]?key|secret|token|authorization|cookie)["']?\s*[:=]\s*(?:"[^"\n]*"|'[^'\n]*'|(?:bearer\s+|basic\s+)?[^\s,;]+)
    """,
    re.DOTALL,
)


def clean(text: str) -> str:
    """Apply local redaction and the operator's configured guardrails."""
    safe = _CREDENTIALS.sub("[redacted]", strip_terminal_controls(text, keep_whitespace=True))
    return get_guardrail_evaluator().apply(_SECRET.sub("[redacted]", safe))


def _observations(
    policy: Diagnostic, raw: dict[str, Any], mapping: bool = False
) -> tuple[dict[str, Any], bool]:
    """Limit result sizes and expose only selected columns from rich API records."""
    data: dict[str, Any] = {}
    partial = False
    for key in policy.observations:
        value = raw.get(key)
        if not isinstance(value, (list, dict)) or not value:
            continue
        columns = policy.columns.get(key)
        if isinstance(value, list):
            if len(value) > 100:
                partial = True
                value = value[:100]
            if key == "ingresses":
                value, trimmed = project_ingresses(value)
                partial = partial or trimmed
            elif key == "spans":
                value = [project_span(row, mapping) for row in value if isinstance(row, dict)]
                value = [row for row in value if row]
            elif key == "traces":
                value, trimmed = project_traces(value, mapping)
                partial = partial or trimmed
            elif columns:
                value = [
                    {
                        k: row[k]
                        for k in columns
                        if k in row and isinstance(row[k], (str, int, float, bool))
                    }
                    for row in value
                    if isinstance(row, dict)
                ]
                value = [row for row in value if row]
        elif key == "ingresses":
            continue
        elif columns:
            value = {
                k: value[k]
                for k in columns
                if k in value and isinstance(value[k], (str, int, float, bool))
            }
        if value:
            data[key] = value
    return data, partial


def _filter_values(value: Any) -> Any:
    if isinstance(value, dict):
        return {clean(k): _filter_values(v) for k, v in value.items() if isinstance(k, str)}
    if isinstance(value, list):
        return [_filter_values(row) for row in value]
    return clean(value) if isinstance(value, str) else value


def _payload(data: dict[str, Any]) -> tuple[str, bool]:
    """Keep complete rows for correlation when a result exceeds the text budget."""
    safe = _filter_values(redact_sensitive(data))
    shortened = False
    while True:
        payload = json.dumps(safe, default=str, ensure_ascii=False, allow_nan=False)
        if len(payload) <= 12000:
            return payload, shortened
        rows = [value for value in safe.values() if isinstance(value, list) and len(value) > 1]
        if not rows:
            return payload[:12000], True
        for values in rows:
            del values[(len(values) + 1) // 2 :]
        shortened = True


ConfirmRead = Callable[[str, str, str], bool]


class EvidenceLedger:
    """Keep only observation metadata for the report, never credentials or raw queries."""

    def __init__(
        self,
        max_reads: int = 16,
        sources: dict[str, str] | None = None,
        confirm: ConfirmRead | None = None,
        timeline: IncidentTimeline | None = None,
        dependencies: DependencyMap | None = None,
        authorized: Callable[[], bool] | None = None,
        limits: RunLimits | None = None,
    ) -> None:
        self.limits = limits
        self._lock = Lock()
        self.timeline = timeline
        self.dependencies = dependencies
        self.sources = sources
        self.confirm = confirm
        self.authorized = authorized
        self._started: dict[str, float] = {}
        self.denied: list[dict[str, str]] = []
        self._refused: set[tuple[str, str, bytes]] = set()
        self.denial_replays = 0
        self._seen: set[int] = set()
        self.repeated: set[str] = set()
        self.records: list[dict[str, Any]] = []
        self.remaining = max_reads

    def allow_parallel_batch(self, calls: Sequence[ToolCall]) -> bool:
        """Allow at most two independent reads with unambiguous timers and enough budget."""
        if self.confirm or not self.sources or len(calls) != 2 or self.remaining < 2:
            return False
        left, right = calls
        return (
            left.id != right.id
            and left.name in self.sources
            and right.name in self.sources
            and self.sources[left.name] != self.sources[right.name]
        )

    def before(self, request: ToolExecutionRequest) -> BeforeToolCallResult | None:
        with self._lock:
            return self._reserve(request)

    def _reserve(self, request: ToolExecutionRequest) -> BeforeToolCallResult | None:
        if self.sources is not None and request.tool_call.name not in self.sources:
            return BeforeToolCallResult(blocked=True, reason="Tool outside investigation scope.")
        if self.remaining <= 0:
            return BeforeToolCallResult(
                blocked=True, reason="Read budget exhausted. Finish the report."
            )
        arguments = json.dumps(request.arguments, sort_keys=True)
        if len(arguments) > 4096:
            return BeforeToolCallResult(blocked=True, reason="Diagnostic arguments too long.")
        name = request.tool_call.name
        source = self.sources[name] if self.sources is not None else request.source
        if self.limits:
            if self.limits.expired():
                return BeforeToolCallResult(
                    blocked=True, terminate=True, reason="Investigation deadline reached."
                )
            if self.limits.blocked(source):
                return BeforeToolCallResult(
                    blocked=True,
                    reason="Source unavailable for this run. Use other permitted sources.",
                )
        # A denial consumes one decision slot. A replay cannot spend a second
        # slot or trigger another prompt for the same read in this investigation.
        identity = (source, name, sha256(arguments.encode()).digest())
        if identity in self._refused:
            self.denial_replays += 1
            return BeforeToolCallResult(
                blocked=True, reason="Read already denied. Do not retry. Report the limitation."
            )
        self.remaining -= 1
        if self.confirm is not None:
            try:
                approved = self.confirm(
                    source, name, json.dumps(_filter_values(request.arguments), sort_keys=True)
                )
            except Exception:
                approved = False
            if approved is not True:
                self._refused.add(identity)
                self.denied.append({"tool": name, "source": source})
                return BeforeToolCallResult(
                    blocked=True, reason="Operator denied this read. Do not retry it."
                )
        if self.authorized is not None and not self.authorized():
            self.denied.append({"tool": name, "source": source})
            return BeforeToolCallResult(
                blocked=True, terminate=True, reason="Policy changed. Stop the investigation."
            )
        if self.limits and self.limits.expired():
            return BeforeToolCallResult(
                blocked=True, terminate=True, reason="Investigation deadline reached."
            )
        self._started[request.tool_call.id] = monotonic()
        return None

    def after(
        self, request: ToolExecutionRequest, result: ToolExecutionResult
    ) -> ToolExecutionPatch:
        with self._lock:
            return self._finish(request, result)

    def _finish(
        self, request: ToolExecutionRequest, result: ToolExecutionResult
    ) -> ToolExecutionPatch:
        # The shared runtime ignores hook exceptions. Fail closed here so a
        # blocked payload can never fall through to the model unfiltered.
        try:
            if self.authorized is not None and not self.authorized():
                return self._record(request, ToolExecutionResult(content="", is_error=True))
            return self._record(request, result)
        except Exception:
            try:
                return self._record(request, ToolExecutionResult(content="", is_error=True))
            except Exception:
                return ToolExecutionPatch(
                    content="Diagnostic unavailable.", details={}, is_error=True
                )

    def _record(
        self, request: ToolExecutionRequest, result: ToolExecutionResult
    ) -> ToolExecutionPatch:
        name = request.tool_call.name
        elapsed = max(0.0, monotonic() - self._started.pop(request.tool_call.id, monotonic()))
        late = self.limits is not None and (
            self.limits.expired()
            or (self.limits.read_seconds is not None and elapsed >= self.limits.read_seconds)
        )
        raw = None if late else result.details
        state = "unavailable"
        payload = ""
        counts: dict[str, int] = {}
        if (
            not result.is_error
            and isinstance(raw, dict)
            and not raw.get("error")
            and not raw.get("cancelled")
            and raw.get("ok", True)
            and raw.get("available", True)
            and raw.get("success", True)
        ):
            policy = DIAGNOSTICS[name]
            data, capped = _observations(policy, raw, self.dependencies is not None)
            state = "empty"
            if data:
                counts = {k: len(v) for k, v in data.items()}
                for key in ("snapshot_utc", "start", "end", "step", *policy.context):
                    if key in raw:
                        data[key] = raw[key]
                payload, shortened = _payload(data)
                partial = (
                    capped
                    or any(raw.get(k) for k in ("truncated", "partial", "truncation_note"))
                    or shortened
                )
                state = "partial" if partial else "observed"
        record: dict[str, Any] = {
            "duration_ms": round(elapsed * 1000),
            "counts": counts,
            "id": f"E{len(self.records) + 1}",
            "source": self.sources[name] if self.sources is not None else request.source,
            "tool": name,
            "collected_utc": datetime.now(UTC).isoformat(),
            "status": state,
        }
        if late:
            record["timed_out"] = True
        period = request.arguments.get("_history_period")
        if period in ("day", "week"):
            record["timing"] = "baseline"
        # A replay of an observed request cannot serve as independent corroboration.
        if state in {"observed", "partial"}:
            signature = hash((name, json.dumps(request.arguments, sort_keys=True)))
            if signature in self._seen:
                self.repeated.add(record["id"])
            self._seen.add(signature)
        # A tool cannot manufacture an evidence ID in a log or annotation.
        payload = re.sub(r"\[E(\d+)\]", r"[external E\1]", payload)
        message: dict[str, Any] = {"record": record, "observations": payload}
        if (
            self.timeline is not None
            and state in {"observed", "partial"}
            and record.get("timing") != "baseline"
        ):
            if record["id"] in self.repeated:
                record["timing"] = "repeat"
            else:
                observed = signals(payload)
                before = len(self.timeline.events)
                links = self.timeline.add(
                    record["id"], record["source"], observed, partial=state == "partial"
                )
                record["event_count"] = len(self.timeline.events) - before
                record["timing"] = (
                    "event"
                    if record["event_count"]
                    else "outside_window"
                    if observed
                    else "no_event_time"
                )
                if links:
                    message["related"] = links[:3]
                    if len({event.source for event in self.timeline.events}) >= 3:
                        groups = [
                            group
                            for group in self.timeline.groups()
                            if record["id"] in group["evidence"]
                        ]
                        if groups:
                            message["cross_source_groups"] = groups[:2]
        if (
            self.dependencies is not None
            and state in {"observed", "partial"}
            and record["id"] not in self.repeated
        ):
            edges = self.dependencies.observe(record, payload)
            if edges:
                message["dependencies"] = edges
                if peers := self.dependencies.readiness():
                    message["readiness"] = [
                        {
                            "service": group["service"],
                            "snapshot": group["snapshot"],
                            "ready_count": len(group["ready"]),
                            "not_ready_count": len(group["not_ready"]),
                            "unknown_count": len(group["unknown"]),
                            "possible_ingresses": group["possible_ingresses"][:2],
                            "possible_callers": group["possible_callers"][:2],
                        }
                        for group in peers[:3]
                    ]
        if self.limits:
            self.limits.observe(record["source"], state)
        self.records.append(record)
        content = json.dumps(message, ensure_ascii=False)
        return ToolExecutionPatch(content=content, details=record, is_error=state == "unavailable")
