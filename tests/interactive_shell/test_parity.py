"""Programmatic parity validation between the Click CLI and the REPL slash commands."""

from unittest.mock import Mock

import pytest
from rich.console import Console

from surfaces.cli.app import cli
from surfaces.interactive_shell.command_registry import SLASH_COMMANDS, cli_parity
from surfaces.interactive_shell.runtime import input_policy
from surfaces.interactive_shell.session import Session

# Commands that are intentionally excluded from the REPL (e.g. they don't make sense in session).
# 'agent' and 'ask' are excluded because the REPL itself is the agent entry point.
# 'gateway' is excluded because it starts a standalone local HTTP server process.
EXCLUDED_COMMANDS = {"agent", "ask", "gateway"}


def test_cli_slash_command_parity():
    """Ensure every top-level Click command has a corresponding slash command in the REPL."""
    # Get all registered top-level commands from the main Click group
    cli_commands = {name for name, command in cli.commands.items() if not command.hidden}

    # Filter out excluded commands
    expected_commands = cli_commands - EXCLUDED_COMMANDS

    # Get all registered slash commands (strip leading slash for comparison)
    registered_slash_names = {name.lstrip("/") for name in SLASH_COMMANDS}

    # Find missing commands
    missing = expected_commands - registered_slash_names

    assert not missing, (
        f"The following CLI commands are missing from the REPL slash-command registry: {missing}"
    )


def test_slash_command_help_parity():
    """Ensure slash command descriptions are concise and usage is structured."""
    for name, cmd in SLASH_COMMANDS.items():
        assert len(cmd.description) > 10, f"Description for {name} is too short or missing."
        assert "(" not in cmd.description, f"Description for {name} should not contain usage."
        if name in {"/integrations", "/remote", "/tests", "/guardrails"}:
            assert cmd.usage, f"Usage for {name} should list common subcommands."


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("investigate", ["--source", "kubernetes", "--confirm-reads", "inspect pods"]),
        ("incidents", ["search", "failed probes"]),
        ("incidents", []),
        ("investigate", []),
    ],
)
def test_operator_commands_reserve_stdin_and_preserve_scope(
    name: str, args: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    session = Session()
    console = Console()
    run = Mock(return_value=True)
    monkeypatch.setattr(cli_parity, "run_cli_command", run)
    monkeypatch.setattr(input_policy, "repl_tty_interactive", lambda: True)
    command = SLASH_COMMANDS["/" + name]
    assert command.mutating
    assert command.handler(session, console, args)
    run.assert_not_called()
    session.terminal.exclusive_stdin_active = input_policy.turn_needs_exclusive_stdin(
        " ".join([command.name, *args]), session
    )
    assert command.handler(session, console, args)
    run.assert_called_once_with(
        console, [name, *(args or ["--help"])], session=session, capture_output=False
    )
