# Feature Matrix — Hermes Agent vs KAI

| Feature | Hermes implementation | Strengths | Limitations observed | KAI implementation | v0.1.0? |
|---|---|---|---|---|---|
| Agent loop | `agent/conversation_loop.py` + phase modules | Mature retry/fallback/compression | ~2,000-line loop split across ~20 modules, steep learning curve | Readable `AgentLoop` async generator, budgets, cancellation, streaming events | Yes |
| Streaming | Provider streaming + TUI/Desktop stream transforms | Rich partial-tool streaming | Tightly coupled to gateway | SSE/WebSocket events (`token`, `tool_call`, `tool_result`, `done`) | Yes |
| Tool calling | 181 tool modules + JSON schema coercion | Huge breadth | Approval logic scattered, heavy prompt | 8 typed tools + registry + JSON schemas + validation | Yes |
| Approval / permission | `tools/approval*.py`, YOLO mode, leases | Granular, audited chains | Complex, hard to reason about | Central `PermissionEngine`, workspace allowlist, deny-list, UI approval cards | Yes |
| Sandboxed execution | 6 terminal backends (local, Docker, SSH, Modal, Daytona, Vercel) | Strong isolation options | Requires external services | Subprocess with timeout, `cwd` restricted to workspace, isolated Python runner (`-I`), env scrubbing | Partial (local only, documented) |
| Memory (short-term) | Rolling context + compression | Automatic | Opaque | Conversation messages + token-budget trimming | Yes |
| Memory (long-term) | SQLite FTS5 + LLM summaries + Honcho provider | Cross-session recall | Many overlapping paths | SQLite + FTS5 tables, memory CRUD, summaries, secret filter | Yes |
| Semantic retrieval | FTS5 + summaries (vector optional external) | No vector DB dependency | Lexical recall limits | FTS5 only in v0.1; vectors deferred | Deferred |
| Skills | `SKILL.md` (agentskills.io), self-improving | Open format, community | Self-modification needs strong fencing | `SKILL.md` + YAML manifest, validation, versioning, 5 built-ins, tool allowlist narrows only | Yes |
| Subagents | `agent/subagents/*` (background, batch, resume, effect fence) | Parallel, isolated, resumable | Very complex | `DelegationManager`: child runs, parallel gather, limits, timeout | Yes |
| Scheduler | `cron/scheduler.py` + ~80 modules, croniter, chat delivery | Production-grade unattended delivery | Coupled to gateway/bots | SQLite jobs (once/interval/cron), pause/resume, history, notifications | Yes |
| Gateway | FastAPI-ish session API + webhooks + bots | One process for all surfaces | 383 files | FastAPI REST + WebSocket, localhost default, optional token | Yes |
| Providers | OpenAI/Anthropic/Nous/OpenRouter/custom + adapters | Wide coverage, key rotation | Provider quirks in core | Ollama, OpenAI-compatible (OpenAI, OpenRouter, custom), Anthropic; httpx only | Yes |
| Local models | Ollama integration (`agent_init_ollama`) | Works offline | Needs Ollama running | Ollama discovery, model list, streaming chat | Yes |
| CLI | `cli.py` TUI + `hermes_cli/` commands | Feature-complete TUI | Large | `kai` commands: serve, chat, doctor, models, version | Yes |
| Desktop | Electron + React/TS/Vite | Native shell, e2e | Electron footprint | Tauri 2 + React/TS/Vite (web build also served by gateway) | Yes (build documented) |
| Arabic / RTL | Localization files (`locales/`), no Arabic-first UX | i18n scaffolding | Not Arabic-first | Full ar/en dictionary, RTL layout, logical CSS, Arabic font (Cairo/Tajawal fallback) | Yes |
| Security & secrets | Secret port, credential files, redaction | Mature | Many modules | Keys in user data dir outside repo, log redaction, `.gitignore`, SECURITY.md | Yes |
| Tests / CI | 141 test entries + JS tests + GitHub Actions | Extensive | Slow, complex | pytest + vitest + Playwright e2e + GitHub Actions | Yes |
| Packaging | uv installers (ps1/sh), Electron builder | One-command install | Heavy | `pip install -e packages/*`, CLI installer scripts, Tauri bundle config | Partial |
| Messaging bots | Telegram/Discord/Slack/WhatsApp/Signal | Multi-channel | Large surface | Not in v0.1 (gateway API ready) | Later |
| Computer use | `tools/computer_use/` | Native control | Platform-specific | Not in v0.1 | Later |
