<p align="center">
  <img src="assets/brand/kai-logo.png" width="132" alt="KAI logo" />
</p>

<h1 align="center">KAI · كاي</h1>

<p align="center">
  <strong>إطار عمل مفتوح المصدر وقابل للتوسعة لوكلاء الذكاء الاصطناعي، عربي أولاً.</strong><br/>
  <em>Built by Arabs. For a Smarter Future.</em>
</p>

<p align="center">
  <a href="README.en.md">English</a> ·
  <a href="docs/RUN_GUIDE.ar.md">دليل التشغيل</a> ·
  <a href="docs/SKILLS.md">المهارات</a> ·
  <a href="docs/BOTS.md">البوتات</a> ·
  <a href="docs/CONNECTIONS.md">الربط والتكاملات</a> ·
  <a href="docs/ARCHITECTURE.md">المعمارية</a> ·
  <a href="docs/RELEASE_NOTES_v0.1.0.md">ملاحظات الإصدار</a> ·
  <a href="ROADMAP.md">خارطة الطريق</a> ·
  <a href="CONTRIBUTING.md">المساهمة</a> ·
  <a href="SECURITY.md">الأمان</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-0.1.0-00C2FF?style=for-the-badge" alt="الإصدار 0.1.0" />
  <img src="https://img.shields.io/badge/license-Apache_2.0-blue?style=for-the-badge" alt="رخصة Apache 2.0" />
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/tests-632_pytest_%C2%B7_192_Vitest_%C2%B7_9_E2E-2EA44F?style=for-the-badge" alt="الاختبارات" />
  <img src="https://img.shields.io/badge/interface-Arabic_first-00C2FF?style=for-the-badge" alt="عربي أولاً" />
</p>

![واجهة محادثة كاي بالهيكل الجديد مع شريط الأدلة (لقطة تجريبية)](docs/screenshots/13-evidence-ar.png)

**كاي (KAI)** وكيل ذكاء اصطناعي حقيقي يعمل على جهازك أو مع النماذج السحابية التي تختارها. يشغّل حلقة وكيل كاملة مع بث الردود واستدعاء الأدوات، ويتذكر المحادثات في SQLite مع بحث عربي وإنجليزي، ويحمّل مهارات موثّقة، ويفوّض المهام لوكلاء فرعيين، ويجدول المهام المتكررة، ويأتي بواجهة سطح مكتب عربية RTL وإنجليزية LTR بهيكل جديد: رف أيقونات رفيع، لوحة محادثات هادئة، مسرح داكن بطبقات، ومحادثة مركزية موزعة بعمق.

> **استقلال كامل:** KAI تنفيذ أصلي مكتوب من الصفر. ندرس Hermes Agent وoh-my-hermes كمراجع معمارية للأفكار فقط، دون نسخ أي كود أو أصول أو نصوص أو شعارات. التفاصيل في [research/](research/).

## لماذا KAI؟

| | |
|---|---|
| **عربي أولاً** | واجهة RTL كاملة، خطوط عربية مضمّنة، وتبديل فوري بين العربية والإنجليزية دون إعادة تحميل. |
| **محلي أولاً** | يعمل مع Ollama بلا مفتاح API وبلا إنترنت. المزودون السحابيون اختياريون بالكامل. |
| **آمن افتراضياً** | القراءة تلقائية، الكتابة والتشغيل يحتاجان موافقة، الأوامر المدمّرة مرفوضة صلبة، ومجلد العمل محمي. |
| **قابل للتوسعة** | 12 حزمة Python مستقلة، 23 مهارة مدمجة، بوتات KAI بملفات تعريف وقوالب، أدوات مسجّلة، طبقة قنوات موحّدة، وكلاء فرعيون، ومجدول مهام مدمج. |
| **سطح مكتب حقيقي** | واجهة React + TypeScript + Tailwind داخل غلاف Tauri 2 خفيف. |

## ما يعمل الآن

| المجال | الحالة |
|---|---|
| حلقة الوكيل: بث الردود، استدعاء الأدوات، الإلغاء، إعادة المحاولة، المهل الزمنية، وحدود صارمة للخطوات والوقت والاستدعاءات والرموز | ✅ منفّذ ومختبَر |
| مزودو النماذج: Ollama المحلي، OpenAI، OpenRouter، Anthropic، وأي نقطة نهاية متوافقة مع OpenAI مع اختبار اتصال وحفظ آمن للمفاتيح | ✅ |
| الأدوات: `file_manager`، `terminal`، `python_runner`، `git`، `web_search`، `http_request`، `system_info`، `browser` (Playwright)، `delegate_task` | ✅ (أداة المتصفح تحتاج تثبيت Playwright الاختياري) |
| حماية SSRF لأداة `http_request`: تقبل `http`/`https` فقط وترفض أسماء `localhost`/`*.localhost`/`*.local`/`*.internal` وكل العناوين غير العامة (loopback/private/link-local مثل `169.254.169.254`/unspecified/multicast/reserved/site-local وIPv4-mapped IPv6) بعد حل DNS لكل العناوين، وتدير التحويلات يدوياً حتى 5 وتعيد فحص كل هدف تحويل وتزيل ترويسات الاعتماد عند تغيّر المضيف؛ إعداد `http_allow_private` (منطقي، افتراضياً `false`) يسمح صراحة بالعناوين الخاصة عبر `/api/settings` و`settings.json` مع بقاء منع غير `http`/`https` وحد التحويلات | ✅ متوفر الآن (لا حقل له في لوحة الإعدادات بعد) |
| الصلاحيات: قراءة تلقائية، كتابة وتشغيل بموافقة، عمليات خطرة بموافقة صريحة، قائمة منع صلبة للأوامر المدمّرة، وسجن مجلد العمل | ✅ |
| الذاكرة: محادثات وحقائق وتفضيلات وملخصات جلسات، نطاقات `global`/`project`/`session` وأسباب حفظ وعدّاد استخدام، بحث FTS5 عربي وإنجليزي، إخفاء الأسرار ورفض تخزينها | ✅ |
| المهارات: 23 مهارة مدمجة أصلية (5 أساسية + 18 في 6 فئات)، `SKILL.md` مع تحقق موسّع وفئات ومجلدات دعم، فهرس خفيف تلقائي في رسالة النظام، كتالوج ومثبّت آمن (مجلد/ZIP/GitHub@commit) وقفل وفاحص وتعطيل/تمكين وتحديث وإزالة، وأوامر `kai skills` وواجهة REST، وإنشاء/حذف مهارات المستخدم؛ أداتا `skills_list` و`skill_view` للوكيل (قراءة بلا موافقة وقراءة آمنة للمراجع داخل مجلد المهارة)، وموجّه مهارات عربي/إنجليزي حتمي (triggers + BM25 + عتبات، تحميل أو اقتراح حتى 3 مرشحين أو لا شيء) مع `skills_auto_route` الافتراضي `true` وحدثي `skill_loaded` (مع reason/score) و`skill_candidates`، والاختيار الصريح `--skill`/`skill_names` يتقدّم دائماً؛ والمهارة تضيّق الأدوات ولا توسّعها؛ وقائمة السحب المحلية `schema=1` تدعم الاسم/الإصدار ومصدر المهارة عبر `repos`/`urls` الاختياريين (تطبيع المضيف/المسار وفك ترميز النسبة وإزالة `.git` وربط روابط `github.io` الحسابية/المشروعية بالمستودع) وترفض التحميل/الإنشاء/التحديث برسالة تتضمن إشعاراً أمنياً بتغيير كلمات المرور والمفاتيح من جهاز نظيف؛ واكتشاف المهارات يزيل التكرار بهوية المجلد الحقيقية (`st_dev`/`st_ino` أو `realpath`+`normcase`) مع إبقاء صفوف المعطّل/المسحوب وأسماء التعطيل المحفوظة ([docs/SKILLS.md](docs/SKILLS.md)) | ✅ (لوحة المهارات: تبويبا المثبتة والكتالوج، بحث وتصفية بالفئة والحالة، حوار تثبيت آمن من GitHub/مجلد/ZIP مع عرض الفحص وتجاوز التحذير بعد تأكيد صريح، تفعيل/تعطيل، تحديث مع خيار التجاوز عند التعديل المحلي، الملفات والمراجع والنص الخام، وإزالة تكرار صفوف المهارات بحسب الاسم + المجلد الحقيقي مع إبقاء تنبيهات السحب، وعرض سبب السحب والتحذير كاملاً دون قص، واستبعاد المهارات المسحوبة من قائمة اختيار مهارات البوت وإظهارها كتنبيهات غير قابلة للتفعيل، واستهداف المهارات المتشابهة بالمسار) |
| الوكلاء الفرعيون: تفويض متوازٍ، جلسات فرعية معزولة ومخفية من السجل، حدود ومهل | ✅ |
| المجدول: مهام مرة واحدة أو كل فترة أو Cron، إيقاف مؤقت واستئناف، سجل تنفيذ، وإشعارات واجهة | ✅ |
| البوابة: FastAPI REST + WebSocket للبث وبطاقات الموافقة، محلية افتراضياً، ورمز حامل اختياري للشبكة المحلية | ✅ |
| هيكل الواجهة الجديد (2026-12-24): رف أيقونات `icon-rail` بعرض 56px على الحافة الأمامية (يمين RTL/يسار LTR) بأيقونات Lucide وأسماء وصول ومؤشر تحديد ناعم، ولوحة محادثات `sidebar` بعرض 300px بهوية KAI بخط سيريف نظامي ووصف فرعي وزر «محادثة جديدة» وبحث ومثبتة/الأخيرة ووضع الوكيل والحالة، ومسرح `.app-main` بزوايا 22px وحدود شعرية وخلفية CSS بطبقات (تدرجات/وهج/حبيبات بلا صور)، ومحادثة مركزية 780px برسائل مستخدم شفافة وردود مساعد نصية بلا أفاتار/كروت وصندوق إدخال docked بعرض 720px بصف علوي للبوت/النموذج/وضع الوكيل، وإعدادات كبطاقة overlay داخل المسرح بزر إغلاق X وEsc وعمود تنقل 204px ومحتوى أقصى 640px، وجوال ≤900px بشريط تنقل سفلي 60px وsheet للمحادثات | ✅ متوفر الآن ([docs/UI_UX_SPEC.md](docs/UI_UX_SPEC.md)) |
| الواجهة: محادثة، مبدّل البوتات، سجل، مسودات لكل محادثة، محادثات مثبتة، طابور رسائل محلي، مهام، خطط (مخططات DAG وأهداف دائمة بجولات)، مهارات (المثبتة والكتالوج، بحث وتصفية بلا صفوف مكررة، إزالة تكرار بحسب الاسم والمجلد الحقيقي، سبب السحب والتحذير كاملاً، المهارات المسحوبة كتنبيهات فقط ومستبعدة من الاختيار، تثبيت آمن مع الفحص، تفعيل/تعطيل وتحديث بالمسار عند تشابه الأسماء، الملفات والمراجع والنص الخام)، بوتات، الربط، ذاكرة، نماذج، أدوات (مع خوادم MCP)، إعدادات، نظام التصميم، وصحة النظام | ✅ |
| الإعدادات والمظهر ولوحة الأوامر والأيقونات: بطاقة إعدادات overlay بثمانية تبويبات (عام، المظهر، التوجيه، الوكيل، الأمان، البيانات، الاختصارات، حول) وبحث داخلي؛ سمة داكن/فاتح/النظام، 4 مجموعات ألوان (`cyan`/`azure`/`emerald`/`amber` عبر `data-accent`)، حجم خط (`small`/`medium`/`large`)، كثافة شريط جانبي (`comfortable`/`compact`)، تقليل الحركة؛ حفظ خادمي للمفاتيح `theme`/`accent`/`font_scale`/`sidebar_density`/`reduce_motion` في `/api/settings`؛ لوحة أوامر `Ctrl/Cmd+K` بالبحث والتنقل والتنفيذ؛ اختصارات `Ctrl/Cmd+N` و`Ctrl/Cmd+,` و`Ctrl/Cmd+B` و`Esc`؛ أيقونات Lucide خطية موحّدة داخل `IconTile` بلا إيموجي | ✅ متوفر الآن ([docs/UI_UX_SPEC.md](docs/UI_UX_SPEC.md)) |
| هيكل سطح المكتب: Tauri 2 مع مُثبّت Windows NSIS | ✅ |
| سطر الأوامر: `kai serve`، `kai chat`، `kai bots`، `kai plan`، `kai goal`، `kai mcp`، `kai telegram`، `kai skills`، `kai doctor`، `kai models`، `kai version` | ✅ |
| جسر تلغرام الأصلي: long polling بلا webhook، قائمة سماح للمستخدمين/المحادثات، جلسة مستقلة لكل محادثة، وأوامر `/start` و`/help` و`/new`، وموافقات بأزرار Inline مربوطة بصاحب الطلب | ✅ (يحتاج توكن BotFather — [docs/TELEGRAM.md](docs/TELEGRAM.md)) |
| قسم «الربط والتكاملات» داخل التطبيق: مدخل «الربط» ولوحة `ConnectionsPanel` (بطاقة تلغرام: توكن مخفي لا يُعاد، قائمة سماح، اختبار `getMe` حقيقي، تشغيل/إيقاف، طلبات معلقة وزر «سماح»، قطع اتصال بتأكيد) وبطاقات القنوات القادمة «قريباً» | ✅ متوفر الآن (12 اختبار واجهة، وتحقّق حي على @Aerrzaeen_bot) — [docs/CONNECTIONS.md](docs/CONNECTIONS.md) |
| خادم قسم الربط: `packages/kai-channels` و`/api/connections` (حالة كاملة دون التوكن، حفظ/اختبار/سماح/قطع اتصال، وتشغيل تلقائي لجسر تلغرام داخل `kai serve` عند `enabled=true`) | ✅ متوفر الآن ([docs/CONNECTIONS.md](docs/CONNECTIONS.md)) |
| تطوير المهارات P0+P1: فئات ومراجع، 18 مهارة أصلية جديدة (المجموع 23)، فهرس في البرومبت، كتالوج ومثبّت آمن وقفل وفاحص وتعطيل عبر API وCLI؛ وأداتا `skills_list`/`skill_view` والموجّه الحتمي العربي/الإنجليزي (`skill_router`) وإعداد `skills_auto_route` (افتراضياً `true`) وأحداث `skill_loaded` و`skill_candidates` | ✅ متوفر الآن ([docs/SKILLS.md](docs/SKILLS.md)) |
| بوتات KAI (P2): `packages/kai-bots` بملفات تعريف (شخصية، نموذج/مزود، مهارات، أدوات مسموحة، مساحة عمل، لغة، سياسة موافقات)، 6 قوالب أصلية، بوت افتراضي محمي وترحيل الجلسات القديمة، موزّع `BotDispatcher` وعزل الجلسات/المهارات/الأدوات/مساحة `<workspace>/bots/<slug>`، REST `/api/bots`، CLI `kai bots` و`kai chat --bot`، لوحة `BotsPanel` ومبدّل `BotSwitcher` | ✅ متوفر الآن ([docs/BOTS.md](docs/BOTS.md)) |
| توجيه النماذج حسب فئة المهمة (v0.2): `kai_core/task_router.py` مصنّف حتمي عربي/إنجليزي إلى `chat`/`research`/`code`/`tools-heavy`/`summarize`؛ إعدادا `routing_enabled` (افتراضياً `false`) و`routing_chains` (سلاسل `provider:model`، حد 16 لكل سلسلة) في `/api/settings` و`settings.json`؛ عند التفعيل وفقط دون اختيار صريح أو نموذج خاص بالبوت يُختار أول نموذج متاح من سلسلة الفئة ويُطلق `route_changed` عند التغيير مع سطر «تم توجيه هذه المهمة إلى» في المحادثة؛ `POST /api/route/preview`؛ CLI `kai route preview`؛ تبويب «التوجيه» في الإعدادات مع toggle والسلاسل واقتراح النماذج والمعاينة | ✅ متوفر الآن ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| الدليل قبل إعلان الإنجاز (Evidence): سجل لكل تشغيل (`kai_core/evidence.py`: `EvidenceLedger` و`compute_run_status`) يسجّل نتيجة الأدوات الحقيقية؛ ثلاث حالات: `answered` بلا إجراءات، `verified` عند تحقق ناجح (`command_exit`/`test_summary`/`user_accepted`) بعد آخر فشل، `reported_done` فيما عدا ذلك؛ حدث `evidence` قبل `done` وحقلا `evidence_status`/`evidence` في `done`؛ سطر إرشادي أصلي في رسالة النظام؛ شارة «مُتحقق»/«تم معلن»/«إجابة» وقائمة أدلة قابلة للطي في `ChatView` | ✅ متوفر الآن ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| الذاكرة v0.2: مراجعة مكتوبة ونطاقات وميزانية توكنات — `kai_memory/recall.py`: `build_recall_pack` حتمي يحترم النطاق وميزانية `memory_recall_tokens` (600 افتراضياً، 100..4000) ويرشّح التكرار ويرتّب التفضيل ثم الحقيقة ثم الأحدث مع أسباب استبعاد `scope_mismatch`/`no_match`/`token_budget`/`duplicate`؛ جدول `memory_reviews` بحالات `deferred`/`admitted`/`refused` وسبب مكتوب إلزامي للقبول والرفض (409/400/404)؛ REST `GET/POST /api/memories` (مع `scope` و`reason`)، `GET /api/memories/reviews`، `POST /api/memories/proposals`، `POST /api/memories/reviews/{id}/admit` و`/refuse`، `POST /api/memories/recall-preview`؛ لوحة الذاكرة بتبويبات الفعّالة/قائمة المراجعة/المرفوضة وشارات النطاق وسبب الحفظ وعدّاد الاستخدام وحوارَي قبول/رفض بسبب إلزامي وقسم «لماذا لم تُستدعَ؟» وميزانية قابلة للحفظ والتحقق | ✅ متوفر الآن ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| تصدير واستيراد المحادثات: `GET /api/sessions/{id}/export?format=markdown` أو `format=json` مع `Content-Disposition` وتجاهل رسائل النظام وتنقية `tool_calls` والأسرار، JSON بصيغة `kai.session.v1`؛ `POST /api/sessions/import` بتحقق صارم (المخطط، الأدوار user/assistant/tool، المحتوى، حد 5000 رسالة و5MB) ينشئ جلسة جديدة دائماً ويعيد `{session, imported_messages}` دون المساس بالأصلية؛ زرّا «تصدير Markdown»/«تصدير JSON» مع حالات تحميل/تعطيل وتغذية راجعة حقيقية في المحادثة، وزر «استيراد محادثة» في سجل المحادثات مع عرض خطأ الخادم وإعادة المحاولة | ✅ متوفر الآن ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| مخطط المهام DAG ولوحة الخطط (TaskGraph): `packages/kai-agents` (`graph.py`/`store.py`/`runner.py`) بتحقق صارم (هدف 1..2000 حرفاً، 1..20 عقدة، معرّف فريد، اعتماديات معروفة بلا دورات، `max_parallel` 1..4)؛ `PlanStore` في `<data_dir>/plans.db` بحالات `queued`/`running`/`completed`/`verified`/`reported_done`/`failed`/`stopped` وحالات عقد `pending`/`running`/`done`/`failed`/`skipped`؛ `TaskGraphRunner` ينفّذ العقد الجاهزة بالتوازي ويمرّر فقط مخرجات الاعتماديات المعلنة (مقتطعة عند 4000 حرف)، فشل عقدة يتخطّى التابعين مع استمرار المستقلين، و`verify=true` ينجح فقط عند `ok` و`evidence_status=verified`، والإيقاف يلغي التشغيل؛ كل عقدة وكيل فرعي بلا `delegate_task` ويخضع لـ`auto_approve` الحالي فقط دون موافقات تفاعلية؛ REST `POST/GET /api/plans` و`GET /api/plans/{id}` و`POST /api/plans/{id}/run` و`/stop`؛ CLI `kai plan run <file.json>` و`list` و`show`؛ لوحة «الخطط» من رف الأيقونات (أيقونة «الخطط») ولوحة الأوامر لإنشاء الخطط ومتابعة العقد والاعتماديات والتقدم والمخرجات وتشغيلها/إيقافها | ✅ متوفر الآن ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| خوادم MCP (stdio وStreamable HTTP): `packages/kai-tools/kai_tools/mcp.py` — مخزن `<data_dir>/mcp.json` (كتابة ذرّية وصلاحية 0600 أفضل جهد) بحد 20 خادماً ونقل `transport: stdio|http|auto` (auto يحسم command→stdio وurl→http، ولا يُقبل الأمر والرابط معاً)؛ stdio: command وargs ≤50 وenv ≤64 و`McpClient` JSON-RPC 2.0 بأسطر JSON عبر `create_subprocess_exec` بلا shell وحد سطر 2MB وتنظيف terminate ثم kill؛ http (جديد): url من http/https بلا بيانات اعتماد بطول ≤2048 وheaders ≤64 (مفتاح HTTP صالح ≤128 وقيمة سطر واحد ≤4096) عبر POST JSON-RPC مع قبول رد JSON مباشر أو SSE (`text/event-stream`/`data:`) وحفظ `Mcp-Session-Id` وإعادة إرساله، Accept: application/json وtext/event-stream، `follow_redirects=False` و`trust_env=False`، حد استجابة 2MB، وإغلاق عميل httpx؛ قيم env والـheaders سرية لا تُعاد أبداً (تعرض `env_keys`/`header_keys` فقط) وتُنقّى من الأخطاء والسجل؛ نفس تسجيل الأدوات `mcp__<server>__<tool>` وصلاحية `read` فقط عند `readOnlyHint=true` وإلا `execute`، وإزالة الأدوات عند التعطيل/الحذف/إعادة التحميل وفشل خادم لا يمنع الإقلاع؛ REST `GET/PUT/DELETE /api/mcp/servers` و`/test` و`/reload`؛ CLI `kai mcp list/add/remove/test/enable/disable` مع `--url` و`--header KEY=VALUE` و`--transport`؛ لوحة الأدوات تعرض البطاقات والأدوات والحالة لكن نموذج الإضافة/التعديل ما زال stdio فقط | ✅ متوفر الآن (HTTP يُضبط عبر REST/CLI؛ UI HTTP غير معروض بعد) ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| قياس التكلفة التقديرية: `kai_core/pricing.py` يحسب `estimate_cost` من `model_prices` (خريطة `provider:model` أو `model` إلى `{input, output}` سعر المليون توكن؛ أولوية `provider:model` ثم model وحده) بصيغة `(prompt*input + completion*output)/1,000,000`؛ التحقق يرفض المفاتيح الفارغة/الطويلة/التحكمية والقيم السالبة/غير المنتهية/غير الرقمية/الناقصة (حد 200 مفتاح) ويتجاهل التعديل غير الصالح محتفظاً بالحالي؛ لا جدول أسعار مضمّن ولا محرر أسعار في لوحة الإعدادات (يُضبط عبر `PUT /api/settings` أو `settings.json`)؛ حقول `cost_usd`/`cost_known` في `usage` و`done` مع `null/false` عند غياب السعر أو التوكنات أو الخطأ المبكر (بلا صفر مضلل، مع صفر معروف للسعر الصفري بتوكنات >0)؛ حفظ كل تشغيل في جدول `run_costs` وREST `GET /api/cost/summary` و`GET /api/usage/cost` (إجمالي المعروف وعدّاد المعروف/المجهول بعملة USD)؛ عرض «التكلفة التقديرية: $x.xxxx» أو «التكلفة غير معروفة» تحت رد المساعد عند وجود حقول التكلفة فقط | ✅ متوفر الآن ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| ملخص الذاكرة (للقراءة فقط): `GET /api/memories/summary` محمي بالمصادقة ويعيد `total_active` و`pending_reviews` و`refused_reviews` و`by_kind` و`by_scope` (المفاتيح global/project/session دائماً) و`most_used` (أعلى 5 بترتيب use_count ثم last_used_at ثم id) و`recently_used` (أعلى 5 بترتيب last_used_at ثم id) و`unused_count`؛ لا يعدّل عدّادات الاستخدام أو الطوابع الزمنية؛ تبويب «الملخص» الجديد في لوحة الذاكرة (أربعة تبويبات) ببطاقات إجماليات وتوزيعات بأشرطة وقائمتين الأكثر/آخر استخدام وزر تحديث وحالات تحميل/فراغ/خطأ | ✅ متوفر الآن ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| صفحة نظام التصميم داخل التطبيق: عرض `design` أصلي في `DesignSystemPanel.tsx` يُفتح من لوحة الأوامر («فتح نظام التصميم») ومن زر في تبويب «حول» بالإعدادات (بلا مدخل في رف الأيقونات)؛ يعرض الألوان (بطاقات داكن/فاتح، 6 متغيرات وقيمها المحسوبة مع شارة الوضع الحالي)، أحجام الخطوط (8)، الحدود والزوايا (9)، عينات الأزرار والحقول والشارات وحالات التركيز/الخطأ/التعطيل، 49 أيقونة Lucide في 5 فئات، و7 قواعد استخدام؛ للقراءة والمعاينة فقط بلا تعديل أو تصدير | ✅ متوفر الآن ([docs/UI_UX_SPEC.md](docs/UI_UX_SPEC.md)) |
| الأهداف الدائمة (Persistent goals): `PersistentGoalRunner` وجداول `goal_runs`/`goal_rounds` في `plans.db` بحدود (هدف ومعيار إنجاز 1..2000 حرفاً، جولات 1..10 افتراضياً 3، وقت 30..3600 ثانية افتراضياً 300، توكنات 1000..500000 افتراضياً 50000) وحالات `queued`/`running`/`paused`/`completed`/`completed_unverified`/`failed`/`stopped`؛ كل جولة تخزن الأسلوب والأمر والمخرجات والدليل وبصمة الفشل والتوكنات والثواني؛ `completed` فقط عند `evidence_status=verified` وإلا `completed_unverified` عند استنفاد الجولات/التوكنات/الوقت؛ الأساليب `direct`→`stepwise`→`verify-first` تُبدَّل بعد تكرار نفس بصمة الفشل في جولتين متتاليتين؛ إيقاف مؤقت ينهي الجولة الجارية ثم ينتظر، واستئناف يكمل من الحالة المحفوظة، وإيقاف نهائي يلغي الجولة الجارية، ومشغّل واحد فقط لكل هدف؛ REST `POST/GET /api/goals` و`GET /api/goals/{id}` و`POST /api/goals/{id}/start`/`pause`/`resume`/`stop`؛ CLI `kai goal start/list/show`؛ تبويب «الأهداف الدائمة» داخل لوحة «الخطط» (نموذج إنشاء وتحقق محلي، قائمة/تصفية، تفاصيل ومقاييس ميزانية وسجل جولات وأساليب وتحديث تلقائي) | ✅ متوفر الآن ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| تعدد بوتات تلغرام والمجموعات وربط بوتات KAI بالقنوات | ⏳ مخطط P3 — تلغرام الحالي أحادي البوت ولا يمرّ عبر بوتات KAI ([docs/BOTS.md](docs/BOTS.md)) |
| الاختبارات: pytest وVitest وPlaywright E2E وGitHub Actions CI | ✅ 632 اختبار pytest ناجحاً + 3 مُتخطّيات (اختبارا Ollama الحيّان + اختبار روابط رمزية على ويندوز) · 192 Vitest · 21 ملفاً · 9 E2E |
| قنوات Discord وWhatsApp وSlack وSignal والبريد الإلكتروني وSMS وMatrix وMicrosoft Teams | ⏳ قادمة، غير منفّذة — تظهر «قريباً» ولا تقبل أي تفعيل ([docs/CONNECTIONS.md](docs/CONNECTIONS.md)) |
| الذاكرة المتجهية، الصوت، وحزم لكل الأنظمة | ⏳ إصدارات لاحقة، انظر [ROADMAP.md](ROADMAP.md) |

## لقطات من التطبيق

| المحادثة (لقطة سابقة قبل إعادة تصميم الهيكل) | الإعدادات: تبويب المظهر (هيكل جديد) |
|:---:|:---:|
| ![محادثة كاي — لقطة من الهيكل السابق](docs/screenshots/01-chat-ar.png) | ![بطاقة الإعدادات overlay بالهيكل الجديد — تبويب المظهر والسمات والأكسنت وحجم الخط والكثافة](docs/screenshots/09-settings-ar.png) |
| **المهارات: تبويبا المثبتة والكتالوج (هيكل جديد)** | **المهام (لقطة من الهيكل السابق)** |
| ![المهارات بتبويبي المثبتة والكتالوج داخل الهيكل الجديد](docs/screenshots/04-skills-ar.png) | ![المهام — لقطة من الهيكل السابق](docs/screenshots/05-tasks-ar.png) |
| **الذاكرة (لقطة من الهيكل السابق)** | **الشاشة الرئيسية (لقطة من الهيكل السابق)** |
| ![الذاكرة](docs/screenshots/06-memory-ar.png) | ![الشاشة الرئيسية](docs/screenshots/07-home-ar.png) |
| **لوحة الأوامر (Ctrl/Cmd+K) — هيكل جديد** | **البوتات (بيانات تجريبية) — هيكل جديد** |
| ![لوحة الأوامر فوق الهيكل الجديد بالعربية](docs/screenshots/10-command-palette-ar.png) | ![لوحة بوتات كاي بالهيكل الجديد وبطاقات البوت الافتراضي وبوتات تجريبية](docs/screenshots/11-bots-ar.png) |
| **الربط بالهيكل الجديد: بطاقة تلغرام تعمل + بطاقات «قريباً»** | **Connections in the new shell: live Telegram card + coming-soon channels** |
| ![الربط بالعربية — بطاقة تلغرام تعمل وبطاقات القنوات القادمة](docs/screenshots/08-connections-ar.png) | ![الربط بالإنجليزية — بطاقة تلغرام تعمل وبطاقات القنوات القادمة](docs/screenshots/08-connections-en.png) |
| **التوجيه: بطاقة الإعدادات overlay بالهيكل الجديد (بيانات تجريبية)** | **Routing: Settings overlay in the new shell (demo data)** |
| ![تبويب التوجيه بالعربية — مفتاح التفعيل وسلاسل نماذج تجريبية demo:kai-*](docs/screenshots/12-routing-ar.png) | ![Routing tab in English — enable switch and clearly fake demo:kai-* chains](docs/screenshots/12-routing-en.png) |
| **الدليل قبل الإنجاز بالهيكل الجديد: محادثة مركزية وقائمة أدلة (نموذج تجريبي)** | **Evidence in the new shell: centered chat and expanded evidence list (demo scripted model)** |
| ![شارة مُتحقق وقائمة أدلتين من تشغيل تجريبي بنموذج سكربت في واجهة كاي العربية](docs/screenshots/13-evidence-ar.png) | ![Verified badge and two evidence items from a scripted demo run in the KAI English UI](docs/screenshots/13-evidence-en.png) |
| **الذاكرة: قائمة المراجعة (بيانات تجريبية)** | **Memory: Review queue (demo data)** |
| ![قائمة المراجعة بالعربية — اقتراحات تجريبية واضحة مع شارات النطاق والسبب وزرَي القبول والرفض](docs/screenshots/14-memory-review-ar.png) | ![Review queue in English — clearly fake Demo proposals with scope badges, written reasons and Admit/Refuse buttons](docs/screenshots/14-memory-review-en.png) |
| **الذاكرة: «لماذا لم تُستدعَ؟» (بيانات تجريبية)** | **Memory: Why wasn't it recalled? (demo data)** |
| ![قسم لماذا لم تُستدعَ بالعربية — ذكرى مستخدمة وأربع مستبعدة بأسبابها ضمن ميزانية 100](docs/screenshots/15-memory-recall-ar.png) | ![Why wasn't it recalled in English — one used memory and four excluded memories with reasons under a 100-token budget](docs/screenshots/15-memory-recall-en.png) |
| **تصدير المحادثة: أزرار Markdown وJSON (بيانات تجريبية)** | **Conversation export: Markdown and JSON buttons (demo data)** |
| ![محادثة كاي العربية مع محادثة تجريبية وزرَي تصدير Markdown وJSON ورسالة نجاح التصدير](docs/screenshots/16-chat-export-ar.png) | ![KAI English chat with a clearly fake demo conversation, Export Markdown/JSON buttons and a real export success message](docs/screenshots/16-chat-export-en.png) |
| **استيراد المحادثة من سجل المحادثات (بيانات تجريبية)** | **Conversation import in Chat History (demo data)** |
| ![سجل المحادثات بالعربية مع زر استيراد محادثة وجلسات تجريبية بعد استيراد ملف JSON تجريبي](docs/screenshots/17-history-import-ar.png) | ![Chat History in English with the Import conversation button and demo sessions after importing a fake JSON file](docs/screenshots/17-history-import-en.png) |
| **الخطط: مخطط مهام تجريبي (بيانات تجريبية)** | **Plans: demo task graph (demo data)** |
| ![لوحة الخطط بالعربية — ثلاث خطط تجريبية ومخطط تفصيلي بأربع عقد واعتماديات وحالات منجزة وقيد التشغيل وفي الانتظار](docs/screenshots/18-plans-ar.png) | ![Plans panel in English with three fake demo plans and a run detail containing four nodes, dependencies and done/running/pending states](docs/screenshots/18-plans-en.png) |
| **خوادم MCP: خادم تجريبي متصل وآخر بخطأ (بيانات تجريبية)** | **MCP servers: connected and error demo servers (demo data)** |
| ![لوحة الأدوات بالعربية — قسم خوادم MCP بخادم توثيق تجريبي متصل وأدواته، وخادم تجريبي معطوب بخطأ وهمي وشارات أسماء env فقط](docs/screenshots/19-mcp-ar.png) | ![Tools panel in English with the MCP servers section showing a connected demo docs server and its tools plus a broken demo server with a fictional error and env key names only](docs/screenshots/19-mcp-en.png) |
| **الأهداف الدائمة: هدف مكتمل غير مُتحقق وآخر مُتحقق (بيانات تجريبية)** | **Persistent goals: completed unverified and verified demo goals (demo data)** |
| ![تبويب الأهداف الدائمة بالعربية — هدف تجريبي مكتمل غير مُتحقق بثلاث جولات وأساليب direct/direct/stepwise ومقاييس ميزانية، وهدف تجريبي آخر مكتمل](docs/screenshots/20-goals-ar.png) | ![Persistent goals tab in English with a completed_unverified demo goal showing three rounds, direct/direct/stepwise approaches and budget meters, plus a verified demo goal in the list](docs/screenshots/20-goals-en.png) |

| Settings overlay: Appearance tab (English, new shell) | Command palette (English, new shell) |
|:---:|:---:|
| ![KAI settings overlay in the new shell — appearance tab with theme, accent, font size and density](docs/screenshots/09-settings-en.png) | ![KAI command palette over the new shell in English](docs/screenshots/10-command-palette-en.png) |
| **Bots: demo profiles in the new shell (English)** | |
| ![KAI bots panel in the new shell with clearly fake demo profiles](docs/screenshots/11-bots-en.png) | |

لقطات «الربط» تعرض بطاقة تلغرام بحالة «يعمل» مع توكن محفوظ (شارة «التوكن محفوظ بأمان» وحقل فارغ عمداً) وبطاقات القنوات الأخرى بوسم «قريباً» فقط. لقطتا «البوتات» تعرضان **بيانات عرض تجريبية** (البوت الافتراضي وبوتا بريد ومراجعة كود وهميان) وليست ملفات مستخدم. لقطتا «التوجيه» تعرضان **إعدادات وسلاسل نماذج وهمية** بصيغة `demo:kai-*` (مثل `demo:kai-coder` و`demo:kai-demo-7b`) وليست نماذج المستخدم. لقطتا «الدليل» ناتجتان عن تشغيل فعلي في خادم تجريبي داخل الذاكرة بمجلد بيانات ومساحة عمل مؤقتتين ونموذج سكربت وهمي (`scripted-demo`) ينفّذ فعلاً أداة `python_runner` مرتين (فحص فاشل ثم اختبار unittest ناجح في مساحة مؤقتة)، عبر `python scripts/capture_evidence_screenshots.py`، ولا تستخدمان أي مفاتيح أو بيانات أو نماذج حقيقية. بقية اللقطات تُولَّد بأمان عبر `python scripts/capture_screenshots.py` على خادم تجريبي بمجلد بيانات مؤقت واعتراض مسارات Playwright لبيانات وهمية (`kai_demo_bot` و`kai-demo-7b` والبوتات والنماذج وسلاسل التوجيه التجريبية) من دون أي توكن أو نموذج أو هوية أو معرّفات مستخدم حقيقية. لقطات «الذاكرة» (14 و15) تعرض **بيانات ذاكرة واقتراحات تجريبية صريحة** («عرض تجريبي»/«اقتراح تجريبي»/«Demo recall»/«Demo proposal» ووسوم `تجريبي`/`demo`) وتُولَّد عبر `python scripts/capture_memory_screenshots.py` على خادم داخل الذاكرة بمجلد بيانات ومساحة مؤقتتين ومزود سكربت (`scripted-demo`) بلا شبكة أو مفاتيح؛ لأن قائمة المراجعة و«لماذا لم تُستدعَ؟» في تبويبين مختلفين، اللقطة 14 تعرض قائمة المراجعة واللقطة 15 تعرض تبويب الفعّالة مع معاينة الاسترجاع. لقطتا «التصدير» و«الاستيراد» (16 و17) تعرضان محادثات تجريبية صريحة («عرض تجريبي»/«Demo chat») وتُولَّدان عبر `python scripts/capture_export_screenshots.py` على خادم داخل الذاكرة بمجلد بيانات ومساحة مؤقتتين ومزود سكربت (`scripted-demo`، بلا شبكة أو مفاتيح)؛ لأن أزرار التصدير أعلى المحادثة وزر الاستيراد في سجل المحادثات في شاشتين مختلفتين، اللقطة 16 تعرض المحادثة بعد نجاح تصدير Markdown الحقيقي واللقطة 17 تعرض سجل المحادثات بعد استيراد ملف JSON تجريبي عبر زر الاستيراد الحقيقي. لقطتا «الخطط» (18) تعرضان ثلاث خطط تجريبية صريحة («خطة تجريبية»/«Demo plan») تُنشأ عبر REST الحقيقي على خادم داخل الذاكرة بمجلد بيانات ومساحة مؤقتتين ومزود وهمي (`scripted-demo`، بلا شبكة أو مفاتيح)، ثم تُزرع حالات العقد التجريبية في قاعدة `plans.db` المؤقتة لتعرض حالات منجزة وقيد التشغيل وفي الانتظار وفاشلة ومتخطاة مع طبقات الاعتماديات؛ عبر `python scripts/capture_plans_screenshots.py` ولا تُلمس أي بيانات مستخدم. لقطتا «خوادم MCP» (19) تعرضان **بيانات خوادم وأدوات تجريبية صريحة** («خادم التوثيق التجريبي»/«خادم تجريبي معطوب» و`demo-docs`/`demo-broken` وأدوات `read_demo_note`/`publish_demo_report` وخطأ وهمي واسمَي env وهميين `DEMO_API_KEY`/`DEMO_TOKEN` بلا أي قيمة)؛ تُولَّدان عبر `python scripts/capture_mcp_screenshots.py` على خادم داخل الذاكرة بمجلد بيانات ومساحة مؤقتتين ومزود `scripted-demo` بلا شبكة، وباعتراض Playwright لمساري `/api/mcp/servers` و`/api/tools` فقط دون تشغيل أي خادم MCP أو لمس `mcp.json`. لقطتا «الأهداف الدائمة» (20) تعرضان هدفين تجريبيين صريحين («هدف تجريبي»/«Demo goal») يُنشآن عبر REST الحقيقي على خادم داخل الذاكرة بمجلد بيانات ومساحة مؤقتتين ومزود `scripted-demo` بلا شبكة، ثم تُزرع جولاتهما وأساليبه واستهلاك الميزانية وحالاتهما في `plans.db` المؤقتة (هدف مكتمل مُتحقق، وهدف مكتمل غير مُتحقق بثلاث جولات `direct`/`direct`/`stepwise`)؛ عبر `python scripts/capture_goals_screenshots.py` بلقطة أطول (1440×1950) لإظهار التبويب والنموذج والقائمة والتفاصيل معاً، ولا تُلمس أي بيانات مستخدم. أُعيد توليد اللقطات 04-skills و08-connections و09-settings و10-command-palette و11-bots و12-routing عبر `python scripts/capture_screenshots.py`، ولقطتَي 13-evidence عبر `python scripts/capture_evidence_screenshots.py`، بعد إعادة تصميم الهيكل؛ لذلك تُظهر رف الأيقونات ولوحة المحادثات والمسرح وبطاقة الإعدادات overlay. أما اللقطات 01–03 و05–07 و14–20 فهي من جولات سابقة ولم تُعَد توليدها بالهيكل الجديد، وقد تُظهر الهيكل السابق عند اختلافه.

## البدء السريع

المتطلبات: **Python 3.11+**، و**Node.js 20+** لبناء الواجهة فقط، و**Ollama** اختياري للنماذج المحلية.

للدليل الكامل خطوة بخطوة على Windows: [docs/RUN_GUIDE.ar.md](docs/RUN_GUIDE.ar.md).

```bash
git clone https://github.com/rzaeen/KAI.git
cd KAI

# 1) بيئة بايثون
python -m venv .venv
# ويندوز: .venv\Scripts\activate
# لينكس / ماك: source .venv/bin/activate
pip install -e packages/kai-core -e packages/kai-models -e packages/kai-memory \
            -e packages/kai-tools -e packages/kai-skills -e packages/kai-agents \
            -e packages/kai-scheduler -e packages/kai-gateway -e packages/kai-telegram \
            -e packages/kai-channels -e packages/kai-bots -e packages/kai-api

# 2) بناء الواجهة (تقدمها البوابة بعد ذلك)
cd apps/web && npm install && npm run build && cd ../..

# 3) التشغيل
kai serve --open          # http://127.0.0.1:8765
```


أو استخدم سكربتات التثبيت الجاهزة:

```powershell
# ويندوز (PowerShell)
.\scripts\install.ps1
.\scripts\dev.ps1
```

```bash
# لينكس / ماك
./scripts/install.sh
./scripts/dev.sh
```

### نموذج محلي عبر Ollama

```bash
ollama pull qwen2.5:3b      # أو أي نموذج يدعم استدعاء الأدوات
ollama serve                # غالباً يعمل تلقائياً كخدمة
kai models list
kai models active ollama:qwen2.5:3b
kai chat                    # محادثة من الطرفية مع بطاقات الموافقة
```

لا يحتاج كاي إلى أي مفتاح API مع Ollama، وإذا لم تختر نموذجاً يختار أول نموذج محلي متاح عند التشغيل.

### المزودون السحابيون

من الواجهة: **النماذج ← إضافة مزود**، أو عدّل `providers.json` في مجلد بيانات كاي:

| المزود | رابط الأساس |
|---|---|
| OpenAI | `https://api.openai.com/v1` |
| OpenRouter | `https://openrouter.ai/api/v1` |
| Anthropic | `https://api.anthropic.com` |
| مخصص | أي نقطة نهاية متوافقة مع OpenAI (vLLM أو LM Studio مثلاً) |

تتحفظ المفاتيح فقط في مجلد بيانات كاي (`%APPDATA%\KAI` في ويندوز أو `~/.kai` في غيره)، خارج المستودع، وتُخفيها كل واجهات API والسجلات.

## الاستخدام

| الأمر | الوظيفة |
|---|---|
| `kai serve [--host 127.0.0.1] [--port 8765] [--open]` | تشغيل البوابة والواجهة |
| `kai chat [--model provider:model] [--session ID] [--no-agent] [--skill NAME] [--bot ID/SLUG]` | محادثة من الطرفية، واختيار بوت محدد عبر `--bot` |
| `kai bots list · templates · create · show · edit · delete` | إدارة بوتات KAI وملفاتها وقوالبها (مثال: `kai bots create --template mail-assistant --name "مساعد البريد"`، أضف `--json`) |
| `kai telegram [--allow-user ID] [--allow-chat ID] [--config PATH] [--poll-timeout N] [--approval-timeout N] [--once]` | تشغيل جسر تلغرام (long polling) |
| `kai skills list · show · catalog · install · update · enable · disable · uninstall` | إدارة المهارات والكتالوج والتثبيت الآمن (مثال: `kai skills install ./my-skill` أو `kai skills install owner/repo@commit --source github`، أضف `--json`) |
| `kai doctor [--json]` | فحص التثبيت وقاعدة البيانات وOllama وحالة إعداد تلغرام |
| `kai models [list \| active provider:model \| test provider]` | إدارة النماذج والمزودين |
| `kai route preview "<text>" [--json]` | معاينة فئة المهمة والنموذج المختار وفق إعدادات التوجيه المحفوظة دون حفظ أي شيء |
| `kai version` | عرض الإصدار |

خيارات عامة: `--data-dir PATH` و`--workspace PATH`.

### تلغرام (بوت محادثة)

يتيح جسر تلغرام الأصلي التحدث مع KAI من تلغرام على جهازك عبر long polling (بلا webhook أو خادم عام):

```bash
pip install -e packages/kai-telegram -e packages/kai-channels   # إن لم تكن مثبتة
export KAI_TELEGRAM_TOKEN="123456789:ABCdef..."   # من BotFather (أو ضعه في <data_dir>/telegram.json)
kai telegram --allow-user 123456789
```

لا يستجيب البوت لأي شخص غير موجود في قائمة السماح (`--allow-user` / `--allow-chat` أو `KAI_TELEGRAM_ALLOWED_USERS` / `KAI_TELEGRAM_ALLOWED_CHATS`)، وأي كتابة أو تشغيل أو حذف يتطلب موافقتك الصريحة بأزرار Inline مربوطة بحسابك. الإيقاف بـ `Ctrl+C`. الدليل الكامل (BotFather، الصلاحيات، الأوامر، الحدود): [docs/TELEGRAM.md](docs/TELEGRAM.md).

**قسم «الربط والتكاملات» داخل التطبيق (الطريقة الثانية المتوفرة):** شغّل `kai serve --open` ثم افتح **الربط** من رف الأيقونات (أيقونة «الربط»). بطاقة تلغرام تعرض الحالة واسم البوت، وفيها توكن مخفي لا يُعاد أبداً (كتابة فقط)، وقائمة سماح (الفارغة تعني أن البوت لا يرد على أحد)، واختبار اتصال حقيقي (`getMe`)، ومفتاح تشغيل/إيقاف، وقسم «طلبات تحتاج سماحاً» مع زر **«سماح»** الذي يضيف المستخدم/المحادثة ويحذف الطلب، وقطع اتصال بتأكيد. عند `enabled=true` مع توكن محفوظ يبدأ الجسر ويتوقف تلقائياً داخل عملية `kai serve`. القنوات الأخرى (Discord وWhatsApp وSlack وSignal والبريد وSMS وMatrix وTeams) تظهر بطاقات «قريباً» فقط ولا تقبل التفعيل. لا تشغّل `kai telegram` بنفس التوكن مع الجسر داخل `kai serve` في آن واحد. التفاصيل والعقد الكامل: [docs/CONNECTIONS.md](docs/CONNECTIONS.md) · [docs/BOTS.md](docs/BOTS.md).

### المهارات (إدارة الحزم من الطرفية)

```bash
kai skills list                        # المهارات المفعّلة والمعطّلة
kai skills catalog                     # الكتالوج كاملاً (مدمجة/مثبتة/محلية)
kai skills show research               # التفاصيل ونص التعليمات
kai skills install ./my-skill          # من مجلد أو ZIP محلي
kai skills install owner/repo@<commit> --source github
kai skills disable research && kai skills enable research
kai skills uninstall my-skill
```

المكتبة المدمجة تضم **23 مهارة أصلية** (5 أساسية + 18 في 6 فئات)، والفهرس الخفيف يُحقن تلقائياً في رسالة النظام، وتُحمَّل تعليمات المهارة عند تفعيلها صراحةً (`kai chat --skill NAME`) أو تلقائياً عبر الموجّه الحتمي (عربي/إنجليزي) عند تفعيل `skills_auto_route` (افتراضياً `true`)، مع إمكانية قراءة المهارات والمراجع عبر أداتي `skills_list` و`skill_view`. راجع [docs/SKILLS.md](docs/SKILLS.md).

**قائمة السحب المحلية:** `revoked_skills.json` بصيغة `schema=1` المتوافقة مع القديم، وتضيف الحقول الاختيارية `repos` و`urls` لسحب مهارة بحسب مصدرها لا باسمها فقط: تطبيع حالة المضيف/المسار، فك ترميز النسبة، إزالة `.git`، وربط روابط `github.io` الحسابية والمشروعية بمستودعها. يُرفض التحميل والإنشاء والتثبيت والتحديث عند تطابق المصدر قبل أي تنزيل، وتتضمن رسالة الرفض إشعاراً أمنياً بأن المهارة قد تكون نفّذت كوداً وأن الحذف/التعطيل لا يزيل الاختراق مع اقتراح تغيير كلمات المرور وتدوير المفاتيح من جهاز نظيف. **سياسة عدم النسخ:** لا تُنسخ قائمة سحب Hermes Agent ولا أي أسماء أو نصوص أو قوائم بيانات منها أو من أي مشروع آخر؛ لا تُشحن أي قائمة JSON مع الحزمة، وقائمة KAI الحالية تبقى كما هي، والمخطط يعمل مع أي ملف مستقل يوفّره المستخدم/المسؤول. تفاصيل المخطط وإزالة التكرار في [docs/SKILLS.md](docs/SKILLS.md).

### البوتات (ملفات تعريف لكل بوت)

```bash
kai bots list                                  # البوتات والقوالب
kai bots templates                             # القوالب الستة الأصلية
kai bots create --template mail-assistant --slug mail --name "مساعد البريد"
kai bots show mail                             # يقبل id أو slug
kai bots edit mail --persona "..." --skill mail-sorter
kai chat --bot mail                            # محادثة ببوت محدد
```

لكل بوت شخصية ونموذج ومهارات وأدوات مسموحة ومساحة عمل خاصة (`<workspace>/bots/<slug>`) وسياسة موافقات؛ والبوت الافتراضي محمي ولا يُحذف. تفاصيل REST `/api/bots` ولوحة «البوتات» والحدود (تعدد بوتات تلغرام ما زال مخططاً) في [docs/BOTS.md](docs/BOTS.md). في الواجهة أيضاً: **الإعدادات** كبطاقة overlay بثمانية تبويبات منها «المظهر» (داكن/فاتح/النظام، 4 مجموعات ألوان، حجم الخط، كثافة الشريط الجانبي، تقليل الحركة) و«التوجيه» (تفعيل التوجيه وسلاسل النماذج حسب الفئة والمعاينة)، و**لوحة الأوامر** عبر `Ctrl/Cmd+K`؛ راجع [docs/UI_UX_SPEC.md](docs/UI_UX_SPEC.md).

### توجيه النماذج حسب فئة المهمة (v0.2)

```bash
kai route preview "اكتب دالة بايثون"          # معاينة الفئة والنموذج المختار
kai route preview "Summarize this report" --json
```

مصنّف حتمي عربي/إنجليزي يحوّل الرسالة إلى `chat` أو `research` أو `code` أو `tools-heavy` أو `summarize`، ثم يختار أول نموذج متاح من سلسلة الفئة عند تفعيل `routing_enabled` فقط، وفقط إن لم يكن هناك اختيار صريح للنموذج أو نموذج خاص بالبوت. الإعدادات الافتراضية `routing_enabled=false` وسلاسل فارغة؛ تُحرَّر من تبويب «التوجيه» أو عبر `/api/settings` وتُحفظ في `settings.json`، والمعاينة تُحسب على الخادم وفق الإعدادات المحفوظة. عند تغيير النموذج يُطلق حدث `route_changed` ويظهر سطر «تم توجيه هذه المهمة إلى» أعلى المحرر. لا يُنتقل تلقائياً إلى نموذج آخر إذا فشل النموذج المختار أثناء التنفيذ.

### الدليل قبل إعلان الإنجاز (Evidence)

- **الحالات الثلاث:** `answered` عندما لا يُسجَّل أي إجراء أو أداة في التشغيل (رد بلا أدوات)؛ `verified` عندما توجد بعد آخر فشل نتيجة تحقق ناجحة (`command_exit` أو `test_summary` أو `user_accepted`)؛ `reported_done` في كل حالة أخرى جرت فيها محاولة/إجراء دون تحقق ناجح بعد آخر فشل.
- **ما يثبت وما لا يثبت:** `AgentLoop` يسجّل نتيجة كل أداة حقيقية؛ `terminal` و`python_runner` وأدوات التنفيذ المعروفة تُصنَّف `command_exit` أو `test_summary` عند ظهور ملخص اختبارات (Pytest/Unittest). نجاح قراءة أو كتابة ملف (`tool_result`) وحده **لا يكفي** لوسم «مُتحقق»، وفشل لاحق بعد تحقق ناجح يُرجع الحالة إلى `reported_done` حتى يظهر تحقق ناجح جديد.
- **الواجهة:** شارة «مُتحقق» أو «تم معلن» أو «إجابة» مع عدد الأدلة تحت آخر رد، وقائمة أدلة قابلة للطي (aria-live) تعرض لكل قيد نوعه (نتيجة أداة/نتيجة أمر/ملخص اختبارات/قبول مستخدم) ومصدره ونتيجته (نجاح/فشل) وتفاصيله ووقته؛ تختفي عند غياب حدث الدليل. سطر تعليمات أصلي في رسالة النظام يطلب ذكر ما تحقق وما لم يتحقق.
- **حدود:** السجل لا ينفّذ أدوات ولا يخترع نتائج، بل يشتق الحالة من مخرجات الأدوات الفعلية؛ التفاصيل مقتطعة إلى 400 حرف؛ `user_accepted` نوع معروف في السجل والواجهة لكن لا يوجد حالياً مسار منتج يسجّله تلقائياً؛ حالة الدليل لكل تشغيل في الذاكرة ولا تُحفظ في قاعدة البيانات، لذا لا تظهر بعد إعادة تحميل محادثة محفوظة؛ والحالة لا تحكم على صحة الكود أو الاختبار خارج ما ظهر فعلاً في المخرجات.

### الذاكرة بمراجعة مكتوبة وميزانية توكنات (Memory v0.2)

- **النطاقات:** `global` متاح دائماً؛ `project` لا يتاح إلا إذا طابق `project_path` مسار مساحة العمل الحالية بعد التطبيع؛ `session` لا يتاح إلا بنفس `session_id`. المرشحون في قائمة المراجعة أو المرفوضون لا يدخلون الذكريات الفعّالة ولا حزمة الاسترجاع.
- **المراجعة:** الاقتراحات تُنشأ عبر `POST /api/memories/proposals` أو زر «اقتراح للمراجعة» في اللوحة، وتُخزَّن بحالة `deferred` مع سبب افتراضي «بانتظار المراجعة»؛ القبول أو الرفض يتطلب سبباً مكتوباً غير فارغ (400 عند غيابه، 404 لمعرّف غير موجود، 409 لمراجعة محسومة سابقاً). القبول يُنشئ ذكرى فعلية بنفس النوع والوسوم والنطاق والمسار/الجلسة وبسبب القرار، ويحفظ المراجعة `admitted`؛ والرفض يحفظها `refused` دون إنشاء ذكرى. القرارات نهائية ولا يمكن تعديل النطاق أو السبب بعد إنشاء الذكرى.
- **الاسترجاع:** `build_recall_pack` حتمي بلا استدعاء نموذج: يطابق عبر FTS5، يفلتر النطاق والتكرار، ويرتب `preference` ثم `fact` ثم بقية الأنواع، ثم الأحدث (ثم المعرّف الأعلى)، ويقتطع حسب ميزانية التوكنات `memory_recall_tokens` (افتراضي 600، المدى 100..4000، تقدير تقريبي ~3 أحرف/توكن) وحد افتراضي 5 عناصر. يبلّغ عن كل ذكرى غير مستخدمة بسبب `no_match` أو `scope_mismatch` أو `duplicate` أو `token_budget`. `AgentLoop` يستخدم عناصر الحزمة في رسالة النظام ويزيد `use_count` و`last_used_at` للعناصر المستخدمة؛ أما المعاينة `POST /api/memories/recall-preview` فلا تحتسب استخداماً.
- **الواجهة:** لوحة الذاكرة فيها ثلاثة تبويبات: الفعّالة (إضافة/اقتراح/بحث/تصفية/تعديل/حذف مع شارات النوع والنطاق وسبب الحفظ وعدّاد الاستخدام)، قائمة المراجعة (بطاقات الاقتراحات مع السبب وزرَي «قبول» و«رفض» وحوار كل منهما يطلب سبباً مكتوباً ويعرض الخطأ الخام دون مسح السبب)، والمرفوضة (سجل للقرارات المقبولة والمرفوضة بتصفية). قسم «لماذا لم تُستدعَ؟» يعرض ميزانية التوكنات القابلة للحفظ (تحقق 100..4000، تراجع عند فشل الحفظ) ومعاينة استرجاع تعرض العناصر المستخدمة والمستبعدة وأسباب الاستبعاد والنتيجة.
- **حدود:** الوكيل لا يقترح ذكريات تلقائياً ولا توجد أداة اقتراح في حلقة الوكيل؛ الاقتراحات تأتي من الواجهة أو REST فقط. لا يمكن تعديل `scope`/`reason` بعد الإنشاء ولا التراجع عن قرار مراجعة. معاينة الاسترجاع لا تمرر `session_id` لذا تظهر ذكريات الجلسة `scope_mismatch` افتراضياً. إنشاء ذكرى بنطاق `project` أو `session` من اللوحة لا يعبّئ `project_path`/`session_id` (الحقول غير معروضة في النموذج) لذا لن تكون مؤهلة للاسترجاع ما لم يُرسل الحقل عبر REST. تقدير التوكنات تقريبي، و`task_class` مقبول في الاسترجاع لكنه غير مستخدم في الترتيب حالياً، والبحث الدلالي/المتجهي ما زال مؤجلاً.

### تصدير واستيراد المحادثات

- **التصدير:** `GET /api/sessions/{id}/export` يدعم `format=markdown` (أو `md`) و`format=json`، ويتطلب المصادقة إن كانت مفعّلة؛ التنسيق غير المعروف يعيد 400 والجلسة غير الموجودة 404، ويُرسل الملف بترويسة `Content-Disposition: attachment` واسم ملف `kai-{id}.md` أو `kai-{id}.json`. يصدّر المحتوى المخزّن للرسائل دون تغييره، مع **استبعاد رسائل النظام** من JSON وMarkdown، وإعادة تنقية `id` و`arguments` في `tool_calls` عبر أنماط الأسرار (حتى لو كانت قاعدة البيانات قد عُدّلت يدوياً). JSON يحمل `schema: "kai.session.v1"` و`exported_at` و`session` (`id`, `title`, `created_at`, `updated_at`) و`messages` (role, content, created_at, وname/tool_call_id/tool_calls عند وجودها)؛ Markdown يستخدم عناوين للأدوار (المستخدم/المساعد/الأداة مع role) وأسيجة كود ديناميكية تمنع كسر الكتلة، ويكتب كتل `tool_calls` بصيغة JSON.
- **الاستيراد:** `POST /api/sessions/import` يستقبل جسم JSON فقط بحد أقصى 5MB (400 إن تجاوز أو كان فارغاً أو JSON غير صالح)، ويقبل المغلف الاختياري `{data: export}`. التحقق صارم وكلّي قبل الإنشاء: `schema` يجب أن يكون `kai.session.v1`؛ العنوان اختياري نصي بحد 200 حرف (الافتراضي `Imported chat`)؛ `messages` قائمة بحد 5000 رسالة؛ الأدوار `user`/`assistant`/`tool` فقط (لا `system`)؛ المحتوى نص بحد 200,000 حرف؛ `tool_calls` قائمة بحد 100 لكل رسالة وكل عنصر `id` نص بحد 200 و`name` نص غير فارغ بحد 100 و`arguments` كائن JSON قابل للتمثيل بحد 100,000 حرف؛ `name` و`tool_call_id` اختياريان بحدود 100 و200. أي مخالفة تعيد 400 برسالة تفصيلية دون إنشاء جلسة. الاستيراد **ينشئ دائماً جلسة جديدة** بمعرّف عشوائي 16 حرفاً و`source="import"`، ويتجاهل `session.id` والمسارات والحقول الزائدة في الحمولة، ولا يعدّل الجلسة الأصلية؛ تُدرج الرسائل بالترتيب مع تنقية الأسرار عبر مسار التخزين، ويعيد `{session, imported_messages}` (قائمة رسائل فارغة صالحة وتنشئ جلسة فارغة). لا يمكن الاستيراد فوق جلسة أو الدمج فيها، ولا استيراد ملف Markdown.
- **الواجهة:** يظهر شريط التصدير أعلى المحادثة عند وجود جلسة أو رسائل، وفيه زرّا «تصدير Markdown» و«تصدير JSON»؛ يُعطَّلان مع تلميح واضح إن لم توجد جلسة أو رسائل، وأثناء التصدير يُعرض مؤشر تحميل وتُعطَّل الأزرار، ثم تظهر رسالة نجاح حقيقية أو خطأ الخادم الخام في `role=status` أو `role=alert`. التنزيل الفعلي يتم عبر `Blob` ورابط مؤقت يُنظَّف بعد النقر. توجد الإجراءات نفسها في لوحة الأوامر. في «سجل المحادثات» زر «استيراد محادثة» يفتح منتقي ملفات JSON (`.json,application/json`)؛ أثناء الاستيراد يُعطَّل الزر ويظهر «جارٍ الاستيراد…»، وعند الفشل يظهر تنبيه بالخطأ الخام مع زر «إعادة المحاولة» دون فقدان الملف، وعند النجاح تُحدَّث القائمة وتُفتح الجلسة الجديدة مباشرة مع إشعار بعدد الرسائل.
- **حدود:** التصدير يغطي نص الرسائل وبيانات `tool_calls` فقط، ولا يصدّر المرفقات أو الملفات أو الذاكرة أو الملخصات أو إعدادات الجلسة؛ الاستيراد JSON فقط ولا يقبل Markdown ولا يتيح اختيار عنوان قبل الاستيراد ولا الدمج/الاستبدال؛ الواجهة تعطّل التصدير للمحادثة الفارغة رغم أن الـAPI يستطيع تصدير جلسة بلا رسائل؛ الجلسة المستوردة تظهر كجلسة عادية ويمكن حذفها؛ وإعادة تصديرها بعد الاستيراد لن تتضمن رسائل النظام لأنها لم تُستورد أصلاً.

### المهارات: إزالة التكرار وعرض تنبيهات السحب كاملة

- **إزالة التكرار:** `apps/web/src/lib/skills.ts` يوحّد هوية صف المهارة بالاسم + المجلد الحقيقي من الخادم (`real_path`/`realpath`/`resolved_path` إن وُجدت، وإلا `path` بعد توحيد الفواصل وحالة الأحرف)، فتظهر نسخة واحدة للمهارة نفسها عبر الجذور/الاختصارات في تبويبي المثبتة والكتالوج مع تحديث عدّادات التبويبات. المهارات ذات الاسم نفسه في مجلدين حقيقيين مختلفين تبقى صفوفاً مستقلة.
- **تنبيهات السحب:** لا تُخفى تنبيهات السحب عند إزالة التكرار؛ يُدمج `revoked` (بما فيه حظر المصادر دون اسم مهارة عبر `repos`/`urls`) مع الصفوف الموسومة `revoked` وتُزال التكرارات الحرفية فقط مع إبقاء الأسباب المختلفة. أي صف موسوم مسحوب يُستبعد من قائمة المهارات النشطة ويظهر كبطاقة تنبيه غير قابلة للتفعيل بلا أزرار، مع سبب السحب والنص التحذيري كاملين (`white-space: pre-wrap` و`overflow-wrap: anywhere` بلا قص أو حد ارتفاع) في العربية والإنجليزية.
- **استبعاد المسحوب من الاختيار:** مختار مهارات البوت في `BotsPanel` يستبعد المهارات المسحوبة والمعطّلة وغير الموثوقة من مربعات الاختيار (مع إزالة التكرار بحسب الاسم)، ويعرض المهارات المسحوبة كتنبيهات فقط مع السبب الكامل بلا أي مربع اختيار أو زر؛ كما لا تعرض لوحة المهارات إجراءات تفعيل/تعطيل/تفاصيل للمسحوب.
- **الاستهداف بالمسار:** عند تشابه/تطابق اسم مهارتين في مجلدين مختلفين تستخدم الواجهة هوية الصف بالمسار لعرض المسار في البطاقة، وتُمرّر `path` (كاستعلام `?path=...`) لطلبات التفاصيل والملفات والتفعيل/التعطيل والتحديث والحذف حيث ينطبق، بينما تبقى النداءات للمهارات ذات الأسماء الفريدة بالاسم فقط. الخادم الحالي يحل المهارات بالاسم، لذا يلزم دعم خادمي لاحق للاستهداف الفعلي بالمسار عند وجود اسمين متطابقين مختلفي المجلد.
- **الاختبارات:** 6 اختبارات وحدات في `skills-dedupe.test.ts` + 4 اختبارات جديدة في `skills-panel.test.tsx` (إزالة التكرار مع تنبيهات السحب، كتالوج، نص طويل عربي/إنجليزي، استهداف بالمسار) + اختبار في `bots-panel.test.tsx` (المختار والتنبيهات) + اختبار في `api.test.ts` (استعلام المسار).

### مخطط المهام DAG ولوحة الخطط (TaskGraph)

- **النموذج والتحقق:** يعرّف `packages/kai-agents/kai_agents/graph.py` كائني `GraphNode` و`TaskGraph` مع `validate_graph`. الحدود: الهدف نص غير فارغ بطول 1..2000 حرفاً؛ العقد قائمة من 1..20 عقدة؛ معرّف العقدة فريد ويطابق `^[A-Za-z0-9._-]{1,64}$`؛ العنوان 1..200 حرفاً؛ الأمر 1..8000 حرف؛ الاعتماديات قائمة معرّفات معروفة بلا اعتماد ذاتي وبلا تكرار وتُرفض الدورات عبر ترتيب طوبولوجي (Kahn) برسالة `GraphValidationError`؛ `max_parallel` عدد صحيح 1..4 (الافتراضي 2). أي مخالفة في REST تعيد 400 بتفصيل الرسالة.
- **التخزين والحالات:** يخزّن `PlanStore` الخطط في `<data_dir>/plans.db` بجدولي `plan_runs` و`plan_nodes` (مع `PRAGMA foreign_keys=ON` وحذف متتالٍ للعقد). حالات التشغيل: `queued`، `running`، `completed`، `verified`، `reported_done`، `failed`، `stopped`. حالات العقدة: `pending`، `running`، `done`، `failed`، `skipped`. حالة `reported_done` مقبولة في المخطط والواجهة لكن المنفّذ الحالي لا يُسندها (ينتهي إلى `completed` أو `verified` أو `failed` أو `stopped`). `list_plans` يعيد أحدث 50 خطة كحد أقصى مع ملخص `node_count`/`done_count` دون كامل العقد.
- **التنفيذ:** يبدأ `TaskGraphRunner` مهمة asyncio خلفية للخطة، ويعيد ضبط العقد عبر `prepare_run` ثم يشغّل العقد الجاهزة (كل اعتمادياتها `done`) ضمن حد `max_parallel` المتاح. كل عقدة تستقبل الهدف والعنوان والأمر ومخرجات اعتمادياتها المعلنة فقط (تُقتطع المخرجات عند 4000 حرف مع إشعار اقتطاع). إذا فشلت عقدة تفشل التابعة لها وتصبح `skipped` بينما تستمر العقد المستقلة؛ وإن نجحت عقدة `verify=true` يجب أن تكون النتيجة `ok` و`evidence_status="verified"` وإلا تُعتبر فاشلة. حالة الخطة النهائية: `failed` عند أي عقدة فاشلة، و`verified` عند نجاح الكل ووجود عقدة تحقق واحدة على الأقل، و`completed` عند نجاح الكل دون عقد تحقق. الإيقاف يلغي المهام الجارية ويعلّم غير المكتمل `skipped` ويضبط الخطة `stopped`، والإيقاف ينتظر حتى 10 ثوانٍ ثم يلغي المهمة. إعادة التشغيل تعيد ضبط العقد وتحتفظ بالهدف والرسم. في `AppContainer` تُنفّذ كل عقدة وكيلاً فرعياً بجلسة `plan-{run_id}-{node_id}-{suffix}` و`session_source="subagent"`، بنفس مساحة العمل والإعدادات وبأدوات منزوعة منها `delegate_task`، مع `PermissionEngine` مربوط بـ`auto_approve` الحالي فقط و`approval_callback=None`: ما ليس مصرّحاً تلقائياً يفشل مغلقاً، وقائمة المنع الصلبة تسبق أي سماح. لا توجد موافقات تفاعلية للخطط الخلفية. مهام التشغيل في ذاكرة عملية البوابة فقط؛ عند الإغلاق الطبيعي يستدعي `container.shutdown()` ‏`stop_all()` فيعلّم التشغيلات النشطة `stopped`، ولا يوجد استئناف تلقائي بعد إعادة التشغيل أو الانهيار (قد تبقى صفوف `running`/`queued` حتى يُعاد تشغيلها).
- **REST وCLI:** `POST /api/plans` يقبل `{goal, nodes, max_parallel?}` ويعيد `{plan}`؛ `GET /api/plans?limit=50` يعيد `{plans}`؛ `GET /api/plans/{id}` يعيد `{plan}` أو 404 (وكذلك الخطة غير الموجودة في `run`/`stop`)؛ `POST /api/plans/{id}/run` يبدأ التشغيل الخلفي ويعيد الخطة الحالية دون انتظار الاكتمال (وإعادة النداء أثناء التشغيل تعيد المهمة الجارية نفسها)؛ `POST /api/plans/{id}/stop` يوقف الخطة ويعيد `{plan}` (الخطة المنتهية تعود كما هي). جميع المسارات محمية بالمصادقة عند تفعيل الرمز. CLI: `kai plan run <file.json> [--json]` ينشئ الخطة من ملف JSON وينتظر انتهاءها ثم يوقف أي تشغيل نشط عند الخروج؛ `kai plan list [--json]`؛ `kai plan show <id> [--json]`. مفاتيح `--json` تُقبل قبل الأمر الفرعي أو بعده.
- **الواجهة:** أيقونة «الخطط» في رف الأيقونات وفي لوحة الأوامر («فتح الخطط»). لوحة `PlansPanel`: نموذج إنشاء (هدف، أقصى تنفيذ متوازٍ 1..4، عقد بمعرّف وعنوان وأمر واعتماديات مفصولة بفواصل وتحقق بالدليل مع إضافة/حذف حتى 20 عقدة) بتحقق محلي مطابق للخادم (حقول ناقصة، تكرار معرّف، اعتمادية غير موجودة، دورة، حدود الطول) وزرّا «إنشاء» و«إنشاء وتشغيل» مع أخطاء الخادم الخام؛ قائمة خطط ببحث وتصفية بالحالة وتقدم `منجز/إجمالي` وعدد العقد الفاشلة عند توفرها والتوازي وآخر تحديث؛ تفاصيل الخطة بالحالة والتقدم وشريط تقدم وزر «تشغيل» (للخطط `queued`/`stopped`/`failed`) أو «إيقاف» (لـ`running`)، وتجميع العقد في طبقات حسب عمق الاعتماديات، وبطاقة كل عقدة تعرض المعرّف والعنوان وحالة العقدة وشارة «تحقق مطلوب» وشارة الدليل عند وجودها و«يعتمد على» والأمر والخطأ ومخرجات قابلة للطي. تحديث تلقائي كل ثانيتين أثناء وجود خطة `queued`/`running`. 10 اختبارات Vitest في `plans-panel.test.tsx`.
- **حدود:** لا يمكن تعديل رسم خطة محفوظة أو حذفها (لا واجهة ولا نقطة REST لذلك) بل تُنشأ خطة جديدة؛ الحد الأقصى 20 عقدة و`max_parallel` 4؛ مخرجات الاعتماديات تُقتطع عند 4000 حرف؛ العقد الخلفية تعمل فقط بما يسمح به `auto_approve` الحالي ولا تطلب موافقة تفاعلية؛ لا استئناف تلقائي للتشغيلات بعد إعادة تشغيل البوابة؛ التحديث في اللوحة عبر polling كل ثانيتين لا WebSocket؛ حالة `reported_done` لا يُسندها المنفّذ؛ قائمة الخطط محدودة بـ50؛ جلسات العقد الفرعية تظهر كمصدر `subagent`.

### خوادم MCP: stdio وStreamable HTTP وإدارة الخوادم

- **النطاق:** `packages/kai-tools/kai_tools/mcp.py` يدعم الآن نقلين: **stdio** محلي و**Streamable HTTP** (POST JSON-RPC إلى `url`). البروتوكول `2024-11-05` و`clientInfo: {name: "kai", version: "0.1.0"}` ويدعم `initialize` و`notifications/initialized` و`tools/list` و`tools/call` مع تجاهل إشعارات الخادم. لا يوجد WebSocket ولا دفق GET SSE مستقل ولا حذف جلسة عبر DELETE، ولا خادم MCP لمشاركة الذاكرة بعد (يبقى مخططاً) ولا موارد/مطالبات/عينات MCP.
- **الإعدادات:** يخزّن `McpConfigStore` الخوادم في `<data_dir>/mcp.json` بكتابة ذرّية عبر ملف مؤقت ثم `os.replace` وصلاحية `0600` حيث تدعم (أفضل جهد، ليست خزنة نظام). `transport` يقبل `stdio` أو `http` أو `auto` (auto: command→stdio وurl→http، ويُخزَّن النقل المحسوم `stdio`/`http`)؛ يجب تقديم `command` أو `url` لا كليهما؛ stdio يرفض `url`/`headers`، وhttp يرفض `command`/`env`/`args`. حدود التحقق: حتى **20 خادماً**؛ المعرّف `^[a-z0-9._-]{1,40}$` (ثابت في الواجهة)؛ الاسم اختياري ≤120؛ الأمر نص غير فارغ ≤1000 بلا NUL؛ الوسائط ≤50 نصاً ≤4000؛ env ≤64 مفتاحاً بقيم نصية ≤4096 بلا NUL؛ `url` من http/https بلا بيانات اعتماد وبطول ≤2048 ومنفذ صالح؛ `headers` كائن ≤64 مفتاحاً بأسماء HTTP صالحة ≤128 وقيم سطر واحد ≤4096 بلا CR/LF/NUL؛ `enabled` منطقي؛ المهلة 1..120 ثانية (افتراضياً 30). المدخلات القديمة بلا `transport` تُحمَّل كـstdio؛ تحديث خادم دون `env`/`headers` يبقي المحفوظ، وتبديل النقل يمسح الحقول غير ذات الصلة؛ التحديث غير الصالح لا يقطع الاتصال القائم. **قيم env وقيم headers سرية**: لا تعيدها REST/CLI/الحالة العامة (`env_keys`/`header_keys` مرتبة فقط)، وتُنقّى (بطول ≥3) من كل الأخطاء والسجل؛ `load_error` للملف التالف لا يفشي القيم.
- **العميل — stdio:** يشغّل العملية عبر `asyncio.create_subprocess_exec` **بلا shell**، بجذر مساحة العمل، وبيئة العملية الموروثة + env الخادم فقط. حد سطر 2MB، مهلة طلب افتراضية 30s ومهلة اتصال افتراضية 6s (مقيّدة بمهلة الخادم)، آخر 4000 حرف من stderr مع تنقية الأسرار، وإغلاق يغلق stdin ويرسل terminate (2s) ثم kill (2s) ويلغي مهام القراءة ويفشل الطلبات المعلقة.
- **العميل — Streamable HTTP:** `httpx.AsyncClient` بـ`follow_redirects=False` و`trust_env=False` (بلا بروكسي env)؛ يرسل POST يحمل JSON-RPC مع `Content-Type: application/json` و`Accept: application/json, text/event-stream` وترويسات المستخدم (مع تجاهل/استبدال content-type وaccept وmcp-session-id المزوّدة)؛ يقرأ `Mcp-Session-Id` من رد الخادم ويعيد إرساله في الطلبات التالية. يقبل رداً JSON مباشراً أو SSE (`text/event-stream` أو جسم يبدأ بـ`data:`/`event:`/`:`) بأسطر `data:` متعددة تُدمج، ويتجاهل التعليقات و`event`/`id`/`retry` و`[DONE]`، ويتطلب استجابة JSON-RPC مطابقة لمعرّف الطلب؛ الإشعارات تقبل 200/202/204؛ الطلبات تتطلب 2xx وليس 204 وإلا `MCP HTTP error {status}` مع اقتطاع الجسم إلى 2000 حرف وتنقيته. حد الاستجابة 2MB، ونفس مهلة الطلب/الاتصال؛ `returncode`/`pid` تساوي null و`alive` يعكس صلاحية عميل HTTP؛ `close()` يغلق عميل httpx ويصفّر معرّف الجلسة. **روابط HTTP للخوادم تُضبط من المشغّل ولا تمر عبر حارس SSRF الخاص بـ`http_request`** (كي تعمل خوادم محلية/خاصة) وبلا بروكسي env.
- **الأدوات والصلاحيات:** `McpManager` يسجّل لكل أداة `mcp__<server_id>__<tool>` (منظّف، حد 64 مع لاحقة SHA1 عند التعارض/الاقتطاع)، وصف `[MCP <اسم الخادم>]`، مخطط `inputSchema` أو كائن فارغ؛ صلاحية `read` فقط عند `annotations.readOnlyHint === true` تماماً وإلا `execute` ضمن موافقات/صلاحيات KAI (وقائمة المنع الصلبة). استدعاء الأداة يجمع عناصر المحتوى النصية فقط ويعيد `isError=true` فاشلاً و`metadata {server, tool, is_error}` مع تنقية الأسرار. التعطيل/الحذف/إعادة التحميل يزيل الأدوات؛ فشل خادم يُسجَّل في `last_error` ولا يمنع إقلاع KAI أو غيره من الخوادم؛ `AppContainer` يبدأ `start_all()` عند الإقلاع ويستدعي `close()` عند الإغلاق. لا إعادة اتصال تلقائية بعد السقوط ولا تحديث تلقائي للأدوات (إعادة تحميل/اختبار/تفعيل يدوي).
- **REST وCLI:** `GET /api/mcp/servers` يعيد `{servers}` وبكل خادم الحقول العامة (`id, name, transport, command (stdio فقط), args (stdio فقط), url (http فقط), enabled, timeout, env_keys (stdio فقط), header_keys (http فقط), connected, tools_count, tools, last_error`)؛ `PUT /api/mcp/servers/{id}` يقبل `{name?, transport?, command?, args?, env?, url?, headers?, enabled?, timeout?}` ويعيد `{server}` بعد الحفظ والاتصال إن كان مفعّلاً (400 للتحقق، 409 عند تجاوز 20)؛ `DELETE` يعيد `{deleted}` (false لغير الموجود)؛ `POST /api/mcp/servers/{id}/test` يعيد `{ok, tools, error}` (404 للمجهول)؛ `POST /api/mcp/reload` يعيد `{servers}`. كل المسارات محمية بالمصادقة عند تفعيل الرمز. CLI: `kai mcp list [--json]`؛ `kai mcp add <id> (--command ... | --url ...) [--transport auto|stdio|http] [--arg ...] [--env KEY=VALUE ...] [--header KEY=VALUE ...] [--name ...] [--timeout ...] [--json]`؛ `kai mcp remove|test|enable|disable <id>`؛ `--json` قبل الأمر الفرعي أو بعده؛ أخطاء env/header تُبلّغ باسم المفتاح دون القيمة.
- **الواجهة:** قسم «خوادم MCP» في `ToolsPanel` يعرض بطاقات الحالة/الأدوات/آخر خطأ وشارات أسماء env فقط ونموذج إضافة/تعديل **stdio فقط** (command/args/env/اختبار/حذف/إعادة تحميل). دعم HTTP متوفر في REST وCLI فقط حالياً: لا يعرض النموذج حقول `transport`/`url`/`headers` ولا تظهر `header_keys` أو `url` في البطاقة بعد، مع أن الخادم يعيدها في الحالة العامة؛ إدارة خادم HTTP من لوحة الأدوات غير معروضة بعد.
- **حدود:** لا WebSocket ولا دفق GET SSE مستقل ولا إنهاء جلسة عبر DELETE؛ Streamable HTTP عبر POST فقط يقبل رد JSON أو SSE؛ لا إعادة اتصال تلقائية ولا تحديث تلقائي للأدوات؛ لا OAuth/اكتشاف تلقائي؛ قيم env وheaders تُخزَّن نصياً في `mcp.json` بصلاحية 0600 أفضل جهد؛ لا فحص SSRF لروابط MCP (روابط يضبطها المشغّل، قد تكون محلية/خاصة)؛ حد الاستجابة 2MB و2000 حرف في نص خطأ HTTP؛ قيم env/header لا تُعاد أبداً؛ لا تُقرأ موارد/مطالبات/عينات MCP ولا يُعرض إلا المحتوى النصي؛ `readOnlyHint` وصف من الخادم نفسه؛ اختبار الاتصال يفتح اتصالاً منفصلاً؛ لا يمكن تغيير المعرّف بعد الإنشاء؛ إقلاع البوابة ينتظر اتصال الخوادم المفعّلة حتى مهلة الاتصال (6s افتراضياً) بلا إعادة محاولة خلفية.
- **الاختبارات واللقطات:** 22 اختبار Python لـMCP: 13 لـstdio (`tests/unit/test_mcp_unit.py` 10 و`tests/integration/test_mcp_api.py` 3) و9 جديدة لـHTTP (`tests/unit/test_mcp_http.py` 7: تحقق الإعداد/التنقية/إعادة التحميل، ملف تالف بلا إفشاء، مصافحة JSON وأدوات واستدعاء وإغلاق نظيف، ردود SSE وجلسة `Mcp-Session-Id`، المهلة/حد 2MB/أخطاء HTTP وRPC وتنقية headers، مدير HTTP وتسجيل الأدوات وحفظ الإعداد، فشل HTTP دون تعطيل stdio/الآخرين؛ و`tests/integration/test_mcp_http_api.py` 2: REST CRUD/أدوات/تنقية/تحقق وCLI HTTP) مع بقاء اختبارات stdio سليمة؛ و13 اختبار Vitest في `mcp-servers.test.tsx` (لوحة stdio) ضمن 192 Vitest في 21 ملفاً. لقطتا `19-mcp-{ar,en}.png` تعرضان واجهة stdio التجريبية ولا تغيير عليهما.

### قياس التكلفة التقديرية (Cost telemetry)

- **الإعداد والتحقق:** `model_prices` إعداد جديد في `DEFAULT_SETTINGS` و`/api/settings` و`settings.json` (افتراضياً `{}`)؛ خريطة من `provider:model` أو اسم `model` إلى `{input, output}` بسعر الدولار لكل مليون توكن. يقبل `validate_model_prices` حتى 200 مفتاح (نص مُشذّب 1..200 بلا محارف تحكّم) وقيمة كائنية فيها `input` و`output` فقط كأرقام منتهية ≥0 (bool/نص/سالبة/NaN/لا نهائية/مفتاح ناقص تُرفض الخريطة كلها؛ المفاتيح الإضافية داخل القيمة تُتجاهل). `PUT /api/settings` غير الصالح يُتجاهل ويُبقي القيمة الحالية، والقيمة الصالحة تُحفظ على القرص وتُحمَّل عند الإقلاع (الملف غير الصالح يسقط إلى `{}`). **لا يوجد جدول أسعار مضمّن ولا محرر أسعار في لوحة الإعدادات**؛ تُضبط عبر `/api/settings` أو `settings.json` فقط.
- **الحساب:** `kai_core/pricing.py::estimate_cost` يفضّل `provider:model` المطابق ثم يسقط إلى اسم `model` وحده؛ الصيغة `(prompt_tokens * input + completion_tokens * output) / 1,000,000` وتُقرَّب إلى 10 منازل. يعيد `{amount_usd, known}`؛ `known=true` فقط عند وجود أسعار صالحة وسعر مطابق وتوكنات رقمية غير سالبة وواحد على الأقل >0؛ السعر الصفري مع توكنات >0 يعطي صفراً معروفاً `$0.0000`، وأي غياب للسعر/التوكنات أو عدم تطابق أو خطأ يعيد `{amount_usd: null, known: false}` ولا يخترع صفراً. `AgentLoop` يستقبل `model_prices` من الحاوية (وكذلك البوتات/المهام الفرعية/عقد الخطط/جولات الأهداف) ويضيف `cost_usd` و`cost_known` إلى حدثي `usage` و`done`، بما في ذلك مسار الخطأ المبكر (قبل أي استدعاء) الذي يعيد `null/false` ويسجّل تشغيلاً مجهول التكلفة. حساب `done` يستخدم مجموع التوكنات التراكمي للمزوّد/النموذج النهائي.
- **التخزين والـAPI:** يسجّل `MemoryStore.record_run_cost` كل تشغيل في جدول `run_costs` (`run_id`, `session_id`, `provider`, `model`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `cost_usd` قابل للعدم، `cost_known`, `created_at`). `GET /api/cost/summary?session_id=` ومرادفه `GET /api/usage/cost?session_id=` (محميان بالمصادقة) يعيدان `{total_known_usd, known_runs, unknown_runs, currency: "USD"}`؛ يُجمع فقط المعروف وتُعدّ التشغيلات المجهولة في `unknown_runs` دون صفر مضلل، والقراءة للاستعلام فقط.
- **الواجهة:** `ChatView` يعرض تحت رد المساعد (وأثناء البث عند وصول `usage`) سطر `.msg-cost`: «التكلفة التقديرية: $0.0123» أو «Estimated cost: $0.0123» بأربع منازل عندما `cost_known===true` و`cost_usd` رقم منتهٍ (بما فيه `$0.0000` لصفر معروف)، و«التكلفة غير معروفة»/«Cost unknown» عند وجود حقول التكلفة بقيمة مجهولة أو ناقصة؛ الرسائل القديمة بلا حقول تكلفة لا تعرض سطر تكلفة إطلاقاً. `App` يدمج حقول `cost_known`/`cost_usd` من `done` في استخدام الرسالة حتى بعد إعادة تحميل الجلسة.
- **حدود:** يتطلب إدخال الأسعار يدوياً في `model_prices` (لا جدول/تحديث تلقائي للأسعار ولا تحويل عملات ولا حقل UI)؛ التكلفة تقديرية من توكنات المزوّد وليست فاتورة فعلية؛ التشغيل بلا سعر أو بلا توكنات يبقى `unknown`؛ ملخص التكلفة API فقط بلا لوحة واجهة مخصّصة وبلا تصفية زمنية؛ `model_prices` إعداد عام واحد لكل المزودين؛ لا توجد إعادة حساب تاريخية عند تغيير الأسعار (التشغيلات السابقة تحفظ تكلفتها وقتها).
- **الاختبارات:** 8 اختبارات Python جديدة للتسعير (`tests/unit/test_pricing_cost.py` 5: أولوية `provider:model` والصيغة والصفر المعروف والمجهول، تحقق صارم، حفظ الإعداد وتجاهل غير الصالح، حقول `done`/`usage`، السعر المجهول والخطأ المبكر؛ و3 في `tests/integration/test_cost_telemetry_api.py`: حفظ/تحقق API، ملخصات التكلفة للمعروف/المجهول ولكل جلسة، والمصادقة) + اختباران جديدان في `components.test.tsx` لعرض التكلفة (المعروفة/الصفرية/المجهولة/القديمة والبث والإنجليزية) واختبار في `evidence.test.tsx` يحفظ حقول `done` للتكلفة بعد إعادة تحميل الجلسة.

### ملخص الذاكرة (Memory summary)

- **الـAPI:** `GET /api/memories/summary` (محمي بالمصادقة، **للقراءة فقط**) يعيد: `total_active` (عدد صفوف `memories` النشطة)، `pending_reviews` (`decision='deferred'`)، `refused_reviews` (`decision='refused'`)، `by_kind` (خريطة النوع→العدد للذكريات النشطة)، `by_scope` (مفاتيح `global`/`project`/`session` الثلاثة دائماً حتى بقيمة 0)، `most_used` (أعلى 5 نشطة بـ`use_count>0` مرتبة `use_count` ثم `last_used_at` ثم `id` تنازلياً، كل عنصر `{id, content, kind, scope, use_count}`)، `recently_used` (أعلى 5 بـ`last_used_at` غير فارغ مرتبة `last_used_at` ثم `id` تنازلياً، كل عنصر `{id, content, kind, scope, last_used_at}`)، و`unused_count` (النشطة بـ`use_count=0` أو فارغ). لا يعدّل أي `use_count` أو `last_used_at` ولا يسجل استخداماً.
- **الواجهة:** لوحة الذاكرة أصبحت **أربعة تبويبات** (الفعّالة، **الملخص**، قائمة المراجعة، المرفوضة) بنفس التنقل بلوحة المفاتيح؛ تبويب «الملخص» يجلب الملخص من الخادم عند فتحه مع زر تحديث، هيكل تحميل و`role=status`، خطأ حقيقي مع إعادة محاولة، وحالة فراغ عندما تكون كل العدادات صفراً. يعرض أربع بطاقات إجماليات (الذكريات النشطة، مراجعات معلّقة، مراجعات مرفوضة، غير مستخدمة)، توزيعين بأشرطة أفقية (`role=img` و`aria-label` لكل نوع/نطاق) حسب النوع وحسب النطاق، وقائمتي «الأكثر استخداماً» و«آخر استخدام» (المحتوى والنوع والنطاق وعدّاد الاستخدام أو التاريخ)، عربية/إنجليزية وRTL/LTR.
- **حدود:** قراءة فقط ولا يوفّر تعديلاً أو تصديراً أو تصفية بالنوع/النطاق/التاريخ أو بحثاً داخل الملخص؛ قوائم الأكثر/آخر استخدام محدودة بـ5 عناصر؛ `by_scope` يعيد دائماً النطاقات الثلاثة الثابتة بينما `by_kind` يضم الأنواع الموجودة فقط؛ الذكريات المقبولة من المراجعة تُحسب ضمن النشطة وليست عدّاداً مستقلاً؛ الملخص يعيد محتوى الذكريات ضمن القائمتين؛ لا رسوم بيانية زمنية أو تاريخ استخدام؛ لا تحديث تلقائي أثناء بقاء التبويب مفتوحاً (زر تحديث/إعادة فتح التبويب).
- **الاختبارات:** اختبار Python وحيد `tests/unit/test_memory_summary.py` (الشكل الثابت للفراغ، العدادات والتوزيعات، ترتيب وحدود أعلى 5، الحقول الدقيقة، عدم تغيّر عدّادات الاستخدام) واختبار API في `tests/integration/test_cost_telemetry_api.py` (العدّادات والتوزيعات والقراءة فقط و401) و3 اختبارات جديدة في `memory-panel.test.tsx` (تحميل الملخص وبياناته، الفراغ الحقيقي، الخطأ وإعادة المحاولة).

### صفحة نظام التصميم (Design System)

- **الوصول والغرض:** عرض `design` أصلي داخل التطبيق (`apps/web/src/panels/DesignSystemPanel.tsx`) مرجع حي لهوية KAI البصرية مبنية من نفس متغيرات CSS والمكونات المستخدمة فعلاً (بلا أصول منسوخة). يُفتح من **لوحة الأوامر** (`Ctrl/Cmd+K`، إجراء «فتح نظام التصميم»/«Open Design System» بكلمات `design system tokens نظام التصميم تصميم ألوان`) ومن **الإعدادات ← حول** بزر «فتح نظام التصميم» (يعيّن العرض إلى `design`). لا يوجد له مدخل في رف الأيقونات.
- **المحتوى:** ستة أقسام: **الألوان** (بطاقتا الوضع الداكن والفاتح مع شارة «الحالي»، 6 متغيرات: `--kai-color-bg`, `--kai-color-surface`, `--kai-color-text`, `--kai-color-text-secondary`, `--kai-color-accent`, `--kai-color-border` مع عيّنة اللون واسم المتغير وقيمته المحسوبة عبر `getComputedStyle`، ويظهر الأكسنت النشط)، **أحجام الخطوط** (8 متغيرات `--kai-text-xs`..`--kai-text-4xl` مع عيّنة نص عربية/لاتينية)، **الحدود والزوايا** (متغيرا عرض الحدود `--kai-border-width`/`--kai-border-width-strong` و7 زوايا `--kai-radius-xs`..`--kai-radius-pill` بما فيها `--kai-radius-composer`)، **الأزرار** (عينات بصرية أساسي/ثانوي/شفاف/خطر/معطّل؛ زر المعطّل وحده عنصر `<button disabled>` حقيقي والباقي عينات غير تنفيذية)، **الحقول والشارات** (حقل قراءة فقط، قائمة `fact`/`preference`، حقل معطّل، حقل خطأ مع `field-error` و`role=alert`، وخمس شارات نجاح/تحذير/خطأ/أكسنت/محايد بأيقونة Lucide ونص)، **أيقونات Lucide** (49 أيقونة في 5 فئات: التنقل 11، الإجراءات 13، الحالة 8، المحتوى والملفات 9، المظهر 8، بأسمائها ومكوّن `IconTile`)، و**قواعد الاستخدام** (7 قواعد: بلا إيموجي، الحالة أيقونة+نص مع `role=status/alert`، وسم `aria-label`/الحوارات/التبويبات، تباين WCAG AA، احترام تقليل الحركة، خصائص RTL المنطقية، والاكتفاء بمتغيرات `tokens.css`).
- **حدود:** صفحة مرجعية للقراءة والمعاينة فقط: لا تعدّل السمات ولا تحفظ/تصدّر/تنسخ المتغيرات ولا تبدّل الأكسنت؛ القيم المحسوبة تُقرأ بعد التركيب وتُحدَّث عند تغيّر السمة/الأكسنت؛ العينات البصرية غير تفاعلية عدا زر معطّل وحقول معاينة؛ متاحة بالعربية والإنجليزية RTL/LTR؛ لا مدخل لها في رف الأيقونات (لوحة الأوامر و«حول» فقط)؛ لا تغييرات خلفية أو API ولا لقطة شاشة جديدة في هذه الدفعة.
- **الاختبارات:** 3 اختبارات في `design-system.test.tsx` (ألوان الوضعين والقيم والوضع الحالي، الخطوط/الحدود/الأزرار/الحقول/الشارات/الأيقونات/القواعد، والتسميات الإنجليزية LTR) + اختبار في `command-palette.test.tsx` لفتح نظام التصميم من لوحة الأوامر ومن «حول» + اختبار في `settings-panel.test.tsx` لزر الفتح من تبويب حول.

### الأهداف الدائمة (Persistent goals)### الأهداف الدائمة (Persistent goals)

- **النموذج والتحقق:** `packages/kai-agents/kai_agents/persistent.py` يضيف `PersistentGoalRunner` فوق `PlanStore`، وجداول `goal_runs` و`goal_rounds` في `<data_dir>/plans.db` (مفاتيح أجنبية وحذف متتالٍ للجولات عند حذف الهدف). التحقق: الهدف ومعيار الإنجاز نصان غير فارغين بطول 1..2000 حرفاً؛ `max_rounds` عدد صحيح 1..10 (افتراضياً 3)؛ `max_seconds` عدد 30..3600 (افتراضياً 300)؛ `max_tokens` عدد صحيح 1000..500000 (افتراضياً 50000). الحالات: `queued`، `running`، `paused`، `completed`، `completed_unverified`، `failed`، `stopped`. الأساليب: `direct`، `stepwise`، `verify-first`.
- **الجولات والاكتمال:** قبل بدء كل جولة يفحص المشغّل: إن كانت الجولات المكتملة بلغت `max_rounds` أو `used_tokens >= max_tokens` أو `used_seconds >= max_seconds` يصبح الهدف `completed_unverified` برسالة سبب صريحة «… without verified evidence». الجولة التي تنتهي بـ`evidence_status="verified"` تُكمل الهدف بحالة `completed` فوراً (حتى لو تجاوز استهلاك تلك الجولة الميزانية؛ قد يتجاوز التشغيل الميزانية بجولة واحدة كحد أقصى). إن لم يتحقق الدليل حتى استنفاد الجولات/الوقت/التوكنات تنتهي الحالة `completed_unverified` ولا تُعتبر نجاحاً مؤكداً. `failed` لا تُسند إلا عند استثناء غير متوقع في المشغّل نفسه؛ أخطاء الوكيل الابن تُسجَّل جولةً فاشلة أو غير مُتحققة وتستمر الجولات حتى الميزانية. كل جولة تحفظ `round_no` و`approach` و`prompt` و`output` و`evidence_status` و`ok` و`failure_signature` و`tokens` و`seconds` و`started_at`/`finished_at`؛ العدّادات تُجمع من الجولات وتُحفظ في `goal_runs` مع `current_round` و`approach_history`.
- **الأسلوب وبصمة الفشل:** الجولة الأولى تبدأ بـ`direct`. لا يتغير الأسلوب إلا إذا كانت آخر جولتين تحملان نفس `failure_signature` غير الفارغة وكانت آخر جولة غير `verified`، فينتقل بالتناوب `direct` → `stepwise` → `verify-first` → `direct`. بصمة الفشل: قيمة `failure_signature` الصريحة (حتى 300 حرف) إن وُجدت؛ فارغة عند `verified`؛ وإلا `error:` + أول 120 حرفاً من الخطأ، أو `failed` عند فشل بلا خطأ، أو `evidence:<الحالة أو missing>`؛ وفي `AppContainer` تُضاف أسماء الأدوات الفاشلة إلى بصمة `evidence:` (حتى 5 أسماء مرتبة). أمر كل جولة يضم الهدف ومعيار الإنجاز ورقم الجولة و`max_rounds` والأسلوب وتعليماته وملخصاً لآخر 6 جولات (مخرجات منظفة ومقتطعة إلى `summary_chars` الافتراضي 1000، مع الأسلوب والنتيجة والدليل وبصمة الفشل). جلسة الجولة `goal-{gid}-r{round_no}-{uuid6}` بمصدر `subagent`، بلا `delegate_task`، وبصلاحيات `auto_approve` الحالي فقط دون موافقات تفاعلية؛ التوكنات تُقرأ من `usage.total_tokens` في حدث `done` (أو 0 إن غابت) والثواني تُقاس زمنياً.
- **التحكم والتخزين:** `start` يشغّل مهمة asyncio خلفية ويعيد المهمة الجارية نفسها إن كان الهدف نشطاً (مشغّل واحد لكل هدف، ولا يُصفّر الجولات أو الاستهلاك عند إعادة البدء/الاستئناف)؛ إعادة البدء بعد انتهاء مهلة زمنية للحالة `completed`/`completed_unverified`/`failed`/`stopped` تعيد الهدف كما هو. `pause` يضع الحالة `paused` فوراً دون قتل الجولة الجارية، وتُكمل الجولة الحالية وتُسجَّل ثم يتوقف المشغّل عند حد الجولة؛ `resume` يستأنف من الحالة المحفوظة (الجولات والاستهلاك وسجل الأساليب) أو يلغي طلب إيقاف مؤقت معلّقاً إن كان التشغيل نشطاً؛ `stop` يلغي مهمة الجولة الجارية ويضع الحالة `stopped` مع `error="goal stopped"` دون تسجيل جولة جزئية؛ الإجراءات على هدف منتهٍ لا تغيّر حالته. `stop_all()` عند إغلاق البوابة يلغي التشغيلات النشطة ويعلّمها `stopped` برسالة إغلاق؛ لا استئناف تلقائي بعد إعادة التشغيل أو الانهيار (الهدف الموقوف مؤقتاً يبقى محفوظاً ويمكن استئنافه يدوياً). `list_goals(limit)` يعيد حتى 50 هدفاً ملخصاً بلا `rounds` مع `progress` و`rounds_count`؛ `get_goal` يعيد الهدف مع جولاته مرتبة. لا توجد نقطة REST/CLI/واجهة لحذف هدف أو تعديله بعد الإنشاء (يوجد `delete_goal` داخلي في المخزن فقط).
- **REST وCLI:** `POST /api/goals` يقبل `{goal, done_criteria, max_rounds?, max_seconds?, max_tokens?}` ويعيد `{goal}` بحالة `queued` وجولات فارغة (400 للتحقق)؛ `GET /api/goals?limit=50` يعيد `{goals}` ملخصة؛ `GET /api/goals/{id}` يعيد `{goal}` مع الجولات أو 404؛ `POST /api/goals/{id}/start` يبدأ التشغيل الخلفي ويعيد الهدف الحالي دون انتظار الاكتمال؛ `pause` و`resume` و`stop` تعيد `{goal}` بعد الإجراء؛ المعرّف غير الموجود 404 في كل المسارات، والمسارات محمية بالمصادقة عند تفعيل الرمز. CLI: `kai goal start --goal "..." --criteria "..." [--max-rounds N] [--max-seconds S] [--max-tokens N] [--json]` ينشئ الهدف ويشغّله وينتظر الحالة النهائية مطبوعاً الحالة والسبب والجولات، ويوقف التشغيلات النشطة عند الخروج؛ `kai goal list [--json]`؛ `kai goal show <id> [--json]`؛ أخطاء التحقق/عدم الوجود تخرج بالرمز 1 والإجراء المجهول 2، و`--json` يُقبل قبل الأمر الفرعي أو بعده.
- **الواجهة:** لوحة «الخطط» صارت بتبويبين في `role=tablist` («الخطط» لمخططات DAG دون تغيير، و«الأهداف الدائمة» لـ`GoalsTab`) مع تبديل بالأسهم/Home/End، وتحديث عنوان اللوحة الفرعي وزر التحديث حسب التبويب النشط. في تبويب الأهداف: نموذج إنشاء (الهدف ومعيار الإنجاز إلزاميان حتى 2000 حرف، وأقصى الجولات 1..10 والوقت 30..3600 والتوكنات 1000..500000 مع تلميحات القيم الافتراضية) بتحقق محلي وأخطاء خادم خام دون مسح المدخلات عند فشل الإنشاء، وزرّا «إنشاء» و«إنشاء وبدء»؛ عند نجاح الإنشاء وفشل البدء يبقى الهدف منشأً ومحدداً مع رسالة «تعذّر بدء الهدف». القائمة ببحث في الهدف/المعيار/المعرّف/الحالة وتصفية بالحالات السبع، وبطاقات بحالة وأيقونة وعدّادات الجولة/الوقت/التوكنات وآخر تحديث وخطأ الهدف؛ حالات تحميل/فراغ/خطأ وإعادة محاولة معزولة عن قائمة الخطط. التفاصيل تعرض الهدف وشارة الحالة وآخر تحديث وزر البدء (queued) أو الإيقاف المؤقت (running) أو الاستئناف (paused) أو الإيقاف النهائي (queued/running/paused) مع حالات انتظار وأخطاء إجراء؛ شارة `completed_unverified` وتحذير صريح «أُعلن اكتمال الهدف دون دليل تحقق؛ لا يُعد هذا نجاحاً مؤكداً»، ومربع معيار الإنجاز، وثلاثة مقاييس ميزانية (الجولات والوقت والتوكنات) بأشرطة ونِسب و`role=img`، وسجل الجولات في بطاقات (رقم الجولة، نجاح/فشل، شارة الدليل، التوكنات/الثواني، الأسلوب، بصمة الفشل، مخرجات قابلة للطي)، وسجل تغيّر الأسلوب. تحديث تلقائي كل ثانيتين أثناء وجود هدف `queued`/`running`/`paused` والتبويب نشط، ويتوقف عند الانتهاء أو تبديل التبويب أو إلغاء التركيب. 11 اختباراً في `goals.test.tsx` ضمن 192 Vitest في 21 ملفاً.
- **حدود:** لا يمكن تعديل هدف محفوظ أو حذفه من الواجهة/API؛ مشغّل واحد لكل هدف داخل عملية البوابة؛ الإيقاف المؤقت ينتظر انتهاء الجولة الجارية (لا يلغيها)؛ الإيقاف النهائي يلغي الجولة الجارية ولا يسجّل جولتها الجزئية؛ `completed` يتطلب `evidence_status=verified` حصراً وإلا فالمآل `completed_unverified` عند استنفاد الجولات/الوقت/التوكنات؛ `failed` للحالات غير المتوقعة في المشغّل فقط؛ يمكن تجاوز الميزانية بجولة واحدة كحد أقصى؛ لا استئناف تلقائي بعد إعادة التشغيل/الانهيار (الإيقاف المؤقت محفوظ ويُستأنف يدوياً)؛ التوكنات من تقرير المزوّد أو 0 إن غابت والثواني مقيسة زمنياً؛ ملخص الجولات في الأمر يضم آخر 6 جولات فقط ومقتطع عند 1000 حرف؛ لا بث WebSocket للتقدم بل polling كل ثانيتين؛ جلسات الجولات مخفية كمصدر `subagent`؛ لا موافقات تفاعلية بل `auto_approve` فقط.
- **الاختبارات واللقطات:** 14 اختبار Python جديداً (`tests/unit/test_persistent_goals.py` 10: التحقق والحدود والافتراضيات، الجداول والجولات والتقدم والاستمرارية بعد إعادة الفتح، التحقق في الجولة الأولى، استنفاد الجولات وتغيير الأسلوب وملخص الجولات، قواعد بصمة الفشل، ميزانية التوكنات/الوقت وهامش جولة واحدة، الإيقاف المؤقت/الاستئناف، الإيقاف النهائي ومشغّل واحد لكل هدف، الاستئناف بعد إعادة الفتح من حالة paused، واستثناء المشغّل ينتهي unverified؛ و`tests/integration/test_goals_api.py` 4: المصادقة والتحقق، التشغيل المُتحقق وغير المُتحقق، pause/resume/stop، وCLI) و11 اختبار Vitest في `apps/web/src/test/goals.test.tsx`. اللقطتان `20-goals-{ar,en}.png` تُولَّدان عبر `python scripts/capture_goals_screenshots.py` ببيانات تجريبية صريحة.

### حماية SSRF لأداة http_request

- **التحقق من الهدف:** `HttpRequestTool` في `packages/kai-tools/kai_tools/builtin/http_request.py` يقبل `http` و`https` فقط ويرفض الروابط الفارغة أو التي تحتوي CR/LF/NUL أو منفذاً غير صالح. قبل أي طلب يرفض أسماء المضيفين المحلية (`localhost`، `local`، `internal`، و`*.localhost`، `*.local`، `*.internal` بعد إسقاط النقطة النهائية) وأي مضيف يحتوي `%` (IPv6 zone)، ويفحص عناوين IP الحرفية مباشرة. للأسماء الأخرى يحل DNS عبر `socket.getaddrinfo` ويفحص **كل** العناوين المعادة: أي عنوان loopback أو private (RFC1918) أو link-local (بما فيه `169.254.169.254`) أو unspecified أو multicast أو reserved أو site-local IPv6 أو IPv4-mapped IPv6 أو غير عام (`not is_global`) يرفض الطلب برسالة موحّدة `blocked non-public address`؛ فشل DNS أو قائمة عناوين فارغة يعيد `could not resolve host` (fail closed) دون تفاصيل إضافية.
- **التحويلات والطلب:** يُنشئ العميل بـ`follow_redirects=False` و`trust_env=False` (تعطيل بروكسيات env)، ويدير 301/302/303/307/308 يدوياً بحد أقصى 5 تحويلات (`too many redirects (max 5)`). يُعاد فحص كل هدف تحويل بنفس قواعد العنوان قبل الطلب؛ ويُحوَّل 303 أو 301/302 لغير GET/HEAD إلى GET مع إسقاط الجسم وJSON، وتُزال ترويسات `Authorization` و`Cookie` و`Proxy-Authorization` عند تغيّر المضيف. المهلة بين 1 و30 ثانية (افتراضياً 15)، والاستجابة مقتطعة عند 15000 حرف مع `...[truncated]`، والحالة >= 400 تعيد نتيجة فاشلة برمز HTTP.
- **الإعداد والاستخدام:** `http_allow_private` إعداد منطقي جديد افتراضياً `false` في `DEFAULT_SETTINGS` و`/api/settings` و`settings.json`؛ عند `true` يسمح صراحة بالعناوين والأسماء المحلية/الخاصة **بعد** فحص `http`/`https` وصحة المضيف/المنفذ، وتبقى بقية القواعد فعّالة (منع غير `http`/`https`، حد 5 تحويلات وإعادة فحص كل تحويل، إسقاط الترويسات عند تغيّر المضيف، تعطيل بروكسي env، الاقتطاع). يقبل الإعداد القيم المنطقية و`0`/`1` و`true`/`false`/`yes`/`no`/`on`/`off` النصية؛ القيم غير الصالحة تُتجاهل مع الإبقاء على الحالي، ويُحفظ التغيير على القرص ويُطبَّق فوراً على `http_request` في السجل الحيوي. **لا يوجد حقل لهذا الإعداد في لوحة الإعدادات بعد** ويُضبط عبر `PUT /api/settings` أو `settings.json` أو `create_default_registry(..., http_allow_private=True)`. أداة المتصفح (`browser`) منفصلة ولا يغطيها هذا الفاحص.
- **حدود:** الفاحص يحل DNS ثم يتصل `httpx` بالمضيف نفسه، لذا سباق DNS rebinding بين التحقق والاتصال غير مغلق تماماً (لا تثبيت لعنوان IP المحلول)؛ `http_allow_private=true` يفتح العناوين الخاصة/المحلية صراحةً وهو خطر مقصود لا يُفعَّل إلا عبر API؛ الفحص لا يحلل محتوى الاستجابة؛ حد الاستجابة 15000 حرف؛ لا حقل واجهة للإعداد بعد.
- **الاختبارات:** 55 اختبار pytest جديداً (`tests/unit/test_http_ssrf.py`، `tests/security/test_ssrf_security.py`، `tests/integration/test_http_ssrf_settings.py`) تغطي قبول العناوين العامة، رفض البروتوكولات/الروابط المشوّهة/الأسماء المحلية/فئات العناوين غير العامة، DNS متعدد العناوين/مختلط/فاشل، إعادة فحص التحويلات وحدها وإزالة الترويسات وإعادة كتابة الطريقة، سماح `http_allow_private` مع بقاء قيود البروتوكول والتحويلات، تعطيل بروكسي env، توصيل الإعداد بالمخزن، وقبول/رفض/حفظ القيمة عبر `/api/settings` وتأثيرها الفوري. المجموع في الشجرة: 632 اختبار pytest + 3 مُتخطّيات، 192 Vitest، 9 E2E.

### هيكل الواجهة الجديد (Shell redesign)

- **المكوّنات والتخطيط:** أُعيد تصميم الهيكل ليقترب بصرياً من نمط Hermes Desktop بتنفيذ KAI أصلي بالكامل (بلا كود أو أصول أو خطوط منسوخة). `Sidebar.tsx` يعرض الآن `nav.icon-rail` رفيعاً بعرض **56px** على الحافة الأمامية (يمين في RTL ويسار في LTR) بخلفية زجاجية وحد شعري، وفيه شعار `KaiMark` 38px، وأيقونات Lucide 19px لوجهات: المحادثة، السجل، الخطط، المهام، المهارات، البوتات، الربط، الذاكرة، النماذج، الأدوات، ثم في الأسفل الإعدادات وتبديل المظهر وتبديل اللغة؛ لكل زر `aria-label`/`title` ونص `sr-only` و`aria-current="page"` للنشط، مع خلفية أكسنت ناعمة وشريط تحديد 2px على الحافة. بجانبه لوحة محادثات `aside.sidebar` بعرض **300px**: عنوان KAI بخط سيريف نظامي (`Iowan Old Style`/`Palatino Linotype`/`Georgia` مع بدائل عربية مثل `Noto Naskh Arabic`/`Amiri`/`Times New Roman` عبر `--kai-font-display`) وسطر فرعي «مساحة عمل هادئة للوكيل» ورقم الإصدار بخط أحادي، وزر «محادثة جديدة» بعرض كامل، وحقل «ابحث في المحادثات»، ومدخل «سجل المحادثات» مع عدّاد، وقسمان «مثبتة» و«الأخيرة» بعدّادين، وصفوف محادثات بنقطة نشاط وأزرار تثبيت/حذف تظهر عند التمرير أو التركيز؛ وفي الأسفل زر وضع الوكيل (`aria-pressed`) ونقطة/نص حالة الاتصال (`role=status`) وسطر الهوية. لوحة المحادثات قابلة للطي إلى عرض 0 من زر الشريط العلوي أو `Ctrl/Cmd+B` مع بقاء رف الأيقونات ظاهراً.
- **المسرح والشريط العلوي:** `.app-shell` خلفية داكنة بطبقات CSS فقط (`#05070B` مع توهجات cyan/blue وحبيبات وتدرجات بلا أي صور) ونسخة فاتحة كاملة عبر متغيرات `[data-theme="light"]`؛ `.app-main` لوحة بزوايا `22px 22px 16px 16px` وحد شعري وظل و`backdrop-filter` وهامش 8px. الشريط العلوي Minimal بارتفاع **48px** بخلفية شفافة: عنوان الوجهة بخط 0.8rem وزره طي/فتح الشريط (سطح المكتب) أو زر القائمة (الجوال) ونقطة حالة الاتصال والنص، دون مُحدد نموذج مكرر لأن الاختيار انتقل إلى صندوق الإدخال.
- **المحادثة وصندوق الإدخال:** عمود المحادثة بعرض أقصى **780px** في الوسط (`chat-inner`)؛ رسائل المستخدم وفقاعة شفافة بزوايا 16px/5px، وردود المساعد نص Markdown مباشر بلا أفاتار أو فقاعة أو كرت؛ بطاقات الأدوات أصبحت شرائح inline بحد جانبي شعري، وقائمة الدليل قابلة للطي inline، وشاشة الترحيب بعنوان سيريف كبير (2–2.8rem) وصورة KAI 88px وثلاث اقتراحات. صندوق الإدخال docked بعرض أقصى **720px** بزوايا 18px وحد شعري وظل وخط تدرج أكسنت سفلي (`::after`)، وبصفّين: علوي للبوت (`BotSwitcher`) والنموذج ووضع الوكيل مفصولاً بخط شعري، وسفلي للإرفاق وزر الإرسال/الإيقاف؛ أزرار التصدير أعلى المحادثة أصبحت أقراصاً (pills) شفافة في الوسط.
- **الإعدادات overlay:** صفحة الإعدادات لم تعد لوحة داخل الشريط بل بطاقة `.settings-frame` داخل `.settings-overlay` فوق المسرح بخلفية ضبابية (blur) وحد أقصى 1180px وزوايا 22px وظل عميق، مع زر إغلاق دائري **X** أعلى الحافة و`Esc` يغلق ويعيد إلى العرض السابق (`settingsReturnView`). داخلها عمود تنقل بعرض **204px** فيه عنوان «الإعدادات» بخط سيريف 1.9rem ووصف فرعي وبحث وتبويبات الأقسام الثمانية نفسها بأيقونات (بدون صناديق متداخلة)، وعمود محتوى بحد أقصى **640px** بتمرير مستقل وأقسام مسطحة تفصلها خطوط شعرية وعناوين سيريف (1.95rem للأول و1.45rem للبقية)، وأزرار pill لاختيار السمة والمجموعة اللونية وحجم الخط والكثافة مع بطاقات معاينة السمة. المنطق والحفظ عبر `/api/settings` بلا تغيير.
- **اللوحات الأخرى:** أُعيد تنسيقها بـCSS مشترك فقط دون تغيير منطقها: `.panel-inner` بعرض أقصى 1120px، عناوين سيريف 2rem، بطاقات شفافة بحدود شعرية بلا ظلال ثقيلة، حقول إدخال مسطحة، وأزرار فاتحة؛ لوحات المهارات والبوتات والربط والذاكرة والخطط/الأهداف وMCP والنماذج والمهام وسجل النظام تعمل كما كانت.
- **الجوال والاتجاهات:** عند عرض ≤900px في CSS يتحول رف الأيقونات إلى شريط تنقل سفلي ثابت بارتفاع **60px** (تمرير أفقي للأيقونات + الإعدادات/المظهر/اللغة)، وتصبح لوحة المحادثات sheet منزلقة بعرض `min(310px, 88vw)` من الحافة مع خلفية معتمة وزر إغلاق X، ويأخذ `.app-main` كامل العرض والارتفاع ناقص 60px بلا زوايا؛ المحادثة بعرض كامل والمقترحات بعمود واحد وصندوق الإدخال بعرض كامل. بطاقة الإعدادات تصبح ملء الشاشة بهامش 8px مع تبويبات أفقية قابلة للتمرير وعمود واحد. إغلاق الـsheet تلقائياً عند التنقل/محادثة جديدة/فتح جلسة يتم عند ≤860px (`MOBILE_QUERY` في `App.tsx`). الاتجاهان RTL/LTR ينعكسان بالخصائص المنطقية، ولا يوجد تمرير أفقي، والوضعان الداكن والفاتح مدعومان.
- **الاختبارات واللقطات والحدود:** 3 اختبارات Vitest جديدة (في `components.test.tsx`: رد المساعد نصي بلا أفاتار وصف الإدخال العلوي؛ ورف الأيقونات والبحث والتثبيت والمظهر واللغة ووضع الوكيل؛ وفي `command-palette.test.tsx`: إعدادات كـoverlay مع زر إغلاق وعودة للعرض السابق) ليصبح المجموع **192 Vitest في 21 ملفاً**، مع 9 E2E كما هي دون تعديل، وبناء ناجح. اللقطات المحدّثة بالهيكل الجديد: `04-skills` و`08-connections` و`09-settings` و`10-command-palette` و`11-bots` و`12-routing` عبر `scripts/capture_screenshots.py`، و`13-evidence` عبر `scripts/capture_evidence_screenshots.py`؛ اللقطات الأخرى (01–03، 05–07، 14–20) من جولات سابقة وقد تُظهر الهيكل القديم. حدود مقصودة: الخط السيريفي يعتمد على خطوط النظام المتاحة (مع بدائل عربية) ولا يُحمَّل خط عرض جديد؛ الخلفية CSS فقط بلا صور؛ الإعدادات overlay خاص بصفحة الإعدادات لا نافذة عامة لكل اللوحات؛ عرض المحادثة الأقصى 780px وصندوق الإدخال 720px على سطح المكتب؛ الفارق بين نقطة تحول CSS (900px) وحالة الجوال في JS (860px) مقصود ومذكور أعلاه؛ لم تتغير أي واجهة API أو منطق خلفي في هذه الدفعة.

## المعمارية

```mermaid
flowchart LR
    U["واجهة الويب / Tauri"] -->|WebSocket + REST| G["kai-gateway (FastAPI)"]
    CLI["kai CLI"] --> C["حاوية kai-api"]
    G --> C
    C --> L["kai-core AgentLoop"]
    L --> R["ModelRouter"]
    R --> P1["Ollama"]
    R --> P2["OpenAI-compatible"]
    R --> P3["Anthropic"]
    L --> T["kai-tools + محرك الصلاحيات"]
    L --> M["kai-memory (SQLite + FTS5)"]
    L --> S["kai-skills"]
    T --> A["kai-agents (وكلاء فرعيون)"]
    C --> SC["kai-scheduler"]
    C --> CH["kai-channels"]
    CH --> TG["kai-telegram"]
    C --> B["kai-bots (بروفايلات، قوالب، موزّع)"]
```

التصميم الكامل والقرارات التقنية في [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). أدلة تفصيلية: [المهارات](docs/SKILLS.md) · [البوتات](docs/BOTS.md) · [الربط والتكاملات](docs/CONNECTIONS.md).

## هيكل المشروع

```text
KAI/
├── apps/
│   ├── web/               # واجهة React + TypeScript + Vite + Tailwind
│   └── desktop/           # غلاف Tauri 2 للواجهة
├── packages/
│   ├── kai-core/          # حلقة الوكيل، الصلاحيات، السياق، موجه النماذج
│   ├── kai-models/        # مزودو Ollama وOpenAI المتوافق وAnthropic
│   ├── kai-memory/        # ذاكرة SQLite + FTS5 مع حماية الأسرار
│   ├── kai-tools/         # سجل الأدوات والأدوات المدمجة
│   ├── kai-skills/        # loader v2، الكتالوج والمثبّت والفهرس و23 مهارة مدمجة
│   ├── kai-agents/        # تفويض الوكلاء الفرعيين
│   ├── kai-scheduler/     # المهام المجدولة والمتكررة
│   ├── kai-gateway/       # بوابة FastAPI REST + WebSocket
│   ├── kai-telegram/      # جسر تلغرام الأصلي (long polling)
│   ├── kai-channels/      # طبقة القنوات وقسم الربط وإدارة دورة حياة تلغرام
│   ├── kai-bots/          # بوتات KAI: الملفات والقوالب والموزّع والعزل والجلسات
│   └── kai-api/           # حاوية التطبيق + CLI
├── assets/brand/          # هوية كاي وشخصيته الرسمية
├── docs/                  # المعمارية، أدلة المهارات والبوتات والربط، دليل التطوير، ملاحظات الإصدار
├── research/              # دراسة المراجع وتدقيق التراخيص
├── tests/                 # وحدة / تكامل / أمان / e2e
├── scripts/               # التثبيت والإصدار ولقطات الواجهة
├── examples/              # مهارة وأداة ومهمة مجدولة نموذجية
└── configs/               # أمثلة إعدادات
```

## الاختبارات

```bash
# بايثون: وحدة + تكامل + أمان
pip install pytest pytest-asyncio
python -m pytest tests/unit tests/integration tests/security -o addopts="" -q

# اختبار Ollama الحي (اختياري، يتطلب Ollama يعمل)
KAI_TEST_OLLAMA=1 KAI_TEST_MODEL=qwen2.5:3b python -m pytest tests/integration/test_ollama_live.py

# الواجهة (Vitest)
cd apps/web && npm test -- --run

# المتصفح الشامل (Playwright)
pip install playwright && python -m playwright install chromium
python -m pytest tests/e2e
```

نتيجة الاختبارات الحالية: **632 اختبار pytest ناجحاً + 3 مُتخطّيات** (اختبارا Ollama الحيّان يُتخطيان تلقائياً دون `KAI_TEST_OLLAMA=1`، واختبار روابط رمزية يُتخطى على ويندوز عند غياب الصلاحية)، **192 اختبار Vitest في 21 ملفاً** (منها 20 للوحة البوتات و3 لمحادثة البوتات و12 للربط و20 للمهارات و11 للإعدادات و8 للوحة الأوامر و8 للتوجيه و8 للدليل و14 للذاكرة و10 لتصدير واستيراد المحادثات و10 للخطط و13 لخوادم MCP و11 للأهداف الدائمة و3 لنظام التصميم و7 لعميل API و6 لإزالة تكرار المهارات)، **9 اختبارات Playwright E2E**، وبناء الواجهة ناجح. لقطة إصدار v0.1.0 الأصلية في [PROJECT_STATUS.md](PROJECT_STATUS.md).

## سطح المكتب (Tauri)

```bash
# 1) شغّل المحرك
kai serve

# 2) ابنِ الغلاف (يتطلب Rust وWebView2 في ويندوز)
cd apps/desktop
npm install
npm run build             # المُثبّت في src-tauri/target/release/bundle/
```

يحمّل غلاف سطح المكتب نفس الواجهة ويتصل بمحرك كاي على `http://127.0.0.1:8765`. للتطوير: `npm run dev`.

## الأمان

- الأدوات الحساسة لا تعمل دون موافقة صريحة، وبطاقة الموافقة تعرض الأداة والمعاملات بدقة.
- أنماط الأوامر المدمّرة (`rm -rf /`، `mkfs`، `dd ... of=/dev/...`، `shutdown`، `format`، حذف مفاتيح التسجيل...) مرفوضة صلبة حتى لو وافق المستخدم.
- عمليات الملفات محصورة في مجلد العمل والمجلدات المسموح بها، وتُرفض إزالة جذر مجلد العمل أو نقله.
- أدوات الطرفية وبايثون تعمل ببيئة منظّفة من المفاتيح والرموز، وبمهلة زمنية، ومع قتل شجرة العمليات عند الإلغاء.
- محتوى الويب والملفات يُعامل كبيانات غير موثوقة، واتصالات WebSocket تتحقق من الأصل وتقارن الرموز بزمن ثابت.
- قائمة سحب المهارات المحلية تفصل بين الاسم/الإصدار والمصدر (`repos`/`urls`) وترفض المصدر المسحوب قبل التنزيل مع إشعار أمني؛ لا تُنسخ أي قائمة أو بيانات من مشروع مرجعي، ولا تُشحن قائمة مدمجة.
- أداة `http_request` ترفض افتراضياً كل هدف غير عام (loopback/private/link-local/reserved وغيرها) وأسماء localhost الداخلية بعد حل DNS، وتعيد فحص كل تحويل حتى 5؛ `http_allow_private` (افتراضياً `false`) يفتح العناوين الخاصة صراحةً عبر API فقط ولا يزال غير معروض في لوحة الإعدادات.
- الأسرار تُخفى من الرسائل المخزّنة وتُرفض في الذاكرة طويلة المدى.
- توكنات القنوات كتابة فقط: لا تُعاد من أي واجهة API ولا تُكتب في السجلات؛ قائمة السماح الفارغة في تلغرام تعني عدم الرد على أحد، والطلبات المعلقة لا تُمنح صلاحية حتى زر «سماح».
- بوتات KAI معزولة: لكل بوت نطاق مهاراته وأدواته ومساحة عمله وجلساته؛ محاولة استخدام جلسة بوت آخر ترجع 403، والوصول خارج `<workspace>/bots/<slug>` مرفوض، و`always_ask` يلغي الموافقات التلقائية للكتابة/التنفيذ.
- البوابة تستمع على `127.0.0.1` افتراضياً؛ عيّن `KAI_TOKEN` لطلب رمز حامل عند الاستخدام عبر الشبكة المحلية.

أبلغ عن الثغرات بشكل خاص وفق [SECURITY.md](SECURITY.md).

## خارطة الطريق

**متوفر الآن (أُضيف بعد إصدار v0.1.0):** قسم «الربط والتكاملات» كاملاً في التطبيق والخادم (`packages/kai-channels` + `/api/connections`) مع تشغيل/إيقاف جسر تلغرام تلقائياً داخل `kai serve` والطلبات المعلقة وزر «سماح»؛ ومهارات P0 (الفئات والمراجع، الفهرس التلقائي، الكتالوج والمثبّت الآمن والقفل والفاحص والتعطيل، API وCLI، و18 مهارة أصلية ليصبح المجموع 23)؛ ومهارات P1 (أداتا `skills_list` و`skill_view` للوكيل، والموجّه الحتمي العربي/الإنجليزي `skill_router`، وإعداد `skills_auto_route` الافتراضي `true`، وحدثا `skill_loaded` و`skill_candidates`، والاختيار الصريح `--skill`/`skill_names` يتقدّم دائماً)؛ وبوتات KAI P2 (`packages/kai-bots`، 6 قوالب، موزّع وعزل، REST `/api/bots`، `kai bots` و`kai chat --bot`، `BotsPanel` و`BotSwitcher`)؛ وتوجيه النماذج حسب فئة المهمة (v0.2: مصنّف `task_router.py` الحتمي، `routing_enabled`/`routing_chains`، حدث `route_changed`، `POST /api/route/preview`، `kai route preview`، تبويب «التوجيه» وسطر التوجيه في المحادثة)؛ والدليل قبل إعلان الإنجاز (`evidence.py`: ثلاث حالات، حدث `evidence`، حقول `done`، سطر إرشادي في رسالة النظام، شارة وقائمة أدلة في `ChatView`)؛ والذاكرة بمراجعة مكتوبة ونطاقات وميزانية توكنات (`kai_memory/recall.py` و`memory_reviews`: ثلاث حالات وسبب إلزامي للقرار، نطاقات `global`/`project`/`session`، `build_recall_pack` بميزانية `memory_recall_tokens`، `POST /api/memories/recall-preview`، تبويبات اللوحة وحوارا القرار وقسم «لماذا لم تُستدعَ؟»)؛ وتصدير واستيراد المحادثات (`export.py`: Markdown/JSON بصيغة `kai.session.v1` مع استبعاد النظام وتنقية `tool_calls`، واستيراد صارم بحد 5MB و5000 رسالة ينشئ جلسة جديدة دائماً؛ زرّا التصدير في `ChatView` وزر الاستيراد في سجل المحادثات)؛ ومخطط المهام DAG ولوحة الخطط (`packages/kai-agents`: `TaskGraph` بتحقق ورفض دورات و1..20 عقدة، `PlanStore` في `plans.db`، `TaskGraphRunner` بتنفيذ متوازٍ محدود ومخرجات الاعتماديات المعلنة فقط وشرط `verified` لعقد التحقق، REST `/api/plans` وتشغيل/إيقاف، CLI `kai plan run/list/show`، لوحة «الخطط» بالإنشاء والتفاصيل والطبقات والتحديث التلقائي)؛ وعميل MCP المحلي عبر stdio وStreamable HTTP وإدارة الخوادم (`mcp.json` بحد 20 خادماً وenv/headers مخفية، `McpClient` JSON-RPC بلا shell لـstdio وبـPOST JSON/SSE عبر httpx للـHTTP مع `Mcp-Session-Id` وتنقية أسرار، `McpManager` يسجّل `mcp__<server>__<tool>` بصلاحية `read` عند `readOnlyHint=true` وإلا `execute`، REST `/api/mcp` وCLI `kai mcp` مع `--url`/`--header`/`--transport`؛ إعداد HTTP عبر REST/CLI فقط ولوحة الأدوات ما زالت stdio؛ خادم MCP لمشاركة الذاكرة ما زال مخططاً)؛ والأهداف الدائمة (`PersistentGoalRunner` وجداول `goal_runs`/`goal_rounds` في `plans.db`: حدود 1..10 جولات و30..3600 ثانية و1000..500000 توكن، `completed` فقط عند `verified` وإلا `completed_unverified` عند استنفاد الميزانية، أساليب `direct`→`stepwise`→`verify-first` بعد تكرار بصمة الفشل، pause/resume/stop ومشغّل واحد لكل هدف، REST `/api/goals` وCLI `kai goal start/list/show`، وتبويب «الأهداف الدائمة» في لوحة الخطط مع الجولات والمقاييس وسجل الأسلوب؛ لا تعديل/حذف للأهداف بعد الإنشاء)؛ وسحب المهارات بوعي المصدر (`repos`/`urls` وتطبيع الروابط و`github.io` ومنع التحميل/الإنشاء والتحديث والإشعار الأمني) وإزالة تكرار الاكتشاف بهوية المجلد الحقيقية مع إبقاء صفوف المعطّل/المسحوب؛ وحماية SSRF في `http_request` (رفض غير http/https والأسماء المحلية وكل العناوين غير العامة بعد حل DNS، إدارة يدوية للتحويلات حتى 5 مع إعادة الفحص وإزالة ترويسات الاعتماد عند تغيّر المضيف، وإعداد `http_allow_private` افتراضياً `false` عبر API فقط بلا حقل في لوحة الإعدادات)؛ وإعادة تصميم هيكل الواجهة (رف أيقونات 56px، لوحة محادثات 300px، مسرح CSS داكن/فاتح بزوايا 22px، محادثة مركزية 780px وصندوق إدخال docked 720px، إعدادات كبطاقة overlay بزر X وEsc، وجوال ≤900px بشريط سفلي 60px وsheet؛ 3 اختبارات Vitest جديدة وتحديث لقطات 04/08/09/10/11/12/13)؛ وقياس التكلفة التقديرية الاختياري (`model_prices` بلا جدول أسعار مضمّن ولا حقل UI، `estimate_cost` بأولوية `provider:model` ثم model، حقول `cost_usd`/`cost_known` في `usage`/`done` بلا صفر مضلل، جدول `run_costs` و`GET /api/cost/summary`/`/api/usage/cost`، وعرض «التكلفة التقديرية» أو «التكلفة غير معروفة» في المحادثة)؛ وملخص الذاكرة للقراءة فقط (`GET /api/memories/summary` وتبويب «الملخص» الرابع في لوحة الذاكرة مع الإجماليات والتوزيعات والأكثر/آخر استخدام)؛ وصفحة نظام التصميم داخل التطبيق (`DesignSystemPanel` من لوحة الأوامر و«حول»: ألوان وخطوط وحدود وزوايا وأزرار وحقول وشارات و49 أيقونة وقواعد استخدام)؛ وتخصيص الإعدادات والمظهر (تبويبات وبحث، سمات و4 ألوان وحجم خط وكثافة وتقليل حركة) ولوحة الأوامر `Ctrl/Cmd+K` والاختصارات وأيقونات Lucide داخل `IconTile`. التفاصيل: [docs/CONNECTIONS.md](docs/CONNECTIONS.md) · [docs/SKILLS.md](docs/SKILLS.md) · [docs/BOTS.md](docs/BOTS.md) · [docs/UI_UX_SPEC.md](docs/UI_UX_SPEC.md).

**مخطط:** تعدد بوتات تلغرام والمجموعات وربط بوتات KAI بالقنوات، وقنوات Discord وWhatsApp وSlack وSignal والبريد وSMS وMatrix وMicrosoft Teams (قادمة ولا تعمل الآن)، ووضع الخيوط ([docs/BOTS.md](docs/BOTS.md))؛ وفي `v0.2.0`: عزل التنفيذ في حاويات. التفاصيل في [ROADMAP.md](ROADMAP.md).

## المساهمة

المساهمات بالعربية والإنجليزية مرحّب بها. ابدأ من [CONTRIBUTING.md](CONTRIBUTING.md) و[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) و[GOVERNANCE.md](GOVERNANCE.md)، واختر مهمة من [ROADMAP.md](ROADMAP.md).

## الترخيص

رخصة [Apache 2.0](LICENSE) مع ملف [NOTICE](NOTICE). أصول العلامة وشخصية كاي مشتقة من الصورة الرسمية التي زوّد بها مالك المشروع.
