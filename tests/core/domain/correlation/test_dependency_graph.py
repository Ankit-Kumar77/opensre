"""Verify that dependency exploration preserves source boundaries and edge direction."""

from core.domain.correlation.dependency_graph import DependencyGraph, resource


def test_bounded_reachability_and_provenance_in_cycles() -> None:
    graph = DependencyGraph()
    a, b, c, d, e, f = [resource("tempo:prod", "-", "service", name) for name in "abcdef"]
    graph.connect(a, "calls", b, "E1")
    graph.connect(a, "calls", b, "E1", "E2")
    graph.connect(b, "calls", c, "E2")
    graph.connect(c, "calls", a, "E3")
    graph.connect(c, "calls", d, "E4")
    graph.connect(d, "calls", e, "E5")
    graph.connect(e, "calls", f, "E6")
    report = graph.report(a)
    assert report["edges"][0]["evidence"] == ["E1", "E2"]
    assert report["focus"]["dependencies"] == [
        {"node": b, "edges": ["D1"]},
        {"node": c, "edges": ["D1", "D2"]},
        {"node": d, "edges": ["D1", "D2", "D4"]},
    ]
    assert report["focus"]["dependents"] == [
        {"node": c, "edges": ["D3"]},
        {"node": b, "edges": ["D3", "D2"]},
    ]
    other = graph.report(resource("tempo:test", "-", "service", "a"))["focus"]
    assert not other["found"] and not other["dependencies"] and not other["dependents"]


def test_dense_graph_bounds_and_invalid_targets() -> None:
    graph = DependencyGraph()
    for name in ("", "[redacted]", "pod/other", None, "unknown"):
        graph.connect("origin", "selects", resource("kubernetes", "default", "pod", name), "E1")
    assert not graph.report()["nodes"]
    for i in range(180):
        graph.connect("origin", "selects", str(i), "E1")
    result = graph.report()
    assert result["truncated"] and len(result["nodes"]) == 128
    assert len(graph.related("E1")) == 5
    graph.connect("origin", "selects", "1", "E2")
    assert graph.related("E2")[0]["evidence"] == ["E1", "E2"]
