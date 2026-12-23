"""Error classification for the agent loop.

Not every failure deserves a retry. Transient transport/provider failures are
retried with backoff; deterministic local processing bugs (message building,
context fitting, prompt assembly) are reported as ``local_error`` immediately so
they never burn API retries or get mislabelled as provider outages.
"""
from __future__ import annotations

import os
import types
from typing import Any

from .errors import KaiError, ProviderError

# Modules whose presence in a traceback marks a deterministic local processing bug.
# Never add the loop module itself: every exception passes through it.
LOCAL_PROCESSING_MODULES = frozenset({
    "kai_core.context",
    "kai_core.prompt",
    "kai_core.message_sanitization",
    "kai_core.types",
})

# Provider failure codes that are safe to retry: transient transport/server errors.
# Auth errors, bad requests and missing keys are never retried.
RETRYABLE_PROVIDER_CODES = frozenset({
    "provider_timeout",
    "provider_unreachable",
    "provider_http_error",
    "provider_network_error",
    "provider_rate_limited",
})


class LocalProcessingError(KaiError):
    code = "local_error"


def traceback_module_names(tb: Any) -> set[str]:
    """Qualified module names of traceback frames (``pkg.module``, not a bare stem).

    Falls back to ``<parent>.<stem>`` from ``co_filename`` when a synthetic frame
    has no ``__name__`` global.
    """
    names: set[str] = set()
    while tb is not None:
        frame = tb.tb_frame
        mod_name = frame.f_globals.get("__name__") if isinstance(frame.f_globals, dict) else None
        if isinstance(mod_name, str) and mod_name and mod_name != "__main__":
            names.add(mod_name)
        else:
            norm = os.path.normpath(frame.f_code.co_filename)
            stem = os.path.splitext(os.path.basename(norm))[0]
            parent = os.path.basename(os.path.dirname(norm))
            names.add(f"{parent}.{stem}" if parent and parent not in (".", os.sep) else stem)
        tb = tb.tb_next
    return names


def is_local_exception(exc: BaseException) -> bool:
    """True when the traceback passes through local processing modules."""
    if isinstance(exc, LocalProcessingError):
        return True
    return bool(traceback_module_names(exc.__traceback__) & LOCAL_PROCESSING_MODULES)


def is_retryable_provider_error(exc: BaseException) -> bool:
    """Only transient provider errors may be retried; local bugs never are."""
    if is_local_exception(exc):
        return False
    return isinstance(exc, ProviderError) and exc.code in RETRYABLE_PROVIDER_CODES


def classify_exception(exc: BaseException) -> str:
    """Return one of: ``local``, ``provider_retryable``, ``provider``, ``cancelled``."""
    if isinstance(exc, BaseException) and not isinstance(exc, Exception):
        if type(exc).__name__ == "CancelledError":
            return "cancelled"
    if is_local_exception(exc):
        return "local"
    if is_retryable_provider_error(exc):
        return "provider_retryable"
    if isinstance(exc, ProviderError):
        return "provider"
    return "provider"
