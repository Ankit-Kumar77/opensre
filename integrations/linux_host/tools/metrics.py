from typing import Any

from core.domain.types.tools import ToolSurface
from core.tool import BaseTool, EvidenceType, SideEffectLevel
from integrations.linux_host.client import LinuxHostClient
from integrations.metrics_endpoint import MetricsEndpoint


class LinuxHostMetricsTool(BaseTool):
    """Read a single Linux Node Exporter snapshot for load, blocked tasks, memory, filesystem capacity, disk IO, network errors and kernel resources. Derived percentages use matching labels. Counters are cumulative, never infer recent rates or CPU utilization from one snapshot."""

    name = "linux_host_metrics"
    source = "linux_host"
    description = "Read a single Linux Node Exporter snapshot for load, blocked tasks, memory, filesystem capacity, disk IO, network errors and kernel resources. Derived percentages use matching labels. Counters are cumulative, never infer recent rates or CPU utilization from one snapshot."
    requires = ["linux_host"]
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    evidence_type = EvidenceType.METRICS
    side_effect_level = SideEffectLevel.READ_ONLY
    injected_params = ["endpoint"]
    input_schema = {
        "type": "object",
        "properties": {
            "focus": {
                "type": "string",
                "enum": ["", *LinuxHostClient.focuses],
                "default": "",
                "description": "Optional group. Empty returns a host overview. Use a focus to narrow large responses.",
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
                "error": "Configure Linux Node Exporter first.",
            }
        return {"source": self.source, **LinuxHostClient(endpoint, focus=focus).read()}


linux_host_metrics = LinuxHostMetricsTool()
