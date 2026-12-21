"""Delivery identity and privacy across Alertmanager retries."""

import json

import pytest

from core.domain.alerts.notifications import InvalidNotification, episodes, filters


def test_identity_uses_all_labels_and_utc_onset_but_only_dimensions_leave_parser() -> None:
    item = {
        "labels": {"alertname": "HighCPU", "cluster": "prod", "pod": "hidden"},
        "status": "firing",
        "startsAt": "2026-01-01T00:00:00Z",
    }
    retry = dict(
        item,
        startsAt="2026-01-01T01:00:00+01:00",
        annotations={"summary": "hidden"},
        fingerprint="changed",
    )
    alerts = [
        item,
        retry,
        dict(item, status="resolved"),
        item,
        dict(item, startsAt="2026-01-02T00:00:00Z"),
        dict(item, labels={"alertname": "HighCPU", "cluster": "dev"}),
    ]
    first, second = episodes(json.dumps({"alerts": alerts}).encode(), filters(("cluster=prod",)))
    assert first.resolved and not second.resolved and first.key != second.key
    assert first.dimensions == second.dimensions and "hidden" not in repr(first)


@pytest.mark.parametrize("bad", ["untrusted text", "https://example.invalid", "x" * 81, "x\\n", ""])
def test_invalid_identifiers_reject_entire_batch(bad: str) -> None:
    item = {
        "status": "firing",
        "startsAt": "2026-01-01T00:00:00Z",
        "labels": {"cluster": "prod", "alertname": "Safe"},
    }
    invalid = dict(item, labels={"alertname": bad, "cluster": "prod"})
    with pytest.raises(InvalidNotification):
        episodes(json.dumps({"alerts": [item, invalid]}).encode(), filters(("cluster=prod",)))
    with pytest.raises(ValueError):
        filters(("cluster=prod", "cluster=" + bad))
