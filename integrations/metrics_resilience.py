"""Bound transient GET failures per endpoint and credential generation."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from hashlib import sha256
from threading import Lock
from time import monotonic, sleep

import httpx

_budget: ContextVar[tuple[float | None, int | None]] = ContextVar(
    "metrics_budget", default=(None, None)
)


@contextmanager
def metrics_budget(run_deadline: float | None, read_seconds: int | None) -> Iterator[None]:
    """Narrow GET timeouts for this investigation, including copied worker contexts."""
    token = _budget.set((run_deadline, read_seconds))
    try:
        yield
    finally:
        _budget.reset(token)


class TransientResponse(ValueError):
    """A temporary upstream failure without a server-specified retry delay."""


@dataclass
class _State:
    failures: int = 0
    until: float = 0
    probing: bool = False
    generation: int = 0


_lock = Lock()
_states: OrderedDict[bytes, _State] = OrderedDict()


def _admit(key: bytes) -> tuple[_State, int]:
    with _lock:
        state = _states.get(key)
        if state is None:
            if len(_states) >= 256:
                _states.popitem(last=False)
            state = _states[key] = _State()
        _states.move_to_end(key)
        if state.probing or monotonic() < state.until:
            raise ValueError("Metrics endpoint cooling down.")
        state.probing = state.failures >= 3
        return state, state.generation


def read_metrics(url: str, token: str, request: Callable[[float], bytes]) -> bytes:
    """One retry at most within a shared deadline. Only one recovery probe."""
    key = sha256((url + "\0" + token).encode()).digest()
    start = monotonic()
    run_deadline, read_seconds = _budget.get()
    deadline = start + min(12, read_seconds if read_seconds is not None else 12)
    if run_deadline is not None:
        deadline = min(deadline, run_deadline)
    if deadline <= start:
        raise ValueError("Metrics deadline reached.")
    state, generation = _admit(key)
    limited = deadline < start + 12
    exhausted = False
    failed = False
    try:
        for attempt in range(2):
            try:
                if monotonic() >= deadline:
                    raise TimeoutError
                data = request(deadline)
                if monotonic() >= deadline:
                    raise TimeoutError
                return data
            except (
                httpx.TimeoutException,
                httpx.ReadError,
                httpx.RemoteProtocolError,
                TransientResponse,
                TimeoutError,
            ):
                if attempt or state.probing or monotonic() + 0.25 >= deadline:
                    # A short operator budget must not poison other runs sharing the endpoint.
                    exhausted = limited and monotonic() + 0.25 >= deadline
                    failed = True
                    raise ValueError("Metrics request unavailable.") from None
                sleep(0.2)
        raise AssertionError("Retry budget exhausted")
    finally:
        with _lock:
            # Completions from before the circuit opened cannot reset its cooldown.
            if generation == state.generation:
                state.probing = False
            if generation == state.generation and not exhausted:
                state.failures = state.failures + 1 if failed else 0
                if state.failures >= 3:
                    state.until = monotonic() + 30
                    state.generation += 1
