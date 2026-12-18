"""CLI adapter for bounded read-only investigations."""

from __future__ import annotations

import json

import click

from infrastructure.process.runtime_flags import is_json_output


@click.command(name="investigate")
@click.argument("incident")
@click.option(
    "--minutes",
    type=click.IntRange(1, 1440),
    default=30,
    show_default=True,
    help="Lookback in minutes ending now.",
)
def investigate_command(incident: str, minutes: int) -> None:
    """Investigate an incident with read-only diagnostics and cited findings."""
    from config.local_env import bootstrap_opensre_env_once
    from infrastructure.harness_providers.integration_resolution import resolve_integrations
    from surfaces.cli.investigation.service import investigate

    if not incident.strip():
        raise click.UsageError("Provide a nonempty incident description.")
    try:
        bootstrap_opensre_env_once()
        report = investigate(incident.strip(), minutes, resolve_integrations())
    except Exception as exc:
        report = {
            "status": "error",
            "message": f"Investigation failed ({type(exc).__name__}). Check opensre setup and integration configuration.",
            "assessment": {},
            "evidence": [],
        }
    if is_json_output():
        click.echo(json.dumps(report, ensure_ascii=False))
    else:
        click.echo(f"Investigation / {report['status']} / last {minutes} minutes")
        if report.get("message"):
            click.echo(report["message"])
        for section, body in report["assessment"].items():
            click.echo(f"\n{section.replace('_', ' ').title()}\n{body}")
        if report["evidence"]:
            click.echo("\nEvidence collected (UTC)")
        for row in report["evidence"]:
            counts = ", ".join(f"{number} {key}" for key, number in row["counts"].items())
            click.echo(
                f"[{row['id']}] {row['collected_utc']}  {row['tool']}  {row['status']}  {counts}".rstrip()
            )
    if report["status"] != "reported":
        raise SystemExit(1 if report["status"] == "error" else 2)
