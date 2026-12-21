"""Exercise real local persistence, policy isolation and first-run contention."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest

from surfaces.cli.investigation.storage.database import IncidentError, database
from surfaces.cli.investigation.storage.entries import Store


def test_memory_is_private_scoped_and_redacted(tmp_path: Path) -> None:
    store = Store(tmp_path)
    with pytest.raises(IncidentError):
        store.search()
    assert not list(tmp_path.iterdir())
    record = store.add(
        kind="incident",
        title="5% checkout errors",
        body='API_TOKEN=private-a\n"password": "private-b"\nBearer private-c\npostgres://user:pass@private-d/db\nCheck queue',
        sources=("kubernetes:west", "tempo"),
        tools=("query_tempo",),
    )
    assert "private" not in (
        tmp_path / "incident-memory" / "incidents.sqlite3"
    ).read_bytes().decode("latin1")
    assert Store(tmp_path).search("%")[0] == record
    assert store.search("' OR 1=1 --") == []
    assert not store.search("checkout", confirmed=True)
    assert not store.search(source="kubernetes:east")
    assert not (tmp_path / "other").exists()
    for restricted in (
        Store(tmp_path, frozenset({"kubernetes:west"})),
        Store(tmp_path, tools=frozenset()),
    ):
        assert not restricted.search()
        with pytest.raises(IncidentError):
            restricted.get(record.id)
        with pytest.raises(IncidentError):
            restricted.forget(record.id)
    with pytest.raises(IncidentError):
        Store(tmp_path / "other").get(record.id)
    updated = store.confirm(record.id, "Pool exhausted", "Reduced concurrency")
    assert updated.confirmed_utc and store.search("concurrency", confirmed=True) == [updated]
    with pytest.raises(IncidentError):
        store.confirm(record.id, "Another cause", None)
    store.forget(record.id)
    assert not store.search()


def test_atomic_concurrent_creation_and_single_confirmation(tmp_path: Path) -> None:
    store = Store(tmp_path)

    def add(index: int) -> str:
        return store.add(
            kind="deployment-failure", title=str(index), body="Rollout stalled", sources=("argocd",)
        ).id

    def confirm(index: int) -> bool:
        try:
            store.confirm(keys[0], str(index), None)
        except IncidentError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=6) as pool:
        keys = list(pool.map(add, range(12)))
        assert len(set(keys)) == len(store.search(limit=20)) == 12
        assert sum(pool.map(confirm, range(6))) == 1
    assert len(store.search(confirmed=True)) == 1


def test_rollback_and_unknown_schema(tmp_path: Path) -> None:
    store = Store(tmp_path)
    record = store.add(
        kind="runbook", title="Deploy", body="Check the revision", sources=("argocd",)
    )
    with pytest.raises(IncidentError):
        store.confirm(record.id, "wrong type", None)
    with pytest.raises(RuntimeError), database(tmp_path, write=True) as conn:
        conn.execute("DELETE FROM entries")
        raise RuntimeError("abort")
    assert store.get(record.id) == record
    with database(tmp_path, write=True) as conn:
        conn.execute("PRAGMA user_version=99")
    with pytest.raises(IncidentError):
        store.forget(record.id)
    with closing(sqlite3.connect(tmp_path / "incident-memory" / "incidents.sqlite3")) as db:
        assert db.execute("SELECT id FROM entries").fetchone() == (record.id,)
