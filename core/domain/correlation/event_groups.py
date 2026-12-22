"""Representative groups of mutually compatible observations from distinct sources."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from core.domain.correlation.incident_timeline import Event


def _span(group: list[Event]) -> float:
    return (group[-1].signal.at - group[0].signal.at).total_seconds()


def _representative(events: list[Event], within: int) -> list[Event]:
    """Prefer wider coverage then a shorter span. Never chain through an ambiguous event."""
    if len({e.source for e in events}) < 3:
        return []
    ordered = sorted(events, key=lambda e: (e.signal.at, e.source, e.key))
    best: list[Event] = []
    for i, anchor in enumerate(ordered[:-2]):
        chosen = [anchor]
        sources = {anchor.source}
        for j in range(i + 1, len(ordered)):
            event = ordered[j]
            if (event.signal.at - anchor.signal.at).total_seconds() > within:
                break
            if event.source in sources:
                continue
            if all(event.signal.compatible(item.signal) for item in chosen):
                chosen.append(event)
                sources.add(event.source)
        if len(chosen) >= 3 and (
            len(chosen) > len(best) or (len(chosen) == len(best) and _span(chosen) < _span(best))
        ):
            best = chosen
    return best


def event_groups(
    index: Mapping[tuple[str, str, str], list[Event]], within: int
) -> list[dict[str, Any]]:
    """Summarize a single shared identifier per group using only already-authorized events."""
    if not within:
        return []
    candidates = []
    for (_, kind, value), events in index.items():
        if group := _representative(events, within):
            candidates.append((kind, value, group))
    candidates.sort(
        key=lambda item: (
            ("trace_id", "revision", "pod", "service").index(item[0]),
            -len(item[2]),
            _span(item[2]),
            item[1],
        )
    )
    groups: list[dict[str, Any]] = []
    seen = set()
    for kind, value, group in candidates:
        keys = tuple(event.key for event in group)
        if keys in seen:
            continue
        seen.add(keys)
        groups.append(
            {
                "match": kind,
                "value": value,
                "span_seconds": _span(group),
                "events": list(keys),
                "evidence": [event.evidence for event in group],
                "sources": [event.source for event in group],
                "kinds": [event.signal.kind for event in group],
                "operator_service_evidence": [
                    event.evidence
                    for event in group
                    if kind == "service" and event.signal.configured_service
                ],
                "partial_evidence": [event.evidence for event in group if event.partial],
            }
        )
    return groups
