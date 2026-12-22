"""Exercise the registry, real HTTP reads and operator-only configuration."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from config.constants.metrics_endpoints import METRICS_ENDPOINTS
from core.llm.types import ToolCall
from core.tool.execution import execute_tool_calls
from integrations._verifiers_loader import register_all_verifiers
from integrations.catalog import (
    classify_integrations,
    load_env_integration_services,
    load_env_integrations,
)
from integrations.metrics_endpoint import MetricsClient, MetricsEndpoint
from integrations.verification import get_verifier
from tools.registry import get_registered_tool


@pytest.fixture
def endpoint() -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            request = urlsplit(self.path)
            if request.path == "/prefix/api/v1/query_range":
                args = parse_qs(request.query)
                end = int(args["end"][0])
                body = json.dumps(
                    {
                        "status": "success",
                        "data": {
                            "resultType": "matrix",
                            "result": [
                                {
                                    "metric": {"__name__": "up", "secret": "sensitive"},
                                    "values": [[end, "1"]],
                                }
                            ],
                        },
                    }
                ).encode()
            elif request.path == "/prefix/prometheus-metrics":
                body = b'handler_latency_count{server_type="tserver"} 42 1700000000000\n'
            elif request.path == "/prefix/metrics":
                body = (
                    b"# HELP test\nother 5\nnode_load1 2.5\nnginx_up 1\n"
                    + b'aerospike_node_up{cluster="test",token="sensitive"} 1\notelcol_exporter_sent_spans 0\n'
                    * 55
                )
            else:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self.send_response(HTTPStatus.OK)
            self.end_headers()
            self.wfile.write(body)

    with HTTPServer(("localhost", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://localhost:{server.server_port}/prefix"
        finally:
            server.shutdown()
            thread.join()


def test_catalog_verification_and_execution(endpoint: str, monkeypatch: pytest.MonkeyPatch) -> None:
    register_all_verifiers()
    for url, token in METRICS_ENDPOINTS.values():
        monkeypatch.setenv(url, endpoint)
        monkeypatch.delenv(token, raising=False)
    assert set(METRICS_ENDPOINTS) <= set(load_env_integration_services())
    records = [r for r in load_env_integrations() if r["service"] in METRICS_ENDPOINTS]
    resolved = classify_integrations(records)
    for service, expected in [
        ("nginx", "nginx_up"),
        ("linux_host", "node_load1"),
        ("aerospike", "aerospike_node_up"),
        ("opentelemetry", "otelcol_exporter_sent_spans"),
        ("yugabytedb", "handler_latency_count"),
        ("victoriametrics", "up"),
    ]:
        verify = get_verifier(service)
        assert verify and verify("env", resolved[service])["status"] == "passed"
        historical = service == "victoriametrics"
        tool = get_registered_tool(service + ("_query_range" if historical else "_metrics"))
        assert tool and tool.is_available(resolved)
        args: dict[str, Any] = {"query": "up", "minutes": 17} if historical else {}
        assert tool.validate_public_input({**args, "endpoint": {}})
        result = execute_tool_calls([ToolCall("id", tool.name, args)], [tool], resolved)[0]
        assert not result.is_error
        assert "sensitive" not in result.content
        assert result.details["samples"][0]["metric"] == expected
        if historical:
            assert result.details["end"] - result.details["start"] == 17 * 60
        elif service == "nginx":
            assert result.details["samples"][0]["value"] == 1
        elif service == "linux_host":
            assert result.details["samples"][0]["value"] == 2.5
        elif service != "yugabytedb":
            assert len(result.details["samples"]) == 50 and result.details["truncated"]


@pytest.mark.parametrize(
    "url",
    [
        "http://metrics.invalid",
        "https://user:pass@metrics.invalid",
        "https://metrics.invalid?key=value",
        "file:///metrics",
        "https://metrics.invalid#x",
    ],
)
def test_reject_unsafe_config(url: str) -> None:
    with pytest.raises(ValueError, match="URL|HTTPS"):
        MetricsEndpoint.parse({"base_url": url, "bearer_token": "sensitive"})


@pytest.mark.parametrize("failure", ["timeout", "redirect", "oversize", "malformed"])
def test_fail_closed(monkeypatch: pytest.MonkeyPatch, failure: str) -> None:
    @contextmanager
    def stream(method: str, url: str, **kwargs: Any) -> Iterator[httpx.Response]:
        assert method == "GET" and url == "https://metrics.invalid/metrics"
        assert kwargs["headers"]["Authorization"] == "Bearer sensitive"
        assert kwargs["timeout"] > 0 and not kwargs["follow_redirects"] and not kwargs["trust_env"]
        if failure == "timeout":
            raise httpx.ReadTimeout("sensitive")
        status = HTTPStatus.FOUND if failure == "redirect" else HTTPStatus.OK
        body = b"counter 1\n" + b" " * (9 * 1024 * 1024) if failure == "oversize" else b"sensitive"
        yield httpx.Response(status, stream=httpx.ByteStream(body))

    monkeypatch.setattr(httpx, "stream", stream)
    config = MetricsEndpoint.parse(
        {"base_url": "https://metrics.invalid", "bearer_token": "sensitive"}
    )
    result = MetricsClient(config).read()
    assert not result["available"] and "sensitive" not in str(result) + repr(config)


def test_anchored_history_preserves_hidden_label_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    from integrations.victoriametrics import RangeWindow
    from integrations.victoriametrics.client import VictoriaMetricsClient

    expected = 1767225600
    replica = "private-a"

    def fetch(_self: MetricsEndpoint, path: str, params: dict[str, str] | None = None) -> bytes:
        assert path == "/api/v1/query_range" and params and int(params["end"]) == expected
        assert int(params["start"]) == expected - 3600 and params["step"] == "120"
        row = {"metric": {"__name__": "up", "secret": replica}, "values": [[expected, "1"]]}
        return json.dumps(
            {"status": "success", "data": {"resultType": "matrix", "result": [row]}}
        ).encode()

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    endpoint = MetricsEndpoint.parse({"base_url": "https://metrics.invalid"})
    current = RangeWindow(expected)
    result = VictoriaMetricsClient(endpoint, window=current).read("up", 60)
    assert result["available"] and "private-a" not in str(result) + repr(current)
    expected -= 86400
    old = RangeWindow(expected)
    VictoriaMetricsClient(endpoint, window=old).read("up", 60)
    assert old.matches(current)
    replica = "private-b"
    changed = RangeWindow(expected)
    VictoriaMetricsClient(endpoint, window=changed).read("up", 60)
    assert not changed.matches(current)
    tool = get_registered_tool("victoriametrics_query_range")
    assert tool and tool.validate_public_input({"query": "up", "history_window": {"end": expected}})
