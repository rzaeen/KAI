# قائمة تكافؤ KAI مع Hermes (تنفيذ أصلي)

مرجع وظيفي فقط. يُمنع نسخ كود Hermes أو نصوصه أو أصوله أو ألوانه؛ كل بند يُنفَّذ في KAI من الصفر مع اختبارات، ويُعلن غير المدعوم صراحة بدل الادعاء.

الحالات: `NOT_STARTED` · `IN_PROGRESS` · `IMPLEMENTED` · `TESTED` · `VERIFIED`

> خط الأساس عند `HEAD 56f009c`: لا بند `VERIFIED` (لا جولة قبول حية). أُنجزت ورُفعت موجة Wave D (`76120d7` للباكند، `ff3b05f` للوحة المعاينة) مع 778 pytest ناجحاً + 3 متخطيات و273 Vitest في 31 ملفاً و9 E2E؛ لذلك بنود prompt cache planning وturn retry receipts وembedded browser preview tabs أصبحت `TESTED` ضمن الشجرة الملتزمة (وليست `VERIFIED`). اختبارات القنوات والوسائط و`computer_use` بمحاكاة فقط؛ لا صفحة متصفح حية قابلة للتفاعل لكل جلسة (المتاح لقطات محفوظة في لوحة «المعاينة»).

## أ. القنوات والتسليم
- [x] Discord adapter (TESTED — REST send + polling receive, secure config/secrets masked, fake HTTP provider)
- [x] Slack adapter (TESTED — Web API send/test + signed Events webhook, fake HTTP provider)
- [x] WhatsApp adapter (TESTED — Cloud API send/test + verify webhook + HMAC signature, fake HTTP provider)
- [x] Signal adapter (TESTED — signal-cli JSON-RPC subprocess without shell, send/receive, fake RPC)
- [x] Email adapter (TESTED — IMAP receive/SMTP send/test with fake IMAP/SMTP)
- [x] Home Assistant adapter (TESTED — REST test/send/poll states + webhook secret, fake HTTP provider)
- [x] Voice memo transcription in channels (TESTED — Telegram voice/audio/video_note, Discord audio attachments, WhatsApp audio, Email audio attachments; clear error if STT missing/fails; Slack/Signal/HA audio not wired)
- [x] Platform delivery ledger + missed-run handling (TESTED — atomic per-run delivery claims, pending/retrying/delivered/failed ledger, bounded exponential retry/backoff, missed skip policy + grace)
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
- [x] Prompt cache planning (TESTED)
- [x] Rate-limit backoff + automatic model fallback (TESTED — 429/5xx backoff and provider:model fallback chain)
- [x] Key rotation across configured provider keys (TESTED — multi-key rotation on 401/403/429/5xx, last4-only status)
- [x] Turn retry receipts (TESTED)

## د. الوكلاء الفرعيون
- [x] Per-subagent provider/model/limits (TESTED — subagent_profiles provider/model/budgets persisted)
- [x] Auto-resume and effect fence (TESTED — persisted subagent run, fence prevents duplicate side effects, crash recovery)
- [x] Batch trajectory generation + trajectory compression for training (TESTED — JSONL/.jsonl.gz in data_dir/trajectories, redacted)
- [x] Python RPC tool scripts / zero-context-cost turns (TESTED — isolated runner + rpc_tool + standalone `kai rpc`/POST /api/rpc/turn with JSON-RPC tool bridge, read-only default, explicit allow_execute, filtered env/timeout)
- [x] Mid-turn interrupt-and-redirect (TESTED — AgentLoop steer queue consumed between steps; long tool results preserved and redirect applied next step, cancellation responsive during tool wait; TUI /steer; in-flight provider HTTP stream not preempted)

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
- [x] Embedded browser preview tabs per session (TESTED)

## ز. المنصات والتوزيع
- [ ] iOS/Android mobile continuity (NOT_STARTED — requires external mobile client project and Apple/Google store accounts; not buildable in this environment)
- [ ] Linux/macOS desktop packages and guidance (IN_PROGRESS — guidance + build script + CI workflow added in docs/DISTRIBUTION.md and scripts/; actual signed packages need Linux/macOS Tauri toolchain and are not built here)
- [x] Auto-update check/download integration (TESTED — check unchanged + controlled `kai update --install --yes`, asset choice, checksum when present, safe extraction into data_dir/updates, confirmation required)
- [ ] Code signing/notarization guidance (NOT_STARTED — guidance documented in docs/DISTRIBUTION.md; real signing/notarization requires paid certificates, Apple/Windows accounts and external CI secrets)
- [x] Installable PWA with offline guard (TESTED — manifest ar/rtl standalone, 192/512/maskable icons, service worker caches only the static shell and never /api or /ws; no app-store publishing)
- [ ] Full settings import from other tools (IN_PROGRESS — importer copies only allowlisted non-secret settings; secrets are never copied)
- [ ] Official cloud SDKs for Modal/Daytona/Vercel (NOT_STARTED — only safe configurable command-adapter templates exist, no vendor SDK)
- [ ] Live external-service tests for channels/media/providers (NOT_STARTED — channels tested with simulated HTTP/IMAP/SMTP and fake signal-cli; no real accounts/numbers/certificates)
- [x] Plugin SDK with install/enable/disable (TESTED — local folder/.zip safe install, strict manifest/permission checks, enable/disable/uninstall, zip-slip/symlink/malformed rejected, REST + CLI, no auto-exec)
- [x] Importers from OpenClaw/Claude/Codex/Cursor (TESTED — read-only preview, confirm:true apply, safe non-secret settings allowlist, instructions/AGENTS.md with overwrite:true + atomic .bak, no secret copying, dedupe)
- [x] `hermes`-equivalent provider catalog: Nous Portal and many providers (TESTED — GET /api/providers/catalog presets for OpenAI/OpenRouter/DeepSeek/Groq/Mistral/xAI/Together/Fireworks/Nous Portal/Ollama/custom/Anthropic; Nous Portal base_url intentionally configurable; no secrets returned)
- [x] `/insights [--days N]` usage/cost analytics (TESTED — GET /api/insights exact shape + CLI/TUI command)
- [x] Approval leases and DM pairing (TESTED — revocable/wildcard/session leases enforced by PermissionEngine; hashed single-use pairing codes + Telegram /pair)

## قرارات ثابتة
- العربية RTL أولاً، Lucide فقط بلا إيموجي، لا مفاتيح/أسرار في المخرجات.
- لا كسر للبيانات القديمة أو الجلسات أو الإعدادات.
- كل ميزة جديدة: API/CLI حقيقي + اختبارات + رسالة صريحة عند عدم توفر مزود خارجي.
- لا commit/دفع من الوكلاء؛ Kai1 يتحقق ويختبر ثم يرفع.
