"""Execute explicitly requested VictoriaMetrics windows through the scoped tool and ledger."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from core import execute_tool_calls
from core.domain.correlation.incident_timeline import event_time
from core.domain.correlation.metric_history import Series, compare
from core.llm.types import ToolCall
from core.tool import (
    BeforeToolCallResult,
    RegisteredTool,
    ToolExecutionHooks,
    ToolExecutionPatch,
    ToolExecutionRequest,
    ToolExecutionResult,
)
from integrations.victoriametrics import RangeWindow
from surfaces.cli.investigation.evidence import EvidenceLedger
from surfaces.cli.investigation.scope import HistoryOptions, Scope, ScopeError


def prepare(
    options: HistoryOptions, scope: Scope, end: datetime, minutes: int
) -> RegisteredTool | None:
    if options == HistoryOptions():
        return None
    if not scope.policy.history_enabled:
        raise ScopeError("Explicit historical analysis is disabled by investigation.toml.")
    if not options.query.strip() or len(options.query) > 2048:
        raise ScopeError("Provide one --history-query of 1 to 2048 characters.")
    if minutes < 5 or options.memory and minutes < 8:
        raise ScopeError("Use at least 5 minutes for history and 8 for memory checks.")
    if len(options.compare) != len(set(options.compare)) or set(options.compare) - set(
        scope.policy.history_periods
    ):
        raise ScopeError("Use each permitted --compare period at most once. Check --list-sources.")
    if 1 + len(options.compare) > scope.reads:
        raise ScopeError("History requires one read for the current window and one per comparison.")
    if options.capacity_limit is not None and not 0 < options.capacity_limit <= 1e100:
        raise ScopeError("Provide a positive, finite --capacity-limit in the metric's units.")
    if options.slo_target is not None and (
        not 0 < options.slo_target < 100 or options.memory or options.capacity_limit is not None
    ):
        raise ScopeError(
            "Use an SLO percentage strictly between 0 and 100 without memory or capacity options."
        )
    if options.change_at is not None:
        at = event_time(options.change_at)
        if not at or not end - timedelta(minutes=minutes) < at < end:
            raise ScopeError(
                "Provide --change-at as a timestamp with an offset inside the current window."
            )
    tool = next((t for t in scope.tools if t.name == "victoriametrics_query_range"), None)
    if not tool:
        raise ScopeError(
            "History needs a permitted VictoriaMetrics source and victoriametrics_query_range."
        )
    return tool


def _read(
    tool: RegisteredTool,
    scope: Scope,
    ledger: EvidenceLedger,
    query: str,
    period: str,
    window: RangeWindow,
    minutes: int,
) -> tuple[dict[str, Any], Series | None]:
    start = window.end - minutes * 60
    info: dict[str, Any] = {
        "period": period,
        "start_utc": datetime.fromtimestamp(start, UTC).isoformat(),
        "end_utc": datetime.fromtimestamp(window.end, UTC).isoformat(),
    }

    def extract(sources: dict[str, dict]) -> dict[str, Any]:
        return {**tool.extract_params(sources), "history_window": window}

    def before(request: ToolExecutionRequest) -> BeforeToolCallResult | None:
        return ledger.before(replace(request, arguments={**request.arguments, **info}))

    def after(request: ToolExecutionRequest, result: ToolExecutionResult) -> ToolExecutionPatch:
        if period != "current":
            request = replace(request, arguments={**request.arguments, "_history_period": period})
        return ledger.after(request, result)

    count = len(ledger.records)
    denied = len(ledger.denied)
    result = execute_tool_calls(
        [ToolCall(f"history-{period}", tool.name, {"query": query})],
        [replace(tool, extract_params=extract)],
        scope.configs,
        hooks=ToolExecutionHooks(before_tool_call=before, after_tool_call=after),
    )[0]
    if len(ledger.records) == count:
        info["status"] = "denied" if len(ledger.denied) > denied else "blocked"
        return info, None
    record = ledger.records[-1]
    info.update(evidence=record["id"], status=record["status"])
    if record["status"] != "observed":
        return info, None
    if window.count != 1:
        info["status"] = "multiple_series"
        return info, None
    # Analyze precisely the bounded, redacted observation string emitted by the ledger.
    try:
        payload = json.loads(json.loads(result.content)["observations"])
        step = max(60, minutes * 2)
        series = Series.from_samples(payload["samples"], start, window.end, step)
    except (TypeError, ValueError, KeyError, RecursionError, OverflowError):
        info["status"] = "incomplete_grid"
        return info, None
    info["step_seconds"] = step
    return info, series


def _baselines(
    options: HistoryOptions,
    scope: Scope,
    tool: RegisteredTool,
    ledger: EvidenceLedger,
    end: int,
    minutes: int,
) -> list[tuple[int, RangeWindow, dict[str, Any], Series | None]]:
    """Run two independent baselines only after current data and scope have passed validation."""
    periods = options.compare
    parallel = scope.policy.parallel_history and len(periods) == 2 and not scope.confirm_reads
    if ledger.remaining < len(periods):
        raise ScopeError("Insufficient budget for baseline reads.")

    def collect(
        period: str, local: EvidenceLedger
    ) -> tuple[int, RangeWindow, dict[str, Any], Series | None]:
        offset = {"day": 86400, "week": 604800}[period]
        window = RangeWindow(end - offset)
        info, series = _read(tool, scope, local, options.query, period, window, minutes)
        return offset, window, info, series

    if not parallel:
        return [collect(period, ledger) for period in periods]
    # A worker has one reserved read and no shared timeline, ID allocator or confirmation UI.
    ledger.remaining -= len(periods)
    workers = [
        EvidenceLedger(1, ledger.sources, authorized=ledger.authorized, limits=ledger.limits)
        for _ in periods
    ]
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="history") as pool:
        futures = [
            pool.submit(copy_context().run, collect, period, worker)
            for period, worker in zip(periods, workers, strict=True)
        ]
        results = [future.result() for future in futures]
    for worker, (_, _, info, _) in zip(workers, results, strict=True):
        # Return reservations that never reached approval or dispatch.
        ledger.remaining += worker.remaining
        for record in worker.records:
            key = f"E{len(ledger.records) + 1}"
            info["evidence"] = key
            ledger.records.append({**record, "id": key})
    return results


def _agreement(comparisons: list[dict[str, Any]]) -> dict[str, Any]:
    """Require both approved, matching windows and measure only their common tail."""
    if any("excursions" not in item for item in comparisons):
        return {"status": "insufficient"}
    tails = [item["excursions"]["at_end"] for item in comparisons]
    directions = {tail["direction"] if tail else "within_band" for tail in tails}
    if len(directions) > 1:
        return {"status": "mixed"}
    if not tails[0]:
        return {"status": "within_both_bands"}
    return {
        "status": "sustained" if all(tail["sustained"] for tail in tails) else "short",
        "direction": tails[0]["direction"],
        "samples": min(tail["samples"] for tail in tails),
        "span_seconds": min(tail["span_seconds"] for tail in tails),
    }


def analyze(
    options: HistoryOptions,
    scope: Scope,
    tool: RegisteredTool,
    ledger: EvidenceLedger,
    end: datetime,
    minutes: int,
) -> dict[str, Any]:
    window = RangeWindow(int(end.timestamp()))
    current, series = _read(tool, scope, ledger, options.query, "current", window, minutes)
    comparisons: list[dict[str, Any]] = []
    result: dict[str, Any] = {
        "source": scope.names["victoriametrics"],
        "status": "insufficient",
        "current": current,
        "comparisons": comparisons,
    }
    if series is None:
        return result
    change = event_time(options.change_at)
    if (options.memory or options.capacity_limit is not None) and min(series.values) < 0:
        current["status"] = "invalid_usage"
        return result
    try:
        summary = series.summary(
            memory=options.memory,
            limit=options.capacity_limit,
            change_at=change.timestamp() if change else None,
            slo=options.slo_target,
        )
    except ValueError:
        current["status"] = "invalid_sli"
        return result
    if change:
        summary["change"]["at_utc"] = change.isoformat()
    current.update(summary)
    result["status"] = "analyzed"
    for offset, prior, info, baseline in _baselines(
        options, scope, tool, ledger, window.end, minutes
    ):
        comparisons.append(info)
        if baseline is not None and not prior.matches(window):
            info["status"] = "different_series"
        elif (
            baseline is not None
            and options.slo_target is not None
            and not all(0 <= v <= 1 for v in baseline.values)
        ):
            info["status"] = "invalid_sli"
        elif (
            baseline is not None
            and (options.memory or options.capacity_limit is not None)
            and min(baseline.values) < 0
        ):
            info["status"] = "invalid_usage"
        elif baseline is not None:
            info.update(compare(series, baseline, offset))
            info["baseline"] = baseline.summary(memory=options.memory, slo=options.slo_target)
            continue
        result["status"] = "partial"
    if len(comparisons) == 2:
        result["baseline_agreement"] = _agreement(comparisons)
    return result
