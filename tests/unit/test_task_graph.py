"""TaskGraph validation tests: limits, duplicate ids, unknown deps, cycles, parallel."""
from __future__ import annotations

import pytest

from kai_agents import (
    DEFAULT_MAX_PARALLEL,
    GraphNode,
    GraphValidationError,
    TaskGraph,
    validate_graph,
)


def graph(nodes=None, **kw):
    data = {
        "goal": "Achieve the plan goal",
        "nodes": [{"id": "a", "title": "Node A", "prompt": "Do A"}] if nodes is None else nodes,
        "max_parallel": 2,
    }
    data.update(kw)
    return TaskGraph.from_dict(data)


def test_valid_graph_defaults_roundtrip_and_topological_order():
    g = TaskGraph(
        goal="  Goal text  ",
        nodes=[
            GraphNode(id="fetch", title="Fetch", prompt="Fetch data"),
            GraphNode(id="parse", title="Parse", prompt="Parse data", depends_on=["fetch"]),
            GraphNode(id="report", title="Report", prompt="Write report", depends_on=["parse", "fetch"], verify=True),
        ],
    )
    assert g.goal == "Goal text" and g.max_parallel == DEFAULT_MAX_PARALLEL == 2
    assert g.topological_order() == ["fetch", "parse", "report"]
    data = g.to_dict()
    assert set(data) == {"goal", "nodes", "max_parallel"}
    assert data["nodes"][2]["depends_on"] == ["parse", "fetch"] and data["nodes"][2]["verify"] is True
    again = TaskGraph.from_dict(data)
    assert again.to_dict() == data
    assert validate_graph(g) is g
    assert validate_graph(data).to_dict() == data
    # duplicate dependency entries are deduplicated deterministically
    dedup = graph([{"id": "a", "title": "A", "prompt": "A"},
                   {"id": "b", "title": "B", "prompt": "B", "depends_on": ["a", "a"]}])
    assert dedup.nodes[1].depends_on == ["a"]


@pytest.mark.parametrize("goal", ["", "   ", "x" * 2001, None, 123])
def test_goal_validation(goal):
    with pytest.raises(GraphValidationError, match="goal"):
        graph(goal=goal)


def test_nodes_count_and_shape_validation():
    for bad in ([], [{"id": f"n{i}", "title": "t", "prompt": "p"} for i in range(21)], "not-a-list"):
        with pytest.raises(GraphValidationError):
            graph(nodes=bad)
    with pytest.raises(GraphValidationError):
        TaskGraph.from_dict({"goal": "g", "nodes": None})
    with pytest.raises(GraphValidationError, match="object"):
        graph(nodes=["not a node"])


@pytest.mark.parametrize("bad_id", ["", "bad id", "a/b", "x" * 65, "a:b", 123, None])
def test_node_id_validation(bad_id):
    with pytest.raises(GraphValidationError, match="id"):
        graph(nodes=[{"id": bad_id, "title": "T", "prompt": "P"}])


def test_duplicate_node_id_rejected():
    with pytest.raises(GraphValidationError, match="duplicate"):
        graph(nodes=[
            {"id": "a", "title": "One", "prompt": "p1"},
            {"id": "a", "title": "Two", "prompt": "p2"},
        ])


def test_title_prompt_and_verify_validation():
    with pytest.raises(GraphValidationError, match="title"):
        graph(nodes=[{"id": "a", "title": "", "prompt": "p"}])
    with pytest.raises(GraphValidationError, match="title"):
        graph(nodes=[{"id": "a", "title": "t" * 201, "prompt": "p"}])
    with pytest.raises(GraphValidationError, match="prompt"):
        graph(nodes=[{"id": "a", "title": "t", "prompt": "   "}])
    with pytest.raises(GraphValidationError, match="prompt"):
        graph(nodes=[{"id": "a", "title": "t", "prompt": "p" * 8001}])
    with pytest.raises(GraphValidationError, match="verify"):
        graph(nodes=[{"id": "a", "title": "t", "prompt": "p", "verify": "yes"}])


def test_depends_on_unknown_self_and_cycles_rejected():
    with pytest.raises(GraphValidationError, match="depends_on"):
        graph(nodes=[{"id": "a", "title": "t", "prompt": "p", "depends_on": "b"}])
    with pytest.raises(GraphValidationError, match="unknown"):
        graph(nodes=[{"id": "a", "title": "t", "prompt": "p", "depends_on": ["missing"]}])
    with pytest.raises(GraphValidationError, match="itself"):
        graph(nodes=[{"id": "a", "title": "t", "prompt": "p", "depends_on": ["a"]}])
    with pytest.raises(GraphValidationError, match="cycle") as exc:
        graph(nodes=[
            {"id": "a", "title": "A", "prompt": "p", "depends_on": ["b"]},
            {"id": "b", "title": "B", "prompt": "p", "depends_on": ["a"]},
        ])
    assert "a" in str(exc.value) and "b" in str(exc.value)
    with pytest.raises(GraphValidationError, match="cycle"):
        graph(nodes=[
            {"id": "a", "title": "A", "prompt": "p"},
            {"id": "b", "title": "B", "prompt": "p", "depends_on": ["c"]},
            {"id": "c", "title": "C", "prompt": "p", "depends_on": ["b"]},
        ])


@pytest.mark.parametrize("bad", [0, 5, -1, True, False, "2", 2.5, None])
def test_max_parallel_validation(bad):
    with pytest.raises(GraphValidationError, match="max_parallel"):
        graph(max_parallel=bad)


def test_invalid_from_dict_inputs():
    with pytest.raises(GraphValidationError, match="object"):
        TaskGraph.from_dict([])
    with pytest.raises(GraphValidationError, match="nodes"):
        TaskGraph.from_dict({"goal": "g", "nodes": "bad"})
    with pytest.raises(GraphValidationError, match="goal"):
        TaskGraph.from_dict({"nodes": [{"id": "a", "title": "t", "prompt": "p"}]})
    with pytest.raises(GraphValidationError):
        TaskGraph.from_dict({"goal": "g", "nodes": [{"id": "a"}]})
