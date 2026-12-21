"""Kubernetes relationships from structured, namespace-scoped metadata only."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from core.domain.correlation.dependency_graph import DependencyGraph, identifier, resource

Match = tuple[str, dict[str, Any], str]


def _matches(selector: dict[str, Any], labels: dict[str, Any]) -> bool:
    # Dropping an invalid selector term would widen the match.
    return bool(selector) and all(
        re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?", key)
        and identifier(value)
        and labels.get(key) == value
        for key, value in selector.items()
    )


class KubernetesDependencies:
    """Join selectors in either read order, without exporting labels."""

    def __init__(self, graph: DependencyGraph) -> None:
        self.graph = graph
        self.pods: dict[tuple[str, str], list[Match]] = defaultdict(list)
        self.services: dict[tuple[str, str], list[Match]] = defaultdict(list)

    def observe(self, source: str, evidence: str, data: dict[str, Any]) -> None:
        for field, kind in (("pods", "pod"), ("services", "service"), ("hpa", "hpa")):
            rows = data.get(field)
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                ns = identifier(row.get("namespace"))
                node = resource(source, ns, kind, row.get("name"))
                if not node:
                    continue
                scope = (source, ns)
                if kind == "pod":
                    self.graph.connect(
                        node,
                        "runs_on",
                        resource(source, "-", "node", row.get("node_name")),
                        evidence,
                    )
                    labels = row.get("labels")
                    if isinstance(labels, dict) and labels:
                        self.pods[scope].append((node, labels, evidence))
                        for service, terms, ref in self.services[scope]:
                            if _matches(terms, labels):
                                self.graph.connect(service, "selects", node, ref, evidence)
                elif kind == "service":
                    selector = row.get("selector")
                    if (
                        isinstance(selector, dict)
                        and selector
                        and row.get("type") != "ExternalName"
                    ):
                        self.services[scope].append((node, selector, evidence))
                        for pod, labels, ref in self.pods[scope]:
                            if _matches(selector, labels):
                                self.graph.connect(node, "selects", pod, evidence, ref)
                else:
                    workload = resource(
                        source, ns, identifier(row.get("kind")).lower(), row.get("target")
                    )
                    self.graph.connect(workload, "scaled_by", node, evidence)
        owners = data.get("owner_references")
        if isinstance(owners, list):
            ns = identifier(data.get("namespace"))
            pod = resource(source, ns, "pod", data.get("name"))
            for owner in owners:
                if isinstance(owner, dict):
                    parent = resource(
                        source, ns, identifier(owner.get("kind")).lower(), owner.get("name")
                    )
                    self.graph.connect(pod, "owned_by", parent, evidence)
