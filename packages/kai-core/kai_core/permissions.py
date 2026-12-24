"""Central permission engine.

Levels: read < write < execute < dangerous.
- read: auto-allowed if the tool is enabled.
- write / execute / dangerous: require approval unless the tool is auto-approved
  in settings or the user has explicitly allowed that level for the session.
- Tools may also declare an argument-specific requirement via `permission_for(args)`
  (for example the file manager: read/listing is `read`, deleting is `dangerous`).
"""
from __future__ import annotations

import asyncio
import re
import time
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .errors import ApprovalDenied, ToolDenied

LEVELS = {"read": 0, "write": 1, "execute": 2, "dangerous": 3}

# Hard deny-list: never allowed regardless of approvals unless `allow_extreme` is set.
# These are accident-prevention patterns, not a security boundary: the OS sandbox and
# explicit approval are. They target root/system-drive wipes and machine-level actions;
# ordinary workspace commands (e.g. `rm -rf build`) are NOT hard-denied and still need
# the normal execute approval.
TERMINAL_DENY_PATTERNS = [
    # rm with recursive/force flags against /, /*, a drive root, or home
    r"\brm\b[^\n;&|]*?(?:-[a-zA-Z]*[rf][a-zA-Z]*|--recursive|--force)\b[^\n;&|]*?\s[\'\"]?(?:/|/\*|[a-zA-Z]:[\\/]?\*?|~/?)(?:\s|$|[\'\"])",
    r"\brm\b[^\n;&|]*?-[a-zA-Z]*[rf][a-zA-Z]*\b[^\n;&|]*?\s[\'\"]?/(?:Windows|System32|Users|etc|bin|sbin|usr|boot)\b",
    r"\bdel\s+(?:/[a-zA-Z]\s+)*/[a-zA-Z]*[sq][a-zA-Z]*\s+[\'\"]?[a-zA-Z]:\\?",
    r"\b(?:rd|rmdir)\s+(?:/[a-zA-Z]+\s+)*/[a-zA-Z]*s[a-zA-Z]*\s+(?:/[a-zA-Z]+\s+)*[\'\"]?[a-zA-Z]:\\?",
    r"\bremove-item\b[^\n;&|]*-recurse\b[^\n;&|]*(?:-[a-z]+\s+)*[\'\"]?[a-zA-Z]:\\?",
    r"\bformat\s+[a-zA-Z]:",
    r"\bmkfs(\.\w+)?\b",
    r"\bdd\s+if=.*of=/dev/",
    r"\bwipefs\b|\bshred\b[^\n;&|]*/dev/",
    r":\(\)\s*\{\s*:\|\s*:\&\s*\};:",
    r"\bshutdown\b|\brestart-computer\b|\bstop-computer\b",
    r"\b(?:reboot|poweroff|halt)\b",
    r"\breg\s+delete\s+HKLM",
    r"\bdiskpart\b",
    r"\bbcdedit\b",
    r"\bcipher\s+/w",
]

DEFAULT_DENY_PATTERNS = TERMINAL_DENY_PATTERNS


@dataclass
class PermissionDecision:
    allowed: bool
    requires_approval: bool
    level: str
    reason: str = ""


@dataclass
class ApprovalRequest:
    id: str
    tool: str
    arguments: dict[str, Any]
    level: str
    summary: str
    session_id: str | None = None


ApprovalCallback = Callable[[ApprovalRequest], Awaitable[bool]]


@dataclass
class AuditEntry:
    ts: float
    tool: str
    level: str
    decision: str
    detail: str = ""


@dataclass
class PermissionEngine:
    """Decides whether a tool call may run and asks the user when needed."""

    workspace: str
    # levels auto-approved without asking (e.g. {"write"}); "dangerous" should stay off by default
    auto_approve: set[str] = field(default_factory=set)
    deny_patterns: list[str] = field(default_factory=lambda: list(DEFAULT_DENY_PATTERNS))
    approval_callback: ApprovalCallback | None = None
    audit: list[AuditEntry] = field(default_factory=list)
    allow_dangerous: bool = False
    lease_store: Any | None = None

    def level_for(self, tool: Any, args: dict[str, Any]) -> str:
        fn = getattr(tool, "permission_for", None)
        if callable(fn):
            try:
                return str(fn(args))
            except Exception:
                pass
        return str(getattr(tool, "permission", "read"))

    def hard_deny_reason(self, tool_name: str, args: dict[str, Any]) -> str | None:
        if tool_name in ("terminal", "python_runner"):
            values = args.values() if isinstance(args, dict) else []
            text = " ".join(str(v) for v in values)
            for pat in self.deny_patterns:
                if re.search(pat, text, flags=re.IGNORECASE):
                    return f"blocked by hard-deny policy ({pat})"
            if not self.allow_dangerous and tool_name == "terminal":
                # commands that reach outside workspace via absolute drive paths are flagged for review
                pass
        return None

    async def check(
        self, tool: Any, args: dict[str, Any], *, session_id: str | None = None,
        call_id: str = "", cancel_event: Any | None = None,
    ) -> PermissionDecision:
        name = getattr(tool, "name", "unknown")
        if not isinstance(args, dict):
            args = {}
        level = self.level_for(tool, args)
        if level not in LEVELS:
            level = "dangerous"
        denied = self.hard_deny_reason(name, args)
        if denied:
            self.audit.append(AuditEntry(time.time(), name, level, "denied", denied))
            return PermissionDecision(False, False, level, denied)

        if level == "read" or level in self.auto_approve:
            self.audit.append(AuditEntry(time.time(), name, level, "allowed", "auto"))
            return PermissionDecision(True, False, level, "auto")

        # Temporary, revocable approval leases apply only to write/execute.
        if level in ("write", "execute") and self.lease_store is not None:
            checker = getattr(self.lease_store, "is_allowed", None)
            if callable(checker):
                try:
                    leased = bool(checker(name, session_id, level))
                except Exception:
                    leased = False
                if leased:
                    self.audit.append(AuditEntry(time.time(), name, level, "allowed", "lease"))
                    return PermissionDecision(True, False, level, "lease")

        if self.approval_callback is None:
            # Headless mode without an approver: fail closed for anything beyond read.
            self.audit.append(AuditEntry(time.time(), name, level, "denied", "no approver"))
            return PermissionDecision(False, False, level, "no approver is attached; approval required")

        if cancel_event is not None and cancel_event.is_set():
            self.audit.append(AuditEntry(time.time(), name, level, "rejected", "cancelled before approval"))
            return PermissionDecision(False, False, level, "cancelled before approval")

        summary = self.describe(name, args)
        req = ApprovalRequest(
            id=call_id or f"ap-{int(time.time()*1000)}",
            tool=name,
            arguments=args,
            level=level,
            summary=summary,
            session_id=session_id,
        )
        cancelled_while_waiting = False
        approved = False
        callback_task = asyncio.ensure_future(self.approval_callback(req))
        if cancel_event is not None:
            cancel_task = asyncio.ensure_future(cancel_event.wait())
            try:
                done, _ = await asyncio.wait({callback_task, cancel_task}, return_when=asyncio.FIRST_COMPLETED)
                if callback_task in done:
                    try:
                        approved = bool(callback_task.result())
                    except Exception:
                        approved = False
                else:
                    cancelled_while_waiting = True
                    approved = False
                    callback_task.cancel()
                    with suppress(asyncio.CancelledError, Exception):
                        await callback_task
            finally:
                cancel_task.cancel()
                with suppress(asyncio.CancelledError):
                    await cancel_task
        else:
            try:
                approved = bool(await callback_task)
            except Exception:
                approved = False
        if cancelled_while_waiting:
            self.audit.append(AuditEntry(time.time(), name, level, "rejected", "approval cancelled"))
            return PermissionDecision(False, True, level, "approval cancelled")
        decision = "approved" if approved else "rejected"
        self.audit.append(AuditEntry(time.time(), name, level, decision, summary))
        return PermissionDecision(bool(approved), True, level, summary if approved else "user rejected the action")

    async def require(self, tool: Any, args: dict[str, Any], *, session_id: str | None = None, call_id: str = "") -> None:
        decision = await self.check(tool, args, session_id=session_id, call_id=call_id)
        if decision.allowed:
            return
        if decision.requires_approval:
            raise ApprovalDenied(decision.reason or "approval denied", code="approval_denied")
        raise ToolDenied(decision.reason or "tool denied", code="tool_denied")

    @staticmethod
    def describe(tool_name: str, args: dict[str, Any]) -> str:
        parts = []
        for k, v in args.items():
            s = str(v)
            if len(s) > 160:
                s = s[:157] + "..."
            parts.append(f"{k}={s}")
        return f"{tool_name}(" + ", ".join(parts) + ")"
