# KAI Backend Hardening Notes (v0.1.0)

Technical notes for the hardening changes made during the KAI-Core backend review.
Code lives in `packages/kai-*`; tests in `tests/unit/test_review_fixes.py` and
`tests/security/test_review_security.py`. Full findings: `research/KAI_CORE_REVIEW.md`.

## 1. Skill source trust policy

Module: `packages/kai-skills/kai_skills/sources.py` (single policy point).

- **Trusted sources:** `builtin`, `local`, `github` (plus `github.com` URLs in a skill's frontmatter).
- **Excluded registries:** `skills.sh` (`skills-sh/...`, `https://skills.sh/...`) and ClawHub
  (`clawhub/...`, `@slug`, `clawhub.ai/...`). Any sourcing, filters, snapshot imports or update
  checks for them are refused with a clear message: *"KAI no longer sources skills from … Existing
  installed copies are left unchanged."*
- **Already-installed copies** keep loading (never deleted); `Skill.source_trusted` is `false` and
  exposed in `Skill.summary()` / `Skill.to_dict()` / `GET /api/skills`.
- **Enforcement points today:** `SkillsRegistry.create(..., source=...)`, `POST /api/skills`
  (`source` field, default `local`), and the public helpers `SkillsRegistry.install_refusal()` /
  `validate_install_source()` for a future installer. KAI v0.1 has no remote skill hub/installer
  or search, so there is no search/update surface to filter yet; the policy is ready for one.
- **Why not the full Hermes surface:** Hermes has hub adapters, search indexes and an updater; KAI
  does not. The behavior (refuse sourcing, keep installed copies, clear notice) is matched at the
  entry points KAI actually has, implemented independently.

## 2. Error classification and retries

Module: `packages/kai-core/kai_core/error_policy.py`.

- `classify_exception(exc)` → `local` | `provider_retryable` | `provider` | `cancelled`.
- **Retryable (transient) provider codes only:** `provider_timeout`, `provider_unreachable`,
  `provider_http_error`, `provider_network_error`, `provider_rate_limited`.
- **Never retried:** auth/bad-request/missing-key provider errors, and **local processing errors**
  (traceback passes through `kai_core.context`, `kai_core.prompt`, `kai_core.types`, … or a
  `LocalProcessingError`). They surface as `code="local_error"` instead of burning API retries or
  being mislabelled as provider outages.
- Retries happen only before any token is streamed (no duplicated partial output), obey the
  wall-clock budget and cancellation, with exponential backoff capped at 2 s (`max_provider_retries`
  default 2, `retry_backoff` default 0.25 s).
- All providers wrap generic `httpx.HTTPError` transport failures as `ProviderError` with code
  `provider_network_error` (so the classifier can see them).

## 3. Child process CPU priority

Module: `packages/kai-tools/kai_tools/builtin/terminal.py` (`run_process` is shared by
`terminal`, `python_runner`, `git`).

- **Windows:** children spawn with `CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS` (0x08000000 |
  0x00004000).
- **POSIX:** argv prefixed with `nice -n 10` when available (execs in place, same pid/exit
  code/stdio; the whole process tree inherits it; no `preexec_fn`). If `nice` is missing,
  best-effort `os.setpriority(PRIO_PROCESS, pid, 10)` after spawn.
- **Server commands stay normal priority:** shell commands matching `kai serve`, `kai.exe serve`,
  `uvicorn`, `python -m kai_api|kai_gateway|uvicorn` (also after `&&`/`;`/`|`) are not lowered.
- **Opt-out:** `KAI_CHILD_PRIORITY=normal` (or `off`/`0`/`none`).
- KAI's own gateway process is never spawned through `run_process`, so it keeps normal priority.

## 4. Agent loop, budgets and cancellation

- `RunBudget.remaining_seconds(now)`: wall-clock limit is enforced around **every model stream**
  (`asyncio.timeout`) and every tool call (`wait_for` capped at remaining time), not just at step
  boundaries. Exceeding it emits `{"type":"error","code":"budget_exceeded","message":"time limit reached"}`
  then `done`.
- Approval waits are cancellation-aware: `PermissionEngine.check(..., cancel_event=...)` stops
  waiting immediately on cancel (audit `rejected` / "approval cancelled"), and the WebSocket
  gateway resolves pending approval requests when a `cancel` frame arrives.
- Permission/approval failures and unexpected tool exceptions become a failed `tool_result`
  (never crash the run); non-dict tool arguments are refused.
- Tool timeouts are clamped to the remaining run budget; `terminal`/`python_runner` kill the whole
  process tree on timeout or cancel (`taskkill /F /T` on Windows, process-group kill on POSIX).
- `allowed_roots` setting is now actually passed from the container/API to `AgentLoop` → `ToolContext`
  → `FileManagerTool` (previously the setting was dead).

## 5. Gateway / API hardening

- **WebSocket Origin validation** (`/ws/chat`, `/ws/notifications`): browsers from other origins are
  rejected (close 4403) before accept. Allowed: no Origin (non-browser clients), `localhost` /
  `127.0.0.1` / `::1` / `tauri.localhost` on http/https, `tauri://localhost`, and the configured
  CORS origins. Prevents cross-site WebSocket hijacking where an evil page could drive the local
  agent and answer its own approval prompts.
- **Uploads:** read at most `MAX_UPLOAD_BYTES + 1` (25 MB) instead of buffering the whole body;
  filenames `..`/`.` and traversal attempts are sanitized to a safe file inside `uploads/`.
- **Run-now vs at-most-once scheduler:** `POST /api/tasks/{id}/run-now` goes through
  `Scheduler.run_now()`; a task already running returns 409 instead of double-executing.
- **Timing-safe token check** (`hmac.compare_digest`) for Bearer/query token.
- **Unique approval wire ids** (`<tool_call_id>:<random>`), so two subagents or turns reusing the
  same model tool-call id cannot collide in the gateway's pending-approval map.
- **Internal errors** on the WebSocket no longer echo raw exception text (which can contain
  response bodies or URLs); only the exception type name is sent.

## 6. Scheduler at-most-once

- `SchedulerStore.claim_task()` atomically flips `status='running'` and clears `next_run_at`
  **before** the executor runs (single `UPDATE ... WHERE status IN (...)`), so two tickers sharing
  the DB cannot run the same slot.
- A crash mid-run leaves `running`; `recover_interrupted()` (called from `Scheduler.start()`)
  records an `interrupted` run in the ledger, marks one-shots `failed`, and recomputes the next
  run for recurring tasks — **never re-runs** the interrupted occurrence.
- Manual runs of a paused task keep it paused; cancelled runs are finalized and recorded.

## 7. Memory hygiene

- Tool-call arguments are deep-redacted before persistence: sensitive keys (`Authorization`,
  `api_key`, `token`, `password`, `secret`, `cookie`, `credential`, `private_key`, …) are masked
  regardless of value length, and all strings pass the generic secret patterns (incl. JWTs).
- Subagent sessions carry `sessions.source='subagent'`; hidden from `list_sessions()` and
  `search_messages()` unless explicitly requested. Schema migration adds the column to old DBs.
- LIKE fallbacks escape `%`/`_`, memory updates refuse empty content.
- `FileManagerTool` refuses deleting/moving the workspace root or an allowed root itself.

## 8. Local skill revocation list

Module: `packages/kai-skills/kai_skills/revocation.py` (KAI-native design and data, no
upstream list or format copied).

- **File:** JSON at `<data_dir>/revoked_skills.json` by default. Resolution order:
  `AppContainer(revoked_skills_path=...)` > env `KAI_REVOKED_SKILLS` > setting
  `revoked_skills_file` (absolute, or relative to `data_dir`; editable via `PUT /api/settings`,
  which reloads skills immediately) > default path. `KAI_REVOKED_SKILLS` and the setting are
  handy for administrators/CI.
- **Format:**
  ```json
  {
    "schema": 1,
    "revoked": [
      {"name": "some-skill", "reason": "Why it must not be used",
       "revoked_at": "2026-12-23", "versions": ["1.0.0"]}
    ]
  }
  ```
  `name` and a written `reason` are required. `revoked_at` is optional metadata. `versions` is
  optional: omitted or empty revokes every version; otherwise only the listed exact versions
  are refused (a fixed release can be installed under the same name).
- **At load:** a revoked skill (builtin or user copy, matched by frontmatter name or folder
  name) is excluded from `names()/get()/list()` and cannot be activated or narrow tools in the
  agent loop; `errors[<name>] = ["skill '<name>' is revoked: <reason>"]`. Files on disk are left
  untouched: it is disabled, not deleted. Other skills load normally.
- **Create / overwrite:** `SkillsRegistry.create()` and `POST /api/skills` refuse a revoked
  name/version with HTTP 400 and the revocation reason, even with `overwrite=True`; no file is
  created or replaced.
- **Corrupt or invalid file:** never disables other skills. A missing file means nothing is
  revoked (not an error). Unreadable JSON, wrong schema/shape, a directory path, or individual
  bad entries (missing reason, invalid name, bad version) are reported in
  `revocation_errors`, mirrored in `errors["revoked_skills"]`, and any remaining valid entries
  still apply. `errors` keys shown to users are skill names (reserved key `revoked_skills` for
  list-level problems; skill names cannot contain `_`).
- **API:** `GET /api/skills` returns `skills`, `errors`, `revoked` (entries) and
  `revocation_errors`; `GET /api/skills/<name>` returns 404 with the revocation reason for a
  revoked skill; `POST /api/skills` returns 400 with the reason. `kai doctor` already prints
  registry errors. `SkillsRegistry.reload()` / `AppContainer.reload_skills()` re-read the list.
- **Tests:** `tests/security/test_skill_revocation.py` covers load refusal with reason, other
  skills unaffected, shadow attempts, version-scoped entries, create/overwrite refusal, agent
  activation, corrupt/missing/mixed files, container precedence, settings reload, API responses,
  and the absence of any upstream data artifacts.

## 9. Test commands

```bash
PYTHONIOENCODING=utf-8 python -m pytest tests/unit tests/integration tests/security -o addopts="" -q
# 149 passed, 2 skipped (live Ollama test needs KAI_TEST_OLLAMA=1)
```
