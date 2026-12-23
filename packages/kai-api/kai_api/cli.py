"""KAI command line interface: serve, chat, doctor, models, version."""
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
