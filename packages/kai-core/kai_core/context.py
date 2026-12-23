"""Context manager: trims conversation history to fit a token budget."""
from __future__ import annotations

from .types import Message


def estimate_tokens(text: str) -> int:
    """Cheap, conservative estimate good for mixed Arabic/English/code text."""
    if not text:
        return 0
    # Arabic characters often tokenize worse than 4 chars/token; use 3 for safety.
    return max(1, len(text) // 3 + 1)


def message_tokens(m: Message) -> int:
    n = estimate_tokens(m.content) + 6
    for tc in m.tool_calls:
        n += estimate_tokens(tc.name) + estimate_tokens(str(tc.arguments)) + 4
    return n


class ContextManager:
    def __init__(self, max_context_tokens: int = 24000, reserve_output: int = 2048) -> None:
        self.max_context_tokens = max_context_tokens
        self.reserve_output = reserve_output

    def fit(self, messages: list[Message], *, system: str = "", extra: str = "") -> list[Message]:
        """Keep the newest messages within budget, starting at a user turn.

        The kept slice never starts with a tool result or an assistant tool-call
        turn without its user message (providers reject orphan tool messages).
        If even the last turn does not fit, the last user message is returned
        alone, truncated if it alone exceeds the budget.
        """
        budget = max(200, self.max_context_tokens - self.reserve_output - estimate_tokens(system) - estimate_tokens(extra))
        if not messages:
            return []

        # The suffix can only begin at a user message; find the newest one.
        last_user_idx = 0
        for i in range(len(messages) - 1, -1, -1):
            if messages[i].role == "user":
                last_user_idx = i
                break

        kept_rev: list[Message] = []
        used = 0
        for i in range(len(messages) - 1, last_user_idx - 1, -1):
            m = messages[i]
            cost = message_tokens(m)
            if kept_rev and used + cost > budget:
                break
            kept_rev.append(m)
            used += cost
        kept = list(reversed(kept_rev))

        if not kept or kept[0].role != "user":
            # Nothing valid fit: never send an orphan tool/assistant message.
            fallback = messages[last_user_idx]
            text_budget = budget * 3
            if fallback.role == "user" and len(fallback.content) > text_budget:
                return [Message(role="user", content=fallback.content[: max(1, text_budget)])]
            return [fallback]
        return kept
