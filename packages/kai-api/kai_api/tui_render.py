"""Rich full-screen renderer for the KAI TUI (original KAI visual identity).

Renders a complete fixed-size screen as plain text or ANSI and powers both the
interactive runtime and ``kai tui --snapshot``. No emoji are used and the
palette stays in KAI cyan / azure / silver tones.
"""
from __future__ import annotations

import io
from typing import Any, Iterable

from rich import box
from rich.console import Console, Group
from rich.layout import Layout
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.theme import Theme
from rich.cells import cell_len

from .tui_core import (
    INTERNAL_COMMANDS,
    KAI_WELCOME,
    BackgroundTask,
    DashboardData,
    PendingApproval,
    PendingConfirmation,
    SkillGroup,
    ToolGroup,
    ToolRun,
    ToolSelectorState,
    TuiController,
    TuiMessage,
    format_duration,
    format_tokens,
    summarize_output,
)

KAI_VERSION_FALLBACK = "0.1.0"

TUI_THEME = Theme({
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
    "tui.brand": "bold bright_cyan",
    "tui.accent": "cyan",
    "tui.azure": "deep_sky_blue1",
    "tui.heading": "bold bright_cyan",
    "tui.silver": "grey85",
    "tui.dim": "grey58",
    "tui.muted": "grey42",
    "tui.border": "deep_sky_blue1",
    "tui.border2": "cyan",
    "tui.ok": "bold cyan",
    "tui.err": "bold bright_red",
    "tui.warn": "bold bright_white",
    "tui.selected": "bold black on bright_cyan",
    "tui.button": "bold bright_cyan",
    "tui.button_off": "grey58",
    "markdown.h1": "bold bright_cyan",
    "markdown.h2": "bold cyan",
    "markdown.h3": "bold deep_sky_blue1",
    "markdown.h4": "bold cyan",
    "markdown.code": "cyan",
    "markdown.link": "underline cyan",
    "markdown.item.bullet": "bold cyan",
    "markdown.block_quote": "grey58",
})

KAI_LOGO_FULL = (
    "  ██╗  ██╗  █████╗  ██╗",
    "  ██║ ██╔╝ ██╔══██╗ ██║",
    "  █████╔╝  ███████║ ██║",
    "  ██╔═██╗  ██╔══██║ ██║",
    "  ██║  ██╗ ██║  ██║ ██╗",
    "  ╚═╝  ╚═╝ ╚═╝  ╚═╝ ╚═╝",
)
KAI_LOGO_SMALL = (
    "  ██╗ ██╗  █████╗  ██╗",
    "  █████╔╝  ██╔══██║ ██║",
    "  ██║  ██╗ ██║  ██║ ██╗",
)
KAI_TUI_TAGLINE_AR = "وكيل ذكاء اصطناعي محلي أولاً — عربية أولاً"
KAI_TUI_TAGLINE_EN = "Local-first, Arabic-first AI agent runtime"
CODE_THEME = "github-dark"


def _safe_version(version: Any) -> str:
    return str(version or KAI_VERSION_FALLBACK)


def _clip(text: Any, width: int, ellipsis: str = "…") -> str:
    """Truncate by terminal cell width, preserving a trailing ellipsis."""
    plain = str(text if text is not None else "")
    if width <= 0:
        return ""
    if cell_len(plain) <= width:
        return plain
    if width <= len(ellipsis):
        return ellipsis[:width]
    target = max(0, width - cell_len(ellipsis))
    out = ""
    used = 0
    for char in plain:
        cw = cell_len(char)
        if used + cw > target:
            break
        out += char
        used += cw
    return out + ellipsis


def _clip_middle(text: Any, width: int, ellipsis: str = "…") -> str:
    plain = str(text if text is not None else "")
    if width <= 0:
        return ""
    if cell_len(plain) <= width:
        return plain
    if width <= len(ellipsis) + 2:
        return _clip(plain, width)
    # Prefer keeping the tail (project/workspace name) and a path root.
    tail_budget = max(4, width // 2)
    tail = plain[-tail_budget:]
    head_budget = max(1, width - cell_len(tail) - cell_len(ellipsis))
    head = _clip(plain, head_budget, ellipsis="")
    # Avoid cutting in the middle of a UTF-8 style codepoint (plain slicing is fine).
    return head + ellipsis + tail


def _compact_names(items: Iterable[str], width: int, separator: str = " · ") -> str:
    values = [str(item) for item in items if str(item)]
    if not values:
        return ""
    full = separator.join(values)
    if cell_len(full) <= width:
        return full
    out = ""
    for index, value in enumerate(values):
        sep = separator if out else ""
        candidate = out + sep + value
        remaining = len(values) - index
        suffix = f"{separator}… +{remaining}"
        if cell_len(candidate) <= width:
            # Keep this full name only if there is still a plausible marker
            # for the remaining names (or it is the last one).
            if index == len(values) - 1 or cell_len(candidate) + 4 <= width:
                out = candidate
                continue
        if not out:
            # Show a truncated first name with a clear ellipsis and remaining count.
            tag = f"… +{remaining - 1}" if remaining > 1 else "…"
            avail = max(1, width - cell_len(tag) - 1)
            return _clip(value, avail).rstrip("…") + "…" + (f" +{remaining - 1}" if remaining > 1 else "")
        avail = max(0, width - cell_len(suffix))
        base = out if cell_len(out) <= avail else _clip(out, avail)
        return base + suffix
    return out


def _pad_text_line(line: Text | str, width: int, *, style: str | None = None) -> Text:
    text = Text(line, style=style) if isinstance(line, str) else line.copy()
    text.no_wrap = True
    text.truncate(width, overflow="ellipsis")
    current = cell_len(text.plain)
    if current < width:
        text.append(" " * (width - current), style=style)
    return text


def _render_lines(renderable: Any, width: int) -> list[Text]:
    """Render a Rich renderable into styled Text lines at an exact width."""
    width = max(8, int(width))
    console = Console(
        width=width, force_terminal=False, color_system=None, no_color=True,
        emoji=False, theme=TUI_THEME, highlight=False, markup=True,
    )
    options = console.options.update_width(width).update_height(None)
    raw_lines = console.render_lines(renderable, options, pad=False)
    out: list[Text] = []
    for segments in raw_lines:
        line = Text()
        for segment in segments:
            if segment.text:
                line.append(segment.text, style=segment.style)
        out.append(line)
    return out


def _join_lines(lines: list[Text]) -> Text:
    result = Text()
    for index, line in enumerate(lines):
        if index:
            result.append("\n")
        result.append_text(line)
    return result


def _blank_text() -> Text:
    return Text("")


# ── headers/sidebar/status/input ─────────────────────────────────────────────
def _brand_header(controller: TuiController, width: int, height: int, *, full: bool,
                  mode_label: str = "") -> Panel:
    inner_h = max(1, height - 2)
    if full and inner_h >= 6:
        logo_lines = list(KAI_LOGO_FULL)
    else:
        logo_lines = list(KAI_LOGO_SMALL)[: max(1, min(3, inner_h))]
        while len(logo_lines) < inner_h:
            logo_lines.append("")
    logo = Text()
    styles = ("tui.brand", "tui.brand", "tui.accent", "tui.accent", "tui.azure", "tui.azure")
    for index, line in enumerate(logo_lines):
        if index:
            logo.append("\n")
        logo.append(line, style=styles[min(index, len(styles) - 1)])
    logo_width = max((cell_len(line) for line in logo_lines), default=26) + 2
    right_width = max(12, width - logo_width - 7)
    dash = controller.dashboard()
    info = Text()
    title = Text()
    title.append("KAI", style="tui.heading")
    title.append(f"  v{_safe_version(dash.version)}", style="tui.accent")
    if mode_label:
        title.append(f"   ·   {mode_label}", style="tui.silver")
    info.append_text(title)

    def add_info_line(value: Text) -> None:
        if info.plain:
            info.append("\n")
        info.append_text(value)

    if full and inner_h >= 6:
        add_info_line(Text(KAI_TUI_TAGLINE_AR, style="tui.accent"))
        add_info_line(Text(KAI_TUI_TAGLINE_EN, style="tui.silver"))
        add_info_line(Text(_clip(f"Workspace · مساحة العمل: {dash.workspace}", right_width), style="tui.dim"))
        if dash.update_available:
            add_info_line(Text(f"تحديث متاح · Update available: v{dash.update_available}", style="tui.accent"))
        else:
            add_info_line(Text(f"الإصدار · Version v{_safe_version(dash.version)}", style="tui.dim"))
        add_info_line(Text(_clip("استخدم /help للأوامر الداخلية · Type /help for in-app commands", right_width), style="tui.silver"))
    else:
        add_info_line(Text(_clip(f"النموذج · {dash.active_ref or '—'}", right_width), style="tui.accent"))
        extra = (
            f"تحديث v{dash.update_available} متاح · update available"
            if dash.update_available
            else f"Workspace · {_clip(dash.workspace, max(8, right_width - 12))}"
        )
        add_info_line(Text(extra, style="tui.silver"))
        if inner_h >= 3:
            add_info_line(Text(_clip("محلي أولاً · Local-first · /help", right_width), style="tui.dim"))
    grid = Table.grid(padding=(0, 2), expand=True)
    grid.add_column(width=logo_width, no_wrap=True)
    grid.add_column(overflow="fold")
    grid.add_row(logo, info)
    return Panel(grid, border_style="tui.border", box=box.ROUNDED, padding=(0, 1))


def _context_bar_text(controller: TuiController, width: int) -> Text:
    dash = controller.dashboard()
    bar_len = max(5, min(14, width))
    ratio = dash.context_ratio
    filled = int(round((ratio or 0.0) * bar_len))
    filled = max(0, min(bar_len, filled))
    bar = Text()
    bar.append("█" * filled, style="tui.accent")
    bar.append("░" * (bar_len - filled), style="tui.muted")
    if ratio is not None:
        bar.append(f" {ratio * 100:.0f}%", style="tui.silver")
    else:
        bar.append(" —", style="tui.dim")
    return bar


def _sidebar_lines(controller: TuiController, inner_width: int, max_lines: int) -> list[Text]:
    dash = controller.dashboard()
    width = max(8, inner_width)
    lines: list[Text] = []

    def add_pair(label: str, value: str, style: str = "tui.silver", *, mode: str = "clip") -> None:
        lines.append(Text(_clip(label, width), style="tui.dim"))
        if mode == "middle":
            lines.append(Text(_clip_middle(value, width), style=style))
        else:
            lines.append(Text(_clip(value, width), style=style))

    ollama = dash.ollama or {}
    connected = ollama.get("connected")
    if connected is True:
        o_text = "● متصل · connected"
        o_style = "tui.ok"
    elif connected is False:
        o_text = "○ غير متصل · offline"
        o_style = "tui.dim"
    else:
        o_text = "○ غير معروف · unknown"
        o_style = "tui.dim"
    add_pair("النموذج · Model", dash.active_ref or "—", "tui.accent")
    add_pair("السياق · Context", f"{format_tokens(dash.context_used)} / {format_tokens(dash.context_limit)}", "tui.silver")
    lines.append(_context_bar_text(controller, max(5, min(12, width - 5))))
    add_pair("المشروع · Workspace", dash.workspace, "tui.silver", mode="middle")
    add_pair("الجلسة · Session", dash.session_id, "tui.accent")
    if controller.active_thread_id is not None:
        lines.append(Text(_clip(f"الموضوع · Thread  #{controller.active_thread_id}", width), style="tui.accent"))
    if controller.active_room_id is not None:
        lines.append(Text(_clip(f"الغرفة · Room  #{controller.active_room_id}", width), style="tui.accent"))
    if controller.active_terminal_id:
        lines.append(Text(_clip(f"الطرفية · Terminal  {str(controller.active_terminal_id)[:8]}", width), style="tui.accent"))
    if controller.bot_id or controller.profile_name != "default":
        lines.append(Text(_clip(f"البوت · Profile  {controller.profile_name}", width), style="tui.silver"))
    lines.append(Text(_clip("الاتصال · Ollama", width), style="tui.dim"))
    lines.append(Text(_clip(o_text, width), style=o_style))
    version_line = f"الإصدار · v{_safe_version(dash.version)}"
    lines.append(Text(_clip(version_line, width), style="tui.dim"))
    if dash.update_available:
        lines.append(Text(_clip(f"تحديث متاح · Update v{dash.update_available}", width), style="tui.accent"))
    # Keep essential lines first; crop extra profile/update lines if height is tight.
    if len(lines) > max_lines:
        lines = lines[:max_lines]
    return lines


def _dashboard_panel_lines(groups: list[ToolGroup] | list[SkillGroup], kind: str,
                           width: int, max_lines: int) -> list[Text]:
    if max_lines <= 0:
        return []
    lines: list[Text] = []
    if not groups:
        return [Text(_clip("— لا توجد عناصر · none available", width), style="tui.dim")]
    if kind == "tools":
        total_rows = sum(1 + group.count for group in groups)
        if total_rows <= max_lines:
            for group in groups:
                header = Text()
                header.append("▸ ", style="tui.accent")
                header.append(_clip(group.label, max(4, width - 8)), style="tui.heading")
                header.append(f"  ({group.count})", style="tui.dim")
                lines.append(header)
                for tool in group.tools:
                    row = Text()
                    row.append(f"  {tool.get('name')}", style="tui.silver")
                    row.append(f" · {_short_perm(tool.get('permission'))}", style="tui.dim")
                    row.no_wrap = True
                    row.truncate(width, overflow="ellipsis")
                    lines.append(row)
            return lines[:max_lines]
    for index, group in enumerate(groups):
        remaining_groups = len(groups) - index
        if len(lines) + 2 > max_lines:
            lines.append(Text(_clip(f"… +{remaining_groups} مجموعة · group(s)", width), style="tui.dim"))
            break
        if kind == "tools":
            # Compact fallback: keep real tool names visible; permissions are
            # always shown in the full tool list and the interactive selector.
            names = [str(tool.get("name")) for tool in group.tools]
        else:
            names = [str(skill.get("name")) for skill in group.skills]
        header = Text()
        header.append("▸ ", style="tui.accent")
        header.append(_clip(group.label, max(4, width - 8)), style="tui.heading")
        header.append(f"  ({group.count})", style="tui.dim")
        lines.append(header)
        compact = _compact_names(names, max(4, width - 2),
                                 separator=" · " if width >= 36 else "·")
        if compact:
            lines.append(Text("  " + compact, style="tui.silver"))
        if len(lines) >= max_lines:
            if index < len(groups) - 1:
                lines[-1] = Text(_clip(lines[-1].plain + f"  … +{len(groups) - index - 1}", width), style="tui.silver")
            break
    return lines[:max_lines]


def _short_perm(value: Any) -> str:
    text = str(value or "read").lower()
    return "exec" if text == "execute" else text


def _status_bar(controller: TuiController, width: int) -> Text:
    dash = controller.dashboard()
    version = _safe_version(dash.version)
    model = dash.active_ref or "—"
    used = format_tokens(dash.context_used)
    limit = format_tokens(dash.context_limit)
    bar_len = 5 if width < 92 else 8
    ratio = dash.context_ratio
    filled = int(round((ratio or 0.0) * bar_len))
    filled = max(0, min(bar_len, filled))
    bar = "█" * filled + "░" * (bar_len - filled)
    duration = format_duration(controller.elapsed_seconds)
    if controller.pending_approval is not None:
        state_text = "بانتظار موافقة · awaiting"
        state_style = "tui.warn"
        mark_style = "tui.warn"
    elif controller.pending_confirmation is not None:
        state_text = "بانتظار تأكيد · awaiting"
        state_style = "tui.warn"
        mark_style = "tui.warn"
    elif controller.running:
        state_text = "يعمل · working"
        state_style = "tui.accent"
        mark_style = "tui.accent"
    elif controller.last_status == "stopped":
        state_text = "أوقف · stopped"
        state_style = "tui.dim"
        mark_style = "tui.dim"
    elif controller.last_status == "error":
        state_text = "خطأ · error"
        state_style = "tui.err"
        mark_style = "tui.err"
    else:
        state_text = "جاهز · ready"
        state_style = "tui.ok"
        mark_style = "tui.ok"
    tool_text = f"أدوات {controller.enabled_tool_count}/{len(controller.all_tool_names)}"
    ctx_text = f"سياق {used}/{limit} [{bar}]"
    cost_text = ""
    if width >= 96:
        try:
            memory = controller._memory()
            if memory is not None and hasattr(memory, "cost_summary"):
                cp = memory.cost_summary(session_id=controller.session_id) or {}
                cost_text = f"${float(cp.get('total_known_usd', 0.0) or 0.0):.4f}"
        except Exception:
            cost_text = ""
    active_bits = []
    if controller.bot_id:
        active_bits.append(f"بوت {str(controller.bot_id)[:12]}")
    if controller.active_thread_id is not None:
        active_bits.append(f"موضوع #{controller.active_thread_id}")
    if controller.active_room_id is not None:
        active_bits.append(f"غرفة #{controller.active_room_id}")
    if controller.active_terminal_id:
        active_bits.append(f"طرفية {str(controller.active_terminal_id)[:8]}")
    active_text = " · ".join(active_bits)
    cost_part = f" │ {cost_text}" if cost_text else ""
    # Fit model into remaining room to keep every metric visible at 80 columns.
    fixed_text = f"  ● v{version} │  │ {ctx_text} │ {duration}{cost_part} │ {state_text} │ {tool_text} "
    model_budget = max(8, width - cell_len(fixed_text))
    model_short = _clip(model, model_budget)
    line = Text()
    line.append("● ", style=mark_style)
    line.append(f"v{version}", style="tui.heading")
    line.append(" │ ", style="tui.muted")
    line.append(model_short, style="tui.accent")
    line.append(" │ ", style="tui.muted")
    line.append(f"سياق {used}/{limit} ", style="tui.dim")
    line.append("█" * filled, style="tui.accent")
    line.append("░" * (bar_len - filled), style="tui.muted")
    line.append(" │ ", style="tui.muted")
    line.append(duration, style="tui.silver")
    if cost_text:
        line.append(" ", style="tui.dim")
        line.append(cost_text, style="tui.silver")
    line.append(" │ ", style="tui.muted")
    if active_text and cell_len(line.plain) + cell_len(state_text) + 4 > width - 18:
        active_text = ""
    line.append(f"● {state_text}", style=state_style)
    if active_text:
        line.append(" · ", style="tui.muted")
        line.append(active_text, style="tui.accent")
    line.append(" │ ", style="tui.muted")
    line.append(tool_text, style="tui.silver")
    line.no_wrap = True
    line.truncate(width, overflow="ellipsis")
    if cell_len(line.plain) < width:
        line.append(" " * (width - cell_len(line.plain)), style="tui.border")
    return line


def _input_panel(controller: TuiController, width: int, input_h: int) -> Panel:
    inner_w = max(8, width - 4)
    inner_lines = max(1, input_h - 2)
    buffer = controller.input_buffer
    raw_lines = buffer.split("\n") if buffer else [""]
    max_input_lines = max(1, inner_lines - 1)
    shown = raw_lines[-max_input_lines:]
    lines: list[Text] = []
    for index, raw in enumerate(shown):
        prefix = "› " if index == 0 and len(shown) == 1 else ("› " if index == 0 else "  ")
        text = Text()
        text.append(prefix, style="tui.accent")
        if raw:
            text.append(raw, style="tui.silver")
        elif not controller.running:
            text.append("أهلاً بك في KAI — اكتب رسالتك أو /help · Welcome — type or /help", style="tui.dim")
        else:
            text.append("أثناء العمل: /queue أو /stop · Busy: /queue or /stop", style="tui.dim")
        if not controller.running or buffer:
            text.append("▌", style="tui.accent")
        text.no_wrap = True
        text.truncate(inner_w, overflow="ellipsis")
        lines.append(text)
    # Completion hint or quick command bar.
    hint = Text()
    stripped = buffer.strip()
    if stripped.startswith("/"):
        matches = controller.slash_completions(stripped)
        if matches:
            hint.append("إكمال · ", style="tui.dim")
            hint.append(_compact_names(matches[:7], inner_w - 8, separator="  "), style="tui.accent")
        else:
            hint.append("لا أوامر مطابقة · no completions", style="tui.dim")
    else:
        hint.append("الأوامر · ", style="tui.dim")
        hint.append(
            _compact_names(
                ["/help", "/status", "/new", "/model", "/skills", "/tools", "/sessions", "/stop", "/quit"],
                max(10, inner_w - 11), separator=" ",
            ),
            style="tui.accent",
        )
    hint.no_wrap = True
    hint.truncate(inner_w, overflow="ellipsis")
    lines.append(hint)
    lines = lines[:inner_lines]
    while len(lines) < inner_lines:
        lines.append(_blank_text())
    return Panel(_join_lines(lines), border_style="tui.border2", box=box.ROUNDED,
                 padding=(0, 1), height=input_h)


# ── chat transcript ──────────────────────────────────────────────────────────
def _message_lines(message: TuiMessage, width: int) -> list[Text]:
    width = max(10, width)
    lines: list[Text] = []
    if message.role == "user":
        head = Text()
        head.append("● ", style="tui.accent")
        head.append("أنت · You", style="tui.accent")
        lines.append(head)
        body = Text(message.content or "", style="tui.silver")
        for line in _render_lines(body, width - 2):
            line.rstrip()
            lines.append(Text("  ") + line)
        return lines
    if message.role == "assistant":
        head = Text()
        head.append("● ", style="tui.accent")
        head.append("KAI", style="tui.heading")
        if message.streaming:
            head.append("  ▌", style="tui.accent")
        if message.cancelled:
            head.append("  · أوقف · stopped", style="tui.dim")
        if message.error:
            head.append(f"  · خطأ · {_clip(message.error, 60)}", style="tui.err")
        lines.append(head)
        content = message.content or ""
        if content.strip():
            try:
                md = Markdown(content, code_theme=CODE_THEME)
                md_lines = _render_lines(md, width - 2)
            except Exception:
                md_lines = _render_lines(Text(content, style="tui.silver"), width - 2)
            for line in md_lines:
                line.rstrip()
                if line.plain.strip():
                    lines.append(Text("  ") + line)
                else:
                    lines.append(_blank_text())
        elif message.streaming:
            lines.append(Text("  …", style="tui.dim"))
        if message.tools:
            for tool in message.tools:
                if tool.status == "ok":
                    mark, style = "✓", "tui.ok"
                elif tool.status == "failed":
                    mark, style = "×", "tui.err"
                else:
                    mark, style = "…", "tui.accent"
                elapsed = format_duration(tool.elapsed)
                preview = tool.result_preview or ("running…" if tool.status == "running" else "")
                tool_line = Text()
                tool_line.append(f"  {mark} ", style=style)
                tool_line.append(tool.name, style="tui.cmd")
                tool_line.append(f" · {elapsed}", style="tui.dim")
                if preview:
                    tool_line.append(" — ", style="tui.muted")
                    tool_line.append(preview, style="tui.silver")
                tool_line.no_wrap = True
                tool_line.truncate(width, overflow="ellipsis")
                lines.append(tool_line)
        if message.evidence_status:
            ev_line = Text()
            ev_line.append("  الدليل · Evidence: ", style="tui.dim")
            ev_style = "tui.ok" if message.evidence_status == "verified" else "tui.accent"
            ev_line.append(message.evidence_status, style=ev_style)
            ev_line.append(f" ({len(message.evidence)})", style="tui.dim")
            if message.evidence:
                first = message.evidence[0] if isinstance(message.evidence[0], dict) else {}
                kind = str(first.get("kind") or "")
                detail = summarize_output(first.get("detail") or "", 52)
                if kind or detail:
                    ev_line.append(f" · {kind}: {detail}", style="tui.silver")
            ev_line.no_wrap = True
            ev_line.truncate(width, overflow="ellipsis")
            lines.append(ev_line)
        if message.error:
            err_line = Text(f"  × خطأ · {message.error}", style="tui.err")
            err_line.no_wrap = True
            err_line.truncate(width, overflow="ellipsis")
            lines.append(err_line)
        return lines
    # System message: render as a compact bordered card.
    style = "tui.err" if message.error else "tui.border"
    title = Text("KAI · النظام" if not message.error else "KAI · خطأ", style="tui.err" if message.error else "tui.dim")
    try:
        panel = Panel(Text(message.content or "", style="tui.silver"), box=box.ROUNDED,
                      border_style=style, padding=(0, 1), title=title, title_align="left")
        rendered = _render_lines(panel, width)
        for line in rendered:
            line.rstrip()
            lines.append(line)
    except Exception:
        for line in _render_lines(Text(message.content or "", style="tui.silver"), width):
            line.rstrip()
            lines.append(line)
    return lines


def _chat_transcript_lines(controller: TuiController, width: int, max_lines: int) -> list[Text]:
    width = max(12, width)
    if not controller.messages:
        welcome = Panel(
            Group(
                Text("مرحباً بك في KAI · Welcome to KAI", style="tui.heading"),
                Text(""),
                Text("اكتب رسالتك في الأسفل وسيرد KAI عبر حلقة الوكيل الحقيقية.", style="tui.silver"),
                Text("Type a message below and KAI will answer through the real agent loop.", style="tui.silver"),
                Text(""),
                Text("جرّب · Try:  /help  ·  /status  ·  /tools  ·  /skills  ·  /new  ·  /quit", style="tui.accent"),
                Text("الموافقات الأمنية تظهر كحوارات حقيقية نعم/لا. · Security approvals appear as real yes/no dialogs.", style="tui.dim"),
            ),
            title=Text("KAI", style="tui.heading"), border_style="tui.border", box=box.ROUNDED,
            padding=(1, 2),
        )
        return _render_lines(welcome, width)[:max_lines]
    blocks: list[list[Text]] = []
    for message in controller.messages:
        try:
            blocks.append(_message_lines(message, width))
        except Exception:
            blocks.append([Text(_clip(message.content or "", width), style="tui.silver")])
    selected: list[list[Text]] = []
    used = 0
    for block in reversed(blocks):
        height = len(block)
        needed = height + (1 if selected else 0)
        if used + needed <= max_lines:
            selected.append(block)
            used += needed
        else:
            if not selected:
                # Newest block too tall: keep its bottom lines (latest content).
                trimmed = block[-max_lines:]
                selected.append(trimmed)
                used = len(trimmed)
            break
    selected.reverse()
    out: list[Text] = []
    for index, block in enumerate(selected):
        if index and out:
            out.append(_blank_text())
        out.extend(block)
    return out[-max_lines:]


# ── screens ──────────────────────────────────────────────────────────────────
def _board_lines(controller: TuiController, width: int, max_lines: int) -> list[Text]:
    rows = controller.board_rows(include_archived=True)
    if not rows:
        return [Text(_clip("لا توجد مواضيع بعد — /thread new <عنوان> · No threads yet", width), style="tui.dim")]
    marks = {"running": ("●", "tui.accent"), "needs": ("!", "tui.warn"), "done": ("✓", "tui.ok"),
             "failed": ("×", "tui.err"), "archived": ("▸", "tui.dim")}
    order = {"running": 0, "needs": 1, "done": 2, "failed": 3, "archived": 4}
    rows = sorted(rows, key=lambda r: (order.get(str(r.get("state")), 9), -float(r.get("last_activity_at") or 0)))[:max_lines]
    lines: list[Text] = []
    for r in rows:
        mark, style = marks.get(str(r.get("state")), ("·", "tui.dim"))
        line = Text()
        line.append(f"{mark} ", style=style)
        line.append(f"#{r.get('id')} ", style="tui.accent")
        line.append(_clip(str(r.get("title") or ""), max(8, width - 32)), style="tui.silver")
        line.append(f" · {r.get('state')} · {str(r.get('bot_id') or '')[:14]}", style="tui.dim")
        line.no_wrap = True
        line.truncate(width, overflow="ellipsis")
        lines.append(line)
    return lines


def _footer_hint(controller: TuiController, width: int, height: int, hint_text: str, *,
                 mode_label: str, body_builder: Any) -> Layout:
    header_h = 5
    input_h = 4
    footer_h = 1
    status_h = 1
    body_h = max(4, height - header_h - input_h - footer_h - status_h)
    root = Layout()
    root.split_column(
        Layout(name="header", size=header_h),
        Layout(name="body", ratio=1),
        Layout(name="input", size=input_h),
        Layout(name="footer", size=footer_h),
        Layout(name="status", size=status_h),
    )
    root["header"].update(_brand_header(controller, width, header_h, full=False, mode_label=mode_label))
    body_builder(root, width, body_h)
    root["input"].update(_input_panel(controller, width, input_h))
    footer = Text()
    footer.append(hint_text, style="tui.dim")
    footer.no_wrap = True
    footer.truncate(width, overflow="ellipsis")
    root["footer"].update(footer)
    root["status"].update(_status_bar(controller, width))
    return root


def _threads_screen(controller: TuiController, width: int, height: int) -> Layout:
    def build(root: Layout, w: int, body_h: int) -> None:
        board = _board_lines(controller, max(20, w - 4), max(1, body_h - 2))
        summary = Text()
        counts = {"running": 0, "needs": 0, "done": 0, "failed": 0}
        for r in controller.board_rows(include_archived=False):
            if r.get("state") in counts:
                counts[r["state"]] += 1
        summary.append(f"● تشغيل {counts['running']}  ! يحتاجك {counts['needs']}  ✓ تم {counts['done']}  × فشل {counts['failed']}",
                       style="tui.dim")
        root["body"].update(Panel(Group(summary, Text(""), _join_lines(board)),
                                  title=Text("مواضيع · Threads", style="tui.heading"), title_align="left",
                                  border_style="tui.border", box=box.ROUNDED, padding=(0, 1)))
    return _footer_hint(controller, width, height,
                        "؟ مساعدة · Esc رجوع · Enter فتح/إرسال · Tab إكمال · /thread <id|new> · /rooms · /terminal",
                        mode_label="Threads · المواضيع", body_builder=build)


def _rooms_screen(controller: TuiController, width: int, height: int) -> Layout:
    def build(root: Layout, w: int, body_h: int) -> None:
        body = Layout()
        left_w = max(30, min(44, w // 3))
        body.split_row(Layout(name="list", size=left_w), Layout(name="detail", ratio=1))
        root["body"].update(body)
        rooms = controller.workspace_rooms()
        list_lines: list[Text] = []
        if not rooms:
            list_lines.append(Text("لا توجد غرف — /room new <عنوان> · No rooms", style="tui.dim"))
        for r in rooms:
            selected = controller.active_room_id == r.get("id")
            line = Text()
            line.append("# " if selected else "  ", style="tui.accent")
            line.append(f"#{r.get('id')} {r.get('title')}", style="tui.selected" if selected else "tui.silver")
            line.append(f" · {len(r.get('members') or [])}", style="tui.dim")
            line.truncate(max(8, left_w - 4), overflow="ellipsis")
            list_lines.append(line)
        body["list"].update(Panel(_join_lines(list_lines[:max(1, body_h - 2)]),
                                  title=Text("الغرف · Rooms", style="tui.heading"), title_align="left",
                                  border_style="tui.border", box=box.ROUNDED, padding=(0, 1)))
        room = controller.active_room()
        detail_lines: list[Text] = []
        inner_w = max(12, w - left_w - 4)
        if room is None:
            detail_lines.append(Text("اختر غرفة عبر /room <id> أو /room new · Select or create a room", style="tui.dim"))
        else:
            detail_lines.append(Text(_clip(f"#{room.get('id')} {room.get('title')} · rev {room.get('revision')}", inner_w), style="tui.accent"))
            detail_lines.append(Text(_clip("الأعضاء · Members: " + (", ".join(room.get("members") or []) or "—"), inner_w), style="tui.silver"))
            mem = room.get("memory") or []
            if mem:
                detail_lines.append(Text(_clip("الذاكرة المشتركة · Memory: " + " | ".join(str(m.get("content") or "")[:40] for m in mem[:3]), inner_w), style="tui.dim"))
            detail_lines.append(Text("─" * min(inner_w, 40), style="tui.muted"))
            msgs = (room.get("messages") or [])[-max(2, body_h - 8):]
            for m in msgs:
                who = "أنت" if m.get("sender_type") == "user" else (f"@{m.get('sender_id')}" if m.get("sender_type") == "bot" else "نظام")
                line = Text()
                line.append(f"{who}: ", style="tui.accent")
                line.append(_clip(str(m.get("content") or "").replace("\n", " "), max(8, inner_w - len(who) - 3)), style="tui.silver")
                line.no_wrap = True
                line.truncate(inner_w, overflow="ellipsis")
                detail_lines.append(line)
        body["detail"].update(Panel(_join_lines(detail_lines[:max(1, body_h - 2)]),
                                    title=Text("تفاصيل الغرفة · Room detail", style="tui.heading"), title_align="left",
                                    border_style="tui.border", box=box.ROUNDED, padding=(0, 1)))
    return _footer_hint(controller, width, height,
                        "؟ مساعدة · Esc رجوع · Enter إرسال · Tab إكمال · @bot-id للإشارة · /room <id|new>",
                        mode_label="Rooms · الغرف", body_builder=build)


def _terminal_screen(controller: TuiController, width: int, height: int) -> Layout:
    def build(root: Layout, w: int, body_h: int) -> None:
        body = Layout()
        left_w = max(30, min(46, w // 3))
        body.split_row(Layout(name="tree", size=left_w), Layout(name="term", ratio=1))
        root["body"].update(body)
        tree = controller.workspace_terminals_tree()
        tree_lines: list[Text] = []
        for dev in tree.get("devices") or []:
            tree_lines.append(Text(_clip(f"▸ {dev.get('name')} [{dev.get('kind')}]", left_w - 4), style="tui.heading"))
            for folder in dev.get("folders") or []:
                tree_lines.append(Text(_clip(f"  ▸ {folder.get('path')}", left_w - 4), style="tui.dim"))
                for sess in folder.get("sessions") or []:
                    selected = controller.active_terminal_id == sess.get("id")
                    line = Text("    ")
                    line.append(_clip(f"{sess.get('id')} {sess.get('title')} ({sess.get('state')})", left_w - 8),
                                style="tui.selected" if selected else "tui.silver")
                    tree_lines.append(line)
        if not tree_lines:
            tree_lines.append(Text("لا توجد أجهزة/جلسات · No devices", style="tui.dim"))
        body["tree"].update(Panel(_join_lines(tree_lines[:max(1, body_h - 2)]),
                                  title=Text("الأجهزة · Devices", style="tui.heading"), title_align="left",
                                  border_style="tui.border", box=box.ROUNDED, padding=(0, 1)))
        info = controller.active_terminal()
        lines: list[Text] = []
        inner_w = max(12, w - left_w - 4)
        if info is None:
            lines.append(Text("اختر جلسة عبر /terminal <id> أو /terminal new local · Select or create a session", style="tui.dim"))
            if controller.active_terminal_id:
                lines.append(Text(f"الجلسة {controller.active_terminal_id} غير متاحة · unavailable", style="tui.warn"))
        else:
            lines.append(Text(_clip(f"{info.get('id')} · {info.get('title')} · {info.get('state')} · mode {info.get('mode')}", inner_w), style="tui.accent"))
            lines.append(Text(_clip(f"device {info.get('device')} · folder {info.get('folder')} · {info.get('cols')}x{info.get('rows')}", inner_w), style="tui.dim"))
            lines.append(Text("─" * min(inner_w, 40), style="tui.muted"))
            out_lines = str(info.get("output") or "").splitlines()[-max(2, body_h - 8):]
            if not out_lines:
                out_lines = ["(no output yet)"]
            for raw in out_lines:
                lines.append(Text(_clip(raw, inner_w), style="tui.silver"))
        body["term"].update(Panel(_join_lines(lines[:max(1, body_h - 2)]),
                                  title=Text("الطرفية · Terminal", style="tui.heading"), title_align="left",
                                  border_style="tui.border", box=box.ROUNDED, padding=(0, 1)))
    return _footer_hint(controller, width, height,
                        "؟ مساعدة · Esc رجوع · Enter إرسال · Tab إكمال · /terminal <id> · /terminal new local",
                        mode_label="Terminal · الطرفية", body_builder=build)


def _dashboard_screen(controller: TuiController, width: int, height: int) -> Layout:
    header_h = 8 if height >= 28 else 5
    input_h = 4
    status_h = 1
    body_h = max(4, height - header_h - input_h - status_h)
    root = Layout()
    root.split_column(
        Layout(name="header", size=header_h),
        Layout(name="body", ratio=1),
        Layout(name="input", size=input_h),
        Layout(name="status", size=status_h),
    )
    active = ""
    if controller.active_thread_id is not None:
        active = f" · موضوع #{controller.active_thread_id}"
    elif controller.active_room_id is not None:
        active = f" · غرفة #{controller.active_room_id}"
    elif controller.active_terminal_id:
        active = f" · طرفية {str(controller.active_terminal_id)[:8]}"
    root["header"].update(_brand_header(controller, width, header_h, full=(height >= 28),
                                       mode_label="Dashboard · لوحة الافتتاح" + active))
    body = Layout()
    side_w = 26 if width >= 92 else 22
    if width < 70:
        side_w = 20
    main_w = max(20, width - side_w)
    body.split_row(Layout(name="side", size=side_w), Layout(name="main", ratio=1))
    root["body"].update(body)
    side_inner_w = max(8, side_w - 4)
    side_inner_h = max(2, body_h - 2)
    side_lines = _sidebar_lines(controller, side_inner_w, side_inner_h)
    side_title = Text("KAI", style="tui.heading")
    side_panel = Panel(_join_lines(side_lines), title=side_title, title_align="left",
                       border_style="tui.border", box=box.ROUNDED, padding=(0, 1))
    body["side"].update(side_panel)

    dash = controller.dashboard()
    main_layout = Layout()
    main_layout.split_row(Layout(name="tools", ratio=1), Layout(name="skills", ratio=1))
    show_board = bool(height >= 28 and controller.workspace_threads(include_archived=True))
    if show_board:
        board_h = max(3, min(6, body_h // 3))
        body["main"].update(Layout())
        body["main"].split_column(Layout(name="board", size=board_h), Layout(name="panels", ratio=1))
        board_lines = _board_lines(controller, max(20, main_w - 4), max(1, board_h - 2))
        body["main"]["board"].update(Panel(
            _join_lines(board_lines),
            title=Text("مواضيع · Threads", style="tui.heading"), title_align="left",
            border_style="tui.border2", box=box.ROUNDED, padding=(0, 1),
        ))
        body["main"]["panels"].update(main_layout)
    else:
        body["main"].update(main_layout)
    panel_h_inner = max(1, body_h - 2 - (max(3, min(6, body_h // 3)) if show_board else 0))
    half_w = main_w // 2
    tools_inner_w = max(8, half_w - 4)
    skills_inner_w = max(8, (main_w - half_w) - 4)
    tool_lines = _dashboard_panel_lines(dash.tool_groups, "tools", tools_inner_w, panel_h_inner)
    skill_lines = _dashboard_panel_lines(dash.skill_groups, "skills", skills_inner_w, panel_h_inner)
    tools_title = Text()
    tools_title.append("Available Tools · الأدوات", style="tui.heading")
    tools_panel = Panel(
        _join_lines(tool_lines),
        title=tools_title,
        title_align="left",
        subtitle=Text(f"{dash.tool_count} tools · {dash.enabled_tool_count} enabled", style="tui.dim"),
        subtitle_align="right",
        border_style="tui.border",
        box=box.ROUNDED,
        padding=(0, 1),
    )
    skills_title = Text()
    skills_title.append("Available Skills · المهارات", style="tui.heading")
    skills_panel = Panel(
        _join_lines(skill_lines),
        title=skills_title,
        title_align="left",
        subtitle=Text(f"{dash.skill_count} skills · {dash.skill_enabled_count} enabled", style="tui.dim"),
        subtitle_align="right",
        border_style="tui.border",
        box=box.ROUNDED,
        padding=(0, 1),
    )
    main_layout["tools"].update(tools_panel)
    main_layout["skills"].update(skills_panel)
    root["input"].update(_input_panel(controller, width, input_h))
    root["status"].update(_status_bar(controller, width))
    return root


def _chat_screen(controller: TuiController, width: int, height: int) -> Layout:
    header_h = 5
    input_h = 4
    status_h = 1
    body_h = max(4, height - header_h - input_h - status_h)
    root = Layout()
    root.split_column(
        Layout(name="header", size=header_h),
        Layout(name="body", ratio=1),
        Layout(name="input", size=input_h),
        Layout(name="status", size=status_h),
    )
    root["header"].update(_brand_header(controller, width, header_h, full=False, mode_label="Chat · المحادثة"))
    body = Layout()
    side_w = 26 if width >= 92 else 22
    if width < 70:
        side_w = 20
    main_w = max(20, width - side_w)
    body.split_row(Layout(name="side", size=side_w), Layout(name="main", ratio=1))
    root["body"].update(body)
    side_inner_w = max(8, side_w - 4)
    side_inner_h = max(2, body_h - 2)
    body["side"].update(Panel(
        _join_lines(_sidebar_lines(controller, side_inner_w, side_inner_h)),
        title=Text("KAI", style="tui.heading"), title_align="left",
        border_style="tui.border", box=box.ROUNDED, padding=(0, 1),
    ))
    chat_inner_w = max(12, main_w - 4)
    chat_inner_h = max(3, body_h - 2)
    transcript = _chat_transcript_lines(controller, chat_inner_w, chat_inner_h)
    notice = controller.notice.strip()
    title_text = "المحادثة · Conversation"
    subtitle = Text(_clip(notice, max(10, main_w - 22)) if notice else f"{controller.session_id}", style="tui.dim")
    chat_panel = Panel(
        _join_lines(transcript),
        title=Text(title_text, style="tui.heading"),
        title_align="left",
        subtitle=subtitle,
        subtitle_align="right",
        border_style="tui.border",
        box=box.ROUNDED,
        padding=(0, 1),
    )
    body["main"].update(chat_panel)
    root["input"].update(_input_panel(controller, width, input_h))
    root["status"].update(_status_bar(controller, width))
    return root


def _tools_selector_screen(controller: TuiController, width: int, height: int) -> Layout:
    selector = controller.selector
    if selector is None:
        return _chat_screen(controller, width, height)
    header_h = 5
    footer_h = 4
    status_h = 1
    body_h = max(5, height - header_h - footer_h - status_h)
    root = Layout()
    root.split_column(
        Layout(name="header", size=header_h),
        Layout(name="body", ratio=1),
        Layout(name="footer", size=footer_h),
        Layout(name="status", size=status_h),
    )
    root["header"].update(_brand_header(controller, width, header_h, full=False, mode_label="Tools for KAI · محدد الأدوات"))
    inner_w = max(12, width - 4)
    inner_h = max(2, body_h - 2)
    max_rows = max(1, inner_h)
    # Build per-group blocks of Text lines; remember which belong to selected group.
    blocks: list[tuple[int, list[Text]]] = []
    for g_index, group in enumerate(selector.groups):
        names = [str(t.get("name") or "") for t in group.tools]
        all_on = bool(names) and all(selector.selection.get(name, False) for name in names)
        enabled_count = sum(1 for name in names if selector.selection.get(name, False))
        mark = "[✓]" if all_on else "[ ]"
        label = f"{mark} {group.label}  ({enabled_count}/{len(names)})"
        style = "tui.selected" if g_index == selector.index else "tui.silver"
        row = Text()
        row.append("▸ " if g_index == selector.index else "  ", style="tui.accent" if g_index == selector.index else "tui.muted")
        row.append(label, style=style)
        row = _pad_text_line(row, inner_w, style=style if g_index == selector.index else None)
        block: list[Text] = [row]
        for tool in group.tools:
            name = str(tool.get("name") or "")
            selected = bool(selector.selection.get(name, False))
            check = "[✓]" if selected else "[ ]"
            perm = _short_perm(tool.get("permission"))
            tool_line = Text()
            tool_line.append(f"      {check} ", style="tui.accent" if selected else "tui.dim")
            tool_line.append(name, style="tui.silver" if selected else "tui.muted")
            tool_line.append(f" · {perm}", style="tui.dim")
            tool_line.no_wrap = True
            tool_line.truncate(inner_w, overflow="ellipsis")
            block.append(tool_line)
        blocks.append((g_index, block))
    # Window rows so the selected group block is visible.
    selected_block = next((block for idx, block in blocks if idx == selector.index), None)
    lines: list[Text] = []
    budget = max_rows
    if selected_block is not None:
        # Try to show all blocks if they fit; otherwise centre the selected block.
        total = sum(len(block) + 1 for _, block in blocks) - 1
        if total <= budget:
            for idx, block in blocks:
                if lines:
                    lines.append(_blank_text())
                lines.extend(block)
        else:
            # Window from selected block upward as available.
            selected_position = next(i for i, (idx, _b) in enumerate(blocks) if idx == selector.index)
            start = selected_position
            used = 0
            while start > 0:
                candidate = len(blocks[start - 1][1]) + 1
                if used + candidate + len(selected_block) > budget:
                    break
                start -= 1
                used += candidate
            out: list[Text] = []
            if start > 0:
                out.append(Text("… أعلى · above", style="tui.muted"))
                budget -= 1
            for idx in range(start, len(blocks)):
                block = blocks[idx][1]
                add = len(block) + (1 if out else 0)
                if len(out) + add > budget:
                    break
                if out and out[-1].plain.strip():
                    out.append(_blank_text())
                out.extend(block)
            if start + max(0, len(out)) < len(blocks):
                out.append(Text("… أسفل · below", style="tui.muted"))
            lines = out[:max_rows]
    body_panel = Panel(
        _join_lines(lines),
        title=Text("Tools for KAI · محدد الأدوات", style="tui.heading"),
        title_align="left",
        subtitle=Text(f"المفعّل · Enabled {selector.selected_count}/{selector.total_count} tools", style="tui.dim"),
        subtitle_align="right",
        border_style="tui.border2",
        box=box.ROUNDED,
        padding=(0, 1),
    )
    root["body"].update(body_panel)
    footer = Text()
    footer.append("↑↓ / j k تنقل · Space تبديل المجموعة · Enter تأكيد · Esc إلغاء", style="tui.accent")
    footer.append("\n")
    footer.append("للجلسة الحالية فقط — لا تُحفظ في settings.json · Session-only, never saved", style="tui.dim")
    root["footer"].update(Panel(footer, border_style="tui.border", box=box.ROUNDED, padding=(0, 1)))
    root["status"].update(_status_bar(controller, width))
    return root


def _approval_screen(controller: TuiController, width: int, height: int) -> Layout:
    pending = controller.pending_approval
    header_h = 5
    footer_h = 4
    status_h = 1
    body_h = max(5, height - header_h - footer_h - status_h)
    root = Layout()
    root.split_column(
        Layout(name="header", size=header_h),
        Layout(name="body", ratio=1),
        Layout(name="footer", size=footer_h),
        Layout(name="status", size=status_h),
    )
    root["header"].update(_brand_header(controller, width, header_h, full=False, mode_label="Security approval · موافقة أمنية"))
    inner_w = max(12, width - 8)
    inner_h = max(4, body_h - 4)
    if pending is None:
        return _chat_screen(controller, width, height)
    lines: list[Text] = []
    lines.append(Text("تطلب KAI إذناً لتنفيذ عملية تتجاوز القراءة. · KAI requests approval for an action beyond read-only.", style="tui.silver"))
    lines.append(_blank_text())
    lines.append(Text.assemble(("الأداة · Tool: ", "tui.dim"), (pending.tool or "—", "tui.cmd")))
    lines.append(Text.assemble(("المستوى · Level: ", "tui.dim"), (pending.level or "dangerous", "tui.accent")))
    lines.append(Text.assemble(("الملخص · Summary:", "tui.dim")))
    for line in _render_lines(Text(pending.summary or "", style="tui.silver"), inner_w):
        line.rstrip()
        lines.append(line)
    lines.append(Text.assemble(("المعاملات · Arguments (sanitized):", "tui.dim")))
    import json as _json
    try:
        args_text = _json.dumps(pending.arguments, ensure_ascii=False, indent=2, default=str)
    except Exception:
        args_text = str(pending.arguments)
    args_lines = args_text.splitlines()[: max(1, inner_h - len(lines) - 4)]
    for raw in args_lines:
        lines.append(Text(_clip(raw, inner_w), style="tui.silver"))
    lines.append(_blank_text())
    buttons = Text()
    deny_selected = pending.selected != "allow"
    allow_selected = pending.selected == "allow"
    deny_text = "[ لا · Deny ]"
    allow_text = "[ نعم · Allow ]"
    buttons.append("   ")
    buttons.append(deny_text, style=("tui.selected" if deny_selected else "tui.button_off"))
    buttons.append("     ")
    buttons.append(allow_text, style=("tui.selected" if allow_selected else "tui.button_off"))
    lines.append(buttons)
    lines = lines[: max(4, inner_h)]
    panel = Panel(
        _join_lines(lines),
        title=Text("موافقة أمنية · Security approval", style="tui.heading"),
        title_align="left",
        border_style="tui.border2",
        box=box.ROUNDED,
        padding=(1, 2),
    )
    root["body"].update(panel)
    footer = Text()
    footer.append("←/→ اختيار · Enter تأكيد · y موافقة · n رفض · Esc رفض · Ctrl+C إلغاء التوليد", style="tui.accent")
    footer.append("\n")
    footer.append("القرار مرتبط بالعملية الفعلية ولا يتجاوز نظام الصلاحيات أو hard-deny. · Bound to the real request; permissions/hard-deny stay enforced.", style="tui.dim")
    root["footer"].update(Panel(footer, border_style="tui.border", box=box.ROUNDED, padding=(0, 1)))
    root["status"].update(_status_bar(controller, width))
    return root


def _confirmation_screen(controller: TuiController, width: int, height: int) -> Layout:
    pending = controller.pending_confirmation
    if pending is None:
        return _chat_screen(controller, width, height)
    header_h = 5
    footer_h = 4
    status_h = 1
    body_h = max(5, height - header_h - footer_h - status_h)
    root = Layout()
    root.split_column(
        Layout(name="header", size=header_h),
        Layout(name="body", ratio=1),
        Layout(name="footer", size=footer_h),
        Layout(name="status", size=status_h),
    )
    root["header"].update(_brand_header(controller, width, header_h, full=False, mode_label="Confirm · تأكيد"))
    inner_w = max(12, width - 8)
    inner_h = max(3, body_h - 4)
    lines = _render_lines(Text(pending.question, style="tui.silver"), inner_w)
    lines = [line for line in lines if line is not None]
    for line in lines:
        line.rstrip()
    lines.append(_blank_text())
    buttons = Text()
    cancel_selected = pending.selected != "allow"
    confirm_selected = pending.selected == "allow"
    buttons.append("   ")
    buttons.append("[ إلغاء · Cancel ]", style=("tui.selected" if cancel_selected else "tui.button_off"))
    buttons.append("     ")
    buttons.append("[ تأكيد · Confirm ]", style=("tui.selected" if confirm_selected else "tui.button_off"))
    lines.append(buttons)
    panel = Panel(
        _join_lines(lines[: max(3, inner_h)]),
        title=Text("تأكيد · Confirm", style="tui.heading"),
        title_align="left",
        border_style="tui.border2",
        box=box.ROUNDED,
        padding=(1, 2),
    )
    root["body"].update(panel)
    footer = Text()
    footer.append("←/→ اختيار · Enter تأكيد · y تأكيد · n إلغاء · Esc إلغاء", style="tui.accent")
    footer.append("\n")
    footer.append("لن يُنفّذ أي تعديل قبل اختيارك. · No change is applied before your explicit confirmation.", style="tui.dim")
    root["footer"].update(Panel(footer, border_style="tui.border", box=box.ROUNDED, padding=(0, 1)))
    root["status"].update(_status_bar(controller, width))
    return root


def build_screen(controller: TuiController, *, width: int = 100, height: int = 32,
                 screen: str | None = None) -> Layout:
    chosen = screen or ("tools" if controller.selector is not None else
                        "approval" if controller.pending_approval is not None else
                        "confirm" if controller.pending_confirmation is not None else
                        controller.view)
    if controller.pending_approval is not None and chosen == "approval":
        return _approval_screen(controller, width, height)
    if controller.pending_confirmation is not None and chosen == "confirm":
        return _confirmation_screen(controller, width, height)
    if chosen == "tools" or (controller.selector is not None and chosen == "tools"):
        return _tools_selector_screen(controller, width, height)
    if chosen == "threads":
        return _threads_screen(controller, width, height)
    if chosen == "rooms":
        return _rooms_screen(controller, width, height)
    if chosen == "terminal":
        return _terminal_screen(controller, width, height)
    if chosen == "chat":
        return _chat_screen(controller, width, height)
    return _dashboard_screen(controller, width, height)


def render_screen(controller: TuiController, *, width: int = 100, height: int = 32,
                  ansi: bool = True, screen: str | None = None) -> str:
    """Render a full TUI screen as text (ANSI colored or plain)."""
    width = max(48, min(240, int(width or 100)))
    height = max(12, min(80, int(height or 32)))
    layout = build_screen(controller, width=width, height=height, screen=screen)
    buffer = io.StringIO()
    console = Console(
        file=buffer,
        width=width,
        height=height,
        force_terminal=bool(ansi),
        color_system="truecolor" if ansi else None,
        no_color=not ansi,
        emoji=False,
        theme=TUI_THEME,
        highlight=False,
        markup=False,
    )
    console.print(layout, end="")
    raw_lines = buffer.getvalue().splitlines()
    if ansi:
        lines = raw_lines[:height]
        while len(lines) < height:
            lines.append("")
        return "\n".join(lines) + "\n"
    plain_lines = []
    for line in raw_lines[:height]:
        plain_lines.append(line.rstrip())
    while len(plain_lines) < height:
        plain_lines.append("")
    return "\n".join(plain_lines) + "\n"


__all__ = [
    "TUI_THEME", "KAI_LOGO_FULL", "KAI_LOGO_SMALL", "build_screen", "render_screen",
]
