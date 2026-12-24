"""LLM-assisted conversation compression for KAI's bounded context window."""
from __future__ import annotations

import asyncio
from typing import Any

from .context import estimate_tokens, message_tokens
from .types import Message, ResponseDone, TextDelta

MAX_SUMMARY_CHARS = 4000
MIN_TRANSCRIPT_CHARS = 200
SYSTEM_PROMPT = (
    "You compress earlier conversation history for KAI, an Arabic/English local AI agent. "
    "Produce a compact, factual summary preserving decisions, user preferences, file paths, "
    "commands, test results, unresolved errors and next steps. Do not invent facts and do not "
    "include credentials, API keys, tokens or passwords. Output the summary only."
)


class CompressionError(RuntimeError):
    def __init__(self, message: str, *, code: str = "compression_failed") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


def history_tokens(messages: list[Message], system: str = "") -> int:
    total = estimate_tokens(system) if system else 0
    for message in messages:
        total += message_tokens(message)
    return total


def plan_compression(history: list[Message], *, keep_recent: int = 6) -> tuple[list[Message], list[Message]]:
    """Split history into (older, recent) while keeping at least keep_recent messages intact.

    The recent slice starts at a user turn when possible, so no tool result or
    assistant turn loses its user request. Returns ([], history) when there is
    nothing safely compressible.
    """
    keep = max(2, int(keep_recent or 6))
    if len(history) <= keep:
        return [], list(history)
    start = len(history) - keep
    while start > 0 and history[start].role != "user":
        start -= 1
    if start <= 0 or history[start].role != "user":
        return [], list(history)
    return list(history[:start]), list(history[start:])


def build_transcript(messages: list[Message], *, max_chars: int = 12000) -> str:
    parts: list[str] = []
    used = 0
    for message in messages:
        content = " ".join(str(message.content or "").split())
        if len(content) > 800:
            content = content[:797] + "..."
        tool_note = ""
        if message.tool_calls:
            names = ", ".join(tc.name for tc in message.tool_calls)
            tool_note = f" [tool_calls: {names}]"
        if message.role == "tool" and message.name:
            line = f"tool({message.name}): {content}"
        else:
            line = f"{message.role}: {content}{tool_note}"
        if used + len(line) + 1 > max_chars:
            remaining = max_chars - used
            if remaining > 40:
                parts.append(line[: remaining - 1])
            break
        parts.append(line)
        used += len(line) + 1
    return "\n".join(parts)


async def llm_summarize(
    provider: Any,
    model: str,
    messages: list[Message],
    *,
    previous_summary: str = "",
    timeout: float = 20.0,
    cancel_event: Any | None = None,
    max_chars: int = MAX_SUMMARY_CHARS,
) -> str:
    """Ask the active model for a bounded summary; raises CompressionError safely."""
    transcript = build_transcript(messages)
    if not transcript.strip():
        raise CompressionError("nothing to summarize")
    prompt_parts = []
    if previous_summary.strip():
        prompt_parts.append("Existing earlier summary (update it incrementally):\n" + previous_summary.strip()[:max_chars])
    prompt_parts.append("Conversation segment to compress:\n" + transcript)
    prompt_parts.append("Return the updated summary in the same language mix as the conversation.")
    prompt = "\n\n".join(prompt_parts)
    request_messages = [Message(role="user", content=prompt)]
    content = ""
    try:
        async def _consume() -> str:
            text = ""
            async for event in provider.stream(
                request_messages,
                model=model,
                tools=None,
                system=SYSTEM_PROMPT,
                temperature=0.2,
                max_tokens=700,
                cancel_event=cancel_event,
            ):
                if isinstance(event, TextDelta) and event.text:
                    text += event.text
                elif isinstance(event, ResponseDone):
                    if getattr(event.message, "content", None):
                        text = str(event.message.content)
            return text

        content = await asyncio.wait_for(_consume(), timeout=max(1.0, timeout))
    except asyncio.CancelledError:
        raise
    except CompressionError:
        raise
    except Exception as exc:
        raise CompressionError(f"summary model call failed ({type(exc).__name__})") from None
    text = " ".join(str(content or "").split()).strip()
    if not text:
        raise CompressionError("summary model returned empty text")
    try:
        from kai_memory import redact_secrets
        text = redact_secrets(text)
    except Exception:
        pass
    if len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + "…"
    return text


__all__ = [
    "MAX_SUMMARY_CHARS", "SYSTEM_PROMPT", "CompressionError", "history_tokens",
    "plan_compression", "build_transcript", "llm_summarize",
]
