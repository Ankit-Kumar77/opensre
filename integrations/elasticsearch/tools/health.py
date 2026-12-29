"""Read cluster-wide shard counters without index content."""

from typing import Any

from core.tool import BaseTool, SideEffectLevel, ToolSurface
from core.tool_framework.utils import tool_unavailable
from integrations.elasticsearch._client import make_client


class ElasticsearchHealthTool(BaseTool):
    name = "elasticsearch_cluster_health"
    use_cases = ["Check for unassigned shards or a cluster backlog when search or indexing slows."]
    source = "elasticsearch"
    description = "Read Elasticsearch or OpenSearch cluster health, node counts, pending tasks and shard allocation counters. Requires cluster monitoring access."
    requires = ["opensearch"]
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    side_effect_level = SideEffectLevel.READ_ONLY
    injected_params = ["url", "api_key", "username", "password"]
    input_schema = {
        "type": "object",
        "properties": {},
        "required": [],
        "additionalProperties": False,
    }
    outputs = {"health": "Reported cluster and shard counters"}

    def is_available(self, sources: dict[str, Any]) -> bool:
        config = sources.get("opensearch") or {}
        return bool(config.get("connection_verified") and config.get("url"))

    def extract_params(self, sources: dict[str, Any]) -> dict[str, Any]:
        return {key: sources["opensearch"].get(key) for key in self.injected_params}

    def run(
        self,
        url: str | None = None,
        api_key: str | None = None,
        username: str | None = None,
        password: str | None = None,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        client = make_client(url, api_key, username, password)
        if client is None:
            return tool_unavailable(self.source, "Configure OpenSearch first.")
        try:
            result = client.get_cluster_health()
            if not result.pop("success", False):
                return tool_unavailable(
                    self.source, "Cluster health unavailable. Check monitoring access."
                )
            return {
                "source": self.source,
                "available": True,
                "health": result,
                "partial": "unassigned_shards" not in result,
            }
        finally:
            client.close()


elasticsearch_cluster_health = ElasticsearchHealthTool()
