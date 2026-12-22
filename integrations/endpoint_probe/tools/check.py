from typing import Any

from core.domain.types.tools import ToolSurface
from core.tool import BaseTool, EvidenceType, SideEffectLevel
from integrations.endpoint_probe import EndpointClient, EndpointConfig


class EndpointCheck(BaseTool):
    """Collect connection, certificate and HTTP evidence."""

    name = "endpoint_check"
    source = "endpoint_probe"
    description = (
        "Check the operator-configured endpoint once. TCP measures connection time only. "
        "TLS verifies identity and reports certificate expiry. HTTP(S) uses HEAD without redirects. "
        "Inspect status and stage for failures and http_success for a 2xx response. "
        "A completed probe alone does not prove application health."
    )
    requires = ["endpoint_probe"]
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
        "checks": "Stage timings, failure category, verified TLS metadata and HTTP status when available."
    }

    def is_available(self, sources: dict[str, Any]) -> bool:
        return self.extract_params(sources)["endpoint"] is not None

    def extract_params(self, sources: dict[str, Any]) -> dict[str, Any]:
        try:
            return {"endpoint": EndpointConfig.parse(sources.get(self.source) or {})}
        except ValueError:
            return {"endpoint": None}

    def run(self, endpoint: EndpointConfig | None = None, **_kwargs: Any) -> dict[str, Any]:
        if not isinstance(endpoint, EndpointConfig):
            return {"source": self.source, "available": False, "error": "Configure endpoint first."}
        return {"source": self.source, **EndpointClient(endpoint).read()}


endpoint_check = EndpointCheck()
