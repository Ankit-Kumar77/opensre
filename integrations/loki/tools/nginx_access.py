"""Summarize JSON access logs without exposing request content."""

from typing import Any

from core.domain.types.tools import ToolSurface
from core.tool import BaseTool, EvidenceType, SideEffectLevel
from integrations.loki import LokiClient, LokiConfig
from integrations.loki.nginx_access import summarize


class LokiNginxAccess(BaseTool):
    """Read an operator-scoped sample of NGINX access logs."""

    name = "loki_nginx_access"
    use_cases = [
        "Compare sampled NGINX response codes and upstream times for slow or failing requests."
    ]
    source = "loki"
    description = (
        "Use only for NGINX JSON access logs in the configured Loki stream. "
        "Summarize status and request_time for up to 40 latest lines, plus optional upstream_status and upstream_response_time attempts. "
        "Sample counts are not traffic rates. Zero parsed requests means insufficient evidence."
    )
    requires = ["loki"]
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    evidence_type = EvidenceType.LOGS
    side_effect_level = SideEffectLevel.READ_ONLY
    injected_params = ["endpoint"]
    input_schema = {
        "type": "object",
        "properties": {
            "minutes": {
                "type": "integer",
                "minimum": 1,
                "maximum": 1440,
                "default": 30,
                "description": "Optional lookback in minutes (default 30).",
            }
        },
        "required": [],
        "additionalProperties": False,
    }
    outputs = {"summary": "Bounded sample counts, status distributions and durations in seconds."}

    def is_available(self, sources: dict[str, Any]) -> bool:
        return self.extract_params(sources)["endpoint"] is not None

    def extract_params(self, sources: dict[str, Any]) -> dict[str, Any]:
        try:
            return {"endpoint": LokiConfig.parse(sources.get(self.source) or {})}
        except ValueError:
            return {"endpoint": None}

    def run(
        self, endpoint: LokiConfig | None = None, minutes: int = 30, **_kwargs: Any
    ) -> dict[str, Any]:
        if not isinstance(endpoint, LokiConfig):
            return {"source": self.source, "available": False, "error": "Configure Loki first."}
        return {
            "source": self.source,
            **summarize(LokiClient(endpoint).read(minutes=minutes, limit=40)),
        }


loki_nginx_access = LokiNginxAccess()
