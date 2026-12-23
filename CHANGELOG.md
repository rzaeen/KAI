# Changelog

All notable changes to KAI are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/) and the project uses [Semantic Versioning](https://semver.org/).

## [0.1.0] — 2026-12-23

First public source release.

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

### Known limitations

- Process-level isolation only (no container backend yet).
- Vector/semantic memory deferred; FTS5 only.
- Scheduler runs only while the KAI process is running.
- Messaging integrations and voice input not included in this release.

[0.1.0]: https://github.com/kai-framework/kai/releases/tag/v0.1.0
