"""KAI Agent Loop.

One user turn -> bounded ReAct loop (model -> tools -> model ...) -> final answer.
Emits plain dict events; consumers (CLI, WebSocket gateway) translate them.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import time
import uuid
from contextlib import suppress
from typing import Any, AsyncIterator

from .budget import RunBudget
from .context import ContextManager, estimate_tokens
from .error_policy import classify_exception
from .compression import CompressionError, history_tokens, llm_summarize, plan_compression
from .effect_fence import EffectFence
from .errors import KaiError
from .evidence import EvidenceLedger
from .feature_settings import (
    parse_bool,
    validate_compression_ratio,
    validate_keep_recent,
    validate_model_fallback,
    validate_nudge_interval,
    validate_user_profile_provider,
)
from .user_profile import UserProfileClient
from .prompt import (
    SKILL_INSTRUCTIONS_CHAR_BUDGET,
    SKILLS_INDEX_TOKEN_BUDGET,
    build_system_prompt,
    format_tool_result_for_model,
    messages_for_model,
)
from .skill_router import RouteDecision, SkillRouter, route_skills
from .task_router import (
    TaskRouteDecision,
    TaskRouter,
    default_routing_chains,
    select_chain_entry,
    validate_routing_chains,
)
from .permissions import PermissionEngine
from .pricing import estimate_cost, validate_model_prices
from .router import ModelRouter
from .types import Message, ModelResponse, ResponseDone, TextDelta, ToolCall, ToolResult, Usage

# Retries only happen before any token was streamed, so the user never sees duplicated text.
# The retryable-code set and local-error classification live in kai_core.error_policy.


class AgentLoop:
    def __init__(
        self,
        *,
        router: ModelRouter,
        tools: Any,
        memory: Any | None = None,
        permissions: PermissionEngine | None = None,
        context: ContextManager | None = None,
        workspace: str = ".",
        allowed_roots: list[str] | None = None,
        max_steps: int = 12,
        max_seconds: float = 180.0,
        max_tool_calls: int = 24,
        max_tokens: int = 60000,
        temperature: float = 0.7,
        max_output_tokens: int = 2048,
        skill_provider: Any | None = None,
        skills_auto_route: bool = True,
        skill_router: Any | None = None,
        auto_route: bool | None = None,
        extra_system: str = "",
        routing_enabled: bool = False,
        routing_chains: dict[str, list[str]] | None = None,
        task_router: Any | None = None,
        memory_recall_tokens: int = 600,
        memory_top_k: int = 5,
        model_prices: dict[str, Any] | None = None,
        max_provider_retries: int = 2,
        retry_backoff: float = 0.25,
        context_compression: bool = True,
        context_compression_ratio: float = 0.5,
        context_keep_recent: int = 6,
        model_fallback: list[str] | None = None,
        effect_fence: Any | None = None,
        learning_loop_enabled: bool = False,
        memory_nudges: bool = False,
        memory_nudge_interval: int = 86400,
        session_summaries: bool = False,
        user_profile_provider: dict[str, Any] | None = None,
        steer_queue: Any | None = None,
        prompt_cache: bool = True,
        memory_blocks_enabled: bool = False,
        instincts_enabled: bool = False,
        instincts_max_tokens: int = 500,
    ) -> None:
        self.router = router
        self.tools = tools
        self.memory = memory
        self.permissions = permissions or PermissionEngine(workspace=workspace)
        self.context = context or ContextManager()
        self.workspace = workspace
        self.allowed_roots = list(allowed_roots or [])
        self.max_steps = max_steps
        self.max_seconds = max_seconds
        self.max_tool_calls = max_tool_calls
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.skill_provider = skill_provider
        self.skills_auto_route = bool(skills_auto_route if auto_route is None else auto_route)
        self.skill_router = skill_router
        self.extra_system = str(extra_system or "")
        self.routing_enabled = bool(routing_enabled)
        normalized_chains = validate_routing_chains(routing_chains) if routing_chains is not None else default_routing_chains()
        self.routing_chains = normalized_chains if normalized_chains is not None else default_routing_chains()
        self.task_router = task_router or TaskRouter()
        try:
            recall_tokens = int(memory_recall_tokens)
        except (TypeError, ValueError, OverflowError):
            recall_tokens = 600
        self.memory_recall_tokens = max(100, min(4000, recall_tokens))
        self.memory_top_k = memory_top_k
        normalized_prices = validate_model_prices(model_prices) if model_prices is not None else {}
        self.model_prices: dict[str, dict[str, float]] = normalized_prices if normalized_prices is not None else {}
        self.max_provider_retries = max(0, int(max_provider_retries))
        self.retry_backoff = max(0.0, float(retry_backoff))
        comp = parse_bool(context_compression)
        self.context_compression = True if comp is None else comp
        ratio = validate_compression_ratio(context_compression_ratio)
        self.context_compression_ratio = 0.5 if ratio is None else ratio
        keep = validate_keep_recent(context_keep_recent)
        self.context_keep_recent = 6 if keep is None else keep
        fallback = validate_model_fallback(model_fallback) if model_fallback is not None else []
        self.model_fallback = fallback or []
        self.effect_fence = effect_fence
        loop_enabled = parse_bool(learning_loop_enabled)
        self.learning_loop_enabled = False if loop_enabled is None else loop_enabled
        nudges = parse_bool(memory_nudges)
        self.memory_nudges = False if nudges is None else nudges
        interval = validate_nudge_interval(memory_nudge_interval)
        self.memory_nudge_interval = 86400 if interval is None else interval
        summaries = parse_bool(session_summaries)
        self.session_summaries = False if summaries is None else summaries
        self.user_profile = UserProfileClient(user_profile_provider if user_profile_provider is not None else {"enabled": False})
        self._steer_queue = steer_queue
        self._steer_pending: list[str] = []
        pc = parse_bool(prompt_cache)
        self.prompt_cache = True if pc is None else pc
        self.memory_blocks_enabled = bool(parse_bool(memory_blocks_enabled)) if parse_bool(memory_blocks_enabled) is not None else False
        self.instincts_enabled = bool(parse_bool(instincts_enabled)) if parse_bool(instincts_enabled) is not None else False
        try:
            self.instincts_max_tokens = max(50, min(4000, int(instincts_max_tokens)))
        except (TypeError, ValueError, OverflowError):
            self.instincts_max_tokens = 500
        self._run_fence: Any | None = None

    # -- helpers -----------------------------------------------------------
    def _ensure_session(self, session_id: str, user_text: str, source: str = "chat") -> None:
        if not self.memory:
            return
        fn = getattr(self.memory, "ensure_session", None)
        if callable(fn):
            try:
                fn(session_id, source=source)
            except TypeError:  # alternate memory backends without a source column
                fn(session_id)
        # auto-title new sessions from the first user message
        if hasattr(self.memory, "get_messages") and hasattr(self.memory, "set_title_if_empty"):
            if not self.memory.get_messages(session_id):
                title = user_text.strip().replace("\n", " ")[:60] or "New chat"
                self.memory.set_title_if_empty(session_id, title)

    def _relevant_memories(self, query: str, *, session_id: str | None = None,
                           task_class: str | None = None) -> str:
        if not self.memory:
            return ""
        lines: list[str] = []
        build_fn = getattr(self.memory, "build_recall_pack", None)
        if callable(build_fn):
            try:
                pack = build_fn(
                    query, token_budget=self.memory_recall_tokens, session_id=session_id,
                    workspace=self.workspace, task_class=task_class, limit=self.memory_top_k,
                )
                if isinstance(pack, dict):
                    if isinstance(pack.get("items"), list):
                        lines.extend(
                            f"- {m.get('content')}" for m in pack["items"]
                            if isinstance(m, dict) and m.get("content")
                        )
                    for rel in pack.get("graph_relations") or []:
                        if isinstance(rel, dict):
                            lines.append(f"- علاقة · relation: {rel.get('source')} —{rel.get('relation_type')}→ {rel.get('target')}")
            except Exception:
                pass
        if not lines and hasattr(self.memory, "search_memories"):
            try:
                found = self.memory.search_memories(query, limit=self.memory_top_k)
                lines.extend(f"- {m['content']}" for m in found if m.get("content"))
            except Exception:
                pass
        if self.memory_blocks_enabled and hasattr(self.memory, "list_memory_blocks"):
            try:
                used = 0
                for block in self.memory.list_memory_blocks():
                    entry = f"- [{block.get('kind')} · {block.get('title')}] {block.get('content')}"
                    if used + len(entry) > 4000:
                        break
                    lines.append(entry)
                    used += len(entry)
            except Exception:
                pass
        if self.instincts_enabled and hasattr(self.memory, "match_instincts"):
            try:
                budget = max(60, self.instincts_max_tokens * 3)
                used = 0
                for inst in self.memory.match_instincts(query, limit=5):
                    entry = f"- حدس · instinct: {inst.get('text')}"
                    if used + len(entry) > budget:
                        break
                    lines.append(entry)
                    used += len(entry)
            except Exception:
                pass
        text = "\n".join(lines)
        cap = max(0, self.memory_recall_tokens * 3) + (4000 if self.memory_blocks_enabled else 0) + (self.instincts_max_tokens * 3 if self.instincts_enabled else 0)
        return text[:cap]

    def _skills_block(
        self,
        skill_names: list[str] | None,
        *,
        reason: str = "explicit",
        score: float | None = None,
        matched_triggers: list[str] | None = None,
        matched_by: str = "explicit",
    ) -> tuple[str, list[str], list[dict[str, Any]]]:
        if not self.skill_provider or not skill_names:
            return "", [], []
        names: list[str] = []
        blocks: list[str] = []
        loaded: list[dict[str, Any]] = []
        limit = SKILL_INSTRUCTIONS_CHAR_BUDGET
        for n in skill_names:
            try:
                skill = self.skill_provider.get(n)
            except Exception:
                skill = None
            if skill is None:
                continue
            names.append(skill.name)
            instructions = str(getattr(skill, "instructions", "") or "")
            truncated = len(instructions) > limit
            if truncated:
                marker = f"\n...[truncated: {len(instructions)} chars total; full text is in SKILL.md]"
                if len(marker) < limit:
                    body = instructions[: limit - len(marker)].rstrip() + marker
                else:
                    body = marker[:limit]
            else:
                body = instructions[:limit]
            blocks.append(f"## Skill: {skill.name} (v{skill.version})\n{body}")
            loaded.append({
                "name": skill.name,
                "version": getattr(skill, "version", ""),
                "category": getattr(skill, "category", ""),
                "source": getattr(skill, "source", ""),
                "chars": len(instructions),
                "included_chars": len(body),
                "truncated": truncated,
                "reason": reason,
                "score": score,
                "matched_triggers": list(matched_triggers or []),
                "matched_by": matched_by,
            })
        return "\n\n".join(blocks), names, loaded

    def _skills_index(self) -> tuple[str, list[str]]:
        """Return the lightweight injected skills index and the listed names."""
        if not self.skill_provider:
            return "", []
        text = ""
        names: list[str] = []
        fn = getattr(self.skill_provider, "index_text", None)
        if callable(fn):
            try:
                value = fn()
                if isinstance(value, str):
                    text = value
            except Exception:
                text = ""
        if text and len(text) // 3 + 1 > SKILLS_INDEX_TOKEN_BUDGET:
            max_chars = SKILLS_INDEX_TOKEN_BUDGET * 3 - 3
            text = text[:max_chars].rstrip()
        names_fn = getattr(self.skill_provider, "names", None)
        if callable(names_fn):
            try:
                names = list(names_fn())
            except Exception:
                names = []
        return text, names

    def _route_skill(self, user_text: str) -> RouteDecision | None:
        """Run the deterministic router when automatic routing is enabled."""
        if not self.skill_provider or not self.skills_auto_route:
            return None
        try:
            router = self.skill_router
            if router is None:
                router = SkillRouter(self.skill_provider)
            if hasattr(router, "route"):
                decision = router.route(user_text)
            elif callable(router):
                decision = router(user_text)
            else:
                decision = route_skills(user_text, self.skill_provider)
            if isinstance(decision, RouteDecision):
                return decision
        except Exception:
            return None
        return None

    def _classify_task(self, user_text: str) -> TaskRouteDecision:
        try:
            router = self.task_router
            if hasattr(router, "classify"):
                decision = router.classify(user_text)
            elif callable(router):
                decision = router(user_text)
            else:
                decision = TaskRouter().classify(user_text)
            if isinstance(decision, TaskRouteDecision):
                return decision
            if isinstance(decision, dict) and decision.get("task_class"):
                return TaskRouteDecision(
                    task_class=str(decision["task_class"]),
                    reason=str(decision.get("reason") or ""),
                    matched_signals=list(decision.get("matched_signals") or []),
                )
        except Exception:
            pass
        return TaskRouteDecision(task_class="chat", reason="classifier unavailable; default chat", matched_signals=[])

    async def _wait_before_retry(self, delay: float, cancel_event: asyncio.Event | None) -> bool:
        """Sleep up to `delay`; return False when cancelled during the wait."""
        if delay <= 0:
            return not (cancel_event is not None and cancel_event.is_set())
        if cancel_event is None:
            await asyncio.sleep(delay)
            return True
        if cancel_event.is_set():
            return False
        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(cancel_event.wait(), timeout=delay)
        return not cancel_event.is_set()

    def _model_candidates(self, primary: tuple[str, str], model_ref: str | None) -> list[tuple[str, str]]:
        """Primary pair followed by configured fallback refs that exist in the router."""
        candidates: list[tuple[str, str]] = [primary]
        for ref in self.model_fallback:
            parsed = validate_model_fallback([ref])
            if not parsed:
                continue
            raw = parsed[0]
            provider_name, model_name = raw.split(":", 1)
            providers = self.router.providers() if hasattr(self.router, "providers") else {}
            if provider_name not in providers:
                continue
            pair = (provider_name, model_name)
            if pair not in candidates:
                candidates.append(pair)
        return candidates[:6]

    def steer(self, text: str) -> bool:
        """Queue a mid-turn redirect; consumed between model/tool steps in run()."""
        clean = str(text or "").strip()
        if not clean:
            return False
        q = self._steer_queue
        if q is not None and hasattr(q, "put_nowait") and not isinstance(q, (list, tuple, set)):
            try:
                q.put_nowait(clean[:8000])
                return True
            except Exception:
                pass
        self._steer_pending.append(clean[:8000])
        return True

    def _drain_steer(self) -> list[str]:
        out: list[str] = []
        q = self._steer_queue
        if q is not None and hasattr(q, "get_nowait") and not isinstance(q, (list, tuple, set)):
            while True:
                try:
                    item = q.get_nowait()
                except Exception:
                    break
                text = str(item or "").strip()
                if text:
                    out.append(text[:8000])
        elif isinstance(q, list):
            while q:
                text = str(q.pop(0) or "").strip()
                if text:
                    out.append(text[:8000])
        while self._steer_pending:
            text = str(self._steer_pending.pop(0) or "").strip()
            if text:
                out.append(text[:8000])
        return out

    def _has_steer(self) -> bool:
        q = self._steer_queue
        if self._steer_pending:
            return True
        if isinstance(q, list) and q:
            return True
        if q is not None and hasattr(q, "empty"):
            try:
                return not bool(q.empty())
            except Exception:
                return False
        return False

    def _fence_lookup(self, call_id: str, name: str) -> dict[str, Any] | None:
        fence = getattr(self, "_run_fence", None) or self.effect_fence
        if fence is None:
            return None
        getter = getattr(fence, "get", None)
        if not callable(getter):
            return None
        try:
            value = getter(call_id, name)
        except TypeError:
            try:
                value = getter(call_id)
            except Exception:
                return None
        except Exception:
            return None
        return value if isinstance(value, dict) else None

    def _fence_record(self, call_id: str, name: str, result: ToolResult) -> None:
        fence = getattr(self, "_run_fence", None) or self.effect_fence
        if fence is None:
            return
        recorder = getattr(fence, "record_result", None)
        if callable(recorder):
            try:
                recorder(call_id, name, result)
            except Exception:
                pass

    # -- main loop ---------------------------------------------------------
    async def run(
        self,
        session_id: str,
        user_text: str,
        *,
        model_ref: str | None = None,
        agent_mode: bool = True,
        cancel_event: asyncio.Event | None = None,
        skill_names: list[str] | None = None,
        extra_system: str = "",
        budget: RunBudget | None = None,
        session_source: str = "chat",
        bot_id: str | None = None,
        persist_user_message: bool = True,
        submission_id: str | None = None,
        retry: bool = False,
    ) -> AsyncIterator[dict[str, Any]]:
        loop = asyncio.get_running_loop()
        budget = budget or RunBudget(
            max_steps=self.max_steps,
            max_seconds=self.max_seconds,
            max_tool_calls=self.max_tool_calls,
            max_tokens=self.max_tokens,
        )
        budget.start(time.monotonic())
        usage = Usage()
        run_id = uuid.uuid4().hex[:12]
        ledger = EvidenceLedger()
        provider_name = ""
        model = ""
        model_attempts: list[dict[str, Any]] = []
        run_errors: list[str] = []
        error_messages: list[str] = []
        receipt = None
        receipt_tools: list[dict[str, Any]] = []
        receipt_submission = str(submission_id or "").strip()
        receipt_attempt = 1
        persist_user = bool(persist_user_message)
        prev_receipt: dict[str, Any] | None = None
        mem_receipts = bool(self.memory is not None and hasattr(self.memory, "create_turn_receipt"))
        if mem_receipts:
            try:
                self._ensure_session(session_id, user_text, source=session_source)
                if retry:
                    prev_receipt = self.memory.latest_turn_receipt(session_id) if hasattr(self.memory, "latest_turn_receipt") else None
                    if prev_receipt:
                        receipt_submission = str(prev_receipt.get("submission_id") or receipt_submission)
                        receipt_attempt = int(self.memory.next_turn_attempt(receipt_submission))
                        try:
                            prior_msgs = list(self.memory.get_messages(session_id) or [])
                            prev_user = str(prev_receipt.get("user_text") or "").strip()
                            if prev_user and prev_user == str(user_text).strip() and any(
                                str(getattr(m, "role", "")) == "user" and str(getattr(m, "content", "") or "").strip() == str(user_text).strip()
                                for m in prior_msgs[-8:]
                            ):
                                persist_user = False
                        except Exception:
                            pass
                if not receipt_submission:
                    receipt_submission = uuid.uuid4().hex[:16]
                    receipt_attempt = 1
                elif not retry:
                    receipt_attempt = int(self.memory.next_turn_attempt(receipt_submission))
                receipt = self.memory.create_turn_receipt(
                    receipt_submission, session_id, receipt_attempt,
                    user_text=user_text, run_id=run_id, status="running",
                )
            except Exception:
                receipt = None

        def save_receipt_fence(fence_obj: Any) -> None:
            if receipt is None or self.memory is None:
                return
            try:
                self.memory.update_turn_receipt(
                    receipt_submission, receipt_attempt,
                    effect_fence=fence_obj.to_json(), tools=receipt_tools,
                )
            except Exception:
                pass

        base_fence: Any | None = None
        if prev_receipt is not None:
            base_fence = EffectFence(prev_receipt.get("effect_fence") or prev_receipt.get("effect_fence_json") or {},
                                     on_change=save_receipt_fence)
        elif self.effect_fence is not None:
            base_fence = self.effect_fence
        elif receipt is not None:
            base_fence = EffectFence(on_change=save_receipt_fence)
        self._run_fence = base_fence

        def finish_receipt(status: str, error: str = "") -> None:
            if receipt is None or self.memory is None:
                return
            try:
                fence_json = base_fence.to_json() if base_fence is not None else None
                self.memory.update_turn_receipt(
                    receipt_submission, receipt_attempt, status=status,
                    error=(error or ""), effect_fence=fence_json, tools=receipt_tools, finished=True,
                )
            except Exception:
                pass

        def cost_payload() -> dict[str, Any]:
            return estimate_cost(
                self.model_prices, provider_name, model,
                usage.prompt_tokens, usage.completion_tokens,
            )

        def record_cost(cost: dict[str, Any]) -> None:
            record = getattr(self.memory, "record_run_cost", None) if self.memory else None
            if not callable(record):
                return
            try:
                record(
                    run_id=run_id, session_id=session_id, provider=provider_name, model=model,
                    prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens,
                    total_tokens=usage.total_tokens, cost_usd=cost.get("amount_usd"),
                    cost_known=bool(cost.get("known")),
                )
            except Exception:
                pass

        def evidence_event() -> dict[str, Any]:
            return {
                "type": "evidence",
                "entries": ledger.to_entries(),
                "status": ledger.compute_status(),
            }

        def persist_evidence(message_id: int | None = None) -> None:
            """Save redacted evidence without changing the live event stream."""
            if not self.memory:
                return
            fn = getattr(self.memory, "record_session_evidence", None)
            if not callable(fn):
                return
            try:
                fn(
                    session_id=session_id,
                    status=ledger.compute_status(),
                    entries=ledger.to_entries(),
                    run_id=run_id,
                    message_id=message_id,
                )
            except Exception:
                pass

        yield {"type": "start", "session_id": session_id, "run_id": run_id, "bot_id": bot_id,
               "submission_id": receipt_submission or None, "attempt": receipt_attempt if receipt is not None else None}

        def cancelled() -> bool:
            return bool(cancel_event and cancel_event.is_set())

        task_decision = self._classify_task(user_text)
        task_class = task_decision.task_class
        explicit_model = bool(model_ref is not None and str(model_ref).strip())
        selected_pair: tuple[str, str] | None = None
        route_changed_event: dict[str, Any] | None = None
        if self.routing_enabled and not explicit_model:
            chosen = select_chain_entry(self.router, self.routing_chains, task_class)
            if chosen is not None:
                current_provider = str(getattr(self.router, "active_provider", "") or "")
                current_model = str(getattr(self.router, "active_model", "") or "")
                if chosen != (current_provider, current_model):
                    route_changed_event = {
                        "type": "route_changed",
                        "task_class": task_class,
                        "provider": chosen[0],
                        "model": chosen[1],
                        "reason": task_decision.reason,
                        "previous_model": current_model,
                    }
                selected_pair = chosen
        if route_changed_event is not None:
            yield route_changed_event

        provider = None
        try:
            if selected_pair is not None:
                provider_name, model = selected_pair
                provider = self.router.provider(provider_name)
            else:
                provider_name, model = self.router.resolve(model_ref)
                provider = self.router.provider(provider_name)
        except KaiError as e:
            # If the primary provider is not configured, a configured fallback can
            # still satisfy the turn.
            fallback_pairs: list[tuple[str, str]] = []
            for ref in self.model_fallback:
                parsed = validate_model_fallback([ref])
                if not parsed:
                    continue
                fp, fm = parsed[0].split(":", 1)
                if fp in (self.router.providers() if hasattr(self.router, "providers") else {}):
                    if (fp, fm) not in fallback_pairs:
                        fallback_pairs.append((fp, fm))
            if fallback_pairs:
                provider_name, model = fallback_pairs[0]
                provider = self.router.provider(provider_name)
                yield {"type": "model_fallback", "from_provider": "", "from_model": "",
                       "to_provider": provider_name, "to_model": model, "error_code": e.code}
            else:
                yield {"type": "error", "code": e.code, "message": e.message}
                error_messages.append(str(e.message or e.code))
                run_errors.append(str(e.code or "provider_error"))
                yield evidence_event()
                early_cost = cost_payload()
                record_cost(early_cost)
                persist_evidence(None)
                finish_receipt("failed", str(e.message or e.code))
                yield {"type": "done", "content": "", "session_id": session_id, "usage": usage.to_dict(),
                       "bot_id": bot_id, "task_class": task_class,
                       "cost_usd": early_cost["amount_usd"], "cost_known": early_cost["known"],
                       "evidence_status": ledger.compute_status(), "evidence": ledger.to_entries(),
                       "model_attempts": model_attempts,
                       "submission_id": receipt_submission or None,
                       "attempt": receipt_attempt if receipt is not None else None}
                return

        self._ensure_session(session_id, user_text, source=session_source)
        user_msg = Message(role="user", content=user_text)
        if self.memory and persist_user:
            self.memory.add_message(session_id, user_msg)

        history: list[Message] = []
        if self.memory:
            history = list(self.memory.get_messages(session_id))
        elif user_msg not in history:
            history = [user_msg]

        skills_index_text, indexed_names = self._skills_index()
        if skills_index_text:
            yield {
                "type": "skill_index",
                "count": len(indexed_names),
                "tokens": len(skills_index_text) // 3 + 1,
            }

        # Explicit skill selection always wins. With no explicit selection the
        # deterministic router may auto-load one skill on a confident match, or
        # emit skill_candidates on ambiguity without loading anything.
        route_decision: RouteDecision | None = None
        load_reason = "explicit"
        load_score: float | None = None
        load_matched: list[str] = []
        load_by = "explicit"
        selected_skills: list[str] = []
        if skill_names:
            selected_skills = [str(n) for n in skill_names]
        elif self.skills_auto_route:
            route_decision = self._route_skill(user_text)
            if route_decision is not None and route_decision.action == "load_one" and route_decision.skill:
                top_candidate = route_decision.candidates[0] if route_decision.candidates else None
                selected_skills = [route_decision.skill]
                load_reason = "auto_route"
                load_score = round(float(route_decision.score), 4)
                load_by = top_candidate.matched_by if top_candidate else "auto_route"
                load_matched = list(top_candidate.matched_triggers) if top_candidate else []

        if route_decision is not None and route_decision.action == "suggest":
            candidates_payload = [
                c.to_dict() for c in route_decision.candidates[:3]
            ]
            yield {
                "type": "skill_candidates",
                "candidates": candidates_payload,
                "names": [c.name for c in route_decision.candidates[:3]],
                "reason": route_decision.reason,
                "score": round(float(route_decision.score), 4),
                "margin": round(float(route_decision.margin), 4),
            }

        skills_text, active_skills, loaded_skills = self._skills_block(
            selected_skills,
            reason=load_reason,
            score=load_score,
            matched_triggers=load_matched,
            matched_by=load_by,
        )
        for loaded_skill in loaded_skills:
            yield {"type": "skill_loaded", **loaded_skill}
        memory_block = self._relevant_memories(user_text, session_id=session_id, task_class=task_class)
        if active_skills:
            # Whitelist of tools declared by skills, if any (skills may only narrow).
            allowed: list[str] | None = []
            for n in active_skills:
                sk = self.skill_provider.get(n)
                if sk and sk.tools:
                    for t in sk.tools:
                        if t not in allowed:
                            allowed.append(t)
            if not allowed:
                allowed = None
        else:
            allowed = None

        user_profile_block = ""
        if self.user_profile.enabled:
            profile_result = await self.user_profile.fetch_profile_async()
            if profile_result.get("ok") and profile_result.get("profile"):
                user_profile_block = str(profile_result["profile"])[:2000]
                yield {"type": "user_profile", "ok": True, "chars": len(user_profile_block)}
            else:
                yield {"type": "user_profile", "ok": False, "error": str(profile_result.get("error") or "profile unavailable")}
        tool_specs = self.tools.specs(allowed=allowed) if agent_mode and self.tools else []
        names = [s["function"]["name"] for s in tool_specs]
        combined_extra = "\n\n".join(part for part in (self.extra_system, extra_system, user_profile_block) if part)
        system = build_system_prompt(
            workspace=self.workspace,
            tools=names,
            skills_block=skills_text,
            skills_index=skills_index_text,
            extra=combined_extra,
            memory_block=memory_block,
        )

        # ---- LLM context compression with safe checkpoints and fallback trim ----
        if self.context_compression and history and len(history) > self.context_keep_recent:
            older, recent = plan_compression(history, keep_recent=self.context_keep_recent)
            if older and recent:
                max_ctx = int(getattr(self.context, "max_context_tokens", 24000) or 24000)
                reserve = int(getattr(self.context, "reserve_output", 2048) or 2048)
                usable_budget = max(200, max_ctx - reserve - estimate_tokens(system))
                total_tokens_before = history_tokens(history, system)
                checkpoint = None
                if self.memory is not None and hasattr(self.memory, "latest_context_checkpoint"):
                    try:
                        checkpoint = self.memory.latest_context_checkpoint(session_id)
                    except Exception:
                        checkpoint = None
                boundary = len(older)
                threshold = max(200, int(usable_budget * self.context_compression_ratio))
                summary_text = ""
                summary_source = ""
                checkpoint_id: Any = None
                if boundary > 0 and (total_tokens_before > threshold or checkpoint):
                    base_count = 0
                    previous_summary = ""
                    if checkpoint and 0 <= int(checkpoint.get("message_count") or 0) <= boundary:
                        base_count = int(checkpoint.get("message_count") or 0)
                        previous_summary = str(checkpoint.get("summary") or "")
                    if base_count >= boundary and previous_summary:
                        summary_text = previous_summary
                        summary_source = "checkpoint"
                        checkpoint_id = checkpoint.get("id") if checkpoint else None
                    else:
                        segment = history[base_count:boundary]
                        remaining_seconds = budget.remaining_seconds(time.monotonic())
                        try:
                            summary_text = await llm_summarize(
                                provider, model, segment,
                                previous_summary=previous_summary if base_count > 0 else "",
                                timeout=min(15.0, max(1.0, remaining_seconds)),
                                cancel_event=cancel_event,
                            )
                            summary_source = "llm"
                            if self.memory is not None and hasattr(self.memory, "save_context_checkpoint"):
                                checkpoint_id = self.memory.save_context_checkpoint(
                                    session_id, summary_text, message_count=boundary,
                                    tokens_before=total_tokens_before,
                                    tokens_after=max(1, history_tokens(recent, system)),
                                    status="compressed",
                                )
                        except asyncio.CancelledError:
                            raise
                        except Exception as exc:
                            yield {
                                "type": "context_compressed", "status": "failed",
                                "kept_messages": len(history), "summary_chars": 0,
                                "checkpoint_id": None, "error": type(exc).__name__,
                            }
                    if summary_text:
                        history = recent
                        system = system + "\n\n# ملخص السياق السابق · Earlier context summary\n" + summary_text
                        yield {
                            "type": "context_compressed", "status": "compressed",
                            "kept_messages": len(recent), "summary_chars": len(summary_text),
                            "checkpoint_id": checkpoint_id, "source": summary_source,
                        }

        final_content = ""
        messages: list[Message] = []
        while True:
            if cancelled():
                yield {"type": "cancelled", "session_id": session_id}
                break
            for steer_text in self._drain_steer():
                steer_msg = Message(role="user", content="توجيه المستخدم أثناء الدور · Mid-turn steer:\n" + steer_text)
                history.append(steer_msg)
                if self.memory:
                    self.memory.add_message(session_id, steer_msg)
                yield {"type": "steer", "text": steer_text, "session_id": session_id}
            ok, reason = budget.can_step(time.monotonic())
            if not ok:
                yield {"type": "error", "code": "budget_exceeded", "message": reason}
                break

            messages = self.context.fit(history, system=system)
            budget.steps += 1
            yield {"type": "status", "status": "thinking", "step": budget.steps}

            # ---- model call: bounded retry, 429/5xx backoff and model fallback ----
            response: ModelResponse | None = None
            aborted = False
            cancelled_emitted = False
            candidates = self._model_candidates((provider_name, model), model_ref)
            cand_index = 0
            cand_provider, cand_model = candidates[0] if candidates else (provider_name, model)
            cand_retries = 0
            while True:
                remaining = budget.remaining_seconds(time.monotonic())
                if remaining <= 0:
                    yield {"type": "error", "code": "budget_exceeded", "message": "time limit reached"}
                    run_errors.append("budget_exceeded")
                    aborted = True
                    break
                response = ModelResponse()
                produced = False
                try:
                    active_provider = self.router.provider(cand_provider)
                    model_messages = messages_for_model(system, messages)
                    from .prompt_cache import build_cache_plan
                    cache_plan = build_cache_plan(
                        system=system, tools=tool_specs, messages=model_messages,
                        enabled=bool(self.prompt_cache), provider=cand_provider, model=cand_model,
                        kind=type(active_provider).__name__,
                        supports_anthropic_cache=bool(getattr(active_provider, "supports_cache_plan", False)),
                        supports_openai_key=bool(getattr(active_provider, "supports_prompt_cache_key", False)
                                                 and getattr(active_provider, "prompt_cache_key_enabled", False)),
                    )
                    yield {"type": "cache_plan", **cache_plan, "step": budget.steps}
                    stream_kwargs: dict[str, Any] = {
                        "model": cand_model, "tools": tool_specs or None, "system": system,
                        "temperature": self.temperature, "max_tokens": self.max_output_tokens,
                        "cancel_event": cancel_event,
                    }
                    try:
                        sig = inspect.signature(active_provider.stream)
                        accepts_cache = "cache_plan" in sig.parameters
                    except (TypeError, ValueError):
                        accepts_cache = False
                    if accepts_cache:
                        stream_kwargs["cache_plan"] = cache_plan
                    async with asyncio.timeout(remaining):
                        async for ev in active_provider.stream(model_messages, **stream_kwargs):
                            if cancelled():
                                break
                            if isinstance(ev, TextDelta):
                                if ev.text:
                                    produced = True
                                    response.content += ev.text
                                    yield {"type": "token", "text": ev.text}
                            elif isinstance(ev, ResponseDone):
                                response = ev.message
                    provider_name, model, provider = cand_provider, cand_model, active_provider
                    break
                except asyncio.CancelledError:
                    yield {"type": "cancelled", "session_id": session_id}
                    cancelled_emitted = True
                    response = None
                    aborted = True
                    break
                except TimeoutError:
                    yield {"type": "error", "code": "budget_exceeded", "message": "time limit reached"}
                    run_errors.append("budget_exceeded")
                    response = None
                    aborted = True
                    break
                except Exception as e:  # network / provider failure or a local processing bug
                    kind = classify_exception(e)
                    code = str(getattr(e, "code", "provider_error") or "provider_error")
                    if kind == "local":
                        # Deterministic bug in local message/context/prompt code: never retry
                        # the API call, surface it as a local error instead of a provider one.
                        run_errors.append("local_error")
                        yield {"type": "error", "code": "local_error",
                               "message": f"local processing error ({type(e).__name__})"}
                        aborted = True
                        break
                    if (
                        kind == "provider_retryable"
                        and not produced
                        and cand_retries < self.max_provider_retries
                        and not cancelled()
                        and budget.remaining_seconds(time.monotonic()) > 0
                    ):
                        cand_retries += 1
                        delay = min(self.retry_backoff * (2 ** (cand_retries - 1)), 2.0)
                        if code == "provider_rate_limited":
                            delay = min(max(delay, 0.5 * cand_retries), 5.0)
                        attempt_info = {
                            "provider": cand_provider, "model": cand_model,
                            "attempt": cand_retries, "outcome": "retry", "error_code": code,
                        }
                        model_attempts.append(attempt_info)
                        yield {"type": "model_attempt", **attempt_info}
                        if not await self._wait_before_retry(delay, cancel_event):
                            break
                        continue
                    attempt_info = {
                        "provider": cand_provider, "model": cand_model,
                        "attempt": cand_retries + 1, "outcome": "failed", "error_code": code,
                    }
                    model_attempts.append(attempt_info)
                    yield {"type": "model_attempt", **attempt_info}
                    can_fallback = (
                        not cancelled()
                        and not produced
                        and cand_index + 1 < len(candidates)
                        and budget.remaining_seconds(time.monotonic()) > 0
                    )
                    if can_fallback:
                        old_provider, old_model = cand_provider, cand_model
                        cand_index += 1
                        cand_provider, cand_model = candidates[cand_index]
                        cand_retries = 0
                        yield {
                            "type": "model_fallback", "from_provider": old_provider,
                            "from_model": old_model, "to_provider": cand_provider,
                            "to_model": cand_model, "error_code": code,
                        }
                        continue
                    msg = getattr(e, "message", None) or str(e)
                    run_errors.append(code)
                    error_messages.append(str(msg))
                    yield {"type": "error", "code": code, "message": msg}
                    aborted = True
                    break

            if aborted:
                if cancelled() and not cancelled_emitted:
                    yield {"type": "cancelled", "session_id": session_id}
                break
            if cancelled():
                yield {"type": "cancelled", "session_id": session_id}
                break
            if response is None:
                break

            usage.add(response.usage)
            budget.tokens = usage.total_tokens
            usage_cost = cost_payload()
            yield {"type": "usage", "usage": usage.to_dict(),
                   "cost_usd": usage_cost["amount_usd"], "cost_known": usage_cost["known"]}

            if not response.tool_calls or not agent_mode:
                late_steers = self._drain_steer()
                if late_steers and not cancelled():
                    if response.content:
                        history.append(Message(role="assistant", content=response.content))
                        if self.memory:
                            self.memory.add_message(session_id, Message(role="assistant", content=response.content))
                    for steer_text in late_steers:
                        steer_msg = Message(role="user", content="توجيه المستخدم أثناء الدور · Mid-turn steer:\n" + steer_text)
                        history.append(steer_msg)
                        if self.memory:
                            self.memory.add_message(session_id, steer_msg)
                        yield {"type": "steer", "text": steer_text, "session_id": session_id}
                    continue
                final_content = response.content
                break

            assistant_msg = Message(role="assistant", content=response.content, tool_calls=response.tool_calls)
            history.append(assistant_msg)
            if self.memory:
                self.memory.add_message(session_id, assistant_msg)

            stop_run = False
            for tc in response.tool_calls:
                if cancelled():
                    break
                ok, reason = budget.can_tool_call()
                if not ok:
                    yield {"type": "error", "code": "budget_exceeded", "message": reason}
                    stop_run = True
                    break
                budget.tool_calls += 1
                yield {"type": "tool_call", "id": tc.id, "name": tc.name, "arguments": tc.arguments}
                fenced = self._fence_lookup(tc.id, tc.name)
                if fenced is not None:
                    result = ToolResult(
                        ok=bool(fenced.get("ok")),
                        output=str(fenced.get("output") or ""),
                        error=str(fenced.get("error") or ""),
                        metadata=dict(fenced.get("metadata") or {}),
                    )
                else:
                    result = await self._execute_tool(
                        tc, session_id=session_id, allowed=allowed, cancel_event=cancel_event, budget=budget,
                    )
                    self._fence_record(tc.id, tc.name, result)
                if self.memory is not None and hasattr(self.memory, "record_tool_call"):
                    try:
                        self.memory.record_tool_call(session_id, tc.name, result.ok)
                    except Exception:
                        pass
                if receipt is not None:
                    level_val = ""
                    try:
                        tool_obj = self.tools.get(tc.name) if self.tools else None
                        if tool_obj is not None:
                            level_val = str(self.permissions.level_for(tool_obj, tc.arguments if isinstance(tc.arguments, dict) else {}) or "")
                    except Exception:
                        level_val = ""
                    receipt_tools.append({"call_id": tc.id, "name": tc.name, "ok": bool(result.ok),
                                          "level": level_val, "fenced": bool(fenced is not None)})
                    if self.memory is not None:
                        try:
                            self.memory.update_turn_receipt(
                                receipt_submission, receipt_attempt,
                                effect_fence=(base_fence.to_json() if base_fence is not None else None),
                                tools=receipt_tools,
                            )
                        except Exception:
                            pass
                ledger.record_tool_result(tc.name, result)
                yield {
                    "type": "tool_result",
                    "id": tc.id,
                    "name": tc.name,
                    "ok": result.ok,
                    "output": result.output,
                    "error": result.error,
                    "metadata": result.metadata,
                }
                tool_msg = Message(
                    role="tool",
                    tool_call_id=tc.id,
                    name=tc.name,
                    content=format_tool_result_for_model(
                        result.output if result.ok else f"ERROR: {result.error}"
                    ),
                )
                history.append(tool_msg)
                if self.memory:
                    self.memory.add_message(session_id, tool_msg)
                if cancelled():
                    break
            if cancelled():
                yield {"type": "cancelled", "session_id": session_id}
                break
            if stop_run:
                break

        # Persist the final assistant answer once (never an empty message from an aborted run).
        final_message_id: int | None = None
        if final_content and not cancelled():
            final_msg = Message(role="assistant", content=final_content)
            if self.memory:
                added = self.memory.add_message(session_id, final_msg)
                if isinstance(added, int):
                    final_message_id = added
        persist_evidence(final_message_id)
        evidence_status_final = ledger.compute_status()
        # ---- optional LLM session summary for cross-session recall ----
        if self.session_summaries and self.memory is not None and final_content and not cancelled():
            adder = getattr(self.memory, "add_session_summary", None)
            if callable(adder):
                try:
                    summary_messages = list(history) + [Message(role="assistant", content=final_content)]
                    session_summary = await llm_summarize(
                        provider, model, summary_messages[-40:],
                        timeout=min(15.0, max(1.0, budget.remaining_seconds(time.monotonic()))),
                        cancel_event=cancel_event,
                    )
                    summary_id = adder(
                        session_id, session_summary, title=user_text.strip().replace("\n", " ")[:80],
                        message_count=len(summary_messages), model=model, provider=provider_name,
                    )
                    yield {"type": "session_summary", "status": "created", "id": summary_id,
                           "chars": len(session_summary)}
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    yield {"type": "session_summary", "status": "failed", "error": type(exc).__name__}
        # ---- optional learning loop proposals (never auto-activated) ----
        if self.learning_loop_enabled and self.memory is not None and not cancelled() and final_content:
            complex_task = budget.steps >= 2 or budget.tool_calls >= 1
            successful = evidence_status_final in ("verified", "reported_done") and not run_errors
            if complex_task and successful:
                try:
                    from kai_memory import redact_secrets
                    lesson = redact_secrets(
                        f"درس من مهمة ناجحة · Lesson from a successful task: "
                        f"{user_text.strip()[:160]} -> {final_content.strip()[:300]}"
                    )[:3500]
                except Exception:
                    lesson = f"Lesson: {user_text.strip()[:160]} -> {final_content.strip()[:300]}"
                propose = getattr(self.memory, "propose_memory", None)
                if callable(propose):
                    try:
                        review = propose(
                            lesson, kind="lesson", tags="learning-loop", scope="session",
                            session_id=session_id,
                            reason="اقتراح تلقائي للمراجعة من حلقة التعلم / Auto learning-loop review proposal",
                        )
                        yield {"type": "learning_proposal", "kind": "memory",
                               "id": (review or {}).get("id"), "status": "deferred"}
                    except Exception:
                        pass
                draft_fn = getattr(self.memory, "propose_skill_draft", None)
                if callable(draft_fn) and budget.tool_calls >= 1:
                    try:
                        draft = draft_fn(
                            f"learned-{task_class or 'task'}-{run_id[:6]}", kind="new",
                            description=redact_secrets(f"Learned workflow for: {user_text.strip()[:120]}")[:500],
                            instructions=(
                                "# Learned workflow\n\n"
                                f"## Task\n{user_text.strip()[:1000]}\n\n"
                                f"## Successful approach\n{final_content.strip()[:3000]}\n\n"
                                "## Verification\nReview the evidence and verify results before finishing."
                            ),
                            tags="learning-loop", source_session_id=session_id, source_run_id=run_id,
                            reason="اقتراح مهارة للمراجعة من حلقة التعلم / Auto learning-loop skill draft",
                        )
                        yield {"type": "learning_proposal", "kind": "skill_draft",
                               "id": (draft or {}).get("id"), "status": "pending"}
                    except Exception:
                        pass
                if callable(draft_fn) and active_skills:
                    for skill_name in active_skills[:2]:
                        try:
                            draft = draft_fn(
                                skill_name, base_skill=skill_name, kind="improvement",
                                description=f"Improvement suggestion for skill '{skill_name}'",
                                instructions=(
                                    f"# Suggested improvement for {skill_name}\n\n"
                                    f"Based on a successful session ({session_id}):\n"
                                    f"{final_content.strip()[:2000]}"
                                ),
                                tags="learning-loop,improvement", source_session_id=session_id,
                                source_run_id=run_id,
                                reason="اقتراح تحسين مهارة أثناء الاستخدام / Skill self-improvement proposal",
                            )
                            yield {"type": "learning_proposal", "kind": "skill_improvement",
                                   "skill": skill_name, "id": (draft or {}).get("id"), "status": "pending"}
                        except Exception:
                            pass
        # ---- optional periodic memory nudge ----
        if self.memory_nudges and self.memory is not None and not cancelled():
            getter = getattr(self.memory, "get_learning_state", None)
            setter = getattr(self.memory, "set_learning_state", None)
            if callable(getter) and callable(setter):
                try:
                    raw_last = getter("last_memory_nudge_at", "")
                    last = float(raw_last) if raw_last else 0.0
                except Exception:
                    last = 0.0
                now_ts = time.time()
                if not last or now_ts - last >= self.memory_nudge_interval:
                    try:
                        setter("last_memory_nudge_at", str(now_ts))
                    except Exception:
                        pass
                    pending_reviews = 0
                    if hasattr(self.memory, "memory_summary"):
                        try:
                            pending_reviews = int((self.memory.memory_summary() or {}).get("pending_reviews") or 0)
                        except Exception:
                            pending_reviews = 0
                    yield {"type": "memory_nudge", "due": True, "pending_reviews": pending_reviews,
                           "interval_seconds": self.memory_nudge_interval}
        yield evidence_event()
        final_cost = cost_payload()
        record_cost(final_cost)
        if cancelled():
            final_receipt_status = "cancelled"
        elif run_errors:
            final_receipt_status = "failed"
        else:
            final_receipt_status = "succeeded"
        finish_receipt(final_receipt_status, "; ".join(error_messages or run_errors)[:900])
        yield {
            "type": "done",
            "content": final_content,
            "session_id": session_id,
            "usage": usage.to_dict(),
            "steps": budget.steps,
            "run_id": run_id,
            "active_skills": active_skills,
            "bot_id": bot_id,
            "task_class": task_class,
            "cost_usd": final_cost["amount_usd"],
            "cost_known": final_cost["known"],
            "evidence_status": evidence_status_final,
            "evidence": ledger.to_entries(),
            "model_attempts": model_attempts,
            "submission_id": receipt_submission or None,
            "attempt": receipt_attempt if receipt is not None else None,
        }

    async def _execute_tool(
        self,
        tc: ToolCall,
        *,
        session_id: str,
        allowed: list[str] | None,
        cancel_event: asyncio.Event | None,
        budget: RunBudget | None = None,
    ) -> ToolResult:
        try:
            tool = self.tools.get(tc.name) if self.tools else None
        except Exception:
            tool = None
        if tool is None:
            return ToolResult(ok=False, error=f"unknown tool '{tc.name}'")
        if allowed is not None and tc.name not in allowed:
            return ToolResult(ok=False, error=f"tool '{tc.name}' is not allowed by the active skill")
        args = tc.arguments if isinstance(tc.arguments, dict) else {}
        if not isinstance(tc.arguments, dict):
            return ToolResult(ok=False, error="tool arguments must be a JSON object")
        try:
            decision = await self.permissions.check(
                tool, args, session_id=session_id, call_id=tc.id, cancel_event=cancel_event,
            )
        except Exception as e:  # permission backend failure must deny, never crash the run
            return ToolResult(ok=False, error=f"permission check failed: {type(e).__name__}: {e}",
                              metadata={"denied": True})
        if not decision.allowed:
            return ToolResult(ok=False, error=decision.reason or "permission denied",
                              metadata={"denied": True, "level": decision.level})
        if cancel_event is not None and cancel_event.is_set():
            return ToolResult(ok=False, error="cancelled", metadata={"cancelled": True})
        started = time.monotonic()
        try:
            timeout = float(getattr(tool, "timeout", 30.0) or 30.0)
            if budget is not None:
                remaining = budget.remaining_seconds(time.monotonic())
                if remaining <= 0:
                    return ToolResult(ok=False, error="time limit reached", metadata={"budget_exceeded": True})
                timeout = min(timeout, remaining)
            coro = tool.execute(args, self._tool_context(session_id, tc.id, cancel_event))
            tool_task = asyncio.ensure_future(coro)
            loop = asyncio.get_running_loop()
            deadline = loop.time() + timeout + 1.0
            while not tool_task.done():
                remaining = deadline - loop.time()
                if remaining <= 0:
                    tool_task.cancel()
                    with suppress(asyncio.CancelledError, Exception):
                        await tool_task
                    raise asyncio.TimeoutError()
                if cancel_event is not None and cancel_event.is_set():
                    tool_task.cancel()
                    with suppress(asyncio.CancelledError, Exception):
                        await tool_task
                    return ToolResult(ok=False, error="cancelled", metadata={"cancelled": True})
                await asyncio.wait({tool_task}, timeout=min(0.05, remaining))
            result = tool_task.result()
            if not isinstance(result, ToolResult):
                result = ToolResult(ok=True, output=str(result))
        except asyncio.TimeoutError:
            result = ToolResult(ok=False, error=f"tool timed out after {timeout:.0f}s")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            result = ToolResult(ok=False, error=f"{type(e).__name__}: {e}")
        result.metadata = {**(result.metadata or {}), "duration_ms": int((time.monotonic() - started) * 1000)}
        return result

    def _tool_context(self, session_id: str, call_id: str, cancel_event: asyncio.Event | None) -> Any:
        from .tools import ToolContext

        return ToolContext(
            workspace=self.workspace,
            session_id=session_id,
            call_id=call_id,
            cancel_event=cancel_event,
            memory=self.memory,
            allowed_roots=list(self.allowed_roots),
        )
