# قائمة تكافؤ KAI مع Hermes (تنفيذ أصلي)

مرجع وظيفي فقط. يُمنع نسخ كود Hermes أو نصوصه أو أصوله أو ألوانه؛ كل بند يُنفَّذ في KAI من الصفر مع اختبارات، ويُعلن غير المدعوم صراحة بدل الادعاء.

الحالات: `NOT_STARTED` · `IN_PROGRESS` · `IMPLEMENTED` · `TESTED` · `VERIFIED`

## أ. القنوات والتسليم
- [x] Discord adapter (TESTED — REST send + polling receive, secure config/secrets masked, fake HTTP provider)
- [x] Slack adapter (TESTED — Web API send/test + signed Events webhook, fake HTTP provider)
- [x] WhatsApp adapter (TESTED — Cloud API send/test + verify webhook + HMAC signature, fake HTTP provider)
- [x] Signal adapter (TESTED — signal-cli JSON-RPC subprocess without shell, send/receive, fake RPC)
- [x] Email adapter (TESTED — IMAP receive/SMTP send/test with fake IMAP/SMTP)
- [x] Home Assistant adapter (TESTED — REST test/send/poll states + webhook secret, fake HTTP provider)
- [ ] Voice memo transcription in channels (NOT_STARTED)
- [x] Platform delivery ledger + missed-run handling (TESTED — atomic per-run delivery claims, delivered/failed ledger, missed skip policy + grace)
- [x] Natural-language cron creation (TESTED — model JSON parse/validation, preview then explicit confirm, no task before confirm)

## ب. التعلّم والذاكرة
- [x] Autonomous skill creation after complex tasks with approval (TESTED — pending review queue; explicit approval installs; no auto-activation)
- [x] Skill self-improvement during use (TESTED — improvement draft in review queue; active skill untouched until explicit decision)
- [x] Periodic memory nudges (TESTED — persisted interval + memory_nudge event)
- [x] LLM session summarization for cross-session recall (TESTED — opt-in session_summaries setting + searchable summaries)
- [x] Optional Honcho-style user profile provider (TESTED — disabled by default, HTTP client + API status/test, no key leaks)
- [x] Cross-session recall with summaries (TESTED — summary items in recall pack; same-session excluded)

## ج. السياق والموثوقية
- [x] LLM context compression + checkpoints (TESTED — settings, checkpoint persistence, safe trim fallback on failure)
- [ ] Prompt cache planning (NOT_STARTED)
- [x] Rate-limit backoff + automatic model fallback (TESTED — 429/5xx backoff and provider:model fallback chain)
- [x] Key rotation across configured provider keys (TESTED — multi-key rotation on 401/403/429/5xx, last4-only status)
- [ ] Turn retry receipts (NOT_STARTED)

## د. الوكلاء الفرعيون
- [x] Per-subagent provider/model/limits (TESTED — subagent_profiles provider/model/budgets persisted)
- [x] Auto-resume and effect fence (TESTED — persisted subagent run, fence prevents duplicate side effects, crash recovery)
- [x] Batch trajectory generation + trajectory compression for training (TESTED — JSONL/.jsonl.gz in data_dir/trajectories, redacted)
- [x] Python RPC tool scripts / zero-context-cost turns (TESTED — isolated RPC runner/CLI + rpc_tool in registry; standalone zero-context turn mode not added)
- [x] Mid-turn interrupt-and-redirect (TESTED — AgentLoop steer queue consumed between model steps + TUI /steer injection; in-flight HTTP stream not preempted)

## هـ. بيئات التشغيل
- [x] Docker terminal backend (TESTED — argv without host shell, network none/bridge validation, memory/cpu/pids limits)
- [x] SSH terminal backend (TESTED — argv without shell, host/key validation, StrictHostKeyChecking=yes, rejected injection)
- [x] Modal backend adapter (TESTED — configurable command adapter with safe argv substitution)
- [x] Daytona backend adapter (TESTED — configurable command adapter with safe argv substitution)
- [x] Vercel Sandbox adapter (TESTED — configurable command adapter with safe argv substitution)
- [x] Plugin terminal backends (Singularity-style command adapter) (TESTED — sandbox/singularity/plugin command templates, safe argv substitution)
- [x] Container/network isolation defaults (TESTED — Docker network defaults to none, host rejected, memory/cpu/pids limits validated)

## و. الوسائط والكمبيوتر
- [x] Image generation tool via OpenAI-compatible endpoint (TESTED — b64/bytes, saved in data_dir/media, limits, clear missing-config errors, no key leaks)
- [x] Text-to-speech tool via OpenAI-compatible endpoint (TESTED — saved audio under data_dir/media, limits, clear errors)
- [x] Speech-to-text tool via OpenAI-compatible endpoint (TESTED — multipart upload, workspace/allowed_roots confinement, size limit)
- [x] Computer use tool with approval and hard limits (TESTED — disabled default, dangerous permission, blocklists/regions/action/time limits via simulated backend; real Windows desktop backend not exercised in CI)
- [x] Cloud browser connector configuration (TESTED — optional disabled-by-default provider/base_url/API key settings, masked validation; external provider client not implemented)
- [ ] Embedded browser preview tabs per session (NOT_STARTED)

## ز. المنصات والتوزيع
- [ ] iOS/Android mobile continuity (requires mobile client; honest blocker if not buildable here) (NOT_STARTED)
- [ ] Linux/macOS desktop packages and guidance (NOT_STARTED)
- [ ] Auto-update check/download integration (check only today) (NOT_STARTED)
- [ ] Code signing/notarization guidance (NOT_STARTED)
- [ ] Plugin SDK with install/enable/disable (NOT_STARTED)
- [x] Importers from OpenClaw/Claude/Codex/Cursor (TESTED — read-only preview, confirm:true apply, no secret copying, dedupe; memory/skills only, settings/instructions import not added)
- [ ] `hermes`-equivalent provider catalog: Nous Portal and many providers (NOT_STARTED)
- [x] `/insights [--days N]` usage/cost analytics (TESTED — GET /api/insights exact shape + CLI/TUI command)
- [x] Approval leases and DM pairing (TESTED — revocable/wildcard/session leases enforced by PermissionEngine; hashed single-use pairing codes + Telegram /pair)

## قرارات ثابتة
- العربية RTL أولاً، Lucide فقط بلا إيموجي، لا مفاتيح/أسرار في المخرجات.
- لا كسر للبيانات القديمة أو الجلسات أو الإعدادات.
- كل ميزة جديدة: API/CLI حقيقي + اختبارات + رسالة صريحة عند عدم توفر مزود خارجي.
- لا commit/دفع من الوكلاء؛ Kai1 يتحقق ويختبر ثم يرفع.
