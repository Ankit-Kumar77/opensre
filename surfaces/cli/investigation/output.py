"""Plain terminal output for the investigation command."""

import shutil
import textwrap
from typing import Any

import click

from surfaces.cli.investigation.dependency_output import render_dependencies
from surfaces.cli.investigation.history_output import render_history


def confirm_read(source: str, tool: str, arguments: str) -> bool:
    """Present only validated public arguments. Credentials stay in the connector."""
    click.echo(f"Read / {source} / {tool}", err=True)
    click.echo(f"Arguments / {arguments}", err=True)
    try:
        return click.confirm("Allow this read?", default=False, err=True)
    except click.Abort as exc:
        # Stop the entire investigation instead of letting a tool hook retry after Ctrl+C.
        raise KeyboardInterrupt from exc


def _matching(seconds: int) -> str:
    return f"Cross-source links within {seconds}s" if seconds else "Automatic links disabled"


def _timeline(data: dict[str, Any]) -> None:
    """Keep the terminal view compact while retaining event and evidence references."""
    width = max(32, shutil.get_terminal_size().columns)

    def line(text: str) -> None:
        click.echo(textwrap.fill(text, width=width, subsequent_indent="  ", break_on_hyphens=False))

    events = data["events"]
    links = data["links"]
    click.echo()
    line("Observed events (UTC)")
    if not events:
        line("No event times in the requested window.")
    for row in events[:12]:
        at = row["at_utc"].removesuffix("+00:00").replace("T", " ")
        context = " / ".join(
            row[k]
            for k in ("detail", "environment", "cluster", "namespace", "pod", "service")
            if row.get(k)
        )
        line(
            f"{at} [{row['id']}] [{row['evidence']}] {row['source']} / {row['kind'].replace('_', ' ')}"
            + (f" / {context}" if context else "")
        )
    if data["outside_window"] or data["omitted"]:
        line(f"Outside window / {data['outside_window']}   Omitted by sampling / {data['omitted']}")
    line(_matching(data["within_seconds"]))
    if data.get("domain_restricted") and data["within_seconds"]:
        line("Matching restricted to sources in the same configured domain.")
    groups = data.get("groups", [])
    if groups:
        line("Shared observations across sources (association only)")
        for group in groups[:3]:
            line(
                f"{group['match']} {group['value']} / {len(group['sources'])} sources / {group['span_seconds']:g}s span"
            )
            for source, kind, key, ref in zip(
                group["sources"], group["kinds"], group["events"], group["evidence"], strict=True
            ):
                note = " / partial" if ref in group["partial_evidence"] else ""
                if ref in group["operator_service_evidence"]:
                    note += " / configured service"
                line(f"  [{key}] [{ref}] {source} / {kind.replace('_', ' ')}{note}")
        if len(groups) > 3 or data.get("groups_omitted"):
            line(
                f"Showing {min(3, len(groups))} of {len(groups) + data.get('groups_omitted', 0)} groups. Use --json for up to eight."
            )
    if links:
        line("Check these associations before drawing conclusions.")
        for link in links[:6]:
            refs = " -> ".join(
                f"[{event}] [{ref}]"
                for event, ref in zip(link["events"], link["evidence"], strict=True)
            )
            line(f"{refs} / {link['match']} {link['value']} / {link['gap_seconds']}s apart")
    elif data["within_seconds"]:
        line("No matching pairs.")
    if len(events) > 12 or len(links) > 6:
        line(
            f"Showing {min(12, len(events))}/{len(events)} events and {min(6, len(links))}/{len(links)} links. Use --json for all retained entries."
        )


def render_report(report: dict[str, Any], minutes: int) -> None:
    if report["status"] == "preview":
        click.echo("Permitted diagnostic sources (configuration only)")
        click.echo(f"Limits / {report['max_reads']} reads / {report['max_minutes']} minutes")
        if "max_source_failures" in report:
            run = report["max_run_seconds"]
            read = report["max_read_seconds"]
            click.echo(
                f"Deadlines / run {str(run) + 's' if run else 'unset'} / read {str(read) + 's' if read else 'unset'}"
            )
            click.echo(
                f"Source circuit / {report['max_source_failures']} consecutive unavailable reads"
            )
            click.echo(
                "Metrics reads / "
                + ("eligible pairs may overlap" if report["parallel_metrics"] else "sequential")
            )
        click.echo(_matching(report["correlate_within"]))
        click.echo(
            "Dependency mapping enabled"
            if report["dependency_map"]
            else "Dependency mapping disabled"
        )
        if report["incident_memory"]:
            click.echo(
                "Local incident memory available / model recall "
                + ("opt-in" if report["memory_recall"] else "disabled")
            )
            if report["memory_recall"]:
                if days := report.get("memory_max_age_days"):
                    click.echo(f"Maximum recall age / {days} days")
                if report.get("memory_require_review"):
                    click.echo("Generated reports require an accurate review before recall.")
        else:
            click.echo("Local incident memory disabled")
        if report["history_enabled"]:
            click.echo(
                "History comparisons permitted / "
                + (", ".join(report["history_periods"]) or "current window only")
            )
        else:
            click.echo("Explicit history disabled")
        if report["require_source"]:
            click.echo("Explicit --source required.")
        if report["confirm_reads"]:
            click.echo("Each read requires terminal confirmation.")
        if not report["sources"]:
            click.echo("No permitted sources. Check integrations setup and investigation.toml.")
        for name, tools in sorted(report["sources"].items()):
            click.echo(f"\n{name}")
            if report.get("correlation_domains") is not None and report["correlate_within"]:
                domain = report["correlation_domains"].get(name)
                click.echo(
                    f"  Correlation domain / {domain}"
                    if domain
                    else "  Excluded from automatic links"
                )
            for tool in tools:
                click.echo(f"  {tool}")
        return
    click.echo(f"Investigation / {report['status']} / last {minutes} minutes")
    if scope := report.get("scope"):
        click.echo(f"Permitted sources / {', '.join(scope['sources']) or 'none'}")
        click.echo(f"Reads / {report['reads_used']} of {scope['max_reads']}")
    if metrics := report.get("metrics"):
        click.echo(
            f"Run / {metrics['duration_ms']} ms / {metrics['model_requests']} model requests"
        )
        click.echo(
            f"Reads / {metrics['unavailable_reads']} unavailable / {metrics['partial_reads']} partial"
        )
        if replays := metrics.get("denial_replays_blocked"):
            click.echo(f"Repeated denied reads blocked / {replays}")
        for source in metrics.get("open_circuits", []):
            skipped = metrics["circuit_skips"].get(source, 0)
            click.echo(f"Source paused / {source} / {skipped} reads blocked")
        for source, stats in metrics.get("by_source", {}).items():
            if stats["timed_out"]:
                click.echo(f"Deadline exceeded / {source} / {stats['timed_out']} reads")
        if metrics.get("rca_decision"):
            click.echo(
                f"Cause review / {metrics['rca_decision']} / evidence {metrics['evidence_strength']}"
            )
        if metrics.get("rejected_fields"):
            click.echo("Rejected fields / " + ", ".join(metrics["rejected_fields"]))
    for denial in report.get("denied_reads", []):
        click.echo(f"Denied / {denial['source']} / {denial['tool']}")
    if report.get("message"):
        click.echo(report["message"])
    if memory := report.get("memory"):
        if memory["recalled"]:
            click.echo("Prior context / " + ", ".join(memory["recalled"]))
        if memory["save"] == "saved":
            click.echo(f"Saved locally / {memory['id']} / unconfirmed")
        elif memory["save"] == "failed":
            click.echo("Could not save incident / " + memory["message"])
        elif memory["save"] == "skipped":
            click.echo("Incident not saved. A cited report is required.")
    if report.get("history"):
        render_history(report["history"])
    for section, body in report["assessment"].items():
        heading = (
            "Timeline assessment" if section == "timeline" else section.replace("_", " ").title()
        )
        click.echo(f"\n{heading}\n{body}")
    if report.get("timeline") and report["evidence"] and not report.get("history_only"):
        _timeline(report["timeline"])
    if (
        not report.get("history_only")
        and report.get("dependency_map")
        and (report["evidence"] or report["dependency_map"].get("focus"))
    ):
        render_dependencies(report["dependency_map"])
        for group in report["dependency_map"].get("readiness", []):
            click.echo(
                f"Readiness sample [{group['snapshot']}] / {group['service']} / {len(group['ready'])} ready / {len(group['not_ready'])} not ready / {len(group['unknown'])} unknown"
            )
            for route in group["possible_ingresses"]:
                click.echo(f"  Verify route impact / {route['ingress']} / {route['edge']}")
            for path in group["possible_callers"]:
                click.echo(f"  Check caller impact / {path['caller']} / {', '.join(path['edges'])}")
    if report.get("hypotheses"):
        click.echo("\nHypothesis checks")
    for row in report.get("hypotheses", []):
        click.echo(f"[{row['id']}] {row['status']} / {row['claim']}")
        if row.get("gap"):
            click.echo("  Evidence gap / " + row["gap"].replace("_", " "))
        click.echo(f"  Prediction / {row['prediction']}")
        click.echo(f"  Test / {row['test_tool']}")
        for key in ("basis", "support", "against"):
            if row[key]:
                click.echo(f"  {key.title()} / " + ", ".join(row[key]))
    if report["evidence"]:
        click.echo("\nEvidence collected (UTC)")
    for row in report["evidence"]:
        timing = row.get("timing", "").replace("_", " ")
        counts = ", ".join(f"{k} {v}" for k, v in row["counts"].items())
        click.echo(
            f"[{row['id']}] {row['collected_utc']}  {row['source']}  {row['tool']}  {row['status']}  {counts}  {timing}".rstrip()
        )
