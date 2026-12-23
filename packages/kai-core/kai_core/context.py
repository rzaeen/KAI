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
        """Keep the newest messages that fit the budget, starting at a user turn.

        Earlier turns are preserved while they fit. The kept slice never starts
        with a tool result or an assistant turn without its user message (providers
        reject orphan tool messages); if a boundary would create one, the slice is
        advanced to the next user message, or falls back to just the newest user
        message (truncated if it alone exceeds the budget).
        """
        budget = max(200, self.max_context_tokens - self.reserve_output - estimate_tokens(system) - estimate_tokens(extra))
        if not messages:
            return []

        last_user_idx: int | None = None
        for i in range(len(messages) - 1, -1, -1):
            if messages[i].role == "user":
                last_user_idx = i
                break
        if last_user_idx is None:
            return []

        def fallback() -> list[Message]:
            message = messages[last_user_idx]
            text_budget = budget * 3
            if len(message.content or "") > text_budget:
                return [Message(role="user", content=(message.content or "")[: max(1, text_budget)])]
            return [message]

        # newest suffix that fits (may start mid-turn; fixed below)
        kept_rev: list[Message] = []
        used = 0
        for i in range(len(messages) - 1, -1, -1):
            cost = message_tokens(messages[i])
            if kept_rev and used + cost > budget:
                break
            kept_rev.append(messages[i])
            used += cost
        kept = list(reversed(kept_rev))
        if not kept:
            return fallback()

        if kept[0].role != "user":
            first_kept = len(messages) - len(kept)
            start = first_kept
            while start < len(messages) and messages[start].role != "user":
                start += 1
            if start < len(messages):
                kept = messages[start:]
            else:
                # no user turn survived inside the kept suffix: keep the newest
                # user turn together with its assistant/tool chain, or just the user
                kept = messages[last_user_idx:]
                if sum(message_tokens(m) for m in kept) > budget:
                    return fallback()
        return kept
