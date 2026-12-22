"""Terminal follow-ups for a single scoped investigation."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import click

from surfaces.cli.investigation.conversation import Conversation
from surfaces.cli.investigation.evidence import ConfirmRead
from surfaces.cli.investigation.output import render_report
from surfaces.cli.investigation.report import markdown, save_report
from surfaces.cli.investigation.scope import (
    Catalog,
    HistoryOptions,
    Options,
    ScopeError,
    select_scope,
)
from surfaces.cli.investigation.service import investigate


def _scope(session: Conversation, minutes: int) -> None:
    settings = session.scope
    click.echo("Permitted sources / " + ", ".join(settings["sources"]))
    click.echo("Permitted tools / " + ", ".join(settings["tools"]))
    approval = "confirm every read" if settings["confirm_reads"] else "no confirmation"
    click.echo(
        f"Each question / last {minutes} minutes / up to {settings['max_reads']} reads / {approval}"
    )


def _show(turn: dict[str, Any]) -> None:
    click.echo(f"\nReport {turn['turn']} / {turn['start']} to {turn['end']}")
    click.echo(turn["question"])
    for key, value in turn["findings"].items():
        click.echo(f"  {key.replace('_', ' ').title()} / {value}")
    for row in turn["reads"]:
        click.echo(f"  [{row['id']}] {row['source']} / {row['tool']} / {row['status']}")


def _compare(session: Conversation) -> None:
    if len(session.turns) < 2:
        click.echo("Two cited reports are needed for a comparison.")
        return
    previous, current = session.turns[-2], session.turns[-1]
    click.echo("Last two cited reports. Evidence IDs are local to each report.")
    _show(previous)
    _show(current)

    def coverage(turn: dict[str, Any]) -> set[str]:
        return {
            f"{row['source']}/{row['tool']}" for row in turn["reads"] if row["status"] == "observed"
        }

    before, after = coverage(previous), coverage(current)
    click.echo("Newly observed tools / " + (", ".join(sorted(after - before)) or "none"))
    click.echo("No longer observed / " + (", ".join(sorted(before - after)) or "none"))
    click.echo("Changes in read coverage alone cannot establish recovery.")


def run_session(
    initial: str, minutes: int, resolved: Catalog, options: Options, confirm: ConfirmRead | None
) -> None:
    """Start only from terminal input. Every question runs the regular investigation service."""
    scope = select_scope(resolved, datetime.now(UTC), minutes, options)
    if scope.confirm_reads and confirm is None:
        raise ScopeError("Read confirmation requires an interactive terminal.")
    session = Conversation(scope)
    help_text = "/scope  /history  /compare  /report FILE.md  /clear  /help  /exit"
    click.echo("Read-only investigation / " + help_text)
    _scope(session, minutes)
    click.echo("Each question starts fresh checks. Recent summaries are sent as context.")
    if options.remember or options.recall or options.history != HistoryOptions():
        click.echo("Save, recall and metric history options apply to the first question only.")
    latest: str | None = None
    pending = initial.strip()
    while True:
        if not pending:
            try:
                pending = click.prompt("Investigate", default="", show_default=False).strip()
            except click.Abort:
                return
        question, pending = pending, ""
        if not question:
            continue
        if question in {"/exit", "/quit"}:
            return
        if question.startswith("/"):
            if question == "/scope":
                _scope(session, minutes)
            elif question == "/history":
                if not session.turns:
                    click.echo("No cited reports in this session.")
                for turn in session.turns:
                    _show(turn)
            elif question == "/compare":
                _compare(session)
            elif question.startswith("/report "):
                if latest is None:
                    click.echo("Run an investigation first.")
                else:
                    try:
                        save_report(Path(question.partition(" ")[2].strip()), latest)
                        click.echo("Latest investigation exported.")
                    except click.ClickException as exc:
                        click.echo(exc.format_message(), err=True)
            elif question == "/clear":
                latest = None
                session.clear()
                click.echo("Session context cleared. Source permissions unchanged.")
            else:
                click.echo(help_text)
            continue
        report = investigate(
            question, minutes, resolved, options=options, confirm=confirm, conversation=session
        )
        options = replace(options, remember=None, recall=(), history=HistoryOptions())
        if report["status"] == "reported":
            click.echo(f"\nReport {session.number}")
        render_report(report, minutes)
        latest = markdown(report) if report["status"] in {"reported", "inconclusive"} else None
        if report["status"] == "error" or report.get("memory", {}).get("save") == "failed":
            raise SystemExit(1)
