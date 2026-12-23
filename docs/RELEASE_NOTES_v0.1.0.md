# KAI v0.1.0 — Release Notes

*Release date: 2026-12-23 · License: Apache-2.0*

**KAI v0.1.0** is the first usable, tested release of the Arabic-first autonomous AI agent framework. It is an independent implementation written from scratch; Hermes Agent was studied for architectural ideas only (see `research/`).

## Highlights

- **Real agent loop** with streaming tokens, tool calling, cancellation, retries, timeouts, and hard limits on steps, time, tool calls and tokens.
- **Local-first models**: Ollama discovery and streaming chat with tool calling works offline. OpenAI, OpenRouter, Anthropic and custom OpenAI-compatible endpoints are supported with connection tests and safely stored keys.
- **Approvals that matter**: reading is automatic; writing and command execution ask first with a card showing the exact tool and arguments; dangerous operations always ask and destructive shell commands are hard-denied.
- **Arabic-first interface** with complete RTL layout, bundled Arabic fonts, runtime Arabic/English switching without reload, dark and light themes, and the official KAI character avatar with a geometric mark.
- **Memory, skills, subagents, scheduler** all functional and covered by tests.

## Quick try

```bash
pip install -e packages/kai-core -e packages/kai-models -e packages/kai-memory -e packages/kai-tools \
            -e packages/kai-skills -e packages/kai-agents -e packages/kai-scheduler -e packages/kai-gateway -e packages/kai-api
cd apps/web && npm install && npm run build && cd ../..
kai serve --open
```

With Ollama running: `kai models active ollama:qwen2.5:3b`, then chat in the UI or with `kai chat`.

## Tested

- 90 pytest tests (unit, integration, security) + 2 opt-in live Ollama tests
- 15 Vitest frontend tests
- Playwright browser E2E against a real gateway process
- Real Ollama manual verification: Arabic chat, file listing tool call, write with approval card, terminal echo with approval

Exact results: see `PROJECT_STATUS.md`.

## Known limitations

- Isolation is process-level (timeout, scrubbed env, workspace cwd) — no container backend yet.
- Vector memory not included; FTS5 search with OR fallback only.
- Scheduler runs while the KAI process runs.
- Desktop shell requires `kai serve` running; installers are built locally (Tauri NSIS config included, Rust toolchain required).
- Messaging platforms and voice input are planned for later releases.

## Verification and provenance

No Hermes code, UI, prompts, assets or credentials are included. Dependency licenses and the Hermes MIT license are documented in `research/LICENSE_AND_DEPENDENCY_AUDIT.md`.
