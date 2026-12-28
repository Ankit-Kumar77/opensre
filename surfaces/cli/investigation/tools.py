"""Per-run views of reviewed diagnostic tools. Never mutate the registry."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from core.tool import RegisteredTool, SideEffectLevel, availability_view
from tools.registry import get_registered_tool


@dataclass(frozen=True)
class Diagnostic:
    arguments: tuple[str, ...]
    observations: tuple[str, ...]
    window: str = ""
    columns: dict[str, tuple[str, ...]] = field(default_factory=dict)
    fixed: dict[str, Any] = field(default_factory=dict)
    context: tuple[str, ...] = ()
    defaults_from: dict[str, str] = field(default_factory=dict)
    parallel_metrics: bool = False


_APPLICATION_FIELDS = (
    "name",
    "namespace",
    "project",
    "destination_namespace",
    "health_status",
    "sync_status",
    "revision",
    "operation_phase",
)


DIAGNOSTICS = {
    "aws_alarm_state": Diagnostic((), ("aws_alarm",), context=("region",)),
    "aws_resource_activity": Diagnostic(
        (), ("aws_activity", "coverage"), "since", context=("region",)
    ),
    "aws_ec2_status": Diagnostic((), ("health",), context=("region", "kind")),
    "aws_eks_health": Diagnostic((), ("health",), context=("region", "kind")),
    "aws_rds_health": Diagnostic((), ("health",), context=("region", "kind")),
    "aws_target_health": Diagnostic((), ("health",), context=("region", "kind")),
    "aws_scaling_health": Diagnostic((), ("health",), context=("region", "kind")),
    "dns_lookup": Diagnostic((), ("checks",), context=("hostname", "record_type", "comparison")),
    "endpoint_check": Diagnostic((), ("checks",)),
    "nginx_metrics": Diagnostic(("focus",), ("samples",), context=("scrape_failed",)),
    "terraform_plan_summary": Diagnostic((), ("terraform_plan", "proposals", "drift")),
    "linux_host_metrics": Diagnostic(("focus",), ("samples",)),
    "aerospike_metrics": Diagnostic(("metric", "focus"), ("samples",), parallel_metrics=True),
    "opentelemetry_metrics": Diagnostic(("metric", "focus"), ("samples",), parallel_metrics=True),
    "yugabytedb_metrics": Diagnostic(("metric", "focus"), ("samples",), parallel_metrics=True),
    "victoriametrics_query_range": Diagnostic(("query",), ("samples",), "minutes"),
    "victoriametrics_lookup": Diagnostic(
        ("action", "query", "label"), ("matches", "samples"), "minutes"
    ),
    "elasticsearch_cluster_health": Diagnostic((), ("health",)),
    "kubernetes_capacity": Diagnostic(("resource",), ("hpa", "pvc")),
    "kubernetes_describe_pod": Diagnostic(
        ("pod_name",),
        ("status", "owner_references", "container_resources"),
        context=("namespace", "name"),
    ),
    "get_redis_server_info": Diagnostic((), ("memory", "clients", "stats")),
    "get_redis_replication": Diagnostic(
        (), ("master", "replicas"), context=("role", "connected_slaves", "master_repl_offset")
    ),
    "get_kafka_topic_health": Diagnostic((), ("topics",), fixed={"topic": "", "limit": 20}),
    "get_kafka_consumer_group_lag": Diagnostic(
        ("group_id",), ("partitions",), context=("group_id",)
    ),
    "argocd_application_status": Diagnostic(
        ("application_name",),
        ("application", "applications", "recent_history"),
        columns={
            "application": _APPLICATION_FIELDS,
            "applications": _APPLICATION_FIELDS,
            "recent_history": ("id", "revision", "deployedAt", "deployStartedAt"),
        },
    ),
    "helm_list_releases": Diagnostic(
        (),
        ("releases",),
        columns={
            "releases": (
                "name",
                "namespace",
                "revision",
                "updated",
                "status",
                "chart",
                "app_version",
            )
        },
        fixed={"all_namespaces": False, "max_releases": 50, "namespace": "default"},
        defaults_from={"namespace": "default_namespace"},
    ),
    "helm_release_history": Diagnostic(
        ("release_name",),
        ("history",),
        columns={"history": ("revision", "updated", "status", "chart", "app_version")},
        context=("release", "namespace"),
    ),
    "list_jenkins_builds": Diagnostic(
        ("job_name",),
        ("builds",),
        columns={"builds": ("job", "number", "status", "building", "timestamp", "duration_ms")},
    ),
    "get_jenkins_pipeline_stages": Diagnostic(("job_name", "build_number"), ("stages",)),
    "query_tempo": Diagnostic(
        ("action", "trace_id", "service", "span_name", "min_duration_ms", "max_duration_ms"),
        ("traces", "spans", "services", "span_names"),
        "time_range_minutes",
    ),
    "kubernetes_list_pods": Diagnostic(("label_selector",), ("pods",)),
    "kubernetes_get_pod_logs": Diagnostic(
        ("pod_name", "container", "previous"),
        ("lines",),
        context=("pod_name", "container", "previous"),
    ),
    "kubernetes_list_nodes": Diagnostic((), ("nodes",)),
    "kubernetes_list_ingresses": Diagnostic((), ("ingresses",)),
    "kubernetes_list_services": Diagnostic(("label_selector",), ("services",)),
    "kubernetes_list_statefulsets": Diagnostic((), ("statefulsets",)),
    "kubernetes_list_deployments": Diagnostic((), ("deployments",)),
    "kubernetes_get_events": Diagnostic(("field_selector",), ("events",)),
    "query_grafana_metrics": Diagnostic(("metric_name", "service_name"), ("metrics",)),
    "query_grafana_annotations": Diagnostic(("tags",), ("annotations",), "time_range_minutes"),
    "loki_nginx_access": Diagnostic((), ("summary",), "minutes"),
    "loki_logs": Diagnostic(
        ("service_name", "namespace", "pod", "contains", "limit"), ("logs",), "minutes"
    ),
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
        params.update(policy.fixed)
        for key, origin in policy.defaults_from.items():
            params[key] = params.get(origin) or policy.fixed[key]
        if policy.window == "since":
            params.update(
                since=(end - timedelta(minutes=minutes)).isoformat(), until=end.isoformat()
            )
        elif policy.window:
            params[policy.window] = minutes
        return params

    return replace(tool, input_schema=schema, extract_params=extract, parallel_safe=False)


def connector(tool: RegisteredTool) -> str:
    """Use the owning integration, not a provider-specific telemetry label."""
    vendor = tool.origin_module.split(".")[1]
    return "opensearch" if vendor == "elasticsearch" else vendor


def diagnostic_tools(
    resolved: dict[str, Any],
    end: datetime,
    minutes: int,
    *,
    allowed_tools: frozenset[str] | None = None,
    parallel_metrics: bool = False,
) -> tuple[RegisteredTool, ...]:
    sources = availability_view(resolved)
    reviewed = []
    for name, policy in DIAGNOSTICS.items():
        if allowed_tools is not None and name not in allowed_tools:
            continue
        tool = get_registered_tool(name)
        if (
            tool is None
            or tool.requires_approval
            or tool.side_effect_level not in {None, SideEffectLevel.READ_ONLY}
            or not tool.origin_module.startswith("integrations.")
        ):
            continue
        owner = connector(tool)
        if owner not in sources and not (owner == "grafana" and "grafana_local" in sources):
            continue
        if not tool.is_available(sources):
            continue
        restricted = _restrict(tool, policy, end, minutes)
        if parallel_metrics and policy.parallel_metrics and tool.parallel_safe:
            restricted = replace(restricted, parallel_safe=True)
        reviewed.append(restricted)
    return tuple(reviewed)
