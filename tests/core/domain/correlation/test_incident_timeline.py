from datetime import UTC, datetime, timedelta

import pytest

from core.domain.correlation.incident_event import Signal
from core.domain.correlation.incident_timeline import IncidentTimeline, event_time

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


def test_groups_require_joint_compatibility_and_total_time_span() -> None:
    def add(
        timeline: IncidentTimeline, key: str, source: str, offset: int, cluster: str = ""
    ) -> None:
        timeline.add(
            key,
            source,
            [Signal(NOW + timedelta(seconds=offset), "log", service="api", cluster=cluster)],
        )

    timeline = IncidentTimeline(NOW, NOW + timedelta(minutes=5), 60)
    add(timeline, "E1", "aws", 0, "east")
    add(timeline, "E2", "loki", 30)
    add(timeline, "E3", "metrics", 60, "west")
    assert timeline.links and not timeline.groups()
    add(timeline, "E4", "aws", 20, "east")
    add(timeline, "E5", "alerts", 81, "east")
    assert not timeline.groups()
    add(timeline, "E6", "alerts", 80, "east")
    groups = timeline.groups()
    assert len(groups) == 1 and groups[0]["evidence"] == ["E4", "E2", "E6"]
    assert groups[0]["span_seconds"] == 60


def test_group_priority_and_bounds() -> None:
    timeline = IncidentTimeline(NOW, NOW, 1)
    points = [Signal(NOW, "log", service="api", trace_id=str(i)) for i in range(12)]
    for source in ("loki", "tempo", "grafana"):
        timeline.add(source, source, points)
    report = timeline.report()
    assert len(report["groups"]) == 8 and report["groups_omitted"] == 4
    assert all(g["match"] == "trace_id" for g in report["groups"])
    for domains in ({}, {"loki": "prod", "tempo": "prod", "grafana": "dev"}):
        separate = IncidentTimeline(NOW, NOW, 1, domains=domains)
        for source in ("loki", "tempo", "grafana"):
            separate.add(source, source, points)
        assert not separate.groups()


def test_group_keeps_partial_evidence_and_operator_attribution_in_time_order() -> None:
    timeline = IncidentTimeline(NOW, NOW + timedelta(seconds=60))
    timeline.add("E1", "metrics", [Signal(NOW + timedelta(seconds=60), "sample", service="api")])
    timeline.add("E2", "logs", [Signal(NOW, "log", service="api", configured_service=True)])
    timeline.add(
        "E3", "alerts", [Signal(NOW + timedelta(seconds=10), "alert", service="api")], partial=True
    )
    report = timeline.report()
    (group,) = report["groups"]
    assert group["events"] == [event["id"] for event in report["events"]] == ["T2", "T3", "T1"]
    assert group["evidence"] == ["E2", "E3", "E1"]
    assert group["partial_evidence"] == ["E3"]
    assert group["operator_service_evidence"] == ["E2"]
    assert report["events"][0]["service_origin"] == "operator"
