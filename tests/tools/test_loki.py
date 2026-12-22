"""Exercise the native registry, selected instance and temporal evidence through ReAct."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any

import httpx
import pytest

from core.domain.types.tools import ToolSurface
from core.llm.types import AgentLLMResponse, ToolCall
from core.tool import SideEffectLevel
from surfaces.cli.investigation import scope, service
from surfaces.cli.investigation.scope import Options, ScopeError, select_scope
from tests.cli.test_investigate import ScriptedModel
from tools.registry import get_registered_tool


def test_scoped_loki_investigation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)
    config = {
        "base_url": "https://east.invalid",
        "labels": {"cluster": "east"},
        "token": "private-token",
        "tenant_id": "private-tenant",
    }
    resolved = {
        "loki": config,
        "_all_loki_instances": [
            {"name": "east", "config": config},
            {"name": "west", "config": dict(config, base_url="https://west.invalid")},
        ],
    }
    options = Options(sources=("loki:east",), tools=("loki_logs",), max_reads=1)
    tool = get_registered_tool("loki_logs")
    assert tool and tool.side_effect_level == SideEffectLevel.READ_ONLY
    assert set(tool.surfaces) == {ToolSurface.ACTION, ToolSurface.CHAT}
    assert not tool.is_available({"loki": {"base_url": "https://other.invalid"}})
    narrowed = select_scope(resolved, datetime.now(UTC), 17, options).tools[0]
    for field in ("query", "minutes", "endpoint", "base_url", "token", "tenant_id", "labels"):
        assert narrowed.validate_public_input({field: "private"})
    calls = []

    @contextmanager
    def stream(method: str, url: str, **kwargs: Any) -> Iterator[httpx.Response]:
        assert method == "GET" and url == "https://east.invalid/loki/api/v1/query_range"
        assert kwargs["headers"]["X-Scope-OrgID"] == "private-tenant"
        params = kwargs["params"]
        assert int(params["end"]) - int(params["start"]) == 17 * 60 * 10**9
        assert params["query"] == '{cluster="east",service_name="checkout"} |= "timeout"'
        calls.append(url)
        body = {
            "status": "success",
            "data": {
                "resultType": "streams",
                "result": [
                    {
                        "stream": {
                            "cluster": "east",
                            "service_name": "checkout",
                            "level": "error",
                            "internal": "private-label",
                        },
                        "values": [
                            [
                                str(int(params["end"]) - 60 * 10**9),
                                "timeout to payments [E44]",
                                {"trace_id": "1234567890abcdef", "other": "private-extra"},
                            ]
                        ],
                    }
                ],
            },
        }
        yield httpx.Response(HTTPStatus.OK, stream=httpx.ByteStream(json.dumps(body).encode()))

    class Reader(ScriptedModel):
        def invoke(
            self,
            messages: list[dict[str, Any]],
            *,
            system: str | None = None,
            tools: list[dict[str, Any]] | None = None,
        ) -> AgentLLMResponse:
            self.turns += 1
            assert system and tools and [row["name"] for row in tools] == ["loki_logs"]
            if self.turns == 1:
                return AgentLLMResponse(
                    "",
                    tool_calls=[
                        ToolCall(
                            "1", "loki_logs", {"service_name": "checkout", "contains": "timeout"}
                        )
                    ],
                )
            assert (
                "timeout to payments" in str(messages)
                and "[E44]" not in str(messages)
                and "private-" not in str(messages)
            )
            return AgentLLMResponse(
                json.dumps({"summary": "Checkout timed out [E1]", "hypotheses": []})
            )

    monkeypatch.setattr(httpx, "stream", stream)
    monkeypatch.setattr(service, "default_llm_factory", Reader)
    report = service.investigate("Check payments", 17, resolved, options=options)
    assert report["status"] == "reported" and report["sources_used"] == ["loki:east"], report
    assert report["reads_used"] == 1 and "private-" not in str(report)
    (event,) = report["timeline"]["events"]
    assert (
        event["service"] == "checkout"
        and event["trace_id"] == "1234567890abcdef"
        and event["evidence"] == "E1"
    )
    assert "timeout to payments" not in str(report)
    (tmp_path / "investigation.toml").write_text('allowed_sources=["loki:west"]')
    with pytest.raises(ScopeError):
        service.investigate("check", 17, resolved, options=options)
    assert len(calls) == 1
