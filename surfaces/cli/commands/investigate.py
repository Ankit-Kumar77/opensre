"""CLI adapter for bounded read-only investigations."""

from __future__ import annotations

import json
from pathlib import Path

import click

from infrastructure.process.runtime_flags import is_json_output


@click.command(name="investigate")
@click.argument("incident", required=False)
@click.option(
    "--report",
    "report_path",
    type=click.Path(path_type=Path, dir_okay=False),
    metavar="FILE.md",
    help="Create a new Markdown incident handoff. Off by default. In interactive mode use /report FILE.md.",
)
@click.option(
    "--interactive",
    "-i",
    is_flag=True,
    help="Ask follow-up questions in a scoped terminal session. Initial incident optional. Off by default.",
)
@click.option(
    "--remember",
    metavar="TITLE",
    help="Save a cited summary locally under this title (1 to 160 characters). Off by default.",
)
@click.option(
    "--recall",
    multiple=True,
    metavar="ID",
    help="Send selected past notes to the configured model. Up to three exact IDs, one read each. Off by default.",
)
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
    "--history-query",
    metavar="METRICSQL",
    help="Optional single-series VictoriaMetrics expression. No historical reads by default.",
)
@click.option(
    "--compare",
    type=click.Choice(["day", "week"]),
    multiple=True,
    help="Compare the same UTC window 1 or 7 days earlier. Repeat for both. Each uses one read. Default is no comparison.",
)
@click.option(
    "--memory", is_flag=True, help="Check a memory gauge for sustained growth. Off by default."
)
@click.option(
    "--capacity-limit",
    type=float,
    metavar="UNITS",
    help="Optional positive upper threshold in the gauge's units.",
)
@click.option(
    "--change-at",
    metavar="TIMESTAMP",
    help="Optional offset-aware change time inside the incident window. Compare before and after medians.",
)
@click.option(
    "--slo-target",
    type=float,
    metavar="PERCENT",
    help="Optional time-based objective between 0 and 100. Query success fractions from 0 to 1.",
)
@click.option(
    "--history-only",
    is_flag=True,
    help="Run only --history-query and requested comparisons without an incident description or model. Off by default.",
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
    report_path: Path | None,
    interactive: bool,
    remember: str | None,
    recall: tuple[str, ...],
    minutes: int,
    history_query: str | None,
    compare: tuple[str, ...],
    memory: bool,
    capacity_limit: float | None,
    change_at: str | None,
    slo_target: float | None,
    history_only: bool,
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
    from surfaces.cli.investigation.scope import HistoryOptions, Options, ScopeError
    from surfaces.cli.investigation.service import investigate

    if report_path is not None:
        if interactive or list_sources or history_only:
            raise click.UsageError(
                "Use --report for a single model-led investigation. In interactive mode use /report FILE.md."
            )
        if (
            report_path.suffix.lower() != ".md"
            or report_path.exists()
            or not report_path.parent.is_dir()
        ):
            raise click.UsageError("Choose a new .md file in an existing folder.")
    if interactive and (is_json_output() or list_sources or history_only):
        raise click.UsageError(
            "Use --interactive without --json, --list-sources or --history-only."
        )
    if interactive and not (
        click.get_text_stream("stdin").isatty() and click.get_text_stream("stdout").isatty()
    ):
        raise click.UsageError("--interactive requires terminal input and output.")
    if history_query is not None and not history_query.strip():
        raise click.UsageError("Supply a nonempty --history-query.")
    if history_only and (incident is not None or dependency_focus is not None or list_sources):
        raise click.UsageError(
            "Omit the incident, --dependency-focus and --list-sources with --history-only."
        )
    if not interactive and not list_sources and not history_only and not (incident or "").strip():
        raise click.UsageError("Provide a nonempty incident description or use --list-sources.")
    if list_sources and incident is not None:
        raise click.UsageError("Omit the incident when previewing sources.")
    try:
        bootstrap_opensre_env_once()
        options = Options(
            sources=sources,
            remember=remember,
            recall=recall,
            history=HistoryOptions(
                query=history_query or "",
                compare=compare,
                memory=memory,
                capacity_limit=capacity_limit,
                change_at=change_at,
                slo_target=slo_target,
                only=history_only,
            ),
            exclude=excluded,
            max_reads=max_reads,
            correlate_within=correlate_within,
            no_dependency_map=no_dependency_map,
            dependency_focus=dependency_focus,
            preview=list_sources,
            tools=tools,
            confirm_reads=confirm_reads,
        )
        confirm = (
            confirm_read
            if not is_json_output()
            and click.get_text_stream("stdin").isatty()
            and click.get_text_stream("stderr").isatty()
            else None
        )
        if interactive:
            from surfaces.cli.investigation.interactive import run_session

            run_session(incident or "", minutes, resolve_integrations, options, confirm)
            return
        report = investigate(
            (incident or "").strip(),
            minutes,
            resolve_integrations,
            options=options,
            confirm=confirm,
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
    if report_path is not None and report["status"] in {"reported", "inconclusive"}:
        from surfaces.cli.investigation.report import markdown, save_report

        save_report(report_path, markdown(report))
    if report.get("memory", {}).get("save") == "failed":
        raise SystemExit(1)
    if report["status"] not in ("reported", "preview"):
        raise SystemExit(1 if report["status"] == "error" else 2)
