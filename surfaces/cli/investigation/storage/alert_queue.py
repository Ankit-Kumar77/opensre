"""Transactional alert admission and at-most-once dispatch within a watcher scope."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from time import time

from core.domain.alerts.notifications import Episode
from surfaces.cli.investigation.storage.database import IncidentError, database


@dataclass(frozen=True, slots=True)
class Group:
    labels: dict[str, str]
    first_utc: str
    count: int
    queue_wait_seconds: int
    pending_episodes: int


@dataclass(frozen=True, slots=True)
class AlertQueue:
    home: Path
    scope: str
    max_age: int
    group_wait: int = 5

    def _expire(self, conn: sqlite3.Connection, now: int) -> None:
        # Receipts survive dispatch without labels or timestamps of the incident.
        conn.execute("DELETE FROM alert_queue WHERE received <= ?", (now - 86400,))
        conn.execute(
            "DELETE FROM alert_queue WHERE dimensions IS NOT NULL AND received <= ?", (now - 600,)
        )
        conn.execute(
            "DELETE FROM alert_queue WHERE scope=? AND dimensions IS NOT NULL AND received <= ?",
            (self.scope, now - self.max_age),
        )

    def enqueue(self, batch: tuple[Episode, ...]) -> int:
        """Cancel pending resolutions first. Refuse overload without partial admission."""
        with database(self.home, write=True) as conn:
            now = int(time())
            self._expire(conn, now)
            added = 0
            for event in batch:
                if event.resolved:
                    conn.execute(
                        """INSERT INTO alert_queue(scope,episode,received) VALUES (?,?,?)
                       ON CONFLICT(scope,episode) DO UPDATE SET dimensions=NULL,onset=NULL""",
                        (self.scope, event.key, now),
                    )
                else:
                    added += conn.execute(
                        """INSERT INTO alert_queue(scope,episode,received,dimensions,onset)
                        VALUES (?,?,?,?,?) ON CONFLICT(scope,episode) DO NOTHING""",
                        (
                            self.scope,
                            event.key,
                            now,
                            json.dumps(dict(event.dimensions)),
                            event.start_utc,
                        ),
                    ).rowcount
            total, pending = conn.execute(
                "SELECT count(*),count(dimensions) FROM alert_queue"
            ).fetchone()
            if pending > 256 or total > 8192:
                raise IncidentError("Alert queue at capacity.")
            return added

    def claim(self) -> Group | None:
        """Claim an eligible group and snapshot its scoped backlog in the same transaction."""
        with database(self.home, write=True) as conn:
            now = int(time())
            self._expire(conn, now)
            row = conn.execute(
                """SELECT dimensions,min(onset),count(*),min(received) FROM alert_queue
                WHERE scope=? AND dimensions IS NOT NULL GROUP BY dimensions
                HAVING min(received)<=? ORDER BY min(received), dimensions LIMIT 1""",
                (self.scope, now - self.group_wait),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE alert_queue SET dimensions=NULL,onset=NULL WHERE scope=? AND dimensions=?",
                (self.scope, row[0]),
            )
            pending = conn.execute(
                "SELECT count(*) FROM alert_queue WHERE scope=? AND dimensions IS NOT NULL",
                (self.scope,),
            ).fetchone()[0]
            return Group(json.loads(row[0]), row[1], row[2], now - row[3], pending)
