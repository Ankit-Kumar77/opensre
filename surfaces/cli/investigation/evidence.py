"""Collect bounded, redacted observations for one sequential investigation."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from core.tool.execution import (
    BeforeToolCallResult,
    ToolExecutionPatch,
    ToolExecutionRequest,
    ToolExecutionResult,
)
from infrastructure.observability.trace.redaction import redact_sensitive
from infrastructure.safety.guardrails import get_guardrail_evaluator
from infrastructure.safety.terminal_output import strip_terminal_controls
from surfaces.cli.investigation.tools import DIAGNOSTICS

_SECRET = re.compile(
    r"(?i)\b(?:(?:bearer|basic)\s+|(?:password|passwd|api[_-]?key|authorization|secret|token)\s*[:=]\s*(?:(?:bearer|basic)\s+)?)[^\s,;]+"
)


def clean(text: str) -> str:
    """Apply local redaction and the operator's configured guardrails."""
    safe = strip_terminal_controls(text, keep_whitespace=True)
    return get_guardrail_evaluator().apply(_SECRET.sub("[redacted]", safe))


class EvidenceLedger:
    """Keep only observation metadata for the report, never credentials or raw queries."""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []
        self.remaining = 16

    def before(self, request: ToolExecutionRequest) -> BeforeToolCallResult | None:
        if self.remaining <= 0:
            return BeforeToolCallResult(
                blocked=True, reason="Read budget exhausted. Finish the report."
            )
        self.remaining -= 1
        if len(json.dumps(request.arguments)) > 4096:
            return BeforeToolCallResult(blocked=True, reason="Diagnostic arguments too long.")
        return None

    def after(
        self, request: ToolExecutionRequest, result: ToolExecutionResult
    ) -> ToolExecutionPatch:
        # The shared runtime ignores hook exceptions. Fail closed here so a
        # blocked payload can never fall through to the model unfiltered.
        try:
            return self._record(request, result)
        except Exception:
            return self._record(request, ToolExecutionResult(content="", is_error=True))

    def _record(
        self, request: ToolExecutionRequest, result: ToolExecutionResult
    ) -> ToolExecutionPatch:
        name = request.tool_call.name
        raw = result.details
        state = "unavailable"
        payload = ""
        counts: dict[str, int] = {}
        if (
            not result.is_error
            and isinstance(raw, dict)
            and not raw.get("error")
            and raw.get("available", True)
            and raw.get("success", True)
        ):
            fields = DIAGNOSTICS[name].observations
            data = {k: raw[k] for k in fields if isinstance(raw.get(k), (list, dict)) and raw[k]}
            state = "empty"
            if data:
                counts = {k: len(v) for k, v in data.items()}
                for key in ("snapshot_utc", "start", "end", "step"):
                    if key in raw:
                        data[key] = raw[key]
                payload = clean(json.dumps(redact_sensitive(data), default=str, ensure_ascii=False))
                partial = (
                    any(raw.get(k) for k in ("truncated", "partial", "truncation_note"))
                    or len(payload) > 12000
                )
                payload = payload[:12000]
                state = "partial" if partial else "observed"
        record: dict[str, Any] = {
            "counts": counts,
            "id": f"E{len(self.records) + 1}",
            "source": request.source,
            "tool": name,
            "collected_utc": datetime.now(UTC).isoformat(),
            "status": state,
        }
        self.records.append(record)
        content = json.dumps({"record": record, "observations": payload}, ensure_ascii=False)
        return ToolExecutionPatch(content=content, details=record, is_error=state == "unavailable")
