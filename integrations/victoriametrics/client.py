"""Historical observations from the VictoriaMetrics range API."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from integrations.metrics_endpoint import MetricsClient, MetricsEndpoint, metric_sample
from integrations.probes import ProbeResult


def _environment(labels: dict[str, Any]) -> dict[str, Any]:
    """Retain only safe environment identifiers. Ambiguous values cannot join other sources."""
    values = [labels[k] for k in ("environment", "env") if k in labels]
    if not values:
        return {}
    if any(
        not isinstance(v, str)
        or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,127}", v)
        or v.lower() in {"unknown", "none", "null", "redacted", "undefined"}
        or v != values[0]
        for v in values
    ):
        return {"ambiguous_environment": True}
    return {"environment": values[0]}


@dataclass(slots=True)
class RangeWindow:
    """One host-selected read. Keep full labels private for exact series matching."""

    end: int
    count: int = field(default=0, init=False)
    _labels: dict[str, str] | None = field(default=None, init=False, repr=False)

    def identify(self, series: list[Any]) -> None:
        self.count = len(series)
        self._labels = None
        if self.count == 1:
            labels = series[0]["metric"]
            if not isinstance(labels, dict) or not all(isinstance(v, str) for v in labels.values()):
                raise ValueError("Invalid series identity.")
            self._labels = labels

    def matches(self, other: RangeWindow) -> bool:
        return self._labels is not None and self._labels == other._labels


class VictoriaMetricsClient(MetricsClient):
    path = "/api/v1/query_range"

    def __init__(self, endpoint: MetricsEndpoint, *, window: RangeWindow | None = None) -> None:
        super().__init__(endpoint)
        self.window = window

    def collect(self, metric: str = "", minutes: int = 30) -> dict[str, Any]:
        if (
            not isinstance(metric, str)
            or not 1 <= len(metric.strip()) <= 2048
            or type(minutes) is not int
            or not 1 <= minutes <= 1440
        ):
            raise ValueError("Provide a query and a range of 1 to 1440 minutes.")
        end = self.window.end if self.window else int(datetime.now(UTC).timestamp())
        start = end - minutes * 60
        step = max(60, minutes * 2)
        payload = json.loads(
            self.endpoint.fetch(
                self.path,
                {
                    "query": metric,
                    "start": str(start),
                    "end": str(end),
                    "step": str(step),
                    "timeout": "5s",
                },
            )
        )
        if payload["status"] != "success" or payload["data"]["resultType"] != "matrix":
            raise ValueError("Expected a successful range response.")
        series = payload["data"]["result"]
        if not isinstance(series, list):
            raise ValueError("Invalid matrix.")
        if self.window:
            self.window.identify(series)
        rows = []
        truncated = len(series) > 10
        for item in series[:10]:
            labels = item["metric"]
            values = item["values"]
            if not isinstance(labels, dict) or not isinstance(values, list):
                raise ValueError("Invalid series.")
            truncated = truncated or len(values) > 31
            environment = _environment(labels)
            for ts, value in values[:31]:
                if not start <= ts <= end:
                    raise ValueError("Sample outside requested window.")
                rows.append(
                    {
                        "unix_seconds": ts,
                        **environment,
                        **metric_sample(labels.get("__name__", "expression"), labels, value),
                    }
                )
        return {
            "samples": rows,
            "start": start,
            "end": end,
            "step": step,
            "truncated": truncated,
            "partial": bool(payload.get("isPartial") or payload.get("warnings")),
        }

    def probe_access(self) -> ProbeResult:
        result = self.read("vector(1)", 1)
        if result["available"] and result["samples"]:
            return ProbeResult.passed("Range query responded.")
        return ProbeResult.failed("Check VictoriaMetrics range endpoint and access.")


DISCOVERY_LABELS = (
    "cluster",
    "namespace",
    "service",
    "pod",
    "job",
    "instance",
    "node",
    "container",
)


class VictoriaMetricsLookup(MetricsClient):
    """Bounded current values or label discovery on the same tenant prefix."""

    def __init__(self, endpoint: MetricsEndpoint, action: str, label: str) -> None:
        super().__init__(endpoint)
        self.action = action
        self.label = label

    def collect(self, metric: str = "", minutes: int = 30) -> dict[str, Any]:
        if (
            not isinstance(metric, str)
            or len(metric) > 2048
            or type(minutes) is not int
            or not 1 <= minutes <= 1440
        ):
            raise ValueError("Invalid lookup")
        end = int(datetime.now(UTC).timestamp())
        params = {"timeout": "5s"}
        if self.action == "instant" and metric.strip():
            path = "/api/v1/query"
            params.update(query=metric, time=str(end))
        elif self.action in ("names", "labels", "values"):
            label = "__name__" if self.action == "names" else self.label
            if self.action == "labels":
                path = "/api/v1/labels"
            elif isinstance(label, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", label):
                if self.action == "values" and label not in DISCOVERY_LABELS:
                    raise ValueError("Unsupported label")
                path = f"/api/v1/label/{label}/values"
            else:
                raise ValueError("Invalid label")
            params.update(start=str(end - minutes * 60), end=str(end), limit="51")
            if metric.strip():
                params["match[]"] = metric
        else:
            raise ValueError("Invalid action or missing query")
        payload = json.loads(self.endpoint.fetch(path, params))
        if not isinstance(payload, dict) or payload.get("status") != "success":
            raise ValueError("Invalid response")
        data = payload["data"]
        partial = bool(payload.get("isPartial") or payload.get("warnings"))
        if self.action != "instant":
            if not isinstance(data, list) or not all(isinstance(v, str) for v in data[:50]):
                raise ValueError("Invalid discovery response")
            return {
                "matches": [v[:160] for v in data[:50]],
                "truncated": len(data) > 50 or any(len(v) > 160 for v in data[:50]),
                "partial": partial,
            }
        if not isinstance(data, dict) or data.get("resultType") not in ("vector", "scalar"):
            raise ValueError("Invalid instant response")
        series = data["result"]
        if data["resultType"] == "scalar":
            series = [{"metric": {}, "value": series}]
        if not isinstance(series, list):
            raise ValueError("Invalid series")
        samples = []
        for row in series[:10]:
            if (
                not isinstance(row, dict)
                or not isinstance(row.get("metric"), dict)
                or not isinstance(row.get("value"), list)
            ):
                raise ValueError("Invalid row")
            ts, value = row["value"]
            if type(ts) not in (float, int) or not 0 <= ts <= end:
                raise ValueError("Invalid timestamp")
            labels = row["metric"]
            samples.append(
                {
                    "unix_seconds": ts,
                    **_environment(labels),
                    **metric_sample(labels.get("__name__", "expression"), labels, value),
                }
            )
        return {"samples": samples, "truncated": len(series) > 10, "partial": partial}
