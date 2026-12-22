"""Open private local incident memory only when explicitly requested."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from infrastructure.database import sqlite_connection, sqlite_transaction
from surfaces.cli.investigation.storage.migrations import migrate


class IncidentError(ValueError):
    """A safe message for the local operator."""


@contextmanager
def database(home: Path, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    folder = home / "incident-memory"
    path = folder / "incidents.sqlite3"
    try:
        if folder.is_symlink() or path.is_symlink():
            raise IncidentError("Refusing a symbolic link in incident storage.")
        if write:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not path.exists():
                path.touch(mode=0o600, exist_ok=True)
        elif not path.is_file():
            raise IncidentError("No local incident memory found.")
        with sqlite_connection(path, timeout_seconds=5, busy_timeout_ms=5000, wal=False) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("PRAGMA secure_delete=ON")
            with sqlite_transaction(conn, immediate=write):
                if write:
                    migrate(conn)
                else:
                    conn.execute("PRAGMA query_only=ON")
                    if conn.execute("PRAGMA user_version").fetchone()[0] not in (1, 2, 3):
                        raise IncidentError("Incident memory schema is unavailable.")
                yield conn
    except (OSError, sqlite3.Error) as exc:
        raise IncidentError(
            "Cannot access incident memory. Check storage permissions, schema and locks."
        ) from exc
