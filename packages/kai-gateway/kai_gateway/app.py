"""KAI Gateway: FastAPI REST + WebSocket surface for the engine."""
from __future__ import annotations

import asyncio
import base64
import hmac
import json
import os
import re
import time
import uuid
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

KAI_VERSION = "0.1.0"


def _public_preview(p: dict[str, Any]) -> dict[str, Any]:
    import re as _re
    filename = str(p.get("filename") or "")
    if not _re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$", filename) or ".." in filename:
        filename = ""
    return {
        "id": p.get("id"), "url": str(p.get("url") or ""), "title": str(p.get("title") or ""),
        "kind": "screenshot", "created_at": float(p.get("created_at") or 0.0),
        "filename": filename,
    }
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


class NewSessionBody(BaseModel):
    title: str | None = None
    bot_id: str | None = None


class RenameBody(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class ChatBody(BaseModel):
    session_id: str | None = None
    text: str = Field(min_length=1)
    agent_mode: bool = True
    model: str | None = None
    skill_names: list[str] | None = None
    bot_id: str | None = None
    retry: bool = False
    submission_id: str | None = None


class BotCreateBody(BaseModel):
    template_id: str | None = None
    id: str | None = None
    slug: str | None = None
    name: str | None = None
    title: str | None = None
    description: str | None = None
    avatar: str | None = None
    persona: str | None = None
    provider: str | None = None
    model: str | None = None
    skill_names: list[str] | None = None
    disabled_skills: list[str] | None = None
    allowed_tools: list[str] | None = None
    workspace_subdir: str | None = None
    language: str | None = None
    approval_policy: str | None = None
    channels: list[str] | None = None


class BotPatchBody(BaseModel):
    slug: str | None = None
    name: str | None = None
    title: str | None = None
    description: str | None = None
    avatar: str | None = None
    persona: str | None = None
    provider: str | None = None
    model: str | None = None
    skill_names: list[str] | None = None
    disabled_skills: list[str] | None = None
    allowed_tools: list[str] | None = None
    workspace_subdir: str | None = None
    language: str | None = None
    approval_policy: str | None = None
    channels: list[str] | None = None


class BotTemplateApplyBody(BaseModel):
    template_id: str = Field(min_length=1)


class ActiveModelBody(BaseModel):
    provider: str
    model: str


class ProviderBody(BaseModel):
    id: str
    kind: str = "custom"
    label: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    api_keys: list[str] | None = None
    models: list[str] | None = None
    enabled: bool | None = None
    extra: dict[str, Any] | None = None


class MemoryBody(BaseModel):
    content: str = Field(min_length=1)
    kind: str = "fact"
    tags: str = ""
    reason: str | None = None
    scope: str | None = "global"
    project_path: str = ""
    session_id: str = ""


class MemoryProposalBody(BaseModel):
    content: str = Field(min_length=1)
    kind: str = "fact"
    tags: str = ""
    scope: str = "global"
    reason: str | None = None
    project_path: str = ""
    session_id: str = ""


class MemoryReviewDecisionBody(BaseModel):
    reason: str | None = None
    reviewer: str = "user"


class MemoryRecallPreviewBody(BaseModel):
    query: str = Field(min_length=1)
    token_budget: int | None = None
    scope: str | None = None
    session_id: str | None = None


class MemoryUpdateBody(BaseModel):
    content: str | None = None
    kind: str | None = None
    tags: str | None = None


class SkillBody(BaseModel):
    name: str
    description: str
    instructions: str
    version: str = "0.1.0"
    tools: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    source: str = "local"


class SkillInstallBody(BaseModel):
    source: str = "local"
    identifier: str = Field(min_length=1)
    commit: str | None = None
    allow_branch: bool = False
    allow_dangerous: bool = False
    force: bool = False


class SkillUpdateBody(BaseModel):
    force: bool = False
    allow_dangerous: bool = False


class ConnectionUpdateBody(BaseModel):
    token: str | None = None
    allowed_users: list[int] | None = None
    allowed_chats: list[int] | None = None
    enabled: bool | None = None
    poll_timeout: float | None = None
    approval_timeout: float | None = None


class ConnectionTestBody(BaseModel):
    token: str | None = None


class ConnectionAllowBody(BaseModel):
    user_id: int | None = None
    chat_id: int | None = None


class ChannelSendBody(BaseModel):
    to: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=12000)


class TelegramBotCreateBody(BaseModel):
    id: str | None = None
    name: str | None = None
    token: Any = None
    allowed_users: list[int] | None = None
    allowed_chats: list[int] | None = None
    enabled: bool | None = False
    poll_timeout: float | None = None
    approval_timeout: float | None = None
    bot_profile_id: str | None = None
    bot_id: str | None = None
    bot_profile: str | None = None
    session_prefix: str | None = None
    session: str | None = None


class TelegramBotUpdateBody(BaseModel):
    name: str | None = None
    token: Any = None
    allowed_users: list[int] | None = None
    allowed_chats: list[int] | None = None
    enabled: bool | None = None
    poll_timeout: float | None = None
    approval_timeout: float | None = None
    bot_profile_id: str | None = None
    bot_id: str | None = None
    bot_profile: str | None = None
    session_prefix: str | None = None
    session: str | None = None


class TelegramBotTestBody(BaseModel):
    token: Any = None


class RoutePreviewBody(BaseModel):
    text: str = Field(min_length=1)


class PlanCreateBody(BaseModel):
    goal: Any = None
    nodes: Any = None
    max_parallel: Any = 2


class GoalCreateBody(BaseModel):
    goal: Any = None
    done_criteria: Any = None
    max_rounds: Any = None
    max_seconds: Any = None
    max_tokens: Any = None


class McpServerBody(BaseModel):
    name: Any = None
    transport: Any = None
    command: Any = None
    args: Any = None
    env: Any = None
    url: Any = None
    headers: Any = None
    enabled: Any = None
    timeout: Any = None


class TaskBody(BaseModel):
    name: str = "Task"
    prompt: str = Field(min_length=1)
    schedule_type: str
    schedule_expr: str = ""
    notify: bool = True
    webhook_enabled: bool = False
    webhook: bool | None = None
    delivery_channel: str | None = None
    delivery_target: str | None = None
    missed_policy: str | None = None
    missed_grace_seconds: int | None = None
    delivery_max_attempts: int | None = None
    delivery_retry_backoff: float | None = None


class TaskUpdateBody(BaseModel):
    name: str | None = None
    prompt: str | None = None
    schedule_type: str | None = None
    schedule_expr: str | None = None
    notify: bool | None = None
    webhook_enabled: bool | None = None
    webhook: bool | None = None
    delivery_channel: str | None = None
    delivery_target: str | None = None
    missed_policy: str | None = None
    missed_grace_seconds: int | None = None
    delivery_max_attempts: int | None = None
    delivery_retry_backoff: float | None = None


class SettingsBody(BaseModel):
    language: str | None = None
    theme: str | None = None
    accent: str | None = None
    font_scale: str | None = None
    sidebar_density: str | None = None
    reduce_motion: bool | None = None
    auto_approve: list[str] | None = None
    allowed_roots: list[str] | None = None
    max_steps: int | None = None
    max_seconds: float | None = None
    max_tool_calls: int | None = None
    max_tokens: int | None = None
    temperature: float | None = None
    max_output_tokens: int | None = None
    max_context_tokens: int | None = None
    revoked_skills_file: str | None = None
    skills_auto_route: bool | None = None
    routing_enabled: bool | None = None
    routing_chains: dict[str, list[str]] | None = None
    memory_recall_tokens: int | None = None
    memory_embedding_model: str | None = None
    memory_hybrid_search: bool | None = None
    memory_vector_weight: float | None = None
    memory_conflict_threshold: float | None = None
    memory_embedding_base_url: str | None = None
    memory_reflect_enabled: bool | None = None
    memory_reflect_days: int | None = None
    memory_reflect_limit: int | None = None
    memory_graph_enabled: bool | None = None
    memory_blocks_enabled: bool | None = None
    instincts_enabled: bool | None = None
    instincts_max_tokens: int | None = None
    http_allow_private: bool | None = None
    model_prices: Any = None
    context_compression: bool | None = None
    prompt_cache: bool | None = None
    browser_screenshots: bool | None = None
    context_compression_ratio: float | None = None
    context_keep_recent: int | None = None
    model_fallback: Any = None
    subagent_profiles: Any = None
    subagent_auto_resume: bool | None = None
    learning_loop_enabled: bool | None = None
    memory_nudges: bool | None = None
    memory_nudge_interval: int | None = None
    session_summaries: bool | None = None
    user_profile_provider: Any = None
    terminal_backend: str | None = None
    terminal_backends: Any = None
    media_providers: Any = None
    computer_use: Any = None
    cloud_browser: Any = None


class ApprovalLeaseBody(BaseModel):
    tool: str | None = None
    session_id: str | None = None
    level: str = "write"
    ttl_seconds: Any = 300
    ttl: Any = None
    duration_seconds: Any = None
    reason: str = ""


class PluginActionBody(BaseModel):
    pass


class ImportPreviewBody(BaseModel):
    source: str


class ImportApplyBody(BaseModel):
    source: str
    confirm: Any = False
    overwrite: Any = False


class ThreadCreateBody(BaseModel):
    title: str | None = None
    session_id: str | None = None
    parent_thread_id: int | None = None
    state: str | None = None
    meta: dict[str, Any] | None = None


class ThreadPatchBody(BaseModel):
    title: str | None = None
    state: str | None = None
    archived: bool | None = None
    meta: dict[str, Any] | None = None
    bot_id: str | None = None


class ThreadMessageBody(BaseModel):
    text: str
    model: str | None = None
    agent_mode: bool = True
    approve_tools: bool = False


class RoomCreateBody(BaseModel):
    title: str
    member_ids: list[str] | None = None


class RoomPatchBody(BaseModel):
    title: str | None = None
    revision: int | None = None


class RoomMemberBody(BaseModel):
    bot_id: str
    revision: int | None = None
    role: str = "member"


class RoomMessageBody(BaseModel):
    text: str
    sender_type: str = "user"
    sender_id: str = "user"


class RoomMemoryBody(BaseModel):
    content: str
    kind: str = "fact"
    tags: str = ""
    created_by: str = "user"
    confirm: Any = False


class TerminalCreateBody(BaseModel):
    device: str = "local"
    folder: str | None = None
    command: str | None = None
    cols: int = 100
    rows: int = 30
    title: str | None = None


class TerminalInputBody(BaseModel):
    data: str


class TerminalResizeBody(BaseModel):
    cols: int
    rows: int


class RpcTurnBody(BaseModel):
    script: str = Field(min_length=1, max_length=200)
    arguments: dict[str, Any] | None = None
    allow_execute: bool = False
    allowed_tools: list[str] | None = None


class NLTextBody(BaseModel):
    text: str = Field(min_length=1)


class NLConfirmBody(BaseModel):
    preview_id: str = Field(min_length=1)


class TrajectoryExportBody(BaseModel):
    compress: bool = False
    session_id: str | None = None
    include_subagents: bool = True


class ProviderKeysBody(BaseModel):
    key: str | None = None
    api_key: str | None = None
    keys: list[str] | None = None
    api_keys: list[str] | None = None


class PairingIssueBody(BaseModel):
    user_id: Any
    chat_id: Any = None
    ttl_seconds: Any = 600


class PairingRedeemBody(BaseModel):
    code: str
    user_id: Any
    chat_id: Any = None


def _default_web_dist() -> Path:
    env = os.environ.get("KAI_WEB_DIST")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[3] / "apps" / "web" / "dist"


def create_app(container: Any, *, token: str | None = None, web_dist: str | Path | None = None,
               allowed_origins: list[str] | None = None) -> FastAPI:
    token = token if token is not None else os.environ.get("KAI_TOKEN") or None
    dist = Path(web_dist) if web_dist else _default_web_dist()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await container.startup()
        yield
        await container.shutdown()

    app = FastAPI(title="KAI Gateway", version=KAI_VERSION, lifespan=lifespan)
    app.state.container = container
    app.state.token = token

    origins = allowed_origins or [
        "http://localhost:5173", "http://127.0.0.1:5173",
        "tauri://localhost", "http://tauri.localhost", "https://tauri.localhost",
    ]
    app.add_middleware(
        CORSMiddleware, allow_origins=origins, allow_credentials=True,
        allow_methods=["*"], allow_headers=["*"],
    )

    def check_token(value: str | None) -> bool:
        if not token:
            return True
        return bool(value) and hmac.compare_digest(str(value), str(token))

    def origin_allowed(origin: str | None) -> bool:
        """Allow same-machine browser origins, Tauri shells and configured origins.

        Web pages from other origins must not open a local WebSocket: browsers do
        not apply CORS to WebSockets, and approval prompts travel over this socket
        (cross-site WebSocket hijacking). Non-browser clients send no Origin.
        """
        if not origin:
            return True
        o = origin.strip().lower().rstrip("/")
        if o in {str(x).strip().lower().rstrip("/") for x in origins}:
            return True
        parsed = urlparse(o)
        if parsed.scheme == "tauri":
            return parsed.netloc == "localhost"
        return parsed.scheme in ("http", "https") and parsed.hostname in (
            "localhost", "127.0.0.1", "::1", "tauri.localhost",
        )

    def require_auth(request: Request) -> None:
        if not token:
            return
        header = request.headers.get("authorization") or ""
        val = header[7:].strip() if header.lower().startswith("bearer ") else request.query_params.get("token")
        if not check_token(val):
            raise HTTPException(status_code=401, detail="unauthorized")

    auth = [Depends(require_auth)]

    from kai_scheduler.webhooks import (
        WEBHOOK_RATE_LIMIT, WEBHOOK_TOKEN_MIN_LENGTH, WebhookRateLimiter,
        compare_webhook_hash, generate_webhook_token, hash_webhook_token, webhook_last4,
    )

    webhook_limiter = WebhookRateLimiter()
    MAX_WEBHOOK_BODY_BYTES = 64 * 1024
    MAX_WEBHOOK_MESSAGE_CHARS = 4000

    def _issue_task_webhook(task: Any) -> tuple[Any, str]:
        token = generate_webhook_token()
        updated = container.scheduler_store.set_webhook_token(
            task.id, hash_webhook_token(token), webhook_last4(token), enabled=True,
        )
        return updated or task, token

    def _webhook_reply(task: Any, token: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"task": task.to_dict()}
        if token:
            body["webhook_token"] = token
            body["webhook_url"] = f"/api/webhooks/{token}"
        return body

    def _safe_webhook_run(record: dict[str, Any], token: str) -> dict[str, Any]:
        out: dict[str, Any] = {}
        try:
            from kai_memory import redact_secrets
        except Exception:  # pragma: no cover
            def redact_secrets(value: str) -> str:
                return value
        for key in ("id", "task_id", "task_name", "status", "output", "error", "started_at", "finished_at"):
            value = record.get(key)
            if isinstance(value, str):
                if token:
                    value = value.replace(token, "[REDACTED]")
                value = redact_secrets(value)
                if len(value) > 20000:
                    value = value[:20000]
            out[key] = value
        return out

    # ---------------- health / system ----------------
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "name": "KAI", "version": KAI_VERSION}

    @app.get("/api/system", dependencies=auth)
    def system() -> dict[str, Any]:
        return container.system_info()

    # ---------------- sessions ----------------
    def _bot_error(exc: Exception) -> HTTPException:
        status = 400
        message = "invalid bot operation"
        try:
            from kai_bots import (
                BotAccessDenied, BotConflictError, BotError, BotNotFoundError,
                BotValidationError, BotWorkspaceError,
            )
            if isinstance(exc, BotError):
                message = getattr(exc, "message", None) or str(exc) or "invalid bot operation"
                if isinstance(exc, BotNotFoundError):
                    status = 404
                elif isinstance(exc, BotAccessDenied):
                    status = 403
                elif isinstance(exc, BotConflictError):
                    status = 409
                elif isinstance(exc, (BotValidationError, BotWorkspaceError)):
                    status = 400
                else:
                    status = 400
        except Exception:
            message = "invalid bot operation"
        return HTTPException(status_code=status, detail=message)

    @app.get("/api/sessions", dependencies=auth)
    def list_sessions(bot_id: str | None = None) -> dict[str, Any]:
        try:
            return {"sessions": container.bots.list_sessions(bot_id=bot_id)}
        except Exception as exc:
            raise _bot_error(exc)

    @app.post("/api/sessions", dependencies=auth)
    def create_session(body: NewSessionBody) -> dict[str, Any]:
        try:
            session = container.bots.create_session(body.title, bot_id=body.bot_id)
        except Exception as exc:
            raise _bot_error(exc)
        return {"session": session}

    @app.get("/api/sessions/{session_id}", dependencies=auth)
    def get_session(session_id: str) -> dict[str, Any]:
        session = container.bots.get_session(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="session not found")
        if hasattr(container.memory, "get_messages_with_ids"):
            rows = container.memory.get_messages_with_ids(session_id)
        else:
            rows = [(None, m) for m in container.memory.get_messages(session_id)]
        evidence_runs = (
            container.memory.list_session_evidence(session_id)
            if hasattr(container.memory, "list_session_evidence") else []
        )
        by_message: dict[int, dict[str, Any]] = {}
        for run in evidence_runs:
            mid = run.get("message_id")
            if isinstance(mid, int):
                by_message[mid] = run
        messages: list[dict[str, Any]] = []
        for mid, msg in rows:
            item = msg.to_dict()
            evidence_run = by_message.get(mid) if isinstance(mid, int) else None
            if evidence_run is not None:
                item["evidence_status"] = evidence_run.get("status")
                item["evidence"] = list(evidence_run.get("entries") or [])
            messages.append(item)
        latest = evidence_runs[-1] if evidence_runs else None
        session_view = dict(session)
        session_view["evidence_status"] = latest.get("status") if latest else None
        session_view["evidence"] = list(latest.get("entries") or []) if latest else []
        receipts = container.memory.list_turn_receipts(session_id, limit=50) if hasattr(container.memory, "list_turn_receipts") else []
        previews = container.memory.list_session_previews(session_id, limit=100) if hasattr(container.memory, "list_session_previews") else []
        return {
            "session": session_view,
            "messages": messages,
            "evidence_status": latest.get("status") if latest else None,
            "evidence": list(latest.get("entries") or []) if latest else [],
            "evidence_runs": evidence_runs,
            "receipts": receipts,
            "previews": [_public_preview(p) for p in previews],
        }

    @app.get("/api/sessions/{session_id}/receipts", dependencies=auth)
    def session_receipts(session_id: str, limit: int = 50) -> dict[str, Any]:
        if not container.memory.get_session(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        rows = container.memory.list_turn_receipts(session_id, limit=max(1, min(limit, 200)))
        return {"receipts": rows}

    @app.get("/api/sessions/{session_id}/previews", dependencies=auth)
    def session_previews(session_id: str) -> dict[str, Any]:
        if not container.memory.get_session(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        rows = container.memory.list_session_previews(session_id, limit=100)
        return {"previews": [_public_preview(p) for p in rows]}

    @app.post("/api/sessions/{session_id}/retry", dependencies=auth)
    async def retry_session(session_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        if not container.memory.get_session(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        text = ""
        if isinstance(body, dict) and isinstance(body.get("text"), str) and body["text"].strip():
            text = body["text"].strip()
        if not text:
            latest = container.memory.latest_turn_receipt(session_id) if hasattr(container.memory, "latest_turn_receipt") else None
            if latest and str(latest.get("user_text") or "").strip():
                text = str(latest["user_text"]).strip()
        if not text:
            try:
                msgs = list(container.memory.get_messages(session_id) or [])
                for msg in reversed(msgs):
                    if str(getattr(msg, "role", "")) == "user" and str(getattr(msg, "content", "") or "").strip():
                        text = str(getattr(msg, "content")).strip()
                        break
            except Exception:
                pass
        if not text:
            raise HTTPException(status_code=400, detail="no previous user message to retry")
        try:
            return await container.chat_once(session_id, text, retry=True,
                                             model=(body.get("model") if isinstance(body, dict) else None))
        except Exception as exc:
            raise _bot_error(exc)

    @app.patch("/api/sessions/{session_id}", dependencies=auth)
    def rename_session(session_id: str, body: RenameBody) -> dict[str, Any]:
        if not container.memory.get_session(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        container.memory.rename_session(session_id, body.title)
        return {"session": container.bots.get_session(session_id)}

    @app.delete("/api/sessions/{session_id}", dependencies=auth)
    def delete_session(session_id: str) -> dict[str, Any]:
        return {"deleted": container.bots.delete_session(session_id)}

    @app.get("/api/sessions/{session_id}/export", dependencies=auth)
    def export_session_endpoint(session_id: str, format: str = "markdown"):
        fmt = (format or "markdown").strip().lower()
        if fmt == "md":
            fmt = "markdown"
        if fmt not in ("markdown", "json"):
            raise HTTPException(status_code=400, detail="format must be markdown or json")
        try:
            exported = container.memory.export_session(session_id, fmt)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if exported is None:
            raise HTTPException(status_code=404, detail="session not found")
        safe_id = re.sub(r"[^A-Za-z0-9._-]", "_", str(session_id)) or "session"
        if fmt == "json":
            content = json.dumps(exported, ensure_ascii=False, indent=2)
            media_type = "application/json"
            filename = f"kai-{safe_id}.json"
        else:
            content = str(exported)
            media_type = "text/markdown"
            filename = f"kai-{safe_id}.md"
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    MAX_SESSION_IMPORT_BYTES = 5 * 1024 * 1024

    @app.post("/api/sessions/import", dependencies=auth)
    async def import_session_endpoint(request: Request) -> dict[str, Any]:
        raw_len = request.headers.get("content-length")
        if raw_len:
            try:
                if int(raw_len) > MAX_SESSION_IMPORT_BYTES:
                    raise HTTPException(status_code=400, detail="import payload too large (max 5 MB)")
            except ValueError:
                pass
        raw = await request.body()
        if len(raw) > MAX_SESSION_IMPORT_BYTES:
            raise HTTPException(status_code=400, detail="import payload too large (max 5 MB)")
        if not raw.strip():
            raise HTTPException(status_code=400, detail="invalid JSON payload")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            raise HTTPException(status_code=400, detail="invalid JSON payload")
        try:
            result = container.memory.import_session(payload, source="import")
        except ValueError as exc:
            message = getattr(exc, "message", None) or str(exc) or "invalid import payload"
            raise HTTPException(status_code=400, detail=message)
        except Exception:
            raise HTTPException(status_code=400, detail="invalid import payload")
        sid = (result.get("session") or {}).get("id")
        session = container.bots.get_session(sid) if sid and getattr(container, "bots", None) is not None else None
        return {
            "session": session or result.get("session"),
            "imported_messages": int(result.get("imported_messages") or 0),
        }

    @app.get("/api/search", dependencies=auth)
    def search(q: str = Query(min_length=1), session_id: str | None = None, limit: int = 20) -> dict[str, Any]:
        return {"results": container.memory.search_messages(q, limit=max(1, min(limit, 50)), session_id=session_id)}

    # ---------------- chat (non-streaming) ----------------
    @app.post("/api/chat", dependencies=auth)
    async def chat(body: ChatBody) -> dict[str, Any]:
        sid = body.session_id or uuid.uuid4().hex[:16]
        try:
            result = await container.chat_once(
                sid, body.text, model=body.model, agent_mode=body.agent_mode,
                skill_names=body.skill_names, bot_id=body.bot_id,
                retry=body.retry, submission_id=body.submission_id,
            )
        except Exception as exc:
            raise _bot_error(exc)
        return result

    # ---------------- task routing preview ----------------
    @app.post("/api/route/preview", dependencies=auth)
    def route_preview(body: RoutePreviewBody) -> dict[str, Any]:
        try:
            return container.preview_route(body.text)
        except Exception:
            raise HTTPException(status_code=400, detail="invalid route preview request")

    # ---------------- bots ----------------
    @app.get("/api/bots", dependencies=auth)
    def list_bots() -> dict[str, Any]:
        try:
            default_bot = container.bots.resolve_bot(None)
            return {
                "bots": [b.to_dict() for b in container.bots.list_bots()],
                "templates": container.bots.templates(),
                "default_bot_id": default_bot.id,
            }
        except Exception as exc:
            raise _bot_error(exc)

    @app.get("/api/bots/templates", dependencies=auth)
    def bot_templates() -> dict[str, Any]:
        try:
            return {"templates": container.bots.templates()}
        except Exception as exc:
            raise _bot_error(exc)

    @app.post("/api/bots", dependencies=auth)
    def create_bot(body: BotCreateBody) -> dict[str, Any]:
        try:
            data = body.model_dump(exclude_unset=True)
            bot = container.bots.create_bot(data)
        except Exception as exc:
            raise _bot_error(exc)
        return {"bot": bot.to_dict()}

    @app.get("/api/bots/{bot_id}", dependencies=auth)
    def get_bot(bot_id: str) -> dict[str, Any]:
        try:
            return {"bot": container.bots.get_bot(bot_id).to_dict()}
        except Exception as exc:
            raise _bot_error(exc)

    @app.patch("/api/bots/{bot_id}", dependencies=auth)
    def patch_bot(bot_id: str, body: BotPatchBody) -> dict[str, Any]:
        try:
            patch = body.model_dump(exclude_unset=True)
            return {"bot": container.bots.update_bot(bot_id, patch).to_dict()}
        except Exception as exc:
            raise _bot_error(exc)

    @app.delete("/api/bots/{bot_id}", dependencies=auth)
    def delete_bot(bot_id: str) -> dict[str, Any]:
        try:
            profile = container.bots.get_bot(bot_id)
            deleted = container.bots.delete_bot(profile.id)
        except Exception as exc:
            raise _bot_error(exc)
        return {"deleted": bool(deleted), "id": profile.id}

    @app.post("/api/bots/{bot_id}/templates/apply", dependencies=auth)
    def apply_bot_template(bot_id: str, body: BotTemplateApplyBody) -> dict[str, Any]:
        try:
            bot = container.bots.apply_template(bot_id, body.template_id)
        except Exception as exc:
            raise _bot_error(exc)
        return {"bot": bot.to_dict()}

    @app.get("/api/bots/{bot_id}/conversations", dependencies=auth)
    def bot_conversations(bot_id: str) -> dict[str, Any]:
        try:
            profile = container.bots.get_bot(bot_id)
            return {"conversations": container.bots.conversations(profile.id)}
        except Exception as exc:
            raise _bot_error(exc)

    # ---------------- workspace threads ----------------
    def _workspace_error(exc: Exception) -> HTTPException:
        from kai_api.workspace import WorkspaceError, WorkspaceNotFound, WorkspaceRateLimited
        from kai_memory.store import RoomRevisionConflict
        if isinstance(exc, (WorkspaceNotFound, KeyError)):
            return HTTPException(status_code=404, detail=str(exc).strip("'\"") or "not found")
        if isinstance(exc, RoomRevisionConflict):
            return HTTPException(status_code=409, detail=str(exc))
        if isinstance(exc, WorkspaceRateLimited):
            return HTTPException(status_code=429, detail=str(exc))
        if isinstance(exc, (WorkspaceError, ValueError)):
            return HTTPException(status_code=400, detail=str(exc) or "invalid workspace operation")
        return HTTPException(status_code=400, detail="workspace operation failed")

    @app.get("/api/bots/{bot_id}/threads", dependencies=auth)
    def list_bot_threads(bot_id: str, include_archived: bool = True) -> dict[str, Any]:
        try:
            return {"threads": container.workspace_service.list_threads(bot_id, include_archived=include_archived)}
        except Exception as exc:
            raise _workspace_error(exc)

    @app.post("/api/bots/{bot_id}/threads", dependencies=auth)
    def create_bot_thread(bot_id: str, body: ThreadCreateBody) -> dict[str, Any]:
        try:
            thread = container.workspace_service.create_thread(
                bot_id, title=body.title, session_id=body.session_id,
                parent_thread_id=body.parent_thread_id, state=body.state, meta=body.meta,
            )
            return {"thread": thread}
        except Exception as exc:
            raise _workspace_error(exc)

    @app.get("/api/threads/{thread_id}", dependencies=auth)
    def get_thread(thread_id: int) -> dict[str, Any]:
        try:
            return container.workspace_service.thread_detail(thread_id)
        except Exception as exc:
            raise _workspace_error(exc)

    @app.patch("/api/threads/{thread_id}", dependencies=auth)
    def patch_thread(thread_id: int, body: ThreadPatchBody) -> dict[str, Any]:
        try:
            thread = container.workspace_service.update_thread(thread_id, body.model_dump(exclude_unset=True))
            return {"thread": thread}
        except Exception as exc:
            raise _workspace_error(exc)

    @app.delete("/api/threads/{thread_id}", dependencies=auth)
    def archive_thread(thread_id: int) -> dict[str, Any]:
        try:
            thread = container.workspace_service.archive_thread(thread_id)
            return {"thread": thread, "archived": True}
        except Exception as exc:
            raise _workspace_error(exc)

    @app.post("/api/threads/{thread_id}/messages", dependencies=auth)
    async def send_thread_message(thread_id: int, body: ThreadMessageBody) -> dict[str, Any]:
        try:
            return await container.workspace_service.send_thread_message(
                thread_id, body.text, model=body.model, agent_mode=body.agent_mode,
                approve_tools=body.approve_tools,
            )
        except Exception as exc:
            raise _workspace_error(exc)

    # ---------------- workspace rooms ----------------
    @app.get("/api/rooms", dependencies=auth)
    def list_rooms() -> dict[str, Any]:
        return {"rooms": container.workspace_service.list_rooms()}

    @app.post("/api/rooms", dependencies=auth)
    def create_room(body: RoomCreateBody) -> dict[str, Any]:
        try:
            return {"room": container.workspace_service.create_room(body.title, body.member_ids)}
        except Exception as exc:
            raise _workspace_error(exc)

    @app.get("/api/rooms/{room_id}", dependencies=auth)
    def get_room(room_id: int) -> dict[str, Any]:
        try:
            return {"room": container.workspace_service.get_room(room_id)}
        except Exception as exc:
            raise _workspace_error(exc)

    @app.patch("/api/rooms/{room_id}", dependencies=auth)
    def patch_room(room_id: int, body: RoomPatchBody) -> dict[str, Any]:
        try:
            return {"room": container.workspace_service.update_room(room_id, body.model_dump(exclude_unset=True))}
        except Exception as exc:
            raise _workspace_error(exc)

    @app.post("/api/rooms/{room_id}/members", dependencies=auth)
    def add_room_member(room_id: int, body: RoomMemberBody) -> dict[str, Any]:
        try:
            room = container.workspace_service.add_member(room_id, body.bot_id, revision=body.revision, role=body.role)
            return {"room": room}
        except Exception as exc:
            raise _workspace_error(exc)

    @app.delete("/api/rooms/{room_id}/members/{bot_id}", dependencies=auth)
    def remove_room_member(room_id: int, bot_id: str, revision: int | None = None) -> dict[str, Any]:
        try:
            room = container.workspace_service.remove_member(room_id, bot_id, revision=revision)
            return {"room": room}
        except Exception as exc:
            raise _workspace_error(exc)

    @app.get("/api/rooms/{room_id}/messages", dependencies=auth)
    def list_room_messages(room_id: int, limit: int = 100, after_id: int | None = None) -> dict[str, Any]:
        try:
            container.workspace_service.get_room(room_id)
            return {"messages": container.memory.list_room_messages(room_id, limit=limit, after_id=after_id)}
        except Exception as exc:
            raise _workspace_error(exc)

    @app.post("/api/rooms/{room_id}/messages", dependencies=auth)
    async def post_room_message(room_id: int, body: RoomMessageBody) -> dict[str, Any]:
        try:
            return await container.workspace_service.post_room_message(
                room_id, body.text, sender_type=body.sender_type, sender_id=body.sender_id,
            )
        except Exception as exc:
            raise _workspace_error(exc)

    @app.get("/api/rooms/{room_id}/stream", dependencies=auth)
    async def stream_room(room_id: int, once: bool = False, timeout: float = 30.0) -> Any:
        try:
            container.workspace_service.get_room(room_id)
        except Exception as exc:
            raise _workspace_error(exc)
        return StreamingResponse(
            container.workspace_service.stream_room_events(room_id, once=once, timeout=timeout),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/rooms/{room_id}/memory", dependencies=auth)
    def list_room_memory(room_id: int) -> dict[str, Any]:
        try:
            container.workspace_service.get_room(room_id)
            return {"memory": container.memory.list_room_memory(room_id)}
        except Exception as exc:
            raise _workspace_error(exc)

    @app.post("/api/rooms/{room_id}/memory", dependencies=auth)
    def add_room_memory(room_id: int, body: RoomMemoryBody) -> dict[str, Any]:
        if body.confirm is not True:
            raise HTTPException(status_code=400, detail="confirm=true is required to add shared room memory")
        try:
            item = container.workspace_service.add_room_memory(
                room_id, body.content, kind=body.kind, tags=body.tags, created_by=body.created_by,
            )
            return {"memory": item}
        except Exception as exc:
            raise _workspace_error(exc)

    @app.delete("/api/rooms/{room_id}/memory/{memory_id}", dependencies=auth)
    def delete_room_memory(room_id: int, memory_id: int, confirm: bool = False) -> dict[str, Any]:
        if confirm is not True:
            raise HTTPException(status_code=400, detail="confirm=true is required to delete shared room memory")
        try:
            if not container.workspace_service.delete_room_memory(room_id, memory_id):
                raise HTTPException(status_code=404, detail="room memory not found")
            return {"deleted": True, "id": memory_id}
        except HTTPException:
            raise
        except Exception as exc:
            raise _workspace_error(exc)

    # ---------------- terminals ----------------
    def _terminal_error(exc: Exception) -> HTTPException:
        from kai_api.terminals import TerminalError, TerminalNotFound
        if isinstance(exc, TerminalNotFound):
            return HTTPException(status_code=404, detail="terminal session not found")
        if isinstance(exc, TerminalError):
            return HTTPException(status_code=400, detail=str(exc) or "invalid terminal operation")
        return HTTPException(status_code=400, detail="terminal operation failed")

    @app.get("/api/terminals/tree", dependencies=auth)
    def terminals_tree() -> dict[str, Any]:
        return container.terminals.tree()

    @app.post("/api/terminals", dependencies=auth)
    async def create_terminal(body: TerminalCreateBody) -> dict[str, Any]:
        try:
            terminal = await container.terminals.create(
                device=body.device, folder=body.folder, command=body.command,
                cols=body.cols, rows=body.rows, title=body.title,
            )
            return {"terminal": terminal}
        except Exception as exc:
            raise _terminal_error(exc)

    @app.get("/api/terminals/{terminal_id}", dependencies=auth)
    def get_terminal(terminal_id: str) -> dict[str, Any]:
        try:
            return {"terminal": container.terminals.get(terminal_id)}
        except Exception as exc:
            raise _terminal_error(exc)

    @app.delete("/api/terminals/{terminal_id}", dependencies=auth)
    async def delete_terminal(terminal_id: str) -> dict[str, Any]:
        try:
            await container.terminals.delete(terminal_id)
            return {"deleted": True, "id": terminal_id}
        except Exception as exc:
            raise _terminal_error(exc)

    @app.post("/api/terminals/{terminal_id}/input", dependencies=auth)
    async def terminal_input(terminal_id: str, body: TerminalInputBody) -> dict[str, Any]:
        try:
            return await container.terminals.send_input(terminal_id, body.data)
        except Exception as exc:
            raise _terminal_error(exc)

    @app.post("/api/terminals/{terminal_id}/resize", dependencies=auth)
    async def terminal_resize(terminal_id: str, body: TerminalResizeBody) -> dict[str, Any]:
        try:
            return await container.terminals.resize(terminal_id, body.cols, body.rows)
        except Exception as exc:
            raise _terminal_error(exc)

    @app.get("/api/terminals/{terminal_id}/output", dependencies=auth)
    def terminal_output(terminal_id: str) -> dict[str, Any]:
        try:
            sess = container.terminals.get_session(terminal_id)
            return {"terminal": sess.status(detail=True), "output": sess.output}
        except Exception as exc:
            raise _terminal_error(exc)

    @app.websocket("/api/terminals/{terminal_id}/stream")
    async def terminal_ws(ws: WebSocket, terminal_id: str) -> None:
        token = ws.query_params.get("token") or ""
        auth_header = ws.headers.get("authorization") or ""
        if not token and auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
        if not check_token(token):
            await ws.close(code=4401)
            return
        try:
            sess = container.terminals.get_session(terminal_id)
        except Exception:
            await ws.close(code=4404)
            return
        await ws.accept()
        queue, snapshot = await container.terminals.stream_events(terminal_id)
        await ws.send_json({"type": "snapshot", "output": snapshot, "terminal": sess.status()})

        async def sender() -> None:
            try:
                while True:
                    chunk = await queue.get()
                    await ws.send_json({"type": "output", "data": chunk})
            except (WebSocketDisconnect, Exception):
                return

        sender_task = asyncio.create_task(sender())
        try:
            while True:
                text = await ws.receive_text()
                try:
                    payload = json.loads(text) if text.lstrip().startswith("{") else {"type": "input", "data": text}
                except Exception:
                    payload = {"type": "input", "data": text}
                kind = str(payload.get("type") or "input")
                if kind == "input":
                    data = payload.get("data")
                    if not isinstance(data, str):
                        await ws.send_json({"type": "error", "error": "data must be a string"})
                        continue
                    try:
                        await sess.send(data)
                    except Exception as exc:
                        await ws.send_json({"type": "error", "error": str(exc)})
                elif kind == "resize":
                    try:
                        sess.resize(int(payload.get("cols")), int(payload.get("rows")))
                        await ws.send_json({"type": "resized", "cols": sess.cols, "rows": sess.rows})
                    except Exception as exc:
                        await ws.send_json({"type": "error", "error": str(exc)})
                elif kind == "ping":
                    await ws.send_json({"type": "pong"})
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            sess.unsubscribe(queue)
            sender_task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await sender_task

    # ---------------- models & providers ----------------
    @app.get("/api/models", dependencies=auth)
    async def models() -> dict[str, Any]:
        infos, errors = await container.router.list_models_with_errors()
        return {
            "models": [m.to_dict() for m in infos],
            "errors": errors,
            "active": {"provider": container.router.active_provider, "model": container.router.active_model},
            "providers": container.provider_store.export_public(),
        }

    @app.post("/api/models/active", dependencies=auth)
    def set_active(body: ActiveModelBody) -> dict[str, Any]:
        if body.provider not in container.router.providers():
            raise HTTPException(status_code=404, detail=f"provider '{body.provider}' is not available")
        container.set_active_model(body.provider, body.model)
        return {"active": {"provider": body.provider, "model": body.model}}

    @app.post("/api/providers", dependencies=auth)
    def upsert_provider(body: ProviderBody) -> dict[str, Any]:
        try:
            cfg = container.provider_store.upsert(body.model_dump(exclude_none=True))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        container.reload_providers()
        return {"provider": cfg.public()}

    @app.get("/api/providers/status", dependencies=auth)
    def providers_status() -> dict[str, Any]:
        return container.providers_status()

    @app.get("/api/providers/catalog", dependencies=auth)
    def providers_catalog() -> dict[str, Any]:
        from kai_models.catalog import catalog_public
        return {"providers": catalog_public(container.provider_store)}

    @app.post("/api/providers/{provider_id}/keys", dependencies=auth)
    def add_provider_key(provider_id: str, body: ProviderKeysBody) -> dict[str, Any]:
        if not container.provider_store.get(provider_id):
            raise HTTPException(status_code=404, detail="provider not found")
        try:
            incoming_keys = body.keys if body.keys is not None else body.api_keys
            if incoming_keys is not None:
                if not isinstance(incoming_keys, list) or any(not isinstance(k, str) or not k.strip() for k in incoming_keys):
                    raise ValueError("keys must be a list of non-empty strings")
                cfg = None
                for item in incoming_keys:
                    cfg = container.provider_store.add_key(provider_id, item)
            else:
                val = body.key if body.key is not None else body.api_key
                if not isinstance(val, str) or not val.strip():
                    raise ValueError("key is required")
                cfg = container.provider_store.add_key(provider_id, val)
            container.reload_providers()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"provider": cfg.public() if cfg is not None else container.provider_store.get(provider_id).public(),
                "status": container.providers_status()}

    @app.delete("/api/providers/{provider_id}/keys/{index}", dependencies=auth)
    def remove_provider_key(provider_id: str, index: int) -> dict[str, Any]:
        if not container.provider_store.get(provider_id):
            raise HTTPException(status_code=404, detail="provider not found")
        try:
            cfg = container.provider_store.remove_key(provider_id, index)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        container.reload_providers()
        return {"provider": cfg.public(), "status": container.providers_status()}

    @app.delete("/api/providers/{provider_id}", dependencies=auth)
    def delete_provider(provider_id: str) -> dict[str, Any]:
        if not container.provider_store.get(provider_id):
            raise HTTPException(status_code=404, detail="provider not found")
        if not container.provider_store.delete(provider_id):
            raise HTTPException(status_code=400, detail="builtin providers cannot be deleted")
        container.reload_providers()
        return {"deleted": True}

    @app.post("/api/providers/{provider_id}/test", dependencies=auth)
    async def test_provider(provider_id: str) -> dict[str, Any]:
        result = await container.test_provider(provider_id)
        result["provider"] = provider_id
        return result

    # ---------------- memory ----------------
    def _memory_error(exc: Exception) -> HTTPException:
        status = 400
        message = "invalid memory operation"
        try:
            from kai_memory import MemoryReviewConflict, MemoryReviewNotFound, MemoryValidationError
            if isinstance(exc, (MemoryReviewNotFound, KeyError, LookupError)):
                status = 404
                message = getattr(exc, "message", None) or str(exc) or "memory review not found"
            elif isinstance(exc, MemoryReviewConflict):
                status = 409
                message = getattr(exc, "message", None) or str(exc) or "memory review conflict"
            elif isinstance(exc, (MemoryValidationError, ValueError)):
                status = 400
                message = getattr(exc, "message", None) or str(exc) or "invalid memory operation"
        except Exception:
            message = "invalid memory operation"
        return HTTPException(status_code=status, detail=message)

    @app.get("/api/memories", dependencies=auth)
    def list_memories(kind: str | None = None, scope: str | None = None) -> dict[str, Any]:
        try:
            return {"memories": container.memory.list_memories(kind, scope=scope)}
        except ValueError as exc:
            raise _memory_error(exc)

    @app.get("/api/memories/summary", dependencies=auth)
    def memory_summary() -> dict[str, Any]:
        return container.memory.memory_summary()

    @app.get("/api/memories/reviews", dependencies=auth)
    def list_memory_reviews(decision: str | None = None, scope: str | None = None) -> dict[str, Any]:
        try:
            return {"reviews": container.memory.list_reviews(decision=decision, scope=scope)}
        except ValueError as exc:
            raise _memory_error(exc)

    @app.get("/api/memories/search", dependencies=auth)
    def search_memories(q: str = Query(min_length=1), limit: int = 10,
                        scope: str | None = None) -> dict[str, Any]:
        try:
            return {"results": container.memory.search_memories(
                q, limit=max(1, min(limit, 50)), scope=scope,
            )}
        except ValueError as exc:
            raise _memory_error(exc)

    @app.post("/api/memories/proposals", dependencies=auth)
    def propose_memory(body: MemoryProposalBody) -> dict[str, Any]:
        try:
            review = container.memory.propose_memory(
                body.content, kind=body.kind, tags=body.tags, scope=body.scope or "global",
                reason=body.reason, project_path=body.project_path, session_id=body.session_id,
            )
        except ValueError as exc:
            raise _memory_error(exc)
        return {"review": review}

    @app.post("/api/memories/recall-preview", dependencies=auth)
    def recall_preview(body: MemoryRecallPreviewBody) -> dict[str, Any]:
        token_budget = body.token_budget
        if token_budget is None:
            token_budget = int(container.settings.get("memory_recall_tokens", 600))
        try:
            return container.memory.build_recall_pack(
                body.query, token_budget=token_budget, workspace=str(container.workspace),
                scope=body.scope, record_usage=False, session_id=body.session_id,
            )
        except ValueError as exc:
            raise _memory_error(exc)

    @app.post("/api/memories/reviews/{review_id}/admit", dependencies=auth)
    def admit_memory_review(review_id: int, body: MemoryReviewDecisionBody | None = None) -> dict[str, Any]:
        reason = body.reason if body is not None else None
        if not isinstance(reason, str) or not reason.strip():
            raise HTTPException(status_code=400, detail="reason is required")
        reviewer = (body.reviewer if body is not None else None) or "user"
        try:
            review, memory = container.memory.admit_review(review_id, reason, reviewer=reviewer)
        except (KeyError, LookupError, RuntimeError, ValueError) as exc:
            raise _memory_error(exc)
        return {"review": review, "memory": memory}

    @app.post("/api/memories/reviews/{review_id}/refuse", dependencies=auth)
    def refuse_memory_review(review_id: int, body: MemoryReviewDecisionBody | None = None) -> dict[str, Any]:
        reason = body.reason if body is not None else None
        if not isinstance(reason, str) or not reason.strip():
            raise HTTPException(status_code=400, detail="reason is required")
        reviewer = (body.reviewer if body is not None else None) or "user"
        try:
            review = container.memory.refuse_review(review_id, reason, reviewer=reviewer)
        except (KeyError, LookupError, RuntimeError, ValueError) as exc:
            raise _memory_error(exc)
        return {"review": review}

    @app.post("/api/memories", dependencies=auth)
    def add_memory(body: MemoryBody) -> dict[str, Any]:
        reason = (body.reason or "").strip() or "manual"
        try:
            result = container.memory.add_memory_smart(
                body.content, body.kind, body.tags,
                scope=body.scope or "global", reason=reason,
                project_path=body.project_path, session_id=body.session_id,
            )
        except ValueError as e:
            raise _memory_error(e)
        return {"memory": result.get("memory"), "action": result.get("action"),
                "deduplicated": bool(result.get("deduplicated")), "conflict": result.get("conflict")}

    @app.put("/api/memories/{memory_id}", dependencies=auth)
    def update_memory(memory_id: int, body: MemoryUpdateBody) -> dict[str, Any]:
        if not container.memory.get_memory(memory_id):
            raise HTTPException(status_code=404, detail="memory not found")
        try:
            mem = container.memory.update_memory(memory_id, content=body.content, kind=body.kind, tags=body.tags)
        except ValueError as e:
            raise _memory_error(e)
        return {"memory": mem}

    @app.delete("/api/memories/{memory_id}", dependencies=auth)
    def delete_memory(memory_id: int) -> dict[str, Any]:
        return {"deleted": container.memory.delete_memory(memory_id)}

    # ---------------- memory intelligence (Wave E) ----------------
    @app.get("/api/memories/embeddings/status", dependencies=auth)
    def memory_embeddings_status() -> dict[str, Any]:
        return container.memory.memory_embedding_status()

    @app.post("/api/memories/embeddings/backfill", dependencies=auth)
    def memory_embeddings_backfill(body: dict[str, Any] | None = None) -> dict[str, Any]:
        limit = 50
        if isinstance(body, dict):
            try:
                limit = max(1, min(500, int(body.get("limit", 50))))
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="limit must be an integer")
        return container.memory.backfill_memory_embeddings(limit=limit)

    @app.get("/api/memories/conflicts", dependencies=auth)
    def memory_conflicts(status: str = "pending") -> dict[str, Any]:
        return {"conflicts": container.memory.list_memory_conflicts(status)}

    @app.post("/api/memories/conflicts/{conflict_id}/resolve", dependencies=auth)
    def resolve_memory_conflict(conflict_id: int, body: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(body, dict) or body.get("confirm") is not True:
            raise HTTPException(status_code=400, detail="confirm=true is required to resolve a conflict")
        action = body.get("action")
        merged = body.get("merged_content") if isinstance(body.get("merged_content"), str) else ""
        reviewer = body.get("reviewer") if isinstance(body.get("reviewer"), str) and body.get("reviewer").strip() else "user"
        try:
            return container.memory.resolve_memory_conflict(int(conflict_id), str(action or ""), merged_content=merged, reviewer=reviewer)
        except Exception as exc:
            raise _memory_error(exc)

    @app.post("/api/memories/reflect", dependencies=auth)
    async def memory_reflect(body: dict[str, Any] | None = None) -> dict[str, Any]:
        from kai_api.memory_intel import reflect_memories
        days = body.get("days") if isinstance(body, dict) else None
        limit = body.get("limit") if isinstance(body, dict) else None
        try:
            return await reflect_memories(container, days=days, limit=limit)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"reflect failed ({type(exc).__name__})")

    @app.get("/api/memories/graph", dependencies=auth)
    def memory_graph(query: str | None = None, valid_at: float | None = None, limit: int = 100) -> dict[str, Any]:
        return container.memory.get_memory_graph(query, valid_at=valid_at, limit=limit)

    @app.post("/api/memories/graph/extract", dependencies=auth)
    async def memory_graph_extract(body: dict[str, Any]) -> dict[str, Any]:
        from kai_api.memory_intel import extract_graph
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="body must be an object")
        mid = body.get("memory_id")
        try:
            mid_int = int(mid) if mid is not None else None
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="memory_id must be an integer")
        try:
            return await extract_graph(container, memory_id=mid_int,
                                       text=body.get("text") if isinstance(body.get("text"), str) else None)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"graph extract failed ({type(exc).__name__})")

    @app.get("/api/memories/graph/entities", dependencies=auth)
    def memory_graph_entities(limit: int = 200) -> dict[str, Any]:
        return {"entities": container.memory.list_entities(limit=limit)}

    @app.post("/api/memories/graph/entities", dependencies=auth)
    def memory_graph_add_entity(body: dict[str, Any]) -> dict[str, Any]:
        try:
            ent = container.memory.upsert_entity(str((body or {}).get("name") or ""), str((body or {}).get("kind") or "thing"))
            return {"entity": ent}
        except Exception as exc:
            raise _memory_error(exc)

    @app.delete("/api/memories/graph/entities/{entity_id}", dependencies=auth)
    def memory_graph_delete_entity(entity_id: int) -> dict[str, Any]:
        return {"deleted": container.memory.delete_entity(entity_id)}

    @app.post("/api/memories/graph/relations", dependencies=auth)
    def memory_graph_add_relation(body: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="body must be an object")
        try:
            src = body.get("source_entity_id"); dst = body.get("target_entity_id")
            if src is not None and dst is not None:
                src = int(src); dst = int(dst)
            else:
                src = str(body.get("source") or ""); dst = str(body.get("target") or "")
            vf = body.get("valid_from"); vt = body.get("valid_to")
            rel = container.memory.add_memory_relation(
                src, dst, str(body.get("relation_type") or "related_to"),
                source_memory_id=int(body["source_memory_id"]) if body.get("source_memory_id") is not None else None,
                valid_from=float(vf) if isinstance(vf, (int, float)) else None,
                valid_to=float(vt) if isinstance(vt, (int, float)) else None,
            )
            return {"relation": rel}
        except Exception as exc:
            raise _memory_error(exc)

    @app.delete("/api/memories/graph/relations/{relation_id}", dependencies=auth)
    def memory_graph_delete_relation(relation_id: int) -> dict[str, Any]:
        return {"deleted": container.memory.delete_memory_relation(relation_id)}

    @app.get("/api/memory-blocks", dependencies=auth)
    def list_memory_blocks() -> dict[str, Any]:
        return {"blocks": container.memory.list_memory_blocks()}

    @app.post("/api/memory-blocks", dependencies=auth)
    def create_memory_block(body: dict[str, Any]) -> dict[str, Any]:
        try:
            block = container.memory.create_memory_block(
                str((body or {}).get("kind") or "project"), str((body or {}).get("title") or ""),
                str((body or {}).get("content") or ""),
            )
            return {"block": block}
        except Exception as exc:
            raise _memory_error(exc)

    @app.get("/api/memory-blocks/{block_id}", dependencies=auth)
    def get_memory_block(block_id: int) -> dict[str, Any]:
        block = container.memory.get_memory_block(block_id)
        if block is None:
            raise HTTPException(status_code=404, detail="memory block not found")
        return {"block": block}

    @app.patch("/api/memory-blocks/{block_id}", dependencies=auth)
    def patch_memory_block(block_id: int, body: dict[str, Any]) -> dict[str, Any]:
        try:
            block = container.memory.update_memory_block(
                block_id, kind=(body or {}).get("kind"), title=(body or {}).get("title"),
                content=(body or {}).get("content"),
            )
            if block is None:
                raise HTTPException(status_code=404, detail="memory block not found")
            return {"block": block}
        except HTTPException:
            raise
        except Exception as exc:
            raise _memory_error(exc)

    @app.delete("/api/memory-blocks/{block_id}", dependencies=auth)
    def delete_memory_block(block_id: int) -> dict[str, Any]:
        if not container.memory.delete_memory_block(block_id):
            raise HTTPException(status_code=404, detail="memory block not found")
        return {"deleted": True, "id": block_id}

    @app.get("/api/instincts", dependencies=auth)
    def list_instincts(status: str | None = None) -> dict[str, Any]:
        return {"instincts": container.memory.list_instincts(status)}

    @app.post("/api/instincts", dependencies=auth)
    def create_instinct(body: dict[str, Any]) -> dict[str, Any]:
        try:
            item = container.memory.create_instinct(
                str((body or {}).get("text") or ""), tags=(body or {}).get("tags") or "",
                scope=str((body or {}).get("scope") or "global"),
                status=str((body or {}).get("status") or "pending"),
                confidence=(body or {}).get("confidence", 0.5),
                evidence=(body or {}).get("evidence") if isinstance((body or {}).get("evidence"), list) else [],
            )
            return {"instinct": item}
        except Exception as exc:
            raise _memory_error(exc)

    @app.post("/api/instincts/extract", dependencies=auth)
    async def extract_instincts_route(body: dict[str, Any] | None = None) -> dict[str, Any]:
        from kai_api.memory_intel import extract_instincts
        limit = body.get("limit") if isinstance(body, dict) else None
        try:
            return await extract_instincts(container, limit=limit)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"instinct extraction failed ({type(exc).__name__})")

    @app.patch("/api/instincts/{instinct_id}", dependencies=auth)
    def patch_instinct(instinct_id: int, body: dict[str, Any]) -> dict[str, Any]:
        try:
            item = container.memory.update_instinct(
                instinct_id, text=(body or {}).get("text"), tags=(body or {}).get("tags"),
                scope=(body or {}).get("scope"), confidence=(body or {}).get("confidence"),
            )
            if item is None:
                raise HTTPException(status_code=404, detail="instinct not found")
            return {"instinct": item}
        except HTTPException:
            raise
        except Exception as exc:
            raise _memory_error(exc)

    @app.post("/api/instincts/{instinct_id}/review", dependencies=auth)
    def review_instinct(instinct_id: int, body: dict[str, Any]) -> dict[str, Any]:
        decision = str((body or {}).get("decision") or (body or {}).get("status") or "").strip().lower()
        try:
            item = container.memory.review_instinct(instinct_id, decision)
            if item is None:
                raise HTTPException(status_code=404, detail="instinct not found")
            return {"instinct": item}
        except HTTPException:
            raise
        except Exception as exc:
            raise _memory_error(exc)

    @app.delete("/api/instincts/{instinct_id}", dependencies=auth)
    def delete_instinct(instinct_id: int) -> dict[str, Any]:
        if not container.memory.delete_instinct(instinct_id):
            raise HTTPException(status_code=404, detail="instinct not found")
        return {"deleted": True, "id": instinct_id}

    # ---------------- bench ----------------
    @app.get("/api/bench/suites", dependencies=auth)
    def bench_suites() -> dict[str, Any]:
        from kai_api.bench import suite_public
        return {"suites": suite_public()}

    @app.post("/api/bench/run", dependencies=auth)
    async def bench_run(body: dict[str, Any] | None = None) -> dict[str, Any]:
        from kai_api.bench import run_bench
        payload = body if isinstance(body, dict) else {}
        try:
            return await run_bench(container, suite=str(payload.get("suite") or "local"),
                                   limit=payload.get("limit"), mock=bool(payload.get("mock", True)),
                                   model_ref=payload.get("model") if isinstance(payload.get("model"), str) else None)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"bench failed ({type(exc).__name__})")

    @app.get("/api/bench/runs", dependencies=auth)
    def bench_runs(limit: int = 20, suite: str | None = None) -> dict[str, Any]:
        return {"runs": container.memory.list_bench_runs(limit=limit, suite=suite)}

    # ---------------- priced cost telemetry ----------------
    @app.get("/api/cost/summary", dependencies=auth)
    def cost_summary(session_id: str | None = None) -> dict[str, Any]:
        return container.memory.cost_summary(session_id=session_id)

    @app.get("/api/usage/cost", dependencies=auth)
    def usage_cost(session_id: str | None = None) -> dict[str, Any]:
        return container.memory.cost_summary(session_id=session_id)

    # ---------------- skills ----------------
    def _skill_error(exc: Exception) -> HTTPException:
        from kai_core.errors import SkillError

        status = 400
        try:
            from kai_skills import SkillConflictError, SkillNotFoundError
            if isinstance(exc, SkillNotFoundError):
                status = 404
            elif isinstance(exc, SkillConflictError):
                status = 409
        except Exception:
            pass
        message = getattr(exc, "message", None) or str(exc) or type(exc).__name__
        if not isinstance(exc, SkillError):
            message = "invalid skill operation"
        return HTTPException(status_code=status, detail=message)

    def _connection_extra() -> dict[str, Any]:
        return {
            "disabled": container.skills.disabled_names(),
            "disabled_errors": container.skills.disabled_errors,
            "lock_errors": container.skills.lock_errors,
        }

    @app.get("/api/skills", dependencies=auth)
    def list_skills() -> dict[str, Any]:
        return {
            "skills": container.skills.list(include_disabled=True),
            "errors": container.skills.errors,
            "revoked": container.skills.revoked(),
            "revocation_errors": container.skills.revocation_errors,
            **_connection_extra(),
        }

    @app.get("/api/skills/catalog", dependencies=auth)
    def catalog_skills() -> dict[str, Any]:
        return {
            "skills": container.skills.catalog(),
            "disabled": container.skills.disabled_names(),
            "errors": container.skills.errors,
            "revocation_errors": container.skills.revocation_errors,
        }

    @app.post("/api/skills/install", dependencies=auth)
    def install_skill(body: SkillInstallBody) -> dict[str, Any]:
        from kai_core.errors import SkillError
        try:
            skill = container.skills.install(
                body.source, body.identifier, commit=body.commit,
                allow_branch=body.allow_branch, allow_dangerous=body.allow_dangerous,
            )
        except SkillError as exc:
            raise _skill_error(exc)
        scan = container.skills.last_scan
        return {
            "skill": skill.to_dict(),
            "scan": scan.to_dict() if scan is not None and hasattr(scan, "to_dict") else None,
        }

    @app.get("/api/skills/drafts", dependencies=auth)
    @app.get("/api/learning/drafts", dependencies=auth)
    @app.get("/api/learning/drafts/", dependencies=auth)
    def list_learning_drafts_alias(status: str | None = None) -> dict[str, Any]:
        try:
            rows = container.memory.list_skill_drafts(status)
            return {"drafts": rows, "skill_drafts": rows}
        except Exception as exc:
            raise _skill_draft_error(exc)

    @app.post("/api/skills/{name}/improve", dependencies=auth)
    async def improve_skill(name: str) -> dict[str, Any]:
        from kai_api.curator import propose_skill_improvement
        try:
            return await propose_skill_improvement(container, name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"skill improvement failed ({type(exc).__name__})")

    @app.get("/api/skills/{name}/versions", dependencies=auth)
    def skill_versions(name: str) -> dict[str, Any]:
        if container.skills.get(name) is None:
            raise HTTPException(status_code=404, detail=f"skill '{name}' not found")
        return {"versions": container.memory.list_skill_versions(name)}

    @app.post("/api/skills/{name}/rollback", dependencies=auth)
    def rollback_skill_route(name: str) -> dict[str, Any]:
        from kai_api.curator import rollback_skill
        try:
            return rollback_skill(container, name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/skills/{name}", dependencies=auth)
    def get_skill(name: str) -> dict[str, Any]:
        from kai_core.errors import SkillError
        reason = container.skills.revocation_reason(name)
        if reason and container.skills.get_any(name) is None:
            raise HTTPException(status_code=404, detail=f"skill '{name}' is revoked: {reason}")
        try:
            return {"skill": container.skills.show(name)}
        except SkillError as exc:
            raise _skill_error(exc)

    @app.get("/api/skills/{name}/files", dependencies=auth)
    def skill_files(name: str) -> dict[str, Any]:
        from kai_core.errors import SkillError
        reason = container.skills.revocation_reason(name)
        if reason and container.skills.get_any(name) is None:
            raise HTTPException(status_code=404, detail=f"skill '{name}' is revoked: {reason}")
        try:
            files = container.skills.files(name)
        except SkillError as exc:
            raise _skill_error(exc)
        skill = container.skills.get_any(name)
        return {
            "name": name,
            "files": files,
            "references_count": sum(1 for f in files if str(f.get("path", "")).startswith("references/")),
            "enabled": bool(skill is not None and not container.skills.is_disabled(name)),
            "disabled": container.skills.is_disabled(name),
        }

    @app.post("/api/skills/{name}/update", dependencies=auth)
    def update_skill(name: str, body: SkillUpdateBody | None = None) -> dict[str, Any]:
        from kai_core.errors import SkillError
        force = bool(body.force) if body else False
        allow_dangerous = bool(body.allow_dangerous) if body else False
        try:
            skill = container.skills.update(name, force=force, allow_dangerous=allow_dangerous)
        except SkillError as exc:
            raise _skill_error(exc)
        scan = container.skills.last_scan
        return {
            "skill": skill.to_dict(),
            "scan": scan.to_dict() if scan is not None and hasattr(scan, "to_dict") else None,
        }

    def _skill_state(name: str) -> dict[str, Any]:
        summaries = [s for s in container.skills.list(include_disabled=True) if s["name"] == name]
        return {"name": name, "enabled": container.skills.is_enabled(name),
                "disabled": container.skills.is_disabled(name),
                "skill": summaries[0] if summaries else None}

    @app.post("/api/skills/{name}/enable", dependencies=auth)
    def enable_skill(name: str) -> dict[str, Any]:
        from kai_core.errors import SkillError
        try:
            container.skills.enable(name)
        except SkillError as exc:
            raise _skill_error(exc)
        return _skill_state(name)

    @app.post("/api/skills/{name}/disable", dependencies=auth)
    def disable_skill(name: str) -> dict[str, Any]:
        from kai_core.errors import SkillError
        try:
            container.skills.disable(name)
        except SkillError as exc:
            raise _skill_error(exc)
        return _skill_state(name)

    @app.post("/api/skills", dependencies=auth)
    def create_skill(body: SkillBody) -> dict[str, Any]:
        from kai_core.errors import SkillError
        try:
            skill = container.skills.create(body.name, body.description, body.instructions, version=body.version,
                                             tools=body.tools, dependencies=body.dependencies, source=body.source)
        except SkillError as e:
            raise HTTPException(status_code=400, detail=e.message)
        return {"skill": skill.to_dict()}

    @app.delete("/api/skills/{name}", dependencies=auth)
    def delete_skill(name: str) -> dict[str, Any]:
        from kai_core.errors import SkillError
        try:
            deleted = container.skills.delete(name)
        except SkillError as e:
            raise _skill_error(e)
        return {"deleted": deleted}

    # ---------------- unified channels REST (Batch B) ----------------
    @app.get("/api/channels", dependencies=auth)
    def list_channels() -> dict[str, Any]:
        channels = _require_channels()
        return {"channels": channels.list_connections()}

    @app.get("/api/channels/{channel}", dependencies=auth)
    def get_channel(channel: str) -> dict[str, Any]:
        channels = _require_channels()
        try:
            return {"channel": channels.connection(channel)}
        except Exception as exc:
            raise _channel_error(exc)

    @app.put("/api/channels/{channel}", dependencies=auth)
    async def put_channel(channel: str, request: Request) -> dict[str, Any]:
        channels = _require_channels()
        try:
            raw = await request.body()
            if len(raw) > 256 * 1024:
                raise HTTPException(status_code=413, detail="config body too large")
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=400, detail="config body must be valid JSON")
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="config body must be a JSON object")
        if isinstance(body.get("config"), dict) and len(body) == 1:
            body = body["config"]
        try:
            status = await channels.update_connection(channel, body)
        except Exception as exc:
            raise _channel_error(exc)
        return {"channel": status}

    @app.delete("/api/channels/{channel}", dependencies=auth)
    async def delete_channel(channel: str) -> dict[str, Any]:
        channels = _require_channels()
        try:
            status = await channels.delete_connection(channel)
        except Exception as exc:
            raise _channel_error(exc)
        return {"deleted": True, "channel": status}

    @app.post("/api/channels/{channel}/test", dependencies=auth)
    async def test_channel(channel: str, request: Request) -> dict[str, Any]:
        channels = _require_channels()
        token = None
        try:
            raw = await request.body()
            if raw:
                body = json.loads(raw.decode("utf-8"))
                if isinstance(body, dict):
                    token = body.get("token") or body.get("bot_token") or body.get("access_token") or body.get("key")
        except Exception:
            token = None
        try:
            result = await channels.test_connection(channel, token)
        except Exception as exc:
            raise _channel_error(exc)
        details = result.get("details") if isinstance(result.get("details"), dict) else {}
        return {
            "ok": bool(result.get("ok")), "id": channel,
            "message": result.get("message") or ("connected" if result.get("ok") else (result.get("error") or "connection failed")),
            "error": result.get("error"), "latency_ms": result.get("latency_ms"),
            "details": details,
        }

    @app.post("/api/channels/{channel}/send", dependencies=auth)
    async def send_channel_message(channel: str, body: ChannelSendBody) -> dict[str, Any]:
        channels = _require_channels()
        try:
            result = await channels.send(channel, body.to, body.text)
            return {"ok": True, "message_id": (result or {}).get("message_id")}
        except Exception as exc:
            raise _channel_error(exc)

    @app.post("/api/channels/{channel}/allow", dependencies=auth)
    async def allow_channel(channel: str, body: ConnectionAllowBody | None = None) -> dict[str, Any]:
        channels = _require_channels()
        try:
            status = await channels.allow(channel, user_id=body.user_id if body else None,
                                          chat_id=body.chat_id if body else None)
        except Exception as exc:
            raise _channel_error(exc)
        return {"channel": status}

    # Public webhook receivers (signature / token verified inside each adapter).
    @app.post("/api/channels/slack/webhook")
    async def slack_webhook(request: Request) -> dict[str, Any]:
        channels = container.channels
        if channels is None:
            raise HTTPException(status_code=404, detail="channel layer is not available")
        try:
            raw = await request.body()
            if len(raw) > 512 * 1024:
                raise HTTPException(status_code=413, detail="webhook body too large")
            adapter = channels.registry.require("slack")
            return await adapter.handle_webhook(dict(request.headers), raw)
        except HTTPException:
            raise
        except Exception as exc:
            from kai_channels import ChannelConfigError
            if isinstance(exc, ChannelConfigError):
                raise HTTPException(status_code=400, detail=getattr(exc, "message", "invalid webhook"))
            raise HTTPException(status_code=401, detail="webhook rejected")

    @app.get("/api/channels/whatsapp/webhook")
    async def whatsapp_verify(request: Request) -> Any:
        channels = container.channels
        if channels is None:
            raise HTTPException(status_code=404, detail="channel layer is not available")
        adapter = channels.registry.require("whatsapp")
        params = dict(request.query_params)
        ok, challenge = adapter.verify_webhook_query(params)
        if not ok:
            raise HTTPException(status_code=403, detail="verification failed")
        from fastapi.responses import PlainTextResponse
        return PlainTextResponse(challenge)

    @app.post("/api/channels/whatsapp/webhook")
    async def whatsapp_webhook(request: Request) -> dict[str, Any]:
        channels = container.channels
        if channels is None:
            raise HTTPException(status_code=404, detail="channel layer is not available")
        raw = await request.body()
        if len(raw) > 512 * 1024:
            raise HTTPException(status_code=413, detail="webhook body too large")
        adapter = channels.registry.require("whatsapp")
        try:
            return await adapter.handle_webhook(dict(request.headers), raw)
        except Exception as exc:
            from kai_channels import ChannelConfigError, ChannelError
            if isinstance(exc, ChannelConfigError):
                raise HTTPException(status_code=400, detail=getattr(exc, "message", "invalid webhook"))
            if isinstance(exc, ChannelError):
                raise HTTPException(status_code=401, detail=getattr(exc, "message", "webhook rejected"))
            raise HTTPException(status_code=400, detail="webhook failed")

    @app.post("/api/channels/homeassistant/webhook")
    async def homeassistant_webhook(request: Request) -> dict[str, Any]:
        channels = container.channels
        if channels is None:
            raise HTTPException(status_code=404, detail="channel layer is not available")
        raw = await request.body()
        if len(raw) > 256 * 1024:
            raise HTTPException(status_code=413, detail="webhook body too large")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            raise HTTPException(status_code=400, detail="invalid webhook JSON")
        adapter = channels.registry.require("homeassistant")
        secret = request.query_params.get("secret") or request.headers.get("x-kai-webhook-secret")
        try:
            return await adapter.handle_webhook(payload, secret=secret, headers=dict(request.headers))
        except Exception as exc:
            from kai_channels import ChannelConfigError, ChannelError
            if isinstance(exc, ChannelConfigError):
                raise HTTPException(status_code=400, detail=getattr(exc, "message", "invalid webhook"))
            if isinstance(exc, ChannelError):
                raise HTTPException(status_code=401, detail=getattr(exc, "message", "webhook rejected"))
            raise HTTPException(status_code=400, detail="webhook failed")

    # ---------------- connections (channels) ----------------
    def _channel_error(exc: Exception) -> HTTPException:
        status = 400
        message = getattr(exc, "message", None)
        try:
            from kai_channels import ChannelConfigError, ChannelError, ChannelNotFoundError, ChannelUnavailableError
            if isinstance(exc, ChannelNotFoundError):
                status = 404
            elif isinstance(exc, (ChannelUnavailableError, ChannelConfigError)):
                status = 400
            elif isinstance(exc, ChannelError):
                status = 502
            else:
                message = "channel operation failed"
            if isinstance(exc, ChannelError):
                message = str(message or "channel operation failed")
        except Exception:
            message = "channel operation failed"
        return HTTPException(status_code=status, detail=message or "channel operation failed")

    def _require_channels():
        if container.channels is None:
            raise HTTPException(status_code=400, detail="channel layer is not installed")
        return container.channels

    @app.get("/api/connections", dependencies=auth)
    def list_connections() -> dict[str, Any]:
        channels = container.channels
        if channels is None:
            return {"connections": []}
        return {"connections": channels.list_connections()}

    @app.put("/api/connections/{channel}", dependencies=auth)
    async def update_connection(channel: str, body: ConnectionUpdateBody) -> dict[str, Any]:
        channels = _require_channels()
        try:
            patch = body.model_dump(exclude_none=True)
            status = await channels.update_connection(channel, patch)
        except HTTPException:
            raise
        except Exception as exc:
            raise _channel_error(exc)
        return {"connection": status}

    @app.post("/api/connections/{channel}/test", dependencies=auth)
    async def test_connection(channel: str, body: ConnectionTestBody | None = None) -> dict[str, Any]:
        channels = _require_channels()
        token = body.token if body is not None else None
        try:
            result = await channels.test_connection(channel, token)
        except HTTPException:
            raise
        except Exception as exc:
            raise _channel_error(exc)
        if channel != "telegram":
            details = result.get("details") if isinstance(result.get("details"), dict) else {}
            return {
                "ok": bool(result.get("ok")),
                "bot_username": result.get("bot_username") or details.get("bot_username"),
                "bot_name": result.get("bot_name") or details.get("bot_name"),
                "bot_id": result.get("bot_id") or details.get("bot_id"),
                "error": result.get("error"),
                "message": result.get("message"),
                "latency_ms": result.get("latency_ms"),
                "details": details,
            }
        return {
            "ok": bool(result.get("ok")),
            "bot_username": result.get("bot_username"),
            "bot_name": result.get("bot_name"),
            "bot_id": result.get("bot_id"),
            "error": result.get("error"),
        }

    @app.post("/api/connections/{channel}/allow", dependencies=auth)
    async def allow_connection(channel: str, body: ConnectionAllowBody | None = None) -> dict[str, Any]:
        channels = _require_channels()
        user_id = body.user_id if body is not None else None
        chat_id = body.chat_id if body is not None else None
        try:
            status = await channels.allow(channel, user_id=user_id, chat_id=chat_id)
        except Exception as exc:
            raise _channel_error(exc)
        return {"connection": status}

    @app.delete("/api/connections/{channel}", dependencies=auth)
    async def delete_connection(channel: str) -> dict[str, Any]:
        channels = _require_channels()
        try:
            status = await channels.delete_connection(channel)
        except Exception as exc:
            raise _channel_error(exc)
        return {**status, "connection": status, "deleted": True}

    # ---------------- Telegram multi-bot management ----------------
    def _telegram_bot_adapter():
        channels = _require_channels()
        adapter = getattr(channels, "telegram", None)
        if adapter is None or not hasattr(adapter, "list_bots"):
            raise HTTPException(status_code=400, detail="Telegram multi-bot support is not available")
        return adapter

    @app.get("/api/telegram/bots", dependencies=auth)
    def list_telegram_bots() -> dict[str, Any]:
        adapter = _telegram_bot_adapter()
        try:
            return {"bots": adapter.list_bots()}
        except Exception as exc:
            raise _channel_error(exc)

    def _telegram_bot_or_404(adapter: Any, bot_id: str) -> dict[str, Any]:
        status = adapter.bot_status(bot_id)
        if status is None:
            raise HTTPException(status_code=404, detail=f"bot '{bot_id}' not found")
        return status

    @app.get("/api/telegram/bots/{bot_id}", dependencies=auth)
    def get_telegram_bot(bot_id: str) -> dict[str, Any]:
        adapter = _telegram_bot_adapter()
        try:
            return {"bot": _telegram_bot_or_404(adapter, bot_id)}
        except HTTPException:
            raise
        except Exception as exc:
            raise _channel_error(exc)

    @app.post("/api/telegram/bots", dependencies=auth)
    async def create_telegram_bot(body: TelegramBotCreateBody) -> dict[str, Any]:
        adapter = _telegram_bot_adapter()
        patch = body.model_dump(exclude_none=True)
        if not patch.get("enabled"):
            patch["enabled"] = bool(patch.get("enabled", False))
        try:
            bot = await adapter.create_bot(patch)
        except Exception as exc:
            raise _channel_error(exc)
        return {"bot": bot}

    @app.put("/api/telegram/bots/{bot_id}", dependencies=auth)
    @app.patch("/api/telegram/bots/{bot_id}", dependencies=auth)
    async def update_telegram_bot(bot_id: str, body: TelegramBotUpdateBody) -> dict[str, Any]:
        adapter = _telegram_bot_adapter()
        patch = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
        try:
            bot = await adapter.update_bot(bot_id, patch)
        except Exception as exc:
            raise _channel_error(exc)
        return {"bot": bot}

    @app.delete("/api/telegram/bots/{bot_id}", dependencies=auth)
    async def delete_telegram_bot(bot_id: str) -> dict[str, Any]:
        adapter = _telegram_bot_adapter()
        try:
            return await adapter.delete_bot(bot_id)
        except Exception as exc:
            raise _channel_error(exc)

    @app.post("/api/telegram/bots/{bot_id}/test", dependencies=auth)
    async def test_telegram_bot(bot_id: str, body: TelegramBotTestBody | None = None) -> dict[str, Any]:
        adapter = _telegram_bot_adapter()
        token = body.token if body is not None else None
        try:
            return await adapter.test_bot(bot_id, token)
        except Exception as exc:
            raise _channel_error(exc)

    # ---------------- tools ----------------
    @app.get("/api/tools", dependencies=auth)
    def list_tools() -> dict[str, Any]:
        return {"tools": container.tools.describe()}

    # ---------------- MCP (local stdio servers) ----------------
    def _mcp_error(exc: Exception) -> HTTPException:
        status = 400
        message = "invalid MCP operation"
        try:
            from kai_tools.mcp import McpConfigError, McpError, McpLimitError, McpNotFound
            if isinstance(exc, McpNotFound):
                status = 404
            elif isinstance(exc, McpLimitError):
                status = 409
            elif isinstance(exc, (McpConfigError, McpError, ValueError)):
                status = 400
            if isinstance(exc, McpError):
                message = exc.message or message
            elif isinstance(exc, ValueError):
                message = str(exc) or message
        except Exception:
            message = "invalid MCP operation"
        return HTTPException(status_code=status, detail=message)

    @app.get("/api/mcp/servers", dependencies=auth)
    def list_mcp_servers() -> dict[str, Any]:
        try:
            return {"servers": container.mcp.list_servers()}
        except Exception as exc:
            raise _mcp_error(exc)

    @app.put("/api/mcp/servers/{server_id}", dependencies=auth)
    async def save_mcp_server(server_id: str, body: McpServerBody) -> dict[str, Any]:
        try:
            patch = body.model_dump(exclude_unset=True)
            server = await container.mcp.save_server(server_id, patch)
            return {"server": server}
        except Exception as exc:
            raise _mcp_error(exc)

    @app.delete("/api/mcp/servers/{server_id}", dependencies=auth)
    async def delete_mcp_server(server_id: str) -> dict[str, Any]:
        try:
            deleted = await container.mcp.delete_server(server_id)
            return {"deleted": bool(deleted)}
        except Exception as exc:
            raise _mcp_error(exc)

    @app.post("/api/mcp/servers/{server_id}/test", dependencies=auth)
    async def test_mcp_server(server_id: str) -> dict[str, Any]:
        try:
            result = await container.mcp.test_server(server_id)
            return {"ok": bool(result.get("ok")), "tools": list(result.get("tools") or []),
                    "error": result.get("error")}
        except Exception as exc:
            raise _mcp_error(exc)

    @app.post("/api/mcp/reload", dependencies=auth)
    async def reload_mcp() -> dict[str, Any]:
        try:
            servers = await container.mcp.reload()
            return {"servers": servers}
        except Exception as exc:
            raise _mcp_error(exc)

    # ---------------- plans (TaskGraph DAG) ----------------
    def _plan_error(exc: Exception) -> HTTPException:
        status = 400
        message = "invalid plan operation"
        try:
            from kai_agents import GraphValidationError, PlanNotFound
            if isinstance(exc, PlanNotFound):
                status = 404
            elif isinstance(exc, GraphValidationError):
                status = 400
            message = getattr(exc, "message", None) or str(exc) or message
        except Exception:
            message = "invalid plan operation"
        return HTTPException(status_code=status, detail=message)

    @app.post("/api/plans", dependencies=auth)
    def create_plan(body: PlanCreateBody) -> dict[str, Any]:
        try:
            plan = container.plans.create_plan(body.model_dump())
        except Exception as exc:
            raise _plan_error(exc)
        return {"plan": plan}

    @app.get("/api/plans", dependencies=auth)
    def list_plans(limit: int = 50) -> dict[str, Any]:
        try:
            return {"plans": container.plans.list_plans(limit=limit)}
        except Exception as exc:
            raise _plan_error(exc)

    @app.get("/api/plans/{plan_id}", dependencies=auth)
    def get_plan(plan_id: int) -> dict[str, Any]:
        try:
            from kai_agents import PlanNotFound
            plan = container.plans.get_plan(plan_id)
            if plan is None:
                raise PlanNotFound(f"plan '{plan_id}' not found")
            return {"plan": plan}
        except Exception as exc:
            raise _plan_error(exc)

    @app.post("/api/plans/{plan_id}/run", dependencies=auth)
    async def run_plan(plan_id: int) -> dict[str, Any]:
        try:
            container.plan_runner.start(plan_id)
            plan = container.plans.get_plan(plan_id)
            if plan is None:
                from kai_agents import PlanNotFound
                raise PlanNotFound(f"plan '{plan_id}' not found")
            return {"plan": plan}
        except Exception as exc:
            raise _plan_error(exc)

    @app.post("/api/plans/{plan_id}/resume", dependencies=auth)
    async def resume_plan(plan_id: int) -> dict[str, Any]:
        # Re-running a saved/interrupted plan resets its nodes and executes again.
        return await run_plan(plan_id)

    @app.post("/api/plans/{plan_id}/stop", dependencies=auth)
    async def stop_plan(plan_id: int) -> dict[str, Any]:
        try:
            plan = await container.plan_runner.stop(plan_id)
            return {"plan": plan}
        except Exception as exc:
            raise _plan_error(exc)

    # ---------------- persistent goals ----------------
    def _goal_error(exc: Exception) -> HTTPException:
        status = 400
        message = "invalid goal operation"
        try:
            from kai_agents import GoalNotFound, GoalStateError, GoalValidationError
            if isinstance(exc, GoalNotFound):
                status = 404
            elif isinstance(exc, (GoalValidationError, GoalStateError, ValueError)):
                status = 400
            message = getattr(exc, "message", None) or str(exc) or message
        except Exception:
            message = "invalid goal operation"
        return HTTPException(status_code=status, detail=message)

    @app.post("/api/goals", dependencies=auth)
    def create_goal(body: GoalCreateBody) -> dict[str, Any]:
        kwargs: dict[str, Any] = {}
        for key in ("max_rounds", "max_seconds", "max_tokens"):
            value = getattr(body, key)
            if value is not None:
                kwargs[key] = value
        try:
            goal = container.goal_runner.create_goal(body.goal, body.done_criteria, **kwargs)
        except Exception as exc:
            raise _goal_error(exc)
        return {"goal": goal}

    @app.get("/api/goals", dependencies=auth)
    def list_goals(limit: int = 50) -> dict[str, Any]:
        try:
            return {"goals": container.goal_runner.list_goals(limit=limit)}
        except Exception as exc:
            raise _goal_error(exc)

    @app.get("/api/goals/{goal_id}", dependencies=auth)
    def get_goal(goal_id: int) -> dict[str, Any]:
        try:
            goal = container.goal_runner.get_goal(goal_id)
            if goal is None:
                from kai_agents import GoalNotFound
                raise GoalNotFound(f"goal '{goal_id}' not found")
            return {"goal": goal}
        except Exception as exc:
            raise _goal_error(exc)

    @app.post("/api/goals/{goal_id}/start", dependencies=auth)
    async def start_goal(goal_id: int) -> dict[str, Any]:
        try:
            container.goal_runner.start(goal_id)
            return {"goal": container.goal_runner.get_goal(goal_id)}
        except Exception as exc:
            raise _goal_error(exc)

    @app.post("/api/goals/{goal_id}/pause", dependencies=auth)
    async def pause_goal(goal_id: int) -> dict[str, Any]:
        try:
            return {"goal": await container.goal_runner.pause(goal_id)}
        except Exception as exc:
            raise _goal_error(exc)

    @app.post("/api/goals/{goal_id}/resume", dependencies=auth)
    async def resume_goal(goal_id: int) -> dict[str, Any]:
        try:
            return {"goal": await container.goal_runner.resume(goal_id)}
        except Exception as exc:
            raise _goal_error(exc)

    @app.post("/api/goals/{goal_id}/stop", dependencies=auth)
    async def stop_goal(goal_id: int) -> dict[str, Any]:
        try:
            return {"goal": await container.goal_runner.stop(goal_id)}
        except Exception as exc:
            raise _goal_error(exc)

    # ---------------- tasks ----------------
    # ---------------- natural-language scheduling (preview + explicit confirm) ----------------
    @app.post("/api/schedule/preview", dependencies=auth)
    @app.post("/api/schedule/natural/preview", dependencies=auth)
    @app.post("/api/tasks/nl/preview", dependencies=auth)
    async def schedule_preview(body: NLTextBody) -> dict[str, Any]:
        try:
            result = await container.preview_natural_schedule(body.text)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"schedule preview failed ({type(exc).__name__})")
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=str(result.get("error") or "could not parse schedule"))
        return result

    @app.post("/api/schedule/confirm", dependencies=auth)
    @app.post("/api/schedule/natural/confirm", dependencies=auth)
    @app.post("/api/tasks/nl/confirm", dependencies=auth)
    def schedule_confirm(body: NLConfirmBody) -> dict[str, Any]:
        try:
            task = container.confirm_natural_schedule(body.preview_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"task": task}

    @app.get("/api/tasks/{task_id}/deliveries", dependencies=auth)
    def task_deliveries(task_id: int) -> dict[str, Any]:
        if container.scheduler_store.get_task(task_id) is None:
            raise HTTPException(status_code=404, detail="task not found")
        return {"deliveries": container.scheduler_store.list_deliveries(task_id=task_id)}

    @app.get("/api/tasks", dependencies=auth)
    def list_tasks() -> dict[str, Any]:
        return {
            "tasks": [t.to_dict() for t in container.scheduler_store.list_tasks()],
            "runs": container.scheduler_store.list_runs(limit=30),
        }

    @app.post("/api/tasks", dependencies=auth)
    def create_task(body: TaskBody) -> dict[str, Any]:
        want_webhook = bool(body.webhook_enabled or body.webhook or body.schedule_type == "webhook")
        try:
            task = container.scheduler_store.create_task(
                body.name, body.prompt, body.schedule_type, body.schedule_expr or "",
                notify=body.notify, webhook_enabled=want_webhook,
                delivery_channel=body.delivery_channel or "",
                delivery_target=body.delivery_target or "",
                missed_policy=body.missed_policy or "run_once",
                missed_grace_seconds=body.missed_grace_seconds if body.missed_grace_seconds is not None else 60,
                delivery_max_attempts=body.delivery_max_attempts if body.delivery_max_attempts is not None else 3,
                delivery_retry_backoff=body.delivery_retry_backoff if body.delivery_retry_backoff is not None else 30.0,
            )
            token: str | None = None
            if want_webhook:
                task, token = _issue_task_webhook(task)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return _webhook_reply(task, token)

    @app.put("/api/tasks/{task_id}", dependencies=auth)
    @app.patch("/api/tasks/{task_id}", dependencies=auth)
    async def update_task_endpoint(task_id: int, body: TaskUpdateBody) -> dict[str, Any]:
        existing = container.scheduler_store.get_task(task_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="task not found")
        fields = body.model_dump(exclude_unset=True)
        if "webhook" in fields:
            hook_alias = fields.pop("webhook")
            if "webhook_enabled" not in fields and hook_alias is not None:
                fields["webhook_enabled"] = bool(hook_alias)
        fields = {k: v for k, v in fields.items() if v is not None or k in ("webhook_enabled",)}
        if not fields:
            return {"task": existing.to_dict()}
        try:
            task = container.scheduler_store.update_task(task_id, **fields)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        if task is None:
            raise HTTPException(status_code=404, detail="task not found")
        token: str | None = None
        if task.webhook_enabled and not task.webhook_token_hash:
            task, token = _issue_task_webhook(task)
        return _webhook_reply(task, token)

    @app.post("/api/tasks/{task_id}/webhook/rotate", dependencies=auth)
    def rotate_task_webhook(task_id: int) -> dict[str, Any]:
        task = container.scheduler_store.get_task(task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="task not found")
        task, token = _issue_task_webhook(task)
        return _webhook_reply(task, token)

    @app.post("/api/webhooks/{token}")
    async def trigger_webhook(token: str, request: Request) -> dict[str, Any]:
        # Public endpoint: authenticated only by the high-entropy per-task token.
        if not isinstance(token, str) or len(token) < WEBHOOK_TOKEN_MIN_LENGTH or len(token) > 256:
            raise HTTPException(status_code=404, detail="webhook not found")
        task = container.scheduler_store.find_task_by_webhook_token(token)
        if task is None or not task.webhook_enabled or not task.webhook_token_hash:
            raise HTTPException(status_code=404, detail="webhook not found")
        if not compare_webhook_hash(task.webhook_token_hash, hash_webhook_token(token)):
            raise HTTPException(status_code=404, detail="webhook not found")
        token_hash = hash_webhook_token(token)
        allowed, retry_after = webhook_limiter.check(token_hash)
        if not allowed:
            raise HTTPException(
                status_code=429, detail="rate limit exceeded",
                headers={"Retry-After": str(max(1, int(retry_after + 0.999)))},
            )
        raw_len = request.headers.get("content-length")
        if raw_len:
            try:
                if int(raw_len) > MAX_WEBHOOK_BODY_BYTES:
                    raise HTTPException(status_code=400, detail="payload too large")
            except ValueError:
                pass
        raw = await request.body()
        if len(raw) > MAX_WEBHOOK_BODY_BYTES:
            raise HTTPException(status_code=400, detail="payload too large")
        message: str | None = None
        if raw.strip():
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                raise HTTPException(status_code=400, detail="invalid JSON payload")
            if not isinstance(payload, dict):
                raise HTTPException(status_code=400, detail="JSON payload must be an object")
            if "message" in payload and payload["message"] is not None:
                if not isinstance(payload["message"], str):
                    raise HTTPException(status_code=400, detail="message must be a string")
                if len(payload["message"]) > MAX_WEBHOOK_MESSAGE_CHARS:
                    raise HTTPException(status_code=400, detail="message is too long (max 4000 characters)")
                message = payload["message"]
        task_for_run = task
        if message and message.strip():
            task_for_run = replace(task, prompt=f"{task.prompt}\n\nرسالة Webhook:\n{message}")
        try:
            record = await container.scheduler.run_task(task_for_run)
        except RuntimeError:
            raise HTTPException(status_code=409, detail="task is already running")
        except Exception:
            raise HTTPException(status_code=500, detail="task execution failed")
        return {"ok": True, "run": _safe_webhook_run(record, token)}

    @app.post("/api/tasks/{task_id}/pause", dependencies=auth)
    def pause_task(task_id: int) -> dict[str, Any]:
        ok = container.scheduler_store.pause_task(task_id)
        if not ok:
            raise HTTPException(status_code=404, detail="active task not found")
        return {"task": container.scheduler_store.get_task(task_id).to_dict()}

    @app.post("/api/tasks/{task_id}/resume", dependencies=auth)
    def resume_task(task_id: int) -> dict[str, Any]:
        try:
            task = container.scheduler_store.resume_task(task_id)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        if not task:
            raise HTTPException(status_code=404, detail="task not found")
        return {"task": task.to_dict()}

    @app.post("/api/tasks/{task_id}/run-now", dependencies=auth)
    async def run_task_now(task_id: int) -> dict[str, Any]:
        try:
            record = await container.scheduler.run_now(task_id)
        except RuntimeError as e:  # already running: never double-execute
            raise HTTPException(status_code=409, detail=str(e))
        if record is None:
            raise HTTPException(status_code=404, detail="task not found")
        return {"run": record}

    @app.delete("/api/tasks/{task_id}", dependencies=auth)
    def delete_task(task_id: int) -> dict[str, Any]:
        return {"deleted": container.scheduler_store.delete_task(task_id)}

    @app.get("/api/tasks/{task_id}/runs", dependencies=auth)
    def task_runs(task_id: int) -> dict[str, Any]:
        return {"runs": container.scheduler_store.list_runs(task_id)}

    @app.get("/api/notifications", dependencies=auth)
    def notifications() -> dict[str, Any]:
        runs = container.scheduler_store.unseen_runs()
        container.scheduler_store.mark_runs_seen([int(r["id"]) for r in runs])
        return {"notifications": runs}

    # ---------------- settings ----------------
    @app.get("/api/settings", dependencies=auth)
    def get_settings() -> dict[str, Any]:
        public = container.public_settings() if hasattr(container, "public_settings") else dict(container.settings)
        return {"settings": public, "workspace": str(container.workspace), "data_dir": str(container.data_dir)}

    @app.put("/api/settings", dependencies=auth)
    def put_settings(body: SettingsBody) -> dict[str, Any]:
        patch = {k: v for k, v in body.model_dump().items() if v is not None}
        result = container.update_settings(patch)
        public = container.public_settings() if hasattr(container, "public_settings") else result
        return {"settings": public}

    # ---------------- session summaries & learning review queue ----------------
    @app.get("/api/summaries", dependencies=auth)
    def list_summaries(session_id: str | None = None) -> dict[str, Any]:
        try:
            rows = container.memory.list_summaries(session_id) if hasattr(container.memory, "list_summaries") else []
            return {"summaries": rows}
        except Exception:
            return {"summaries": []}

    @app.get("/api/sessions/{session_id}/summaries", dependencies=auth)
    def list_session_summaries_route(session_id: str) -> dict[str, Any]:
        if not container.memory.get_session(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        rows = container.memory.list_summaries(session_id) if hasattr(container.memory, "list_summaries") else []
        return {"summaries": rows}

    @app.get("/api/learning/status", dependencies=auth)
    def learning_status() -> dict[str, Any]:
        pending_reviews = 0
        pending_drafts = 0
        try:
            pending_reviews = int((container.memory.memory_summary() or {}).get("pending_reviews") or 0)
        except Exception:
            pass
        try:
            pending_drafts = len(container.memory.list_skill_drafts("pending"))
        except Exception:
            pass
        return {
            "learning_loop_enabled": bool(container.settings.get("learning_loop_enabled", False)),
            "memory_nudges": bool(container.settings.get("memory_nudges", False)),
            "session_summaries": bool(container.settings.get("session_summaries", False)),
            "pending_memory_reviews": pending_reviews,
            "pending_skill_drafts": pending_drafts,
        }

    def _skill_draft_error(exc: Exception) -> HTTPException:
        status = 400
        message = "invalid skill draft operation"
        try:
            from kai_memory import MemoryValidationError, MemoryReviewConflict, MemoryReviewNotFound
            if isinstance(exc, (MemoryReviewNotFound, KeyError, LookupError)):
                status = 404
            elif isinstance(exc, MemoryReviewConflict):
                status = 409
            if isinstance(exc, (MemoryValidationError, MemoryReviewConflict, MemoryReviewNotFound, ValueError)):
                message = getattr(exc, "message", None) or str(exc) or message
        except Exception:
            pass
        return HTTPException(status_code=status, detail=message)

    @app.get("/api/learning/drafts", dependencies=auth)
    def list_learning_drafts(status: str | None = None) -> dict[str, Any]:
        try:
            rows = container.memory.list_skill_drafts(status)
            return {"drafts": rows, "skill_drafts": rows}
        except Exception as exc:
            raise _skill_draft_error(exc)

    @app.post("/api/learning/drafts/{draft_id}/approve", dependencies=auth)
    @app.post("/api/learning/drafts/{draft_id}/refuse", dependencies=auth)
    @app.post("/api/skills/drafts/{draft_id}/approve", dependencies=auth)
    @app.post("/api/skills/drafts/{draft_id}/refuse", dependencies=auth)
    async def decide_learning_draft(draft_id: int, request: Request) -> dict[str, Any]:
        path = request.url.path
        decision = "approved" if path.endswith("/approve") else "refused"
        reason = ""
        reviewer = "user"
        try:
            raw = await request.body()
            if raw:
                body = json.loads(raw.decode("utf-8"))
                if isinstance(body, dict):
                    if isinstance(body.get("reason"), str):
                        reason = body["reason"].strip()[:500]
                    if isinstance(body.get("reviewer"), str) and body["reviewer"].strip():
                        reviewer = body["reviewer"].strip()[:100]
        except Exception:
            raise HTTPException(status_code=400, detail="invalid decision body")
        try:
            draft = container.memory.decide_skill_draft(draft_id, decision, reviewer=reviewer, reason=reason)
        except Exception as exc:
            raise _skill_draft_error(exc)
        if draft is None:
            raise HTTPException(status_code=404, detail="skill draft not found")
        activation = None
        if decision == "approved":
            from kai_api.curator import apply_skill_draft
            activation = apply_skill_draft(container, draft, reason=reason, reviewer=reviewer)
        return {"draft": draft, "activation": activation}

    # ---------------- subagent runs (inspection / resume) ----------------
    @app.get("/api/subagents", dependencies=auth)
    def list_subagent_runs(status: str | None = None) -> dict[str, Any]:
        try:
            return {"runs": container.plans.list_subagent_runs(status=status, limit=100)}
        except Exception:
            return {"runs": []}

    @app.get("/api/subagents/{child_session_id}", dependencies=auth)
    def get_subagent_run(child_session_id: str) -> dict[str, Any]:
        run = container.plans.get_subagent_run(child_session_id)
        if run is None:
            raise HTTPException(status_code=404, detail="subagent run not found")
        return {"run": run}

    @app.post("/api/subagents/{child_session_id}/resume", dependencies=auth)
    async def resume_subagent_route(child_session_id: str) -> dict[str, Any]:
        run = container.plans.get_subagent_run(child_session_id)
        if run is None:
            raise HTTPException(status_code=404, detail="subagent run not found")
        updated = await container.resume_subagent(child_session_id)
        return {"run": updated or run}

    # ---------------- standalone zero-context RPC turn ----------------
    @app.post("/api/rpc/turn", dependencies=auth)
    async def rpc_turn_route(body: RpcTurnBody) -> dict[str, Any]:
        from kai_agents.rpc_turn import run_rpc_turn
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}\.py$", body.script) or ".." in body.script:
            raise HTTPException(status_code=400, detail="script must be a safe .py file name inside rpc_scripts")
        base = container.data_dir / "rpc_scripts"
        result = await run_rpc_turn(
            base / body.script, body.arguments or {}, container,
            allow_execute=bool(body.allow_execute is True),
            allowed_tools=body.allowed_tools, timeout=30.0, allow_dir=base,
            workspace=str(container.workspace),
        )
        return result

    # ---------------- insights & analytics ----------------
    @app.get("/api/insights", dependencies=auth)
    def insights(days: str = "7") -> dict[str, Any]:
        try:
            value = int(days)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="days must be 7, 30 or 90")
        if value not in (7, 30, 90):
            raise HTTPException(status_code=400, detail="days must be 7, 30 or 90")
        try:
            from kai_memory.insights import compute_insights
            return compute_insights(container.memory, value)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception:
            raise HTTPException(status_code=500, detail="insights calculation failed")

    # ---------------- plugins ----------------
    @app.get("/api/plugins", dependencies=auth)
    def list_plugins() -> dict[str, Any]:
        return {"plugins": container.plugins.list_plugins()}

    @app.post("/api/plugins/install", dependencies=auth)
    def install_plugin(body: dict[str, Any]) -> dict[str, Any]:
        from kai_api.plugins import PluginError, PluginNotFound
        path = body.get("path") if isinstance(body, dict) else None
        if not isinstance(path, str) or not path.strip():
            raise HTTPException(status_code=400, detail="path is required")
        overwrite = body.get("overwrite") is True
        try:
            info = container.plugins.install(path.strip(), overwrite=overwrite)
        except PluginNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except PluginError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, "plugin": info}

    @app.delete("/api/plugins/{plugin_id}", dependencies=auth)
    def uninstall_plugin(plugin_id: str) -> dict[str, Any]:
        from kai_api.plugins import PluginError, PluginNotFound
        try:
            container.plugins.uninstall(plugin_id)
        except PluginNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except PluginError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, "deleted": True, "id": plugin_id}

    @app.post("/api/plugins/{plugin_id}/enable", dependencies=auth)
    def enable_plugin(plugin_id: str) -> dict[str, Any]:
        from kai_api.plugins import PluginError, PluginNotFound
        try:
            info = container.plugins.set_enabled(plugin_id, True)
        except PluginNotFound:
            raise HTTPException(status_code=404, detail="plugin not found")
        except PluginError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, "id": info["id"], "enabled": True, "plugin": info}

    @app.post("/api/plugins/{plugin_id}/disable", dependencies=auth)
    def disable_plugin(plugin_id: str) -> dict[str, Any]:
        from kai_api.plugins import PluginError, PluginNotFound
        try:
            info = container.plugins.set_enabled(plugin_id, False)
        except PluginNotFound:
            raise HTTPException(status_code=404, detail="plugin not found")
        except PluginError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, "id": info["id"], "enabled": False, "plugin": info}

    # ---------------- importers ----------------
    @app.get("/api/import/sources", dependencies=auth)
    def import_sources() -> dict[str, Any]:
        from kai_api.importers import list_sources
        return {"sources": list_sources(container.data_dir)}

    @app.post("/api/import/preview", dependencies=auth)
    def import_preview(body: ImportPreviewBody) -> dict[str, Any]:
        from kai_api.importers import ImportSourceError, preview_import
        try:
            return preview_import(body.source, container.data_dir)
        except ImportSourceError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception:
            raise HTTPException(status_code=400, detail="import preview failed")

    @app.post("/api/import/apply", dependencies=auth)
    def import_apply(body: ImportApplyBody) -> dict[str, Any]:
        from kai_api.importers import ImportConfirmationRequired, ImportSourceError, apply_import
        try:
            return apply_import(body.source, container.data_dir, container, confirm=body.confirm is True,
                                overwrite=body.overwrite is True)
        except ImportConfirmationRequired as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except ImportSourceError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception:
            raise HTTPException(status_code=400, detail="import apply failed")

    # ---------------- trajectories ----------------
    @app.post("/api/trajectories/export", dependencies=auth)
    def export_trajectories_route(body: TrajectoryExportBody | None = None) -> dict[str, Any]:
        opts = body or TrajectoryExportBody()
        try:
            return container.export_trajectories(
                compress=bool(opts.compress), session_id=opts.session_id,
                include_subagents=bool(opts.include_subagents),
            )
        except Exception:
            raise HTTPException(status_code=500, detail="trajectory export failed")

    @app.get("/api/trajectories", dependencies=auth)
    def list_trajectories() -> dict[str, Any]:
        try:
            from kai_agents.trajectories import list_trajectory_files
            return {"trajectories": list_trajectory_files(container.data_dir)}
        except Exception:
            return {"trajectories": []}

    # ---------------- approval leases ----------------
    def _lease_store():
        store = getattr(container, "approval_leases", None)
        if store is None:
            raise HTTPException(status_code=400, detail="approval leases are not available")
        return store

    def _lease_error(exc: Exception) -> HTTPException:
        status = 400
        try:
            from kai_memory.leases import LeaseError
            if isinstance(exc, (LeaseError, ValueError)):
                return HTTPException(status_code=status, detail=str(exc) or "invalid lease operation")
        except Exception:
            pass
        return HTTPException(status_code=status, detail="invalid lease operation")

    @app.post("/api/approval-leases", dependencies=auth)
    @app.post("/api/leases", dependencies=auth)
    def create_lease(body: ApprovalLeaseBody) -> dict[str, Any]:
        try:
            ttl_value = body.ttl_seconds
            if ttl_value == 300 and body.ttl is not None:
                ttl_value = body.ttl
            if ttl_value == 300 and body.duration_seconds is not None:
                ttl_value = body.duration_seconds
            lease = _lease_store().create_lease(
                tool=body.tool or "*", session_id=body.session_id or "*", level=body.level,
                ttl_seconds=ttl_value, reason=body.reason,
            )
            return {"lease": lease, **lease}
        except Exception as exc:
            raise _lease_error(exc)

    @app.get("/api/approval-leases", dependencies=auth)
    @app.get("/api/leases", dependencies=auth)
    def list_leases(session_id: str | None = None, active_only: bool = True) -> dict[str, Any]:
        try:
            items = _lease_store().list_leases(include_inactive=not active_only)
            if session_id:
                items = [x for x in items if str(x.get("session_id") or "*") in ("*", str(session_id))]
            return {"leases": items}
        except Exception:
            return {"leases": []}

    @app.post("/api/approval-leases/revoke-all", dependencies=auth)
    @app.post("/api/leases/revoke-all", dependencies=auth)
    async def revoke_all_leases(request: Request, session_id: str | None = None) -> dict[str, Any]:
        body_sid = None
        try:
            raw = await request.body()
            if raw:
                data = json.loads(raw.decode("utf-8"))
                if isinstance(data, dict) and isinstance(data.get("session_id"), str):
                    body_sid = data["session_id"]
        except Exception:
            body_sid = None
        try:
            count = _lease_store().revoke_all(session_id=session_id or body_sid)
            return {"revoked": count}
        except Exception as exc:
            raise _lease_error(exc)

    @app.delete("/api/approval-leases/{lease_id}", dependencies=auth)
    @app.delete("/api/leases/{lease_id}", dependencies=auth)
    def revoke_lease(lease_id: int) -> dict[str, Any]:
        try:
            lease = _lease_store().revoke_lease(lease_id)
            if lease is None:
                raise HTTPException(status_code=404, detail="lease not found")
            return {"revoked": True, "lease": lease}
        except HTTPException:
            raise
        except Exception as exc:
            raise _lease_error(exc)

    # ---------------- DM pairing ----------------
    def _pairing_store():
        try:
            adapter = container.channels.telegram if container.channels is not None else None
            store = getattr(adapter, "pairing", None) if adapter is not None else None
            if store is not None:
                return store
        except Exception:
            pass
        raise HTTPException(status_code=400, detail="pairing is not available")

    @app.get("/api/pairing", dependencies=auth)
    @app.get("/api/telegram/pairing", dependencies=auth)
    def list_pairing(include_inactive: bool = False) -> dict[str, Any]:
        try:
            return {"codes": _pairing_store().list_codes(include_inactive=include_inactive)}
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=400, detail="cannot list pairing codes")

    @app.post("/api/pairing", dependencies=auth)
    @app.post("/api/pairing/issue", dependencies=auth)
    @app.post("/api/telegram/pairing", dependencies=auth)
    def issue_pairing(body: PairingIssueBody) -> dict[str, Any]:
        try:
            issued = _pairing_store().issue(body.user_id, body.chat_id, ttl_seconds=body.ttl_seconds)
            return issued
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or "cannot issue pairing code")

    @app.delete("/api/pairing/{code_id}", dependencies=auth)
    def revoke_pairing(code_id: int) -> dict[str, Any]:
        try:
            revoked = _pairing_store().revoke(code_id)
        except HTTPException:
            raise
        except Exception:
            revoked = False
        if not revoked:
            raise HTTPException(status_code=404, detail="pairing code not found")
        return {"revoked": True}

    @app.post("/api/pairing/redeem", dependencies=auth)
    def redeem_pairing(body: PairingRedeemBody) -> dict[str, Any]:
        try:
            ok, info = _pairing_store().redeem(body.code, body.user_id, chat_id=body.chat_id)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=400, detail="pairing failed")
        if not ok:
            raise HTTPException(status_code=400, detail=str(info.get("error") or "invalid pairing code"))
        return {"ok": True, "paired": info, **info}

    # ---------------- optional user profile provider ----------------
    @app.get("/api/user-profile", dependencies=auth)
    def user_profile_status() -> dict[str, Any]:
        cfg = container.settings.get("user_profile_provider") or {}
        if not isinstance(cfg, dict):
            cfg = {}
        env_name = str(cfg.get("api_key_env") or "KAI_USER_PROFILE_API_KEY")
        has_key = bool(str(cfg.get("api_key") or "").strip() or os.environ.get(env_name))
        return {
            "enabled": bool(cfg.get("enabled", False)),
            "configured": bool(cfg.get("base_url") and has_key),
            "base_url": str(cfg.get("base_url") or ""),
            "user_id": str(cfg.get("user_id") or "default"),
            "api_key_set": has_key,
        }

    @app.post("/api/user-profile/test", dependencies=auth)
    async def user_profile_test() -> dict[str, Any]:
        from kai_core.user_profile import UserProfileClient
        cfg = container.settings.get("user_profile_provider") or {}
        try:
            return await UserProfileClient(cfg if isinstance(cfg, dict) else {}).fetch_profile_async()
        except Exception as exc:
            return {"ok": False, "error": f"profile request failed ({type(exc).__name__})"}

    # ---------------- media tools (image / tts / stt) ----------------
    @app.get("/api/media/config", dependencies=auth)
    def media_config_get() -> dict[str, Any]:
        from kai_tools.media import media_public
        return {"media": media_public(container.settings)}

    @app.put("/api/media/config", dependencies=auth)
    def media_config_put(payload: dict[str, Any]) -> dict[str, Any]:
        from kai_core.feature_settings import validate_media_providers
        patch = payload.get("media") if isinstance(payload.get("media"), dict) else payload
        if not isinstance(patch, dict):
            raise HTTPException(status_code=400, detail="media config must be an object")
        current = container.settings.get("media_providers") if isinstance(container.settings.get("media_providers"), dict) else {}
        merged = {}
        for cap in ("image", "tts", "stt"):
            base = dict((current.get(cap) if isinstance(current.get(cap), dict) else {}))
            incoming = patch.get(cap)
            if incoming is not None:
                if not isinstance(incoming, dict):
                    raise HTTPException(status_code=400, detail="capability config must be an object")
                for key, value in incoming.items():
                    if key == "api_key" and value in ("", None):
                        continue
                    if key == "api_key" and isinstance(value, str) and value == "[REDACTED]":
                        continue
                    base[key] = value
            merged[cap] = base
        normalized = validate_media_providers(merged)
        if normalized is None:
            raise HTTPException(status_code=400, detail="invalid media provider configuration")
        container.update_settings({"media_providers": normalized})
        from kai_tools.media import media_public
        return {"media": media_public(container.settings)}

    @app.get("/api/media/files", dependencies=auth)
    def media_files_list() -> dict[str, Any]:
        base = container.data_dir / "media"
        files: list[dict[str, Any]] = []
        if base.is_dir() and not base.is_symlink():
            for path in sorted(base.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)[:200]:
                if path.is_file() and not path.is_symlink():
                    files.append({"name": path.name, "relative_path": f"media/{path.name}",
                                  "size": path.stat().st_size, "modified_at": path.stat().st_mtime,
                                  "mime": __import__("mimetypes").guess_type(path.name)[0] or "application/octet-stream"})
        return {"files": files}

    @app.get("/api/media/files/{name}", dependencies=auth)
    def media_file_get(name: str) -> Any:
        import mimetypes as _mt
        safe_re = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
        if not isinstance(name, str) or not safe_re.match(name) or ".." in name or "/" in name or "\\" in name:
            raise HTTPException(status_code=400, detail="invalid media file name")
        allowed_ext = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp3", ".wav", ".ogg"}
        ext = Path(name).suffix.lower()
        if ext not in allowed_ext:
            raise HTTPException(status_code=400, detail="unsupported media file type")
        base = (container.data_dir / "media").resolve()
        target = container.data_dir / "media" / name
        if target.is_symlink():
            raise HTTPException(status_code=404, detail="media file not found")
        try:
            resolved = target.resolve(strict=True)
            resolved.relative_to(base)
        except Exception:
            raise HTTPException(status_code=404, detail="media file not found")
        if not resolved.is_file():
            raise HTTPException(status_code=404, detail="media file not found")
        media_type = _mt.guess_type(resolved.name)[0] or "application/octet-stream"
        return Response(content=resolved.read_bytes(), media_type=media_type,
                        headers={"Content-Disposition": f'inline; filename="{name}"',
                                 "X-Content-Type-Options": "nosniff"})

    def _run_media_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
        from kai_core.tools import ToolContext
        tool = container.tools.get(name)
        try:
            result = asyncio.run(tool.execute(args, ToolContext(workspace=str(container.workspace), allowed_roots=[str(r) for r in (container.settings.get("allowed_roots") or [])])))
        except Exception:
            return {"ok": False, "error": f"{name} failed"}
        out = {"ok": bool(result.ok), "error": result.error or None, "metadata": dict(result.metadata or {})}
        if result.ok:
            try:
                out.update(json.loads(result.output))
            except Exception:
                out["output"] = result.output
        return out

    @app.post("/api/media/image", dependencies=auth)
    async def media_image(body: dict[str, Any]) -> dict[str, Any]:
        return await asyncio.to_thread(_run_media_tool, "generate_image", {"prompt": body.get("prompt") or "", **({"size": body["size"]} if body.get("size") else {})})

    @app.post("/api/media/tts", dependencies=auth)
    async def media_tts(body: dict[str, Any]) -> dict[str, Any]:
        args = {"text": body.get("text") or ""}
        if body.get("voice"):
            args["voice"] = str(body["voice"])
        if body.get("format"):
            args["format"] = str(body["format"])
        return await asyncio.to_thread(_run_media_tool, "text_to_speech", args)

    @app.post("/api/media/stt", dependencies=auth)
    async def media_stt(body: dict[str, Any]) -> dict[str, Any]:
        args = {"path": body.get("path") or ""}
        if body.get("language"):
            args["language"] = str(body["language"])
        return await asyncio.to_thread(_run_media_tool, "transcribe_audio", args)

    @app.get("/api/usage/summary", dependencies=auth)
    def usage_summary(days: str = "7") -> dict[str, Any]:
        try:
            value = int(days)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="days must be 7, 30 or 90")
        if value not in (7, 30, 90):
            raise HTTPException(status_code=400, detail="days must be 7, 30 or 90")
        from kai_memory.insights import compute_insights
        try:
            return compute_insights(container.memory, value)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception:
            raise HTTPException(status_code=500, detail="usage summary failed")

    @app.get("/api/backup/preview", dependencies=auth)
    def backup_preview() -> dict[str, Any]:
        from kai_api.backup import preview_backup
        return preview_backup(container.data_dir)

    @app.get("/api/commands/shortcuts", dependencies=auth)
    def command_shortcuts() -> dict[str, Any]:
        return {"shortcuts": [
            {"id": "quick_switch", "keys": "Ctrl+P", "keys_mac": "Cmd+P", "scope": "global",
             "description": "فتح الموجه السريع بين البوتات والمواضيع والغرف · Open quick switcher"},
            {"id": "toggle_terminal", "keys": "Ctrl+`", "keys_mac": "Cmd+`", "scope": "global",
             "description": "فتح/إغلاق لوحة الطرفية · Toggle terminal panel"},
            {"id": "send", "keys": "Enter", "keys_mac": "Enter", "scope": "composer",
             "description": "إرسال الرسالة · Send message"},
            {"id": "newline", "keys": "Shift+Enter", "keys_mac": "Shift+Enter", "scope": "composer",
             "description": "سطر جديد · Insert newline"},
            {"id": "complete", "keys": "Tab", "keys_mac": "Tab", "scope": "composer",
             "description": "إكمال الأوامر والإشارات · Complete commands and mentions"},
            {"id": "cancel", "keys": "Esc", "keys_mac": "Esc", "scope": "global",
             "description": "إلغاء/رجوع/إغلاق اللوحة · Cancel, go back or close panel"},
            {"id": "stop_run", "keys": "Ctrl+C", "keys_mac": "Cmd+C", "scope": "run",
             "description": "إيقاف الدور الجاري دون إغلاق الجلسة · Stop the active run"},
            {"id": "history", "keys": "Up/Down", "keys_mac": "Up/Down", "scope": "composer",
             "description": "استعراض سجل الرسائل · Browse input history"},
            {"id": "help", "keys": "?", "keys_mac": "?", "scope": "composer",
             "description": "عرض المساعدة عند فراغ الإدخال · Show help when input is empty"},
        ]}

    # ---------------- files ----------------
    @app.post("/api/upload", dependencies=auth)
    async def upload(file: UploadFile = File(...)) -> dict[str, Any]:
        raw_name = Path(file.filename or "file").name.strip().rstrip(". ")
        if not raw_name or raw_name in (".", ".."):
            raw_name = "file"
        safe = re.sub(r"[^\w.\- ()\u0600-\u06FF]", "_", raw_name).strip(" .") or "file"
        uploads = container.workspace / "uploads"
        uploads.mkdir(parents=True, exist_ok=True)
        dest = uploads / safe
        # Read at most limit+1 bytes so an oversized upload cannot exhaust memory.
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="file too large (max 25 MB)")
        dest.write_bytes(data)
        return {"name": safe, "path": str(dest), "relative_path": f"uploads/{safe}", "size": len(data)}

    # ---------------- WebSockets ----------------
    @app.websocket("/ws/chat")
    async def ws_chat(ws: WebSocket) -> None:
        if not origin_allowed(ws.headers.get("origin")):
            await ws.close(code=4403)
            return
        if not check_token(ws.query_params.get("token")):
            await ws.close(code=4401)
            return
        await ws.accept()
        send_lock = asyncio.Lock()
        pending: dict[str, asyncio.Future[bool]] = {}
        state: dict[str, Any] = {"task": None, "cancel": None}

        async def send(data: dict[str, Any]) -> None:
            async with send_lock:
                try:
                    await ws.send_json(data)
                except Exception:
                    pass

        async def approval_cb(req: Any) -> bool:
            # Unique wire id: model tool_call ids are not globally unique (two children
            # or two turns can reuse "c1"), so key pending approvals by a fresh suffix.
            req_key = f"{req.id}:{uuid.uuid4().hex[:6]}"
            fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
            pending[req_key] = fut
            await send({"type": "approval_required", "id": req_key, "tool_call_id": req.id, "tool": req.tool,
                        "summary": req.summary, "arguments": req.arguments, "level": req.level,
                        "session_id": getattr(req, "session_id", None) or state.get("session_id")})
            approved = False
            cancel_ev = state.get("cancel")
            try:
                if cancel_ev is not None:
                    cancel_wait = asyncio.ensure_future(cancel_ev.wait())
                    try:
                        done, _ = await asyncio.wait({fut, cancel_wait}, timeout=300,
                                                     return_when=asyncio.FIRST_COMPLETED)
                        if fut in done and not fut.cancelled():
                            approved = bool(fut.result())
                        else:
                            approved = False
                        if not fut.done():
                            fut.cancel()
                    finally:
                        cancel_wait.cancel()
                        with suppress(asyncio.CancelledError):
                            await cancel_wait
                else:
                    approved = bool(await asyncio.wait_for(fut, timeout=300))
            except (asyncio.TimeoutError, asyncio.CancelledError):
                approved = False
            except Exception:
                approved = False
            finally:
                pending.pop(req_key, None)
            await send({"type": "approval_resolved", "id": req_key, "approved": bool(approved)})
            return bool(approved)

        async def run_turn(payload: dict[str, Any]) -> None:
            sid = payload.get("session_id") or uuid.uuid4().hex[:16]
            raw_bot_id = payload.get("bot_id")
            bot_id = None if raw_bot_id in (None, "") else str(raw_bot_id)
            cancel = asyncio.Event()
            state["cancel"] = cancel
            state["session_id"] = sid
            try:
                async for ev in container.run_chat(
                    sid, str(payload.get("text") or ""), approval_callback=approval_cb,
                    model=payload.get("model"), agent_mode=bool(payload.get("agent_mode", True)),
                    cancel_event=cancel, skill_names=payload.get("skill_names") or None,
                    bot_id=bot_id,
                ):
                    await send(ev)
            except Exception as e:  # never leave the client hanging
                bot_err = None
                try:
                    from kai_bots import BotError
                    if isinstance(e, BotError):
                        bot_err = e
                except Exception:
                    pass
                if bot_err is not None:
                    await send({"type": "error", "code": bot_err.code, "message": bot_err.message})
                else:
                    # Do not echo exception text: provider/tool errors can embed URLs,
                    # response bodies or secrets. The type name is enough to correlate logs.
                    await send({"type": "error", "code": "internal_error",
                                "message": f"internal error ({type(e).__name__})"})
                await send({"type": "done", "content": "", "session_id": sid, "bot_id": bot_id})
            finally:
                state["task"] = None
                state["cancel"] = None
                state["session_id"] = None

        try:
            while True:
                try:
                    msg = await ws.receive_json()
                except Exception:
                    break
                mtype = msg.get("type")
                if mtype == "user_message":
                    if not str(msg.get("text") or "").strip():
                        await send({"type": "error", "code": "empty_message", "message": "Message is empty"})
                        continue
                    if state["task"] is not None and not state["task"].done():
                        await send({"type": "error", "code": "run_in_progress", "message": "A run is already in progress"})
                        continue
                    state["task"] = asyncio.create_task(run_turn(msg))
                elif mtype == "approval_response":
                    fut = pending.get(str(msg.get("id")))
                    if fut is not None and not fut.done():
                        fut.set_result(bool(msg.get("approved")))
                elif mtype == "cancel":
                    if state["cancel"] is not None:
                        state["cancel"].set()
                elif mtype == "ping":
                    await send({"type": "pong"})
        except WebSocketDisconnect:
            pass
        finally:
            if state["cancel"] is not None:
                state["cancel"].set()
            task = state["task"]
            if task is not None and not task.done():
                task.cancel()

    @app.websocket("/ws/notifications")
    async def ws_notifications(ws: WebSocket) -> None:
        if not origin_allowed(ws.headers.get("origin")):
            await ws.close(code=4403)
            return
        if not check_token(ws.query_params.get("token")):
            await ws.close(code=4401)
            return
        await ws.accept()
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        container.notify_queues.add(q)
        try:
            while True:
                try:
                    item = await asyncio.wait_for(q.get(), timeout=20.0)
                    await ws.send_json(item)
                except asyncio.TimeoutError:
                    await ws.send_json({"type": "ping"})
        except (WebSocketDisconnect, Exception):
            pass
        finally:
            container.notify_queues.discard(q)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": f"internal error: {type(exc).__name__}"})

    # ---------------- static web app ----------------
    if dist.is_dir() and (dist / "index.html").exists():
        app.mount("/", StaticFiles(directory=str(dist), html=True), name="web")

    return app
