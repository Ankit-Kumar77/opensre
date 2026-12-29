from typing import Any

from core.domain.types.tools import ToolSurface
from core.tool import BaseTool, EvidenceType, SideEffectLevel
from integrations.metrics_endpoint import MetricsEndpoint
from integrations.victoriametrics.client import (
    DISCOVERY_LABELS,
    RangeWindow,
    VictoriaMetricsClient,
    VictoriaMetricsLookup,
)


class VictoriaMetricsRangeTool(BaseTool):
    """Query historical VictoriaMetrics time series using MetricsQL, with UTC sample timestamps."""

    name = "victoriametrics_query_range"
    use_cases = [
        "Compare time series across the incident window to locate the start and duration of a change."
    ]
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
        window = _kwargs.get("history_window")
        client = VictoriaMetricsClient(
            endpoint, window=window if isinstance(window, RangeWindow) else None
        )
        return {"source": self.source, **client.read(query, minutes)}


victoriametrics_query_range = VictoriaMetricsRangeTool()


class VictoriaMetricsLookupTool(VictoriaMetricsRangeTool):
    """Discover metrics before querying or compare current and offset expressions."""

    name = "victoriametrics_lookup"
    use_cases = [
        "Find available metrics and labels or check an instant value before choosing a range query."
    ]
    description = "Discover metric names, label names or scoped label values using an optional series selector. For instant, supply a MetricsQL query. Use offset for comparisons."
    input_schema = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["names", "labels", "values", "instant"]},
            "query": {
                "type": "string",
                "description": "Series selector for discovery or required instant expression",
            },
            "label": {
                "type": "string",
                "enum": list(DISCOVERY_LABELS),
                "description": "Required for values",
            },
            "minutes": {"type": "integer", "minimum": 1, "maximum": 1440, "default": 30},
        },
        "required": ["action"],
        "additionalProperties": False,
    }
    outputs = {"matches": "Discovered names or values", "samples": "Current query observations"}

    def run(
        self,
        endpoint: MetricsEndpoint | None = None,
        query: str = "",
        minutes: int = 30,
        action: str = "",
        label: str = "",
        **_kwargs: Any,
    ) -> dict[str, Any]:
        if not isinstance(endpoint, MetricsEndpoint):
            return {
                "source": self.source,
                "available": False,
                "error": "Configure VictoriaMetrics first.",
            }
        return {
            "source": self.source,
            **VictoriaMetricsLookup(endpoint, action, label).read(query, minutes),
        }


victoriametrics_lookup = VictoriaMetricsLookupTool()
