"""Bot dispatcher: builds a bot-scoped AgentLoop and runs chat turns."""
from __future__ import annotations

import uuid
from typing import Any, AsyncIterator

from kai_core import ContextManager
from kai_core.feature_settings import agent_feature_kwargs
from kai_core.agent import AgentLoop
from kai_core.permissions import PermissionEngine
from kai_tools import ToolRegistry
from kai_tools.builtin.skills import SkillViewTool, SkillsListTool

from .errors import BotValidationError
from .persona import BotSkillView, bot_skill_provider, build_persona_prompt
from .profile import BotProfile


class BotDispatcher:
    def __init__(self, container: Any, service: Any) -> None:
        self.container = container
        self.service = service
        self._active_loops: dict[str, Any] = {}

    # ------------------------------------------------------------ resolution helpers
    def _resolve_profile(self, bot_id: BotProfile | str | None) -> BotProfile:
        if isinstance(bot_id, BotProfile):
            return bot_id
        return self.service.resolve_bot(bot_id)

    def _model_ref(self, profile: BotProfile, requested_model: str | None = None) -> str | None:
        if profile.provider and profile.model:
            return f"{profile.provider}:{profile.model}"
        if profile.model:
            return str(profile.model)
        if profile.provider:
            router = self.container.router
            active_p = getattr(router, "active_provider", "")
            active_m = getattr(router, "active_model", "")
            if active_p == profile.provider and active_m:
                return f"{profile.provider}:{active_m}"
            prov = router.providers().get(profile.provider)
            models = getattr(prov, "default_models", None) if prov is not None else None
            if isinstance(models, (list, tuple)) and models:
                return f"{profile.provider}:{models[0]}"
            store = getattr(self.container, "provider_store", None)
            cfg = store.get(profile.provider) if store is not None else None
            if cfg is not None and getattr(cfg, "models", None):
                return f"{profile.provider}:{cfg.models[0]}"
            return None
        if requested_model:
            return self.container._model_ref(requested_model)
        # No explicit request model and no bot-specific model: let AgentLoop
        # resolve the active model (or apply task routing when enabled).
        return None

    def _runtime(self, profile: BotProfile) -> tuple[Any, BotSkillView, ToolRegistry, list[str]]:
        workspace = self.service.workspace_for(profile, create=True)
        skill_view = bot_skill_provider(profile, self.container.skills)
        base_tools = self.container.tools
        known = base_tools.names()
        if profile.allowed_tools is None:
            allowed_names = known
        else:
            allowed_set = set(profile.allowed_tools)
            allowed_names = [n for n in known if n in allowed_set]
        view = ToolRegistry()
        for name in allowed_names:
            if name == "skills_list":
                view.register(SkillsListTool(skill_view))
            elif name == "skill_view":
                view.register(SkillViewTool(skill_view))
            else:
                view.register(base_tools.get(name))
        return workspace, skill_view, view, list(allowed_names)

    def _auto_approve_for(self, profile: BotProfile, auto_approve: set[str] | None) -> set[str]:
        if profile.approval_policy == "always_ask":
            return set()
        if auto_approve is not None:
            return set(auto_approve)
        override = self.container._auto_approve_var.get()
        if override is not None:
            return set(override)
        return set(self.container.settings.get("auto_approve") or [])

    # ------------------------------------------------------------ loop building
    def build_loop(
        self,
        bot_id: BotProfile | str | None = None,
        *,
        approval_callback: Any = None,
        max_steps: int | None = None,
        max_seconds: float | None = None,
        auto_approve: set[str] | None = None,
        skills_auto_route: bool | None = None,
        skills: Any | None = None,
        routing_enabled: bool | None = None,
        routing_chains: dict[str, list[str]] | None = None,
        memory_recall_tokens: int | None = None,
        tool_allowlist: set[str] | frozenset[str] | list[str] | tuple[str, ...] | None = None,
    ) -> AgentLoop:
        profile = self._resolve_profile(bot_id)
        workspace, skill_view, tools_view, allowed_names = self._runtime(profile)
        if tool_allowlist is not None:
            # Session/TUI filtering: a per-call registry view that never mutates
            # the shared container registry or user settings. Bot profile limits
            # still apply first, so this can only narrow, never widen, tools.
            allow = {str(name) for name in tool_allowlist}
            excluded = set(tools_view.names()) - allow
            if excluded:
                tools_view = tools_view.without(excluded)
            allowed_names = [name for name in allowed_names if name in allow]
        if skills is not None:
            # Explicit override still cannot escape the bot's skill scope.
            skill_view = bot_skill_provider(profile, skills)
        auto_set = self._auto_approve_for(profile, auto_approve)
        permissions = PermissionEngine(
            workspace=str(workspace),
            auto_approve=auto_set,
            approval_callback=approval_callback,
            lease_store=getattr(self.container, "approval_leases", None),
        )
        settings = self.container.settings
        if profile.is_default:
            allowed_roots = [str(r) for r in (settings.get("allowed_roots") or [])]
        else:
            # Non-default bots are jailed to their own workspace even if the
            # global settings list extra allowed roots.
            allowed_roots = []
        if skills_auto_route is None:
            skills_auto_route = bool(settings.get("skills_auto_route", True))
        if routing_enabled is None:
            routing_enabled = bool(settings.get("routing_enabled", False))
        if routing_chains is None:
            routing_chains = settings.get("routing_chains") if isinstance(settings.get("routing_chains"), dict) else {}
        if memory_recall_tokens is None:
            memory_recall_tokens = int(settings.get("memory_recall_tokens", 600))
        loop = AgentLoop(
            router=self.container.router,
            tools=tools_view,
            memory=self.container.memory,
            permissions=permissions,
            context=ContextManager(max_context_tokens=int(settings.get("max_context_tokens", 24000))),
            workspace=str(workspace),
            allowed_roots=allowed_roots,
            max_steps=int(max_steps or settings.get("max_steps", 12)),
            max_seconds=float(max_seconds or settings.get("max_seconds", 180)),
            max_tool_calls=int(settings.get("max_tool_calls", 24)),
            max_tokens=int(settings.get("max_tokens", 60000)),
            temperature=float(settings.get("temperature", 0.7)),
            max_output_tokens=int(settings.get("max_output_tokens", 2048)),
            skill_provider=skill_view,
            skills_auto_route=bool(skills_auto_route),
            extra_system=build_persona_prompt(profile),
            routing_enabled=bool(routing_enabled),
            routing_chains=routing_chains,
            memory_recall_tokens=int(memory_recall_tokens),
            model_prices=settings.get("model_prices") if isinstance(settings.get("model_prices"), dict) else {},
            **agent_feature_kwargs(settings),
        )
        loop._bot_profile = profile  # informational for callers/tests
        loop._bot_tool_names = allowed_names
        return loop

    # Backwards-friendly alias
    make_loop = build_loop

    # ------------------------------------------------------------ chat
    async def chat(
        self,
        bot_id: BotProfile | str | None = None,
        session_key: str = "",
        text: str = "",
        *,
        approval_callback: Any = None,
        model: str | None = None,
        agent_mode: bool = True,
        cancel_event: Any = None,
        skill_names: list[str] | None = None,
        auto_approve: set[str] | None = None,
        channel: str = "chat",
        chat_id: str | None = None,
        external_bot_id: str | None = None,
        session_source: str = "chat",
        skills_auto_route: bool | None = None,
        tool_allowlist: set[str] | frozenset[str] | list[str] | tuple[str, ...] | None = None,
        retry: bool = False,
        submission_id: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        profile = self._resolve_profile(
            bot_id if bot_id is not None else self.service.resolve_bot(
                None, channel=None if channel == "chat" else channel,
                external_bot_id=external_bot_id, chat_id=chat_id if channel != "chat" else None,
            )
        )
        if channel == "chat":
            sid = str(session_key or uuid.uuid4().hex[:16])
            self.service.prepare_session(sid, profile.id, title=(text or "")[:80], session_source=session_source)
        else:
            sid = self.service.resolve_channel_session(
                profile.id, channel, str(chat_id if chat_id is not None else session_key),
                title=(text or "")[:80],
            )
        loop = self.build_loop(
            profile, approval_callback=approval_callback, auto_approve=auto_approve,
            skills_auto_route=skills_auto_route, tool_allowlist=tool_allowlist,
        )
        model_ref = self._model_ref(profile, model)
        workspace, skill_view, tools_view, allowed_roots = (
            loop.workspace, loop.skill_provider, loop.tools, loop.allowed_roots
        )
        bot_ctx = {
            "bot_id": profile.id,
            "profile": profile,
            "workspace": workspace,
            "tools": tools_view,
            "skill_provider": skill_view,
            "allowed_roots": allowed_roots,
            "auto_approve": set(loop.permissions.auto_approve),
            "model_ref": model_ref,
        }
        ctx_var = getattr(self.container, "_bot_context_var", None)
        token = ctx_var.set(bot_ctx) if ctx_var is not None else None
        active_key = str(session_key or sid)
        self._active_loops[active_key] = loop
        self._active_loops[str(sid)] = loop
        try:
            async for ev in loop.run(
                sid, text, model_ref=model_ref, agent_mode=agent_mode,
                cancel_event=cancel_event, skill_names=skill_names,
                session_source=session_source, bot_id=profile.id,
                retry=retry, submission_id=submission_id,
            ):
                yield ev
        finally:
            for k in (active_key, str(sid)):
                if self._active_loops.get(k) is loop:
                    self._active_loops.pop(k, None)
            if ctx_var is not None and token is not None:
                ctx_var.reset(token)

    def steer_active(self, session_key: str, text: str) -> bool:
        key = str(session_key or "")
        loop = self._active_loops.get(key)
        if loop is None:
            # fallback: if exactly one active loop, steer it
            vals = list({id(v): v for v in self._active_loops.values()}.values())
            if len(vals) == 1:
                loop = vals[0]
        if loop is None:
            return False
        return bool(loop.steer(text))

    async def chat_once(
        self, bot_id: BotProfile | str | None, session_key: str, text: str, *,
        model: str | None = None, agent_mode: bool = True, skill_names: list[str] | None = None,
        channel: str = "chat", chat_id: str | None = None,
    ) -> dict[str, Any]:
        profile = self._resolve_profile(bot_id)
        content = ""
        events: list[dict[str, Any]] = []
        sid = ""
        async for ev in self.chat(
            profile, session_key, text, model=model, agent_mode=agent_mode,
            skill_names=skill_names, channel=channel, chat_id=chat_id,
        ):
            if ev.get("type") == "token":
                content += ev.get("text") or ""
            elif ev.get("type") == "done":
                content = ev.get("content") or content
                sid = ev.get("session_id") or sid
            elif ev.get("type") in ("tool_call", "tool_result", "error"):
                events.append(ev)
        return {"content": content, "events": events, "session_id": sid, "bot_id": profile.id}


__all__ = ["BotDispatcher"]
