from typing import Any

from core.domain.types.tools import ToolSurface
from core.tool import BaseTool, EvidenceType, SideEffectLevel
from integrations.metrics_endpoint import MetricsEndpoint
from integrations.opentelemetry.client import OpenTelemetryClient


class OpenTelemetryMetricsTool(BaseTool):
    """Read current OpenTelemetry Collector internal metrics for receiver, queue and exporter health."""

    name = "opentelemetry_metrics"
    source = "opentelemetry"
    description = "Read current OpenTelemetry Collector internal metrics for receiver, queue and exporter health."
    requires = ["opentelemetry"]
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    evidence_type = EvidenceType.METRICS
    side_effect_level = SideEffectLevel.READ_ONLY
    injected_params = ["endpoint"]
    input_schema = {
        "type": "object",
        "properties": {
            "focus": {
                "type": "string",
                "enum": ["", *OpenTelemetryClient.focuses],
                "default": "",
                "description": "Optional diagnostic group. Filters intersect the metric prefix. A snapshot cannot establish a rate or trend.",
            },
            "metric": {
                "type": "string",
                "default": "",
                "description": "Optional metric name prefix, empty for first 50 samples.",
            },
        },
        "required": [],
        "additionalProperties": False,
    }
    outputs = {"samples": "Bounded metric observations with selected labels."}

    def is_available(self, sources: dict[str, Any]) -> bool:
        return self.extract_params(sources)["endpoint"] is not None

    def extract_params(self, sources: dict[str, Any]) -> dict[str, Any]:
        try:
            return {"endpoint": MetricsEndpoint.parse(sources.get(self.source) or {})}
        except ValueError:
            return {"endpoint": None}

    def run(
        self,
        endpoint: MetricsEndpoint | None = None,
        metric: str = "",
        focus: str = "",
        **_kwargs: Any,
    ) -> dict[str, Any]:
        if not isinstance(endpoint, MetricsEndpoint):
            return {
                "source": self.source,
                "available": False,
                "error": "Configure OpenTelemetry Collector first.",
            }
        return {"source": self.source, **OpenTelemetryClient(endpoint, focus=focus).read(metric)}


opentelemetry_metrics = OpenTelemetryMetricsTool()
