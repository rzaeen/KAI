"""KAI command line interface: serve, chat, telegram, skills, doctor, models, version."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from typing import Any

from .container import KAI_VERSION
from .cli_ui import KaiArgumentParser, make_console, print_error, print_json, set_no_color_override
from .tui_app import cmd_tui
from .cli_commands import (
    cmd_completion,
    cmd_config,
    cmd_retry,
    cmd_rpc,
    cmd_connections,
    cmd_gateway,
    cmd_bench,
    cmd_help,
    cmd_insights,
    cmd_instincts,
    cmd_logs,
    cmd_plugins,
    cmd_memory,
    cmd_schedule,
    cmd_setup,
    cmd_status,
    cmd_tasks,
    cmd_tools,
    cmd_update,
)


def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except Exception:
            pass


def cmd_version(args: argparse.Namespace) -> int:
    print(f"KAI {KAI_VERSION}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from .container import AppContainer

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=False, recover_state="running_only")
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail})

    add("data_dir", container.data_dir.is_dir(), str(container.data_dir))
    add("workspace", container.workspace.is_dir(), str(container.workspace))
    try:
        st = container.memory.stats()
        add("memory_db", True, f"{st['sessions']} sessions, {st['messages']} messages, {st['memories']} memories")
    except Exception as e:
        add("memory_db", False, str(e))
    add("tools", len(container.tools.names()) > 0, ", ".join(container.tools.names()))
    add("skills", len(container.skills.names()) > 0, ", ".join(container.skills.names()) + (f" (errors: {container.skills.errors})" if container.skills.errors else ""))
    try:
        from kai_telegram import config_summary
        tg = config_summary(container.data_dir)
        if tg.get("configured"):
            detail = f"configured (allowed users: {tg.get('allowed_users', 0)}, chats: {tg.get('allowed_chats', 0)})"
            if tg.get("allowlist_empty"):
                detail += " — allowlist empty, the bot ignores everyone"
            add("telegram", not tg.get("allowlist_empty"), detail)
        else:
            add("telegram", False, "not configured (optional) — " + str(tg.get("error") or ""))
    except ImportError:
        add("telegram", False, "not configured (optional) — kai-telegram package not installed")
    except Exception as e:
        add("telegram", False, f"telegram config error ({type(e).__name__})")

    async def check_ollama() -> None:
        res = await container.test_provider("ollama")
        add("ollama", bool(res.get("ok")), str(res.get("message")))

    asyncio.run(check_ollama())
    active = f"{container.router.active_provider}:{container.router.active_model}" if container.router.active_model else "(none selected)"
    add("active_model", bool(container.router.active_model), active)
    return_code = 0

    if args.json:
        print(json.dumps({"version": KAI_VERSION, "checks": checks}, ensure_ascii=False, indent=2))
    else:
        print(f"KAI doctor — v{KAI_VERSION}\n")
        for c in checks:
            mark = "OK  " if c["ok"] else "WARN"
            print(f"[{mark}] {c['name']}: {c['detail']}")
        bad = [c for c in checks if not c["ok"] and c["name"] in ("data_dir", "workspace", "memory_db", "tools", "skills")]
        return_code = 1 if bad else 0
    try:
        container.bots.close()
    except Exception:
        pass
    container.memory.close()
    container.scheduler_store.close()
    return return_code


def cmd_models(args: argparse.Namespace) -> int:
    from .container import AppContainer

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=False, recover_state="running_only")
    rc = 0
    if args.models_action in (None, "list"):
        async def run() -> None:
            infos, errors = await container.router.list_models_with_errors()
            print(f"Active: {container.router.active_provider}:{container.router.active_model or '(none)'}\n")
            if not infos:
                print("No models found.")
            for m in infos:
                tag = "[local]" if m.local else "[cloud]"
                print(f"  {m.provider}:{m.id}  {tag}  {m.size}")
            for e in errors:
                print(f"  ! {e['provider']}: {e['error']}", file=sys.stderr)

        asyncio.run(run())
    elif args.models_action == "active":
        if not args.value or ":" not in args.value:
            print("usage: kai models active provider:model", file=sys.stderr)
            return 2
        provider, model = args.value.split(":", 1)
        container.reload_providers()
        if provider not in container.router.providers():
            print(f"provider '{provider}' is not configured", file=sys.stderr)
            return 1
        container.set_active_model(provider, model)
        print(f"Active model set to {provider}:{model}")
    elif args.models_action == "test":
        provider = args.value or "ollama"
        res = asyncio.run(container.test_provider(provider))
        print(json.dumps(res, ensure_ascii=False))
        rc = 0 if res.get("ok") else 1
    try:
        container.bots.close()
    except Exception:
        pass
    container.memory.close()
    container.scheduler_store.close()
    return rc


def cmd_chat(args: argparse.Namespace) -> int:
    from .container import AppContainer
    from kai_core.permissions import ApprovalRequest
    from kai_bots import BotError

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=True)
    bot_id: str | None = None
    bot_profile = None
    if getattr(args, "bot", None):
        try:
            bot_profile = container.bots.resolve_bot(args.bot)
            bot_id = bot_profile.id
        except BotError as exc:
            print(f"chat: {exc.message}", file=sys.stderr)
            container.bots.close()
            container.memory.close()
            container.scheduler_store.close()
            return 1

    async def main() -> int:
        await container.startup()
        session_id = args.session or uuid.uuid4().hex[:16]
        agent_mode = not args.no_agent
        print(f"KAI {KAI_VERSION} — session {session_id}")
        if bot_profile is not None:
            print(f"Bot: {bot_profile.name} ({bot_profile.id}) [{bot_profile.slug}]")
        model_ref = (bot_profile.provider + ":" if bot_profile.provider else "") + (bot_profile.model or "") if bot_profile is not None and bot_profile.model else ""
        print(f"Model: {model_ref or container.router.active_provider + ':' + (container.router.active_model or '(none)')} | agent mode: {'on' if agent_mode else 'off'}")
        print("Type your message, or /exit to quit, /new for a new session.\n")

        async def approval_cb(req: ApprovalRequest) -> bool:
            print(f"\n[approval needed · {req.level}] {req.summary}")
            ans = await asyncio.to_thread(input, "Allow this action? [y/N] ")
            return ans.strip().lower() in ("y", "yes", "نعم", "ن")

        while True:
            try:
                text = await asyncio.to_thread(input, "you> ")
            except (EOFError, KeyboardInterrupt):
                print()
                break
            text = text.strip()
            if not text:
                continue
            if text in ("/exit", "/quit"):
                break
            if text == "/new":
                session_id = uuid.uuid4().hex[:16]
                print(f"(new session {session_id})")
                continue
            print("KAI> ", end="", flush=True)
            line_open = True
            try:
                async for ev in container.run_chat(session_id, text, approval_callback=approval_cb,
                                                   model=args.model, agent_mode=agent_mode,
                                                   skill_names=args.skill or None, bot_id=bot_id):
                    t = ev.get("type")
                    if t == "token":
                        print(ev["text"], end="", flush=True)
                    elif t == "tool_call":
                        if line_open:
                            print()
                        print(f"  → {ev['name']}({json.dumps(ev['arguments'], ensure_ascii=False)[:160]})")
                        line_open = False
                    elif t == "tool_result":
                        status = "ok" if ev.get("ok") else "failed"
                        if line_open:
                            print()
                        preview = (ev.get("output") or ev.get("error") or "").replace("\n", " ")[:160]
                        print(f"  ← {ev['name']} [{status}] {preview}")
                        print("KAI> ", end="", flush=True)
                        line_open = True
                    elif t == "error":
                        if line_open:
                            print()
                        print(f"  ! {ev.get('code')}: {ev.get('message')}", flush=True)
                        line_open = False
                    elif t == "cancelled":
                        print("\n  (cancelled)")
                        line_open = False
                    elif t == "done":
                        if line_open or ev.get("content"):
                            print()
                        line_open = False
            except KeyboardInterrupt:
                print("\n  (interrupted)")
            except BotError as e:
                print(f"\n  ! {e.message}")
            except Exception as e:
                print(f"\n  ! {type(e).__name__}: {e}")
            print()
        await container.shutdown()
        return 0

    return asyncio.run(main())


def cmd_telegram_bots(args: argparse.Namespace) -> int:
    """Manage multiple Telegram bots without ever printing stored tokens."""
    from .container import AppContainer

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=False, start_channels=False, recover_state="running_only")
    action = getattr(args, "telegram_bots_action", None) or "list"
    want_json = bool(getattr(args, "telegram_bots_json", False))
    rc = 0

    def emit_error(exc: Exception) -> int:
        message = getattr(exc, "message", None) or str(exc) or type(exc).__name__
        print(f"telegram bots: {message}", file=sys.stderr)
        return 1

    async def run() -> int:
        nonlocal rc
        try:
            channels = getattr(container, "channels", None)
            adapter = getattr(channels, "telegram", None) if channels is not None else None
            if adapter is None:
                print("telegram bots: channel layer is not available", file=sys.stderr)
                return 1
            try:
                if action == "list":
                    bots = adapter.list_bots()
                    if want_json:
                        print(json.dumps({"bots": bots}, ensure_ascii=False, indent=2))
                    else:
                        print(f"Telegram bots ({len(bots)}):")
                        for bot in bots:
                            state = "running" if bot.get("running") else "stopped"
                            flag = "enabled" if bot.get("enabled") else "disabled"
                            print(f"  {bot['id']}\t{bot.get('name', bot['id'])}\t{flag}\t{state}\t"
                                  f"token_set={bot.get('token_set')}\tlast4={bot.get('last4') or '-'}")
                            if bot.get("last_error"):
                                print(f"      error: {bot['last_error']}")
                elif action in ("add", "create"):
                    fields: dict[str, Any] = {}
                    bot_id = getattr(args, "bot_id", None) or getattr(args, "telegram_bot_id", None)
                    if bot_id:
                        fields["id"] = bot_id
                    for key, arg_name in (
                        ("name", "name"), ("token", "token"), ("enabled", "enabled"),
                        ("poll_timeout", "poll_timeout"), ("approval_timeout", "approval_timeout"),
                        ("session_prefix", "session_prefix"),
                    ):
                        value = getattr(args, arg_name, None)
                        if value is not None:
                            fields[key] = value
                    profile = getattr(args, "bot_profile_id", None)
                    if profile is not None:
                        fields["bot_profile_id"] = profile
                    if getattr(args, "allowed_user", None) is not None:
                        fields["allowed_users"] = list(args.allowed_user)
                    if getattr(args, "allowed_chat", None) is not None:
                        fields["allowed_chats"] = list(args.allowed_chat)
                    bot = await adapter.create_bot(fields)
                    if want_json:
                        print(json.dumps({"bot": bot}, ensure_ascii=False, indent=2))
                    else:
                        print(f"Created Telegram bot '{bot['id']}' (token_set={bot['token_set']}, last4={bot['last4'] or '-'})")
                elif action == "show":
                    bot = adapter.bot_status(args.bot_id)
                    if bot is None:
                        print(f"telegram bots: bot '{args.bot_id}' not found", file=sys.stderr)
                        return 1
                    if want_json:
                        print(json.dumps({"bot": bot}, ensure_ascii=False, indent=2))
                    else:
                        print(f"{bot['id']}\t{bot.get('name', bot['id'])}\tenabled={bot.get('enabled')}\t"
                              f"running={bot.get('running')}\ttoken_set={bot.get('token_set')}\tlast4={bot.get('last4') or '-'}")
                elif action in ("update", "edit"):
                    patch: dict[str, Any] = {}
                    for key, arg_name in (
                        ("name", "name"), ("token", "token"), ("enabled", "enabled"),
                        ("poll_timeout", "poll_timeout"), ("approval_timeout", "approval_timeout"),
                        ("session_prefix", "session_prefix"),
                    ):
                        value = getattr(args, arg_name, None)
                        if value is not None:
                            patch[key] = value
                    profile = getattr(args, "bot_profile_id", None)
                    if profile is not None:
                        patch["bot_profile_id"] = profile
                    if getattr(args, "allowed_user", None) is not None:
                        patch["allowed_users"] = list(args.allowed_user)
                    if getattr(args, "allowed_chat", None) is not None:
                        patch["allowed_chats"] = list(args.allowed_chat)
                    bot = await adapter.update_bot(args.bot_id, patch)
                    if want_json:
                        print(json.dumps({"bot": bot}, ensure_ascii=False, indent=2))
                    else:
                        print(f"Updated Telegram bot '{bot['id']}' (token_set={bot['token_set']}, last4={bot['last4'] or '-'})")
                elif action in ("delete", "remove"):
                    deleted = await adapter.delete_bot(args.bot_id)
                    if want_json:
                        print(json.dumps(deleted, ensure_ascii=False, indent=2))
                    elif deleted.get("deleted"):
                        print(f"Deleted Telegram bot '{args.bot_id}'")
                    else:
                        print(f"telegram bots: bot '{args.bot_id}' not found", file=sys.stderr)
                        rc = 1
                elif action == "test":
                    result = await adapter.test_bot(args.bot_id, getattr(args, "token", None))
                    if want_json:
                        print(json.dumps(result, ensure_ascii=False, indent=2))
                    else:
                        print(f"Test '{args.bot_id}': {'OK' if result.get('ok') else 'FAILED'}")
                        if result.get("bot_username"):
                            print(f"Bot: @{result['bot_username']} ({result.get('bot_name') or ''})")
                        if result.get("error"):
                            print(f"Error: {result['error']}", file=sys.stderr)
                    if not result.get("ok"):
                        rc = 1
                else:
                    print("unknown telegram bots action", file=sys.stderr)
                    return 2
            except Exception as exc:
                return emit_error(exc)
            return rc
        finally:
            try:
                await adapter.stop()
            except Exception:
                pass

    try:
        return asyncio.run(run())
    finally:
        try:
            container.plans.close()
        except Exception:
            pass
        try:
            container.bots.close()
            container.memory.close()
            container.scheduler_store.close()
        except Exception:
            pass


def cmd_telegram(args: argparse.Namespace) -> int:
    """Run the native Telegram bridge (long polling). The token is never printed."""
    try:
        from kai_telegram import TelegramConfigError, TelegramFatalError, load_config, run_bridge
    except ImportError:
        print("kai-telegram is not installed. Install it with: pip install -e packages/kai-telegram", file=sys.stderr)
        return 2
    from .container import AppContainer

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=True, start_channels=False)
    rc = 0
    try:
        try:
            cfg = load_config(
                container.data_dir,
                config_path=args.config,
                allow_users=args.allow_user or [],
                allow_chats=args.allow_chat or [],
                poll_timeout=args.poll_timeout,
                approval_timeout=args.approval_timeout,
            )
        except TelegramConfigError as exc:
            print(f"Telegram: {exc}", file=sys.stderr)
            return 2
        if cfg.allowlist_empty:
            print(
                "Telegram: warning — allowlist is empty; the bot will ignore every message. "
                "Add --allow-user <numeric id> or set KAI_TELEGRAM_ALLOWED_USERS.",
                file=sys.stderr,
            )
        print(f"KAI {KAI_VERSION} — Telegram bridge ({'one poll' if args.once else 'long polling'})")
        print(f"Allowlist: {len(cfg.allowed_users)} user(s), {len(cfg.allowed_chats)} chat(s). Press Ctrl+C to stop.")

        async def main() -> int:
            await container.startup()
            try:
                await run_bridge(container, cfg, once=args.once)
            except KeyboardInterrupt:
                return 0
            except TelegramFatalError as exc:
                print(f"Telegram: fatal error: {exc.message}", file=sys.stderr)
                return 1
            except Exception as exc:
                print(f"Telegram: stopped with error: {type(exc).__name__}", file=sys.stderr)
                return 1
            return 0

        try:
            rc = asyncio.run(main())
        except KeyboardInterrupt:
            rc = 0
    finally:
        try:
            asyncio.run(container.shutdown())
        except Exception:
            pass
    return rc


def _guess_skill_source(identifier: str) -> str:
    from pathlib import Path
    text = (identifier or "").strip()
    if text.startswith(("http://", "https://")) and "github.com/" in text.lower():
        return "github"
    p = Path(text).expanduser()
    if p.exists():
        return "local"
    if text.lower().startswith(("skills.sh/", "clawhub", "@")) or "skills.sh" in text.lower():
        return "local"
    if text.lower().endswith(".zip") or "/" in text or "\\" in text:
        parts = [x for x in text.replace("\\", "/").split("/") if x]
        if len(parts) == 2 and not p.exists():
            return "github"
        return "local"
    return "local"


def cmd_skills(args: argparse.Namespace) -> int:
    from .container import AppContainer
    from kai_core.errors import SkillError

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=False, recover_state="running_only")
    rc = 0
    action = getattr(args, "skills_action", None) or "list"
    want_json = bool(getattr(args, "skills_json", False))

    def emit_error(exc: Exception) -> int:
        print(f"skills: {getattr(exc, 'message', None) or exc}", file=sys.stderr)
        return 1

    try:
        if action == "improve":
            from kai_api.curator import propose_skill_improvement
            result = asyncio.run(propose_skill_improvement(container, args.name))
            if want_json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(f"Skill improvement proposal for '{args.name}' v{result.get('base_version')} (pending review, evidence={result.get('evidence_count')}):")
                print(result.get("diff") or "")
            return 0
        if action == "list":
            items = container.skills.list(include_disabled=True)
            if want_json:
                print(json.dumps({"skills": items, "errors": container.skills.errors,
                                  "revoked": container.skills.revoked(),
                                  "disabled": container.skills.disabled_names()}, ensure_ascii=False, indent=2))
            else:
                print(f"Skills ({len(items)}):")
                for item in items:
                    status = "disabled" if item.get("disabled") else "enabled"
                    cat = item.get("category") or "core"
                    print(f"  {item['name']}\t{item['version']}\t[{cat}]\t{status}\t{item.get('source') or 'builtin'}")
                    if item.get("description"):
                        print(f"      {item['description']}")
                if container.skills.errors:
                    print("Errors: " + json.dumps(container.skills.errors, ensure_ascii=False))
        elif action == "catalog":
            items = container.skills.catalog()
            if want_json:
                print(json.dumps({"skills": items}, ensure_ascii=False, indent=2))
            else:
                print(f"Skills catalog ({len(items)}):")
                for item in items:
                    if item.get("revoked"):
                        status = "revoked"
                    elif item.get("disabled"):
                        status = "disabled"
                    else:
                        status = "enabled"
                    kind = "builtin" if item.get("builtin") else ("installed" if item.get("installed") else "local")
                    cat = item.get("category") or "core"
                    print(f"  {item['name']}\t{item['version']}\t[{cat}]\t{status}\t{kind}")
        elif action == "show":
            detail = container.skills.show(args.name)
            if want_json:
                print(json.dumps({"skill": detail}, ensure_ascii=False, indent=2))
            else:
                status = "disabled" if detail.get("disabled") else "enabled"
                print(f"# {detail['name']} v{detail['version']} [{detail.get('category') or 'core'}] ({status})")
                print(f"Description: {detail.get('description', '')}")
                if detail.get("tags"):
                    print("Tags: " + ", ".join(detail["tags"]))
                if detail.get("tools"):
                    print("Tools: " + ", ".join(detail["tools"]))
                files = detail.get("files") or []
                print(f"Files: {len(files)}" + (f" (references: {detail.get('references_count', 0)})" if files else ""))
                for f in files:
                    print(f"  - {f.get('path')} ({f.get('size', 0)} bytes)")
                content = detail.get("content") or detail.get("instructions") or ""
                print("\n" + content)
        elif action == "install":
            source = getattr(args, "source", None) or _guess_skill_source(args.identifier)
            skill = container.skills.install(
                source, args.identifier, commit=getattr(args, "commit", None),
                allow_branch=bool(getattr(args, "allow_branch", False)),
                allow_dangerous=bool(getattr(args, "allow_dangerous", False)),
            )
            scan = container.skills.last_scan
            if want_json:
                print(json.dumps({"skill": skill.summary(),
                                  "scan": scan.to_dict() if scan is not None and hasattr(scan, "to_dict") else None},
                                 ensure_ascii=False, indent=2))
            else:
                print(f"Installed skill '{skill.name}' v{skill.version} in [{skill.category or 'general'}]")
                if scan is not None:
                    print(f"Safety scan: {scan.severity} ({len(scan.findings)} finding(s))")
                    for finding in scan.findings:
                        print(f"  [{finding.severity}] {finding.rule}: {finding.path}:{finding.line} {finding.message}")
        elif action == "update":
            skill = container.skills.update(
                args.name, force=bool(getattr(args, "force", False)),
                allow_dangerous=bool(getattr(args, "allow_dangerous", False)),
            )
            scan = container.skills.last_scan
            if want_json:
                print(json.dumps({"skill": skill.summary(),
                                  "scan": scan.to_dict() if scan is not None and hasattr(scan, "to_dict") else None},
                                 ensure_ascii=False, indent=2))
            else:
                print(f"Updated skill '{skill.name}' to v{skill.version}")
                if scan is not None:
                    print(f"Safety scan: {scan.severity} ({len(scan.findings)} finding(s))")
        elif action == "disable":
            container.skills.disable(args.name)
            if want_json:
                print(json.dumps({"name": args.name, "enabled": False, "disabled": True}, ensure_ascii=False))
            else:
                print(f"Disabled skill '{args.name}' (files kept on disk; reversible)")
        elif action == "enable":
            container.skills.enable(args.name)
            if want_json:
                print(json.dumps({"name": args.name, "enabled": True, "disabled": False}, ensure_ascii=False))
            else:
                print(f"Enabled skill '{args.name}'")
        elif action == "uninstall":
            deleted = container.skills.uninstall(args.name)
            if not deleted:
                print(f"skills: skill '{args.name}' not found", file=sys.stderr)
                rc = 1
            elif want_json:
                print(json.dumps({"name": args.name, "uninstalled": True}, ensure_ascii=False))
            else:
                print(f"Uninstalled skill '{args.name}'")
        else:
            print("unknown skills action", file=sys.stderr)
            rc = 2
    except SkillError as exc:
        rc = emit_error(exc)
    finally:
        try:
            container.memory.close()
            container.scheduler_store.close()
        except Exception:
            pass
    return rc


def _bot_fields(args: argparse.Namespace) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for attr in ("name", "slug", "title", "description", "persona", "model", "provider",
                 "language", "approval_policy", "workspace_subdir"):
        value = getattr(args, attr, None)
        if value is not None:
            fields[attr] = value
    skills = getattr(args, "bot_skill", None)
    if skills is not None:
        fields["skill_names"] = list(skills)
    allowed = getattr(args, "allowed_tool", None)
    if allowed is not None:
        fields["allowed_tools"] = list(allowed)
    return fields


def cmd_bots(args: argparse.Namespace) -> int:
    from .container import AppContainer
    from kai_bots import BotError

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=False, recover_state="running_only")
    rc = 0
    action = getattr(args, "bots_action", None) or "list"
    want_json = bool(getattr(args, "bots_json", False))
    try:
        if action == "list":
            bots = container.bots.list_bots()
            templates = container.bots.templates()
            default_id = container.bots.resolve_bot(None).id
            if want_json:
                print(json.dumps({
                    "bots": [b.to_dict() for b in bots],
                    "templates": templates,
                    "default_bot_id": default_id,
                }, ensure_ascii=False, indent=2))
            else:
                print(f"Bots ({len(bots)}):")
                for b in bots:
                    flags = "default" if b.is_default else "custom"
                    skills = ", ".join(b.skill_names) if b.skill_names else ("all" if b.is_default else "none")
                    print(f"  {b.id}\t{b.slug}\t{b.name}\t[{flags}]\tskills: {skills}")
                print(f"Templates ({len(templates)}): " + ", ".join(t["id"] for t in templates))
        elif action == "templates":
            templates = container.bots.templates()
            if want_json:
                print(json.dumps({"templates": templates}, ensure_ascii=False, indent=2))
            else:
                for t in templates:
                    print(f"{t['id']}\t{t['name']}\t{', '.join(t['skill_names'])}")
        elif action == "create":
            fields = _bot_fields(args)
            template = getattr(args, "template", None)
            bot = container.bots.create_bot(fields, template_id=template)
            if want_json:
                print(json.dumps({"bot": bot.to_dict()}, ensure_ascii=False, indent=2))
            else:
                print(f"Created bot '{bot.name}' id={bot.id} slug={bot.slug}")
        elif action == "show":
            bot = container.bots.get_bot(args.identifier)
            if want_json:
                print(json.dumps({"bot": bot.to_dict()}, ensure_ascii=False, indent=2))
            else:
                print(f"# {bot.name} ({bot.id}) [{bot.slug}]" + (" — default" if bot.is_default else ""))
                if bot.title:
                    print(f"Title: {bot.title}")
                if bot.description:
                    print(f"Description: {bot.description}")
                print(f"Model: {bot.provider or '(active)'}:{bot.model or '(active)'}")
                print("Language: " + bot.language + " | approval: " + bot.approval_policy)
                print("Skills: " + (", ".join(bot.skill_names) if bot.skill_names else ("all" if bot.is_default else "(none)")))
                if bot.allowed_tools is not None:
                    print("Allowed tools: " + ", ".join(bot.allowed_tools))
                if bot.workspace_subdir:
                    print("Workspace subdir: " + bot.workspace_subdir)
                if bot.persona:
                    print("\n" + bot.persona)
        elif action == "edit":
            bot = container.bots.get_bot(args.identifier)
            template = getattr(args, "template", None)
            if template:
                bot = container.bots.apply_template(bot.id, template)
            fields = _bot_fields(args)
            if fields:
                bot = container.bots.update_bot(bot.id, fields)
            if want_json:
                print(json.dumps({"bot": bot.to_dict()}, ensure_ascii=False, indent=2))
            else:
                print(f"Updated bot '{bot.name}' ({bot.id})")
        elif action == "delete":
            bot = container.bots.get_bot(args.identifier)
            container.bots.delete_bot(bot.id)
            if want_json:
                print(json.dumps({"deleted": True, "id": bot.id}, ensure_ascii=False))
            else:
                print(f"Deleted bot '{bot.name}' ({bot.id})")
        else:
            print("unknown bots action", file=sys.stderr)
            rc = 2
    except BotError as exc:
        print(f"bots: {exc.message}", file=sys.stderr)
        rc = 1
    finally:
        try:
            container.bots.close()
            container.memory.close()
            container.scheduler_store.close()
        except Exception:
            pass
    return rc


def cmd_route(args: argparse.Namespace) -> int:
    from .container import AppContainer

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=False, recover_state="running_only")
    rc = 0
    try:
        action = getattr(args, "route_action", None) or "preview"
        if action != "preview":
            print("usage: kai route preview <text> [--json]", file=sys.stderr)
            return 2
        text = getattr(args, "text", None)
        if text is None or not str(text).strip():
            print("route preview: text is required", file=sys.stderr)
            return 2
        result = container.preview_route(str(text))
        if bool(getattr(args, "route_json", False)):
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            target = f"{result.get('provider')}:{result.get('model')}" if result.get("provider") or result.get("model") else "(none)"
            print(f"task_class: {result.get('task_class')}")
            print(f"reason: {result.get('reason')}")
            print(f"enabled: {str(bool(result.get('enabled'))).lower()}")
            print(f"model: {target}")
            chain = result.get("chain") or []
            print("chain: " + (", ".join(chain) if chain else "(empty)"))
    finally:
        try:
            container.bots.close()
            container.memory.close()
            container.scheduler_store.close()
        except Exception:
            pass
    return rc


def cmd_plan(args: argparse.Namespace) -> int:
    from .container import AppContainer

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=False, recover_state="running_only")
    rc = 0
    action = getattr(args, "plan_action", None) or "list"
    want_json = bool(getattr(args, "plan_json", False))
    try:
        if action == "list":
            plans = container.plans.list_plans(limit=50)
            if want_json:
                print(json.dumps({"plans": plans}, ensure_ascii=False, indent=2))
            else:
                print(f"Plans ({len(plans)}):")
                for p in plans:
                    print(f"  {p['id']}\t{p['status']}\t{p['done_count']}/{p['node_count']}\t{p['goal'][:80]}")
        elif action == "show":
            try:
                plan_id = int(args.plan_id)
            except (TypeError, ValueError):
                print("plan show: id must be an integer", file=sys.stderr)
                return 1
            plan = container.plans.get_plan(plan_id)
            if plan is None:
                print(f"plan: plan '{plan_id}' not found", file=sys.stderr)
                return 1
            if want_json:
                print(json.dumps({"plan": plan}, ensure_ascii=False, indent=2))
            else:
                print(f"# Plan {plan['id']} — {plan['status']}")
                print(f"Goal: {plan['goal']}")
                if plan.get("error"):
                    print(f"Error: {plan['error']}")
                for node in plan["nodes"]:
                    extra = f" — {node['error']}" if node.get("error") else ""
                    print(f"  {node['node_id']}\t{node['status']}\t{node['title']}{extra}")
        elif action in ("resume", "rerun"):
            try:
                plan_id = int(args.plan_id)
            except (TypeError, ValueError):
                print(f"plan {action}: id must be an integer", file=sys.stderr)
                return 1
            plan = asyncio.run(container.plan_runner.run(plan_id))
            if want_json:
                print(json.dumps({"plan": plan}, ensure_ascii=False, indent=2))
            else:
                print(f"Plan {plan['id']} finished: {plan['status']}")
                if plan.get("error"):
                    print(f"Error: {plan['error']}")
                for node in plan["nodes"]:
                    print(f"  {node['node_id']}\t{node['status']}\t{node['title']}")
        elif action == "run":
            from pathlib import Path
            path = Path(str(args.file)).expanduser()
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except OSError:
                print(f"plan: cannot read file '{args.file}'", file=sys.stderr)
                return 1
            except Exception:
                print("plan: invalid JSON file", file=sys.stderr)
                return 1
            try:
                plan = container.plans.create_plan(data)
            except Exception as exc:
                print(f"plan: {getattr(exc, 'message', None) or exc}", file=sys.stderr)
                return 1
            plan = asyncio.run(container.plan_runner.run(plan["id"]))
            if want_json:
                print(json.dumps({"plan": plan}, ensure_ascii=False, indent=2))
            else:
                print(f"Plan {plan['id']} finished: {plan['status']}")
                if plan.get("error"):
                    print(f"Error: {plan['error']}")
                for node in plan["nodes"]:
                    print(f"  {node['node_id']}\t{node['status']}\t{node['title']}")
        else:
            print("unknown plan action", file=sys.stderr)
            rc = 2
    finally:
        try:
            asyncio.run(container.plan_runner.stop_all())
        except Exception:
            pass
        try:
            container.plans.close()
        except Exception:
            pass
        try:
            container.bots.close()
            container.memory.close()
            container.scheduler_store.close()
        except Exception:
            pass
    return rc


def cmd_mcp(args: argparse.Namespace) -> int:
    from .container import AppContainer
    from kai_tools.mcp import McpError

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=False, recover_state="running_only")
    action = getattr(args, "mcp_action", None) or "list"
    want_json = bool(getattr(args, "mcp_json", False))
    rc = 0

    async def run() -> int:
        nonlocal rc
        try:
            if action == "list":
                servers = await container.mcp.start_all()
                if want_json:
                    print(json.dumps({"servers": servers}, ensure_ascii=False, indent=2))
                else:
                    print(f"MCP servers ({len(servers)}):")
                    for srv in servers:
                        state = "connected" if srv.get("connected") else "disconnected"
                        flag = "enabled" if srv.get("enabled") else "disabled"
                        print(f"  {srv['id']}\t{srv.get('name', srv['id'])}\t{flag}\t{state}\ttools: {srv.get('tools_count', 0)}")
                        if srv.get("last_error"):
                            print(f"      error: {srv['last_error']}")
            elif action == "add":
                env: dict[str, str] = {}
                for item in getattr(args, "mcp_env", None) or []:
                    if "=" not in str(item):
                        print("mcp add: --env must be KEY=VALUE", file=sys.stderr)
                        return 1
                    key, value = str(item).split("=", 1)
                    if not key:
                        print("mcp add: --env key is empty", file=sys.stderr)
                        return 1
                    env[key] = value
                headers: dict[str, str] = {}
                for item in getattr(args, "mcp_headers", None) or []:
                    if "=" not in str(item):
                        print("mcp add: --header must be KEY=VALUE", file=sys.stderr)
                        return 1
                    key, value = str(item).split("=", 1)
                    if not key:
                        print("mcp add: --header key is empty", file=sys.stderr)
                        return 1
                    headers[key] = value
                fields: dict[str, Any] = {}
                if getattr(args, "command", None) is not None:
                    fields["command"] = args.command
                if getattr(args, "mcp_url", None) is not None:
                    fields["url"] = args.mcp_url
                if getattr(args, "mcp_transport", None) is not None:
                    fields["transport"] = args.mcp_transport
                if getattr(args, "name", None) is not None:
                    fields["name"] = args.name
                if getattr(args, "mcp_args", None) is not None:
                    fields["args"] = list(args.mcp_args)
                if getattr(args, "mcp_env", None) is not None:
                    fields["env"] = env
                if getattr(args, "mcp_headers", None) is not None:
                    fields["headers"] = headers
                if getattr(args, "mcp_timeout", None) is not None:
                    fields["timeout"] = args.mcp_timeout
                server = await container.mcp.save_server(args.id, fields)
                if want_json:
                    print(json.dumps({"server": server}, ensure_ascii=False, indent=2))
                else:
                    print(f"Saved MCP server '{server['id']}' ({'connected' if server.get('connected') else 'disconnected'})")
                    if server.get("last_error"):
                        print(f"Error: {server['last_error']}", file=sys.stderr)
            elif action == "remove":
                deleted = await container.mcp.delete_server(args.id)
                if want_json:
                    print(json.dumps({"deleted": bool(deleted)}, ensure_ascii=False))
                elif deleted:
                    print(f"Removed MCP server '{args.id}'")
                else:
                    print(f"mcp: MCP server '{args.id}' not found", file=sys.stderr)
                    rc = 1
            elif action == "test":
                result = await container.mcp.test_server(args.id)
                if want_json:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                else:
                    print(f"Test '{args.id}': {'OK' if result.get('ok') else 'FAILED'}")
                    if result.get("tools"):
                        print("Tools: " + ", ".join(result["tools"]))
                    if result.get("error"):
                        print(f"Error: {result['error']}", file=sys.stderr)
                if not result.get("ok"):
                    rc = 1
            elif action in ("enable", "disable"):
                server = await container.mcp.set_enabled(args.id, action == "enable")
                if want_json:
                    print(json.dumps({"server": server}, ensure_ascii=False, indent=2))
                else:
                    print(f"{'Enabled' if action == 'enable' else 'Disabled'} MCP server '{args.id}'")
                    if server.get("last_error"):
                        print(f"Error: {server['last_error']}", file=sys.stderr)
            else:
                print("unknown mcp action", file=sys.stderr)
                return 2
        except McpError as exc:
            print(f"mcp: {exc.message}", file=sys.stderr)
            return 1
        finally:
            try:
                await container.mcp.close()
            except Exception:
                pass
            try:
                await container.plan_runner.stop_all()
            except Exception:
                pass
        return rc

    try:
        return asyncio.run(run())
    finally:
        try:
            container.plans.close()
        except Exception:
            pass
        try:
            container.bots.close()
            container.memory.close()
            container.scheduler_store.close()
        except Exception:
            pass


def cmd_mcp_memory(args: argparse.Namespace) -> int:
    """Run the native KAI memory MCP server on stdin/stdout (for MCP config)."""
    try:
        from kai_tools.mcp_memory_server import resolve_data_dir, run_memory_server
    except ImportError:
        print("kai-tools is not installed. Install it with: pip install -e packages/kai-tools", file=sys.stderr)
        return 2
    chosen = getattr(args, "mcp_memory_data_dir", None) or args.data_dir
    try:
        return int(run_memory_server(data_dir=chosen or resolve_data_dir(None)))
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        print(f"mcp-memory: failed to start ({type(exc).__name__})", file=sys.stderr)
        return 1


def cmd_goal(args: argparse.Namespace) -> int:
    from .container import AppContainer
    from kai_agents import GoalNotFound, GoalValidationError

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=False, recover_state="running_only")
    action = getattr(args, "goal_action", None) or "list"
    want_json = bool(getattr(args, "goal_json", False))
    rc = 0

    async def run() -> int:
        nonlocal rc
        try:
            if action == "start":
                kwargs: dict[str, Any] = {}
                for key, attr in (("max_rounds", "max_rounds"), ("max_seconds", "max_seconds"),
                                  ("max_tokens", "max_tokens")):
                    value = getattr(args, attr, None)
                    if value is not None:
                        kwargs[key] = value
                goal = container.goal_runner.create_goal(args.goal, args.criteria, **kwargs)
                final = await container.goal_runner.run(goal["id"])
                if want_json:
                    print(json.dumps({"goal": final}, ensure_ascii=False, indent=2))
                else:
                    print(f"Goal {final.get('id')} finished: {final.get('status')}")
                    if final.get("error"):
                        print(f"Reason: {final['error']}")
                    for item in final.get("rounds") or []:
                        print(f"  round {item['round_no']}\t[{item['approach']}]\t{item['evidence_status'] or '-'}\tok={item['ok']}")
            elif action in ("resume", "pause", "stop"):
                try:
                    goal_id = int(args.goal_id)
                except (TypeError, ValueError):
                    print(f"goal {action}: id must be an integer", file=sys.stderr)
                    return 1
                if action == "resume":
                    goal = await container.goal_runner.run(goal_id)
                elif action == "pause":
                    goal = await container.goal_runner.pause(goal_id)
                else:
                    goal = await container.goal_runner.stop(goal_id)
                if want_json:
                    print(json.dumps({"goal": goal}, ensure_ascii=False, indent=2))
                else:
                    print(f"Goal {goal.get('id')} {action}: {goal.get('status')}")
                    if goal.get("error"):
                        print(f"Reason: {goal['error']}")
            elif action == "list":
                goals = container.goal_runner.list_goals(limit=50)
                if want_json:
                    print(json.dumps({"goals": goals}, ensure_ascii=False, indent=2))
                else:
                    print(f"Goals ({len(goals)}):")
                    for g in goals:
                        prog = g.get("progress") or {}
                        print(f"  {g['id']}\t{g['status']}\t{prog.get('current_round', 0)}/{prog.get('max_rounds', 0)}\t{g['goal'][:80]}")
            elif action == "show":
                try:
                    goal_id = int(args.goal_id)
                except (TypeError, ValueError):
                    print("goal show: id must be an integer", file=sys.stderr)
                    return 1
                goal = container.goal_runner.get_goal(goal_id)
                if goal is None:
                    print(f"goal: goal '{goal_id}' not found", file=sys.stderr)
                    return 1
                if want_json:
                    print(json.dumps({"goal": goal}, ensure_ascii=False, indent=2))
                else:
                    print(f"# Goal {goal['id']} — {goal['status']}")
                    print(f"Goal: {goal['goal']}")
                    print(f"Done criteria: {goal['done_criteria']}")
                    print(f"Rounds: {goal['current_round']}/{goal['max_rounds']} | tokens: {goal['used_tokens']}/{goal['max_tokens']} | seconds: {goal['used_seconds']:.1f}/{goal['max_seconds']:g}")
                    if goal.get("error"):
                        print(f"Reason: {goal['error']}")
                    for item in goal.get("rounds") or []:
                        print(f"  round {item['round_no']}\t[{item['approach']}]\t{item['evidence_status'] or '-'}\tok={item['ok']}")
            else:
                print("unknown goal action", file=sys.stderr)
                return 2
        except (GoalValidationError, GoalNotFound, ValueError) as exc:
            print(f"goal: {getattr(exc, 'message', None) or exc}", file=sys.stderr)
            return 1
        finally:
            try:
                await container.goal_runner.stop_all()
            except Exception:
                pass
            try:
                await container.plan_runner.stop_all()
            except Exception:
                pass
            try:
                await container.mcp.close()
            except Exception:
                pass
        return rc

    try:
        return asyncio.run(run())
    finally:
        try:
            container.plans.close()
        except Exception:
            pass
        try:
            container.bots.close()
            container.memory.close()
            container.scheduler_store.close()
        except Exception:
            pass


def cmd_backup(args: argparse.Namespace) -> int:
    """Create a checksummed backup archive of KAI databases and configs."""
    from .backup import BackupError, create_backup
    from .container import resolve_data_dir

    data_dir = getattr(args, "backup_data_dir", None) or args.data_dir
    try:
        summary = create_backup(resolve_data_dir(data_dir), args.path)
    except BackupError as exc:
        print(f"backup: {exc.message}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"backup: failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    if bool(getattr(args, "backup_json", False)):
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"Backup created: {summary['path']}")
        print("Files: " + ", ".join(sorted(summary["files"])))
        if summary.get("excluded"):
            print("Excluded: " + "; ".join(str(x) for x in summary["excluded"]))
        print(f"WARNING: {summary['warning']}")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    """Restore a verified backup archive (requires --yes)."""
    from .backup import BackupError, restore_backup
    from .container import resolve_data_dir

    if not bool(getattr(args, "yes", False)):
        print(
            "restore: refusing to replace KAI databases/configs without --yes "
            "(this overwrites current data)",
            file=sys.stderr,
        )
        return 2
    data_dir = getattr(args, "restore_data_dir", None) or args.data_dir
    try:
        summary = restore_backup(resolve_data_dir(data_dir), args.path, confirm=True)
    except BackupError as exc:
        print(f"restore: {exc.message}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"restore: failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    if bool(getattr(args, "restore_json", False)):
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"Restore complete: {summary['data_dir']}")
        print("Restored: " + ", ".join(summary["restored"]))
        print(f"NOTE: {summary['warning']}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve

    serve(host=args.host, port=args.port, data_dir=args.data_dir, workspace=args.workspace, open_browser=args.open)
    return 0


def _add_ui_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--no-color", action="store_true", dest="no_color",
                        default=argparse.SUPPRESS, help="disable colored output")
    parser.add_argument("--quiet", action="store_true", dest="quiet",
                        default=argparse.SUPPRESS, help="suppress non-essential human output")


def build_parser() -> argparse.ArgumentParser:
    p = KaiArgumentParser(prog="kai", description="KAI — Arabic-first autonomous AI agent framework")
    p._kai_root = True
    p.add_argument("--data-dir", default=None, help="KAI data directory (default: %%APPDATA%%\\KAI or ~/.kai)")
    p.add_argument("--workspace", default=None, help="Workspace folder the agent may work in")
    p.add_argument("--no-color", action="store_true", dest="no_color", default=False,
                   help="disable colored output")
    p.add_argument("--quiet", action="store_true", dest="quiet", default=False,
                   help="suppress non-essential human output")
    sub = p.add_subparsers(dest="command")

    hlp = sub.add_parser("help", help="show help for a command")
    hlp.add_argument("command_path", nargs="*", help="command path (e.g. config set)")
    hlp.set_defaults(func=cmd_help)

    v = sub.add_parser("version", help="print version")
    v.set_defaults(func=cmd_version)

    tui_p = sub.add_parser("tui", help="full-screen interactive KAI TUI (or --snapshot preview)")
    tui_p.add_argument("--snapshot", action="store_true", help="render a static screen snapshot and exit (no TTY needed)")
    tui_p.add_argument("--screen", choices=["dashboard", "chat", "tools", "threads", "rooms", "terminal"], default="dashboard",
                       help="snapshot screen (default dashboard)")
    tui_p.add_argument("--width", type=int, default=100, help="snapshot width in columns (default 100)")
    tui_p.add_argument("--height", type=int, default=32, help="snapshot height in rows (default 32)")
    tui_p.add_argument("--plain", action="store_true", help="snapshot without ANSI colors")
    _add_ui_flags(tui_p)
    tui_p.set_defaults(func=cmd_tui)

    st = sub.add_parser("status", help="show KAI status dashboard (read-only)")
    st.add_argument("--json", action="store_true", dest="status_json", default=False, help="print clean JSON")
    _add_ui_flags(st)
    st.set_defaults(func=cmd_status)

    ins = sub.add_parser("insights", help="usage/cost/tool analytics for 7, 30 or 90 days")
    ins.add_argument("--days", type=int, default=7, help="period in days: 7, 30 or 90 (default 7)")
    ins.add_argument("--json", action="store_true", dest="insights_json", default=False, help="print clean JSON")
    _add_ui_flags(ins)
    ins.set_defaults(func=cmd_insights)

    su = sub.add_parser("setup", help="check Ollama/models and choose a default model")
    su.add_argument("--check", action="store_true", help="check only; write nothing")
    su.add_argument("--model", default=None, help="non-interactive model: PROVIDER:MODEL (or MODEL for Ollama)")
    su.add_argument("--json", action="store_true", dest="setup_json", default=False, help="print clean JSON")
    _add_ui_flags(su)
    su.set_defaults(func=cmd_setup)

    tl = sub.add_parser("tools", help="list registered tools and permissions")
    tl.add_argument("tools_action", nargs="?", choices=["list"], default="list", help="action: list")
    tl.add_argument("--json", action="store_true", dest="tools_json", default=False, help="print clean JSON")
    _add_ui_flags(tl)
    tl.set_defaults(func=cmd_tools)

    mem = sub.add_parser("memory", help="memory stats, search and list")
    mem.add_argument("memory_action", nargs="?", choices=["stats", "search", "list", "reflect", "backfill"], default="stats", help="action: stats, search, list, reflect or backfill")
    mem.add_argument("query", nargs="?", default=None, help="search query text")
    mem.add_argument("--limit", type=int, default=20, help="maximum results (1-50)")
    mem.add_argument("--kind", default=None, help="filter by memory kind")
    mem.add_argument("--scope", default=None, help="filter by scope: global, project or session")
    mem.add_argument("--json", action="store_true", dest="memory_json", default=False, help="print clean JSON")
    _add_ui_flags(mem)
    mem.set_defaults(func=cmd_memory)

    tk = sub.add_parser("tasks", help="list real scheduled tasks")
    tk.add_argument("tasks_action", nargs="?", choices=["list"], default="list", help="action: list")
    tk.add_argument("--json", action="store_true", dest="tasks_json", default=False, help="print clean JSON")
    _add_ui_flags(tk)
    tk.set_defaults(func=cmd_tasks)

    sch = sub.add_parser("schedule", help="show real task schedules")
    sch.add_argument("schedule_action", nargs="?", choices=["list"], default="list", help="action: list")
    sch.add_argument("--json", action="store_true", dest="schedule_json", default=False, help="print clean JSON")
    _add_ui_flags(sch)
    sch.set_defaults(func=cmd_schedule)

    cn = sub.add_parser("connections", help="show connections/channels status")
    cn.add_argument("connections_action", nargs="?", choices=["status"], default="status", help="action: status")
    cn.add_argument("--json", action="store_true", dest="connections_json", default=False, help="print clean JSON")
    _add_ui_flags(cn)
    cn.set_defaults(func=cmd_connections)

    gw = sub.add_parser("gateway", help="show local gateway status")
    gw.add_argument("gateway_action", nargs="?", choices=["status"], default="status", help="action: status")
    gw.add_argument("--json", action="store_true", dest="gateway_json", default=False, help="print clean JSON")
    _add_ui_flags(gw)
    gw.set_defaults(func=cmd_gateway)

    cfg = sub.add_parser("config", help="show, get or set settings")
    cfg.add_argument("config_action", nargs="?", choices=["show", "get", "set"], default="show", help="action: show, get or set")
    cfg.add_argument("key", nargs="?", default=None, help="setting key")
    cfg.add_argument("value", nargs="?", default=None, help="new value for set")
    cfg.add_argument("--json", action="store_true", dest="config_json", default=False, help="print clean JSON")
    _add_ui_flags(cfg)
    cfg.set_defaults(func=cmd_config)

    lg = sub.add_parser("logs", help="show recent local KAI logs")
    lg.add_argument("--lines", type=int, default=50, help="number of trailing lines (1-500)")
    lg.add_argument("--json", action="store_true", dest="logs_json", default=False, help="print clean JSON")
    _add_ui_flags(lg)
    lg.set_defaults(func=cmd_logs)

    up = sub.add_parser("update", help="check for KAI updates; optional controlled --install --yes")
    up.add_argument("--check", action="store_true", help="check only; never installs")
    up.add_argument("--install", action="store_true", help="download and install the latest release into <data_dir>/updates")
    up.add_argument("--yes", action="store_true", help="explicit confirmation required with --install")
    up.add_argument("--json", action="store_true", dest="update_json", default=False, help="print clean JSON")
    _add_ui_flags(up)
    up.set_defaults(func=cmd_update)

    comp = sub.add_parser("completion", help="generate shell completion (powershell|bash|zsh)")
    comp.add_argument("shell", help="powershell, bash or zsh")
    comp.add_argument("--json", action="store_true", dest="completion_json", default=False, help="print script as JSON")
    _add_ui_flags(comp)
    comp.set_defaults(func=cmd_completion)

    d = sub.add_parser("doctor", help="check installation, database and Ollama")
    d.add_argument("--json", action="store_true")
    d.set_defaults(func=cmd_doctor)

    m = sub.add_parser("models", help="list, set or test models")
    m.add_argument("models_action", nargs="?", choices=["list", "active", "test"], default="list")
    m.add_argument("value", nargs="?", default=None, help="provider:model for active, provider id for test")
    m.set_defaults(func=cmd_models)

    c = sub.add_parser("chat", help="interactive chat in the terminal")
    c.add_argument("--model", default=None, help="provider:model (default: active model)")
    c.add_argument("--session", default=None)
    c.add_argument("--no-agent", action="store_true", help="disable tools")
    c.add_argument("--skill", action="append", default=None, help="activate a skill by name (repeatable)")
    c.add_argument("--bot", default=None, help="bot id or slug to use (default: the default bot)")
    c.set_defaults(func=cmd_chat)

    bt = sub.add_parser("bots", help="manage KAI bots: list, create, show, edit, delete, templates")
    bt.add_argument("--json", action="store_true", dest="bots_json", default=False)
    bta = bt.add_subparsers(dest="bots_action")
    bt_list = bta.add_parser("list", help="list bots and templates")
    bt_list.add_argument("--json", action="store_true", dest="bots_json", default=argparse.SUPPRESS)
    bt_tpl = bta.add_parser("templates", help="list built-in bot templates")
    bt_tpl.add_argument("--json", action="store_true", dest="bots_json", default=argparse.SUPPRESS)

    def _add_bot_fields(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--name", default=None)
        parser.add_argument("--slug", default=None)
        parser.add_argument("--title", default=None)
        parser.add_argument("--description", default=None)
        parser.add_argument("--persona", default=None)
        parser.add_argument("--model", default=None)
        parser.add_argument("--provider", default=None)
        parser.add_argument("--language", choices=["ar", "en"], default=None)
        parser.add_argument("--approval-policy", choices=["always_ask", "inherit"], default=None)
        parser.add_argument("--workspace-subdir", default=None)
        parser.add_argument("--template", default=None, help="template id to start from or apply")
        parser.add_argument("--skill", action="append", default=None, dest="bot_skill", help="skill name (repeatable)")
        parser.add_argument("--allowed-tool", action="append", default=None, dest="allowed_tool", help="allowed tool name (repeatable)")
        parser.add_argument("--json", action="store_true", dest="bots_json", default=argparse.SUPPRESS)

    bt_create = bta.add_parser("create", help="create a bot (optionally from a template)")
    _add_bot_fields(bt_create)
    bt_show = bta.add_parser("show", help="show one bot")
    bt_show.add_argument("identifier", help="bot id or slug")
    bt_show.add_argument("--json", action="store_true", dest="bots_json", default=argparse.SUPPRESS)
    bt_edit = bta.add_parser("edit", help="edit a bot or apply a template")
    bt_edit.add_argument("identifier", help="bot id or slug")
    _add_bot_fields(bt_edit)
    bt_del = bta.add_parser("delete", help="delete a bot (the default bot cannot be deleted)")
    bt_del.add_argument("identifier", help="bot id or slug")
    bt_del.add_argument("--json", action="store_true", dest="bots_json", default=argparse.SUPPRESS)
    bt.set_defaults(func=cmd_bots)

    t = sub.add_parser(
        "telegram",
        help="run the native Telegram bot bridge (long polling; token from KAI_TELEGRAM_TOKEN or telegram.json)",
        description="Run the native Telegram bot bridge using long polling (no public webhook).",
        epilog='Token: set KAI_TELEGRAM_TOKEN (preferred) or put "token" in <data-dir>/telegram.json. '
               "Never pass the token as a command-line argument. An empty allowlist refuses everyone; "
               "add --allow-user / --allow-chat or KAI_TELEGRAM_ALLOWED_USERS / KAI_TELEGRAM_ALLOWED_CHATS.",
    )
    t.add_argument("--config", default=None, help="path to telegram.json (default: <data-dir>/telegram.json)")
    t.add_argument("--allow-user", action="append", type=int, default=None, help="allowed Telegram user id (repeatable)")
    t.add_argument("--allow-chat", action="append", type=int, default=None, help="allowed Telegram chat id (repeatable)")
    t.add_argument("--poll-timeout", type=float, default=None, help="long-polling timeout in seconds (default: 30)")
    t.add_argument("--approval-timeout", type=float, default=None, help="tool approval timeout in seconds (default: 300)")
    t.add_argument("--once", action="store_true", help="poll one batch of updates, handle them, then exit")
    t.set_defaults(func=cmd_telegram)

    t_sub = t.add_subparsers(dest="telegram_action")
    t_bots = t_sub.add_parser("bots", help="manage multiple Telegram bots (default bot + extra bots)")
    t_bots.add_argument("--json", action="store_true", dest="telegram_bots_json", default=False)
    t_bots_sub = t_bots.add_subparsers(dest="telegram_bots_action")

    def _add_tb_fields(parser: argparse.ArgumentParser, *, for_create: bool) -> None:
        if for_create:
            parser.add_argument("bot_id", nargs="?", default=None, help="bot id (optional; generated when omitted)")
            parser.add_argument("--id", dest="telegram_bot_id", default=None, help="bot id")
        parser.add_argument("--name", default=None)
        parser.add_argument("--token", default=None, help="bot token (never printed back)")
        parser.add_argument("--allowed-user", action="append", type=int, default=None)
        parser.add_argument("--allowed-chat", action="append", type=int, default=None)
        parser.add_argument("--poll-timeout", type=float, default=None)
        parser.add_argument("--approval-timeout", type=float, default=None)
        parser.add_argument("--bot-profile", dest="bot_profile_id", default=None, help="linked KAI bot id or slug")
        parser.add_argument("--session-prefix", dest="session_prefix", default=None)
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--enable", dest="enabled", action="store_true", default=None)
        group.add_argument("--disable", dest="enabled", action="store_false", default=None)
        parser.add_argument("--json", action="store_true", dest="telegram_bots_json", default=argparse.SUPPRESS)

    tb_list = t_bots_sub.add_parser("list", help="list registered Telegram bots (no tokens)")
    tb_list.add_argument("--json", action="store_true", dest="telegram_bots_json", default=argparse.SUPPRESS)
    tb_add = t_bots_sub.add_parser("add", aliases=["create"], help="register a Telegram bot")
    _add_tb_fields(tb_add, for_create=True)
    tb_show = t_bots_sub.add_parser("show", help="show one Telegram bot (no token)")
    tb_show.add_argument("bot_id")
    tb_show.add_argument("--json", action="store_true", dest="telegram_bots_json", default=argparse.SUPPRESS)
    tb_upd = t_bots_sub.add_parser("update", aliases=["edit"], help="update a Telegram bot (empty token keeps it)")
    tb_upd.add_argument("bot_id")
    _add_tb_fields(tb_upd, for_create=False)
    tb_del = t_bots_sub.add_parser("delete", aliases=["remove"], help="delete a Telegram bot")
    tb_del.add_argument("bot_id")
    tb_del.add_argument("--json", action="store_true", dest="telegram_bots_json", default=argparse.SUPPRESS)
    tb_test = t_bots_sub.add_parser("test", help="test a Telegram bot token with getMe")
    tb_test.add_argument("bot_id")
    tb_test.add_argument("--token", default=None, help="optional token to test without saving")
    tb_test.add_argument("--json", action="store_true", dest="telegram_bots_json", default=argparse.SUPPRESS)
    for _tp in (tb_list, tb_add, tb_show, tb_upd, tb_del, tb_test):
        _tp.set_defaults(func=cmd_telegram_bots)
    t_bots.set_defaults(func=cmd_telegram_bots)

    rt = sub.add_parser("retry", help="retry the last failed turn with effect-fence receipts")
    rt.add_argument("session_id_pos", nargs="?", default=None, help="session id (or use --session)")
    rt.add_argument("--session", default=None, help="session id")
    rt.add_argument("--text", default=None, help="optional user text override")
    rt.add_argument("--model", default=None)
    rt.add_argument("--json", action="store_true", dest="retry_json", default=False, help="print clean JSON")
    _add_ui_flags(rt)
    rt.set_defaults(func=cmd_retry)

    rp = sub.add_parser("rpc", help="run a standalone zero-context Python RPC turn")
    rp.add_argument("script", help="script path (or file name inside data_dir/rpc_scripts)")
    rp.add_argument("--args", dest="rpc_args", default="{}", help="JSON object arguments (default {})")
    rp.add_argument("--allow-execute", action="store_true", help="explicitly allow write/execute tools inside the script")
    rp.add_argument("--allowed-tools", nargs="*", default=None, help="optional tool allowlist")
    rp.add_argument("--timeout", type=float, dest="rpc_timeout", default=30.0, help="seconds (1-120)")
    rp.add_argument("--json", action="store_true", dest="rpc_json", default=False, help="print clean JSON")
    _add_ui_flags(rp)
    rp.set_defaults(func=cmd_rpc)

    pl = sub.add_parser("plugins", help="manage local plugins: list, install, enable, disable, uninstall")
    pl.add_argument("plugins_action", nargs="?", choices=["list", "install", "enable", "disable", "uninstall"], default="list")
    pl.add_argument("target", nargs="?", default=None, help="plugin id or local folder/.zip path")
    pl.add_argument("--overwrite", action="store_true", help="replace an installed plugin (install only)")
    pl.add_argument("--json", action="store_true", dest="plugins_json", default=False, help="print clean JSON")
    _add_ui_flags(pl)
    pl.set_defaults(func=cmd_plugins)

    sk = sub.add_parser("skills", help="manage skills: list, show, install, update, enable, disable, uninstall, catalog")
    sk.add_argument("--json", action="store_true", dest="skills_json", default=False)
    ska = sk.add_subparsers(dest="skills_action")
    sk_list = ska.add_parser("list", help="list builtin and installed skills with status")
    sk_list.add_argument("--json", action="store_true", dest="skills_json", default=argparse.SUPPRESS)
    sk_cat = ska.add_parser("catalog", help="list the catalog including disabled and revoked entries")
    sk_cat.add_argument("--json", action="store_true", dest="skills_json", default=argparse.SUPPRESS)
    sk_show = ska.add_parser("show", help="show a skill: metadata, files and SKILL.md text")
    sk_show.add_argument("name")
    sk_show.add_argument("--json", action="store_true", dest="skills_json", default=argparse.SUPPRESS)
    sk_inst = ska.add_parser("install", help="install a skill from a local folder/zip or GitHub owner/repo@commit")
    sk_inst.add_argument("identifier", help="local folder or .zip path, or GitHub owner/repo@<commit>")
    sk_inst.add_argument("--source", choices=["local", "github"], default=None, help="install source (auto-detected when omitted)")
    sk_inst.add_argument("--commit", default=None, help="GitHub commit SHA or ref")
    sk_inst.add_argument("--allow-branch", action="store_true", help="explicitly allow a branch/tag ref (not a commit SHA)")
    sk_inst.add_argument("--allow-dangerous", action="store_true", help="install even if the scanner reports dangerous findings")
    sk_inst.add_argument("--json", action="store_true", dest="skills_json", default=argparse.SUPPRESS)
    sk_upd = ska.add_parser("update", help="update a managed installed skill")
    sk_upd.add_argument("name")
    sk_upd.add_argument("--force", action="store_true", help="replace local modifications (explicit confirmation)")
    sk_upd.add_argument("--allow-dangerous", action="store_true")
    sk_upd.add_argument("--json", action="store_true", dest="skills_json", default=argparse.SUPPRESS)
    sk_dis = ska.add_parser("disable", help="disable a skill reversibly (files stay on disk)")
    sk_dis.add_argument("name")
    sk_dis.add_argument("--json", action="store_true", dest="skills_json", default=argparse.SUPPRESS)
    sk_en = ska.add_parser("enable", help="re-enable a disabled skill")
    sk_en.add_argument("name")
    sk_en.add_argument("--json", action="store_true", dest="skills_json", default=argparse.SUPPRESS)
    sk_un = ska.add_parser("uninstall", help="remove an installed skill (builtin skills cannot be removed)")
    sk_un.add_argument("name")
    sk_un.add_argument("--json", action="store_true", dest="skills_json", default=argparse.SUPPRESS)
    sk_imp = ska.add_parser("improve", help="propose a bounded, evidence-backed skill improvement (review queue only)")
    sk_imp.add_argument("name")
    sk_imp.add_argument("--json", action="store_true", dest="skills_json", default=argparse.SUPPRESS)
    sk.set_defaults(func=cmd_skills)

    ins = sub.add_parser("instincts", help="manage learned instincts (pending/active/rejected)")
    ins.add_argument("instincts_action", nargs="?", choices=["list", "review"], default="list")
    ins.add_argument("target", nargs="?", default=None, help="instinct id (review) or status filter (list)")
    ins.add_argument("decision", nargs="?", default=None, help="active|rejected (review)")
    ins.add_argument("--json", action="store_true", dest="instincts_json", default=False)
    _add_ui_flags(ins)
    ins.set_defaults(func=cmd_instincts)

    bn = sub.add_parser("bench", help="run the local deterministic benchmark suite")
    bn.add_argument("--suite", default="local")
    bn.add_argument("--limit", type=int, default=None)
    bn.add_argument("--mock", action="store_true", default=True, help="use deterministic mock answers (default)")
    bn.add_argument("--live", action="store_true", help="run with the configured model instead of mock")
    bn.add_argument("--json", action="store_true", dest="bench_json", default=False)
    _add_ui_flags(bn)
    bn.set_defaults(func=cmd_bench)

    rt = sub.add_parser("route", help="inspect deterministic task routing (class + model chain)")
    rt.add_argument("--json", action="store_true", dest="route_json", default=False)
    rta = rt.add_subparsers(dest="route_action")
    rtp = rta.add_parser("preview", help="preview classification and selected model for a message")
    rtp.add_argument("text", help="user message text to classify")
    rtp.add_argument("--json", action="store_true", dest="route_json", default=argparse.SUPPRESS)
    rt.set_defaults(func=cmd_route)

    pl = sub.add_parser("plan", help="manage TaskGraph plans: run, list, show")
    pl.add_argument("--json", action="store_true", dest="plan_json", default=False)
    pla = pl.add_subparsers(dest="plan_action")
    pl_run = pla.add_parser("run", help="create a plan from a JSON file and wait for it to finish")
    pl_run.add_argument("file", help="path to plan JSON {goal, nodes, max_parallel?}")
    pl_run.add_argument("--json", action="store_true", dest="plan_json", default=argparse.SUPPRESS)
    pl_list = pla.add_parser("list", help="list saved plans")
    pl_list.add_argument("--json", action="store_true", dest="plan_json", default=argparse.SUPPRESS)
    pl_show = pla.add_parser("show", help="show one plan and its nodes")
    pl_show.add_argument("plan_id", help="plan id")
    pl_show.add_argument("--json", action="store_true", dest="plan_json", default=argparse.SUPPRESS)
    pl.set_defaults(func=cmd_plan)

    pl_res = pla.add_parser("resume", aliases=["rerun"], help="re-run a saved plan from the beginning and wait")
    pl_res.add_argument("plan_id", help="plan id")
    pl_res.add_argument("--json", action="store_true", dest="plan_json", default=argparse.SUPPRESS)

    mp = sub.add_parser("mcp", help="manage local MCP servers (stdio or http)")
    mp.add_argument("--json", action="store_true", dest="mcp_json", default=False)
    mpa = mp.add_subparsers(dest="mcp_action")
    ml = mpa.add_parser("list", help="list configured MCP servers and connection states")
    ml.add_argument("--json", action="store_true", dest="mcp_json", default=argparse.SUPPRESS)
    ma = mpa.add_parser("add", help="add or update an MCP server (stdio command or http url)")
    ma.add_argument("id")
    ma.add_argument("--command", default=None)
    ma.add_argument("--arg", action="append", default=None, dest="mcp_args")
    ma.add_argument("--env", action="append", default=None, dest="mcp_env")
    ma.add_argument("--url", default=None, dest="mcp_url")
    ma.add_argument("--header", action="append", default=None, dest="mcp_headers")
    ma.add_argument("--transport", default=None, dest="mcp_transport", choices=("auto", "stdio", "http"))
    ma.add_argument("--name", default=None)
    ma.add_argument("--timeout", type=float, default=None, dest="mcp_timeout")
    ma.add_argument("--json", action="store_true", dest="mcp_json", default=argparse.SUPPRESS)
    mr = mpa.add_parser("remove", help="remove an MCP server")
    mr.add_argument("id")
    mr.add_argument("--json", action="store_true", dest="mcp_json", default=argparse.SUPPRESS)
    mt = mpa.add_parser("test", help="test an MCP server handshake and list tools")
    mt.add_argument("id")
    mt.add_argument("--json", action="store_true", dest="mcp_json", default=argparse.SUPPRESS)
    me = mpa.add_parser("enable", help="enable and connect an MCP server")
    me.add_argument("id")
    me.add_argument("--json", action="store_true", dest="mcp_json", default=argparse.SUPPRESS)
    md = mpa.add_parser("disable", help="disconnect and disable an MCP server")
    md.add_argument("id")
    md.add_argument("--json", action="store_true", dest="mcp_json", default=argparse.SUPPRESS)
    mp.set_defaults(func=cmd_mcp)

    gl = sub.add_parser("goal", help="manage persistent goals: start, list, show")
    gl.add_argument("--json", action="store_true", dest="goal_json", default=False)
    gla = gl.add_subparsers(dest="goal_action")
    gl_start = gla.add_parser("start", help="create a persistent goal, run it and wait for the final status")
    gl_start.add_argument("--goal", required=True)
    gl_start.add_argument("--criteria", required=True)
    gl_start.add_argument("--max-rounds", type=int, default=None, dest="max_rounds")
    gl_start.add_argument("--max-seconds", type=float, default=None, dest="max_seconds")
    gl_start.add_argument("--max-tokens", type=int, default=None, dest="max_tokens")
    gl_start.add_argument("--json", action="store_true", dest="goal_json", default=argparse.SUPPRESS)
    gl_list = gla.add_parser("list", help="list persistent goals with progress")
    gl_list.add_argument("--json", action="store_true", dest="goal_json", default=argparse.SUPPRESS)
    gl_show = gla.add_parser("show", help="show one goal and its rounds")
    gl_show.add_argument("goal_id", help="goal id")
    gl_show.add_argument("--json", action="store_true", dest="goal_json", default=argparse.SUPPRESS)
    gl.set_defaults(func=cmd_goal)

    gl_res = gla.add_parser("resume", help="resume an interrupted/paused goal and wait for completion")
    gl_res.add_argument("goal_id", help="goal id")
    gl_res.add_argument("--json", action="store_true", dest="goal_json", default=argparse.SUPPRESS)
    gl_pause = gla.add_parser("pause", help="pause a persistent goal")
    gl_pause.add_argument("goal_id", help="goal id")
    gl_pause.add_argument("--json", action="store_true", dest="goal_json", default=argparse.SUPPRESS)
    gl_stop = gla.add_parser("stop", help="stop a persistent goal")
    gl_stop.add_argument("goal_id", help="goal id")
    gl_stop.add_argument("--json", action="store_true", dest="goal_json", default=argparse.SUPPRESS)

    mm = sub.add_parser(
        "mcp-memory",
        help="run the native KAI memory MCP server on stdin/stdout (JSON-RPC 2.0)",
    )
    mm.add_argument("--data-dir", default=None, dest="mcp_memory_data_dir",
                    help="KAI data directory (default: --data-dir, KAI_DATA_DIR, %%APPDATA%%\\KAI or ~/.kai)")
    mm.set_defaults(func=cmd_mcp_memory)

    bk = sub.add_parser("backup", help="create a checksummed backup archive (databases + configs; secrets excluded)")
    bk.add_argument("path", help="destination .zip archive path")
    bk.add_argument("--data-dir", dest="backup_data_dir", default=None, help="KAI data directory")
    bk.add_argument("--json", action="store_true", dest="backup_json", default=False)
    bk.set_defaults(func=cmd_backup)

    rs = sub.add_parser("restore", help="restore a backup archive (requires --yes; verifies checksums first)")
    rs.add_argument("path", help="backup .zip archive path")
    rs.add_argument("--yes", action="store_true", help="confirm replacing current databases/configs")
    rs.add_argument("--data-dir", dest="restore_data_dir", default=None, help="KAI data directory")
    rs.add_argument("--json", action="store_true", dest="restore_json", default=False)
    rs.set_defaults(func=cmd_restore)

    s = sub.add_parser("serve", help="run the gateway and desktop web UI")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--open", action="store_true", help="open the UI in the default browser")
    s.set_defaults(func=cmd_serve)
    return p


def main(argv: list[str] | None = None) -> int:
    _utf8_stdio()
    raw = list(sys.argv[1:] if argv is None else argv)
    no_color_flag = "--no-color" in raw
    quiet_flag = "--quiet" in raw
    parse_argv = [item for item in raw if item not in ("--no-color", "--quiet")]
    set_no_color_override(True if no_color_flag else None)
    parser = build_parser()
    args = parser.parse_args(parse_argv)
    args.no_color = bool(no_color_flag or getattr(args, "no_color", False))
    args.quiet = bool(quiet_flag or getattr(args, "quiet", False))
    args._parser = parser
    if not getattr(args, "func", None):
        from .tui_app import _tui_can_run_interactive
        if _tui_can_run_interactive():
            return int(cmd_tui(args))
        parser.print_help()
        return 0
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        try:
            print()
        except Exception:
            pass
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
