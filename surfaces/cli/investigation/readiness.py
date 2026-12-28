"""Compare explicitly selected peers within one Kubernetes snapshot."""

from typing import Any

from core.domain.correlation.dependency_graph import resource


def _ready(row: dict[str, Any]) -> str:
    conditions = row.get("conditions")
    if not isinstance(conditions, list):
        return "unknown"
    values = [
        item.get("status")
        for item in conditions
        if isinstance(item, dict) and item.get("type") == "Ready"
    ]
    if values == ["True"]:
        return "ready"
    return "not_ready" if values == ["False"] else "unknown"


def snapshot(source: str, data: dict[str, Any]) -> dict[str, str]:
    pods = data.get("pods")
    result: dict[str, str] = {}
    if isinstance(pods, list):
        for pod in pods:
            if not isinstance(pod, dict):
                continue
            key = resource(source, pod.get("namespace"), "pod", pod.get("name"))
            if key:
                result[key] = _ready(pod) if key not in result else "unknown"
    return result


def comparisons(
    edges: list[dict[str, Any]],
    snapshots: dict[str, dict[str, str]],
    partial: list[str],
    domains: dict[str, str] | None,
) -> list[dict[str, Any]]:
    """Only report observed non-ready peers. Callers are potential impact paths."""
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    routes: dict[str, list[dict[str, str]]] = {}
    calls: dict[str, list[dict[str, Any]]] = {}
    bindings: dict[str, list[dict[str, Any]]] = {}
    for edge in edges:
        if any(ref in partial for ref in edge["evidence"]):
            continue
        if edge["relation"] == "routes_to":
            routes.setdefault(edge["to"], []).append({"ingress": edge["from"], "edge": edge["id"]})
        if edge["relation"] == "calls":
            calls.setdefault(edge["to"], []).append(edge)
        if edge["relation"] == "operator_binding":
            bindings.setdefault(edge["to"], []).append(edge)
        if edge["relation"] != "selects":
            continue
        service, pod = edge["from"], edge["to"]
        for ref in edge["evidence"]:
            if ref not in snapshots or pod not in snapshots[ref]:
                continue
            group = groups.setdefault(
                (service, ref),
                {
                    "service": service,
                    "snapshot": ref,
                    "ready": [],
                    "not_ready": [],
                    "unknown": [],
                    "selectors": [],
                },
            )
            group[snapshots[ref][pod]].append(pod)
            group["selectors"].append(edge["id"])
    output = []
    for group in groups.values():
        if not group["not_ready"]:
            continue
        paths = []
        service = group["service"]
        for binding in bindings.get(service, []):
            trace = binding["from"]
            if domains is not None:
                domain = domains.get(service.split("/")[0])
                if domain is None or domains.get(trace.split("/")[0]) != domain:
                    continue
            for call in calls.get(trace, []):
                paths.append({"caller": call["from"], "edges": [call["id"], binding["id"]]})
        group["possible_callers"] = paths[:5]
        group["possible_ingresses"] = routes.get(service, [])[:5]
        output.append(group)
    return output[:12]
