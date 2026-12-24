"""Application container: wires all KAI components together."""
from __future__ import annotations

import asyncio
import contextvars
import copy
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any, AsyncIterator

from kai_agents import (
    DelegateTaskTool,
    DelegationLimits,
    DelegationManager,
    PersistentGoalRunner,
    PlanStore,
    TaskGraphRunner,
)
from kai_core import (
    AgentLoop,
    ContextManager,
    ModelRouter,
    PermissionEngine,
    TASK_CLASSES,
    TaskRouter,
    default_routing_chains,
    select_chain_entry,
    validate_routing_chains,
)
from kai_bots import BotDispatcher, BotService
from kai_core.types import Usage
from kai_gateway.app import create_app  # noqa: F401  (re-exported convenience)
from kai_memory import ApprovalLeaseStore, MemoryStore
from kai_core.feature_settings import (
    agent_feature_kwargs,
    parse_bool,
    validate_compression_ratio,
    validate_keep_recent,
    validate_learning_settings,
    validate_model_fallback,
    validate_nudge_interval,
    validate_subagent_profiles,
    validate_user_profile_provider,
)
from kai_core.effect_fence import fence_from_json
from .plugins import PluginManager
from .workspace import WorkspaceService
from .terminals import TerminalManager
from kai_models import ProviderStore, build_provider, build_providers
from kai_scheduler import Scheduler, SchedulerStore
from kai_skills import (
    DEFAULT_REVOCATION_FILENAME,
    DISABLED_FILENAME,
    LOCK_FILENAME,
    SkillsRegistry,
)
from kai_skills.paths import builtin_skills_dir
from kai_tools import create_default_registry
from kai_tools.mcp import McpManager
from kai_tools.builtin.system_info import collect_system_info

try:  # optional at import time so kai-api still works without the channel package
    from kai_channels import ChannelManager
except ImportError:  # pragma: no cover
    ChannelManager = None  # type: ignore[assignment]

KAI_VERSION = "0.1.0"

THEMES = ("dark", "light", "system")
ACCENTS = ("cyan", "azure", "emerald", "amber")
FONT_SCALES = ("small", "medium", "large")
SIDEBAR_DENSITIES = ("comfortable", "compact")

DEFAULT_SETTINGS: dict[str, Any] = {
    "language": "ar",
    "theme": "dark",
    "accent": "cyan",
    "font_scale": "medium",
    "sidebar_density": "comfortable",
    "reduce_motion": False,
    "active_provider": "ollama",
    "active_model": "",
    "auto_approve": [],
    "allowed_roots": [],
    "max_steps": 12,
    "max_seconds": 180,
    "max_tool_calls": 24,
    "max_tokens": 60000,
    "temperature": 0.7,
    "max_output_tokens": 2048,
    "max_context_tokens": 24000,
    "revoked_skills_file": "",
    "skills_auto_route": True,
    "routing_enabled": False,
    "routing_chains": default_routing_chains(),
    "memory_recall_tokens": 600,
    "memory_embedding_model": "nomic-embed-text",
    "memory_hybrid_search": True,
    "memory_vector_weight": 0.55,
    "memory_conflict_threshold": 0.86,
    "memory_embedding_base_url": "",
    "memory_reflect_enabled": False,
    "memory_reflect_days": 7,
    "memory_reflect_limit": 5,
    "memory_graph_enabled": False,
    "memory_blocks_enabled": False,
    "instincts_enabled": False,
    "instincts_max_tokens": 500,
    "http_allow_private": False,
    "model_prices": {},
    "context_compression": True,
    "prompt_cache": True,
    "browser_screenshots": True,
    "context_compression_ratio": 0.5,
    "context_keep_recent": 6,
    "model_fallback": [],
    "subagent_profiles": {},
    "subagent_auto_resume": True,
    "learning_loop_enabled": False,
    "memory_nudges": False,
    "memory_nudge_interval": 86400,
    "session_summaries": False,
    "user_profile_provider": {
        "enabled": False, "base_url": "", "api_key": "",
        "api_key_env": "KAI_USER_PROFILE_API_KEY", "user_id": "default", "timeout": 5.0,
    },
    "terminal_backend": "local",
    "computer_use": {
        "enabled": False, "max_width": 1920, "max_height": 1080,
        "max_actions": 5, "max_seconds": 60.0,
        "blocked_keys": ["alt+f4", "win+r", "ctrl+alt+del", "alt+tab", "win+l"],
        "blocked_regions": [], "blocked_text": [], "save_screenshots": True,
    },
    "cloud_browser": {"enabled": False, "provider": "", "base_url": "", "api_key": ""},
    "terminal_backends": {
        "docker": {"image": "python:3.12-slim", "network": "none", "memory": "512m", "cpus": "1.0", "read_only": False},
        "ssh": {"host": "", "port": 22, "user": "", "key_path": "", "remote_dir": "", "known_hosts": ""},
        "commands": {},
    },
    "media_providers": {
        "image": {"base_url": "", "api_key": "", "model": "gpt-image-1", "mime": "image/png",
                  "size": "1024x1024", "timeout": 120.0},
        "tts": {"base_url": "", "api_key": "", "model": "tts-1", "mime": "audio/mpeg",
                "voice": "alloy", "timeout": 60.0},
        "stt": {"base_url": "", "api_key": "", "model": "whisper-1", "mime": "",
                "language": "", "timeout": 60.0},
    },
}

def validate_computer_use(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    defaults = {"enabled": False, "max_width": 1920, "max_height": 1080, "max_actions": 5,
                "max_seconds": 60.0, "blocked_keys": [], "blocked_regions": [], "blocked_text": [],
                "save_screenshots": True}
    if any(k not in defaults for k in value):
        return None
    out = dict(defaults)
    if "enabled" in value:
        if not isinstance(value["enabled"], bool):
            return None
        out["enabled"] = value["enabled"]
    for key, low, high in (("max_width", 320, 8192), ("max_height", 240, 8192), ("max_actions", 1, 20)):
        if key in value:
            v = value[key]
            if isinstance(v, bool) or not isinstance(v, int) or not (low <= v <= high):
                return None
            out[key] = v
    if "max_seconds" in value:
        v = value["max_seconds"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not (1 <= float(v) <= 300):
            return None
        out["max_seconds"] = float(v)
    for key, max_len in (("blocked_keys", 64), ("blocked_text", 128)):
        if key in value:
            v = value[key]
            if not isinstance(v, list) or len(v) > 100 or any(not isinstance(x, str) or len(x) > max_len for x in v):
                return None
            out[key] = list(v)
    if "blocked_regions" in value:
        v = value["blocked_regions"]
        if not isinstance(v, list) or len(v) > 50:
            return None
        regions = []
        for item in v:
            if not isinstance(item, (list, tuple)) or len(item) != 4 or any(isinstance(x, bool) or not isinstance(x, int) for x in item):
                return None
            regions.append(list(item))
        out["blocked_regions"] = regions
    if "save_screenshots" in value:
        if not isinstance(value["save_screenshots"], bool):
            return None
        out["save_screenshots"] = value["save_screenshots"]
    return out


def validate_cloud_browser(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    defaults = {"enabled": False, "provider": "", "base_url": "", "api_key": ""}
    if any(k not in defaults for k in value):
        return None
    out = dict(defaults)
    if "enabled" in value:
        if not isinstance(value["enabled"], bool):
            return None
        out["enabled"] = value["enabled"]
    for key in ("provider", "base_url"):
        if key in value:
            if not isinstance(value[key], str) or len(value[key]) > 500 or any(ord(c) < 32 for c in value[key]):
                return None
            out[key] = value[key].strip().rstrip("/") if key == "base_url" else value[key].strip()
    if out["base_url"] and not out["base_url"].startswith(("http://", "https://")):
        return None
    if "api_key" in value:
        if value["api_key"] is None:
            value = {**value, "api_key": ""}
        if not isinstance(value["api_key"], str) or len(value["api_key"]) > 500:
            return None
        out["api_key"] = value["api_key"].strip()
    return out


EDITABLE_SETTINGS = {
    "language", "theme", "accent", "font_scale", "sidebar_density", "reduce_motion",
    "auto_approve", "allowed_roots", "max_steps", "max_seconds",
    "max_tool_calls", "max_tokens", "temperature", "max_output_tokens", "max_context_tokens",
    "revoked_skills_file", "skills_auto_route", "routing_enabled", "routing_chains",
    "memory_recall_tokens", "memory_embedding_model", "memory_hybrid_search", "memory_vector_weight",
    "memory_conflict_threshold", "memory_embedding_base_url", "memory_reflect_enabled",
    "memory_reflect_days", "memory_reflect_limit", "memory_graph_enabled", "memory_blocks_enabled",
    "instincts_enabled", "instincts_max_tokens",
    "http_allow_private", "model_prices",
    "context_compression", "context_compression_ratio", "context_keep_recent",
    "prompt_cache", "browser_screenshots",
    "model_fallback", "subagent_profiles", "subagent_auto_resume",
    "memory_embedding_model", "memory_hybrid_search", "memory_vector_weight", "memory_conflict_threshold",
    "memory_embedding_base_url", "memory_reflect_enabled", "memory_reflect_days", "memory_reflect_limit",
    "memory_graph_enabled", "memory_blocks_enabled", "instincts_enabled", "instincts_max_tokens",
    "learning_loop_enabled", "memory_nudges", "memory_nudge_interval",
    "session_summaries", "user_profile_provider", "terminal_backend", "terminal_backends", "media_providers",
    "computer_use", "cloud_browser",
}

FEATURE_SETTING_KEYS = {
    "context_compression", "context_compression_ratio", "context_keep_recent", "prompt_cache",
    "model_fallback", "subagent_profiles", "subagent_auto_resume",
    "learning_loop_enabled", "memory_nudges", "memory_nudge_interval",
    "session_summaries", "user_profile_provider", "media_providers",
}
TERMINAL_BACKENDS = ("local", "docker", "ssh", "modal", "daytona", "vercel", "sandbox", "singularity", "plugin")


def validate_terminal_backends(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    defaults = {"docker": {"image": "python:3.12-slim", "network": "none", "memory": "512m",
                           "cpus": "1.0", "read_only": False},
                "ssh": {"host": "", "port": 22, "user": "", "key_path": "", "remote_dir": "", "known_hosts": ""},
                "commands": {}}
    if any(k not in defaults for k in value):
        return None
    out: dict[str, Any] = {}
    docker_in = value.get("docker") if isinstance(value.get("docker"), dict) else {}
    docker = dict(defaults["docker"])
    for key in ("image", "network", "memory", "cpus", "binary"):
        if key in docker_in:
            if not isinstance(docker_in[key], str) or len(docker_in[key]) > 200:
                return None
            docker[key] = docker_in[key].strip()
    if "read_only" in docker_in:
        if not isinstance(docker_in["read_only"], bool):
            return None
        docker["read_only"] = docker_in["read_only"]
    if docker["network"].lower() not in ("none", "bridge"):
        return None
    if docker["image"].startswith("-") or any(ord(c) < 32 for c in docker["image"]):
        return None
    out["docker"] = docker
    ssh_in = value.get("ssh") if isinstance(value.get("ssh"), dict) else {}
    ssh = dict(defaults["ssh"])
    for key in ("host", "user", "key_path", "remote_dir", "known_hosts"):
        if key in ssh_in:
            if not isinstance(ssh_in[key], str) or len(ssh_in[key]) > 400 or any(ord(c) < 32 for c in ssh_in[key]):
                return None
            ssh[key] = ssh_in[key].strip()
    if "port" in ssh_in:
        if isinstance(ssh_in["port"], bool) or not isinstance(ssh_in["port"], int) or not (1 <= ssh_in["port"] <= 65535):
            return None
        ssh["port"] = ssh_in["port"]
    if "strict_host_key" in ssh_in:
        if not isinstance(ssh_in["strict_host_key"], (bool, str)):
            return None
        ssh["strict_host_key"] = ssh_in["strict_host_key"]
    out["ssh"] = ssh
    cmds_in = value.get("commands") if isinstance(value.get("commands"), dict) else {}
    if len(cmds_in) > 20:
        return None
    cmds: dict[str, Any] = {}
    for name, tpl in cmds_in.items():
        if str(name) not in TERMINAL_BACKENDS or name == "local":
            return None
        if isinstance(tpl, str):
            if len(tpl) > 1000 or any(ord(c) < 32 for c in tpl):
                return None
            cmds[str(name)] = tpl
        elif isinstance(tpl, list) and 1 <= len(tpl) <= 50 and all(isinstance(x, str) and len(x) <= 500 for x in tpl):
            cmds[str(name)] = list(tpl)
        else:
            return None
    out["commands"] = cmds
    return out


def _parse_bool_setting(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("1", "true", "yes", "on"):
            return True
        if text in ("0", "false", "no", "off"):
            return False
    return None


def resolve_data_dir(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("KAI_DATA_DIR")
    if env:
        return Path(env).expanduser().resolve()
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "KAI"
    return Path.home() / ".kai"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


class AppContainer:
    def __init__(self, data_dir: str | Path | None = None, workspace: str | Path | None = None,
                 *, start_scheduler: bool = True, revoked_skills_path: str | Path | None = None,
                 disabled_skills_path: str | Path | None = None,
                 skills_lock_path: str | Path | None = None,
                 github_fetcher: Any = None,
                 telegram_client_factory: Any = None,
                 start_channels: bool = True,
                 recover_state: bool | str = True) -> None:
        self.data_dir = resolve_data_dir(str(data_dir) if data_dir else None)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        default_ws = self.data_dir / "workspace"
        self.workspace = Path(workspace).expanduser().resolve() if workspace else default_ws
        self.workspace.mkdir(parents=True, exist_ok=True)
        (self.workspace / "uploads").mkdir(exist_ok=True)
        self.settings: dict[str, Any] = copy.deepcopy(DEFAULT_SETTINGS)
        self._load_settings()
        self.task_router = TaskRouter()

        self.memory = MemoryStore(self.data_dir / "kai.db")
        try:
            self.memory.configure_memory_settings(self.settings)
        except Exception:
            pass
        self._approval_leases: ApprovalLeaseStore | None = None
        self._subagent_tasks: set[asyncio.Task[Any]] = set()
        self.provider_store = ProviderStore(self.data_dir / "providers.json")
        self.plugins = PluginManager(self.data_dir)
        self.router = ModelRouter()
        self.router.active_provider = str(self.settings.get("active_provider") or "ollama")
        self.router.active_model = str(self.settings.get("active_model") or "")
        self.reload_providers()

        self.tools = create_default_registry(
            str(self.workspace),
            http_allow_private=bool(self.settings.get("http_allow_private", False)),
            settings_getter=lambda: self.settings,
            data_dir=self.data_dir,
        )
        try:
            self.tools.get("rpc_tool")._container = self  # type: ignore[attr-defined]
        except Exception:
            pass
        self._approval_cb_var: contextvars.ContextVar[Any] = contextvars.ContextVar("kai_approval_cb", default=None)
        self._auto_approve_var: contextvars.ContextVar[Any] = contextvars.ContextVar(
            "kai_auto_approve_override", default=None
        )
        self.delegation = DelegationManager(self._run_subagent, DelegationLimits(max_parallel=3, max_tasks=6, timeout_seconds=120))
        self.tools.register(DelegateTaskTool(self.delegation))
        self._revoked_skills_explicit = (
            Path(revoked_skills_path).expanduser() if revoked_skills_path else None
        )
        self.revoked_skills_path = self._resolve_revoked_skills_path()
        self.disabled_skills_path = (
            Path(disabled_skills_path).expanduser() if disabled_skills_path
            else self.data_dir / DISABLED_FILENAME
        )
        self.skills_lock_path = (
            Path(skills_lock_path).expanduser() if skills_lock_path
            else self.data_dir / LOCK_FILENAME
        )
        self.skills = SkillsRegistry(
            [builtin_skills_dir(), self.data_dir / "skills"],
            known_tools=self.tools.names(),
            revoked_path=self.revoked_skills_path,
            disabled_path=self.disabled_skills_path,
            lock_path=self.skills_lock_path,
            github_fetcher=github_fetcher,
        )
        # The skills tools are registered by create_default_registry before the
        # registry exists; attach the live registry so reloads are reflected.
        self.tools.set_skill_provider(self.skills)

        # Local MCP servers over stdio (mcp.json); connected at startup.
        self.mcp = McpManager(self.data_dir, self.workspace, self.tools)

        # Native bots: profiles, resolver, service and dispatcher (default bot
        # preserves the pre-bots behaviour). Context var holds the active bot
        # runtime for subagents spawned during a bot turn.
        self._bot_context_var: contextvars.ContextVar[Any] = contextvars.ContextVar("kai_bot_context", default=None)
        self.bots = BotService(self)
        self.bot_dispatcher = BotDispatcher(self, self.bots)
        self.workspace_service = WorkspaceService(self)
        self.terminals = TerminalManager(self)

        # TaskGraph plan runs and persistent goals share plans.db, each with a background runner.
        self.plans = PlanStore(self.data_dir / "plans.db")
        self.plan_runner = TaskGraphRunner(self.plans, self._run_plan_node)
        self.goal_runner = PersistentGoalRunner(self.plans, self._run_goal_round)

        self._start_channels = bool(start_channels)
        self.channels = None
        if ChannelManager is not None:
            self.channels = ChannelManager(
                self, data_dir=self.data_dir, telegram_client_factory=telegram_client_factory,
            )

        # Optional legacy tasks.db (if present) gets the same migration bookkeeping
        # without touching the primary scheduler.db.
        legacy_tasks_db = self.data_dir / "tasks.db"
        if legacy_tasks_db.exists() and legacy_tasks_db.is_file():
            try:
                legacy_store = SchedulerStore(legacy_tasks_db)
                legacy_store.close()
            except Exception:
                pass
        self.scheduler_store = SchedulerStore(self.data_dir / "scheduler.db")
        self.scheduler = Scheduler(self.scheduler_store, self._scheduler_executor)
        self.scheduler.on_run = self._on_scheduled_run
        self.scheduler.on_deliver = self._deliver_scheduled_output
        self._nl_schedule_previews: dict[str, dict[str, Any]] = {}
        self.notify_queues: set[asyncio.Queue[dict[str, Any]]] = set()
        self._start_scheduler = start_scheduler
        self._scheduler_started = False
        self.recovery_report: dict[str, Any] = {"plans": [], "goals": [], "scheduler_tasks": 0, "subagents": []}
        # Recover state left behind by a previous process before any runner starts.
        # Read-only CLI inspection commands opt out via recover_state=False.
        if recover_state:
            self._recover_interrupted_state(include_queued=(recover_state is not False and recover_state != "running_only"))

    @property
    def approval_leases(self) -> ApprovalLeaseStore:
        if self._approval_leases is None:
            self._approval_leases = ApprovalLeaseStore(self.data_dir / "kai.db")
        return self._approval_leases

    def _recover_interrupted_state(self, *, include_queued: bool = True) -> dict[str, Any]:
        """Mark orphaned running/queued runs interrupted; never auto-run them."""
        report = {"plans": [], "goals": [], "scheduler_tasks": 0}
        try:
            active_plans = set(self.plan_runner.active_run_ids()) if getattr(self, "plan_runner", None) else set()
            report["plans"] = self.plans.recover_interrupted(
                exclude_ids=active_plans, include_queued=include_queued
            )
        except Exception:
            pass
        try:
            active_goals = set(self.goal_runner.active_goal_ids()) if getattr(self, "goal_runner", None) else set()
            report["goals"] = self.plans.recover_interrupted_goals(
                exclude_ids=active_goals, include_queued=include_queued
            )
        except Exception:
            pass
        try:
            if not self.scheduler.running:
                report["scheduler_tasks"] = int(self.scheduler_store.recover_interrupted(include_queued=include_queued))
        except Exception:
            pass
        try:
            report["subagents"] = list(self.plans.recover_interrupted_subagents())
        except Exception:
            report["subagents"] = []
        self.recovery_report = {
            "plans": sorted(set(self.recovery_report.get("plans") or []) | set(report["plans"])),
            "goals": sorted(set(self.recovery_report.get("goals") or []) | set(report["goals"])),
            "scheduler_tasks": int(self.recovery_report.get("scheduler_tasks") or 0) + int(report["scheduler_tasks"]),
            "subagents": sorted(set(self.recovery_report.get("subagents") or []) | set(report.get("subagents") or [])),
        }
        return report

    # -- settings ------------------------------------------------------------
    def _resolve_revoked_skills_path(self) -> Path:
        """Precedence: constructor arg > KAI_REVOKED_SKILLS > settings > data_dir default."""
        if self._revoked_skills_explicit is not None:
            return self._revoked_skills_explicit
        env = os.environ.get("KAI_REVOKED_SKILLS", "").strip()
        if env:
            return Path(env).expanduser()
        setting = str(self.settings.get("revoked_skills_file") or "").strip()
        if setting:
            p = Path(setting).expanduser()
            return p if p.is_absolute() else self.data_dir / p
        return self.data_dir / DEFAULT_REVOCATION_FILENAME

    def reload_skills(self) -> None:
        """Reload skills from disk, re-reading the revocation list source."""
        self.revoked_skills_path = self._resolve_revoked_skills_path()
        self.skills.configure_revocations(revoked_path=self.revoked_skills_path)

    def _settings_path(self) -> Path:
        return self.data_dir / "settings.json"

    def _load_settings(self) -> None:
        import json
        p = self._settings_path()
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    for k, v in data.items():
                        if k not in DEFAULT_SETTINGS:
                            continue
                        if k == "theme":
                            s_val = str(v).strip().lower() if isinstance(v, str) else ""
                            if s_val in THEMES:
                                self.settings[k] = s_val
                        elif k == "accent":
                            s_val = str(v).strip().lower() if isinstance(v, str) else ""
                            if s_val in ACCENTS:
                                self.settings[k] = s_val
                        elif k == "font_scale":
                            s_val = str(v).strip().lower() if isinstance(v, str) else ""
                            if s_val in FONT_SCALES:
                                self.settings[k] = s_val
                        elif k == "sidebar_density":
                            s_val = str(v).strip().lower() if isinstance(v, str) else ""
                            if s_val in SIDEBAR_DENSITIES:
                                self.settings[k] = s_val
                        elif k == "reduce_motion":
                            parsed = _parse_bool_setting(v)
                            if parsed is not None:
                                self.settings[k] = parsed
                        elif k == "routing_enabled":
                            parsed = _parse_bool_setting(v)
                            if parsed is not None:
                                self.settings[k] = parsed
                        elif k == "routing_chains":
                            normalized = validate_routing_chains(v)
                            if normalized is not None:
                                self.settings[k] = normalized
                        elif k == "memory_recall_tokens":
                            if not isinstance(v, bool):
                                try:
                                    self.settings[k] = max(100, min(4000, int(v)))
                                except (TypeError, ValueError, OverflowError):
                                    pass
                        elif k == "http_allow_private":
                            parsed = _parse_bool_setting(v)
                            if parsed is not None:
                                self.settings[k] = parsed
                        elif k == "model_prices":
                            from kai_core.pricing import validate_model_prices
                            normalized_prices = validate_model_prices(v)
                            if normalized_prices is not None:
                                self.settings[k] = normalized_prices
                        elif k in FEATURE_SETTING_KEYS:
                            feature = validate_learning_settings({k: v})
                            if k in feature:
                                self.settings[k] = feature[k]
                        elif k == "terminal_backend":
                            if str(v).strip().lower() in TERMINAL_BACKENDS:
                                self.settings[k] = str(v).strip().lower()
                        elif k == "terminal_backends":
                            normalized_backends = validate_terminal_backends(v)
                            if normalized_backends is not None:
                                self.settings[k] = normalized_backends
                        elif k == "browser_screenshots":
                            parsed_bs = _parse_bool_setting(v)
                            if parsed_bs is not None:
                                self.settings[k] = parsed_bs
                        elif k == "computer_use":
                            normalized_cu = validate_computer_use(v)
                            if normalized_cu is not None:
                                self.settings[k] = normalized_cu
                        elif k == "cloud_browser":
                            normalized_cb = validate_cloud_browser(v)
                            if normalized_cb is not None:
                                self.settings[k] = normalized_cb
                        else:
                            self.settings[k] = v
            except Exception:
                pass

    def save_settings(self) -> None:
        import json
        tmp = self._settings_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(self.settings, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except Exception:
            pass
        os.replace(tmp, self._settings_path())

    def public_settings(self) -> dict[str, Any]:
        """Settings safe to return over API (nested secrets masked)."""
        _secret_exact = {
            "api_key", "api_keys", "token", "secret", "password", "passwd", "pwd",
            "authorization", "cookie", "credentials", "credential", "telegram_token",
            "access_token", "refresh_token", "client_secret", "private_key",
        }

        def _is_secret_key(name: str) -> bool:
            low = str(name or "").strip().lower().replace("-", "_")
            if low in _secret_exact:
                return True
            if low.endswith(("_api_key", "_secret", "_password", "_passwd", "_token",
                             "_credential", "_credentials", "_cookie", "_private_key")):
                return True
            return low.startswith(("api_key_", "secret_"))

        def mask(value: Any, key: str | None = None) -> Any:
            if key is not None and _is_secret_key(key):
                if value in (None, ""):
                    return ""
                return "[REDACTED]"
            if isinstance(value, dict):
                return {str(k): mask(v, str(k)) for k, v in value.items()}
            if isinstance(value, list):
                return [mask(item, None) for item in value]
            return value

        return mask(copy.deepcopy(self.settings))

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        validated_features = validate_learning_settings(patch)
        patch = dict(patch)
        if "browser_screenshots" in patch:
            parsed_bs = _parse_bool_setting(patch["browser_screenshots"])
            if parsed_bs is not None:
                patch["browser_screenshots"] = parsed_bs
            else:
                patch.pop("browser_screenshots", None)
        for k in list(patch):
            if k == "computer_use":
                normalized_cu = validate_computer_use(patch[k])
                if normalized_cu is None:
                    patch.pop(k, None)
                else:
                    patch[k] = normalized_cu
                continue
            if k == "cloud_browser":
                current_cb = self.settings.get("cloud_browser") if isinstance(self.settings.get("cloud_browser"), dict) else {}
                incoming = patch[k] if isinstance(patch[k], dict) else {}
                merged_cb = dict(current_cb)
                if isinstance(incoming, dict):
                    for key, val in incoming.items():
                        if key == "api_key" and val in ("", None, "[REDACTED]"):
                            continue
                        merged_cb[key] = val
                normalized_cb = validate_cloud_browser(merged_cb)
                if normalized_cb is None:
                    patch.pop(k, None)
                else:
                    patch[k] = normalized_cb
                continue
            if k in FEATURE_SETTING_KEYS:
                if k in validated_features:
                    patch[k] = validated_features[k]
                else:
                    patch.pop(k, None)
            elif k == "terminal_backend":
                val = str(patch[k]).strip().lower() if isinstance(patch[k], str) else ""
                if val in TERMINAL_BACKENDS:
                    patch[k] = val
                else:
                    patch.pop(k, None)
            elif k == "terminal_backends":
                normalized = validate_terminal_backends(patch[k])
                if normalized is None:
                    patch.pop(k, None)
                else:
                    patch[k] = normalized
        for k, v in patch.items():
            if k not in EDITABLE_SETTINGS:
                continue
            if k in ("max_steps", "max_tool_calls", "max_tokens", "max_output_tokens", "max_context_tokens"):
                v = max(1, int(v))
            elif k in ("max_seconds", "temperature"):
                v = float(v)
                if k == "temperature":
                    v = max(0.0, min(2.0, v))
                else:
                    v = max(1.0, min(v, 86400.0))
            elif k in ("auto_approve", "allowed_roots"):
                v = [str(x) for x in (v or [])]
                if k == "auto_approve":
                    v = [x for x in v if x in ("write", "execute")]  # dangerous never auto-approved
            elif k == "theme":
                s_val = str(v).strip().lower() if isinstance(v, str) else ""
                if s_val not in THEMES:
                    continue  # ignore invalid value safely, keep current theme
                v = s_val
            elif k == "accent":
                s_val = str(v).strip().lower() if isinstance(v, str) else ""
                if s_val not in ACCENTS:
                    continue
                v = s_val
            elif k == "font_scale":
                s_val = str(v).strip().lower() if isinstance(v, str) else ""
                if s_val not in FONT_SCALES:
                    continue
                v = s_val
            elif k == "sidebar_density":
                s_val = str(v).strip().lower() if isinstance(v, str) else ""
                if s_val not in SIDEBAR_DENSITIES:
                    continue
                v = s_val
            elif k == "reduce_motion":
                parsed = _parse_bool_setting(v)
                if parsed is None:
                    continue  # ignore invalid value safely
                v = parsed
            elif k == "language":
                v = v if v in ("ar", "en") else "ar"
            elif k == "revoked_skills_file":
                v = str(v or "").strip()[:1024]
            elif k == "skills_auto_route":
                if isinstance(v, str):
                    v = v.strip().lower() in ("1", "true", "yes", "on")
                else:
                    v = bool(v)
            elif k == "routing_enabled":
                parsed = _parse_bool_setting(v)
                if parsed is None:
                    continue
                v = parsed
            elif k == "routing_chains":
                normalized = validate_routing_chains(v, base=self.settings.get("routing_chains"))
                if normalized is None:
                    continue  # ignore invalid chain safely, keep current
                v = normalized
            elif k == "memory_recall_tokens":
                if isinstance(v, bool):
                    continue
                try:
                    v = int(v)
                except (TypeError, ValueError, OverflowError):
                    continue  # ignore invalid value safely, keep current
                v = max(100, min(4000, v))
            elif k == "http_allow_private":
                parsed = _parse_bool_setting(v)
                if parsed is None:
                    continue  # ignore invalid value safely
                v = parsed
            elif k == "model_prices":
                from kai_core.pricing import validate_model_prices
                normalized_prices = validate_model_prices(v)
                if normalized_prices is None:
                    continue  # ignore invalid value safely, keep current prices
                v = normalized_prices
            self.settings[k] = v
        self.save_settings()
        if getattr(self, "tools", None) is not None and self.tools.has("http_request"):
            try:
                self.tools.get("http_request").allow_private = bool(self.settings.get("http_allow_private", False))
            except Exception:
                pass
        if "revoked_skills_file" in patch and getattr(self, "skills", None) is not None:
            self.reload_skills()
        try:
            if getattr(self, "memory", None) is not None:
                self.memory.configure_memory_settings(self.settings)
        except Exception:
            pass
        return self.public_settings()

    def preview_route(self, text: str) -> dict[str, Any]:
        """Preview task classification and model selection without saving anything."""
        decision = self.task_router.classify(text)
        chains = validate_routing_chains(self.settings.get("routing_chains")) or default_routing_chains()
        chain = list(chains.get(decision.task_class, []))
        enabled = bool(self.settings.get("routing_enabled", False))
        provider = str(getattr(self.router, "active_provider", "") or "")
        model = str(getattr(self.router, "active_model", "") or "")
        if enabled:
            chosen = select_chain_entry(self.router, chains, decision.task_class)
            if chosen is not None:
                provider, model = chosen
        return {
            "task_class": decision.task_class,
            "reason": decision.reason,
            "model": model,
            "provider": provider,
            "chain": chain,
            "enabled": enabled,
        }

    # -- providers -----------------------------------------------------------
    def reload_providers(self) -> None:
        providers = build_providers(self.provider_store)
        for name in list(self.router.providers()):
            if name not in providers:
                self.router.unregister(name)
        for name, prov in providers.items():
            self.router.register(name, prov)
        if self.router.active_provider not in providers and providers:
            self.router.active_provider = "ollama" if "ollama" in providers else next(iter(providers))

    def providers_status(self) -> dict[str, Any]:
        providers: list[dict[str, Any]] = []
        for cfg in self.provider_store.all():
            keys = cfg.key_list() if hasattr(cfg, "key_list") else ([cfg.api_key] if cfg.api_key else [])
            providers.append({
                "id": cfg.id,
                "configured": bool(keys),
                "key_count": len(keys),
                "last4": [(k[-4:] if len(k) >= 8 else "••••") for k in keys],
            })
        return {"providers": providers}

    def export_trajectories(self, *, compress: bool = False, session_id: str | None = None,
                            include_subagents: bool = True) -> dict[str, Any]:
        from kai_agents.trajectories import export_trajectories
        return export_trajectories(
            self.data_dir, self.memory, compress=compress, session_id=session_id,
            include_subagents=include_subagents, subagent_store=self.plans,
        )

    def set_active_model(self, provider: str, model: str) -> None:
        self.router.set_active(provider, model)
        self.settings["active_provider"] = provider
        self.settings["active_model"] = model
        self.save_settings()

    async def test_provider(self, provider_id: str) -> dict[str, Any]:
        cfg = self.provider_store.get(provider_id)
        if not cfg:
            return {"ok": False, "message": f"provider '{provider_id}' not found", "latency_ms": None}
        try:
            prov = build_provider(cfg)
        except Exception as e:
            return {"ok": False, "message": str(e), "latency_ms": None}
        return await prov.test_connection()

    async def startup(self) -> None:
        """Pick a default model from Ollama if none configured; start scheduler loop."""
        self._recover_interrupted_state()
        if not self.settings.get("active_model"):
            try:
                ollama = self.router.providers().get("ollama")
                if ollama is not None:
                    models = await asyncio.wait_for(ollama.list_models(), timeout=3.0)
                    if models:
                        self.set_active_model("ollama", models[0].id)
            except Exception:
                pass
        if self._start_scheduler and not self._scheduler_started:
            self.scheduler.start()
            self._scheduler_started = True
        if self.channels is not None and self._start_channels:
            try:
                await self.channels.start_all()
            except Exception:
                pass  # channels must never stop the API server from starting
        try:
            await self.mcp.start_all()
        except Exception:
            pass  # MCP failures must never stop KAI from starting
        self._schedule_subagent_resumes()

    def _schedule_subagent_resumes(self) -> None:
        if not bool(self.settings.get("subagent_auto_resume", True)):
            return
        try:
            runs = self.plans.list_subagent_runs(status="interrupted", limit=50)
        except Exception:
            return
        loop = None
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        for run in runs:
            if not run.get("auto_resume"):
                continue
            sid = str(run.get("child_session_id") or "")
            if not sid:
                continue
            if any(not t.done() and getattr(t, "_kai_subagent_id", None) == sid for t in self._subagent_tasks):
                continue
            task = loop.create_task(self._resume_subagent_quiet(sid))
            try:
                task._kai_subagent_id = sid  # type: ignore[attr-defined]
            except Exception:
                pass
            self._subagent_tasks.add(task)
            task.add_done_callback(self._subagent_tasks.discard)

    async def _resume_subagent_quiet(self, child_session_id: str) -> None:
        try:
            await self.resume_subagent(child_session_id)
        except Exception:
            pass

    async def resume_subagent(self, child_session_id: str) -> dict[str, Any] | None:
        """Manually (or from startup) resume a persisted interrupted subagent run."""
        run = self.plans.get_subagent_run(child_session_id)
        if run is None:
            return None
        if run.get("status") == "completed" and run.get("output"):
            return run
        try:
            await self._run_subagent(
                run.get("task") or "", child_session_id,
                profile_name=run.get("profile_name") or None,
                parent_session_id=run.get("parent_session_id") or "",
            )
        except Exception:
            pass
        return self.plans.get_subagent_run(child_session_id)

    async def shutdown(self) -> None:
        try:
            await self.terminals.shutdown()
        except Exception:
            pass
        active_subagents = [t for t in list(self._subagent_tasks) if not t.done()]
        for task in active_subagents:
            task.cancel()
        if active_subagents:
            try:
                await asyncio.gather(*active_subagents, return_exceptions=True)
            except Exception:
                pass
        self._subagent_tasks.clear()
        try:
            await self.mcp.close()
        except Exception:
            pass
        if self.channels is not None:
            try:
                await self.channels.stop_all()
            except Exception:
                pass
        try:
            await self.goal_runner.stop_all()
        except Exception:
            pass
        try:
            await self.plan_runner.stop_all()
        except Exception:
            pass
        try:
            self.plans.close()
        except Exception:
            pass
        await self.scheduler.stop()
        try:
            self.bots.close()
        except Exception:
            pass
        try:
            if self._approval_leases is not None:
                self._approval_leases.close()
        except Exception:
            pass
        self.memory.close()
        self.scheduler_store.close()

    # -- agent runs ----------------------------------------------------------
    def _permissions(self, approval_callback: Any = None,
                     auto_approve: set[str] | None = None) -> PermissionEngine:
        if auto_approve is not None:
            auto_set = set(auto_approve)
        else:
            override = self._auto_approve_var.get()
            auto_set = set(override) if override is not None else set(self.settings.get("auto_approve") or [])
        return PermissionEngine(
            workspace=str(self.workspace),
            auto_approve=auto_set,
            approval_callback=approval_callback,
            lease_store=getattr(self, "approval_leases", None),
        )

    def make_loop(self, *, approval_callback: Any = None, max_steps: int | None = None,
                  max_seconds: float | None = None, skills: SkillsRegistry | None = None,
                  auto_approve: set[str] | None = None,
                  skills_auto_route: bool | None = None,
                  bot_id: str | None = None,
                  routing_enabled: bool | None = None,
                  routing_chains: dict[str, list[str]] | None = None,
                  memory_recall_tokens: int | None = None) -> AgentLoop:
        if skills_auto_route is None:
            skills_auto_route = bool(self.settings.get("skills_auto_route", True))
        if routing_enabled is None:
            routing_enabled = bool(self.settings.get("routing_enabled", False))
        if routing_chains is None:
            routing_chains = self.settings.get("routing_chains") if isinstance(self.settings.get("routing_chains"), dict) else default_routing_chains()
        if memory_recall_tokens is None:
            memory_recall_tokens = int(self.settings.get("memory_recall_tokens", 600))
        return self.bot_dispatcher.build_loop(
            bot_id,
            approval_callback=approval_callback,
            max_steps=max_steps,
            max_seconds=max_seconds,
            auto_approve=auto_approve,
            skills_auto_route=skills_auto_route,
            skills=skills,
            routing_enabled=routing_enabled,
            routing_chains=routing_chains,
            memory_recall_tokens=memory_recall_tokens,
        )

    def build_loop(self, bot_id: str | None = None, **kwargs: Any) -> AgentLoop:
        return self.make_loop(bot_id=bot_id, **kwargs)

    def _model_ref(self, model: str | None) -> str | None:
        if model:
            return model
        if self.router.active_model:
            return f"{self.router.active_provider}:{self.router.active_model}"
        return None

    async def run_chat(
        self, session_id: str, text: str, *, approval_callback: Any = None, model: str | None = None,
        agent_mode: bool = True, cancel_event: asyncio.Event | None = None,
        skill_names: list[str] | None = None, auto_approve: set[str] | None = None,
        bot_id: str | None = None,
        tool_allowlist: set[str] | frozenset[str] | list[str] | tuple[str, ...] | None = None,
        retry: bool = False,
        submission_id: str | None = None,
        channel: str = "chat",
        chat_id: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        token = self._approval_cb_var.set(approval_callback)
        auto_token = self._auto_approve_var.set(auto_approve)
        had_error = False
        try:
            async for ev in self.bot_dispatcher.chat(
                bot_id=bot_id, session_key=session_id, text=text,
                approval_callback=approval_callback, model=model, agent_mode=agent_mode,
                cancel_event=cancel_event, skill_names=skill_names, auto_approve=auto_approve,
                tool_allowlist=tool_allowlist, retry=retry, submission_id=submission_id,
                channel=channel, chat_id=chat_id,
            ):
                kind = ev.get("type") if isinstance(ev, dict) else ""
                if kind == "error":
                    had_error = True
                try:
                    ws = getattr(self, "workspace_service", None)
                    if ws is not None:
                        ws.observe_session_event(session_id, ev, had_error=had_error)
                except Exception:
                    pass
                yield ev
        finally:
            self._auto_approve_var.reset(auto_token)
            self._approval_cb_var.reset(token)

    def steer_active(self, session_id: str, text: str) -> bool:
        try:
            return bool(self.bot_dispatcher.steer_active(session_id, text))
        except Exception:
            return False

    async def chat_once(self, session_id: str, text: str, *, model: str | None = None, agent_mode: bool = True,
                        skill_names: list[str] | None = None,
                        bot_id: str | None = None,
                        tool_allowlist: set[str] | frozenset[str] | list[str] | tuple[str, ...] | None = None,
                        retry: bool = False, submission_id: str | None = None) -> dict[str, Any]:
        content, events, resolved_bot_id = "", [], bot_id
        final_ev: dict[str, Any] = {}
        async for ev in self.run_chat(session_id, text, approval_callback=None, model=model,
                                      agent_mode=agent_mode, skill_names=skill_names, bot_id=bot_id,
                                      tool_allowlist=tool_allowlist, retry=retry, submission_id=submission_id):
            if ev["type"] == "token":
                content += ev["text"]
            elif ev["type"] == "done":
                content = ev.get("content") or content
                resolved_bot_id = ev.get("bot_id", resolved_bot_id)
                final_ev = ev
            if ev.get("bot_id"):
                resolved_bot_id = ev.get("bot_id")
            if ev["type"] in ("tool_call", "tool_result", "error"):
                events.append(ev)
        return {"content": content, "events": events, "session_id": session_id, "bot_id": resolved_bot_id,
                "submission_id": final_ev.get("submission_id"), "attempt": final_ev.get("attempt")}

    async def _run_plan_node(self, prompt: str, child_session_id: str) -> dict[str, Any]:
        """Headless child agent for one TaskGraph node.

        Uses the current KAI workspace/settings and ``auto_approve`` only; no
        interactive approver is attached, so write/execute/dangerous actions that
        are not explicitly auto-approved are denied safely (hard-denies still run
        first in PermissionEngine). Delegation is removed so nodes cannot spawn
        extra subagents.
        """
        settings = self.settings
        loop = AgentLoop(
            router=self.router,
            tools=self.tools.without({"delegate_task"}),
            memory=self.memory,
            permissions=PermissionEngine(
                workspace=str(self.workspace),
                auto_approve=set(settings.get("auto_approve") or []),
                approval_callback=None,
                lease_store=getattr(self, "approval_leases", None),
            ),
            context=ContextManager(max_context_tokens=int(settings.get("max_context_tokens", 24000))),
            workspace=str(self.workspace),
            allowed_roots=[str(r) for r in (settings.get("allowed_roots") or [])],
            max_steps=int(settings.get("max_steps", 12)),
            max_seconds=float(settings.get("max_seconds", 180)),
            max_tool_calls=int(settings.get("max_tool_calls", 24)),
            max_tokens=int(settings.get("max_tokens", 60000)),
            temperature=float(settings.get("temperature", 0.7)),
            max_output_tokens=int(settings.get("max_output_tokens", 2048)),
            skill_provider=self.skills,
            skills_auto_route=bool(settings.get("skills_auto_route", True)),
            routing_enabled=bool(settings.get("routing_enabled", False)),
            routing_chains=settings.get("routing_chains") if isinstance(settings.get("routing_chains"), dict) else {},
            memory_recall_tokens=int(settings.get("memory_recall_tokens", 600)),
            model_prices=settings.get("model_prices") if isinstance(settings.get("model_prices"), dict) else {},
            **agent_feature_kwargs(settings),
        )
        content = ""
        errors: list[str] = []
        evidence_status = ""
        async for ev in loop.run(
            child_session_id, prompt, model_ref=self._model_ref(None), agent_mode=True,
            session_source="subagent",
        ):
            kind = ev.get("type")
            if kind == "done":
                content = ev.get("content") or content
                evidence_status = str(ev.get("evidence_status") or evidence_status)
            elif kind == "error":
                errors.append(str(ev.get("message") or "error"))
        if errors:
            return {"ok": False, "output": content, "error": "; ".join(errors),
                    "evidence_status": evidence_status}
        return {"ok": True, "output": content, "error": "", "evidence_status": evidence_status}

    async def _run_goal_round(self, prompt: str, child_session_id: str) -> dict[str, Any]:
        """Headless child agent for one persistent-goal round (no delegation)."""
        settings = self.settings
        loop = AgentLoop(
            router=self.router,
            tools=self.tools.without({"delegate_task"}),
            memory=self.memory,
            permissions=PermissionEngine(
                workspace=str(self.workspace),
                auto_approve=set(settings.get("auto_approve") or []),
                approval_callback=None,
                lease_store=getattr(self, "approval_leases", None),
            ),
            context=ContextManager(max_context_tokens=int(settings.get("max_context_tokens", 24000))),
            workspace=str(self.workspace),
            allowed_roots=[str(r) for r in (settings.get("allowed_roots") or [])],
            max_steps=int(settings.get("max_steps", 12)),
            max_seconds=float(settings.get("max_seconds", 180)),
            max_tool_calls=int(settings.get("max_tool_calls", 24)),
            max_tokens=int(settings.get("max_tokens", 60000)),
            temperature=float(settings.get("temperature", 0.7)),
            max_output_tokens=int(settings.get("max_output_tokens", 2048)),
            skill_provider=self.skills,
            skills_auto_route=bool(settings.get("skills_auto_route", True)),
            routing_enabled=bool(settings.get("routing_enabled", False)),
            routing_chains=settings.get("routing_chains") if isinstance(settings.get("routing_chains"), dict) else {},
            memory_recall_tokens=int(settings.get("memory_recall_tokens", 600)),
            model_prices=settings.get("model_prices") if isinstance(settings.get("model_prices"), dict) else {},
            **agent_feature_kwargs(settings),
        )
        started = time.monotonic()
        content = ""
        errors: list[str] = []
        evidence_status = ""
        tokens = 0
        failed_tools: list[str] = []
        async for ev in loop.run(
            child_session_id, prompt, model_ref=self._model_ref(None), agent_mode=True,
            session_source="subagent",
        ):
            kind = ev.get("type")
            if kind == "done":
                content = ev.get("content") or content
                evidence_status = str(ev.get("evidence_status") or evidence_status)
                usage = ev.get("usage") if isinstance(ev.get("usage"), dict) else {}
                try:
                    tokens = max(tokens, int(usage.get("total_tokens") or 0))
                except (TypeError, ValueError):
                    pass
            elif kind == "error":
                errors.append(str(ev.get("message") or "error"))
            elif kind == "tool_result" and not ev.get("ok"):
                failed_tools.append(str(ev.get("name") or "tool"))
        seconds = time.monotonic() - started
        if errors:
            failure_signature = "error:" + " ".join(str(errors[0]).split())[:120]
        elif evidence_status != "verified":
            failure_signature = f"evidence:{evidence_status or 'missing'}"
            if failed_tools:
                failure_signature += ";tools=" + ",".join(sorted(set(failed_tools))[:5])
        else:
            failure_signature = ""
        return {
            "ok": not errors,
            "output": content,
            "error": "; ".join(errors),
            "evidence_status": evidence_status,
            "tokens": tokens,
            "seconds": seconds,
            "failure_signature": failure_signature,
        }

    async def _run_subagent(self, task: str, child_session_id: str,
                            profile_name: str | None = None,
                            parent_session_id: str = "") -> str:
        settings = self.settings
        profiles = validate_subagent_profiles(settings.get("subagent_profiles") or {}) or {}
        chosen_profile = str(profile_name or "").strip()
        profile_cfg = dict(profiles.get(chosen_profile) or {}) if chosen_profile else {}
        if chosen_profile and chosen_profile not in profiles and chosen_profile != "default":
            # Unknown profiles fall back to safe defaults but stay recorded.
            profile_cfg = {}
        parent_cb = self._approval_cb_var.get()
        bot_ctx = self._bot_context_var.get()
        if bot_ctx:
            workspace = str(bot_ctx["workspace"])
            base_tools = bot_ctx["tools"]
            tools_view = base_tools.without({"delegate_task"})
            permissions = PermissionEngine(
                workspace=workspace,
                auto_approve=set(bot_ctx.get("auto_approve") or set()),
                approval_callback=parent_cb,
                lease_store=getattr(self, "approval_leases", None),
            )
            allowed_roots = list(bot_ctx.get("allowed_roots") or [])
            skill_provider = bot_ctx.get("skill_provider")
            default_model_ref = bot_ctx.get("model_ref")
        else:
            workspace = str(self.workspace)
            tools_view = self.tools.without({"delegate_task"})
            permissions = self._permissions(parent_cb)
            allowed_roots = [str(r) for r in (settings.get("allowed_roots") or [])]
            skill_provider = None
            default_model_ref = self._model_ref(None)

        model_ref = default_model_ref
        cfg_provider = str(profile_cfg.get("provider") or "").strip()
        cfg_model = str(profile_cfg.get("model") or "").strip()
        if cfg_provider and cfg_model:
            model_ref = f"{cfg_provider}:{cfg_model}"
        elif cfg_model:
            provider = str(getattr(self.router, "active_provider", "") or "ollama")
            model_ref = f"{provider}:{cfg_model}"
        elif cfg_provider:
            providers = self.router.providers() if hasattr(self.router, "providers") else {}
            prov_obj = providers.get(cfg_provider)
            models = getattr(prov_obj, "default_models", None) if prov_obj is not None else None
            if isinstance(models, (list, tuple)) and models:
                model_ref = f"{cfg_provider}:{models[0]}"

        max_steps = int(profile_cfg.get("max_steps") or 6)
        max_seconds = float(profile_cfg.get("max_seconds") or 60.0)
        max_tool_calls = int(profile_cfg.get("max_tool_calls") or 8)
        max_tokens = int(profile_cfg.get("max_tokens") or 30000)
        temperature = float(profile_cfg.get("temperature") if profile_cfg.get("temperature") is not None else 0.4)
        max_output_tokens = int(profile_cfg.get("max_output_tokens") or settings.get("max_output_tokens", 2048))
        effective_parent = str(parent_session_id or "")
        if not effective_parent and "-sub-" in str(child_session_id):
            effective_parent = str(child_session_id).rsplit("-sub-", 1)[0]

        run = self.plans.get_subagent_run(child_session_id)
        if run is None:
            run = self.plans.create_subagent_run(
                child_session_id, task, parent_session_id=effective_parent,
                profile_name=chosen_profile or "default", model_ref=model_ref or "",
                auto_resume=bool(settings.get("subagent_auto_resume", True)),
            )
        elif run.get("status") == "completed" and run.get("output"):
            return str(run.get("output") or "")

        def save_fence(fence_obj: Any) -> None:
            try:
                self.plans.save_subagent_fence(child_session_id, fence_obj.to_json())
            except Exception:
                pass

        fence = fence_from_json(run.get("effect_fence_json") or "{}", on_change=save_fence)
        attempts = int(run.get("attempts") or 0)
        auto_resume_retries = 1 if bool(settings.get("subagent_auto_resume", True)) else 0
        last_error = ""
        content = ""
        for attempt in range(auto_resume_retries + 1):
            attempts += 1
            self.plans.update_subagent_run(
                child_session_id, status="running", error="", attempts=attempts,
                model_ref=model_ref or run.get("model_ref") or "",
                effect_fence_json=fence.to_json(),
            )
            loop = AgentLoop(
                router=self.router, tools=tools_view, memory=self.memory,
                permissions=permissions,
                context=ContextManager(max_context_tokens=int(settings.get("max_context_tokens", 24000))),
                workspace=workspace,
                allowed_roots=allowed_roots,
                max_steps=max_steps, max_seconds=max_seconds, max_tool_calls=max_tool_calls,
                max_tokens=max_tokens, temperature=temperature,
                max_output_tokens=max_output_tokens,
                skill_provider=skill_provider,
                skills_auto_route=False,
                memory_recall_tokens=int(settings.get("memory_recall_tokens", 600)),
                model_prices=settings.get("model_prices") if isinstance(settings.get("model_prices"), dict) else {},
                effect_fence=fence,
                **agent_feature_kwargs(settings),
            )
            content = ""
            errors: list[str] = []
            steps = 0
            tool_calls = 0
            try:
                async for ev in loop.run(
                    child_session_id, task, model_ref=model_ref, agent_mode=True,
                    session_source="subagent", persist_user_message=(attempt == 0),
                ):
                    kind = ev.get("type")
                    if kind == "done":
                        content = str(ev.get("content") or content)
                        try:
                            steps = max(steps, int(ev.get("steps") or 0))
                        except (TypeError, ValueError):
                            pass
                    elif kind == "error":
                        errors.append(str(ev.get("message") or ev.get("code") or "error"))
                    elif kind == "tool_call":
                        tool_calls += 1
            except asyncio.CancelledError:
                self.plans.update_subagent_run(
                    child_session_id, status="interrupted", error="interrupted: subagent cancelled",
                    steps=steps, tool_calls=tool_calls, effect_fence_json=fence.to_json(),
                )
                raise
            except Exception as exc:
                safe = f"{type(exc).__name__}: {str(exc)[:200]}"
                errors.append(safe)
                last_error = safe
            if not errors:
                self.plans.update_subagent_run(
                    child_session_id, status="completed", output=content.strip() or "(no answer)",
                    error="", steps=steps, tool_calls=tool_calls,
                    effect_fence_json=fence.to_json(),
                )
                return content.strip() or "(no answer)"
            last_error = "; ".join(errors)[:500]
            self.plans.update_subagent_run(
                child_session_id, status="interrupted" if attempt < auto_resume_retries else "failed",
                output=content, error=last_error, steps=steps, tool_calls=tool_calls,
                effect_fence_json=fence.to_json(),
            )
            if attempt < auto_resume_retries and not (self._auto_approve_var.get() is None and False):
                await asyncio.sleep(0.01)
                continue
        raise RuntimeError(last_error or "subagent failed")

    # -- scheduler -----------------------------------------------------------
    async def _scheduler_executor(self, task: Any) -> str:
        session_id = f"scheduled-{task.id}"
        content, errors = "", []
        async for ev in self.run_chat(session_id, task.prompt, approval_callback=None, agent_mode=True):
            if ev["type"] == "done":
                content = ev.get("content") or content
            elif ev["type"] == "error":
                errors.append(ev.get("message") or "error")
        if not content and errors:
            raise RuntimeError("; ".join(errors))
        return content or "(no output)"

    async def _deliver_scheduled_output(self, task: Any, record: dict[str, Any]) -> dict[str, Any]:
        channel = str(getattr(task, "delivery_channel", "") or "").strip().lower()
        target = str(getattr(task, "delivery_target", "") or "").strip()
        output = str(record.get("output") or "").strip()
        if not channel:
            return {"ok": True}
        if self.channels is None:
            return {"ok": False, "error": "channel layer is not available"}
        adapter = self.channels.get(channel)
        if adapter is None or not getattr(adapter, "available", False):
            return {"ok": False, "error": f"channel '{channel}' is not available"}
        try:
            if not bool(getattr(adapter, "enabled", False)):
                return {"ok": False, "error": f"channel '{channel}' is disabled"}
            if not output:
                output = "(no output)"
            result = await self.channels.send(channel, target, output)
            return {"ok": bool(result.get("ok", True)) if isinstance(result, dict) else True}
        except Exception as exc:
            msg = getattr(exc, "message", None) or type(exc).__name__
            return {"ok": False, "error": str(msg)[:300]}

    async def preview_natural_schedule(self, text: str, *, now: float | None = None) -> dict[str, Any]:
        from kai_scheduler.nl_schedule import parse_natural_schedule
        model_ref = self._model_ref(None)
        parsed = await parse_natural_schedule(text, router=self.router, model_ref=model_ref, now=now)
        if not parsed.get("ok"):
            return parsed
        preview_id = uuid.uuid4().hex
        item = {"id": preview_id, "created_at": time.time(), "text": str(text or ""), "task": parsed["task"],
                "explanation": parsed.get("explanation", "")}
        self._nl_schedule_previews = {k: v for k, v in self._nl_schedule_previews.items()
                                      if time.time() - float(v.get("created_at") or 0) < 900}
        if len(self._nl_schedule_previews) >= 50:
            oldest = min(self._nl_schedule_previews, key=lambda k: self._nl_schedule_previews[k]["created_at"])
            self._nl_schedule_previews.pop(oldest, None)
        self._nl_schedule_previews[preview_id] = item
        return {"ok": True, "preview_id": preview_id, "task": parsed["task"],
                "explanation": parsed.get("explanation", ""), "expires_in": 900}

    def confirm_natural_schedule(self, preview_id: str) -> dict[str, Any]:
        item = self._nl_schedule_previews.pop(str(preview_id or ""), None)
        if item is None:
            raise ValueError("schedule preview not found or expired")
        t = item.get("task") if isinstance(item.get("task"), dict) else {}
        task = self.scheduler_store.create_task(
            str(t.get("name") or "Task"), str(t.get("prompt") or ""),
            str(t.get("schedule_type") or "once"), str(t.get("schedule_expr") or ""),
            notify=bool(t.get("notify", True)),
            delivery_channel=str(t.get("delivery_channel") or ""),
            delivery_target=str(t.get("delivery_target") or ""),
            missed_policy=str(t.get("missed_policy") or "run_once"),
            missed_grace_seconds=int(t.get("missed_grace_seconds") or 60),
        )
        return task.to_dict()

    async def _on_scheduled_run(self, record: dict[str, Any]) -> None:
        for q in list(self.notify_queues):
            try:
                q.put_nowait({"type": "scheduled_run", "run": record})
            except Exception:
                pass

    # -- system --------------------------------------------------------------
    def system_info(self) -> dict[str, Any]:
        info = collect_system_info(str(self.workspace))
        info.update({
            "kai_version": KAI_VERSION,
            "data_dir": str(self.data_dir),
            "active_provider": self.router.active_provider,
            "active_model": self.router.active_model,
            "memory_stats": self.memory.stats(),
            "tools": len(self.tools.names()),
            "skills": len(self.skills.names()),
            "scheduler_running": self.scheduler.running,
            "bots": len(self.bots.list_bots()) if getattr(self, "bots", None) is not None else 0,
            "recovery_report": dict(self.recovery_report),
        })
        return info
