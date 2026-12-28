"""Build a run-local dependency map exclusively from reviewed diagnostic observations."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from core.domain.correlation.dependency_graph import DependencyGraph
from surfaces.cli.investigation.kubernetes_dependencies import KubernetesDependencies
from surfaces.cli.investigation.readiness import comparisons, snapshot
from surfaces.cli.investigation.service_bindings import bind_observed_services
from surfaces.cli.investigation.trace_dependencies import trace_edges


class DependencyMap:
    def __init__(
        self,
        start: datetime,
        end: datetime,
        bindings: dict[str, str] | None = None,
        domains: dict[str, str] | None = None,
    ) -> None:
        self.graph = DependencyGraph()
        self.bindings = bindings or {}
        self.domains = domains
        self.snapshots: dict[str, dict[str, str]] = {}
        self.kubernetes = KubernetesDependencies(self.graph)
        self.start = start
        self.end = end
        self.partial: list[str] = []

    def observe(self, record: dict[str, Any], payload: str) -> list[dict[str, Any]]:
        tool = record["tool"]
        if tool not in {
            "kubernetes_list_ingresses",
            "kubernetes_list_services",
            "kubernetes_list_pods",
            "kubernetes_describe_pod",
            "kubernetes_capacity",
            "query_tempo",
            "query_grafana_traces",
        }:
            return []
        ref, source = record["id"], record["source"]
        if record["status"] == "partial":
            self.partial.append(ref)
        try:
            data = json.loads(payload)
        except (ValueError, RecursionError):
            return []
        if not isinstance(data, dict):
            return []
        if tool in {"query_tempo", "query_grafana_traces"}:
            trace_edges(self.graph, source, ref, data.get("spans"), self.start, self.end)
            traces = data.get("traces")
            if isinstance(traces, list):
                for trace in traces:
                    if isinstance(trace, dict):
                        trace_edges(
                            self.graph, source, ref, trace.get("spans"), self.start, self.end
                        )
        else:
            self.kubernetes.observe(source, ref, data)
            if tool == "kubernetes_list_pods" and record["status"] == "observed":
                self.snapshots[ref] = snapshot(source, data)
        if self.bindings:
            bind_observed_services(self.graph, self.bindings)
        return self.graph.related(ref)

    def report(self, focus: str | None = None) -> dict[str, Any]:
        result = self.graph.report(focus)
        result["partial_evidence"] = self.partial.copy()
        result["readiness"] = self.readiness(result["edges"])
        return result

    def readiness(self, edges: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        if not self.snapshots or self.graph.truncated:
            return []
        if edges is None:
            edges = self.graph.report()["edges"]
        return comparisons(edges, self.snapshots, self.partial, self.domains)
