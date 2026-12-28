from typing import Any

from rich.console import Console

from core.agent_harness.runtime import AgentConfig, build_agent
from core.domain.types.tools import ToolSurface
from core.llm.types import AgentLLMResponse, ToolCall
from core.tool import RegisteredTool, SideEffectLevel
from surfaces.interactive_shell.runtime.shell_agent import shell_tool_provider
from surfaces.interactive_shell.session import Session
from tests.cli.test_investigate import ScriptedModel
from tools.interactive_shell.actions.discovery import ShellCatalog
from tools.interactive_shell.actions.shell import shell_run_tool


def _reads(calls: list[str]) -> list[RegisteredTool]:
    def read() -> dict[str, str]:
        calls.append("read")
        return {"status": "demo-pod ready"}

    return [
        RegisteredTool(
            name=f"pod_read_{i}",
            source="kubernetes",
            description="Read pod readiness",
            input_schema={"type": "object", "properties": {}},
            surfaces=(ToolSurface.CHAT,),
            side_effect_level=SideEffectLevel.READ_ONLY,
            run=read,
        )
        for i in range(24)
    ]


def test_shell_discovers_then_executes_one_read() -> None:
    calls: list[str] = []

    class Model(ScriptedModel):
        def invoke(
            self,
            messages: list[dict[str, Any]],
            *,
            system: str | None = None,
            tools: list[dict[str, Any]] | None = None,
        ) -> AgentLLMResponse:
            assert system
            names = {t["name"] for t in tools or []}
            self.turns += 1
            if self.turns == 1:
                assert names == {"discover_tools", "shell_run"}
                return AgentLLMResponse("", tool_calls=[ToolCall("0", "pod_read_2", {})])
            if self.turns == 2:
                assert "discover_tools" in str(messages[-1]) and not calls
                assert "pod_read_2" not in names
                return AgentLLMResponse(
                    "", tool_calls=[ToolCall("1", "discover_tools", {"query": "pod_read_2"})]
                )
            if self.turns == 3:
                assert not calls and "pod_read_2" in names and "pod_read_15" not in names
                assert "pod_read_2" in str(messages[-1])
                return AgentLLMResponse("", tool_calls=[ToolCall("2", "pod_read_2", {})])
            assert "demo-pod ready" in str(messages[-1])
            return AgentLLMResponse("ready")

    resources = shell_tool_provider(Session(), Console()).tool_resources()
    agent = build_agent(
        AgentConfig(
            llm=Model(),
            system="Use evidence.",
            tools=(shell_run_tool, *_reads(calls)),
            resolved_integrations={},
            tool_resources=resources,
            max_iterations=5,
        )
    )
    result = agent.run([{"role": "user", "content": "Inspect pods"}])
    assert result.final_text == "ready" and calls == ["read"]


def test_only_authorized_tools_are_loaded_per_turn() -> None:
    calls: list[str] = []
    reads = _reads(calls)
    catalog = ShellCatalog([*reads])
    other = ShellCatalog([*reads])
    discover = catalog.visible[0]
    assert isinstance(discover, RegisteredTool)
    assert discover.run()["sources"] == ["kubernetes"]
    assert discover.run(query="other_source")["tools"] == []
    first = discover.run(query="kubernetes")
    assert first["next_offset"] == 6 and len(catalog.visible) == 7
    discover.run(query="kubernetes")
    assert len(catalog.visible) == 7
    discover.run(query="kubernetes", offset=first["next_offset"])
    assert len(catalog.visible) == 13 and len(other.visible) == 1 and not calls
    assert all(any(t is read for read in reads) for t in catalog.visible[1:])
    assert ShellCatalog([shell_run_tool]).visible == [shell_run_tool]


def test_real_shell_catalog_respects_kubernetes_availability() -> None:
    provider = shell_tool_provider(Session(), Console())
    for sources in ({}, {"kubernetes": {"kubeconfig_path": "fixture-only"}}):
        tools = provider.action_tools(confirm_fn=None, is_tty=False, resolved_integrations=sources)
        catalog = ShellCatalog([*tools, *_reads([])])
        search = next(t for t in catalog.visible if t.name == "discover_tools")
        assert isinstance(search, RegisteredTool)
        page = search.run(query="kubernetes_list_pods")
        assert "fixture-only" not in str(page)
        assert any(t.name == "kubernetes_list_pods" for t in catalog.visible) == bool(sources)
