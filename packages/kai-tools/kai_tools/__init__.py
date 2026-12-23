"""KAI tools: registry + builtin tool implementations."""
from .registry import ToolRegistry
from .builtin import (
    BrowserTool, FileManagerTool, GitTool, HttpRequestTool,
    PythonRunnerTool, SystemInfoTool, TerminalTool, WebSearchTool,
)

__version__ = "0.1.0"


def create_default_registry(workspace: str | None = None) -> ToolRegistry:  # noqa: ARG001
    reg = ToolRegistry()
    for cls in (FileManagerTool, TerminalTool, PythonRunnerTool, GitTool,
                SystemInfoTool, WebSearchTool, HttpRequestTool, BrowserTool):
        reg.register(cls())
    return reg


__all__ = ["ToolRegistry", "create_default_registry"] + [c.__name__ for c in (
    FileManagerTool, TerminalTool, PythonRunnerTool, GitTool, SystemInfoTool, WebSearchTool, HttpRequestTool, BrowserTool)]
