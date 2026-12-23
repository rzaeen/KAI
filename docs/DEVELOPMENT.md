# KAI Development Guide

## Repository layout

- `packages/` — Python packages, one folder per package, each with its own `pyproject.toml`: `kai-core`, `kai-models`, `kai-memory`, `kai-tools`, `kai-skills`, `kai-agents`, `kai-scheduler`, `kai-gateway`, `kai-telegram`, `kai-channels`, `kai-bots` (KAI bot profiles, templates, dispatcher and isolation), and `kai-api`. Editable installs:
  `pip install -e packages/kai-core -e packages/kai-models -e packages/kai-memory -e packages/kai-tools -e packages/kai-skills -e packages/kai-agents -e packages/kai-scheduler -e packages/kai-gateway -e packages/kai-telegram -e packages/kai-channels -e packages/kai-bots -e packages/kai-api`
- `apps/web` — frontend. `npm run dev` starts Vite on :5173 and proxies `/api` and `/ws` to `127.0.0.1:8765`. `npm run build` writes `dist/`, which the gateway serves automatically.
- `apps/desktop` — Tauri shell. `npm run build` bundles the web dist and produces an installer under `src-tauri/target/release/bundle/`.
- `tests/` — `unit/`, `integration/`, `security/`, `e2e/`.
- `research/` — Hermes Agent and oh-my-hermes study. Upstream clones (`research/hermes-agent/`, `research/oh-my-hermes/`) are git-ignored and never shipped.
- `.devdata/` — optional local development data folder (git-ignored).

## Running the stack during development

```bash
# terminal 1 — backend with a dev data folder
KAI_DATA_DIR=./.devdata kai serve --port 8765
# Windows PowerShell: $env:KAI_DATA_DIR=".\.devdata"; kai serve --port 8765

# terminal 2 — frontend with hot reload
cd apps/web && npm run dev     # open http://127.0.0.1:5173
```

`KAI_TOKEN=some-secret` enables bearer authentication (the web UI can store the token via
`localStorage.setItem("kai_token", "some-secret")`).

## Test strategy

| Layer | Tool | What it covers |
|---|---|---|
| Unit | pytest | core types/permissions/context/budget/router; task router (five-class Arabic/English classification, chain entry parsing/validation and first-available selection); evidence ledger (`EvidenceLedger` validation/clearing/copying, `compute_run_status` answered/verified/reported_done rules, `classify_tool_result` actual-output classification, read/write-only not verified, later failure resets); providers with `httpx.MockTransport`; memory FTS + secrets and Memory v0.2 (migration from a v0.1 schema adding scope/reason/project_path/session_id/last_used_at/use_count and `memory_reviews`, proposal defaults/secret refusal, admit/refuse state machine with transactional admit, recall ranking preference > fact > newest, global/project/session scope isolation, all four discard reasons, duplicate collapse, token budget/limit and usage counters, agent-loop recall pack with session/workspace/budget, clamp 100..4000, legacy fallback, settings clamp/persist); conversation export/import (JSON shape, system-message exclusion, re-sanitising tampered `tool_calls`, Markdown dynamic code fences, invalid format errors, roundtrip into a new session in order, ignored payload session ids/paths and wrappers, strict validation cases, 5 MB body and 5000-message limits, default title); builtin tools; skills (loader v2, package/lock, builtin library, revocation, router, skill tools); channels (config store, Telegram adapter lifecycle, pending requests); bots (profiles/templates, store + legacy migration, resolver, dispatcher isolation, bot-model priority vs routing); appearance and routing settings; delegation; scheduler; agent routing (selection, unavailable entries, no event on same model, explicit model override, disabled routing, one event in a multi-step tool loop) with `ScriptedProvider` |
| Integration | pytest + FastAPI `TestClient` | REST + WebSocket flows: chat, tool calls, approval grant/reject, models/providers, memory v2 (list scope/create fields, proposal/admit/refuse state machine with 409/400/404, recall preview without usage mutation, `memory_recall_tokens` persistence and auth), conversation export/import API (JSON/Markdown `Content-Disposition` headers and shapes, 404 unknown session, 400 invalid format/JSON/schema/roles/content/size/count, 5 MB body limit, auth 401, roundtrip always creating a new session while the old one stays untouched), skills catalog/install/enable/disable + activation, `/api/connections` save/test/allow/delete, bots CRUD/templates/conversations and `bot_id` sessions/chat/WS, appearance settings GET/PUT, routing settings persistence and `POST /api/route/preview` (enabled/disabled, unavailable chains, auth, non-empty text, no mutation) plus `kai route preview --json`, evidence event wiring in `AgentLoop` (`evidence` before `done`, `done` fields, answered/no-tool, read/write-only reported_done, verified execution/test summary, failure/reset ordering, denied tool, prompt evidence rule, early provider error), tasks, uploads, settings |
| Security | pytest | workspace escape variants, hard deny-list never prompts, dangerous always needs approval, auth token, secret masking, skill fencing, skill package zip-slip/scanner, token never leaked by connections API, bot isolation (workspace/skills/sessions/subagents/provider secrets) |
| Live model | pytest (opt-in) | `KAI_TEST_OLLAMA=1` real Ollama streaming and a real tool call |
| Frontend | Vitest + Testing Library (jsdom) | 132 tests across 16 files: i18n dictionary parity + RTL/LTR switch, message conversion, API client, ChatView (welcome, markdown, Enter send, approval card, stop, tool chips), Sidebar navigation, SkillsPanel (16), BotsPanel (19) + bot chat/BotSwitcher (3), SettingsPanel (10: tabs/search, appearance preview/save, validation), routing (8: Routing tab load/search/save/validation/rollback/preview server states and App `route_changed` notice), evidence (7: verified/reported_done/answered badges, counts, warning hint, collapsible accessible list, hidden without state, tolerance of missing/bad fields), memory panel (11: three accessible tabs with review counter, scope badges/reasons/use counts, edit/delete/search/filter, add/propose with scope, reason-required admit/refuse dialogs with raw failure and preserved reason, history filter, budget validation/save/rollback, recall preview with all four discard reasons), conversation export/import (10: ChatView Markdown/JSON download via temporary Blob URL with cleanup/loading/raw errors/hints/English labels, api export auth/content-type/filename and import JSON errors, App import success updating sessions/opening the new session/toast, raw error with Retry preserving the file and in-flight guard), CommandPalette (6: search, grouping, keyboard, actions), ConnectionsPanel (12), chat store/drafts (5), components (7), others (3) |
| E2E | Playwright (Chromium) | 9 tests against a real browser and real gateway process with a scripted model: RTL welcome and streaming chat, tool call round-trip, approval grant/reject, new chat, skills/models/tools/tasks panels, memory add/delete, AR/EN language switch, and persisted theme toggle |

Run:

```bash
python -m pytest -m "not e2e"                       # 478 passed, 2 skipped (live Ollama)
KAI_TEST_OLLAMA=1 KAI_TEST_MODEL=qwen2.5:3b python -m pytest tests/integration/test_ollama_live.py
cd apps/web && npm test                              # 132 Vitest tests (16 files)
python -m pytest tests/e2e -m e2e                   # 9 E2E tests; requires: pip install playwright && playwright install chromium
# With Playwright installed, plain `python -m pytest` runs everything: 487 passed, 2 skipped.
```

Note: `tests/e2e` is marked `@pytest.mark.e2e`; those tests skip automatically when Playwright is not importable. The two live Ollama tests are skipped unless `KAI_TEST_OLLAMA=1` is set.

Skills can be exercised from the CLI without a model: `kai skills list`, `kai skills catalog`, `kai skills show <name>`, `kai skills install <path|owner/repo@commit>`, `kai skills disable|enable|uninstall <name>`. Bots can be created and inspected without a model: `kai bots list`, `kai bots templates`, `kai bots create --template mail-assistant --name "..."`, `kai bots show <id|slug>`; chat with a bot needs a configured provider (`kai chat --bot <slug>`). Channel connections can be tested through the gateway REST API (`/api/connections`) or the app's Connections panel, and bots through `/api/bots` or the Bots panel; set `KAI_DATA_DIR` to a scratch folder if you run `kai serve` against `./.devdata`. Appearance keys (`theme`, `accent`, `font_scale`, `sidebar_density`, `reduce_motion`), routing keys (`routing_enabled`, `routing_chains`) and memory `memory_recall_tokens` (clamped 100..4000) are tested through `/api/settings` and persist in `<data_dir>/settings.json`. Task routing can be inspected offline without a model: `kai route preview "write a Python function" [--json]` shows the class, reason, enabled flag, selected model and chain. Routing tests are in `tests/unit/test_task_router.py`, `tests/unit/test_agent_routing.py`, `tests/unit/test_routing_settings.py` and `tests/integration/test_route_api.py`; UI tests are in `apps/web/src/test/routing.test.tsx`. Evidence tests are in `tests/unit/test_evidence.py`, `tests/integration/test_evidence_events.py` and `apps/web/src/test/evidence.test.tsx`; evidence is computed per run from real tool results and is not stored in SQLite. Memory v0.2 tests are in `tests/unit/test_memory_v2.py`, `tests/unit/test_agent_memory_recall.py`, `tests/integration/test_memory_api_v2.py` and `apps/web/src/test/memory-panel.test.tsx`. Memory API checks: `GET /api/memories?scope=`, `POST /api/memories`, `GET /api/memories/reviews`, `POST /api/memories/proposals`, `POST /api/memories/reviews/{id}/admit|refuse`, `POST /api/memories/recall-preview`. Limits worth knowing while developing: the agent has no propose-memory tool or automatic proposal capture, review decisions cannot be reverted, scope/reason cannot be edited after creation, and the recall preview omits `session_id`. Conversation export/import tests are in `tests/unit/test_session_export_import.py`, `tests/integration/test_session_export_api.py`, `apps/web/src/test/session-files.test.tsx` and `apps/web/src/test/api.test.ts`. API checks: `GET /api/sessions/{id}/export?format=markdown` or `json` (attachment, system messages excluded, `tool_calls` re-sanitised) and `POST /api/sessions/import` (raw JSON body, 5 MB cap, schema `kai.session.v1`, strict roles/content/tool-call validation, always a new session id with `source="import"`, returns `{session, imported_messages}`). Limits: JSON-only import (no Markdown), no overwrite/merge or pre-import title choice, no attachment/memory/summary export, and the UI disables export on empty chats although the API can export an empty session.

## Adding a database/schema change

Edit `packages/kai-memory/kai_memory/store.py::_migrate` with `CREATE TABLE IF NOT EXISTS` statements and update `ARCHITECTURE.md`. Backups are plain SQLite files in the data folder.

## Debugging

- `kai doctor --json` prints checks (data dir, workspace, memory DB, tools, skills, Ollama reachability, active model).
- Server logs: uvicorn access logs on stdout. Secrets never appear in logs because they are masked in provider responses and scrubbed from child process envs.
- Browser devtools: WebSocket `/ws/chat` shows the event stream described in `docs/ARCHITECTURE.md`.

## Screenshots

- Refresh the UI screenshots safely without touching your real KAI data: `python scripts/capture_screenshots.py` (requires Playwright and a fresh `apps/web/dist` build). It starts `kai serve` with a temporary `KAI_DATA_DIR` and uses Playwright route interception only for clearly fake demo payloads: `/api/connections` (`kai_demo_bot`), `/api/bots` (demo default/mail/review bots), `/api/models` (`kai-demo-7b` plus `kai-coder`, `kai-fast`, `kai-long`, `kai-tools`), `/api/system`, and `/api/settings` (UI language plus demo `routing_enabled=true` and `demo:kai-*` routing chains). It writes `04-skills-{ar,en}.png`, `08-connections-{ar,en}.png`, `09-settings-{ar,en}.png` (Appearance tab), `12-routing-{ar,en}.png` (Routing tab), `10-command-palette-{ar,en}.png` (`Ctrl/Cmd+K`), and `11-bots-{ar,en}.png` into `docs/screenshots/`. No real token, model, bot identity, user bot profile, routing chain or user ID is rendered.
- Evidence screenshots: `python scripts/capture_evidence_screenshots.py` runs the real gateway in-process with a temporary data dir and workspace, a scripted demo provider (`scripted-demo`, no network or API keys), and demo-only execute auto-approval, then actually runs `python_runner` twice (a failing check followed by a passing unittest run in the temporary workspace). It expands the real evidence list and writes `13-evidence-{ar,en}.png`. No user data, keys or real models are used.
- Memory screenshots: `python scripts/capture_memory_screenshots.py` starts the real gateway in-process with temporary data and workspace, a scripted demo provider (`scripted-demo`, no network or API keys), seeds clearly fake Demo/«عرض تجريبي»/«اقتراح تجريبي» memories and proposals, sets a temporary 100-token recall budget, then captures `14-memory-review-{ar,en}.png` (Review queue with scopes, reasons, Admit/Refuse) and `15-memory-recall-{ar,en}.png` (Active tab with the real "Why wasn't it recalled?" preview showing used and excluded demo items). No user data, keys or real models are used.
- Conversation export/import screenshots: `python scripts/capture_export_screenshots.py` starts the real gateway in-process with temporary data and workspace, a scripted demo provider (`scripted-demo`, no network or API keys), seeds clearly fake «عرض تجريبي»/Demo sessions, then clicks the real Export Markdown button in a demo chat (capturing the success feedback as `16-chat-export-{ar,en}.png`) and imports a fake `kai.session.v1` JSON file through the Chat History Import conversation control (capturing the history list with the Import button and imported demo session as `17-history-import-{ar,en}.png`). Export lives in chat and import in Chat History, so two separate views per language are captured. No user data, keys or real models are used.

## Code style

- Python: 4 spaces, type hints, `from __future__ import annotations`, line length 120 (`ruff` config in root `pyproject.toml`).
- TypeScript: strict mode, no `any` unless unavoidable, logical CSS properties (`margin-inline-start`, `padding-inline`) for RTL-safe styling.
- Comments explain *why*; user-facing text lives in `i18n.tsx` (both dictionaries).

## Release checklist

1. `python -m pytest` and `cd apps/web && npm test && npm run build` pass.
2. `python -m pytest tests/e2e -m e2e` passes (when Playwright is installed).
3. Book-price audit: `pip-audit` and `npm audit` reviewed; no high/critical issues unresolved or documented.
4. `git status` clean of data files, `.venv`, `node_modules`, `research/hermes-agent`, `.devdata`.
5. Bump versions in `pyproject.toml` files, `apps/web/package.json`, `apps/desktop/src-tauri/tauri.conf.json`, `KAI_VERSION`.
6. Update `CHANGELOG.md`, `PROJECT_STATUS.md`, `docs/RELEASE_NOTES_vX.Y.Z.md`.
7. Commit, tag `vX.Y.Z`, run `python scripts/package_release.py` to create source archive.
8. Publish GitHub release with notes and archive (requires `gh auth login`).
