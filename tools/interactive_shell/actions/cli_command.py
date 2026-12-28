"""CLI command tool."""

from __future__ import annotations

import re
import shlex
from typing import Any

import click

from core.agent_harness.tools import (
    ActionToolScope,
    capability_available_from_sources,
    execute_with_action_context,
)
from core.domain.memory.safety import redact_memory_unsafe_text
from core.domain.types.tools import ToolSurface
from core.tool import RegisteredTool, SideEffectLevel
from core.tool_framework.utils import object_schema, string_property
from tools.interactive_shell.cli import OpensreRunOutcome, run_opensre_cli_command_result
from tools.interactive_shell.subprocess import require_subprocess_presenter


def _unknown_command(payload: str, ctx: ActionToolScope) -> str | None:
    """Check explicit command names against the host catalog without running callbacks."""
    group = getattr(getattr(ctx.session, "terminal", None), "cli_command_group", None)
    if not isinstance(group, click.Group):
        return None
    try:
        tokens = shlex.split(payload)
    except ValueError:
        return "Malformed CLI arguments. Check quoting before retrying."
    while tokens and isinstance(group, click.Group):
        name = tokens.pop(0)
        if name.startswith("-"):
            if name in {"--help", "-h", "--version"}:
                return None
            # Leave complex options and their values to Click's own parser.
            if any(
                isinstance(p, click.Option) and p.is_flag and name in (*p.opts, *p.secondary_opts)
                for p in group.params
            ):
                continue
            return None
        with click.Context(group) as context:
            if name not in group.list_commands(context):
                return (
                    "Unknown OpenSRE subcommand. Nothing ran. Check the OpenSRE command "
                    "catalog before retrying. For infrastructure evidence use an available "
                    "connector or shell_run with the native CLI (for example kubectl get pods "
                    "in the intended namespace). Respect the requested scope and approvals."
                )
            if not tokens:
                break
            group = group.get_command(context, name)
    return None


def execute_cli_command_tool(args: dict[str, Any], ctx: ActionToolScope) -> dict[str, Any]:
    payload = str(args.get("payload", "")).strip()
    if not payload:
        return {"ok": False, "error": "Missing OpenSRE command."}
    error = _unknown_command(payload, ctx)
    if error:
        return {"ok": False, "error": error}
    result = run_opensre_cli_command_result(payload, require_subprocess_presenter(ctx))
    if result.outcome == OpensreRunOutcome.EXECUTED_BACKGROUND:
        return {
            "ok": True,
            "status": "started",
            "message": "Check task output before drawing conclusions.",
        }
    if (run := result.foreground) is not None:
        if run.start_failed:
            return {
                "ok": False,
                "status": "start_failed",
                "error": "Command could not start. Check the installation.",
            }
        if run.timed_out:
            return {
                "ok": False,
                "status": "timeout",
                "error": "Command timed out. Results incomplete. Do not repeat unchanged.",
            }
        if not result.succeeded:
            return {
                "ok": False,
                "status": "failed",
                "exit_code": run.exit_code,
                "error": "Command failed. Check terminal diagnostics before retrying.",
            }
        feedback: dict[str, Any] = {"ok": True, "status": "completed", "exit_code": run.exit_code}
        # Other commands may print configuration or credentials. Keep stderr local.
        if payload in {"health", "version", "integrations list"}:
            preview = redact_memory_unsafe_text(run.stdout)
            if re.search(
                r"(?i)password|passwd|private key|authorization|bearer |credential|secret|token|api[_ -]?key",
                preview,
            ):
                feedback["output_withheld"] = True
                return feedback
            feedback.update(stdout=preview[:4096], truncated=len(preview) > 4096)
        return feedback
    if result.succeeded:
        return {"ok": True, "status": "completed"}
    if result.outcome == OpensreRunOutcome.DECLINED:
        return {
            "ok": False,
            "cancelled": True,
            "error": "Operator declined. Do not retry or bypass approval.",
        }
    if result.outcome == OpensreRunOutcome.HANDED_OFF:
        return {
            "ok": False,
            "error": "Interactive setup requires user input. Wait for the operator.",
        }
    return {"ok": False, "error": "OpenSRE command failed or was blocked. No successful result."}


def run_cli_command(*, payload: str, context: Any) -> dict[str, Any]:
    return execute_with_action_context({"payload": payload}, context, execute_cli_command_tool)


cli_exec_tool = RegisteredTool(
    name="cli_exec",
    description=(
        "Run an `opensre` CLI subcommand payload (without the leading `opensre ` prefix). "
        "Use only registered commands such as health and integrations list. "
        "For local infrastructure diagnostics use the matching connector or shell_run with the native CLI."
    ),
    input_schema=object_schema(
        properties={
            "payload": string_property(
                description=(
                    "CLI payload passed to `opensre` without the leading command prefix "
                    "(for example: `integrations list`, `health`). "
                    "Must not start with `opensre `."
                ),
                min_length=1,
            )
        },
        required=("payload",),
    ),
    use_cases=[
        "Check OpenSRE health or list and verify configured integrations using documented subcommands."
    ],
    source="interactive_shell",
    surfaces=(ToolSurface.ACTION,),
    side_effect_level=SideEffectLevel.MUTATING,
    parallel_safe=False,
    accepts_runtime_context=True,
    run=run_cli_command,
    is_available=lambda sources: capability_available_from_sources(sources, "cli_commands"),
)


__all__ = ["cli_exec_tool", "execute_cli_command_tool"]
