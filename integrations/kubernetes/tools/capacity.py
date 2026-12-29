"""Read namespace-scoped autoscaling and persistent storage observations."""

from typing import Any

from core.tool import BaseTool, SideEffectLevel, ToolSurface, report_run_error
from core.tool_framework.utils import tool_unavailable
from integrations.config_models import KubernetesIntegrationConfig
from integrations.kubernetes.client import KubernetesClient


class KubernetesCapacityTool(BaseTool):
    name = "kubernetes_capacity"
    use_cases = ["Check autoscaling conditions or storage claims when pods cannot scale or start."]
    source = "kubernetes"
    description = "Inspect HPA replica targets and scaling conditions or PVC binding and capacity in the configured namespace."
    requires = ["kubernetes"]
    surfaces = (ToolSurface.CHAT, ToolSurface.ACTION)
    side_effect_level = SideEffectLevel.READ_ONLY
    injected_params = ["config"]
    input_schema = {
        "type": "object",
        "properties": {"resource": {"type": "string", "enum": ["hpa", "pvc"]}},
        "required": ["resource"],
        "additionalProperties": False,
    }
    outputs = {"hpa": "Scaling status", "pvc": "Claim status and capacity"}

    def is_available(self, sources: dict[str, Any]) -> bool:
        k = sources.get(self.source) or {}
        return bool(k.get("kubeconfig") or k.get("kubeconfig_path"))

    def extract_params(self, sources: dict[str, Any]) -> dict[str, Any]:
        values = sources[self.source]
        return {
            "config": {
                k: values[k]
                for k in ("kubeconfig", "kubeconfig_path", "context", "namespace")
                if k in values
            }
        }

    def run(
        self, resource: str, config: dict[str, Any] | None = None, **_kwargs: Any
    ) -> dict[str, Any]:
        if not config or resource not in ("hpa", "pvc"):
            return tool_unavailable(self.source, "Configure Kubernetes and select hpa or pvc.")
        try:
            with KubernetesClient(KubernetesIntegrationConfig.model_validate(config)) as client:
                return {"source": self.source, "available": True, **client.capacity(resource)}
        except Exception:
            # SDK and validation errors may contain credentials or response bodies.
            # Report outside the handler to avoid chaining the original exception.
            pass
        report_run_error(
            RuntimeError("Kubernetes capacity read failed"),
            tool_name=self.name,
            source=self.source,
            component=__name__,
            method="run",
        )
        return tool_unavailable(
            self.source,
            "Capacity data unavailable. Check namespace read access and Kubernetes connectivity.",
        )


kubernetes_capacity = KubernetesCapacityTool()
