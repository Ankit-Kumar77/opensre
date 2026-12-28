"""Concurrency, retention and migration contracts for local automated incidents."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from core.domain.alerts.notifications import Episode
from surfaces.cli.investigation.storage import alert_queue
from surfaces.cli.investigation.storage.alert_queue import AlertQueue, Group
from surfaces.cli.investigation.storage.database import IncidentError, database
from surfaces.cli.investigation.storage.entries import Store

ITEM = Episode("one", (("alertname", "HighCPU"),), "2026-01-01T00:00:00+00:00", False)


def test_retry_cancellation_and_atomic_dispatch_across_workers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 100
    monkeypatch.setattr(alert_queue, "time", lambda: now)
    queue = AlertQueue(tmp_path, "prod", 600)
    more = replace(ITEM, key="two")
    third = replace(ITEM, key="three")
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(queue.enqueue, [(ITEM, more)] * 6)) == 2
        assert queue.enqueue((replace(more, resolved=True), third)) == 1
        assert queue.claim() is None
        now += 5
        assert AlertQueue(tmp_path, "dev", 600).claim() is None
        restarted = AlertQueue(tmp_path, "prod", 600)
        work = list(pool.map(lambda _: restarted.claim(), range(5)))
    assert [x for x in work if x] == [Group({"alertname": "HighCPU"}, ITEM.start_utc, 2, 5, 0)]
    assert restarted.enqueue((ITEM, more, third)) == 0
    with database(tmp_path) as conn:
        assert conn.execute("SELECT count(dimensions),count(onset) FROM alert_queue").fetchone()[
            :
        ] == (0, 0)
    now += 86400
    assert restarted.enqueue((ITEM,)) == 1
    now += 601
    assert restarted.claim() is None


def test_overload_rolls_back_whole_batch(tmp_path: Path) -> None:
    queue = AlertQueue(tmp_path, "prod", 600)
    for offset in (0, 128):
        assert queue.enqueue(tuple(replace(ITEM, key=str(i + offset)) for i in range(128))) == 128
    with pytest.raises(IncidentError):
        queue.enqueue((ITEM, replace(ITEM, key="two")))
    assert queue.enqueue((replace(ITEM, key="0", resolved=True), ITEM)) == 1


def test_version_one_history_survives_first_queue_write(tmp_path: Path) -> None:
    store = Store(tmp_path)
    entry = store.add(kind="incident", title="CPU", body="Recovered", sources=("kubernetes",))
    with database(tmp_path, write=True) as conn:
        conn.execute("ALTER TABLE entries DROP COLUMN verdict")
        conn.execute("ALTER TABLE entries DROP COLUMN reviewed_utc")
        conn.execute("DROP TABLE alert_queue")
        conn.execute("PRAGMA user_version=1")
    assert store.get(entry.id) == entry
    assert AlertQueue(tmp_path, "local", 600).enqueue((ITEM,)) == 1
    assert store.get(entry.id) == entry


def test_version_two_upgrade_keeps_queued_episodes_and_existing_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 100
    monkeypatch.setattr(alert_queue, "time", lambda: now)
    queue = AlertQueue(tmp_path, "prod", 600)
    assert queue.enqueue((ITEM,)) == 1
    store = Store(tmp_path)
    entry = store.add(
        kind="incident",
        origin="investigation",
        title="CPU",
        body="Recovered",
        sources=("kubernetes",),
    )
    with database(tmp_path, write=True) as conn:
        conn.execute("ALTER TABLE entries DROP COLUMN verdict")
        conn.execute("ALTER TABLE entries DROP COLUMN reviewed_utc")
        conn.execute("PRAGMA user_version=2")
    assert store.quality()["unreviewed"] == 1
    assert store.review(entry.id, "accurate").verdict == "accurate"
    now += 6
    assert queue.claim() == Group(dict(ITEM.dimensions), ITEM.start_utc, 1, 6, 0)
    assert queue.enqueue((ITEM,)) == 0


def test_wait_uses_oldest_pending_member_and_scoped_backlog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 100
    monkeypatch.setattr(alert_queue, "time", lambda: now)
    queue = AlertQueue(tmp_path, "prod", 600, group_wait=30)
    other = replace(ITEM, key="other", dimensions=(("alertname", "QueueFull"),))
    assert queue.enqueue((ITEM,)) == 1
    now += 10
    assert queue.enqueue((replace(ITEM, key="second"), replace(ITEM, resolved=True))) == 1
    now += 20
    assert queue.claim() is None
    assert queue.enqueue((other, replace(other, key="third"))) == 2
    assert replace(queue, scope="dev").enqueue((ITEM,)) == 1
    now += 10
    restarted = replace(queue, group_wait=40)
    assert restarted.claim() is None
    now += 10
    assert restarted.claim() == Group(dict(ITEM.dimensions), ITEM.start_utc, 1, 40, 2)
    assert queue.enqueue((ITEM, replace(ITEM, key="second"))) == 0
    assert (
        queue.enqueue((replace(other, resolved=True), replace(other, key="third", resolved=True)))
        == 0
    )
    now += 60
    assert restarted.claim() is None
