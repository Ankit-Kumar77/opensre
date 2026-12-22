from typing import Any

from core.domain.types.tools import ToolSurface
from core.tool import BaseTool, EvidenceType, SideEffectLevel
from integrations.metrics_endpoint import MetricsEndpoint
from integrations.nginx.client import NginxClient


class NginxMetricsTool(BaseTool):
    """Read one NGINX OSS or Plus exporter snapshot."""

    name = "nginx_metrics"
    source = "nginx"
    description = (
        "Check NGINX exporter scrape health, connections and requests. Plus can also report "
        "response codes, upstream failures, limits and timing. Group IDs apply to this scrape only. "
        "Counters are cumulative. Never infer recent rates or saturation from a single total. "
        "A failed scrape means NGINX evidence may be missing."
    )
    requires = ["nginx"]
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    evidence_type = EvidenceType.METRICS
    side_effect_level = SideEffectLevel.READ_ONLY
    injected_params = ["endpoint"]
    input_schema = {
        "type": "object",
        "properties": {
            "focus": {
                "type": "string",
                "enum": ["", *NginxClient.focuses],
                "default": "",
                "description": "Optional group. Empty returns a NGINX overview. Use a focus to narrow large responses.",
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
        focus: str = "",
        **_kwargs: Any,
    ) -> dict[str, Any]:
        if not isinstance(endpoint, MetricsEndpoint):
            return {
                "source": self.source,
                "available": False,
                "error": "Configure NGINX Prometheus Exporter first.",
            }
        return {"source": self.source, **NginxClient(endpoint, focus=focus).read()}


nginx_metrics = NginxMetricsTool()
