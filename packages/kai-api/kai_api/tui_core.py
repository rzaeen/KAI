"""KAI TUI core: real dashboard data, session/tool logic and internal commands.

This module is UI-independent (no TTY reads/writes and no ANSI output) so the
dashboard builder, tool grouping, selector logic, internal commands and live
agent event handling can be tested deterministically. Rendering lives in
``tui_render`` and the interactive terminal loop lives in ``tui_app``.
"""
from __future__ import annotations

import asyncio
import importlib.util
import inspect
import json
import os
import re
import shlex
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

KAI_WELCOME = (
    "أهلاً بك في KAI — مساعدك المحلي أولاً. اكتب رسالتك أو /help للأوامر الداخلية.  "
    "Welcome to KAI — type a message or /help."
)

COMMAND_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("sessions", "الجلسات · Sessions"),
    ("control", "التحكم بالعمل · Work control"),
    ("models", "النماذج والسلوك · Models & behaviour"),
    ("skills", "المهارات والمعرفة · Skills & knowledge"),
    ("automation", "الأتمتة · Automation"),
    ("recovery", "الاسترداد والفحص · Recovery & inspection"),
)


@dataclass(frozen=True)
class CommandSpec:
    name: str
    usage: str
    description: str
    category: str
    status: str = "working"  # working | soon
    reason: str = ""


COMMAND_SPECS: tuple[CommandSpec, ...] = (
    # Sessions
    CommandSpec("/new", "/new [name]", "بدء جلسة جديدة باسم اختياري · Start a new session", "sessions"),
    CommandSpec("/status", "/status", "حالة الجلسة والنموذج والأدوات الحقيقية · Real session/model/tools status", "sessions"),
    CommandSpec("/resume", "/resume [name]", "استئناف/تبديل جلسة محفوظة بالاسم أو المعرف · Resume/switch a saved session", "sessions"),
    CommandSpec("/sessions", "/sessions [id|n]", "سرد الجلسات الحقيقية وتبديلها · List/switch real sessions", "sessions"),
    CommandSpec("/title", "/title <title>", "تسمية الجلسة الحالية في SQLite · Rename the current session", "sessions"),
    CommandSpec("/retry", "/retry", "إعادة إرسال آخر رسالة مستخدم · Retry the last user message", "sessions"),
    CommandSpec("/undo", "/undo [N]", "حذف آخر N أدوار بعد تأكيد · Delete last N turns after confirmation", "sessions"),
    CommandSpec("/compress", "/compress [turns]", "تقليم آمن صريح للسياق مع ملخص محفوظ · Explicit safe context trim with saved summary", "sessions"),
    CommandSpec("/context", "/context [all]", "استخدام وحدود السياق الفعلية · Real context usage and limits", "sessions"),
    CommandSpec("/branch", "/branch [name]", "فرع جلسة جديد بنسخ الرسائل · Branch session by copying messages", "sessions"),
    # Work control
    CommandSpec("/stop", "/stop", "إلغاء حقيقي للتوليد والمهام الخلفية · Real cancel of current run/background tasks", "control"),
    CommandSpec("/queue", "/queue <prompt>", "إرسال الطلب بعد انتهاء الدور الحالي · Queue a prompt for after the current turn", "control"),
    CommandSpec("/steer", "/steer <prompt>", "حقن توجيه داخل الدور الجاري بين الخطوات · Inject a mid-turn steer between steps", "control"),
    CommandSpec("/background", "/background <prompt>", "مهمة خلفية حقيقية via asyncio task · Real background agent task", "control"),
    CommandSpec("/agents", "/agents", "المهام الخلفية والوكلاء الفرعيون النشطون · Active background tasks and subagents", "control"),
    CommandSpec("/goal", "/goal [text]", "سرد/إنشاء هدف دائم حقيقي · List/create a real persistent goal", "control"),
    CommandSpec("/subgoal", "/subgoal <text>", "تعديل معيار إنجاز الهدف الحقيقي · Update current goal criteria", "control"),
    CommandSpec("/heartbeat", "/heartbeat <on|off|N>", "نبضة مجدولة حقيقية عبر SchedulerStore · Real scheduler heartbeat", "control"),
    # Models & behaviour
    CommandSpec("/model", "/model [name]", "عرض أو تبديل النموذج عبر مسار الإعدادات · Show/switch active model", "models"),
    CommandSpec("/personality", "/personality [name]", "ربط ملف بوت/شخصية KAI حقيقي (Bot profile) · Link a real KAI bot profile", "models"),
    CommandSpec("/approvals", "/approvals [manual|smart|off]", "سياسة الموافقات عبر auto_approve القائم · Approval policy via existing auto_approve", "models"),
    CommandSpec("/yolo", "/yolo", "تفعيل auto_approve بعد تأكيد صريح مع بقاء hard-deny · Explicit auto-approve, hard-deny intact", "models"),
    CommandSpec("/reasoning", "/reasoning <low|medium|high>", "مستوى الاستدلال · Reasoning effort", "models", "soon",
                "لا يوجد إعداد reasoning effort أو دعم مزوّد مربوط بعد · No reasoning-effort setting/provider support is wired yet."),
    CommandSpec("/fast", "/fast <on|off>", "الوضع السريع · Fast mode", "models", "soon",
                "لا يوجد إعداد fast mode أو دعم مزوّد مربوط بعد · No fast-mode setting/provider support is wired yet."),
    CommandSpec("/voice", "/voice", "الصوت · Voice", "models", "soon",
                "لا توجد واجهة صوتية STT/TTS في الخلفية الحالية · No voice/STT/TTS backend is implemented yet."),
    # Skills & knowledge
    CommandSpec("/skills", "/skills [enable|disable name]", "قائمة وإدارة المهارات الحقيقية · Real skills list/toggle", "skills"),
    CommandSpec("/learn", "/learn <source>", "تثبيت/تعلم مهارة من مصدر via المثبّت القائم · Install/learn a skill from a source", "skills"),
    CommandSpec("/memory", "/memory [search|stats|list]", "بحث/إحصاءات/قائمة الذاكرة الحقيقية · Real MemoryStore search/stats/list", "skills"),
    CommandSpec("/init", "/init [notes]", "توليد/تحديث AGENTS.md بعد موافقة وكتابة ذرية · Generate/update AGENTS.md after consent", "skills"),
    CommandSpec("/tools", "/tools", "فتح محدد الأدوات للجلسة الحالية · Open the session tools selector", "skills"),
    CommandSpec("/browser", "/browser [url]", "حالة أداة المتصفح أو توجيه مهمة متصفح حقيقية · Browser tool status/guidance", "skills"),
    CommandSpec("/<skill-name>", "/<skill-name> [text]", "تشغيل مهارة مثبتة داخل المحادثة · Run an enabled skill in the conversation", "skills"),
    CommandSpec("/suggestions", "/suggestions", "اقتراح دروس مستخلصة من جلسة حقيقية · Suggest lessons from the real session", "skills"),
    CommandSpec("/refine", "/refine", "حفظ الدروس المقترحة في الذاكرة بعد موافقة · Save suggested lessons after confirmation", "skills"),
    # Automation
    CommandSpec("/cron", "/cron [list|add|pause|resume|remove]", "إدارة المهام المجدولة عبر SchedulerStore الحقيقي · Manage real scheduled tasks", "automation"),
    CommandSpec("/blueprint", "/blueprint [template_id]", "قوالب بوتات KAI الحقيقية · Real KAI bot templates", "automation"),
    CommandSpec("/kanban", "/kanban", "لوحة كانبان · Kanban board", "automation", "soon",
                "لا يوجد Backend للوحات كانبان أو لوحة مهام مشتركة بعد · No kanban/shared task-board backend exists yet."),
    # Recovery & inspection
    CommandSpec("/rollback", "/rollback [name]", "استرجاع لقطة git بعد تأكيد (إن كانت مساحة العمل مستودعاً) · Apply a git snapshot after confirmation", "recovery"),
    CommandSpec("/snapshot", "/snapshot [name]", "لقطة git مؤقتة بعد تأكيد (إن كانت مساحة العمل مستودعاً) · Create a git snapshot after confirmation", "recovery"),
    CommandSpec("/threads", "/threads [all]", "مواضيع البوتات بحالاتها الحية (كانبان) · Bot threads board", "sessions"),
    CommandSpec("/thread", "/thread <id|new [title]>", "فتح موضوع أو إنشاء موضوع جديد دون فقدان المسودة · Open or create a bot thread", "sessions"),
    CommandSpec("/rooms", "/rooms", "الغرف متعددة البوتات · Multi-bot rooms", "sessions"),
    CommandSpec("/room", "/room <id|new [title]>", "فتح غرفة أو إنشاؤها وإرسال رسالة/إشارة @بوت · Open/create a room", "sessions"),
    CommandSpec("/terminal", "/terminal [id|new [device]]", "عرض شجرة الطرفيات وفتح جلسة · Show terminal tree or open a session", "sessions"),
    CommandSpec("/tasks", "/tasks", "المهام المجدولة والخطط الحقيقية · Real scheduled tasks and plans", "automation"),
    CommandSpec("/diff", "/diff", "فروقات git الحقيقية في مساحة العمل · Real git diff summary", "recovery"),
    CommandSpec("/save", "/save [json|md]", "تصدير الجلسة عبر مسار التصدير القائم · Export session through existing export path", "recovery"),
    CommandSpec("/usage", "/usage", "التوكنز والتكلفة الحقيقية من run_costs/usage · Real tokens/cost from run_costs/usage", "recovery"),
    CommandSpec("/insights", "/insights [--days 7|30|90]", "تحليلات الاستخدام والتكلفة والأدوات · Usage/cost/tool analytics for 7/30/90 days", "recovery"),
    CommandSpec("/debug", "/debug", "فحص مختصر للحالة وdoctor · Concise status/doctor summary", "recovery"),
    CommandSpec("/version", "/version", "إصدار KAI · Show KAI version", "recovery"),
    CommandSpec("/update", "/update [--check]", "فحص التحديث فقط بلا تثبيت · Check updates only (no auto-install)", "recovery"),
    CommandSpec("/help", "/help", "قائمة الأوامر كاملة مقسمة (يعمل / قريباً) · Full grouped command list", "recovery"),
    CommandSpec("/clear", "/clear", "مسح عرض المحادثة · Clear the visible conversation", "recovery"),
    CommandSpec("/quit", "/quit", "الخروج من KAI TUI · Quit KAI TUI", "recovery"),
    CommandSpec("/exit", "/exit", "مرادف للخروج · Alias for /quit", "recovery"),
)

COMMAND_CATEGORY_LABELS = dict(COMMAND_CATEGORIES)
INTERNAL_COMMANDS: dict[str, str] = {spec.name: spec.description for spec in COMMAND_SPECS}

TOOL_GROUPS: tuple[tuple[str, str], ...] = (
    ("files", "ملفات · Files"),
    ("terminal", "طرفية وتنفيذ · Terminal"),
    ("web", "ويب ومتصفح · Web"),
    ("memory", "ذاكرة ومهارات · Memory"),
    ("tasks", "مهام ووكلاء · Agents"),
    ("mcp", "MCP"),
    ("system", "نظام · System"),
    ("other", "أخرى · Other"),
)

SKILL_CATEGORY_LABELS: dict[str, str] = {
    "": "أساسية · Core",
    "core": "أساسية · Core",
    "development": "تطوير · Development",
    "productivity": "إنتاجية · Productivity",
    "writing": "كتابة · Writing",
    "communication": "تواصل · Communication",
    "data": "بيانات · Data",
    "research": "بحث · Research",
    "files": "ملفات · Files",
}
_SKILL_CATEGORY_ORDER = (
    "", "core", "development", "productivity", "writing", "communication",
    "data", "research", "files",
)
_TOOL_CATEGORY_ORDER = {cid: idx for idx, (cid, _) in enumerate(TOOL_GROUPS)}
_TOOL_CATEGORY_LABELS = dict(TOOL_GROUPS)

_TOOL_CATEGORY_BY_NAME: dict[str, str] = {
    "file_manager": "files",
    "git": "files",
    "terminal": "terminal",
    "python_runner": "terminal",
    "run_python": "terminal",
    "run_command": "terminal",
    "shell": "terminal",
    "bash": "terminal",
    "web_search": "web",
    "browser": "web",
    "http_request": "web",
    "skills_list": "memory",
    "skill_view": "memory",
    "memory_search": "memory",
    "memory_add": "memory",
    "memory_get": "memory",
    "memory_summary": "memory",
    "delegate_task": "tasks",
    "system_info": "system",
}


def categorize_tool(name: str, description: str = "") -> str:
    """Map a real tool to one of KAI's fixed categories without inventing tools."""
    key = str(name or "").strip()
    if key.startswith("mcp__") or key.lower().startswith("mcp_"):
        return "mcp"
    lowered = key.lower()
    if lowered in _TOOL_CATEGORY_BY_NAME:
        return _TOOL_CATEGORY_BY_NAME[lowered]
    if lowered.startswith("memory_") or "memory" in lowered:
        return "memory"
    if lowered.startswith("skill") or "skill" in lowered:
        return "memory"
    if any(word in lowered for word in ("plan", "goal", "task", "schedule", "agent", "delegate", "subagent")):
        return "tasks"
    if any(word in lowered for word in ("web", "http", "browser", "search", "fetch", "url")):
        return "web"
    if any(word in lowered for word in ("file", "git", "folder", "path")):
        return "files"
    if any(word in lowered for word in ("shell", "command", "python", "exec", "terminal", "run")):
        return "terminal"
    if any(word in lowered for word in ("system", "disk", "cpu", "health", "info")):
        return "system"
    desc = str(description or "").lower()
    if "mcp" in desc and "server" in desc:
        return "mcp"
    return "other"


def categorize_skill(category: Any) -> str:
    return str(category or "").strip().lower()


def format_tokens(value: Any) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return "—"
    if number < 0:
        return "—"
    if number >= 1_000_000:
        return f"{number / 1_000_000:.1f}M".replace(".0M", "M")
    if number >= 1000:
        return f"{number / 1000:.1f}k".replace(".0k", "k")
    return str(int(number))


def format_duration(seconds: Any) -> str:
    if seconds is None:
        return "—"
    try:
        value = max(0.0, float(seconds))
    except (TypeError, ValueError, OverflowError):
        return "—"
    if value < 60:
        return f"{value:.1f}s"
    minutes = int(value // 60)
    return f"{minutes}m {int(value % 60)}s"


def redact_text(value: Any) -> str:
    text = str(value if value is not None else "")
    try:
        from kai_memory import redact_secrets
        return redact_secrets(text)
    except Exception:
        return text


_SENSITIVE_ARG_KEY = re.compile(
    r"(?i)(api[_\- ]?key|token|secret|password|passwd|pwd|authorization|cookie|credential|private[_\- ]?key)"
)


def sanitize_arguments(value: Any, key: str | None = None) -> Any:
    """Redact sensitive tool arguments before showing them in an approval dialog."""
    try:
        from kai_memory import redact_tool_arguments
        return redact_tool_arguments(value, key)
    except Exception:
        if key is not None and _SENSITIVE_ARG_KEY.search(str(key)):
            if value in (None, "", {}, []):
                return value
            if isinstance(value, dict):
                return {str(k): "[REDACTED]" for k in value}
            if isinstance(value, list):
                return ["[REDACTED]" for _ in value]
            return "[REDACTED]"
        if isinstance(value, dict):
            return {str(k): sanitize_arguments(v, str(k)) for k, v in value.items()}
        if isinstance(value, list):
            return [sanitize_arguments(v) for v in value]
        if isinstance(value, str):
            return redact_text(value)
        return value


def summarize_output(value: Any, limit: int = 110) -> str:
    text = re.sub(r"\s+", " ", redact_text(value or "")).strip()
    if len(text) > limit:
        return text[: max(0, limit - 1)].rstrip() + "…"
    return text


@dataclass
class ToolGroup:
    id: str
    label: str
    tools: list[dict[str, Any]] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.tools)

    @property
    def names(self) -> list[str]:
        return [str(t.get("name") or "") for t in self.tools]


@dataclass
class SkillGroup:
    id: str
    label: str
    skills: list[dict[str, Any]] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.skills)

    @property
    def names(self) -> list[str]:
        return [str(s.get("name") or "") for s in self.skills]


@dataclass
class DashboardData:
    version: str
    provider: str
    model: str
    active_ref: str
    context_used: int | None
    context_limit: int | None
    context_ratio: float | None
    workspace: str
    session_id: str
    ollama: dict[str, Any]
    tool_groups: list[ToolGroup]
    skill_groups: list[SkillGroup]
    tool_count: int
    skill_count: int
    skill_enabled_count: int
    enabled_tool_count: int
    command_count: int
    update_available: str | None = None
    welcome: str = KAI_WELCOME
    notice: str = ""


@dataclass
class ToolRun:
    id: str
    name: str
    arguments_preview: str = ""
    status: str = "running"
    started_at: float = field(default_factory=time.monotonic)
    elapsed: float | None = None
    result_preview: str = ""
    ok: bool | None = None


@dataclass
class TuiMessage:
    role: str
    content: str = ""
    tools: list[ToolRun] = field(default_factory=list)
    evidence_status: str = ""
    evidence: list[dict[str, Any]] = field(default_factory=list)
    streaming: bool = False
    cancelled: bool = False
    error: str = ""
    created_at: float = field(default_factory=time.time)


@dataclass
class PendingApproval:
    request: Any
    future: asyncio.Future
    selected: str = "deny"  # safe default: explicit allow is required

    @property
    def tool(self) -> str:
        return str(getattr(self.request, "tool", "") or "")

    @property
    def level(self) -> str:
        return str(getattr(self.request, "level", "dangerous") or "dangerous")

    @property
    def summary(self) -> str:
        raw = getattr(self.request, "summary", "") or ""
        return summarize_output(raw, 220)

    @property
    def arguments(self) -> dict[str, Any]:
        args = getattr(self.request, "arguments", {}) or {}
        safe = sanitize_arguments(args)
        return safe if isinstance(safe, dict) else {}


@dataclass
class PendingConfirmation:
    question: str
    action: Any
    selected: str = "deny"  # safe default; explicit yes required


@dataclass
class BackgroundTask:
    id: str
    prompt: str
    session_id: str
    status: str = "running"  # running | completed | failed | cancelled
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    output: str = ""
    error: str = ""
    task: Any = None

    @property
    def elapsed(self) -> float:
        end = self.finished_at if self.finished_at is not None else time.time()
        return max(0.0, end - self.started_at)


# ── catalog collection/grouping ──────────────────────────────────────────────
def _normalize_tool(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        name = str(raw.get("name") or "")
        description = str(raw.get("description") or "")
        permission = str(raw.get("permission") or "read")
        timeout = raw.get("timeout")
    else:
        name = str(getattr(raw, "name", "") or "")
        description = str(getattr(raw, "description", "") or "")
        permission = str(getattr(raw, "permission", "read") or "read")
        timeout = getattr(raw, "timeout", None)
    return {
        "name": name,
        "description": " ".join(description.split()),
        "permission": permission,
        "timeout": timeout,
    }


def collect_tools(container: Any) -> list[dict[str, Any]]:
    registry = getattr(container, "tools", None)
    if registry is None:
        return []
    raw: list[Any] = []
    try:
        if hasattr(registry, "describe") and callable(registry.describe):
            raw = list(registry.describe() or [])
        elif hasattr(registry, "all") and callable(registry.all):
            raw = list(registry.all() or [])
        elif hasattr(registry, "names") and callable(registry.names):
            raw = [{"name": name} for name in (registry.names() or [])]
    except Exception:
        raw = []
    tools: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        tool = _normalize_tool(item)
        if not tool["name"] or tool["name"] in seen:
            continue
        seen.add(tool["name"])
        tools.append(tool)
    tools.sort(key=lambda t: t["name"])
    return tools


def group_tools(tools: Iterable[dict[str, Any]]) -> list[ToolGroup]:
    buckets: dict[str, list[dict[str, Any]]] = {cid: [] for cid, _ in TOOL_GROUPS}
    for raw in tools:
        tool = _normalize_tool(raw)
        if not tool["name"]:
            continue
        category = categorize_tool(tool["name"], tool["description"])
        buckets.setdefault(category, []).append(tool)
    groups: list[ToolGroup] = []
    for category in sorted(buckets, key=lambda c: (_TOOL_CATEGORY_ORDER.get(c, 999), c)):
        items = buckets[category]
        if not items:
            continue
        items.sort(key=lambda t: t["name"])
        label = _TOOL_CATEGORY_LABELS.get(category, category)
        groups.append(ToolGroup(id=category, label=label, tools=items))
    return groups


def _normalize_skill(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, dict):
        name = str(raw.get("name") or "").strip()
        if not name:
            return None
        category = categorize_skill(raw.get("category"))
        enabled = raw.get("enabled")
        disabled = bool(raw.get("disabled", False))
        revoked = bool(raw.get("revoked", False))
        if enabled is None:
            enabled = not disabled and not revoked
        return {
            "name": name,
            "description": " ".join(str(raw.get("description") or "").split()),
            "category": category,
            "enabled": bool(enabled) and not disabled and not revoked,
            "disabled": disabled,
            "revoked": revoked,
            "version": str(raw.get("version") or ""),
            "source": str(raw.get("source") or ""),
            "tools": list(raw.get("tools") or []),
        }
    name = str(getattr(raw, "name", "") or "").strip()
    if not name:
        return None
    summary_fn = getattr(raw, "summary", None)
    data: dict[str, Any] = {}
    if callable(summary_fn):
        try:
            data = dict(summary_fn() or {})
        except Exception:
            data = {}
    data.setdefault("name", name)
    data.setdefault("description", getattr(raw, "description", ""))
    data.setdefault("category", getattr(raw, "category", ""))
    data.setdefault("version", getattr(raw, "version", ""))
    data.setdefault("source", getattr(raw, "source", ""))
    data.setdefault("tools", list(getattr(raw, "tools", []) or []))
    return _normalize_skill(data)


def collect_skills(container: Any) -> list[dict[str, Any]]:
    registry = getattr(container, "skills", None)
    if registry is None:
        return []
    raw: list[Any] = []
    try:
        if hasattr(registry, "catalog") and callable(registry.catalog):
            raw = list(registry.catalog() or [])
        elif hasattr(registry, "list") and callable(registry.list):
            try:
                raw = list(registry.list(include_disabled=True) or [])
            except TypeError:
                raw = list(registry.list() or [])
        elif hasattr(registry, "all") and callable(registry.all):
            raw = list(registry.all() or [])
    except Exception:
        raw = []
    skills: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        skill = _normalize_skill(item)
        if not skill or skill["name"] in seen:
            continue
        seen.add(skill["name"])
        skills.append(skill)
    # catalog() can include disabled/revoked rows; augment with disabled names if
    # the registry exposes them and they are not already present.
    try:
        disabled_names = set(registry.disabled_names() or [])
    except Exception:
        disabled_names = set()
    for skill in skills:
        if skill["name"] in disabled_names:
            skill["disabled"] = True
            skill["enabled"] = False
    skills.sort(key=lambda s: (_skill_order(s["category"]), s["category"], s["name"]))
    return skills


def _skill_order(category: str) -> int:
    try:
        return _SKILL_CATEGORY_ORDER.index(category)
    except ValueError:
        return len(_SKILL_CATEGORY_ORDER)


def group_skills(skills: Iterable[dict[str, Any]]) -> list[SkillGroup]:
    buckets: dict[str, list[dict[str, Any]]] = {}
    for raw in skills:
        skill = _normalize_skill(raw)
        if not skill:
            continue
        buckets.setdefault(skill["category"], []).append(skill)
    groups: list[SkillGroup] = []
    for category in sorted(buckets, key=lambda c: (_skill_order(c), c)):
        items = sorted(buckets[category], key=lambda s: s["name"])
        label = SKILL_CATEGORY_LABELS.get(category, category or "Other")
        groups.append(SkillGroup(id=category or "core", label=label, skills=items))
    return groups


# ── dashboard builder ────────────────────────────────────────────────────────
def _container_settings(container: Any) -> dict[str, Any]:
    settings = getattr(container, "settings", None)
    return settings if isinstance(settings, dict) else {}


def _model_info(container: Any) -> tuple[str, str, str]:
    router = getattr(container, "router", None)
    settings = _container_settings(container)
    provider = str(
        getattr(router, "active_provider", "") if router is not None else ""
    ) or str(settings.get("active_provider") or "")
    model = str(
        getattr(router, "active_model", "") if router is not None else ""
    ) or str(settings.get("active_model") or "")
    ref = f"{provider}:{model}" if model and provider else (model or "")
    return provider, model, ref


def _context_limit(container: Any, explicit: int | None = None) -> int | None:
    if explicit is not None:
        try:
            value = int(explicit)
            return value if value > 0 else None
        except (TypeError, ValueError, OverflowError):
            return None
    settings = _container_settings(container)
    raw = settings.get("max_context_tokens")
    try:
        value = int(raw)
        return value if value > 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _usage_used(usage: Any) -> int | None:
    if isinstance(usage, dict):
        total = usage.get("total_tokens")
        if isinstance(total, (int, float)) and not isinstance(total, bool) and total >= 0:
            return int(total)
        prompt = usage.get("prompt_tokens") or 0
        completion = usage.get("completion_tokens") or 0
        try:
            value = int(prompt) + int(completion)
            return value if value >= 0 else None
        except (TypeError, ValueError):
            return None
    return None


def _infer_ollama(container: Any, explicit: dict[str, Any] | None) -> dict[str, Any]:
    if isinstance(explicit, dict):
        return dict(explicit)
    for attr in ("_tui_ollama", "ollama"):
        value = getattr(container, attr, None)
        if isinstance(value, dict):
            return dict(value)
    connected = getattr(container, "ollama_connected", None)
    if connected is not None:
        return {"connected": bool(connected), "status": "connected" if connected else "disconnected"}
    return {"connected": None, "status": "unknown"}


def _workspace_string(container: Any) -> str:
    workspace = getattr(container, "workspace", None)
    if workspace is None:
        return str(Path.cwd())
    try:
        return str(Path(workspace).expanduser().resolve())
    except Exception:
        return str(workspace)


def _version_string(container: Any) -> str:
    from .container import KAI_VERSION
    return str(getattr(container, "version", None) or KAI_VERSION)


def build_dashboard(
    container: Any,
    *,
    session_id: str | None = None,
    usage: Any = None,
    context_limit: int | None = None,
    ollama: dict[str, Any] | None = None,
    update_available: str | None = None,
    disabled_tools: Iterable[str] | None = None,
    tools: Iterable[dict[str, Any]] | None = None,
    skills: Iterable[dict[str, Any]] | None = None,
    notice: str = "",
) -> DashboardData:
    """Build real dashboard data from a container or compatible mock."""
    tool_items = list(tools) if tools is not None else collect_tools(container)
    skill_items = list(skills) if skills is not None else collect_skills(container)
    tool_groups = group_tools(tool_items)
    skill_groups = group_skills(skill_items)
    all_names = [str(t.get("name") or "") for t in tool_items if t.get("name")]
    disabled = {str(n) for n in (disabled_tools or ())}
    enabled_count = len([n for n in all_names if n not in disabled])
    provider, model, ref = _model_info(container)
    limit = _context_limit(container, context_limit)
    used = _usage_used(usage)
    ratio: float | None = None
    if used is not None and limit and limit > 0:
        ratio = max(0.0, min(1.0, float(used) / float(limit)))
    sid = str(session_id or "new")
    return DashboardData(
        version=_version_string(container),
        provider=provider,
        model=model,
        active_ref=ref,
        context_used=used,
        context_limit=limit,
        context_ratio=ratio,
        workspace=_workspace_string(container),
        session_id=sid,
        ollama=_infer_ollama(container, ollama),
        tool_groups=tool_groups,
        skill_groups=skill_groups,
        tool_count=len(tool_items),
        skill_count=len(skill_items),
        skill_enabled_count=sum(1 for s in skill_items if s.get("enabled", True) and not s.get("revoked")),
        enabled_tool_count=enabled_count,
        command_count=len(INTERNAL_COMMANDS),
        update_available=update_available,
        notice=notice,
    )


collect_dashboard = build_dashboard


# ── tools selector ───────────────────────────────────────────────────────────
class ToolSelectorState:
    """Interactive tools selector model (navigation, group toggling, confirm/cancel)."""

    def __init__(self, groups: Iterable[ToolGroup], disabled_tools: Iterable[str] = ()) -> None:
        self.groups = [ToolGroup(id=g.id, label=g.label, tools=[dict(t) for t in g.tools])
                       for g in groups if g.tools]
        disabled = {str(n) for n in disabled_tools}
        self.selection: dict[str, bool] = {}
        for group in self.groups:
            for tool in group.tools:
                name = str(tool.get("name") or "")
                if name:
                    self.selection[name] = name not in disabled
        self.original = dict(self.selection)
        self.index = 0
        self.closed = False
        self.confirmed = False
        self.result: dict[str, bool] | None = None

    @property
    def total_count(self) -> int:
        return len(self.selection)

    @property
    def selected_count(self) -> int:
        return sum(1 for value in self.selection.values() if value)

    @property
    def current(self) -> ToolGroup | None:
        if not self.groups:
            return None
        return self.groups[self.index]

    def move(self, delta: int) -> ToolGroup | None:
        if not self.groups:
            return None
        self.index = (self.index + int(delta)) % len(self.groups)
        return self.current

    def move_up(self) -> ToolGroup | None:
        return self.move(-1)

    def move_down(self) -> ToolGroup | None:
        return self.move(1)

    def toggle_group(self, index: int | None = None) -> bool | None:
        if not self.groups:
            return None
        group = self.groups[self.index if index is None else int(index) % len(self.groups)]
        names = [str(t.get("name") or "") for t in group.tools if t.get("name")]
        if not names:
            return None
        target = not all(self.selection.get(name, False) for name in names)
        for name in names:
            self.selection[name] = target
        return target

    toggle_current = toggle_group

    def confirm(self) -> dict[str, bool]:
        self.result = dict(self.selection)
        self.confirmed = True
        self.closed = True
        return dict(self.result)

    def cancel(self) -> None:
        self.selection = dict(self.original)
        self.result = None
        self.confirmed = False
        self.closed = True


# ── controller ───────────────────────────────────────────────────────────────
class TuiController:
    """Stateful TUI controller wired to the real AppContainer/services."""

    def __init__(self, container: Any, *, session_id: str | None = None,
                 notify: Any = None, ollama: dict[str, Any] | None = None,
                 update_available: str | None = None) -> None:
        self.container = container
        self.notify = notify or (lambda: None)
        self.session_id = str(session_id or uuid.uuid4().hex[:16])
        self.view = "dashboard"  # dashboard | chat | threads | rooms | terminal
        self.active_thread_id: int | None = None
        self.active_room_id: int | None = None
        self.active_terminal_id: str | None = None
        self.messages: list[TuiMessage] = []
        self.selector: ToolSelectorState | None = None
        self.pending_approval: PendingApproval | None = None
        self.running = False
        self.cancel_event: asyncio.Event | None = None
        self.run_task: asyncio.Task | None = None
        self.run_started_at: float | None = None
        self.run_elapsed: float | None = None
        self.last_status = "ready"  # ready | working | stopped | error
        self.usage: dict[str, Any] | None = None
        self.context_limit = _context_limit(container)
        self.ollama = dict(ollama) if isinstance(ollama, dict) else {}
        self.update_available = update_available
        self.notice = ""
        self.welcome = KAI_WELCOME
        self.should_quit = False
        self.bot_id: str | None = None
        self.profile_name: str = "default"
        self.current_goal_id: int | None = None
        self.heartbeat_task_id: int | None = None
        self.pending_confirmation: PendingConfirmation | None = None
        self.queued_prompts: list[str] = []
        self.steer_prompts: list[str] = []
        self.background_tasks: dict[str, BackgroundTask] = {}
        self.background_counter = 0
        self.snapshots: dict[str, dict[str, Any]] = {}
        self.last_suggestions: list[str] = []
        self.command_task: asyncio.Task | None = None
        # Per-session tool disabling (in memory only; never writes settings.json).
        self.session_disabled_tools: dict[str, set[str]] = {}
        self.tools: list[dict[str, Any]] = []
        self.tool_groups: list[ToolGroup] = []
        self.all_tool_names: list[str] = []
        self.skills: list[dict[str, Any]] = []
        self.skill_groups: list[SkillGroup] = []
        # Input state (used by the interactive runtime and snapshot rendering).
        self.input_buffer = ""
        self.input_cursor = 0
        self.history: list[str] = []
        self.history_index = 0
        self.draft_before_history = ""
        self.active_skills: list[str] = []
        self._refresh_catalog()
        self.refresh_dashboard()

    # -- notifications/state helpers ----------------------------------------
    def _notify(self) -> None:
        try:
            self.notify()
        except Exception:
            pass

    def refresh_catalog(self) -> None:
        self.tools = collect_tools(self.container)
        self.tool_groups = group_tools(self.tools)
        self.all_tool_names = [str(t.get("name") or "") for t in self.tools if t.get("name")]
        self.skills = collect_skills(self.container)
        self.skill_groups = group_skills(self.skills)

    _refresh_catalog = refresh_catalog

    def refresh_dashboard(self, *, ollama: dict[str, Any] | None = None,
                          update_available: str | None = None) -> DashboardData:
        self.refresh_catalog()
        if isinstance(ollama, dict):
            self.ollama = dict(ollama)
        if update_available is not None:
            self.update_available = update_available
        self.context_limit = _context_limit(self.container)
        self._notify()
        return self.dashboard()

    def dashboard(self) -> DashboardData:
        return build_dashboard(
            self.container,
            session_id=self.session_id,
            usage=self.usage,
            context_limit=self.context_limit,
            ollama=self.ollama or None,
            update_available=self.update_available,
            disabled_tools=self.disabled_tool_names,
            tools=self.tools,
            skills=self.skills,
            notice=self.notice,
        )

    @property
    def disabled_tool_names(self) -> set[str]:
        return set(self.session_disabled_tools.get(self.session_id, set()))

    @property
    def enabled_tool_names(self) -> list[str]:
        disabled = self.disabled_tool_names
        return sorted(name for name in self.all_tool_names if name not in disabled)

    @property
    def enabled_tool_count(self) -> int:
        return len(self.enabled_tool_names)

    @property
    def tool_allowlist(self) -> set[str]:
        return set(self.enabled_tool_names)

    @property
    def context_used(self) -> int | None:
        return _usage_used(self.usage)

    @property
    def model_ref(self) -> str:
        _provider, _model, ref = _model_info(self.container)
        return ref

    @property
    def overlay(self) -> str | None:
        if self.pending_approval is not None:
            return "approval"
        if self.pending_confirmation is not None:
            return "confirm"
        if self.selector is not None:
            return "tools"
        return None

    @property
    def elapsed_seconds(self) -> float | None:
        if self.running and self.run_started_at is not None:
            return max(0.0, time.monotonic() - self.run_started_at)
        return self.run_elapsed

    # -- tools selector ------------------------------------------------------
    def open_tools_selector(self) -> ToolSelectorState:
        self.refresh_catalog()
        self.selector = ToolSelectorState(self.tool_groups, self.disabled_tool_names)
        self.notice = ""
        self._notify()
        return self.selector

    def apply_tool_selection(self, selection: dict[str, bool] | None = None) -> int:
        if selection is None:
            selection = self.selector.result if self.selector and self.selector.result is not None else (
                self.selector.selection if self.selector else {}
            )
        all_names = set(self.all_tool_names)
        disabled = {str(name) for name, enabled in dict(selection or {}).items()
                    if name in all_names and not bool(enabled)}
        self.session_disabled_tools[self.session_id] = disabled
        self.selector = None
        self.refresh_catalog()
        self.notice = f"تم تطبيق الأدوات · Tools enabled: {self.enabled_tool_count}/{len(self.all_tool_names)}"
        self._add_system(self.notice)
        self._notify()
        return self.enabled_tool_count

    def cancel_tools_selector(self) -> None:
        if self.selector is not None:
            self.selector.cancel()
        self.selector = None
        self._notify()

    def handle_selector_key(self, key: str) -> str | None:
        selector = self.selector
        if selector is None:
            return None
        if key in ("up", "k"):
            selector.move_up()
            return "move"
        if key in ("down", "j"):
            selector.move_down()
            return "move"
        if key == " ":
            selector.toggle_group()
            return "toggle"
        if key in ("enter", "\r", "\n"):
            result = selector.confirm()
            self.apply_tool_selection(result)
            return "confirm"
        if key in ("esc", "escape"):
            self.cancel_tools_selector()
            return "cancel"
        return None

    # -- messages and events -------------------------------------------------
    def _current_assistant(self) -> TuiMessage | None:
        for message in reversed(self.messages):
            if message.role == "assistant":
                return message
        return None

    def _ensure_assistant(self) -> TuiMessage:
        current = self._current_assistant()
        if current is None or not current.streaming:
            current = TuiMessage(role="assistant", streaming=True)
            self.messages.append(current)
        return current

    def _add_system(self, content: str, *, error: bool = False) -> TuiMessage:
        message = TuiMessage(role="system", content=str(content), error="error" if error else "")
        self.messages.append(message)
        return message

    def _add_user(self, content: str) -> TuiMessage:
        message = TuiMessage(role="user", content=str(content))
        self.messages.append(message)
        return message

    def apply_event(self, event: dict[str, Any]) -> None:
        if not isinstance(event, dict):
            return
        kind = event.get("type")
        if kind == "token":
            assistant = self._ensure_assistant()
            assistant.content += str(event.get("text") or "")
            self._notify()
            return
        if kind == "usage":
            usage = event.get("usage")
            if isinstance(usage, dict):
                self.usage = dict(usage)
            self._notify()
            return
        if kind == "tool_call":
            assistant = self._ensure_assistant()
            name = str(event.get("name") or "")
            args = event.get("arguments")
            try:
                args_text = json.dumps(sanitize_arguments(args or {}), ensure_ascii=False)
            except Exception:
                args_text = str(args or "")
            assistant.tools.append(ToolRun(
                id=str(event.get("id") or uuid.uuid4().hex[:8]),
                name=name,
                arguments_preview=summarize_output(args_text, 100),
                status="running",
                started_at=time.monotonic(),
            ))
            self._notify()
            return
        if kind == "tool_result":
            assistant = self._current_assistant() or self._ensure_assistant()
            call_id = str(event.get("id") or "")
            name = str(event.get("name") or "")
            record: ToolRun | None = None
            for item in reversed(assistant.tools):
                if (call_id and item.id == call_id) or (not call_id and item.name == name and item.status == "running"):
                    record = item
                    break
            if record is None:
                record = ToolRun(id=call_id or uuid.uuid4().hex[:8], name=name, started_at=time.monotonic())
                assistant.tools.append(record)
            ok = bool(event.get("ok"))
            record.ok = ok
            record.status = "ok" if ok else "failed"
            record.elapsed = max(0.0, time.monotonic() - record.started_at)
            raw = event.get("output") if ok else (event.get("error") or event.get("output") or "failed")
            record.result_preview = summarize_output(raw, 110)
            self._notify()
            return
        if kind == "evidence":
            assistant = self._ensure_assistant()
            entries = event.get("entries")
            assistant.evidence = list(entries) if isinstance(entries, list) else []
            assistant.evidence_status = str(event.get("status") or "")
            self._notify()
            return
        if kind == "skill_loaded":
            name = str(event.get("name") or "")
            if name and name not in self.active_skills:
                self.active_skills.append(name)
            self._notify()
            return
        if kind == "error":
            message = str(event.get("message") or event.get("code") or "error")
            code = str(event.get("code") or "")
            assistant = self._current_assistant()
            if assistant is not None and assistant.streaming:
                assistant.error = f"{code}: {message}" if code else message
            else:
                self._add_system(f"خطأ · Error: {code + ': ' if code else ''}{message}", error=True)
            self.notice = f"خطأ · Error: {code or 'error'}"
            self._notify()
            return
        if kind == "cancelled":
            assistant = self._current_assistant()
            if assistant is None:
                assistant = TuiMessage(role="assistant", streaming=False, cancelled=True)
                self.messages.append(assistant)
            assistant.streaming = False
            assistant.cancelled = True
            self.last_status = "stopped"
            self.notice = "تم إيقاف التوليد · Generation stopped"
            self._notify()
            return
        if kind == "done":
            assistant = self._ensure_assistant()
            final = event.get("content")
            if final is not None:
                if final or not assistant.content:
                    assistant.content = str(final)
            assistant.streaming = False
            status = str(event.get("evidence_status") or "")
            if status:
                assistant.evidence_status = status
            entries = event.get("evidence")
            if isinstance(entries, list):
                assistant.evidence = list(entries)
            self._notify()
            return
        if kind in ("route_changed", "status", "start", "skill_index", "skill_candidates"):
            self._notify()
            return

    # -- live message run ----------------------------------------------------
    def _supports_tool_allowlist(self, fn: Any) -> bool:
        if fn is None:
            return False
        try:
            sig = inspect.signature(fn)
        except (TypeError, ValueError):
            return True
        if "tool_allowlist" in sig.parameters:
            return True
        return any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())

    async def _approval_callback(self, request: Any) -> bool:
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        pending = PendingApproval(request=request, future=future)
        self.pending_approval = pending
        self.notice = "بانتظار موافقتك · Waiting for approval"
        self._notify()
        try:
            approved = await future
        except asyncio.CancelledError:
            if not future.done():
                future.cancel()
            raise
        finally:
            if self.pending_approval is pending:
                self.pending_approval = None
        return bool(approved)

    def resolve_approval(self, approve: bool | None = None) -> bool | None:
        pending = self.pending_approval
        if pending is None:
            return None
        if approve is None:
            approve = pending.selected == "allow"
        if not pending.future.done():
            pending.future.set_result(bool(approve))
        self.notice = (
            "تمت الموافقة على العملية · Action approved" if approve
            else "تم رفض العملية · Action denied"
        )
        self._notify()
        return bool(approve)

    def toggle_approval_choice(self) -> str:
        pending = self.pending_approval
        if pending is None:
            return "deny"
        pending.selected = "allow" if pending.selected == "deny" else "deny"
        self._notify()
        return pending.selected

    def handle_approval_key(self, key: str) -> bool | None:
        pending = self.pending_approval
        if pending is None:
            return None
        if key in ("left", "right", "tab", "h", "l"):
            self.toggle_approval_choice()
            return None
        if key in ("y", "Y"):
            return self.resolve_approval(True)
        if key in ("n", "N"):
            return self.resolve_approval(False)
        if key in ("enter", "\r", "\n"):
            return self.resolve_approval()
        if key in ("esc", "escape"):
            return self.resolve_approval(False)
        return None

    def start_run(self, text: str, *, skill_names: list[str] | None = None,
                  display_text: str | None = None) -> asyncio.Task:
        task = asyncio.create_task(
            self.run_message(text, skill_names=skill_names, display_text=display_text)
        )
        self.run_task = task
        return task

    async def run_message(self, text: str, *, skill_names: list[str] | None = None,
                          display_text: str | None = None) -> TuiMessage:
        text = str(text or "")
        if self.running:
            self.notice = "هناك عملية جارية · A run is already in progress"
            self._notify()
            return self._current_assistant() or TuiMessage(role="assistant")
        if self.view == "rooms" and self.active_room_id is not None and str(text or "").strip() and not str(text).lstrip().startswith("/"):
            workspace = self._workspace()
            if workspace is None:
                self.notice = "خدمة الغرف غير متاحة · Room service unavailable"
                self._notify()
                return TuiMessage(role="assistant", content=self.notice)
            self._add_user(str(text))
            try:
                result = await workspace.post_room_message(int(self.active_room_id), str(text))
                replies = result.get("replies") or []
                reply_text = "\n".join(str(r.get("content") or "") for r in replies) or "—"
                assistant = TuiMessage(role="assistant", content=reply_text)
                self.messages.append(assistant)
                self.notice = f"غرفة #{self.active_room_id} · {len(replies)} رد"
                self._notify()
                return assistant
            except Exception as exc:
                self.notice = f"تعذر إرسال رسالة الغرفة · Room send failed ({type(exc).__name__})"
                self._add_system(self.notice, error=True)
                self._notify()
                return TuiMessage(role="assistant", content="", error=type(exc).__name__)
        self.view = "chat"
        self.running = True
        self.last_status = "working"
        self.notice = ""
        self.run_elapsed = None
        self.run_task = asyncio.current_task() if self.run_task is None else self.run_task
        last_assistant = TuiMessage(role="assistant")
        current_text = text
        current_skill = list(skill_names) if skill_names else None
        current_display = display_text
        try:
            while True:
                self.refresh_catalog()
                self._add_user(current_display if current_display is not None else current_text)
                assistant = TuiMessage(role="assistant", streaming=True)
                self.messages.append(assistant)
                last_assistant = assistant
                self.run_started_at = time.monotonic()
                self.cancel_event = asyncio.Event()
                self.last_status = "working"
                self._notify()
                cancelled = False
                kwargs: dict[str, Any] = {
                    "approval_callback": self._approval_callback,
                    "cancel_event": self.cancel_event,
                }
                runner = getattr(self.container, "run_chat", None)
                sig_params: dict[str, inspect.Parameter] = {}
                if runner is not None:
                    try:
                        sig_params = dict(inspect.signature(runner).parameters)
                    except (TypeError, ValueError):
                        sig_params = {}
                accepts_var = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig_params.values())
                retry_flag = bool(getattr(self, "_retry_next", False))
                if retry_flag:
                    self._retry_next = False
                if runner is not None and accepts_var:
                    kwargs["tool_allowlist"] = set(self.enabled_tool_names)
                    if retry_flag:
                        kwargs["retry"] = True
                    if self.bot_id:
                        kwargs["bot_id"] = self.bot_id
                    if current_skill:
                        kwargs["skill_names"] = current_skill
                else:
                    if "tool_allowlist" in sig_params:
                        kwargs["tool_allowlist"] = set(self.enabled_tool_names)
                    if self.bot_id and "bot_id" in sig_params:
                        kwargs["bot_id"] = self.bot_id
                    if current_skill and "skill_names" in sig_params:
                        kwargs["skill_names"] = current_skill
                try:
                    if runner is None:
                        raise RuntimeError("container has no run_chat")
                    async for event in runner(self.session_id, current_text, **kwargs):
                        if self.cancel_event is not None and self.cancel_event.is_set():
                            cancelled = True
                        self.apply_event(event)
                        if isinstance(event, dict) and event.get("type") == "cancelled":
                            cancelled = True
                    if cancelled or (self.cancel_event is not None and self.cancel_event.is_set()):
                        assistant.streaming = False
                        assistant.cancelled = True
                        self.last_status = "stopped"
                        self.notice = "تم إيقاف التوليد · Generation stopped"
                    else:
                        assistant.streaming = False
                except asyncio.CancelledError:
                    cancelled = True
                    assistant.streaming = False
                    assistant.cancelled = True
                    self.last_status = "stopped"
                    self.notice = "تم إيقاف التوليد · Generation stopped"
                except Exception as exc:
                    assistant.streaming = False
                    assistant.error = f"{type(exc).__name__}"
                    self.last_status = "error"
                    self.notice = f"خطأ · Error ({type(exc).__name__})"
                    self._add_system(f"تعذر إكمال الطلب · Request failed ({type(exc).__name__})", error=True)
                if self.run_started_at is not None:
                    self.run_elapsed = max(0.0, time.monotonic() - self.run_started_at)
                    self.run_started_at = None
                if cancelled or self.should_quit:
                    break
                next_text: str | None = None
                next_skill: list[str] | None = None
                next_display: str | None = None
                if self.queued_prompts:
                    next_text = self.queued_prompts.pop(0)
                elif self.steer_prompts:
                    steer = self.steer_prompts.pop(0)
                    next_text = "توجيه المستخدم من الدور السابق · User steer from the previous turn:\n" + steer
                    next_display = steer
                if next_text is None:
                    break
                current_text = next_text
                current_skill = next_skill
                current_display = next_display
                self._notify()
        finally:
            if self.pending_approval is not None:
                pending = self.pending_approval
                if not pending.future.done():
                    pending.future.set_result(False)
                self.pending_approval = None
            self.running = False
            if self.run_started_at is not None:
                self.run_elapsed = max(0.0, time.monotonic() - self.run_started_at)
                self.run_started_at = None
            if self.last_status == "working":
                self.last_status = "ready"
            self.cancel_event = None
            self.run_task = None
            self._notify()
        return last_assistant

    def cancel_run(self) -> bool:
        if not self.running and self.pending_approval is None and self.run_task is None:
            return False
        if self.cancel_event is not None:
            self.cancel_event.set()
        self.queued_prompts.clear()
        self.steer_prompts.clear()
        pending = self.pending_approval
        if pending is not None:
            if not pending.future.done():
                pending.future.set_result(False)
            self.pending_approval = None
        task = self.run_task
        if task is not None and not task.done():
            task.cancel()
        self.last_status = "stopped"
        self.notice = "جارٍ الإيقاف · Stopping..."
        self._notify()
        return True

    def cancel_all_tasks(self) -> dict[str, int]:
        foreground = 1 if self.running or self.pending_approval is not None else 0
        if foreground:
            self.cancel_run()
        background = 0
        for bg in list(self.background_tasks.values()):
            if bg.status == "running" and bg.task is not None and not bg.task.done():
                bg.task.cancel()
                background += 1
        if foreground or background:
            self.notice = f"تم الإيقاف · Stopped: foreground={foreground}, background={background}"
        else:
            self.notice = "لا توجد مهام جارية · No running tasks"
        self._notify()
        return {"foreground": foreground, "background": background}

    # -- confirmations -------------------------------------------------------
    def request_confirmation(self, question: str, action: Any) -> str:
        self.pending_confirmation = PendingConfirmation(question=str(question), action=action)
        self.notice = "يتطلب تأكيداً · Confirmation required"
        self._notify()
        return self.notice

    def toggle_confirmation_choice(self) -> str:
        pending = self.pending_confirmation
        if pending is None:
            return "deny"
        pending.selected = "allow" if pending.selected == "deny" else "deny"
        self._notify()
        return pending.selected

    def _finish_confirmation_result(self, result: Any) -> None:
        if result is None:
            return
        text = str(result)
        if text:
            self._add_system(text)
            first = text.splitlines()[0].strip()
            self.notice = first[:120]
        self._notify()

    async def _run_confirm_action(self, action: Any) -> None:
        try:
            result = action()
            if inspect.isawaitable(result):
                result = await result
            self._finish_confirmation_result(result)
        except Exception as exc:
            message = getattr(exc, "message", None) or type(exc).__name__
            self._add_system(f"خطأ · Error: {message}", error=True)
            self.notice = f"خطأ · Error: {message}"
            self._notify()

    def resolve_confirmation(self, approve: bool | None = None) -> bool | None:
        pending = self.pending_confirmation
        if pending is None:
            return None
        if approve is None:
            approve = pending.selected == "allow"
        self.pending_confirmation = None
        if not approve:
            self.notice = "تم الإلغاء · Cancelled"
            self._add_system(self.notice)
            self._notify()
            return False
        try:
            result = pending.action()
            if inspect.isawaitable(result):
                asyncio.ensure_future(self._run_confirm_action(lambda: result))
            else:
                self._finish_confirmation_result(result)
        except Exception as exc:
            message = getattr(exc, "message", None) or type(exc).__name__
            self._add_system(f"خطأ · Error: {message}", error=True)
            self.notice = f"خطأ · Error: {message}"
            self._notify()
        return True

    def handle_confirmation_key(self, key: str) -> bool | None:
        pending = self.pending_confirmation
        if pending is None:
            return None
        if key in ("left", "right", "tab", "h", "l"):
            self.toggle_confirmation_choice()
            return None
        if key in ("y", "Y"):
            return self.resolve_confirmation(True)
        if key in ("n", "N"):
            return self.resolve_confirmation(False)
        if key in ("enter", "\r", "\n"):
            return self.resolve_confirmation()
        if key in ("esc", "escape"):
            return self.resolve_confirmation(False)
        return None

    # -- background tasks ----------------------------------------------------
    async def _run_background(self, bg: BackgroundTask) -> None:
        try:
            chat_once = getattr(self.container, "chat_once", None)
            output = ""
            if callable(chat_once):
                try:
                    params = inspect.signature(chat_once).parameters
                    accepts_var = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
                    if self.bot_id and (accepts_var or "bot_id" in params):
                        result = chat_once(bg.session_id, bg.prompt, bot_id=self.bot_id)
                    else:
                        result = chat_once(bg.session_id, bg.prompt)
                except (TypeError, ValueError):
                    result = chat_once(bg.session_id, bg.prompt)
                if inspect.isawaitable(result):
                    result = await result
                if isinstance(result, dict):
                    output = str(result.get("content") or "")
                else:
                    output = str(result or "")
            else:
                runner = getattr(self.container, "run_chat", None)
                if runner is None:
                    raise RuntimeError("no chat backend")
                kwargs: dict[str, Any] = {}
                try:
                    params = inspect.signature(runner).parameters
                    accepts_var = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
                    if (accepts_var or "tool_allowlist" in params):
                        kwargs["tool_allowlist"] = set(self.enabled_tool_names)
                except (TypeError, ValueError):
                    pass
                parts: list[str] = []
                async for event in runner(bg.session_id, bg.prompt, **kwargs):
                    if isinstance(event, dict):
                        if event.get("type") == "token":
                            parts.append(str(event.get("text") or ""))
                        elif event.get("type") == "done":
                            output = str(event.get("content") or "".join(parts))
                        elif event.get("type") == "error":
                            bg.error = str(event.get("message") or event.get("code") or "error")
                if not output:
                    output = "".join(parts)
            bg.output = summarize_output(output, 600)
            bg.status = "completed"
        except asyncio.CancelledError:
            bg.status = "cancelled"
            bg.error = "cancelled"
        except Exception as exc:
            bg.status = "failed"
            bg.error = summarize_output(getattr(exc, "message", None) or type(exc).__name__, 200)
        finally:
            bg.finished_at = time.time()
            self.notice = f"مهمة خلفية · Background {bg.id}: {bg.status}"
            self._notify()

    def start_background(self, prompt: str) -> BackgroundTask:
        self.background_counter += 1
        bg_id = f"bg{self.background_counter}"
        session_id = f"bg-{self.session_id[:8]}-{bg_id}"
        bg = BackgroundTask(id=bg_id, prompt=str(prompt), session_id=session_id)
        self.background_tasks[bg_id] = bg
        # Keep at most 20 records; remove oldest finished entries first.
        if len(self.background_tasks) > 20:
            for key, item in list(self.background_tasks.items()):
                if item.status != "running" and len(self.background_tasks) > 20:
                    self.background_tasks.pop(key, None)
        bg.task = asyncio.create_task(self._run_background(bg))

        def _bg_done(task: asyncio.Task, item: BackgroundTask = bg) -> None:
            # Also handle cancellation before the coroutine had a chance to start.
            if task.cancelled() and item.status == "running":
                item.status = "cancelled"
                item.error = "cancelled"
                item.finished_at = time.time()
            elif item.status == "running" and task.done():
                exc = task.exception() if not task.cancelled() else None
                item.status = "failed" if exc is not None else "completed"
                item.error = type(exc).__name__ if exc is not None else item.error
                item.finished_at = time.time()
            self._notify()

        bg.task.add_done_callback(_bg_done)
        self.notice = f"بدأت مهمة خلفية · Background task started: {bg_id}"
        self._notify()
        return bg

    def list_agents(self) -> dict[str, Any]:
        background = [bg for bg in self.background_tasks.values()]
        subagents: list[dict[str, Any]] = []
        delegation = getattr(self.container, "delegation", None)
        if delegation is not None and hasattr(delegation, "active_agents"):
            try:
                subagents = list(delegation.active_agents() or [])
            except Exception:
                subagents = []
        return {
            "foreground_running": self.running,
            "foreground_status": self.last_status,
            "background": background,
            "subagents": subagents,
        }

    async def shutdown(self) -> None:
        self.cancel_run()
        tasks = [bg.task for bg in self.background_tasks.values()
                 if bg.task is not None and not bg.task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def help_text(self) -> str:
        lines = ["أوامر KAI الداخلية · KAI in-app commands", ""]
        sections = (
            ("يعمل الآن · Working", [spec for spec in COMMAND_SPECS if spec.status == "working"]),
            ("قريباً / غير مدعوم بعد · Not yet supported", [spec for spec in COMMAND_SPECS if spec.status != "working"]),
        )
        for title, specs in sections:
            lines.append(title)
            for category, label in COMMAND_CATEGORIES:
                items = [spec for spec in specs if spec.category == category]
                if not items:
                    continue
                lines.append(f"  [{label}]")
                for spec in items:
                    line = f"    {spec.usage:<36} {spec.description}"
                    if spec.reason:
                        line += f" — {spec.reason}"
                    lines.append(line)
            lines.append("")
        lines.extend([
            "إكمال الأوامر: اكتب / ثم Tab لإكمال أول أمر مطابق. · Completion: type / and press Tab.",
            "المحرر · Editor: Enter إرسال · Ctrl+J سطر جديد · ↑/↓ السجل.",
            "أثناء التشغيل: Esc/Ctrl+C للإيقاف · الموافقات: y/n أو ←/→ ثم Enter · التأكيدات كذلك.",
        ])
        return "\n".join(lines)

    # -- shared command helpers ---------------------------------------------
    def _memory(self) -> Any:
        return getattr(self.container, "memory", None)

    def _workspace_path(self) -> Path:
        raw = getattr(self.container, "workspace", None) or Path.cwd()
        try:
            return Path(raw).expanduser().resolve()
        except Exception:
            return Path(str(raw))

    def _unsupported(self, command: str, reason: str) -> str:
        name = command if command.startswith("/") else "/" + command
        return f"غير مدعوم بعد · Not supported yet — {name}: {reason}"

    def _profile_attr(self, profile: Any, key: str, default: Any = None) -> Any:
        if isinstance(profile, dict):
            return profile.get(key, default)
        return getattr(profile, key, default)

    def _available_models(self) -> list[str]:
        router = getattr(self.container, "router", None)
        providers: dict[str, Any] = {}
        if router is not None and hasattr(router, "providers"):
            try:
                providers.update(dict(router.providers() or {}))
            except Exception:
                providers = {}
        store = getattr(self.container, "provider_store", None)
        if store is not None and hasattr(store, "all"):
            try:
                for cfg in store.all() or []:
                    pid = str(getattr(cfg, "id", "") or "")
                    if pid and pid not in providers:
                        providers[pid] = cfg
            except Exception:
                pass
        choices: list[str] = []
        for pid in sorted(providers):
            prov = providers[pid]
            models: list[Any] = []
            default_models = getattr(prov, "default_models", None)
            if isinstance(default_models, (list, tuple)):
                models.extend(default_models)
            cfg = getattr(store, "get", None) if store is not None else None
            if callable(cfg):
                try:
                    cfg_obj = cfg(pid)
                    if cfg_obj is not None and getattr(cfg_obj, "models", None):
                        models.extend(list(cfg_obj.models))
                except Exception:
                    pass
            if not models:
                models = getattr(prov, "models", None) or []
            for model in models:
                ref = f"{pid}:{model}"
                if ref not in choices:
                    choices.append(ref)
        return choices

    def _command_model(self, arg: str) -> str:
        _provider, _model, ref = _model_info(self.container)
        current = ref or "—"
        arg = str(arg or "").strip()
        if not arg:
            choices = self._available_models()
            lines = [f"النموذج النشط · Active model: {current}"]
            if choices:
                lines.append("النماذج المتاحة · Available models:")
                lines.extend(f"  {item}" for item in choices[:30])
            else:
                lines.append("لا توجد نماذج إضافية معروفة · No additional configured models discovered.")
            lines.append("الاستخدام · Usage: /model provider:model")
            return "\n".join(lines)
        if ":" in arg:
            provider, model = arg.split(":", 1)
            provider, model = provider.strip(), model.strip()
        else:
            router = getattr(self.container, "router", None)
            provider = str(getattr(router, "active_provider", "") if router is not None else "") or str(
                _container_settings(self.container).get("active_provider") or "ollama"
            )
            model = arg
        if not provider or not model:
            return "خطأ · Model must be PROVIDER:MODEL"
        router = getattr(self.container, "router", None)
        providers: dict[str, Any] = {}
        if router is not None and hasattr(router, "providers"):
            try:
                providers = dict(router.providers() or {})
            except Exception:
                providers = {}
        if router is not None and providers and provider not in providers:
            return f"خطأ · Provider '{provider}' is not configured. Available: {', '.join(sorted(providers))}"
        try:
            setter = getattr(self.container, "set_active_model", None)
            if callable(setter):
                setter(provider, model)
            else:
                if router is not None and hasattr(router, "set_active"):
                    router.set_active(provider, model)
                settings = getattr(self.container, "settings", None)
                if isinstance(settings, dict):
                    settings["active_provider"] = provider
                    settings["active_model"] = model
        except Exception as exc:
            return f"خطأ · تعذر تبديل النموذج · Could not switch model ({type(exc).__name__})"
        self.notice = f"تم تبديل النموذج · Model set to {provider}:{model}"
        return self.notice

    def _command_skills(self, arg: str) -> str:
        self.refresh_catalog()
        parts = str(arg or "").strip().split()
        skills_registry = getattr(self.container, "skills", None)
        if parts and parts[0].lower() in ("enable", "disable", "toggle"):
            action = parts[0].lower()
            if len(parts) < 2:
                return "الاستخدام · Usage: /skills enable|disable <name>"
            name = parts[1]
            entry = next((s for s in self.skills if s["name"] == name), None)
            if entry is None:
                return f"خطأ · Skill '{name}' not found"
            if action == "toggle":
                action = "enable" if entry.get("disabled") or not entry.get("enabled") else "disable"
            try:
                method = getattr(skills_registry, action, None)
                if callable(method):
                    method(name)
                else:
                    return self._unsupported("/skills", "Skills registry does not support toggling from here.")
            except Exception as exc:
                message = getattr(exc, "message", None) or type(exc).__name__
                return f"خطأ · Could not {action} skill: {message}"
            self.refresh_catalog()
            self.notice = f"تم {'تفعيل' if action == 'enable' else 'تعطيل'} المهارة · Skill {action}d: {name}"
            return self.notice
        lines = [
            f"المهارات الحقيقية · Real skills ({len(self.skills)} total · {sum(1 for s in self.skills if s.get('enabled'))} enabled)",
            "",
        ]
        for group in self.skill_groups:
            lines.append(f"[{group.label}] ({group.count})")
            for skill in group.skills:
                if skill.get("revoked"):
                    mark = "[×]"
                elif skill.get("enabled") and not skill.get("disabled"):
                    mark = "[✓]"
                else:
                    mark = "[ ]"
                lines.append(f"  {mark} {skill['name']}" + (f" — {skill['description'][:70]}" if skill.get("description") else ""))
        lines.extend(["", "للتبديل · Toggle: /skills enable <name>  |  /skills disable <name>  |  /learn <source>"])
        return "\n".join(lines)

    def _list_sessions(self) -> list[dict[str, Any]]:
        bots = getattr(self.container, "bots", None)
        if bots is not None and hasattr(bots, "list_sessions"):
            try:
                rows = list(bots.list_sessions() or [])
                if rows:
                    return [dict(r) for r in rows]
            except Exception:
                pass
        memory = self._memory()
        if memory is not None and hasattr(memory, "list_sessions"):
            try:
                return [dict(r) for r in (memory.list_sessions() or [])]
            except Exception:
                return []
        return []

    def _load_session_messages(self, session_id: str) -> list[TuiMessage]:
        memory = self._memory()
        messages: list[TuiMessage] = []
        raw = []
        if memory is not None and hasattr(memory, "get_messages"):
            try:
                raw = list(memory.get_messages(session_id) or [])
            except Exception:
                raw = []
        for item in raw:
            if isinstance(item, dict):
                role = str(item.get("role") or "")
                content = str(item.get("content") or "")
            else:
                role = str(getattr(item, "role", "") or "")
                content = str(getattr(item, "content", "") or "")
            if role in ("user", "assistant"):
                messages.append(TuiMessage(role=role, content=content))
        if memory is not None and hasattr(memory, "list_session_evidence"):
            try:
                runs = list(memory.list_session_evidence(session_id) or [])
                if runs:
                    latest = runs[-1]
                    for message in reversed(messages):
                        if message.role == "assistant":
                            message.evidence_status = str(latest.get("status") or "")
                            entries = latest.get("entries")
                            message.evidence = list(entries) if isinstance(entries, list) else []
                            break
            except Exception:
                pass
        return messages

    def _switch_to_session(self, row: dict[str, Any]) -> str:
        sid = str(row.get("id") or "")
        if not sid:
            return "خطأ · Session has no id"
        self.session_id = sid
        self.messages = self._load_session_messages(sid)
        self.usage = None
        self.run_elapsed = None
        self.run_started_at = None
        self.last_status = "ready"
        self.view = "chat"
        owner = row.get("bot_id")
        if owner in (None, "", "default"):
            self.bot_id = None
            self.profile_name = "default"
        else:
            self.bot_id = str(owner)
            self.profile_name = str(owner)
        self.notice = f"تم التبديل إلى الجلسة · Switched to session {sid}"
        return self.notice

    def _command_sessions(self, arg: str) -> str:
        rows = self._list_sessions()
        arg = str(arg or "").strip()
        if not arg:
            lines = [f"الجلسات الحقيقية · Real sessions ({len(rows)})", ""]
            if not rows:
                lines.append("لا توجد جلسات محفوظة بعد · No saved sessions yet.")
            for index, row in enumerate(rows, 1):
                sid = str(row.get("id") or "")
                marker = "●" if sid == self.session_id else " "
                title = str(row.get("title") or "New chat")
                count = row.get("message_count")
                suffix = f" · {count} رسالة" if isinstance(count, int) else ""
                lines.append(f" {marker} {index}. {sid}  {title}{suffix}")
            lines.extend(["", "للتبديل · Switch: /sessions <number|id>  |  /resume [name]"])
            return "\n".join(lines)
        target: dict[str, Any] | None = None
        if arg.isdigit():
            index = int(arg)
            if 1 <= index <= len(rows):
                target = rows[index - 1]
        if target is None:
            for row in rows:
                sid = str(row.get("id") or "")
                if sid == arg or (len(arg) >= 4 and sid.startswith(arg)):
                    target = row
                    break
        if target is None:
            return f"خطأ · Session '{arg}' not found"
        result = self._switch_to_session(target)
        self._notify()
        return result

    def _command_resume(self, arg: str) -> str:
        rows = self._list_sessions()
        if not rows:
            return "لا توجد جلسات محفوظة للاستئناف · No saved sessions to resume."
        arg = str(arg or "").strip()
        if not arg:
            result = self._switch_to_session(rows[0])
            self._notify()
            return result
        lowered = arg.casefold()
        target = None
        for row in rows:
            sid = str(row.get("id") or "")
            title = str(row.get("title") or "")
            if sid == arg or (len(arg) >= 4 and sid.startswith(arg)) or lowered in title.casefold():
                target = row
                break
        if target is None:
            return f"خطأ · No session matches '{arg}'"
        result = self._switch_to_session(target)
        self._notify()
        return result

    def _command_new_session(self, arg: str = "") -> str:
        title = str(arg or "").strip()[:120] or "New chat"
        sid = ""
        bots = getattr(self.container, "bots", None)
        if bots is not None and hasattr(bots, "create_session"):
            try:
                try:
                    session = bots.create_session(title=title, bot_id=self.bot_id)
                except TypeError:
                    session = bots.create_session(title=title)
                if isinstance(session, dict) and session.get("id"):
                    sid = str(session["id"])
                elif getattr(session, "id", None):
                    sid = str(session.id)
            except Exception:
                sid = ""
        if not sid:
            sid = uuid.uuid4().hex[:16]
            memory = self._memory()
            if memory is not None and hasattr(memory, "ensure_session"):
                try:
                    memory.ensure_session(sid, title=title, source="chat")
                except TypeError:
                    memory.ensure_session(sid, title)
        self.session_id = sid
        self.messages = []
        self.usage = None
        self.run_elapsed = None
        self.run_started_at = None
        self.last_status = "ready"
        self.view = "chat"
        self.notice = f"جلسة جديدة · New session {sid} — {title}"
        return self.notice

    def _command_title(self, arg: str) -> str:
        title = str(arg or "").strip()
        if not title:
            return "الاستخدام · Usage: /title <title>"
        if len(title) > 120:
            title = title[:120]
        memory = self._memory()
        if memory is None:
            return self._unsupported("/title", "No MemoryStore is available in this session.")
        try:
            exists = memory.get_session(self.session_id) if hasattr(memory, "get_session") else None
            if exists is None and hasattr(memory, "ensure_session"):
                memory.ensure_session(self.session_id, title=title, source="chat")
            if hasattr(memory, "rename_session"):
                memory.rename_session(self.session_id, title)
            else:
                return self._unsupported("/title", "The current MemoryStore has no rename_session method.")
        except Exception as exc:
            return f"خطأ · تعذر تسمية الجلسة · Could not title session ({type(exc).__name__})"
        self.notice = f"تم تسمية الجلسة · Session title set: {title}"
        return self.notice

    def _command_status(self) -> str:
        dash = self.dashboard()
        memory = self._memory()
        title = ""
        if memory is not None and hasattr(memory, "get_session"):
            try:
                session = memory.get_session(self.session_id)
                if isinstance(session, dict):
                    title = str(session.get("title") or "")
            except Exception:
                title = ""
        stats: dict[str, Any] = {}
        if memory is not None and hasattr(memory, "stats"):
            try:
                stats = dict(memory.stats() or {})
            except Exception:
                stats = {}
        ollama = dash.ollama or {}
        connected = ollama.get("connected")
        if connected is True:
            ollama_text = "● متصل · connected"
        elif connected is False:
            ollama_text = "○ غير متصل · disconnected"
        else:
            ollama_text = "○ غير معروف · unknown"
        active_bg = sum(1 for bg in self.background_tasks.values() if bg.status == "running")
        lines = [
            "حالة KAI · KAI status",
            f"الإصدار · Version: {dash.version}",
            f"النموذج · Model: {dash.active_ref or '—'}",
            f"البوت · Bot profile: {self.profile_name}" + (f" ({self.bot_id})" if self.bot_id else ""),
            f"الجلسة · Session: {dash.session_id}" + (f" — {title}" if title else ""),
            f"مساحة العمل · Workspace: {dash.workspace}",
            f"مسار البيانات · Data: {getattr(self.container, 'data_dir', '—')}",
            f"السياق · Context: {format_tokens(dash.context_used)} / {format_tokens(dash.context_limit)}",
            f"الأدوات · Tools: {self.enabled_tool_count}/{len(self.all_tool_names)} مفعّلة",
            f"المهارات · Skills: {dash.skill_enabled_count}/{dash.skill_count} مفعّلة",
            f"الذاكرة · Memory: {stats.get('memories', '—')} ذكرى · {stats.get('sessions', '—')} جلسة · {stats.get('messages', '—')} رسالة",
            f"Ollama: {ollama_text}",
            f"الحالة · Run: {self.last_status} · خلفية نشطة: {active_bg} · قائمة الانتظار: {len(self.queued_prompts)}",
        ]
        return "\n".join(lines)

    def _run_cost_totals(self, session_id: str | None = None) -> dict[str, Any] | None:
        memory = self._memory()
        if memory is None:
            return None
        conn = getattr(memory, "_conn", None)
        if conn is None:
            return None
        where = ""
        params: list[Any] = []
        if session_id:
            where = " WHERE session_id=?"
            params.append(session_id)
        try:
            lock = getattr(memory, "_lock", None)
            if lock is not None:
                with lock:
                    row = conn.execute(
                        "SELECT COUNT(*) AS runs, COALESCE(SUM(prompt_tokens),0) AS prompt_tokens, "
                        "COALESCE(SUM(completion_tokens),0) AS completion_tokens, "
                        "COALESCE(SUM(total_tokens),0) AS total_tokens, "
                        "COALESCE(SUM(CASE WHEN cost_known=1 THEN COALESCE(cost_usd,0) ELSE 0 END),0) AS known_usd, "
                        "COALESCE(SUM(CASE WHEN cost_known=0 THEN 1 ELSE 0 END),0) AS unknown_runs "
                        f"FROM run_costs{where}", params
                    ).fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) AS runs, COALESCE(SUM(prompt_tokens),0) AS prompt_tokens, "
                    "COALESCE(SUM(completion_tokens),0) AS completion_tokens, "
                    "COALESCE(SUM(total_tokens),0) AS total_tokens, "
                    "COALESCE(SUM(CASE WHEN cost_known=1 THEN COALESCE(cost_usd,0) ELSE 0 END),0) AS known_usd, "
                    "COALESCE(SUM(CASE WHEN cost_known=0 THEN 1 ELSE 0 END),0) AS unknown_runs "
                    f"FROM run_costs{where}", params
                ).fetchone()
        except Exception:
            return None
        if row is None:
            return None
        return {
            "runs": int(row["runs"] or 0),
            "prompt_tokens": int(row["prompt_tokens"] or 0),
            "completion_tokens": int(row["completion_tokens"] or 0),
            "total_tokens": int(row["total_tokens"] or 0),
            "known_usd": float(row["known_usd"] or 0.0),
            "unknown_runs": int(row["unknown_runs"] or 0),
        }

    def _command_context(self, arg: str) -> str:
        dash = self.dashboard()
        usage = self.usage if isinstance(self.usage, dict) else {}
        used = dash.context_used
        limit = dash.context_limit
        percent = f"{dash.context_ratio * 100:.1f}%" if dash.context_ratio is not None else "—"
        lines = [
            f"السياق الحالي · Current context ({self.session_id})",
            f"الاستخدام · Used: {format_tokens(used)} / {format_tokens(limit)} ({percent})",
            f"رموز الطلب · Prompt: {format_tokens(usage.get('prompt_tokens'))} · الإكمال: {format_tokens(usage.get('completion_tokens'))} · الإجمالي: {format_tokens(usage.get('total_tokens'))}",
        ]
        if arg.strip().lower() == "all":
            totals = self._run_cost_totals(None)
            if totals is not None:
                lines.extend([
                    "",
                    "كل الجلسات من run_costs · All sessions from run_costs:",
                    f"  التشغيلات · Runs: {totals['runs']}",
                    f"  الرموز · Tokens: {format_tokens(totals['total_tokens'])} (prompt {format_tokens(totals['prompt_tokens'])}, completion {format_tokens(totals['completion_tokens'])})",
                    f"  التكلفة المعروفة · Known cost: ${totals['known_usd']:.6f} · غير معروفة: {totals['unknown_runs']}",
                ])
            else:
                lines.append("  لا توجد بيانات run_costs قابلة للقراءة · No readable run_costs data.")
        else:
            lines.append("استخدم /context all لعرض إجمالي run_costs لكل الجلسات. · Use /context all.")
        return "\n".join(lines)

    def _command_usage(self) -> str:
        usage = self.usage if isinstance(self.usage, dict) else {}
        lines = [
            "الاستخدام والتكلفة · Usage & cost",
            f"الجلسة الحالية · Current session: {self.session_id}",
            f"  الطلب/الإكمال/الإجمالي · Prompt/completion/total: {format_tokens(usage.get('prompt_tokens'))} / {format_tokens(usage.get('completion_tokens'))} / {format_tokens(usage.get('total_tokens'))}",
            f"  السياق · Context: {format_tokens(self.context_used)} / {format_tokens(self.context_limit)}",
        ]
        memory = self._memory()
        if memory is not None and hasattr(memory, "cost_summary"):
            try:
                summary = dict(memory.cost_summary(session_id=self.session_id) or {})
                lines.append(
                    f"  run_costs (هذه الجلسة): known=${summary.get('total_known_usd', 0)} · "
                    f"known_runs={summary.get('known_runs', 0)} · unknown_runs={summary.get('unknown_runs', 0)}"
                )
            except Exception:
                pass
        totals = self._run_cost_totals(None)
        if totals is not None:
            lines.append(
                f"كل الجلسات · All sessions: runs={totals['runs']} · tokens={format_tokens(totals['total_tokens'])} · "
                f"known_usd=${totals['known_usd']:.6f} · unknown_runs={totals['unknown_runs']}"
            )
        return "\n".join(lines)

    def _command_insights(self, arg: str) -> str:
        days = 7
        tokens = [t for t in str(arg or "").replace("=", " ").split() if t]
        try:
            for i, tok in enumerate(tokens):
                if tok == "--days" and i + 1 < len(tokens):
                    days = int(tokens[i + 1])
                elif tok.lstrip("+-").isdigit():
                    days = int(tok)
        except (TypeError, ValueError):
            return "قيمة --days غير صالحة · Invalid --days value; use 7, 30 or 90."
        if days not in (7, 30, 90):
            return "الأيام المدعومة 7 أو 30 أو 90 فقط · days must be 7, 30 or 90."
        memory = self._memory()
        if memory is None:
            return "لا توجد قاعدة بيانات ذاكرة · No memory store available."
        try:
            from kai_memory.insights import compute_insights
            data = compute_insights(memory, days)
        except Exception as exc:
            return f"تعذر حساب التحليلات · Analytics failed ({type(exc).__name__})"
        totals = data.get("totals") or {}
        lines = [
            f"التحليلات · Insights (آخر {data.get('days')} يوماً · last {data.get('days')} days)",
            f"التشغيلات · Runs: {totals.get('runs', 0)} · الرموز · Tokens: {format_tokens(totals.get('tokens', 0))} "
            f"(prompt {format_tokens(totals.get('prompt_tokens', 0))}, completion {format_tokens(totals.get('completion_tokens', 0))})",
            f"التكلفة المعروفة · Known cost: ${float(totals.get('known_cost_usd', 0.0) or 0.0):.6f} · "
            f"تشغيلات بلا سعر · Unknown cost runs: {totals.get('unknown_cost_runs', 0)}",
        ]
        by_model = data.get("by_model") or []
        if by_model:
            lines.append("حسب النموذج · By model:")
            for item in by_model[:5]:
                lines.append(
                    f"  {item.get('model')}: runs={item.get('runs')} · tokens={format_tokens(item.get('tokens'))} · "
                    f"${float(item.get('cost_usd', 0.0) or 0.0):.6f}"
                )
        by_tool = data.get("by_tool") or []
        if by_tool:
            lines.append("حسب الأداة · By tool: " + ", ".join(f"{t.get('tool')}={t.get('calls')}" for t in by_tool[:8]))
        return "\n".join(lines)

    def _undo_turns(self, n: int) -> str:
        memory = self._memory()
        if memory is None:
            return self._unsupported("/undo", "No MemoryStore is available to delete real turns.")
        try:
            if hasattr(memory, "get_messages_with_ids"):
                rows = list(memory.get_messages_with_ids(self.session_id) or [])
                user_positions = [
                    index for index, (_mid, msg) in enumerate(rows)
                    if str(getattr(msg, "role", "") or (msg.get("role") if isinstance(msg, dict) else "")) == "user"
                ]
                if not user_positions:
                    return "لا توجد أدوار مستخدم لحذفها · No user turns to undo."
                start_index = user_positions[-n] if len(user_positions) >= n else user_positions[0]
                to_delete = rows[start_index:]
                deleted = 0
                for mid, _msg in to_delete:
                    try:
                        if memory.delete_message(int(mid)):
                            deleted += 1
                    except Exception:
                        pass
                self.messages = self._load_session_messages(self.session_id)
                self.notice = f"تم حذف {deleted} رسالة · Deleted {deleted} message(s) from last turn(s)"
                return self.notice
            # Fallback for lightweight/mock stores without get_messages_with_ids.
            messages = memory.get_messages(self.session_id) if hasattr(memory, "get_messages") else []
            removed = 0
            for _ in range(n):
                while messages and str(getattr(messages[-1], "role", "")) != "user":
                    messages.pop()
                    removed += 1
                if messages:
                    messages.pop()
                    removed += 1
            self.messages = self._load_session_messages(self.session_id)
            self.notice = f"تم حذف {removed} رسالة · Deleted {removed} message(s)"
            return self.notice
        except Exception as exc:
            return f"خطأ · Undo failed ({type(exc).__name__})"

    def _command_undo(self, arg: str) -> str:
        raw = str(arg or "").strip()
        try:
            n = int(raw) if raw else 1
        except (TypeError, ValueError):
            return "الاستخدام · Usage: /undo [N] (1-50)"
        if not 1 <= n <= 50:
            return "الاستخدام · Usage: /undo [N] (1-50)"
        memory = self._memory()
        if memory is None:
            return self._unsupported("/undo", "No MemoryStore is available.")
        question = f"حذف آخر {n} أدوار فعلية من الجلسة الحالية؟ · Delete the last {n} turn(s) from this session?"
        return self.request_confirmation(question, lambda: self._undo_turns(n))

    def _command_compress(self, arg: str) -> str:
        raw = str(arg or "").strip()
        try:
            keep = int(raw) if raw else 4
        except (TypeError, ValueError):
            return "الاستخدام · Usage: /compress [turns] (1-50)"
        if not 1 <= keep <= 50:
            return "الاستخدام · Usage: /compress [turns] (1-50)"
        memory = self._memory()
        if memory is None or not hasattr(memory, "get_messages_with_ids"):
            return self._unsupported("/compress", "Safe trimming needs a MemoryStore with message ids.")
        try:
            rows = list(memory.get_messages_with_ids(self.session_id) or [])
            user_positions = []
            for index, (_mid, msg) in enumerate(rows):
                role = msg.get("role") if isinstance(msg, dict) else getattr(msg, "role", "")
                if str(role or "") == "user":
                    user_positions.append(index)
            if len(user_positions) <= keep:
                return f"لا حاجة للضغط · Nothing to compress ({len(user_positions)} turn(s), keeping {keep})."
            start_index = user_positions[-keep]
            old_rows = rows[:start_index]
            old_ids = [int(mid) for mid, _ in old_rows]
            summary_lines = ["ملخص ضغط السياق · Context compression summary:"]
            for _mid, msg in old_rows[-60:]:
                role = msg.get("role") if isinstance(msg, dict) else getattr(msg, "role", "")
                content = msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", "")
                if str(role or "") in ("user", "assistant", "tool") and str(content or "").strip():
                    summary_lines.append(f"- {role}: {summarize_output(content, 120)}")
            summary_text = "\n".join(summary_lines)[:3500]
            summary_text = redact_text(summary_text)
            summary_id: Any = None
            if hasattr(memory, "add_summary"):
                try:
                    summary_id = memory.add_summary(self.session_id, summary_text)
                except Exception:
                    try:
                        summary_id = memory.add_summary(self.session_id, "Context compressed (summary redacted).")
                    except Exception:
                        summary_id = None
            deleted = 0
            for mid in old_ids:
                try:
                    if memory.delete_message(mid):
                        deleted += 1
                except Exception:
                    pass
            self.messages = self._load_session_messages(self.session_id)
            kept = len(rows) - deleted
            self.notice = (
                f"تم التقليم الآمن · Safe trim: removed {deleted} old message(s), kept {kept}, "
                f"summary={('#' + str(summary_id)) if summary_id is not None else 'not stored'}"
            )
            return self.notice
        except Exception as exc:
            return f"خطأ · Compression failed ({type(exc).__name__})"

    def _command_branch(self, arg: str) -> str:
        memory = self._memory()
        name = str(arg or "").strip()[:120]
        title = name or "Branch chat"
        sid = ""
        bots = getattr(self.container, "bots", None)
        if bots is not None and hasattr(bots, "create_session"):
            try:
                try:
                    session = bots.create_session(title=title, bot_id=self.bot_id)
                except TypeError:
                    session = bots.create_session(title=title)
                if isinstance(session, dict) and session.get("id"):
                    sid = str(session["id"])
            except Exception:
                sid = ""
        if not sid:
            sid = uuid.uuid4().hex[:16]
        messages: list[Any] = []
        if memory is not None:
            try:
                if hasattr(memory, "get_messages"):
                    messages = list(memory.get_messages(self.session_id) or [])
                if hasattr(memory, "ensure_session"):
                    try:
                        memory.ensure_session(sid, title=title, source="chat")
                    except TypeError:
                        memory.ensure_session(sid, title)
                if hasattr(memory, "add_message"):
                    for msg in messages:
                        try:
                            memory.add_message(sid, msg)
                        except Exception:
                            pass
            except Exception as exc:
                return f"خطأ · Branch copy failed ({type(exc).__name__})"
        old_sid = self.session_id
        self.session_id = sid
        self.messages = self._load_session_messages(sid)
        if not self.messages:
            self.messages = [TuiMessage(role=(getattr(m, "role", None) or "user"), content=str(getattr(m, "content", "") or "")) for m in messages if getattr(m, "role", None) in ("user", "assistant")]
        self.usage = None
        self.run_elapsed = None
        self.last_status = "ready"
        self.view = "chat"
        self.notice = f"تم إنشاء فرع · Branched {old_sid} → {sid} ({len(messages)} message(s), title: {title})"
        return self.notice

    # -- workspace: threads / rooms / terminals --------------------------------
    def _workspace(self) -> Any:
        return getattr(self.container, "workspace_service", None)

    def workspace_threads(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        memory = self._memory()
        if memory is None or not hasattr(memory, "list_threads"):
            return []
        try:
            return list(memory.list_threads(None, include_archived=include_archived, limit=200))
        except Exception:
            return []

    def board_rows(self, *, include_archived: bool = True) -> list[dict[str, Any]]:
        return self.workspace_threads(include_archived=include_archived)

    def workspace_rooms(self) -> list[dict[str, Any]]:
        memory = self._memory()
        if memory is not None and hasattr(memory, "list_rooms"):
            try:
                return list(memory.list_rooms())
            except Exception:
                return []
        return []

    def active_room(self) -> dict[str, Any] | None:
        if self.active_room_id is None:
            return None
        memory = self._memory()
        if memory is None or not hasattr(memory, "get_room"):
            return None
        try:
            room = memory.get_room(int(self.active_room_id))
            if room is not None:
                room["memory"] = memory.list_room_memory(int(self.active_room_id))
                room["messages"] = memory.list_room_messages(int(self.active_room_id), limit=100)
            return room
        except Exception:
            return None

    def workspace_terminals_tree(self) -> dict[str, Any]:
        terminals = getattr(self.container, "terminals", None)
        if terminals is not None and hasattr(terminals, "tree"):
            try:
                return terminals.tree()
            except Exception:
                pass
        return {"devices": []}

    def active_terminal(self) -> dict[str, Any] | None:
        if not self.active_terminal_id:
            return None
        terminals = getattr(self.container, "terminals", None)
        if terminals is None:
            return None
        try:
            return terminals.get(self.active_terminal_id)
        except Exception:
            return None

    def _command_threads(self, arg: str) -> str:
        include_archived = str(arg or "").strip().lower() in ("all", "--all")
        rows = self.workspace_threads(include_archived=include_archived)
        self.view = "threads"
        if not rows:
            return "لا توجد مواضيع بعد · No threads yet. استخدم /thread new <title>"
        lines = ["مواضيع البوتات · Threads"]
        marks = {"running": "●", "needs": "!", "done": "✓", "failed": "×", "archived": "▸"}
        for t in rows:
            if t.get("archived") and not include_archived:
                continue
            lines.append(f"{marks.get(t.get('state'), '·')} #{t.get('id')} [{t.get('state')}] {t.get('title')} · {t.get('bot_id')}")
        return "\n".join(lines)

    def _open_thread(self, thread: dict[str, Any]) -> None:
        self.active_thread_id = int(thread["id"])
        self.session_id = str(thread["session_id"])
        self.bot_id = str(thread.get("bot_id") or "") or None
        try:
            profile = self.container.bots.get_bot(self.bot_id) if self.bot_id else None
            if profile is not None:
                self.profile_name = getattr(profile, "name", "") or profile.slug
        except Exception:
            pass
        self.messages = self._load_session_messages(self.session_id)
        self.view = "chat"

    def _command_thread(self, arg: str) -> str:
        text = str(arg or "").strip()
        workspace = self._workspace()
        if not text:
            return self._command_threads("")
        low = text.lower()
        if low == "new" or low.startswith("new "):
            title = text[3:].strip() or "موضوع جديد · New thread"
            if workspace is None:
                return "خدمة المواضيع غير متاحة · Workspace service unavailable"
            try:
                active_bot = self.bot_id or self.container.bots.resolve_bot(None).id
                thread = workspace.create_thread(active_bot, title=title)
            except Exception as exc:
                return f"تعذر إنشاء الموضوع · Could not create thread ({type(exc).__name__})"
            self._open_thread(thread)
            return f"تم فتح الموضوع #{thread['id']} · Opened thread: {thread['title']} (session {thread['session_id']})"
        if low.isdigit():
            memory = self._memory()
            thread = memory.get_thread(int(low)) if memory is not None and hasattr(memory, "get_thread") else None
            if thread is None:
                return "الموضوع غير موجود · Thread not found"
            self._open_thread(thread)
            return f"تم فتح الموضوع #{thread['id']} · Opened thread: {thread['title']} (state: {thread.get('state')})"
        return "الاستخدام · Usage: /thread <id> | /thread new [title]"

    def _command_rooms(self, arg: str = "") -> str:
        rooms = self.workspace_rooms()
        self.view = "rooms"
        if not rooms:
            return "لا توجد غرف بعد · No rooms yet. استخدم /room new <title>"
        lines = ["الغرف · Rooms"]
        for r in rooms:
            members = ", ".join(r.get("members") or []) or "—"
            lines.append(f"#{r.get('id')} {r.get('title')} · rev {r.get('revision')} · أعضاء: {members}")
        return "\n".join(lines)

    def _command_room(self, arg: str) -> str:
        text = str(arg or "").strip()
        workspace = self._workspace()
        if not text:
            return self._command_rooms()
        low = text.lower()
        if low == "new" or low.startswith("new "):
            title = text[3:].strip() or "غرفة جديدة · New room"
            if workspace is None:
                return "خدمة الغرف غير متاحة · Room service unavailable"
            members = []
            if self.bot_id:
                members = [self.bot_id]
            try:
                room = workspace.create_room(title, members)
            except Exception as exc:
                return f"تعذر إنشاء الغرفة · Could not create room ({type(exc).__name__})"
            self.active_room_id = int(room["id"])
            self.view = "rooms"
            return f"تم فتح الغرفة #{room['id']} · Opened room: {room['title']}"
        if low.isdigit():
            memory = self._memory()
            room = memory.get_room(int(low)) if memory is not None and hasattr(memory, "get_room") else None
            if room is None:
                return "الغرفة غير موجودة · Room not found"
            self.active_room_id = int(room["id"])
            self.view = "rooms"
            return f"تم فتح الغرفة #{room['id']} · Opened room: {room['title']} (rev {room.get('revision')})"
        return "الاستخدام · Usage: /room <id> | /room new [title]"

    def _command_terminal(self, arg: str) -> str:
        text = str(arg or "").strip()
        terminals = getattr(self.container, "terminals", None)
        self.view = "terminal"
        if terminals is None:
            return "مدير الطرفيات غير متاح · Terminal manager unavailable"
        low = text.lower()
        if low.startswith("new"):
            parts = text.split()
            device = parts[1] if len(parts) > 1 else "local"
            try:
                import asyncio as _asyncio
                coro = terminals.create(device=device)
                try:
                    loop = _asyncio.get_running_loop()
                except RuntimeError:
                    loop = None
                if loop is not None:
                    # Called from async command handler; schedule and return.
                    task = loop.create_task(coro)
                    self.command_task = task
                    return f"جارٍ فتح طرفية {device} · Opening terminal on {device}"
                session = _asyncio.run(coro)
                self.active_terminal_id = session.get("id")
                return f"تم فتح الطرفية {session.get('id')} ({session.get('mode')}) · Terminal opened"
            except Exception as exc:
                return f"تعذر فتح الطرفية · Could not open terminal ({type(exc).__name__})"
        if text:
            try:
                info = terminals.get(text)
                self.active_terminal_id = text
                return f"الطرفية {text}: {info.get('state')} · {info.get('title')} (mode {info.get('mode')})"
            except Exception:
                return "الطرفية غير موجودة · Terminal session not found"
        tree = self.workspace_terminals_tree()
        lines = ["الطرفيات · Terminals"]
        count = 0
        for dev in tree.get("devices") or []:
            for folder in dev.get("folders") or []:
                for sess in folder.get("sessions") or []:
                    count += 1
                    lines.append(f"{sess.get('id')} [{sess.get('state')}] {sess.get('title')} · {dev.get('name')} · {folder.get('path')}")
        if count == 0:
            lines.append("لا توجد جلسات طرفية · No terminal sessions. استخدم /terminal new local")
        return "\n".join(lines)

    def _command_tasks(self) -> str:
        lines = ["المهام · Tasks"]
        store = getattr(self.container, "scheduler_store", None)
        try:
            tasks = store.list_tasks() if store is not None else []
        except Exception:
            tasks = []
        if tasks:
            for t in tasks:
                d = t.to_dict() if hasattr(t, "to_dict") else dict(t)
                lines.append(f"#{d.get('id')} [{d.get('status')}] {d.get('name')} · {d.get('schedule_type')} {d.get('schedule_expr')}")
        else:
            lines.append("لا توجد مهام مجدولة · No scheduled tasks")
        plans = getattr(self.container, "plans", None)
        try:
            runs = plans.list_runs(limit=10) if plans is not None and hasattr(plans, "list_runs") else []
        except Exception:
            runs = []
        if runs:
            lines.append("الخطط · Plans")
            for p in runs[:8]:
                lines.append(f"#{p.get('id')} [{p.get('status')}] {str(p.get('goal') or '')[:60]}")
        return "\n".join(lines)

    def _command_retry(self) -> str:
        if self.running:
            return "هناك عملية جارية · A run is already in progress"
        prompt = ""
        for message in reversed(self.messages):
            if message.role == "user" and message.content.strip():
                prompt = message.content
                break
        if not prompt:
            memory = self._memory()
            if memory is not None and hasattr(memory, "get_messages"):
                try:
                    for msg in reversed(list(memory.get_messages(self.session_id) or [])):
                        role = msg.get("role") if isinstance(msg, dict) else getattr(msg, "role", "")
                        content = msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", "")
                        if role == "user" and str(content or "").strip():
                            prompt = str(content)
                            break
                except Exception:
                    pass
        if not prompt:
            return "لا توجد رسالة سابقة لإعادتها · No previous user message to retry."
        self._retry_next = True
        self.start_run(prompt, display_text=prompt)
        return "إعادة إرسال آخر رسالة · Retrying the last message"

    def _command_stop(self) -> str:
        self.cancel_all_tasks()
        return self.notice

    def _command_queue(self, arg: str) -> str:
        prompt = str(arg or "").strip()
        if not prompt:
            return "الاستخدام · Usage: /queue <prompt>"
        if self.running:
            self.queued_prompts.append(prompt)
            self.notice = f"تمت الإضافة إلى قائمة الانتظار · Queued ({len(self.queued_prompts)})"
            return self.notice
        self.start_run(prompt)
        return "بدء تنفيذ الطلب مباشرة · Running the prompt now"

    def _command_steer(self, arg: str) -> str:
        prompt = str(arg or "").strip()
        if not prompt:
            return "الاستخدام · Usage: /steer <prompt>"
        if self.running:
            steer_fn = getattr(self.container, "steer_active", None)
            injected = False
            if callable(steer_fn):
                try:
                    injected = bool(steer_fn(self.session_id, prompt))
                except Exception:
                    injected = False
            if injected:
                self.notice = "تم حقن التوجيه في الدور الجاري بين الخطوات · Steer injected into the active run"
                return self.notice
            self.steer_prompts.append(prompt)
            self.notice = (
                "تعذر الحقن البنيوي الآن؛ سيُستخدم التوجيه للدور التالي · "
                "Could not inject into the active loop; queued as next-turn guidance."
            )
            return self.notice
        self.steer_prompts.append(prompt)
        self.start_run("توجيه المستخدم · User steer:\n" + prompt)
        return "لا يوجد دور جارٍ؛ سيبدأ التوجيه كدور جديد · No active run; starting steer as a new turn"

    def _command_background(self, arg: str) -> str:
        prompt = str(arg or "").strip()
        if not prompt:
            return "الاستخدام · Usage: /background <prompt>"
        bg = self.start_background(prompt)
        return f"بدأت مهمة خلفية · Background task {bg.id} started (session {bg.session_id}). استخدم /agents و/stop."

    def _command_agents(self) -> str:
        info = self.list_agents()
        lines = [f"المهام الخلفية والوكلاء · Agents/tasks — foreground: {info['foreground_status']}", ""]
        bg_items = info["background"]
        if bg_items:
            lines.append("المهام الخلفية · Background tasks:")
            for bg in bg_items:
                if bg.status == "running":
                    mark = "…"
                elif bg.status == "completed":
                    mark = "✓"
                elif bg.status == "cancelled":
                    mark = "×"
                else:
                    mark = "×"
                preview = summarize_output(bg.prompt, 70)
                detail = summarize_output(bg.output or bg.error, 70)
                lines.append(
                    f"  {mark} {bg.id} · {bg.status} · {format_duration(bg.elapsed)} · {preview}"
                    + (f" → {detail}" if detail else "")
                )
        else:
            lines.append("لا توجد مهام خلفية · No background tasks.")
        subagents = info["subagents"]
        lines.append("")
        if subagents:
            lines.append("الوكلاء الفرعيون النشطون · Active subagents:")
            for item in subagents:
                task = summarize_output(item.get("task") or "", 70)
                lines.append(f"  … {item.get('id')} · {task}")
        else:
            lines.append("لا يوجد وكلاء فرعيون نشطون الآن · No active subagents right now.")
        lines.append("")
        lines.append("للإيقاف · Stop with /stop")
        return "\n".join(lines)

    def _goal_runner(self) -> Any:
        return getattr(self.container, "goal_runner", None)

    def _command_goal(self, arg: str) -> str:
        runner = self._goal_runner()
        if runner is None:
            return self._unsupported("/goal", "No PersistentGoalRunner is available in this container.")
        text = str(arg or "").strip()
        if not text:
            goals: list[dict[str, Any]] = []
            try:
                if hasattr(runner, "list_goals"):
                    goals = list(runner.list_goals(limit=20) or [])
                elif hasattr(runner, "store") and hasattr(runner.store, "list_goals"):
                    goals = list(runner.store.list_goals(limit=20) or [])
            except Exception:
                goals = []
            lines = [f"الأهداف الدائمة الحقيقية · Persistent goals ({len(goals)})", ""]
            if not goals:
                lines.append("لا توجد أهداف بعد · No goals created yet.")
            for item in goals:
                marker = "●" if item.get("id") == self.current_goal_id else " "
                lines.append(
                    f" {marker} #{item.get('id')} · {item.get('status')} · "
                    f"{summarize_output(item.get('goal'), 80)}"
                )
            lines.extend(["", "للإنشاء · Create: /goal <text> | <done criteria>"])
            return "\n".join(lines)
        goal_text = text
        criteria = f"التحقق من إنجاز: {text}"
        if "|" in text:
            goal_part, criteria_part = text.split("|", 1)
            goal_text = goal_part.strip()
            criteria = criteria_part.strip()
        if len(goal_text) > 2000 or len(criteria) > 2000:
            return "خطأ · الهدف/المعيار طويل جداً (الحد 2000 حرف) · Goal/criteria too long"
        try:
            created = runner.create_goal(goal_text, criteria)
        except Exception as exc:
            return f"خطأ · تعذر إنشاء الهدف · Could not create goal: {getattr(exc, 'message', None) or type(exc).__name__}"
        if isinstance(created, dict) and created.get("id") is not None:
            self.current_goal_id = int(created["id"])
        return (
            f"تم إنشاء هدف دائم · Goal #{self.current_goal_id} created ({created.get('status', 'queued') if isinstance(created, dict) else 'queued'}).\n"
            f"المعيار · Criteria: {criteria}"
        )

    def _command_subgoal(self, arg: str) -> str:
        text = str(arg or "").strip()
        if not text:
            return "الاستخدام · Usage: /subgoal <text>"
        runner = self._goal_runner()
        if runner is None:
            return self._unsupported("/subgoal", "No PersistentGoalRunner is available in this container.")
        goal: dict[str, Any] | None = None
        if self.current_goal_id is not None and hasattr(runner, "get_goal"):
            try:
                goal = runner.get_goal(self.current_goal_id)
            except Exception:
                goal = None
        if goal is None and hasattr(runner, "list_goals"):
            try:
                goals = list(runner.list_goals(limit=10) or [])
                for item in goals:
                    if item.get("status") not in ("completed", "completed_unverified", "failed", "stopped"):
                        goal = item
                        break
                if goal is None and goals:
                    goal = goals[0]
            except Exception:
                goal = None
        if not goal or goal.get("id") is None:
            return "لا يوجد هدف نشط لتعديل معياره · No active goal found. Use /goal first."
        gid = int(goal["id"])
        store = getattr(runner, "store", None) or getattr(self.container, "plans", None)
        updater = getattr(store, "update_goal_details", None)
        if not callable(updater):
            return self._unsupported("/subgoal", "The goal store does not support editing criteria yet.")
        old_criteria = str(goal.get("done_criteria") or "").strip()
        addition = text if not old_criteria else f"{old_criteria}\n- {text}"
        if len(addition) > 2000:
            return "خطأ · معيار الإنجاز سيتجاوز 2000 حرف · Criteria would exceed 2000 characters"
        try:
            updated = updater(gid, done_criteria=addition)
        except Exception as exc:
            return f"خطأ · تعذر تحديث الهدف · Could not update goal: {getattr(exc, 'message', None) or type(exc).__name__}"
        self.current_goal_id = gid
        updated = updated or {}
        return f"تم تحديث معيار الهدف #{gid} · Subgoal added. Criteria:\n{updated.get('done_criteria', addition)}"

    def _command_heartbeat(self, arg: str) -> str:
        store = getattr(self.container, "scheduler_store", None)
        if store is None or not hasattr(store, "create_task"):
            return self._unsupported("/heartbeat", "No SchedulerStore is available in this container.")
        raw = str(arg or "").strip().lower()
        if raw in ("off", "stop", "disable"):
            task_id = self.heartbeat_task_id
            if task_id is None and hasattr(store, "list_tasks"):
                try:
                    for task in store.list_tasks() or []:
                        name = task.get("name") if isinstance(task, dict) else getattr(task, "name", "")
                        if str(name) == "KAI Heartbeat":
                            task_id = task.get("id") if isinstance(task, dict) else getattr(task, "id", None)
                            break
                except Exception:
                    pass
            if task_id is None:
                return "لا توجد نبضة نشطة · No active heartbeat task."
            try:
                if hasattr(store, "pause_task") and store.pause_task(int(task_id)):
                    return f"تم إيقاف النبضة مؤقتاً · Heartbeat paused (task #{task_id})"
                if hasattr(store, "delete_task") and store.delete_task(int(task_id)):
                    return f"تم حذف النبضة · Heartbeat removed (task #{task_id})"
                return f"لم يتم تغيير النبضة · Heartbeat not changed (task #{task_id})"
            except Exception as exc:
                return f"خطأ · Heartbeat update failed ({type(exc).__name__})"
        if raw in ("", "on"):
            seconds = 300
        else:
            try:
                seconds = int(raw)
            except (TypeError, ValueError):
                return "الاستخدام · Usage: /heartbeat <on|off|N> (N seconds >= 5)"
            if not 5 <= seconds <= 86400:
                return "الاستخدام · Usage: /heartbeat <on|off|N> (5..86400 seconds)"
        prompt = (
            "نبضة KAI: راجع حالة العمل والمهام الحالية وأبلغ عن أي شيء يحتاج انتباهاً. "
            "KAI heartbeat: review current work and tasks and report anything needing attention."
        )
        task_id = self.heartbeat_task_id
        try:
            existing = None
            if task_id is not None and hasattr(store, "get_task"):
                existing = store.get_task(int(task_id))
            if existing is not None and hasattr(store, "update_task"):
                updated = store.update_task(int(task_id), prompt=prompt, schedule_type="interval",
                                            schedule_expr=str(seconds))
                if updated is not None and getattr(updated, "status", None) == "paused" and hasattr(store, "resume_task"):
                    store.resume_task(int(task_id))
                task = updated
            else:
                try:
                    task = store.create_task("KAI Heartbeat", prompt, "interval", str(seconds), notify=True)
                except TypeError:
                    task = store.create_task("KAI Heartbeat", prompt, "interval", str(seconds))
                task_id = int(getattr(task, "id", 0) or (task.get("id") if isinstance(task, dict) else 0))
                self.heartbeat_task_id = task_id
        except Exception as exc:
            return f"خطأ · تعذر ضبط النبضة · Could not configure heartbeat: {getattr(exc, 'message', None) or type(exc).__name__}"
        return (
            f"تم ضبط النبضة عبر المجدول الحقيقي · Heartbeat scheduled every {seconds}s (task #{task_id}). "
            "تُنفّذ عندما تعمل خدمة المجدول · Runs when the scheduler service is running."
        )

    def _command_personality(self, arg: str) -> str:
        bots = getattr(self.container, "bots", None)
        if bots is None or not hasattr(bots, "list_bots"):
            return self._unsupported("/personality", "No BotService is available in this container.")
        try:
            profiles = list(bots.list_bots() or [])
        except Exception as exc:
            return f"خطأ · Could not list bot profiles ({type(exc).__name__})"
        name = str(arg or "").strip()
        if not name:
            lines = [
                "ملفات بوت KAI الحقيقية (Bot profiles) · Real KAI bot profiles",
                f"الحالي · Current: {self.profile_name}" + (f" ({self.bot_id})" if self.bot_id else " (default)"),
                "",
            ]
            if not profiles:
                lines.append("لا توجد ملفات بوت · No bot profiles found.")
            for profile in profiles:
                pid = self._profile_attr(profile, "id", "")
                pname = self._profile_attr(profile, "name", pid)
                slug = self._profile_attr(profile, "slug", "")
                marker = "●" if str(pid) == str(self.bot_id or "default") else " "
                lines.append(f" {marker} {pid} · {pname} ({slug})")
            lines.extend(["", "هذه ملفات بوت KAI حقيقية (Bot profile) وليست شخصية نصية فقط. · These are real KAI Bot profiles."])
            return "\n".join(lines)
        target = None
        lowered = name.casefold()
        for profile in profiles:
            pid = str(self._profile_attr(profile, "id", ""))
            slug = str(self._profile_attr(profile, "slug", ""))
            pname = str(self._profile_attr(profile, "name", ""))
            title = str(self._profile_attr(profile, "title", ""))
            if lowered in {pid.casefold(), slug.casefold(), pname.casefold(), title.casefold()}:
                target = profile
                break
        if target is None:
            return f"خطأ · Bot profile '{name}' not found. استخدم /personality لعرض القائمة."
        pid = str(self._profile_attr(target, "id", "default"))
        pname = str(self._profile_attr(target, "name", pid))
        slug = str(self._profile_attr(target, "slug", ""))
        self.bot_id = None if pid == "default" else pid
        self.profile_name = pname
        # Bot profiles have isolated workspaces/sessions in KAI; start a matching
        # session when switching to avoid cross-bot session ownership errors.
        old_sid = self.session_id
        new_sid = ""
        if hasattr(bots, "create_session"):
            try:
                try:
                    session = bots.create_session(title=f"{pname} chat", bot_id=pid)
                except TypeError:
                    session = bots.create_session(title=f"{pname} chat")
                if isinstance(session, dict) and session.get("id"):
                    new_sid = str(session["id"])
            except Exception:
                new_sid = ""
        if new_sid:
            self.session_id = new_sid
            self.messages = []
            self.usage = None
            self.run_elapsed = None
            self.view = "chat"
        self.notice = (
            f"تم ربط ملف البوت · Bot profile linked: {pname} ({pid})"
            + (f" · جلسة جديدة {new_sid}" if new_sid else "")
            + " — هذا ملف بوت KAI حقيقي (Bot profile) وليس مجرد مزاج نصي."
        )
        return self.notice

    def _policy_name(self) -> str:
        settings = _container_settings(self.container)
        auto = settings.get("auto_approve")
        auto_list = [str(x) for x in auto] if isinstance(auto, (list, tuple, set)) else []
        if "execute" in auto_list:
            return "off"
        if "write" in auto_list:
            return "smart"
        return "manual"

    def _apply_auto_approve(self, values: list[str]) -> None:
        updater = getattr(self.container, "update_settings", None)
        if callable(updater):
            updater({"auto_approve": list(values)})
            return
        settings = getattr(self.container, "settings", None)
        if isinstance(settings, dict):
            settings["auto_approve"] = list(values)
            saver = getattr(self.container, "save_settings", None)
            if callable(saver):
                saver()

    def _command_approvals(self, arg: str) -> str:
        settings = getattr(self.container, "settings", None)
        if not isinstance(settings, dict) and not callable(getattr(self.container, "update_settings", None)):
            return self._unsupported("/approvals", "No settings store is available in this container.")
        raw = str(arg or "").strip().lower()
        if not raw:
            return (
                f"سياسة الموافقات الحالية · Current approval policy: {self._policy_name()}\n"
                f"auto_approve={_container_settings(self.container).get('auto_approve', [])}\n"
                "manual: اسأل دائماً · smart: كتابة تلقائية وتنفيذ بموافقة · off: كتابة+تنفيذ تلقائي بدون تجاوز hard-deny."
            )
        mapping = {"manual": [], "smart": ["write"], "off": ["write", "execute"]}
        if raw not in mapping:
            return "الاستخدام · Usage: /approvals [manual|smart|off]"
        try:
            self._apply_auto_approve(mapping[raw])
        except Exception as exc:
            return f"خطأ · Could not update approvals ({type(exc).__name__})"
        self.notice = (
            f"تم ضبط الموافقات · Approval policy set to {raw} (auto_approve={mapping[raw]}). "
            "قواعد hard-deny والعمليات الخطرة تبقى محظورة ولا يمكن تجاوزها. · Hard-deny rules remain enforced."
        )
        return self.notice

    def _command_yolo(self) -> str:
        if not callable(getattr(self.container, "update_settings", None)) and not isinstance(
            getattr(self.container, "settings", None), dict
        ):
            return self._unsupported("/yolo", "No settings store is available to persist auto_approve safely.")

        def action() -> str:
            self._apply_auto_approve(["write", "execute"])
            return (
                "تم تفعيل auto_approve للكتابة والتنفيذ بعد تأكيدك · auto_approve enabled for write/execute after confirmation. "
                "قائمة hard-deny والعمليات الخطرة تبقى محظورة تماماً · Hard-deny and dangerous patterns remain blocked."
            )

        question = (
            "سيتم تفعيل auto_approve للكتابة والتنفيذ (write/execute) في الإعدادات القائمة. "
            "لا يمكن تجاوز hard-deny أو dangerous. هل تريد المتابعة؟ · "
            "Enable auto_approve write/execute in existing settings? Hard-deny cannot be bypassed."
        )
        return self.request_confirmation(question, action)

    def _command_reasoning(self, arg: str) -> str:
        try:
            from .container import EDITABLE_SETTINGS
        except Exception:
            EDITABLE_SETTINGS = set()
        if "reasoning_effort" in EDITABLE_SETTINGS:
            raw = str(arg or "").strip().lower()
            if raw not in ("low", "medium", "high"):
                return "الاستخدام · Usage: /reasoning <low|medium|high>"
            updater = getattr(self.container, "update_settings", None)
            if callable(updater):
                updater({"reasoning_effort": raw})
                return f"تم ضبط reasoning_effort={raw}"
        return self._unsupported(
            "/reasoning",
            "لا يوجد إعداد reasoning effort ولا دعم مزوّد مربوط بعد · No reasoning-effort setting/provider support is wired yet.",
        )

    def _command_fast(self, arg: str) -> str:
        try:
            from .container import EDITABLE_SETTINGS
        except Exception:
            EDITABLE_SETTINGS = set()
        if "fast_mode" in EDITABLE_SETTINGS:
            raw = str(arg or "").strip().lower()
            if raw not in ("on", "off", "true", "false", "1", "0"):
                return "الاستخدام · Usage: /fast <on|off>"
            value = raw in ("on", "true", "1")
            updater = getattr(self.container, "update_settings", None)
            if callable(updater):
                updater({"fast_mode": value})
                return f"تم ضبط fast_mode={'on' if value else 'off'}"
        return self._unsupported(
            "/fast",
            "لا يوجد إعداد fast mode أو دعم مزوّد مربوط بعد · No fast-mode setting/provider support is wired yet.",
        )

    def _command_voice(self) -> str:
        return self._unsupported(
            "/voice",
            "لا توجد واجهة صوتية STT/TTS في الخلفية الحالية · No voice/STT/TTS backend is implemented yet.",
        )

    def _command_learn(self, arg: str) -> str:
        source_text = str(arg or "").strip()
        if not source_text:
            return "الاستخدام · Usage: /learn <folder|zip|github-repo>"
        registry = getattr(self.container, "skills", None)
        installer = getattr(registry, "install", None)
        if not callable(installer):
            return self._unsupported("/learn", "No SkillsRegistry installer is available in this container.")
        try:
            from .cli import _guess_skill_source
            source = _guess_skill_source(source_text)
        except Exception:
            source = "local"
        try:
            skill = installer(source, source_text, commit=None, allow_branch=False, allow_dangerous=False)
        except Exception as exc:
            message = getattr(exc, "message", None) or type(exc).__name__
            return f"خطأ · تعذر تثبيت المهارة · Could not install skill: {message}"
        self.refresh_catalog()
        self.notice = f"تم تثبيت مهارة · Skill installed: {getattr(skill, 'name', source_text)}"
        return self.notice

    def _command_memory(self, arg: str) -> str:
        memory = self._memory()
        if memory is None:
            return self._unsupported("/memory", "No MemoryStore is available in this container.")
        parts = str(arg or "").strip().split(None, 1)
        action = parts[0].lower() if parts else "stats"
        rest = parts[1].strip() if len(parts) > 1 else ""
        try:
            if action in ("stats", "summary", ""):
                stats = memory.stats() if hasattr(memory, "stats") else {}
                summary = memory.memory_summary() if hasattr(memory, "memory_summary") else {}
                lines = ["إحصاءات الذاكرة الحقيقية · Real memory stats", ""]
                for key, label in (
                    ("sessions", "الجلسات · Sessions"), ("messages", "الرسائل · Messages"),
                    ("memories", "الذكريات · Memories"), ("summaries", "الملخصات · Summaries"),
                ):
                    lines.append(f"  {label}: {stats.get(key, '—')}")
                if summary:
                    lines.append(f"  النشط · Active: {summary.get('total_active', '—')} · معلقة: {summary.get('pending_reviews', '—')} · مرفوضة: {summary.get('refused_reviews', '—')}")
                return "\n".join(lines)
            if action == "search":
                if not rest:
                    return "الاستخدام · Usage: /memory search <query>"
                results = list(memory.search_memories(rest, limit=10) or []) if hasattr(memory, "search_memories") else []
                lines = [f"نتائج البحث في الذاكرة · Memory search ({len(results)}): {rest}", ""]
                if not results:
                    lines.append("لا نتائج · No matches.")
                for item in results:
                    lines.append(f"  #{item.get('id')} [{item.get('kind', 'fact')}/{item.get('scope', 'global')}] {summarize_output(item.get('content'), 140)}")
                return "\n".join(lines)
            if action == "list":
                items = list(memory.list_memories() or []) if hasattr(memory, "list_memories") else []
                items = items[:20]
                lines = [f"الذكريات الحقيقية · Real memories ({len(items)} shown)", ""]
                if not items:
                    lines.append("لا توجد ذكريات · No memories stored.")
                for item in items:
                    lines.append(f"  #{item.get('id')} [{item.get('kind', 'fact')}/{item.get('scope', 'global')}] {summarize_output(item.get('content'), 140)}")
                return "\n".join(lines)
        except Exception as exc:
            return f"خطأ · Memory command failed ({getattr(exc, 'message', None) or type(exc).__name__})"
        return "الاستخدام · Usage: /memory [stats|search <query>|list]"

    def _command_init(self, arg: str) -> str:
        workspace = self._workspace_path()
        notes = redact_text(str(arg or "").strip())[:1200]
        if not workspace.exists() or not workspace.is_dir():
            return f"خطأ · مساحة العمل غير موجودة · Workspace not found: {workspace}"
        dash = self.dashboard()

        def action() -> str:
            target = workspace / "AGENTS.md"
            body_lines = [
                "# AGENTS.md — KAI workspace guidance",
                "",
                f"- Workspace: {workspace}",
                f"- Active model: {dash.active_ref or '—'}",
                f"- KAI version: {dash.version}",
                f"- Tools: {', '.join(t['name'] for t in self.tools) or '(none)'}",
                f"- Skills: {', '.join(s['name'] for s in self.skills[:20]) or '(none)'}",
            ]
            if notes:
                body_lines.extend(["", "## Notes from user", notes])
            block = "<!-- KAI-TUI:START -->\n" + "\n".join(body_lines) + "\n<!-- KAI-TUI:END -->"
            existing = ""
            if target.exists():
                try:
                    existing = target.read_text(encoding="utf-8")
                except Exception:
                    existing = ""
            start_marker = "<!-- KAI-TUI:START -->"
            end_marker = "<!-- KAI-TUI:END -->"
            if start_marker in existing and end_marker in existing:
                before = existing.split(start_marker, 1)[0]
                after = existing.split(end_marker, 1)[1]
                content = before + block + after
            elif existing.strip():
                content = existing.rstrip() + "\n\n" + block + "\n"
            else:
                content = block + "\n"
            tmp = workspace / f".AGENTS.md.tmp-{os.getpid()}"
            try:
                tmp.write_text(content, encoding="utf-8")
                os.replace(tmp, target)
            finally:
                try:
                    if tmp.exists():
                        tmp.unlink()
                except Exception:
                    pass
            return f"تم توليد/تحديث AGENTS.md · AGENTS.md written atomically: {target}"

        question = f"كتابة/تحديث {workspace / 'AGENTS.md'} الآن؟ · Write/update AGENTS.md now?"
        return self.request_confirmation(question, action)

    def _command_browser(self, arg: str) -> str:
        tool = next((t for t in self.tools if t.get("name") == "browser"), None)
        if tool is None:
            return self._unsupported("/browser", "أداة المتصفح غير مسجلة في registry الحالي · Browser tool is not registered.")
        url = str(arg or "").strip()
        enabled = "browser" not in self.disabled_tool_names
        playwright_ok = importlib.util.find_spec("playwright") is not None
        if not url:
            return (
                "أداة المتصفح · Browser tool\n"
                f"  مسجلة · Registered: yes · permission={tool.get('permission')} · "
                f"جلسة · Session: {'enabled' if enabled else 'disabled'}\n"
                f"  اعتماد Playwright: {'مثبت · installed' if playwright_ok else 'غير مثبت · not installed'}\n"
                "استخدم /browser <url> لتوجيه مهمة متصفح حقيقية، أو /tools لتفعيل/تعطيل الأداة. "
                "· Use /browser <url> to guide a real browser task."
            )
        if not (url.startswith("http://") or url.startswith("https://")):
            return "خطأ · URL must start with http:// or https://"
        if not enabled:
            return "أداة المتصفح معطلة في الجلسة · Browser tool is disabled in this session. استخدم /tools لتفعيلها."
        prompt = f"استخدم أداة browser لفتح الرابط التالي وفحصه وفق الصلاحيات: {url}"
        if self.running:
            self.queued_prompts.append(prompt)
            return "أداة المتصفح مشغولة/هناك دور جارٍ؛ أُضيف الطلب للانتظار · Browser request queued."
        self.start_run(prompt, display_text=f"/browser {url}")
        return "توجيه مهمة المتصفح · Browser task started via the real agent tool loop"

    def _command_suggestions(self) -> str:
        snippets: list[str] = []
        for message in self.messages:
            if message.role in ("user", "assistant") and message.content.strip():
                snippets.append(message.content.strip())
        if not snippets:
            memory = self._memory()
            if memory is not None and hasattr(memory, "get_messages"):
                try:
                    for msg in list(memory.get_messages(self.session_id) or []):
                        role = msg.get("role") if isinstance(msg, dict) else getattr(msg, "role", "")
                        content = msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", "")
                        if role in ("user", "assistant") and str(content or "").strip():
                            snippets.append(str(content))
                except Exception:
                    pass
        if not snippets:
            self.last_suggestions = []
            return "لا توجد رسائل حقيقية لاقتراح دروس منها · No real session messages to suggest lessons from."
        lessons: list[str] = []
        for snippet in snippets[-6:]:
            lesson = "درس من الجلسة · Session lesson: " + summarize_output(snippet, 220)
            lesson = redact_text(lesson)
            if lesson not in lessons:
                lessons.append(lesson)
            if len(lessons) >= 5:
                break
        self.last_suggestions = lessons
        lines = [f"اقتراحات دروس من الجلسة الحقيقية · Session lesson suggestions ({len(lessons)})", ""]
        lines.extend(f"  {index}. {lesson}" for index, lesson in enumerate(lessons, 1))
        lines.extend(["", "لحفظها في الذاكرة بعد تأكيد · Save after confirmation: /refine"])
        return "\n".join(lines)

    def _save_suggestions(self) -> str:
        memory = self._memory()
        if memory is None or not hasattr(memory, "add_memory"):
            return self._unsupported("/refine", "No MemoryStore is available to save lessons.")
        lessons = list(self.last_suggestions)
        if not lessons:
            derived = self._command_suggestions()
            if not self.last_suggestions:
                return derived
            lessons = list(self.last_suggestions)
        saved = 0
        skipped = 0
        for lesson in lessons:
            try:
                memory.add_memory(
                    lesson[:3500], kind="lesson", tags="session,tui", scope="session",
                    session_id=self.session_id, reason="Saved from TUI /refine",
                )
                saved += 1
            except Exception:
                skipped += 1
        self.last_suggestions = []
        self.notice = f"تم حفظ الدروس في الذاكرة · Saved {saved} lesson(s), skipped {skipped}"
        return self.notice

    def _command_refine(self) -> str:
        memory = self._memory()
        if memory is None or not hasattr(memory, "add_memory"):
            return self._unsupported("/refine", "No MemoryStore is available to save lessons.")
        if not self.last_suggestions:
            self._command_suggestions()
        if not self.last_suggestions:
            return "لا توجد اقتراحات لحفظها · No suggestions to save. Use /suggestions first."
        count = len(self.last_suggestions)
        question = (
            f"حفظ {count} من دروس الجلسة في ذاكرة KAI (نطاق الجلسة)؟ · "
            f"Save {count} session lesson(s) into KAI memory (session scope)?"
        )
        return self.request_confirmation(question, self._save_suggestions)

    def _command_cron(self, arg: str) -> str:
        store = getattr(self.container, "scheduler_store", None)
        if store is None:
            return self._unsupported("/cron", "No SchedulerStore is available in this container.")
        text = str(arg or "").strip()
        if not text:
            parts = ["list"]
            rest = ""
        else:
            try:
                tokens = shlex.split(text)
            except ValueError:
                return "خطأ · Invalid quoting in /cron arguments"
            parts = [tokens[0].lower()] if tokens else ["list"]
            rest = tokens[1:] if len(tokens) > 1 else []
        action = parts[0]
        if action in ("list", "ls"):
            try:
                tasks = list(store.list_tasks() or []) if hasattr(store, "list_tasks") else []
            except Exception as exc:
                return f"خطأ · Could not list tasks ({type(exc).__name__})"
            lines = [f"المهام المجدولة الحقيقية · Real scheduled tasks ({len(tasks)})", ""]
            if not tasks:
                lines.append("لا توجد مهام مجدولة · No scheduled tasks.")
            for task in tasks:
                if isinstance(task, dict):
                    tid, name, kind, expr, status, nxt = (
                        task.get("id"), task.get("name"), task.get("schedule_type"),
                        task.get("schedule_expr"), task.get("status"), task.get("next_run_at"),
                    )
                else:
                    tid, name, kind, expr, status, nxt = (
                        task.id, task.name, task.schedule_type, task.schedule_expr,
                        task.status, task.next_run_at,
                    )
                lines.append(f"  #{tid} · {name} · {kind} {expr} · {status}" + (f" · next={nxt}" if nxt else ""))
            lines.extend(["", "للإنشاء · Create: /cron add <name> <type> <expr> <prompt> · /cron pause|resume|remove <id>"])
            return "\n".join(lines)
        if action in ("add", "create", "new"):
            if len(rest) >= 4:
                name, kind, expr, prompt = rest[0], rest[1], rest[2], " ".join(rest[3:])
            elif len(rest) == 3 and rest[0] in ("once", "interval", "cron", "webhook"):
                name, kind, expr, prompt = "KAI Cron Task", rest[0], rest[1], rest[2]
            elif len(rest) == 3:
                # Shorthand: /cron add <name> <interval_seconds> <prompt>
                name, kind, expr, prompt = rest[0], "interval", rest[1], rest[2]
            else:
                return "الاستخدام · Usage: /cron add <name> <once|interval|cron|webhook> <expr> <prompt>"
            if not hasattr(store, "create_task"):
                return self._unsupported("/cron", "SchedulerStore has no create_task method.")
            try:
                try:
                    task = store.create_task(name, prompt, kind, expr, notify=True)
                except TypeError:
                    task = store.create_task(name, prompt, kind, expr)
            except Exception as exc:
                return f"خطأ · Could not create task: {getattr(exc, 'message', None) or str(exc) or type(exc).__name__}"
            tid = getattr(task, "id", None) if not isinstance(task, dict) else task.get("id")
            status = getattr(task, "status", "active") if not isinstance(task, dict) else task.get("status", "active")
            return f"تم إنشاء مهمة مجدولة · Scheduled task #{tid} created ({kind} {expr}, {status})"
        if action in ("pause", "disable", "stop", "resume", "enable", "remove", "delete", "rm"):
            if not rest:
                return f"الاستخدام · Usage: /cron {action} <id>"
            try:
                task_id = int(rest[0])
            except ValueError:
                return "خطأ · Task id must be an integer"
            try:
                if action in ("pause", "disable", "stop"):
                    ok = bool(store.pause_task(task_id)) if hasattr(store, "pause_task") else False
                    return f"تم إيقاف المهمة #{task_id} · Task paused" if ok else f"لم يتم إيقاف المهمة #{task_id} (غير نشطة أو غير موجودة)"
                if action in ("resume", "enable"):
                    if not hasattr(store, "resume_task"):
                        return self._unsupported("/cron", "SchedulerStore has no resume_task method.")
                    task = store.resume_task(task_id)
                    if task is None:
                        return f"المهمة #{task_id} غير موجودة · Task not found"
                    status = task.get("status") if isinstance(task, dict) else getattr(task, "status", "active")
                    return f"تم استئناف المهمة #{task_id} · Task resumed ({status})"
                if hasattr(store, "delete_task"):
                    deleted = bool(store.delete_task(task_id))
                    return f"تم حذف المهمة #{task_id} · Task deleted" if deleted else f"المهمة #{task_id} غير موجودة"
                return self._unsupported("/cron", "SchedulerStore has no delete_task method.")
            except Exception as exc:
                return f"خطأ · Cron action failed: {getattr(exc, 'message', None) or str(exc) or type(exc).__name__}"
        return "الاستخدام · Usage: /cron [list|add|pause|resume|remove ...]"

    def _command_blueprint(self, arg: str) -> str:
        bots = getattr(self.container, "bots", None)
        if bots is None or not hasattr(bots, "templates"):
            return self._unsupported("/blueprint", "No BotService templates are available in this container.")
        try:
            templates = list(bots.templates() or [])
        except Exception as exc:
            return f"خطأ · Could not load templates ({type(exc).__name__})"
        wanted = str(arg or "").strip().lower()
        if wanted:
            for tpl in templates:
                if str(tpl.get("id", "")).lower() == wanted or str(tpl.get("name", "")).lower() == wanted:
                    skills = ", ".join(tpl.get("skill_names") or []) or "—"
                    persona = summarize_output(tpl.get("persona") or "", 260)
                    return (
                        f"قالب بوت KAI الحقيقي · Real KAI bot template: {tpl.get('id')} ({tpl.get('name')})\n"
                        f"  الوصف · Description: {tpl.get('description', '')}\n"
                        f"  المهارات · Skills: {skills}\n"
                        f"  الشخصية · Persona: {persona}\n"
                        f"  للإنشاء · Create via: kai bots create --template {tpl.get('id')} --slug <slug> --name <name>"
                    )
            return f"خطأ · Template '{arg}' not found. استخدم /blueprint لعرض القوالب."
        lines = [f"قوالب بوت KAI الحقيقية · Real KAI bot templates ({len(templates)})", ""]
        for tpl in templates:
            lines.append(f"  {tpl.get('id')} · {tpl.get('name')} — {summarize_output(tpl.get('description') or '', 80)}")
        lines.extend(["", "اعرض تفاصيل قالب · Show one: /blueprint <template_id>"])
        return "\n".join(lines)

    def _git_run(self, args: list[str], timeout: float = 8.0) -> tuple[int, str, str]:
        workspace = self._workspace_path()
        try:
            proc = subprocess.run(
                ["git", "-C", str(workspace), *args],
                capture_output=True, text=True, timeout=timeout,
                encoding="utf-8", errors="replace",
            )
            return int(proc.returncode), str(proc.stdout or ""), str(proc.stderr or "")
        except FileNotFoundError:
            return 127, "", "git executable not found"
        except subprocess.TimeoutExpired:
            return 124, "", "git command timed out"
        except Exception as exc:
            return 1, "", type(exc).__name__

    def _is_git_repo(self) -> tuple[bool, str]:
        rc, out, err = self._git_run(["rev-parse", "--is-inside-work-tree"], timeout=5.0)
        if rc != 0:
            reason = "git غير متاح أو مساحة العمل ليست مستودع git · git unavailable or workspace is not a git repository"
            if err and "not found" in err.lower():
                reason = "git executable not found"
            return False, reason
        return out.strip().lower() == "true", ""

    def _command_diff(self) -> str:
        ok, reason = self._is_git_repo()
        if not ok:
            return self._unsupported("/diff", reason)
        rc1, status, err1 = self._git_run(["status", "--short"])
        rc2, diff_stat, err2 = self._git_run(["diff", "--stat"])
        rc3, cached_stat, err3 = self._git_run(["diff", "--cached", "--stat"])
        if rc1 != 0 and rc2 != 0:
            return f"خطأ · git diff failed ({summarize_output(err1 or err2, 120)})"
        parts = []
        if status.strip():
            parts.append("الحالة · Status:\n" + status.strip())
        if diff_stat.strip():
            parts.append("فروقات العمل · Working tree diff:\n" + diff_stat.strip())
        if cached_stat.strip():
            parts.append("فروقات مفهرسة · Staged diff:\n" + cached_stat.strip())
        if not parts:
            return "لا توجد تغييرات في git · No working tree changes."
        return redact_text("\n\n".join(parts))[:4000]

    def _snapshot_name(self, arg: str) -> str:
        raw = str(arg or "").strip()
        if not raw:
            raw = f"snap-{len(self.snapshots) + 1}"
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", raw)[:40].strip("-")
        return safe or f"snap-{len(self.snapshots) + 1}"

    def _do_snapshot(self, name: str) -> str:
        rc, out, err = self._git_run(["stash", "push", "--include-untracked", "-m", f"KAI snapshot {name}"], timeout=15.0)
        combined = (out + "\n" + err).strip()
        if rc != 0:
            return f"خطأ · تعذر إنشاء اللقطة · Could not create snapshot ({summarize_output(combined, 140)})"
        if "no local changes" in combined.lower():
            return "لا توجد تغييرات محلية لإنشاء لقطة · No local changes to snapshot."
        rc2, sha_out, _ = self._git_run(["rev-parse", "stash@{0}"], timeout=5.0)
        sha = sha_out.strip() if rc2 == 0 else ""
        self.snapshots[name] = {"name": name, "sha": sha, "created_at": time.time()}
        return f"تم إنشاء لقطة git · Snapshot '{name}' created ({sha[:8] or 'stash'}) · استرجعها بـ /rollback {name}"

    def _command_snapshot(self, arg: str) -> str:
        ok, reason = self._is_git_repo()
        if not ok:
            return self._unsupported("/snapshot", reason)
        name = self._snapshot_name(arg)
        if name in self.snapshots:
            return f"خطأ · Snapshot '{name}' already exists"
        question = (
            f"إنشاء لقطة git (stash مع الملفات غير المتتبعة) باسم '{name}'؟ "
            "سيتم نقل تغييرات العمل إلى اللقطة بعد تأكدك. · "
            f"Create a git stash snapshot named '{name}'? Working changes will be stashed."
        )
        return self.request_confirmation(question, lambda: self._do_snapshot(name))

    def _do_rollback(self, arg: str) -> str:
        ref = ""
        label = ""
        name = str(arg or "").strip()
        if name and name in self.snapshots:
            ref = str(self.snapshots[name].get("sha") or "stash@{0}")
            label = name
        else:
            rc, out, err = self._git_run(["stash", "list", "--format=%gd%x09%s"], timeout=5.0)
            if rc != 0:
                return f"خطر · تعذر قراءة اللقطات · Could not list snapshots ({summarize_output(err, 120)})"
            lines = [line for line in out.splitlines() if line.strip()]
            match = None
            for line in lines:
                left, _, right = line.partition("\t")
                if not name or f"KAI snapshot {name}" in right:
                    match = (left.strip(), right.strip())
                    break
            if match is None:
                return f"لا توجد لقطة مطابقة · No snapshot found" + (f" for '{name}'" if name else "")
            ref, label = match
        rc, out, err = self._git_run(["stash", "apply", ref], timeout=15.0)
        combined = (out + "\n" + err).strip()
        if rc != 0:
            return f"خطأ · تعذر الاسترجاع · Could not apply snapshot ({summarize_output(combined, 160)})"
        return f"تم استرجاع اللقطة · Snapshot applied: {label or ref} ({ref}); لم تُحذف اللقطة من stash."

    def _command_rollback(self, arg: str) -> str:
        ok, reason = self._is_git_repo()
        if not ok:
            return self._unsupported("/rollback", reason)
        name = str(arg or "").strip()
        question = (
            f"استرجاع لقطة git {name or '(الأحدث)'} عبر git stash apply؟ لن تُحذف اللقطة. · "
            f"Apply git snapshot {name or '(latest)'} with git stash apply? The stash is kept."
        )
        return self.request_confirmation(question, lambda: self._do_rollback(name))

    def _command_save(self, arg: str) -> str:
        memory = self._memory()
        if memory is None or not hasattr(memory, "export_session"):
            return self._unsupported("/save", "No MemoryStore export path is available in this container.")
        fmt_raw = str(arg or "").strip().lower() or "json"
        if fmt_raw in ("md", "markdown"):
            fmt = "markdown"
            suffix = ".md"
        elif fmt_raw == "json":
            fmt = "json"
            suffix = ".json"
        else:
            return "الاستخدام · Usage: /save [json|md]"
        try:
            if hasattr(memory, "get_session") and memory.get_session(self.session_id) is None:
                return "لا توجد جلسة محفوظة للتصدير · No saved session to export yet. أرسل رسالة أولاً."
            exported = memory.export_session(self.session_id, fmt)
        except Exception as exc:
            return f"خطأ · Export failed ({getattr(exc, 'message', None) or type(exc).__name__})"
        if exported is None:
            return "لا توجد جلسة محفوظة للتصدير · No saved session to export yet."
        data_dir = Path(getattr(self.container, "data_dir", ".")) / "exports"
        safe_sid = re.sub(r"[^A-Za-z0-9._-]", "_", self.session_id) or "session"
        target = data_dir / f"kai-{safe_sid}{suffix}"
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            content = json.dumps(exported, ensure_ascii=False, indent=2) if fmt == "json" else str(exported)
            tmp = target.with_name(target.name + f".tmp-{os.getpid()}")
            tmp.write_text(content, encoding="utf-8")
            os.replace(tmp, target)
        except Exception as exc:
            return f"خطأ · Could not write export ({type(exc).__name__})"
        self.notice = f"تم تصدير الجلسة · Session exported ({fmt}): {target}"
        return self.notice

    def _command_debug(self) -> str:
        dash = self.dashboard()
        stats: dict[str, Any] = {}
        memory = self._memory()
        if memory is not None and hasattr(memory, "stats"):
            try:
                stats = dict(memory.stats() or {})
            except Exception:
                stats = {}
        tasks_count = "—"
        store = getattr(self.container, "scheduler_store", None)
        if store is not None and hasattr(store, "list_tasks"):
            try:
                tasks_count = str(len(list(store.list_tasks() or [])))
            except Exception:
                tasks_count = "—"
        mcp_servers = "—"
        mcp = getattr(self.container, "mcp", None)
        if mcp is not None and hasattr(mcp, "list_servers"):
            try:
                mcp_servers = str(len(list(mcp.list_servers() or [])))
            except Exception:
                mcp_servers = "—"
        ollama = dash.ollama or {}
        connected = ollama.get("connected")
        return "\n".join([
            "فحص KAI المختصر · KAI concise debug / doctor",
            f"  الإصدار · Version: {dash.version}",
            f"  البيانات · Data: {getattr(self.container, 'data_dir', '—')}",
            f"  مساحة العمل · Workspace: {dash.workspace}",
            f"  الجلسة · Session: {self.session_id}",
            f"  النموذج · Model: {dash.active_ref or '—'}",
            f"  البوت · Bot profile: {self.profile_name}",
            f"  الأدوات · Tools: {self.enabled_tool_count}/{len(self.all_tool_names)} مفعّلة",
            f"  المهارات · Skills: {dash.skill_enabled_count}/{dash.skill_count}",
            f"  الذاكرة · Memory DB: {stats.get('sessions', '—')} جلسة · {stats.get('messages', '—')} رسالة · {stats.get('memories', '—')} ذكرى",
            f"  المجدول · Scheduler tasks: {tasks_count} · خوادم MCP: {mcp_servers}",
            f"  Ollama: {'connected' if connected is True else 'disconnected' if connected is False else 'unknown'}",
        ])

    def _command_version(self) -> str:
        from .container import KAI_VERSION
        return f"KAI {KAI_VERSION}"

    async def _command_update(self) -> str:
        from .container import KAI_VERSION
        try:
            from .cli_commands import _compare_versions, fetch_latest_release
        except Exception as exc:
            return self._unsupported("/update", f"Update checker unavailable ({type(exc).__name__}).")
        try:
            release = await asyncio.to_thread(fetch_latest_release)
            tag = str(release.get("tag_name") or release.get("name") or "").strip()
            latest = tag.lstrip("v") if tag else ""
            if not latest:
                raise RuntimeError("release has no version tag")
            compare = _compare_versions(KAI_VERSION, latest)
            available = bool(compare is not None and compare < 0)
            self.update_available = latest if available else None
            status = "يتوفر تحديث" if available else "أنت على أحدث إصدار"
            return (
                f"فحص التحديث فقط · Update check: {status} — الحالي {KAI_VERSION} / الأحدث {latest}. "
                "التثبيت التلقائي غير مدعوم؛ لم تُجرَ أي كتابة. · Check only; automatic installation is not supported."
            )
        except Exception as exc:
            safe = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
            return f"تعذر فحص التحديثات بأمان · Update check failed safely ({summarize_output(safe, 120)}); لم تُجرَ تغييرات · nothing changed."

    def _command_tools(self, arg: str) -> str:
        parts = str(arg or "").strip().split()
        if not parts:
            self.open_tools_selector()
            return ""
        if parts[0].lower() == "list":
            self.refresh_catalog()
            disabled = self.disabled_tool_names
            lines = [f"الأدوات الحقيقية · Real tools ({self.enabled_tool_count}/{len(self.all_tool_names)} enabled)", ""]
            for group in self.tool_groups:
                lines.append(f"[{group.label}] ({group.count})")
                for tool in group.tools:
                    name = tool["name"]
                    mark = "[ ]" if name in disabled else "[✓]"
                    lines.append(f"  {mark} {name} · {tool.get('permission', 'read')}")
            lines.extend(["", "للتعديل · Use /tools (selector) or /tools on|off <name>"])
            return "\n".join(lines)
        if parts[0].lower() in ("on", "off", "enable", "disable") and len(parts) >= 2:
            name = parts[1]
            self.refresh_catalog()
            if name not in self.all_tool_names:
                return f"خطأ · Tool '{name}' not found"
            disabled = self.disabled_tool_names
            enabling = parts[0].lower() in ("on", "enable")
            if enabling:
                disabled.discard(name)
            else:
                disabled.add(name)
            self.session_disabled_tools[self.session_id] = disabled
            self.notice = (
                f"تم {'تفعيل' if enabling else 'تعطيل'} الأداة {name} · Tool {'enabled' if enabling else 'disabled'}: {name} — "
                f"Tools enabled: {self.enabled_tool_count}/{len(self.all_tool_names)}"
            )
            return self.notice
        return "الاستخدام · Usage: /tools | /tools list | /tools on|off <name>"

    # -- slash completion ----------------------------------------------------
    def slash_completions(self, prefix: str | None = None) -> list[str]:
        text = (self.input_buffer if prefix is None else str(prefix)).strip()
        if not text.startswith("/"):
            return []
        lowered = text.casefold()
        matches = [
            spec.name for spec in COMMAND_SPECS
            if not spec.name.startswith("/<") and spec.name.startswith(lowered)
        ]
        matches.sort(key=lambda name: (len(name), name))
        try:
            self.refresh_catalog()
        except Exception:
            pass
        for skill in self.skills:
            name = f"/{skill.get('name', '')}"
            if skill.get("enabled") and not skill.get("revoked") and name.startswith(lowered) and name not in matches:
                matches.append(name)
        return matches

    def tab_complete(self) -> str | None:
        matches = self.slash_completions()
        if not matches:
            return None
        completion = matches[0]
        self.set_input(completion + (" " if any(spec.name == completion for spec in COMMAND_SPECS) else ""))
        self._notify()
        return completion

    # -- command dispatcher --------------------------------------------------
    async def handle_command(self, text: str) -> str:
        line = str(text or "").strip()
        if not line.startswith("/"):
            return ""
        parts = line.split(None, 1)
        command = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""
        append = True
        view_chat = True
        output = ""
        if command in ("/quit", "/exit"):
            self.should_quit = True
            self.notice = "وداعاً · Goodbye"
            self._notify()
            return self.notice
        if command == "/help":
            output = self.help_text()
        elif command == "/clear":
            self.messages = []
            self.view = "chat"
            self.notice = "تم مسح عرض المحادثة · Conversation view cleared"
            output = self.notice
            append = False
        elif command == "/new":
            output = self._command_new_session(arg)
        elif command == "/status":
            output = self._command_status()
        elif command == "/resume":
            output = self._command_resume(arg)
        elif command == "/sessions":
            output = self._command_sessions(arg)
        elif command == "/title":
            output = self._command_title(arg)
        elif command == "/retry":
            output = self._command_retry()
        elif command == "/undo":
            output = self._command_undo(arg)
        elif command == "/compress":
            output = self._command_compress(arg)
        elif command == "/context":
            output = self._command_context(arg)
        elif command == "/branch":
            output = self._command_branch(arg)
        elif command == "/stop":
            output = self._command_stop()
        elif command == "/queue":
            output = self._command_queue(arg)
        elif command == "/steer":
            output = self._command_steer(arg)
        elif command == "/background":
            output = self._command_background(arg)
        elif command == "/agents":
            output = self._command_agents()
        elif command == "/goal":
            output = self._command_goal(arg)
        elif command == "/subgoal":
            output = self._command_subgoal(arg)
        elif command == "/heartbeat":
            output = self._command_heartbeat(arg)
        elif command == "/model":
            output = self._command_model(arg)
        elif command == "/personality":
            output = self._command_personality(arg)
        elif command == "/approvals":
            output = self._command_approvals(arg)
        elif command == "/yolo":
            output = self._command_yolo()
        elif command == "/reasoning":
            output = self._command_reasoning(arg)
        elif command == "/fast":
            output = self._command_fast(arg)
        elif command == "/voice":
            output = self._command_voice()
        elif command == "/skills":
            output = self._command_skills(arg)
        elif command == "/learn":
            output = self._command_learn(arg)
        elif command == "/memory":
            output = self._command_memory(arg)
        elif command == "/init":
            output = self._command_init(arg)
        elif command == "/tools":
            output = self._command_tools(arg)
            if not arg.strip():
                append = False
                view_chat = False
        elif command == "/browser":
            output = self._command_browser(arg)
        elif command == "/suggestions":
            output = self._command_suggestions()
        elif command == "/refine":
            output = self._command_refine()
        elif command == "/cron":
            output = self._command_cron(arg)
        elif command == "/blueprint":
            output = self._command_blueprint(arg)
        elif command == "/kanban":
            output = self._unsupported(
                "/kanban",
                "لا يوجد Backend للوحات كانبان أو لوحة مهام مشتركة بعد · No kanban/shared task-board backend exists yet.",
            )
        elif command == "/threads":
            view_chat = False
            output = self._command_threads(arg)
        elif command == "/thread":
            view_chat = False
            output = self._command_thread(arg)
        elif command == "/rooms":
            view_chat = False
            output = self._command_rooms(arg)
        elif command == "/room":
            view_chat = False
            output = self._command_room(arg)
        elif command == "/terminal":
            view_chat = False
            output = self._command_terminal(arg)
        elif command == "/tasks":
            view_chat = False
            output = self._command_tasks()
        elif command == "/diff":
            output = self._command_diff()
        elif command == "/snapshot":
            output = self._command_snapshot(arg)
        elif command == "/rollback":
            output = self._command_rollback(arg)
        elif command == "/save":
            output = self._command_save(arg)
        elif command == "/usage":
            output = self._command_usage()
        elif command == "/insights":
            output = self._command_insights(arg)
        elif command == "/debug":
            output = self._command_debug()
        elif command == "/version":
            output = self._command_version()
        elif command == "/update":
            output = await self._command_update()
        else:
            # Dynamic skill command: /<skill-name> [text]
            skill_name = command.lstrip("/")
            self.refresh_catalog()
            skill = next((s for s in self.skills if s["name"] == skill_name), None)
            if skill is not None:
                if skill.get("revoked"):
                    output = f"المهارة مسحوبة · Skill '{skill_name}' is revoked and cannot run."
                elif skill.get("disabled") or not skill.get("enabled"):
                    output = f"المهارة معطلة · Skill '{skill_name}' is disabled. استخدم /skills enable {skill_name}"
                elif self.running:
                    output = "هناك عملية جارية · A run is already in progress. استخدم /queue أو /stop."
                else:
                    prompt = arg.strip() or f"شغّل مهارة {skill_name} وساعدني وفق تعليماتها."
                    self.start_run(prompt, skill_names=[skill_name], display_text=line)
                    output = f"تم تشغيل المهارة · Skill '{skill_name}' started in the conversation"
                    append = False
            else:
                output = f"أمر غير معروف · Unknown command: {command}. اكتب /help."
                append = True
                view_chat = True
        if append and output:
            self._add_system(output)
            first = output.splitlines()[0].strip()
            if first:
                self.notice = first[:160]
            if view_chat:
                self.view = "chat"
        elif output:
            self.notice = output.splitlines()[0].strip()[:160]
        self._notify()
        return output

    async def execute_input(self, text: str) -> str:
        raw = str(text or "")
        if not raw.strip():
            return ""
        if raw.lstrip().startswith("/"):
            return await self.handle_command(raw.strip())
        if self.running:
            self.notice = "هناك عملية جارية · A run is already in progress"
            self._notify()
            return ""
        task = self.start_run(raw)
        # Runtime awaits via its own task handle; callers/tests can await this task.
        return ""

    # -- input line helpers --------------------------------------------------
    def set_input(self, text: str) -> None:
        self.input_buffer = str(text or "")
        self.input_cursor = len(self.input_buffer)

    def submit_input(self) -> tuple[str, str]:
        """Return (kind, payload) for the current input buffer and reset it.

        kind is ``"command"``, ``"message"`` or ``"empty"``. History is updated
        for non-empty inputs so the runtime and tests share identical logic.
        """
        text = self.input_buffer.strip()
        self.input_buffer = ""
        self.input_cursor = 0
        if not text:
            return "empty", ""
        if not self.history or self.history[-1] != text:
            self.history.append(text)
        self.history_index = len(self.history)
        self.draft_before_history = ""
        if text.startswith("/"):
            return "command", text
        return "message", text

    def history_move(self, delta: int) -> str:
        if not self.history:
            return self.input_buffer
        if self.history_index >= len(self.history):
            self.draft_before_history = self.input_buffer
        new_index = max(0, min(len(self.history), self.history_index + int(delta)))
        self.history_index = new_index
        if new_index == len(self.history):
            self.input_buffer = self.draft_before_history
        else:
            self.input_buffer = self.history[new_index]
        self.input_cursor = len(self.input_buffer)
        return self.input_buffer


__all__ = [
    "KAI_WELCOME", "INTERNAL_COMMANDS", "TOOL_GROUPS", "SKILL_CATEGORY_LABELS",
    "DashboardData", "ToolGroup", "SkillGroup", "ToolRun", "TuiMessage",
    "PendingApproval", "ToolSelectorState", "TuiController",
    "categorize_tool", "categorize_skill", "format_tokens", "format_duration",
    "collect_tools", "collect_skills", "group_tools", "group_skills",
    "build_dashboard", "collect_dashboard", "sanitize_arguments", "summarize_output",
]
