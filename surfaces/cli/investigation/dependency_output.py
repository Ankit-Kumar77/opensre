"""Compact terminal view of observed relationships and selected paths."""

from __future__ import annotations

import shutil
import textwrap
from typing import Any

import click


def render_dependencies(data: dict[str, Any]) -> None:
    width = max(32, shutil.get_terminal_size().columns)

    def line(text: str) -> None:
        indent = "  " if all(len(word) <= width - 2 for word in text.split()) else ""
        click.echo(
            textwrap.fill(
                text.strip(), width=width, subsequent_indent=indent, break_on_hyphens=False
            )
        )

    edges = data["edges"]
    click.echo()
    line(f"Infrastructure dependencies / {len(data['nodes'])} nodes / {len(edges)} edges")
    if not edges:
        line("No relationships established from the selected evidence.")
    if data["truncated"]:
        line("Graph limit reached. Some relationships were omitted.")
    if data["partial_evidence"]:
        line("Partial evidence / " + ", ".join(data["partial_evidence"]))
    focus = data.get("focus")
    if focus:
        line(f"Focus / {focus['node']}")
        if not focus["found"]:
            line("Node absent from this run. Check the ID and evidence coverage.")
        else:
            line("Paths show possible exposure. Verify impact separately.")
            for field, title in (
                ("dependencies", "Depends on"),
                ("dependents", "Possible dependents"),
            ):
                paths = focus[field]
                line(f"{title} / {len(paths)} within three hops")
                for path in paths[:6]:
                    line(f"  {path['node']} via " + ", ".join(path["edges"]))
                if len(paths) > 6:
                    line("Use --json for all paths.")
            priority = {
                key
                for field in ("dependencies", "dependents")
                for path in focus[field][:6]
                for key in path["edges"]
            }
            edges = sorted(edges, key=lambda edge: edge["id"] not in priority)
    for edge in edges[:12]:
        refs = " ".join(f"[{ref}]" for ref in edge["evidence"])
        line(
            f"[{edge['id']}] {edge['from']} {edge['relation'].replace('_', ' ')} {edge['to']} {refs}"
        )
    if len(edges) > 12:
        line(f"Showing 12 of {len(edges)} edges. Use --json for all retained edges.")
