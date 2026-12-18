"""Bounded HTTP reads from a configured metrics origin."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http import HTTPStatus
from time import monotonic
from typing import Any, ClassVar
from urllib.parse import urlsplit

import httpx

from integrations.probes import ProbeResult


@dataclass(frozen=True)
class MetricsEndpoint:
    base_url: str = field(repr=False)
    bearer_token: str = field(default="", repr=False)

    @classmethod
    def parse(cls, settings: dict[str, Any]) -> MetricsEndpoint:
        if not isinstance(settings, dict):
            raise ValueError("Expected metrics configuration.")
        url = settings.get("base_url")
        token = settings.get("bearer_token") or ""
        if not isinstance(url, str) or not isinstance(token, str):
            raise ValueError("Expected a metrics base URL and optional token.")
        try:
            parts = urlsplit(url)
            valid = (
                parts.scheme in {"http", "https"}
                and parts.hostname
                and parts.port != 0
                and parts.username is None
                and not any(c in url for c in "?#\\")
                and all(c.isprintable() and not c.isspace() for c in url)
            )
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("Use an HTTP(S) base URL without credentials, query or fragment.")
        if token and (parts.scheme != "https" or not re.fullmatch(r"[!-~]+", token)):
            raise ValueError("Bearer access requires HTTPS and a valid token.")
        return cls(url.rstrip("/"), token)

    def fetch(self, path: str, params: dict[str, str] | None = None) -> bytes:
        headers = {"Accept-Encoding": "identity"}
        if self.bearer_token:
            headers["Authorization"] = "Bearer " + self.bearer_token
        start = monotonic()
        body = bytearray()
        with httpx.stream(
            "GET",
            self.base_url + path,
            params=params,
            headers=headers,
            timeout=5.0,
            follow_redirects=False,
            trust_env=False,
        ) as response:
            if (
                response.status_code != HTTPStatus.OK
                or response.headers.get("content-encoding", "identity") != "identity"
            ):
                raise ValueError("Metrics read failed.")
            for chunk in response.iter_raw():
                if len(body) + len(chunk) > 8 * 1024 * 1024 or monotonic() - start > 12:
                    raise ValueError("Metrics read exceeded budget.")
                body.extend(chunk)
        return bytes(body)


def classify_endpoint(
    service: str, credentials: dict[str, Any], record_id: str
) -> tuple[dict[str, str] | None, str | None]:
    try:
        endpoint = MetricsEndpoint.parse(credentials)
    except ValueError:
        return None, None
    return {
        "base_url": endpoint.base_url,
        "bearer_token": endpoint.bearer_token,
        "integration_id": record_id,
    }, service


def metric_sample(name: str, labels: dict[str, str], value: Any) -> dict[str, Any]:
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z_:][\w:]{0,159}", name):
        raise ValueError("Invalid metric name.")
    if isinstance(value, bool):
        raise ValueError("Expected a numeric sample.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Nonfinite sample.")
    return {
        "metric": name,
        "value": number,
        "labels": {k: v[:96] for k, v in labels.items() if k in _LABELS and isinstance(v, str)},
    }


_LABELS = frozenset(
    {
        "instance",
        "cluster",
        "job",
        "namespace",
        "service",
        "pod",
        "container",
        "node",
        "table_name",
        "server_type",
        "exporter",
        "receiver",
        "state",
        "id",
        "type",
    }
)
_SAMPLE = re.compile(r"([a-zA-Z_:][\w:]*)(?:\{(.*)\})?\s+(\S+)(?:\s+-?\d+)?")
_LABEL = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"\s*,?\s*')


class MetricsClient:
    """Read current Prometheus text samples, optionally filtered by metric prefix."""

    path: ClassVar[str] = "/metrics"
    prefix: ClassVar[str] = ""

    def __init__(self, endpoint: MetricsEndpoint) -> None:
        self.endpoint = endpoint

    def collect(self, metric: str = "", minutes: int = 30) -> dict[str, Any]:
        _ = minutes  # Scrape endpoints have no historical range.
        if not isinstance(metric, str) or not re.fullmatch(r"[\w:]{0,160}", metric):
            raise ValueError("Invalid metric prefix.")
        data = self.endpoint.fetch(self.path)
        rows = []
        seen = False
        skipped = False
        for line in data.decode().splitlines():
            if line.startswith("#") or not line.startswith(self.prefix):
                continue
            match = _SAMPLE.fullmatch(line.strip())
            if not match:
                skipped = True
                continue
            name, raw, value = match.groups()
            if value in {"NaN", "+Inf", "-Inf", "Inf"}:
                skipped = True
                continue
            labels = {}
            offset = 0
            while raw and offset < len(raw):
                pair = _LABEL.match(raw, offset)
                if not pair:
                    raise ValueError("Invalid label.")
                labels[pair[1]] = pair[2]
                offset = pair.end()
            sample = metric_sample(name, labels, value)
            seen = True
            if name.startswith(metric):
                rows.append(sample)
                if len(rows) > 50:
                    break
        if not seen:
            raise ValueError("No compatible samples.")
        return {
            "samples": rows[:50],
            "truncated": len(rows) > 50,
            "partial": skipped,
            "snapshot_utc": datetime.now(UTC).isoformat(),
        }

    def read(self, metric: str = "", minutes: int = 30) -> dict[str, Any]:
        try:
            return {"available": True, **self.collect(metric, minutes)}
        except (
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            OverflowError,
            RecursionError,
            httpx.HTTPError,
            httpx.InvalidURL,
        ):
            return {
                "available": False,
                "error": "Metrics unavailable. Check endpoint, access, query and response limits.",
            }

    def probe_access(self) -> ProbeResult:
        result = self.read()
        if result.get("available"):
            return ProbeResult.passed("Metrics endpoint responded.")
        return ProbeResult.failed(result["error"])
