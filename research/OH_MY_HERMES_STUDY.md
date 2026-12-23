# oh-my-hermes — Conceptual Study (for KAI v0.2 planning)

> **Source studied:** https://github.com/rlaope/oh-my-hermes (cloned in `research/oh-my-hermes/`, excluded from Git and releases)
> **Baseline commit:** `b73bc07bdb4e62f025471477a0cdcb38642089c1` (2026-12-23, "Merge pull request #4139 … persistent execute code pending")
> **License:** MIT — `Copyright (c) 2026 oh-my-hermes contributors` (verified in `LICENSE`).
> **Method:** static reading of `README.md`, `docs/MEMORY.md`, `docs/FANOUT.md` and repository tree via git. No oh-my-hermes code or assets are used. **Nothing in this document is copied; every feature below is re-imagined for KAI and would be written from scratch with tests.**
> **Brand note:** the upstream README states that the Kami mascot and the oh-my-hermes/omher logos are brand assets **not covered by the MIT license**. They are therefore not used or approximated anywhere in KAI.

## 1. What oh-my-hermes is

An operating layer ("plugin + skill layer, zero core patches") on top of Hermes Agent. It does not replace the Hermes loop; it decides what goes into it: which model/effort each delegated lane gets, who owns a change, which skills apply, and what counts as done. Its own tagline: *"It never patches or replaces Hermes, and it never reports planned work as done."* Repo is large (~7,758 tracked files) with a CLI (`omh`), a TUI, a desktop app (`omher`), 100+ generated skills, and dense documentation.

For KAI, the value is **four product ideas**, not code:

1. Model routing by work category / task class.
2. Reviewed long-term memory with a written reason and a token budget.
3. Agents, DAG execution, and Persistent goal loops.
4. Evidence-before-claims status semantics.

## 2. Idea 1 — Mixture-of-models routing by task category

**What OMH does (as described in its docs):** each delegated lane is tagged with a work category (examples in the README: `ultrabrain`, `deep`, `visual-engineering`, `quick`). The category selects a **chain** of models plus a reasoning effort. If a provider rejects a model, the chain falls through to the next one instead of silently downgrading. Users can reorder chains (`omh model`), preview what a request would route to, and tune a local preset (`omh local-setup`) without writing files until `--apply`. A child that did no work is reported `failed`, never green.

**Why it matters for KAI:** KAI currently has one global active model plus optional per-run `model` override. That is simple and predictable, but expensive/slow for trivial turns and weak for hard coding or research tasks.

**Proposed KAI v0.2 design (original):**

- `kai_core.router` gains an optional `TaskRouter` that classifies a turn into a small KAI-defined task class: `chat`, `research`, `code`, `tools-heavy`, `summarize` (names chosen for KAI; no OMH category names copied). Classification is deterministic heuristics first (tool hints, message length, code fences, keywords in Arabic and English), with an optional cheap-model classifier behind a setting.
- Configuration lives in KAI's own settings: `routing: {enabled, chains: {code: ["ollama:qwen2.5:7b", "openrouter:…"], chat: ["ollama:qwen2.5:3b"]}, fallback_on_error: true}`.
- The router tries chain entries in order; it falls through **only** on provider/model availability errors (not on user cancellation or budget errors), and emits a visible `route_changed` event so the UI can show which model actually answered. No silent downgrade.
- UI: Settings → Routing (enable/disable, per-class chain editor), and a "routed to" badge in chat. CLI: `kai route preview "<message>"`.
- Tests: classification table (ar/en), chain fall-through on `ProviderError`, no fall-through on cancel, budget interaction, explicit user model override wins over routing.

## 3. Idea 2 — Long-term memory with written reasons and token budgets

**What OMH does (as described in `docs/MEMORY.md`):** nothing is remembered silently. Each memory candidate is admitted, refused or deferred with a written reason. Records have explicit scopes (user-global / project / thread) and the storage location does not grant scope. A recall pack is ranked for the task and cut to a token budget. Canonical JSON store plus disposable offline indexes; reviewer-gated admission/retention; read-only inspection of Hermes-owned memory files; a "forgotten preference" incident workflow distinguishes storage, eligibility, selection, rendering, delivery and use.

**Why it matters for KAI:** KAI already blocks secrets and stores facts/preferences in SQLite + FTS5, and injects top-k matches into the system prompt. It does **not** record why a memory was kept or dropped, has no per-recall token cap beyond a rough 4000-char slice, and no review queue.

**Proposed KAI v0.2 design (original, built on `kai_memory`):**

- Extend the SQLite schema (migration in `_migrate`): `memory_reviews(id, candidate, decision[admitted|refused|deferred], reason TEXT NOT NULL, scope[global|project|session], reviewer, created_at)`; `memories` gains `scope`, `reason`, `last_used_at`, `use_count`.
- Memory candidates are produced only on explicit user request or by a user-confirmed "اقترح للذاكرة" action from the chat UI; the agent can *propose* but the user approves (admit) or declines (refuse) with a reason shown in the Memory panel. Deferred = "maybe later", hidden from recall but kept in the review list.
- **Recall pack:** `build_recall_pack(query, task_class, token_budget)` ranks FTS5 matches (BM25, kind boost: preference > fact, recency tie-break) and truncates to a configurable token budget (default 600, hard cap `memory_recall_tokens`). It returns structured items with ids so the UI can show "used memories" and the user can edit/delete them.
- Scope rules: `session` memories never leak to other sessions; `project` memories only when the workspace path matches; `global` always eligible. Storage location never implies scope.
- UI: Memory panel gets tabs (Active / Review queue / Refused) with reason text, scope badges, token-budget setting, and a "why wasn't this recalled?" explainer listing the filter that dropped an item (scope, budget, FTS miss).
- Tests: admission/refusal/deferred state machine, refusal reason required, token budget respected (Arabic + English), scope isolation, recall explanation, migration from v0.1.0 DB.

## 4. Idea 3 — Agents, DAG, and Persistent goals

**What OMH describes:** **Agents** split independent tasks among parallel workers the user can follow/steer; **DAG** asks for missing details, plans, runs ready steps in dependency order in parallel, then verifies and repairs failures (fan-out contract validates boundaries, rejects cycles, freezes a plan, per-unit worktrees, bounded concurrency, "not observed" until real evidence); **Persistent** keeps one goal across attempts within a budget and changes approach when a fix repeatedly fails.

**Why it matters for KAI:** KAI v0.1.0 has parallel `delegate_task` calls (flat list, no dependencies, no verify step) and a scheduler (recurring prompts). It lacks dependency graphs, per-step ownership, verification nodes and goal loops.

**Proposed KAI v0.2/v0.3 design (original):**

- **TaskGraph** in `kai_agents`: pure data model `nodes: [{id, title, prompt, depends_on, task_class, verify}], edges`; validation rejects cycles, unknown dependencies and overlapping owned file paths; runs ready nodes concurrently up to `max_parallel`, passing only declared dependency outputs as context. Optional `verify` node runs a read-only check (tests/review) whose result is attached to the run.
- **Persistent runs:** `PersistentGoal(goal, done_criteria, max_rounds, max_seconds, max_tokens, approach_history)` persisted in SQLite; each round plans → acts → verifies; if the same failure signature repeats twice, the next round must choose a *different* approach (explicitly recorded); stops on success, budget exhaustion, or user pause. UI: a goal card with rounds, approach changes, evidence and pause/resume/stop.
- **Evidence gate:** the loop can only mark a step `verified` when a verification tool actually returns success (command exit code 0, test summary parsed, or explicit user acceptance); otherwise status stays `reported_done`.
- Tests: cycle/overlap validation, dependency ordering with concurrency cap, failure isolation, verify-gate statuses, persistent loop changes approach on repeated failure, budget stop, SQLite resume after restart.

## 5. Idea 4 — Evidence before claiming completion

**What OMH does:** every status shows a stage plus confidence tier (`Plan · not run`, `Code · running`, `Code · reported done`, `Test · verified`). An executor saying "done" is not verification. A completion-integrity gate can refuse stubs/skipped tests as evidence.

**Why it matters for KAI:** KAI's agent can say "تم" after a failed tool call; the loop currently trusts the model's text. The UI shows tool chips (`ok` / `failed`) but the final message has no verification status.

**Proposed KAI v0.2 design (original):**

- Add a lightweight `EvidenceLedger` per run (stored in the session DB and emitted as `evidence` events): entries `{kind: tool_result|command_exit|test_summary|user_accepted, source, ok, detail}`. The agent loop computes a run status: `answered` (no tool actions), `reported_done` (tool actions attempted without successful verification), `verified` (at least one verification entry succeeded after the last failure and no later failure). The UI badge shows `تم معلن` vs `مُتحقق` with the evidence list. The system prompt is updated to ask the model to state what was verified and what was not.
- A post-turn heuristic flags suspicious claims ("all tests pass", "تم الاختبار") when the last tool result was a failure or no test tool ran; the UI shows a warning chip rather than editing the model's words.
- Tests: status computation matrix, failed-last-result warning, verified-after-success, evidence persisted across reload, Arabic/English badges.

## 6. Other ideas observed (not in v0.2 scope, noted for later)

- LSP-backed code tools (definitions, references, rename) as optional `kai-tools` extension.
- Structural AST search / affected-tests mapping.
- Per-family prompt calibration (kept only while measured benchmarks help).
- Priced cost telemetry (unpriceable runs read "unknown", never `$0`).
- Reviewer-gated skill/tool policies written by the user ("guardrails you write").
- Cross-surface memory sharing via a protocol such as MCP.

## 7. What we deliberately do NOT take

- No code, prompts, skill catalogs, workflow names, category names, CLI names, docs text, logos or mascot from oh-my-hermes.
- No "100+ generated skills" catalog; KAI keeps small, validated, human-written skills.
- No benchmark numbers from upstream are quoted as KAI results.
- OMH is a layer that wraps Hermes; KAI stays an independent framework and will implement the four ideas natively in its own packages with its own schemas.

## 8. License conclusion

MIT permits studying and reuse with copyright and permission notices; for KAI we choose **study only, no reuse**, the same policy as Hermes. Baseline and assignments are tracked in `research/UPSTREAM_BASELINES.json` and `research/UPSTREAM_UPDATES.md`. The cloned repository lives under `research/oh-my-hermes/` (git-ignored, excluded from `releases/KAI-*.zip`).
