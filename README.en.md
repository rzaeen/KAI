<p align="center">
  <img src="assets/brand/kai-logo.png" width="132" alt="KAI logo" />
</p>

<h1 align="center">KAI · كاي</h1>

<p align="center">
  <strong>An open-source, extensible, Arabic-first autonomous AI agent framework.</strong><br/>
  <em>Built by Arabs. For a Smarter Future.</em>
</p>

<p align="center">
  <a href="README.md">العربية</a> ·
  <a href="docs/RUN_GUIDE.ar.md">Run guide</a> ·
  <a href="docs/SKILLS.md">Skills</a> ·
  <a href="docs/BOTS.md">Bots</a> ·
  <a href="docs/CONNECTIONS.md">Connections</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="docs/RELEASE_NOTES_v0.1.0.md">Release notes</a> ·
  <a href="ROADMAP.md">Roadmap</a> ·
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <a href="SECURITY.md">Security</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-0.1.0-00C2FF?style=for-the-badge" alt="Version 0.1.0" />
  <img src="https://img.shields.io/badge/license-Apache_2.0-blue?style=for-the-badge" alt="Apache 2.0 license" />
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/tests-185_pytest_%C2%B7_50_Vitest_%C2%B7_9_E2E-2EA44F?style=for-the-badge" alt="Tests" />
  <img src="https://img.shields.io/badge/interface-Arabic_first-00C2FF?style=for-the-badge" alt="Arabic-first" />
</p>

![KAI Arabic chat interface](docs/screenshots/01-chat-ar.png)

**KAI** is a real autonomous agent that runs on your machine with local models or with the cloud providers you choose. It runs a full agent loop with streaming responses and tool calling, remembers conversations in SQLite with Arabic and English full-text search, loads validated skills, delegates work to subagents, schedules recurring tasks, and ships with a professional Arabic RTL / English LTR desktop interface in a futuristic dark theme.

> **Independent implementation:** KAI is written from scratch. Hermes Agent and oh-my-hermes are studied as architectural references for ideas only; no code, assets, text, or logos are copied. See [research/](research/).

## Why KAI?

| | |
|---|---|
| **Arabic-first** | Full RTL layout, bundled Arabic fonts, and instant Arabic/English switching without reload. |
| **Local-first** | Works with Ollama with no API key and no internet. Cloud providers are fully optional. |
| **Secure by default** | Reads run automatically; writes and command execution need approval; destructive commands are hard-denied; the workspace is jailed. |
| **Extensible** | 10 independent Python packages, `SKILL.md` skills, a tool registry, subagents, and a built-in scheduler. |
| **Real desktop app** | React + TypeScript + Tailwind interface inside a lightweight Tauri 2 shell. |

## What works in v0.1.0

| Area | Status |
|---|---|
| Agent loop: streaming, tool calling, cancellation, retries, timeouts, and hard budgets for steps, time, tool calls, and tokens | ✅ implemented & tested |
| Model providers: local Ollama, OpenAI, OpenRouter, Anthropic, and any OpenAI-compatible endpoint; connection tests; safely stored keys | ✅ |
| Tools: `file_manager`, `terminal`, `python_runner`, `git`, `web_search`, `http_request`, `system_info`, `browser` (Playwright), `delegate_task` | ✅ (browser tool needs the optional Playwright extra) |
| Permissions: automatic reads, write/execute approval, explicit approval for dangerous operations, hard deny-list for destructive commands, workspace jail | ✅ |
| Memory: conversations, facts, preferences, session summaries, Arabic/English FTS5 search, secret redaction and refusal | ✅ |
| Skills: `SKILL.md` with YAML metadata, validation, versioning, 5 built-in skills, user-created skills; a skill can only narrow tools ([docs/SKILLS.md](docs/SKILLS.md)) | ✅ (the skills panel now shows revocation, source trust, errors and instruction text; catalog/categories/index are being integrated; routing is planned) |
| Subagents: parallel delegation, isolated child sessions hidden from history, limits and timeouts | ✅ |
| Scheduler: once/interval/cron jobs, pause and resume, run history, UI notifications | ✅ |
| Gateway: FastAPI REST + WebSocket streaming and approval cards, localhost by default, optional bearer token for LAN use | ✅ |
| UI: chat, history, per-chat drafts, pinned chats, local message queue, tasks, skills (with revocation, trust and errors), connections, memory, models, tools, settings, system health | ✅ |
| Desktop shell: Tauri 2 with a Windows NSIS installer | ✅ |
| CLI: `kai serve`, `kai chat`, `kai telegram`, `kai doctor`, `kai models`, `kai version` | ✅ |
| Native Telegram bridge: long polling with no webhook, user/chat allowlist, an independent session per chat, `/start` `/help` `/new` commands, and inline-button approvals bound to the requesting user | ✅ (needs a BotFather token — [docs/TELEGRAM.md](docs/TELEGRAM.md)) |
| In-app Connections & integrations UI: Connections entry and `ConnectionsPanel` (Telegram card with hidden token, allowlist, connection test, enable/disable toggle, pending requests with Allow, disconnect confirmation) plus coming-soon channel cards | ✅ added and tested in the UI (12 panel tests) — [docs/CONNECTIONS.md](docs/CONNECTIONS.md) |
| Connections backend: `packages/kai-channels` and `/api/connections` (`getMe` test, bridge lifecycle inside `kai serve`, pending requests) | 🚧 being integrated — the panel cannot connect live until it lands ([docs/CONNECTIONS.md](docs/CONNECTIONS.md)) |
| Skills upgrade: categories and references, catalog and safe installer/scanner, index and on-demand loading | 🚧 P0 being integrated · ⏳ skill router planned ([docs/SKILLS.md](docs/SKILLS.md)) |
| KAI bots (profile, persona, model and skills per bot; multi-bot Telegram) | ⏳ planned, not started ([docs/BOTS.md](docs/BOTS.md)) |
| Tests: pytest, Vitest, Playwright E2E, GitHub Actions CI | ✅ 185 pytest passed + 2 skipped without live Ollama · 50 Vitest · 9 E2E |
| Discord, WhatsApp, Slack, Signal, Email, SMS, Matrix and Microsoft Teams channels | ⏳ coming, not implemented — shown as coming-soon after the backend lands ([docs/CONNECTIONS.md](docs/CONNECTIONS.md)) |
| Vector memory, voice, installers for every OS | ⏳ later releases, see [ROADMAP.md](ROADMAP.md) |


## App screenshots

| Chat | Settings |
|:---:|:---:|
| ![KAI chat](docs/screenshots/01-chat-ar.png) | ![KAI settings](docs/screenshots/02-settings-ar.png) |
| **Skills** | **Tasks** |
| ![KAI skills](docs/screenshots/04-skills-ar.png) | ![KAI tasks](docs/screenshots/05-tasks-ar.png) |
| **Memory** | **Home** |
| ![KAI memory](docs/screenshots/06-memory-ar.png) | ![KAI home](docs/screenshots/07-home-ar.png) |

## Quick start

Requirements: **Python 3.11+**, **Node.js 20+** only to build the web UI, and **Ollama** optionally for local models.

For the full step-by-step Windows guide (Arabic): [docs/RUN_GUIDE.ar.md](docs/RUN_GUIDE.ar.md).

```bash
git clone https://github.com/rzaeen/KAI.git
cd KAI

# 1) Python environment
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux / macOS: source .venv/bin/activate
pip install -e packages/kai-core -e packages/kai-models -e packages/kai-memory \
            -e packages/kai-tools -e packages/kai-skills -e packages/kai-agents \
            -e packages/kai-scheduler -e packages/kai-gateway -e packages/kai-telegram -e packages/kai-api

# 2) Build the web UI (served by the gateway afterwards)
cd apps/web && npm install && npm run build && cd ../..

# 3) Run
kai serve --open          # http://127.0.0.1:8765
```


Or use the helper scripts:

```powershell
# Windows (PowerShell)
.\scripts\install.ps1
.\scripts\dev.ps1
```

```bash
# Linux / macOS
./scripts/install.sh
./scripts/dev.sh
```

### Use a local model with Ollama

```bash
ollama pull qwen2.5:3b      # or any tool-capable model you like
ollama serve                # usually already running as a service
kai models list
kai models active ollama:qwen2.5:3b
kai chat                    # terminal chat with approval cards
```

KAI never needs an API key to work with Ollama. If no model is selected, KAI picks the first available local model on startup.

### Cloud providers

In the UI open **Models → Add provider**, or edit `providers.json` in the KAI data folder:

| Provider | Base URL |
|---|---|
| OpenAI | `https://api.openai.com/v1` |
| OpenRouter | `https://openrouter.ai/api/v1` |
| Anthropic | `https://api.anthropic.com` |
| Custom | any OpenAI-compatible endpoint (vLLM or LM Studio, for example) |

API keys are stored only in the KAI data folder (`%APPDATA%\KAI` on Windows, `~/.kai` elsewhere), outside the repository, and every API response and log masks them.

## Usage

| Command | Purpose |
|---|---|
| `kai serve [--host 127.0.0.1] [--port 8765] [--open]` | Run the gateway and web UI |
| `kai chat [--model provider:model] [--session ID] [--no-agent] [--skill NAME]` | Chat from the terminal |
| `kai telegram [--allow-user ID] [--allow-chat ID] [--config PATH] [--poll-timeout N] [--approval-timeout N] [--once]` | Run the Telegram bridge (long polling) |
| `kai doctor [--json]` | Check installation, database, Ollama, and Telegram config status |
| `kai models [list \| active provider:model \| test provider]` | Manage models and providers |
| `kai version` | Print the version |

Global options: `--data-dir PATH` and `--workspace PATH`.

### Telegram (chat bot)

The native Telegram bridge lets you talk to KAI from Telegram on your machine over long polling (no webhook or public server):

```bash
pip install -e packages/kai-telegram   # if not installed
export KAI_TELEGRAM_TOKEN="123456789:ABCdef..."   # from BotFather (or put it in <data_dir>/telegram.json)
kai telegram --allow-user 123456789
```

The bot answers nobody outside its allowlist (`--allow-user` / `--allow-chat` or `KAI_TELEGRAM_ALLOWED_USERS` / `KAI_TELEGRAM_ALLOWED_CHATS`), and every write, execute or dangerous action needs your explicit inline-button approval bound to your account. Stop with `Ctrl+C`. Full guide (BotFather, security, commands, limits): [docs/TELEGRAM.md](docs/TELEGRAM.md).

**In-app Connections & integrations section:** the section UI is now in the app (a Connections entry in the sidebar plus the `ConnectionsPanel`): a Telegram card with a hidden token, allowlist (an empty list means the bot answers nobody), a real connection test, an enable/disable switch, pending requests with an Allow button, and disconnect with confirmation, alongside coming-soon cards for the other channels (Discord, WhatsApp, Slack, Signal, Email, SMS, Matrix and Teams). **The `/api/connections` backend and the `kai-channels` package are still being integrated**, so the panel does not connect live yet; opening it against a gateway without these routes shows an error state with a retry button. Until the backend lands, the CLI flow above (`kai telegram`) is the working path. Details: [docs/CONNECTIONS.md](docs/CONNECTIONS.md) · [docs/BOTS.md](docs/BOTS.md).

## Architecture

```mermaid
flowchart LR
    U["Web / Tauri UI"] -->|WebSocket + REST| G["kai-gateway (FastAPI)"]
    CLI["kai CLI"] --> C["kai-api container"]
    G --> C
    C --> L["kai-core AgentLoop"]
    L --> R["ModelRouter"]
    R --> P1["Ollama"]
    R --> P2["OpenAI-compatible"]
    R --> P3["Anthropic"]
    L --> T["kai-tools + PermissionEngine"]
    L --> M["kai-memory (SQLite + FTS5)"]
    L --> S["kai-skills"]
    T --> A["kai-agents (subagents)"]
    C --> SC["kai-scheduler"]
```

Read the full design and technical decisions in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Detailed guides: [Skills](docs/SKILLS.md) · [Bots](docs/BOTS.md) · [Connections](docs/CONNECTIONS.md).

## Project layout

```text
KAI/
├── apps/
│   ├── web/               # React + TypeScript + Vite + Tailwind interface
│   └── desktop/           # Tauri 2 shell around the web interface
├── packages/
│   ├── kai-core/          # Agent loop, permissions, context, model router
│   ├── kai-models/        # Ollama, OpenAI-compatible, and Anthropic providers
│   ├── kai-memory/        # SQLite + FTS5 memory with secret protection
│   ├── kai-tools/         # Tool registry and built-in tools
│   ├── kai-skills/        # SKILL.md registry, validation, built-in skills
│   ├── kai-agents/        # Subagent delegation
│   ├── kai-scheduler/     # Scheduled and recurring tasks
│   ├── kai-gateway/       # FastAPI REST + WebSocket gateway
│   ├── kai-telegram/      # Native Telegram bridge (long polling)
│   └── kai-api/           # Application container + CLI
├── assets/brand/          # Official KAI identity and character assets
├── docs/                  # Architecture, skills/bots/connections guides, development guide, release notes
├── research/              # Reference study and license audit
├── tests/                 # unit / integration / security / e2e
├── scripts/               # Installation and release helpers
├── examples/              # Example skill, tool, and scheduled task
└── configs/               # Example configuration files
```

## Tests

```bash
# Python: unit, integration, and security
pip install pytest pytest-asyncio
python -m pytest tests/unit tests/integration tests/security -o addopts="" -q

# Live Ollama test (optional; requires Ollama running)
KAI_TEST_OLLAMA=1 KAI_TEST_MODEL=qwen2.5:3b python -m pytest tests/integration/test_ollama_live.py

# Frontend (Vitest)
cd apps/web && npm test -- --run

# End-to-end browser tests (Playwright)
pip install playwright && python -m playwright install chromium
python -m pytest tests/e2e
```

Current test result: **185 pytest tests passed + 2 skipped** (the 2 live Ollama tests are skipped automatically unless `KAI_TEST_OLLAMA=1` is set), **50 Vitest tests** (including 12 for the Connections panel and 8 for the Skills panel), **9 Playwright E2E tests**, and a passing web build. New KAI-Core tests for skills P0 and `/api/connections` are still being integrated and are not counted here yet. The original v0.1.0 release snapshot (before Telegram and the Connections/Skills panels) is in [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Desktop (Tauri)

```bash
# 1) Start the engine
kai serve

# 2) Build the shell (requires Rust and WebView2 on Windows)
cd apps/desktop
npm install
npm run build             # installer under src-tauri/target/release/bundle/
```

The desktop shell loads the same web UI and talks to the KAI engine at `http://127.0.0.1:8765`. Development mode: `npm run dev`.

## Security

- Sensitive tools never run without explicit approval, and the approval card shows the exact tool and arguments.
- Destructive shell patterns (`rm -rf /`, `mkfs`, `dd ... of=/dev/...`, `shutdown`, `format`, registry deletion, ...) are hard-denied even if approved.
- File operations are jailed to the workspace and optional `allowed_roots`; deleting or moving the workspace root is refused.
- Terminal and Python tools run with a scrubbed environment (no API keys or tokens), timeouts, and process-tree termination on cancel.
- Web and file content is treated as untrusted data, and WebSocket connections validate their origin and compare tokens in constant time.
- Secrets are redacted from stored messages and refused in long-term memory.
- The gateway binds `127.0.0.1` by default; set `KAI_TOKEN` to require a bearer token for LAN use.

Please report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## Roadmap

**Added to the app (waiting for the backend):** the Connections & integrations section UI (`ConnectionsPanel` plus the Connections sidebar entry and coming-soon channel cards) and the enhanced Skills panel (revoked skills, errors, source trust and instruction text), shipped in `8e108c4`.

**Being integrated (not live yet):** the `/api/connections` backend and `packages/kai-channels` for the Telegram card (`getMe` test, start/stop inside `kai serve`, pending requests, disconnect) ([docs/CONNECTIONS.md](docs/CONNECTIONS.md)), and the skills P0 work: categories, references, catalog, safe installer/scanner and index ([docs/SKILLS.md](docs/SKILLS.md)).

**Planned:** KAI bots with profiles, personas and per-bot skills plus multi-bot Telegram ([docs/BOTS.md](docs/BOTS.md)); the Arabic/English skill router; Discord, WhatsApp, Slack, Signal, Email, SMS, Matrix and Microsoft Teams channels (coming, not working yet); and for `v0.2.0`: task-aware model routing, reviewed memory with written reasons and token limits, DAG task graphs and persistent goals, an evidence ledger before claiming done, containerized execution, and conversation export. The Telegram bridge via `kai telegram` is available now. See [ROADMAP.md](ROADMAP.md).

## Contributing

Contributions in Arabic and English are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), and [GOVERNANCE.md](GOVERNANCE.md), then pick an item from [ROADMAP.md](ROADMAP.md).

## License

[Apache License 2.0](LICENSE) with a [NOTICE](NOTICE) file. KAI brand assets and character are derived from the official reference image supplied by the project owner.
