"""Explicit operator assertions between observed trace and Kubernetes services."""

from collections.abc import Callable

from core.domain.correlation.dependency_graph import DependencyGraph, resource


def valid_binding(trace: str, target: str, selector: Callable[[str], str]) -> bool:
    return _service_id(trace, selector, trace_service=True) and _service_id(
        target, selector, trace_service=False
    )


def _service_id(value: str, selector: Callable[[str], str], *, trace_service: bool) -> bool:
    parts = value.split("/")
    if len(parts) != 4:
        return False
    source, namespace, kind, name = parts
    if (
        kind != "service"
        or resource(source, namespace, kind, name) != value
        or selector(source) != source
    ):
        return False
    vendor = source.partition(":")[0]
    if trace_service:
        return namespace == "-" and vendor in {"tempo", "grafana"}
    return namespace != "-" and vendor == "kubernetes"


def bind_observed_services(graph: DependencyGraph, bindings: dict[str, str]) -> None:
    """Record operator assertions separately. Never expose a configured-only endpoint."""
    references: dict[str, list[str]] = {}
    for edge in graph.report()["edges"]:
        if edge["relation"] == "operator_binding":
            continue
        for node in (edge["from"], edge["to"]):
            references.setdefault(node, edge["evidence"])
    for trace, service in bindings.items():
        if trace in references and service in references:
            graph.connect(
                trace, "operator_binding", service, *references[trace], *references[service]
            )
