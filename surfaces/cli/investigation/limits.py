"""Cooperative deadlines and per-source circuits for one investigation."""

from threading import Lock
from time import monotonic
from typing import Any


class RunLimits:
    """Share only failure counts and deadlines across independent reads."""

    def __init__(
        self, start: float, *, run_seconds: int | None, read_seconds: int | None, failures: int
    ) -> None:
        self.deadline = None if run_seconds is None else start + run_seconds
        self.read_seconds = read_seconds
        self.threshold = failures
        self._lock = Lock()
        self._failures: dict[str, int] = {}
        self._skipped: dict[str, int] = {}

    def expired(self) -> bool:
        return self.deadline is not None and monotonic() >= self.deadline

    def blocked(self, source: str) -> bool:
        with self._lock:
            if self._failures.get(source, 0) < self.threshold:
                return False
            self._skipped[source] = self._skipped.get(source, 0) + 1
            return True

    def observe(self, source: str, status: str) -> None:
        with self._lock:
            count = self._failures.get(source, 0)
            # A late success from an already dispatched baseline cannot reopen the circuit.
            if count < self.threshold:
                self._failures[source] = count + 1 if status == "unavailable" else 0

    def summary(self) -> dict[str, Any]:
        with self._lock:
            return {
                "deadline_exceeded": self.expired(),
                "open_circuits": sorted(
                    k for k, v in self._failures.items() if v >= self.threshold
                ),
                "circuit_skips": dict(self._skipped),
            }
