"""Operator commands for local knowledge and explicitly enabled alert investigations."""

from __future__ import annotations

import json
import shutil
import textwrap
from pathlib import Path
from typing import Any

import click

from config.constants.paths import session_home
from infrastructure.process.runtime_flags import is_json_output
from surfaces.cli.investigation.scope import ScopeError, load_policy, memory_sources
from surfaces.cli.investigation.storage.database import IncidentError
from surfaces.cli.investigation.storage.entries import KINDS, Entry, Store


class IncidentGroup(click.Group):
    def invoke(self, ctx: click.Context) -> Any:
        try:
            return super().invoke(ctx)
        except (IncidentError, ScopeError) as exc:
            if is_json_output():
                click.echo(json.dumps({"status": "error", "message": str(exc)}))
                raise click.exceptions.Exit(2) from exc
            raise click.ClickException(str(exc)) from exc


@click.group("incidents", cls=IncidentGroup)
@click.option(
    "--source",
    "sources",
    multiple=True,
    metavar="SERVICE[:INSTANCE]",
    help="Limit to these sources. Repeat for mixed records. Required for add and watch. Otherwise defaults to policy.",
)
@click.pass_context
def incidents_command(ctx: click.Context, sources: tuple[str, ...]) -> None:
    """Manage local incident history and operator knowledge."""
    ctx.obj = sources


def _store(sources: tuple[str, ...], *, adding: bool = False) -> Store:
    policy = load_policy()
    selected = memory_sources(policy, sources)
    if adding and not sources:
        raise IncidentError("Add requires at least one --source before add.")
    return Store(
        session_home(),
        None if selected is None else frozenset(selected),
        None if policy.allowed_tools is None else frozenset(policy.allowed_tools),
    )


def _render(entry: Entry, *, full: bool = False) -> None:
    if is_json_output():
        click.echo(json.dumps(entry.public(), ensure_ascii=False))
        return
    width = max(32, shutil.get_terminal_size().columns)
    click.echo(f"{entry.id} / {entry.kind}")
    click.echo(textwrap.fill(entry.title, width=width))
    click.echo(
        textwrap.fill(
            f"{entry.created_utc} / {entry.origin} / " + ", ".join(entry.sources), width=width
        )
    )
    if entry.verdict:
        click.echo(textwrap.fill(f"Review / {entry.verdict} / {entry.reviewed_utc}", width=width))
    if entry.confirmed_utc:
        click.echo(f"Operator confirmed / {entry.confirmed_utc}")
    if full:
        for label, value in (
            ("Notes", entry.body),
            ("Confirmed cause", entry.cause),
            ("Successful remediation", entry.remediation),
        ):
            if value:
                click.echo(f"\n{label}")
                for line in value.splitlines():
                    click.echo(textwrap.fill(line, width=width))


@incidents_command.command("add")
@click.option("--kind", type=click.Choice(KINDS), default="incident", show_default=True)
@click.option("--title", required=True, help="Short title, up to 160 characters.")
@click.option(
    "--body", required=True, help="Notes up to 12000 characters. Pass - to read standard input."
)
@click.pass_obj
def add(sources: tuple[str, ...], kind: str, title: str, body: str) -> None:
    """Create a local note for the selected sources."""
    store = _store(sources, adding=True)
    if body == "-":
        body = click.get_text_stream("stdin").read(12001)
    _render(store.add(kind=kind, title=title, body=body, sources=tuple(store.sources or ())))


@incidents_command.command("search")
@click.option(
    "--unreviewed", is_flag=True, help="Only generated reports awaiting review. Off by default."
)
@click.argument("query", required=False, default="")
@click.option("--kind", type=click.Choice(KINDS), help="Optional entry type. All types by default.")
@click.option(
    "--confirmed", is_flag=True, help="Only operator-confirmed incidents. Off by default."
)
@click.option(
    "--ranked",
    is_flag=True,
    help="Rank distinct word matches and prefer confirmed results on ties. Excludes rejected reports. Off by default.",
)
@click.option(
    "--since-days",
    type=click.IntRange(1, 3650),
    help="Only entries created within this many days. All ages by default.",
)
@click.option("--limit", type=click.IntRange(1, 50), default=10, show_default=True)
@click.pass_obj
def search(
    sources: tuple[str, ...],
    query: str,
    kind: str | None,
    confirmed: bool,
    limit: int,
    unreviewed: bool,
    ranked: bool,
    since_days: int | None,
) -> None:
    """Find literal text or list recent entries when QUERY is omitted."""
    entries = _store(sources).search(
        query,
        kind=kind,
        confirmed=confirmed,
        limit=limit,
        ranked=ranked,
        unreviewed=unreviewed,
        since_days=since_days,
    )
    if is_json_output():
        click.echo(
            json.dumps(
                [
                    {
                        "id": e.id,
                        "kind": e.kind,
                        "title": e.title,
                        "created_utc": e.created_utc,
                        "sources": e.sources,
                        "origin": e.origin,
                        "confirmed_utc": e.confirmed_utc,
                        "verdict": e.verdict,
                    }
                    for e in entries
                ],
                ensure_ascii=False,
            )
        )
        return
    if not entries:
        click.echo("No matching entries.")
    for entry in entries:
        click.echo()
        _render(entry)


@incidents_command.command("show")
@click.argument("entry_id")
@click.pass_obj
def show(sources: tuple[str, ...], entry_id: str) -> None:
    """Read one entry by exact ID."""
    _render(_store(sources).get(entry_id), full=True)


@incidents_command.command("confirm")
@click.argument("entry_id")
@click.option("--cause", required=True, help="Verified cause, up to 1000 characters.")
@click.option("--remediation", help="Optional successful fix, up to 2000 characters.")
@click.pass_obj
def confirm(sources: tuple[str, ...], entry_id: str, cause: str, remediation: str | None) -> None:
    """Record a verified outcome once, after independent operator review."""
    _render(_store(sources).confirm(entry_id, cause, remediation), full=True)


@incidents_command.command("forget")
@click.argument("entry_id")
@click.option(
    "--yes", is_flag=True, required=True, help="Permanently remove only this local entry."
)
@click.pass_obj
def forget(sources: tuple[str, ...], entry_id: str, yes: bool) -> None:
    """Delete one exact local entry with explicit confirmation."""
    if not yes:
        raise IncidentError("Supply --yes to remove this record.")
    _store(sources).forget(entry_id)
    click.echo(json.dumps({"forgotten": entry_id}) if is_json_output() else f"Removed {entry_id}")


def _watch_event(event: dict[str, Any]) -> None:
    if is_json_output():
        click.echo(json.dumps(event))
        return
    width = max(32, shutil.get_terminal_size().columns)
    click.echo(f"Alert investigation / {event['status']}")
    if event["status"] == "listening":
        click.echo(f"http://127.0.0.1:{event['port']}/alerts")
        click.echo("Press Ctrl+C to stop.")
    for key, value in event.items():
        if key == "status" or value is None:
            continue
        if key == "metrics":
            click.echo(
                textwrap.fill(
                    f"Run / {value['duration_ms']} ms / {value['model_requests']} model requests",
                    width=width,
                )
            )
            if value.get("rejected_fields"):
                click.echo(
                    textwrap.fill(
                        "Rejected fields / " + ", ".join(value["rejected_fields"]), width=width
                    )
                )
        elif key == "evidence":
            for row in value:
                click.echo(
                    textwrap.fill(
                        f"[{row['id']}] {row['source']} / {row['tool']} / {row['status']} / {row['duration_ms']} ms",
                        width=width,
                        subsequent_indent="  ",
                    )
                )
        else:
            display = value if isinstance(value, str) else json.dumps(value)
            click.echo(textwrap.fill(f"{key} = {display}", width=width))


@incidents_command.command("watch")
@click.option(
    "--tool",
    "tools",
    required=True,
    multiple=True,
    metavar="NAME",
    help="Permit this diagnostic tool. Repeat for more.",
)
@click.option(
    "--match",
    "matches",
    required=True,
    multiple=True,
    metavar="KEY=VALUE",
    help="Require an exact alert label. Repeat to require all.",
)
@click.option(
    "--port",
    required=True,
    type=click.IntRange(1024, 65535),
    help="Loopback port for POST /alerts.",
)
@click.option(
    "--minutes",
    type=click.IntRange(1, 1440),
    default=30,
    show_default=True,
    help="Lookback per investigation.",
)
@click.option(
    "--max-reads",
    type=click.IntRange(1, 16),
    default=4,
    show_default=True,
    help="Diagnostic attempts per group.",
)
@click.option(
    "--group-wait",
    type=click.IntRange(5, 300),
    default=5,
    show_default=True,
    help="Seconds to group matching episodes before dispatch. Leave five seconds before expiry.",
)
@click.option(
    "--cooldown",
    type=click.IntRange(5, 300),
    default=30,
    show_default=True,
    help="Seconds to wait after each run.",
)
@click.option(
    "--token-file",
    type=click.Path(path_type=Path, dir_okay=False, exists=True, readable=True),
    help="Read a rotating bearer token on each delivery. Defaults to OPENSRE_ALERT_LISTENER_TOKEN.",
)
@click.option(
    "--notify",
    "channels",
    type=click.Choice(["slack", "email"]),
    multiple=True,
    help="Send report ID and counts to a configured default destination. Repeat for both. Off by default.",
)
@click.option(
    "--preview-alerts",
    type=click.Path(path_type=Path, dir_okay=False, exists=True, readable=True),
    help="With --check, preview matching groups from one local Alertmanager JSON file. Off by default.",
)
@click.option(
    "--check",
    is_flag=True,
    help="Validate settings without listening, running the model or writing history.",
)
@click.pass_obj
def watch_command(
    sources: tuple[str, ...],
    tools: tuple[str, ...],
    matches: tuple[str, ...],
    port: int,
    minutes: int,
    max_reads: int,
    cooldown: int,
    group_wait: int,
    channels: tuple[str, ...],
    token_file: Path | None,
    preview_alerts: Path | None,
    check: bool,
) -> None:
    """Investigate matching Alertmanager alerts. Requires --source before watch and a listener bearer token."""
    from config.local_env import bootstrap_opensre_env_once
    from surfaces.cli.investigation.watch import WatchPlan, watch

    try:
        bootstrap_opensre_env_once()
        watch(
            WatchPlan(
                sources,
                tools,
                matches,
                minutes,
                max_reads,
                port,
                cooldown,
                channels,
                token_file,
                group_wait=group_wait,
            ),
            check,
            _watch_event,
            preview_alerts=preview_alerts,
        )
    except (ScopeError, IncidentError):
        raise
    except Exception as exc:
        raise IncidentError(
            f"Watch stopped ({type(exc).__name__}). Check the port and local configuration."
        ) from exc


@incidents_command.command("review")
@click.argument("entry_id")
@click.option(
    "--verdict",
    required=True,
    type=click.Choice(["accurate", "incorrect", "unsupported"]),
    metavar="RATING",
    help="Use accurate, incorrect or unsupported.",
)
@click.pass_obj
def review(sources: tuple[str, ...], entry_id: str, verdict: str) -> None:
    """Rate a saved report once after independent review."""
    _render(_store(sources).review(entry_id, verdict))


@incidents_command.command("quality")
@click.option(
    "--since-days",
    type=click.IntRange(1, 3650),
    help="Include reports created within this many days. All ages by default.",
)
@click.option(
    "--rates", is_flag=True, help="Include review coverage and verdict fractions. Off by default."
)
@click.pass_obj
def quality(sources: tuple[str, ...], since_days: int | None, rates: bool) -> None:
    """Count reviewed and unreviewed reports in scope."""
    counts = _store(sources).quality(since_days=since_days)
    result: dict[str, int | float | None] = dict(counts)
    if rates:
        total = sum(counts.values())
        reviewed = total - counts["unreviewed"]
        result.update(
            total=total, reviewed=reviewed, review_coverage=reviewed / total if total else None
        )
        for verdict in ("accurate", "incorrect", "unsupported"):
            result[f"reviewed_{verdict}_rate"] = counts[verdict] / reviewed if reviewed else None
    if is_json_output():
        click.echo(json.dumps(result))
    else:
        for name, value in result.items():
            display = (
                f"{value:.1%}"
                if isinstance(value, float)
                else str(value)
                if value is not None
                else "n/a"
            )
            click.echo(f"{name} / {display}")


@incidents_command.command("prune")
@click.option(
    "--older-than-days",
    type=click.IntRange(1, 3650),
    required=True,
    help="Keep generated reports for at least this many days.",
)
@click.option("--yes", is_flag=True, help="Delete eligible reports. Default previews the count.")
@click.pass_obj
def prune(sources: tuple[str, ...], older_than_days: int, yes: bool) -> None:
    """Expire old generated reports. Preserve reviews, confirmations and manual notes."""
    count = _store(sources).prune(older_than_days, apply=yes)
    action = "deleted" if yes else "eligible"
    click.echo(json.dumps({action: count}) if is_json_output() else f"Reports {action} / {count}")


@incidents_command.command("benchmark")
@click.option(
    "--baseline",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Optional previous release manifest with the same cases, expected outcomes and diagnostic scope.",
)
@click.argument("manifest", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.pass_obj
def benchmark_command(sources: tuple[str, ...], manifest: Path, baseline: Path | None) -> None:
    """Score a reviewed JSON manifest against adjacent investigation reports offline."""
    from surfaces.cli.investigation.benchmark import benchmark

    result = benchmark(manifest, sources, baseline=baseline)
    if is_json_output():
        click.echo(json.dumps(result))
    else:
        for name, value in result.items():
            if name == "comparison":
                click.echo("Change from baseline (candidate minus baseline)")
                for metric, delta in value["delta"].items():
                    display = f"{delta:+.6g}" if delta is not None else "n/a"
                    click.echo(f"  {metric} / {display}")
                for label in ("regressions", "improvements", "changed_failures"):
                    click.echo(f"{label.replace('_', ' ').title()} / {len(value[label])}")
                    for row in value[label]:
                        click.echo(f"  {row['id']} / {row['before']} -> {row['after']}")
                continue
            click.echo(
                f"{name.replace('_', ' ').title()} / {value if value is not None else 'n/a'}"
            )
    if result["pass_rate"] < 1:
        raise click.exceptions.Exit(1)
