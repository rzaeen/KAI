"""KAI tools: registry + builtin tool implementations."""
from __future__ import annotations

from typing import Any
from .registry import ToolRegistry
from .builtin import (
    BrowserTool, FileManagerTool, GitTool, HttpRequestTool,
    PythonRunnerTool, SkillViewTool, SkillsListTool, SystemInfoTool, TerminalTool, WebSearchTool,
)
from .mcp_memory_server import MemoryRpcServer, run_memory_server
from .media import (GenerateImageTool, TextToSpeechTool, TranscribeAudioTool,
                    media_config, media_public)
from .computer_use import ComputerUseTool, WindowsBackend, ComputerBackendError, DEFAULT_COMPUTER_USE
from .rpc_tool import RpcTool
from .mcp import (
    McpClient,
    McpConfigError,
    McpConfigStore,
    McpError,
    McpLimitError,
    McpManager,
    McpNotFound,
    McpProtocolError,
    McpRpcError,
    McpTimeoutError,
    McpTool,
)

__version__ = "0.1.0"


def create_default_registry(
    workspace: str | None = None,  # noqa: ARG001
    *,
    skill_provider: object | None = None,
    http_allow_private: bool = False,
    settings_getter: Any = None,
    data_dir: Any = None,
) -> ToolRegistry:
    """Build the builtin tool registry.

    ``skill_provider`` (usually a ``SkillsRegistry`` or the app container's
    skills registry) is injected into the read-only ``skills_list`` and
    ``skill_view`` tools. The tools are registered even without a provider so
    they can be attached later via ``ToolRegistry.set_skill_provider``.
    """
    reg = ToolRegistry()
    getter = settings_getter if callable(settings_getter) else (lambda: settings_getter or {})
    for cls in (FileManagerTool, TerminalTool, PythonRunnerTool, GitTool,
                SystemInfoTool, WebSearchTool, BrowserTool):
        if cls is TerminalTool:
            reg.register(TerminalTool(getter))
        elif cls is BrowserTool:
            reg.register(BrowserTool(getter, data_dir))
        else:
            reg.register(cls())
    reg.register(HttpRequestTool(allow_private=bool(http_allow_private)))
    reg.register(SkillsListTool(skill_provider))
    reg.register(SkillViewTool(skill_provider))
    reg.register(GenerateImageTool(getter, data_dir))
    reg.register(TextToSpeechTool(getter, data_dir))
    reg.register(TranscribeAudioTool(getter, data_dir))
    reg.register(ComputerUseTool(getter, data_dir))
    reg.register(RpcTool(getter, data_dir))
    return reg


__all__ = ["ToolRegistry", "create_default_registry", "McpClient", "McpConfigStore", "McpManager", "McpTool",
           "McpError", "McpConfigError", "McpLimitError", "McpNotFound", "McpTimeoutError",
           "McpProtocolError", "McpRpcError", "MemoryRpcServer", "run_memory_server"] + [c.__name__ for c in (
    FileManagerTool, TerminalTool, PythonRunnerTool, GitTool, SystemInfoTool, WebSearchTool,
    HttpRequestTool, BrowserTool, SkillsListTool, SkillViewTool,
    GenerateImageTool, TextToSpeechTool, TranscribeAudioTool, ComputerUseTool, RpcTool)]
