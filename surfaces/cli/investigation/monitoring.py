"""Per-investigation counters without provider messages or request bodies."""

from __future__ import annotations

from time import monotonic
from typing import Any

from core.provider import ProviderHooks, ProviderRequest


class RunMetrics:
    def __init__(self) -> None:
        self.start = monotonic()
        self.requests = 0
        self.responses = 0
        self.seconds = 0.0
        self.sent = self.start
        self.tokens: dict[str, int | None] = dict.fromkeys(
            ("input_tokens", "output_tokens", "cache_read_tokens", "cache_creation_tokens"), 0
        )

    def hooks(self) -> ProviderHooks:
        return ProviderHooks(
            before_provider_request=self.before, after_provider_response=self.after
        )

    def before(self, _request: ProviderRequest) -> None:
        self.requests += 1
        self.sent = monotonic()

    def after(self, _request: ProviderRequest, response: Any) -> None:
        self.responses += 1
        self.seconds += monotonic() - self.sent
        for key, previous in self.tokens.items():
            value = getattr(response, key, None)
            self.tokens[key] = (
                previous + value
                if previous is not None and type(value) is int and value >= 0
                else None
            )

    def summary(self, records: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "duration_ms": round((monotonic() - self.start) * 1000),
            "model_requests": self.requests,
            "model_responses": self.responses,
            "model_response_ms": round(self.seconds * 1000),
            "usage": self.tokens if self.requests == self.responses else dict.fromkeys(self.tokens),
            "unavailable_reads": sum(row["status"] == "unavailable" for row in records),
            "partial_reads": sum(row["status"] == "partial" for row in records),
        }
