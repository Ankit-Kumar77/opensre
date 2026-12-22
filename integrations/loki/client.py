"""Direct Loki log reads with fixed tenancy, scope and response limits."""

from __future__ import annotations

import base64
import json
import time
from http import HTTPStatus
from typing import Any

import httpx

from integrations.loki.config import LokiConfig
from integrations.loki.results import project
from integrations.metrics_resilience import TransientResponse, read_metrics
from integrations.probes import ProbeResult


class _Rejected(Exception):
    """Safe operator-facing failure reason."""


class LokiClient:
    def __init__(self, config: LokiConfig) -> None:
        self.config = config

    def _fetch(self, params: dict[str, str], deadline: float) -> bytes:
        headers = {"Accept-Encoding": "identity", "Accept": "application/json"}
        cfg = self.config
        if cfg.tenant_id:
            headers["X-Scope-OrgID"] = cfg.tenant_id
        if cfg.username:
            encoded = base64.b64encode(f"{cfg.username}:{cfg.token}".encode()).decode()
            headers["Authorization"] = f"Basic {encoded}"
        elif cfg.token:
            headers["Authorization"] = f"Bearer {cfg.token}"
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        body = bytearray()
        with httpx.stream(
            "GET",
            cfg.base_url + "/loki/api/v1/query_range",
            params=params,
            headers=headers,
            follow_redirects=False,
            trust_env=False,
            timeout=min(remaining, 5.0),
        ) as response:
            status = response.status_code
            if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
                raise _Rejected("Loki denied access. Check credentials and tenant.")
            if status == HTTPStatus.TOO_MANY_REQUESTS:
                raise _Rejected("Loki rate limit reached. Try later.")
            if (
                status
                in (
                    HTTPStatus.BAD_GATEWAY,
                    HTTPStatus.GATEWAY_TIMEOUT,
                    HTTPStatus.SERVICE_UNAVAILABLE,
                )
                and "retry-after" not in response.headers
            ):
                raise TransientResponse
            if (
                status != HTTPStatus.OK
                or response.headers.get("content-encoding", "identity") != "identity"
            ):
                raise _Rejected("Loki query failed. Check the endpoint and selected labels.")
            for chunk in response.iter_raw():
                if len(body) + len(chunk) > 2 * 1024 * 1024 or time.monotonic() > deadline:
                    raise _Rejected("Loki read exceeded its budget. Narrow the window.")
                body.extend(chunk)
        return bytes(body)

    def read(
        self,
        *,
        minutes: int = 30,
        service_name: str = "",
        namespace: str = "",
        pod: str = "",
        contains: str = "",
        limit: int = 40,
    ) -> dict[str, Any]:
        try:
            if (
                type(minutes) is not int
                or not 1 <= minutes <= 1440
                or type(limit) is not int
                or not 1 <= limit <= 40
            ):
                raise ValueError
            labels = self.config.selectors(service_name, namespace, pod)
            if (
                not isinstance(contains, str)
                or len(contains) > 128
                or (contains and not contains.isprintable())
            ):
                raise ValueError
        except ValueError:
            return {
                "available": False,
                "logs": [],
                "error": "Invalid Loki filters or window. Keep configured labels unchanged.",
            }
        query = "{" + ",".join(f"{k}={json.dumps(v)}" for k, v in sorted(labels.items())) + "}"
        if contains:
            query += " |= " + json.dumps(contains, ensure_ascii=False)
        end = time.time_ns()
        start = end - minutes * 60 * 1_000_000_000
        params = {
            "query": query,
            "start": str(start),
            "end": str(end),
            "limit": str(limit + 1),
            "direction": "backward",
        }
        cfg = self.config
        try:
            identity = json.dumps([cfg.tenant_id, cfg.username, cfg.token])
            body = read_metrics(
                cfg.base_url + "/loki/api/v1/query_range",
                identity,
                lambda deadline: self._fetch(params, deadline),
            )
            return project(body, labels, start, end, limit)
        except _Rejected as exc:
            reason = str(exc)
        except (ValueError, httpx.HTTPError, OverflowError, RecursionError, OSError):
            reason = (
                "Loki unavailable or invalid response. Check connectivity, scope and query window."
            )
        return {"available": False, "logs": [], "error": reason}

    def probe_access(self) -> ProbeResult:
        result = self.read(minutes=5, limit=1)
        if result["available"]:
            return ProbeResult.passed("Loki accepted the configured stream selector.")
        return ProbeResult.failed(result["error"])
