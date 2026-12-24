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
  <img src="https://img.shields.io/badge/tests-613_pytest_%C2%B7_181_Vitest_%C2%B7_9_E2E-2EA44F?style=for-the-badge" alt="Tests" />
  <img src="https://img.shields.io/badge/interface-Arabic_first-00C2FF?style=for-the-badge" alt="Arabic-first" />
</p>

![KAI chat in the redesigned shell with an evidence list (demo data)](docs/screenshots/13-evidence-en.png)

**KAI** is a real autonomous agent that runs on your machine with local models or with the cloud providers you choose. It runs a full agent loop with streaming responses and tool calling, remembers conversations in SQLite with Arabic and English full-text search, loads validated skills, delegates work to subagents, schedules recurring tasks, and ships with a professional Arabic RTL / English LTR desktop interface in a redesigned shell: a slim icon rail, a quiet conversations panel, a layered dark stage, and a centered chat column.

> **Independent implementation:** KAI is written from scratch. Hermes Agent and oh-my-hermes are studied as architectural references for ideas only; no code, assets, text, or logos are copied. See [research/](research/).

## Why KAI?

| | |
|---|---|
| **Arabic-first** | Full RTL layout, bundled Arabic fonts, and instant Arabic/English switching without reload. |
| **Local-first** | Works with Ollama with no API key and no internet. Cloud providers are fully optional. |
| **Secure by default** | Reads run automatically; writes and command execution need approval; destructive commands are hard-denied; the workspace is jailed. |
| **Extensible** | 12 independent Python packages, 23 built-in skills, KAI bots with profiles and templates, a tool registry, a unified channel layer, subagents, and a built-in scheduler. |
| **Real desktop app** | React + TypeScript + Tailwind interface inside a lightweight Tauri 2 shell. |

## What works now

| Area | Status |
|---|---|
| Agent loop: streaming, tool calling, cancellation, retries, timeouts, and hard budgets for steps, time, tool calls, and tokens | ✅ implemented & tested |
| Model providers: local Ollama, OpenAI, OpenRouter, Anthropic, and any OpenAI-compatible endpoint; connection tests; safely stored keys | ✅ |
| Tools: `file_manager`, `terminal`, `python_runner`, `git`, `web_search`, `http_request`, `system_info`, `browser` (Playwright), `delegate_task` | ✅ (browser tool needs the optional Playwright extra) |
| SSRF protection for `http_request`: accepts `http`/`https` only and rejects `localhost`/`*.localhost`/`*.local`/`*.internal` names plus every non-public address (loopback, private, link-local such as `169.254.169.254`, unspecified, multicast, reserved, site-local and IPv4-mapped IPv6) after resolving DNS for all addresses; redirects are handled manually up to 5 with every target re-validated and credentials dropped on host change; `http_allow_private` (boolean, default `false`) explicitly allows private addresses through `/api/settings` and `settings.json` while keeping the http(s)-only rule and redirect limit | ✅ available now (no field in the Settings panel yet) |
| Permissions: automatic reads, write/execute approval, explicit approval for dangerous operations, hard deny-list for destructive commands, workspace jail | ✅ |
| Memory: conversations, facts, preferences, session summaries, `global`/`project`/`session` scopes with saved reasons and use counts, Arabic/English FTS5 search, secret redaction and refusal | ✅ |
| Skills: 23 original built-in skills (5 core + 18 across 6 categories), `SKILL.md` with extended validation, categories and support folders, an automatic lightweight skills index in the system prompt, catalog, safe installer (folder/ZIP/GitHub@commit), lock file, static scanner, reversible disable, update/uninstall, `kai skills` CLI and REST API, plus user skill creation/deletion; `skills_list` and `skill_view` agent tools (approval-free read permission, safe reference reading inside the skill folder), and a deterministic Arabic/English skill router (triggers + BM25 + thresholds; load one, suggest up to 3 candidates, or none) with `skills_auto_route` defaulting to `true`, `skill_loaded` (with reason/score) and `skill_candidates` events, and explicit `--skill`/`skill_names` always winning; a skill can only narrow tools; the local revocation list (`schema=1`) matches name/version and skill source through optional `repos`/`urls` selectors (host/path case folding, percent-decoding, `.git` removal, and mapping account/project `github.io` pages to repositories), refuses download/creation/update with a security notice to change passwords and keys from a clean device, and skill discovery deduplicates overlapping roots and symlinks by real folder identity (`st_dev`/`st_ino` or `realpath`+`normcase`) while keeping disabled/revoked rows and saved disabled names ([docs/SKILLS.md](docs/SKILLS.md)) | ✅ (Skills panel: Installed and Catalog tabs, search and category/status filters, secure install dialog from GitHub/folder/ZIP with scan results and an explicit dangerous override, enable/disable, update with force for local edits, files/references and raw SKILL.md, skill-row deduplication by name + real folder while preserving revocation warnings, full revocation reason and warning text without truncation, revoked skills excluded from bot skill selection and shown as non-actionable warnings, and path-based targeting when skill names collide) |
| Subagents: parallel delegation, isolated child sessions hidden from history, limits and timeouts | ✅ |
| Scheduler: once/interval/cron jobs, pause and resume, run history, UI notifications | ✅ |
| Gateway: FastAPI REST + WebSocket streaming and approval cards, localhost by default, optional bearer token for LAN use | ✅ |
| Redesigned interface shell (2026-12-24): 56px `icon-rail` on the leading edge (right in RTL / left in LTR) with Lucide icons, accessible names and a soft active indicator; 300px conversations `sidebar` with the KAI brand in a system serif stack, subtitle, New Chat button, conversation search, Pinned/Recent sections, Agent Mode and status footer; a 22px rounded `.app-main` stage with hairline borders and a CSS-only layered background (gradients/glow/grain, no images); a 780px centered chat column with translucent user bubbles and plain assistant replies (no avatar/cards); a 720px docked composer with a top row for bot, model and Agent Mode; Settings as a rounded overlay frame inside the stage with an X/Esc close button, a 204px nav column and a 640px content column with flat hairline sections and pill controls; narrow screens ≤900px get a 60px bottom navigation bar and a conversations sheet | ✅ available now ([docs/UI_UX_SPEC.md](docs/UI_UX_SPEC.md)) |
| UI: chat, bot switcher, history, per-chat drafts, pinned chats, local message queue, tasks, plans (TaskGraph DAG plans and persistent goals in rounds), skills (Installed/Catalog tabs, search and filters without duplicate rows, name + real-folder deduplication, full revocation reasons and warnings, revoked skills as warnings only and excluded from selection, secure install with scan results, enable/disable, update with path targeting when names collide, files/references and raw text), bots, connections, memory, models, tools (with MCP servers), settings, system health | ✅ |
| Settings, appearance, command palette and icons: 8-tab Settings overlay card with search (General, Appearance, Routing, Agent, Security, Data, Shortcuts, About); dark/light/System theme, 4 accent palettes (`cyan`/`azure`/`emerald`/`amber` via `data-accent`), font scale (`small`/`medium`/`large`), sidebar density (`comfortable`/`compact`), reduce motion; server-side `theme`/`accent`/`font_scale`/`sidebar_density`/`reduce_motion` persisted through `/api/settings`; `Ctrl/Cmd+K` command palette with search/navigation/run; `Ctrl/Cmd+N`, `Ctrl/Cmd+,`, `Ctrl/Cmd+B` and `Esc` shortcuts; line Lucide icons in `IconTile` with no emoji | ✅ available now ([docs/UI_UX_SPEC.md](docs/UI_UX_SPEC.md)) |
| Desktop shell: Tauri 2 with a Windows NSIS installer | ✅ |
| CLI: `kai serve`, `kai chat`, `kai bots`, `kai plan`, `kai goal`, `kai mcp`, `kai telegram`, `kai skills`, `kai doctor`, `kai models`, `kai version` | ✅ |
| Native Telegram bridge: long polling with no webhook, user/chat allowlist, an independent session per chat, `/start` `/help` `/new` commands, and inline-button approvals bound to the requesting user | ✅ (needs a BotFather token — [docs/TELEGRAM.md](docs/TELEGRAM.md)) |
| In-app Connections & integrations section: Connections entry and `ConnectionsPanel` (Telegram card with hidden write-only token, allowlist, real `getMe` connection test, enable/disable switch, pending requests with an Allow action, disconnect confirmation) plus coming-soon channel cards | ✅ available now (12 panel tests; live-verified with @Aerrzaeen_bot) — [docs/CONNECTIONS.md](docs/CONNECTIONS.md) |
| Connections backend: `packages/kai-channels` and `/api/connections` (full status without the token, save/test/allow/disconnect, automatic Telegram bridge start/stop inside `kai serve` when `enabled=true`) | ✅ available now ([docs/CONNECTIONS.md](docs/CONNECTIONS.md)) |
| Skills P0+P1: categories and support folders, 18 new original skills (23 total), automatic index in the system prompt, catalog, safe installer, lock file, scanner, enable/disable via API and CLI; `skills_list`/`skill_view` tools, the deterministic Arabic/English router (`skill_router`), `skills_auto_route` setting (default `true`), and `skill_loaded`/`skill_candidates` events | ✅ available now ([docs/SKILLS.md](docs/SKILLS.md)) |
| KAI bots (P2): `packages/kai-bots` profiles (persona, provider/model, skills, allowed tools, workspace, language, approval policy), 6 original templates, protected default bot and legacy session migration, `BotDispatcher` with isolated sessions/skills/tools and `<workspace>/bots/<slug>` jails, REST `/api/bots`, CLI `kai bots` and `kai chat --bot`, `BotsPanel` and `BotSwitcher` | ✅ available now ([docs/BOTS.md](docs/BOTS.md)) |
| Task-class model routing (v0.2): `kai_core/task_router.py` deterministic Arabic/English classifier for `chat`/`research`/`code`/`tools-heavy`/`summarize`; `routing_enabled` (default `false`) and `routing_chains` (`provider:model` chains, max 16 per class) in `/api/settings` and `settings.json`; when enabled and only without an explicit model or bot-specific model, the first available chain entry for the class is selected and `route_changed` is emitted on a change with a "routed to" line in chat; `POST /api/route/preview`; CLI `kai route preview`; Routing tab in Settings with toggle, chains, model suggestions and preview | ✅ available now ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| Evidence before declaring done: a per-run ledger (`kai_core/evidence.py`: `EvidenceLedger`, `compute_run_status`) records actual tool results; three statuses: `answered` with no actions, `verified` after a successful verification (`command_exit`/`test_summary`/`user_accepted`) following the last failure, `reported_done` otherwise; an `evidence` event before `done` and `evidence_status`/`evidence` fields in `done`; an original system-prompt evidence rule; `ChatView` shows a badge (Verified/Reported done/Answered) and a collapsible evidence list | ✅ available now ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| Memory v0.2: written review, scopes and token budget — `kai_memory/recall.py` deterministic `build_recall_pack` respects scope and the `memory_recall_tokens` budget (600 default, 100..4000), collapses duplicates and ranks preference then facts then newest with discard reasons `scope_mismatch`/`no_match`/`token_budget`/`duplicate`; `memory_reviews` table with `deferred`/`admitted`/`refused`, mandatory written reasons for admit/refuse (400/409/404); REST `GET/POST /api/memories` (with `scope` and `reason`), `GET /api/memories/reviews`, `POST /api/memories/proposals`, `POST /api/memories/reviews/{id}/admit` and `/refuse`, `POST /api/memories/recall-preview`; Memory panel with Active/Review queue/Rejected tabs, scope badges, saved reasons, use counts, admit/refuse dialogs requiring a written reason, and the "Why wasn't it recalled?" explainer with a validated, savable token budget | ✅ available now ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| Conversation export and import: `GET /api/sessions/{id}/export?format=markdown` or `format=json` with `Content-Disposition`, system messages excluded and `tool_calls`/secrets re-sanitised, JSON schema `kai.session.v1`; `POST /api/sessions/import` with strict validation (schema, user/assistant/tool roles, content, max 5000 messages and 5 MB) that always creates a new session and returns `{session, imported_messages}` without touching the original; Export Markdown/JSON buttons with loading, disabled and real success/error feedback in chat, and an Import conversation button in Chat History with raw server errors and retry | ✅ available now ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| TaskGraph plans and Plans panel: `packages/kai-agents` (`graph.py`/`store.py`/`runner.py`) with strict validation (goal 1..2000 chars, 1..20 nodes, unique ids, known dependencies with cycles rejected, `max_parallel` 1..4); `PlanStore` in `<data_dir>/plans.db` with run statuses `queued`/`running`/`completed`/`verified`/`reported_done`/`failed`/`stopped` and node statuses `pending`/`running`/`done`/`failed`/`skipped`; `TaskGraphRunner` executes ready nodes in parallel and forwards only declared dependency outputs (truncated at 4000 chars), a failed node skips its dependents while independent nodes continue, `verify=true` succeeds only with `ok` and `evidence_status=verified`, and stop cancels the run; each node is a child agent without `delegate_task` using only the current `auto_approve` and no interactive approvals; REST `POST/GET /api/plans`, `GET /api/plans/{id}`, `POST /api/plans/{id}/run` and `/stop`; CLI `kai plan run <file.json>`, `list`, `show`; Plans panel from the icon rail and the command-palette entry to create plans and follow nodes, dependencies, progress, collapsible outputs, run and stop | ✅ available now ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| Local stdio MCP client and server management: `packages/kai-tools/kai_tools/mcp.py` — `<data_dir>/mcp.json` store (atomic write, best-effort 0600 permissions) capped at 20 servers with lowercase ids, up to 50 args, up to 64 env entries and a 1..120s timeout; `McpClient` speaks newline-delimited JSON-RPC 2.0 over `create_subprocess_exec` without a shell, using the workspace as cwd and inheriting env plus the server's env, with a 2 MB response-line limit, 6s default connect timeout, clean terminate-then-kill shutdown and env-redacted errors/stderr; `McpManager` registers `mcp__<server>__<tool>` (64-char cap with hash suffix on collisions) with `read` permission only when `readOnlyHint=true` and otherwise `execute` under normal KAI approvals, removes tools on disable/delete/reload, and a failing server never blocks KAI startup; REST `GET /api/mcp/servers` (no env values, `env_keys` only), `PUT`/`DELETE /api/mcp/servers/{id}`, `POST /api/mcp/servers/{id}/test`, `POST /api/mcp/reload`; CLI `kai mcp list`/`add`/`remove`/`test`/`enable`/`disable`; MCP servers section in ToolsPanel (connected/disconnected/disabled/error states, toggle, test, command and args, timeout, collapsible tools, last error, env key names only, add/edit/delete with confirm and blank env keeping saved keys) | ✅ available now ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| Persistent goals: `PersistentGoalRunner` and `goal_runs`/`goal_rounds` tables in `plans.db` with validation (goal and done criteria 1..2000 chars, rounds 1..10 default 3, seconds 30..3600 default 300, tokens 1000..500000 default 50000) and statuses `queued`/`running`/`paused`/`completed`/`completed_unverified`/`failed`/`stopped`; each round stores approach, prompt, output, evidence status, failure signature, tokens and seconds; `completed` only when `evidence_status=verified`, otherwise `completed_unverified` when rounds/tokens/seconds are exhausted; approaches `direct`→`stepwise`→`verify-first` rotate after the same failure signature repeats in two consecutive rounds; pause marks paused and finishes the current round then stops at the round boundary, resume continues from persisted state, stop cancels the running round, and only one runner is allowed per goal; REST `POST/GET /api/goals`, `GET /api/goals/{id}`, `POST /api/goals/{id}/start`/`pause`/`resume`/`stop`; CLI `kai goal start/list/show`; Persistent goals tab inside the Plans panel (create form with local validation, search/status list, detail with budget meters, round history, approach history and automatic polling) | ✅ available now ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| Multi-bot Telegram, group rules and binding KAI bots to channels | ⏳ planned P3 — current Telegram is single-bot and does not go through KAI bots ([docs/BOTS.md](docs/BOTS.md)) |
| Tests: pytest, Vitest, Playwright E2E, GitHub Actions CI | ✅ 613 pytest passed + 3 skipped (2 live Ollama + 1 Windows symlink test) · 181 Vitest · 20 files · 9 E2E |
| Discord, WhatsApp, Slack, Signal, Email, SMS, Matrix and Microsoft Teams channels | ⏳ coming, not implemented — shown as coming-soon cards that accept no actions ([docs/CONNECTIONS.md](docs/CONNECTIONS.md)) |
| Vector memory, voice, installers for every OS | ⏳ later releases, see [ROADMAP.md](ROADMAP.md) |


## App screenshots

| Chat (earlier shell screenshot) | Settings: Appearance tab (new shell overlay) |
|:---:|:---:|
| ![KAI chat — screenshot from the earlier shell](docs/screenshots/01-chat-ar.png) | ![KAI Settings overlay in the new shell — appearance tab with theme, accent, font size and density](docs/screenshots/09-settings-ar.png) |
| **Skills: Installed and Catalog tabs (new shell)** | **Tasks (earlier shell screenshot)** |
| ![KAI skills with Installed and Catalog tabs in the new shell](docs/screenshots/04-skills-ar.png) | ![KAI tasks — screenshot from the earlier shell](docs/screenshots/05-tasks-ar.png) |
| **Memory (earlier shell screenshot)** | **Home (earlier shell screenshot)** |
| ![KAI memory](docs/screenshots/06-memory-ar.png) | ![KAI home](docs/screenshots/07-home-ar.png) |
| **Command palette (Ctrl/Cmd+K), new shell** | **Bots (demo profiles), new shell** |
| ![KAI command palette over the new shell in Arabic](docs/screenshots/10-command-palette-ar.png) | ![KAI bots panel in the new shell with clearly fake demo profiles](docs/screenshots/11-bots-ar.png) |
| **Connections in the new shell: live Telegram card + coming-soon channels (Arabic)** | **Connections in the new shell: live Telegram card + coming-soon channels (English)** |
| ![Connections in Arabic — live Telegram card and coming-soon channel cards](docs/screenshots/08-connections-ar.png) | ![Connections in English — live Telegram card and coming-soon channel cards](docs/screenshots/08-connections-en.png) |
| **Routing: Settings overlay in the new shell (demo data)** | **Routing: Settings overlay in the new shell (demo data, Arabic)** |
| ![Routing tab in English — enable switch and clearly fake demo:kai-* chains](docs/screenshots/12-routing-en.png) | ![Routing tab in Arabic — enable switch and clearly fake demo:kai-* chains](docs/screenshots/12-routing-ar.png) |
| **Evidence in the new shell: centered chat and expanded evidence list (demo scripted model)** | **Evidence in the new shell (Arabic UI, demo scripted model)** |
| ![Verified badge and two evidence items from a scripted demo run in the KAI English UI](docs/screenshots/13-evidence-en.png) | ![شارة مُتحقق وقائمة أدلتين من تشغيل تجريبي بنموذج سكربت في واجهة كاي العربية](docs/screenshots/13-evidence-ar.png) |
| **Memory: Review queue (demo data)** | **Memory: Review queue (Arabic UI, demo data)** |
| ![Review queue in English — clearly fake Demo proposals with scope badges, written reasons and Admit/Refuse buttons](docs/screenshots/14-memory-review-en.png) | ![قائمة المراجعة بالعربية — اقتراحات تجريبية واضحة مع شارات النطاق والسبب وزرَي القبول والرفض](docs/screenshots/14-memory-review-ar.png) |
| **Memory: Why wasn't it recalled? (demo data)** | **Memory: Why wasn't it recalled? (Arabic UI, demo data)** |
| ![Why wasn't it recalled in English — one used memory and four excluded memories with reasons under a 100-token budget](docs/screenshots/15-memory-recall-en.png) | ![قسم لماذا لم تُستدعَ بالعربية — ذكرى مستخدمة وأربع مستبعدة بأسبابها ضمن ميزانية 100](docs/screenshots/15-memory-recall-ar.png) |
| **Conversation export: Markdown and JSON buttons (demo data)** | **Conversation export: Arabic UI (demo data)** |
| ![KAI English chat with a clearly fake demo conversation, Export Markdown/JSON buttons and a real export success message](docs/screenshots/16-chat-export-en.png) | ![محادثة كاي العربية مع محادثة تجريبية وزرَي تصدير Markdown وJSON ورسالة نجاح التصدير](docs/screenshots/16-chat-export-ar.png) |
| **Conversation import in Chat History (demo data)** | **Conversation import: Arabic UI (demo data)** |
| ![Chat History in English with the Import conversation button and demo sessions after importing a fake JSON file](docs/screenshots/17-history-import-en.png) | ![سجل المحادثات بالعربية مع زر استيراد محادثة وجلسات تجريبية بعد استيراد ملف JSON تجريبي](docs/screenshots/17-history-import-ar.png) |
| **Plans: demo task graph (demo data)** | **Plans: Arabic UI (demo data)** |
| ![Plans panel in English with three fake demo plans and a run detail containing four nodes, dependencies and done/running/pending states](docs/screenshots/18-plans-en.png) | ![لوحة الخطط بالعربية — ثلاث خطط تجريبية ومخطط تفصيلي بأربع عقد واعتماديات وحالات منجزة وقيد التشغيل وفي الانتظار](docs/screenshots/18-plans-ar.png) |
| **MCP servers: connected and error demo servers (demo data)** | **MCP servers: Arabic UI (demo data)** |
| ![Tools panel in English with the MCP servers section showing a connected demo docs server and its tools plus a broken demo server with a fictional error and env key names only](docs/screenshots/19-mcp-en.png) | ![لوحة الأدوات بالعربية — قسم خوادم MCP بخادم توثيق تجريبي متصل وأدواته، وخادم تجريبي معطوب بخطأ وهمي وشارات أسماء env فقط](docs/screenshots/19-mcp-ar.png) |
| **Persistent goals: completed unverified and verified demo goals (demo data)** | **Persistent goals: Arabic UI (demo data)** |
| ![Persistent goals tab in English with a completed_unverified demo goal showing three rounds, direct/direct/stepwise approaches and budget meters, plus a verified demo goal in the list](docs/screenshots/20-goals-en.png) | ![تبويب الأهداف الدائمة بالعربية — هدف تجريبي مكتمل غير مُتحقق بثلاث جولات وأساليب direct/direct/stepwise ومقاييس ميزانية، وهدف تجريبي آخر مكتمل](docs/screenshots/20-goals-ar.png) |

| Settings overlay: Appearance tab (English, new shell) | Command palette (English, new shell) |
|:---:|:---:|
| ![KAI Settings overlay in the new shell in English — appearance tab](docs/screenshots/09-settings-en.png) | ![KAI command palette over the new shell in English](docs/screenshots/10-command-palette-en.png) |
| **Bots: demo profiles in the new shell (English)** | |
| ![KAI bots panel in the new shell in English with clearly fake demo profiles](docs/screenshots/11-bots-en.png) | |

The Connections screenshots show the Telegram card in its running state with a saved token (the saved-token badge and a deliberately empty input), plus the other channels marked coming soon. The Bots screenshots show **demo display data** (the default bot plus fake mail and code-review bots), not user profiles. The Routing screenshots show **demo settings and model chains** using clearly fake `demo:kai-*` identifiers (for example `demo:kai-coder` and `demo:kai-demo-7b`), not the user's models. The Evidence screenshots come from a real run in an in-memory throwaway gateway with temporary data and workspace and a scripted demo model (`scripted-demo`) that actually executes `python_runner` twice: a failing check followed by a passing unittest run in the temporary workspace. They are generated by `python scripts/capture_evidence_screenshots.py` and use no real keys, data or models. The other screenshots are generated safely by `python scripts/capture_screenshots.py` against a throwaway server with a temporary `KAI_DATA_DIR` and Playwright route interception for fake demo payloads (`kai_demo_bot`, `kai-demo-7b`, demo bots, demo models and routing chains, fake system info); no real token, model, bot identity or user ID is rendered. The Memory screenshots (14 and 15) show **clearly fake memory and proposal data** ("Demo recall", "Demo proposal", Arabic «عرض تجريبي»/«اقتراح تجريبي» and `demo` tags), generated by `python scripts/capture_memory_screenshots.py` against an in-memory throwaway gateway with temporary data and workspace and a scripted demo provider (`scripted-demo`, no network or keys). Because the Review queue and "Why wasn't it recalled?" live on different tabs, screenshot 14 shows the Review queue and screenshot 15 shows the Active tab with the recall preview. The Export and Import screenshots (16 and 17) show clearly fake conversations ("Demo chat" / Arabic «عرض تجريبي») and are generated by `python scripts/capture_export_screenshots.py` against an in-memory throwaway gateway with temporary data and workspace and a scripted demo provider (`scripted-demo`, no network or keys). Because the export buttons sit above the chat and the import button lives in Chat History, screenshot 16 shows the chat after a real Markdown download and screenshot 17 shows Chat History after importing a fake JSON file through the real Import conversation control. The Plans screenshots (18) show three clearly fake demo plans ("Demo plan" / Arabic «خطة تجريبية») created through the real REST API on an in-memory throwaway gateway with temporary data and workspace and an offline demo provider (`scripted-demo`, no network or keys); their demo node states are then seeded in the throwaway `plans.db` to show done, running, pending, failed and skipped nodes with dependency layers. They are generated by `python scripts/capture_plans_screenshots.py` and never touch user data. The MCP screenshots (19) show **clearly fake server and tool data** ("Demo docs server" / «خادم التوثيق التجريبي», "Demo broken server" / «خادم تجريبي معطوب», ids `demo-docs`/`demo-broken`, tools `read_demo_note`/`publish_demo_report`, a fictional error and fake env key names `DEMO_API_KEY`/`DEMO_TOKEN` with no values), generated by `python scripts/capture_mcp_screenshots.py` against an in-memory throwaway gateway with temporary data and workspace and an offline `scripted-demo` provider, using Playwright route interception only for `/api/mcp/servers` and `/api/tools`; no MCP process is started and `mcp.json` is never touched. The Persistent goals screenshots (20) show two clearly fake goals ("Demo goal" / Arabic «هدف تجريبي») created through the real REST API on an in-memory throwaway gateway with temporary data and workspace and an offline `scripted-demo` provider, then seeded in the throwaway `plans.db` with fictional rounds, approaches, budget usage and final states (one verified goal and one selected completed_unverified goal with three rounds `direct`/`direct`/`stepwise`); they are generated by `python scripts/capture_goals_screenshots.py` with a taller 1440×1950 viewport so the tab, form, list and full detail fit together, and never touch user data. The 04-skills, 08-connections, 09-settings, 10-command-palette, 11-bots and 12-routing screenshots were regenerated with `python scripts/capture_screenshots.py`, and 13-evidence with `python scripts/capture_evidence_screenshots.py`, after the shell redesign; they show the icon rail, conversations panel, stage and Settings overlay. Screenshots 01–03, 05–07 and 14–20 come from earlier rounds and were not regenerated in the new shell, so they may show the previous layout.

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
            -e packages/kai-scheduler -e packages/kai-gateway -e packages/kai-telegram \
            -e packages/kai-channels -e packages/kai-bots -e packages/kai-api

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
| `kai chat [--model provider:model] [--session ID] [--no-agent] [--skill NAME] [--bot ID/SLUG]` | Chat from the terminal, optionally as a specific bot via `--bot` |
| `kai bots list · templates · create · show · edit · delete` | Manage KAI bots, profiles and templates (e.g. `kai bots create --template mail-assistant --name "Mail assistant"`; add `--json`) |
| `kai telegram [--allow-user ID] [--allow-chat ID] [--config PATH] [--poll-timeout N] [--approval-timeout N] [--once]` | Run the Telegram bridge (long polling) |
| `kai skills list · show · catalog · install · update · enable · disable · uninstall` | Manage skills, catalog and safe installs (e.g. `kai skills install ./my-skill` or `kai skills install owner/repo@commit --source github`; add `--json`) |
| `kai doctor [--json]` | Check installation, database, Ollama, and Telegram config status |
| `kai models [list \| active provider:model \| test provider]` | Manage models and providers |
| `kai route preview "<text>" [--json]` | Preview the task class and selected model using saved routing settings without saving anything |
| `kai version` | Print the version |

Global options: `--data-dir PATH` and `--workspace PATH`.

### Telegram (chat bot)

The native Telegram bridge lets you talk to KAI from Telegram on your machine over long polling (no webhook or public server):

```bash
pip install -e packages/kai-telegram -e packages/kai-channels   # if not installed
export KAI_TELEGRAM_TOKEN="123456789:ABCdef..."   # from BotFather (or put it in <data_dir>/telegram.json)
kai telegram --allow-user 123456789
```

The bot answers nobody outside its allowlist (`--allow-user` / `--allow-chat` or `KAI_TELEGRAM_ALLOWED_USERS` / `KAI_TELEGRAM_ALLOWED_CHATS`), and every write, execute or dangerous action needs your explicit inline-button approval bound to your account. Stop with `Ctrl+C`. Full guide (BotFather, security, commands, limits): [docs/TELEGRAM.md](docs/TELEGRAM.md).

**In-app Connections & integrations section (the second available path):** run `kai serve --open` and open **Connections** from the icon rail (Connections icon). The Telegram card shows status and bot identity with a hidden write-only token input, an allowlist (an empty list means the bot answers nobody), a real `getMe` connection test, an enable/disable switch, a "Pending requests" list whose **Allow** button adds the user/chat and clears the request, and disconnect with confirmation. When `enabled=true` with a saved token, the bridge starts and stops automatically inside `kai serve`. The other channels (Discord, WhatsApp, Slack, Signal, Email, SMS, Matrix and Teams) appear as coming-soon cards only and accept no actions. Do not run `kai telegram` with the same token concurrently with the in-app bridge. Full contract and details: [docs/CONNECTIONS.md](docs/CONNECTIONS.md) · [docs/BOTS.md](docs/BOTS.md).

### Skills (package management from the CLI)

```bash
kai skills list                        # enabled and disabled skills
kai skills catalog                     # full catalog (built-in/installed/local)
kai skills show research               # details and instruction text
kai skills install ./my-skill          # local folder or ZIP
kai skills install owner/repo@<commit> --source github
kai skills disable research && kai skills enable research
kai skills uninstall my-skill
```

The built-in library ships **23 original skills** (5 core + 18 across 6 categories); a lightweight index is injected into the system prompt automatically, and a skill's instructions load when explicitly activated (`kai chat --skill NAME`) or automatically through the deterministic Arabic/English router when `skills_auto_route` is enabled (default `true`), with `skills_list` and `skill_view` available for reading skills and reference files. See [docs/SKILLS.md](docs/SKILLS.md).

**Local revocation list:** `revoked_skills.json` keeps the backward-compatible `schema=1` and adds optional `repos` and `urls` selectors so a skill can be revoked by its source as well as its name/version: host and path are case-folded, percent-decoding is applied, `.git` is removed, and account/project `github.io` pages map to their repositories. Load, create, install and update are refused on a source match, with downloads blocked before any fetch, and the refusal message includes a security notice that the skill may already have executed code, that deleting or disabling it does not remove an existing compromise, and to change passwords and rotate API keys/tokens from a clean device. **No-copy policy:** Hermes Agent's revocation list and any names, text or data lists from it or any other project are not copied; no revocation JSON ships with the package, the existing KAI list is unchanged, and the schema works with any user-supplied independent list file. See [docs/SKILLS.md](docs/SKILLS.md) for the schema and discovery deduplication rules.

### Bots (per-bot profiles)

```bash
kai bots list                                  # bots and templates
kai bots templates                             # the 6 original templates
kai bots create --template mail-assistant --slug mail --name "Mail assistant"
kai bots show mail                             # accepts id or slug
kai bots edit mail --persona "..." --skill mail-sorter
kai chat --bot mail                            # chat as a specific bot
```

Each bot has its own persona, model, skills, allowed tools, workspace (`<workspace>/bots/<slug>`) and approval policy; the default bot is protected from deletion. REST `/api/bots`, the Bots panel and the limits (multi-bot Telegram is still planned) are in [docs/BOTS.md](docs/BOTS.md). The UI also has an 8-tab **Settings** overlay card including **Appearance** (dark/light/System, 4 accent palettes, font size, sidebar density, reduce motion) and **Routing** (enable switch, per-class model chains and preview), plus a **command palette** on `Ctrl/Cmd+K`; see [docs/UI_UX_SPEC.md](docs/UI_UX_SPEC.md).

### Task-class model routing (v0.2)

```bash
kai route preview "write a Python function"       # preview class and selected model
kai route preview "لخّص هذا التقرير" --json
```

A deterministic Arabic/English classifier maps the user message to `chat`, `research`, `code`, `tools-heavy` or `summarize`, then the agent picks the first available entry in that class's chain only when `routing_enabled` is on and only if there is no explicit model or bot-specific model. Defaults are `routing_enabled=false` and empty chains; edit them in the **Routing** tab or through `/api/settings`, stored in `settings.json`. Preview is computed on the server from saved settings. When routing changes the active model for a turn, a `route_changed` event is emitted and a "routed to" line appears above the composer. The loop does not automatically fall back to another model if the selected model fails during execution.

### Evidence before declaring done

- **Three statuses:** `answered` when the run records no action or tool entry (a reply without tools); `verified` when a successful verification entry (`command_exit`, `test_summary` or `user_accepted`) exists after the last failure; `reported_done` in every other case where an action was attempted or recorded without a successful verification after the last failure.
- **What counts and what does not:** `AgentLoop` records the result of every real tool call; `terminal`, `python_runner` and known execution tools are classified as `command_exit`, or as `test_summary` when their output shows a Pytest/Unittest summary. A successful file read or write (`tool_result`) alone **never** marks a run verified, and a later failure after a successful verification moves the status back to `reported_done` until a fresh verification succeeds.
- **UI:** a Verified / Reported done / Answered badge with an evidence count under the last reply, plus a collapsible aria-live list showing each item's kind (tool result, command exit, test summary, user accepted), source, result (success/failure), detail and timestamp. It disappears when no evidence event exists. An original system-prompt rule asks the model to state what it verified and what remains unverified.
- **Limits:** the ledger neither executes tools nor invents results; it derives the status from actual tool output. Details are truncated to 400 characters; `user_accepted` is a known kind in the ledger and UI but no product flow currently records it automatically; evidence state is per-run in memory and is not stored in SQLite, so it does not reappear after reloading a saved conversation; the status does not judge code or test correctness beyond what the output actually showed.

### Memory v0.2: written review, scopes and token budget

- **Scopes:** `global` is always eligible; `project` only when its `project_path` matches the current workspace after normalisation; `session` only for the same `session_id`. Pending review candidates and refused proposals never enter active memories or the recall pack.
- **Review:** proposals are created through `POST /api/memories/proposals` or the panel's "Propose for review" button and stored as `deferred` with a default reason "بانتظار المراجعة". Admitting or refusing requires a non-empty written reason (400 when missing, 404 for an unknown id, 409 for an already decided review). Admitting inserts an active memory with the same kind, tags, scope, project path/session and the decision reason, and marks the review `admitted`; refusing only marks it `refused`. Decisions are final, and `scope`/`reason` cannot be edited after a memory is created.
- **Recall:** `build_recall_pack` is deterministic with no model call: it matches through FTS5, filters scope and duplicates, orders `preference` before `fact` before other kinds then newest first (then higher id), and cuts to the `memory_recall_tokens` budget (default 600, range 100..4000, conservative estimate of ~3 characters per token) with a default limit of 5 items. Every non-used memory is reported as `no_match`, `scope_mismatch`, `duplicate` or `token_budget`. `AgentLoop` uses the pack's items in the system prompt and increments `use_count`/`last_used_at` for used items; `POST /api/memories/recall-preview` does not count as usage.
- **UI:** the Memory panel has three tabs: Active (add/propose/search/filter/edit/delete with kind, scope, saved-reason and use-count badges), Review queue (proposal cards with reason and Admit/Refuse buttons; each dialog requires a written reason and shows the raw error while keeping the typed reason), and Rejected (read-only history of admitted and refused decisions with a filter). The "Why wasn't it recalled?" section offers a validated, savable token budget (100..4000, rolls back on save failure) and a recall preview showing used and excluded items with reasons and scores.
- **Limits:** the agent does not propose memories automatically and no agent tool creates proposals; proposals come only from the UI or REST. `scope`/`reason` cannot be edited after creation and a review decision cannot be reverted. The recall preview does not pass `session_id`, so session-scoped memories appear as `scope_mismatch` there by default. Creating a `project` or `session` memory from the panel does not fill `project_path`/`session_id` (those fields are not in the form), so it is not eligible for recall unless the field is sent through REST. The token estimate is approximate, `task_class` is accepted by recall but not used in ranking yet, and semantic/vector search remains deferred.

### Conversation export and import

- **Export:** `GET /api/sessions/{id}/export` accepts `format=markdown` (or `md`) and `format=json`, requires auth when enabled, returns 400 for an unknown format and 404 for an unknown session, and sends `Content-Disposition: attachment; filename="kai-{id}.md"` (or `.json`). It exports stored message content unchanged, **excludes system messages** from both JSON and Markdown, and re-sanitises `id`/`arguments` in `tool_calls` through the secret-redaction patterns (even if the database was tampered with). JSON contains `schema: "kai.session.v1"`, `exported_at`, `session` (`id`, `title`, `created_at`, `updated_at`) and `messages` (`role`, `content`, `created_at`, plus `name`/`tool_call_id`/`tool_calls` when present); Markdown uses role headings (user/assistant/tool with their role) and dynamic backtick fences that cannot be broken by content, and writes `tool_calls` as JSON blocks.
- **Import:** `POST /api/sessions/import` accepts a JSON body only, capped at 5 MB (400 when too large, empty or invalid JSON), and also accepts an optional `{data: export}` wrapper. Validation is strict and all-or-nothing before anything is created: `schema` must be `kai.session.v1`; the optional title is a string up to 200 characters (default `Imported chat`); `messages` is a list of at most 5000 items; roles are only `user`/`assistant`/`tool` (no `system`); content is a string up to 200,000 characters; `tool_calls` is a list of at most 100 per message, each with string `id` up to 200, non-empty string `name` up to 100 and a JSON-serialisable object `arguments` up to 100,000 characters; optional `name` and `tool_call_id` are strings up to 100 and 200 characters. Any violation returns 400 with a specific message and creates nothing. Import **always creates a new session** with a random 16-character id and `source="import"`, ignores `session.id`, paths and extra fields in the payload, never modifies the original session, inserts messages in order with secret redaction through the storage path, and returns `{session, imported_messages}` (an empty messages list is valid and creates an empty session). There is no overwrite or merge, and Markdown files cannot be imported.
- **UI:** the export bar appears above the chat when a session or messages exist with Export Markdown and Export JSON buttons; they are disabled with a clear hint when there is no session or no messages, show a spinner and disable both while downloading, then show a real success message or the raw server error via `role=status`/`role=alert`. The real download uses a temporary `Blob` URL cleaned up after the click. The same actions exist in the command palette. In Chat History, the Import conversation button opens a JSON file picker (`.json,application/json`); while importing it is disabled and shows "Importing…"; on failure an alert shows the raw server error with a Retry button that keeps the selected file; on success the list refreshes, the new session opens immediately and a toast reports the imported message count.
- **Limits:** export covers message text and `tool_calls` metadata only, not attachments, files, memories, summaries or session settings; import is JSON-only, cannot import Markdown, offers no pre-import title/target choice, and cannot merge or overwrite; the UI disables export for empty chats even though the API can export a session with no messages; imported sessions are ordinary sessions and can be deleted; re-exporting after import cannot contain system messages because they were never imported.

### Skills: row deduplication and full revocation warnings

- **Deduplication:** `apps/web/src/lib/skills.ts` identifies a skill row by name + real folder from the server (`real_path`/`realpath`/`resolved_path` when present, otherwise `path`, normalised for separators and case), so one card appears for the same skill reached through multiple roots/symlinks in both Installed and Catalog tabs, and tab counters use the deduplicated counts. Same-name skills in different real folders remain distinct rows.
- **Revocation warnings:** deduplication never hides revocation warnings; `revoked` entries (including source-only revocations without a skill name via `repos`/`urls`) are merged with rows flagged `revoked`, only literal duplicates collapse, and distinct reasons remain. A row flagged revoked is excluded from the active skills list and rendered only as a non-actionable warning card with no buttons, showing the full revocation reason and warning text (`white-space: pre-wrap` and `overflow-wrap: anywhere`, no clipping or max height) in Arabic and English.
- **Excluded from selection:** the bot skills picker in `BotsPanel` excludes revoked, disabled and untrusted skills from checkboxes (and deduplicates picker rows by name), showing revoked skills only as non-actionable warnings with the full reason and no checkbox or action button; SkillsPanel likewise exposes no enable/disable/details actions for revoked skills.
- **Path targeting:** when two skills share a name in different real folders, rows use the path-based identity, show their path in the card, and forward `path` (as `?path=...`) for details, files, enable/disable, update and delete where applicable; calls for unique names stay name-only. The current server resolves skills by name, so real disambiguation of same-name skills in different folders still needs server-side path support.
- **Tests:** 6 helper tests in `skills-dedupe.test.ts`, 4 new tests in `skills-panel.test.tsx` (deduplication with revocation warnings, catalog, long Arabic/English text, path targeting), 1 in `bots-panel.test.tsx` (picker and warnings) and 1 in `api.test.ts` (path query).

### TaskGraph plans (DAG) and the Plans panel

- **Model and validation:** `packages/kai-agents/kai_agents/graph.py` defines `GraphNode` and `TaskGraph` with `validate_graph`. Limits: goal is a non-empty string of 1..2000 characters; nodes is a list of 1..20 nodes; node id is unique and matches `^[A-Za-z0-9._-]{1,64}$`; title is 1..200 characters; prompt is 1..8000 characters; `depends_on` lists known ids with no self-dependency and no duplicates, and cycles are rejected through a Kahn topological sort with a `GraphValidationError` message; `max_parallel` is an integer 1..4 (default 2). Any violation in REST returns 400 with the specific message.
- **Storage and states:** `PlanStore` stores plans in `<data_dir>/plans.db` using `plan_runs` and `plan_nodes` (`PRAGMA foreign_keys=ON`, cascading node deletion). Run statuses: `queued`, `running`, `completed`, `verified`, `reported_done`, `failed`, `stopped`. Node statuses: `pending`, `running`, `done`, `failed`, `skipped`. `reported_done` is accepted by the schema and UI but the current runner never assigns it (runs end as `completed`, `verified`, `failed` or `stopped`). `list_plans` returns at most the newest 50 plans as summaries with `node_count`/`done_count`, without full nodes.
- **Execution:** `TaskGraphRunner` starts a background asyncio task for a plan, resets node state with `prepare_run`, then runs ready nodes (all dependencies `done`) within the available `max_parallel` slots. Each node receives the goal, title, prompt and only its declared dependency outputs (outputs are truncated at 4000 characters with a truncation notice). When a node fails, its dependents become `skipped` while independent nodes continue; a `verify=true` node must return `ok` and `evidence_status="verified"` or it is treated as failed. Final run status: `failed` if any node failed, `verified` if all nodes succeeded and at least one node has `verify=true`, otherwise `completed`. Stop cancels running tasks, marks unfinished nodes `skipped` and sets the run `stopped`; stop waits up to 10 seconds and then cancels the task. Re-running resets node state and keeps the goal and graph. In `AppContainer` each node runs as a child agent with session `plan-{run_id}-{node_id}-{suffix}` and `session_source="subagent"`, the same workspace and settings, tools without `delegate_task`, and a `PermissionEngine` wired only to the current `auto_approve` with `approval_callback=None`: anything not auto-approved fails closed and the hard deny-list runs first. Background plans never show interactive approvals. Run tasks live only in the gateway process; normal shutdown calls `container.shutdown()` → `stop_all()` which marks active runs `stopped`, and there is no automatic resume after restart or crash (stored rows may remain `running`/`queued` until run again).
- **REST and CLI:** `POST /api/plans` accepts `{goal, nodes, max_parallel?}` and returns `{plan}`; `GET /api/plans?limit=50` returns `{plans}`; `GET /api/plans/{id}` returns `{plan}` or 404 (same for unknown ids on `run`/`stop`); `POST /api/plans/{id}/run` starts the background run and returns the current plan without waiting (calling it again while running returns the same active task); `POST /api/plans/{id}/stop` stops the plan and returns `{plan}` (a terminal run is returned unchanged). All routes are auth-protected when a token is enabled. CLI: `kai plan run <file.json> [--json]` creates the plan from a JSON file, waits for completion and stops any active runs on exit; `kai plan list [--json]`; `kai plan show <id> [--json]`. The `--json` flag is accepted before or after the subcommand.
- **UI:** the Plans entry sits in the icon rail and in the command palette ("Open Plans"). `PlansPanel` has a create form (goal, max parallel 1..4, nodes with id, title, prompt, comma-separated dependencies and verify flag, add/remove up to 20 nodes) with local validation matching the server (missing fields, duplicate ids, unknown dependencies, cycles, length limits) and Create / Create & run buttons with raw server errors; a plan list with search, status filter, done/total progress, failed-node count when available, parallel limit and last update; plan details with status, progress, progress bar, Run for `queued`/`stopped`/`failed` or Stop for `running`, nodes grouped into layers by dependency depth, and node cards showing id, title, node status, verification-required badge, evidence badge when present, depends-on badges, prompt, error and collapsible output. It polls every 2 seconds while any plan is `queued`/`running`. 10 Vitest tests in `plans-panel.test.tsx`.
- **Limits:** a saved graph cannot be edited or deleted (no UI or REST endpoint), so changes require creating a new plan; at most 20 nodes and `max_parallel` 4; dependency outputs are truncated at 4000 characters; background nodes can only do what the current `auto_approve` allows and never request interactive approval; runs are not resumed after a gateway restart; the panel polls every 2 seconds instead of using WebSocket; `reported_done` is not assigned by the runner; the plan list is capped at 50; node child sessions appear with source `subagent`.

### Local stdio MCP client and server management

- **Scope:** a local **stdio-only** MCP client in `packages/kai-tools/kai_tools/mcp.py` that speaks newline-delimited JSON-RPC 2.0 (one message per line), protocol `2024-11-05`, `clientInfo: {name: "kai", version: "0.1.0"}`, supporting `initialize`, `notifications/initialized`, `tools/list` and `tools/call` (server notifications ignored). There is no HTTP/SSE/WebSocket transport yet, no MCP server for shared memory yet (still planned), and no MCP resources, prompts or sampling.
- **Configuration:** `McpConfigStore` stores servers in `<data_dir>/mcp.json` with an atomic temp-file write plus `os.replace` and best-effort `0600` permissions (not an OS keychain). Limits: at most **20 servers**; id `^[a-z0-9._-]{1,40}$` (not editable after creation in the UI); optional name up to 120 chars; non-empty command up to 1000 chars without NUL; args list up to 50 strings each up to 4000; env object up to 64 keys with string values up to 4096 and no NUL; boolean `enabled`; timeout number 1..120 seconds (default 30). A corrupt or invalid file loads as empty with `load_error` and skips invalid entries without echoing their contents. **Env values are never returned** by REST, CLI or public status (`env_keys` only, sorted), and never appear in errors or logs; updating a server without `env` keeps saved values, passing `env` replaces them (`{}` clears). An invalid update leaves the existing connection and tools intact.
- **Client and cleanup:** `McpClient` launches the process through `asyncio.create_subprocess_exec` **without a shell**, with KAI's workspace as cwd and the inherited process env plus only the server's env. It enforces a 2 MB response-line cap, a default 30s request timeout (6s default connect timeout, capped by the server timeout), keeps the last 4000 stderr characters, and redacts every env value (length ≥3) as `[REDACTED]` in errors and stderr diagnostics. Closing closes stdin, sends terminate and waits up to 2s, then kills and waits up to 2s, cancels leftover reader tasks and fails pending requests. Invalid JSON or an oversized response fails the request and marks the server disconnected.
- **Tools and permissions:** `McpManager` registers each tool as `mcp__<server_id>__<tool>` (sanitised name capped at 64 chars, with a short SHA1 suffix on collision/truncation), with description prefixed `[MCP <server name>]` and `inputSchema` (or an empty object schema). Permission is `read` **only** when `annotations.readOnlyHint === true` exactly; otherwise `execute`, subject to normal KAI approvals and permissions (including the hard deny-list). Calling a tool joins text `content` items only, returns a failed result when `isError=true`, passes `metadata: {server, tool, is_error}` and redacts any error. Disabling, deleting or reloading removes that server's registered tools; a failed server records `last_error` and never blocks KAI startup or other servers. `AppContainer` owns `container.mcp`, calls `start_all()` at startup and `close()` at shutdown. There is no automatic reconnect after a server crashes; use Reconnect / reload or test/enable.
- **REST and CLI:** `GET /api/mcp/servers` returns `{servers}` with public status (`id, name, command, args, enabled, timeout, env_keys, connected, tools_count, tools, last_error`); `PUT /api/mcp/servers/{id}` accepts `{name?, command, args?, env?, enabled?, timeout?}` and returns `{server}` after saving and connecting when enabled (400 validation, 409 beyond 20 servers); `DELETE /api/mcp/servers/{id}` returns `{deleted}` (deleting an unknown id returns `false`); `POST /api/mcp/servers/{id}/test` opens a separate test connection and returns `{ok, tools, error}` (404 unknown); `POST /api/mcp/reload` reloads `mcp.json` and reconnects enabled servers, returning `{servers}`. All routes are auth-protected when a token is enabled. CLI: `kai mcp list [--json]` (starts enabled servers to show status), `kai mcp add <id> --command ... [--arg ...] [--env KEY=VALUE ...] [--name ...] [--timeout ...] [--json]`, `kai mcp remove <id>`, `kai mcp test <id>` (exit 1 on failure), `kai mcp enable <id>` and `disable <id>`; `--json` is accepted before or after the subcommand.
- **UI:** the MCP servers section sits at the top of `ToolsPanel` with Reconnect / reload and Add server buttons. Each server card shows name, id, status badge (connected/disconnected/disabled/error), an enable switch, the command and args line, timeout and tool-count badges, a Last error alert when present, **env key names only** with a hint that values are never returned or displayed, an expandable tools list, inline test results, and test/edit/delete actions. The add/edit dialog validates id, command, args (one per line or space separated with quotes, preserving Windows paths), timeout 1..120 and env `KEY=VALUE` lines (format, key, duplicates, max 64) locally; the id is disabled on edit, the env textarea stays blank to keep saved keys with a "Keys saved" badge, and Test connection is disabled before saving in create mode (it tests the saved config in edit mode). Save errors show the raw server error without clearing inputs; deleting requires confirmation explaining tool removal and keeps the modal open on failure. The registered tools list stays below the section and includes `mcp__...` tools with `read`/`execute` badges.
- **Limits:** local stdio only (no HTTP/SSE yet); no MCP server for shared memory yet (planned); at most 20 servers, 50 args, 64 env entries and 2 MB response lines; env is passed to the child process and stored as plaintext in `mcp.json` with best-effort 0600 permissions rather than an OS secret store; MCP resources/prompts/sampling are not read and only text content items are shown from tool results; `readOnlyHint` is the server's own annotation, not independent verification; there is no automatic reconnect and no automatic tool-list refresh after a server changes (manual reload); gateway startup awaits enabled-server connections up to the connect timeout (default 6s) with no background retry; test connection opens a separate client; the id cannot change after creation.
- **Tests and screenshots:** 13 new Python tests (`tests/unit/test_mcp_unit.py` 10: config validation/limits/env preservation, safe corrupt file, client handshake/requests/clean close, timeout and response-size limit, no env leaks in stderr/errors, tool registration/permissions/execution, failing server isolation and env redaction, short initial timeout, name collision/truncation/reload, execute permission and KAI permission enforcement; `tests/integration/test_mcp_api.py` 3: CRUD/tools/permissions/env redaction/cleanup, auth and server limit, CLI) and 13 Vitest tests in `apps/web/src/test/mcp-servers.test.tsx` within 181 Vitest tests across 20 files. Screenshots `19-mcp-{ar,en}.png` are generated by `python scripts/capture_mcp_screenshots.py` with clearly demo data.

### Persistent goals

- **Model and validation:** `packages/kai-agents/kai_agents/persistent.py` adds `PersistentGoalRunner` on top of `PlanStore`, with `goal_runs` and `goal_rounds` tables in `<data_dir>/plans.db` (foreign keys, cascading round deletion). Validation: goal and done criteria are non-empty strings of 1..2000 characters; `max_rounds` is an integer 1..10 (default 3); `max_seconds` is a number 30..3600 (default 300); `max_tokens` is an integer 1000..500000 (default 50000). Statuses: `queued`, `running`, `paused`, `completed`, `completed_unverified`, `failed`, `stopped`. Approaches: `direct`, `stepwise`, `verify-first`.
- **Rounds and completion:** before each new round the runner checks whether completed rounds reached `max_rounds`, or `used_tokens >= max_tokens`, or `used_seconds >= max_seconds`; if so the goal becomes `completed_unverified` with an explicit reason ending in "without verified evidence". A round ending with `evidence_status="verified"` completes the goal as `completed` immediately (even if that round pushed usage over budget; a run may exceed a budget by at most one round). If no verified evidence arrives before rounds/time/tokens run out, the status is `completed_unverified` and is not treated as confirmed success. `failed` is assigned only for an unexpected runner-level exception; child-agent errors become failed/unverified rounds and the loop continues until the budget ends. Each round stores `round_no`, `approach`, `prompt`, `output`, `evidence_status`, `ok`, `failure_signature`, `tokens`, `seconds` and `started_at`/`finished_at`; totals are accumulated from rounds and saved on `goal_runs` with `current_round` and `approach_history`.
- **Approach and failure signature:** round 1 starts with `direct`. The approach changes only when the last two rounds have the same non-empty `failure_signature` and the last round is not `verified`, rotating `direct` → `stepwise` → `verify-first` → `direct`. Failure signature: the explicit `failure_signature` value (up to 300 chars) if present; empty for `verified`; otherwise `error:` + first 120 normalized error chars, `failed` when not ok without an error, or `evidence:<status or missing>`; in `AppContainer` failed tool names are appended to the `evidence:` signature (up to 5 sorted names). Round prompts include goal, done criteria, round number and `max_rounds`, approach and its instructions, and a summary of the last 6 rounds (normalized outputs truncated to `summary_chars`, default 1000, with approach/ok/evidence/failure signature). Round sessions are `goal-{gid}-r{round_no}-{uuid6}` with source `subagent`, no `delegate_task`, and only the current `auto_approve` (no interactive approver); tokens come from `usage.total_tokens` in the `done` event (0 if missing) and seconds are measured elapsed time.
- **Control and storage:** `start` launches a background asyncio task and returns the existing active task if the goal is already running (one runner per goal; rounds/usage/approach history are never reset on start/resume); starting a terminal goal returns it unchanged. `pause` marks the goal `paused` immediately without killing the running round: the current round finishes and is recorded, then the runner stops at the round boundary; `resume` continues from persisted state (rounds, usage, approach history) or clears a pending pause if still active; `stop` cancels the running round task and marks the goal `stopped` with `error="goal stopped"` without recording a partial round; actions on terminal goals are no-ops. `stop_all()` on gateway shutdown cancels active tasks and marks them `stopped` with a shutdown reason; there is no automatic resume after restart or crash (a paused goal stays persisted and can be resumed manually). `list_goals(limit)` returns up to 50 summaries newest-first without `rounds`, including `progress` and `rounds_count`; `get_goal` includes ordered rounds. There is no REST/CLI/UI endpoint to delete or edit a saved goal (only an internal store `delete_goal`).
- **REST and CLI:** `POST /api/goals` accepts `{goal, done_criteria, max_rounds?, max_seconds?, max_tokens?}` and returns `{goal}` as `queued` with empty rounds (400 validation); `GET /api/goals?limit=50` returns `{goals}` summaries; `GET /api/goals/{id}` returns `{goal}` with rounds or 404; `POST /api/goals/{id}/start` starts the background run and returns the current goal without waiting; `pause`, `resume` and `stop` return `{goal}` after the action; unknown ids return 404 everywhere and all routes are auth-protected when a token is enabled. CLI: `kai goal start --goal "..." --criteria "..." [--max-rounds N] [--max-seconds S] [--max-tokens N] [--json]` creates, runs and waits for the final state printing status, reason and rounds, and stops active runs on exit; `kai goal list [--json]`; `kai goal show <id> [--json]`; validation/not-found errors exit 1 and unknown actions exit 2; `--json` is accepted before or after the subcommand.
- **UI:** the Plans panel now has two `role=tablist` tabs ("Plans" for the unchanged TaskGraph DAG, "Persistent goals" for `GoalsTab`) with arrow/Home/End keyboard switching; the header subtitle and refresh action follow the active tab. Goals tab: create form (required goal and done criteria up to 2000 chars, max rounds 1..10, seconds 30..3600, tokens 1000..500000 with default hints) with local validation and raw server errors that keep inputs on create failure, plus Create and Create & start buttons (if creation succeeds but start fails the created goal stays selected with a "Could not start goal" error). List with search over goal/criteria/id/status, status filter over all seven states, cards showing status badge/icon, round/time/token counters, last update and goal error; loading/empty/error+retry states isolated from the plans list. Detail shows goal, status badge, last update, action buttons for the matching status (Start when queued, Pause when running, Resume when paused, Stop when queued/running/paused) with busy/error handling; `completed_unverified` gets a dashed warning badge and an explicit notice that the goal was reported complete without verification evidence and is not confirmed success; done criteria box; three budget meters (rounds, seconds, tokens) with progress bars, percentages and `role=img`; round history cards (round number, success/failure badge, evidence badge, tokens/seconds, approach, failure signature, collapsible output); and approach history. It polls every 2 seconds while any goal is `queued`/`running`/`paused` and the tab is active, stopping on completion, tab switch or unmount. 11 tests in `goals.test.tsx` within 181 Vitest tests across 20 files.
- **Limits:** saved goals cannot be edited or deleted from the UI/API; one runner per goal in the gateway process; pause waits for the in-flight round to finish rather than cancelling it; stop cancels the in-flight round and records no partial round; `completed` strictly requires `evidence_status=verified`, otherwise exhausting rounds/time/tokens yields `completed_unverified`; `failed` is only for unexpected runner-level exceptions; usage may exceed a budget by at most one round; no automatic resume after restart/crash (paused state persists and resumes manually); tokens are provider-reported or 0 if missing and seconds are measured elapsed time; prompts summarize only the last 6 rounds with output truncated at `summary_chars` (default 1000); progress is polled every 2 seconds, not streamed over WebSocket; round child sessions are hidden `subagent` sessions; no interactive approvals, only the current `auto_approve`.
- **Tests and screenshots:** 14 new Python tests (`tests/unit/test_persistent_goals.py` 10: validation/limits/defaults, tables/rounds/progress/persistence across reopen, verified on first round, round exhaustion + approach change + previous-round summary, failure-signature repeat rules, token/second budgets with one-round margin, pause finishes round then resume, stop cancels round and single runner per goal, resume after reopen from persisted paused state, runner exception recorded and budget ends unverified; `tests/integration/test_goals_api.py` 4: auth and validation, verified and unverified runs, pause/resume/stop with a blocking runner, and CLI) and 11 Vitest tests in `apps/web/src/test/goals.test.tsx`. Screenshots `20-goals-{ar,en}.png` are generated by `python scripts/capture_goals_screenshots.py` with clearly demo data.

### SSRF protection for http_request

- **Target validation:** `HttpRequestTool` in `packages/kai-tools/kai_tools/builtin/http_request.py` accepts `http` and `https` only and rejects empty URLs, CR/LF/NUL, and invalid ports. Before any request it rejects local hostnames (`localhost`, `local`, `internal`, and `*.localhost`, `*.local`, `*.internal` after trimming a trailing dot) and any host containing `%` (IPv6 zone), and checks IP literals directly. Other names are resolved through `socket.getaddrinfo` and **every** returned address is checked: any loopback, private (RFC1918), link-local (including `169.254.169.254`), unspecified, multicast, reserved, IPv6 site-local, IPv4-mapped IPv6 or otherwise non-global (`not is_global`) address rejects the request with the uniform error `blocked non-public address`; DNS failure or an empty answer returns `could not resolve host` (fail closed) without leaking details.
- **Redirects and request:** the client uses `follow_redirects=False` and `trust_env=False` (disabling env proxies), and handles 301/302/303/307/308 manually with at most 5 redirects (`too many redirects (max 5)`). Every redirect target is re-validated with the same rules before the next request; 303 or 301/302 on non-GET/HEAD becomes GET with body/JSON dropped, and `Authorization`, `Cookie` and `Proxy-Authorization` headers are stripped when the host changes. Timeout is clamped to 1..30 seconds (default 15), response text is truncated at 15000 characters with a `...[truncated]` marker, and status >= 400 returns a failed result with the HTTP status.
- **Setting and usage:** `http_allow_private` is a new boolean setting defaulting to `false` in `DEFAULT_SETTINGS`, `/api/settings` and `settings.json`; when `true` it explicitly permits private/local addresses and names **after** the `http`/`https`, host and port checks, while all other rules still apply (scheme rejection, max 5 re-validated redirects, cross-host credential stripping, env proxies disabled, truncation). It accepts booleans, `0`/`1`, and the strings `true`/`false`/`yes`/`no`/`on`/`off`; invalid values are ignored and keep the current value, and changes are saved to disk and applied immediately to the live `http_request` tool. **There is no field for this setting in the Settings panel yet**; set it through `PUT /api/settings`, `settings.json`, or `create_default_registry(..., http_allow_private=True)`. The `browser` tool is separate and not covered by this guard.
- **Limits:** DNS is resolved for validation and then `httpx` connects to the hostname, so a DNS-rebinding race between validation and connect is not fully eliminated (resolved IPs are not pinned); `http_allow_private=true` deliberately opens private/local targets and is intended as an explicit API-only opt-in; response content is not inspected; response text is capped at 15000 characters; there is no UI field yet.
- **Tests:** 55 new pytest tests (`tests/unit/test_http_ssrf.py`, `tests/security/test_ssrf_security.py`, `tests/integration/test_http_ssrf_settings.py`) cover public targets, rejected schemes/malformed URLs/local hostnames/non-public address classes, multi-answer/mixed/failed DNS, redirect re-validation/limit/credential stripping/method rewrite, `http_allow_private` while keeping scheme and redirect limits, env-proxy disabling, registry wiring, and accepting/rejecting/saving the value through `/api/settings` with immediate effect. Tree total: 613 pytest passed + 3 skipped, 181 Vitest, 9 E2E.

### Redesigned interface shell

- **Components and layout:** the shell was redesigned to sit closer to the Hermes Desktop visual pattern as an original KAI implementation (no copied code, assets or fonts). `Sidebar.tsx` now renders a slim `nav.icon-rail` **56px** on the leading edge (right in RTL, left in LTR) with a glassy background and hairline border: a 38px `KaiMark` logo, 19px Lucide icons for Chat, History, Plans, Tasks, Skills, Bots, Connections, Memory, Models and Tools, and on the foot Settings, theme toggle and language toggle. Every button has `aria-label`/`title`, `sr-only` text and `aria-current="page"` when active, with a soft accent background and a 2px active marker. Next to it, the `aside.sidebar` conversations panel is **300px** wide: KAI brand title in a system serif stack (`Iowan Old Style`/`Palatino Linotype`/`Georgia` with Arabic fallbacks such as `Noto Naskh Arabic`/`Amiri`/`Times New Roman` through `--kai-font-display`), a quiet subtitle, mono version, a full-width New Chat button, a conversation search field, a Chat History link with count, Pinned and Recent sections with counts, session rows with an active dot and pin/delete actions on hover/focus, and a footer with the Agent Mode toggle (`aria-pressed`), connection dot/text (`role=status`) and brand tag. The conversations panel collapses to width 0 from the topbar button or `Ctrl/Cmd+B` while the icon rail stays visible.
- **Stage and topbar:** `.app-shell` uses a layered CSS-only dark background (`#05070B` with cyan/blue aurora glows, grain and gradients, no images) plus a full light variant via `[data-theme="light"]` variables; `.app-main` is a rounded panel (`22px 22px 16px 16px`) with hairline border, shadow, `backdrop-filter` and an 8px inset. The minimal **48px** transparent topbar shows the current title (0.8rem), the sidebar collapse/menu button and a connection status dot/label; the old duplicate model selector is gone because model/bot selection moved into the composer.
- **Chat and docked composer:** the chat column is max **780px** centered (`chat-inner`); user messages use a translucent bubble (16px/5px corners), assistant replies are plain Markdown text with no avatar, bubble or card, tool cards are inline hairline chips, the evidence list is inline and collapsible, and the welcome screen uses a large serif title (2–2.8rem), an 88px KAI mark and three suggestions. The docked composer is max **720px** wide with 18px corners, hairline border, shadow and an accent gradient hairline (`::after`); its top row holds the bot switcher, model pill and Agent Mode toggle above a hairline, the bottom row holds attach and send/stop, and the export buttons above chat are centered translucent pills.
- **Settings overlay:** Settings is no longer a panel inside the shell but a `.settings-frame` card inside `.settings-overlay` above the stage with a blurred scrim, max width 1180px, 22px corners and deep shadow, plus a circular **X** close button and `Esc` (closing returns to `settingsReturnView`). Inside is a **204px** navigation column with a 1.9rem serif "Settings" title, subtitle, search and the same eight section tabs with icons (no nested boxes), and a **640px** max content column with its own scroll, flat sections separated by hairlines, serif headings (1.95rem first, 1.45rem rest) and pill controls for theme, accent, font size and density with theme preview cards. Behaviour and saving through `/api/settings` are unchanged.
- **Other panels:** restyled through shared CSS only without logic changes: `.panel-inner` max width 1120px, 2rem serif panel titles, translucent hairline cards without heavy shadows, flat inputs and light buttons; Skills, Bots, Connections, Memory, Plans/Goals, MCP, Models, Tasks and system health keep working as before.
- **Mobile and direction:** at ≤900px in CSS the icon rail becomes a fixed **60px** bottom navigation bar (horizontally scrollable icons plus Settings/theme/language), the conversations sidebar becomes a slide-in sheet of `min(310px, 88vw)` with a dim backdrop and X close button, and `.app-main` takes full width/height minus 60px with no rounding; chat, suggestions (single column) and composer go full width. Settings becomes full-screen with an 8px inset, horizontally scrollable tabs and a single column. The sheet auto-closes on navigation/new chat/open session at ≤860px (`MOBILE_QUERY` in `App.tsx`). RTL/LTR mirror through logical properties, there is no horizontal overflow, and both dark and light themes work.
- **Tests, screenshots and limits:** 3 new Vitest tests (in `components.test.tsx`: assistant replies are plain text with no avatar and context sits in the composer top row; icon rail, search, pins, theme, language and Agent Mode toggle; and in `command-palette.test.tsx`: Settings renders as a framed overlay with a close button returning to the previous view) bring the total to **181 Vitest tests across 20 files**, with 9 unchanged E2E tests and a passing build. Screenshots updated for the new shell: `04-skills`, `08-connections`, `09-settings`, `10-command-palette`, `11-bots` and `12-routing` via `scripts/capture_screenshots.py`, and `13-evidence` via `scripts/capture_evidence_screenshots.py`; all other screenshots (01–03, 05–07, 14–20) are from earlier rounds and may show the previous shell. Deliberate limits: the serif display type relies on system-available fonts with Arabic fallbacks and adds no new web font; the background is CSS-only with no images; the overlay is specific to Settings rather than a generic modal for every panel; desktop chat is capped at 780px and composer at 720px; the CSS breakpoint (900px) and JS mobile state (860px) intentionally differ as noted; no API or backend logic changed in this batch.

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
    C --> CH["kai-channels"]
    CH --> TG["kai-telegram"]
    C --> B["kai-bots (profiles, templates, dispatcher)"]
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
│   ├── kai-skills/        # Loader v2, catalog/installer/index, 23 built-in skills
│   ├── kai-agents/        # Subagent delegation
│   ├── kai-scheduler/     # Scheduled and recurring tasks
│   ├── kai-gateway/       # FastAPI REST + WebSocket gateway
│   ├── kai-telegram/      # Native Telegram bridge (long polling)
│   ├── kai-channels/      # Channel layer, connections API service, Telegram lifecycle
│   ├── kai-bots/          # KAI bots: profiles, templates, dispatcher, isolation, sessions
│   └── kai-api/           # Application container + CLI
├── assets/brand/          # Official KAI identity and character assets
├── docs/                  # Architecture, skills/bots/connections guides, development guide, release notes
├── research/              # Reference study and license audit
├── tests/                 # unit / integration / security / e2e
├── scripts/               # Installation, release and UI screenshot helpers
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

Current test result: **613 pytest tests passed + 3 skipped** (the 2 live Ollama tests are skipped automatically unless `KAI_TEST_OLLAMA=1` is set, plus a directory-symlink test skipped on Windows without symlink privilege), **181 Vitest tests across 20 files** (including 20 for the Bots panel, 3 for bot chat, 12 for Connections, 20 for Skills, 10 for Settings, 6 for the command palette, 8 for routing, 7 for evidence, 11 for Memory, 10 for conversation export/import, 10 for Plans, 13 for MCP servers, 11 for Persistent goals, 7 for the API client and 6 for skill deduplication), **9 Playwright E2E tests**, and a passing web build. The original v0.1.0 release snapshot is in [PROJECT_STATUS.md](PROJECT_STATUS.md).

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
- The local skill revocation list matches name/version and source (`repos`/`urls`), refuses a revoked source before download with a security notice, and copies no list or data from any reference project; no bundled deny-list ships.
- The `http_request` tool rejects every non-public target (loopback/private/link-local/reserved and more) and localhost names by default after DNS resolution, and re-validates each redirect up to 5; `http_allow_private` (default `false`) opens private addresses only through the API and has no field in the Settings panel yet.
- Secrets are redacted from stored messages and refused in long-term memory.
- Channel tokens are write-only: never returned by any API or written to logs; an empty Telegram allowlist means the bot answers nobody, and pending requests grant no access until the owner clicks Allow.
- KAI bots are isolated: each bot gets its own skill scope, tools, workspace and sessions; using another bot's session returns 403, escaping `<workspace>/bots/<slug>` is refused, and `always_ask` clears auto-approvals for writes/execution.
- The gateway binds `127.0.0.1` by default; set `KAI_TOKEN` to require a bearer token for LAN use.

Please report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## Roadmap

**Available now (added after the v0.1.0 tag):** the complete Connections & integrations section in app and backend (`packages/kai-channels` + `/api/connections`) with automatic Telegram bridge start/stop inside `kai serve`, pending requests and the Allow action; skills P0 (categories and support folders, automatic index, catalog, safe installer, lock file, scanner, reversible disable, API and CLI, and 18 original skills for 23 total); skills P1 (`skills_list`/`skill_view` agent tools, the deterministic Arabic/English `skill_router`, `skills_auto_route` defaulting to `true`, `skill_loaded`/`skill_candidates` events, and explicit `--skill`/`skill_names` always winning); and KAI bots P2 (`packages/kai-bots`, 6 templates, dispatcher and isolation, REST `/api/bots`, `kai bots` and `kai chat --bot`, `BotsPanel` and `BotSwitcher`), plus task-class model routing (v0.2: deterministic `task_router.py` classifier, `routing_enabled`/`routing_chains`, `route_changed` event, `POST /api/route/preview`, `kai route preview`, Routing tab and routed-to line in chat), evidence before declaring done (`evidence.py`: three statuses, `evidence` event, `done` fields, system-prompt rule, badge and evidence list in `ChatView`), memory v0.2 (reviewed memory with written reasons and mandatory decision reasons, `global`/`project`/`session` scopes, deterministic `build_recall_pack` with `memory_recall_tokens` budget, `POST /api/memories/recall-preview`, panel tabs, admit/refuse dialogs and the "Why wasn't it recalled?" explainer), conversation export and import (`export.py`: Markdown/JSON with schema `kai.session.v1`, system exclusion and `tool_calls` re-sanitising; strict JSON-only import capped at 5 MB and 5000 messages that always creates a new session; export buttons in `ChatView` and Import conversation in Chat History), TaskGraph plans and the Plans panel (`packages/kai-agents`: `TaskGraph` validation with cycle rejection and 1..20 nodes, `PlanStore` in `plans.db`, `TaskGraphRunner` bounded parallel execution with declared dependency outputs only and a `verified` requirement for verification nodes, REST `/api/plans` with run/stop, CLI `kai plan run/list/show`, and the Plans panel with creation, layers and automatic polling), a local stdio MCP client and server management (`mcp.json` capped at 20 servers with hidden env, `McpClient` shell-free JSON-RPC with error redaction, `McpManager` registering `mcp__<server>__<tool>` as `read` only for `readOnlyHint=true` and otherwise `execute`, REST `/api/mcp`, CLI `kai mcp` and the MCP servers section in ToolsPanel; the MCP server for shared memory remains planned), persistent goals (`PersistentGoalRunner` and `goal_runs`/`goal_rounds` in `plans.db`: rounds 1..10, seconds 30..3600, tokens 1000..500000, `completed` only with `verified` evidence else `completed_unverified` on budget exhaustion, `direct`→`stepwise`→`verify-first` after repeated failure signatures, pause/resume/stop and one runner per goal, REST `/api/goals`, CLI `kai goal start/list/show`, and the Persistent goals tab in the Plans panel with rounds, budget meters and approach history; goals cannot be edited or deleted after creation), source-aware skill revocation (`repos`/`urls` selectors, URL normalisation, `github.io` mapping, pre-download/creation/update refusal and security notice) and real-folder discovery deduplication while keeping disabled/revoked rows; SSRF protection for `http_request` (http/https only, local hostnames and every non-public address rejected after DNS resolution, manual redirects up to 5 with re-validation and credential stripping on host change, and `http_allow_private` defaulting to `false` via the API only with no Settings UI field yet), the redesigned interface shell (56px icon rail, 300px conversations panel, CSS dark/light stage with 22px corners, 780px centered chat and 720px docked composer, Settings overlay with X/Esc close, ≤900px bottom 60px nav and sheet; 3 new Vitest tests and refreshed 04/08/09/10/11/12/13 screenshots), and settings/appearance customization (tabbed settings with search, themes, 4 accents, font scale, sidebar density, reduce motion), the `Ctrl/Cmd+K` command palette, shortcuts and Lucide icons inside `IconTile`. Details: [docs/CONNECTIONS.md](docs/CONNECTIONS.md) · [docs/SKILLS.md](docs/SKILLS.md) · [docs/BOTS.md](docs/BOTS.md) · [docs/UI_UX_SPEC.md](docs/UI_UX_SPEC.md).

**Planned:** multi-bot Telegram, group rules and binding KAI bots to channels, the Discord/WhatsApp/Slack/Signal/Email/SMS/Matrix/Microsoft Teams channels (coming, not working yet), and thread mode ([docs/BOTS.md](docs/BOTS.md)); and for `v0.2.0`: containerized execution. See [ROADMAP.md](ROADMAP.md).

## Contributing

Contributions in Arabic and English are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), and [GOVERNANCE.md](GOVERNANCE.md), then pick an item from [ROADMAP.md](ROADMAP.md).

## License

[Apache License 2.0](LICENSE) with a [NOTICE](NOTICE) file. KAI brand assets and character are derived from the official reference image supplied by the project owner.
