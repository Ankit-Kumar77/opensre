"""Run dependency discovery through the native read loop with offline transports."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from core.llm.types import AgentLLMResponse, ToolCall
from integrations.kubernetes.client import KubernetesClient
from surfaces.cli.commands.investigate import investigate_command
from surfaces.cli.investigation import scope, service
from surfaces.cli.investigation.dependencies import DependencyMap
from surfaces.cli.investigation.evidence import _observations, _payload
from surfaces.cli.investigation.output import render_report
from surfaces.cli.investigation.tools import DIAGNOSTICS
from tests.cli.test_investigate import ScriptedModel

NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize("mode", ["allowed", "denied", "disabled", "repeat", "ingress"])
def test_scoped_map_in_agent_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)
    if mode == "disabled":
        (tmp_path / "investigation.toml").write_text("dependency_map=false")
    calls: list[str] = []

    def ingresses(*args: Any, **kwargs: Any) -> dict[str, Any]:
        assert kwargs["namespace"] == "prod"
        calls.append("ingresses")
        return {
            "success": True,
            "total": 1,
            "ingresses": [
                {
                    "namespace": "prod",
                    "name": "edge",
                    "rules": [{"host": "private", "paths": [{"service_name": "frontend"}]}],
                }
            ],
        }

    def pods(*args: Any, **kwargs: Any) -> dict[str, Any]:
        calls.append("pods")
        return {
            "success": True,
            "total": 1,
            "pods": [
                {
                    "namespace": "prod",
                    "name": "cart-0",
                    "node_name": "host-1",
                    "conditions": [{"type": "Ready", "status": "False"}],
                    "labels": {"app": "cart", "role": "api", "token": "private"},
                }
            ],
        }

    def services(*args: Any, **kwargs: Any) -> dict[str, Any]:
        calls.append("services")
        return {
            "success": True,
            "total": 1,
            "services": [
                {
                    "namespace": "prod",
                    "name": "frontend",
                    "selector": {"app": "cart", "role": "api"},
                }
            ],
        }

    class Model(ScriptedModel):
        def invoke(
            self,
            messages: list[dict[str, Any]],
            *,
            system: str | None = None,
            tools: list[dict[str, Any]] | None = None,
        ) -> AgentLLMResponse:
            assert system and tools
            self.turns += 1
            if self.turns == 1:
                reads = [
                    ToolCall("1", "kubernetes_list_services", {}),
                    ToolCall("2", "kubernetes_list_pods", {}),
                ]
                if mode == "ingress":
                    reads.append(ToolCall("3", "kubernetes_list_ingresses", {}))
                if mode == "repeat":
                    reads.append(ToolCall("3", "kubernetes_list_pods", {}))
                return AgentLLMResponse("", tool_calls=reads)
            assert "private" not in str(messages)
            assert ("selects" in str(messages)) == (mode in {"allowed", "repeat", "ingress"})
            return AgentLLMResponse(
                json.dumps({"summary": "Resources observed [E1]", "hypotheses": []})
            )

    monkeypatch.setattr(service, "default_llm_factory", Model)
    monkeypatch.setattr(KubernetesClient, "list_ingresses", ingresses)
    monkeypatch.setattr(KubernetesClient, "list_services", services)
    monkeypatch.setattr(KubernetesClient, "list_pods", pods)
    result = service.investigate(
        "Map cart",
        15,
        {"kubernetes": {"kubeconfig_path": "test", "namespace": "prod"}},
        options=scope.Options(
            confirm_reads=True,
            dependency_focus=None if mode == "disabled" else "kubernetes/-/node/host-1",
        ),
        confirm=lambda _, tool, _args: mode != "denied" or tool != "kubernetes_list_services",
    )
    assert result["status"] == "reported", result
    assert "private" not in str(result)
    graph = result["dependency_map"]
    if mode == "ingress":
        from surfaces.cli.investigation.report import markdown

        assert calls == ["services", "pods", "ingresses"]
        route = {"ingress": "kubernetes/prod/ingress/edge", "edge": "D3"}
        assert graph["readiness"][0]["possible_ingresses"] == [route]
        render_report(result, 15)
        assert "Verify route impact" in capsys.readouterr().out
        handoff = markdown(result)
        assert "routes_to kubernetes/prod/service/frontend  [E3] [E1]" in handoff
        assert "1 not ready" in handoff and "private" not in handoff
        assert "via D1, D2, D3" in handoff
        assert graph["focus"]["dependents"][-1] == {
            "node": "kubernetes/prod/ingress/edge",
            "edges": ["D1", "D2", "D3"],
        }
        return
    assert calls == (
        ["pods"]
        if mode == "denied"
        else ["services", "pods"] + (["pods"] if mode == "repeat" else [])
    )
    if mode == "disabled":
        assert graph is None
    elif mode == "denied":
        assert [edge["relation"] for edge in graph["edges"]] == ["runs_on"]
        assert "frontend" not in str(graph)
    else:
        assert len(graph["edges"]) == 2
        assert graph["focus"]["dependents"][-1]["edges"] == ["D1", "D2"]
        monkeypatch.setenv("COLUMNS", "40")
        render_report(result, 15)
        output = capsys.readouterr().out
        assert "Possible dependents" in output and "[D2]" in output and "private" not in output
        assert graph["edges"][1] == {
            "id": "D2",
            "from": "kubernetes/prod/service/frontend",
            "to": "kubernetes/prod/pod/cart-0",
            "relation": "selects",
            "evidence": ["E1", "E2"],
        }


def test_selector_isolation_and_owner_chain() -> None:
    mapping = DependencyMap(NOW, NOW)

    def add(tool: str, num: int, source: str = "kubernetes:prod", **data: Any) -> None:
        mapping.observe(
            {
                "tool": "kubernetes_" + tool,
                "id": f"E{num}",
                "source": source,
                "status": "partial" if num == 1 else "observed",
            },
            json.dumps(data),
        )

    add(
        "list_pods",
        1,
        pods=[
            {
                "name": "db-0",
                "namespace": "blue",
                "labels": {"app": "data", "role": "primary", "token": "[redacted]"},
            }
        ],
    )
    add(
        "list_services",
        2,
        "kubernetes:dev",
        services=[{"name": "wrong", "namespace": "blue", "selector": {"app": "data"}}],
    )
    add(
        "list_services",
        3,
        services=[
            {"name": "wrong", "namespace": "green", "selector": {"app": "data"}},
            {"name": "empty", "namespace": "blue", "selector": {}},
            {
                "name": "masked",
                "namespace": "blue",
                "selector": {"app": "data", "token": "[redacted]"},
            },
            {
                "name": "wrong",
                "namespace": "blue",
                "selector": {"app": "data", "role": "secondary"},
            },
            {"name": "store", "namespace": "blue", "selector": {"app": "data", "role": "primary"}},
        ],
    )
    add(
        "describe_pod",
        4,
        name="db-0",
        namespace="blue",
        owner_references=[{"kind": "StatefulSet", "name": "db"}],
    )
    add(
        "capacity",
        5,
        hpa=[{"namespace": "blue", "kind": "StatefulSet", "target": "db", "name": "scaler"}],
    )
    report = mapping.report("kubernetes:prod/blue/hpa/scaler")
    assert report["partial_evidence"] == ["E1"]
    assert [e["relation"] for e in report["edges"]] == ["selects", "owned_by", "scaled_by"]
    assert report["focus"]["dependents"][-1] == {
        "node": "kubernetes:prod/blue/service/store",
        "edges": ["D3", "D2", "D1"],
    }
    assert "token" not in str(report)


@pytest.mark.parametrize("nested", [True, False])
def test_trace_identity_window_and_attribute_projection(nested: bool) -> None:
    start = "1767225600000000000"
    parent = {
        "trace_id": "a" * 32,
        "span_id": "b" * 16,
        "service_name": "checkout",
        "kind": 3,
        "start_time_unix_nano": start,
    }
    child = {
        **parent,
        "parent_span_id": "b" * 16,
        "span_id": "c" * 16,
        "service_name": "orders",
        "kind": "SPAN_KIND_SERVER",
    }
    db = {
        **parent,
        "span_id": "d" * 16,
        "service_name": "orders",
        "attributes": {"db.system": "postgresql", "db.statement": "private"},
    }
    spans = [
        child,
        parent,
        db,
        {**child, "span_id": "e" * 16, "trace_id": "f" * 32, "service_name": "wrong"},
        {
            **child,
            "span_id": "1" * 16,
            "start_time_unix_nano": "1767225599000000000",
            "service_name": "stale",
        },
        {**parent, "span_id": "2" * 16, "attributes": {"db.system": "private"}},
    ]
    tool = "query_grafana_traces" if nested else "query_tempo"
    raw = {"traces": [{"spans": spans}]} if nested else {"spans": spans}
    data, _ = _observations(DIAGNOSTICS[tool], raw, True)
    payload, _ = _payload(data)
    assert "private" not in payload
    mapping = DependencyMap(NOW, NOW + timedelta(minutes=1))
    edges = mapping.observe(
        {"id": "E1", "source": "trace:prod", "tool": tool, "status": "observed"}, payload
    )
    assert [(e["relation"], e["to"]) for e in edges] == [
        ("calls", "trace:prod/-/service/orders"),
        ("uses_type", "trace:prod/orders/database_type/postgresql"),
    ]
    spans.append({**parent, "service_name": "ambiguous"})
    duplicate, _ = _observations(DIAGNOSTICS[tool], raw, True)
    isolated = DependencyMap(NOW, NOW)
    edges = isolated.observe(
        {"id": "E2", "source": "trace:prod", "tool": tool, "status": "observed"},
        _payload(duplicate)[0],
    )
    assert [e["relation"] for e in edges] == ["uses_type"]


def test_cli_mapping_controls_fail_before_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from infrastructure.harness_providers import integration_resolution
    from surfaces.cli.commands import investigate as command

    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(
        integration_resolution,
        "resolve_integrations",
        lambda: {"kubernetes": {"kubeconfig_path": "test"}},
    )
    monkeypatch.setattr(command, "is_json_output", lambda: True)
    monkeypatch.setattr(service, "default_llm_factory", lambda: pytest.fail("model invoked"))
    runner = CliRunner()
    preview = runner.invoke(investigate_command, ["--list-sources", "--no-dependency-map"])
    assert preview.exit_code == 0 and not json.loads(preview.output)["dependency_map"]
    node = "kubernetes/prod/service/cart"
    for args in (
        ["--dependency-focus", "cart"],
        ["--dependency-focus", "tempo/-/service/cart"],
        ["--dependency-focus", node, "--no-dependency-map"],
        ["--dependency-focus", "kubernetes/prod/service/[redacted]"],
    ):
        result = runner.invoke(investigate_command, ["Map cart", *args])
        assert result.exit_code == 2 and json.loads(result.output)["status"] == "invalid_scope"
    (tmp_path / "investigation.toml").write_text("dependency_map=false")
    result = runner.invoke(investigate_command, ["Map cart", "--dependency-focus", node])
    assert result.exit_code == 2 and "mapping enabled" in result.output


@pytest.mark.parametrize("trace_first", [True, False])
def test_explicit_binding_requires_both_scoped_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, trace_first: bool
) -> None:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    source = "tempo:live/-/service/cart"
    target = "kubernetes:live/blue/service/cart"
    policy = tmp_path / "investigation.toml"
    policy.write_text(
        f'[service_bindings]\n"{source}" = "{target}"\n"tempo:private/-/service/cart" = "{target}"'
    )
    mapping = DependencyMap(NOW, NOW, scope.load_policy().service_bindings)
    spans = [
        {
            "kind": 3,
            "service_name": "cart",
            "trace_id": "a" * 32,
            "span_id": "b" * 16,
            "start_time_unix_nano": "1767225600000000000",
        },
        {
            "kind": 2,
            "service_name": "inventory",
            "trace_id": "a" * 32,
            "span_id": "c" * 16,
            "parent_span_id": "b" * 16,
            "start_time_unix_nano": "1767225600000000000",
        },
    ]
    reads = [
        ("query_tempo", "tempo:live", {"spans": spans}),
        (
            "kubernetes_list_services",
            "kubernetes:live",
            {"services": [{"namespace": "blue", "name": "cart", "selector": {"app": "store"}}]},
        ),
        (
            "kubernetes_list_pods",
            "kubernetes:live",
            {
                "pods": [
                    {
                        "namespace": "blue",
                        "name": "cart-0",
                        "labels": {"app": "store"},
                        "node_name": "host",
                    }
                ]
            },
        ),
    ]
    if not trace_first:
        reads.reverse()
    plain = DependencyMap(NOW, NOW)
    for index, (tool, owner, data) in enumerate(reads, 1):
        record = {"tool": tool, "source": owner, "status": "observed", "id": f"E{index}"}
        payload = json.dumps(data)
        edges = mapping.observe(record, payload)
        plain.observe(record, payload)
        assert "private" not in str(mapping.report())
        assert any(e["relation"] == "operator_binding" for e in edges) == (index == 3)
    assert not any(e["relation"] == "operator_binding" for e in plain.report()["edges"])
    report = mapping.report(source)
    edge = next(e for e in report["edges"] if e["relation"] == "operator_binding")
    assert (
        edge["from"] == source
        and edge["to"] == target
        and set(edge["evidence"]) == {"E1", "E2", "E3"}
    )
    assert report["focus"]["dependencies"][-1]["node"] == "kubernetes:live/-/node/host"
    policy.write_text(f'[service_bindings]\n"{target}" = "{source}"')
    with pytest.raises(scope.ScopeError):
        scope.select_scope({}, NOW, 30, scope.Options())


@pytest.mark.parametrize("restricted", [False, True])
def test_readiness_samples_and_possible_callers(restricted: bool) -> None:
    trace = "tempo/-/service/cart"
    target = "kubernetes/blue/service/cart"
    mapping = DependencyMap(
        NOW,
        NOW,
        {trace: target},
        {"kubernetes": "prod", "tempo": "stage" if restricted else "prod"},
    )

    def add(tool: str, ref: str, data: dict[str, Any], status: str = "observed") -> None:
        mapping.observe(
            {
                "tool": tool,
                "id": ref,
                "source": "tempo" if tool == "query_tempo" else "kubernetes",
                "status": status,
            },
            json.dumps(data),
        )

    base = {"trace_id": "b" * 32, "start_time_unix_nano": "1767225600000000000"}
    add(
        "query_tempo",
        "E1",
        {
            "spans": [
                {**base, "service_name": "checkout", "kind": 3, "span_id": "a" * 16},
                {
                    **base,
                    "service_name": "cart",
                    "kind": 2,
                    "span_id": "c" * 16,
                    "parent_span_id": "a" * 16,
                },
            ]
        },
    )
    add(
        "kubernetes_list_services",
        "E2",
        {"services": [{"name": "cart", "namespace": "blue", "selector": {"app": "cart"}}]},
    )
    pods = [
        {
            "name": name,
            "namespace": ns,
            "labels": {"app": "cart"},
            "conditions": [{"type": "Ready", "status": value}],
        }
        for name, ns, value in [
            ("a", "blue", "True"),
            ("b", "blue", "False"),
            ("c", "blue", "Unknown"),
            ("d", "green", "False"),
        ]
    ]
    add("kubernetes_list_pods", "E3", {"pods": pods})
    add("kubernetes_list_pods", "E4", {"pods": [pods[0]]})
    (sample,) = mapping.report()["readiness"]
    assert sample["snapshot"] == "E3"
    assert sample["ready"] == ["kubernetes/blue/pod/a"]
    assert sample["not_ready"] == ["kubernetes/blue/pod/b"]
    assert sample["unknown"] == ["kubernetes/blue/pod/c"]
    assert [p["caller"] for p in sample["possible_callers"]] == (
        [] if restricted else ["tempo/-/service/checkout"]
    )
    add("kubernetes_list_pods", "E5", {"pods": [{**pods[1], "name": "new"}]}, "partial")
    add(
        "kubernetes_list_ingresses",
        "E6",
        {"ingresses": [{"name": "edge", "namespace": "blue", "backends": ["cart"]}]},
        "partial",
    )
    assert not sample["possible_ingresses"]
    assert mapping.report()["readiness"] == [sample]


@pytest.mark.parametrize("reverse", [False, True])
def test_ingress_routes_require_scoped_service_observations(reverse: bool) -> None:
    graph = DependencyMap(NOW - timedelta(minutes=15), NOW)
    raw = {
        "ingresses": [
            {
                "namespace": "prod",
                "name": "edge",
                "tls": [{"secret_name": "private"}],
                "rules": [
                    {
                        "host": "private",
                        "paths": [
                            {"service_name": "frontend", "path": "private"},
                            {"service_name": "missing"},
                            {"service_name": "frontend"},
                        ],
                    }
                ],
            }
        ]
    }
    tool = "kubernetes_list_ingresses"
    projected, partial = _observations(DIAGNOSTICS[tool], raw, True)
    assert not partial and "private" not in str(projected)

    def observe(name: str, ref: str, source: str, data: dict[str, Any]) -> None:
        graph.observe(
            {"tool": name, "source": source, "id": ref, "status": "observed"}, json.dumps(data)
        )

    service_tool = "kubernetes_list_services"
    services = {"services": [{"namespace": "prod", "name": "frontend"}]}
    observe(service_tool, "E1", "kubernetes:other", services)
    observe(
        service_tool, "E2", "kubernetes", {"services": [{"namespace": "dev", "name": "frontend"}]}
    )
    reads = [(tool, "E3", projected), (service_tool, "E4", services)]
    if reverse:
        reads.reverse()
    for index, (name, ref, data) in enumerate(reads):
        observe(name, ref, "kubernetes", data)
        if index == 0:
            assert not graph.report()["edges"]
    assert graph.report()["edges"] == [
        {
            "id": "D1",
            "from": "kubernetes/prod/ingress/edge",
            "relation": "routes_to",
            "to": "kubernetes/prod/service/frontend",
            "evidence": ["E3", "E4"],
        }
    ]
