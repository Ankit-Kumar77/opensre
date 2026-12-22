"""Check isolation across real investigation turns with offline tools."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import click
import pytest
from click.testing import CliRunner

from core.llm.types import AgentLLMResponse
from infrastructure.harness_providers import integration_resolution
from integrations.metrics_endpoint import MetricsEndpoint
from surfaces.cli.commands import investigate as command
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


def test_interactive_terminal_uses_fresh_reads_and_local_controls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(command, "is_json_output", lambda: False)
    monkeypatch.setattr(
        integration_resolution,
        "resolve_integrations",
        lambda: {
            name: {"base_url": f"https://{name}.invalid"} for name in ("aerospike", "opentelemetry")
        },
    )
    stream = click.get_text_stream

    def terminal(name: str) -> Any:
        result = stream(name)
        monkeypatch.setattr(result, "isatty", lambda: True)
        return result

    monkeypatch.setattr(click, "get_text_stream", terminal)
    reads = []

    def fetch(self: MetricsEndpoint, *_args: object) -> bytes:
        reads.append(self.base_url)
        return b"aerospike_node_up 1\n"

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    prompts = []

    class Model(ScriptedModel):
        def invoke(
            self,
            messages: list[dict[str, Any]],
            *,
            system: str | None = None,
            tools: list[dict[str, Any]] | None = None,
        ) -> AgentLLMResponse:
            if self.turns == 0:
                prompts.append(str(messages))
            return super().invoke(messages, system=system, tools=tools)

    monkeypatch.setattr(service, "default_llm_factory", Model)
    result = CliRunner().invoke(
        command.investigate_command,
        [
            "--interactive",
            "--source",
            "aerospike",
            "--max-reads",
            "1",
            "--confirm-reads",
            "Check writes",
        ],
        input="y\n/scope\n/deeper\nAny changes?\ny\n/compare\n/clear\n/history\nNew issue\ny\n/exit\n",
    )
    assert result.exit_code == 0, result.output
    assert reads == ["https://aerospike.invalid"] * 3
    assert len(prompts) == 3 and "Check writes" in prompts[1] and "Check writes" not in prompts[2]
    assert "Last two cited reports" in result.output and "No cited reports" in result.output
    assert result.output.count("Allow this read?") == 3


@pytest.mark.parametrize("extra", [[], ["--history-only"], ["--list-sources"]])
def test_interactive_rejects_nonterminal_or_batch_modes(
    monkeypatch: pytest.MonkeyPatch, extra: list[str]
) -> None:
    monkeypatch.setattr(command, "is_json_output", lambda: False)
    monkeypatch.setattr(
        integration_resolution,
        "resolve_integrations",
        lambda: pytest.fail("unexpected catalog access"),
    )
    result = CliRunner().invoke(command.investigate_command, ["-i", *extra])
    assert result.exit_code == 2 and "--interactive" in result.output
