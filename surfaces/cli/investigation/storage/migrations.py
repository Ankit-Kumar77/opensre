"""Versioned incident memory schema. The caller holds a write transaction."""

import sqlite3


def migrate(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == 1:
        return
    if version != 0 or conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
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
