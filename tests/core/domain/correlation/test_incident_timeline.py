from datetime import UTC, datetime, timedelta

import pytest

from core.domain.correlation.incident_timeline import IncidentTimeline, Signal, event_time

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def test_timezones_and_epoch_precision() -> None:
    expected = NOW + timedelta(milliseconds=123)
    for stamp in (
        "2026-01-01T01:00:00.123+01:00",
        "2026-01-01T00:00:00.123Z",
        1767225600.123,
        1767225600123,
        "1767225600123000",
        1767225600123000999,
    ):
        assert event_time(stamp) == expected
    assert event_time(1767225600) == NOW
    for invalid in (False, None, 0, 3, 1e100, float("inf"), "2026-01-01T01:00:00", "bad", {}):
        assert event_time(invalid) is None


def test_order_and_identity_outrank_time_proximity() -> None:
    timeline = IncidentTimeline(NOW, NOW + timedelta(minutes=10), 60)
    later = Signal(NOW + timedelta(seconds=60), "trace", service="api", trace_id="abc")
    timeline.add("E1", "tempo", [later, later])
    links = timeline.add(
        "E2",
        "opensearch",
        [Signal(NOW, "log", trace_id="abc"), Signal(later.at, "log", service="api")],
    )
    assert links == [
        {
            "match": "trace_id",
            "value": "abc",
            "evidence": ["E2", "E1"],
            "events": ["T2", "T1"],
            "gap_seconds": 60,
        }
    ]
    assert [e["id"] for e in timeline.report()["events"]] == ["T2", "T1", "T3"]


def test_no_time_only_cross_cluster_or_same_source_matches() -> None:
    timeline = IncidentTimeline(NOW, NOW + timedelta(minutes=10), 30)
    point = Signal(NOW, "sample", service="api", pod="web", namespace="prod", cluster="blue")
    timeline.add("E1", "metrics", [point])
    assert not timeline.add("E2", "metrics", [point])
    assert not timeline.add("E3", "logs", [Signal(NOW, "log", service="api", cluster="green")])
    assert not timeline.add("E4", "alerts", [Signal(NOW, "alert", pod="web", namespace="dev")])
    assert not timeline.add("E5", "git", [Signal(NOW, "commit")])
    assert not timeline.add(
        "E6", "tempo", [Signal(NOW + timedelta(seconds=31), "trace", service="api")]
    )
    links = timeline.add("E7", "cluster", [Signal(NOW, "event", pod="web", namespace="prod")])
    assert len(links) == 2 and links[0]["value"] == "prod/web"


def test_window_and_sampling_are_explicit() -> None:
    timeline = IncidentTimeline(NOW, NOW + timedelta(seconds=40))
    timeline.add(
        "E1", "metrics", [Signal(NOW + timedelta(seconds=i), "sample") for i in range(-2, 43)]
    )
    report = timeline.report()
    assert report["outside_window"] == 4 and report["omitted"] == 21
    assert len(report["events"]) == 20
    assert report["events"][0]["at_utc"] == NOW.isoformat()
    assert report["events"][-1]["at_utc"] == timeline.end.isoformat()
    disabled = IncidentTimeline(NOW, NOW, 0)
    for source in ("logs", "metrics"):
        assert not disabled.add(source, source, [Signal(NOW, "sample", service="api")])
    assert len(disabled.report()["events"]) == 2
    with pytest.raises(ValueError):
        IncidentTimeline(timeline.end, NOW)


def test_domains_are_exact_and_missing_entries_are_isolated() -> None:
    signal = Signal(NOW, "log", service="api", trace_id="abc", environment="prod")
    stage = Signal(NOW, "trace", trace_id="abc", environment="staging")
    mapping = {"loki:west": "prod", "tempo": "prod", "aws": "test"}
    timeline = IncidentTimeline(NOW, NOW, domains=mapping)
    mapping["aws"] = "prod"
    timeline.add("E1", "loki:west", [signal])
    assert not timeline.add("E2", "loki:east", [signal])
    assert not timeline.add("E3", "aws", [signal])
    assert not timeline.add("E4", "tempo", [stage])
    assert not timeline.add("E5", "grafana", [signal])
    links = timeline.add("E6", "tempo", [signal])
    assert [item["evidence"] for item in links] == [["E1", "E6"]]
    assert len(timeline.report()["events"]) == 6
    isolated = IncidentTimeline(NOW, NOW, domains={})
    isolated.add("E1", "logs", [signal])
    assert not isolated.add("E2", "traces", [signal])
