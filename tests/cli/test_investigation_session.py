"""Check isolation across real investigation turns with offline tools."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from core.llm.types import AgentLLMResponse
from integrations.metrics_endpoint import MetricsEndpoint
from surfaces.cli.investigation import scope, service
from surfaces.cli.investigation.conversation import Conversation
from tests.cli.test_investigate import ScriptedModel


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)


def test_prior_turn_is_only_context(monkeypatch: pytest.MonkeyPatch) -> None:
    sources = {"aerospike": {"base_url": "https://metrics.invalid"}}
    session = Conversation(scope.select_scope(sources, datetime.now(UTC), 30, scope.Options()))
    monkeypatch.setattr(service, "default_llm_factory", ScriptedModel)
    monkeypatch.setattr(
        MetricsEndpoint, "fetch", lambda *_args: b'aerospike_node_up{cluster="private-raw"} 1\n'
    )
    first = service.investigate(
        "Queue delay token=private-token", 30, sources, conversation=session
    )
    assert first["status"] == "reported"
    context = session.context()
    assert "Exporter up [prior E1]" in context and "Queue delay" in context
    assert "[E1]" not in context and "private" not in context
    prompts = []

    class NoRead(ScriptedModel):
        def invoke(
            self,
            messages: list[dict[str, Any]],
            *,
            system: str | None = None,
            tools: list[dict[str, Any]] | None = None,
        ) -> AgentLLMResponse:
            assert system and tools
            prompts.append(str(messages))
            return AgentLLMResponse('{"summary":"Reused [E1]","hypotheses":[]}')

    monkeypatch.setattr(service, "default_llm_factory", NoRead)
    second = service.investigate("What changed?", 30, sources, conversation=session)
    assert "Exporter up [prior E1]" in prompts[0]
    assert second["status"] == "inconclusive" and not second["evidence"]
    assert session.context() == context
    session.clear()
    assert not session.context() and not session.turns


@pytest.mark.parametrize("change", ["source", "policy", "endpoint"])
def test_session_stops_before_scope_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    sources = {"aerospike": {"base_url": "https://metrics.invalid"}}
    session = Conversation(scope.select_scope(sources, datetime.now(UTC), 30, scope.Options()))
    monkeypatch.setattr(service, "default_llm_factory", lambda: pytest.fail("unexpected model"))
    if change == "source":
        sources["opentelemetry"] = {"base_url": "https://other.invalid"}
    elif change == "endpoint":
        sources["aerospike"]["base_url"] = "https://other.invalid"
    else:
        (tmp_path / "investigation.toml").write_text("max_reads=5")
    with pytest.raises(scope.ScopeError, match="changed"):
        service.investigate("Check", 30, sources, conversation=session)
