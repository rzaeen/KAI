# KAI Roadmap

The roadmap lists planned work; everything marked ✅ shipped in **v0.1.0** and was tested. Items marked ⏳ are not implemented yet.

## v0.1.0 — First usable release (current)

- ✅ Independent Apache-2.0 repository, original architecture and brand identity
- ✅ Core agent loop with streaming, tool calling, cancellation, budgets, usage tracking
- ✅ Ollama, OpenAI-compatible (OpenAI / OpenRouter / custom) and Anthropic providers
- ✅ Permission engine with approvals, hard deny-list, workspace jail
- ✅ Builtin tools: file manager, terminal, python runner, git, web search, http, system info, browser (Playwright)
- ✅ SQLite + FTS5 memory with secret protection
- ✅ Skills registry with 5 builtin skills and user skill creation
- ✅ Subagent delegation with limits
- ✅ Scheduler (once / interval / cron) with pause, resume and history
- ✅ FastAPI REST + WebSocket gateway and CLI (`serve`, `chat`, `doctor`, `models`, `version`)
- ✅ Arabic-first React/TypeScript UI with RTL/LTR, dark/light, all main panels
- ✅ Tauri 2 desktop shell with NSIS bundle configuration
- ✅ pytest, Vitest, Playwright E2E, GitHub Actions CI

## v0.2.0 — Deeper autonomy, safer sandbox

- ⏳ Container/Docker execution backend for terminal and python tools
- ⏳ Richer browser tool (screenshot, multi-tab, selectors) behind permissions
- ⏳ Memory summarisation job + user-facing summary view
- ⏳ Conversation export (Markdown/JSON) and import
- ⏳ Provider model management (enable/disable models, default per provider)
- ⏳ Keyboard shortcuts and command palette in the desktop UI

## v0.3.0 — Integrations

- ⏳ Telegram and Discord gateways built on `kai-gateway`
- ⏳ MCP client integration
- ⏳ Webhook routines
- ⏳ Optional local vector search for memory (only if benchmarks justify it)

## v0.4.0 — Desktop & distribution

- ⏳ Installers for Windows, Linux (AppImage/deb) and macOS
- ⏳ Code signing / notarization guidance
- ⏳ Automatic update check
- ⏳ Voice input and speech output

## Later

- ⏳ Plugin marketplace for skills and tools
- ⏳ Multi-user gateway accounts and roles
- ⏳ Official Arabic and English documentation site

## How to help

Pick an item, open an issue to coordinate, and follow `CONTRIBUTING.md`. Documentation, translations, example skills, and tests are as valuable as code.
