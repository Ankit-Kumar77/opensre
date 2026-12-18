from typing import Any

from core.domain.types.tools import ToolSurface
from core.tool import BaseTool, EvidenceType, SideEffectLevel
from integrations.metrics_endpoint import MetricsEndpoint
from integrations.victoriametrics.client import VictoriaMetricsClient


class VictoriaMetricsRangeTool(BaseTool):
    """Query historical VictoriaMetrics time series using MetricsQL, with UTC sample timestamps."""

    name = "victoriametrics_query_range"
    source = "victoriametrics"
    description = (
        "Query historical VictoriaMetrics time series using MetricsQL, with UTC sample timestamps."
    )
    requires = ["victoriametrics"]
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    evidence_type = EvidenceType.METRICS
    side_effect_level = SideEffectLevel.READ_ONLY
    injected_params = ["endpoint"]
    input_schema = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "MetricsQL expression"},
            "minutes": {
                "type": "integer",
                "minimum": 1,
                "maximum": 1440,
                "default": 30,
                "description": "Minutes ending now",
            },
        },
        "required": ["query"],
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
        query: str = "",
        minutes: int = 30,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        if not isinstance(endpoint, MetricsEndpoint):
            return {
                "source": self.source,
                "available": False,
                "error": "Configure VictoriaMetrics first.",
            }
        return {"source": self.source, **VictoriaMetricsClient(endpoint).read(query, minutes)}


victoriametrics_query_range = VictoriaMetricsRangeTool()
