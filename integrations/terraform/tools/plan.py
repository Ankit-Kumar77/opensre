from typing import Any

from core.domain.types.tools import ToolSurface
from core.tool import BaseTool, EvidenceType, SideEffectLevel
from integrations.terraform import TerraformClient, TerraformConfig


class TerraformPlanSummary(BaseTool):
    """Read the configured plan export without executing Terraform."""

    name = "terraform_plan_summary"
    source = "terraform"
    description = (
        "Summarize resource proposals, destructive replacements and separately reported drift from the configured Terraform plan. "
        "Indexes are zero-based in resource_changes and resource_drift. Plan time is not apply or drift occurrence time. "
        "A plan cannot establish deployment, live state or causality. Service identity is operator supplied."
    )
    requires = ["terraform"]
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    evidence_type = EvidenceType.DEPLOYMENT_METADATA
    side_effect_level = SideEffectLevel.READ_ONLY
    injected_params = ["endpoint"]
    input_schema = {
        "type": "object",
        "properties": {},
        "required": [],
        "additionalProperties": False,
    }
    outputs = {
        "terraform_plan": "Plan metadata and aggregate action counts.",
        "proposals": "Prioritized planned changes.",
        "drift": "Separately reported drift.",
    }

    def is_available(self, sources: dict[str, Any]) -> bool:
        return self.extract_params(sources)["endpoint"] is not None

    def extract_params(self, sources: dict[str, Any]) -> dict[str, Any]:
        try:
            return {"endpoint": TerraformConfig.parse(sources.get(self.source) or {})}
        except ValueError:
            return {"endpoint": None}

    def run(self, endpoint: TerraformConfig | None = None, **_kwargs: Any) -> dict[str, Any]:
        if not isinstance(endpoint, TerraformConfig):
            return {
                "source": self.source,
                "available": False,
                "error": "Configure Terraform first.",
            }
        return {"source": self.source, **TerraformClient(endpoint).read()}


terraform_plan_summary = TerraformPlanSummary()
