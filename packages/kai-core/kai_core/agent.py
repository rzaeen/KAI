"""KAI Agent Loop.

One user turn -> bounded ReAct loop (model -> tools -> model ...) -> final answer.
Emits plain dict events; consumers (CLI, WebSocket gateway) translate them.
"""
from __future__ import annotations

import asyncio
import time
import uuid
from contextlib import suppress
from typing import Any, AsyncIterator

from .budget import RunBudget
from .context import ContextManager
from .error_policy import classify_exception
from .evidence import EvidenceLedger
from .errors import KaiError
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
        build_fn = getattr(self.memory, "build_recall_pack", None)
        if callable(build_fn):
            try:
                pack = build_fn(
                    query,
                    token_budget=self.memory_recall_tokens,
                    session_id=session_id,
                    workspace=self.workspace,
                    task_class=task_class,
                    limit=self.memory_top_k,
                )
                if isinstance(pack, dict) and isinstance(pack.get("items"), list):
                    lines = [
                        f"- {m.get('content')}"
                        for m in pack["items"]
                        if isinstance(m, dict) and m.get("content")
                    ]
                    return "\n".join(lines)
            except Exception:
                pass  # fall back to the simpler backend below
        if not hasattr(self.memory, "search_memories"):
            return ""
        try:
            found = self.memory.search_memories(query, limit=self.memory_top_k)
        except Exception:
            return ""
        lines = [f"- {m['content']}" for m in found if m.get("content")]
        return "\n".join(lines)[: max(0, self.memory_recall_tokens * 3)]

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

        yield {"type": "start", "session_id": session_id, "run_id": run_id, "bot_id": bot_id}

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

        try:
            if selected_pair is not None:
                provider_name, model = selected_pair
                provider = self.router.provider(provider_name)
            else:
                provider_name, model = self.router.resolve(model_ref)
                provider = self.router.provider(provider_name)
        except KaiError as e:
            yield {"type": "error", "code": e.code, "message": e.message}
            yield evidence_event()
            early_cost = cost_payload()
            record_cost(early_cost)
            persist_evidence(None)
            yield {"type": "done", "content": "", "session_id": session_id, "usage": usage.to_dict(),
                   "bot_id": bot_id, "task_class": task_class,
                   "cost_usd": early_cost["amount_usd"], "cost_known": early_cost["known"],
                   "evidence_status": ledger.compute_status(), "evidence": ledger.to_entries()}
            return

        self._ensure_session(session_id, user_text, source=session_source)
        user_msg = Message(role="user", content=user_text)
        if self.memory:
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

        tool_specs = self.tools.specs(allowed=allowed) if agent_mode and self.tools else []
        names = [s["function"]["name"] for s in tool_specs]
        combined_extra = "\n\n".join(part for part in (self.extra_system, extra_system) if part)
        system = build_system_prompt(
            workspace=self.workspace,
            tools=names,
            skills_block=skills_text,
            skills_index=skills_index_text,
            extra=combined_extra,
            memory_block=memory_block,
        )

        final_content = ""
        messages: list[Message] = []
        while True:
            if cancelled():
                yield {"type": "cancelled", "session_id": session_id}
                break
            ok, reason = budget.can_step(time.monotonic())
            if not ok:
                yield {"type": "error", "code": "budget_exceeded", "message": reason}
                break

            messages = self.context.fit(history, system=system)
            budget.steps += 1
            yield {"type": "status", "status": "thinking", "step": budget.steps}

            # ---- model call: wall-clock bound + bounded retry on transient errors ----
            response: ModelResponse | None = None
            attempts = 0
            aborted = False
            cancelled_emitted = False
            while True:
                remaining = budget.remaining_seconds(time.monotonic())
                if remaining <= 0:
                    yield {"type": "error", "code": "budget_exceeded", "message": "time limit reached"}
                    aborted = True
                    break
                response = ModelResponse()
                produced = False
                try:
                    async with asyncio.timeout(remaining):
                        async for ev in provider.stream(
                            messages_for_model(system, messages),
                            model=model,
                            tools=tool_specs or None,
                            system=system,
                            temperature=self.temperature,
                            max_tokens=self.max_output_tokens,
                            cancel_event=cancel_event,
                        ):
                            if cancelled():
                                break
                            if isinstance(ev, TextDelta):
                                if ev.text:
                                    produced = True
                                    response.content += ev.text
                                    yield {"type": "token", "text": ev.text}
                            elif isinstance(ev, ResponseDone):
                                response = ev.message
                    break
                except asyncio.CancelledError:
                    yield {"type": "cancelled", "session_id": session_id}
                    cancelled_emitted = True
                    response = None
                    aborted = True
                    break
                except TimeoutError:
                    yield {"type": "error", "code": "budget_exceeded", "message": "time limit reached"}
                    response = None
                    aborted = True
                    break
                except Exception as e:  # network / provider failure or a local processing bug
                    kind = classify_exception(e)
                    if kind == "local":
                        # Deterministic bug in local message/context/prompt code: never retry
                        # the API call, surface it as a local error instead of a provider one.
                        yield {"type": "error", "code": "local_error",
                               "message": f"local processing error ({type(e).__name__})"}
                        aborted = True
                        break
                    if (
                        kind == "provider_retryable"
                        and not produced
                        and attempts < self.max_provider_retries
                        and not cancelled()
                        and budget.remaining_seconds(time.monotonic()) > 0
                    ):
                        attempts += 1
                        delay = min(self.retry_backoff * (2 ** (attempts - 1)), 2.0)
                        if not await self._wait_before_retry(delay, cancel_event):
                            break
                        continue
                    msg = getattr(e, "message", None) or str(e)
                    code = getattr(e, "code", "provider_error")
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
                result = await self._execute_tool(
                    tc, session_id=session_id, allowed=allowed, cancel_event=cancel_event, budget=budget,
                )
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
        yield evidence_event()
        final_cost = cost_payload()
        record_cost(final_cost)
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
            "evidence_status": ledger.compute_status(),
            "evidence": ledger.to_entries(),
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
            result = await asyncio.wait_for(coro, timeout=timeout + 1.0)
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
