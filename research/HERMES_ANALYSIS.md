# Hermes Agent — Technical Analysis

> Source studied: `research/hermes-agent/` cloned from https://github.com/NousResearch/hermes-agent.git
> Commit: `89c52017127ff595ac685f9b314f1cc0a97b338d` (2026-12-23), license MIT, package version 1.0.6.
> Method: static reading of README, LICENSE, `pyproject.toml`, and the module layout / entry points. No code was executed from Hermes.

## 1. What Hermes is

Hermes is a self-improving AI agent ("The self-improving AI agent from Nous Research") that runs on a laptop or server, talks to many chat surfaces (CLI/TUI, Telegram, Discord, Slack, WhatsApp, Signal), uses any model provider, learns reusable skills, and schedules unattended jobs. It is a large, mature **modular monolith** in Python (plus an Electron desktop app and a Next.js docs site).

## 2. Repository shape (measured)

- ~29,855 tracked files excluding `.git`; the checkout is dominated by `apps/`, `skills/`, `tests/` and `hermes_cli/`.
- Top-level entry points: `cli.py` (1,852 lines), `run_agent.py` (1,644 lines), `model_tools.py`, `hermes_cli/` (package), `gateway/`, `cron/`, `tools/`, `providers/`, `agent/`.
- `agent/` alone holds hundreds of focused modules (e.g. `conversation_loop.py` 2,000 lines, `agent_init.py` 2,145 lines, `context_compressor*.py`, `memory_manager.py`, `delegation_*.py`, `subagents/`).
- `tools/` has 181 Python files plus `tools/builtin/`, `tools/connectors/`, `tools/computer_use/`; `tools/registry.py` is the central registry where each tool file calls `registry.register()`.
- `gateway/` has 383 Python files (session API, webhooks, delivery, auth, bot loops).
- `cron/` has ~80 files; `cron/scheduler.py` is 4,237 lines with threads, workers and per-platform delivery.
- `tests/` has 141 entries (unit, integration, conformance, contracts, e2e, desktop, security); there is a separate `tests-js/` for JS.
- `apps/desktop/` is an **Electron** shell (`electron/`, renderer with React + TypeScript + Vite, `e2e/`, `electron-builder.config.cjs`).
- `skills/` ships curated skills grouped by domain (`software-development`, `research`, `devops`, `productivity`, ...) in the `agentskills.io` format: folder + `SKILL.md` with YAML frontmatter (`name`, `description`, `version`, `license`, `platforms`, `metadata.hermes.tags`, `prerequisites`).

## 3. Agent loop

`agent/conversation_loop.py::run_conversation` drives one user turn: build request → model call → tool dispatch → retries/fallbacks → optional context compression → post-turn hooks → persistence. It is decomposed into phase modules (`turn_api_call`, `turn_api_request`, `turn_api_error`, `turn_failure_copy`, `turn_retry_state`) bound at import time. Notable mechanisms read from the source:

- iteration budget guard (`agent/iteration_budget.py::allows_another_model_call`),
- repetition/runaway guard (`agent/repetition_guard.py`),
- prompt cache planning (`agent/prompt_caching.py`),
- pre-flight context compression (`agent/context_compressor*.py`, `agent/turn_context.py`),
- turn retry receipts and deferred requests,
- model fallback across routes (`fallback_recovery`, `rate_limit_guard`).

**Strength:** very battle-tested around real API failure modes (rate limits, oversized prompts, streaming aborts).
**Cost:** high coupling and sheer size (the loop spans dozens of files); hard to embed or audit for a new team.

## 4. Tools

Tools are self-registering modules (`tools/registry.py`), with dedicated modules for schema validation/coercion (`arg_validation.py`, `arg_coercion.py`), approval (`approval.py`, `approval_yolo.py`, `approval_notify_lease.py`), browser automation (`browser_tool.py`, `browser_session*.py`, CDP harness), code execution (`code_execution_tool.py`, `code_kernel*.py`, RPC mode), computer use, cron tooling, MCP connectors, and terminal backends (`terminal_backends/`: local, Docker, SSH, Modal, Daytona, Vercel Sandbox).

**Strength:** tool breadth is exceptional; approvals are a first-class subsystem with leases and transports.
**Cost:** approval semantics are spread over many modules; tool count is large enough to make prompt-level tool selection a real challenge (Hermes addresses this with `tools/tool_search.py` BM25).

## 5. Memory

- Session storage is SQLite; the README states **FTS5 session search with LLM summarization** for cross-session recall.
- `agent/memory_manager.py`, `memory_context.py`, `memory_provider.py`, `agent_init_memory_provider.py`; pluggable external provider (Honcho dialectic user modeling) is mentioned in README.
- Context compression has dedicated modules for summaries, pruning, watermarking and durable checkpoints.

**Strength:** layered (working context → compressed summary → long-term searchable sessions → optional external profile provider).
**Cost:** many memory paths to keep consistent (FTS, summaries, provider, cron retention).

## 6. Skills

`skills/<domain>/<skill>/SKILL.md` with metadata; `optional-skills/`, `skills/index-cache/`, skill blueprint plugins in `cron/skill_blueprints.py`. README: "autonomous skill creation after complex tasks; skills self-improve during use; compatible with agentskills.io".

**Strength:** open, human-readable markdown format; community-shareable.
**Cost:** self-modifying skills need strong validation and permission fencing; Hermes carries a large validation surface for them.

## 7. Subagents

`agent/subagents/` (auto_resume, background, batch, child_run, config, continuation, dispatch_receipts, effect_fence, live_log, output_schema, owner_identity, prefix_gate, progress), plus `delegation_backends.py`, `delegation_provider.py`, `delegation_registry.py`, `delegation_context.py`. Desktop exposes provider/model/limits per subagent.

**Strength:** isolated child runs with effect fencing and receipts, batch/parallel background work.
**Cost:** significant orchestration complexity (leases, fences, resumption).

## 8. Scheduler (Cron)

`cron/scheduler.py` + ~80 modules: job definitions, occurrences, missed runs, quota holds, delivery ledger, per-platform delivery, worker env, liveness, incidents. Uses `croniter` (pinned in pyproject).

**Strength:** production-grade unattended execution with delivery to chat platforms and missed-run handling.
**Cost:** tightly coupled to the gateway and its delivery model; impossible to lift into another project.

## 9. Gateway

`gateway/` (383 files): session API, webhooks, authz mixin, channel directory, delivery, bot loops, control socket, hosted rooms. Serves Desktop and messaging platforms from one process.

**Strength:** one process fronts CLI, desktop and chat bots with session continuity.
**Cost:** the biggest integration surface in the repo; auditing it is a project of its own.

## 10. Model providers

`providers/` (base, model, plugin reload) plus `agent/anthropic_adapter.py`, `openai`/`codex` response adapters, `auxiliary_client*` (key rotation, rate-limit backoff, stream recovery, health). README lists Nous Portal, OpenRouter, OpenAI, custom endpoints and "many others".

**Strength:** provider breadth and resilience utilities.
**Cost:** many provider-specific quirks live in core `agent/` rather than behind one interface.

## 11. CLI and Desktop

- CLI: `cli.py` (TUI with prompt_toolkit), `hermes_cli/` with dozens of command modules, `setup-hermes.ps1` / `setup-hermes.sh` installers.
- Desktop: Electron shell (`apps/desktop/electron`), React/TS/Vite renderer, e2e suite, `electron-builder` packaging; talks to the engine through the gateway/session API.

## 12. Security and isolation

- Approval subsystem in `tools/approval*.py`, YOLO mode explicitly separated, approval leases and request registry.
- Multiple terminal backends for isolation (Docker, SSH, Modal, Daytona, Vercel, plugin backends like Singularity).
- `hermes_secret_port`, credential files modules, secret redaction helpers in `hermes_cli/_secrets_common.py`.
- URL policy for browser (`tools/browser_url_policy.py`), vault integration for browser credentials.

## 13. Dependencies and release

- `pyproject.toml`: name `hermes-agent`, version `1.0.6`, `requires-python = ">=3.11,<3.15"`, `license = "MIT"`.
- Core dependencies are **exact-pinned** (`==`) with a written rationale about supply-chain attacks; provider-specific SDKs live in extras (openai, anthropic, firecrawl-py, exa-py, ...). Uses `uv`/`uv.lock` style workflow (`hermes pm lock`).
- Release automation under `.github/` and `scripts/`; `CHANGELOG`-style release notes not deeply inspected.

## 14. Lessons for KAI

1. Keep the Agent loop small, explicit, and bounded (step/time/token budgets) instead of dozens of phase modules.
2. Make approvals a central, testable policy engine rather than scattered wrappers.
3. Provider adapters behind one narrow `ModelProvider` protocol; keep quirks in adapters.
4. Memory: SQLite + FTS5 first, summaries as explicit user-triggered/turn-threshold jobs, no vector DB until proven necessary.
5. Skills as validated markdown manifests with an explicit tool allowlist that can only narrow permissions.
6. Scheduler as a separate, small SQLite job store with pause/resume and run history; no chat-platform coupling in v0.1.
7. Browser automation via Playwright behind the same permission engine; treat web content as untrusted data.
8. Do not copy Hermes code, UI or assets; KAI is an independent implementation (MIT allows reuse with attribution, but the goal is an original architecture and Arabic-first UX).
