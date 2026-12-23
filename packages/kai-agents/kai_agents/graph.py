"""TaskGraph data model and strict validation for KAI plan runs."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

NODE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
MAX_GOAL_CHARS = 2000
MAX_NODES = 20
MAX_TITLE_CHARS = 200
MAX_PROMPT_CHARS = 8000
MIN_PARALLEL = 1
MAX_PARALLEL = 4
DEFAULT_MAX_PARALLEL = 2


class GraphValidationError(ValueError):
    """Clear validation error for TaskGraph input."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass
class GraphNode:
    id: str
    title: str
    prompt: str
    depends_on: list[str] = field(default_factory=list)
    verify: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "prompt": self.prompt,
            "depends_on": list(self.depends_on),
            "verify": bool(self.verify),
        }


@dataclass
class TaskGraph:
    goal: str
    nodes: list[GraphNode]
    max_parallel: int = DEFAULT_MAX_PARALLEL

    def __post_init__(self) -> None:
        # Accept node dicts for convenient construction, then normalise and validate.
        converted: list[GraphNode] = []
        if isinstance(self.nodes, (list, tuple)):
            for index, item in enumerate(self.nodes):
                if isinstance(item, GraphNode):
                    converted.append(item)
                elif isinstance(item, dict):
                    raw_deps = item.get("depends_on", [])
                    if raw_deps is None:
                        deps_value: Any = []
                    elif isinstance(raw_deps, (list, tuple)):
                        deps_value = list(raw_deps)
                    else:
                        deps_value = raw_deps  # keep raw for strict validation below
                    try:
                        converted.append(GraphNode(
                            id=item.get("id"),
                            title=item.get("title"),
                            prompt=item.get("prompt"),
                            depends_on=deps_value,
                            verify=item.get("verify", False),
                        ))
                    except (TypeError, ValueError):
                        raise GraphValidationError(f"node #{index + 1} has invalid fields") from None
                else:
                    raise GraphValidationError(f"node #{index + 1} must be an object")
        self.nodes = converted
        if self.validate() is not self:
            raise GraphValidationError("invalid task graph")

    def validate(self) -> "TaskGraph":
        if not isinstance(self.goal, str):
            raise GraphValidationError("goal must be a string")
        goal = self.goal.strip()
        if not goal or len(goal) > MAX_GOAL_CHARS:
            raise GraphValidationError(f"goal must be 1-{MAX_GOAL_CHARS} characters")
        self.goal = goal

        if not isinstance(self.nodes, list) or not (1 <= len(self.nodes) <= MAX_NODES):
            raise GraphValidationError(f"nodes must contain 1-{MAX_NODES} nodes")

        if isinstance(self.max_parallel, bool) or not isinstance(self.max_parallel, int):
            raise GraphValidationError("max_parallel must be an integer between 1 and 4")
        if not (MIN_PARALLEL <= self.max_parallel <= MAX_PARALLEL):
            raise GraphValidationError("max_parallel must be between 1 and 4")

        ids: list[str] = []
        for index, node in enumerate(self.nodes):
            if not isinstance(node, GraphNode):
                raise GraphValidationError(f"node #{index + 1} must be a GraphNode")
            if not isinstance(node.id, str) or not NODE_ID_RE.fullmatch(node.id):
                raise GraphValidationError(
                    f"node #{index + 1}: id must be 1-64 chars using letters, digits, dot, underscore or hyphen"
                )
            if node.id in ids:
                raise GraphValidationError(f"duplicate node id '{node.id}'")
            ids.append(node.id)
            if not isinstance(node.title, str) or not (1 <= len(node.title.strip()) <= MAX_TITLE_CHARS):
                raise GraphValidationError(f"node '{node.id}': title must be 1-{MAX_TITLE_CHARS} characters")
            if not isinstance(node.prompt, str) or not (1 <= len(node.prompt.strip()) <= MAX_PROMPT_CHARS):
                raise GraphValidationError(f"node '{node.id}': prompt must be 1-{MAX_PROMPT_CHARS} characters")
            if not isinstance(node.verify, bool):
                raise GraphValidationError(f"node '{node.id}': verify must be a boolean")
            if isinstance(node.depends_on, str) or not isinstance(node.depends_on, (list, tuple)):
                raise GraphValidationError(f"node '{node.id}': depends_on must be a list of node ids")
            cleaned_deps: list[str] = []
            for dep in node.depends_on:
                if not isinstance(dep, str) or not dep:
                    raise GraphValidationError(f"node '{node.id}': depends_on entries must be node id strings")
                if dep == node.id:
                    raise GraphValidationError(f"node '{node.id}' cannot depend on itself")
                if dep not in cleaned_deps:
                    cleaned_deps.append(dep)
            node.depends_on = cleaned_deps
            node.title = node.title.strip()
            node.prompt = node.prompt.strip()

        known = set(ids)
        for node in self.nodes:
            for dep in node.depends_on:
                if dep not in known:
                    raise GraphValidationError(f"node '{node.id}': depends_on references unknown node '{dep}'")

        self.topological_order()
        return self

    def topological_order(self) -> list[str]:
        """Kahn topological order; raises GraphValidationError on a cycle."""
        ids = [n.id for n in self.nodes]
        indegree = {n.id: len(n.depends_on) for n in self.nodes}
        dependents: dict[str, list[str]] = {n.id: [] for n in self.nodes}
        for node in self.nodes:
            for dep in node.depends_on:
                if dep in dependents:
                    dependents[dep].append(node.id)
        queue = [nid for nid in ids if indegree[nid] == 0]
        order: list[str] = []
        while queue:
            current = queue.pop(0)
            order.append(current)
            for nxt in dependents[current]:
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    queue.append(nxt)
        if len(order) != len(ids):
            remaining = [nid for nid in ids if nid not in order]
            raise GraphValidationError("dependency cycle detected involving nodes: " + ", ".join(remaining))
        return order

    def node_map(self) -> dict[str, GraphNode]:
        return {n.id: n for n in self.nodes}

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "nodes": [n.to_dict() for n in self.nodes],
            "max_parallel": self.max_parallel,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "TaskGraph":
        if not isinstance(data, dict):
            raise GraphValidationError("graph must be an object")
        raw_nodes = data.get("nodes")
        if not isinstance(raw_nodes, list):
            raise GraphValidationError("nodes must be a list")
        return cls(
            goal=data.get("goal"),
            nodes=raw_nodes,
            max_parallel=data.get("max_parallel", DEFAULT_MAX_PARALLEL),
        )


def validate_graph(data: Any) -> TaskGraph:
    if isinstance(data, TaskGraph):
        return data.validate()
    return TaskGraph.from_dict(data)


__all__ = [
    "GraphValidationError", "GraphNode", "TaskGraph", "validate_graph",
    "NODE_ID_RE", "MAX_GOAL_CHARS", "MAX_NODES", "MAX_TITLE_CHARS", "MAX_PROMPT_CHARS",
    "MIN_PARALLEL", "MAX_PARALLEL", "DEFAULT_MAX_PARALLEL",
]
