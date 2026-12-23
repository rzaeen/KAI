"""KAI command line interface: serve, chat, telegram, skills, doctor, models, version."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from typing import Any

from .container import KAI_VERSION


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

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=False)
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
    container.memory.close()
    container.scheduler_store.close()
    return return_code


def cmd_models(args: argparse.Namespace) -> int:
    from .container import AppContainer

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=False)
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
    container.memory.close()
    container.scheduler_store.close()
    return rc


def cmd_chat(args: argparse.Namespace) -> int:
    from .container import AppContainer
    from kai_core.permissions import ApprovalRequest

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=True)

    async def main() -> int:
        await container.startup()
        session_id = args.session or uuid.uuid4().hex[:16]
        agent_mode = not args.no_agent
        print(f"KAI {KAI_VERSION} — session {session_id}")
        print(f"Model: {container.router.active_provider}:{container.router.active_model or '(none)'} | agent mode: {'on' if agent_mode else 'off'}")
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
                                                   skill_names=args.skill or None):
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
            except Exception as e:
                print(f"\n  ! {type(e).__name__}: {e}")
            print()
        await container.shutdown()
        return 0

    return asyncio.run(main())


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

    container = AppContainer(args.data_dir, args.workspace, start_scheduler=False)
    rc = 0
    action = getattr(args, "skills_action", None) or "list"
    want_json = bool(getattr(args, "skills_json", False))

    def emit_error(exc: Exception) -> int:
        print(f"skills: {getattr(exc, 'message', None) or exc}", file=sys.stderr)
        return 1

    try:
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


def cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve

    serve(host=args.host, port=args.port, data_dir=args.data_dir, workspace=args.workspace, open_browser=args.open)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kai", description="KAI — Arabic-first autonomous AI agent framework")
    p.add_argument("--data-dir", default=None, help="KAI data directory (default: %%APPDATA%%\\KAI or ~/.kai)")
    p.add_argument("--workspace", default=None, help="Workspace folder the agent may work in")
    sub = p.add_subparsers(dest="command")

    v = sub.add_parser("version", help="print version")
    v.set_defaults(func=cmd_version)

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
    c.set_defaults(func=cmd_chat)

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
    sk.set_defaults(func=cmd_skills)

    s = sub.add_parser("serve", help="run the gateway and desktop web UI")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--open", action="store_true", help="open the UI in the default browser")
    s.set_defaults(func=cmd_serve)
    return p


def main(argv: list[str] | None = None) -> int:
    _utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
