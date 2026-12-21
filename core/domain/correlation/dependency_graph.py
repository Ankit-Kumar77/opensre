"""Bounded, directed relationships with evidence provenance for a single investigation."""

from __future__ import annotations

import re
from collections import defaultdict, deque
from typing import Any

_COMPONENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,127}")


def identifier(value: object) -> str:
    """Keep only concrete, path-safe infrastructure names."""
    if (
        isinstance(value, str)
        and _COMPONENT.fullmatch(value)
        and value.lower() not in {"unknown", "redacted", "none", "null", "undefined"}
    ):
        return value
    return ""


def resource(source: str, namespace: object, kind: str, name: object) -> str:
    """Use '-' for explicitly unnamespaced resources. Never infer missing scope."""
    if namespace != "-" and not identifier(namespace):
        return ""
    if not identifier(name) or not identifier(kind):
        return ""
    return f"{source}/{namespace}/{kind}/{name}"


class DependencyGraph:
    """Store only observed edges. Paths describe possible propagation, never health."""

    def __init__(self) -> None:
        self._nodes: set[str] = set()
        self._edges: dict[tuple[str, str, str], dict[str, Any]] = {}
        self.truncated = False

    def connect(self, origin: str, relation: str, target: str, *evidence: str) -> None:
        if not origin or not target or origin == target or not evidence:
            return
        key = (origin, relation, target)
        edge = self._edges.get(key)
        if edge is None:
            if (
                len(self._edges) >= 256
                or len(self._nodes) + len({origin, target} - self._nodes) > 128
            ):
                self.truncated = True
                return
            self._nodes.update((origin, target))
            edge = {
                "id": f"D{len(self._edges) + 1}",
                "from": origin,
                "relation": relation,
                "to": target,
                "evidence": [],
            }
            self._edges[key] = edge
        refs = edge["evidence"]
        for ref in evidence:
            if ref not in refs:
                refs.append(ref)

    def related(self, evidence: str) -> list[dict[str, Any]]:
        """Give the model a compact view of this read's direct relationships."""
        return [edge for edge in self._edges.values() if evidence in edge["evidence"]][:5]

    def _walk(self, root: str, reverse: bool) -> list[dict[str, Any]]:
        adjacency: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for edge in self._edges.values():
            a, b = edge["from"], edge["to"]
            if reverse:
                a, b = b, a
            adjacency[a].append((b, edge["id"]))
        visited = {root}
        queue: deque[tuple[str, list[str]]] = deque([(root, [])])
        paths = []
        while queue:
            node, path = queue.popleft()
            if len(path) >= 3:
                continue
            for neighbor, key in adjacency[node]:
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                steps = [*path, key]
                paths.append({"node": neighbor, "edges": steps})
                queue.append((neighbor, steps))
        return paths

    def report(self, focus: str | None = None) -> dict[str, Any]:
        result: dict[str, Any] = {
            "nodes": sorted(self._nodes),
            "edges": list(self._edges.values()),
            "truncated": self.truncated,
        }
        if focus is not None:
            result["focus"] = {
                "node": focus,
                "found": focus in self._nodes,
                "dependencies": self._walk(focus, False),
                "dependents": self._walk(focus, True),
            }
        return result
