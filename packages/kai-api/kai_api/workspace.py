"""Workspace services: bot threads (live state) and multi-bot rooms."""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections import defaultdict, deque
from typing import Any, AsyncIterator

from kai_memory.store import RoomRevisionConflict

THREAD_STATE_EVENTS = {
    "start": "running", "status": "running", "token": "running", "tool_call": "running",
    "tool_result": "running", "usage": "running", "steer": "running", "cache_plan": "running",
    "approval_required": "needs", "needs_input": "needs", "clarification": "needs",
    "error": "failed",
}
MAX_ROOM_MEMBERS = 20
MAX_ROOM_MESSAGE_CHARS = 4000
ROOM_RATE_LIMIT = 20
ROOM_RATE_WINDOW = 60.0
_MENTION_RE = re.compile(r"@([A-Za-z0-9][A-Za-z0-9._-]{0,80})")


class WorkspaceError(ValueError):
    pass


class WorkspaceNotFound(LookupError):
    pass


class WorkspaceRateLimited(RuntimeError):
    pass


class WorkspaceService:
    def __init__(self, container: Any) -> None:
        self.container = container
        self.memory = container.memory
        self._room_rate: dict[int, deque[float]] = defaultdict(deque)

    # ------------------------------------------------------------ threads
    def _profile(self, bot_id: str) -> Any:
        try:
            return self.container.bots.get_bot(bot_id)
        except Exception:
            raise WorkspaceNotFound(f"bot '{bot_id}' not found") from None

    def list_threads(self, bot_id: str, *, include_archived: bool = True) -> list[dict[str, Any]]:
        profile = self._profile(bot_id)
        return self.memory.list_threads(profile.id, include_archived=include_archived)

    def create_thread(self, bot_id: str, *, title: str | None = None, session_id: str | None = None,
                      parent_thread_id: int | None = None, state: str | None = None,
                      meta: dict[str, Any] | None = None) -> dict[str, Any]:
        profile = self._profile(bot_id)
        sid = str(session_id or "").strip() or f"thread-{uuid.uuid4().hex[:12]}"
        if len(sid) > 120 or any(ord(c) < 32 for c in sid):
            raise WorkspaceError("invalid session_id")
        if parent_thread_id is not None:
            parent = self.memory.get_thread(int(parent_thread_id))
            if parent is None:
                raise WorkspaceNotFound("parent thread not found")
        safe_title = str(title or "موضوع جديد · New thread").strip()[:200] or "New thread"
        try:
            return self.memory.create_thread(
                profile.id, safe_title, sid, parent_thread_id=parent_thread_id,
                state=state or "done", meta=meta or {},
            )
        except Exception as exc:
            raise WorkspaceError(str(exc) or "invalid thread") from None

    def get_thread(self, thread_id: int) -> dict[str, Any]:
        thread = self.memory.get_thread(int(thread_id))
        if thread is None:
            raise WorkspaceNotFound("thread not found")
        return thread

    def thread_detail(self, thread_id: int) -> dict[str, Any]:
        thread = self.get_thread(thread_id)
        sid = thread["session_id"]
        msgs = []
        try:
            msgs = [m.to_dict() for m in self.memory.get_messages(sid)][-100:]
        except Exception:
            msgs = []
        receipts = []
        if hasattr(self.memory, "list_turn_receipts"):
            try:
                receipts = self.memory.list_turn_receipts(sid, limit=20)
            except Exception:
                receipts = []
        return {"thread": thread, "messages": msgs, "receipts": receipts}

    def update_thread(self, thread_id: int, patch: dict[str, Any]) -> dict[str, Any]:
        thread = self.get_thread(thread_id)
        fields: dict[str, Any] = {}
        if "title" in patch and patch["title"] is not None:
            if not isinstance(patch["title"], str):
                raise WorkspaceError("title must be a string")
            fields["title"] = patch["title"].strip()[:200] or thread["title"]
        if "state" in patch and patch["state"] is not None:
            st = str(patch["state"]).strip().lower()
            if st not in self.memory.THREAD_STATES:
                raise WorkspaceError("invalid thread state")
            fields["state"] = st
        if "archived" in patch and patch["archived"] is not None:
            if not isinstance(patch["archived"], bool):
                raise WorkspaceError("archived must be a boolean")
            fields["archived"] = patch["archived"]
        if "meta" in patch and patch["meta"] is not None:
            if not isinstance(patch["meta"], dict):
                raise WorkspaceError("meta must be an object")
            fields["meta"] = {**thread.get("meta", {}), **patch["meta"]}
        if "bot_id" in patch and patch["bot_id"] is not None:
            profile = self._profile(str(patch["bot_id"]))
            fields["bot_id"] = profile.id
        try:
            updated = self.memory.update_thread(int(thread_id), **fields)
        except Exception as exc:
            raise WorkspaceError(str(exc) or "invalid thread update") from None
        if updated is None:
            raise WorkspaceNotFound("thread not found")
        return updated

    def archive_thread(self, thread_id: int) -> dict[str, Any]:
        self.get_thread(thread_id)
        updated = self.memory.archive_thread(int(thread_id))
        if updated is None:
            raise WorkspaceNotFound("thread not found")
        return updated

    def observe_thread_event(self, thread_id: int, event: Any, *, had_error: bool = False) -> dict[str, Any] | None:
        """Apply an AgentLoop/approval event to the thread state; never unarchives."""
        thread = self.memory.get_thread(int(thread_id))
        if thread is None or thread.get("archived"):
            return thread
        kind = str((event.get("type") if isinstance(event, dict) else "") or "")
        if kind == "done":
            content = str((event or {}).get("content") or "") if isinstance(event, dict) else ""
            state = "failed" if had_error else "done"
            try:
                return self.memory.update_thread(int(thread_id), state=state, touch=True)
            except Exception:
                return thread
        state = THREAD_STATE_EVENTS.get(kind)
        if state is None:
            return thread
        try:
            return self.memory.update_thread(int(thread_id), state=state, touch=True)
        except Exception:
            return thread

    def observe_session_event(self, session_id: str, event: Any, *, had_error: bool = False) -> None:
        try:
            thread = self.memory.get_thread_by_session(session_id)
            if thread is not None:
                self.observe_thread_event(thread["id"], event, had_error=had_error)
        except Exception:
            pass

    async def send_thread_message(self, thread_id: int, text: str, *, model: str | None = None,
                                  agent_mode: bool = True, approve_tools: bool = False) -> dict[str, Any]:
        thread = self.get_thread(thread_id)
        if thread.get("archived"):
            raise WorkspaceError("thread is archived; unarchive before sending")
        clean = str(text or "").strip()
        if not clean:
            raise WorkspaceError("text is required")
        if len(clean) > 8000:
            raise WorkspaceError("message is too long (max 8000 characters)")
        sid = thread["session_id"]
        self.memory.update_thread(int(thread_id), state="running", touch=True)
        had_error = False
        content = ""
        events: list[dict[str, Any]] = []
        approval_state = {"needed": False}

        async def approval_cb(req: Any) -> bool:
            approval_state["needed"] = True
            self.observe_thread_event(int(thread_id), {"type": "approval_required"})
            return bool(approve_tools)

        try:
            async for ev in self.container.run_chat(
                sid, clean, approval_callback=approval_cb, model=model, agent_mode=agent_mode,
            ):
                kind = ev.get("type")
                if kind in ("tool_call", "tool_result", "error", "cache_plan", "steer", "evidence"):
                    events.append(ev)
                if kind == "error":
                    had_error = True
                elif kind == "done":
                    content = str(ev.get("content") or content)
                if kind != "done":
                    self.observe_thread_event(int(thread_id), ev, had_error=had_error)
        except Exception as exc:
            had_error = True
            content = ""
            self.memory.update_thread(int(thread_id), state="failed", touch=True)
            events.append({"type": "error", "message": f"{type(exc).__name__}"})
        final = self.memory.update_thread(
            int(thread_id), state=("failed" if had_error else "done"), touch=True,
        ) or self.get_thread(thread_id)
        return {"thread": final, "content": content, "events": events,
                "approval_requested": approval_state["needed"]}

    # ------------------------------------------------------------ rooms
    def _room(self, room_id: int) -> dict[str, Any]:
        room = self.memory.get_room(int(room_id))
        if room is None:
            raise WorkspaceNotFound("room not found")
        return room

    def _resolve_bot(self, bot_id: str) -> Any:
        try:
            return self.container.bots.get_bot(bot_id)
        except Exception:
            raise WorkspaceError(f"bot '{bot_id}' not found") from None

    def list_rooms(self) -> list[dict[str, Any]]:
        return self.memory.list_rooms()

    def create_room(self, title: str, member_ids: list[str] | None = None) -> dict[str, Any]:
        if not isinstance(title, str) or not title.strip():
            raise WorkspaceError("title is required")
        if len(title.strip()) > 200:
            raise WorkspaceError("title is too long (max 200)")
        members: list[str] = []
        for raw in member_ids or []:
            if not isinstance(raw, str) or not raw.strip():
                raise WorkspaceError("member_ids must be bot ids")
            bid = self._resolve_bot(raw.strip()).id
            if bid not in members:
                members.append(bid)
        if len(members) > MAX_ROOM_MEMBERS:
            raise WorkspaceError(f"too many members (max {MAX_ROOM_MEMBERS})")
        try:
            return self.memory.create_room(title.strip(), members)
        except Exception as exc:
            raise WorkspaceError(str(exc) or "invalid room") from None

    def get_room(self, room_id: int) -> dict[str, Any]:
        room = self._room(room_id)
        room["memory"] = self.memory.list_room_memory(room_id)
        room["messages"] = self.memory.list_room_messages(room_id, limit=100)
        return room

    def update_room(self, room_id: int, patch: dict[str, Any]) -> dict[str, Any]:
        self._room(room_id)
        title = patch.get("title") if isinstance(patch, dict) else None
        if title is not None and not isinstance(title, str):
            raise WorkspaceError("title must be a string")
        rev = patch.get("revision") if isinstance(patch, dict) else None
        if rev is not None and (isinstance(rev, bool) or not isinstance(rev, int)):
            raise WorkspaceError("revision must be an integer")
        try:
            return self.memory.update_room(room_id, title=title, expected_revision=rev)
        except RoomRevisionConflict:
            raise
        except Exception as exc:
            raise WorkspaceError(str(exc) or "invalid room update") from None

    def add_member(self, room_id: int, bot_id: str, *, revision: int | None = None,
                   role: str = "member") -> dict[str, Any]:
        self._room(room_id)
        profile = self._resolve_bot(bot_id)
        if revision is not None and (isinstance(revision, bool) or not isinstance(revision, int)):
            raise WorkspaceError("revision must be an integer")
        try:
            return self.memory.add_room_member(room_id, profile.id, role=role, expected_revision=revision)
        except RoomRevisionConflict:
            raise
        except Exception as exc:
            raise WorkspaceError(str(exc) or "invalid member operation") from None

    def remove_member(self, room_id: int, bot_id: str, *, revision: int | None = None) -> dict[str, Any]:
        self._room(room_id)
        if revision is not None and (isinstance(revision, bool) or not isinstance(revision, int)):
            raise WorkspaceError("revision must be an integer")
        try:
            return self.memory.remove_room_member(room_id, bot_id, expected_revision=revision)
        except RoomRevisionConflict:
            raise
        except Exception as exc:
            raise WorkspaceError(str(exc) or "invalid member operation") from None

    def _rate_ok(self, room_id: int) -> bool:
        q = self._room_rate[int(room_id)]
        now = time.time()
        while q and now - q[0] > ROOM_RATE_WINDOW:
            q.popleft()
        if len(q) >= ROOM_RATE_LIMIT:
            return False
        q.append(now)
        return True

    def _mentioned_members(self, room: dict[str, Any], text: str) -> tuple[list[str], list[str]]:
        tokens = _MENTION_RE.findall(text or "")
        members = list(room.get("members") or [])
        matched: list[str] = []
        unmatched: list[str] = []
        for token in tokens:
            found = None
            if token in members:
                found = token
            else:
                try:
                    prof = self.container.bots.get_bot(token)
                    if prof.id in members:
                        found = prof.id
                except Exception:
                    found = None
            if found and found not in matched:
                matched.append(found)
            elif not found and token not in unmatched:
                unmatched.append(token)
        return matched, unmatched

    def _room_memory_prefix(self, room_id: int) -> str:
        items = self.memory.list_room_memory(room_id, limit=20)
        if not items:
            return ""
        lines = ["ذاكرة الغرفة المشتركة · Shared room memory:"]
        used = 0
        for item in reversed(items):
            line = f"- {item['content']}"
            if used + len(line) > 2000:
                break
            lines.append(line)
            used += len(line)
        return "\n".join(lines)

    async def post_room_message(self, room_id: int, text: str, *, sender_type: str = "user",
                                sender_id: str = "user") -> dict[str, Any]:
        room = self._room(room_id)
        clean = str(text or "").strip()
        if not clean:
            raise WorkspaceError("text is required")
        if len(clean) > MAX_ROOM_MESSAGE_CHARS:
            raise WorkspaceError(f"message is too long (max {MAX_ROOM_MESSAGE_CHARS} characters)")
        if not self._rate_ok(room_id):
            raise WorkspaceRateLimited("room rate limit exceeded")
        mentioned, unmatched = self._mentioned_members(room, clean)
        try:
            user_msg = self.memory.add_room_message(room_id, sender_type, sender_id, clean, mentioned)
        except Exception as exc:
            raise WorkspaceError(str(exc) or "invalid message") from None
        replies: list[dict[str, Any]] = []
        memory_prefix = self._room_memory_prefix(room_id)
        for bot_id in mentioned:
            try:
                profile = self.container.bots.get_bot(bot_id)
            except Exception:
                continue
            prompt = (memory_prefix + "\n\n" if memory_prefix else "") + f"[غرفة #{room_id}] {clean}"
            content = ""
            errors: list[str] = []
            try:
                async for ev in self.container.run_chat(
                    f"room-{room_id}-{bot_id}", prompt,
                    bot_id=profile.id, channel="room", chat_id=str(room_id),
                ):
                    if ev.get("type") == "done":
                        content = str(ev.get("content") or content)
                    elif ev.get("type") == "error":
                        errors.append(str(ev.get("message") or ev.get("code") or "error"))
            except Exception as exc:
                errors.append(type(exc).__name__)
            if errors and not content:
                content = "تعذر إكمال رد الغرفة · Room reply failed"
            try:
                reply = self.memory.add_room_message(room_id, "bot", profile.id, content or "(no reply)", [])
            except Exception:
                reply = {}
            replies.append(reply)
        return {"message": user_msg, "replies": replies, "mentioned": mentioned, "unmatched_mentions": unmatched,
                "room": self.memory.get_room(room_id)}

    async def stream_room_events(self, room_id: int, *, once: bool = False,
                                 timeout: float = 30.0) -> AsyncIterator[str]:
        room = self._room(room_id)
        last_id = 0
        recent = self.memory.list_room_messages(room_id, limit=100)
        if recent:
            last_id = int(recent[-1]["id"])
        if once:
            payload = {"room": self.memory.get_room(room_id), "messages": recent}
            yield "event: snapshot\ndata: " + json.dumps(payload, ensure_ascii=False) + "\n\n"
            return
        yield "event: ready\ndata: " + json.dumps({"room": self.memory.get_room(room_id)}, ensure_ascii=False) + "\n\n"
        deadline = time.monotonic() + max(0.1, min(float(timeout or 30.0), 60.0))
        heartbeat = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            new_msgs = self.memory.list_room_messages(room_id, limit=100, after_id=last_id)
            if new_msgs:
                for m in new_msgs:
                    last_id = int(m["id"])
                    yield "event: message\ndata: " + json.dumps(m, ensure_ascii=False) + "\n\n"
                heartbeat = time.monotonic() + 15.0
                continue
            if time.monotonic() >= heartbeat:
                yield ": ping\n\n"
                heartbeat = time.monotonic() + 15.0
            await asyncio.sleep(0.25)
        yield "event: end\ndata: {}\n\n"

    def add_room_memory(self, room_id: int, content: str, *, kind: str = "fact", tags: str = "",
                        created_by: str = "user") -> dict[str, Any]:
        self._room(room_id)
        try:
            return self.memory.add_room_memory(room_id, content, kind=kind, tags=tags, created_by=created_by)
        except KeyError:
            raise WorkspaceNotFound("room not found") from None
        except Exception as exc:
            raise WorkspaceError(str(exc) or "invalid room memory") from None

    def delete_room_memory(self, room_id: int, memory_id: int) -> bool:
        self._room(room_id)
        return self.memory.delete_room_memory(room_id, memory_id)


__all__ = ["WorkspaceService", "WorkspaceError", "WorkspaceNotFound", "WorkspaceRateLimited",
           "RoomRevisionConflict", "MAX_ROOM_MEMBERS", "MAX_ROOM_MESSAGE_CHARS"]
