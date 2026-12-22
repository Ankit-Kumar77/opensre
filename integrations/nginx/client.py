"""Bounded NGINX Prometheus Exporter snapshots with exact-label comparisons."""

import math
import re
from datetime import UTC, datetime
from typing import Any

from integrations.metrics_endpoint import MetricsClient
from integrations.probes import ProbeResult

_PEER = "nginxplus_upstream_server_"
_FOCUS = {
    "health": ("nginx_up", "nginxplus_up"),
    "connections": (
        "nginx_connections_accepted",
        "nginx_connections_handled",
        "nginx_connections_active",
        "nginx_connections_reading",
        "nginx_connections_writing",
        "nginx_connections_waiting",
        "nginxplus_connections_accepted",
        "nginxplus_connections_active",
        "nginxplus_connections_dropped",
        "nginxplus_connections_idle",
    ),
    "requests": (
        "nginx_http_requests_total",
        "nginxplus_http_requests_total",
        "nginxplus_http_requests_current",
        "nginxplus_server_zone_requests",
        "nginxplus_server_zone_discarded",
        "nginxplus_server_zone_responses",
        "nginxplus_server_zone_responses_codes",
    ),
    "upstreams": tuple(
        _PEER + k
        for k in (
            "state",
            "active",
            "limit",
            "requests",
            "responses",
            "responses_codes",
            "fails",
            "unavail",
            "health_checks_fails",
            "health_checks_unhealthy",
            "ssl_handshakes_failed",
        )
    ),
    "latency": (_PEER + "header_time", _PEER + "response_time"),
}
_CATEGORY = {name: group for group, names in _FOCUS.items() for name in names}
_SAMPLE = re.compile(r"(nginx\w+)(?:\{(.*)\})?\s+(\S+)(?:\s+-?\d+)?")
_PAIR = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"(?:,\s*|$)')


def _labels(text: str) -> tuple[tuple[str, str], ...]:
    labels = {}
    pos = 0
    while pos < len(text):
        match = _PAIR.match(text, pos)
        if not match or match[1] in labels:
            raise ValueError("Invalid metric labels.")
        labels[match[1]] = match[2]
        pos = match.end()
    return tuple(sorted(labels.items()))


def _derive(values: dict[str, float]) -> None:
    accepted = values.get("nginx_connections_accepted")
    handled = values.get("nginx_connections_handled")
    if accepted is not None and handled is not None and accepted >= handled:
        values["derived_unhandled_connections_total"] = accepted - handled
    limit = values.get(_PEER + "limit", 0)
    active = values.get(_PEER + "active")
    if limit > 0 and active is not None and math.isfinite(percent := active / limit * 100):
        values["derived_upstream_limit_percent"] = round(percent, 2)


class NginxClient(MetricsClient):
    """Keep exporter status distinct from NGINX request and peer health."""

    focuses = _FOCUS

    def collect(self, metric: str = "", minutes: int = 30) -> dict[str, Any]:
        del minutes
        if (
            metric
            or not isinstance(self.focus, str)
            or (self.focus and self.focus not in self.focuses)
        ):
            raise ValueError("Invalid NGINX focus.")
        groups: dict[tuple[tuple[str, str], ...], dict[str, float]] = {}
        partial = seen = failed = False
        for line in self.endpoint.fetch(self.path).decode().splitlines():
            if not line.startswith(("nginx_", "nginxplus_")):
                continue
            match = _SAMPLE.fullmatch(line)
            if not match:
                partial = True
                continue
            name, raw, value = match.groups()
            category = _CATEGORY.get(name)
            if not category:
                continue
            number = float(value)
            if (
                not math.isfinite(number)
                or number < 0
                or (category == "health" and number not in (0, 1))
            ):
                partial = True
                continue
            seen = True
            if category == "health" and number == 0:
                failed = True
            if self.focus and category != self.focus and not (category == "health" and number == 0):
                continue
            key = _labels(raw or "")
            if len(groups) >= 512 and key not in groups:
                partial = True
                continue
            group = groups.setdefault(key, {})
            if name in group:
                raise ValueError("Duplicate NGINX series.")
            group[name] = number
        if not seen:
            raise ValueError("No NGINX observations.")
        first: dict[str, dict[str, Any]] = {}
        extra: list[dict[str, Any]] = []
        peers: dict[tuple[tuple[str, str], ...], int] = {}
        for identity, values in groups.items():
            _derive(values)
            # Keep response classes linked to their peer without leaking backend addresses.
            peer = tuple(pair for pair in identity if pair[0] != "code")
            labels = {"group": str(peers.setdefault(peer, len(peers) + 1))} if peer else {}
            for k, v in identity:
                if k == "code" and re.fullmatch(r"[1-5](?:xx|[0-9]{2})", v):
                    labels[k] = v
                if k in {"upstream", "server_zone"} and re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", v):
                    labels[k] = v
            for name, value in values.items():
                row = {"metric": name, "value": value, "labels": labels}
                if name not in first:
                    first[name] = row
                elif len(extra) < 51:
                    extra.append(row)
        rows = [*first.values(), *extra]
        return {
            "samples": rows[:50],
            "partial": partial or failed,
            "truncated": len(rows) > 50,
            "scrape_failed": failed,
            "snapshot_utc": datetime.now(UTC).isoformat(),
        }

    def probe_access(self) -> ProbeResult:
        result = self.read()
        if result.get("scrape_failed"):
            return ProbeResult.failed("Exporter reachable but an NGINX scrape failed.")
        if not result["available"]:
            return ProbeResult.failed(result["error"])
        return ProbeResult.passed("NGINX metrics received.")
