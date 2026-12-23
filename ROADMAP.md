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
- ✅ Native Telegram bridge (`packages/kai-telegram`, `kai telegram`): long polling via httpx with no webhook, user/chat allowlist (default deny), per-chat KAI sessions saved in the shared memory store, `/start` `/help` `/new`, owner-bound inline-button tool approvals with timeout = reject, long-message chunking, and token/path/secret redaction (`docs/TELEGRAM.md`)
- ✅ Arabic-first React/TypeScript UI with RTL/LTR, dark/light, all main panels
- ✅ Tauri 2 desktop shell with NSIS bundle configuration
- ✅ pytest, Vitest, Playwright E2E, GitHub Actions CI

## v0.2.0 — Task-aware routing, reviewed memory, task graphs

Planned after studying oh-my-hermes (`b73bc07b`, MIT) as a conceptual reference only; no code, prompts, names or assets are reused. See `research/OH_MY_HERMES_STUDY.md` for the original KAI design of each item.

- ⏳ **Model routing by task class**: a `TaskRouter` in `kai-core` classifies a turn (`chat`, `research`, `code`, `tools-heavy`, `summarize`) using deterministic Arabic/English heuristics (optional cheap classifier), picks a per-class model chain from KAI settings, falls through only on availability errors, and emits a visible `route_changed` event. UI: Settings → Routing + "routed to" badge; CLI: `kai route preview`.
- ⏳ **Memory review with written reasons and token limits**: every candidate memory is admitted, refused or deferred with a mandatory written reason and a scope (`global` / `project` / `session`); `build_recall_pack` ranks matches and cuts them to a configurable token budget (default 600); a Memory panel tab shows active / review queue / refused with reasons and a "why wasn't this recalled?" explainer; SQLite migration from v0.1.0.
- ⏳ **Agents, DAG and Persistent goals**: validated `TaskGraph` (cycles, overlaps and unknown dependencies rejected), dependency-ordered parallel execution with declared outputs only, optional verification nodes; persistent goal runs in SQLite with rounds, budgets, recorded approach changes after repeated identical failures, pause/resume/stop.
- ⏳ **Evidence before "done"**: per-run `EvidenceLedger`; run status is `answered` / `reported_done` / `verified` from actual tool and verification results; UI badge "تم معلن" vs "مُتحقق" with evidence list; warning when completion is claimed right after a failed tool result.
- ⏳ Container/Docker execution backend for terminal and python tools
- ⏳ Separate browser page per session; optional SSRF guard (private/loopback address policy) for `http_request`
- ⏳ Conversation export (Markdown/JSON) and import; memory summary view
- ⏳ Keyboard shortcuts help + command palette in the desktop UI

## v0.3.0 — Integrations

- ⏳ Discord gateway built on `kai-gateway` (Telegram shipped as the native `kai-telegram` bridge)
- ⏳ MCP client and MCP server for shared memory
- ⏳ Webhook routines
- ⏳ LSP-backed code tools (definitions, references, rename) as an optional tool pack
- ⏳ Priced cost telemetry (unpriceable runs reported as unknown, never zero)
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
