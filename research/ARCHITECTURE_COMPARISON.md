# Architecture Comparison — Hermes Agent vs KAI

| Aspect | Hermes Agent (observed) | KAI 0.1.0 (designed) |
|---|---|---|
| Language / runtime | Python 3.11–3.14, uv-pinned deps | Python 3.12+, FastAPI, Pydantic v2, asyncio |
| Shape | Modular monolith, hundreds of modules in `agent/`, `gateway/`, `cron/`, `tools/` | Small namespace packages under `packages/` with one clear responsibility each |
| Agent loop | `agent/conversation_loop.py` (2,000 lines) + ~20 phase modules, retry/fallback/compression machinery | `kai_core.agent.AgentLoop`: one readable async generator with explicit step, time and token budgets, cancellation, streaming events |
| Tool system | 181 files, self-registering `tools/registry.py`, approvals spread across `approval*.py` | `kai_tools`: `Tool` base class (name, description, JSON schemas, permission, timeout), central `ToolRegistry`, one `PermissionEngine` |
| Permissions | Approval subsystem + YOLO mode + leases | Central policy: per-tool permission levels (`read`, `write`, `execute`, `dangerous`), workspace root allowlist, explicit approvals for write/execute/dangerous, hard deny-list for destructive commands, audit log |
| Memory | SQLite + FTS5, LLM summaries, pluggable provider (Honcho), compression suite | `kai_memory`: SQLite + FTS5 (conversations, messages, memories, summaries), secret blocking before write, session isolation, edit/delete API |
| Skills | `SKILL.md` (agentskills.io), self-improving, index cache | `kai_skills`: `SKILL.md` + YAML frontmatter (name, version, description, tools, dependencies), validation, versioning, 5 example skills; skills can only narrow tool permissions |
| Subagents | `agent/subagents/*` with effect fencing, batch, resumption | `kai_agents`: delegation manager with explicit task, child run limits, parallel execution, timeout, shared read-only context |
| Scheduler | ~80 modules, croniter, chat-platform delivery, missed-run ledger | `kai_scheduler`: SQLite jobs (one-shot / interval / cron via croniter), pause/resume, run history, asyncio tick loop, local notifications in UI |
| Gateway | 383 files, serves desktop + bots | `kai_gateway`: FastAPI REST + WebSocket/SSE chat stream, approval endpoints, optional bearer token for LAN, binds 127.0.0.1 by default |
| Providers | Many SDK adapters, quirks in core | `kai_models`: Ollama, OpenAI-compatible (OpenAI, OpenRouter, custom base URL), Anthropic; plain `httpx`, streaming, connection test, keys stored in user data dir (never in repo) |
| Desktop | Electron + React/TS/Vite renderer | Tauri 2 shell + React/TS/Vite + Tailwind renderer; web app also runs standalone in browser |
| CLI | `cli.py` TUI + `hermes_cli/` commands | `kai` CLI (`kai serve`, `kai chat`, `kai doctor`, `kai models`, `kai version`) |
| Tests | 141 test entries, pytest + JS suites | pytest unit/integration/security + vitest + Playwright e2e, GitHub Actions CI |
| License | MIT (Nous Research) | Apache-2.0 (original code) |

## Why KAI diverges

- **Auditability:** every KAI package is a few hundred lines with a documented public API; a contributor can read the whole agent loop in one sitting.
- **Arabic-first UI:** RTL, Arabic typography and bilingual error messages are designed into the i18n layer and CSS logical properties, not added later.
- **Bounded autonomy:** hard limits on steps, wall time, tool calls and approvals are core, not an add-on.
- **No copied code or assets:** Hermes is MIT; KAI re-implements the ideas with a different structure and its own brand.
