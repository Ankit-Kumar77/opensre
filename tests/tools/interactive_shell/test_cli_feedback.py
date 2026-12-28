from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from core.agent_harness.tools import ActionToolScope
from core.tool import AgentToolContext
from surfaces.cli.app import cli
from tools.interactive_shell.actions.cli_command import run_cli_command
from tools.interactive_shell.cli import ForegroundCliResult
from tools.interactive_shell.subprocess import SubprocessPresenter


def _context(presenter: Mock) -> AgentToolContext:
    session = SimpleNamespace(terminal=SimpleNamespace(cli_command_group=cli))
    scope = ActionToolScope(
        session=session, console=SimpleNamespace(), subprocess_presenter=presenter
    )
    return AgentToolContext({}, resources={"action_tool_context": scope})


@pytest.mark.parametrize("payload", ["pods", "cluster status", "--json pods", "integrations pods"])
def test_invalid_action_returns_guidance_before_approval_or_launch(payload: str) -> None:
    presenter = Mock(spec=SubprocessPresenter)
    result = run_cli_command(payload=payload, context=_context(presenter))
    assert result["ok"] is False and "shell_run" in result["error"]
    assert presenter.mock_calls == []


def test_failed_action_can_be_corrected_in_same_context() -> None:
    presenter = Mock(spec=SubprocessPresenter)
    presenter.execution_allowed.return_value = True
    context = _context(presenter)
    assert not run_cli_command(payload="pods", context=context)["ok"]
    with patch(
        "tools.interactive_shell.cli.run_foreground_cli",
        return_value=ForegroundCliResult("", "failed", 2, False, False),
    ):
        assert not run_cli_command(payload="health", context=context)["ok"]
    with patch(
        "tools.interactive_shell.cli.run_foreground_cli",
        return_value=ForegroundCliResult("ok", "", 0, False, False),
    ):
        assert run_cli_command(payload="health", context=context)["ok"]
    presenter.execution_allowed.return_value = False
    assert run_cli_command(payload="integrations list", context=context)["cancelled"]
    presenter.start_background_cli_task.assert_not_called()


def test_agent_can_recover_with_native_tool_during_one_turn() -> None:
    from typing import Any

    from core.agent_harness.runtime import AgentConfig, build_agent
    from core.llm.types import AgentLLMResponse, ToolCall
    from tests.cli.test_investigate import ScriptedModel
    from tools.interactive_shell.actions.cli_command import cli_exec_tool
    from tools.interactive_shell.actions.shell import shell_run_tool

    class RecoveryModel(ScriptedModel):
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
                return AgentLLMResponse(
                    "", tool_calls=[ToolCall("1", "cli_exec", {"payload": "pods"})]
                )
            if self.turns == 2:
                assert "Unknown OpenSRE subcommand" in str(messages[-1])
                assert "shell_run" in str(messages[-1])
                return AgentLLMResponse(
                    "", tool_calls=[ToolCall("2", "shell_run", {"command": "kubectl get pods"})]
                )
            assert "demo-pod" in str(messages[-1])
            return AgentLLMResponse("demo-pod is ready")

    presenter = Mock(spec=SubprocessPresenter)
    agent = build_agent(
        AgentConfig(
            llm=RecoveryModel(),
            system="Investigate using available evidence.",
            tools=(cli_exec_tool, shell_run_tool),
            resolved_integrations={},
            tool_resources=_context(presenter).resources,
            max_iterations=4,
        )
    )
    with patch(
        "tools.interactive_shell.actions.shell.run_shell_command",
        return_value={"ok": True, "response_text": "demo-pod 1/1 Running"},
    ) as shell:
        result = agent.run([{"role": "user", "content": "Investigate the pods"}])
    assert result.final_text == "demo-pod is ready"
    assert shell.call_count == 1 and shell.call_args.args[0] == "kubectl get pods"
    presenter.start_background_cli_task.assert_not_called()
