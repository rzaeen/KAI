# KAI Architecture (v0.1.0)

KAI is split into small, independently installable Python packages, one gateway, and a web/desktop frontend. Dependencies point inwards: `kai_core` knows nothing about providers, tools, databases or HTTP; everything else depends on it through protocols and plain dataclasses.

Feature guides: [Skills](SKILLS.md) · [Bots](BOTS.md) · [Connections](CONNECTIONS.md). They mark every capability as available now (✅) or planned (⏳). The v0.1.0 tag is the release baseline; connections, channels, skills P0/P1, KAI bots and task-aware model routing described here are additions merged after it and are available in the current tree.

## 1. Components

```mermaid
flowchart TB
    subgraph Frontend["Frontend"]
        WEB["apps/web — React + TS + Vite + Tailwind (ar RTL / en LTR)"]
        DESK["apps/desktop — Tauri 2 shell"]
    end
    subgraph Edge["Edge"]
        GW["kai-gateway — FastAPI REST + WebSocket"]
        CLI["kai-api CLI (serve / chat / route / telegram / doctor / models)"]
    end
    subgraph Engine["Engine"]
        CT["kai-api AppContainer (composition root)"]
        CORE["kai-core — AgentLoop, ModelRouter, TaskRouter, EvidenceLedger, PermissionEngine, ContextManager, RunBudget, SkillRouter"]
    end
    subgraph Services["Services"]
        MODELS["kai-models — Ollama, OpenAI-compatible, Anthropic, ProviderStore"]
        TOOLS["kai-tools — ToolRegistry + builtin tools (incl. skills_list / skill_view)"]
        MEM["kai-memory — SQLite + FTS5, scopes, reviews, recall pack"]
        SKILLS["kai-skills — SKILL.md registry, catalog, installer, index, reference files"]
        CH["kai-channels — channel registry, config store, Telegram lifecycle"]
        BOTS["kai-bots — profiles, templates, resolver, dispatcher"]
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
    CT --> CH
    CH --> TG["kai-telegram — Telegram Bot API bridge (long polling)"]
    TG --> CT
    CLI --> TG
    CT --> BOTS
    BOTS --> CORE
    BOTS --> SKILLS
    BOTS --> TOOLS
```

**Connections are available now:** `kai-channels` is owned by `AppContainer` and exposed by the gateway at `/api/connections`; the app's `ConnectionsPanel` works live against it. When `kai serve` starts, the channel manager starts the Telegram adapter automatically if `enabled=true` and a token is saved, and stops it on shutdown. The same `kai-telegram` bridge remains available from the terminal via `kai telegram` (do not run both with the same token). Discord, WhatsApp, Slack, Signal, Email, SMS, Matrix and Microsoft Teams are registered only as coming-soon placeholders. See [CONNECTIONS.md](CONNECTIONS.md).

**KAI bots are available now:** `kai-bots` is owned by `AppContainer` and exposed at `/api/bots`; `BotDispatcher` builds a bot-scoped `AgentLoop` with its own persona, model, skill view, tool subset, workspace and approval policy. The Telegram bridge and the channel layer are still single-bot and do not route through `BotDispatcher`; linking KAI bots to channels (including multi-bot Telegram) is planned P3. See [BOTS.md](BOTS.md).

## 2. Packages

| Package | Module | Responsibility | Public API |
|---|---|---|---|
| `kai-core` | `kai_core` | Types, agent loop, budgets, context fitting, permission engine, model router, deterministic skill router, deterministic task router and routing-chain helpers, evidence ledger and status computation, prompt builder | `AgentLoop`, `PermissionEngine`, `ModelRouter`, `SkillRouter`, `RouteDecision`, `TaskRouter`, `TaskRouteDecision`, `TASK_CLASSES`, `select_chain_entry`, `validate_routing_chains`, `EvidenceLedger`, `EvidenceEntry`, `compute_run_status`, `classify_tool_result`, `Message`, `Tool`, `ToolContext`, `RunBudget` |
| `kai-models` | `kai_models` | Provider adapters over `httpx` with streaming; settings/keys store | `OllamaProvider`, `OpenAICompatProvider`, `AnthropicProvider`, `ProviderStore`, `build_providers` |
| `kai-memory` | `kai_memory` | SQLite + FTS5 store for sessions, messages, scoped memories, summaries and the review queue; deterministic token-budgeted recall packs; secret detection | `MemoryStore`, `MemoryValidationError`, `MemoryReviewNotFound`, `MemoryReviewConflict`, `MEMORY_SCOPES`, `REVIEW_DECISIONS`, `DEFAULT_PROPOSAL_REASON`, `normalize_memory_scope`, `build_recall_pack`, `build_recall_pack_for_store`, `clamp_recall_tokens`, `estimate_recall_tokens`, `contains_secret`, `redact_secrets` |
| `kai-tools` | `kai_tools` | `ToolRegistry` and builtin tool implementations, including read-only `skills_list` and `skill_view` | `create_default_registry`, `ToolRegistry`, `SkillsListTool`, `SkillViewTool`, builtin tool classes |
| `kai-skills` | `kai_skills` | Loader v2 (categories, support folders), index builder, revocation/disable lists, catalog, safe package installer/lock, static scanner, 23 built-in skills, safe reference reads | `SkillsRegistry`, `Skill`, `validate_skill`, `SkillPackageManager`, `scan_skill_files`, `build_skill_index`, `builtin_skills_dir`, `SkillsListTool`, `SkillViewTool` |
| `kai-agents` | `kai_agents` | Parallel subagent delegation with limits | `DelegationManager`, `DelegationLimits`, `DelegateTaskTool` |
| `kai-scheduler` | `kai_scheduler` | SQLite job store, schedule computation, async tick loop | `Scheduler`, `SchedulerStore`, `compute_next`, `validate_schedule` |
| `kai-gateway` | `kai_gateway` | FastAPI application: REST resources, chat WebSocket, notifications, static web app | `create_app(container, token=..., web_dist=...)` |
| `kai-telegram` | `kai_telegram` | Native Telegram Bot API bridge: long polling, allowlist, per-chat sessions, inline-button approvals, secret/path redaction | `TelegramBridge`, `TelegramClient`, `load_config`, `run_bridge` |
| `kai-channels` | `kai_channels` | Unified channel layer: adapter protocol, registry with 8 coming-soon placeholders, atomic Telegram config store (`telegram.json`), `ChannelManager` lifecycle inside `kai serve`, `TelegramAdapter` (status, test `getMe`, allow, pending requests, delete) | `ChannelAdapter`, `ChannelRegistry`, `ChannelManager`, `ChannelConfigStore`, `TelegramAdapter`, `PLANNED_CHANNELS` |
| `kai-bots` | `kai_bots` | KAI bot profiles, SQLite store (bots, bot_channels, bot_sessions) and legacy migration, resolver, 6 original templates, persona and scoped skill view, dispatcher, workspace jail, session ownership | `BotProfile`, `BotStore`, `BotResolver`, `BotService`, `BotDispatcher`, `BotSkillView`, `TEMPLATES` |
| `kai-api` | `kai_api` | Composition root `AppContainer`, uvicorn runner, CLI | `AppContainer`, `serve`, `kai` console script |

Each package has its own `pyproject.toml`, version `0.1.0`, Apache-2.0 license.

## 3. Agent loop

`kai_core.agent.AgentLoop.run(session_id, text, ...)` is an async generator of plain dict events. One turn:

1. Classify the turn with the deterministic `TaskRouter` (`chat`, `research`, `code`, `tools-heavy` or `summarize`; the class is also included in `done.task_class`). When `routing_enabled` is true and the turn has no explicit model reference (including a bot's own provider/model or a request `model`), select the first available `provider:model` entry from `routing_chains[task_class]` and use it for the whole turn. If that pair differs from the router's active provider/model, emit `route_changed` once before streaming starts. Without routing (or with no available entry, or with an explicit/bot model), resolve `provider:model` through `ModelRouter` as before. See [Task-aware model routing](#task-aware-model-routing) below.
2. Ensure the session exists and store the user message (redacting secrets).
3. Load history, build the system prompt: identity, safety rules, time, workspace, available tools, relevant memories from the deterministic token-budgeted recall pack (scope-filtered: `global`/`project`/`session`; real recalls increment `use_count`/`last_used_at`), the lightweight skills index (built from enabled skills, ~1200-token budget; emits `skill_index`), the original evidence rule (state plainly what was verified with tool/test evidence and what remains unverified), and skill instructions for the turn. Explicit selection (`--skill` / `skill_names`) always wins; otherwise, when `skills_auto_route` is true (default), the deterministic `SkillRouter` may auto-load one confident match (`reason: "auto_route"`) or emit `skill_candidates` on ambiguity without loading anything. Loaded skills emit `skill_loaded`.
4. Bounded loop (`RunBudget`: `max_steps`, `max_seconds`, `max_tool_calls`, `max_tokens`):
   1. Fit history to the context window (`ContextManager`, keeps newest user/assistant/tool groups; drops orphan tool results).
   2. Stream from the provider; forward `token` events.
   3. If the model requested tool calls and agent mode is on: for each call emit `tool_call`, ask the `PermissionEngine`, execute with timeout, record the result in the run's `EvidenceLedger` (`classify_tool_result`), store result, emit `tool_result`, append a `tool` message, and loop.
   4. Otherwise the assistant text is the final answer: store it and emit `done`.
5. Cancellation: `asyncio.Event` checked between steps and by providers between streamed chunks; emits `cancelled` then `done`.
6. Errors: provider/network errors become `error` events, never uncaught exceptions; the run always ends with `done`.
7. Evidence: every run emits one `evidence` event (`entries`, `status`) before `done` (including an early provider error, which yields empty entries and `answered`) and includes `evidence_status` and `evidence` in `done`.

Events over WebSocket:

| Event | Payload |
|---|---|
| `start` | `session_id`, `run_id`, `bot_id?` |
| `status` | `status: "thinking"`, `step` |
| `token` | `text` |
| `tool_call` | `id`, `name`, `arguments` |
| `tool_result` | `id`, `name`, `ok`, `output`, `error`, `metadata.duration_ms`, `metadata.denied?`, `metadata.level?` |
| `approval_required` | `id`, `tool`, `arguments`, `level`, `summary` — UI answers with `{"type":"approval_response","id":...,"approved":bool}` |
| `approval_resolved` | `id`, `approved` |
| `usage` | `{prompt_tokens, completion_tokens, total_tokens}` |
| `error` | `code`, `message` |
| `cancelled` | `session_id` (client sends `{"type":"cancel"}`) |
| `skill_index` | `count`, `tokens` — emitted when the automatic skills index is injected |
| `skill_loaded` | `name`, `version`, `category`, `source`, `chars`, `included_chars`, `truncated`, `reason` (`explicit` / `auto_route`), `score`, `matched_triggers`, `matched_by` — one per loaded skill |
| `skill_candidates` | `candidates` (each: `name`, `score`, `bm25`, `trigger_score`, `matched_triggers`, `matched_terms`, `matched_by`), `names`, `reason`, `score`, `margin` — emitted on ambiguous routing without loading |
| `route_changed` | `task_class`, `provider`, `model`, `reason`, `previous_model` — emitted once before streaming when routing selects a different provider/model for the turn; omitted when the active or explicit/bot model is kept |
| `evidence` | `entries` (each: `kind`, `source`, `ok`, `detail`, `ts`), `status` (`answered` / `reported_done` / `verified`) — emitted once before `done`; entries come only from real tool results recorded during the run |
| `done` | `content`, `session_id`, `usage`, `steps`, `run_id`, `active_skills`, `bot_id?`, `task_class`, `evidence_status`, `evidence` |

Client → server messages: `user_message {session_id?, text, agent_mode, model?, skill_names?, bot_id?}`, `approval_response`, `cancel`, `ping`. An unknown `bot_id` emits `error` with code `bot_not_found` and ends with `done` while the socket stays usable; a session owned by another bot is refused with HTTP/WS 403.

**Bot-scoped turns:** `AppContainer.bots` (`BotService`) resolves a bot by explicit `id`/`slug`, then channel external bot id, then channel chat id, falling back to the protected `default` bot. `BotDispatcher` builds a fresh `AgentLoop` per bot: its own workspace (`<workspace>/bots/<slug>/` for non-default bots, with an optional relative `workspace_subdir` and symlink/escape refusal), a `BotSkillView` restricted to `skill_names` minus `disabled_skills` (default bot with empty list inherits all active skills; custom bot with empty list gets none), an `allowed_tools` intersection, model resolution (`provider:model`, provider default, or active model), approval policy (`always_ask` clears auto-approvals), and persona/language extended system prompt; when the bot has no own model (and the request has no explicit model) the shared `routing_enabled`/`routing_chains` settings may pick the model. Subagents inherit the bot's workspace/tool/skill scope.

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

### Task-aware model routing

`kai_core/task_router.py` is an original, deterministic, model-free classifier. It maps a message to one of five classes in `TASK_CLASSES`: `chat`, `research`, `code`, `tools-heavy`, `summarize`. It normalises Arabic through the same helper as the skill router, scores weighted Arabic/English term rules plus raw code signals (fenced blocks, inline code, source-code file extensions), and applies a fixed tie-break priority (`code` > `research` > `summarize` > `tools-heavy` > `chat`). No signals means `chat`. `TaskRouteDecision` carries `task_class`, a human-readable `reason` and `matched_signals`; `TaskRouter.classify`, `route`, `__call__` and the module-level `classify`, `route`, `classify_text` are aliases for the same behaviour. There is no LLM classifier, randomness or hidden state.

Two settings control routing: `routing_enabled` (boolean, default `false`) and `routing_chains` (mapping of the five class names to lists of `provider:model` strings, default empty lists). Both live in `AppContainer.settings`, are returned and updated through `GET/PUT /api/settings`, and persist in `<data_dir>/settings.json`. `validate_routing_chains` accepts only known class keys, validates each entry, de-duplicates while preserving order, rejects chains longer than 16 entries, fills missing classes with empty lists, and rejects a malformed shape or entry; on `PUT`, invalid routing values are ignored and the previous valid values are kept. Entry syntax is a simple provider id plus `:` plus a model id (model ids may contain `.`, `:`, `/`, `@`, `+`, `-`, e.g. `ollama:qwen2.5:7b`).

`select_chain_entry(router, chains, task_class)` returns the first entry whose provider is registered in `ModelRouter`; if the provider publishes a static model list (`default_models` or `models`), the model must be in it, while dynamic providers without a static list are accepted. It performs no network probe. In `AgentLoop.run`, every turn is classified; when `routing_enabled` is true and the turn has no explicit `model_ref` (including a bot's own provider/model or a request model), the selected pair is used for every provider call in that turn. If the pair differs from the router's active provider/model, a single `route_changed` event is emitted before streaming; an empty chain, no available entry, a disabled setting, or the same active model keeps the normal resolution and emits nothing. There is no automatic fallback to another chain entry if the chosen model fails during execution. `BotDispatcher` passes the shared routing settings to each bot loop; a bot with its own provider/model or a request model bypasses routing, while a bot without either can use routing. `AppContainer.preview_route(text)` classifies and selects from **saved** settings without network calls or mutation.

### Evidence ledger

`kai_core/evidence.py` implements a per-run `EvidenceLedger` that records only what actually happened in the run. It does not execute tools, call a model or invent outcomes. Entries have `kind`, `source`, `ok`, `detail` and `ts`; `detail` is whitespace-collapsed and truncated to 400 characters. Kinds are `tool_result`, `command_exit`, `test_summary` and `user_accepted`; the verification kinds are `command_exit`, `test_summary` and `user_accepted`. `compute_run_status(entries)` (also `run_status` and `EvidenceLedger.compute_status()`) is deterministic:

- `answered`: no entries at all (for example a direct reply without tool calls, or a run that failed before any tool entry).
- `verified`: after the last failed entry there is at least one successful entry whose kind is a verification kind; anything failed after it would make it the new last failure. A successful read/write `tool_result` alone is never enough.
- `reported_done`: any other case with at least one entry.

`classify_tool_result(tool_name, result)` derives the entry from a real `ToolResult`. Known execution tools (`terminal`, `python_runner`, `run_python`, `run_command`, `shell`, `bash`, `test_runner`, `run_tests`, `pytest`) and names containing `test` produce `test_summary` when the output contains a Pytest/Unittest summary pattern (a visible failure summary is recorded as failed even when a wrapper returned `ok=True`), otherwise `command_exit`; all other tools produce `tool_result`. `AgentLoop` creates a ledger per run, records every tool result (including unknown, denied or failed tools), and emits one `evidence` event before `done`; `done` also carries `evidence_status` and `evidence`. `user_accepted` is a supported ledger/model/UI kind, but the current tool flow does not record it automatically. The system prompt includes an original evidence rule asking the model to state plainly what was verified and what remains unverified. Limits: evidence is per-run in process memory and is not persisted to SQLite, so reloading a saved conversation does not restore the badge/list; the status reflects tool-reported outcomes, not independent proof of code or test correctness.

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
`memories(id PK, kind, content, tags, created_at, updated_at, scope, reason, project_path, session_id, last_used_at, use_count)`
`memory_reviews(id PK, candidate, kind, tags, scope, project_path, session_id, decision CHECK(deferred|admitted|refused), reason, reviewer, created_at, decided_at)`
`summaries(id PK, session_id, content, created_at)`
Migration for existing v0.1 databases adds the six new `memories` columns only when absent (defaults: `scope='global'`, empty reason/project/session, `use_count=0`) and creates `memory_reviews` with indexes on `decision` and `scope`; existing memories stay active as `global`.
FTS5 virtual tables `messages_fts(content, session_id UNINDEXED, role UNINDEXED)` and `memories_fts(content, kind UNINDEXED, tags UNINDEXED)` with `unicode61`, kept in sync by SQL triggers. Queries are tokenized safely into quoted terms; AND first, OR fallback for natural-language memory recall; LIKE fallback if FTS has no match.

### Memory review, scopes and recall pack

Only active rows in `memories` are recall candidates; `memory_reviews` rows with `decision='deferred'` or `'refused'` never enter the recall pack. Scopes: `global` is always eligible; `project` is eligible only when its `project_path` matches the current workspace after path normalisation (slashes and case); `session` only when its `session_id` matches the current session. `propose_memory` validates scope (`global`/`project`/`session`), refuses secret-like content or reasons, stores `deferred` with a default reason «بانتظار المراجعة». `admit_review` and `refuse_review` require a non-empty written reason (store validation, gateway returns 400 for a missing reason, 404 for an unknown id and 409 for an already decided review); admit is transactional, inserts the active memory with the candidate's kind/tags/scope/project_path/session_id and the decision reason, and marks the review `admitted` with reviewer and `decided_at`; refuse marks it `refused`. Decisions are final and there is no endpoint to edit `scope` or `reason` after creation.

`kai_memory/recall.py::build_recall_pack` (also `MemoryStore.build_recall_pack`) is deterministic with no model call. Inputs: query, `token_budget` (clamped to 100..4000, default 600), `session_id`, `workspace`, optional explicit `scope`, `limit` (1..50, default 5), `record_usage` (default true) and `task_class` (accepted for future ranking hints, not used yet). Steps: gather all active memories; match by FTS5 `search_memories`; mark every other active memory `no_match`; drop matched memories whose scope does not fit (or does not equal an explicit scope) as `scope_mismatch`; sort eligible matches by kind priority (`preference` > `fact` > others), then newest `updated_at`/`created_at`, then higher id; collapse whitespace/case-insensitive duplicate contents as `duplicate`; append items while within `limit` and budget, reporting the rest as `token_budget`. Token cost is `max(1, len(text)//3 + 1)` (a conservative ~3 characters/token estimate). Result: `{items, used_tokens, budget, discarded}` with each discarded entry carrying `reason`. When `record_usage` is true, used ids increment `use_count` and set `last_used_at`; the preview endpoint passes `record_usage=False`. `AgentLoop._relevant_memories` calls the pack with the session, workspace, task class, limit and configured `memory_recall_tokens`, uses only the item contents, and falls back to legacy `search_memories` (truncated to `tokens*3`) if the pack raises. Settings: `memory_recall_tokens` is clamped to 100..4000 on load and update, invalid values are ignored, and the agent loop clamps to the same range. Deliberate limits: the agent does not automatically propose memories and has no propose-memory tool (only the UI and `POST /api/memories/proposals` create proposals); the recall preview does not pass `session_id`, so session-scoped memories appear as `scope_mismatch` there; the panel's add form sends no `project_path`/`session_id`; token estimates are approximate.

Storage directory (`<data_dir>`): `kai.db`, `scheduler.db`, `providers.json`, `settings.json`, `skills/` (user/installed skills in `<name>/` or `<category>/<name>/`), `skills_lock.json` (managed installs), `disabled_skills.json` (reversible disable list), `revoked_skills.json` (optional revocation list), `telegram.json` (channel config; token stored with restrictive permissions and never returned by APIs), `telegram_state.json` (Telegram polling offset and per-chat session map), `workspace/` (agent files; `uploads/` for attachments). Default on Windows `%APPDATA%\KAI`, elsewhere `~/.kai`; override with `KAI_DATA_DIR`. The repository never contains data files.

## 7. Skills

`SKILL.md` = YAML frontmatter (`name`, `version`, `description`; optional `tools`, `dependencies`, `category`, `tags`, `triggers`, `platforms`, `related_skills`, `requires_tools`, `author`, `license`, `source`) + markdown instructions. The loader v2 discovers both `<name>/SKILL.md` and `<category>/<name>/SKILL.md` under `builtin_skills/` and the user skills dir, and safely lists support folders `references/`, `templates/`, `assets/`, `scripts/` (no symlinks, no escapes, 1 MB/file, 5 MB and 200 files total). Validation checks name, semver, description/instructions length, known tool names, optional list bounds and directory containment. Built-in skills (23: 5 core + 18 original Arabic-first skills in 6 categories) ship inside `kai_skills/builtin_skills` and cannot be deleted or shadowed by user skills.

Every turn the agent injects a deterministic, budgeted skills index (`index.py`, default 1200 tokens; sorted, short descriptions capped at 100 chars; degrades full → compact → names by category → trimmed names). Disabled, revoked or invalid skills are excluded from the index and from loading. Explicitly activated skills (`--skill` / `skill_names`) always win: they inject their instructions (each truncated to 4000 chars), emit `skill_loaded` with `reason: "explicit"`, and narrow the offered tool set to the union of their declared `tools` (a skill without `tools` does not restrict). With no explicit selection and `skills_auto_route` enabled (default `true` in `/api/settings`), `SkillRouter` normalises Arabic/English text, scores declared `triggers` (weighted highest) and BM25 over name/description/tags/triggers, and uses confidence thresholds plus a margin over the runner-up to decide `load_one`, `suggest` (up to 3 candidates, emitted as `skill_candidates`) or `none`; it never calls a model and excludes disabled, revoked and untrusted skills. Skills never carry permissions of their own.

The P0 management surface is available: catalog (`GET /api/skills/catalog`), install (`POST /api/skills/install`) from local folder/zip or GitHub `owner/repo@commit` (branch/tag only with explicit `allow_branch`), update, enable/disable via `disabled_skills.json`, file listing, a lock file (`skills_lock.json`), and a static safety scanner that refuses `dangerous` packages by default. The CLI exposes `kai skills list|show|catalog|install|update|enable|disable|uninstall`. Skills also have a KAI-native local revocation list (`revoked_skills.json`). The web Skills panel exposes both Installed and Catalog tabs with filters, a secure install dialog (GitHub/folder/ZIP with scanner results and an explicit dangerous override), enable/disable, update with `force`, files/references listing, and raw `SKILL.md`. The P1 agent surface is also available: `skills_list()` (compact index within 1200 tokens) and `skill_view(name, file_path=None)` (read-only, `read` permission with no approval, path jail with symlink refusal, 4000-char skill body and 60,000-char resource caps, disabled/revoked/untrusted skills refused); `skill_view` can read `references/` file contents, while `GET /api/skills/{name}/files` returns `path`/`kind`/`size` metadata only and does not return file contents yet. See [SKILLS.md](SKILLS.md).

## 8. Subagents

`DelegationManager` runs a supplied child runner per task with a semaphore (`max_parallel=3`, `max_tasks=6`, `timeout_seconds=120`). In `AppContainer`, the child runner builds an `AgentLoop` with the parent's approval callback (via a `ContextVar`), max 6 steps, 60 seconds, 8 tool calls, and a separate session id. Subagents can call normal tools but are not given `delegate_task` (no recursion). Results are returned in task order with per-task error isolation.

## 9. Scheduler

`SchedulerStore` (SQLite) holds `tasks` and `runs`. Schedules: `once` (unix timestamp), `interval` (seconds, minimum 5), `cron` (validated with `croniter`). `Scheduler.tick()` runs due active tasks sequentially through an executor callback; recurring tasks advance `next_run_at`; `once` tasks end `completed` or `failed`; failures are recorded with error text; runs are stored for history and notifications (`WS /ws/notifications`). The executor in `AppContainer` runs a normal agent turn without an approver, so only read tools work in unattended runs.

## 10. Gateway REST surface

`/api/health`, `/api/system`, `/api/sessions` (+ `/{id}` GET/PATCH/DELETE), `/api/search?q=`, `/api/chat` (non-streaming), `/api/memories` (GET list with `kind`/`scope`, POST create with optional `scope`/`reason`/`project_path`/`session_id`, PUT/DELETE `/{id}`, GET `/search`), `/api/memories/reviews` (GET with `decision`/`scope`), `/api/memories/proposals` (POST), `/api/memories/reviews/{id}/admit` and `/refuse` (POST with required `reason`), `/api/memories/recall-preview` (POST `{query, token_budget?, scope?}`), `/api/models`, `/api/models/active`, `/api/providers` (POST upsert, DELETE, POST `/{id}/test`), `/api/skills` (GET list, POST create), `/api/skills/catalog` (GET), `/api/skills/install` (POST), `/api/skills/{name}` (GET/DELETE), `/api/skills/{name}/files` (GET), `/api/skills/{name}/update` (POST), `/api/skills/{name}/enable` and `/disable` (POST), `/api/connections` (GET), `/api/connections/{channel}` (PUT, DELETE), `/api/connections/{channel}/test` (POST), `/api/connections/{channel}/allow` (POST), `/api/tools`, `/api/tasks` (GET/POST, pause/resume/run-now/DELETE, runs), `/api/notifications`, `/api/settings` (GET/PUT), `/api/route/preview` (POST), `/api/upload`, `WS /ws/chat`, `WS /ws/notifications`. When `apps/web/dist` exists it is mounted at `/`.

Connections API details: channel tokens are write-only and never returned in any response or error; `GET /api/connections` lists Telegram plus the eight coming-soon placeholders; `POST /{channel}/test` returns `{ok, bot_username, bot_name, bot_id, error}`; `POST /{channel}/allow` accepts `user_id` or `chat_id`; upcoming channels return 400 and unknown channels 404. Contract and status: [CONNECTIONS.md](CONNECTIONS.md).

Bots API: `GET /api/bots` (`{bots, templates, default_bot_id}`), `GET /api/bots/templates`, `POST /api/bots`, `GET/PATCH/DELETE /api/bots/{bot_id}` (accepts id or slug), `POST /api/bots/{bot_id}/templates/apply`, `GET /api/bots/{bot_id}/conversations`; `/api/sessions` accepts and filters by `bot_id`; `POST /api/chat` and WS `user_message` accept `bot_id`. Errors: 400 validation/template/default-protection, 404 unknown, 409 duplicate slug, 403 cross-bot session. `GET/PUT /api/settings` also persist appearance keys `theme` (`dark`/`light`/`system`), `accent` (`cyan`/`azure`/`emerald`/`amber`), `font_scale` (`small`/`medium`/`large`), `sidebar_density` (`comfortable`/`compact`), and `reduce_motion` (boolean), plus routing keys `routing_enabled` (boolean, default `false`) and `routing_chains` (object of the five class names to `provider:model` lists); invalid values are ignored safely and keep the previous value. See [BOTS.md](BOTS.md).

Task-routing API and CLI: `POST /api/route/preview` accepts `{text}` (non-empty string; 401 without the bearer token when auth is enabled, 422 for empty text) and returns `{task_class, reason, provider, model, chain, enabled}` computed from saved settings, without saving or mutating anything. `kai route preview "<text>" [--json]` prints the same result (task class, reason, enabled flag, selected model, chain) and exits 2 on missing text or an unknown subcommand. The description of the routing classes, chain limits and the absence of runtime fallback is in [Task-aware model routing](#task-aware-model-routing) above.

Memory API: `GET /api/memories` filters by `kind` and `scope`; `POST /api/memories` defaults a blank reason to `manual`; `GET /api/memories/reviews` filters by `decision` (`deferred`/`admitted`/`refused`) and `scope`; `POST /api/memories/proposals` creates a `deferred` candidate; `POST /api/memories/reviews/{id}/admit` returns `{review, memory}` and `/refuse` returns `{review}`; missing/blank decision reasons return 400, unknown ids 404 and already decided reviews 409 (invalid scope/decision values are 400). `POST /api/memories/recall-preview` accepts a non-empty query plus optional `token_budget` and `scope`, falls back to saved `memory_recall_tokens`, and returns `{items, used_tokens, budget, discarded}` without recording usage. All memory routes are auth-protected. See [Memory review, scopes and recall pack](#memory-review-scopes-and-recall-pack).

## 11. Frontend

`apps/web` is React 18 + TypeScript + Vite 6 + Tailwind CSS v4. The design system lives in `src/styles.css` as CSS variables (`--bg`, `--accent`, ... with dark/light themes). Layout uses CSS logical properties so the same components mirror correctly between RTL and LTR. Fonts (Cairo for Arabic, Inter for Latin) are bundled from `@fontsource`, so the UI works offline.

Components: `Sidebar` (new chat, history, agent-mode toggle, tasks, skills, bots, connections, memory, models, tools, settings), `ChatView` (welcome with KAI avatar, markdown + highlight.js, live tool chips, approval cards, an aria-live routed-to line above the composer when `routeNotice` is set, an `EvidenceBlock` badge and collapsible evidence list when `evidence` is set, composer with attach/agent toggle/stop), `BotSwitcher` (chat header, starts a new chat and filters sessions per bot), `CommandPalette` (`Ctrl/Cmd+K`, grouped searchable actions, keyboard navigation), `IconTile` (Lucide 16/18 line icons, no emoji UI icons), panels `TasksPanel`, `SkillsPanel` (Installed/Catalog tabs, filters, secure install dialog with scan results, enable/disable, update, files/references, raw `SKILL.md`, trust badges, revoked section, errors), `BotsPanel` (cards, create/edit dialog with template picker, apply template, conversations, delete confirmation), `ConnectionsPanel` (Telegram card and coming-soon channel cards), `MemoryPanel` (Active/Review queue/Rejected tabs, scope and reason badges, use counts, admit/refuse dialogs with required written reasons, decision history filter, "Why wasn't it recalled?" explainer with budget editor and recall preview), `ModelsPanel`, `ToolsPanel`, `SettingsPanel` (8 sections with search: General, Appearance, Routing, Agent, Security, Data, Shortcuts, About). The Routing section uses `src/lib/routing.ts` helpers (same `provider:model` token rules as the server, max 16 entries; commas `,` and `،` plus newlines accepted as separators), shows an enable switch, five chain fields with validation/hints, available-model suggestions loaded from `/api/models`, and a server-computed preview panel with loading, error/retry and disabled-routing states; its preview is computed from saved settings. The evidence helpers in `src/lib/evidence.ts` normalise statuses and entries from `evidence` events and `done` (without inventing values), map status/kind labels and format timestamps. `EvidenceBlock` renders the badge with icon, localized label (`مُتحقق`/`تم معلن`/`إجابة` or Verified/Reported done/Answered), evidence count, tooltip hint, an extra warning line for `reported_done`, and a collapsible list (`role=region`, `aria-label`, `aria-expanded`) showing each item's success/failure badge, kind, source, time and detail; it renders only while evidence state exists and is cleared on new chat/session changes. State lives in `App.tsx`: it loads sessions, bots, models, settings and system info, keeps a reconnecting chat WebSocket, stores the latest `route_changed` event as `routeNotice` (replaced by a newer route notice and cleared on new chat and when switching sessions), stores `evidence` from the `evidence` event or `done` (cleared on new chat/session changes), turns stored messages into UI turns (`src/lib/convert.ts`), and refreshes the session from the server after each `done`. Appearance values are applied instantly through `data-theme`, `data-theme-preference`, `data-accent`, `data-font-scale`, `data-sidebar-density`, and `data-reduce-motion` on `<html>`, previewing changes instantly before saving them through `/api/settings`.

i18n: `src/i18n.tsx` holds typed `ar` and `en` dictionaries (`Record<Key,string>` guarantees key parity) and sets `<html lang dir>` at runtime without reload. Every visible label and error banner uses the dictionary.

API client: `src/api.ts` uses relative URLs in the browser (same origin as the gateway), or `http://127.0.0.1:8765` inside Tauri, or `VITE_KAI_API` when set. Optional token is stored in `localStorage["kai_token"]` and sent as a bearer header / WS query param.

`ConnectionsPanel` and the Connections sidebar entry (12 Vitest tests) are live against `/api/connections`: Telegram card with hidden token input, numeric allowlists, `getMe` test, enable/disable switch, pending requests with Allow, disconnect confirmation, and coming-soon cards for the other channels. `SkillsPanel` has Installed/Catalog tabs, search and category/status filters, a secure install dialog (GitHub/folder/ZIP with scan results), enable/disable, update with `force`, files/references, raw `SKILL.md`, source trust, revoked skills, validation/revocation errors, and instruction text. `BotsPanel` and `BotSwitcher` are live against `/api/bots` (19 + 3 Vitest tests): bot cards, create/edit with templates, apply template, conversations, delete confirmation, default-bot protection. `SettingsPanel` has 8 tabs and search (10 tests), the appearance shell covers `dark`/`light`/`system`, 4 accents, 3 font scales, 2 sidebar densities and reduced motion, and `CommandPalette` provides `Ctrl/Cmd+K` searchable actions (6 tests). The Routing tab (8 tests in `routing.test.tsx`) saves `routing_enabled` and the five chains through the normal Save button, validates `provider:model` tokens before saving, rolls back on save failure, previews via `/api/route/preview` with loading/error/retry states, and shows the server's disabled-routing notice; the `App` route notice displays `route_changed` as an aria-live line, replaces it on a new route and clears it on new chat. The evidence block (7 tests in `evidence.test.tsx` within 122 Vitest tests across 15 files) shows verified/reported_done/answered badges, counts, warning hints, an accessible collapsible list, hides itself without state, and handles `route_changed`/`evidence`/`done` WebSocket events. `MemoryPanel` (11 tests in `memory-panel.test.tsx`) provides three accessible tabs with keyboard navigation and a deferred counter, kind/scope filters, scope badges with icons, saved reasons and use counts, add/propose forms with scope and proposed reason, admit/refuse dialogs that enforce a non-empty written reason and preserve it on raw errors, a read-only Rejected tab with a real decision filter, and the recall explainer (budget validation 100..4000, save/rollback, server preview with loading/error and used tokens, score and all four discard reasons). See [CONNECTIONS.md](CONNECTIONS.md), [BOTS.md](BOTS.md) and [UI_UX_SPEC.md](UI_UX_SPEC.md).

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
- Messaging: Telegram is available now both inside the app (`kai serve` + Connections section via `packages/kai-channels` and `/api/connections`, auto-starting when `enabled=true` and a token is saved) and from the CLI (`kai telegram` with `packages/kai-telegram`); long polling, allowlist (empty = answers nobody), per-chat sessions, inline approvals, pending-request list capped at 20 with Allow, and write-only token. Do not run the CLI and the in-app bridge with the same token concurrently. Discord, WhatsApp, Slack, Signal, Email, SMS, Matrix and Microsoft Teams are not implemented and appear only as coming-soon cards (actions return 400). Telegram is text-only (no media download/send), supports one bot per process, and does not route through `BotDispatcher`; pending requests live in process memory. Multi-bot Telegram, group rules and binding KAI bots to channels are planned P3.
- Bots: the default bot (`id=default`) is protected from deletion and cannot change slug; there is no API to move the default flag to another bot yet. A bot's `channels` field and the `bot_channels` table are metadata/session-mapping foundations only and do not connect any live channel. The Bots panel form does not edit `allowed_tools`/`disabled_skills`/`channels` (REST accepts them; CLI exposes `--allowed-tool`). Deleting a custom bot deletes its linked sessions/links but not its workspace folder.
- Review notes left open by KAI-Core (`research/KAI_CORE_REVIEW.md` §4): the browser tool uses one global page shared across sessions; `http_request` allows any http(s) host including private network addresses (gated only by the execute approval); the permission audit list grows without a cap in long-running servers; scheduled-task sessions are visible in chat history by design; Ollama `num_ctx` is manual via `extra.num_ctx`; `MemoryStore.stats()["sessions"]` counts hidden subagent sessions too; the scheduler is designed for a single gateway process.
- Desktop UI uses bundled Cairo/Inter fonts rather than the IBM Plex Sans Arabic mentioned in the early design spec (to avoid a new network font dependency).
- Evidence: the ledger is per-run and in memory only (not persisted or reloaded with saved conversations); successful read/write tool results alone do not verify; `user_accepted` is a supported kind but not recorded automatically by any current flow; details are truncated to 400 characters; status reflects tool-reported outcomes only.
- Memory v0.2: proposals are not generated automatically by the agent (only UI/REST); review decisions are final and `scope`/`reason` cannot be edited after creation; recall preview does not pass `session_id` (session memories show `scope_mismatch`) and never counts usage; project/session memories created from the panel lack `project_path`/`session_id`; token counts are an approximate character-based estimate; `task_class` is not used in ranking; semantic/vector search remains deferred.

## 16. Available additions and planned work: Skills, Bots, Connections, Routing, Evidence and Memory

The v0.1.0 tag shipped: 5 builtin skills + user create/delete with the basic `SKILL.md` loader, no bot profiles, the Telegram CLI bridge, basic flat memories, and the REST surface in §10. The following are **available now** in the current tree (covered by 448 pytest passed + 2 skipped live-Ollama outside E2E, 9 Playwright E2E, Vitest 122/122 across 15 files, with a passing web build):

- **Skills P0 (✅ available):** loader v2 with categories and support folders, budgeted progressive-disclosure index in the system prompt, safe installer/catalog with lock file and static scanner, reversible disable list, full `/api/skills` surface and `kai skills` CLI, 18 original Arabic-first skills (23 built-ins total), and the full SkillsPanel (Installed/Catalog tabs, filters, secure install dialog with scan results, enable/disable, update, files/references, raw `SKILL.md`, source trust, revoked list, errors, instruction text). The REST file listing returns metadata only; reference file contents are available to the agent through `skill_view` (P1). See [SKILLS.md](SKILLS.md).
- **Skills P1 (✅ available):** read-only agent tools `skills_list` (compact index within 1200 tokens) and `skill_view` (safe `SKILL.md` and reference-file reads inside the skill folder with path/symlink/size guards, `read` permission without approval); the deterministic Arabic/English `SkillRouter` (normalisation, weighted triggers, BM25, confidence thresholds and margin; `load_one` / `suggest` up to 3 / `none`); `skills_auto_route` setting defaulting to `true`; `skill_loaded` events with `reason`/`score` and `skill_candidates` events; and explicit `--skill`/`skill_names` always taking precedence. See [SKILLS.md](SKILLS.md).
- **Connections — Telegram (✅ available):** `packages/kai-channels` and `/api/connections` manage the Telegram bridge inside `kai serve` (auto-start when `enabled=true` with a saved token; stop on shutdown), with write-only hidden token, numeric allowlists (empty = answers nobody), real `getMe` test, pending requests (max 20) with Allow, and disconnect; `ConnectionsPanel` works live (12 Vitest tests). Verified live against `@Aerrzaeen_bot` (`running=true`, `token_set=true`, `getMe` ok). See [CONNECTIONS.md](CONNECTIONS.md).
- **Bots P2 (✅ available):** `packages/kai-bots` profiles, protected default bot and legacy session migration, 6 original templates, resolver, `BotDispatcher`, `BotSkillView`, workspace/session/tool isolation, REST `/api/bots`, CLI `kai bots` and `kai chat --bot`, `BotsPanel` (19 Vitest tests) and `BotSwitcher` (3 tests). See [BOTS.md](BOTS.md).
- **Settings, appearance, command palette and icons (✅ available):** 8-section Settings panel with search (General, Appearance, Routing, Agent, Security, Data, Shortcuts, About); `theme`/`accent`/`font_scale`/`sidebar_density`/`reduce_motion` stored through `/api/settings` and applied with `data-*` attributes (System theme follows `prefers-color-scheme`); `Ctrl/Cmd+K` command palette and shortcuts (`Ctrl/Cmd+N`, `Ctrl/Cmd+,`, `Ctrl/Cmd+B`, `Esc`); Lucide icons in `IconTile` without emoji (10 Settings tests, 6 command-palette tests). See [UI_UX_SPEC.md](UI_UX_SPEC.md).
- **Task-aware model routing (✅ available, v0.2 item shipped early):** deterministic `TaskRouter` for five task classes, `routing_enabled` and `routing_chains` in settings, first-available chain selection only when enabled and no explicit/bot model, one `route_changed` event on change, read-only `POST /api/route/preview` and `kai route preview`, Settings → Routing tab and the routed-to line above the composer. Deliberate limits: the classifier is heuristic only (no optional model classifier), there is no automatic runtime fallback after a provider error, and preview uses saved settings. Tests: 8 Vitest routing tests plus Python unit/integration routing tests. See [Task-aware model routing](#task-aware-model-routing).
- **Evidence before declaring "done" (✅ available):** per-run `EvidenceLedger` in `kai-core/kai_core/evidence.py` records real tool results (`tool_result`, `command_exit`, `test_summary`, `user_accepted`); `compute_run_status` returns `answered` (no entries), `verified` (a successful verification kind after the last failure) or `reported_done` (otherwise); read/write `tool_result` alone never verifies and a later failure reverts the status. `AgentLoop` emits one `evidence` event before `done` and includes `evidence_status`/`evidence` in `done`; the system prompt carries an original evidence rule. `ChatView` shows a badge (Verified/Reported done/Answered) with a count, warning hint and collapsible aria-live list; `src/lib/evidence.ts` normalises server payloads. 7 Vitest tests (`evidence.test.tsx`) plus Python unit/integration tests (`tests/unit/test_evidence.py`, `tests/integration/test_evidence_events.py`). Limits: per-run in memory only (no SQLite persistence/reload), `user_accepted` not recorded automatically yet, details truncated to 400 chars, outcome reflects tool output only. See [Evidence ledger](#evidence-ledger) and [UI_UX_SPEC.md](UI_UX_SPEC.md).
- **Memory v0.2 — written review, scopes and token-budgeted recall (✅ available):** migrations add `scope`/`reason`/`project_path`/`session_id`/`last_used_at`/`use_count` and `memory_reviews`; proposals (`POST /api/memories/proposals`) are `deferred` until admitted or refused with a mandatory written reason (400/404/409), decisions are final, and only active memories enter recall. Deterministic `build_recall_pack` filters `global`/`project`/`session` scope, collapses duplicates, ranks preference > fact > newest, cuts to the `memory_recall_tokens` budget (default 600, 100..4000) and reports `scope_mismatch`/`no_match`/`token_budget`/`duplicate`; real recalls increment use counters while preview does not. MemoryPanel has Active / Review queue / Rejected tabs, scope/reason/use badges, reason-required admit/refuse dialogs, a decision history filter, and the "Why wasn't it recalled?" explainer with budget saving and recall preview. Tests: 15 Python tests plus 11 Vitest tests (`memory-panel.test.tsx`); demo screenshots `14-memory-review-{ar,en}.png` and `15-memory-recall-{ar,en}.png`. Limits: no automatic agent proposals or propose tool, no scope/reason editing or decision revert, preview lacks `session_id`, panel add form lacks `project_path`/`session_id`, approximate token estimate, `task_class` unused in ranking, vector search deferred. See [Memory review, scopes and recall pack](#memory-review-scopes-and-recall-pack) and [UI_UX_SPEC.md](UI_UX_SPEC.md).
- **Planned P3 (⏳ not implemented):** multi-bot Telegram with per-bot allowlists/sessions/approvals and group rules (mention-only, exclusive mentions, topics, loop guard), binding KAI bots to channel adapters, Discord/WhatsApp/Slack/Signal/Email/SMS/Matrix/Microsoft Teams adapters (today coming-soon cards: actions return 400, unknown channels 404), and an original thread mode via `propose_threads`. See [BOTS.md](BOTS.md) and [CONNECTIONS.md](CONNECTIONS.md).

Status wording is intentional: planned items must not be described as implemented until their package, API/UI and tests are merged and the guides are updated.
