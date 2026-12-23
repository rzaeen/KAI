# KAI Development Guide

## Repository layout

- `packages/` — Python packages, one folder per package, each with its own `pyproject.toml`. Editable installs:
  `pip install -e packages/kai-core -e packages/kai-models -e packages/kai-memory -e packages/kai-tools -e packages/kai-skills -e packages/kai-agents -e packages/kai-scheduler -e packages/kai-gateway -e packages/kai-telegram -e packages/kai-channels -e packages/kai-api`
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
| Unit | pytest | core types/permissions/context/budget/router; providers with `httpx.MockTransport`; memory FTS + secrets; builtin tools; skills (loader v2, package/lock, builtin library, revocation); channels (config store, Telegram adapter lifecycle, pending requests); delegation; scheduler; agent loop with `ScriptedProvider` |
| Integration | pytest + FastAPI `TestClient` | REST + WebSocket flows: chat, tool calls, approval grant/reject, models/providers, memory, skills catalog/install/enable/disable, `/api/connections` save/test/allow/delete for Telegram and upcoming channels, tasks, uploads, settings |
| Security | pytest | workspace escape variants, hard deny-list never prompts, dangerous always needs approval, auth token, secret masking, skill fencing, skill package zip-slip/scanner, token never leaked by connections API |
| Live model | pytest (opt-in) | `KAI_TEST_OLLAMA=1` real Ollama streaming and a real tool call |
| Frontend | Vitest + Testing Library (jsdom) | 58 tests: i18n dictionary parity + RTL/LTR switch, message conversion, API client, ChatView (welcome, markdown, Enter send, approval card, stop, tool chips), Sidebar navigation, SkillsPanel (16: tabs, filters, install dialog/scan, enable/disable, update, files/references, raw text), ConnectionsPanel (12) |
| E2E | Playwright (Chromium) | Real browser against a real gateway process with a scripted model: RTL welcome, chat streaming, tool approval, file creation, panels, language switch |

Run:

```bash
python -m pytest                                    # 301 passed, 2 skipped (live Ollama)
KAI_TEST_OLLAMA=1 KAI_TEST_MODEL=qwen2.5:3b python -m pytest tests/integration/test_ollama_live.py
cd apps/web && npm test                              # 58 Vitest tests
python -m pytest tests/e2e -m e2e                   # requires: pip install playwright && playwright install chromium
```

Note: `tests/e2e` is marked `@pytest.mark.e2e`; those tests skip automatically when Playwright is not importable. The two live Ollama tests are skipped unless `KAI_TEST_OLLAMA=1` is set.

Skills can be exercised from the CLI without a model: `kai skills list`, `kai skills catalog`, `kai skills show <name>`, `kai skills install <path|owner/repo@commit>`, `kai skills disable|enable|uninstall <name>`. Channel connections can be tested through the gateway REST API (`/api/connections`) or the app's Connections panel; set `KAI_DATA_DIR` to a scratch folder if you run `kai serve` against `./.devdata`.

## Adding a database/schema change

Edit `packages/kai-memory/kai_memory/store.py::_migrate` with `CREATE TABLE IF NOT EXISTS` statements and update `ARCHITECTURE.md`. Backups are plain SQLite files in the data folder.

## Debugging

- `kai doctor --json` prints checks (data dir, workspace, memory DB, tools, skills, Ollama reachability, active model).
- Server logs: uvicorn access logs on stdout. Secrets never appear in logs because they are masked in provider responses and scrubbed from child process envs.
- Browser devtools: WebSocket `/ws/chat` shows the event stream described in `docs/ARCHITECTURE.md`.

## Screenshots

- Refresh the UI screenshots safely without touching your real KAI data: `python scripts/capture_screenshots.py` (requires Playwright). It starts `kai serve` with a temporary `KAI_DATA_DIR`, serves clearly fake demo data (`kai_demo_bot`) for `/api/connections` through Playwright route interception, and writes `04-skills-{ar,en}.png` and `08-connections-{ar,en}.png` into `docs/screenshots/`. No real token, bot identity or user ID is rendered.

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
