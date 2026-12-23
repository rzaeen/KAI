"""Tool registry: registration, lookup, and OpenAI-style function specs."""
from __future__ import annotations

from typing import Any

from kai_core.errors import ToolNotFound
from kai_core.tools import Tool


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if not isinstance(tool, Tool):
            raise TypeError(f"tool must be a kai_core.Tool, got {type(tool)!r}")
        if not tool.name:
            raise ValueError("tool must define a name")
        self._tools[tool.name] = tool

    def unregister(self, name: str) -> None:
        self._tools.pop(name, None)

    def set_skill_provider(self, provider: Any) -> None:
        """Inject/update the skills registry used by skills_list and skill_view."""
        for name in ("skills_list", "skill_view"):
            tool = self._tools.get(name)
            if tool is not None and hasattr(tool, "skill_provider"):
                tool.skill_provider = provider

    def without(self, names: set[str] | frozenset[str]) -> "ToolRegistry":
        """Return a registry view sharing the same tool objects, minus `names`.

        Used to give subagents a narrower toolset (e.g. no delegate_task) without
        mutating the parent's registry.
        """
        excluded = set(names)
        view = ToolRegistry()
        for name, tool in self._tools.items():
            if name not in excluded:
                view._tools[name] = tool
        return view

    def get(self, name: str) -> Tool:
        tool = self._tools.get(name)
        if tool is None:
            raise ToolNotFound(f"unknown tool '{name}'", code="tool_not_found")
        return tool

    def has(self, name: str) -> bool:
        return name in self._tools

    def names(self) -> list[str]:
        return sorted(self._tools)

    def all(self) -> list[Tool]:
        return [self._tools[n] for n in sorted(self._tools)]

    def specs(self, allowed: list[str] | None = None) -> list[dict[str, Any]]:
        out = []
        for name in sorted(self._tools):
            if allowed is not None and name not in allowed:
                continue
            out.append(self._tools[name].spec())
        return out

    def describe(self) -> list[dict[str, Any]]:
        out = []
        for t in self.all():
            out.append({
                "name": t.name,
                "description": t.description,
                "permission": t.permission,
                "timeout": t.timeout,
                "parameters": t.parameters,
            })
        return out
