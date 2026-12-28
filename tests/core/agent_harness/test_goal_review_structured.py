"""Inner ReAct goal reviewer uses closed structured verdicts."""

from __future__ import annotations

from typing import Any

from core.agent.goals import GoalObservation
from core.agent_harness.session.pending_choice import AskUserQuestion, format_ask_user_answers
from core.agent_harness.turns.action_driver import _goal_review_user_request
from core.agent_harness.turns.goal_review import build_goal_reviewer
from core.agent_harness.turns.turn_snapshot import TurnSnapshot
from core.llm.types import AgentLLMResponse


class _ScriptedLLM:
    model_id = "test"

    def __init__(self, content: str) -> None:
        self.content = content
        self.invokes = 0
        self.prompt = ""

    def tool_schemas(self, tools: list[Any]) -> list[dict[str, Any]]:
        _ = tools
        return []

    def invoke(
        self,
        messages: list[dict[str, Any]],
        *,
        system: str | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> AgentLLMResponse:
        _ = (messages, system, tools)
        self.invokes += 1
        self.prompt = str(messages)
        return AgentLLMResponse(content=self.content)


def _obs(*, text: str = "done", evidence: int = 1) -> GoalObservation:
    return GoalObservation(
        final_text=text,
        evidence_count=evidence,
        iteration=1,
        max_iterations=4,
    )


def test_goal_reviewer_rejects_while_task_plan_incomplete() -> None:
    """Do not idle with Plan · n/m and a mid-list ● — keep the turn going."""
    llm = _ScriptedLLM('{"verdict": "GOAL_REACHED"}')
    goal = build_goal_reviewer(
        llm,
        "check checkout latency",
        executed_tool_names=["call_mcp_tool"],
        plan_incomplete=lambda: True,
    )
    assert goal.verify is not None
    assert goal.verify(_obs()) is False
    assert llm.invokes == 0  # deterministic plan gate — no LLM spend
    assert goal.nudge is not None
    assert "unfinished steps" in goal.nudge(_obs())


def test_goal_reviewer_ignores_plan_gate_when_complete() -> None:
    llm = _ScriptedLLM('{"verdict": "GOAL_REACHED"}')
    goal = build_goal_reviewer(
        llm,
        "check checkout latency",
        executed_tool_names=["call_mcp_tool"],
        plan_incomplete=lambda: False,
    )
    assert goal.verify is not None
    assert goal.verify(_obs()) is True
    assert llm.invokes == 1


def test_task_plan_blocks_conclusion_helpers() -> None:
    from core.agent_harness.task_plan.plan import parse_task_plan
    from core.agent_harness.turns.goal_review import task_plan_blocks_conclusion

    incomplete, _ = parse_task_plan(
        {
            "plan": [
                {"step": "Discover", "status": "completed"},
                {"step": "Query", "status": "in_progress"},
                {"step": "Verify", "status": "pending"},
            ]
        }
    )
    done, _ = parse_task_plan(
        {
            "plan": [
                {"step": "Discover", "status": "completed"},
                {"step": "Verify", "status": "completed"},
            ]
        }
    )
    assert incomplete is not None and done is not None
    assert task_plan_blocks_conclusion(task_plan=incomplete, plan_only=False) is True
    assert task_plan_blocks_conclusion(task_plan=incomplete, plan_only=True) is False
    assert task_plan_blocks_conclusion(task_plan=done, plan_only=False) is False
    assert task_plan_blocks_conclusion(task_plan=None, plan_only=False) is False


def test_goal_reviewer_accepts_on_structured_reached() -> None:
    llm = _ScriptedLLM('{"verdict": "GOAL_REACHED"}')
    goal = build_goal_reviewer(llm, "delete the cron", executed_tool_names=["shell_run"])
    assert goal.verify is not None
    assert goal.verify(_obs()) is True


def test_goal_reviewer_fails_open_on_free_text() -> None:
    """Prose without JSON must accept (fail open) — never force extra ReAct work."""
    llm = _ScriptedLLM("NOT_REACHED — keep going")
    goal = build_goal_reviewer(llm, "delete the cron", executed_tool_names=["shell_run"])
    assert goal.verify is not None
    assert goal.verify(_obs()) is True


def test_structured_answer_goal_review_recovers_latest_non_qa_user_request() -> None:
    original = "For facebook/react, return merged PR count, median time-to-merge, and star gain."
    prior_answers = format_ask_user_answers(
        (AskUserQuestion(label="Window", title="Which window?", options=("7d", "30d")),),
        ("7d",),
    )
    current_answers = format_ask_user_answers(
        (AskUserQuestion(label="Zone", title="Which timezone?", options=("UTC", "Local")),),
        ("UTC",),
    )
    snapshot = TurnSnapshot(
        text=current_answers,
        conversation_messages=(
            ("user", original),
            ("assistant", "Which window?"),
            ("user", prior_answers),
            ("assistant", "Which timezone?"),
        ),
        configured_integrations=(),
        configured_integrations_known=True,
        reasoning_effort=None,
    )

    assert _goal_review_user_request(current_answers, snapshot) == original


def test_ordinary_turn_goal_review_uses_current_message() -> None:
    snapshot = TurnSnapshot(
        text="Run the same analysis for vercel/next.js",
        conversation_messages=(("user", "Analyze facebook/react"),),
        configured_integrations=(),
        configured_integrations_known=True,
        reasoning_effort=None,
    )

    assert _goal_review_user_request(snapshot.text, snapshot) == snapshot.text


def test_catalog_and_failed_reads_do_not_prove_goal_completion() -> None:
    from types import SimpleNamespace

    from core.agent_harness.turns.action_driver import _generic_tool_result_counts
    from core.agent_harness.turns.goal_review import tap_executed_tool_names
    from core.events import ToolExecutionEndEvent
    from core.llm.types import ToolCall
    from core.tool.execution import ToolExecutionResult

    names: list[str] = []
    outcomes: list[str] = []
    tap = tap_executed_tool_names(None, names, outcomes)
    llm = _ScriptedLLM('{"verdict":"NOT_REACHED"}')
    goal = build_goal_reviewer(llm, "Inspect pods", names, outcomes=outcomes)
    result = SimpleNamespace(tool_results=[])
    for name, payload in (
        ("discover_tools", {"tools": ["pods"]}),
        ("pods", {"ok": False}),
        ("job", {"status": "started"}),
    ):
        tap(ToolExecutionEndEvent(name, name, {"private": "hidden"}, payload, False, 1))
        result.tool_results.append(
            (ToolCall(name, name, {}), ToolExecutionResult(content="", details=payload))
        )
    assert _generic_tool_result_counts(result) == (3, 0)
    observation = _obs(text="All pods ready", evidence=3)
    assert goal.verify and not goal.verify(observation)
    assert (
        "catalog only" in llm.prompt
        and "failed or declined" in llm.prompt
        and "pending" in llm.prompt
    )
    assert "hidden" not in llm.prompt
    assert goal.nudge and "authorized" in goal.nudge(observation)
    assert goal.verify(observation) and llm.invokes == 1
    result.tool_results.append((ToolCall("4", "pods", {}), ToolExecutionResult(content="ready")))
    assert _generic_tool_result_counts(result) == (4, 1)
