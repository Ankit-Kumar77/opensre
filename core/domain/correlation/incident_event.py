"""Immutable, source-attributed observations shared by timeline and grouping."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class Signal:
    """A single bounded observation containing only approved dimensions."""

    at: datetime
    kind: str
    detail: str = ""
    cluster: str = ""
    namespace: str = ""
    pod: str = ""
    service: str = ""
    trace_id: str = ""
    revision: str = ""
    environment: str = ""
    configured_service: bool = False

    def identifiers(self) -> Iterable[tuple[str, str]]:
        if self.trace_id:
            yield "trace_id", self.trace_id
        if self.revision:
            yield "revision", self.revision
        if self.pod and self.namespace:
            yield "pod", self.namespace + "/" + self.pod
        if self.service:
            yield "service", self.service

    def compatible(self, other: Signal) -> bool:
        return all(
            not a or not b or a == b
            for a, b in (
                (self.environment, other.environment),
                (self.cluster, other.cluster),
                (self.namespace, other.namespace),
                (self.trace_id, other.trace_id),
                (self.revision, other.revision),
            )
        )


@dataclass(frozen=True, slots=True)
class Event:
    key: str
    evidence: str
    source: str
    signal: Signal
    partial: bool = False

    def public(self) -> dict[str, str]:
        fields = {
            "id": self.key,
            "evidence": self.evidence,
            "source": self.source,
            "at_utc": self.signal.at.isoformat(),
            "kind": self.signal.kind,
        }
        for name in (
            "detail",
            "cluster",
            "namespace",
            "pod",
            "service",
            "trace_id",
            "revision",
            "environment",
        ):
            value = getattr(self.signal, name)
            if value:
                fields[name] = value
        if self.signal.service and self.signal.configured_service:
            fields["service_origin"] = "operator"
        return fields
