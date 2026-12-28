"""Operator-requested Markdown handoff from a validated investigation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import click

from surfaces.cli.investigation.evidence import clean
from surfaces.cli.investigation.history_output import agreement_note


def _dependency_notes(graph: dict[str, Any]) -> list[str]:
    """Keep the handoff bounded and put the selected paths before other edges."""
    notes = [
        "Configured or observed relationships indicate possible exposure. Verify live impact separately."
    ]
    priority: set[str] = set()
    focus = graph.get("focus")
    if focus:
        notes.append(
            f"Focus  {focus['node']}"
            if focus["found"]
            else f"Focus absent from evidence  {focus['node']}"
        )
        for field, title in (("dependencies", "Depends on"), ("dependents", "Possible dependent")):
            for path in focus[field][:6]:
                priority.update(path["edges"])
                notes.append(f"{title}  {path['node']} via {', '.join(path['edges'])}")
    for sample in graph["readiness"][:5]:
        notes.append(
            f"[{sample['snapshot']}]  {sample['service']}  {len(sample['ready'])} ready, {len(sample['not_ready'])} not ready, {len(sample['unknown'])} unknown"
        )
        for route in sample["possible_ingresses"]:
            priority.add(route["edge"])
            notes.append(f"Check route  {route['ingress']} via {route['edge']}")
    edges = graph["edges"]
    shown = [edge for edge in edges if edge["id"] in priority]
    shown.extend([edge for edge in edges if edge["id"] not in priority][: max(0, 12 - len(shown))])
    for edge in shown:
        refs = " ".join(f"[{ref}]" for ref in edge["evidence"])
        notes.append(f"[{edge['id']}]  {edge['from']} {edge['relation']} {edge['to']}  {refs}")
    if graph["partial_evidence"]:
        notes.append("Partial evidence  " + ", ".join(graph["partial_evidence"]))
    if graph["truncated"]:
        notes.append("Graph limit reached. Relationships may be missing.")
    if (
        len(shown) < len(edges)
        or len(graph["readiness"]) > 5
        or (focus and any(len(focus[k]) > 6 for k in ("dependencies", "dependents")))
    ):
        notes.append("Summary shortened. See JSON for all retained relationships.")
    return notes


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
    graph = report.get("dependency_map")
    if graph and (graph["edges"] or graph.get("focus") or graph["partial_evidence"]):
        section("Infrastructure dependencies")
        note("\n".join(_dependency_notes(graph)))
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
        history = report["history"]
        current = history["current"]
        section("Historical metric context")
        if "trend" in current:
            note(
                f"[{current['evidence']}]  Current median {current['median']:.6g}  Latest {current['last']:.6g}  Sample interval {current['step_seconds']}s"
            )
        else:
            note(f"Current window  {current['status']}")
        for row in history["comparisons"]:
            ref = f"[{row['evidence']}] " if "evidence" in row else ""
            title = f"{ref}Previous {row['period']}"
            if "level" not in row:
                note(f"{title}  {row['status']}")
                continue
            tail = row["excursions"]["at_end"]
            latest = (
                "inside band"
                if not tail
                else f"{tail['direction']} for {tail['samples']} samples spanning {tail['span_seconds']}s"
            )
            note(
                f"{title}  Baseline median {row['baseline_median']:.6g}  Current median {row['level']}  Latest {latest}"
            )
        if "baseline_agreement" in history:
            note(agreement_note(history))
        if history["comparisons"]:
            note(
                "Historical differences provide context only. Verify incident impact independently."
            )
        check = current.get("change", {}).get("verification")
        if check:
            note(
                f"[{current['evidence']}]  Post-change SLI  {check['status']}  Target {check['target_percent']}%  Complete intervals before/after {check['before_slices']}/{check['after_slices']}"
            )
    if context := report.get("memory", {}).get("context"):
        section("Prior context")
        note("Historical leads only. Verify each against current evidence.")
        for entry in context:
            review = entry["verdict"] or (
                "operator note" if entry["origin"] == "operator" else "unreviewed"
            )
            note(
                f"{entry['id']}  {entry['kind']}  {entry['created_utc']}  {review}  Cause confirmed: {entry['confirmed']}  Notes shortened: {entry['truncated']}"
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
