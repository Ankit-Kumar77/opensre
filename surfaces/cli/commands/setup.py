"""Configure an independent model through the existing onboarding wizard."""

from __future__ import annotations

import click

from surfaces.cli.commands.onboard import _run_onboarding_command


@click.command(name="setup")
@click.pass_context
def setup_command(ctx: click.Context) -> None:
    """Configure your LLM provider and model, then open the shell."""
    from surfaces.cli.wizard.flow import run_wizard

    _run_onboarding_command(run_wizard, ctx=ctx)
