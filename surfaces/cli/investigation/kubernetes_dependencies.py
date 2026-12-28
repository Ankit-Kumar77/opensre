"""Kubernetes relationships from structured, namespace-scoped metadata only."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from core.domain.correlation.dependency_graph import DependencyGraph, identifier, resource

Match = tuple[str, dict[str, Any], str]


def project_ingresses(rows: list[Any]) -> tuple[list[dict[str, Any]], bool]:
    """Retain bounded Service references only, without host, path or TLS data."""
    projected = []
    # The connector requests a single page of at most 50 resources.
    partial = len(rows) >= 50
    for row in rows:
        if not isinstance(row, dict):
            continue
        ns, name = identifier(row.get("namespace")), identifier(row.get("name"))
        rules = row.get("rules")
        if not ns or not name or not isinstance(rules, list):
            continue
        targets: set[str] = set()
        partial = partial or len(rules) > 32
        for rule in rules[:32]:
            paths = rule.get("paths") if isinstance(rule, dict) else None
            if not isinstance(paths, list):
                continue
            partial = partial or len(paths) > 32
            for path in paths[:32]:
                if isinstance(path, dict) and (target := identifier(path.get("service_name"))):
                    targets.add(target)
        if targets:
            partial = partial or len(targets) > 32
            projected.append({"namespace": ns, "name": name, "backends": sorted(targets)[:32]})
    return projected, partial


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
        self._service_refs: dict[str, list[str]] = defaultdict(list)
        self._routes: dict[str, list[tuple[str, str]]] = defaultdict(list)
        self.pods: dict[tuple[str, str], list[Match]] = defaultdict(list)
        self.services: dict[tuple[str, str], list[Match]] = defaultdict(list)

    def observe(self, source: str, evidence: str, data: dict[str, Any]) -> None:
        for row in data.get("ingresses", []):
            if not isinstance(row, dict) or not isinstance(row.get("backends"), list):
                continue
            ns = identifier(row.get("namespace"))
            ingress = resource(source, ns, "ingress", row.get("name"))
            for backend in row["backends"]:
                service = resource(source, ns, "service", backend)
                if not service or not ingress:
                    continue
                self._routes[service].append((ingress, evidence))
                for ref in self._service_refs[service]:
                    self.graph.connect(ingress, "routes_to", service, evidence, ref)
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
                    self._service_refs[node].append(evidence)
                    for ingress, ingress_ref in self._routes[node]:
                        self.graph.connect(ingress, "routes_to", node, ingress_ref, evidence)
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
