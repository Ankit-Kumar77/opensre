"""Reduce an Alertmanager delivery to bounded, non-instructional episode metadata."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime

_DIMENSIONS = ("alertname", "cluster", "environment", "namespace", "service", "job", "severity")
_IDENTIFIER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,79}")


class InvalidNotification(ValueError):
    """The delivery cannot safely be interpreted as a complete alert batch."""


def filters(values: tuple[str, ...]) -> dict[str, str]:
    """Require explicit, unambiguous, exact matches on supported dimensions."""
    result: dict[str, str] = {}
    for value in values:
        key, _, expected = value.partition("=")
        if key not in _DIMENSIONS or key in result or not _IDENTIFIER.fullmatch(expected):
            raise ValueError(
                "Use one KEY=VALUE per filter. Allowed keys include " + ", ".join(_DIMENSIONS) + "."
            )
        result[key] = expected
    if not result:
        raise ValueError("Provide at least one --match KEY=VALUE.")
    return result


@dataclass(frozen=True, slots=True)
class Episode:
    key: str
    dimensions: tuple[tuple[str, str], ...]
    start_utc: str
    resolved: bool


def _episode(item: object, match: dict[str, str]) -> Episode | None:
    if not isinstance(item, dict) or item.get("status") not in ("firing", "resolved"):
        raise InvalidNotification
    labels = item.get("labels")
    if not isinstance(labels, dict) or not all(isinstance(v, str) for v in labels.values()):
        raise InvalidNotification
    if any(labels.get(k) != v for k, v in match.items()):
        return None
    dimensions = tuple((k, labels[k]) for k in _DIMENSIONS if k in labels)
    if "alertname" not in labels or any(not _IDENTIFIER.fullmatch(v) for _, v in dimensions):
        raise InvalidNotification
    start = item.get("startsAt")
    if not isinstance(start, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)", start
    ):
        raise InvalidNotification
    try:
        utc = datetime.fromisoformat(start).astimezone(UTC).isoformat()
    except (ValueError, OverflowError) as exc:
        raise InvalidNotification from exc
    # Label set and onset identify one firing, independent of webhook grouping,
    # missing fingerprints, changes to annotations or delivery order.
    identity = json.dumps([labels, utc], sort_keys=True).encode()
    return Episode(
        hashlib.sha256(identity).hexdigest(), dimensions, utc, item["status"] == "resolved"
    )


def episodes(body: bytes, match: dict[str, str]) -> tuple[Episode, ...]:
    """Validate atomically. A resolution wins over a same-batch firing."""
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError) as exc:
        raise InvalidNotification from exc
    if not isinstance(payload, dict) or not match or payload.get("truncatedAlerts", 0) != 0:
        raise InvalidNotification
    alerts = payload.get("alerts")
    if not isinstance(alerts, list) or not 1 <= len(alerts) <= 128:
        raise InvalidNotification
    unique: dict[str, Episode] = {}
    for item in alerts:
        event = _episode(item, match)
        if event is not None and (event.resolved or event.key not in unique):
            unique[event.key] = event
    return tuple(unique.values())
