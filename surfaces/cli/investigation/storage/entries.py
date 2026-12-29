"""Store curated notes and reviewed outcomes separately from agent-generated accounts."""

from __future__ import annotations

import heapq
import json
import re
import secrets
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from surfaces.cli.investigation.evidence import clean
from surfaces.cli.investigation.storage.database import IncidentError, database

KINDS = ("incident", "deployment-failure", "architecture", "runbook", "known-issue")
_CREDENTIAL = re.compile(
    r"""(?ix)
    -----BEGIN\s+[^\n]*PRIVATE\s+KEY-----.*?(?:-----END[^\n]*PRIVATE\s+KEY-----|\Z)
    |\b[a-z][a-z0-9+.-]*://[^/\s@]+@[^\s]+
    |\b[\w.-]{0,100}(?:secret|token|password|passwd|api[_-]?key|authorization|cookie)["']?\s*[:=]\s*[^\n]*
    |\b(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{12,}
""",
    re.DOTALL,
)


def scrub(value: str, limit: int) -> str:
    if not value.strip() or len(value) > limit:
        raise IncidentError(f"Provide nonempty text of at most {limit} characters.")
    safe = clean(_CREDENTIAL.sub("[redacted]", value).strip()).strip()
    if not safe or len(safe) > limit:
        raise IncidentError("Incident text is empty or too long after filtering.")
    return safe


@dataclass(frozen=True, slots=True)
class Entry:
    id: str
    created_utc: str
    kind: str
    origin: str
    title: str
    body: str
    sources: tuple[str, ...]
    tools: tuple[str, ...]
    cause: str | None = None
    remediation: str | None = None
    confirmed_utc: str | None = None
    verdict: str | None = None
    reviewed_utc: str | None = None

    def public(self) -> dict[str, Any]:
        return asdict(self)


def _terms(text: str) -> set[str]:
    """Match distinct whole words regardless of order, case or punctuation."""
    return set(re.findall(r"[^\W_]+", text.casefold()))


def _rank(entry: Entry, terms: set[str]) -> tuple[int, bool, bool, int, str, str]:
    title = _terms(entry.title)
    words = title | _terms(entry.body) | _terms(entry.cause or "") | _terms(entry.remediation or "")
    return (
        len(terms & words),
        bool(entry.confirmed_utc),
        entry.origin == "operator" or entry.verdict == "accurate",
        len(terms & title),
        entry.created_utc,
        entry.id,
    )


@dataclass(frozen=True, slots=True)
class Store:
    home: Path
    sources: frozenset[str] | None = None
    tools: frozenset[str] | None = None

    def _allowed(self, entry: Entry) -> bool:
        return (
            bool(entry.sources)
            and (self.sources is None or self.sources.issuperset(entry.sources))
            and (self.tools is None or self.tools.issuperset(entry.tools))
        )

    def _decode(self, row: sqlite3.Row) -> Entry:
        try:
            data = dict(row)
            for key in ("sources", "tools"):
                items = json.loads(data[key])
                if not isinstance(items, list) or not all(isinstance(v, str) for v in items):
                    raise ValueError
                data[key] = tuple(items)
            return Entry(**data)
        except (KeyError, ValueError, TypeError, RecursionError) as exc:
            raise IncidentError("Invalid incident memory entry.") from exc

    def add(
        self,
        *,
        kind: str,
        title: str,
        body: str,
        sources: tuple[str, ...],
        tools: tuple[str, ...] = (),
        origin: str = "operator",
    ) -> Entry:
        entry = Entry(
            secrets.token_hex(8),
            datetime.now(UTC).isoformat(),
            kind,
            origin,
            scrub(title, 160),
            scrub(body, 12000),
            tuple(sorted(set(sources))),
            tuple(sorted(set(tools))),
        )
        if kind not in KINDS or not self._allowed(entry):
            raise IncidentError("Entry type or scope is not permitted.")
        with database(self.home, write=True) as conn:
            conn.execute(
                "INSERT INTO entries(id,created_utc,kind,origin,title,body,sources,tools) VALUES(?,?,?,?,?,?,?,?)",
                (
                    entry.id,
                    entry.created_utc,
                    kind,
                    origin,
                    entry.title,
                    entry.body,
                    json.dumps(entry.sources),
                    json.dumps(entry.tools),
                ),
            )
        return entry

    def _get(self, conn: sqlite3.Connection, key: str) -> Entry:
        row = conn.execute("SELECT * FROM entries WHERE id=?", (key,)).fetchone()
        if row is None or not self._allowed(entry := self._decode(row)):
            raise IncidentError("Entry missing or outside permitted scope.")
        return entry

    def get(self, key: str) -> Entry:
        with database(self.home) as conn:
            return self._get(conn, key)

    @staticmethod
    def _cutoff(since_days: int | None) -> str:
        if since_days is not None and not 1 <= since_days <= 3650:
            raise IncidentError("Choose 1 to 3650 days.")
        return (datetime.now(UTC) - timedelta(days=since_days)).isoformat() if since_days else ""

    def search(
        self,
        query: str = "",
        *,
        kind: str | None = None,
        source: str | None = None,
        confirmed: bool = False,
        limit: int = 10,
        ranked: bool = False,
        unreviewed: bool = False,
        since_days: int | None = None,
    ) -> list[Entry]:
        if not 1 <= limit <= 50 or len(query) > 256:
            raise IncidentError("Use a query of up to 256 characters and a limit of 1 to 50.")
        cutoff = self._cutoff(since_days)
        terms = _terms(query) if ranked else set()
        if ranked and not terms:
            raise IncidentError("Ranked search requires at least one word or number.")
        matches = []
        with database(self.home) as conn:
            rows = conn.execute(
                """SELECT * FROM entries WHERE (? IS NULL OR kind=?)
                AND (?=0 OR confirmed_utc IS NOT NULL)
                AND created_utc>=?
                AND instr(lower(title||char(10)||body||char(10)||coalesce(cause,'')||char(10)||coalesce(remediation,'')),lower(?))>0
                ORDER BY created_utc DESC,id""",
                (kind, kind, confirmed, cutoff, "" if ranked else query),
            )
            permitted = (
                entry
                for row in rows
                if self._allowed(entry := self._decode(row))
                and (not unreviewed or (entry.origin == "investigation" and entry.verdict is None))
                and (not source or source in entry.sources)
            )
            if ranked:
                scored = (
                    (_rank(item, terms), item)
                    for item in permitted
                    if item.verdict not in ("incorrect", "unsupported")
                )
                best = heapq.nlargest(
                    limit, (pair for pair in scored if pair[0][0]), key=lambda pair: pair[0]
                )
                return [item for _, item in best]
            for item in permitted:
                matches.append(item)
                if len(matches) == limit:
                    break
        return matches

    def confirm(self, key: str, cause: str, remediation: str | None) -> Entry:
        with database(self.home, write=True) as conn:
            entry = self._get(conn, key)
            if entry.kind not in ("incident", "deployment-failure") or entry.confirmed_utc:
                raise IncidentError(
                    "Only an unconfirmed incident or deployment failure can be confirmed."
                )
            conn.execute(
                "UPDATE entries SET cause=?,remediation=?,confirmed_utc=? WHERE id=?",
                (
                    scrub(cause, 1000),
                    scrub(remediation, 2000) if remediation is not None else None,
                    datetime.now(UTC).isoformat(),
                    key,
                ),
            )
            return self._get(conn, key)

    def forget(self, key: str) -> None:
        with database(self.home, write=True) as conn:
            self._get(conn, key)
            conn.execute("DELETE FROM entries WHERE id=?", (key,))

    def review(self, key: str, verdict: str) -> Entry:
        """Record a single independent judgment of a generated report."""
        if verdict not in ("accurate", "incorrect", "unsupported"):
            raise IncidentError("Choose accurate, incorrect or unsupported.")
        with database(self.home, write=True) as conn:
            entry = self._get(conn, key)
            if entry.origin != "investigation" or entry.verdict is not None:
                raise IncidentError("Only unreviewed investigation reports can be rated.")
            conn.execute(
                "UPDATE entries SET verdict=?,reviewed_utc=? WHERE id=?",
                (verdict, datetime.now(UTC).isoformat(), key),
            )
            return self._get(conn, key)

    def quality(self, *, since_days: int | None = None) -> dict[str, int]:
        """Count human ratings only within the operator's permitted source and tool scope."""
        counts = {"accurate": 0, "incorrect": 0, "unsupported": 0, "unreviewed": 0}
        with database(self.home) as conn:
            for row in conn.execute(
                "SELECT * FROM entries WHERE origin='investigation' AND created_utc>=?",
                (self._cutoff(since_days),),
            ):
                entry = self._decode(row)
                if self._allowed(entry):
                    counts[entry.verdict or "unreviewed"] += 1
        return counts

    def prune(self, days: int, *, apply: bool = False) -> int:
        """Preview or remove only old, unreviewed, unconfirmed generated reports."""
        if type(days) is not int or not 1 <= days <= 3650:
            raise IncidentError("Choose a retention period of 1 to 3650 days.")
        cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        with database(self.home, write=apply) as conn:
            rows = conn.execute(
                """SELECT * FROM entries WHERE origin='investigation'
                AND confirmed_utc IS NULL AND created_utc<?""",
                (cutoff,),
            )
            keys = []
            for row in rows:
                entry = self._decode(row)
                if self._allowed(entry) and entry.verdict is None:
                    keys.append((entry.id,))
            if apply:
                conn.executemany("DELETE FROM entries WHERE id=?", keys)
            return len(keys)
