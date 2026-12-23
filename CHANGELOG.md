# Changelog

All notable changes to KAI are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/) and the project uses [Semantic Versioning](https://semver.org/).

## [0.1.0] — 2026-12-23

First public source release (includes the final team hardening and UI review round).

### Added

- **Core (`kai-core`)**: agent loop with streaming, tool calling, cancellation, retries, timeouts, step/time/tool/token budgets, context fitting, prompt builder, model router, central permission engine with approval callback and audit trail, hard deny-list.
- **Models (`kai-models`)**: Ollama provider (NDJSON streaming, tool calls, model discovery), OpenAI-compatible provider (SSE streaming, streamed tool-call deltas, OpenAI / OpenRouter / custom endpoints), Anthropic provider (Messages API streaming, tool_use blocks), provider settings store with masked keys in the user data directory.
- **Memory (`kai-memory`)**: SQLite + FTS5 sessions, messages, memories and summaries, Arabic/English search, secret redaction on stored messages, refusal to store secrets in long-term memory.
- **Tools (`kai-tools`)**: registry and builtin tools `file_manager`, `terminal`, `python_runner`, `git`, `web_search`, `http_request`, `system_info`, `browser` (optional Playwright).
- **Skills (`kai-skills`)**: `SKILL.md` loader/validator/registry, built-in skills `software-development`, `research`, `file-management`, `github-workflow`, `system-diagnostics`, user skill creation and deletion, tool allowlist narrowing.
- **Subagents (`kai-agents`)**: parallel delegation manager with limits/timeouts and `delegate_task` tool.
- **Scheduler (`kai-scheduler`)**: SQLite job store and asyncio loop for once/interval/cron tasks with pause, resume, run history and notifications.
- **Gateway (`kai-gateway`)**: FastAPI REST endpoints and WebSocket chat with streaming events and approval cards, notification WebSocket, static web serving, optional bearer-token auth, explicit CORS allow-list.
- **API/CLI (`kai-api`)**: `AppContainer`, `kai serve`, `kai chat`, `kai doctor`, `kai models`, `kai version`.
- **Web UI (`apps/web`)**: Arabic-first RTL / English LTR interface with runtime language switch, dark/light themes, KAI character avatar and geometric mark, chat with streaming/markdown/code highlighting/tool chips/approval cards/stop/retry/copy/attach, history, tasks, skills, memory, models, tools and settings panels.
- **Desktop shell (`apps/desktop`)**: Tauri 2 wrapper loading the web UI, brand icons derived from the official KAI character, NSIS bundle configuration.
- **Tests**: pytest unit/integration/security suites with a scripted provider and `httpx.MockTransport`, optional live Ollama tests, Vitest component/i18n tests, Playwright browser E2E.
- **Docs & community**: bilingual README, architecture, Hermes research and license audit, contributing guide, code of conduct, security policy, governance, roadmap, issue/PR templates, CI workflow.

### Security (hardening round)

- WebSocket `/ws/chat` and `/ws/notifications` validate `Origin` (localhost / 127.0.0.1 / ::1 / tauri / configured CORS origins, close 4403); constant-time token comparison; connection-namespaced approval ids.
- Extended hard deny-list of destructive shell commands; deleting or moving the workspace/allowed root is refused even after approval.
- Tool-call arguments are deep-scrubbed before persistence (Authorization headers, keys, passwords); memory secret patterns cover `Bearer` and JWT-style tokens; LIKE fallback escapes wildcards.
- Skill source trust policy (`local`, `builtin`, `github` only; HTTP 400 for other sources), frontmatter injection neutralised, user skills cannot shadow builtins.
- `allowed_roots` setting now actually reaches file tools; subagents can no longer call `delegate_task`; subagent sessions are tagged `source=subagent` and hidden from history/search.
- Uploads capped at 25 MB + 1 byte read limit with sanitized names; internal WebSocket errors no longer leak exception text.
- Scheduler claims tasks atomically (at-most-once) and `run-now` returns 409 while a task is running.

### Fixed (hardening round)

- Context fitting never returns orphan tool messages; `max_seconds` is enforced during streaming and tool execution; transient provider errors retry within limits; cancellation interrupts pending approval waits; permission/argument errors always produce a `done` event.
- Terminal/Python process trees are killed on timeout/cancel; POSIX children run with lower CPU priority; Ollama supports `extra.num_ctx`; OpenAI-compatible providers retry once without `stream_options` when rejected; provider key hint shows only the last 4 characters.
- Frontend: AA contrast for muted text, light-mode primary button gradient, Arabic IME-safe Enter, Esc to stop, copy-code and reliable clipboard, per-chat drafts, pinned chats, local outbox queue with resume/send-now/remove, accessible modal focus handling, loading/empty/error states for every panel, instant EN/ع toggle in the top bar, shortcuts (Ctrl+N, Ctrl+,, Ctrl+B, Esc), reconnect banner.

### Known limitations

- Process-level isolation only (no container backend yet).
- Vector/semantic memory deferred; FTS5 only.
- Scheduler runs only while the KAI process is running.
- Messaging integrations and voice input not included in this release.

[0.1.0]: https://github.com/kai-framework/kai/releases/tag/v0.1.0
