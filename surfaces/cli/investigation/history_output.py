"""Terminal summary of cited metric statistics and missing comparisons."""

from __future__ import annotations

import shutil
import textwrap
from typing import Any

import click


def agreement_note(history: dict[str, Any]) -> str:
    """Summarize both baseline comparisons with their run-local evidence IDs."""
    agreement = history["baseline_agreement"]
    ids = [
        history["current"]["evidence"],
        *[row["evidence"] for row in history["comparisons"] if "level" in row],
    ]
    refs = " ".join(f"[{key}]" for key in ids)
    label = agreement["status"].replace("_", " ")
    if "direction" in agreement:
        label += f" {agreement['direction']} / {agreement['samples']} samples spanning {agreement['span_seconds']}s"
    return f"Day and week at window end / {label} / {refs}"


def render_history(history: dict[str, Any]) -> None:
    width = max(32, shutil.get_terminal_size().columns)

    def line(text: str) -> None:
        click.echo(textwrap.fill(text, width=width, subsequent_indent="  ", break_on_hyphens=False))

    click.echo()
    line(f"Metric history / {history['source']} / {history['status']}")
    current = history["current"]
    if "trend" not in current:
        line(f"Current window / {current['status'].replace('_', ' ')}")
        line("Use one complete series on the expected grid. Check read approvals and access.")
        return
    line(f"[{current['evidence']}] {current['samples']} samples every {current['step_seconds']}s")
    line(
        f"Median {current['median']:.6g} / latest {current['last']:.6g} / range {current['min']:.6g} to {current['max']:.6g}"
    )
    trend = current["trend"]
    line(
        f"Trend / {trend['direction']} / {trend['per_hour']:+.6g} per hour / R^2 {trend['r_squared']:.3f}"
    )
    for other in history["comparisons"]:
        ref = f" [{other['evidence']}]" if "evidence" in other else ""
        title = f"Previous {other['period']}{ref}"
        if "level" not in other:
            line(f"{title} / {other['status'].replace('_', ' ')}")
            continue
        percent = other["delta_percent"]
        suffix = f" ({percent:+.2f}%)" if percent is not None else ""
        line(
            f"{title} / median {other['baseline_median']:.6g} / change {other['delta']:+.6g}{suffix}"
        )
        line(
            f"Current median / {other['level'].replace('_', ' ')} / {other['outside_band']} samples outside baseline band"
        )
        runs = other["excursions"]
        if longest := runs["longest"]:
            line(
                f"Longest deviation / {longest['direction']} / {longest['samples']} samples spanning {longest['span_seconds']}s"
            )
            if latest := runs["at_end"]:
                label = "sustained" if latest["sustained"] else "short"
                line(
                    f"At window end / {label} {latest['direction']} / {latest['samples']} consecutive samples"
                )
            else:
                line("Latest sample is inside the baseline band.")
    if "baseline_agreement" in history:
        line(agreement_note(history))
    if change := current.get("change"):
        line(f"Change time / {change['at_utc']}")
        if "delta" in change:
            line(
                f"Before {change['baseline_median']:.6g} / after {change['current_median']:.6g} / median change {change['delta']:+.6g}"
            )
        else:
            line("Need three samples on each side.")
        if verification := change.get("verification"):
            line(
                f"Post-change SLI / {verification['status'].replace('_', ' ')} / {verification['before_slices']} complete intervals before and {verification['after_slices']} after"
            )
            if "below_target_slices" in verification:
                line(
                    f"Mean success {verification['before_percent']:.6g}% to {verification['after_percent']:.6g}% / {verification['below_target_slices']} intervals below target after change"
                )
            else:
                line("Need three complete intervals on each side to assess recovery.")
    if memory := current.get("memory"):
        line(
            "Memory low-water marks / "
            + ", ".join(f"{value:.6g}" for value in memory["low_water_marks"])
        )
        line(
            "Possible leak. Check demand, garbage collection and restarts."
            if memory["possible_leak"]
            else "No sustained leak pattern established."
        )
    if capacity := current.get("capacity"):
        line(f"Capacity limit / {capacity['limit']:.6g} / {capacity['status'].replace('_', ' ')}")
        if capacity["status"] == "linear_estimate":
            line(
                f"Estimated {capacity['hours_remaining']:.3g} hours remaining if growth continues."
            )
    if slo := current.get("slo"):
        line(f"Time-based SLO / {slo['target_percent']:g}%")
        for key in ("window", "recent"):
            row = slo[key]
            line(
                f"{key.title()} / {row['seconds']}s / SLI {row['sli_percent']:.6g}% / budget burn {row['burn_rate']:.4g}x"
            )
