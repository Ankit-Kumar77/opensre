"""Exercise real catalog, restricted registry and evidence paths with offline transports."""

import json
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import dns.message
import dns.query
import dns.rrset
import pytest

from config.constants.aws import AWS_DIAGNOSTICS_ENV
from core.domain.correlation.incident_timeline import IncidentTimeline
from core.llm.types import ToolCall
from core.tool import ToolExecutionHooks, availability_view
from core.tool.execution import execute_tool_calls
from integrations.catalog import classify_integrations, load_env_integrations
from integrations.kubernetes.client import KubernetesClient
from integrations.loki import LokiClient
from integrations.metrics_endpoint import MetricsEndpoint
from surfaces.cli.investigation.evidence import EvidenceLedger
from surfaces.cli.investigation.signals import signals
from surfaces.cli.investigation.tools import diagnostic_tools


def _resolve(settings: dict[str, Any]) -> dict[str, Any]:
    return classify_integrations(
        [{"service": s, "credentials": c, "status": "active"} for s, c in settings.items()]
    )


def _run(source: dict[str, Any], name: str, **args: Any) -> Any:
    tools = diagnostic_tools(source, datetime.now(UTC), 23)
    ledger = EvidenceLedger()
    return execute_tool_calls(
        [ToolCall("id", name, args)],
        list(tools),
        source,
        hooks=ToolExecutionHooks(before_tool_call=ledger.before, after_tool_call=ledger.after),
    )[0]


def test_scoped_registry_uses_real_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KAFKA_BOOTSTRAP_SERVERS", "broker.invalid:9092")
    monkeypatch.setenv("KAFKA_SASL_PASSWORD", "private-value")
    resolved = classify_integrations(
        [r for r in load_env_integrations() if r["service"] == "kafka"]
    )
    resolved.update(
        _resolve(
            {
                "redis": {"host": "cache.invalid"},
                "argocd": {"base_url": "https://deploy.invalid", "bearer_token": "private-value"},
                "jenkins": {
                    "base_url": "https://ci.invalid",
                    "username": "fixture",
                    "api_token": "private-value",
                },
                "tempo": {"url": "https://tempo.invalid"},
                "helm": {"default_namespace": "payments"},
                "kubernetes": {"kubeconfig_path": "fixture", "namespace": "payments"},
                "opensearch": {"url": "https://search.invalid"},
                "victoriametrics": {"base_url": "https://vm.invalid"},
            }
        )
    )
    tools = {t.name: t for t in diagnostic_tools(resolved, datetime.now(UTC), 23)}
    assert {
        "get_redis_server_info",
        "get_redis_replication",
        "get_kafka_topic_health",
        "get_kafka_consumer_group_lag",
        "argocd_application_status",
        "helm_list_releases",
        "helm_release_history",
        "list_jenkins_builds",
        "get_jenkins_pipeline_stages",
        "query_tempo",
        "kubernetes_capacity",
        "kubernetes_describe_pod",
        "elasticsearch_cluster_health",
        "victoriametrics_lookup",
    } <= tools.keys()
    view = availability_view(resolved)
    for tool in tools.values():
        assert tool.validate_public_input(
            {
                "url": "https://untrusted.invalid",
                "namespace": "other",
                "helm_path": "other",
                "password": "secret",
            }
        )
    helm = tools["helm_list_releases"].extract_params(view)
    assert not helm["all_namespaces"] and helm["namespace"] == "payments"
    assert tools["helm_release_history"].validate_public_input({}) is not None
    kafka = tools["get_kafka_topic_health"]
    assert kafka.validate_public_input({"topic": "unknown"}) is not None
    assert kafka.extract_params(view)["sasl_password"] == "private-value"
    assert tools["query_tempo"].extract_params(view)["time_range_minutes"] == 23
    assert "helm_get_release_values" not in tools


@pytest.mark.parametrize(
    ("vendor", "focus", "metric"),
    [
        ("opentelemetry", "queues", "otelcol_exporter_queue_size"),
        ("yugabytedb", "tablets", "yb_master_leaderless_tablets"),
        ("aerospike", "writes", "aerospike_namespace_stop_writes"),
    ],
)
def test_focus_reaches_late_metric_families(
    monkeypatch: pytest.MonkeyPatch, vendor: str, focus: str, metric: str
) -> None:
    def fetch(*args: Any) -> bytes:
        return (
            (metric + '_count{token="private-value"} 1\n') * 60 + metric + '{cluster="east"} 0\n'
        ).encode()

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    sources = _resolve({vendor: {"base_url": "https://metrics.invalid"}})
    result = _run(sources, vendor + "_metrics", focus=focus)
    assert result.details["status"] == "partial"
    assert (
        metric in result.content
        and "east" in result.content
        and "private-value" not in result.content
    )
    assert result.details["counts"] == {"samples": 50}


def test_lookup_is_bounded_and_tenant_scoped(monkeypatch: pytest.MonkeyPatch) -> None:
    def fetch(self: MetricsEndpoint, path: str, params: dict[str, str]) -> bytes:
        assert self.base_url.endswith("/tenant")
        if path == "/api/v1/query":
            return json.dumps(
                {
                    "status": "success",
                    "data": {
                        "resultType": "vector",
                        "result": [
                            {
                                "metric": {"job": "api", "token": "private-value"},
                                "value": [int(params["time"]), "0"],
                            }
                        ],
                    },
                }
            ).encode()
        assert path == "/api/v1/label/__name__/values" and params["limit"] == "51"
        assert int(params["end"]) - int(params["start"]) == 23 * 60
        return json.dumps({"status": "success", "data": ["up"] * 51}).encode()

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    sources = _resolve({"victoriametrics": {"base_url": "https://vm.invalid/tenant"}})
    names = _run(sources, "victoriametrics_lookup", action="names")
    assert names.details["status"] == "partial" and names.details["counts"] == {"matches": 50}
    point = _run(sources, "victoriametrics_lookup", action="instant", query="up")
    assert point.details["status"] == "observed" and "private-value" not in point.content
    assert _run(sources, "victoriametrics_lookup", action="values", label="token").is_error


def test_tempo_preserves_trace_links_and_removes_attributes() -> None:
    sources = _resolve({"tempo": {"url": "https://tempo.invalid"}})
    span = {
        "traceId": "abcd",
        "spanId": "12",
        "parentSpanId": "34",
        "name": "checkout",
        "attributes": [{"key": "details", "value": {"stringValue": "private-value"}}],
        "status": {"code": 2},
    }
    with patch("integrations.tempo.client.httpx.get") as get:
        get.return_value.json.return_value = {
            "resourceSpans": [{"scopeSpans": [{"spans": [span]}]}]
        }
        result = _run(sources, "query_tempo", action="get_trace", trace_id="abcd")
        assert "parent_span_id" in result.content and "private-value" not in result.content
        assert _run(sources, "query_tempo", action="get_trace", trace_id="../metrics").is_error
        assert get.call_count == 1


def test_capacity_and_previous_logs_stay_in_namespace() -> None:
    sources = _resolve({"kubernetes": {"kubeconfig_path": "fixture", "namespace": "payments"}})
    core = MagicMock()
    core.read_namespaced_pod_log.return_value.data = b"prior crash"
    claim = SimpleNamespace(
        metadata=SimpleNamespace(name="data", namespace="payments"),
        spec=SimpleNamespace(storage_class_name="ssd", resources=None),
        status=SimpleNamespace(phase="Pending"),
    )
    core.list_namespaced_persistent_volume_claim.return_value = SimpleNamespace(
        items=[claim], metadata=SimpleNamespace(_continue="next")
    )
    with patch.object(KubernetesClient, "_get_clients", return_value=(core, None, None)):
        result = _run(sources, "kubernetes_capacity", resource="pvc")
        assert result.details["status"] == "partial" and "Pending" in result.content
        assert (
            core.list_namespaced_persistent_volume_claim.call_args.kwargs["namespace"] == "payments"
        )
        logs = _run(sources, "kubernetes_get_pod_logs", pod_name="cart", previous=True)
        assert "prior crash" in logs.content
        kwargs = core.read_namespaced_pod_log.call_args.kwargs
        assert (
            kwargs["previous"] and kwargs["namespace"] == "payments" and kwargs["limit_bytes"] > 0
        )


def test_cluster_monitor_access_failure_does_not_fabricate_health() -> None:
    sources = _resolve({"opensearch": {"url": "https://search.invalid"}})
    with patch("integrations.elasticsearch.client.ElasticsearchClient._get_client") as client:
        response = client.return_value.get.return_value
        response.json.return_value = {
            "status": "yellow",
            "unassigned_shards": 3,
            "relocating_shards": 1,
        }
        result = _run(sources, "elasticsearch_cluster_health")
        assert "unassigned_shards" in result.content and "relocating_shards" in result.content
        response.json.return_value = {"timed_out": True, "status": "green"}
        assert _run(sources, "elasticsearch_cluster_health").details["status"] == "unavailable"


def test_helm_history_rejects_flags_and_keeps_namespace() -> None:
    sources = _resolve({"helm": {"default_namespace": "payments"}})
    with (
        patch("integrations.helm.client.HelmClient._resolved_helm_path", return_value="helm"),
        patch(
            "integrations.helm.client.HelmClient._run",
            return_value=(
                0,
                '[{"revision":3,"status":"failed","description":"private-value"}]',
                "",
            ),
        ) as run,
    ):
        invalid = _run(sources, "helm_release_history", release_name="--help")
        assert invalid.is_error
        run.assert_not_called()
        result = _run(sources, "helm_release_history", release_name="api")
        assert "failed" in result.content and "private-value" not in result.content
        assert run.call_args.args[0][:4] == ["history", "api", "-n", "payments"]


def test_argo_history_excludes_deployment_payloads() -> None:
    sources = _resolve(
        {"argocd": {"base_url": "https://deploy.invalid", "bearer_token": "private-value"}}
    )
    summary = {
        "success": True,
        "application": {"name": "cart", "sync_status": "Synced", "repo_url": "private-value"},
        "recent_history": [
            {"revision": "deadbeef", "source": {"helm": {"values": "private-value"}}}
        ],
    }
    with patch(
        "integrations.argocd.client.ArgoCDClient.get_application_summary", return_value=summary
    ):
        result = _run(sources, "argocd_application_status", application_name="cart")
        assert "deadbeef" in result.content and "Synced" in result.content
        assert "private-value" not in result.content


def test_hpa_limits_and_conditions() -> None:
    sources = _resolve({"kubernetes": {"kubeconfig_path": "fixture", "namespace": "payments"}})
    hpa = SimpleNamespace(
        metadata=SimpleNamespace(name="cart", namespace="payments"),
        spec=SimpleNamespace(
            scale_target_ref=SimpleNamespace(name="cart", kind="Deployment"),
            min_replicas=2,
            max_replicas=10,
        ),
        status=SimpleNamespace(
            current_replicas=10,
            desired_replicas=10,
            conditions=[
                SimpleNamespace(type="ScalingLimited", status="True", reason="TooManyReplicas")
            ],
        ),
    )
    with (
        patch.object(KubernetesClient, "_get_clients", return_value=(MagicMock(), None, None)),
        patch("integrations.kubernetes.client.k8s_client.AutoscalingV2Api") as api,
    ):
        api.return_value.list_namespaced_horizontal_pod_autoscaler.return_value = SimpleNamespace(
            items=[hpa], metadata=None
        )
        result = _run(sources, "kubernetes_capacity", resource="hpa")
        assert result.details["status"] == "observed" and "TooManyReplicas" in result.content


def test_linux_host_scoped_reads_and_partial_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    def fetch(endpoint: MetricsEndpoint, path: str) -> bytes:
        assert endpoint.base_url == "https://exporter.invalid" and path == "/metrics"
        return b'node_load1 2.5\nnode_memory_MemAvailable_bytes 50\nnode_memory_MemTotal_bytes 200\nnode_uname_info{nodename="hidden"} 1\n'

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    sources = _resolve(
        {"linux_host": {"base_url": "https://exporter.invalid", "bearer_token": "hidden"}}
    )
    name = "linux_host_metrics"
    tool = next(t for t in diagnostic_tools(sources, datetime.now(UTC), 30) if t.name == name)
    for key in ("endpoint", "url", "command", "metric", "token"):
        assert tool.validate_public_input({key: "hidden"})
    result = _run(sources, name, focus="memory")
    assert result.details["status"] == "observed" and "hidden" not in result.content
    samples = json.loads(json.loads(result.content)["observations"])["samples"]
    assert {s["metric"]: s["value"] for s in samples} == {
        "node_memory_MemAvailable_bytes": 50,
        "node_memory_MemTotal_bytes": 200,
        "derived_memory_available_percent": 25,
    }
    assert _run(sources, name, focus="network").details["status"] == "empty"


def test_dns_operator_scope_and_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    def reply(
        q: dns.message.Message, where: str, timeout: float
    ) -> tuple[dns.message.Message, bool]:
        assert where == "192.0.2.1" and timeout > 0
        assert q.question[0].name.to_text() == "app.example."
        msg = dns.message.make_response(q)
        msg.answer.append(dns.rrset.from_text("app.example.", 60, "IN", "A", "192.0.2.5"))
        # Rebuild the DNS section index as the real transport does.
        return dns.message.from_wire(msg.to_wire()), False

    monkeypatch.setattr(dns.query, "udp_with_fallback", reply)
    monkeypatch.setenv("DNS_HOSTNAME", "app.example")
    monkeypatch.setenv("DNS_RESOLVERS", "192.0.2.1")
    monkeypatch.setenv("DNS_RECORD_TYPE", "A")
    monkeypatch.setenv("DNS_EXPECTED", "192.0.2.6")
    sources = classify_integrations([r for r in load_env_integrations() if r["service"] == "dns"])
    tool = next(
        t for t in diagnostic_tools(sources, datetime.now(UTC), 30) if t.name == "dns_lookup"
    )
    for key in ("endpoint", "hostname", "resolvers", "record_type", "expected"):
        assert tool.validate_public_input({key: "override"})
    result = _run(sources, tool.name)
    data = json.loads(json.loads(result.content)["observations"])
    assert data["comparison"] == "unknown" and data["hostname"] == "app.example."
    assert data["checks"][0]["matches_expected"] is False
    assert "192.0.2.1" not in result.content
    assert "dns" not in _resolve({"dns": {"hostname": "*.example", "resolvers": "192.0.2.1"}})


def test_endpoint_scope_and_failure_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self) -> None:
            calls.append(self.path)
            self.send_response(HTTPStatus.SERVICE_UNAVAILABLE)
            self.send_header("Set-Cookie", "sensitive")
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            monkeypatch.setenv(
                "ENDPOINT_PROBE_URL", f"http://app.example:{server.server_port}/ready"
            )
            monkeypatch.setenv("ENDPOINT_PROBE_IP", "127.0.0.1")
            sources = classify_integrations(
                [r for r in load_env_integrations() if r["service"] == "endpoint_probe"]
            )
            tool = next(
                t
                for t in diagnostic_tools(sources, datetime.now(UTC), 30)
                if t.name == "endpoint_check"
            )
            for key in (
                "endpoint",
                "url",
                "address",
                "port",
                "method",
                "headers",
                "verify",
                "path",
            ):
                assert tool.validate_public_input({key: "override"})
            result = _run(sources, tool.name)
            row = json.loads(json.loads(result.content)["observations"])["checks"][0]
            assert row["http_status"] == HTTPStatus.SERVICE_UNAVAILABLE and not row["http_success"]
            assert (
                calls == ["/ready"]
                and "sensitive" not in result.content
                and "127.0.0.1" not in result.content
            )
            assert "endpoint_probe" not in _resolve(
                {"endpoint_probe": {"url": "https://app.example"}}
            )
        finally:
            server.shutdown()
            thread.join()


def test_nginx_single_source(monkeypatch: pytest.MonkeyPatch) -> None:
    def fetch(endpoint: MetricsEndpoint, path: str) -> bytes:
        assert endpoint.base_url == "https://nginx.invalid" and path == "/metrics"
        return b"nginx_up 1\nnginx_http_requests_total 850\nnginx_connections_active 15\n"

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    sources = _resolve(
        {"nginx": {"base_url": "https://nginx.invalid", "bearer_token": "sensitive"}}
    )
    tools = diagnostic_tools(sources, datetime.now(UTC), 30)
    assert [t.name for t in tools] == ["nginx_metrics"]
    for key in ("endpoint", "url", "token", "metric", "path"):
        assert tools[0].validate_public_input({key: "override"})
    result = _run(sources, "nginx_metrics", focus="connections")
    data = json.loads(json.loads(result.content)["observations"])
    assert [s["metric"] for s in data["samples"]] == ["nginx_connections_active"]
    assert "sensitive" not in result.content
    assert _run(sources, "nginx_metrics", focus="upstreams").details["status"] == "empty"


def test_loki_nginx_scope_and_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    def fetch(client: LokiClient, params: dict[str, str], deadline: float) -> bytes:
        assert deadline > 0 and client.config.base_url == "https://logs.invalid"
        assert params["query"] == '{job="nginx-access"}'
        end = int(params["end"])
        assert end - int(params["start"]) == 23 * 60 * 10**9
        messages = [
            json.dumps(
                {
                    "status": HTTPStatus.OK,
                    "request_time": "0.450",
                    "upstream_status": f"{HTTPStatus.BAD_GATEWAY.value}, {HTTPStatus.OK.value}",
                    "upstream_response_time": "0.300, 0.080",
                    "uri": "/private",
                }
            ),
            json.dumps(
                {"status": HTTPStatus.GATEWAY_TIMEOUT, "request_time": 1.2, "upstream_status": "-"}
            ),
            json.dumps({"status": HTTPStatus.OK, "request_time": "NaN"}),
            "unstructured",
        ]
        stream = {
            "stream": {"job": "nginx-access"},
            "values": [[str(end - i), msg] for i, msg in enumerate(messages, 1)],
        }
        return json.dumps(
            {"status": "success", "data": {"resultType": "streams", "result": [stream]}}
        ).encode()

    monkeypatch.setattr(LokiClient, "_fetch", fetch)
    sources = _resolve(
        {"loki": {"base_url": "https://logs.invalid", "labels": {"job": "nginx-access"}}}
    )
    tools = diagnostic_tools(
        sources, datetime.now(UTC), 23, allowed_tools=frozenset({"loki_nginx_access"})
    )
    assert len(tools) == 1
    for key in ("minutes", "endpoint", "query", "labels", "limit", "contains"):
        assert tools[0].validate_public_input({key: "override"})
    result = _run(sources, "loki_nginx_access")
    data = json.loads(json.loads(result.content)["observations"])["summary"]
    assert data["requests"] == 2 and data["skipped_lines"] == 2
    assert data["client_status_counts"] == {
        str(HTTPStatus.OK.value): 1,
        str(HTTPStatus.GATEWAY_TIMEOUT.value): 1,
    }
    assert data["upstream_status_counts"] == {
        str(HTTPStatus.OK.value): 1,
        str(HTTPStatus.BAD_GATEWAY.value): 1,
    }
    assert data["mean_request_seconds"] == 0.825 and data["max_upstream_seconds"] == 0.3
    assert result.details["status"] == "partial" and "private" not in result.content


def test_terraform_plan_scope_and_correlation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "private-plan.json"
    now = datetime.now(UTC)
    stamp = now.isoformat()
    plan = {
        "format_version": "1.2",
        "timestamp": stamp,
        "resource_changes": [
            {
                "type": "terraform_data",
                "address": "private",
                "change": {"actions": ["delete"], "before": {"password": "private"}},
            }
        ],
    }
    path.write_text(json.dumps(plan), encoding="utf8")
    monkeypatch.setenv("TERRAFORM_PLAN_JSON", str(path))
    monkeypatch.setenv("TERRAFORM_SERVICE", "checkout")
    sources = classify_integrations(
        [r for r in load_env_integrations() if r["service"] == "terraform"]
    )
    tools = diagnostic_tools(sources, now, 30)
    assert [t.name for t in tools] == ["terraform_plan_summary"]
    for key in ("endpoint", "plan_path", "command", "service_name", "workspace"):
        assert tools[0].validate_public_input({key: "override"})
    result = _run(sources, tools[0].name)
    assert "private" not in result.content
    payload = json.loads(result.content)["observations"]
    assert json.loads(payload)["terraform_plan"]["destructive_proposals"] == 1
    observed = signals(payload)
    assert len(observed) == 1 and observed[0].kind == "terraform_plan"
    timeline = IncidentTimeline(now - timedelta(minutes=30), now)
    timeline.add("E1", "terraform", observed)
    logs = signals(json.dumps({"logs": [{"timestamp": stamp, "service": "checkout"}]}))
    assert timeline.add("E2", "loki", logs)[0]["match"] == "service"
    del plan["timestamp"]
    path.write_text(json.dumps(plan), encoding="utf8")
    assert not signals(json.loads(_run(sources, tools[0].name).content)["observations"])
    path.write_text("private", encoding="utf8")
    assert _run(sources, tools[0].name).details["status"] == "unavailable"


def test_selected_aws_tools_and_injection(monkeypatch: pytest.MonkeyPatch) -> None:
    sources = _resolve(
        {"aws": {"region": "us-west-2", "access_key_id": "fixture", "secret_access_key": "private"}}
    )
    policy = {
        "account": "123456789012",
        "region": "us-west-2",
        "targets": {"ec2": "i-01234567", "eks": "checkout"},
    }
    monkeypatch.setenv(AWS_DIAGNOSTICS_ENV, json.dumps(policy))
    tools = diagnostic_tools(sources, datetime.now(UTC), 30)
    assert {t.name for t in tools} == {"aws_ec2_status", "aws_eks_health"}
    for key in (
        "scope",
        "operation",
        "credentials",
        "region",
        "target",
        "role_arn",
        "account",
        "endpoint_url",
    ):
        assert tools[0].validate_public_input({key: "override"})
    with patch("integrations.aws.diagnostics.verified_client") as factory:
        client = factory.return_value
        client.describe_cluster.return_value = {
            "cluster": {"name": "checkout", "status": "ACTIVE", "endpoint": "private"}
        }
        result = _run(sources, "aws_eks_health")
        assert result.details["status"] == "observed" and "private" not in result.content
        client.describe_cluster.assert_called_once_with(name="checkout")
        client.close.assert_called_once()
        factory.side_effect = PermissionError("private")
        failure = _run(sources, "aws_ec2_status")
        assert failure.details["status"] == "unavailable" and "private" not in failure.content
    monkeypatch.delenv(AWS_DIAGNOSTICS_ENV)
    assert not diagnostic_tools(sources, datetime.now(UTC), 30)


def test_aws_incident_times_and_privacy(monkeypatch: pytest.MonkeyPatch) -> None:
    sources = _resolve(
        {"aws": {"region": "us-west-2", "access_key_id": "fixture", "secret_access_key": "private"}}
    )
    policy = {
        "account": "123456789012",
        "region": "us-west-2",
        "service": "checkout",
        "targets": {"cloudwatch": "api-alert", "cloudtrail": "api"},
    }
    monkeypatch.setenv(AWS_DIAGNOSTICS_ENV, json.dumps(policy))
    tools = diagnostic_tools(sources, datetime.now(UTC), 23)
    assert {t.name for t in tools} == {"aws_alarm_state", "aws_resource_activity"}
    assert all(t.validate_public_input({"since": "override"}) for t in tools)
    now = datetime.now(UTC)
    transition = now - timedelta(minutes=8)
    with patch("integrations.aws.diagnostics.verified_client") as factory:
        client = factory.return_value
        client.describe_alarms.return_value = {
            "MetricAlarms": [
                {
                    "AlarmName": "api-alert",
                    "StateValue": "ALARM",
                    "StateReason": "private",
                    "StateUpdatedTimestamp": now,
                    "StateTransitionedTimestamp": transition,
                }
            ]
        }
        alarm = _run(sources, "aws_alarm_state")
        assert "private" not in alarm.content
        signal = signals(json.loads(alarm.content)["observations"])[0]
        assert signal.at == transition and signal.kind == "alarm_transition"
        client.describe_alarms.assert_called_once_with(
            AlarmNames=["api-alert"], AlarmTypes=["MetricAlarm"]
        )
        event = {
            "EventName": "UpdateClusterVersion",
            "EventTime": transition,
            "EventSource": "eks.amazonaws.com",
            "ReadOnly": "false",
            "Resources": [{"ResourceName": "api"}],
            "Username": "private",
            "CloudTrailEvent": "private",
        }
        client.lookup_events.return_value = {
            "Events": [
                event,
                {**event, "ReadOnly": "true"},
                {**event, "Resources": [{"ResourceName": "private"}]},
                {**event, "EventTime": now - timedelta(hours=1)},
            ],
            "NextToken": "private",
        }
        result = _run(sources, "aws_resource_activity")
        assert result.details["status"] == "partial" and "private" not in result.content
        args = client.lookup_events.call_args.kwargs
        assert args["EndTime"] - args["StartTime"] == timedelta(minutes=23)
        assert args["LookupAttributes"] == [
            {"AttributeKey": "ResourceName", "AttributeValue": "api"}
        ]
        payload = json.loads(result.content)["observations"]
        items = signals(payload)
        assert (
            len(items) == 1
            and items[0].kind == "cloudtrail_attempt"
            and items[0].service == "checkout"
        )
        assert json.loads(payload)["coverage"] == {"examined": 4, "returned": 1, "more": True}
