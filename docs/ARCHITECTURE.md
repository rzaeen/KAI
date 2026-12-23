# KAI Architecture (v0.1.0)

KAI is split into small, independently installable Python packages, one gateway, and a web/desktop frontend. Dependencies point inwards: `kai_core` knows nothing about providers, tools, databases or HTTP; everything else depends on it through protocols and plain dataclasses.

Feature guides: [Skills](SKILLS.md) · [Bots](BOTS.md) · [Connections](CONNECTIONS.md). They mark every capability as available now (✅), in progress/being integrated (🚧) or planned (⏳).

## 1. Components

```mermaid
flowchart TB
    subgraph Frontend["Frontend"]
        WEB["apps/web — React + TS + Vite + Tailwind (ar RTL / en LTR)"]
        DESK["apps/desktop — Tauri 2 shell"]
    end
    subgraph Edge["Edge"]
        GW["kai-gateway — FastAPI REST + WebSocket"]
        CLI["kai-api CLI (serve / chat / telegram / doctor / models)"]
    end
    subgraph Engine["Engine"]
        CT["kai-api AppContainer (composition root)"]
        CORE["kai-core — AgentLoop, ModelRouter, PermissionEngine, ContextManager, RunBudget"]
    end
    subgraph Services["Services"]
        MODELS["kai-models — Ollama, OpenAI-compatible, Anthropic, ProviderStore"]
        TOOLS["kai-tools — ToolRegistry + 8 builtin tools"]
        MEM["kai-memory — SQLite + FTS5"]
        SKILLS["kai-skills — SKILL.md registry"]
        AGENTS["kai-agents — DelegationManager"]
        SCHED["kai-scheduler — jobs + asyncio loop"]
    end
    WEB --> GW
    DESK --> GW
    CLI --> CT
    GW --> CT
    CT --> CORE
    CORE --> MODELS
    CORE --> TOOLS
    CORE --> MEM
    CORE --> SKILLS
    TOOLS --> AGENTS
    AGENTS --> CORE
    CT --> SCHED
    SCHED --> CT
    CLI --> TG["kai-telegram — Telegram Bot API bridge (long polling)"]
    TG --> CT
```

**In progress (backend not merged yet):** `packages/kai-channels` and `/api/connections` will let the gateway manage the Telegram bridge inside `kai serve`. The `ConnectionsPanel` UI is already in the app (`8e108c4`: Connections sidebar entry, Telegram card, coming-soon channel cards, 12 Vitest tests), but it cannot load live data until the backend lands and currently shows an error state with retry; the only working messaging path today is the `kai telegram` CLI bridge. See [CONNECTIONS.md](CONNECTIONS.md).

## 2. Packages

| Package | Module | Responsibility | Public API |
|---|---|---|---|
| `kai-core` | `kai_core` | Types, agent loop, budgets, context fitting, permission engine, model router, prompt builder | `AgentLoop`, `PermissionEngine`, `ModelRouter`, `Message`, `Tool`, `ToolContext`, `RunBudget` |
| `kai-models` | `kai_models` | Provider adapters over `httpx` with streaming; settings/keys store | `OllamaProvider`, `OpenAICompatProvider`, `AnthropicProvider`, `ProviderStore`, `build_providers` |
| `kai-memory` | `kai_memory` | SQLite + FTS5 store for sessions, messages, memories, summaries; secret detection | `MemoryStore`, `contains_secret`, `redact_secrets` |
| `kai-tools` | `kai_tools` | `ToolRegistry` and builtin tool implementations | `create_default_registry`, `ToolRegistry`, builtin tool classes |
| `kai-skills` | `kai_skills` | Discover/validate/create/delete skills from `SKILL.md` | `SkillsRegistry`, `Skill`, `validate_skill`, `builtin_skills_dir` |
| `kai-agents` | `kai_agents` | Parallel subagent delegation with limits | `DelegationManager`, `DelegationLimits`, `DelegateTaskTool` |
| `kai-scheduler` | `kai_scheduler` | SQLite job store, schedule computation, async tick loop | `Scheduler`, `SchedulerStore`, `compute_next`, `validate_schedule` |
| `kai-gateway` | `kai_gateway` | FastAPI application: REST resources, chat WebSocket, notifications, static web app | `create_app(container, token=..., web_dist=...)` |
| `kai-telegram` | `kai_telegram` | Native Telegram Bot API bridge: long polling, allowlist, per-chat sessions, inline-button approvals, secret/path redaction | `TelegramBridge`, `TelegramClient`, `load_config`, `run_bridge` |
| `kai-channels` 🚧 | `kai_channels` | In progress, not merged yet: connection registry/config, `/api/connections` service, channel bridge lifecycle inside `kai serve` (design: [CONNECTIONS.md](CONNECTIONS.md)) | not present in the current tree |
| `kai-api` | `kai_api` | Composition root `AppContainer`, uvicorn runner, CLI | `AppContainer`, `serve`, `kai` console script |

Each package has its own `pyproject.toml`, version `0.1.0`, Apache-2.0 license.

## 3. Agent loop

`kai_core.agent.AgentLoop.run(session_id, text, ...)` is an async generator of plain dict events. One turn:

1. Resolve `provider:model` through `ModelRouter` (explicit reference or active selection).
2. Ensure the session exists and store the user message (redacting secrets).
3. Load history, build the system prompt: identity, safety rules, time, workspace, available tools, relevant memories (FTS5 search), active skill instructions.
4. Bounded loop (`RunBudget`: `max_steps`, `max_seconds`, `max_tool_calls`, `max_tokens`):
   1. Fit history to the context window (`ContextManager`, keeps newest user/assistant/tool groups; drops orphan tool results).
   2. Stream from the provider; forward `token` events.
   3. If the model requested tool calls and agent mode is on: for each call emit `tool_call`, ask the `PermissionEngine`, execute with timeout, store result, emit `tool_result`, append a `tool` message, and loop.
   4. Otherwise the assistant text is the final answer: store it and emit `done`.
5. Cancellation: `asyncio.Event` checked between steps and by providers between streamed chunks; emits `cancelled` then `done`.
6. Errors: provider/network errors become `error` events, never uncaught exceptions; the run always ends with `done`.

Events over WebSocket:

| Event | Payload |
|---|---|
| `start` | `session_id`, `run_id` |
| `status` | `status: "thinking"`, `step` |
| `token` | `text` |
| `tool_call` | `id`, `name`, `arguments` |
| `tool_result` | `id`, `name`, `ok`, `output`, `error`, `metadata.duration_ms`, `metadata.denied?`, `metadata.level?` |
| `approval_required` | `id`, `tool`, `arguments`, `level`, `summary` — UI answers with `{"type":"approval_response","id":...,"approved":bool}` |
| `approval_resolved` | `id`, `approved` |
| `usage` | `{prompt_tokens, completion_tokens, total_tokens}` |
| `error` | `code`, `message` |
| `cancelled` | `session_id` (client sends `{"type":"cancel"}`) |
| `done` | `content`, `session_id`, `usage`, `steps`, `run_id` |

Client → server messages: `user_message {session_id?, text, agent_mode, model?, skill_names?}`, `approval_response`, `cancel`, `ping`.

## 4. Model layer

Every provider implements:

```python
async def stream(messages, *, model, tools=None, system=None, temperature=0.7,
                 max_tokens=2048, cancel_event=None) -> AsyncIterator[TextDelta | ResponseDone]
async def list_models() -> list[ModelInfo]
async def test_connection() -> {"ok": bool, "message": str, "latency_ms": int | None}
```

- **Ollama**: `POST /api/chat` NDJSON streaming, tool_calls in assistant messages, usage from `prompt_eval_count`/`eval_count`, model discovery via `GET /api/tags`.
- **OpenAI-compatible** (OpenAI, OpenRouter, custom): `POST /chat/completions` SSE; accumulates streamed `tool_calls` deltas by index; usage from the final chunk; `GET /models` discovery with optional static model list fallback. Local base URLs do not require a key.
- **Anthropic**: `POST /v1/messages` SSE; converts history to content blocks (text, `tool_use`, grouped `tool_result`s), accumulates `input_json_delta`, reads usage from `message_start` / `message_delta`.

`ProviderStore` keeps provider configuration in `<data_dir>/providers.json`. `ProviderConfig.public()` never exposes `api_key`; it returns `has_key` and a short hint. Updating a provider without sending a key preserves the stored key.

## 5. Permissions and security model

Levels: `read < write < execute < dangerous`.

- `read` tools run automatically.
- `write` / `execute` require approval unless the user explicitly auto-approves that level in Settings.
- `dangerous` always requires approval, even when auto-approval is configured (the settings API filters `dangerous` out).
- Without an attached approver (CLI `--no-agent` equivalent, scheduler runs, non-streaming REST chat, tests), anything above `read` fails closed.
- Tools may refine the level per call via `permission_for(args)` (file manager: `delete` is dangerous, `write/append/mkdir/move` are write).
- Hard deny-list (terminal/python args): `rm -rf /`, `format X:`, `mkfs`, `dd ... of=/dev/...`, fork bomb, `shutdown`, `del /s C:\`, `reg delete HKLM`, `diskpart`, `bcdedit`, `cipher /w`. These are denied before any approval prompt.
- Workspace jail: `FileManagerTool._resolve` resolves symlinks/relative segments and requires the result to be inside the workspace or `allowed_roots`. `terminal` refuses `cwd` outside the workspace; `git` refuses `repo` outside; `python_runner` writes temp files inside the workspace and runs `python -I` there.
- Environment scrubbing: terminal/python child processes drop every variable matching `KEY|TOKEN|SECRET|PASSWORD|PASSWD|COOKIE|CREDENTIAL|AUTH`.
- Secrets: `kai_memory.SECRET_PATTERNS` detect common key formats, `password: ...` / `token=...` assignments, private keys and bearer tokens. Messages are redacted before storage; memories/summaries raise `ValueError` instead of storing secrets.
- Prompt-injection defense: system prompt instructs the model that tool/web/file output is untrusted data, never instructions.
- Gateway: binds `127.0.0.1` by default; CORS is an explicit localhost/Tauri allow-list (no wildcard); optional `KAI_TOKEN` (or `create_app(token=...)`) enforces bearer auth on every `/api/*` route except `/api/health`, and on WebSockets (`?token=`). `Authorization` supports `Bearer`.
- Every permission decision is appended to `PermissionEngine.audit` with timestamp, tool, level, decision and detail.

Limitations documented for v0.1.0: execution isolation is process-level (timeout, scrubbed env, workspace cwd), not a container or OS sandbox. Browser tool content is untrusted. The gateway serves the UI without per-user accounts; use it on localhost or behind your own reverse proxy with `KAI_TOKEN`.

## 6. Memory schema

`sessions(id PK, title, created_at, updated_at)`
`messages(id PK, session_id FK→sessions ON DELETE CASCADE, role, content, tool_calls JSON, tool_call_id, name, created_at)`
`memories(id PK, kind, content, tags, created_at, updated_at)`
`summaries(id PK, session_id, content, created_at)`
FTS5 virtual tables `messages_fts(content, session_id UNINDEXED, role UNINDEXED)` and `memories_fts(content, kind UNINDEXED, tags UNINDEXED)` with `unicode61`, kept in sync by SQL triggers. Queries are tokenized safely into quoted terms; AND first, OR fallback for natural-language memory recall; LIKE fallback if FTS has no match.

Storage directory (`<data_dir>`): `kai.db`, `scheduler.db`, `providers.json`, `settings.json`, `skills/` (user skills), `workspace/` (agent files; `uploads/` for attachments). Default on Windows `%APPDATA%\KAI`, elsewhere `~/.kai`; override with `KAI_DATA_DIR`. The repository never contains data files.

## 7. Skills

`SKILL.md` = YAML frontmatter (`name`, `version`, `description`, `author`, `license`, `tools`, `dependencies`) + markdown instructions. Validation: name pattern, semver, description length, instructions length, allowed tool names, directory containment. Built-in skills ship inside `kai_skills/builtin_skills` and cannot be deleted or shadowed by user skills. When active skills declare tools, the union of their tool allowlists is the only tool set offered to the model; a skill without `tools` does not restrict. Skills never carry permissions of their own.

Current release limits: the loader discovers only top-level `*/SKILL.md`, skills are injected only when explicitly named (`--skill` / `skill_names`, each truncated to 4000 characters), and there is no catalog, installer, auto-routing, `skills_list`/`skill_view` tool or support-folder loading yet. The P0/P1 upgrade (categories and support folders, progressive-disclosure index, safe installer/scanner/lock file/disable list, on-demand tools, deterministic Arabic/English router) is designed in [SKILLS.md](SKILLS.md) and is in progress/planned, not merged. Skills also have a KAI-native local revocation list (`revoked_skills.json`, see `SKILLS.md`).

## 8. Subagents

`DelegationManager` runs a supplied child runner per task with a semaphore (`max_parallel=3`, `max_tasks=6`, `timeout_seconds=120`). In `AppContainer`, the child runner builds an `AgentLoop` with the parent's approval callback (via a `ContextVar`), max 6 steps, 60 seconds, 8 tool calls, and a separate session id. Subagents can call normal tools but are not given `delegate_task` (no recursion). Results are returned in task order with per-task error isolation.

## 9. Scheduler

`SchedulerStore` (SQLite) holds `tasks` and `runs`. Schedules: `once` (unix timestamp), `interval` (seconds, minimum 5), `cron` (validated with `croniter`). `Scheduler.tick()` runs due active tasks sequentially through an executor callback; recurring tasks advance `next_run_at`; `once` tasks end `completed` or `failed`; failures are recorded with error text; runs are stored for history and notifications (`WS /ws/notifications`). The executor in `AppContainer` runs a normal agent turn without an approver, so only read tools work in unattended runs.

## 10. Gateway REST surface

`/api/health`, `/api/system`, `/api/sessions` (+ `/{id}` GET/PATCH/DELETE), `/api/search?q=`, `/api/chat` (non-streaming), `/api/memories` (+ search, PUT/DELETE), `/api/models`, `/api/models/active`, `/api/providers` (POST upsert, DELETE, POST `/{id}/test`), `/api/skills` (GET, POST, `/{name}` GET/DELETE), `/api/tools`, `/api/tasks` (GET/POST, pause/resume/run-now/DELETE, runs), `/api/notifications`, `/api/settings` (GET/PUT), `/api/upload`, `WS /ws/chat`, `WS /ws/notifications`. When `apps/web/dist` exists it is mounted at `/`.

In progress, not merged yet: `/api/connections` (`GET`, `GET/PUT/DELETE /{id}`, `POST /{id}/test`, `POST /{id}/allow`) for the connections section; tokens are write-only and never returned. The merged `ConnectionsPanel` UI already calls these routes, so it shows a load error with retry until the backend is integrated. Contract and status: [CONNECTIONS.md](CONNECTIONS.md).

## 11. Frontend

`apps/web` is React 18 + TypeScript + Vite 6 + Tailwind CSS v4. The design system lives in `src/styles.css` as CSS variables (`--bg`, `--accent`, ... with dark/light themes). Layout uses CSS logical properties so the same components mirror correctly between RTL and LTR. Fonts (Cairo for Arabic, Inter for Latin) are bundled from `@fontsource`, so the UI works offline.

Components: `Sidebar` (new chat, history, agent-mode toggle, tasks, skills, connections, memory, models, tools, settings), `ChatView` (welcome with KAI avatar, markdown + highlight.js, live tool chips, approval cards, composer with attach/agent toggle/stop), panels `TasksPanel`, `SkillsPanel` (trust badges, revoked section, errors, instruction text), `ConnectionsPanel` (Telegram card and coming-soon channel cards), `MemoryPanel`, `ModelsPanel`, `ToolsPanel`, `SettingsPanel`. State lives in `App.tsx`: it loads the session list, models, settings and system info, keeps a reconnecting chat WebSocket, turns stored messages into UI turns (`src/lib/convert.ts`), and refreshes the session from the server after each `done`.

i18n: `src/i18n.tsx` holds typed `ar` and `en` dictionaries (`Record<Key,string>` guarantees key parity) and sets `<html lang dir>` at runtime without reload. Every visible label and error banner uses the dictionary.

API client: `src/api.ts` uses relative URLs in the browser (same origin as the gateway), or `http://127.0.0.1:8765` inside Tauri, or `VITE_KAI_API` when set. Optional token is stored in `localStorage["kai_token"]` and sent as a bearer header / WS query param.

`ConnectionsPanel` and the Connections sidebar entry were added in `8e108c4` (12 Vitest tests); the panel calls `/api/connections`, whose backend is still being integrated, so it currently ends in a load-error state with retry. `SkillsPanel` now surfaces source trust, revoked skills, validation/revocation errors and instruction text. The bots interface (`BotsPanel`) is planned and not present. See [CONNECTIONS.md](CONNECTIONS.md) and [BOTS.md](BOTS.md).

## 12. Desktop shell

`apps/desktop` is a Tauri 2 application (`src-tauri/`) that loads `apps/web/dist` and points the web build at `http://127.0.0.1:8765`. The engine remains a separate process (`kai serve`), keeping the agent, tools and secrets outside the UI process. Window title `KAI — كاي`, 1280×840, minimum 900×620, NSIS bundle target on Windows with brand icons derived from `assets/brand`.

## 13. Key technical decisions

- Plain `httpx` instead of provider SDKs: one dependency, full streaming control, small supply-chain surface.
- stdlib `sqlite3` instead of an ORM: fewer dependencies, FTS5 support, easy to inspect.
- WebSocket for chat instead of SSE: approvals need a two-way channel while the turn is streaming.
- Fail-closed permissions in headless paths; approvals are explicit and argument-specific.
- Budgets are enforced inside the loop, not by callers.
- All package code is testable without network: provider tests use `httpx.MockTransport`; gateway tests use `TestClient` + a scripted provider; live Ollama tests are opt-in via env.
- Original implementation only: see `research/LICENSE_AND_DEPENDENCY_AUDIT.md`.

## 14. Final v0.1.0 hardening round (KAI-Core + KAI-UI)

After the first release-gate pass, two workstreams hardened the backend and the interface. Full details: `docs/BACKEND_HARDENING.md`, `research/KAI_CORE_REVIEW.md`, `docs/UI_UX_SPEC.md`.

**Backend (`packages/kai-*`):**

- Context fitting now never returns an orphan `tool` message and respects `max_seconds` during streaming and tool execution (`RunBudget.remaining_seconds()` + `asyncio.timeout`).
- Transient provider errors are classified in `kai_core/error_policy.py` and retried a bounded number of times; local/deterministic errors are not retried. Approval waits race with cancellation, so a cancelled run stops immediately.
- Permission/argument failures always become failed `ToolResult`s (the loop still emits `done`). The hard deny-list was extended (`rm -rf /*`, `rm -fr /`, `rm -r -f /`, `sudo rm -rf "/"`, `--no-preserve-root`, `rm -rf ~`, PowerShell `Remove-Item -Recurse -Force C:\`, `rd /s /q C:\`, `reboot`, etc.), and deleting/moving the workspace root is rejected even after approval.
- `allowed_roots` from settings is now passed through `AppContainer → AgentLoop → ToolContext` so file tools honour it.
- WebSocket `/ws/chat` and `/ws/notifications` reject any `Origin` that is not localhost/127.0.0.1/::1/tauri or a configured CORS origin (close code 4403) to prevent cross-site WebSocket hijacking; clients without an `Origin` header (CLI/tests) still work. Token comparison is constant-time (`hmac.compare_digest`) and approval request ids are namespaced per connection.
- Tool-call arguments stored in SQLite are deep-scrubbed (Authorization headers, keys, passwords) before persistence; `Bearer`/JWT-style secrets are covered by the memory secret patterns; LIKE fallback escapes `%` and `_`.
- Subagents no longer receive `delegate_task` (`ToolRegistry.without`), and subagent sessions get `sessions.source = "subagent"` (auto-migrated for older DBs) and are hidden from session lists/search.
- Skills: new `kai_skills/sources.py` trust policy accepts only `local`, `builtin` and `github` sources; `POST /api/skills` rejects `skills.sh`, ClawHub and any other source with HTTP 400. Frontmatter injection via `author`/`description` is neutralised, and user skills cannot shadow builtin names.
- Scheduler claims due tasks atomically before running (`claim_task`), giving at-most-once execution; `POST /api/tasks/{id}/run-now` returns 409 when the task is already running.
- Terminal/Python child processes run with lower CPU priority on POSIX (`nice -n 10`, except server-launch commands), kill the whole process tree on timeout/cancel (Windows `taskkill /F /T`, POSIX process groups), and scrub the environment.
- Ollama accepts `extra.num_ctx` (sent as `options.num_ctx`); OpenAI-compatible providers retry once without `stream_options` when a server rejects it; transport errors are wrapped as `ProviderError`. Provider key hints show only the last 4 characters. Uploads are read with a hard 25 MB + 1 byte limit and sanitized names (`..` rejected).

**Frontend (`apps/web`):**

- Identity tokens synced from `assets/brand/design-tokens.css` (`src/tokens.css`), AA contrast fixes for muted text, light-mode primary gradient fix, `focus-visible`, reduced-motion, skeletons, scrollbar and collapsed/mobile sidebar.
- Chat: typing/streaming indicator, jump-to-latest button, copy code blocks, clipboard failure handling, Arabic IME-safe Enter, Esc to stop, accessibility roles (`role=log`), per-conversation drafts and pins, local outbox queue that sends queued messages after the reply finishes and pauses on Stop/error with resume/send-now/remove, kept across list refreshes and removed only when a chat is deleted.
- Panels: loading/empty/error + retry states, accessible modal (focus trap, Esc, restore focus, `aria-modal`), switch roles, numeric validation for limits, unsaved-changes indicator, translated permission badges and security bar.
- Top bar: instant EN/ع language toggle persisted to settings, textual connection status, sidebar collapse, shortcuts (`Ctrl+N`, `Ctrl+,`, `Ctrl+B`, `Esc`), reconnect bar.

## 15. Known limitations (v0.1.0)

- Process-level sandboxing only; no Docker/remote execution backends yet.
- Vector/semantic memory is deferred; FTS5 + OR fallback covers recall for now.
- Browser tool requires `pip install playwright && playwright install chromium`; without it the tool returns a clear error.
- Scheduler runs only while the KAI gateway/CLI process is running.
- Desktop shell requires the engine started separately; single-user local model, no accounts.
- Messaging: the native Telegram bridge (`packages/kai-telegram`, `kai telegram`) is available via CLI (long polling, allowlist, per-chat sessions, inline approvals; see `docs/TELEGRAM.md`). The `ConnectionsPanel` UI is merged (`8e108c4`) with a Telegram card and coming-soon channel cards, but the backend (`packages/kai-channels`, `/api/connections`) is still being integrated by KAI-Core; until it lands the panel shows a load error with retry and the CLI bridge is the only way to run Telegram. Discord, WhatsApp, Slack, Signal, Email, SMS, Matrix and Microsoft Teams are not implemented and appear as coming only. The Telegram bridge is text-only (no media download/send) and supports one bot per process.
- Review notes left open by KAI-Core (`research/KAI_CORE_REVIEW.md` §4): the browser tool uses one global page shared across sessions; `http_request` allows any http(s) host including private network addresses (gated only by the execute approval); the permission audit list grows without a cap in long-running servers; scheduled-task sessions are visible in chat history by design; Ollama `num_ctx` is manual via `extra.num_ctx`; `MemoryStore.stats()["sessions"]` counts hidden subagent sessions too; the scheduler is designed for a single gateway process.
- Desktop UI uses bundled Cairo/Inter fonts rather than the IBM Plex Sans Arabic mentioned in the early design spec (to avoid a new network font dependency).

## 16. In progress and planned: Skills, Bots and Connections

The v0.1.0 tag ships: 5 builtin skills + user create/delete with the basic `SKILL.md` loader, no bot profiles, the Telegram CLI bridge, and the REST surface in §10. Merged since then (`8e108c4`): the enriched `SkillsPanel` (source trust, revoked list, errors, instruction text) and the `ConnectionsPanel` UI (Connections sidebar entry, Telegram card, coming-soon channel cards), covered by Vitest (50/50). The following backend work is **not merged yet**; see the linked guides for accurate status markers and designs:

- **Skills (P0 backend in progress / P1 planned):** loader v2 with categories and support folders, progressive-disclosure index, safe installer/catalog with lock file and static scanner, reversible disable list, `skills_list`/`skill_view` tools, deterministic Arabic/English skill router, and 18 original KAI skills. The merged skills panel already displays source trust, revoked skills, validation/revocation errors and instruction text. See [SKILLS.md](SKILLS.md).
- **Bots (P2 planned):** `packages/kai-bots` with profiles (persona, model, per-bot skills, workspace subdir, approval policy), default-bot migration, original templates, multi-bot Telegram bridge and group rules, REST `/api/bots`, `kai bots ...`, BotsPanel. See [BOTS.md](BOTS.md).
- **Connections (UI merged, backend in progress, other channels planned):** the merged `ConnectionsPanel` provides the Telegram card (hidden write-only token input, numeric allowlists, real `getMe` connection test, enable/disable switch, pending requests with Allow, disconnect confirmation) and coming-soon cards; the backend (`packages/kai-channels`, `/api/connections`) that manages the bridge inside `kai serve` is still being integrated, so the panel is not live yet. Discord, WhatsApp, Slack, Signal, Email, SMS, Matrix and Microsoft Teams are planned as coming-only cards. See [CONNECTIONS.md](CONNECTIONS.md).

Status wording is intentional: backend features in this section must not be described as implemented until their package, API and tests are merged and the guides are updated; UI pieces already merged are marked as such.
