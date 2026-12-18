"""Per-run views of reviewed diagnostic tools. Never mutate the registry."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from core.tool import RegisteredTool, SideEffectLevel
from core.tool.execution import availability_view
from tools.registry import get_registered_tool


@dataclass(frozen=True)
class Diagnostic:
    arguments: tuple[str, ...]
    observations: tuple[str, ...]
    window: str = ""


DIAGNOSTICS = {
    "aerospike_metrics": Diagnostic(("metric",), ("samples",)),
    "opentelemetry_metrics": Diagnostic(("metric",), ("samples",)),
    "yugabytedb_metrics": Diagnostic(("metric",), ("samples",)),
    "victoriametrics_query_range": Diagnostic(("query",), ("samples",), "minutes"),
    "kubernetes_list_pods": Diagnostic(("label_selector",), ("pods",)),
    "kubernetes_get_pod_logs": Diagnostic(("pod_name", "container"), ("lines",)),
    "kubernetes_list_nodes": Diagnostic((), ("nodes",)),
    "kubernetes_list_services": Diagnostic(("label_selector",), ("services",)),
    "kubernetes_list_statefulsets": Diagnostic((), ("statefulsets",)),
    "kubernetes_list_deployments": Diagnostic((), ("deployments",)),
    "kubernetes_get_events": Diagnostic(("field_selector",), ("events",)),
    "query_grafana_metrics": Diagnostic(("metric_name", "service_name"), ("metrics",)),
    "query_grafana_annotations": Diagnostic(("tags",), ("annotations",), "time_range_minutes"),
    "query_grafana_logs": Diagnostic(
        ("service_name", "pipeline_name"), ("logs",), "time_range_minutes"
    ),
    "query_grafana_traces": Diagnostic(("service_name",), ("traces",)),
    "query_elasticsearch_logs": Diagnostic(
        ("query",), ("logs", "error_logs"), "time_range_minutes"
    ),
    "alertmanager_alerts": Diagnostic(("active", "silenced", "inhibited"), ("alerts",)),
    "get_git_deploy_timeline": Diagnostic((), ("commits",), "since"),
    "get_postgresql_server_status": Diagnostic((), ("connections", "database_stats")),
    "get_mysql_server_status": Diagnostic((), ("connections", "metrics")),
}


def _restrict(
    tool: RegisteredTool, policy: Diagnostic, end: datetime, minutes: int
) -> RegisteredTool:
    schema = tool.public_input_schema
    schema["properties"] = {k: v for k, v in schema["properties"].items() if k in policy.arguments}
    schema["required"] = [k for k in schema.get("required", []) if k in policy.arguments]
    schema["additionalProperties"] = False

    def extract(sources: dict[str, dict]) -> dict[str, Any]:
        params = tool.extract_params(sources)
        if policy.window == "since":
            params.update(
                since=(end - timedelta(minutes=minutes)).isoformat(), until=end.isoformat()
            )
        elif policy.window:
            params[policy.window] = minutes
        return params

    return replace(tool, input_schema=schema, extract_params=extract, parallel_safe=False)


def diagnostic_tools(
    resolved: dict[str, Any], end: datetime, minutes: int
) -> tuple[RegisteredTool, ...]:
    sources = availability_view(resolved)
    reviewed = []
    for name, policy in DIAGNOSTICS.items():
        tool = get_registered_tool(name)
        if (
            tool is None
            or tool.requires_approval
            or tool.side_effect_level not in {None, SideEffectLevel.READ_ONLY}
            or not tool.origin_module.startswith("integrations.")
            or not tool.is_available(sources)
        ):
            continue
        reviewed.append(_restrict(tool, policy, end, minutes))
    return tuple(reviewed)
