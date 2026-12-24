"""Original KAI terminal presentation layer: brand, rich help, panels and tables.

This module is intentionally self-contained and uses only the public argparse
model plus ``rich``. It does not print secrets, never uses emoji, and keeps
plain output clean when the output stream is not a terminal or color is
disabled via ``--no-color`` / ``NO_COLOR``.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sys
from typing import Any, Iterable

from rich import box
from rich.align import Align
from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text
from rich.theme import Theme

from .container import KAI_VERSION

# ── original KAI visual identity ─────────────────────────────────────────────
KAI_LOGO = (
    "  ██╗  ██╗  █████╗  ██╗",
    "  ██║ ██╔╝ ██╔══██╗ ██║",
    "  █████╔╝  ███████║ ██║",
    "  ██╔═██╗  ██╔══██║ ██║",
    "  ██║  ██╗ ██║  ██║ ██╗",
    "  ╚═╝  ╚═╝ ╚═╝  ╚═╝ ╚═╝",
)

KAI_THEME = Theme({
    "kai.brand": "bold bright_cyan",
    "kai.accent": "cyan",
    "kai.azure": "deep_sky_blue1",
    "kai.heading": "bold bright_cyan",
    "kai.cmd": "bold cyan",
    "kai.opt": "bold white",
    "kai.value": "white",
    "kai.dim": "grey58",
    "kai.muted": "grey42",
    "kai.ok": "bold bright_green",
    "kai.warn": "bold bright_yellow",
    "kai.error": "bold bright_red",
    "kai.border": "cyan",
})

TAGLINE_AR = "وكيل ذكاء اصطناعي محلي أولاً — عربية أولاً"
TAGLINE_EN = "Local-first, Arabic-first AI agent runtime"

# Original bilingual command catalogue used by the grouped home screen.
COMMAND_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("البدء · Start", (
        "tui", "help", "version", "status", "setup", "doctor", "models", "config", "completion", "insights", "rpc",
    )),
    ("الوكيل · Agent", (
        "chat", "retry", "tools", "memory", "skills", "plugins", "bots", "route",
    )),
    ("الأتمتة · Automation", (
        "plan", "goal", "tasks", "schedule",
    )),
    ("التكاملات · Integrations", (
        "telegram", "connections", "mcp", "mcp-memory", "gateway",
    )),
    ("البيانات والاسترداد · Data & recovery", (
        "backup", "restore",
    )),
    ("الخدمة · Service", (
        "serve", "logs", "update",
    )),
)

COMMAND_DESCRIPTIONS: dict[str, str] = {
    "help": "مساعدة الأوامر · Show help for a command",
    "version": "عرض الإصدار · Show KAI version",
    "tui": "واجهة طرفية تفاعلية كاملة مع لقطة --snapshot · Full-screen interactive terminal UI (+ --snapshot)",
    "status": "لوحة حالة النظام والبيانات · System and data status dashboard",
    "insights": "تحليلات الاستخدام والتكلفة والأدوات · Usage, cost and tool analytics",
    "rpc": "دور RPC مستقل بلا سياق محادثة · Standalone zero-context RPC turn",
    "retry": "إعادة آخر دور مع منع تكرار الأدوات ذات الأثر · Retry last turn using effect-fence receipts",
    "setup": "معالج إعداد النموذج وOllama · Setup wizard (Ollama/model)",
    "doctor": "فحص التثبيت وقواعد البيانات · Installation and database checks",
    "models": "قائمة النماذج أو تعيين النشط أو فحصه · List, set or test models",
    "config": "قراءة وتعديل الإعدادات · Read/write settings",
    "completion": "إكمال أوامر الصدفة · Generate shell completion",
    "chat": "محادثة تفاعلية في الطرفية · Interactive chat in the terminal",
    "tools": "الأدوات المسجلة فعلياً · Registered tools and permissions",
    "memory": "إحصاءات وبحث وقائمة الذاكرة · Memory stats, search and list",
    "skills": "إدارة المهارات والكتالوج · Manage skills and catalog",
    "bots": "إدارة بوتات KAI · Manage KAI bots",
    "route": "معاينة توجيه المهام والنماذج · Preview task routing",
    "plan": "إدارة خطط TaskGraph · Manage TaskGraph plans",
    "goal": "إدارة الأهداف الدائمة · Manage persistent goals",
    "tasks": "المهام المجدولة الحقيقية · Scheduled tasks",
    "schedule": "جدولة المهام الحقيقية · Real task schedules",
    "telegram": "جسر تلغرام الأصلي · Native Telegram bridge",
    "connections": "حالة القنوات والتكاملات · Channel and integration status",
    "mcp": "إدارة خوادم MCP · Manage MCP servers",
    "mcp-memory": "خادم MCP لذاكرة KAI عبر stdio · Native KAI memory MCP server",
    "gateway": "حالة البوابة المحلية · Local gateway status",
    "backup": "إنشاء نسخة احتياطية موثقة · Create a verified backup",
    "restore": "استعادة نسخة احتياطية · Restore a verified backup",
    "serve": "تشغيل البوابة وواجهة الويب · Run the gateway and web UI",
    "logs": "آخر سجلات KAI المحلية · Recent local KAI logs",
    "update": "فحص التحديثات · Check for updates",
    "telegram bots": "إدارة بوتات تلغرام المتعددة · Manage multiple Telegram bots",
    "telegram bots list": "سرد بوتات تلغرام المسجلة · List registered Telegram bots",
    "telegram bots add": "تسجيل بوت تلغرام · Register a Telegram bot",
    "telegram bots show": "عرض بوت تلغرام دون توكن · Show one Telegram bot (no token)",
    "telegram bots update": "تعديل بوت تلغرام · Update a Telegram bot",
    "telegram bots delete": "حذف بوت تلغرام · Delete a Telegram bot",
    "telegram bots test": "فحص توكن بوت عبر getMe · Test a Telegram token with getMe",
    "skills list": "سرد المهارات · List skills",
    "skills catalog": "سرد الكتالوج · List the skill catalog",
    "skills show": "عرض تفاصيل مهارة · Show one skill",
    "skills install": "تثبيت مهارة · Install a skill",
    "skills update": "تحديث مهارة · Update a skill",
    "skills disable": "تعطيل مهارة · Disable a skill",
    "skills enable": "تفعيل مهارة · Enable a skill",
    "skills uninstall": "إزالة مهارة · Uninstall a skill",
    "plan list": "سرد الخطط المحفوظة · List saved plans",
    "plan show": "عرض خطة وعقدها · Show one plan",
    "plan run": "تشغيل خطة من ملف JSON · Run a plan from JSON",
    "plan resume": "إعادة تشغيل خطة محفوظة · Re-run a saved plan",
    "goal start": "بدء هدف دائم · Start a persistent goal",
    "goal list": "سرد الأهداف الدائمة · List persistent goals",
    "goal show": "عرض هدف وجولاته · Show one goal",
    "goal resume": "استئناف هدف · Resume a goal",
    "goal pause": "إيقاف هدف مؤقتاً · Pause a goal",
    "goal stop": "إيقاف هدف · Stop a goal",
    "mcp list": "سرد خوادم MCP · List MCP servers",
    "mcp add": "إضافة خادم MCP · Add an MCP server",
    "mcp remove": "إزالة خادم MCP · Remove an MCP server",
    "mcp test": "فحص خادم MCP · Test an MCP server",
    "mcp enable": "تفعيل خادم MCP · Enable an MCP server",
    "mcp disable": "تعطيل خادم MCP · Disable an MCP server",
    "config show": "عرض جميع الإعدادات · Show all settings",
    "config get": "قراءة إعداد واحد · Read one setting",
    "config set": "تعديل إعداد واحد · Update one setting",
    "memory stats": "إحصاءات الذاكرة · Memory statistics",
    "memory search": "بحث في الذكريات · Search memories",
    "memory list": "سرد الذكريات · List memories",
    "tasks list": "سرد المهام المجدولة · List scheduled tasks",
    "schedule list": "سرد الجدولة الحقيقية · List real schedules",
    "connections status": "حالة الاتصالات · Connections status",
    "gateway status": "حالة البوابة · Gateway status",
    "setup check": "فحص الإعداد دون تعديل · Check setup without writing",
}

_NO_COLOR_OVERRIDE: bool | None = None
_WIDTH = 80


def set_no_color_override(value: bool | None) -> None:
    global _NO_COLOR_OVERRIDE
    _NO_COLOR_OVERRIDE = value


def no_color_active(no_color: bool | None = None) -> bool:
    if no_color:
        return True
    if _NO_COLOR_OVERRIDE:
        return True
    return os.environ.get("NO_COLOR") is not None


def _stdout_is_tty() -> bool:
    try:
        return bool(sys.stdout.isatty())
    except Exception:
        return False


def _terminal_width(default: int = _WIDTH) -> int:
    try:
        columns = shutil.get_terminal_size((default, 24)).columns
    except Exception:
        columns = default
    if columns <= 0:
        columns = default
    # Keep the compact 80-column layout on wide terminals, and shrink safely
    # on narrow ones so tables/help never overflow.
    return max(60, min(default, columns)) if _stdout_is_tty() else default


def make_console(args: Any = None, *, file: Any = None, width: int | None = None,
                 force_terminal: bool | None = None,
                 no_color: bool | None = None) -> Console:
    stream = file if file is not None else sys.stdout
    disabled = no_color_active(no_color if no_color is not None else getattr(args, "no_color", False))
    if force_terminal is None:
        force_terminal = (file is None and _stdout_is_tty() and not disabled)
    if disabled:
        force_terminal = False
    color_system = "truecolor" if (force_terminal and not disabled) else None
    if width is None:
        width = _WIDTH if file is not None else _terminal_width()
    return Console(
        file=stream,
        width=width,
        force_terminal=bool(force_terminal),
        color_system=color_system,
        no_color=disabled,
        emoji=False,
        markup=True,
        highlight=False,
        theme=KAI_THEME,
    )


def get_console(args: Any = None, *, quiet: bool | None = None) -> Console:
    return make_console(args)


def print_json(data: Any) -> None:
    """Clean JSON to stdout with no rich decoration or ANSI codes."""
    sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n")
    try:
        sys.stdout.flush()
    except Exception:
        pass


def _text(value: Any, style: str | None = None) -> Text:
    return Text(str(value if value is not None else ""), style=style)


def print_error(message: Any, args: Any = None, *, hint: str | None = None) -> None:
    console = make_console(args, file=sys.stderr, width=_WIDTH if not _stdout_is_tty() else _terminal_width())
    body = Text()
    body.append("✖ ", style="kai.error")
    body.append(str(message), style="kai.error")
    if hint:
        body.append("\n")
        body.append(str(hint), style="kai.dim")
    console.print(Panel(body, border_style="kai.error", box=box.ROUNDED, padding=(0, 1)))


def print_success(message: Any, args: Any = None, *, detail: str | None = None) -> None:
    if getattr(args, "quiet", False):
        return
    console = make_console(args)
    body = Text()
    body.append("● ", style="kai.ok")
    body.append(str(message), style="kai.ok")
    if detail:
        body.append("\n")
        body.append(str(detail), style="kai.value")
    console.print(Panel(body, border_style="kai.ok", box=box.ROUNDED, padding=(0, 1)))


def print_warning(message: Any, args: Any = None, *, detail: str | None = None) -> None:
    console = make_console(args)
    body = Text()
    body.append("▲ ", style="kai.warn")
    body.append(str(message), style="kai.warn")
    if detail:
        body.append("\n")
        body.append(str(detail), style="kai.value")
    console.print(Panel(body, border_style="kai.warn", box=box.ROUNDED, padding=(0, 1)))


def print_info(message: Any, args: Any = None) -> None:
    if getattr(args, "quiet", False):
        return
    console = make_console(args)
    if isinstance(message, str):
        console.print(message, markup=False, highlight=False)
    else:
        console.print(message)


def status_mark(ok: bool, *, true_text: str = "متصل", false_text: str = "غير متصل") -> Text:
    """Text status indicator: filled/hollow circle, no emoji."""
    if ok:
        return Text(f"● {true_text}", style="kai.ok")
    return Text(f"○ {false_text}", style="kai.dim")


def make_table(*, title: str | None = None, headers: Iterable[str] = (),
               box_style: Any = box.SIMPLE_HEAD, expand: bool = True) -> Table:
    table = Table(
        title=_text(title, "kai.heading") if title else None,
        box=box_style,
        border_style="kai.border",
        header_style="kai.heading",
        style="kai.value",
        show_lines=False,
        show_edge=False,
        expand=expand,
        padding=(0, 1),
        pad_edge=False,
    )
    for header in headers:
        table.add_column(str(header))
    return table


def _command_help_map(sub_action: argparse._SubParsersAction) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for action in getattr(sub_action, "_choices_actions", []) or []:
        dest = getattr(action, "dest", None)
        if dest:
            mapping[str(dest)] = str(getattr(action, "help", "") or "")
    return mapping


def _expand_help(parser: argparse.ArgumentParser, action: argparse.Action) -> str:
    raw = getattr(action, "help", "") or ""
    if not raw:
        return ""
    try:
        formatter = parser._get_formatter()
        return str(formatter._expand_help(action))
    except Exception:
        return str(raw).replace("%%", "%")


def _option_label(parser: argparse.ArgumentParser, action: argparse.Action) -> str:
    if action.option_strings:
        label = ", ".join(action.option_strings)
        if action.nargs != 0:
            metavar = action.metavar
            if isinstance(metavar, tuple):
                metavar = " ".join(str(m) for m in metavar)
            if metavar is None:
                if action.type is int:
                    metavar = "INT"
                elif action.type is float:
                    metavar = "NUM"
                elif action.choices:
                    choices = ",".join(str(c) for c in action.choices)
                    metavar = "{" + choices + "}" if len(choices) <= 20 else "TEXT"
                else:
                    metavar = "TEXT"
            if metavar:
                label += f" {metavar}"
        return label
    metavar = action.metavar or action.dest
    return str(metavar)


def _subcommands(parser: argparse.ArgumentParser) -> argparse._SubParsersAction | None:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action
    return None


def _path_key(parser: argparse.ArgumentParser) -> str:
    prog = str(parser.prog or "kai").strip()
    parts = prog.split()
    if parts and parts[0] == "kai":
        parts = parts[1:]
    return " ".join(parts)


def _print_brand_header(console: Console, parser: argparse.ArgumentParser, *, compact: bool = False) -> None:
    header = Text()
    header.append("KAI CLI", style="kai.heading")
    header.append(f"  ·  {parser.prog}", style="kai.dim")
    console.print(header)
    key = _path_key(parser)
    desc = COMMAND_DESCRIPTIONS.get(key)
    if not desc and key:
        # Fall back to the first matching prefix (useful for deep subcommands).
        for candidate, value in sorted(COMMAND_DESCRIPTIONS.items(), key=lambda x: -len(x[0])):
            if key.startswith(candidate + " "):
                desc = value
                break
    if desc:
        console.print(Text(desc, style="kai.accent"))
    if not compact:
        console.print(Rule(style="kai.muted"))


def _render_root_help(console: Console, parser: argparse.ArgumentParser) -> None:
    logo_text = Text()
    for index, line in enumerate(KAI_LOGO):
        logo_text.append(line + ("\n" if index < len(KAI_LOGO) - 1 else ""),
                         style="kai.brand" if index < 3 else "kai.azure")
    console.print(Panel(Align.center(logo_text), border_style="kai.border",
                        box=box.ROUNDED, padding=(0, 2)))
    version_line = Text(justify="center")
    version_line.append("KAI", style="kai.heading")
    version_line.append(f"  v{KAI_VERSION}", style="kai.accent")
    version_line.append("   ·   ", style="kai.muted")
    version_line.append(TAGLINE_EN, style="kai.value")
    console.print(version_line)
    console.print(Align.center(Text(TAGLINE_AR, style="kai.accent")))
    console.print(Align.center(Text("KAI — Arabic-first autonomous AI agent framework", style="kai.dim")))
    console.print(Rule(style="kai.muted"))

    sub_action = _subcommands(parser)
    choices = dict(sub_action.choices) if sub_action is not None else {}
    help_map = _command_help_map(sub_action) if sub_action is not None else {}

    # Build the command groups, then append any command not explicitly grouped.
    grouped: set[str] = set()
    groups: list[tuple[str, list[str]]] = []
    for title, names in COMMAND_GROUPS:
        available = [name for name in names if name in choices]
        if available:
            groups.append((title, available))
            grouped.update(available)
    leftovers = [name for name in choices if name not in grouped]
    if leftovers:
        groups.append(("أخرى · Other", leftovers))

    for title, names in groups:
        console.print(Text(title, style="kai.heading"))
        table = Table.grid(padding=(0, 1), expand=True)
        table.add_column(width=19, no_wrap=True)
        table.add_column(width=57, overflow="fold")
        for name in names:
            description = (
                COMMAND_DESCRIPTIONS.get(name)
                or help_map.get(name)
                or str(choices[name].description or choices[name].format_usage().strip())
            )
            table.add_row(Text(name, style="kai.cmd"), Text(description, style="kai.value"))
        console.print(table)
        console.print()

    console.print(Text("الخيارات العامة · Global options", style="kai.heading"))
    opt_table = Table.grid(padding=(0, 1), expand=True)
    opt_table.add_column(width=23, no_wrap=True)
    opt_table.add_column(width=53, overflow="fold")
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            continue
        if action.option_strings and action.dest == "help":
            continue
        opt_table.add_row(Text(_option_label(parser, action), style="kai.opt"),
                          Text(_expand_help(parser, action), style="kai.value"))
    console.print(opt_table)
    console.print()
    console.print(Text("أمثلة · Examples", style="kai.heading"))
    examples = (
        "kai status                    لوحة الحالة",
        "kai setup --check             فحص الإعداد دون تعديل",
        "kai config set theme light    حفظ إعداد",
        "kai memory search قهوة        بحث في الذاكرة",
        "kai help <command>            مساعدة أمر",
    )
    for line in examples:
        console.print(Text("  " + line, style="kai.value"))
    console.print()
    console.print(Text("استخدم kai help <command> لعرض تفاصيل أي أمر. · Use kai help <command>.",
                      style="kai.dim"))


def _render_subcommand_help(console: Console, parser: argparse.ArgumentParser) -> None:
    _print_brand_header(console, parser)
    if parser.description:
        console.print(Panel(Text(str(parser.description), style="kai.value"),
                            border_style="kai.border", box=box.ROUNDED, padding=(0, 1)))
        console.print()
    console.print(Text("الاستخدام · Usage", style="kai.heading"))
    try:
        usage = parser.format_usage().strip()
    except Exception:
        usage = f"usage: {parser.prog} ..."
    console.print(Text("  " + usage, style="kai.accent"))
    console.print()

    positionals: list[argparse.Action] = []
    options: list[argparse.Action] = []
    sub_action: argparse._SubParsersAction | None = None
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            sub_action = action
        elif action.option_strings:
            options.append(action)
        else:
            positionals.append(action)

    if positionals:
        console.print(Text("الوسائط · Arguments", style="kai.heading"))
        table = Table.grid(padding=(0, 1), expand=True)
        table.add_column(width=23, no_wrap=True)
        table.add_column(width=53, overflow="fold")
        for action in positionals:
            table.add_row(Text(_option_label(parser, action), style="kai.opt"),
                          Text(_expand_help(parser, action), style="kai.value"))
        console.print(table)
        console.print()

    if options:
        console.print(Text("الخيارات · Options", style="kai.heading"))
        table = Table.grid(padding=(0, 1), expand=True)
        table.add_column(width=30, no_wrap=True)
        table.add_column(width=46, overflow="fold")
        for action in options:
            table.add_row(Text(_option_label(parser, action), style="kai.opt"),
                          Text(_expand_help(parser, action), style="kai.value"))
        console.print(table)
        console.print()

    if sub_action is not None:
        console.print(Text("الأوامر الفرعية · Subcommands", style="kai.heading"))
        help_map = _command_help_map(sub_action)
        table = Table.grid(padding=(0, 1), expand=True)
        table.add_column(width=23, no_wrap=True)
        table.add_column(width=53, overflow="fold")
        seen: set[int] = set()
        for name, target in sub_action.choices.items():
            if id(target) in seen:
                continue
            seen.add(id(target))
            aliases = [alias for alias, obj in sub_action.choices.items() if obj is target and alias != name]
            label = name + (f", {', '.join(aliases)}" if aliases else "")
            desc = (COMMAND_DESCRIPTIONS.get(_path_key(target) or "")
                    or help_map.get(name) or "")
            if not desc:
                cmd_help = _command_help_map(sub_action).get(name, "")
                desc = str(cmd_help or getattr(target, "description", "") or "")
            table.add_row(Text(label, style="kai.cmd"), Text(str(desc), style="kai.value"))
        console.print(table)
        console.print()
        console.print(Text("استخدم kai help <command> [subcommand] ... للتفاصيل.", style="kai.dim"))
        console.print()

    if parser.epilog:
        console.print(Panel(Text(str(parser.epilog), style="kai.value"),
                            border_style="kai.muted", box=box.ROUNDED, padding=(0, 1)))


def render_help_text(parser: argparse.ArgumentParser, *, width: int = _WIDTH) -> str:
    no_color = no_color_active()
    interactive = _stdout_is_tty() and not no_color
    buffer = io.StringIO()
    console = make_console(file=buffer, width=width, force_terminal=interactive,
                           no_color=no_color)
    if getattr(parser, "_kai_root", False):
        _render_root_help(console, parser)
    else:
        _render_subcommand_help(console, parser)
    rendered = "\n".join(line.rstrip() for line in buffer.getvalue().splitlines())
    if not rendered.endswith("\n"):
        rendered += "\n"
    return rendered


class KaiArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that keeps parsing semantics but renders KAI rich help."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._kai_root = False

    def format_help(self) -> str:
        return render_help_text(self)


__all__ = [
    "KAI_LOGO", "KAI_THEME", "KAI_VERSION", "TAGLINE_AR", "TAGLINE_EN",
    "COMMAND_GROUPS", "COMMAND_DESCRIPTIONS", "KaiArgumentParser",
    "set_no_color_override", "no_color_active", "make_console", "get_console",
    "print_json", "print_error", "print_success", "print_warning", "print_info",
    "status_mark", "make_table", "render_help_text",
]
