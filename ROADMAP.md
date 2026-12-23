# KAI Roadmap

The roadmap lists planned work; everything marked ✅ shipped in **v0.1.0** and was tested. Items marked 🚧 are in progress/integration and not merged yet; items marked ⏳ are planned and not implemented yet. Guides: [docs/SKILLS.md](docs/SKILLS.md), [docs/BOTS.md](docs/BOTS.md), [docs/CONNECTIONS.md](docs/CONNECTIONS.md).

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

## In progress / planned — Skills, bots and connections (not released)

None of the items below is part of the v0.1.0 release tag. Merged since then: the enriched skills panel (revocation, source trust, errors, instruction text) and the `ConnectionsPanel` UI (Connections sidebar entry, Telegram card, coming-soon channel cards) in `8e108c4`, plus the native Telegram bridge via `kai telegram` (`docs/TELEGRAM.md`). Still under integration (not merged): the `/api/connections` backend and the P0 skills backend. No bot profiles or multi-bot framework exist yet (`docs/BOTS.md`).

- 🚧 **Skills — format and catalog (P0, backend in progress; UI visibility merged in `8e108c4`)**: loader v2 (categories, optional fields, `references/templates/assets/scripts` with path containment), a lightweight progressive-disclosure index (~1200-token budget), safe package installer from local folder/zip/GitHub@commit with zip-slip and size guards, `skills_lock.json`, a static safety scanner (safe/caution/dangerous), a reversible disable list, proposed APIs (`/api/skills/catalog`, install, update, enable/disable, files) and `kai skills ...` CLI, a catalog tab in the skills panel, and 18 original Arabic-first KAI skills. The merged skills panel already shows source trust, the revoked list, validation/revocation errors and instruction text. Design and status legend: `docs/SKILLS.md`.
- ⏳ **Skills — on-demand loading and routing (P1, planned)**: `skills_list` and `skill_view` read-only tools, deterministic Arabic/English skill router (normalisation, triggers, BM25, thresholds; explicit user choice always wins), token budgets, and `skill_loaded` / `skill_candidates` events. Design: `docs/SKILLS.md`.
- 🚧 **Connections center — Telegram UI merged, backend in progress**: the `ConnectionsPanel` UI is in the app (`8e108c4`): Connections sidebar entry, Telegram card (hidden token input, numeric allowlists, connection test, enable/disable switch, pending requests with an Allow action, disconnect confirmation), coming-soon cards for other channels, 12 Vitest tests. The backend is still being integrated: `packages/kai-channels` and REST `/api/connections` (`GET`, `GET/PUT/DELETE /{id}`, `POST /{id}/test`, `POST /{id}/allow`) managing the Telegram bridge inside `kai serve`; until it lands the panel shows a load error with retry and the Telegram CLI bridge (`kai telegram`) is the working path. Design and contract: `docs/CONNECTIONS.md`.
- ⏳ **KAI bots (P2, planned)**: `packages/kai-bots` profile store and dispatcher (persona, model, per-bot skills, workspace subdir, approval policy), default-bot migration, 6 original bot templates, multi-bot Telegram bridge with per-bot allowlists/sessions/approvals and group rules (mention-only, exclusive mentions, topics, loop guard), proposed REST `/api/bots`, CLI `kai bots ...` and `kai chat --bot`, BotsPanel and BotSwitcher. No bot framework exists in the current tree. Design: `docs/BOTS.md`.
- ⏳ **More channels (P3, planned)**: Discord, WhatsApp, Slack, Signal, Email, SMS, Matrix and Microsoft Teams adapters over the unified channel framework (shown as coming-soon cards once the backend lands; they cannot connect), plus an original thread mode proposed through a `propose_threads` tool (not a text-block protocol). None of these are implemented. Design: `docs/CONNECTIONS.md`.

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

- ⏳ Channel adapters for Discord, WhatsApp, Slack, Signal, Email, SMS, Matrix and Microsoft Teams on the connections framework (Telegram ships as the native `kai-telegram` bridge; the in-app Telegram connection card UI is merged and its backend is under integration — see `docs/CONNECTIONS.md`)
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
