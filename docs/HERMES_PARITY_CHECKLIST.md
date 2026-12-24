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
- [ ] Autonomous skill creation after complex tasks with approval (NOT_STARTED)
- [ ] Skill self-improvement during use (NOT_STARTED)
- [ ] Periodic memory nudges (NOT_STARTED)
- [ ] LLM session summarization for cross-session recall (NOT_STARTED)
- [ ] Optional Honcho-style user profile provider (NOT_STARTED)
- [ ] Cross-session recall with summaries (NOT_STARTED)

## ج. السياق والموثوقية
- [ ] LLM context compression + checkpoints (NOT_STARTED)
- [ ] Prompt cache planning (NOT_STARTED)
- [ ] Rate-limit backoff + automatic model fallback (NOT_STARTED)
- [ ] Key rotation across configured provider keys (NOT_STARTED)
- [ ] Turn retry receipts (NOT_STARTED)

## د. الوكلاء الفرعيون
- [ ] Per-subagent provider/model/limits (NOT_STARTED)
- [ ] Auto-resume and effect fence (NOT_STARTED)
- [ ] Batch trajectory generation + trajectory compression for training (NOT_STARTED)
- [ ] Python RPC tool scripts / zero-context-cost turns (NOT_STARTED)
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
- [ ] Importers from OpenClaw/Claude/Codex/Cursor (NOT_STARTED)
- [ ] `hermes`-equivalent provider catalog: Nous Portal and many providers (NOT_STARTED)
- [ ] `/insights [--days N]` usage/cost analytics (NOT_STARTED)
- [ ] Approval leases and DM pairing (NOT_STARTED)

## قرارات ثابتة
- العربية RTL أولاً، Lucide فقط بلا إيموجي، لا مفاتيح/أسرار في المخرجات.
- لا كسر للبيانات القديمة أو الجلسات أو الإعدادات.
- كل ميزة جديدة: API/CLI حقيقي + اختبارات + رسالة صريحة عند عدم توفر مزود خارجي.
- لا commit/دفع من الوكلاء؛ Kai1 يتحقق ويختبر ثم يرفع.
