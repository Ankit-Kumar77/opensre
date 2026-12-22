"""Simulate endpoint failure, credential rollover, and concurrent recovery."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http import HTTPStatus
from threading import Event
from typing import Any

import httpx
import pytest

from integrations import metrics_resilience as policy
from integrations.metrics_endpoint import MetricsEndpoint


def test_transient_budget_and_single_recovery_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = 100.0
    monkeypatch.setattr(policy, "monotonic", lambda: clock)
    monkeypatch.setattr(policy, "sleep", lambda _: None)
    entered = Event()
    resume = Event()
    calls = []

    def request(deadline: float) -> bytes:
        calls.append(deadline)
        if clock == 100:
            raise httpx.ReadTimeout("private")
        entered.set()
        assert resume.wait(5)
        return b"ok"

    for _ in range(4):
        with pytest.raises(ValueError):
            policy.read_metrics("https://breaker.invalid", "old", request)
    assert calls == [112] * 6
    assert policy.read_metrics("https://breaker.invalid", "rotated", lambda _: b"new") == b"new"
    clock += 31
    with ThreadPoolExecutor(max_workers=1) as pool:
        probe = pool.submit(policy.read_metrics, "https://breaker.invalid", "old", request)
        try:
            assert entered.wait(5)
            with pytest.raises(ValueError, match="cooling"):
                policy.read_metrics("https://breaker.invalid", "old", request)
        finally:
            resume.set()
        assert probe.result() == b"ok"
    assert policy.read_metrics("https://breaker.invalid", "old", request) == b"ok"


@pytest.mark.parametrize(
    ("status", "headers", "retry"),
    [
        (HTTPStatus.UNAUTHORIZED, {}, False),
        (HTTPStatus.TOO_MANY_REQUESTS, {}, False),
        (HTTPStatus.SERVICE_UNAVAILABLE, {"Retry-After": "60"}, False),
        (HTTPStatus.BAD_GATEWAY, {}, True),
    ],
)
def test_retry_only_transient_gets(
    monkeypatch: pytest.MonkeyPatch, status: HTTPStatus, headers: dict[str, str], retry: bool
) -> None:
    calls = []

    @contextmanager
    def stream(method: str, url: str, **_kwargs: Any) -> Iterator[httpx.Response]:
        calls.append((method, url))
        yield httpx.Response(
            status if len(calls) == 1 else HTTPStatus.OK,
            headers=headers,
            stream=httpx.ByteStream(b"ok"),
        )

    monkeypatch.setattr(httpx, "stream", stream)
    endpoint = MetricsEndpoint.parse({"base_url": "https://retry.invalid"})
    if retry:
        assert endpoint.fetch("/metrics") == b"ok"
    else:
        with pytest.raises(ValueError):
            endpoint.fetch("/metrics")
    assert calls == [("GET", "https://retry.invalid/metrics")] * (2 if retry else 1)


def test_investigation_deadline_bounds_retries_without_tripping_shared_circuit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 100.0
    monkeypatch.setattr(policy, "monotonic", lambda: now)
    monkeypatch.setattr(policy, "sleep", lambda _: pytest.fail("retry exceeds budget"))
    deadlines = []

    def slow(deadline: float) -> bytes:
        nonlocal now
        deadlines.append(deadline)
        now = deadline
        return b"too late"

    url = "https://short-budget.invalid"
    for _ in range(4):
        with policy.metrics_budget(now + 0.5, 1), pytest.raises(ValueError):
            policy.read_metrics(url, "", slow)
    assert deadlines == [100.5, 101.0, 101.5, 102.0]
    with policy.metrics_budget(None, 1):
        assert policy.read_metrics(url, "", lambda deadline: str(deadline).encode()) == b"103.0"
    assert policy.read_metrics(url, "", lambda deadline: str(deadline).encode()) == b"114.0"
