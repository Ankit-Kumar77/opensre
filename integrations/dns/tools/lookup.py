"""Read only the DNS question fixed by the operator."""

from typing import Any

from core.domain.types.tools import ToolSurface
from core.tool import BaseTool, EvidenceType, SideEffectLevel
from integrations.dns import DNSClient, DNSConfig


class DNSLookup(BaseTool):
    """Collect bounded DNS resolution evidence."""

    name = "dns_lookup"
    source = "dns"
    description = (
        "Compare the configured DNS name and record across approved resolvers. "
        "Report resolution status, elapsed milliseconds, TTL and optional expected-set match. "
        "Differences can reflect split DNS or load balancing. A single sample cannot establish a trend."
    )
    requires = ["dns"]
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    evidence_type = EvidenceType.TOPOLOGY
    side_effect_level = SideEffectLevel.READ_ONLY
    injected_params = ["endpoint"]
    input_schema = {
        "type": "object",
        "properties": {},
        "required": [],
        "additionalProperties": False,
    }
    outputs = {
        "checks": "One observation per resolver in configured order.",
        "comparison": "same, different or unknown",
    }

    def is_available(self, sources: dict[str, Any]) -> bool:
        return self.extract_params(sources)["endpoint"] is not None

    def extract_params(self, sources: dict[str, Any]) -> dict[str, Any]:
        try:
            return {"endpoint": DNSConfig.parse(sources.get(self.source) or {})}
        except ValueError:
            return {"endpoint": None}

    def run(self, endpoint: DNSConfig | None = None, **_kwargs: Any) -> dict[str, Any]:
        if not isinstance(endpoint, DNSConfig):
            return {"source": self.source, "available": False, "error": "Configure DNS first."}
        return {"source": self.source, **DNSClient(endpoint).read()}


dns_lookup = DNSLookup()
