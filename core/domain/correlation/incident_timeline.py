"""UTC event ordering and bounded cross-source joins for an incident."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from core.domain.correlation.event_groups import event_groups
from core.domain.correlation.incident_event import Event, Signal


def event_time(value: object) -> datetime | None:
    """Accept offset-aware timestamps and contemporary epoch seconds, ms, us or ns."""
    try:
        if isinstance(value, str):
            value = value.strip()
            if not value or len(value) > 64:
                return None
            if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
                stamp = datetime.fromisoformat(value.removesuffix(" UTC"))
                return stamp.astimezone(UTC) if stamp.tzinfo is not None else None
            value = float(value) if "." in value else int(value)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value <= 0
        ):
            return None
        digits = len(str(int(value)))
        if digits not in (10, 13, 16, 19):
            return None
        if isinstance(value, float):
            return datetime.fromtimestamp(value / 10 ** (digits - 10), UTC)
        seconds, remainder = divmod(value, 10 ** (digits - 10))
        return datetime.fromtimestamp(seconds, UTC) + timedelta(
            microseconds=int(remainder * 1_000_000 // 10 ** (digits - 10))
        )
    except (ValueError, OverflowError, OSError):
        return None


class IncidentTimeline:
    """Index events within the requested window, retaining both ends of dense series."""

    def __init__(
        self,
        start: datetime,
        end: datetime,
        within_seconds: int = 300,
        *,
        domains: dict[str, str] | None = None,
    ) -> None:
        if start.tzinfo is None or end.tzinfo is None or start > end or within_seconds < 0:
            raise ValueError("Invalid incident window")
        self.start = start
        self.end = end
        self.within = within_seconds
        self.events: list[Event] = []
        self.links: list[dict[str, Any]] = []
        self.outside = 0
        self.omitted = 0
        # None preserves default matching. An explicitly empty mapping isolates every source.
        self._domains = None if domains is None else domains.copy()
        self._index: dict[tuple[str, str, str], list[Event]] = defaultdict(list)

    def add(
        self, evidence: str, source: str, signals: Iterable[Signal], *, partial: bool = False
    ) -> list[dict[str, Any]]:
        """Keep the strongest and closest match per earlier evidence record."""
        candidates = []
        for signal in dict.fromkeys(signals):
            if self.start <= signal.at <= self.end:
                candidates.append(signal)
            else:
                self.outside += 1
        candidates.sort(key=lambda row: row.at)
        if len(candidates) > 20:
            self.omitted += len(candidates) - 20
            candidates = [candidates[i * (len(candidates) - 1) // 19] for i in range(20)]
        best: dict[str, tuple[int, float, dict[str, Any]]] = {}
        domain = "" if self._domains is None else self._domains.get(source)
        for signal in candidates:
            event = Event(f"T{len(self.events) + 1}", evidence, source, signal, partial)
            self.events.append(event)
            if not self.within or domain is None:
                continue
            for kind, value in signal.identifiers():
                key = (domain, kind, value)
                group = self._index[key]
                for other in group:
                    if other.source == source or not signal.compatible(other.signal):
                        continue
                    gap = abs((other.signal.at - signal.at).total_seconds())
                    if gap > self.within:
                        continue
                    rank = ("trace_id", "revision", "pod", "service").index(kind)
                    if other.evidence in best and best[other.evidence][:2] <= (rank, gap):
                        continue
                    first, last = (other, event) if other.signal.at <= signal.at else (event, other)
                    link = {
                        "events": [first.key, last.key],
                        "evidence": [first.evidence, last.evidence],
                        "match": kind,
                        "value": value,
                        "gap_seconds": gap,
                    }
                    best[other.evidence] = (rank, gap, link)
                group.append(event)
        links = [item[2] for item in sorted(best.values(), key=lambda x: x[:2])]
        self.links.extend(links)
        return links

    def groups(self) -> list[dict[str, Any]]:
        """Use the same domain and identifier index as pairwise links."""
        return event_groups(self._index, self.within)

    def report(self) -> dict[str, Any]:
        groups = self.groups()
        return {
            "groups": groups[:8],
            "groups_omitted": max(0, len(groups) - 8),
            "events": [e.public() for e in sorted(self.events, key=lambda e: e.signal.at)],
            "links": self.links.copy(),
            "within_seconds": self.within,
            "domain_restricted": self._domains is not None,
            "outside_window": self.outside,
            "omitted": self.omitted,
        }
