"""NGINX exporter isolation and counter semantics."""

import pytest

from integrations.metrics_endpoint import MetricsEndpoint
from integrations.nginx import NginxClient


def test_scope_and_matched_series(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = b"""nginx_up 1
nginx_connections_accepted 20
nginx_connections_handled 18
nginxplus_upstream_server_limit{server="private:80",upstream="shop"} 20
nginxplus_upstream_server_active{upstream="shop",server="private:80"} 5
nginxplus_upstream_server_responses{server="private:80",code="5xx",upstream="shop"} 2
nginxplus_upstream_server_limit{server="other",upstream="shop"} 0
nginxplus_upstream_server_active{server="other",upstream="shop"} 8
nginxplus_upstream_server_active{server="third",upstream="shop"} 10
nginxplus_upstream_server_response_time{server="third",upstream="shop"} 12
nginx_exporter_build_info{version="private"} 1
"""
    monkeypatch.setattr(MetricsEndpoint, "fetch", lambda *_: payload)
    endpoint = MetricsEndpoint("https://exporter.invalid")
    result = NginxClient(endpoint).read()
    assert "private" not in str(result) and not result["partial"]
    samples = result["samples"]
    assert [r["value"] for r in samples if r["metric"].startswith("derived_")] == [2, 25]
    response = next(r for r in samples if r["labels"].get("code") == "5xx")
    assert (
        response["labels"]["group"]
        == next(r for r in samples if r["metric"] == "derived_upstream_limit_percent")["labels"][
            "group"
        ]
    )
    assert len(NginxClient(endpoint, focus="latency").read()["samples"]) == 1
    assert not NginxClient(endpoint, focus="arbitrary").read()["available"]


def test_unavailable_and_large_scrapes(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = b"nginx_exporter_build_info 1"
    monkeypatch.setattr(MetricsEndpoint, "fetch", lambda *_: payload)
    client = NginxClient(MetricsEndpoint("https://exporter.invalid"))
    assert not client.read()["available"]
    payload = b"nginx_up 0"
    assert client.read()["scrape_failed"] and not client.probe_access().ok
    payload = (
        "".join(f'nginxplus_upstream_server_active{{server="{i}"}} 1\n' for i in range(80))
        + "nginxplus_up 1\nnginxplus_connections_idle NaN\n"
    ).encode()
    result = client.read()
    assert result["partial"] and result["truncated"] and len(result["samples"]) == 50
    assert any(r["metric"] == "nginxplus_up" for r in result["samples"])
