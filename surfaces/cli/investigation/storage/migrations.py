"""Versioned incident memory schema. The caller holds a write transaction."""

import sqlite3


def migrate(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == 3:
        return
    if version not in (0, 1, 2):
        raise sqlite3.DatabaseError("Unrecognized incident memory schema.")
    if version == 0:
        _create_entries(conn)
    if version < 2:
        _create_queue(conn)
    conn.execute("""ALTER TABLE entries ADD COLUMN verdict TEXT
        CHECK(verdict IS NULL OR (origin='investigation' AND verdict IN ('accurate','incorrect','unsupported')))""")
    conn.execute("ALTER TABLE entries ADD COLUMN reviewed_utc TEXT")
    conn.execute("PRAGMA user_version=3")


def _create_queue(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE alert_queue (
        scope TEXT NOT NULL,
        episode TEXT NOT NULL,
        received INTEGER NOT NULL,
        dimensions TEXT,
        onset TEXT,
        PRIMARY KEY (scope,episode),
        CHECK ((dimensions IS NULL) = (onset IS NULL))
    )""")
    conn.execute("CREATE INDEX queue_age ON alert_queue(received)")
    conn.execute("PRAGMA user_version=2")


def _create_entries(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
        raise sqlite3.DatabaseError("Unrecognized incident memory schema.")
    conn.execute("""CREATE TABLE entries (
        id TEXT PRIMARY KEY,
        created_utc TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('incident','deployment-failure','architecture','runbook','known-issue')),
        origin TEXT NOT NULL CHECK(origin IN ('investigation','operator')),
        title TEXT NOT NULL,
        body TEXT NOT NULL,
        sources TEXT NOT NULL,
        tools TEXT NOT NULL,
        cause TEXT,
        remediation TEXT,
        confirmed_utc TEXT,
        CHECK ((confirmed_utc IS NULL AND cause IS NULL AND remediation IS NULL)
            OR (confirmed_utc IS NOT NULL AND cause IS NOT NULL AND kind IN ('incident','deployment-failure')))
    )""")
    conn.execute("CREATE INDEX entries_recent ON entries(created_utc DESC,id)")
    conn.execute("PRAGMA user_version=1")
