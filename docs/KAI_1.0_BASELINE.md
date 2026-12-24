# KAI 1.0 — تقرير خط الأساس (المرحلة 0: التدقيق)

> **النطاق:** تدقيق المستودع عند `HEAD f571a92` مع موجة **Wave E** المختبرة آلياً في شجرة العمل (تعديلات Wave E غير ملتزمة في Git وقت إعداد هذا التحديث، وتُلتزم مع التوثيق) مقابل المواصفات المعتمدة في [docs/KAI_1.0_SPEC.md](KAI_1.0_SPEC.md) (26 قسماً).
> **تاريخ التدقيق:** 2026-12-24 (المراجعة الأولى عند `cd0d399`، تحديث الدفعة الثالثة عند `715fad0`، الدفعة الرابعة CLI/TUI عند `189855b`، ثم تحديث موجة تكافؤ Hermes عند `c3d6123` وWave D عند `56f009c`، ثم موجة Wave E (شجرة العمل فوق `f571a92`)).
> **نوع العمل:** تدقيق وتوثيق فقط؛ لم يُعدَّل أي كود منتج ولا اختبار ولا ملف إعداد.
> **القاعدة الحاكمة:** لا يُمنح أي متطلب حالة `VERIFIED` في هذا التقرير؛ لم تُجرَ جولة قبول حية شاملة على الأجهزة والمزودين الخارجيين. الحالة العليا التي يمنحها التدقيق هي `TESTED` (منفّذ ومغطى باختبارات آلية ناجحة) أو `IMPLEMENTED` (منفّذ دون تغطية كافية/قبول).

## 0. الملخص التنفيذي

KAI في شجرة Wave E (فوق `f571a92`) **ليس KAI 1.0**، لكنه خط أساس عامل وقابل للتطوير: 12 حزمة Python، حلقة وكيل حقيقية مع أدوات وصلاحيات وذاكرة FTS5 ومهارات ووكلاء فرعيين ومجدول ومهام DAG وأهداف دائمة وقنوات متعددة (Telegram + Discord/Slack/WhatsApp/Signal/Email/Home Assistant)، وموجة تكافؤ Hermes واسعة تشمل Wave D، وموجة **Wave E**: مساحة عمل بوتات بمواضيع وحالات حية وخط زمني ولوحة تفاصيل، غرف متعددة البوتات مع SSE وذاكرة مشتركة، لوحة طرفية محلية/SSH، مبدّل نموذج/تفكير، صفحات الاستخدام/معاينة النسخ/الاختصارات، ذاكرة ذكية بتطبيع عربي وتضمينات محلية وبحث هجين وحل تعارض بمراجعة وخط نسب وReflect ورسم معرفي وكتل ذاكرة، Curator للمهارات المستخدمة مع إصدارات وrollback، Instincts، وBench محلي مع مقارنة انحدار. الاختبارات الآلية: **789 pytest ناجحاً + 3 متخطيات، 325 Vitest في 40 ملفاً، 9 E2E**، وفحص حي لواجهة Playwright على 1440×900 و390×844؛ الحالة العليا `TESTED` فقط.

الفجوات الكبرى نحو 1.0 واضحة ومصنّفة في هذا التقرير: لا عزل OS شامل افتراضياً ولا Audit Log ولا فرق وكلاء/A2A ولا LSP/Worktrees؛ التطبيقات الجوالة والتوقيع الرقمي وحزم Linux/macOS الموقعة غير منفّذة؛ اختبارات القنوات والوسائط و`computer_use` والمحوّلات بمحاكاة فقط ولا شيء `VERIFIED`؛ الاسترداد يدوي فقط؛ وبعض الإعدادات API فقط. حدود Wave E: Windows يستخدم pipes آمنة بدل ConPTY، SSH الحقيقي يحتاج خادماً ومفاتيح، التضمينات والتعارض الدلالي يحتاجان Ollama مع نموذج embeddings (FTS يعمل دون فشل)، Reflect/الرسم/الكتل/Instincts معطّلة افتراضياً، Curator للمهارات المستخدمة فقط، Bench mock افتراضي، ومعالج أول تشغيل غير منفّذ.

### 0.1 أرقام خط الأساس المؤكدة

| العنصر | القيمة المؤكدة | المصدر/التحقق |
|---|---|---|
| التزام الأساس | `f571a92` + تغييرات Wave E في شجرة العمل | `git log -1` و`git status` وقت التدقيق (Wave E غير ملتزمة بعد) |
| حزم Python | 12 حزمة (`kai-core`, `kai-models`, `kai-memory`, `kai-tools`, `kai-skills`, `kai-agents`, `kai-scheduler`, `kai-gateway`, `kai-telegram`, `kai-channels`, `kai-bots`, `kai-api`) | `packages/*/pyproject.toml` |
| اختبارات Python (غير E2E) | **789 passed, 3 skipped, 9 deselected** (Wave E تضيف 11 اختباراً جديداً؛ الإجمالي منذ 705: 84 اختباراً جديداً) | شُغّل في التدقيق: `python -m pytest -m "not e2e" -o addopts="" -q` |
| المتخطّيات الثلاثة | اختبارا Ollama الحيّان (بدون `KAI_TEST_OLLAMA=1`) + اختبار الروابط الرمزية على ويندوز بدون صلاحية | `tests/integration/test_ollama_live.py`، اختبار symlink في `tests/unit/test_skill_dedup_discovery.py` (كما في الدفعات السابقة) |
| اختبارات الواجهة | **325 passed في 40 ملفاً** (Wave E تضيف 9 ملفات Vitest و52 اختباراً) | شُغّل في التدقيق: `npm --prefix apps/web test -- --run` |
| اختبارات E2E | **9 passed** (لم تتغير) + فحص حي لواجهة Playwright على 1440×900 و390×844 | اختبارات E2E المخططة 9، والفحص الحي أفادت به الدفعة على المقاسين المذكورين |
| الأدوات المدمجة المسجّلة | 16 أداة: 15 في `create_default_registry` (`file_manager`, `terminal`, `python_runner`, `git`, `system_info`, `web_search`, `browser`, `http_request`, `skills_list`, `skill_view`, `generate_image`, `text_to_speech`, `transcribe_audio`, `computer_use`, `rpc_tool`) + `delegate_task` في `AppContainer` | `packages/kai-tools/kai_tools/__init__.py`، `container.py` |
| اختبارات الدفعة الثالثة | 16 اختبار Python جديداً: هجرات 5، استرداد 5، حفظ الأدلة 3، نسخ/استعادة 3 | `tests/unit/test_db_migrations.py`، `tests/unit/test_recovery.py`، `tests/integration/test_evidence_persistence_api.py`، `tests/integration/test_backup_restore_cli.py` |
| اختبارات الدفعة الرابعة (CLI/TUI) | 36 اختبار Python جديداً: عرض CLI 7، نواة TUI 10، تشغيل TUI 6، أوامر CLI متكاملة 7، CLI/TUI snapshots وتشغيل 6 | `tests/unit/test_cli_professional.py`، `tests/unit/test_tui_core.py`، `tests/unit/test_tui_runtime.py`، `tests/integration/test_cli_commands.py`، `tests/integration/test_tui_cli.py` |
| اللقطات | **53 صورة** في `docs/screenshots/`: 12 أُعيد التقاطها (`04-skills`, `08-connections`, `09-settings`, `10-command-palette`, `11-bots`, `12-routing` ar/en) و10 جديدة (`23-workspace`, `24-rooms`, `25-memory-smart`, `26-bench`, `27-terminal` ar/en) | اللقطات القديمة (`01`–`03`، `05`–`07`، `13`–`22` عدا `21`/`22` CLI/TUI القائمتين) لم تُعد؛ لا لقطة خاصة بلوحة «المعاينة» |
| المهارات المدمجة | 23 مهارة أصلية (5 أساسية + 18 في 6 فئات) | `packages/kai-skills/kai_skills/builtin_skills/`، `test_builtin_skills_library.py` |
| قوالب بوتات KAI | 6 قوالب أصلية | `packages/kai-bots/kai_bots/templates.py` |
| القنوات | متاحة: Telegram (متعدد البوتات/مجموعات/مواضيع)، Discord، Slack، WhatsApp، Signal، Email، Home Assistant؛ غير متاحة: SMS، Matrix، Microsoft Teams | `packages/kai-channels`، `docs/CHANNELS.md`؛ اختبارات بمحاكاة HTTP/IMAP/SMTP وsignal-cli وهمي |
| اختبارات موجة التكافؤ وWave D | 73 اختبار Python جديداً (64 لموجات A–C + 9 لـWave D: `test_batch_d_core.py` 6 و`test_batch_d_api.py` 3) + 10 ملفات Vitest جديدة وتوسعات قائمة | `tests/unit/test_batch_a_*.py`, `test_batch_b_core.py`, `test_batch_c_core.py`, `test_batch_d_core.py`, `tests/integration/test_batch_*_api.py`, `tests/security/test_batch_a_pairing_security.py`, `apps/web/src/test/previews-panel.test.tsx` |
| اختبارات Wave E | 11 اختبار Python جديداً (`test_batch_e_workspace.py` 4، `test_batch_e_intelligence.py` 3، `tests/integration/test_batch_e_api.py` 4) + 9 ملفات Vitest جديدة (+52 اختباراً) ترفع الإجمالي إلى 325/40: workspace-threads، rooms-panel، terminal-panel، memory-smart، skills-curator، instincts، bench-panel، settings-deep، settings-wave-e | `tests/` و`apps/web/src/test/` |
| الهجرات | `kai.db` 1..7 (`reliability_learning_tables`, `turn_receipts_previews`, `workspace_threads_rooms`, `memory_intelligence_skills_bench`)، `plans.db` 1..3 (`subagent_runs`)، `scheduler.db`/`tasks.db` 1..4 (`delivery_ledger`, `delivery_retry`) | `packages/kai-memory/kai_memory/store.py`، `packages/kai-agents/kai_agents/store.py`، `packages/kai-scheduler/kai_scheduler/store.py` |
| خوادم MCP | عميل stdio وStreamable HTTP + خادم ذاكرة KAI أصلي عبر stdio | `packages/kai-tools/kai_tools/mcp.py`، `mcp_memory_server.py` |
| الإصدار | `0.1.0` في الحزم والواجهة وTauri | `KAI_VERSION`، `package.json`، `tauri.conf.json` |

### 0.2 منهجية التدقيق وحدوده

- قُرئت المواصفات الـ26 كاملة، ثم جُردت الحزم والملفات ومسارات REST/WS وأوامر CLI وقواعد البيانات ومكوّنات الواجهة والاختبارات.
- الأدلة هي ملفات الكود ونقاط API وأسماء الاختبارات في شجرة العمل عند `f571a92` + Wave E (غير الملتزمة وقت التحرير)، مع تشغيل اختبارات Python (789+3) وVitest (325) وفحص حي لواجهة Playwright على 1440×900 و390×844؛ كل الحالات الجديدة `TESTED` وليست `VERIFIED`.
- لم تُشغَّل اختبارات حية على Ollama أو مزودي السحابة أو قنوات/مزوّدي وسائط حقيقيين أو مُثبّت Windows أو الشبكات المحلية؛ اختبارات القنوات و`computer_use` وModal/Daytona/Vercel بمحاكاة/محوّلات أوامر فقط؛ لذلك لا يوجد `VERIFIED`.
- لم تُشغّل أدوات تدقيق الحزم (`pip-audit`/`npm audit`) في هذا التدقيق؛ تبقى بنداً في قائمة الإصدار.
- أي عنصر غير موجود في المستودع صُنّف `NOT_STARTED` أو `IN_PROGRESS` بحسب وجود أساس جزئي، لا بحسب الخطة المستقبلية.

### 0.3 تحديث الدفعة الثالثة (HEAD 715fad0) وحدوده

التغييرات التي رُصدت أثناء التدقيق الأول كتعديلات غير ملتزمة (الهجرات، النسخ الاحتياطي، حفظ الأدلة، الاسترداد) أصبحت في الالتزام `715fad0` مع 16 اختبار Python جديداً، وأُعيد تقييم البنود ذات الصلة في هذا التقرير وفق الكود والاختبارات المدمجة فقط. **لا يوجد أي متطلب بحالة `VERIFIED`**: الدفعة الثالثة مختبرة آلياً (وحدة + API/CLI) لكنها لم تخضع لقبول حي شامل، ولم تتضمن أي تغيير في الواجهة أو Vitest/E2E أو لقطات جديدة. أبرز ما لم يُختبر/يُنفّذ: استئناف تلقائي حقيقي بعد انقطاع عملية البوابة، هجرة قاعدة بيانات إنتاجية ضخمة، استعادة بينما البوابة تعمل، واجهة لعرض الأدلة المحفوظة/حالة `interrupted`، وتشفير/جدولة النسخ الاحتياطي. أي عمل غير ملتزم لاحق لا يُحتسب حتى يُدمج ويُختبر.

### 0.4 تحديث دفعة CLI/TUI الاحترافية (HEAD 189855b) وحدوده

أضاف الالتزام `189855b` طبقة طرفية كاملة داخل `packages/kai-api` فقط: عرض CLI بهوية KAI ومساعدة ثنائية اللغة ومجموعات (`cli_ui.py`)، أوامر جديدة (`cli_commands.py`: `status`, `setup`, `tools`, `memory`, `config`, `completion`, `tasks`, `schedule`, `connections`, `gateway`, `logs`, `update`)، إكمال صدفة (`cli_completion.py`)، ونواة/عرض/تشغيل TUI (`tui_core.py`, `tui_render.py`, `tui_app.py`) مع `rich>=13.0`. 36 اختبار Python جديداً (7+10+6+7+6) تغطي المنطق والـsnapshots والأوامر وتشغيل TUI وربط الاختصارات، ولا تغطي حلقة TTY التفاعلية الكاملة آلياً. **لم يتغير أي ملف في `apps/`** (Web/Desktop) وبقيت 196 Vitest/21 و9 E2E كما هي؛ أُضيفت 8 لقطات طرفية (`21-cli-*.png` و`22-tui-*.png`). لا يُمنح أي بند `VERIFIED` لأن الاختبار حكمي/آلي ومحاكاة طرفية وليس قبولاً بشرياً على TTY حقيقي. الحدود المعلنة: `/steer` توجيه للدور التالي فقط (لا حقن أثناء التشغيل)؛ `/compress` تقليم آمن صريح مع ملخص محفوظ؛ `/update` فحص فقط بلا تثبيت؛ `/reasoning` `/fast` `/voice` `/kanban` غير مدعومة؛ `/diff` `/snapshot` `/rollback` تحتاج مستودع Git وتأكيداً؛ `kai tui` بلا TTY يعرض لقطة نصية؛ `KAI_NO_TUI`/`TERM=dumb` يعطّلان التفاعل.

### 0.5 تحديث موجة تكافؤ Hermes وWave D (HEAD 56f009c) وحدوده

أضافت موجات التكافؤ `6d3aa01` (نواة Wave A)، `6884c5e` (قنوات/وسائط/طرفية/Cron)، `53a4757` (صوت/إضافات/مستورد/RPC/كتالوج/تحديث/توزيع)، `93d5132` (استيراد/تحليلات/إضافات UI)، `91ebfcb` (مفاتيح/تعلّم/وصول/قنوات/وسائط UI)، `c3d6123` (PWA وربط Wave C)، ثم Wave D `76120d7` (تخطيط prompt cache، إيصالات إعادة المحاولة/effect fence، لقطات المتصفح/الحاسوب) و`ff3b05f` (لوحة `PreviewsPanel`) قدرات واسعة موثقة بنداً بنداً في `docs/HERMES_PARITY_CHECKLIST.md` و`docs/CHANNELS.md` و`docs/DISTRIBUTION.md`. أُضيف 73 اختبار Python (إجمالي 778+3) وارتفعت Vitest إلى 273 في 31 ملفاً مع بقاء 9 E2E؛ كل الحالات الجديدة `TESTED` وليست `VERIFIED`، والتوثيق/اللقطات في `56f009c`.

**ما أُنجز واختُبر آلياً (TESTED):** كتالوج المزودين (12 إعداداً) وإضافة/حذف المزودين والمفاتيح المتعددة وتدويرها وحالة المزودين (`/api/providers/*`)، التراجع التلقائي بين النماذج (`model_fallback`)، ضغط السياق ونقاط الاسترجاع (`context_checkpoints`)، **تخطيط cache المطالبات** (`prompt_cache=true`؛ `prompt_cache.py` وبصمة SHA-256 للبادئة وحدث `cache_plan`، `cache_control` لـAnthropic و`prompt_cache_key` اختياري لمزوّدي OpenAI المتوافقين)، ملفات الوكلاء الفرعيين (`subagent_profiles`) واستئنافهم التلقائي مع `EffectFence` ومسارات JSONL/GZ، سكربتات RPC المعزولة (`kai rpc`/`POST /api/rpc/turn`)، **إيصالات إعادة المحاولة** (`turn_receipts` في هجرة `kai.db` 5، `POST /api/sessions/{id}/retry`، `GET /api/sessions/{id}/receipts`، `kai retry`، TUI `/retry` مع إعادة استخدام نتيجة الأداة الناجحة بلا تكرار الأثر)، حلقة التعلّم (مسودات `skill_drafts` ومراجعة الذاكرة والتنبيهات وملخصات الجلسات الاختيارية ومزوّد ملف المستخدم المعطّل افتراضياً و`/api/learning/*`)، الإضافات المحلية الآمنة (`kai.plugin.v1` و`kai plugins`)، مستوردو OpenClaw/Claude/Codex/Cursor بمعاينة وتأكيد، `GET /api/insights` و`kai insights`، عقود الموافقة (`/api/approval-leases`) والاقتران أحادي الاستخدام المجزأ (`/api/pairing` و`/pair`)، قنوات Discord/Slack/WhatsApp/Signal/Email/Home Assistant عبر `/api/channels/{id}` (بمحاكاة HTTP/IMAP/SMTP وsignal-cli وهمي) مع نسخ الرسائل الصوتية في أربع قنوات، سجل تسليم Cron مع إعادة المحاولة/التراجع وسياسة missed-run، الجدولة بلغة طبيعية بمعاينة وتأكيد، أدوات الصورة/النطق/التفريغ عبر `/api/media/*`، **معاينات المتصفح/الكمبيوتر لكل جلسة** (`browser_screenshots=true`، لقطة PNG بعد open/click/action screenshot، حد 50/جلسة في `data_dir/media`، `GET /api/sessions/{id}/previews`، `GET /api/media/files/{name}` بمصادقة ورفض traversal/الروابط الرمزية و`nosniff`، ولوحة `previews` «المعاينة»)، `computer_use` الاختيارية الخطرة المعطّلة افتراضياً، `cloud_browser` كإعداد فقط، `terminal_backend` (local/Docker/SSH/Modal/Daytona/Vercel/Plugin) بلا shell مضيف، توجيه وسط الدور، `kai update --install --yes` (تحقق checksum واستخراج آمن إلى `data_dir/updates` دون استبدال التثبيت الجاري)، سكربت/سير عمل Linux/macOS (غير موقّعَين)، وPWA قابلة للتثبيت مع حراسة عدم اتصال (بلا نشر متاجر). واجهة الويب أضافت لوحات/عروض `previews`, `insights`, `plugins`, `learning`, `access`, `media`, ومعالج الاستيراد وكتالوج المزودين وإعدادات المفاتيح وبطاقات القنوات وPWA.

**حدوده وما زال خارجياً/غير منفّذ:** نشر تطبيقات iOS/Android، التوقيع الرقمي/التصديق الحقيقي، حزم Linux/macOS موقعة مبنية فعلياً، اختبار حي للقنوات/مزوّدي الوسائط على حسابات حقيقية، SDK سحابي رسمي لـModal/Daytona/Vercel، عميل `cloud_browser` الفعلي، متجر إضافات عام، استيراد إعدادات كامل (قائمة سماح فقط)، اختبار `computer_use` على سطح مكتب حقيقي، قنوات SMS/Matrix/Teams ووضع الخيوط، وصفحة متصفح حية قابلة للتفاعل لكل جلسة (المعاينات لقطات محفوظة وليست بثاً حياً). لا جديد في اللقطات: 12 صورة معاد التقاطها فقط (`04/08/09/10/11/12` ar/en)، ولا صور جديدة للوحة «المعاينة» أو غيرها.

### 0.6 تحديث موجة Wave E (شجرة العمل فوق f571a92) وحدوده

أضافت موجة **Wave E** (مساحة العمل + الذكاء) قدرات جديدة فوق `f571a92`، موثقة بعقود `docs/WORKSPACE_UI.md` و`docs/MEMORY_SKILLS_UPGRADE.md` وخطة `docs/KAI_WORKSPACE_UI_PLAN.md`، ومغطاة آلياً حتى **789 pytest + 3 متخطيات، 325 Vitest/40، 9 E2E** وفحص حي لواجهة Playwright على 1440×900 و390×844، مع 10 لقطات جديدة (23–27 ar/en) ضمن 53 صورة. الحالة `TESTED` فقط ولا شيء `VERIFIED`؛ تعديلات Wave E وكودها واختباراتها غير ملتزمة في Git وقت إعداد هذا التحديث وتُلتزم مع التوثيق.

**مساحة العمل (TESTED):** مواضيع البوتات بحالات `running/needs/done/failed/archived` وأرشفة/استعادة بلا حذف (`bot_threads`، هجرة `kai.db` 6)، خط زمني للأنشطة والموافقات والإيصالات، لوحة تفاصيل 300px؛ غرف متعددة البوتات بأعضاء وذاكرة مشتركة و@bot عبر `BotDispatcher` وبث SSE و`revision` 409؛ لوحة طرفية سفلية بشجرة جهاز ← مجلد ← جلسة عبر WebSocket وبديل REST (محلي/SSH عبر `~/.ssh/config` بلا shell، حد 8 جلسات، مهلة 3600ث/خمول 1800ث)؛ مبدّل نموذج/تفكير موحّد؛ صفحات الاستخدام (`/api/usage/summary`) ومعاينة النسخ الاحتياطي للقراءة فقط (`/api/backup/preview`) والاختصارات (`/api/commands/shortcuts`)؛ اختصار Ctrl/Cmd + backtick للطرفية؛ TUI بأوامر `/threads /thread /rooms /room /terminal /tasks` وشاشات snapshot جديدة.

**الذاكرة الذكية وتعلّم المهارات (TESTED):** تطبيع عربي (`kai_memory/arabic.py`) وبحث FTS rebuilt؛ تضمينات محلية عبر Ollama (`embeddings.py`) مع backfill وfallback إلى FTS دون فشل؛ بحث هجين مع `score`/`match_type`/`scores`؛ منع تكرار وحل تعارض `supersede/merge` بمراجعة وخط نسب؛ Reflect للمقترحات فقط؛ رسم معرفة زمني (`valid_from/valid_to`)؛ كتل ذاكرة؛ Curator يحسّن مهارات المستخدم فقط بفروق محدودة واعتماد صريح مع `skill_versions` وrollback ويرفض المدمجة؛ Instincts بحالات pending/active/rejected وحقن محدود بالسقف والمطابقة؛ Bench محلي mock افتراضي أو live مع مقارنة انحدار؛ الهجرات `kai.db` 6 (`workspace_threads_rooms`) و7 (`memory_intelligence_skills_bench`)؛ CLI: `kai memory reflect/backfill` و`kai skills improve` و`kai instincts list|review` و`kai bench`؛ APIs للمواضيع/الغرف/الطرفيات/التضمينات/التعارضات/Reflect/الرسم/الكتل/تحسين المهارات/إصداراتها/الحدوس/Bench/الاستخدام/معاينة النسخ/الاختصارات.

**الحدود المعلنة:** Windows يستخدم pipes آمنة (`mode=pipes`) بدل ConPTY؛ SSH الحقيقي يحتاج خادماً ومفاتيح؛ الإدخال الحي لطرفية TUI عبر API/WS؛ embeddings والتعارض الدلالي يحتاجان Ollama مع نموذج embeddings (غير مثبت هنا؛ FTS يعمل دون فشل)؛ `memory_reflect_enabled`/`memory_graph_enabled`/`memory_blocks_enabled`/`instincts_enabled` معطّلة افتراضياً؛ Curator للمهارات المستخدمة فقط ويرفض المدمجة؛ Bench mock افتراضي بلا إنترنت؛ معالج أول تشغيل واتصال SSH في الواجهة غير منفّذ؛ لا نشر متاجر/توقيع. اللقطات الجديدة (10) والتقاط 12 صورة محدّثة فقط عبر `scripts/capture_screenshots.py` على خادم تجريبي ببيانات وهمية.

## 1. تعريف حالات الإثبات الرسمية

| الحالة | المعنى في هذا التقرير | شرط الإسناد |
|---|---|---|
| `NOT_STARTED` | لا يوجد تنفيذ فعلي للمتطلب | لا ملفات/نقاط/اختبارات تنفذ الجوهر |
| `IN_PROGRESS` | تنفيذ جزئي أو أساس موجود دون استكمال المتطلب | يوجد كود عامل لبعض الجوانب فقط، أو واجهة/قدرة ناقصة جوهرياً |
| `BLOCKED` | التنفيذ متوقف بسبب اعتماد خارجي/قرار/عائق تقني | لا توجد بنود تستوفي هذا الوصف في خط الأساس الحالي |
| `IMPLEMENTED` | الكود موجود ومربوط بالمنتج لكن بلا تغطية اختبارية كافية أو قبول | يُستخدم بحذر حيث لا تثبت الاختبارات الجانب كاملاً |
| `TESTED` | منفّذ ومغطى باختبارات آلية ناجحة في هذا التدقيق | اختبارات وحدة/تكامل/واجهة/أمن/E2E ذات صلة مباشرة |
| `VERIFIED` | تحقق قبول حي مستقل من طرف التدقيق | **لم يُمنح لأي متطلب في هذه المرحلة** |

## 2. حصر أقسام المواصفات الـ26

| # | قسم المواصفات | المجال | الحالة | أبرز الأدلة | أبرز فجوة |
|---|---|---|---|---|---|
| 1 | الرؤية والهدف | المنتج | `IN_PROGRESS` | README، المعمارية، الوكلاء والأدوات والذاكرة والقنوات المتوفرة | ليست منصة 1.0 بعد؛ عدة مجالات أساسية غائبة |
| 2 | القواعد غير القابلة للتفاوض | الحكم | `IN_PROGRESS` | ترخيص Apache-2.0، بحث مستقل، صلاحيات، اختبارات أمن | لا سجل تدقيق دائم لكل العمليات؛ بعض الإعدادات بلا واجهة |
| 3 | البنية الأساسية والـCore | النواة | `IN_PROGRESS` | AgentLoop، الأدوات، السياق، الميزانية، TaskGraph، Evidence محفوظ، استرداد يدوي | لا EventBus/StateManager/RunManager موحّد؛ الاسترداد يدوي بلا استئناف تلقائي |
| 4 | نظام النماذج | النماذج | `IN_PROGRESS` | Ollama/OpenAI-compatible/Anthropic، مخزن مزودين، كتالوج 12 إعداداً وإضافة/حذف مزودين ومفاتيح متعددة وتدويرها وحالة المزودين، `model_fallback` تلقائي (≤5)، ضغط السياق ونقاط الاسترجاع، تخطيط cache المطالبات (`prompt_cache`، `cache_control` لـAnthropic و`prompt_cache_key` اختياري) | لا مزوّدو Gemini/HF/llama.cpp بمحوّلات مخصصة ولا مؤشرات قدرات؛ تخطيط cache إرشادي لا يضمن إصابة cache |
| 5 | نظام الأدوات | الأدوات | `IN_PROGRESS` | 16 أداة مدمجة تشمل `skills_list`/`skill_view` و`rpc_tool` والوسائط (صورة/TTS/STT) و`computer_use` الاختيارية؛ MCP؛ صلاحيات؛ SSRF؛ بيئات طرفية Docker/SSH/محوّلات؛ لقطات المتصفح/الكمبيوتر تُسجَّل كمعاينات لكل جلسة | لا أدوات بيانات/LSP/تحليل مشاريع متخصصة؛ لا output schema ولا حدود موارد لكل أداة؛ لا رفع/تنزيل عبر المتصفح |
| 6 | نظام الذاكرة | الذاكرة | `IN_PROGRESS` | SQLite+FTS5 مع تطبيع عربي، مراجعة ونطاقات وrecall بميزانية، حلقة تعلّم (مسودات/تنبيهات/ملخصات اختيارية/مزوّد ملف مستخدم اختياري)، **تضمينات محلية عبر Ollama وبحث هجين بشرح درجات وfallback FTS**، منع تكرار وحل تعارض supersede/merge بمراجعة وخط نسب، Reflect للمقترحات فقط، رسم معرفة زمني وكتل ذاكرة، عقود موافقة، تصدير محادثات | لا ذاكرة متجهة سحابية/reranker متقدم؛ لا تصدير/استيراد للذكريات؛ TTL/ثقة/كشف تعارض دلالي بلا نموذج embeddings يحتاج Ollama؛ Reflect/الرسم/الكتل معطّلة افتراضياً |
| 7 | نظام المهارات | المهارات | `IN_PROGRESS` | 23 مهارة، SKILL.md، مثبّت آمن، فاحص، سحب، توجيه تلقائي، مسودات إنشاء/تحسين بمراجعة + **Curator يحسّن مهارات المستخدم فقط بفروق محدودة واعتماد و`skill_versions`/rollback**، Instincts | لا سجل إصدارات للمهارات المدمجة/المثبتة خارج Curator؛ لا تقييم/اختبار تلقائي كامل للمهارة؛ لا Hub مجتمعي |
| 8 | نظام الوكلاء | الوكلاء | `IN_PROGRESS` | بوتات KAI، TaskGraph، عزل، `subagent_profiles`، استئناف تلقائي مع `EffectFence`، مسارات JSONL/GZ، سكربتات RPC، **غرف متعددة البوتات مع @bot وذاكرة مشتركة وSSE وthreads** | لا فرق وكلاء ولا مراسلة A2A حرة/لوحة مهام مشتركة ولا أنواع وكلاء متعددة مدمجة |
| 9 | المهام والأتمتة | المهام | `IN_PROGRESS` | مجدول SQLite once/interval/cron/webhook، pause/resume، إشعارات WS، استرداد `next_run` وinterrupted، سجل تسليم `deliveries` بإعادة محاولة/backoff وسياسة missed-run، جدولة بلغة طبيعية بمعاينة وتأكيد، هدف وسط الدور | لا أولويات/موارد ولا إشعارات خارجية/مكتب ولا خدمة نظام؛ التنفيذ داخل عملية البوابة |
| 10 | الأهداف | الأهداف | `IN_PROGRESS` | أهداف دائمة، جولات، ميزانيات، تبديل أسلوب، pause/resume/stop، استرداد interrupted واستئناف من الجولة التالية | لا تقسيم مراحل مرتبط بخطط، لا تعديل أولويات، لا تقارير دورية، لا استئناف تلقائي، والواجهة لا تعرض interrupted |
| 11 | القنوات والاتصالات | القنوات | `IN_PROGRESS` | Telegram (متعدد البوتات/مجموعات/مواضيع) + Discord/Slack/WhatsApp/Signal/Email/Home Assistant عبر `/api/channels` بأسرار كتابة فقط وويب هوك موقّع/تحقق؛ اقتران مجزأ و`/pair`؛ نسخ رسائل صوتية في 4 قنوات؛ اختبارات بمحاكاة | SMS/Matrix/Teams ووضع الخيوط غير منفّذة؛ لا اختبار حي بحسابات حقيقية ولا سياق موحد عبر القنوات ولا تحكم عن بعد كامل |
| 12 | MCP والإضافات | التكامل | `IN_PROGRESS` | عميل stdio/HTTP، خادم ذاكرة MCP، حد أذونات، SDK إضافات محلي (`kai.plugin.v1`) بتركيب آمن وتمكين/تعطيل/إزالة و`kai plugins`، مستوردون بمعاينة/تأكيد | لا WebSocket/GET SSE/session DELETE ولا موارد/مطالبات/OAuth؛ لا تنفيذ/عزل كود إضافات ولا سوق عام |
| 13 | بيئة التنفيذ والعزل | العزل | `IN_PROGRESS` | Local سجن ملفات/حدود؛ خلفيات `terminal_backend` local/Docker/SSH/محوّلات (Modal/Daytona/Vercel/Plugin) بلا shell مضيف مع تحقق شبكة/حدود Docker؛ اختبارات argv/تحقق ومحاكاة | Docker/SSH/المحوّلات ليست عزل OS شاملاً ولا مختبرة على بنيات خارجية حقيقية في CI؛ لا اختيار بيئة لكل مشروع |
| 14 | المتصفح والتحكم بالحاسوب | التفاعل | `IN_PROGRESS` | أداة Playwright (open/text/click/type/close) مع لقطات PNG تلقائية بعد open/click/action screenshot (`browser_screenshots`)، أداة `computer_use` اختيارية خطرة معطّلة افتراضياً مع تسجيل لقطاتها، `cloud_browser` إعداد فقط، معاينات لكل جلسة (`/api/sessions/{id}/previews`، `/api/media/files/{name}`، لوحة «المعاينة») | صفحة متصفح عالمية واحدة بلا تبويبات/نوافذ/تسجيل دخول/تنزيل/رفع؛ المعاينات لقطات محفوظة لا بث حي متفاعل؛ لا اختبار سطح مكتب حقيقي في CI |
| 15 | الصوت والوسائط | الوسائط | `IN_PROGRESS` | أدوات `generate_image` و`text_to_speech` و`transcribe_audio` عبر مزوّد متوافق مع OpenAI (`/api/media/*`) وحفظ في `data_dir/media`؛ نسخ رسائل صوتية تلقائي في Telegram/Discord/WhatsApp/Email عند ضبط STT؛ لوحة وسائط | لا تحليل صور/PDF/فيديو متعدد الوسائط ولا مكالمات صوتية/VAD/مقاطعة ولا مزوّد صوت محلي مضمّن |
| 16 | واجهة KAI Desktop | الواجهة | `IN_PROGRESS` | React/TS، 20 عرضاً تشمل `rooms`/`bench`/`previews` و`insights`/`plugins`/`learning`/`access`/`media`، مساحة عمل بوتات بمواضيع وخط زمني وتفاصيل، لوحة طرفية سفلية، مبدّل نموذج/تفكير، إعدادات عميقة (استخدام/معاينة نسخ/اختصارات)، PWA، 325 Vitest/40 | 6 صفحات نظام NOT_STARTED و6 جزئية؛ لا معالج أول تشغيل/إعداد SSH؛ لا صوت؛ لا نشر متاجر؛ لا لقطات UI للوحة المعاينة |
| 17 | إدارة المشاريع وبيئة المطور | المشاريع | `IN_PROGRESS` | مساحة عمل واحدة، file_manager/terminal/git، نطاق project للذاكرة | لا كيان Projects، لا worktrees/LSP/محرر/عارض diff/preview/test/build runner |
| 18 | الأمان والخصوصية | الأمان | `IN_PROGRESS` | صلاحيات 4 مستويات، موافقات، hard-deny، SSRF، عزل بوتات، تنقية أسرار، نسخ/استعادة CLI، عقود موافقة للكتابة/التنفيذ قابلة للإبطال الفوري، اقتران مجزأ أحادي الاستخدام، أمن تركيب الإضافات (zip-slip/symlink/حدود)، أسرار قنوات كتابة فقط مع تشفير HMAC اختياري عبر `KAI_CHANNEL_KEY`، `computer_use` معطّلة افتراضياً | لا سجل تدقيق دائم/API، لا خزنة تشفير نظام، لا حد معدل عام REST/WS، لا سياسة أدوار، ملفات القنوات/المزودين نصية 0600 |
| 19 | المراقبة والإحصائيات | المراقبة | `IN_PROGRESS` | `/api/system`، ذاكرة/أدوات/مهارات/بوتات، توكنات وتكلفة، `GET /api/insights` وتحليلات 7/30/90 يوماً ولوحة Insights و`kai insights`، جدول `tool_usage` | لا CPU%/GPU/VRAM/Network ولا وكلاء نشطون/زمن استجابة ولا سجل تدقيق/معدل أخطاء تفصيلي |
| 20 | التثبيت والتحديث والتوزيع | التوزيع | `IN_PROGRESS` | NSIS Windows، install.ps1/sh، doctor، نسخة 0.1.0، هجرات مرقمة ونسخ/استعادة CLI، `kai update --check` و`--install --yes` (checksum واستخراج آمن إلى `updates/<version>` دون استبدال)، PWA، سكربت وسير عمل Linux/macOS غير موقّعَين | لا حزم Linux/macOS مبنية/موقعة ولا توقيع/تصديق حقيقي ولا تطبيقات جوال ولا portable/USB ولا API/UI/تشفير للنسخ؛ لا rollback تلقائي للتحديث |
| 21 | واجهة CLI | CLI | `IN_PROGRESS` | CLI احترافي وTUI: `kai --help` مجمّع وأوامر `insights`/`plugins`/`rpc`/`retry`/`update --install --yes` + `bench`/`instincts`/`skills improve`/`memory reflect/backfill`؛ TUI بأوامر `/threads /thread /rooms /room /terminal /tasks` وشاشات snapshot؛ حلقة TTY غير مختبرة آلياً | بعض أوامر TUI تعلن عدم الدعم؛ `/update` داخل TUI فحص فقط؛ الإدخال الحي لطرفية TUI عبر API/WS |
| 22 | واجهات API | API | `IN_PROGRESS` | REST + WS، auth اختياري، OpenAPI تلقائي، مسارات المزودين/القنوات/الوسائط/التعلّم/الإضافات/الاستيراد/التحليلات/العقود/الاقتران/RPC/الجدولة/التسليم/الوكلاء والمواضيع والغرف والطرفيات وWS/SSE، الذاكرة الذكية (embeddings/conflicts/reflect/graph/blocks)، تحسين المهارات/إصداراتها، Instincts، Bench، الاستخدام، معاينة النسخ، الاختصارات | لا Agent API مستقل ولا Audit API ولا اختبار عقد/OpenAPI شامل ولا أدوار متعددة؛ `docs` غير محمي عند التفعيل |
| 23 | الاختبارات وضمان الجودة | QA | `IN_PROGRESS` | 789+3 Python (منها 11 لـWave E)، 325 Vitest/40، 9 E2E، فحص حي لواجهة Playwright على 1440×900 و390×844، أمن/هجرات/استرداد/فشل مزود/محاكاة قنوات ووسائط/إضافات/اقتران/إيصالات/معاينات/Workspace/الذكاء/Curator/Instincts/Bench، 53 لقطة | لا اختبارات أداء/حمل ولا سيناريو مشروع كامل ولا اختبارات حية لحسابات القنوات/الوسائط ولا PTY لـTUI ولا اختبار حي لـSSH حقيقي |
| 24 | مراحل التنفيذ والإصدارات | الخطة | `IN_PROGRESS` | المرحلة 0 محدّثة عند Wave E، وتقدم في المراحل 1–6 و8–9 (موثّق في §5) | المراحل 1–9 غير مكتملة؛ لا شيء `VERIFIED` |
| 25 | نظام إثبات الإنجاز | الحكم | `IN_PROGRESS` | جداول تدقيق هذه الوثيقة + Evidence Ledger للتشغيل | لا بطاقات تنفيذ بمعرّفات Feature ID وحقول 11 موحّدة ولا سجل حالات آلي |
| 26 | معايير نجاح KAI 1.0 | القبول | `IN_PROGRESS` | اختبارات أساسية ناجحة (789+3/325/9) وفحص حي للواجهة، واجهة عربية، PWA، قنوات متعددة بمحاكاة، مساحة عمل وذاكرة ذكية/Curator/Bench | معايير القبول الحي والتوقيع الرقمي والاسترداد التلقائي والأطراف الخارجية والوكلاء/المشاريع غير مكتملة |

## 3. التدقيق التفصيلي حسب المجال

### 3.0 الرؤية والقواعد غير القابلة للتفاوض (§1، §2)

| المتطلب | الحالة | الدليل | الفجوة/الملاحظة |
|---|---|---|---|
| المستودع الحالي أساس التطوير وليس مشروعاً جديداً | `IN_PROGRESS` | 12 حزمة قائمة، توثيق يبني على v0.1.0 | المرحلة 0 تحفظ الحالة؛ التغييرات الجديدة تُبنى فوق `packages/` و`apps/` |
| منع حذف/إعادة كتابة وحدات عاملة دون مبرر | `IN_PROGRESS` | لا حذف وحدات في خط الأساس؛ تغطية اختبارات واسعة | لا سياسة آلية لتتبع التغييرات الحاصلة في الوحدات |
| منع نسخ كود/علامة/نصوص/أصول Hermes | `IMPLEMENTED` | `LICENSE` Apache-2.0، `research/LICENSE_AND_DEPENDENCY_AUDIT.md`، اختبارات عدم وجود آثار Hermes في تلغرام/السحب | يحتاج تدقيق امتثال دوري مستقل قبل الإصدار |
| كل وظيفة حقيقية ومتصلة بالـBackend؛ لا أزرار/صفحات وهمية | `TESTED` | الصفحات الحالية مربوطة بـAPI؛ القنوات القادمة بطاقات معطّلة فقط والـAPI يرفضها 400؛ اختبارات E2E للواجهة | الصفحات المفقودة من المواصفات غير مُنشأة أصلاً (وهذا مطابق لقاعدة عدم إنشاء صفحة بلا خدمة) |
| لا إعلان اكتمال دون اختبار قبول | `IN_PROGRESS` | اختبارات آلية شاملة + هذا التقرير | لا حالة قبول `VERIFIED` ولا جولة قبول حية موثقة لكل ميزة |
| جميع العمليات المهمة قابلة للتسجيل والتدقيق | `IN_PROGRESS` | `PermissionEngine.audit` بالذاكرة، رسائل/أحداث الأدوات والجداول، `last_error` | لا سجل تدقيق دائم أو API/UI له؛ بعض العمليات (إعدادات، مزودون، قنوات) بلا audit موحد |
| يعمل دون اشتراك مدفوع محلياً مع توضيح الخارجي | `IMPLEMENTED` | Ollama بلا مفتاح، واجهة محلية، مزودات سحابية اختيارية | التثبيت يحتاج إنترنت لجلب الحزم؛ اختبار Ollama الحي متخطّى افتراضياً |
| عدم نقل ملفات/تغيير بيئة المستخدم دون موافقته | `IMPLEMENTED` | كل بيانات التشغيل في `data_dir`/`workspace` قابلين للتجاوز؛ لا تثبيت نهائي تلقائي | سكربتات التثبيت تنشئ `.venv` وتثبّت حزماً محلياً عند تشغيلها يدوياً |
| كل ميزة قابلة للتعطيل والإعداد | `IN_PROGRESS` | `settings.json` وتبويبات الإعدادات، إعدادات أدوات/قنوات/مهارات | بعض الإعدادات API فقط (`http_allow_private`, `model_prices`)، بعض القدرات غير قابلة للتعطيل من UI |
| التوافق مع بيانات وإعدادات الإصدارات السابقة | `TESTED` | `schema_migrations` في `kai_core/migrations.py` وإصدارات `kai.db` 1..3 و`plans.db` 1..2 و`scheduler.db`/`tasks.db` 1..2 مع اختبارات ترقية بيانات قديمة (`test_db_migrations.py`)؛ ترحيل تلغرام الأحادي وجلسات البوتات قائم | هجرات أمامية فقط بلا down/rollback؛ `kai-bots` ما زال بهجرته الخاصة؛ لا اختبار ترقية إنتاجية ضخمة ولا ترقية إعدادات/ملفات قديمة شاملة |

### 3.1 النواة (§3)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| Agent Runtime وAgent Loop وPrompt Builder وContext Manager وTool Calling/Execution | `TESTED` | `kai_core/agent.py`، `prompt.py`، `context.py`، `tools.py`، `registry.py`؛ `test_agent_loop.py`، `test_core.py`، `test_review_fixes.py` | السياق يقدّر التوكنات بالأحرف (~3 أحرف/توكن)؛ لا تجميع سياق ذكي؛ لا EventBus عام |
| Task Router حتمي للفئات الخمس | `TESTED` | `kai_core/task_router.py`، `test_task_router.py`، `test_agent_routing.py` | تصنيف قواعد فقط؛ لا إشارات صعوبة/سرعة/تكلفة/قدرات (مطلوب في §4) |
| Task Planner وTask Graph/DAG ومحرك تنفيذ واعتماديات | `TESTED` | `kai_agents/graph.py`، `store.py`، `runner.py`؛ `test_task_graph.py`، `test_plan_store.py`، `test_plan_runner.py`، `test_plans_api.py`، `plans-panel.test.tsx` | مخطط ثابت يدوي بحد 20 عقدة وتوازٍ 4؛ لا إعادة تخطيط تلقائي؛ لا استئناف تلقائي بعد إعادة التشغيل؛ `reported_done` لا يُنتجه المنفذ |
| تنفيذ متوازٍ واعتماديات وإيقاف وتشغيل خلفي | `TESTED` | `TaskGraphRunner`، `DelegationManager`، `PersistentGoalRunner`، `Scheduler` | لا قائمة انتظار/عامل خلفي دائم؛ كل التشغيل داخل عملية البوابة/CLI |
| Event Bus موحّد | `IN_PROGRESS` | مولدات أحداث `AgentLoop`، WS `/ws/chat` و`/ws/notifications`، طوابير إشعارات داخلية | لا ناقل أحداث عام/pub-sub قابل للتوسعة أو التسجيل؛ أحداث البث غير محفوظة |
| State Manager وSession Manager وRun Manager | `IN_PROGRESS` | `MemoryStore` للجلسات/الرسائل و`session_evidence`؛ `plan_runs`/`goal_runs`/`tasks` في SQLite؛ `run_id` و`recovery_report` | لا مدير تشغيل موحّد؛ لا سجل runs شامل لكل المحادثات؛ الاسترداد يدوي ولا استئناف تلقائي |
| Evidence Ledger والتحقق قبل الإكمال | `TESTED` | `kai_core/evidence.py`، `test_evidence.py`، `test_evidence_events.py`، `evidence.test.tsx`؛ حفظ منقّى في `session_evidence` (هجرة 3) وإعادته عبر `GET /api/sessions/{id}` في `test_evidence_persistence_api.py` (يشمل جلسة قديمة وجلسة عقد خطة) | الواجهة لم تُغيَّر ولا تُعيد بناء شارة/قائمة الدليل بعد reload؛ الحفظ لكل جلسة/رد نهائي (≤200 مدخلاً، تفصيل ≤400، مصدر ≤200) لا لكل خطوة؛ `user_accepted` لا يُسجَّل تلقائياً؛ الدليل يعكس تقرير الأدوات لا صحة الكود |
| ضغط السياق ونقاط الاسترجاع وتخطيط prompt cache وتوجيه وسط الدور | `TESTED` | `kai_core/compression.py` (`history_tokens`/`plan_compression`/`llm_summarize`)، جدول `context_checkpoints` (هجرة 4)، fallback تقليم آمن عند الفشل؛ `kai_core/prompt_cache.py` (`compute_prefix_fingerprint`/`build_cache_plan`، `prompt_cache=true`، حدث `cache_plan` بلا محتوى/أسرار، `cache_control` لـAnthropic و`prompt_cache_key` اختياري لمزوّدي OpenAI المتوافقين مع إعادة محاولة دونه إن رُفض)؛ طابور steer يُستهلك بين الخطوات ولا يقطع تيار المزود؛ `test_batch_a_settings_compression.py`، `test_batch_d_core.py` | تخطيط cache إرشادي ولا يضمن إصابة cache لدى المزود؛ الضغط يعتمد تقدير أحرف/توكن وملخص LLM قد يفشل فيتراجع للتقليم |
| Budget Manager (خطوات/وقت/نداءات/توكنات) | `TESTED` | `budget.py`، `test_core.py`، `test_agent_loop.py`، `test_review_fixes.py` | ميزانيات الأهداف قد تتجاوز بجولة واحدة؛ التوكنات تقديرية عند غياب استخدام المزود |
| Cancellation Manager | `TESTED` | `cancel_event` في الحلقة والمزودات والأدوات؛ WS `cancel`؛ `test_review_fixes.py`، E2E | إلغاء موحد عبر كل العمال الخلفيين غير موجود؛ إيقاف الخطة/الهدف/المهمة منفصل لكل منها |
| Retry Manager وError Classification وإيصالات إعادة المحاولة | `TESTED` | `error_policy.py`، إعادة محاولة الأخطاء العابرة فقط (حد 2، backoff)؛ `turn_receipts` (هجرة `kai.db` 5 `turn_receipts_previews`) يسجّل لكل محاولة الحالة/الخطأ/الأدوات/`effect_fence` بنصوص منقّاة؛ `POST /api/sessions/{id}/retry` و`POST /api/chat` (`retry`/`submission_id`) و`kai retry` وTUI `/retry` تعيد استخدام نتيجة الأداة الناجحة بلا تكرار الأثر؛ `GET /api/sessions/{id}/receipts`؛ `test_batch_d_core.py`/`api` | `effect_fence` يغطي الأدوات الناجحة المسجّلة في المحاولة السابقة فقط؛ لا إعادة محاولة للعقد/الجولات الفاشلة ولا Retry موحد للمهام الخلفية؛ الإيصالات لا تُعرض في واجهة مستقلة (متاحة ضمن تفاصيل الجلسة/API/CLI/TUI) |
| Recovery Manager | `TESTED` | `AppContainer._recover_interrupted_state` عند الإقلاع (إلا `recover_state=False`) و`/api/system recovery_report`؛ `PlanStore.recover_interrupted`/`recover_interrupted_goals` يعلّمان `queued`/`running` بـ`interrupted` مع إبقاء العقد المنجزة والجولات؛ `stop_all` يعلّم النشط `interrupted`؛ `SchedulerStore.recover_interrupted` يحفظ `next_run` للنشط ويسجّل المحاولات المنقطعة `interrupted` دون إعادة تشغيل؛ `test_recovery.py` (5) و`test_review_fixes.py` | الاسترداد داخل عملية البوابة فقط؛ لا استئناف تلقائي؛ استئناف الخطة يعيد التشغيل من البداية؛ المهام المقاطعة لا تُعاد (at-most-once)؛ واجهة الخطط/الأهداف لا تعرض `interrupted` أو زر استئناف؛ لا استرداد لدورة وكيل جارية |
| Audit Logger موحّد | `IN_PROGRESS` | `PermissionEngine.audit` بالذاكرة؛ أحداث `tool_call`/`tool_result`؛ سجل تشغيل المجدول | السجل غير محدود ولا يُحفظ ولا يُعرض عبر API/UI (مفتاح i18n `auditLog` غير مستخدم) |
| Approval Manager (موافقات مرتبطة بالفعل) | `TESTED` | `permissions.py`، WS/`ChatView`، أزرار تلغرام؛ `test_security.py`، `test_agent_loop.py`، `test_gateway.py` | لا مركز موافقات موحّد للعمليات عبر كل القنوات؛ الموافقات الخلفية تفشل مغلقة (`auto_approve` فقط) |
| Background Worker وNotification Manager | `IN_PROGRESS` | مهام asyncio للخطط/الأهداف/المجدول/القنوات/MCP، `notify_queues` و`/ws/notifications` | الإشعارات WS فقط؛ لا إشعارات سطح مكتب/بريد ولا عمال دائمون خارج عملية البوابة |
| مهام قصيرة/طويلة/متعددة الخطوات وحفظ الحالة والتقدم اللحظي | `IN_PROGRESS` | حلقة خطوات محدودة، خطط/أهداف بجولات، حفظ حالة واسترداد `interrupted`، بث أحداث لحظي، polling للخطط/الأهداف | لا مهام طويلة تمتد تلقائياً عبر إعادة تشغيل؛ لا متابعة تقدم لحظية للأهداف/الخطط عبر WS؛ الاستئناف يدوي |
| تمييز ما نفذه الوكيل وما لم ينفذه | `TESTED` | Evidence ledger + `tool_call`/`tool_result` + حالة `answered/verified/reported_done` + `ChatView` + حفظ `session_evidence` وإعادته من API | الواجهة لا تعرض الأدلة المحفوظة بعد إعادة التحميل؛ لا تمييز كامل لكل خطوة غير منفذة في المهام الخلفية |

### 3.2 النماذج والذكاء الاصطناعي (§4)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| مزودو Ollama وOpenAI-compatible (OpenAI/OpenRouter/مخصص) وAnthropic | `TESTED` | `kai_models/ollama.py`، `openai_compat.py`، `anthropic.py`، `factory.py`، `store.py`، `catalog.py`؛ `test_models.py`، `test_gateway.py`، `test_batch_a_fallback_keys.py` | لا محوّل مخصص لـllama.cpp/Gemini/Hugging Face (يمكن استخدام `custom` متوافق مع OpenAI)؛ لا مؤشرات قدرات/سياق لكل نموذج |
| اكتشاف النماذج المحلية وعرض الحجم/المعلومات | `IN_PROGRESS` | Ollama `GET /api/tags` مع `size`/`family`/`local`؛ OpenAI/Anthropic `/models`؛ `ModelsPanel` | لا إدارة تحميل/سحب/حذف نماذج Ollama ولا معلومات سياق/رؤية/أدوات/صوت لكل نموذج |
| إضافة/حذف/تبديل النماذج والمزودين والنموذج الافتراضي | `TESTED` | REST `/api/providers` POST/DELETE و`/api/providers/{id}/keys` POST/DELETE و`/api/providers/status` و`/api/providers/catalog`، `ModelsPanel` و`ProviderKeysSection`، `kai models`؛ `test_batch_a_fallback_keys.py`، `models-catalog.test.tsx`، `providers-settings.test.tsx` | مزودات Ollama/OpenAI/OpenRouter/Anthropic المدمجة لا تُحذف؛ لا نموذج رؤية/تلخيص مستقل؛ المفاتيح المتعددة تُخزن في `providers.json` (0600 أفضل جهد) بلا خزنة نظام |
| نماذج مستقلة للبرمجة/الرؤية/التلخيص/الوكلاء الفرعيين | `IN_PROGRESS` | بوت لكل نموذج؛ توجيه `code`/`summarize` عبر سلاسل؛ **`subagent_profiles`** (≤20 ملفاً: provider/model/max_steps/max_tool_calls/max_output_tokens/max_tokens/max_seconds/temperature) في `batch_a_subagents_rpc.py`؛ ملخصات جلسات اختيارية (`session_summaries`) | لا نموذج رؤية (لا محتوى متعدد الوسائط)، ولا نموذج افتراضي مخصص للتلخيص خارج الضغط، ولا كشف قدرات تلقائي |
| حدود السياق والتوكنات والحرارة والإعدادات | `TESTED` | `DEFAULT_SETTINGS`، تبويب «الوكيل»، `settings.json`، `test_core.py`؛ إعدادات الضغط `context_compression` (true) و`context_compression_ratio` (0.3..0.8، افتراضي 0.5) و`context_keep_recent` (2..20، افتراضي 6)؛ `prompt_cache` (true) و`browser_screenshots` (true) في `test_batch_a_settings_compression.py`/`test_batch_d_api.py`؛ `num_ctx` يدوي | حد السياق تقديري/يدوي؛ لا اكتشاف تلقائي لسعة السياق ولا تحكم دقيق بإحصاءات cache |
| فحص اتصال المزود واكتشاف الأخطاء | `TESTED` | `test_connection` مع زمن استجابة، `/api/providers/{id}/test`، زر اختبار، رموز أخطاء المزود | لا فحص دوري/مراقبة صحة خلفية |
| Intelligent Model Router بإشارات متعددة | `IN_PROGRESS` | `TaskRouter` حتمي حسب نوع المهمة + `routing_chains` | لا إشارات صعوبة/سرعة/ذاكرة متاحة/تكلفة/دعم أدوات/رؤية/صوت/طول سياق؛ القرار قواعد فقط |
| Fallback وإعادة المحاولة والانتقال لنموذج بديل | `TESTED` (fallback التلقائي) | إعادة محاولة الأخطاء العابرة (حتى مرتين + backoff)؛ **`model_fallback`** (قائمة `provider:model` حتى 5) يجرّب النموذج/المزود التالي بعد فشل 429/5xx؛ تدوير المفاتيح عند 401/403/429/5xx مع حالة `last4` فقط؛ `test_batch_a_fallback_keys.py`، `test_batch_a_platform_api.py` | لا fallback لجميع أنواع الأخطاء ولا لكل مزود على حدة؛ الحد 5 عناصر |
| إظهار سبب اختيار النموذج وإمكانية فرض نموذج ومنع تبديل غير مرغوب | `TESTED` | `TaskRouteDecision.reason`، حدث `route_changed`، `POST /api/route/preview`، `kai route preview`، `explicit model`/نموذج البوت يتقدم | السبب يوضح فئة المهمة/المطابقات فقط ولا يشمل تكلفة/سرعة؛ التوجيه افتراضياً معطّل |

### 3.3 الأدوات (§5)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| قراءة/إنشاء/تعديل/حذف/نسخ/نقل/بحث/تحليل ملفات ومجلدات | `IN_PROGRESS` | `file_manager` (list/read/write/append/mkdir/search/move/delete) مع سجن مساحة العمل و`allowed_roots`؛ `test_tools.py`، `test_security.py` | لا إجراء نسخ؛ لا تحرير جزئي/diff (الكتابة تستبدل الملف)؛ لا تحليل مشاريع/شجرة ذكية؛ الحذف خطير والكتابة موافقة |
| تشغيل البرامج والأوامر (PowerShell/CMD/Linux) وPython وإدارة العمليات | `IN_PROGRESS` | `terminal` عبر shell النظام محلياً مع مهلة/إلغاء/قتل شجرة/بيئة منقّاة؛ `python_runner` بـ`python -I`؛ وخلفيات `terminal_backend` local/Docker/SSH/Modal/Daytona/Vercel/Plugin (`terminal_backends.py`) بلا shell مضيف مع تحقق من شبكة/ذاكرة/معالج؛ `test_tools.py`، `test_batch_b_core.py` | المحلي ليس عزل OS؛ خلفيات Docker/SSH/المحوّلات مختبرة ببناء argv/تحقق ومحاكاة فقط ولا تُشغّل بنى خارجية حقيقية في CI |
| Git: قراءة/كتابة/فروع/commits/مراجعة | `IN_PROGRESS` | `git` (status/diff/log/branch الحالي/show/add/commit)؛ `add/commit` تحتاج موافقة write؛ `test_tools.py` | لا إنشاء/تبديل/دمج فروع، لا worktrees، لا push/PR، لا مراجعة تغييرات/تغطية/Lint/Typecheck مدمجة |
| System Info ومراقبة النظام | `TESTED` | `system_info` + `/api/system`؛ `test_tools.py`، `test_gateway.py` | CPU load/GPU/VRAM/شبكة غير متوفرة؛ الذاكرة عبر `psutil` اختيارية |
| أدوات الويب: بحث/استخراج/HTTP/مصادر ومراجع | `IN_PROGRESS` | `web_search` (DuckDuckGo HTML)، `http_request` بحارس SSRF، `browser` (Playwright) | لا أداة استخراج صفحات مستقلة (Browser/HTTP فقط)، لا حفظ مصادر/نظام مراجع/اقتباسات، البحث بلا API رسمي |
| أتمتة المتصفح: فتح/تنقل/قراءة/نقر/كتابة/لقطات/رفع/تنزيل/جلسات | `IN_PROGRESS` | `browser`: open/text/click/type/close مع صلاحية execute/read؛ يلتقط PNG بعد open/click/وعند action `screenshot` عند `browser_screenshots=true` ويربطها بالجلسة (حد 50/جلسة، URL منقّى)؛ `test_batch_d_core.py` (لقطة + تنقية URL)، `test_tools.py` | صفحة عالمية واحدة لكل الجلسات؛ لا tab/نوافذ/رفع/تنزيل/تسجيل دخول/جلسات متصفح معزولة؛ اللقطات محفوظة وليست بثاً حياً |
| أدوات الوسائط (صور/OCR/PDF/صوت/TTS/فيديو) | `IN_PROGRESS` | أدوات `generate_image` و`text_to_speech` و`transcribe_audio` عبر مزوّد متوافق مع OpenAI (`/api/media/config` و`/api/media/image` و`tts` و`stt` و`files`، حفظ في `data_dir/media`، حدود 20MB/25MB)؛ تسجيل لقطات المعاينة في `media.py` وخدمة `/api/media/files/{name}` بمصادقة وحماية traversal/الروابط الرمزية؛ `test_batch_b_*`، `test_batch_d_api.py`؛ لوحة `MediaPanel` | لا تحليل/فهم للصور أو PDF أو الفيديو ولا OCR ولا مزوّد صوت محلي مضمّن؛ `media_providers` تتطلب إعداداً يدوياً |
| RPC وأدوات مخصصة للوكيل | `TESTED` | `rpc_tool` + سكربتات RPC معزولة عبر `POST /api/rpc/turn` و`kai rpc` (subprocess بلا سياق محادثة، جسر أدوات JSON-RPC، قراءة فقط افتراضياً و`allow_execute`/`allowed_tools`/مهلة صريحة)؛ `test_batch_a_subagents_rpc.py`، `test_batch_a_platform_api.py` | السكربتات تُدار من `<data_dir>/rpc_scripts`؛ لا واجهة ويب لتحريرها؛ `allow_execute` يمنح الكتابة/التنفيذ صراحةً |
| حوسبة سطح المكتب (computer use) وإعداد المتصفح السحابي | `IN_PROGRESS`/`TESTED` (بمحاكاة) | `computer_use`: معطّلة افتراضياً، مستوى `dangerous`، قوائم منع مناطق/إجراءات وحدود؛ `cloud_browser`: إعداد provider/base_url/api_key معطّل افتراضياً بلا عميل مزوّد؛ `test_batch_b_core.py` | سطح المكتب الحقيقي غير مختبر في CI؛ `cloud_browser` إعداد فقط (لا SDK/عميل خارجي) |
| أدوات البيانات (SQLite/CSV/JSON/Excel/قواعد بيانات/رسوم/تقارير/استيراد وتصدير) | `NOT_STARTED` | يمكن نظرياً برمجة ذلك عبر `python_runner`/`terminal` | لا أدوات بيانات مخصصة أو إحصاء/رسوم/Excel/استيراد-تصدير بيانات |
| عقد الأداة: اسم/وصف/Input Schema/صلاحية/مهلة/اختبارات | `IN_PROGRESS` | `Tool` base classes و`ToolRegistry.describe()`؛ اختبارات المدمجات | لا Output Schema، لا حد موارد (ذاكرة/CPU) غير المهلة/أحجام النصوص، لا تصنيف مخاطر مستقل عن مستوى الصلاحية |
| تسجيل تنفيذ الأداة | `IN_PROGRESS` | أحداث `tool_call`/`tool_result` مع `duration_ms` وmetadata، ونتائج في الرسائل (منقّاة) | لا سجل تنفيذ دائم/قابل للاستعلام لكل أداة |
| Tool Execution Manager مركزي | `TESTED` | `ToolRegistry` + `AgentLoop._execute_tool` + مهلة/إلغاء + PermissionEngine | حدود الموارد لكل أداة غير موجودة؛ لا جدولة أدوات طويلة مستقلة |

### 3.4 الذاكرة (§6)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| Working/Session/Short-Term/Long-Term/User/Project/Procedural/Episodic/Semantic | `IN_PROGRESS` | سياق الحلقة، جدولا `sessions`/`messages`، `memories` بأنواع ونطاقات، `summaries`، المهارات كإجراءات منفصلة | لا مخزن ملف مستخدم ولا ذاكرة إجرائية/دلالية/وجدانية منفصلة؛ الأنواع الحالية وسوم لا طبقات مستقلة |
| تذكر التفضيلات والمشاريع والقرارات والأخطاء والحلول واسترجاع المحادثات | `IN_PROGRESS` | `memory_recall_tokens` و`build_recall_pack`، أنواع `preference`/`fact`، نطاق `project`، `search_messages` | لا آلية لحفظ القرارات/الأخطاء/الحلول تلقائياً؛ لا ربط مشاريع حقيقي |
| بحث FTS5 عربي/إنجليزي مع OR/LIKE fallback | `TESTED` | `memory_store.py`، `test_memory.py`، `test_memory_v2.py`، MCP `memory_search` | — |
| بحث دلالي/هجين/إعادة ترتيب | `TESTED` (محلي عبر Ollama؛ fallback FTS) | `kai_memory/embeddings.py` (Ollama `/api/embed` ثم `/api/embeddings`، cooldown عند الغياب)، جدول `memory_embeddings` (هجرة 7)، `POST /api/memories/embeddings/backfill` و`GET /api/memories/embeddings/status`، بحث هجين مع `score`/`match_type`/`scores:{vector,keyword,combined,vector_weight}`؛ تطبيع عربي `kai_memory/arabic.py` في الفهرسة/الاستعلام؛ `test_batch_e_intelligence.py`/`api` | لا reranker متقدم ولا مزوّد تضمينات سحابي؛ التضمينات تحتاج Ollama مع نموذج embeddings (غير مثبت هنا)؛ عند غيابه FTS يعمل دون فشل |
| تلخيص الجلسات وضغط الذاكرة | `IN_PROGRESS` | جدول `summaries` ودواله؛ ملخصات جلسات اختيارية (`session_summaries`)؛ ضغط سياق LLM مع `context_checkpoints`؛ **دورة Reflect** تقرأ الملخصات/الذكريات/الإيصالات وتنشئ مقترحات مراجعة `deferred` فقط عند `memory_reflect_enabled=true`؛ `test_batch_e_intelligence.py` | Reflect معطّل افتراضياً ويحتاج نموذجاً؛ لا ضغط ذاكرة تلقائي ولا خط أنابيب دوري |
| إزالة التكرار واكتشاف التعارض | `TESTED` | `add_memory_smart` يمنع التكرار الدقيق ويعيد `deduplicated`؛ جدول التعارضات مع `supersede`/`merge` وحل عبر `/api/memories/conflicts/{id}/resolve` (`keep_old`/`use_new`/`merge` مع `confirm:true`) وخط نسب `memory_lineage` ومراجعة مرتبطة؛ `test_batch_e_intelligence.py`/`api` | كشف التعارض الدلالي يحتاج نموذج embeddings عبر Ollama؛ القرار يتطلب تأكيداً صريحاً ولا يُدمج تلقائياً |
| عمر المعلومة/مستوى الثقة/مصدر المعلومة | `IN_PROGRESS` | حقلا `reason` و`last_used_at`، `use_count`، نطاق/مسار/جلسة؛ **خط نسب الذاكرة** (`memory_lineage`) وصلاحية زمنية للعلاقات في الرسم المعرفي | لا TTL/انتهاء صلاحية ولا حقل ثقة موحد ولا مصدر مستقل لكل ذكرى |
| اقتراح معلومات ومراجعة قبل التثبيت + حذف وتعديل | `TESTED` | `memory_reviews` حالات `deferred/admitted/refused`، سبب مكتوب إلزامي، REST ولوحة الذاكرة؛ `test_memory_v2.py`، `test_memory_api_v2.py`، `memory-panel.test.tsx` | لا توليد اقتراحات تلقائي من الوكيل؛ القرارات نهائية؛ لا تعديل نطاق/سبب بعد الإنشاء |
| منع تسرب ذاكرة مشروع إلى آخر | `TESTED` | فلترة `scope` و`project_path`/`session_id` في recall؛ `test_memory_v2.py`، `test_agent_memory_recall.py` | يحتاج ربطاً بمشاريع حقيقية لاحقاً |
| كتل الذاكرة الأساسية والرسم المعرفي الزمني | `TESTED` (اختياري) | `memory_blocks` (شخصية/مشروع/مستخدم، حد 2000 حرف، رفض الأسرار) و`memory_entities`/`memory_relations` مع `valid_from/valid_to` واستخراج/CRUD عبر `/api/memories/graph*` و`/api/memory-blocks*` وحقن محدود في السياق (4000 حرف للكتل)؛ يعملان عند تفعيل `memory_graph_enabled`/`memory_blocks_enabled` (افتراضياً false)؛ `test_batch_e_intelligence.py`/`api` | معطّلان افتراضياً؛ الاستخراج التلقائي يحتاج نموذجاً؛ لا واجهة كاملة لتحرير الرسم/الكتل خارج MemoryPanel |
| تصدير واستيراد الذاكرة | `NOT_STARTED` | يوجد فقط تصدير/استيراد الجلسات `kai.session.v1` | لا تصدير/استيراد جدول الذكريات أو المراجعات |
| التعلم من التجربة (تحليل نجاح/فشل، حفظ حلول، اقتراح مهارة، تحسين مهارة واختبارها) | `IN_PROGRESS`/`TESTED` (بمراجعة صريحة) | حلقة تعلّم اختيارية (`learning_loop_enabled=false`): مسودات إنشاء/تحسين مهارة في `skill_drafts` مع سبب مكتوب؛ **Reflect** للمقترحات فقط؛ **Curator** لجمع الأدلة من الإيصالات/الذكريات وطلب تحسين JSON محدود لتعليمات مهارة المستخدم؛ **Instincts** لاستخراج مقترحات `pending` من المهام الناجحة؛ **Bench** محلي mock/live مع مقارنة انحدار؛ `test_batch_e_intelligence.py`/`api` | لا تفعيل تلقائي لأي مسودة/حدس؛ لا اختبار/تقييم آلي كامل للمهارة المحسّنة قبل الاعتماد؛ Bench mock يقيس تدفق التقييم وليس جودة نموذج حقيقي في الوضع الافتراضي |
| عدم تعديل ذاكرة المستخدم/مهاراته بشكل غير قابل للتراجع | `IN_PROGRESS` | حذف/تعديل الذاكرة عبر API/UI، تعطيل/سحب المهارات، **Curator يحفظ نسخ المهارة المستخدمة في `skill_versions` مع rollback واعتماد صريح ويرفض المهارات المدمجة**؛ `test_batch_e_intelligence.py` | لا سجل إصدارات/rollback لجدول الذكريات كاملاً (خط النسب يحفظ الروابط لا كل النسخ)؛ قرارات المراجعة نهائية |

### 3.5 المهارات (§7)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| إنشاء/قراءة/تعديل/حذف/تفعيل/تعطيل المهارات | `TESTED` | `SkillsRegistry.create(overwrite)`، show/files/delete/disable/enable؛ CLI `kai skills`؛ REST؛ `test_skills.py`، `test_skills_api.py`، `skill_panel.test.tsx` | لا محرر تعديل مباشر لنص مهارة قائمة (التعديل عبر إعادة إنشاء/تثبيت)؛ REST لا يتيح overwrite عند الإنشاء |
| تثبيت من مصادر خارجية (مجلد/ZIP/GitHub) واستيراد/تصدير | `IN_PROGRESS` | `SkillPackageManager` (local folder/ZIP/GitHub@commit أو فرع بموافقة)، قفل ومفاتيح أثر؛ `test_skill_package.py`، `test_skills_api.py` | لا تصدير مهارة كحزمة/ملف؛ لا استيراد من سوق/روابط عامة أخرى |
| الفحص الأمني قبل التثبيت والموافقة حسب الخطورة | `TESTED` | `scanner.py` (dangerous/caution/safe)، رفض dangerous افتراضياً مع `allow_dangerous` صريح، فحص مصدر/سحب؛ `test_skill_package_security.py`، `test_skill_revocation.py`، `test_skill_source_revocation.py` | الفحص ساكن أنماط فقط؛ لا sandbox عند تشغيل محتوى المهارة (المهارة إرشادات لا كود تنفيذ) |
| اكتشاف التكرار وتحديد المهارة المناسبة والتشغيل التلقائي | `TESTED` | هوية المجلد الحقيقية (inode/realpath)، `SkillRouter` (تطبيع عربي، triggers، BM25، عتبات)، `skills_auto_route`، `skills_list/skill_view`؛ اختبارات المهارات والتفعيل | إزالة التكرار هيكلية فقط؛ الموجّه حتمي بلا نموذج |
| سجل إصدارات لكل مهارة والرجوع لإصدار سابق | `TESTED` (لمهارات المستخدم عبر Curator) | `skill_versions` مع `GET /api/skills/{name}/versions` وrollback/اعتماد عبر Curator؛ `test_batch_e_intelligence.py`/`api` | السجل يغطي تحسينات Curator لمهارات المستخدم فقط؛ لا تاريخ إصدارات للمدمجة/المثبتة خارج المسار |
| تطوير المهارات وبناء مهارة من مهمة ناجحة والتحسين والاختبار | `IN_PROGRESS`/`TESTED` (بمراجعة) | مسودة إنشاء/تحسين في `skill_drafts`؛ **Curator** يجمع أدلة الإيصالات/الذكريات ويولّد JSON محدوداً (`description`/`instructions` ≤12000) مع `diff` و`base_version` واعتماد صريح (`POST /api/skills/{id}/improve` ثم approve/refuse) وrollback؛ يرفض المهارات المدمجة؛ `test_batch_e_intelligence.py`/`api` | لا تطوير/اختبار تلقائي بلا اعتماد؛ لا تقييم جودة آلي للمهارة بعد التعديل؛ Curator للمستخدم فقط |
| إدارة الاعتماديات | `IN_PROGRESS` | حقل `dependencies` يُتحقق منه ويُعرض | لا حل/تثبيت/تحقق فعلي من الاعتماديات وقت التشغيل |
| توافق Agent Skills Open Standard | `IN_PROGRESS` | `SKILL.md` مع YAML frontmatter وحقول name/version/description/tools/dependencies، فئات ومجلدات دعم | لا اختبار توافق رسمي مع المواصفة المفتوحة ولا استيراد/تصدير كامل للحزمة |
| Skills Hub (محلي/مستورد/مستخدم/مجتمع، تصنيفات، بحث، تقييم، إصدارات، مصدر/ترخيص) | `IN_PROGRESS` | كتالوج وبحث/فلاتر في `SkillsPanel`، فئات، `source`/`license` في المهارة، سحب محلي | لا مستودع مجتمعي ولا تقييمات/مراجعات ولا إصدارات متعددة ولا سوق |

### 3.6 الوكلاء المتعددون (§8)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| أنواع الوكلاء الـ12 المتخصصة | `IN_PROGRESS` | بوتات قابلة للتخصيص + 6 قوالب (بريد، مراجعة كود، باحث مصادر، ملفات، تقارير، دعم) | لا أنواع وكلاء أمن/بيانات/مسؤول نظام/كاتب/مخطط/مراجع/اختبار مدمجة ولا سجل أنواع |
| اسم/شخصية/نموذج/تعليمات/مهارات/أدوات/صلاحيات/لغة/نتائج قابلة للمراجعة | `TESTED` | `BotProfile`، `BotService`، `BotDispatcher`، `BotSkillView`، عزل مساحة `<workspace>/bots/<slug>`؛ `test_bots_profiles.py`، `test_bot_dispatcher.py`، `test_bots_isolation.py` | لا ذاكرة خاصة مستقلة لكل بوت (جلسات معزولة فقط، والذاكرة العامة/المشروع مشتركة حسب النطاق)؛ لا حد توكن/زمن لكل بوت؛ لا حالة تشغيل/سجل مهام لكل بوت |
| تفويض Subagents وتنفيذ متوازٍ وعزل سياق وحدود موارد | `TESTED` | `DelegationManager` (توازٍ 3، حد 6، مهلة 120s)، جلسات `subagent` مخفية، بلا تفويض متداخل؛ **ملفات تعريف `subagent_profiles`** بمزود/نموذج/حدود، جدول `subagent_runs` (plans.db migration 3)، استئناف تلقائي عند `subagent_auto_resume=true` مع `EffectFence` يمنع تكرار الآثار، ومسارات JSONL/JSONL.GZ منقّاة في `data_dir/trajectories`؛ `test_batch_a_subagents_rpc.py` | لا فرق/تواصل بين الوكلاء؛ سياسة الاستئناف تعتمد على حفظ التشغيل والفنس، ولا استئناف خارج العملية |
| Agent-to-Agent Messaging وAgent Teams وShared Task Board | `IN_PROGRESS` | **غرف متعددة البوتات** بأعضاء وذاكرة مشتركة وإشارات `@bot` عبر `BotDispatcher` وبث SSE و`revision` 409، ومواضيع بوتات بحالات حية؛ `test_batch_e_workspace.py`/`api`، `rooms-panel.test.tsx`، `workspace-threads.test.tsx` | لا مراسلة A2A حرة بين الوكلاء ولا فرق وكلاء أو لوحة مهام مشتركة؛ الغرف تعمل بمشاركين وذاكرة مشتركة لا بتنسيق مهام كامل |
| Orchestrator: فهم، تقسيم، تعيين، متابعة، كشف تعارض، مراجعة، دمج، اختبار، تقرير | `IN_PROGRESS` | الوكيل الرئيسي يفوّض مهامًا نصية أو خطة DAG؛ النتائج تُعاد داخل رسالته؛ عقد تحقق ودليل؛ صلاحيات وأدوات | لا كشف تعارض ولا مراجعة مستقلة من وكيل مراجع ولا تعيين لأنواع متخصصة ولا تتبع تقدم حي للوكلاء |
| Delegation وHuman Approval وAgent Failure Recovery | `TESTED` (جزئي) | `delegate_task` يمر عبر `PermissionEngine` وموافقة الأب؛ فشل/مهلة الوكيل يعود كنتيجة فاشلة معزولة؛ استئناف تشغيل وكيل فرعي محفوظ مع إعادة استخدام نتائج الأثر المخزّنة (`EffectFence`)؛ `test_agents_scheduler.py`، `test_batch_a_subagents_rpc.py` | لا موافقات مستقلة للوكلاء الخلفيين ولا استرداد لكل الحالات خارج مسار `subagent_runs` |

### 3.7 المهام والأتمتة (§9)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| Task Manager: إنشاء/تعديل/إيقاف/استئناف/إلغاء/تقدم/سجل/ربط بأهداف ومشاريع | `IN_PROGRESS` | `SchedulerStore` + REST `/api/tasks` (POST/PUT/PATCH/DELETE/pause/resume/run-now/runs)، `TasksPanel` (إنشاء/تصفية/تشغيل/إيقاف/حذف)؛ `test_gateway.py`، `test_webhooks_api.py` | لا أولوية/موعد نهائي/موارد؛ لا تعديل من الواجهة (API فقط)؛ لا ربط بأهداف/مشاريع؛ لا إلغاء لمهمة جارية (إيقاف الخدمة فقط) |
| Scheduler: once/interval/cron/webhook وجداول يومية/أسبوعية/شهرية | `TESTED` | `Scheduler`، `compute_next`، `croniter`، `validate_schedule`، `schedule_type=webhook`؛ `test_agents_scheduler.py`، `test_webhooks_unit.py`؛ جدولة بلغة طبيعية عبر `POST /api/schedule/natural/preview` ثم `/confirm` بلا إنشاء قبل التأكيد (`test_batch_b_core.py`/`api`) | لا presets يومي/أسبوعي/شهري ولا حقل منطقة زمنية (cron يعتمد توقيت العملية)؛ تحليل الجدولة الطبيعية يعتمد النموذج ويتطلب تأكيداً |
| تشغيل بعد إعادة تشغيل التطبيق، إيقاف/استئناف الجداول | `TESTED` | المهام في SQLite و`schema_migrations` (1..2)؛ المهام النشطة تستعيد `next_run` المحفوظ دون إطلاق مزدوج؛ `recover_interrupted` يعلّم `running`/`queued` كمحاولة `interrupted` مع سبب ولا يعيد تشغيلها (at-most-once)، ويعيد جدولة المتكررة؛ الإيقاف اللطيف يعلّم المحاولة الجارية `interrupted`؛ `test_recovery.py` (5) و`test_review_fixes.py` | لا خدمة/عامل نظام خلفي يعمل والمستخدم أغلق KAI؛ لا استئناف تلقائي للمهام المقاطعة؛ لا سياسة missed-run قابلة للاختيار؛ لا منطقة زمنية صريحة |
| إشعارات بالنتائج وتسليم التقارير للقنوات المتصلة | `IN_PROGRESS` | `Scheduler.on_run` + `/ws/notifications` + `/api/notifications` + WS؛ **سجل تسليم `deliveries`** مع محاولات/حالة/موعد إعادة وbackoff أسّي محدود (1..10 محاولات، افتراضي 3، وbackoff 30ث) و`GET /api/tasks/{id}/deliveries`؛ سياسة missed-run (`run_once`/`skip`)؛ `test_batch_b_core.py`/`api` | لا تسليم فعلي لبريد/تلغرام/قنوات ولا إشعارات مكتب؛ الإشعارات تُعلَّم مقروءة عند الجلب |
| Autonomous Mode دون وجود المستخدم ضمن صلاحيات | `IN_PROGRESS` | المشغّل الخلفي ينفّذ المهمة عبر `AgentLoop` بلا موافقة تفاعلية وبما يسمح به `auto_approve` فقط؛ فشل مغلق للكتابة/التنفيذ | يعمل فقط داخل عملية البوابة؛ لا حدود موارد لكل مهمة؛ لا موافقات معلّقة لاحقة لمهمة تحتاج المستخدم؛ لا إيقاف عن بعد |
| توجيه وسط الدور (Mid-turn steer) | `TESTED` | طابور steer في `AgentLoop` يُستهلك بين الخطوات دون قطع تيار المزود، مع الحفاظ على نتائج الأدوات الطويلة وتوجيه الخطوة التالية؛ TUI `/steer`؛ `test_batch_b_core.py` | لا استباق لطلب HTTP/SSE الجاري من المزود؛ التوجيه بين الخطوات فقط |
| تمييز مهمة مجدولة/مستمرة/هدف/تنتظر المستخدم/متوقفة/فاشلة | `IN_PROGRESS` | حالات المهام `active/running/paused/completed/failed/cancelled`؛ حالات الأهداف السبعة؛ webhook | لا حالة «تنتظر المستخدم» للمهام/الأهداف؛ لا تفريق نوع «مهمة مستمرة» عن هدف/خطة |
| عدم اختراع مهام أو قرارات خطرة تلقائياً | `TESTED` | لا إنشاء مهام/أهداف تلقائي؛ التنفيذ الخلفي fail-closed؛ قائمة منع صلبة | يحتاج مراجعة عند إضافة وكلاء مستقلين لاحقاً |

### 3.8 الأهداف (§10)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| إنشاء أهداف طويلة المدى ومعايير نجاح وميزانيات وجولات | `TESTED` | `PersistentGoalRunner`، REST `/api/goals`، CLI `kai goal`، تبويب الأهداف؛ `test_persistent_goals.py`، `test_goals_api.py`، `goals.test.tsx` | الهدف يُنشأ بجولات لا «مراحل»؛ لا ربط بخطة DAG |
| تقسيم الهدف لمراحل وبناء خطة تنفيذ وتحديثها عند العوائق | `IN_PROGRESS` | تبديل الأسلوب `direct→stepwise→verify-first` بعد تكرار بصمة فشل؛ `build_round_prompt` يلخص آخر 6 جولات | لا تقسيم مراحل/مهام تلقائي ولا إنشاء/تعديل TaskGraph من هدف؛ التكيّف محصور في تبديل الأسلوب |
| متابعة الإنجاز ومؤشرات النجاح | `TESTED` | مقاييس جولات/وقت/توكنات، حالة `completed/completed_unverified`، تحقق بالدليل، UI polling كل ثانيتين | لا تقارير دورية/إشعارات تقدم؛ التقدم ليس بثاً لحظياً |
| تسجيل القرارات | `IN_PROGRESS` | كل جولة تحفظ الأسلوب/المخرج/الدليل/بصمة الفشل/الاستهلاك | لا سجل قرارات مستقل بمبررات وخيارات |
| الاحتفاظ بالحالة بعد إعادة التشغيل والاستئناف | `TESTED` | جداول `goal_runs`/`goal_rounds` وترحيل `interrupted` (2)؛ استئناف `paused` و`interrupted` من الجولة التالية مع حفظ الجولات/الاستهلاك؛ الإغلاق/الإقلاع يعلّم النشط/المعلّق `interrupted`؛ `POST /api/goals/{id}/resume` و`kai goal resume/pause/stop`؛ `test_recovery.py`، `test_persistent_goals.py` | لا استئناف تلقائي بعد إعادة التشغيل/الانهيار؛ واجهة `GoalsTab` لا تعرض `interrupted` ولا توفر زر استئناف؛ لا تعديل هدف |
| إيقاف الهدف وتعديل الأولويات | `IN_PROGRESS` | pause/resume/stop؛ لا edit/delete للهدف بعد الإنشاء | لا تعديل هدف/أولوية/معيار إنجاز ولا حذف |
| تقارير تقدم دورية | `NOT_STARTED` | عرض حالة عند الطلب فقط | لا جدولة تقارير ولا إرسال لقناة |

### 3.9 القنوات والاتصالات (§11)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| CLI وKAI Desktop وTelegram | `TESTED` | CLI `kai chat`، واجهة ويب/Tauri، جسر تلغرام؛ `test_gateway.py`، `test_telegram_unit.py`، `test_telegram_multibot_groups.py`، `test_telegram_bots_api.py`، E2E | Desktop غلاف Tauri يشغّل المحرك بعملية منفصلة؛ لا قناة صوت/سطح مكتب إشعارات |
| القنوات المستهدفة الأخرى (Discord/WhatsApp/Slack/Signal/Matrix/Email/SMS/Teams/Google Chat/Home Assistant/Plugins) | `IN_PROGRESS` | متاحة ومختبرة بمحاكاة HTTP/IMAP/SMTP وsignal-cli وهمي: Discord، Slack، WhatsApp، Signal، Email، Home Assistant عبر `/api/channels/{id}` و`kai_channels` (قنوات/مستخدمون مسموحون، حد معدل، pending، ويب هوك موقّع/تحقق، أسرار كتابة فقط `{set,last4}`)؛ `test_channels.py`، `test_batch_b_core.py` (موسّع)، `test_connections_api.py`؛ لوحة `ChannelCard`/`ConnectionsPanel` واختباراتها | SMS وMatrix وMicrosoft Teams غير متاحة (بطاقات غير مفعّلة)؛ Google Chat وقنوات الإضافات غير ممثلة؛ لا اختبار حي بحسابات/أرقام/خوادم بريد حقيقية |
| استقبال وإرسال الرسائل النصية | `TESTED` (بمحاكاة) | Telegram (long polling، تقسيم 4096 UTF-16) وDiscord/Slack/WhatsApp/Signal/Email/Home Assistant (إرسال/اختبار/استقبال/Webhooks)؛ `test_channels.py`، `test_batch_b_core.py`/`api` | كل القنوات الجديدة مختبرة بمحاكاة HTTP/IMAP/SMTP وsignal-cli وهمي؛ لا اختبار حي |
| الملفات/المرفقات/الصور/الصوت عبر القنوات | `IN_PROGRESS` | **نسخ الرسائل الصوتية** تلقائياً في Telegram (voice/audio/video_note) وDiscord (مرفقات صوتية) وWhatsApp (صوت) وEmail (مرفقات صوتية) عبر STT المضبوط، بحد 20MB ووسم النص؛ `test_batch_c_core.py` | لا إرسال/استقبال صور أو ملفات عامة في القنوات؛ Slack/Signal/Home Assistant بلا نسخ صوتي؛ عند غياب STT/فشله خطأ واضح بلا إسقاط الرسالة |
| محادثات خاصة ومجموعات وAllowlist وPairing | `TESTED` | سماح لكل بوت/قناة (الفارغ = رفض)، طلبات غير المصرح وزر «سماح»، قواعد مجموعات/ذكر/أوامر/تكرار/حد معدل؛ **اقتران أحادي الاستخدام مجزأ** عبر `/api/pairing` و`/pair` في تلغرام؛ `test_channels.py`، `test_batch_a_platform_api.py`، `test_batch_a_pairing_security.py` | الاقتران ليس تدفق ربط جهاز عام كامل؛ القنوات الجديدة بلا واجهة سماح مستقلة؟ (تُدار عبر `/api/channels/{id}/allow` ولوحة الربط) |
| إدارة الجلسات وربط المحادثة بالوكيل/البوت المناسب | `TESTED` | `BotDispatcher`، `bot_profile_id`/`--bot-profile` مع fallback، بادئات جلسات و`thread_id`؛ `test_bot_dispatcher.py`، `test_telegram_bots_api.py` | الواجهة لا تعرض حقل `bot_profile_id`؛ الجلسات معزولة لكل قناة ولا سياق موحّد عبر القنوات |
| أوامر التحكم وإيقاف/متابعة المهام عن بُعد | `IN_PROGRESS` | `/start` `/help` `/new` و`/pair` في تلغرام؛ إيقاف الدردشة من الواجهة | لا `/stop`/`/cancel` ولا متابعة مهام/خطط/أهداف من القنوات ولا أوامر إدارة عن بعد |
| توحيد سياق المحادثة بين القنوات حسب إعداد المستخدم | `NOT_STARTED` | كل قناة/بوت له جلسة ومفتاح مستقل | لا إعداد ربط/توحيد سياق |
| استقلالية القناة وعزل فشلها | `TESTED` | `ChannelManager` يحيط أخطاء البدء/الإيقاف؛ فشل قناة لا يوقف الخادم؛ `test_channels.py`، `test_connections_api.py`، `test_telegram_multibot_groups.py` | لا مهلة/إعادة محاولة خلفية موحدة لكل قناة |

### 3.10 MCP والإضافات (§12)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| MCP Client عبر STDIO وStreamable HTTP واكتشاف الأدوات | `TESTED` | `mcp.py` (`McpClient` JSON-RPC أسطر/HTTP، `initialize/tools/list/tools/call` SSE/JSON)؛ `test_mcp_unit.py`، `test_mcp_http.py`، интеграционные `test_mcp_api.py`، `test_mcp_http_api.py` | لا WebSocket ولا GET SSE مستقل ولا حذف جلسة؛ لا موارد/مطالبات/عينات MCP |
| إدارة الاتصالات والجلسات وإعادة الاتصال | `IN_PROGRESS` | `McpConfigStore`، `McpManager` start/close/reload, `Mcp-Session-Id`، اختبار اتصال منفصل | لا إعادة اتصال تلقائية ولا تحديث أدوات تلقائي ولا إعادة محاولة خلفية |
| صلاحيات منفصلة وفحص المدخلات والمهلات وإدارة الأسرار | `IN_PROGRESS` | `read` فقط عند `readOnlyHint=true` وإلا `execute` عبر KAI؛ مهلات 6s/30s وحدود 2MB؛ تنقية env/headers (`env_keys/header_keys` فقط)؛ `mcp.json` بصلاحية 0600 أفضل جهد | لا فحص محلي لمخطط الإدخال (يعتمد على الخادم)؛ لا خزنة أسرار/تشفير؛ مسارات MCP معفاة من SSRF؛ لا سجل عمليات دائم؛ لا OAuth |
| خادم MCP أصلي لذاكرة KAI | `TESTED` | `mcp_memory_server.py` (stdio، 4 أدوات، يفتح `kai.db` فقط، يرفض الأسرار)؛ `test_mcp_memory_server.py` | stdout فقط؛ لا HTTP/موارد/تحديث/حذف ذاكرة؛ يتطلب مشاركة مسار البيانات |
| تثبيت/إزالة/تفعيل/تعطيل/تحديث الإضافات وإدارة الإصدارات والاعتماديات | `IN_PROGRESS`/`TESTED` (محلي) | `kai_api/plugins.py` (`PluginManager`، `kai.plugin.v1`، بيان ≤64KB بمفاتيح مسموحة، id regex): تركيب آمن من مجلد/ZIP بحدود 200 ملف/5MB للملف/20MB إجمالاً ورفض zip-slip/الروابط الرمزية/الملفات غير المنتظمة، تمكين/تعطيل/إزالة، حالة في `plugins_state.json`، REST `/api/plugins*` و`kai plugins` و`PluginsPanel`؛ `test_batch_c_core.py`/`api`، `plugins-panel.test.tsx` (10) | لا تنفيذ كود للإضافات (SDK بيان/تعريف فقط) ولا اعتماديات/إصدارات متعددة ولا تحديث/سوق |
| فحص أمان الإضافات وتحديد الصلاحيات وعزلها وSDK وتوثيق API | `IN_PROGRESS` | تحقق بيان صارم ورفض zip-slip/الروابط الرمزية والحدود قبل النسخ الذرّي؛ لا تنفيذ تلقائي؛ `test_batch_c_core.py` | لا عزل OS ولا تنفيذ كود إضافات ولا صلاحيات وقت تشغيل ولا SDK تنفيذي/توثيق API كامل |
| مستودع إضافات مستقبلي | `NOT_STARTED` | ROADMAP يذكره لاحقاً فقط | لا سوق/فهرس |

### 3.11 بيئة التنفيذ والعزل (§13)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| Terminal Backend موحّد لبيئات Local/Docker/WSL/SSH/Remote Linux/Sandboxed | `IN_PROGRESS`/`TESTED` (بمحاكاة) | Local عبر `terminal.py`/`python_runner.py`؛ `terminal_backend` local/Docker/SSH ومحوّلات أوامر (Modal/Daytona/Vercel/Plugin) في `terminal_backends.py`: بناء argv بلا shell، Docker يمنع `host` ويستخدم `network none` افتراضياً بحدود ذاكرة/معالج/pids، SSH يتحقق من المضيف/المفتاح ويستخدم `StrictHostKeyChecking=yes`؛ `test_batch_b_core.py` | لا تشغيل Docker/SSH حقيقي في CI (اختبارات بناء/تحقق ومحاكاة)؛ WSL/Remote Linux غير منفصلين؛ لا حدود موارد للـlocal ولا عزل OS |
| اختيار المستخدم بيئة كل مشروع/مهمة | `NOT_STARTED` | لا كيان مشروع ولا إعداد بيئة تنفيذ | — |
| عزل الملفات والعمليات والمجلدات المسموحة ومنع الأسرار | `IN_PROGRESS` | سجن `file_manager` + `allowed_roots`، مساحة بوت معزولة، بيئة أطفال منقّاة، قتل شجرة العمليات، صلاحيات؛ `test_security.py`، `test_bots_isolation.py` | القيود تطبيقية: `terminal` يستطيع القراءة/الكتابة خارج مساحة العمل بموافقة execute؛ لا عزل OS/حاويات/مستخدم OS منفصل |
| تحديد CPU/RAM ومدة التشغيل والتحكم بالشبكة | `IN_PROGRESS` | مهلة زمنية للأدوات/الجلسات، أولوية منخفضة للعمليات الفرعية (اختبارها موجود) | لا حدود CPU/RAM لكل عملية، لا حصص قرص، لا تحكم عام بالشبكة للـterminal/browser/web_search |
| إيقاف العمليات وتسجيل الأوامر وحفظ المخرجات | `IN_PROGRESS` | مهلة/إلغاء/قتل شجرة، مخرجات في نتائج الأدوات والرسائل وسجل تشغيل المجدول | لا سجل أوامر/مخرجات دائم موحّد لكل تنفيذ؛ الاقتطاع/التنقية يحدّان التفاصيل |
| عدم اعتبار قيود التطبيق بديلاً عن العزل الحقيقي | `IN_PROGRESS` | خلفيات Docker/SSH/المحوّلات تقدم عزلاً/حدوداً اختيارية عند تفعيلها واختبارها بمحاكاة | لا عزل OS افتراضي لكل الأدوات ولا تحكم شبكة عام؛ يبقى اختيار الخلفية وإعدادها مسؤولية المشغّل |

### 3.12 المتصفح والتحكم بالحاسوب (§14)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| فتح المتصفح وإدارة الصفحات/التبويبات/النوافذ والتنقل | `IN_PROGRESS` | `BrowserTool` يفتح صفحة Chromium واحدة ويقرأ النص/العنوان/الرابط | صفحة عالمية واحدة مشتركة بين الجلسات؛ لا إدارة تبويبات/نوافذ/نوافذ منبثقة |
| النقر والكتابة وقراءة العناصر والتنقل | `IN_PROGRESS` | إجراءات click/type/text بمحددات CSS ومهلة | لا قراءة شجرة وصول/عناصر منظمة، لا انتظار ذكي، لا تحويل نقر/كتابة إلى عناصر موثوقة |
| لقطات شاشة/تنزيل/رفع/جلسات منفصلة | `TESTED` (لقطات ومعاينات) و`IN_PROGRESS` (تنزيل/رفع/جلسات) | `browser_screenshots=true` (افتراضي) يلتقط لقطات المتصفح بعد open/click/action screenshot و`computer_use` يسجّل لقطاته، وتُخزَّن في `data_dir/media` بحد 50/جلسة مع رابط منقّى؛ `GET /api/sessions/{id}/previews` (الأحدث أولاً، بلا مسارات مطلقة، 404 لجلسة مجهولة)، `GET /api/media/files/{name}` (مصادقة، أسماء/امتدادات آمنة، رفض traversal/الروابط الرمزية، `nosniff`)، ولوحة `PreviewsPanel`/`previews.ts`؛ `test_batch_d_core.py`/`api`، `previews-panel.test.tsx` (9) | لا تنزيل/رفع/تبويبات/جلسات متصفح معزولة؛ المعاينة لقطات محفوظة وليست بثاً حياً؛ لا لقطات جديدة للوحة المعاينة |
| إدارة تسجيل الدخول الآمن وإظهار ما يفعله الوكيل | `IN_PROGRESS` | الصلاحيات تعرض ملخص الأداة/المعاملات؛ approve execute | لا خزنة جلسات/بيانات اعتماد متصفح ولا تدفق تسجيل دخول؛ المستخدم لا يرى بثاً مرئياً للمتصفح |
| التحكم بالواجهة الرسومية (ماوس/لوحة مفاتيح/تعرف شاشة/مراقبة تطبيق/إيقاف فوري) | `IN_PROGRESS`/`TESTED` (محاكاة) | أداة `computer_use` اختيارية معطّلة افتراضياً بمستوى `dangerous` وقوائم منع وحدود إجراء/منطقة/وقت وحفظ لقطات اختياري يسجّل معاينات الجلسة؛ `test_batch_b_core.py`، `test_batch_d_core.py` | لا واجهة سطح مكتب حقيقية مختبرة في CI؛ لا إيقاف فوري شامل؛ المعاينات لقطات محفوظة |

### 3.13 الصوت والوسائط (§15)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| Speech to Text وText to Speech ومكالمة صوتية وVAD ومقاطعة واختيار صوت/لغة | `IN_PROGRESS` | أدوات TTS (`text_to_speech`) وSTT (`transcribe_audio`) عبر مزوّد متوافق مع OpenAI، إعداد `media_providers` عبر `/api/media/config` ولوحة الوسائط، حفظ في `data_dir/media`؛ `test_batch_b_core.py`/`api` | لا مكالمة صوتية حية ولا VAD/مقاطعة ولا صوت محلي مضمّن؛ يتطلب إعداد مزوّد خارجي |
| تحويل الرسائل الصوتية إلى نص ودعم مزودات محلية/خارجية | `TESTED` (بمزوّد مُعدّ) | نسخ صوتي تلقائي في Telegram/Discord/WhatsApp/Email عبر STT المضبوط، حد 20MB، وسم النص في المحادثة، خطأ واضح عند غياب STT؛ `test_batch_c_core.py` | Slack/Signal/Home Assistant غير مربوطة؛ لا مزوّد محلي مضمّن؛ الاختبارات بمزوّد وهمي |
| تحليل الصور والمستندات وPDF والصوت والفيديو والمرفقات | `IN_PROGRESS` | توليد الصور (`generate_image`) وتحويل النص صوتياً وتفريغ الصوت؛ رفع الملفات إلى `workspace/uploads` بحد 25MB | لا تحليل/فهم للصور/PDF/فيديو ولا OCR ولا محتوى متعدد الوسائط في الرسائل |
| ربط نتائج التحليل بالمحادثة | `IN_PROGRESS` | نتائج أدوات الوسائط تُسجّل كأدوات/ملفات في `data_dir/media` ويمكن للوكيل ذكرها؛ النصوص الصوتية المنسوخة تُمرَّر للمحادثة بوسم واضح | لا عرض وسائط غني داخل المحادثة ولا ربط مصادر/تحليل مستندات |

### 3.14 واجهة KAI Desktop (§16)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| Sidebar/Chat/Agent Mode/Model Selector/Bot Selector/New Chat/History/Search/Attachments/Tool Activity | `TESTED` | `Sidebar.tsx`، `ChatView.tsx`، `BotSwitcher.tsx`، منتقي النموذج في الشريط، رفع المرفقات، شرائح الأدوات؛ اختبارات Vitest وE2E | — |
| Voice وTask Progress وApproval Center وNotifications | `IN_PROGRESS` | تقدم الخطط/الأهداف/المهام داخل لوحاتها، بطاقات موافقة داخلية، toast، WS للمهام | لا صوت (زر/عنوان فقط)؛ لا مركز موافقات موحد؛ لا مركز إشعارات/جرس؛ لا عرض تقدم خلفي لحظي |
| RTL عربي وLTR إنجليزي وDark/Light/System وحركات هادئة واختصارات وCommand Palette وStreaming/Markdown/Code Highlighting/نسخ وتنزيل | `TESTED` | `i18n.tsx` (تطابق مفاتيح)، `Sidebar`/`Settings`، `CommandPalette`، `ChatView` markdown+highlight+copy+export؛ `i18n.test.tsx`، `components.test.tsx`، `command-palette.test.tsx`، E2E لغة/ثيم | التنقل الحي بين RTL/LTR مختبَر؛ التصميم متجاوب مع كسر 900px CSS و860px JS مقصود |
| عرض الوكلاء الفرعيين وحالاتهم | `NOT_STARTED` | لا مكوّن يعرض الوكلاء الفرعيين أثناء العمل أو نتائجهم منفصلين | الأدوات الفرعية تظهر كنتيجة أداة فقط |
| عرض مصادر الإجابات وسجل التنفيذ | `IN_PROGRESS` | Evidence block (ليس مصادر ويب/اقتباسات)؛ شرائح الأدوات والاستدلال؛ لا صفحة سجل | لا عرض مصادر/مراجع من الويب ولا سجل تنفيذ دائم/صفحة Audit Logs |
| صفحات النظام الـ24 | `IN_PROGRESS` | التفصيل في الجدول التالي؛ أُضيفت عروض workspace/rooms/terminal/bench إلى جانب insights/plugins/learning/access/media/previews/import/PWA؛ 20 عرضاً | 6 صفحات NOT_STARTED (Dashboard, Agents, Projects, Browser, Files, Audit Logs) و6 جزئية (Goals, Scheduler, Providers, MCP, System Monitor, Security) |
| مبدأ عدم إنشاء صفحة لمجرد وجودها | `IMPLEMENTED` | كل عرض قائم مربوط بخدمة حقيقية؛ البطاقات القادمة معطّلة بلا أزرار | — |

**ملاحظة الدفعة الرابعة (CLI/TUI) وWave D وWave E:** `189855b` أضاف CLI/TUI؛ ثم موجة التكافؤ وWave D (`76120d7`, `ff3b05f`, `56f009c`)؛ ثم Wave E (شجرة العمل فوق `f571a92`) أضافت مساحة عمل البوتات والغرف ولوحة الطرفية ومبدّل النموذج/التفكير وإعدادات الاستخدام/معاينة النسخ/الاختصارات ولوحة Bench والذاكرة الذكية وCurator. اختبارات الويب الآن 325 Vitest/40 ملفاً و9 E2E (لم تتغير اختبارات E2E) مع فحص حي لواجهة Playwright على 1440×900 و390×844. اللقطات: 53 صورة؛ 12 أُعيد التقاطها و10 جديدة (`23`–`27` ar/en)، والقديمة (`01`–`03`, `05`–`07`, `13`–`22` عدا `21`/`22`) لم تُعد؛ لا لقطة خاصة بلوحة «المعاينة».\n
**جرد صفحات النظام الـ24 مقابل العروض الفعلية:**

| الصفحة المطلوبة | الحالة الفعلية | الدليل/البديل |
|---|---|---|
| Dashboard | `NOT_STARTED` | لا لوحة رئيسية؛ تفتح الواجهة على المحادثة |
| Chat | `TESTED` | `chat` + `ChatView` |
| Agents | `NOT_STARTED` | لا صفحة وكلاء؛ البوتات منفصلة والتفويض أداة |
| Bots | `TESTED` | `bots` + `BotsPanel` |
| Skills | `TESTED` | `skills` + `SkillsPanel` |
| Memory | `TESTED` | `memory` + `MemoryPanel` (4 تبويبات) |
| Tasks | `TESTED` | `tasks` + `TasksPanel` |
| Goals | `IN_PROGRESS` | تبويب داخل `PlansPanel` وليس صفحة مستقلة |
| Scheduler | `IN_PROGRESS` | مدمج في Tasks وليس صفحة/إعداداً مستقلاً |
| Models | `TESTED` | `models` + `ModelsPanel` |
| Providers | `IN_PROGRESS` | مدمج في `ModelsPanel` بلا صفحة مستقلة |
| Tools | `TESTED` | `tools` + `ToolsPanel` |
| MCP | `IN_PROGRESS` | قسم داخل `ToolsPanel` وليس صفحة مستقلة |
| Plugins | `TESTED` | `plugins` + `PluginsPanel` (تركيب آمن من مجلد/ZIP، تمكين/تعطيل/إزالة، بلا تنفيذ تلقائي) |
| Connections | `TESTED` | `connections` + `ConnectionsPanel` |
| Projects | `NOT_STARTED` | لا صفحة/كيان مشاريع |
| Browser | `NOT_STARTED` | أداة وكيل فقط بلا صفحة عرض/تحكم |
| Terminal | `TESTED` | لوحة الطرفية السفلية في مساحة العمل: شجرة جهاز ← مجلد ← جلسة، WebSocket + REST fallback، محلي/SSH؛ `TerminalPanel`/`terminal-panel.test.tsx`، `/api/terminals/*` |
| Files | `NOT_STARTED` | لا مستعرض ملفات في الواجهة |
| System Monitor | `IN_PROGRESS` | بيانات `/api/system` في تبويب «عام» بالإعدادات فقط |
| Audit Logs | `NOT_STARTED` | لا API/صفحة سجل تدقيق |
| Security | `IN_PROGRESS` | تبويب «الأمان» في الإعدادات (سياسات auto_approve/إعدادات) وليس مركز أمان |
| Usage & Costs | `TESTED` | عرض `insights` + `InsightsPanel` وتحليلات 7/30/90 يوماً عبر `GET /api/insights` (بلا صفحة تكلفة منفصلة/تصدير) |
| Settings | `TESTED` | `settings` + `SettingsPanel` (8 تبويبات) |
| Insights | `TESTED` | `insights` + `InsightsPanel` (`/api/insights`) |
| Learning | `TESTED` | `learning` + `LearningPanel` (حالة الحلقة ومسودات المهارات/مراجعة الذاكرة مع موافقة/رفض) |
| Access | `TESTED` | `access` + `AccessPanel` (عقود الموافقة `/api/approval-leases` والاقتران `/api/pairing`) |
| Media | `TESTED` | `media` + `MediaPanel` (إعداد مزوّدي الصورة/TTS/STT وحالة الملفات عبر `/api/media/*`) |
| Previews (تبويب لقطات/متصفح) | `TESTED` (لقطات محفوظة) | `previews` + `PreviewsPanel` + `previews.ts`؛ يعرض لقطات الجلسة المحفوظة (حتى 50) عبر `GET /api/sessions/{id}/previews` ويحمّل الصور بأمان عبر `/api/media/files/{name}`؛ `previews-panel.test.tsx` (9)، `test_batch_d_core.py`/`api`؛ لقطات محفوظة لا بث حي/تفاعل مع متصفح الجلسة؛ لا لقطات UI جديدة للوحة |
| Workspace (مواضيع البوتات) | `TESTED` | عرض مساحة عمل البوتات بمواضيع وحالات حية وأرشفة/استعادة وخط زمني ولوحة تفاصيل (`DetailsPanel`، `workspace-threads.test.tsx`، `23-workspace-{ar,en}.png`) |
| Rooms (غرف متعددة البوتات) | `TESTED` | `rooms` + `RoomsPanel`: أعضاء، رسائل، @bot، ذاكرة مشتركة، SSE، revision 409 (`rooms-panel.test.tsx`، `24-rooms-{ar,en}.png`) |
| Bench | `TESTED` | `bench` + `BenchPanel`: تشغيل suite محلية mock/live ومقارنة انحدار (`bench-panel.test.tsx`، `26-bench-{ar,en}.png`) |
| (إضافي) Design System | `TESTED` | `design` + `DesignSystemPanel` |

### 3.15 إدارة المشاريع وبيئة المطور (§17)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| Workspaces وفتح مشروع وفهم هيكله | `IN_PROGRESS` | مساحة عمل واحدة لكل `AppContainer` مع إمكانية `workspace/--workspace` وسجن ملفات وبوتات | لا كيان مشروع/تعدد مشاريع/فتح مشروع من UI ولا تحليل هيكل مدمج (الوكيل يستخدم file_manager) |
| Git Integration وBranch Management وWorktrees | `IN_PROGRESS` | `git`: status/diff/log/branch الحالي/show/add/commit | لا إنشاء/تبديل/دمج فروع ولا worktrees ولا push/PR |
| File Explorer وTerminal وCode Editor Integration | `IN_PROGRESS` | أدوات file_manager/terminal فقط للوكيل | لا مستعرض ملفات/طرفية/محرر مدمج في الواجهة |
| LSP Integration | `NOT_STARTED` | ROADMAP يذكره للتأجيل | — |
| Test Runner وBuild Runner وDiff Viewer وPreview | `IN_PROGRESS` | يمكن للوكيل تشغيل الاختبارات/البناء عبر terminal/python_runner؛ `git diff` نصي | لا عدّاء اختبارات/بناء/عارض diff/preview كخدمات أو واجهة |
| Logs وProject Context وProject Memory | `IN_PROGRESS` | قراءة ملفات/سجلات عبر الأدوات؛ نطاق `project` في الذاكرة مع `project_path` و`session_id` | لا تجميع سجلات مشروع ولا سياق مشروع تلقائي ولا ربط ذاكرة المشروع بكيان مشروع/واجهة |

### 3.16 الأمان والخصوصية (§18)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| Permission System رباعي المستويات | `TESTED` | `permissions.py` (read/write/execute/dangerous) + `permission_for` حسب المعاملات + auto_approve + hard deny | المستويات تُدار بالسلاسل؛ لا أدوار مستخدمين ولا سياسات لكل مشروع |
| Approval Center وربط الموافقة بالعملية | `TESTED` | موافقات WS و`ChatView` (اسم الأداة، المستوى، الوصف، المعاملات) وأزرار تلغرام مربوطة بصاحب الطلب؛ رفض افتراضي عند غياب موافق/مهلة | لا مركز موافقات موحد لكل القنوات/المهام؛ لا موافقة مُبلَّغة لاحقاً لمهمة خلفية |
| Secret Manager وCredential Encryption | `IN_PROGRESS` | إخفاء المفاتيح في API/UI، منع إرجاع التوكنات، تنقية الأسرار، صلاحيات ملف 0600 أفضل جهد لبعض الملفات | لا تشفير/خزنة نظام؛ `providers.json`/`mcp.json`/`telegram.json` نصية |
| Token Redaction | `TESTED` | `redact_secrets`/`contains_secret`، قناع توكن تلغرام، تنقية MCP/scheduler/webhook، اختبارات أمن وتلغرام وذاكرة | تنقية نصية أنماط فقط؛ لا ضمان ضد كل صيغة سر |
| Audit Trail | `IN_PROGRESS` | `PermissionEngine.audit` (ذاكرة)، `runs` للمجدول، `last_error` للمكونات | غير دائم/غير محدود/بلا API أو UI ولا يشمل كل العمليات |
| Workspace Restrictions | `TESTED` | سجن `file_manager`، `allowed_roots`، جذر البوت، رفض symlink/الهروب، منع حذف/نقل الجذر؛ `test_security.py`، `test_bots_isolation.py`، `test_skills*` | `terminal`/`python_runner` يستطيعان الوصول لمسارات خارج المساحة بموافقة execute؛ ليس عزل OS |
| Network Restrictions | `IN_PROGRESS` | حارس SSRF على `http_request` فقط + منع بروكسي env؛ Docker terminal يمنع شبكة host ويستخدم `none` افتراضياً عند تفعيله | لا حظر شبكي عام لـterminal/python/browser/web_search (local) ولا قائمة نطاقات مسموحة |
| SSRF Protection | `TESTED` | `http_request.py`: http/https فقط، رفض الأسماء المحلية وكل IP غير عام بعد DNS، تحويلات يدوية 5 مع إعادة فحص وإزالة اعتماد عند تغير المضيف، `http_allow_private` افتراضياً false؛ 55 اختباراً | سباق DNS rebinding غير مغلق (لا تثبيت IP)؛ الإذن الخاص API فقط؛ المتصفح غير مشمول |
| Prompt Injection Defense | `IN_PROGRESS` | تعليمات نظام تعتبر مخرجات الأدوات/الويب/الملفات بيانات غير موثوقة؛ عزل مهارات وفحص أدوات؛ تنقية | لا كاشف/تعقيم مخصص لمخرجات الأدوات أو محتوى ويب قبل السياق؛ لا اختبار حقن شامل |
| Approval Leases وPairing | `TESTED` | عقود موافقة للكتابة/التنفيذ فقط (لا خطرة) قابلة للإبطال الفردي/الشامل وتُطبق في `PermissionEngine` وتُحفظ في `approval_leases`؛ اقتران أحادي الاستخدام مجزأ مع `/pair` في تلغرام و`/api/pairing`؛ `test_batch_a_platform_api.py`، `test_batch_a_pairing_security.py` | لا أدوار مستخدمين/سياسة لكل مشروع؛ رمز عقد الموافقة متاح لمن يستطيع الوصول للـREST/الجلسة |
| Plugin Security | `IN_PROGRESS`/`TESTED` (تحقق التركيب) | `kai_api/plugins.py`: بيان `kai.plugin.v1` ≤64KB بمفاتيح مسموحة، حدود 200 ملف/5MB/20MB، رفض zip-slip/الروابط الرمزية/غير المنتظم، تمكين/تعطيل/إزالة، لا تنفيذ تلقائي؛ `test_batch_c_core.py`/`api`، `plugins-panel.test.tsx` | لا تنفيذ كود للإضافات ولا عزل OS ولا صلاحيات وقت تشغيل ولا سوق؛ SDK وصفي محلي |
| MCP Security | `IN_PROGRESS` | أذونات لكل أداة، تنقية env/headers، بلا shell، حدود حجم/مهلة، `mcp.json` 0600 | لا تشفير أسرار ولا OAuth ولا فحص SSRF ولا تدقيق دائم لنداءات MCP |
| Browser Security | `IN_PROGRESS` | فتح http/https فقط، تفعيل execute للموافقة، قراءة النص read | لا عزل جلسات/ملفات تعريف/خزنة دخول ولا حماية SSRF لإعادة التوجيه/الموارد |
| Rate Limits | `IN_PROGRESS` | Webhook 30/دقيقة لكل رمز بالذاكرة، تلغرام 20/دقيقة لكل (دردشة، مستخدم)، وحد معدل لكل قناة جديدة حسب `rate_limit`/`rate_window` (في الذاكرة) | لا حد عام على REST/WS/chat ولا تخزين موزع/دائم للحدود |
| Session Isolation | `TESTED` | ملكية جلسات البوتات و403 عبر HTTP/WS، عزل مساحة/مهارات/أدوات البوت، إخفاء جلسات subagent، فحص Origin للـWS؛ `test_bots_isolation.py`، `test_review_security.py` | نطاق الجلسات في الذاكرة العامة يعتمد على scope/path لا على عزل قاعدة مستقلة |
| Backup & Restore / Recovery | `TESTED` | استرداد `interrupted` عند الإقلاع/الإغلاق ومعاينة `recovery_report`؛ CLI `kai backup <zip>` و`kai restore <zip> --yes` بصيغة `kai.backup.v1` مع بصمات SHA-256 و`integrity_check`؛ **`GET /api/backup/preview` معاينة قراءة فقط** (`kai.backup.preview.v1`)؛ `test_recovery.py`، `test_backup_restore_cli.py`، `test_batch_e_workspace.py`/`api` | إنشاء/استعادة النسخ CLI فقط بلا تشفير/جدولة/استبقاء؛ preview لا ينشئ نسخة؛ CLI فقط لاستبدال الملفات |
| Emergency Stop | `IN_PROGRESS` | إيقاف تشغيل المحادثة (WS cancel/زر Stop)، pause/stop للخطط والأهداف، pause للمهام | لا زر إيقاف طوارئ عام يوقف كل الوكلاء/المهام/العمليات فوراً |

### 3.17 المراقبة والإحصائيات (§19)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| CPU/RAM/GPU/VRAM/Disk/Network | `IN_PROGRESS` | `collect_system_info`: نظام/Python/عدد أنوية/قرص/ذاكرة RAM عبر psutil إن توفرت (وإلا null)؛ `/api/system` | لا CPU load ولا GPU/VRAM ولا Network؛ psutil غير مصرّح بها كاعتمادية في `kai-tools` |
| Active Agents وRunning Tasks وModel Latency | `IN_PROGRESS` | `scheduler_running` وعدد البوتات في `/api/system`؛ زمن استجابة اختبار المزود | لا قائمة وكلاء نشطين/مهام جارية عبر API/UI ولا قياس زمن استدعاء النماذج للطلبات |
| Token Usage وCost Estimation | `TESTED` | أحداث `usage`/`done`، `run_costs`، `/api/cost/summary`، عرض التكلفة؛ `test_pricing_cost.py`، `test_cost_telemetry_api.py`، `components.test.tsx` | تسعير يدوي؛ لا صفحة استخدام/تكلفة مستقلة ولا تصفية زمنية |
| Tool Usage وError Rate وTask Success Rate | `IN_PROGRESS` | `GET /api/insights` ولوحة Insights و`kai insights` تعرض تحليلات الاستخدام/التكلفة/الأدوات لفترات 7/30/90 يوماً؛ جدول `tool_usage`؛ سجل حالات runs للمجدول | لا معدل أخطاء/نجاح مهام شامل ولا سجل زمني كامل لكل نداء أداة ولا تصدير |
| Session Statistics وAudit Events | `IN_PROGRESS` | `/api/system` يعيد `memory_stats` (جلسات/رسائل/ذكريات/ملخصات)؛ `PermissionEngine.audit` بالذاكرة | لا جرد جلسات نشطة/زمن استجابة/أحداث تدقيق معروضة أو محفوظة |
| عدم عرض أرقام افتراضية كأنها فعلية | `TESTED` | `ram=None` عند غياب psutil؛ التكلفة غير المعروفة تظهر «غير معروفة»؛ لا قيم وهمية في API؛ اختبارات الواجهة تتحقق | — |

### 3.18 التثبيت والتحديث والتوزيع (§20)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| Windows Installer | `IMPLEMENTED` | `apps/desktop/src-tauri/tauri.conf.json` (هدف NSIS)، ملف `KAI_0.1.0_x64-setup.exe` (نحو 3.5MB) موجود في مجلد البناء | لم يُثبَّت ويُشغَّل في هذا التدقيق؛ لا توقيع/تحقق نشر |
| Linux Installer وmacOS Installer | `IN_PROGRESS` | `scripts/install.sh` من المصدر؛ سكربت بناء `scripts/desktop-build-linux-macos.sh` وسير عمل `.github/workflows/desktop-linux-macos.yml` (matrix Ubuntu/macOS)؛ إرشادات `docs/DISTRIBUTION.md` | لا حزم AppImage/deb/dmg/pkg مبنية/موقّعة هنا لعدم توفر أدوات Tauri/Rust على Linux/macOS؛ السير غير موقّع ولا يرفع إصداراً |
| Portable Mode وUSB Mode | `IN_PROGRESS` | `KAI_DATA_DIR`/`--data-dir` و`--workspace` يتيحان وضع البيانات على USB/مجلد محمول | لا حزمة محمولة/مثبت portable ولا فحص/تحديث مستقل |
| Offline Installation | `IN_PROGRESS` | التشغيل المحلي مع Ollama بلا مفتاح؛ فحوصات الشبكة mock في الاختبارات | التثبيت يحتاج pip/npm/إنترنت ما لم تُحضَّر حزم مسبقاً؛ لا حزمة offline موثّقة |
| Dependency Manager وModel Manager | `IN_PROGRESS` | `scripts/install.*`, `pyproject.toml`؛ `kai models` و`kai setup [--check] [--model ...]` وModelsPanel وكتالوج المزودين وإضافة/حذف مزودين ومفاتيح متعددة | لا مدير اعتماديات للتشغيل ولا سحب/حذف نماذج Ollama ولا `kai setup` يحمّل النماذج |
| Backup/Restore | `TESTED` | CLI `kai backup <zip>` و`kai restore <zip> --yes`؛ `packages/kai-api/kai_api/backup.py` (`create_backup`/`restore_backup`/`inspect_backup`)؛ حد 100 مدخل/1MB manifest/512MB مدخل ورفض المسارات/الروابط/التكرار/التشفير؛ **`GET /api/backup/preview`** يعيد `kai.backup.preview.v1` (included/excluded/warnings/total_bytes) بلا كتابة؛ `test_backup_restore_cli.py`، `test_batch_e_workspace.py`/`api` | CLI فقط للإنشاء/الاستعادة؛ الأرشيف غير مشفّر وجزئي (لا أسرار/skills/workspace)؛ المعاينة قراءة فقط |
| Migration | `TESTED` | `kai_core/migrations.py` (`schema_migrations`, `Migration`, `apply_migrations`, `MigrationError`)؛ `kai.db` إصدارات 1..7 (`reliability_learning_tables`, `turn_receipts_previews`, `workspace_threads_rooms`, `memory_intelligence_skills_bench`)، `plans.db` 1..3 (`subagent_runs`)، `scheduler.db`/`tasks.db` 1..4 (`delivery_ledger`, `delivery_retry`)؛ ترقية قواعد قديمة دون فقدان صفوف؛ `test_db_migrations.py` (موسّع لهجرات 5–7) | هجرات أمامية فقط بلا rollback تلقائي/نسخ إلزامي قبل الترقية؛ `kai-bots` بهجرته القديمة |
| Automatic Updates مع خيار تعطيل وUpdate Rollback | `TESTED` (التنزيل/الاستخراج المتحكم) و`IN_PROGRESS` (الاستبدال/التراجع) | `kai update --check` للقراءة فقط؛ `kai update --install --yes` يختار asset المنصة، يتحقق من checksum إن وُجد، يرفض traversal/الروابط الرمزية، بحدود 200MB/2000 ملف/500MB، ويستخرج ذرياً إلى `<data_dir>/updates/<version>` مع `current.json`؛ `test_batch_c_core.py` | لا استبدال في المكان للتثبيت الجاري ولا rollback تلقائي/توقيع إلزامي (checksum إن وُجد فقط) ولا تفعيل/تعطيل من الواجهة |
| Version Management | `IMPLEMENTED` | إصدار `0.1.0` موحّد في الحزم/الواجهة/Tauri، `kai version`، CHANGELOG | لا سياسة إصدارات/توافق مثبتة في CI |
| Code signing/notarization | `NOT_STARTED` | إرشادات فقط في `docs/DISTRIBUTION.md` (متغيرات Apple/Windows وأسرار CI)؛ لا شهادات مدفوعة/تصديق فعلي | التوقيع الحقيقي يحتاج حسابات Apple/Windows وشهادات وأسرار CI وأجهزة بناء خارجية |
| PWA / Mobile | `IN_PROGRESS` | PWA قابلة للتثبيت: `manifest.webmanifest` (ar/rtl/standalone) وأيقونات 192/512/maskable و`sw.js` يخزن القشرة الثابتة فقط ولا يخزن `/api` أو `/ws` وحراسة عدم اتصال وزر تثبيت؛ `pwa.test.tsx` (7) | لا تطبيقات iOS/Android في المتاجر ولا نشر متاجر؛ PWA تحتاج HTTPS (أو localhost) للتثبيت |
| Diagnostic Tool | `TESTED` | `kai doctor [--json]` يفحص التثبيت/قاعدة البيانات/Ollama/حالة تلغرام دون شبكة أو توكن؛ `test_cli_telegram...doctor` | لا تشخيص لـMCP/قنوات رغم حالة بسيطة في API؛ لا جمع حزمة تشخيص |
| العمل المحلي دون خادم مدفوع مع خيار سحابي | `TESTED` (بلا حيّ) | Ollama محلي + E2E بمزود سكربت + مزودات سحابية اختيارية؛ اختبارا Ollama الحيان متخطيان افتراضياً | لم يُجرَ تحقق حي مع Ollama في هذا التدقيق |

### 3.19 واجهة CLI (§21)

| الأمر المقترح | الحالة | الدليل/الواقع |
|---|---|---|
| `kai` | `TESTED` | بلا وسائط داخل TTY (`KAI_NO_TUI` غير مضبوط و`TERM != dumb` وstdin/stdout طرفية) يفتح TUI كاملة؛ خارج TTY يعرض المساعدة المنسّقة دون تعليق؛ `kai --help` مساعدة بهوية KAI ومجموعات وشعار ≤80 عموداً؛ `test_cli_professional.py`، `test_tui_cli.py`؛ حلقة TTY الفعلية غير مختبرة آلياً؛ تُختبر نواة TUI واللقطات وربط الإطلاق ومحاكاة الأحداث فقط |
| `kai setup` | `TESTED` | `setup [--check / --model PROVIDER:MODEL] [--json]`؛ `--check` للقراءة فقط بلا كتابة؛ يرفض نموذج Ollama غير المثبّت عند اتصال Ollama؛ يحفظ النموذج عبر `update_settings`؛ اختيار تفاعلي عند TTY؛ `test_cli_commands.py` (فحص/اختيار/إدخال تفاعلي)؛ لا يهيّئ مفاتيح API أو مزودين جدداً؛ الاختيار التفاعلي غير مختبر على TTY حقيقي |
| `kai doctor` | `TESTED` | `doctor [--json]`؛ اختبارات CLI |
| `kai status` | `TESTED` | لوحة حالة حقيقية للقراءة فقط (`status [--json]`): إصدار، مسارات، نموذج نشط، Ollama بمهلة قصيرة، تلغرام، عدّادات حقيقية من SQLite/السجلات؛ لا تنشئ/تعدّل ملفات؛ `test_cli_commands.py`؛ تقرأ الحالة المحلية؛ لا تفحص صحة البوابة (لذلك `kai gateway`) ولا تكشف أسراراً |
| `kai model` | `NOT_STARTED` | الاسم المفرد غير موجود؛ البديل CLI `kai models [list / active / test]` وأمر TUI `/model`؛ لم يُضف أمر `model` مفرد مطابق للمواصفات |
| `kai models` | `TESTED` | `list/set/test`؛ اختبارات نماذج/CLI |
| `kai tools` | `TESTED` | `tools [list] [--json]` يسرد 16 أداة مسجلة (15 في السجل الافتراضي + `delegate_task`) بصلاحياتها ووصفها؛ `test_cli_commands.py`؛ للقراءة فقط؛ لا يستدعي أدوات |
| `kai agents` | `NOT_STARTED` | لا أمر؛ يوجد `bots`/`plan`/`goal` |
| `kai skills` | `TESTED` | `list/catalog/show/install/update/enable/disable/uninstall/improve` + إصدارات/rollback لمهارات المستخدم عبر Curator؛ `test_cli_skills_actions`، `test_batch_e_intelligence.py` |
| `kai memory` | `TESTED` | `memory [stats / search <query> / list / reflect / backfill] [--limit 1..50] [--kind] [--scope] [--days] [--json]`؛ قراءة/reflect/backfill مع `MemoryStore` الحقيقي؛ `test_cli_commands.py`، `test_batch_e_intelligence.py`؛ لا add/edit/delete/review كاملة عبر CLI؛ reflect/backfill يحتاجان إعداد نموذج/embeddings |
| `kai tasks` | `TESTED` | `tasks [list] [--json]` يقرأ المهام الحقيقية من `scheduler.db` (المعرف/الاسم/الجدولة/الحالة/التشغيل القادم)؛ `test_cli_commands.py`؛ للقراءة فقط؛ الإنشاء/التعديل عبر REST/الواجهة/TUI `/cron` |
| `kai goals` | `TESTED` | `kai goal start/list/show` (اسم مفرد) + `resume/pause/stop <id>` مع اختبارات CLI للأهداف والاسترداد؛ لا delete/edit |
| `kai schedule` | `TESTED` | `schedule [list] [--json]` يعرض جدولة المهام الحقيقية (نفس مصدر `tasks`)؛ `test_cli_commands.py`؛ للقراءة فقط؛ لا presets/مناطق زمنية |
| `kai gateway` | `TESTED` | `gateway [status] [--json]` يفحص `GET /api/health` المحلي بمهلة ~0.8s و`trust_env=False` ويعرض التشغيل/الإصدار/السبب؛ `test_cli_commands.py`؛ لا يشغّل البوابة (`kai serve`)؛ يعتمد إعداد المضيف/المنفذ أو `KAI_GATEWAY_HOST`/`PORT` |
| `kai connections` | `TESTED` | `connections [status] [--json]` يعرض حالة القنوات من الإعداد المحلي دون توكنات (المتاحة + SMS/Matrix/Teams غير المتاحة)؛ `test_cli_commands.py`؛ لا يعني أن البوابة تعمل |
| `kai plugins` | `TESTED` | `plugins [list / install <path> / enable <id> / disable <id> / uninstall <id>] [--overwrite] [--json]`؛ تركيب آمن من مجلد/ZIP وبلا تنفيذ تلقائي؛ `test_batch_c_core.py`/`api` |
| `kai insights` | `TESTED` | `insights [--days 7/30/90] [--json]` يعرض تحليلات الاستخدام/التكلفة/الأدوات من `/api/insights`؛ `test_batch_c_core.py`/`api` |
| `kai rpc` | `TESTED` | `rpc <script> [--args JSON] [--allow-execute] [--allowed-tools ...] [--timeout N] [--json]` يشغّل سكربت RPC معزولاً بلا سياق محادثة؛ قراءة فقط افتراضياً؛ `test_batch_a_subagents_rpc.py`/`platform_api` |
| `kai instincts` | `TESTED` | `instincts list [status] [--json]` و`instincts review <id> <active/rejected> [--json]` لإدارة الحدوس؛ `test_batch_e_intelligence.py`/`api` |
| `kai bench` | `TESTED` | `bench [--suite local] [--limit N] [--mock/--live] [--json]` تقييم محلي mock افتراضي بلا إنترنت أو live مع مقارنة انحدار؛ `test_batch_e_intelligence.py`/`api` |
| `kai retry` | `TESTED` | `retry <session_idpos\|--session ID> [--text ...] [--model ...] [--json]` يعيد آخر دور بمحاولة جديدة مع `effect_fence` (الأداة الناجحة تعيد نتيجتها المحفوظة بلا تكرار الأثر)؛ `test_batch_d_core.py`/`api` |
| `kai logs` | `TESTED` | `logs [--lines 1..500] [--json]` يقرأ آخر أسطر أحدث ملف سجل موجود (`KAI_LOG_FILE`، `logs/kai.log`، `kai.log`، `logs/server.log`، `*.log`)؛ عند غياب الملف يعرض رسالة صريحة أن التسجيل على القرص غير مفعّل؛ `test_cli_commands.py`؛ يعرض آخر ملف فقط؛ لا يفعّل التسجيل على القرص ولا يحفظ سجلات جديدة |
| `kai config` | `TESTED` | `config [show / get <key> / set <key> <value>] [--json]`؛ `show`/`get` يقرآن الإعدادات الفعلية مع تقنيع المفاتيح/القيم الحساسة `[REDACTED]`؛ `set` يقبل مفاتيح `EDITABLE_SETTINGS` فقط بتحقق صارم ويحفظ عبر `update_settings`؛ `--quiet` يكتم نجاح `set`؛ `test_cli_commands.py` (2 اختبار)؛ لا يضيف مفاتيح غير قابلة للتعديل؛ يعيد قيماً مقنّعة؛ لا يعدّل ملف الإعدادات يدوياً بل عبر مسار الحاوية |
| `kai completion` | `TESTED` | `completion powershell/bash/zsh [--json]` يولّد سكربت إكمال حقيقياً يشمل الأوامر والخيارات الجديدة (bash يُفحص بـ`bash -n`)؛ صدفة غير مدعومة ترجع 2؛ `test_cli_professional.py`؛ لا يدعم fish أو صدفات أخرى |
| `kai tui` | `TESTED` (اللقطات/المنطق) و`IMPLEMENTED` (حلقة TTY) | `tui [--snapshot --screen dashboard/chat/tools --width N --height N --plain]`؛ داخل TTY يشغّل الواجهة التفاعلية، وبلا TTY يعرض لقطة نصية آمنة؛ `test_tui_cli.py`، `test_tui_core.py`، `test_tui_runtime.py`؛ حلقة TTY التفاعلية الكاملة غير مختبرة آلياً؛ `rich>=13.0` معلومية جديدة؛ لا حقن `/steer` وسط التشغيل ولا دعم `/reasoning`/`/fast`/`/voice`/`/kanban` |
| `kai help` / `kai --help` | `TESTED` | مساعدة مجمعة ثنائية اللغة بهوية KAI (شعار ASCII، إصدار، مجموعات، ≤80 عموداً، بلا إيموجي) ومساعدة أمر/أمر فرعي، `--no-color`/`NO_COLOR`/`--quiet` قبل الأمر أو بعده؛ `test_cli_professional.py`، `test_tui_cli.py`؛ لا توثيق ويب تفاعلي؛ المخرجات نصية |
| `kai backup` / `kai restore` | `TESTED` | `kai backup <zip>` و`kai restore <zip> --yes` مع `--data-dir`/`--json`؛ `test_backup_restore_cli.py`؛ CLI فقط، غير مشفّر، جزئي (راجع §18/§20) |
| `kai update` | `TESTED` | `update [--check] [--install --yes] [--json]`؛ `--check` للقراءة فقط؛ `--install --yes` يتحقق من checksum إن وُجد ويستخرج بأمان إلى `<data_dir>/updates/<version>` دون استبدال التثبيت الجاري؛ بدون `--yes` يرفض بالرمز 2 ولا يحمّل؛ فشل الشبكة آمن برمز 1؛ `test_batch_c_core.py`/`api` |
| (إضافي) `kai serve/chat/bots/telegram/route/plan/mcp/mcp-memory/backup/restore/version` | `TESTED`/`IMPLEMENTED` | أوامر قائمة موثقة في README/RUN_GUIDE؛ اختبارات CLI للعديد منها؛ `kai serve` يشغّل البوابة؛ `kai telegram bots` إدارة بوتات؛ `kai backup/restore --yes`؛ `test_cli_telegram*`، `test_batch_*` |
| (إضافي) TUI والأوامر الجديدة `status/setup/tools/memory/config/completion/tasks/schedule/connections/gateway/logs/update/tui` | `TESTED` حيث توجد اختبارات | 36 اختبار Python جديداً في 5 ملفات (`test_cli_professional`, `test_tui_core`, `test_tui_runtime`, `test_cli_commands`, `test_tui_cli`)؛ لقطات 21/22؛ TTY التفاعلي غير مختبر آلياً؛ أوامر TUI غير المدعومة معلنة؛ الويب/سطح المكتب لم يُلمسا |

**ملاحظة:** التوثيق والأوامر متطابقة لموجة التكافؤ وWave D وWave E (شجرة العمل فوق `f571a92`) في README/README.en/ROADMAP/RUN_GUIDE/DEVELOPMENT؛ بقاء `kai model` المفرد و`kai agents` غير منفّذين وبعض أوامر TUI تصرّح بعدم الدعم؛ حلقة TTY التفاعلية غير مختبرة آلياً. أوامر Wave E الجديدة: `kai memory reflect/backfill`، `kai skills improve`، `kai instincts`، `kai bench`، وTUI `/threads /thread /rooms /room /terminal /tasks`.

**تدقيق TUI (الدفعة الرابعة):**

| المتطلب | الحالة | الدليل؛ الفجوة الصريحة |
| --- | --- | ---؛ --- |
| فتح TUI من `kai` داخل TTY أو `kai tui` والرجوع الآمن خارج TTY | `TESTED` (الإطلاق/الرجوع) و`IMPLEMENTED` (الحلقة التفاعلية) | `cli.py::main` و`_tui_can_run_interactive` و`tui_app.cmd_tui`؛ `test_tui_cli.py` (fallback بلا TTY، TTY dispatch، snapshot flags)؛ لم يُختبر تفاعل TTY حقيقي آلياً (اختبار PTY/طرفية فعلية) |
| لوحة افتتاح بشعار KAI وأدوات/مهارات حقيقية وحالة نموذج/سياق/Ollama/مساحة عمل وشريط أوامر/حالة | `TESTED` | `tui_core.build_dashboard/group_tools/group_skills`، `tui_render.render_screen`؛ `test_tui_core.py` (dashboard/snapshot)؛ لقطة `22-tui-dashboard.png`؛ لا بيانات وهمية؛ Ollama غير المتصل يُعرض بحالة صريحة؛ العرض محدود 52..240×14..80 |
| شاشة محادثة بث Markdown وأدوات حقيقية ومؤشر دليل ونافذة موافقة أمنية حقيقية | `TESTED` (بمزود/متحكم اختباري) | `TuiController.run_message/apply_event/_approval_callback`، `render_screen` بوضع chat/approval؛ `test_tui_runtime.py` (stream/approval deny/allow، cancel/retry/queue/background)؛ لقطة `22-tui-chat.png`؛ لا اختبار طرفية حقيقية/تسجيل TTY؛ الموافقات تُختبر عبر متحكم/محاكاة |
| محدد أدوات لكل جلسة عبر `tool_allowlist` دون تعديل السجل/الإعدادات المشتركة | `TESTED` | `ToolSelectorState`، `TuiController.tool_allowlist`، تمريره إلى `run_chat`/المهام الخلفية؛ `test_tui_core.py` (selector/apply) و`test_tui_runtime.py` (disabled-tool filter)؛ لقطة `22-tui-tools.png`؛ المحدد لجلسة TUI فقط ولا يغيّر إعدادات KAI/الوكلاء الدائمين |
| الأوامر الداخلية العاملة (`/help`، `/new`، `/status`، `/sessions`، `/resume`، `/model`، `/tools`، `/skills`، `/memory`، `/goal`، `/cron`، `/background`، `/queue`، `/stop`، `/diff`، `/snapshot`، `/rollback`، `/save`، `/compress`، `/steer`، `/usage`، `/update`، `/insights`، `/retry`، `/threads`، `/thread`، `/rooms`، `/room`، `/terminal`، `/tasks`) | `TESTED` | `COMMAND_SPECS` و`TuiController`؛ شاشات snapshot جديدة threads/rooms/terminal وشريط حالة موسّع؛ `test_tui_core.py`، `test_tui_runtime.py`، `test_batch_e_workspace.py`/`api`؛ أوامر TUI الجديدة تحفظ المسودة الحالية؛ شاشة الطرفية للعرض/الفتح عبر API والإدخال الحي عبر WS/API؛ `/reasoning` `/fast` `/voice` `/kanban` غير مدعومة صراحة |
| أوامر غير مدعومة (`/reasoning`، `/fast`، `/voice`، `/kanban`) | `NOT_STARTED` (الخلفية) و`TESTED` (رسالة عدم الدعم) | `COMMAND_SPECS` بحالة `soon` و`_command_*` ترجع `_unsupported`؛ `test_tui_core.py` يتحقق من قسم «قريباً/غير مدعوم» وأن unknown آمن؛ لا إعداد reasoning/fast ولا STT/TTS ولا لوحة كانبان/مهام مشتركة في الخلفية |
| اختبارات CLI/TUI | `TESTED` (المنطق واللقطات) و`IMPLEMENTED` (TTY التفاعلي) | 36 اختبار CLI/TUI السابقة + اختبارات التكافؤ/Wave D + اختبارات Wave E لـthreads/rooms/terminal/bench/instincts؛ الإجمالي 789+3؛ snapshots وسلوك no-args/fallback والألوان والإكمال؛ حلقة TTY التفاعلية غير مختبرة PTY؛ الإدخال الحي لطرفية TUI عبر API/WS؛ بعض الأوامر غير مدعومة صراحة |

### 3.20 واجهات API (§22)

| المتطلب | الحالة | الدليل | الفجوة الصريحة |
|---|---|---|---|
| REST API | `TESTED` | `kai_gateway/app.py`؛ مسارات REST متعددة المجالات تشمل Wave E (threads/rooms/terminals/usage/backup preview/shortcuts/memory intelligence/skills curator/instincts/bench)؛ اختبارات `tests/integration/*` | لا إصدارنة (versioning) للمسارات ولا أدوار/مستخدمين |
| WebSocket Streaming | `TESTED` | `/ws/chat` (أحداث الحلقة، موافقات، إلغاء) و`/ws/notifications`؛ `test_gateway.py`، E2E | لا بث تقدم للخطط/الأهداف/الوكلاء الفرعيين؛ لا استئناف بث بعد انقطاع |
| Authentication | `TESTED` | `KAI_TOKEN`/Bearer أو `?token` للـWS، مقارنة ثابتة الزمن، فحص Origin، 401؛ `test_gateway.py`، `test_bots_isolation.py` | رمز واحد مشترك؛ لا حسابات/أدوار؛ `/docs` و`/openapi.json` غير محميين عند تفعيل الرمز |
| Session API | `TESTED` | `/api/sessions` CRUD/تصدير/استيراد + حفظ/بحث رسائل؛ `GET /api/sessions/{id}` يعيد الأدلة المحفوظة (`evidence_status`/`evidence`/`evidence_runs`) إضافة إلى `receipts` و`previews`؛ `POST /api/sessions/{id}/retry` و`GET /api/sessions/{id}/receipts` و`GET /api/sessions/{id}/previews`؛ `test_evidence_persistence_api.py`، `test_batch_d_api.py` (3: إعدادات prompt_cache/browser_screenshots، إيصالات/إعادة محاولة/إفنس/تنقية، معاينات/ملفات وسائط/مصادقة/سلامة) | لا فروع REST كاملة؛ لا بث حي لجلسة المتصفح؛ `receipts` لا تظهر في لوحة مستقلة بالواجهة |
| Wave D API (prompt cache/receipts/previews/media files) | `TESTED` | `GET /api/sessions/{id}/receipts?limit=`، `POST /api/sessions/{id}/retry` (`{text?, model?}`)، `GET /api/sessions/{id}/previews`، `GET /api/media/files/{name}` (مصادقة، أسماء/امتدادات آمنة، رفض traversal/الروابط الرمزية، `nosniff`)، وحقول `retry`/`submission_id` في `POST /api/chat` وإعدادا `prompt_cache`/`browser_screenshots`؛ `test_batch_d_api.py` (3) | معاينات لقطات لا بث متصفح حي؛ `files/{name}` يخدم وسائط `data_dir/media` فقط؛ لا OpenAPI/عقد شامل |
| Wave E Workspace API | `TESTED` | `/api/bots/{id}/threads` GET/POST، `/api/threads/{id}` GET/PATCH/DELETE (DELETE=أرشفة)، `/api/threads/{id}/messages`؛ `/api/rooms` CRUD/members/messages/stream(SSE)/memory؛ `/api/terminals/tree`، `/api/terminals` CRUD، `/input`، `/resize`، `/output`، و`WS /api/terminals/{id}/stream`؛ `/api/usage/summary`، `/api/backup/preview`، `/api/commands/shortcuts`؛ `test_batch_e_api.py` (4) | بث الطرفية عبر WS/REST فقط؛ SSH حقيقي يحتاج خادماً/مفاتيح؛ ConPTY غير متاح (pipes على Windows)؛ لا Slots/معالج أول تشغيل |
| Wave E Intelligence API | `TESTED` | `/api/memories/search` (هجين/درجات)، `/api/memories/embeddings/status` و`/backfill`، `/api/memories/conflicts*`، `/api/memories/reflect`، `/api/memories/graph*`، `/api/memory-blocks*`، `/api/skills/{id}/improve`، `/api/skills/{name}/versions` (+rollback)، `/api/instincts*`، `/api/bench/*`؛ `test_batch_e_api.py` | التضمينات/التعارض الدلالي يحتاجان Ollama مع نموذج embeddings؛ Reflect/الرسم/الكتل/Instincts معطّلة افتراضياً؛ mock افتراضي لـBench |
| Agent API | `IN_PROGRESS` | `/api/chat`، WS، `/api/bots`، `/api/route/preview` | لا API مخصص للوكلاء الفرعيين/الأنواع/المهام الجارية/إيقاف شامل؛ `AgentLoop` غير قابل للتحكم عبر REST عدا chat |
| Task API | `TESTED` | `/api/tasks` CRUD/pause/resume/run-now/runs، webhook rotate؛ اختبارات gateway/webhooks | ليست كل الحقول (أولوية/موعد/موارد) موجودة |
| Tool API | `TESTED` | `/api/tools` يعرض الأدوات والأذونات والمخططات | لا استدعاء أداة مباشر عبر REST ولا سجل استخدام |
| Memory API | `TESTED` | `/api/memories` CRUD/search/proposals/reviews/recall-preview/summary + البحث الهجين والإحصاءات، `/api/memories/embeddings/*`، `/api/memories/conflicts*`، `/api/memories/reflect`، `/api/memories/graph*`، `/api/memory-blocks*`؛ `test_gateway.py`، `test_memory_api_v2.py`، `test_batch_e_api.py` | لا تصدير/استيراد للذكريات؛ بعض المزايا معطّل افتراضياً ويحتاج Ollama |
| Skills API | `TESTED` | `/api/skills` CRUD/detail/files/install/update/enable/disable/catalog + `/{id}/improve` و`/{name}/versions` وrollback (Curator لمهارات المستخدم فقط)؛ `test_skills_api.py`، `test_batch_e_api.py` | لا تحرير مباشر لنص مهارة قائمة ولا export؛ rollback للمستخدم فقط |
| Scheduler API | `TESTED` | مسارات `/api/tasks` والتشغيل الفوري والإشعارات و`/api/webhooks/{token}`؛ اختبارات المجدول والويب هوك | لا API لمناطق زمنية/أولويات/سياسة missed-run |
| Gateway API (Connections/Channels) | `TESTED` | `/api/connections` متوافق لتلغرام + `/api/channels` CRUD/test/send/allow للقنوات المتاحة (Telegram/Discord/Slack/WhatsApp/Signal/Email/Home Assistant) وwebhooks عامة لـSlack/WhatsApp/Home Assistant، و`/api/telegram/bots` CRUD/test؛ `test_connections_api.py`، `test_batch_b_api.py`، اختبارات الأمان | SMS/Matrix/Teams غير متاحة؛ القنوات الجديدة مختبرة بمحاكاة فقط؛ لا اختبار حي |
| Models API | `TESTED` | `/api/models`، `/api/models/active`، `POST /api/providers`، `DELETE /api/providers/{id}`، `GET /api/providers/catalog`، `GET /api/providers/status`، `POST /api/providers/{id}/keys` و`DELETE /api/providers/{id}/keys/{index}`، وإدارة بوتات/مفاتيح؛ `test_gateway.py`، `test_batch_a_platform_api.py`، `test_batch_a_fallback_keys.py` | لا إدارة تحميل/حذف نماذج محلية ولا اختبار صحة دوري؛ لا كشف قدرات |
| Health API | `TESTED` | `/api/health` بلا مصادقة يعيد status/name/version؛ `/api/system` يتضمن `recovery_report` (خطط/أهداف/مهام مجدولة مستردة)؛ `test_gateway.py` | لا فحص عميق للجاهزية/الاعتماديات |
| Plans/Goals API | `TESTED` | `/api/plans` CRUD/run/stop/resume و`/api/goals` CRUD/start/pause/resume/stop؛ استرداد `interrupted` عبر `/resume`؛ `test_plans_api.py`، `test_goals_api.py`، `test_recovery.py` | استئناف الخطة يعيدها من البداية؛ لا حذف/تعديل لخطة/هدف؛ لا حالة `interrupted` في واجهة الخطط/الأهداف |
| Channels/Media/Learning/Access/Plugin/Import APIs | `TESTED` | `/api/channels*` و`/api/media/*` و`/api/learning/*` و`/api/approval-leases*` و`/api/pairing*` و`/api/plugins*` و`/api/import/*` و`/api/insights` و`/api/rpc/turn` و`/api/schedule/natural/*` و`/api/tasks/{id}/deliveries`؛ `test_batch_a_platform_api.py`، `test_batch_b_api.py`، `test_batch_c_api.py`، `test_batch_a_pairing_security.py` | محاكاة مزوّدين خارجيين؛ لا إصدارنة/عقود OpenAPI شاملة؛ Webhooks عامة بلا IP/HMAC إضافي عدا ما تفرضه القناة؛ Wave D previews/receipts غير ملتزمة |
| Audit API | `NOT_STARTED` | لا `/api/audit` ولا سجل تدقيق دائم | — |
| OpenAPI وتوثيق وتغطية اختبارات لكل واجهة | `IN_PROGRESS` | FastAPI يولّد `/openapi.json` و`/docs` تلقائياً؛ اختبارات تغطي معظم المجالات | لا اختبار عقد/OpenAPI ولا تغطية مؤكدة لكل مسار؛ `/docs` مفتوح عند تفعيل auth |

### 3.21 الاختبارات وضمان الجودة (§23)

| الفئة المطلوبة | الحالة | الدليل/التغطية | الفجوة |
|---|---|---|---|
| Unit / Integration / API | `TESTED` | 789 pytest ناجحاً + 3 متخطيات (وحدة + تكامل + أمن + CLI/TUI + اختبارات التكافؤ/Wave D + 11 اختبار Wave E)؛ تغطية واسعة للنواة/الذاكرة الذكية/المهارات/الوكيل/المجدول/الخطط/الأهداف/البوتات/القنوات/المزوّدين/الوسائط/الإضافات/الاستيراد/العقود/الاقتران/RPC/الإيصالات/المعاينات/Workspace/Rooms/Terminal/Curator/Instincts/Bench | لا اختبارات حية على حسابات قنوات/وسائط/مزوّدات سحابية ولا SSH حقيقي؛ لا اختبار أداء/حمل؛ لا PTY لـTUI |
| UI / E2E / RTL / LTR | `TESTED` | 325 Vitest/40 ملفاً (RTL/LTR، i18n parity، لوحات insights/plugins/learning/access/media/previews/channels/import/models/keys/pwa + workspace/threads/rooms/terminal/bench/memory-smart/skills-curator/instincts/settings-deep/settings-wave-e)، 9 E2E Chromium، وفحص حي لواجهة Playwright على 1440×900 و390×844 | E2E لا يغطي كل اللوحات الجديدة؛ لا جولة قبول بشرية `VERIFIED`؛ لا لقطة UI للوحة المعاينة |
| Security / Permission Tests | `TESTED` | `tests/security/*` (هروب مساحة، منع صلب، عزل بوتات، SSRF، تلغرام، قنوات، مهارات، CSWSH، اقتران أحادي الاستخدام مجزأ) + plugin zip-slip/symlink/حدود في `test_batch_c_core.py`؛ `test_batch_a_pairing_security.py` (2) | لم يُجرَ تدقيق اختراق مستقل؛ تنفيذ الإضافات غير موجود أصلاً (بيان فقط)؛ `computer_use` بمحاكاة |
| Migration Tests | `TESTED` | `test_db_migrations.py` (موسّع: idempotency/rollback/رسالة آمنة/ترقية قواعد قديمة/إعادة بناء CHECK وإنشاء هجرات 5 `turn_receipts_previews` و6 `workspace_threads_rooms` و7 `memory_intelligence_skills_bench`)، وإنشاء الجداول الجديدة 1..7 `kai.db` و1..3 `plans.db` و1..4 `scheduler.db`/`tasks.db` في اختبارات الدفعات | لا اختبار ترقية إنتاجية ضخمة؛ لا rollback/نسخ تلقائي قبل الترقية |
| Recovery Tests | `TESTED` | `test_recovery.py` (5): إقلاع الحاوية يعلّم running/queued interrupted للخطط/الأهداف مع إبقاء العقد المنجزة والجولات؛ استئناف هدف وإعادة تشغيل خطة عبر API؛ إغلاق لطيف يعلّم interrupted؛ استعادة المجدول `next_run` دون إطلاق مزدوج؛ إيقاف المجدول interrupted؛ إضافة لاختبارات claim/intr السابقة | لا اختبار انقطاع/إعادة تشغيل كامل للبوابة مع استئناف تلقائي (غير منفّذ)؛ لا تغطية لواجهة `interrupted` (غير مدعومة)؛ لا اختبار استعادة أثناء تشغيل البوابة |
| Provider Failure / Tool Failure | `TESTED` | تدوير مفاتيح 401/403/429/5xx، backoff، `model_fallback`، retries، أخطاء مزود محولة، فشل أداة معزول، ضغط سياق مع fallback تقليم آمن؛ `test_batch_a_fallback_keys.py`، `test_batch_a_settings_compression.py`، `test_review_fixes.py` | لا fallback لكل الأخطاء/المزودات ولا اختبار فشل حي لكل مزود؛ الحد 5 |
| CLI/TUI Tests | `TESTED` (المنطق والـsnapshots) و`IMPLEMENTED` (TTY التفاعلي) | 36 اختبار CLI/TUI السابقة + اختبارات التكافؤ/Wave D + اختبارات Wave E (`test_batch_e_workspace.py`: 4 تتضمن workspace/TUI)؛ الإجمالي 789+3؛ snapshots وسلوك no-args/fallback والألوان والإكمال | حلقة TTY التفاعلية غير مختبرة PTY؛ الإدخال الحي للطرفية عبر WS/API |
| Multi-Agent Tests | `TESTED` | تفويض متوازٍ/مهلة/عزل جلسات، عزل بوتات، TaskGraph متوازٍ؛ `test_agents_scheduler.py`، `test_bots_isolation.py` | لا اختبارات فرق/مراسلة/لوحة مهام مشتركة (غير موجودة) |
| Long-Running Task Tests | `IN_PROGRESS` | خطط متعددة العقد، أهداف بعدة جولات وميزانيات، pause/resume، استرداد interrupted عند الإقلاع/الإغلاق | لا اختبار زمن طويل حقيقي أو تشغيل ساعات/صمود؛ لا استئناف تلقائي عبر إعادة تشغيل |
| Performance Tests | `NOT_STARTED` | لا معايير أداء/حمل/زمن استجابة | — |
| Offline Tests | `IN_PROGRESS` | اختبارات وحدة/تكامل بمزودات/قنوات وهمية بلا شبكة؛ E2E بمزود سكربت؛ PWA guard لعدم الاتصال؛ README يصف العمل المحلي | لا اختبار offline حقيقي مع Ollama ولا اختبار حزمة offline للتثبيت؛ القنوات تحتاج شبكة حقيقية في الإنتاج |
| Parity Wave & Wave D Tests | `TESTED` | `test_batch_a_fallback_keys.py` (8)، `test_batch_a_learning.py` (5)، `test_batch_a_settings_compression.py` (5)، `test_batch_a_subagents_rpc.py` (6)، `test_batch_b_core.py` (10)، `test_batch_c_core.py` (9)، `test_batch_d_core.py` (6: prompt cache/fingerprint وAnthropic/OpenAI opt-in، cache_plan، إيصالات/إعادة محاولة/effect fence، لقطة متصفح وتنقية URL)، `test_batch_a_platform_api.py` (8)، `test_batch_b_api.py` (5)، `test_batch_c_api.py` (6)، `test_batch_d_api.py` (3)، `test_batch_a_pairing_security.py` (2)؛ 10 ملفات Vitest جديدة/موسّعة (273/31) منها `previews-panel.test.tsx` (9) | القنوات/المزوّدات السحابية/`computer_use` بمحاكاة/قيم وهمية؛ لا شيء `VERIFIED` |
| Wave E Tests | `TESTED` | `tests/unit/test_batch_e_workspace.py` (4)، `test_batch_e_intelligence.py` (3)، `tests/integration/test_batch_e_api.py` (4) = 11 اختبار Python؛ 9 ملفات Vitest جديدة (+52 اختباراً) ترفع الإجمالي إلى 325/40، وفحص حي لواجهة Playwright على 1440×900 و390×844 | اختبارات التضمينات/التعارض الدلالي تحتاج Ollama مع نموذج embeddings للاختبار الحي؛ SSH/Windows ConPTY غير مختبرين حقيقيين؛ لا `VERIFIED` |
| سيناريو مشروع برمجي كامل (قراءة → خطة → تفويض → إنشاء → اختبار → إصلاح → تقرير) | `IN_PROGRESS` | الأجزاء مغطاة منفصلة: TaskGraph، التفويض، file_manager/terminal/python_runner في E2E للكتابة/القراءة، Evidence | لا سيناريو E2E واحد يجمع الدورة الكاملة مع وكيل نموذجي حقيقي |
| سيناريو تقرير يومي 7 صباحاً مع إغلاق وإعادة تشغيل وإرسال لقناة | `IN_PROGRESS` | المجدول + pause/resume + استرداد interrupted + webhook + إشعارات WS | لا إرسال نتائج لقناة، ولا اختبار إعادة تشغيل جهاز/عملية مع تنفيذ مهمة فائتة وإشعار، ولا استئناف بعد انقطاع |

### 3.22 مراحل التنفيذ (§24)

الحالة: المرحلة 0 هي هذا التقرير (`IN_PROGRESS` مكتملة المخرج عند اعتماد الوثيقة)؛ المراحل 1–9 غير مكتملة. التفصيل الكامل في القسم 5 أدناه.

### 3.23 نظام إثبات الإنجاز (§25)

| المتطلب | الحالة | الدليل | الفجوة |
|---|---|---|---|
| بطاقة تنفيذ لكل ميزة (Feature ID، وصف، ملفات، وحدات، API، UI، صلاحيات، اختبارات، نتيجة، أدلة، حالة) | `IN_PROGRESS` | جداول هذا التقرير تغطي المتطلبات بأدلة وملفات وفجوات؛ README/ROADMAP يعرضان حالات | لا معرّفات Feature ID ثابتة ولا مخطط بطاقات آلي/قاعدة بيانات |
| الحالات الرسمية الست فقط | `TESTED` | مستخدمة حصراً في هذا التقرير | لا أداة تتحقق آلياً من صلاحية الحالة |
| الفصل بين IMPLEMENTED وVERIFIED | `TESTED` | §1 يمنع منح VERIFIED بلا قبول حي؛ لا شيء VERIFIED | يحتاج جولة قبول/تحقق لاحقة |
| تقرير نهائي: ما بُني/اختُبر/فشل/لم ينفذ/أسباب التعطيل/ملفات/إعادة اختبار/مخاطر | `IN_PROGRESS` | هذا التقرير يغطي البناء/الاختبار/الفجوات/المخاطر وخطوات الإعادة | لا تقرير قبول نهائي لكل مرحلة حتى الآن |

### 3.24 معايير نجاح KAI 1.0 (§26)

| المعيار | الحالة | الدليل/الفجوة |
|---|---|---|
| جميع الوظائف الأساسية تعمل | `IN_PROGRESS` | النواة/الأدوات/الذاكرة/المهارات/القنوات المتعددة/الوسائط/الإضافات/الطرفية تعمل آلياً؛ عزل OS شامل، ذاكرة دلالية، مشاريع/LSP، تطبيقات جوال، وتوقيع رقمي ما زالت غائبة؛ اختبار القنوات بمحاكاة |
| جميع الوحدات متصلة بالنواة | `IN_PROGRESS` | 12 حزمة متصلة عبر `AppContainer`؛ أُضيفت القنوات المتعددة والوسائط ومحوّلات الطرفية والإضافات/الاستيراد/التحليلات/التعلّم/العقود/Workspace (threads/rooms/terminals) والذكاء (embeddings/conflicts/Reflect/graph/blocks/Curator/Instincts/Bench)؛ لا EventBus عام ولا مشاريع |
| لا صفحات أساسية وهمية | `TESTED` | كل عرض قائم يعمل؛ الصفحات المفقودة غير منشأة (لا صفحات وهمية) |
| استعادة المهام تعمل بعد إعادة التشغيل | `IN_PROGRESS` | عند الإقلاع تُعلَّم الخطط/الأهداف `interrupted` وتُستأنف يدوياً؛ المجدول يستعيد `next_run` ولا يعيد تشغيل المقاطع؛ استئناف تلقائي لـsubagent_runs محفوظ؛ لا استئناف تلقائي للخطط/الأهداف ولا خدمة نظام |
| الذاكرة تسترجع المعلومات الصحيحة | `TESTED` (FTS/هجين محلي) | اختبارات نطاق/تكرار/ميزانية؛ تطبيع عربي وبحث هجين عبر Ollama مع شرح درجات وfallback FTS وحل تعارض بمراجعة وخط نسب؛ `test_batch_e_intelligence.py`/`api`؛ يحتاج نموذج embeddings عبر Ollama للجزء الدلالي (غير مثبت هنا)؛ لا reranker/تضمينات سحابية؛ TTL/ثقة محدود |
| المهارات تنفذ وتُختبر | `IN_PROGRESS` | المهارات إرشادات تُحمَّل وتوجّه وتُفحص وتُثبَّت؛ مسودات إنشاء/تحسين بمراجعة؛ Curator يحسّن مهارات المستخدم بفروق محدودة واعتماد و`skill_versions`/rollback؛ `test_batch_e_intelligence.py`/`api`؛ لا تقييم/اختبار آلي كامل للمهارة قبل/بعد الاعتماد؛ Curator يرفض المدمجة؛ لا Hub مجتمعي |
| الوكلاء الفرعيون يعملون فعلياً | `TESTED` | تفويض متوازٍ وعزل ومهل واختبارات؛ لا فرق/مراسلة |
| المهام المجدولة تعمل دون وجود المستخدم | `IN_PROGRESS` | تعمل خلفياً في عملية البوابة ضمن auto_approve؛ لا عامل نظام/خدمة ولا إشعار خارجي |
| الأدوات تعمل ضمن صلاحيات صحيحة | `TESTED` | PermissionEngine + أدوات + اختبارات أمن |
| القنوات المتاحة تستقبل وترسل | `TESTED` (بمحاكاة) | Telegram متعدد البوتات/المجموعات + Discord/Slack/WhatsApp/Signal/Email/Home Assistant عبر `/api/channels` مع اختبارات محاكاة HTTP/IMAP/SMTP وsignal-cli وهمي ونسخ صوتي في 4 قنوات؛ لا تحقق حي بحسابات حقيقية؛ SMS/Matrix/Teams ووضع الخيوط غير منفّذة؛ لا اختبار قبول حي |
| واجهة العربية سليمة بالكامل | `TESTED` (الويب/سطح المكتب) | i18n parity وRTL/LTR Vitest وE2E؛ CLI/TUI يعرضان نصوصاً عربية/إنجليزية مجمّعة واتجاه RTL في اللقطات المختبرة؛ بعض النصوص قد تحتاج مراجعة لغوية بشرية |
| الاختبارات الأساسية ناجحة | `TESTED` | 789+3 Python، 325 Vitest/40، 9 E2E، فحص حي Playwright لواجهة على 1440×900 و390×844، 53 لقطة (12 معاد التقاطها + 10 جديدة) |
| التوثيق يطابق الواقع | `IN_PROGRESS` | README/README.en/README.ar/ROADMAP/DEVELOPMENT/BASELINE/KAI_WORKSPACE_UI_PLAN محدّثة لموجة Wave E فوق `f571a92` مع أرقام 789+3/325/40/9/53 لقطة؛ عقدا WORKSPACE_UI وMEMORY_SKILLS_UPGRADE مرجعان؛ بقيت إشارات تاريخية مقصودة (`PROJECT_STATUS.md`، `RELEASE_NOTES_v0.1.0.md`، `BACKEND_HARDENING.md` 613) وإشارات ARCH/RUN_GUIDE لاحقة تحتاج مزامنة لاحقة؛ لا شيء `VERIFIED`؛ Wave E غير ملتزمة وقت التحرير؛ لا وثائق جديدة تلقائياً للقطات UI |
| يمكن تثبيت التطبيق وتشغيله واستعادته | `IN_PROGRESS` | مثبت Windows مبني؛ نسخ/استعادة CLI؛ `kai update --install --yes` يستخرج بأمان إلى `data_dir/updates` دون استبدال؛ PWA قابلة للتثبيت؛ سكربت/CI بناء Linux/macOS غير موقّعَين؛ لا حزم Linux/macOS مبنية/موقّعة ولا توقيع/تصدير متاجر ولا تطبيقات جوال ولا استبدال تلقائي/rollback ولا API/UI/تشفير للنسخ |

## 4. خريطة الاعتماديات المختصرة

```mermaid
flowchart LR
  CORE["kai-core"] --> MODELS["kai-models"]
  CORE --> MEM["kai-memory"]
  CORE --> TOOLS["kai-tools"]
  CORE --> SKILLS["kai-skills"]
  CORE --> AGENTS["kai-agents"]
  SKILLS --> TOOLS
  MEM --> TOOLS
  SKILLS --> BOTS["kai-bots"]
  CORE --> BOTS
  CH["kai-channels"] --> TG["kai-telegram"]
  TOOLS --> GW["kai-gateway"]
  BOTS --> GW
  AGENTS --> GW
  SCHED["kai-scheduler"] --> GW
  CORE --> SCHED
  GW --> API["kai-api / AppContainer"]
  MODELS --> API
  MEM --> API
  TOOLS --> API
  SKILLS --> API
  AGENTS --> API
  BOTS --> API
  SCHED --> API
  CH --> API
  API --> WEB["apps/web"]
  WEB --> DESK["apps/desktop (Tauri)"]
  CLI["kai CLI"] --> API
```

- **النواة:** `kai-core` بلا اعتماديات خارجية (بايثون قياسي)؛ كل الحزم الأخرى تعتمد عليها مفاهيمياً.
- **المحرك:** `AppContainer` هو نقطة التجميع الوحيدة التي تربط الذاكرة والمهارات والأدوات والمزودات والبوتات والقنوات والمجدول والخطط والأهداف وMCP.
- **الواجهات:** REST/WS في `kai-gateway`؛ CLI في `kai-api`؛ الويب يستهلك البوابة فقط؛ Tauri غلاف لـ`apps/web/dist` والمحرك يعمل كعملية `kai serve` منفصلة.
- **القنوات:** `kai-channels` يعتمد على `kai-telegram`؛ محوّلات Discord/Slack/WhatsApp/Signal/Email/Home Assistant أُضيفت فوق `ChannelAdapter` و`ChannelRegistry` (بمحاكاة اختبارية)؛ SMS/Matrix/Teams ما زالت تحتاج محوّلات وتسجيلاً.
- **الاعتماديات المستقبلية الحاسمة:** العزل الكامل لكل الأدوات يعتمد على خلفيات الطرفية (Docker/SSH/المحوّلات موجودة كطبقة قابلة للتوسيع لكن ليست عزل OS افتراضياً) وعلى حدود موارد/شبكة؛ الذاكرة الدلالية/الهجينة تعتمد على فهرس متجهات؛ إصدارات المهارات/التطوير الذاتي تعتمد على حلقة المراجعة الحالية (`skill_drafts`) وسجل إصدارات؛ فريق الوكلاء يعتمد على EventBus/لوحة مهام مشتركة؛ الصوت الحيّ يعتمد على مزودات ومخطط رسائل متعدد الوسائط؛ التوقيع/المتاجر يعتمد على حسابات وشهادات خارجية.

## 5. خطة المراحل 1–9 مرتبة حسب المواصفات

| المرحلة | نطاق المواصفات | حالة خط الأساس | المتطلبات المسبقة | معيار الخروج المقترح | المخاطر الرئيسية |
|---|---|---|---|---|---|
| 0 — التدقيق وحماية الموجود | جرد، فجوات، اعتماديات، Baseline | `IN_PROGRESS` (هذا التقرير محدّث عند Wave E فوق `f571a92`) | لا شيء | اعتماد هذا التقرير وحفظ الحالة دون تعديل عشوائي | تغييرات متزامنة مستقبلية (Wave E غير ملتزمة وقت التحرير)؛ تشتت النطاق |
| 1 — KAI 0.2 Reliability | Recovery، Persistence، Evidence Persistence، Sandbox، Security Hardening، Permission Management، Retry & Cancellation، Scheduler Reliability، Database Migrations | `IN_PROGRESS` — `715fad0`: حفظ الأدلة، الاسترداد اليدوي، الهجرات المرقّمة، النسخ/الاستعادة CLI؛ `6d3aa01`/`6884c5e`/`53a4757`: تراجع تلقائي وتدوير مفاتيح وضغط سياق ونقاط استرجاع وعقود موافقة واقتران؛ `76120d7`: تخطيط prompt cache وإيصالات إعادة المحاولة مع effect fence (هجرة 5)؛ **المتبقي:** عزل OS افتراضي، سجل تدقيق دائم، استئناف تلقائي للخطط/الأهداف، واجهة `interrupted`/الدليل المحفوظ، تشفير/API للنسخ | المراحل 2–4 للاعتمادات | استرداد موثوق، سجل تدقيق، عزل حقيقي، اختبارات فشل/استرداد | تعقيد الاسترداد والتزامن؛ الأسرار |
| 2 — KAI 0.3 Intelligence | Semantic Memory، Hybrid Search، Memory Learning Loop، Skill Learning، Skill Self-Improvement، Advanced Model Router، Fallback، Context Optimization | `IN_PROGRESS` — حلقة التعلّم بمراجعة، التراجع التلقائي، ضغط السياق ونقاط الاسترجاع، تخطيط prompt cache؛ **Wave E:** تطبيع عربي، تضمينات محلية عبر Ollama مع backfill/fallback FTS، بحث هجين بشرح درجات، منع تكرار وحل تعارض supersede/merge بمراجعة وخط نسب، Reflect للمقترحات فقط، رسم معرفة زمني وكتل ذاكرة، Curator لمهارات المستخدم مع إصدارات/rollback، Instincts، Bench محلي مع مقارنة انحدار (`TESTED`)؛ **المتبقي:** ذاكرة متجهة سحابية/reranker متقدم، تقييم مهارات آلي كامل، توجيه بإشارات تكلفة/سرعة/قدرات | المرحلة 1 (أدلة/ذاكرة) | استرجاع هجين مُقاس، توجيه متقدم، تعلّم آمن قابل للمراجعة | التضمينات تحتاج Ollama مع نموذج embeddings؛ cache إرشادي؛ لا تفعيل تلقائي |
| 3 — KAI 0.4 Agent Ecosystem | Advanced Subagents، Agent Teams، Agent-to-Agent Communication، Parallel Execution، Shared Task Board، Agent Profiles، Advanced Orchestration | `IN_PROGRESS` — ملفات `subagent_profiles`، استئناف تلقائي مع `EffectFence`، مسارات JSONL/GZ، سكربتات RPC، عزل بوتات، TaskGraph؛ **Wave E:** غرف متعددة البوتات بذاكرة مشتركة و@bot عبر `BotDispatcher` وSSE و`revision` 409، مواضيع بوتات بحالات حية؛ **المتبقي:** فرق وكلاء، مراسلة A2A حرة، لوحة مهام مشتركة، أنواع وكلاء متعددة، مراجعة مستقلة | المرحلة 1 + 2 | أنواع ووكلاء/فرق/لوحة مهام وتنسيق موثق مع استرداد | تزامن وتكلفة؛ حدود الصلاحيات |
| 4 — KAI 0.5 Tools & Integrations | Tool Expansion، Browser Automation، Docker Backend، SSH Backend، MCP Improvements، Plugin System، Gateway Expansion، Additional Channels | `IN_PROGRESS` — أدوات الوسائط و`rpc_tool` و`computer_use` الاختيارية، بيئات طرفية Docker/SSH/محوّلات، SDK إضافات محلي بلا تنفيذ، قنوات Discord/Slack/WhatsApp/Signal/Email/HA، webhooks عامة؛ **Wave E:** لوحة طرفية بجلسات محلية/SSH عبر WS/REST (pipes آمنة على Windows بدل ConPTY)؛ **المتبقي:** متصفح حي متفاعل لكل جلسة/تبويبات، MCP WebSocket/SSE/session DELETE، تنفيذ إضافات معزول وسوق، LSP، SMS/Matrix/Teams، SSH حقيقي/ConPTY | المرحلة 1 للعزل + 3 للتنسيق | جلسات متصفح معزولة، MCP أوسع، إضافات معزولة، قنوات إضافية | أمن المتصفح/الإضافات/الطرفية؛ اختلاف APIs؛ اختبارات خارجية بمحاكاة |
| 5 — KAI 0.6 Autonomous Platform | Advanced Scheduler، Goals Engine، Long-Running Tasks، Autonomous Workflows، Persistent Background Workers، Remote Notifications، Recovery Across Restarts | `IN_PROGRESS` — مجدول/أهداف أساسية، webhooks، سجل تسليم `deliveries` بإعادة محاولة/backoff وسياسة missed-run، جدولة بلغة طبيعية بمعاينة/تأكيد، توجيه وسط الدور، استرداد يدوي `interrupted`؛ **المتبقي:** عمال خلفيون دائمون/خدمة نظام، استئناف تلقائي كامل، تسليم فعلي لقنوات/إشعارات خارجية، مناطق زمنية/أولويات/موارد | المرحلة 1 + 4 للإشعارات/القنوات | عمال دائمون واستئناف كامل وتقارير/تسليم موثق | العمل خارج العملية؛ التكرار/الفقدان؛ الأمان الخلفي |
| 6 — KAI 0.7 Multimodal | Voice، Speech Recognition، Text to Speech، Image/Document/Video Understanding، Media Tools | `IN_PROGRESS` — أدوات توليد صور/TTS/STT عبر مزوّد متوافق مع OpenAI ونسخ صوتي تلقائي في 4 قنوات؛ **المتبقي:** مكالمات صوتية/VAD/مقاطعة، فهم صور/PDF/فيديو/OCR، مزوّد محلي مضمّن، اختبارات وسائط حقيقية | المرحلة 2 (النماذج) + 4 (الأدوات) | تجربة صوتية حيّة وتحليل وسائط وربط بالنتائج | جودة/توفّر النماذج؛ الخصوصية؛ التكلفة |
| 7 — KAI 0.8 Developer Workspace | Projects، Worktrees، Code Workspace، LSP، Preview، Terminal Integration، Advanced Git Tools | `IN_PROGRESS` — **منفّذ ومختبر:** معاينات المتصفح/الكمبيوتر لكل جلسة ولوحة «المعاينة»، **مساحة عمل Wave E:** مواضيع بوتات بحالات/خط زمني/تفاصيل، غرف متعددة البوتات، لوحة طرفية سفلية بشجرة جهاز ← مجلد ← جلسة وجلسات محلية/SSH عبر WS/REST، إعدادات استخدام/معاينة نسخ/اختصارات، Bench؛ **المتبقي:** Projects/Worktrees/LSP/محرر/Test-Build runners/Preview حي، معالج أول تشغيل وإعداد SSH، Slots | المرحلة 1 (عزل) + 4 (متصفح/طرفية) | كيان مشروع وواجهة مستعرض/طرفية/محرر/LSP/test/build/diff/preview/ذاكرة مشروع | تكامل LSP/المحرر؛ عمليات طويلة؛ تعقيد الواجهة؛ SSH/ConPTY يحتاجان بيئات خارجية |
| 8 — KAI 0.9 Platform | Linux، macOS، Portable USB، Advanced Installation، Update System، Backup and Restore، Performance Optimization | `IN_PROGRESS` — Windows NSIS + doctor + سكربتات + نسخ/استعادة CLI (`715fad0`) + `kai update --install --yes` (تحقق checksum واستخراج آمن دون استبدال، `53a4757`) + PWA وسكربت/CI بناء Linux/macOS غير موقّعَين (`c3d6123`)؛ **المتبقي:** حزم Linux/macOS موقّعة، portable/USB، استبدال/rollback للتحديث، API/UI/تشفير/جدولة للنسخ، الأداء | المرحلة 1 + 7 | حزم لكل نظام وتحديث موثوق ونسخ كاملة | التوقيع/الشهادات؛ اختلاف المنصات؛ حجم الاختبار |
| 9 — KAI 1.0 Stable | مراجعة أمنية شاملة، اختبارات كاملة، توثيق ar/en، توحيد الواجهة/الوحدات (CLI/TUI الاحترافية `189855b`؛ Hermes parity `56f009c`؛ **Wave E:** مساحة عمل بوتات/غرف/طرفية وذاكرة ذكية/Curator/Instincts/Bench، 789+3 Python و325 Vitest/40 و9 E2E وفحص حي لواجهة Playwright و53 لقطة؛ حلقة TTY غير مختبرة آلياً)، تثبيت الإصدارات، Release وGitHub، Changelog، Roadmap | `IN_PROGRESS` (Wave E مختبرة آلياً فوق `f571a92`؛ لا شيء `VERIFIED`) | المراحل 1–8 | اجتياز كل معايير §26، تدقيق أمني، اختبار حي، إصدار رسمي وحزم | قبول حي؛ توقيع/متاجر؛ معالج أول تشغيل/SSH حقيقي/ConPTY؛ دين تقني ونمو ملفات |

**حالة ترتيب المرحلة 1 بعد Wave E (فوق `f571a92`):** أُنجزت خطوات (1) الهجرات المرقّمة (حتى الهجرة 7)، (2) حفظ الأدلة، (3) `interrupted` والاستئناف اليدوي، و(8) نسخ/استعادة CLI في `715fad0`؛ ثم عقود الموافقة/الاقتران، prompt cache والإيصالات/effect fence والمعاينات (Wave D)، ثم Workspace (threads/rooms/terminals) والذاكرة الذكية/Curator/Instincts/Bench (Wave E) — كلها `TESTED` آلياً. **المتبقي:** سجل تدقيق دائم، عزل OS/سياسات موارد أوسع، استئناف تلقائي للخطط/الأهداف، واجهة `interrupted`/الدليل المحفوظ، تشفير/API/جدولة للنسخ، معالج أول تشغيل وSSH حقيقي/ConPTY. لا شيء `VERIFIED`.

## 6. التناقضات ومخاطر التوثيق

- **إشارات قديمة مقصودة تاريخياً:** `PROJECT_STATUS.md` و`docs/RELEASE_NOTES_v0.1.0.md` يصفان لقطة v0.1.0 (132 pytest و30 Vitest)؛ ليست أرقام الشجرة الحالية. `docs/BACKEND_HARDENING.md` يذكر 613 اختباراً وهو رقم قديم يحتاج تحديثاً لاحقاً حتى لا يُقرأ كحالي.
- **المستندات المحدّثة (Wave E فوق `f571a92`):** README/README.en/README.ar/ROADMAP/DEVELOPMENT/BASELINE/KAI_WORKSPACE_UI_PLAN تعكس 789+3 و325/40 و9 E2E وفحص حي لواجهة Playwright على 1440×900 و390×844 و53 لقطة؛ والحالات `TESTED` فقط. اللقطات: 53 صورة (12 أُعيد التقاطها + 10 جديدة 23–27 ar/en)، والقديمة (`01`–`03`، `05`–`07`، `13`–`22` عدا `21`/`22`) لم تُعد. عقدا `docs/WORKSPACE_UI.md` و`docs/MEMORY_SKILLS_UPGRADE.md` لم يُعدّلا في جولة التوثيق هذه.
- **`README.ar.md`:** لم يعد مختصراً؛ أصبح صفحة عربية موجزة (ملخص + روابط + أرقام محدّثة) ويحيل إلى `README.md` الكامل. أي إشارة سابقة إلى كونه 3 أسطر هي سياق تاريخي فقط.
- **عنوان مكرر ملتصق في README:** كان موجوداً في HEAD (`### Persistent goals### Persistent goals` و`### الأهداف الدائمة (Persistent goals)### الأهداف الدائمة (Persistent goals)`) وصُحّح في تحديث توثيق الدفعة الثالثة.
- **الدفعة الثالثة أصبحت ملتزمة:** التغييرات التي كانت غير ملتزمة أثناء التدقيق الأول (مثل `migrations.py` و`backup.py` وحفظ الأدلة/الاسترداد) دُمجت واختُبرت في `715fad0` وتم تحديث البيسلاين والتوثيق وفقها؛ لم تُمنح أي حالة `VERIFIED`، والواجهة/Frontend وVitest/E2E لم تتغير في هذه الدفعة. أي عمل غير ملتزم لاحق لا يُحتسب حتى يُدمج ويُختبر.
- **Wave D أصبحت ملتزمة ومختبرة (`76120d7`, `ff3b05f`, `56f009c`):** تخطيط prompt cache في `kai_core/prompt_cache.py`، هجرة `kai.db` 5 وإيصالات إعادة المحاولة/effect fence و`/retry` و`kai retry`، لقطات المتصفح/الحاسوب ومعاينات الجلسة (`/api/sessions/{id}/previews`، `/api/media/files/{name}`، `PreviewsPanel`)؛ مغطاة بـ 9 اختبارات pytest جديدة واختبارات Vitest للوحة المعاينة (الإجمالي 778+3، 273/31). لا يوجد شيء `VERIFIED`؛ `docs/HERMES_PARITY_CHECKLIST.md` يعرض البنود الثلاثة `TESTED`.
- **Wave E في شجرة العمل (فوق `f571a92`):** موجة مساحة العمل والذكاء أُضيفت مع اختباراتها (11 Python + 9 ملفات Vitest/+52) ولقطاتها (10 جديدة) ووثائقها؛ لم تكن ملتزمة في Git وقت إعداد هذا التحديث، لذا يوثق خط الأساس الشجرة المختبرة ويجب أن تُلتزم مع هذه التحديثات. الحدود معلنة: pipes على Windows بدل ConPTY، SSH حقيقي يحتاج خادماً/مفاتيح، embeddings/تعارض دلالي يحتاجان Ollama مع نموذج embeddings، Reflect/الرسم/الكتل/Instincts معطلة افتراضياً، Curator لمهارات المستخدم فقط، Bench mock افتراضي، معالج أول تشغيل/Slots غير منفّذين.
- **CI:** ملف `.github/workflows/ci.yml` موجود (Python 3.11/3.12 على Ubuntu/Windows، واجهة، E2E)، لكن لا دليل على تشغيله في GitHub من هذا التدقيق (لا `gh`/بعيد موثق)؛ عبارة «GitHub Actions CI» تعني وجود سير العمل لا نجاح تشغيل سحابي.
- **حقائق توثيقية تحتاج تدقيقاً عند الدمج:** أي وصف لـ«إصدار 1.0» أو «كل الصفحات» أو «استعادة المهام» يجب أن يبقى مشروطاً بما في هذا التقرير؛ لا تُعلن المراحل مكتملة قبل اجتياز معايير الخروج.

## 7. الفجوات مرتبة حسب الأولوية

1. **القبول الحي والتحقق:** لا شيء `VERIFIED`؛ اختبارات القنوات/الوسائط/`computer_use`/المحوّلات/SSH بمحاكاة أو بناء argv، فحص الواجهة الحي على 1440×900 و390×844 لا يغني عن قبول بشري، ولا اختبار حي على مزودات سحابية/Ollama/قنوات/مثبّتات؛ هذه أول خطوة قبل أي إعلان 1.0.
2. **العزل والأمان التشغيلي:** Docker/SSH/المحوّلات متاحة كطبقة اختيارية لكن العزل الافتراضي ما زال تطبيقياً؛ ينقص سجل تدقيق دائم، خزنة تشفير، استبدال/rollback للتحديث، حد معدل عام، إيقاف طوارئ شامل، وتصفية شبكة أوسع.
3. **الاسترداد والبيانات:** الاسترداد يدوي للخطط/الأهداف؛ إيصالات إعادة المحاولة/effect fence متاحة لآخر محاولة عبر API/CLI/TUI وليست إعادة محاولة تلقائية للخطط/الجولات؛ ينقص استئناف تلقائي/من نقطة تفتيش، خدمة/عامل خلفي دائم، تشفير/API/جدولة للنسخ.
4. **الذكاء والذاكرة:** البحث الهجين والتضمينات المحلية وحل التعارض supersede/merge والرسم الزمني والكتل وReflect/Instincts/Curator/Bench `TESTED` آلياً، لكن التضمينات والتعارض الدلالي يحتاجان Ollama مع نموذج embeddings (غير مثبت هنا)، Reflect/الرسم/الكتل/Instincts معطّلة افتراضياً، لا reranker/تضمينات سحابية، لا TTL/ثقة كاملة، لا تصدير/استيراد للذكريات، ولا تقييم مهارات آلي كامل.
5. **الوكلاء والمشاريع:** غرف متعددة البوتات مع @bot وذاكرة مشتركة وSSE ومواضيع بوتات متاحة، لكن لا فرق/مراسلة A2A حرة/لوحة مهام مشتركة؛ لا كيان Projects/Worktrees/LSP/Test-Build runners؛ لا مستعرض ملفات/محرر؛ معالج أول تشغيل ونظام Slots غير منفّذين.
6. **الواجهة:** 6 صفحات نظام NOT_STARTED (Dashboard, Agents, Projects, Browser, Files, Audit Logs) و6 جزئية؛ أُضيفت مساحة العمل/الغرف/الطرفية/الذاكرة الذكية/Curator/Instincts/Bench؛ لا عرض للوكلاء الفرعيين/المصادر/سجل التدقيق/مركز موافقات موحّد؛ لا معالج أول تشغيل/إعداد SSH؛ لوحة «المعاينة» لقطات محفوظة فقط؛ لا لقطة UI للوحة المعاينة.
7. **القنوات والتكاملات:** SMS/Matrix/Teams ووضع الخيوط غير منفّذة؛ لا سياق موحد/تحكم عن بعد كامل؛ لا تنفيذ/عزل للإضافات ولا سوق/اعتماديات؛ MCP بلا WebSocket/SSE مستقل/session DELETE/OAuth.
8. **الوسائط والصوت:** لا فهم صور/PDF/فيديو/OCR ولا مكالمات صوتية/VAD/مقاطعة ولا مزوّد صوت محلي مضمّن؛ نسخ الصوت في 4 قنوات فقط ويتطلب STT مُعدّاً.
9. **التوزيع:** لا حزم Linux/macOS مبنية وموقّعة ولا توقيع/تصدير متاجر ولا تطبيقات iOS/Android ولا portable/USB ولا حزمة offline موثقة؛ PWA لا تُنشر في متاجر؛ لا إصدار سطح مكتب جديد موقّع لموجة Wave E؛ Windows بلا ConPTY.
## 8. إعادة الاختبار

من جذر المستودع على شجرة Wave E (فوق `f571a92`، مع تثبيت الحزم القابلة للتحرير عبر `scripts/install.*` أو `pip install -e packages/...` وNode):

```bash
# Python غير E2E
python -m pytest -m "not e2e" -o addopts="" -q
# Vitest
npm --prefix apps/web test -- --run
# E2E (يتطلب Playwright وبناء apps/web/dist)
python -m pytest tests/e2e -m e2e -o addopts="" -q
# Ollama الحي (اختياري؛ الاختباران متخطيان بدونه)
KAI_TEST_OLLAMA=1 KAI_TEST_MODEL=qwen2.5:3b python -m pytest tests/integration/test_ollama_live.py -o addopts="" -q
# فحص الأنواع والبناء
cd apps/web && npx tsc -b && npm run build
```

```bash
# اختبارات الدفعة الثالثة فقط
python -m pytest tests/unit/test_db_migrations.py tests/unit/test_recovery.py tests/integration/test_evidence_persistence_api.py tests/integration/test_backup_restore_cli.py -o addopts="" -q
# اختبارات CLI/TUI فقط
python -m pytest tests/unit/test_cli_professional.py tests/unit/test_tui_core.py tests/unit/test_tui_runtime.py tests/integration/test_cli_commands.py tests/integration/test_tui_cli.py -o addopts="" -q
# لقطة TUI نصية سريعة بلا TTY
kai tui --snapshot --screen dashboard --plain --width 100 --height 32
```

```bash
# اختبارات موجة تكافؤ Hermes فقط
python -m pytest tests/unit/test_batch_a_fallback_keys.py tests/unit/test_batch_a_learning.py tests/unit/test_batch_a_settings_compression.py tests/unit/test_batch_a_subagents_rpc.py tests/unit/test_batch_b_core.py tests/unit/test_batch_c_core.py tests/unit/test_batch_d_core.py tests/integration/test_batch_a_platform_api.py tests/integration/test_batch_b_api.py tests/integration/test_batch_c_api.py tests/integration/test_batch_d_api.py tests/security/test_batch_a_pairing_security.py -o addopts="" -q
```

```bash
# اختبارات Wave E فقط
python -m pytest tests/unit/test_batch_e_workspace.py tests/unit/test_batch_e_intelligence.py tests/integration/test_batch_e_api.py -o addopts="" -q
# الفحص الحي للواجهة (مثال؛ يشغّل Playwright على 1440×900 و390×844)
npm --prefix apps/web test -- --run
npx --prefix apps/web tsc -b && npm --prefix apps/web run build
```

**النتيجة المرجعية لهذا التدقيق (Wave E فوق `f571a92`):** 789 passed + 3 skipped (9 deselected)؛ 325 Vitest في 40 ملفاً؛ 9 E2E (لم تتغير)؛ فحص حي لواجهة Playwright على 1440×900 و390×844؛ 53 لقطة (12 معاد التقاطها + 10 جديدة 23–27 ar/en). Wave E غير ملتزمة في Git وقت التحرير وتُلتزم مع التوثيق. أي رقم مختلف لاحقاً يجب أن يُحدَّث في README.md/README.en.md/ROADMAP.md/docs/DEVELOPMENT.md مع هذا البيسلاين.

## 9. المخاطر المتبقية

- **تكرار/فقدان الآثار الجانبية عند الاسترداد:** الاسترداد الحالي يدوي للخطط/الأهداف؛ استئناف الوكيل الفرعي المحفوظ يستخدم `EffectFence`، وأي استئناف تلقائي مستقبلي للخطط/الأهداف يجب أن يحافظ على at-most-once ويمنع تكرار الكتابة/الإرسال/الدفع؛ إعادة تشغيل الخطة تعيد كل العقد من البداية؛ واجهة `interrupted`/الدليل المحفوظ غائبة.
- **سطح هجوم shell/terminal:** الموافقة على execute لا تكفي كعزل؛ خلفيات Docker/SSH/المحوّلات اختيارية ومختبرة بمحاكاة/بناء argv فقط وليست عزل OS افتراضياً؛ تنفيذ كود الإضافات غير موجود أصلاً لكن أي SDK تنفيذي لاحق يحتاج عزلاً.
- **ضخامة النطاق:** 24 صفحة + 12 نوع وكيل + قنوات متعددة + صوت + LSP + إضافات + توزيع متعدد الأنظمة؛ يلزم تنفيذ مرحلي بمخرجات قابلة للاختبار كما في §5.
- **الأسرار والخصوصية:** ملفات JSON النصية (المزودون/القنوات/الإضافات) وصلاحيات 0600 أفضل جهد ليست حماية قوية على أجهزة مشتركة؛ `KAI_CHANNEL_KEY` يوفر تشفير HMAC اختيارياً لملفات القنوات فقط؛ مطلوب خزنة/تشفير أشمل. عقود الموافقة والاقتران تُخزَّن محلياً وتحتاج حماية وصول للـREST.
- **عدم كفاية اختبارات القبول الحية:** القنوات الجديدة والوسائط و`computer_use` والمحوّلات السحابية مختبرة بمحاكاة/قيم وهمية؛ لا `VERIFIED` قبل اختبارات حقيقية على حسابات/أرقام/خوادم بريد/مزوّدات/أجهزة/مثبّتات.
- **تغييرات متزامنة:** موجة Wave E (كود واختبارات ووثائق ولقطات) موجودة في شجرة العمل فوق `f571a92` وغير ملتزمة وقت إعداد هذا التحديث؛ يجب أن تُلتزم مع هذا التوثيق ثم يُعاد التحقق. أي عمل لاحق يُختبر مستقلة قبل إدخاله في الحالات والعدّ. Wave D ملتزمة ومختبرة سابقاً.
- **حدود Wave E:** طبيعة Windows تستخدم `mode=pipes` بدل ConPTY؛ SSH الحقيقي يحتاج خادماً ومفاتيح واختبار قبول؛ شاشة طرفية TUI للعرض/الفتح والإدخال الحي عبر API/WS؛ التضمينات والتعارض الدلالي يحتاجان Ollama مع نموذج embeddings (غير مثبت هنا؛ FTS يعمل مع fallback)؛ Reflect/الرسم/الكتل/Instincts معطّلة افتراضياً؛ Curator يرفض المدمجة ويغطي مهارات المستخدم فقط؛ Bench mock افتراضي بلا إنترنت؛ معالج أول تشغيل وSlots غير منفّذين؛ لا نشر متاجر/توقيع.
- **CLI/TUI:** حلقة TTY التفاعلية غير مختبرة آلياً (لا اختبار PTY)، و`/steer` في TUI إرشاد للدور التالي (بينما طابور steer في النواة يُستهلك بين الخطوات)، و`/compress` تقليم صريح بملخص، و`/update` داخل TUI فحص فقط (بينما `kai update --install --yes` يحمّل ويستخرج دون استبدال)، وأوامر `/reasoning` `/fast` `/voice` `/kanban` غير مدعومة؛ `kai-api` يعتمد `rich>=13.0`.
- **تكلفة/حدود المزايا الجديدة:** `model_fallback` ≤5؛ تدوير المفاتيح يعتمد على استجابة المزود؛ ضغط LLM قد يفشل فيتراجع للتقليم؛ prompt cache إرشادي؛ إيصالات إعادة المحاولة تنقّي البيانات وتعيد استخدام الأدوات الناجحة المحفوظة فقط؛ المعاينات لقطات محفوظة (حد 50/جلسة) لا بث حي؛ Embeddings والتعارض الدلالي يحتاجان Ollama مع نموذج embeddings وFTS يعمل مع fallback؛ Reflect/الرسم/الكتل/Instincts معطّلة افتراضياً؛ Curator للمستخدم فقط؛ Bench mock افتراضي؛ التعلّم معطّل افتراضياً؛ مزوّد ملف المستخدم خارجي اختياري؛ الجدولة الطبيعية تحتاج نموذجاً وتأكيداً؛ `insights` تحليلات محدودة النطاق؛ PWA تحتاج HTTPS/localhost؛ Linux/macOS workflow غير موقّع ولا يبني حزماً هنا.
- **حدود التوزيع والمتاجر:** لا توقيع/تصديق حقيقي ولا شهادات، لا تطبيقات iOS/Android، لا متجر إضافات، لا SDK سحابي رسمي (المتاح محوّلات أوامر)، ولا استيراد إعدادات كامل (قائمة سماح فقط).
- **قابلية الصيانة:** نمو ملفات كبيرة (gateway/container/store/agent) وتعدد قواعد SQLite؛ أُضيف إطار هجرات مرقّم لـ`kai.db` (1..7) و`plans.db` (1..3) و`scheduler.db` (1..4) لكنه أمامي فقط و`kai-bots` ما زال بهجرته الخاصة؛ يلزم اختبار ترقية إنتاجية ونسخ آمن قبل هجرات معقدة.
- **النسخ الاحتياطي:** الأرشيف غير مشفّر وقد يحتوي بيانات حساسة، جزئي (لا يشمل skills/workspace/uploads/الأسرار)، الإنشاء/الاستعادة CLI فقط بلا جدولة/استبقاء، و`GET /api/backup/preview` قراءة فقط لا ينشئ نسخة ولا يتحقق من إيقاف البوابة؛ لا تعتمد عليه كنسخة تعافي كاملة.
