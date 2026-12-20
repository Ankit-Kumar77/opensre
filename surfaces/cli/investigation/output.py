"""Plain terminal output for the investigation command."""

from typing import Any

import click


def confirm_read(source: str, tool: str, arguments: str) -> bool:
    """Present only validated public arguments. Credentials stay in the connector."""
    click.echo(f"Read / {source} / {tool}", err=True)
    click.echo(f"Arguments / {arguments}", err=True)
    try:
        return click.confirm("Allow this read?", default=False, err=True)
    except click.Abort as exc:
        # Stop the entire investigation instead of letting a tool hook retry after Ctrl+C.
        raise KeyboardInterrupt from exc


def render_report(report: dict[str, Any], minutes: int) -> None:
    if report["status"] == "preview":
        click.echo("Permitted diagnostic sources (configuration only)")
        click.echo(f"Limits / {report['max_reads']} reads / {report['max_minutes']} minutes")
        if report["require_source"]:
            click.echo("Explicit --source required.")
        if report["confirm_reads"]:
            click.echo("Each read requires terminal confirmation.")
        if not report["sources"]:
            click.echo("No permitted sources. Check integrations setup and investigation.toml.")
        for name, tools in sorted(report["sources"].items()):
            click.echo(f"\n{name}")
            for tool in tools:
                click.echo(f"  {tool}")
        return
    click.echo(f"Investigation / {report['status']} / last {minutes} minutes")
    if scope := report.get("scope"):
        click.echo(f"Permitted sources / {', '.join(scope['sources']) or 'none'}")
        click.echo(f"Reads / {report['reads_used']} of {scope['max_reads']}")
    for denial in report.get("denied_reads", []):
        click.echo(f"Denied / {denial['source']} / {denial['tool']}")
    if report.get("message"):
        click.echo(report["message"])
    for section, body in report["assessment"].items():
        click.echo(f"\n{section.replace('_', ' ').title()}\n{body}")
    if report.get("hypotheses"):
        click.echo("\nHypothesis checks")
    for row in report.get("hypotheses", []):
        click.echo(f"[{row['id']}] {row['status']} / {row['claim']}")
        click.echo(f"  Prediction / {row['prediction']}")
        click.echo(f"  Test / {row['test_tool']}")
        for key in ("basis", "support", "against"):
            if row[key]:
                click.echo(f"  {key.title()} / " + ", ".join(row[key]))
    if report["evidence"]:
        click.echo("\nEvidence collected (UTC)")
    for row in report["evidence"]:
        counts = ", ".join(f"{k} {v}" for k, v in row["counts"].items())
        click.echo(
            f"[{row['id']}] {row['collected_utc']}  {row['source']}  {row['tool']}  {row['status']}  {counts}".rstrip()
        )
