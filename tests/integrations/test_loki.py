"""Exercise direct Loki request boundaries and real stream shapes offline."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from http import HTTPStatus
from typing import Any

import httpx
import pytest

from integrations.loki import LokiClient, LokiConfig

SETTINGS = {
    "base_url": "https://logs.invalid/prefix",
    "token": "private-token",
    "tenant_id": "prod",
    "labels": '{"cluster":"east"}',
}


def test_fixed_scope_literal_filter_and_minimal_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    @contextmanager
    def stream(method: str, url: str, **kwargs: Any) -> Iterator[httpx.Response]:
        calls.append(method)
        assert method == "GET" and url == "https://logs.invalid/prefix/loki/api/v1/query_range"
        assert not kwargs["trust_env"] and not kwargs["follow_redirects"]
        assert (
            kwargs["headers"]["Authorization"] == "Bearer private-token"
            and kwargs["headers"]["X-Scope-OrgID"] == "prod"
        )
        params = kwargs["params"]
        assert params["query"] == '{cluster="east",namespace="pay"} |= ' + json.dumps(
            'error" | json'
        )
        end = int(params["end"])
        assert int(params["start"]) == end - 300 * 10**9 and params["limit"] == "3"
        labels = {
            "cluster": "east",
            "namespace": "pay",
            "service_name": "checkout",
            "private": "hidden",
        }
        result = [
            {"stream": labels, "values": [[str(end - 3000), "old"]]},
            {
                "stream": labels,
                "values": [
                    [
                        str(end - 1000),
                        "error timeout a@example.com",
                        {"trace_id": "abcd" * 8, "level": "ERROR", "user": "hidden"},
                    ],
                    [str(end - 2000), "Authorization: Bearer hidden"],
                ],
            },
        ]
        body = json.dumps(
            {"status": "success", "data": {"resultType": "streams", "result": result}}
        ).encode()
        yield httpx.Response(HTTPStatus.OK, stream=httpx.ByteStream(body))

    monkeypatch.setattr(httpx, "stream", stream)
    client = LokiClient(LokiConfig.parse(SETTINGS))
    response = client.read(minutes=5, namespace="pay", contains='error" | json', limit=2)
    first, second = response["logs"]
    assert (
        first["trace_id"] == "abcd" * 8
        and first["level"] == "error"
        and "timeout" in first["message"]
    )
    assert response["truncated"] and second["message"] == "[redacted]"
    assert all(
        x not in str(response) + repr(client.config)
        for x in ("a@example.com", "hidden", "old", "private-token")
    )
    assert not client.read(pod='bad"} | json')["available"]
    scoped = LokiClient(LokiConfig.parse({**SETTINGS, "labels": {"namespace": "pay"}}))
    assert not scoped.read(namespace="other")["available"] and calls == ["GET"]


@pytest.mark.parametrize(
    "invalid",
    [
        {"labels": "{}"},
        {"labels": '{"a":"x","a":"y"}'},
        {"labels": {"job": ".*"}},
        {"tenant_id": "a|b"},
        {"base_url": "http://logs.invalid"},
        {"username": "agent", "token": ""},
        {"base_url": "https://key@host.invalid"},
    ],
)
def test_invalid_config_fails_before_reads(invalid: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        LokiConfig.parse({**SETTINGS, **invalid})


@pytest.mark.parametrize(
    "status", [HTTPStatus.FOUND, HTTPStatus.FORBIDDEN, HTTPStatus.TOO_MANY_REQUESTS, HTTPStatus.OK]
)
def test_no_redirects_or_untrusted_error_details(
    monkeypatch: pytest.MonkeyPatch, status: HTTPStatus
) -> None:
    @contextmanager
    def stream(_method: str, _url: str, **kwargs: Any) -> Iterator[httpx.Response]:
        assert kwargs["headers"]["Authorization"].startswith("Basic ")
        result = [
            {"stream": {"cluster": "other"}, "values": [[kwargs["params"]["start"], "hidden"]]}
        ]
        body = json.dumps(
            {"status": "success", "data": {"resultType": "streams", "result": result}}
        ).encode()
        yield httpx.Response(status, stream=httpx.ByteStream(body))

    monkeypatch.setattr(httpx, "stream", stream)
    response = LokiClient(LokiConfig.parse({**SETTINGS, "username": "reader"})).read()
    assert not response["available"] and not response["logs"] and "hidden" not in str(response)
