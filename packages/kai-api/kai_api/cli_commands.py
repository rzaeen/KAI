"""New KAI CLI commands backed by real local stores and settings.

All commands in this module are read-only unless explicitly documented
(``setup --model`` / interactive choice, ``config set``). They never start the
gateway, never fabricate values, and never print tokens or secrets.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import io
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from rich import box
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .cli_ui import (
    COMMAND_DESCRIPTIONS,
    KAI_VERSION,
    get_console,
    make_console,
    make_table,
    no_color_active,
    print_error,
    print_info,
    print_json,
    print_success,
    print_warning,
    status_mark,
)

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_GATEWAY_HOST = "127.0.0.1"
DEFAULT_GATEWAY_PORT = 8765
UPDATE_REPO = "rzaeen/KAI"
SENSITIVE_KEY_RE = re.compile(
    r"(?i)(?:^|[_.\- ])(api[_\-]?key|access[_\-]?key|token|secret|password|passwd|pwd|"
    r"authorization|cookie|credential|private[_\-]?key)(?:$|[_.\- ])"
)


# ── paths and read-only JSON/SQLite helpers ──────────────────────────────────
def _data_dir(args: Any) -> Path:
    from .container import resolve_data_dir
    return resolve_data_dir(getattr(args, "data_dir", None))


def _workspace(args: Any, data_dir: Path) -> Path:
    raw = getattr(args, "workspace", None)
    if raw:
        return Path(str(raw)).expanduser().resolve()
    return (data_dir / "workspace").resolve()


def _load_json_object(path: Path) -> dict[str, Any]:
    if not path.exists() or not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _read_settings_raw(data_dir: Path) -> dict[str, Any]:
    """Merge settings.json over defaults without creating or changing files."""
    from .container import DEFAULT_SETTINGS
    effective = copy.deepcopy(DEFAULT_SETTINGS)
    raw = _load_json_object(data_dir / "settings.json")
    for key, value in raw.items():
        effective[key] = value
    return effective


def _ro_connect(path: Path) -> sqlite3.Connection | None:
    if not path.exists() or not path.is_file():
        return None
    try:
        wal = path.with_name(path.name + "-wal")
        wal_active = wal.exists() and wal.stat().st_size > 0
        uri = path.resolve().as_uri() + ("?mode=ro" if wal_active else "?mode=ro&immutable=1")
        conn = sqlite3.connect(uri, uri=True, timeout=0.5)
        conn.row_factory = sqlite3.Row
        return conn
    except Exception:
        return None


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    try:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        return row is not None
    except Exception:
        return False


def _count(conn: sqlite3.Connection | None, table: str) -> int:
    if conn is None or not _table_exists(conn, table):
        return 0
    try:
        return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    except Exception:
        return 0


def _read_memory_counts(data_dir: Path) -> dict[str, int]:
    counts = {"sessions": 0, "messages": 0, "memories": 0, "summaries": 0, "bots": 0}
    conn = _ro_connect(data_dir / "kai.db")
    if conn is None:
        return counts
    try:
        for key, table in (
            ("sessions", "sessions"), ("messages", "messages"), ("memories", "memories"),
            ("summaries", "summaries"), ("bots", "bots"),
        ):
            counts[key] = _count(conn, table)
    finally:
        conn.close()
    return counts


def _read_plan_goal_counts(data_dir: Path) -> dict[str, int]:
    counts = {"plans": 0, "goals": 0}
    conn = _ro_connect(data_dir / "plans.db")
    if conn is None:
        return counts
    try:
        counts["plans"] = _count(conn, "plan_runs")
        counts["goals"] = _count(conn, "goal_runs")
    finally:
        conn.close()
    return counts


def _read_task_count(data_dir: Path) -> int:
    conn = _ro_connect(data_dir / "scheduler.db")
    if conn is None:
        return 0
    try:
        return _count(conn, "tasks")
    finally:
        conn.close()


def _read_providers_raw(data_dir: Path) -> dict[str, dict[str, Any]]:
    from kai_models.store import DEFAULT_PROVIDERS
    merged: dict[str, dict[str, Any]] = {}
    for pid, cfg in DEFAULT_PROVIDERS.items():
        merged[pid] = copy.deepcopy(cfg)
    raw = _load_json_object(data_dir / "providers.json")
    for pid, cfg in raw.items():
        if isinstance(cfg, dict):
            base = dict(merged.get(pid) or {})
            base.update(cfg)
            merged[pid] = base
    return merged


def _skills_count(data_dir: Path) -> dict[str, Any]:
    try:
        from kai_skills import SkillsRegistry
        from kai_skills.paths import builtin_skills_dir
        registry = SkillsRegistry(
            [builtin_skills_dir(), data_dir / "skills"],
            known_tools=None,
            revoked_path=data_dir / "revoked_skills.json",
            disabled_path=data_dir / "disabled_skills.json",
            lock_path=data_dir / "skills_lock.json",
        )
        names = registry.names()
        return {"count": len(names), "names": names, "errors": dict(registry.errors)}
    except Exception as exc:
        return {"count": 0, "names": [], "errors": {"registry": type(exc).__name__}}


def _mcp_summary(data_dir: Path) -> dict[str, Any]:
    try:
        from kai_tools.mcp import McpConfigStore
        store = McpConfigStore(data_dir)
        servers = store.all()
        enabled = [s for s in servers if s.get("enabled", True)]
        return {
            "configured": len(servers),
            "enabled": len(enabled),
            "ids": [str(s.get("id") or "") for s in servers],
            "error": store.load_error or None,
        }
    except Exception as exc:
        return {"configured": 0, "enabled": 0, "ids": [], "error": type(exc).__name__}


def _telegram_summary(data_dir: Path) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "id": "telegram",
        "name": "Telegram",
        "available": True,
        "configured": False,
        "enabled": False,
        "token_set": False,
        "last4": "",
        "running": "unknown",
        "allowed_users": 0,
        "allowed_chats": 0,
        "bots": 0,
        "errors": [],
        "status": "not_configured",
    }
    try:
        from kai_channels.store import ChannelConfigStore
        store = ChannelConfigStore(data_dir)
        cfg, errors = store.load()
        token = str(cfg.get("token") or "")
        token_set = bool(token)
        enabled = bool(cfg.get("enabled") and token_set)
        last4 = token[-4:] if len(token) >= 4 else ""
        selected = [b for b in cfg.get("bots") or [] if isinstance(b, dict)]
        summary.update({
            "configured": token_set,
            "enabled": enabled,
            "token_set": token_set,
            "last4": last4,
            "allowed_users": len(cfg.get("allowed_users") or []),
            "allowed_chats": len(cfg.get("allowed_chats") or []),
            "bots": 1 + len(selected),
            "errors": list(errors),
            "status": "configured" if token_set else "not_configured",
            "gateway_running": "unknown",
        })
    except Exception as exc:
        summary["errors"] = [type(exc).__name__]
    return summary


def _probe_ollama(data_dir: Path, *, timeout: float = 0.9) -> dict[str, Any]:
    providers = _read_providers_raw(data_dir)
    cfg = providers.get("ollama") or {}
    base_url = str(cfg.get("base_url") or DEFAULT_OLLAMA_URL).rstrip("/")
    result: dict[str, Any] = {
        "connected": False,
        "status": "disconnected",
        "url": base_url,
        "models": [],
        "model_count": 0,
        "error": None,
    }
    try:
        response = httpx.get(
            f"{base_url}/api/tags",
            timeout=httpx.Timeout(timeout, connect=min(0.35, timeout)),
            follow_redirects=False,
            trust_env=False,
            headers={"Accept": "application/json", "User-Agent": f"KAI/{KAI_VERSION}"},
        )
        if response.status_code >= 400:
            result["error"] = f"HTTP {response.status_code}"
            return result
        data = response.json()
        models: list[str] = []
        for item in (data.get("models") if isinstance(data, dict) else None) or []:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("model")
            if isinstance(name, str) and name and name not in models:
                models.append(name)
        result.update({
            "connected": True,
            "status": "connected",
            "models": models,
            "model_count": len(models),
        })
    except Exception as exc:
        message = str(exc) or ""
        # Keep error messages safe and short (no stack/URL credentials).
        if isinstance(exc, httpx.TimeoutException):
            result["error"] = "connection timed out"
        elif isinstance(exc, httpx.ConnectError):
            result["error"] = "connection refused or unreachable"
        elif isinstance(exc, httpx.HTTPError):
            result["error"] = type(exc).__name__
        else:
            result["error"] = type(exc).__name__
        result["status"] = "disconnected"
    return result


def _available_models(data_dir: Path, ollama: dict[str, Any]) -> list[dict[str, Any]]:
    providers = _read_providers_raw(data_dir)
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for pid, cfg in providers.items():
        if not isinstance(cfg, dict) or not bool(cfg.get("enabled", True)):
            continue
        if cfg.get("kind") == "ollama":
            ids = list(ollama.get("models") or [])
            if not ids and isinstance(cfg.get("models"), list):
                ids = [str(m) for m in cfg["models"] if isinstance(m, str)]
        else:
            ids = [str(m) for m in cfg.get("models") or [] if isinstance(m, str)]
        for mid in ids:
            if not mid or (pid, mid) in seen:
                continue
            seen.add((pid, mid))
            out.append({"provider": pid, "id": mid, "label": mid, "local": cfg.get("kind") == "ollama"})
    return out


def _active_model_info(settings: dict[str, Any], *, explicit_provider: bool = False) -> dict[str, Any]:
    provider = str(settings.get("active_provider") or "ollama")
    configured = str(settings.get("active_model") or "")
    # When settings.json has only the legacy "provider:model" value, split it.
    # When active_provider is stored explicitly, keep model tags like
    # "qwen2.5:3b" intact instead of mistaking the tag for a provider.
    if configured and not explicit_provider and ":" in configured:
        maybe_provider, maybe_model = configured.split(":", 1)
        if (maybe_provider and maybe_model
                and re.fullmatch(r"[A-Za-z0-9_-]+", maybe_provider)
                and re.fullmatch(r"[A-Za-z0-9._-]+", maybe_provider)):
            provider, configured = maybe_provider, maybe_model
    return {
        "provider": provider,
        "model": configured,
        "ref": f"{provider}:{configured}" if configured else "",
    }


# ── status ───────────────────────────────────────────────────────────────────
def collect_status(args: Any) -> dict[str, Any]:
    data_dir = _data_dir(args)
    workspace = _workspace(args, data_dir)
    raw_settings = _load_json_object(data_dir / "settings.json")
    settings = _read_settings_raw(data_dir)
    memory = _read_memory_counts(data_dir)
    plans = _read_plan_goal_counts(data_dir)
    skills = _skills_count(data_dir)
    mcp = _mcp_summary(data_dir)
    telegram = _telegram_summary(data_dir)
    ollama = _probe_ollama(data_dir)
    active = _active_model_info(settings, explicit_provider="active_provider" in raw_settings)
    tasks_count = _read_task_count(data_dir)
    counts = {
        "sessions": memory["sessions"],
        "messages": memory["messages"],
        "memories": memory["memories"],
        "skills": skills["count"],
        "bots": memory["bots"],
        "plans": plans["plans"],
        "goals": plans["goals"],
        "tasks": tasks_count,
        "mcp_servers": mcp["configured"],
    }
    return {
        "version": KAI_VERSION,
        "data_dir": str(data_dir),
        "workspace": str(workspace),
        "data_dir_exists": data_dir.exists(),
        "workspace_exists": workspace.exists(),
        "active_provider": active["provider"],
        "active_model": active["ref"] or active["model"],
        "active": active,
        "model": active["model"],
        "provider": active["provider"],
        "ollama": ollama,
        "ollama_connected": bool(ollama.get("connected")),
        "ollama_online": bool(ollama.get("connected")),
        "ollama_status": ollama.get("status"),
        "connections": [telegram],
        "telegram": telegram,
        "sessions": counts["sessions"],
        "messages": counts["messages"],
        "memories": counts["memories"],
        "skills": counts["skills"],
        "bots": counts["bots"],
        "plans": counts["plans"],
        "goals": counts["goals"],
        "tasks": counts["tasks"],
        "mcp_servers": counts["mcp_servers"],
        "counts": counts,
        "memory": {
            "sessions": memory["sessions"],
            "messages": memory["messages"],
            "memories": memory["memories"],
            "summaries": memory["summaries"],
        },
        "mcp": mcp,
        "skills_info": {"count": skills["count"], "errors": skills["errors"]},
        "checked_at": time.time(),
    }


def cmd_status(args: argparse.Namespace) -> int:
    try:
        data = collect_status(args)
    except Exception as exc:
        print_error(f"status: failed ({type(exc).__name__})", args)
        return 1
    if bool(getattr(args, "status_json", False)):
        print_json(data)
        return 0
    console = get_console(args)
    ollama = data["ollama"]
    telegram = data["telegram"]
    header = Text()
    header.append("KAI", style="kai.heading")
    header.append(f"  v{data['version']}", style="kai.accent")
    header.append("   ", style="kai.muted")
    header.append("لوحة الحالة · Status", style="kai.dim")
    console.print(Panel(header, border_style="kai.border", box=box.ROUNDED, padding=(0, 1)))
    console.print()

    console.print(Text("النظام · System", style="kai.heading"))
    console.print(Text("مسار البيانات · Data", style="kai.dim"))
    console.print(Text(data["data_dir"], style="kai.value"), soft_wrap=True)
    console.print(Text("مساحة العمل · Workspace", style="kai.dim"))
    console.print(Text(data["workspace"], style="kai.value"), soft_wrap=True)
    console.print()

    model_table = Table.grid(padding=(0, 1), expand=True)
    model_table.add_column(width=29, no_wrap=True)
    model_table.add_column(width=43, overflow="fold")
    active = data["active"]
    model_text = active["ref"] or "(none selected)"
    model_table.add_row(Text("النموذج النشط · Model", style="kai.dim"),
                        Text(model_text, style="kai.accent"))
    model_table.add_row(Text("Ollama", style="kai.dim"),
                        status_mark(bool(ollama.get("connected")), true_text="متصل", false_text="غير متصل"))
    model_table.add_row(Text("عنوان Ollama · URL", style="kai.dim"),
                        Text(str(ollama.get("url") or ""), style="kai.value"))
    if ollama.get("connected"):
        model_table.add_row(Text("نماذج محلية · Local models", style="kai.dim"),
                            Text(str(ollama.get("model_count", 0)), style="kai.value"))
    elif ollama.get("error"):
        model_table.add_row(Text("سبب التعذر · Reason", style="kai.dim"),
                            Text(str(ollama.get("error")), style="kai.warn"))
    model_table.add_row(Text("Telegram", style="kai.dim"),
                        status_mark(bool(telegram.get("configured")),
                                    true_text="مُهيأ (البوابة غير مفحوصة)",
                                    false_text="غير مُهيأ"))
    console.print(Text("النموذج والاتصال · Model & connectivity", style="kai.heading"))
    console.print(model_table)
    console.print()

    counts = data["counts"]
    data_table = Table.grid(padding=(0, 1), expand=True)
    data_table.add_column(width=29, no_wrap=True)
    data_table.add_column(width=43, overflow="fold")
    rows = (
        ("الجلسات · Sessions", counts["sessions"]),
        ("الرسائل · Messages", counts["messages"]),
        ("الذكريات · Memories", counts["memories"]),
        ("المهارات · Skills", counts["skills"]),
        ("البوتات · Bots", counts["bots"]),
        ("الخطط · Plans", counts["plans"]),
        ("الأهداف · Goals", counts["goals"]),
        ("المهام · Tasks", counts["tasks"]),
        ("خوادم MCP · MCP servers", counts["mcp_servers"]),
    )
    for label, value in rows:
        data_table.add_row(Text(label, style="kai.dim"), Text(str(value), style="kai.value"))
    console.print(Text("البيانات والتكاملات · Data & integrations", style="kai.heading"))
    console.print(data_table)
    return 0


# ── tools ────────────────────────────────────────────────────────────────────
def cmd_tools(args: argparse.Namespace) -> int:
    action = getattr(args, "tools_action", None) or "list"
    if action != "list":
        print_error(f"unknown tools action: {action}", args, hint="usage: kai tools [list]")
        return 2
    try:
        from kai_tools import create_default_registry
        from kai_agents import DelegateTaskTool, DelegationManager
        workspace = _workspace(args, _data_dir(args))
        registry = create_default_registry(str(workspace))
        try:
            registry.register(DelegateTaskTool(DelegationManager(lambda task, sid: None)))
        except Exception:
            pass
        tools = registry.describe()
        tools.sort(key=lambda item: str(item.get("name") or ""))
    except Exception as exc:
        print_error(f"tools: failed to load registry ({type(exc).__name__})", args)
        return 1
    if bool(getattr(args, "tools_json", False)):
        print_json({"tools": tools, "count": len(tools)})
        return 0
    console = get_console(args)
    console.print(Text("KAI CLI  ·  الأدوات المسجلة · Registered tools", style="kai.heading"))
    console.print(Text(f"عدد الأدوات · {len(tools)} tools", style="kai.dim"))
    console.print()
    table = make_table(headers=("الأداة · Tool", "الصلاحية · Perm", "الوصف · Description"),
                       box_style=box.SIMPLE_HEAD, expand=True)
    table.columns[0].width = 15
    table.columns[0].no_wrap = True
    table.columns[1].width = 18
    table.columns[1].no_wrap = True
    table.columns[2].width = 36
    table.columns[2].overflow = "fold"
    for item in tools:
        permission = str(item.get("permission") or "read")
        perm_style = "kai.warn" if permission == "execute" else "kai.accent"
        desc = str(item.get("description") or "").strip()
        table.add_row(
            Text(str(item.get("name") or ""), style="kai.cmd"),
            Text(permission, style=perm_style),
            Text(desc, style="kai.value"),
        )
    console.print(table)
    console.print(Text("الصلاحيات: read للقراءة، execute للتنفيذ مع موافقة. · read = read-only, execute = approval-gated.",
                      style="kai.dim"))
    return 0


# ── memory ───────────────────────────────────────────────────────────────────
def _open_memory_for_cli(args: Any):
    from kai_memory import MemoryStore
    data_dir = _data_dir(args)
    path = data_dir / "kai.db"
    if not path.exists() or not path.is_file():
        return None, data_dir
    return MemoryStore(path), data_dir


def _mask_string(value: str) -> str:
    try:
        from kai_memory import redact_secrets
        return redact_secrets(value)
    except Exception:
        return value


def cmd_retry(args: argparse.Namespace) -> int:
    from .container import AppContainer
    data_dir = _data_dir(args)
    workspace = _workspace(args, data_dir)
    session_id = str(getattr(args, "session", "") or "").strip()
    want_json = bool(getattr(args, "retry_json", False))
    if not session_id:
        msg = "--session is required"
        if want_json:
            print_json({"ok": False, "error": msg})
        else:
            print_error(f"retry: {msg}", args)
        return 2
    container = None
    try:
        container = AppContainer(data_dir, workspace, start_scheduler=False, recover_state="running_only")
        if not container.memory.get_session(session_id):
            raise ValueError("session not found")
        text = str(getattr(args, "text", "") or "").strip()
        if not text:
            latest = container.memory.latest_turn_receipt(session_id)
            if latest and str(latest.get("user_text") or "").strip():
                text = str(latest["user_text"]).strip()
        if not text:
            for msg in reversed(list(container.memory.get_messages(session_id) or [])):
                if getattr(msg, "role", "") == "user" and str(getattr(msg, "content", "") or "").strip():
                    text = str(msg.content).strip()
                    break
        if not text:
            raise ValueError("no previous user message to retry")
        result = asyncio.run(container.chat_once(session_id, text, retry=True,
                                                 model=getattr(args, "model", None)))
        if want_json:
            print_json({"ok": True, **result})
        else:
            print(str(result.get("content") or ""))
        return 0
    except Exception as exc:
        safe = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        if want_json:
            print_json({"ok": False, "error": safe})
        else:
            print_error(f"retry: {safe}", args)
        return 1
    finally:
        if container is not None:
            for closer in (lambda: container.plans.close(), container.bots.close, container.memory.close,
                           container.scheduler_store.close):
                try:
                    closer()
                except Exception:
                    pass
            if getattr(container, "_approval_leases", None) is not None:
                try:
                    container._approval_leases.close()
                except Exception:
                    pass


def cmd_rpc(args: argparse.Namespace) -> int:
    from .container import AppContainer
    from kai_agents.rpc_turn import run_rpc_turn
    data_dir = _data_dir(args)
    workspace = _workspace(args, data_dir)
    script_arg = str(getattr(args, "script", "") or "").strip()
    want_json = bool(getattr(args, "rpc_json", False))
    if not script_arg:
        msg = "script path is required"
        if want_json:
            print_json({"ok": False, "error": msg})
        else:
            print_error(f"rpc: {msg}", args)
        return 2
    raw_args = getattr(args, "rpc_args", None) or "{}"
    try:
        parsed_args = json.loads(raw_args)
        if not isinstance(parsed_args, dict):
            raise ValueError("arguments must be an object")
    except Exception:
        msg = "arguments must be a JSON object"
        if want_json:
            print_json({"ok": False, "error": msg})
        else:
            print_error(f"rpc: {msg}", args)
        return 2
    script = Path(script_arg).expanduser()
    base = (data_dir / "rpc_scripts").resolve()
    allow_dir = None
    if not script.is_absolute() and (base / script).is_file():
        script = base / script
        allow_dir = base
    container = None
    try:
        container = AppContainer(data_dir, workspace, start_scheduler=False, recover_state="running_only")
        result = asyncio.run(run_rpc_turn(
            script, parsed_args, container,
            allow_execute=bool(getattr(args, "allow_execute", False)),
            allowed_tools=list(getattr(args, "allowed_tools", []) or []) or None,
            timeout=float(getattr(args, "rpc_timeout", 30.0) or 30.0),
            allow_dir=allow_dir, workspace=str(workspace),
        ))
    except Exception as exc:
        result = {"ok": False, "error": f"rpc turn failed ({type(exc).__name__})", "tool_calls": []}
    finally:
        if container is not None:
            for closer in (lambda: container.plans.close(), container.bots.close, container.memory.close,
                           container.scheduler_store.close):
                try:
                    closer()
                except Exception:
                    pass
            if getattr(container, "_approval_leases", None) is not None:
                try:
                    container._approval_leases.close()
                except Exception:
                    pass
    if want_json:
        print_json(result)
    else:
        if result.get("ok"):
            out = result.get("result")
            if isinstance(out, str):
                print(out)
            else:
                print(json.dumps(out, ensure_ascii=False, default=str))
        else:
            print_error(f"rpc: {result.get('error') or 'failed'}", args)
    return 0 if result.get("ok") else 1


def cmd_instincts(args: argparse.Namespace) -> int:
    from .container import AppContainer
    data_dir = _data_dir(args); workspace = _workspace(args, data_dir)
    want_json = bool(getattr(args, "instincts_json", False))
    action = str(getattr(args, "instincts_action", None) or "list")
    container = None
    try:
        container = AppContainer(data_dir, workspace, start_scheduler=False, recover_state="running_only")
        if action == "list":
            status = getattr(args, "target", None) or None
            rows = container.memory.list_instincts(status)
            result = {"ok": True, "instincts": rows}
        elif action == "review":
            try:
                iid = int(getattr(args, "target", "") or 0)
            except (TypeError, ValueError):
                raise ValueError("instinct id is required")
            decision = str(getattr(args, "decision", None) or "active").lower()
            item = container.memory.review_instinct(iid, decision)
            if item is None:
                raise ValueError("instinct not found")
            result = {"ok": True, "instinct": item}
        else:
            raise ValueError("unknown instincts action")
    except Exception as exc:
        if want_json:
            print_json({"ok": False, "error": str(exc) or type(exc).__name__})
        else:
            print_error(f"instincts: {exc}", args)
        return 1
    finally:
        if container is not None:
            for closer in (lambda: container.plans.close(), container.bots.close, container.memory.close,
                           container.scheduler_store.close):
                try: closer()
                except Exception: pass
            if getattr(container, "_approval_leases", None) is not None:
                try: container._approval_leases.close()
                except Exception: pass
    if want_json:
        print_json(result)
    else:
        if action == "list":
            for i in result.get("instincts") or []:
                print(f"#{i.get('id')} [{i.get('status')}] {i.get('text')} · tags={','.join(i.get('tags') or [])}")
        else:
            print(f"instinct #{result['instinct']['id']} -> {result['instinct']['status']}")
    return 0


def cmd_bench(args: argparse.Namespace) -> int:
    from .container import AppContainer
    from .bench import run_bench
    data_dir = _data_dir(args); workspace = _workspace(args, data_dir)
    want_json = bool(getattr(args, "bench_json", False))
    mock = not bool(getattr(args, "live", False))
    container = None
    try:
        container = AppContainer(data_dir, workspace, start_scheduler=False, recover_state="running_only")
        result = asyncio.run(run_bench(container, suite=str(getattr(args, "suite", "local") or "local"),
                                       limit=getattr(args, "limit", None), mock=mock))
    except Exception as exc:
        if want_json:
            print_json({"ok": False, "error": str(exc) or type(exc).__name__})
        else:
            print_error(f"bench: {exc}", args)
        return 1
    finally:
        if container is not None:
            for closer in (lambda: container.plans.close(), container.bots.close, container.memory.close,
                           container.scheduler_store.close):
                try: closer()
                except Exception: pass
            if getattr(container, "_approval_leases", None) is not None:
                try: container._approval_leases.close()
                except Exception: pass
    if want_json:
        print_json(result)
    else:
        print(f"KAI bench [{result.get('suite')}] mode={result.get('model')} score={result.get('score')} ({result.get('passed')}/{result.get('total')}) {result.get('duration_ms')}ms")
        for r in result.get("results") or []:
            print(f"  [{'PASS' if r.get('passed') else 'FAIL'}] {r.get('id')} — {r.get('category')}")
        comp = result.get("comparison")
        if comp:
            print(f"prev={comp.get('previous_score')} delta={comp.get('delta')} regression={comp.get('regression')}")
    return 0


def cmd_plugins(args: argparse.Namespace) -> int:
    from .plugins import PluginError, PluginManager, PluginNotFound
    data_dir = _data_dir(args)
    manager = PluginManager(data_dir)
    action = str(getattr(args, "plugins_action", None) or "list").strip().lower()
    target = str(getattr(args, "target", None) or "").strip()
    want_json = bool(getattr(args, "plugins_json", False))
    try:
        if action == "list":
            result = {"ok": True, "plugins": manager.list_plugins()}
        elif action in ("enable", "disable"):
            if not target:
                raise PluginError("plugin id is required")
            info = manager.set_enabled(target, action == "enable")
            result = {"ok": True, "id": info.get("id"), "enabled": info.get("enabled"), "plugin": info}
        elif action == "install":
            if not target:
                raise PluginError("plugin path is required")
            info = manager.install(target, overwrite=bool(getattr(args, "overwrite", False)))
            result = {"ok": True, "installed": True, "plugin": info}
        elif action == "uninstall":
            if not target:
                raise PluginError("plugin id is required")
            manager.uninstall(target)
            result = {"ok": True, "deleted": True, "id": target}
        else:
            raise PluginError("unknown plugins action")
    except PluginNotFound as exc:
        if want_json:
            print_json({"ok": False, "error": str(exc)})
        else:
            print_error(f"plugins: {exc}", args)
        return 1
    except PluginError as exc:
        if want_json:
            print_json({"ok": False, "error": str(exc)})
        else:
            print_error(f"plugins: {exc}", args)
        return 1
    except Exception as exc:
        if want_json:
            print_json({"ok": False, "error": f"plugins operation failed ({type(exc).__name__})"})
        else:
            print_error(f"plugins: failed ({type(exc).__name__})", args)
        return 1
    if want_json:
        print_json(result)
        return 0
    console = get_console(args)
    if action == "list":
        console.print(Text("KAI CLI  ·  الإضافات · Plugins", style="kai.heading"))
        plugins = result.get("plugins") or []
        if not plugins:
            console.print(Text("لا توجد إضافات مثبتة · No plugins installed", style="kai.dim"))
        for item in plugins:
            state = "مفعّل" if item.get("enabled") else "معطّل"
            valid = "" if item.get("valid") else " · غير صالح: " + "; ".join(item.get("errors") or [])
            console.print(Text(f"{item.get('id')}  v{item.get('version') or '?'}  [{state}]{valid}", style="kai.value"))
    else:
        console.print(Text(f"تم · {action}: {target}", style="kai.ok"))
    return 0


def cmd_insights(args: argparse.Namespace) -> int:
    from .container import AppContainer
    try:
        days = int(getattr(args, "days", 7))
    except (TypeError, ValueError):
        days = 0
    if days not in (7, 30, 90):
        msg = "الأيام المدعومة 7 أو 30 أو 90 فقط"
        if bool(getattr(args, "insights_json", False)):
            print_json({"error": "days must be 7, 30 or 90"})
        else:
            print_error(msg + " · days must be 7, 30 or 90", args)
        return 2
    data_dir = _data_dir(args)
    workspace = _workspace(args, data_dir)
    container = None
    try:
        container = AppContainer(data_dir, workspace, start_scheduler=False, recover_state="running_only")
        from kai_memory.insights import compute_insights
        data = compute_insights(container.memory, days)
    except Exception as exc:
        if bool(getattr(args, "insights_json", False)):
            print_json({"error": f"insights failed ({type(exc).__name__})"})
        else:
            print_error(f"insights: failed ({type(exc).__name__})", args)
        return 1
    finally:
        if container is not None:
            for closer in (
                lambda: container.plans.close(), container.bots.close, container.memory.close,
                container.scheduler_store.close, lambda: container.approval_leases.close(),
            ):
                try:
                    closer()
                except Exception:
                    pass
    if bool(getattr(args, "insights_json", False)):
        print_json(data)
        return 0
    console = get_console(args)
    console.print(Text("KAI CLI  ·  التحليلات · Insights", style="kai.heading"))
    console.print(Text(f"آخر {data['days']} يوماً · last {data['days']} days", style="kai.dim"))
    console.print()
    totals = data.get("totals") or {}
    console.print(Text(
        f"runs={totals.get('runs', 0)}  tokens={totals.get('tokens', 0)}  "
        f"known_cost_usd=${float(totals.get('known_cost_usd', 0.0) or 0.0):.6f}  "
        f"unknown_cost_runs={totals.get('unknown_cost_runs', 0)}",
        style="kai.value",
    ))
    table = make_table(headers=("النموذج · Model", "تشغيلات · Runs", "رموز · Tokens", "تكلفة · Cost USD"))
    for item in data.get("by_model") or []:
        table.add_row(str(item.get("model") or ""), str(item.get("runs")), str(item.get("tokens")),
                      f"{float(item.get('cost_usd', 0.0) or 0.0):.6f}")
    console.print(table)
    return 0


def cmd_memory(args: argparse.Namespace) -> int:
    action = getattr(args, "memory_action", None) or "stats"
    want_json = bool(getattr(args, "memory_json", False))
    store = None
    if action in ("reflect", "backfill"):
        from .container import AppContainer
        data_dir = _data_dir(args)
        workspace = _workspace(args, data_dir)
        container = None
        try:
            container = AppContainer(data_dir, workspace, start_scheduler=False, recover_state="running_only")
            if action == "backfill":
                result = asyncio.run(asyncio.to_thread(container.memory.backfill_memory_embeddings,
                                                       limit=int(getattr(args, "limit", 50) or 50)))
            else:
                from .memory_intel import reflect_memories
                result = asyncio.run(reflect_memories(container))
            if want_json:
                print_json(result)
            else:
                console = get_console(args)
                if action == "backfill":
                    console.print(Text(f"backfill embeddings: model={result.get('model')} embedded={result.get('embedded')} failed={result.get('failed')}", style="kai.value"))
                else:
                    console.print(Text(f"reflect: created={result.get('count', 0)} skipped={result.get('skipped', 0)}", style="kai.value"))
                    for r in result.get("created") or []:
                        console.print(Text(f"#{r.get('id')} [{r.get('decision')}] {str(r.get('candidate') or '')[:100]}", style="kai.silver"))
            return 0
        except Exception as exc:
            if want_json:
                print_json({"ok": False, "error": str(exc) or type(exc).__name__})
            else:
                print_error(f"memory {action}: {exc}", args)
            return 1
        finally:
            if container is not None:
                for closer in (lambda: container.plans.close(), container.bots.close, container.memory.close,
                               container.scheduler_store.close):
                    try: closer()
                    except Exception: pass
                if getattr(container, "_approval_leases", None) is not None:
                    try: container._approval_leases.close()
                    except Exception: pass
    try:
        store, data_dir = _open_memory_for_cli(args)
        if action == "stats":
            if store is None:
                stats = {"sessions": 0, "messages": 0, "memories": 0, "summaries": 0}
                summary = {"total_active": 0, "pending_reviews": 0, "refused_reviews": 0,
                           "by_kind": {}, "by_scope": {}, "most_used": [], "recently_used": [],
                           "unused_count": 0}
            else:
                stats = store.stats()
                summary = store.memory_summary()
            if want_json:
                print_json({
                    "stats": stats, "summary": summary, **stats,
                    "total_active": summary.get("total_active", 0),
                    "pending_reviews": summary.get("pending_reviews", 0),
                    "refused_reviews": summary.get("refused_reviews", 0),
                    "unused_count": summary.get("unused_count", 0),
                })
            else:
                console = get_console(args)
                console.print(Text("KAI CLI  ·  إحصاءات الذاكرة · Memory stats", style="kai.heading"))
                console.print(Text(f"مسار البيانات · {data_dir}", style="kai.dim"))
                console.print()
                table = Table.grid(padding=(0, 1), expand=True)
                table.add_column(width=27, no_wrap=True)
                table.add_column(width=47, overflow="fold")
                for key, label in (
                    ("sessions", "الجلسات · Sessions"), ("messages", "الرسائل · Messages"),
                    ("memories", "الذكريات · Memories"),
                    ("summaries", "الملخصات · Summaries"),
                ):
                    table.add_row(Text(label, style="kai.dim"), Text(str(stats.get(key, 0)), style="kai.value"))
                for key, label in (
                    ("total_active", "إجمالي النشط · Active"),
                    ("pending_reviews", "معلقة · Pending"),
                    ("refused_reviews", "مرفوضة · Refused"),
                    ("unused_count", "غير مستخدمة · Unused"),
                ):
                    table.add_row(Text(label, style="kai.dim"), Text(str(summary.get(key, 0)), style="kai.value"))
                console.print(table)
            return 0
        if action == "search":
            query = str(getattr(args, "query", None) or "").strip()
            if not query:
                print_error("memory search: query is required", args, hint="usage: kai memory search <query>")
                return 2
            limit = max(1, min(50, int(getattr(args, "limit", 20) or 20)))
            results = store.search_memories(
                query, limit=limit,
                kind=getattr(args, "kind", None) or None,
                scope=getattr(args, "scope", None) or None,
            ) if store is not None else []
            if want_json:
                print_json({"query": query, "results": results, "count": len(results)})
            else:
                console = get_console(args)
                console.print(Text(f"KAI CLI  ·  بحث الذاكرة · Memory search", style="kai.heading"))
                console.print(Text(f"الاستعلام · {query}   النتائج · {len(results)}", style="kai.dim"))
                console.print()
                if not results:
                    print_warning("لا نتائج مطابقة · No matching memories", args)
                    return 0
                table = make_table(headers=("ID", "النوع · Kind", "النطاق · Scope", "المحتوى · Content"))
                table.columns[0].width = 5
                table.columns[1].width = 13
                table.columns[2].width = 11
                table.columns[3].overflow = "fold"
                for item in results:
                    table.add_row(
                        Text(str(item.get("id") or ""), style="kai.accent"),
                        Text(str(item.get("kind") or "fact"), style="kai.value"),
                        Text(str(item.get("scope") or "global"), style="kai.dim"),
                        Text(str(item.get("content") or ""), style="kai.value"),
                    )
                console.print(table)
            return 0
        if action == "list":
            scope = getattr(args, "scope", None) or None
            kind = getattr(args, "kind", None) or None
            limit = max(1, min(50, int(getattr(args, "limit", 20) or 20)))
            memories = store.list_memories(kind=kind, scope=scope) if store is not None else []
            memories = memories[:limit]
            if want_json:
                print_json({"memories": memories, "count": len(memories)})
            else:
                console = get_console(args)
                console.print(Text("KAI CLI  ·  قائمة الذاكرة · Memory list", style="kai.heading"))
                console.print(Text(f"العدد المعروض · {len(memories)}", style="kai.dim"))
                console.print()
                if not memories:
                    print_warning("لا توجد ذكريات محفوظة · No memories stored yet", args)
                    return 0
                table = make_table(headers=("ID", "النوع · Kind", "النطاق · Scope", "المحتوى · Content"))
                table.columns[0].width = 5
                table.columns[1].width = 13
                table.columns[2].width = 11
                table.columns[3].overflow = "fold"
                for item in memories:
                    table.add_row(
                        Text(str(item.get("id") or ""), style="kai.accent"),
                        Text(str(item.get("kind") or "fact"), style="kai.value"),
                        Text(str(item.get("scope") or "global"), style="kai.dim"),
                        Text(str(item.get("content") or ""), style="kai.value"),
                    )
                console.print(table)
            return 0
        print_error(f"unknown memory action: {action}", args,
                    hint="usage: kai memory stats|search <query>|list [--json]")
        return 2
    except Exception as exc:
        message = getattr(exc, "message", None) or str(exc) or type(exc).__name__
        print_error(f"memory: {message}", args)
        return 1
    finally:
        if store is not None:
            try:
                store.close()
            except Exception:
                pass


# ── tasks / schedule ─────────────────────────────────────────────────────────
def _scheduler_tasks(args: Any) -> list[dict[str, Any]]:
    from kai_scheduler import SchedulerStore
    data_dir = _data_dir(args)
    path = data_dir / "scheduler.db"
    if not path.exists() or not path.is_file():
        return []
    store = SchedulerStore(path)
    try:
        return [task.to_dict() for task in store.list_tasks()]
    finally:
        store.close()


def _fmt_ts(value: Any) -> str:
    try:
        ts = float(value)
    except (TypeError, ValueError, OverflowError):
        return "—"
    if ts <= 0:
        return "—"
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
    except Exception:
        return "—"


def _cmd_tasks_like(args: argparse.Namespace, *, label: str) -> int:
    try:
        tasks = _scheduler_tasks(args)
    except Exception as exc:
        print_error(f"tasks: failed to read scheduler ({type(exc).__name__})", args)
        return 1
    if bool(getattr(args, "tasks_json", False)):
        print_json({"tasks": tasks, "schedules": tasks, "count": len(tasks)})
        return 0
    console = get_console(args)
    console.print(Text(f"KAI CLI  ·  {label}", style="kai.heading"))
    console.print(Text(f"المهام المجدولة الحقيقية · {len(tasks)} task(s)", style="kai.dim"))
    console.print()
    if not tasks:
        console.print(Text("لا توجد مهام مجدولة محفوظة بعد. · No scheduled tasks saved yet.", style="kai.dim"))
        return 0
    table = make_table(headers=("ID", "المهمة · Task", "الجدولة · Schedule", "الحالة · Status",
                                "التشغيل القادم · Next run"))
    table.columns[0].width = 4
    table.columns[1].width = 18
    table.columns[2].width = 14
    table.columns[3].width = 10
    table.columns[4].width = 17
    for task in tasks:
        schedule = f"{task.get('schedule_type')} {task.get('schedule_expr') or ''}".strip()
        status_style = "kai.ok" if task.get("status") == "active" else "kai.dim"
        table.add_row(
            Text(str(task.get("id") or ""), style="kai.accent"),
            Text(str(task.get("name") or ""), style="kai.value"),
            Text(schedule, style="kai.dim"),
            Text(str(task.get("status") or ""), style=status_style),
            Text(_fmt_ts(task.get("next_run_at")), style="kai.dim"),
        )
    console.print(table)
    return 0


def cmd_tasks(args: argparse.Namespace) -> int:
    action = getattr(args, "tasks_action", None) or "list"
    if action != "list":
        print_error(f"unknown tasks action: {action}", args, hint="usage: kai tasks [list]")
        return 2
    return _cmd_tasks_like(args, label="المهام · Tasks")


def cmd_schedule(args: argparse.Namespace) -> int:
    action = getattr(args, "schedule_action", None) or "list"
    if action != "list":
        print_error(f"unknown schedule action: {action}", args, hint="usage: kai schedule [list]")
        return 2
    return _cmd_tasks_like(args, label="الجدولة · Schedule")


# ── connections ──────────────────────────────────────────────────────────────
def collect_connections(args: Any) -> dict[str, Any]:
    data_dir = _data_dir(args)
    telegram = _telegram_summary(data_dir)
    connections = [telegram]
    try:
        from kai_channels.registry import PLANNED_CHANNELS
        for cid, name, description in PLANNED_CHANNELS:
            connections.append({
                "id": cid, "name": name, "available": False, "configured": False,
                "enabled": False, "status": "not_available", "description": description,
            })
    except Exception:
        pass
    return {"connections": connections, "count": len(connections), "telegram": telegram,
            "data_dir": str(data_dir)}


def cmd_connections(args: argparse.Namespace) -> int:
    action = getattr(args, "connections_action", None) or "status"
    if action != "status":
        print_error(f"unknown connections action: {action}", args, hint="usage: kai connections [status]")
        return 2
    try:
        payload = collect_connections(args)
    except Exception as exc:
        print_error(f"connections: failed ({type(exc).__name__})", args)
        return 1
    # Drop any non-serialisable/unexpected fields defensively; no token fields exist.
    if bool(getattr(args, "connections_json", False)):
        print_json(payload)
        return 0
    console = get_console(args)
    console.print(Text("KAI CLI  ·  الاتصالات · Connections", style="kai.heading"))
    console.print(Text("الحالة المقروءة من الإعدادات المحلية (لا تعني أن البوابة تعمل).",
                       style="kai.dim"))
    console.print()
    table = make_table(headers=("القناة · Channel", "متاحة · On", "الحالة · Status",
                                "التفاصيل · Details"))
    table.columns[0].width = 17
    table.columns[1].width = 6
    table.columns[2].width = 25
    table.columns[3].width = 20
    table.columns[3].overflow = "fold"
    for item in payload["connections"]:
        available = bool(item.get("available"))
        if available:
            configured = bool(item.get("configured"))
            status_text = "● مُهيأ" if configured else "○ غير مُهيأ"
            style = "kai.ok" if configured else "kai.dim"
            if configured and item.get("last4"):
                details = f"token_set=yes · last4={item.get('last4')} · users={item.get('allowed_users')} · chats={item.get('allowed_chats')} · bots={item.get('bots')}"
            else:
                details = f"token_set={'yes' if item.get('token_set') else 'no'}"
            if item.get("errors"):
                details += " · errors: " + "; ".join(str(e) for e in item["errors"])
        else:
            status_text = "○ قادمة · not available"
            style = "kai.dim"
            details = str(item.get("description") or "")
        table.add_row(
            Text(str(item.get("name") or item.get("id") or ""), style="kai.cmd"),
            Text("yes" if available else "no", style="kai.accent" if available else "kai.muted"),
            Text(status_text, style=style),
            Text(details, style="kai.value"),
        )
    console.print(table)
    return 0


# ── gateway ──────────────────────────────────────────────────────────────────
def collect_gateway(args: Any) -> dict[str, Any]:
    data_dir = _data_dir(args)
    settings = _read_settings_raw(data_dir)
    host = str(
        os.environ.get("KAI_GATEWAY_HOST")
        or settings.get("gateway_host")
        or settings.get("host")
        or DEFAULT_GATEWAY_HOST
    )
    try:
        port = int(
            os.environ.get("KAI_GATEWAY_PORT")
            or settings.get("gateway_port")
            or settings.get("port")
            or DEFAULT_GATEWAY_PORT
        )
    except (TypeError, ValueError):
        port = DEFAULT_GATEWAY_PORT
    url_host = host
    if url_host in ("0.0.0.0", "::"):
        url_host = "127.0.0.1"
    url = f"http://{url_host}:{port}"
    result: dict[str, Any] = {
        "url": url,
        "host": host,
        "port": port,
        "running": False,
        "status": "not_running",
        "version": None,
        "detail": "gateway status cannot be determined without a running service",
    }
    try:
        resp = httpx.get(
            f"{url}/api/health",
            timeout=httpx.Timeout(0.8, connect=0.3),
            follow_redirects=False,
            trust_env=False,
            headers={"Accept": "application/json", "User-Agent": f"KAI/{KAI_VERSION}"},
        )
        if resp.status_code == 200:
            body = resp.json()
            if isinstance(body, dict) and body.get("name") == "KAI":
                result.update({
                    "running": True,
                    "status": "running",
                    "version": body.get("version"),
                    "detail": "gateway responded to /api/health",
                })
            else:
                result["detail"] = "service at this address is not KAI"
        else:
            result["detail"] = f"health endpoint returned HTTP {resp.status_code}"
    except httpx.TimeoutException:
        result["detail"] = "gateway not running (health check timed out)"
    except httpx.ConnectError:
        result["detail"] = "gateway not running (connection refused)"
    except Exception as exc:
        result["detail"] = f"gateway not reachable ({type(exc).__name__})"
    return result


def cmd_gateway(args: argparse.Namespace) -> int:
    action = getattr(args, "gateway_action", None) or "status"
    if action != "status":
        print_error(f"unknown gateway action: {action}", args, hint="usage: kai gateway [status]")
        return 2
    payload = collect_gateway(args)
    if bool(getattr(args, "gateway_json", False)):
        print_json({"gateway": payload, **payload})
        return 0
    console = get_console(args)
    console.print(Text("KAI CLI  ·  البوابة · Gateway", style="kai.heading"))
    console.print()
    table = Table.grid(padding=(0, 1), expand=True)
    table.add_column(width=30, no_wrap=True)
    table.add_column(width=44, overflow="fold")
    table.add_row(Text("العنوان · URL", style="kai.dim"), Text(payload["url"], style="kai.accent"))
    table.add_row(Text("المضيف والمنفذ · Host:Port", style="kai.dim"),
                  Text(f"{payload['host']}:{payload['port']}", style="kai.value"))
    table.add_row(Text("الحالة · Status", style="kai.dim"),
                  status_mark(bool(payload["running"]), true_text="يعمل · running", false_text="لا يعمل · not running"))
    if payload.get("version"):
        table.add_row(Text("الإصدار · Version", style="kai.dim"), Text(str(payload["version"]), style="kai.value"))
    table.add_row(Text("التفاصيل · Detail", style="kai.dim"), Text(str(payload.get("detail") or ""), style="kai.dim"))
    console.print(table)
    if not payload["running"]:
        console.print()
        console.print(Text("شغّل البوابة عبر: kai serve    ·    Start it with: kai serve", style="kai.dim"))
    return 0


# ── config ───────────────────────────────────────────────────────────────────
def _sensitive_key(key: str) -> bool:
    return bool(SENSITIVE_KEY_RE.search(str(key or "")))


def _mask_payload(value: Any, key: str | None = None) -> Any:
    if key is not None and _sensitive_key(key):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {str(k): _mask_payload(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask_payload(v, None) for v in value]
    if isinstance(value, str):
        return _mask_string(value)
    return value


def _parse_json_value(raw: str, expected: type, key: str) -> Any:
    text = str(raw).strip()
    try:
        value = json.loads(text)
    except Exception:
        raise ValueError(f"{key} must be valid JSON") from None
    if not isinstance(value, expected):
        raise ValueError(f"{key} must be a JSON {expected.__name__}")
    return value


def _coerce_setting(key: str, raw: Any) -> Any:
    """Strict CLI validation for editable settings before saving."""
    from .container import (
        ACCENTS, EDITABLE_SETTINGS, FONT_SCALES, SIDEBAR_DENSITIES, THEMES,
    )
    if key not in EDITABLE_SETTINGS:
        raise KeyError(key)
    text = str(raw).strip() if not isinstance(raw, (list, dict)) else raw

    def as_bool(value: Any) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in ("1", "true", "yes", "on"):
                return True
            if lowered in ("0", "false", "no", "off"):
                return False
        raise ValueError(f"{key} must be a boolean (true/false)")

    def as_int(value: Any, minimum: int, maximum: int | None = None) -> int:
        if isinstance(value, bool):
            raise ValueError(f"{key} must be an integer")
        try:
            number = int(str(value).strip())
        except (TypeError, ValueError):
            raise ValueError(f"{key} must be an integer") from None
        if number < minimum or (maximum is not None and number > maximum):
            if maximum is not None:
                raise ValueError(f"{key} must be between {minimum} and {maximum}")
            raise ValueError(f"{key} must be >= {minimum}")
        return number

    def as_float(value: Any, minimum: float, maximum: float | None = None) -> float:
        if isinstance(value, bool):
            raise ValueError(f"{key} must be a number")
        try:
            number = float(str(value).strip())
        except (TypeError, ValueError):
            raise ValueError(f"{key} must be a number") from None
        if number != number or number in (float("inf"), float("-inf")):
            raise ValueError(f"{key} must be a finite number")
        if number < minimum or (maximum is not None and number > maximum):
            if maximum is not None:
                raise ValueError(f"{key} must be between {minimum} and {maximum}")
            raise ValueError(f"{key} must be >= {minimum}")
        return number

    if key == "language":
        value = str(text).strip().lower()
        if value not in ("ar", "en"):
            raise ValueError("language must be ar or en")
        return value
    if key == "theme":
        value = str(text).strip().lower()
        if value not in THEMES:
            raise ValueError("theme must be one of: " + ", ".join(THEMES))
        return value
    if key == "accent":
        value = str(text).strip().lower()
        if value not in ACCENTS:
            raise ValueError("accent must be one of: " + ", ".join(ACCENTS))
        return value
    if key == "font_scale":
        value = str(text).strip().lower()
        if value not in FONT_SCALES:
            raise ValueError("font_scale must be one of: " + ", ".join(FONT_SCALES))
        return value
    if key == "sidebar_density":
        value = str(text).strip().lower()
        if value not in SIDEBAR_DENSITIES:
            raise ValueError("sidebar_density must be one of: " + ", ".join(SIDEBAR_DENSITIES))
        return value
    if key in ("reduce_motion", "skills_auto_route", "routing_enabled", "http_allow_private"):
        return as_bool(text)
    if key in ("max_steps", "max_tool_calls", "max_tokens", "max_output_tokens", "max_context_tokens"):
        return as_int(text, 1)
    if key == "max_seconds":
        return as_float(text, 1.0, 86400.0)
    if key == "temperature":
        return as_float(text, 0.0, 2.0)
    if key == "memory_recall_tokens":
        return as_int(text, 100, 4000)
    if key == "revoked_skills_file":
        value = str(text).strip()
        if len(value) > 1024:
            raise ValueError("revoked_skills_file is too long (max 1024 characters)")
        return value
    if key == "auto_approve":
        if isinstance(text, str):
            if not text:
                items = []
            elif text.startswith("["):
                items = _parse_json_value(text, list, key)
            else:
                items = [part.strip() for part in text.split(",") if part.strip()]
        elif isinstance(text, list):
            items = text
        else:
            raise ValueError("auto_approve must be a list")
        allowed = {"write", "execute"}
        out: list[str] = []
        for item in items:
            if not isinstance(item, str) or item not in allowed:
                raise ValueError("auto_approve values must be 'write' or 'execute'")
            if item not in out:
                out.append(item)
        return out
    if key == "allowed_roots":
        if isinstance(text, str):
            if not text:
                items = []
            elif text.startswith("["):
                items = _parse_json_value(text, list, key)
            else:
                items = [part.strip() for part in text.split(",") if part.strip()]
        elif isinstance(text, list):
            items = text
        else:
            raise ValueError("allowed_roots must be a list of paths")
        if any(not isinstance(item, str) or not item.strip() for item in items):
            raise ValueError("allowed_roots must contain non-empty path strings")
        return [item.strip() for item in items]
    if key == "routing_chains":
        parsed = text if isinstance(text, dict) else _parse_json_value(str(text), dict, key)
        from kai_core import validate_routing_chains
        normalized = validate_routing_chains(parsed)
        if normalized is None:
            raise ValueError("routing_chains must map task classes to provider:model lists")
        return normalized
    if key == "model_prices":
        parsed = text if isinstance(text, dict) else _parse_json_value(str(text), dict, key)
        from kai_core.pricing import validate_model_prices
        normalized = validate_model_prices(parsed)
        if normalized is None:
            raise ValueError("model_prices must map model names to valid non-negative input/output prices")
        return normalized
    if key in ("context_compression", "subagent_auto_resume", "learning_loop_enabled",
               "memory_nudges", "session_summaries", "prompt_cache", "browser_screenshots",
               "memory_hybrid_search", "memory_reflect_enabled", "memory_graph_enabled",
               "memory_blocks_enabled", "instincts_enabled"):
        return as_bool(text)
    if key == "context_compression_ratio":
        return as_float(text, 0.3, 0.8)
    if key == "context_keep_recent":
        return as_int(text, 2, 20)
    if key == "memory_nudge_interval":
        return as_int(text, 60, 604800)
    if key == "terminal_backend":
        value = str(text).strip().lower()
        if value not in ("local", "docker", "ssh", "modal", "daytona", "vercel", "plugin"):
            raise ValueError("terminal_backend must be one of: local, docker, ssh, modal, daytona, vercel, plugin")
        return value
    if key in ("model_fallback", "subagent_profiles", "user_profile_provider", "media_providers"):
        if key == "model_fallback":
            parsed = text if isinstance(text, list) else _parse_json_value(str(text), list, key)
        else:
            parsed = text if isinstance(text, dict) else _parse_json_value(str(text), dict, key)
        from kai_core.feature_settings import validate_learning_settings
        normalized = validate_learning_settings({key: parsed})
        if key not in normalized:
            raise ValueError(f"{key} has an invalid value")
        return normalized[key]
    raise ValueError(f"setting '{key}' cannot be edited from the CLI")


def _effective_settings_masked(data_dir: Path) -> dict[str, Any]:
    settings = _read_settings_raw(data_dir)
    return _mask_payload(settings)


def cmd_config(args: argparse.Namespace) -> int:
    from .container import EDITABLE_SETTINGS
    data_dir = _data_dir(args)
    action = getattr(args, "config_action", None) or "show"
    want_json = bool(getattr(args, "config_json", False))
    settings = _read_settings_raw(data_dir)
    masked = _mask_payload(settings)
    try:
        if action == "show":
            if want_json:
                print_json({
                    "settings": masked,
                    "path": str(data_dir / "settings.json"),
                    "editable": sorted(EDITABLE_SETTINGS),
                })
            else:
                console = get_console(args)
                console.print(Text("KAI CLI  ·  الإعدادات · Settings", style="kai.heading"))
                console.print(Text(f"الملف · {data_dir / 'settings.json'}", style="kai.dim"))
                console.print()
                table = make_table(headers=("المفتاح · Key", "القيمة · Value", "تعديل · Edit"))
                table.columns[0].width = 25
                table.columns[1].width = 35
                table.columns[1].overflow = "fold"
                table.columns[2].width = 12
                for key in sorted(settings, key=lambda k: (k not in EDITABLE_SETTINGS, str(k))):
                    value = masked.get(key)
                    if isinstance(value, (dict, list)):
                        display = json.dumps(value, ensure_ascii=False, default=str)
                    elif isinstance(value, bool):
                        display = "true" if value else "false"
                    else:
                        display = "" if value is None else str(value)
                    table.add_row(
                        Text(str(key), style="kai.cmd"),
                        Text(display, style="kai.value"),
                        Text("yes" if key in EDITABLE_SETTINGS else "no",
                             style="kai.accent" if key in EDITABLE_SETTINGS else "kai.muted"),
                    )
                console.print(table)
            return 0
        if action == "get":
            key = str(getattr(args, "key", "") or "").strip()
            if not key:
                print_error("config get: key is required", args, hint="usage: kai config get <key>")
                return 2
            if key not in settings:
                print_error(f"config: unknown setting '{key}'", args)
                return 1
            value = masked.get(key)
            if want_json:
                print_json({"key": key, "value": value, "editable": key in EDITABLE_SETTINGS})
            else:
                if isinstance(value, (dict, list)):
                    display = json.dumps(value, ensure_ascii=False, default=str)
                elif isinstance(value, bool):
                    display = "true" if value else "false"
                else:
                    display = "" if value is None else str(value)
                print(display)
            return 0
        if action == "set":
            key = str(getattr(args, "key", "") or "").strip()
            raw_value = getattr(args, "value", None)
            if not key:
                print_error("config set: key is required", args, hint="usage: kai config set <key> <value>")
                return 2
            if raw_value is None:
                print_error("config set: value is required", args, hint="usage: kai config set <key> <value>")
                return 2
            if key not in EDITABLE_SETTINGS:
                print_error(f"config: setting '{key}' is read-only or unknown and cannot be edited", args,
                            hint="Editable keys: " + ", ".join(sorted(EDITABLE_SETTINGS)))
                return 1
            try:
                coerced = _coerce_setting(key, raw_value)
            except KeyError:
                print_error(f"config: setting '{key}' cannot be edited", args)
                return 1
            except ValueError as exc:
                print_error(f"config: {exc}", args)
                return 1
            from .container import AppContainer
            container = AppContainer(
                data_dir=data_dir, workspace=_workspace(args, data_dir),
                start_scheduler=False, start_channels=False, recover_state=False,
            )
            try:
                updated = container.update_settings({key: coerced})
                new_value = updated.get(key)
            finally:
                try:
                    container.plans.close()
                except Exception:
                    pass
                try:
                    container.bots.close()
                except Exception:
                    pass
                try:
                    container.memory.close()
                except Exception:
                    pass
                try:
                    container.scheduler_store.close()
                except Exception:
                    pass
            shown = _mask_payload(new_value, key)
            if want_json:
                print_json({
                    "ok": True,
                    "key": key,
                    "value": shown,
                    "settings": _effective_settings_masked(data_dir),
                })
            else:
                if isinstance(shown, (dict, list)):
                    display = json.dumps(shown, ensure_ascii=False, default=str)
                elif isinstance(shown, bool):
                    display = "true" if shown else "false"
                else:
                    display = "" if shown is None else str(shown)
                print_success(f"تم حفظ الإعداد · Setting saved: {key} = {display}", args)
            return 0
        print_error(f"unknown config action: {action}", args,
                    hint="usage: kai config [show|get <key>|set <key> <value>] [--json]")
        return 2
    except Exception as exc:
        message = getattr(exc, "message", None) or str(exc) or type(exc).__name__
        print_error(f"config: {message}", args)
        return 1


# ── logs ─────────────────────────────────────────────────────────────────────
def _find_log_files(data_dir: Path) -> list[Path]:
    explicit = os.environ.get("KAI_LOG_FILE")
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    candidates.extend([
        data_dir / "logs" / "kai.log",
        data_dir / "kai.log",
        data_dir / "logs" / "server.log",
    ])
    files: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        if path.is_file():
            key = str(path.resolve())
            if key not in seen:
                seen.add(key)
                files.append(path)
    logs_dir = data_dir / "logs"
    if logs_dir.is_dir():
        try:
            for path in sorted(logs_dir.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True):
                if path.is_file():
                    key = str(path.resolve())
                    if key not in seen:
                        seen.add(key)
                        files.append(path)
        except Exception:
            pass
    if not files:
        try:
            for path in sorted(data_dir.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True):
                if path.is_file():
                    key = str(path.resolve())
                    if key not in seen:
                        seen.add(key)
                        files.append(path)
        except Exception:
            pass
    return files


def _tail_lines(path: Path, lines: int, max_bytes: int = 512 * 1024) -> list[str]:
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        start = max(0, size - max_bytes)
        handle.seek(start)
        raw = handle.read()
    text = raw.decode("utf-8", errors="replace")
    if start > 0:
        # Drop the first partial line after seeking into the middle of the file.
        parts = text.splitlines()
        if len(parts) > 1:
            parts = parts[1:]
    else:
        parts = text.splitlines()
    return parts[-max(1, lines):]


def cmd_logs(args: argparse.Namespace) -> int:
    data_dir = _data_dir(args)
    try:
        lines = max(1, min(500, int(getattr(args, "lines", 50) or 50)))
    except (TypeError, ValueError):
        lines = 50
    files = _find_log_files(data_dir)
    searched = [str(data_dir / "logs" / "kai.log"), str(data_dir / "kai.log")]
    if not files:
        payload = {
            "available": False,
            "path": None,
            "lines": [],
            "count": 0,
            "message": "disk logging is not enabled or no log file was found",
            "searched": searched,
        }
        if bool(getattr(args, "logs_json", False)):
            print_json(payload)
        else:
            print_warning("لا يوجد ملف سجل على القرص · No log file found", args,
                          detail="التسجيل على القرص غير مفعّل حالياً أو لم يُنشأ ملف بعد. · Disk logging is not enabled yet.")
        return 0
    # Choose the most recently modified matching log file.
    path = sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)[0]
    try:
        tail = _tail_lines(path, lines)
    except Exception as exc:
        print_error(f"logs: cannot read log file ({type(exc).__name__})", args)
        return 1
    payload = {"available": True, "path": str(path), "lines": tail, "count": len(tail)}
    if bool(getattr(args, "logs_json", False)):
        print_json(payload)
        return 0
    console = get_console(args)
    console.print(Text("KAI CLI  ·  السجلات · Logs", style="kai.heading"))
    console.print(Text(f"الملف · {path}   آخر {len(tail)} سطر", style="kai.dim"))
    console.print()
    if not tail:
        console.print(Text("(الملف فارغ · empty log file)", style="kai.dim"))
        return 0
    for line in tail:
        console.print(Text(line, style="kai.value"), markup=False, highlight=False, soft_wrap=False)
    return 0


# ── setup ────────────────────────────────────────────────────────────────────
def _can_prompt() -> bool:
    try:
        if sys.stdin.isatty():
            return True
        if isinstance(sys.stdin, io.StringIO):
            return True
        # Tests may monkeypatch input() while keeping a captured non-TTY stdin.
        import builtins
        return getattr(builtins.input, "__module__", "builtins") != "builtins"
    except Exception:
        return False


def _parse_model_ref(ref: str, providers: dict[str, dict[str, Any]],
                     default_provider: str = "ollama") -> tuple[str, str]:
    text = str(ref or "").strip()
    if not text:
        raise ValueError("model reference is empty")
    if ":" in text:
        provider, model = text.split(":", 1)
        provider = provider.strip()
        model = model.strip()
        # Ollama tags such as "qwen2.5:3b" contain a colon but are a model id,
        # not a provider prefix. A non-provider prefix falls back to Ollama.
        if provider not in providers and "ollama" in providers and not re.fullmatch(r"[A-Za-z0-9_-]+", provider):
            provider, model = "ollama", text
    else:
        fallback = default_provider if default_provider in providers else "ollama"
        provider, model = fallback, text
    if not provider or not model:
        raise ValueError("model must be PROVIDER:MODEL or MODEL")
    if len(provider) > 80 or len(model) > 200:
        raise ValueError("model reference is too long")
    if provider not in providers:
        raise ValueError(f"provider '{provider}' is not configured")
    cfg = providers[provider]
    if not isinstance(cfg, dict) or not bool(cfg.get("enabled", True)):
        raise ValueError(f"provider '{provider}' is disabled")
    return provider, model


def _setup_apply_model(args: Any, provider: str, model: str) -> bool:
    from .container import AppContainer
    data_dir = _data_dir(args)
    workspace = _workspace(args, data_dir)
    container = AppContainer(
        data_dir=data_dir, workspace=workspace,
        start_scheduler=False, start_channels=False, recover_state=False,
    )
    try:
        before = (container.settings.get("active_provider"), container.settings.get("active_model"))
        container.set_active_model(provider, model)
        after = (container.settings.get("active_provider"), container.settings.get("active_model"))
        return before != after
    finally:
        try:
            container.plans.close()
        except Exception:
            pass
        try:
            container.bots.close()
        except Exception:
            pass
        try:
            container.memory.close()
        except Exception:
            pass
        try:
            container.scheduler_store.close()
        except Exception:
            pass


def cmd_setup(args: argparse.Namespace) -> int:
    data_dir = _data_dir(args)
    workspace = _workspace(args, data_dir)
    raw_settings = _load_json_object(data_dir / "settings.json")
    settings = _read_settings_raw(data_dir)
    active = _active_model_info(settings, explicit_provider="active_provider" in raw_settings)
    providers = _read_providers_raw(data_dir)
    ollama = _probe_ollama(data_dir, timeout=1.0)
    available = _available_models(data_dir, ollama)
    check_only = bool(getattr(args, "check", False))
    requested = getattr(args, "model", None)
    want_json = bool(getattr(args, "setup_json", False))
    selected: dict[str, Any] | None = None
    changed = False
    message = ""
    rc = 0

    if requested:
        try:
            provider, model = _parse_model_ref(str(requested), providers,
                                               default_provider=active["provider"])
            cfg = providers.get(provider) or {}
            local_ids = [item["id"] for item in available if item["provider"] == provider]
            if cfg.get("kind") == "ollama" and ollama.get("connected") and local_ids and model not in local_ids:
                raise ValueError(f"model '{model}' is not installed in Ollama")
            selected = {"provider": provider, "model": model, "ref": f"{provider}:{model}"}
            if not check_only:
                changed = _setup_apply_model(args, provider, model)
                message = "تم تعيين النموذج الافتراضي · Default model saved" if changed else "النموذج محدد مسبقاً · Model already active"
            else:
                message = "وضع الفحص فقط — لم تُجرَ تغييرات · Check only, no changes written"
        except ValueError as exc:
            print_error(f"setup: {exc}", args, hint="usage: kai setup --model PROVIDER:MODEL")
            return 1
    elif check_only:
        message = "وضع الفحص فقط — لم تُجرَ تغييرات · Check only, no changes written"
    elif _can_prompt() and available:
        console = get_console(args)
        console.print(Text("اختر النموذج الافتراضي · Choose a default model", style="kai.heading"))
        for index, item in enumerate(available, 1):
            console.print(Text(f"  {index}. {item['provider']}:{item['id']}", style="kai.value"))
        try:
            raw_choice = input("الرقم [1] / number [1]: ").strip()
        except (EOFError, OSError, KeyboardInterrupt):
            raw_choice = ""
            message = "إدخال غير تفاعلي — لم تُجرَ تغييرات · Non-interactive input, no changes written"
        if raw_choice == "" and not message:
            selected = dict(available[0])
            selected["model"] = selected["id"]
            selected["ref"] = f"{selected['provider']}:{selected['id']}"
        elif raw_choice:
            try:
                index = int(raw_choice)
                if not 1 <= index <= len(available):
                    raise ValueError
                selected = dict(available[index - 1])
                selected["model"] = selected["id"]
                selected["ref"] = f"{selected['provider']}:{selected['id']}"
            except (TypeError, ValueError):
                print_error("setup: invalid model number", args)
                return 1
        if selected is not None:
            try:
                changed = _setup_apply_model(args, selected["provider"], selected["model"])
                message = "تم تعيين النموذج الافتراضي · Default model saved" if changed else "النموذج محدد مسبقاً · Model already active"
            except Exception as exc:
                print_error(f"setup: could not save model ({type(exc).__name__})", args)
                return 1
    else:
        message = "لم يُختر نموذج — استخدم --model provider:model لتعيينه بدون تفاعل · No model selected; use --model PROVIDER:MODEL"

    if not message and selected is not None and not check_only:
        message = "تم ضبط الإعداد · Setup completed"

    payload = {
        "ok": rc == 0,
        "version": KAI_VERSION,
        "check_only": check_only,
        "data_dir": str(data_dir),
        "workspace": str(workspace),
        "data_dir_exists": data_dir.exists(),
        "workspace_exists": workspace.exists(),
        "ollama": ollama,
        "ollama_connected": bool(ollama.get("connected")),
        "ollama_available": bool(ollama.get("connected")),
        "models": list(ollama.get("models") or []),
        "available_models": available,
        "active_provider": active["provider"] if not selected else selected["provider"],
        "active_model": (active["ref"] or active["model"]) if not selected else selected["ref"],
        "active": active if not selected else selected,
        "selected_model": selected,
        "changed": bool(changed),
        "settings_path": str(data_dir / "settings.json"),
        "message": message,
    }
    if want_json:
        print_json(payload)
        return rc
    if check_only:
        console = get_console(args)
        console.print(Text("KAI CLI  ·  فحص الإعداد · Setup check", style="kai.heading"))
        console.print(Text("وضع الفحص فقط: لا تُكتب أي ملفات أو إعدادات. · Check only: nothing is written.",
                           style="kai.dim"))
        console.print()
        table = Table.grid(padding=(0, 1), expand=True)
        table.add_column(width=29, no_wrap=True)
        table.add_column(width=45, overflow="fold")
        table.add_row(Text("مسار البيانات · Data", style="kai.dim"), Text(str(data_dir), style="kai.value"))
        table.add_row(Text("مساحة العمل · Workspace", style="kai.dim"), Text(str(workspace), style="kai.value"))
        table.add_row(Text("Ollama", style="kai.dim"),
                      status_mark(bool(ollama.get("connected")), true_text="متصل", false_text="غير متصل"))
        table.add_row(Text("نماذج محلية · Local models", style="kai.dim"),
                      Text(", ".join(ollama.get("models") or []) or "—", style="kai.value"))
        table.add_row(Text("النموذج النشط · Active", style="kai.dim"),
                      Text(active["ref"] or "(none)", style="kai.accent"))
        console.print(table)
        console.print()
        print_info(message, args)
        return 0
    # Normal human setup output
    console = get_console(args)
    console.print(Text("KAI CLI  ·  معالج الإعداد · Setup", style="kai.heading"))
    console.print()
    table = Table.grid(padding=(0, 1), expand=True)
    table.add_column(width=29, no_wrap=True)
    table.add_column(width=45, overflow="fold")
    table.add_row(Text("مسار البيانات · Data", style="kai.dim"), Text(str(data_dir), style="kai.value"))
    table.add_row(Text("مساحة العمل · Workspace", style="kai.dim"), Text(str(workspace), style="kai.value"))
    table.add_row(Text("Ollama", style="kai.dim"),
                  status_mark(bool(ollama.get("connected")), true_text="متصل", false_text="غير متصل"))
    table.add_row(Text("نماذج محلية · Local models", style="kai.dim"),
                  Text(", ".join(ollama.get("models") or []) or "—", style="kai.value"))
    active_ref = selected["ref"] if selected else (active["ref"] or "(none)")
    table.add_row(Text("النموذج النشط · Active", style="kai.dim"), Text(active_ref, style="kai.accent"))
    console.print(table)
    console.print()
    if selected is not None and not check_only:
        print_success(message, args, detail=f"{selected['provider']}:{selected['model']}")
    else:
        print_info(message, args)
    return rc


# ── update ───────────────────────────────────────────────────────────────────
def fetch_latest_release(repo: str = UPDATE_REPO, *, timeout: float = 1.8) -> dict[str, Any]:
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    response = httpx.get(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": f"KAI/{KAI_VERSION}"},
        timeout=httpx.Timeout(timeout, connect=min(1.0, timeout)),
        follow_redirects=False,
        trust_env=False,
    )
    if response.status_code >= 400:
        raise RuntimeError(f"HTTP {response.status_code}")
    data = response.json()
    if not isinstance(data, dict):
        raise RuntimeError("invalid release payload")
    return data


def _version_tuple(version: Any) -> tuple[int, ...] | None:
    text = str(version or "").strip().lower()
    if not text:
        return None
    text = text.lstrip("v")
    match = re.match(r"^(\d+(?:\.\d+)*)", text)
    if not match:
        return None
    try:
        return tuple(int(part) for part in match.group(1).split("."))
    except Exception:
        return None


def _compare_versions(current: str, latest: str) -> int | None:
    left = _version_tuple(current)
    right = _version_tuple(latest)
    if left is None or right is None:
        return None
    length = max(len(left), len(right))
    a = left + (0,) * (length - len(left))
    b = right + (0,) * (length - len(right))
    if a < b:
        return -1
    if a > b:
        return 1
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    repo = os.environ.get("KAI_UPDATE_REPO") or UPDATE_REPO
    want_json = bool(getattr(args, "update_json", False))
    install_requested = bool(getattr(args, "install", False))
    confirmed = bool(getattr(args, "yes", False))
    if install_requested and not confirmed:
        msg = "confirmation required: pass --yes with --install (nothing was downloaded or changed)"
        payload_refuse = {"ok": False, "error": "confirmation_required", "message": msg,
                          "installed": False, "install_supported": False,
                          "current_version": KAI_VERSION, "checked": False}
        if want_json:
            print_json(payload_refuse)
        else:
            print_error("update: " + msg, args)
        return 2
    payload: dict[str, Any] = {
        "ok": False,
        "current_version": KAI_VERSION,
        "latest_version": None,
        "update_available": False,
        "release_url": None,
        "published_at": None,
        "install_supported": bool(install_requested),
        "install_note": (
            "Controlled install extracts the verified release archive into <data_dir>/updates/<version>; nothing is executed automatically."
            if install_requested else
            "Automatic installation is not supported in check mode; use --install --yes for a controlled install."
        ),
        "checked": True,
        "repo": repo,
        "error": None,
    }
    try:
        release = fetch_latest_release(repo)
        tag = str(release.get("tag_name") or release.get("name") or "").strip()
        latest = tag.lstrip("v") if tag else ""
        if not latest:
            raise RuntimeError("release has no version tag")
        compare = _compare_versions(KAI_VERSION, latest)
        payload.update({
            "ok": True,
            "latest_version": latest,
            "tag_name": tag,
            "update_available": bool(compare is not None and compare < 0),
            "release_url": release.get("html_url"),
            "published_at": release.get("published_at"),
            "compare": "available" if compare is not None and compare < 0 else (
                "up_to_date" if compare == 0 else "unknown" if compare is None else "ahead"
            ),
        })
        payload.update({
            "current": KAI_VERSION,
            "latest": latest,
            "available": payload["update_available"],
        })
        if install_requested and confirmed:
            if not payload["update_available"]:
                payload.update({"ok": True, "installed": False, "message": f"KAI {KAI_VERSION} is up to date; nothing to install."})
            else:
                from .updater import UpdateError, install_release
                try:
                    info = install_release(
                        release, _data_dir(args) / "updates", version=latest,
                        platform=os.environ.get("KAI_UPDATE_PLATFORM") or None,
                    )
                    payload.update({
                        "ok": True, "installed": True, "install_path": info["path"],
                        "asset": info["asset"], "bytes": info["bytes"],
                        "checksum_verified": info["checksum_verified"], "sha256": info["sha256"],
                        "restart_required": True,
                        "message": f"Installed KAI {latest} into {info['path']} (restart required).",
                    })
                except UpdateError as exc:
                    payload.update({"ok": False, "installed": False, "error": exc.message,
                                    "message": "Update installation failed safely; existing installation was not modified."})
                except Exception as exc:
                    payload.update({"ok": False, "installed": False, "error": f"install failed ({type(exc).__name__})",
                                    "message": "Update installation failed safely; existing installation was not modified."})
        elif compare is not None and compare < 0:
            payload["message"] = (
                f"يتوفر إصدار أحدث {latest} (الحالي {KAI_VERSION}) — التثبيت التلقائي غير مدعوم. "
                f"Update {latest} is available; automatic installation is not supported."
            )
        else:
            payload["message"] = f"KAI {KAI_VERSION} is up to date."
    except Exception as exc:
        safe = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        if isinstance(exc, httpx.TimeoutException):
            safe = "update check timed out"
        elif isinstance(exc, httpx.ConnectError):
            safe = "network unavailable"
        elif isinstance(exc, httpx.HTTPError):
            safe = f"network error ({type(exc).__name__})"
        payload.update({
            "ok": False, "checked": True, "error": safe,
            "current": KAI_VERSION, "latest": None, "available": False,
            "message": "تعذر فحص التحديثات — لم تُجرَ تغييرات. · Update check failed safely; nothing changed.",
        })
        if want_json:
            print_json(payload)
        else:
            print_error(f"update: {safe}", args,
                        hint="لم يتم تثبيت أو تعديل أي شيء. · Nothing was installed or modified.")
        return 1
    if install_requested and confirmed and not payload.get("ok"):
        if want_json:
            print_json(payload)
        else:
            print_error(f"update: {payload.get('error') or 'install failed'}", args,
                        hint="Existing installation was not modified.")
        return 1
    if want_json:
        print_json(payload)
        return 0
    console = get_console(args)
    console.print(Text("KAI CLI  ·  فحص التحديثات · Update check", style="kai.heading"))
    console.print()
    table = Table.grid(padding=(0, 1), expand=True)
    table.add_column(width=29, no_wrap=True)
    table.add_column(width=45, overflow="fold")
    table.add_row(Text("الإصدار الحالي · Current", style="kai.dim"), Text(f"v{KAI_VERSION}", style="kai.accent"))
    table.add_row(Text("أحدث إصدار · Latest", style="kai.dim"),
                  Text(f"v{payload['latest_version']}" if payload.get("latest_version") else "—", style="kai.value"))
    table.add_row(Text("التحديث متاح · Available", style="kai.dim"),
                  status_mark(bool(payload.get("update_available")), true_text="نعم · yes", false_text="لا · no"))
    if payload.get("release_url"):
        table.add_row(Text("رابط الإصدار · Release", style="kai.dim"),
                      Text(str(payload["release_url"]), style="kai.dim"))
    console.print(table)
    console.print()
    if install_requested and confirmed and payload.get("installed"):
        console.print(Text("تم التثبيت في مجلد التحديثات — أعد التشغيل · Installed into updates dir; restart required.",
                           style="kai.ok"))
    else:
        console.print(Text("التثبيت التلقائي غير مدعوم في وضع الفحص؛ للتثبيت المتحكم: --install --yes · Automatic installation is not supported in check mode; controlled install: kai update --install --yes",
                           style="kai.dim"))
    if payload.get("message"):
        console.print(Text(str(payload["message"]), style="kai.dim"))
    return 0


# ── completion ───────────────────────────────────────────────────────────────
def cmd_completion(args: argparse.Namespace) -> int:
    from .cli_completion import generate_completion
    shell = str(getattr(args, "shell", "") or "").strip().lower()
    parser = getattr(args, "_parser", None)
    if parser is None:
        from .cli import build_parser
        parser = build_parser()
    try:
        script = generate_completion(shell, parser)
    except ValueError as exc:
        print_error(f"completion: {exc}", args, hint="usage: kai completion powershell|bash|zsh")
        return 2
    if bool(getattr(args, "completion_json", False)):
        print_json({"shell": shell, "script": script})
    else:
        sys.stdout.write(script)
        try:
            sys.stdout.flush()
        except Exception:
            pass
    return 0


# ── help ─────────────────────────────────────────────────────────────────────
def cmd_help(args: argparse.Namespace) -> int:
    parser = getattr(args, "_parser", None)
    if parser is None:
        from .cli import build_parser
        parser = build_parser()
    names = list(getattr(args, "command_path", None) or [])
    target = parser
    for index, name in enumerate(names):
        action = None
        for item in target._actions:
            if isinstance(item, argparse._SubParsersAction):
                action = item
                break
        if action is not None and name in action.choices:
            target = action.choices[name]
            continue
        # Commands such as config/memory/tools use positional actions rather
        # than nested subparsers; accept "kai help config set" as well.
        if action is None:
            pos_action = None
            for item in target._actions:
                if not item.option_strings and item.choices and name in item.choices:
                    pos_action = item
                    break
            if pos_action is not None and index == len(names) - 1:
                target.print_help()
                desc = COMMAND_DESCRIPTIONS.get(f"{_help_path(target, names[:index])} {name}".strip())
                if desc:
                    print(desc)
                return 0
        print_error(f"help: unknown command '{name}'", args,
                    hint="استخدم kai --help لسرد الأوامر. · Use kai --help for command list.")
        return 2
    target.print_help()
    return 0


def _help_path(parser: argparse.ArgumentParser, prefix: list[str]) -> str:
    parts = [str(parser.prog or "kai").replace("kai", "", 1).strip()]
    parts.extend(prefix)
    return " ".join(part for part in parts if part).strip()


__all__ = [
    "cmd_status", "cmd_setup", "cmd_tools", "cmd_memory", "cmd_tasks", "cmd_schedule",
    "cmd_connections", "cmd_gateway", "cmd_config", "cmd_logs", "cmd_update", "cmd_plugins", "cmd_rpc", "cmd_retry", "cmd_instincts", "cmd_bench",
    "cmd_completion", "cmd_help", "collect_status", "collect_connections",
    "collect_gateway", "fetch_latest_release",
]
