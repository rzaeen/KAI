# خطة إعادة بناء تجربة الواجهة الكاملة لـKAI (سطح المكتب + CLI/TUI)

المرجع الوظيفي: دراسة `research/OH_MY_HERMES_UI_STUDY.md` (oh-my-hermes). **ممنوع نسخ أي كود أو نصوص أو ألوان أو أصول أو أيقونات أو أسماء**؛ التنفيذ أصلي بالكامل بهوية KAI: كحلي داكن، سماوي/أزرق، فضي، RTL عربي أولاً مع LTR، Lucide فقط بلا إيموجي. لا commit/دفع من الوكلاء.

## الحالة
- [x] خطة معتمدة ونطاق محدد
- [x] Backend مواضيع البوتات + الحالات الحية + الأرشيف (TESTED — `bot_threads` migration 6، انتقالات running/needs/done/failed/archived، REST + أرشفة/استعادة بلا حذف)
- [x] Backend الغرف متعددة البوتات + الذاكرة المشتركة + mention + revision (TESTED — rooms/members/messages/memory، 409 revision، @mention عبر BotDispatcher، SSE once/stream، حد معدل/طول)
- [x] Backend جلسات الطرفية المحلية/SSH + PTY/بث + شجرة جهاز/مجلد/جلسة (TESTED — pty على POSIX/pipes آمنة على Windows، SSH argv بلا shell، شجرة + WS + input/output، حدود ورفض حقن)
- [x] Backend صفحات الاستخدام والنسخ الاحتياطي والاختصارات (TESTED — `/api/usage/summary`، `/api/backup/preview` قراءة فقط، `/api/commands/shortcuts`)
- [x] واجهة سطح المكتب: مساحة عمل بوتات ← مواضيع بحالات حية وأرشفة/استعادة، خط زمني للأنشطة والموافقات والإيصالات، لوحة تفاصيل 300px (TESTED — `23-workspace-{ar,en}.png`؛ اختبارات Vitest)
- [x] واجهة سطح المكتب: غرف متعددة البوتات (SSE، @mention، ذاكرة مشتركة، revision 409) (TESTED — `24-rooms-{ar,en}.png`)
- [x] واجهة سطح المكتب: لوحة طرفية سفلية بشجرة جهاز ← مجلد ← جلسة مع WebSocket/بديل REST (محلي + SSH) (TESTED — `27-terminal-{ar,en}.png`)
- [x] واجهة سطح المكتب: مبدّل نموذج/تفكير موحّد (TESTED — `UnifiedModelPicker`)
- [x] واجهة سطح المكتب: إعدادات عميقة — الاستخدام والنسخ الاحتياطي (معاينة) والاختصارات واختصار Ctrl/Cmd + backtick للطرفية (TESTED — اختبارات `settings-wave-e` و`settings-deep` و`command-palette`)
- [ ] واجهة سطح المكتب: **معالج أول تشغيل واتصال SSH حقيقي** (خارجي/غير منفّذ: إعداد أولي تفاعلي وواجهة إعداد مفاتيح/خادم SSH؛ الحالي إعداد يدوي عبر `~/.ssh/config` و`settings`)
- [ ] واجهة سطح المكتب: نظام Slots داخلي للتوسعة وأوامر سريعة إضافية (غير منفّذ)
- [x] CLI/TUI: console تشغيل هادئ (TESTED — أوامر `/threads /thread /rooms /room /terminal /tasks`، شاشات snapshot threads/rooms/terminal، شريط حالة ببوت/موضوع/نموذج/سياق/تكلفة/مدة، اختصارات سفلية؛ الحفاظ على الأوامر السابقة)
- [x] اختبارات Python/Vitest/E2E وفحص حي للواجهة + 10 لقطات جديدة + تحديث README/docs (TESTED — 789 pytest + 3 متخطيات، 325 Vitest/40، 9 E2E، فحص Playwright حي على 1440×900 و390×844، 53 صورة؛ `scripts/capture_screenshots.py`)
- [ ] إصدار سطح المكتب الجديد (بناء/توقيع/نشر المتاجر) — يحتاج شهادات وحسابات خارجية
- [x] تدقيق أصلي: تنفيذ Wave E أصلي بالكامل بلا نصوص/ألوان/أصول منسوخة من المرجع

## عقود API المنفذة (تفاصيلها في docs/WORKSPACE_UI.md)
- `GET/POST /api/bots/{id}/threads`، `GET/PATCH/DELETE /api/threads/{id}`، `POST /api/threads/{id}/messages` (الحالات: running/needs/done/failed/archived؛ DELETE = أرشفة)
- `GET/POST /api/rooms`، `GET/PATCH /api/rooms/{id}`، `POST /api/rooms/{id}/messages`، `/members` مع revision، `GET /api/rooms/{id}/stream` (SSE)، `/memory`
- `GET /api/terminals/tree`، `POST /api/terminals`، `GET/DELETE /api/terminals/{id}`، `/input`، `/resize`، `/output`، و`WS /api/terminals/{id}/stream`
- `GET /api/usage/summary` و`GET /api/backup/preview` و`GET /api/commands/shortcuts`

## تنفيذ Phase 1/2 (KAI-Core)
- العقود: `docs/WORKSPACE_UI.md`؛ عقد الذاكرة الذكية/المهارات/الحدوس/Bench (Wave E) في `docs/MEMORY_SKILLS_UPGRADE.md`.
- الحدود المعلنة: PTY حقيقي على POSIX؛ Windows pipes آمنة (`mode=pipes`) لعدم توفر ConPTY في stdlib. SSH يستخدم `~/.ssh/config` وargv بلا shell ويحتاج خادماً ومفاتيح حقيقية. شاشة الطرفية الداخلية في TUI للعرض والفتح عبر API؛ الإدخال الحي عبر WS/API. أوامر TUI الجديدة تحفظ المسودة الحالية عند تبديل الموضوع/الغرفة.

## ما بقي خارجياً أو غير منفّذ
- **معالج أول تشغيل واتصال SSH في الواجهة:** غير منفّذ؛ الإعداد الحالي يدوي (`~/.ssh/config`/`settings`).
- **ConPTY على Windows:** غير متاح في stdlib؛ البديل الآمن الحالي `mode=pipes` موثق ومختبر.
- **SSH حقيقي:** يحتاج خادماً ومفاتيح واختبار قبول حي (الاختبارات الحالية تبني argv/ترفض الحقن وتستخدم محاكاة).
- **نظام Slots الداخلي والأوامر السريعة:** غير منفّذ.
- **إصدار سطح المكتب الجديد:** لا بناء/توقيع/نشر متاجر هنا؛ يحتاج أدوات Tauri وشهادات/حسابات خارجية.
- **الفحص الحي للواجهة:** أُجري على 1440×900 و390×844 بواسطة Playwright، لكنه ليس بديلاً عن جولة قبول بشرية `VERIFIED`.
