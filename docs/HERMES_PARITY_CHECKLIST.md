# قائمة تكافؤ KAI مع Hermes (تنفيذ أصلي)

مرجع وظيفي فقط. يُمنع نسخ كود Hermes أو نصوصه أو أصوله أو ألوانه؛ كل بند يُنفَّذ في KAI من الصفر مع اختبارات، ويُعلن غير المدعوم صراحة بدل الادعاء.

الحالات: `NOT_STARTED` · `IN_PROGRESS` · `IMPLEMENTED` · `TESTED` · `VERIFIED`

## أ. القنوات والتسليم
- [ ] Discord adapter (NOT_STARTED)
- [ ] Slack adapter (NOT_STARTED)
- [ ] WhatsApp adapter (NOT_STARTED)
- [ ] Signal adapter (NOT_STARTED)
- [ ] Email adapter (NOT_STARTED)
- [ ] Home Assistant adapter (NOT_STARTED)
- [ ] Voice memo transcription in channels (NOT_STARTED)
- [ ] Platform delivery ledger + missed-run handling (NOT_STARTED)
- [ ] Natural-language cron creation (NOT_STARTED)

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
- [x] Python RPC tool scripts / zero-context-cost turns (TESTED — isolated Python RPC script runner + JSON-RPC stdio CLI/module; zero-context tool turn not integrated)
- [ ] Mid-turn interrupt-and-redirect (NOT_STARTED)

## هـ. بيئات التشغيل
- [ ] Docker terminal backend (NOT_STARTED)
- [ ] SSH terminal backend (NOT_STARTED)
- [ ] Modal backend adapter (NOT_STARTED)
- [ ] Daytona backend adapter (NOT_STARTED)
- [ ] Vercel Sandbox adapter (NOT_STARTED)
- [ ] Plugin terminal backends (Singularity-style command adapter) (NOT_STARTED)
- [ ] Container/network isolation defaults (NOT_STARTED)

## و. الوسائط والكمبيوتر
- [ ] Image generation tool via OpenAI-compatible endpoint (NOT_STARTED)
- [ ] Text-to-speech tool via OpenAI-compatible endpoint (NOT_STARTED)
- [ ] Speech-to-text tool via OpenAI-compatible endpoint (NOT_STARTED)
- [ ] Computer use tool with approval and hard limits (NOT_STARTED)
- [ ] Cloud browser connector configuration (NOT_STARTED)
- [ ] Embedded browser preview tabs per session (NOT_STARTED)

## ز. المنصات والتوزيع
- [ ] iOS/Android mobile continuity (requires mobile client; honest blocker if not buildable here) (NOT_STARTED)
- [ ] Linux/macOS desktop packages and guidance (NOT_STARTED)
- [ ] Auto-update check/download integration (check only today) (NOT_STARTED)
- [ ] Code signing/notarization guidance (NOT_STARTED)
- [ ] Plugin SDK with install/enable/disable (NOT_STARTED)
- [x] Importers from OpenClaw/Claude/Codex/Cursor (TESTED — read-only preview, confirm:true apply, no secret copying, dedupe)
- [ ] `hermes`-equivalent provider catalog: Nous Portal and many providers (NOT_STARTED)
- [x] `/insights [--days N]` usage/cost analytics (TESTED — GET /api/insights exact shape + CLI/TUI command)
- [x] Approval leases and DM pairing (TESTED — revocable/wildcard/session leases enforced by PermissionEngine; hashed single-use pairing codes + Telegram /pair)

## قرارات ثابتة
- العربية RTL أولاً، Lucide فقط بلا إيموجي، لا مفاتيح/أسرار في المخرجات.
- لا كسر للبيانات القديمة أو الجلسات أو الإعدادات.
- كل ميزة جديدة: API/CLI حقيقي + اختبارات + رسالة صريحة عند عدم توفر مزود خارجي.
- لا commit/دفع من الوكلاء؛ Kai1 يتحقق ويختبر ثم يرفع.
