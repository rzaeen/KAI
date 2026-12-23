# KAI · كاي

**An open-source, extensible, Arabic-first autonomous AI agent framework.**

*Built by Arabs. For a Smarter Future.*

[العربية](README.ar.md) · [Architecture](docs/ARCHITECTURE.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Roadmap](ROADMAP.md)

![KAI chat interface](docs/screenshots/01-chat-ar.png)

KAI runs a real agent loop on top of local models (Ollama) or cloud models (OpenAI, OpenRouter, Anthropic, any OpenAI-compatible endpoint). It uses tools with explicit permission gates, remembers conversations in SQLite + FTS5, loads validated skills, delegates work to subagents, schedules recurring tasks, and ships with a professional bilingual (Arabic RTL / English LTR) desktop interface.

> KAI is an independent implementation. It studies Hermes Agent's architecture for ideas only; no Hermes code, assets or UI were copied. See [research/](research/).

## What works in v0.1.0

| Area | Status |
|---|---|
| Agent loop with streaming, tool calling, cancellation, retries, timeouts and hard budgets (steps / time / tool calls / tokens) | ✅ implemented & tested |
| Model providers: Ollama (local), OpenAI, OpenRouter, Anthropic, custom OpenAI-compatible endpoints; connection tests; masked API keys stored outside the repo | ✅ |
| Tools: `file_manager`, `terminal`, `python_runner`, `git`, `web_search`, `http_request`, `system_info`, `browser` (Playwright), `delegate_task` | ✅ (browser tool needs the optional Playwright extra) |
| Permission engine: `read` auto, `write`/`execute` need approval, `dangerous` needs explicit approval; hard deny-list for destructive shell commands; workspace jail | ✅ |
| Memory: conversations, preferences/facts, session summaries, Arabic + English full-text search, secret redaction & refusal | ✅ |
| Skills: `SKILL.md` + YAML manifest, validation, versioning, 5 built-in skills, user skill creation; skills can only narrow tool access | ✅ |
| Subagents: parallel delegation, isolated child sessions, limits and timeouts | ✅ |
| Scheduler: one-shot, interval and cron jobs, pause/resume, run history, UI notifications | ✅ |
| Gateway: FastAPI REST + WebSocket streaming + approval cards, localhost by default, optional bearer token for LAN | ✅ |
| Desktop UI: React + TypeScript + Vite + Tailwind, RTL/LTR, dark/light, chat, history, tasks, skills, memory, models, tools, settings, system health | ✅ |
| Desktop shell: Tauri 2 wrapper (`apps/desktop`) | ✅ (see [Desktop](#desktop-tauri)) |
| CLI: `kai serve`, `kai chat`, `kai doctor`, `kai models`, `kai version` | ✅ |
| Tests: pytest (130 tests), Vitest (30 tests), Playwright E2E (9 tests), GitHub Actions CI | ✅ |
| Messaging bots, vector memory, voice, packaged installers for every OS | ⏳ later releases (see [ROADMAP.md](ROADMAP.md)) |

## Quick start

Requirements: **Python 3.11+**, **Node.js 20+** (only for the web UI build), **Ollama** (optional, for local models).

```bash
git clone <your-fork-url> KAI
cd KAI

# 1) Python environment
python -m venv .venv
# Windows: .venv\Scripts\activate     Linux/macOS: source .venv/bin/activate
pip install -e packages/kai-core -e packages/kai-models -e packages/kai-memory \
            -e packages/kai-tools -e packages/kai-skills -e packages/kai-agents \
            -e packages/kai-scheduler -e packages/kai-gateway -e packages/kai-api

# 2) Web UI (built files are served by the gateway)
cd apps/web && npm install && npm run build && cd ../..

# 3) Run
kai serve --open            # http://127.0.0.1:8765
```

Or use the helper scripts:

```powershell
# Windows (PowerShell)
.\scripts\install.ps1      # creates .venv, installs packages, builds web UI
.\scripts\dev.ps1          # installs if needed, then runs `kai serve --open`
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
kai models list             # shows local models and the active one
kai models active ollama:qwen2.5:3b
kai chat                    # terminal chat with approvals
```

KAI never needs an API key to work with Ollama. If no model is selected, KAI picks the first local Ollama model on startup.

### Cloud providers

Open **Models → Add provider** in the UI (or edit `providers.json` in the data folder):

- **OpenAI**: base URL `https://api.openai.com/v1`
- **OpenRouter**: base URL `https://openrouter.ai/api/v1`
- **Anthropic**: base URL `https://api.anthropic.com`
- **Custom**: any OpenAI-compatible `/v1` endpoint (local servers like vLLM or LM Studio need no key)

API keys are stored only in the KAI data folder (`%APPDATA%\KAI` on Windows, `~/.kai` elsewhere) with owner-only permissions where supported. They are never written to the repository, and every API response masks them.

## CLI

```text
kai serve [--host 127.0.0.1] [--port 8765] [--open]
kai chat [--model provider:model] [--session ID] [--no-agent] [--skill NAME]
kai doctor [--json]
kai models [list | active provider:model | test provider]
kai version
```

Global options: `--data-dir PATH`, `--workspace PATH`.

## Project layout

```text
KAI/
├── apps/
│   ├── web/               # React + TypeScript + Vite + Tailwind interface
│   └── desktop/           # Tauri 2 shell around the web interface
├── packages/
│   ├── kai-core/          # Agent loop, permissions, context, model router, types
│   ├── kai-models/        # Ollama, OpenAI-compatible, Anthropic providers + settings store
│   ├── kai-memory/        # SQLite + FTS5 memory with secret protection
│   ├── kai-tools/         # Tool registry and 8 built-in tools
│   ├── kai-skills/        # SKILL.md registry, validation, 5 built-in skills
│   ├── kai-agents/        # Subagent delegation
│   ├── kai-scheduler/     # Scheduled / recurring tasks
│   ├── kai-gateway/       # FastAPI REST + WebSocket gateway
│   └── kai-api/           # Application container + CLI
├── assets/brand/          # Official KAI character & derived brand assets
├── docs/                  # Architecture, development guide, release notes
├── research/              # Hermes Agent study + license audit (clone excluded from release)
├── tests/                 # unit / integration / security / e2e
├── scripts/               # installers and release helpers
├── examples/              # Example skill, custom tool, scheduled task
├── configs/               # Example environment / settings files
└── .github/               # CI, release workflow, templates
```

## Tests

```bash
# Python: 130 tests (unit, integration with a real FastAPI TestClient, security)
pip install pytest pytest-asyncio
python -m pytest

# Live Ollama test (optional; needs Ollama running)
KAI_TEST_OLLAMA=1 KAI_TEST_MODEL=qwen2.5:3b python -m pytest tests/integration/test_ollama_live.py

# Frontend unit/component tests (Vitest)
cd apps/web && npm test

# End-to-end browser tests (Playwright, starts an in-process gateway with a scripted model)
pip install playwright && python -m playwright install chromium
python -m pytest tests/e2e -m e2e
```

The exact results of the last local run are recorded in [PROJECT_STATUS.md](PROJECT_STATUS.md) (final v0.1.0 gate: 132 pytest passed including 2 live Ollama tests, 30 Vitest tests, 9 Playwright E2E tests, Tauri NSIS installer built).

## Desktop (Tauri)

```bash
# 1) Start the engine
kai serve

# 2) Build the desktop shell (requires Rust + WebView2 on Windows)
cd apps/desktop
npm install
npm run build          # produces the installer under src-tauri/target/release/bundle/
```

The desktop shell loads the same web UI and talks to the KAI engine at `http://127.0.0.1:8765`. Development mode: `npm run dev` (starts Vite + Tauri).

## Architecture in one picture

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

Read the full design and technical decisions in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Security highlights

- Sensitive tools never run without an explicit approval, and the approval card shows the exact tool and arguments.
- Dangerous shell patterns (`rm -rf /`, `mkfs`, `dd ... of=/dev/...`, `shutdown`, `format`, registry deletion, ...) are hard-denied even if approved.
- File operations are jailed to the workspace and optional `allowed_roots`.
- Terminal / Python tools run with scrubbed environment variables (no API keys or tokens), timeouts and a workspace-only working directory.
- Web and file content is treated as untrusted data by the system prompt.
- Secrets are redacted from stored messages and refused in long-term memory.
- The gateway binds `127.0.0.1` by default; set `KAI_TOKEN` to require a bearer token for LAN use.

Please report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## Contributing

Contributions in Arabic and English are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), and the good-first-issues in [ROADMAP.md](ROADMAP.md).

## License

Apache License 2.0 — see [LICENSE](LICENSE). KAI's brand assets are derived from the official KAI character reference supplied by the project owner.
