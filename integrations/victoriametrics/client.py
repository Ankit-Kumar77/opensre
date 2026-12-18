"""Historical observations from the VictoriaMetrics range API."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from integrations.metrics_endpoint import MetricsClient, metric_sample
from integrations.probes import ProbeResult


class VictoriaMetricsClient(MetricsClient):
    path = "/api/v1/query_range"

    def collect(self, metric: str = "", minutes: int = 30) -> dict[str, Any]:
        if (
            not isinstance(metric, str)
            or not 1 <= len(metric.strip()) <= 2048
            or type(minutes) is not int
            or not 1 <= minutes <= 1440
        ):
            raise ValueError("Provide a query and a range of 1 to 1440 minutes.")
        end = int(datetime.now(UTC).timestamp())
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
        rows = []
        truncated = len(series) > 10
        for item in series[:10]:
            labels = item["metric"]
            values = item["values"]
            if not isinstance(labels, dict) or not isinstance(values, list):
                raise ValueError("Invalid series.")
            truncated = truncated or len(values) > 31
            for ts, value in values[:31]:
                if not start <= ts <= end:
                    raise ValueError("Sample outside requested window.")
                rows.append(
                    {
                        "unix_seconds": ts,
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
