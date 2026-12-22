"""Operator-requested Markdown handoff from a validated investigation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import click

from surfaces.cli.investigation.evidence import clean


def markdown(report: dict[str, Any]) -> str:
    """Only project report fields. Render external text as inert indented code."""
    lines = [
        "# Incident investigation",
        "",
        "Draft for operator review. All times are UTC. Causes are provisional.",
        "",
    ]

    def section(title: str) -> None:
        lines.extend([f"## {title}", ""])

    def note(text: str) -> None:
        lines.extend("    " + line for line in clean(text).splitlines())
        lines.append("")

    metrics = report["metrics"]
    assessment = report["assessment"]
    note(
        f"Window  {report['start_utc']} to {report['end_utc']}\nStatus  {report['status']}\nReads   {report['reads_used']} of {report['scope']['max_reads']}\nSources used  {', '.join(report['sources_used']) or 'none'}"
    )
    section("Incident summary")
    note(assessment.get("summary") or report.get("message") or "No cited summary available.")
    if "impact" in assessment:
        section("Impact")
        note(assessment["impact"])
    section("Root cause assessment")
    note(
        f"Decision  {metrics.get('rca_decision', 'not assessed')}\nEvidence coverage  {metrics.get('evidence_strength', 'not assessed')}"
    )
    note(assessment.get("probable_cause", "Cause withheld."))
    if report.get("message") and assessment:
        note(report["message"])
    for row in report["hypotheses"]:
        note(
            f"{row['id']}  {row['status']}  {row['claim']}\nPrediction  {row['prediction']}\nTest  {row['test_tool']}\nBasis  {', '.join(row['basis'])}\nSupport  {', '.join(row['support']) or 'none'}\nAgainst  {', '.join(row['against']) or 'none'}\nGap  {row.get('gap') or 'none'}"
        )
    for key, title in (
        ("alternatives", "Alternative explanations"),
        ("uncertainty", "Uncertainty"),
        ("timeline", "Timeline assessment"),
    ):
        if key in assessment:
            section(title)
            note(assessment[key])
    timeline = report["timeline"]
    section("Observed events")
    if not timeline["events"]:
        note("No timestamped observations in the window.")
    for event in timeline["events"]:
        note(
            f"{event['at_utc']}  [{event['evidence']}]  {event['source']}  {event['kind']}  "
            + " / ".join(
                str(event[k]) for k in ("service", "namespace", "pod", "detail") if event.get(k)
            )
        )
    note(f"Outside window  {timeline['outside_window']}    Omitted  {timeline['omitted']}")
    if metrics.get("rca_decision") == "probable" and assessment.get("remediation"):
        section("Advisory remediation")
        note(assessment["remediation"])
    section("Verification")
    note(assessment.get("verification", "No cited verification available."))
    if report.get("history"):
        current = report["history"]["current"]
        check = current.get("change", {}).get("verification")
        if check:
            note(
                f"[{current['evidence']}]  Post-change SLI  {check['status']}  Target {check['target_percent']}%  Complete intervals before/after {check['before_slices']}/{check['after_slices']}"
            )
    section("Evidence and limitations")
    for row in report["evidence"]:
        note(
            f"[{row['id']}]  {row['collected_utc']}  {row['source']} / {row['tool']}  {row['status']}  {row.get('timing', '')}  {row['duration_ms']} ms"
        )
    note(
        f"Denied reads  {len(report['denied_reads'])}    Unavailable  {metrics['unavailable_reads']}    Partial  {metrics['partial_reads']}\nPaused sources  {', '.join(metrics.get('open_circuits', [])) or 'none'}\nDeadline exceeded  {metrics.get('deadline_exceeded', False)}"
    )
    section("Operator follow-up")
    lines.extend(
        [
            "- [ ] Confirm or correct the proposed cause against the cited evidence.",
            "- [ ] Record the action, owner and timestamp.",
            "- [ ] Verify recovery and document remaining risk.",
            "",
        ]
    )
    return "\n".join(lines)


def save_report(path: Path, text: str) -> None:
    """Create a new file without following or overwriting a pre-existing destination."""
    if path.suffix.lower() != ".md":
        raise click.ClickException("Choose a new Markdown file ending in .md.")
    try:
        with open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
            stream.write(text.encode("utf-8"))
    except FileExistsError as exc:
        raise click.ClickException("Report already exists. Choose a new file.") from exc
    except OSError as exc:
        raise click.ClickException(
            "Could not write report. Check the folder and permissions."
        ) from exc
