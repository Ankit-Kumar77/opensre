"""CLI adapter for bounded read-only investigations."""

from __future__ import annotations

import json

import click

from infrastructure.process.runtime_flags import is_json_output


@click.command(name="investigate")
@click.argument("incident", required=False)
@click.option(
    "--tool",
    "tools",
    multiple=True,
    metavar="NAME",
    help="Permit only this diagnostic tool. Repeat for more. Defaults to all permitted tools.",
)
@click.option(
    "--confirm-reads",
    is_flag=True,
    help="Approve each diagnostic read in a terminal. Default follows policy.",
)
@click.option(
    "--source",
    "sources",
    multiple=True,
    metavar="SERVICE[:INSTANCE]",
    help="Allow only this source. Repeat for more. Default is all permitted single instances.",
)
@click.option(
    "--exclude-source",
    "excluded",
    multiple=True,
    metavar="SERVICE[:INSTANCE]",
    help="Remove a source from this run. Repeat for more.",
)
@click.option(
    "--max-reads",
    type=click.IntRange(1, 16),
    help="Limit diagnostic attempts. Defaults to the policy limit or 16.",
)
@click.option(
    "--list-sources",
    is_flag=True,
    help="Preview permitted source names and tools without a model or diagnostic reads.",
)
@click.option(
    "--no-dependency-map",
    is_flag=True,
    help="Disable automatic dependency mapping for this investigation. Enabled by default unless restricted by policy.",
)
@click.option(
    "--dependency-focus",
    metavar="NODE",
    help="Show paths for one source/namespace/kind/name ID. Optional. Does not select sources or issue reads.",
)
@click.option(
    "--correlate-within",
    type=click.IntRange(0, 3600),
    help="Maximum gap for automatic cross-source links in seconds. Defaults to the policy limit (300 unless configured). Use 0 for events only.",
)
@click.option(
    "--minutes",
    type=click.IntRange(1, 1440),
    default=30,
    show_default=True,
    help="Lookback in minutes ending now.",
)
def investigate_command(
    incident: str | None,
    minutes: int,
    correlate_within: int | None,
    no_dependency_map: bool,
    dependency_focus: str | None,
    sources: tuple[str, ...],
    excluded: tuple[str, ...],
    max_reads: int | None,
    list_sources: bool,
    tools: tuple[str, ...],
    confirm_reads: bool,
) -> None:
    """Investigate an incident with read-only diagnostics and cited findings."""
    from config.local_env import bootstrap_opensre_env_once
    from infrastructure.harness_providers.integration_resolution import resolve_integrations
    from surfaces.cli.investigation.output import confirm_read, render_report
    from surfaces.cli.investigation.scope import Options, ScopeError
    from surfaces.cli.investigation.service import investigate

    if not list_sources and not (incident or "").strip():
        raise click.UsageError("Provide a nonempty incident description or use --list-sources.")
    if list_sources and incident is not None:
        raise click.UsageError("Omit the incident when previewing sources.")
    try:
        bootstrap_opensre_env_once()
        report = investigate(
            (incident or "").strip(),
            minutes,
            resolve_integrations,
            options=Options(
                sources=sources,
                exclude=excluded,
                max_reads=max_reads,
                correlate_within=correlate_within,
                no_dependency_map=no_dependency_map,
                dependency_focus=dependency_focus,
                preview=list_sources,
                tools=tools,
                confirm_reads=confirm_reads,
            ),
            confirm=confirm_read
            if not is_json_output()
            and click.get_text_stream("stdin").isatty()
            and click.get_text_stream("stderr").isatty()
            else None,
        )
    except ScopeError as exc:
        report = {"status": "invalid_scope", "message": str(exc), "assessment": {}, "evidence": []}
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
        render_report(report, minutes)
    if report["status"] not in ("reported", "preview"):
        raise SystemExit(1 if report["status"] == "error" else 2)
