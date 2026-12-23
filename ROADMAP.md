# KAI Roadmap

The roadmap lists shipped and planned work. Items marked ✅ are available and tested (in the **v0.1.0** tag or in the current tree, as noted); items marked ⏳ are planned and not implemented yet. Guides: [docs/SKILLS.md](docs/SKILLS.md), [docs/BOTS.md](docs/BOTS.md), [docs/CONNECTIONS.md](docs/CONNECTIONS.md).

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

## Available now — post-v0.1.0 additions (in the current tree, tested)

These landed after the v0.1.0 tag and are ready to use; the v0.1.0 snapshot remains in `docs/RELEASE_NOTES_v0.1.0.md`.

- ✅ **Skills P0 — format, catalog and 18-skill library**: loader v2 with categories and optional fields (`tags`, `triggers`, `platforms`, `related_skills`, `requires_tools`), support folders `references/templates/assets/scripts` with path containment and symlink refusal, a lightweight progressive-disclosure index in the system prompt (~1200-token budget with deterministic degradation), safe package installer from local folder/zip/GitHub@commit with zip-slip and size guards, `skills_lock.json`, static safety scanner (safe/caution/dangerous), reversible disable list (`disabled_skills.json`), full `/api/skills` surface (catalog, install, update, enable, disable, files) and `kai skills list|show|catalog|install|update|enable|disable|uninstall`, 18 original Arabic-first KAI skills (23 built-ins total), and the full SkillsPanel (Installed and Catalog tabs, search and category/status filters, secure install dialog from GitHub/folder/ZIP with scan results and an explicit dangerous override, enable/disable, update with force, files/references, raw `SKILL.md`, source trust, revoked list, errors). `docs/SKILLS.md`.
- ✅ **Connections center — Telegram live (UI + backend)**: `packages/kai-channels` (adapter protocol, registry with 8 coming-soon placeholders, config store, `ChannelManager`) and REST `/api/connections` (`GET`, `PUT`/`DELETE /{channel}`, `POST /{channel}/test`, `POST /{channel}/allow`) manage the Telegram bridge inside `kai serve`; auto-starts at gateway startup when `enabled=true` and a token is saved, stops cleanly on shutdown. Write-only hidden token never returned, numeric allowlists (empty = answers nobody), real `getMe` test (`ok`, `bot_username`, `bot_name`, `bot_id`, `error`), pending-request list (max 20: `kind`, `user_id`, `chat_id`, `username`, `first_name`, `last_name`, `seen_at`) with the Allow action that adds the user/chat and clears the request, and disconnect that stops the bridge and clears credentials. `ConnectionsPanel` (Connections sidebar entry, Telegram card, 12 Vitest tests) works live; the eight other channels return 400 on actions and 404 when unknown. Verified live against `@Aerrzaeen_bot` (`running=true`, `token_set=true`, `getMe` ok). `docs/CONNECTIONS.md`.
- ✅ **Skills P1 — on-demand loading and routing**: read-only agent tools `skills_list()` (compact index within 1200 tokens) and `skill_view(name, file_path=None)` (`read` permission without approval, safe `SKILL.md` and reference-file reads confined to the skill folder, symlink/escape/1 MB guards, disabled/revoked/untrusted skills refused); deterministic Arabic/English `SkillRouter` (Arabic normalisation, weighted `triggers`, BM25, confidence thresholds and margin; `load_one` / `suggest` up to 3 candidates / `none`, no model call or randomness); `skills_auto_route` setting defaulting to `true`; `skill_loaded` events carrying `reason`/`score`/`matched_triggers`/`matched_by` and `skill_candidates` events on ambiguity; explicit `--skill`/`skill_names` always taking precedence. `skill_view` reads `references/` content on demand while `GET /api/skills/{name}/files` remains metadata-only (`path`/`kind`/`size`). `docs/SKILLS.md`.
- ✅ **KAI bots P2 — profiles, templates, isolation and UI**: `packages/kai-bots` with `BotProfile` (persona, provider/model, scoped skills, disabled skills, allowed tools, workspace subdir, language, approval policy), SQLite `bots`/`bot_channels`/`bot_sessions` store with in-place legacy migration, protected `default` bot, resolver precedence, 6 original templates, `BotService`, `BotDispatcher` (bot-scoped `AgentLoop`, scoped `BotSkillView`, tool intersection, `<workspace>/bots/<slug>` jail with symlink/escape refusal, 403 cross-bot session protection), REST `/api/bots` (+ templates/conversations) and `bot_id` on `/api/sessions`, `/api/chat` and WS, CLI `kai bots list|templates|create|show|edit|delete` and `kai chat --bot`, `BotsPanel` (19 Vitest tests) and `BotSwitcher` (3 tests). Telegram remains single-bot and does not route through `BotDispatcher`; multi-bot Telegram and channel bindings are planned P3. `docs/BOTS.md`.
- ✅ **Settings, appearance, command palette and icon system**: `SettingsPanel` with 7 searchable sections (General, Appearance, Agent, Security, Data, Shortcuts, About); backend settings `theme` (dark/light/system), `accent` (cyan/azure/emerald/amber via `data-accent`), `font_scale` (small/medium/large), `sidebar_density` (comfortable/compact), `reduce_motion` (boolean) persisted by `/api/settings` and applied via `data-*` attributes; `Ctrl/Cmd+K` command palette (6 tests) with grouped searchable actions, plus `Ctrl/Cmd+N`, `Ctrl/Cmd+,`, `Ctrl/Cmd+B` and `Esc` shortcuts; shared `IconTile` with Lucide line icons and no emoji UI icons (10 Settings tests). `docs/UI_UX_SPEC.md`.
- ✅ **Tests/checks after these additions**: pytest 369 passed + 2 skipped (live Ollama), Vitest 96/96 across 12 files, Playwright E2E 9/9, web build passing.

## Planned — multi-bot Telegram, more channels and later releases

The items below are not implemented yet.
- ⏳ **Multi-bot Telegram and channel bindings (P3, planned)**: multi-token Telegram bridge with per-bot allowlists/sessions/approvals and group rules (mention-only, exclusive mentions, topics, loop guard), wiring KAI bot profiles to channel adapters through `BotDispatcher`/`bot_channels` (the `channels` profile field is metadata only today), and an original thread mode proposed through `propose_threads` (not a text-block protocol). Design: `docs/BOTS.md`.
- ⏳ **More channels (P3, planned)**: Discord, WhatsApp, Slack, Signal, Email, SMS, Matrix and Microsoft Teams adapters over the unified channel framework (currently shown as coming-soon cards that cannot connect). None of these are implemented. Design: `docs/CONNECTIONS.md`.

## v0.2.0 — Task-aware routing, reviewed memory, task graphs

Planned after studying oh-my-hermes (`b73bc07b`, MIT) as a conceptual reference only; no code, prompts, names or assets are reused. See `research/OH_MY_HERMES_STUDY.md` for the original KAI design of each item.

- ⏳ **Model routing by task class**: a `TaskRouter` in `kai-core` classifies a turn (`chat`, `research`, `code`, `tools-heavy`, `summarize`) using deterministic Arabic/English heuristics (optional cheap classifier), picks a per-class model chain from KAI settings, falls through only on availability errors, and emits a visible `route_changed` event. UI: Settings → Routing + "routed to" badge; CLI: `kai route preview`.
- ⏳ **Memory review with written reasons and token limits**: every candidate memory is admitted, refused or deferred with a mandatory written reason and a scope (`global` / `project` / `session`); `build_recall_pack` ranks matches and cuts them to a configurable token budget (default 600); a Memory panel tab shows active / review queue / refused with reasons and a "why wasn't this recalled?" explainer; SQLite migration from v0.1.0.
- ⏳ **Agents, DAG and Persistent goals**: validated `TaskGraph` (cycles, overlaps and unknown dependencies rejected), dependency-ordered parallel execution with declared outputs only, optional verification nodes; persistent goal runs in SQLite with rounds, budgets, recorded approach changes after repeated identical failures, pause/resume/stop.
- ⏳ **Evidence before "done"**: per-run `EvidenceLedger`; run status is `answered` / `reported_done` / `verified` from actual tool and verification results; UI badge "تم معلن" vs "مُتحقق" with evidence list; warning when completion is claimed right after a failed tool result.
- ⏳ Container/Docker execution backend for terminal and python tools
- ⏳ Separate browser page per session; optional SSRF guard (private/loopback address policy) for `http_request`
- ⏳ Conversation export (Markdown/JSON) and import; memory summary view

## v0.3.0 — Integrations

- ⏳ Multi-bot Telegram and binding KAI bot profiles to channel adapters (single-bot Telegram already works both inside the app through `kai-channels` and from the CLI via `kai-telegram` — see `docs/CONNECTIONS.md`)
- ⏳ Channel adapters for Discord, WhatsApp, Slack, Signal, Email, SMS, Matrix and Microsoft Teams on the connections framework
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
