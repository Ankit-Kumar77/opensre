"""Bound transient GET failures per endpoint and credential generation."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from threading import Lock
from time import monotonic, sleep

import httpx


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
    state, generation = _admit(key)
    deadline = monotonic() + 12
    failed = False
    try:
        for attempt in range(2):
            try:
                data = request(deadline)
                if monotonic() > deadline:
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
                    failed = True
                    raise ValueError("Metrics request unavailable.") from None
                sleep(0.2)
        raise AssertionError("Retry budget exhausted")
    finally:
        with _lock:
            # Completions from before the circuit opened cannot reset its cooldown.
            if generation == state.generation:
                state.probing = False
                state.failures = state.failures + 1 if failed else 0
                if state.failures >= 3:
                    state.until = monotonic() + 30
                    state.generation += 1
