"""Summarize only numeric observations from bounded, sanitized NGINX JSON logs."""

import json
import re
from collections import Counter
from typing import Any


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Ambiguous access log.")
    return data


def _duration(value: object) -> float:
    text = str(value)
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,9})?", text):
        raise ValueError("Invalid time.")
    return float(text)


def _status(value: object) -> str:
    text = str(value)
    if not re.fullmatch(r"[1-5][0-9]{2}", text):
        raise ValueError("Invalid status.")
    return text


def summarize(result: dict[str, Any]) -> dict[str, Any]:
    if not result["available"]:
        return {
            "available": False,
            "error": "NGINX access logs unavailable. Check Loki scope and access.",
        }
    responses: Counter[str] = Counter()
    upstream: Counter[str] = Counter()
    durations = []
    attempts = []
    skipped = incomplete = 0
    for row in result["logs"]:
        try:
            data = json.loads(row["message"], object_pairs_hook=_unique)
            if not isinstance(data, dict):
                raise ValueError
            status = _status(data.get("status"))
            duration = _duration(data.get("request_time"))
        except (ValueError, RecursionError):
            skipped += 1
            continue
        responses[status] += 1
        durations.append(duration)
        # Commas separate retries and colons separate upstream groups.
        try:
            codes = [
                _status(v.strip())
                for v in re.split(r"[,:]", str(data.get("upstream_status", "-")))
                if v.strip() != "-"
            ]
            times = [
                _duration(v.strip())
                for v in re.split(r"[,:]", str(data.get("upstream_response_time", "-")))
                if v.strip() != "-"
            ]
        except ValueError:
            incomplete += 1
            continue
        upstream.update(codes)
        attempts.extend(times)
    summary: dict[str, Any] = {}
    if result["logs"]:
        summary.update(
            sampled_lines=len(result["logs"]),
            skipped_lines=skipped,
            requests=len(durations),
            incomplete_upstream_rows=incomplete,
        )
    if durations:
        summary.update(
            client_status_counts=dict(responses),
            max_request_seconds=max(durations),
            mean_request_seconds=round(sum(durations) / len(durations), 6),
        )
    if upstream:
        summary["upstream_status_counts"] = dict(upstream)
    if attempts:
        summary.update(timed_upstream_attempts=len(attempts), max_upstream_seconds=max(attempts))
    return {
        "available": True,
        "summary": summary,
        "truncated": result["truncated"],
        "partial": bool(result["partial"] or skipped or incomplete),
    }
