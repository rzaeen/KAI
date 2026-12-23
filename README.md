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
  <img src="https://img.shields.io/badge/tests-301_pytest_%C2%B7_58_Vitest_%C2%B7_9_E2E-2EA44F?style=for-the-badge" alt="الاختبارات" />
  <img src="https://img.shields.io/badge/interface-Arabic_first-00C2FF?style=for-the-badge" alt="عربي أولاً" />
</p>

![واجهة محادثة كاي بالعربية](docs/screenshots/01-chat-ar.png)

**كاي (KAI)** وكيل ذكاء اصطناعي حقيقي يعمل على جهازك أو مع النماذج السحابية التي تختارها. يشغّل حلقة وكيل كاملة مع بث الردود واستدعاء الأدوات، ويتذكر المحادثات في SQLite مع بحث عربي وإنجليزي، ويحمّل مهارات موثّقة، ويفوّض المهام لوكلاء فرعيين، ويجدول المهام المتكررة، ويأتي بواجهة سطح مكتب عربية RTL وإنجليزية LTR بتصميم داكن كهربائي.

> **استقلال كامل:** KAI تنفيذ أصلي مكتوب من الصفر. ندرس Hermes Agent وoh-my-hermes كمراجع معمارية للأفكار فقط، دون نسخ أي كود أو أصول أو نصوص أو شعارات. التفاصيل في [research/](research/).

## لماذا KAI؟

| | |
|---|---|
| **عربي أولاً** | واجهة RTL كاملة، خطوط عربية مضمّنة، وتبديل فوري بين العربية والإنجليزية دون إعادة تحميل. |
| **محلي أولاً** | يعمل مع Ollama بلا مفتاح API وبلا إنترنت. المزودون السحابيون اختياريون بالكامل. |
| **آمن افتراضياً** | القراءة تلقائية، الكتابة والتشغيل يحتاجان موافقة، الأوامر المدمّرة مرفوضة صلبة، ومجلد العمل محمي. |
| **قابل للتوسعة** | 11 حزمة Python مستقلة، 23 مهارة مدمجة، أدوات مسجّلة، طبقة قنوات موحّدة، وكلاء فرعيون، ومجدول مهام مدمج. |
| **سطح مكتب حقيقي** | واجهة React + TypeScript + Tailwind داخل غلاف Tauri 2 خفيف. |

## ما يعمل الآن

| المجال | الحالة |
|---|---|
| حلقة الوكيل: بث الردود، استدعاء الأدوات، الإلغاء، إعادة المحاولة، المهل الزمنية، وحدود صارمة للخطوات والوقت والاستدعاءات والرموز | ✅ منفّذ ومختبَر |
| مزودو النماذج: Ollama المحلي، OpenAI، OpenRouter، Anthropic، وأي نقطة نهاية متوافقة مع OpenAI مع اختبار اتصال وحفظ آمن للمفاتيح | ✅ |
| الأدوات: `file_manager`، `terminal`، `python_runner`، `git`، `web_search`، `http_request`، `system_info`، `browser` (Playwright)، `delegate_task` | ✅ (أداة المتصفح تحتاج تثبيت Playwright الاختياري) |
| الصلاحيات: قراءة تلقائية، كتابة وتشغيل بموافقة، عمليات خطرة بموافقة صريحة، قائمة منع صلبة للأوامر المدمّرة، وسجن مجلد العمل | ✅ |
| الذاكرة: محادثات وحقائق وتفضيلات وملخصات جلسات، بحث FTS5 عربي وإنجليزي، إخفاء الأسرار ورفض تخزينها | ✅ |
| المهارات: 23 مهارة مدمجة أصلية (5 أساسية + 18 في 6 فئات)، `SKILL.md` مع تحقق موسّع وفئات ومجلدات دعم، فهرس خفيف تلقائي في رسالة النظام، كتالوج ومثبّت آمن (مجلد/ZIP/GitHub@commit) وقفل وفاحص وتعطيل/تمكين وتحديث وإزالة، وأوامر `kai skills` وواجهة REST، وإنشاء/حذف مهارات المستخدم؛ أداتا `skills_list` و`skill_view` للوكيل (قراءة بلا موافقة وقراءة آمنة للمراجع داخل مجلد المهارة)، وموجّه مهارات عربي/إنجليزي حتمي (triggers + BM25 + عتبات، تحميل أو اقتراح حتى 3 مرشحين أو لا شيء) مع `skills_auto_route` الافتراضي `true` وحدثي `skill_loaded` (مع reason/score) و`skill_candidates`، والاختيار الصريح `--skill`/`skill_names` يتقدّم دائماً؛ والمهارة تضيّق الأدوات ولا توسّعها ([docs/SKILLS.md](docs/SKILLS.md)) | ✅ (لوحة المهارات: تبويبا المثبتة والكتالوج، بحث وتصفية بالفئة والحالة، حوار تثبيت آمن من GitHub/مجلد/ZIP مع عرض الفحص وتجاوز التحذير بعد تأكيد صريح، تفعيل/تعطيل، تحديث مع خيار التجاوز عند التعديل المحلي، الملفات والمراجع والنص الخام) |
| الوكلاء الفرعيون: تفويض متوازٍ، جلسات فرعية معزولة ومخفية من السجل، حدود ومهل | ✅ |
| المجدول: مهام مرة واحدة أو كل فترة أو Cron، إيقاف مؤقت واستئناف، سجل تنفيذ، وإشعارات واجهة | ✅ |
| البوابة: FastAPI REST + WebSocket للبث وبطاقات الموافقة، محلية افتراضياً، ورمز حامل اختياري للشبكة المحلية | ✅ |
| الواجهة: محادثة، سجل، مسودات لكل محادثة، محادثات مثبتة، طابور رسائل محلي، مهام، مهارات (المثبتة والكتالوج، بحث وتصفية، تثبيت آمن مع الفحص، تفعيل/تعطيل وتحديث، الملفات والمراجع والنص الخام)، الربط، ذاكرة، نماذج، أدوات، إعدادات، وصحة النظام | ✅ |
| هيكل سطح المكتب: Tauri 2 مع مُثبّت Windows NSIS | ✅ |
| سطر الأوامر: `kai serve`، `kai chat`، `kai telegram`، `kai skills`، `kai doctor`، `kai models`، `kai version` | ✅ |
| جسر تلغرام الأصلي: long polling بلا webhook، قائمة سماح للمستخدمين/المحادثات، جلسة مستقلة لكل محادثة، وأوامر `/start` و`/help` و`/new`، وموافقات بأزرار Inline مربوطة بصاحب الطلب | ✅ (يحتاج توكن BotFather — [docs/TELEGRAM.md](docs/TELEGRAM.md)) |
| قسم «الربط والتكاملات» داخل التطبيق: مدخل «الربط» ولوحة `ConnectionsPanel` (بطاقة تلغرام: توكن مخفي لا يُعاد، قائمة سماح، اختبار `getMe` حقيقي، تشغيل/إيقاف، طلبات معلقة وزر «سماح»، قطع اتصال بتأكيد) وبطاقات القنوات القادمة «قريباً» | ✅ متوفر الآن (12 اختبار واجهة، وتحقّق حي على @Aerrzaeen_bot) — [docs/CONNECTIONS.md](docs/CONNECTIONS.md) |
| خادم قسم الربط: `packages/kai-channels` و`/api/connections` (حالة كاملة دون التوكن، حفظ/اختبار/سماح/قطع اتصال، وتشغيل تلقائي لجسر تلغرام داخل `kai serve` عند `enabled=true`) | ✅ متوفر الآن ([docs/CONNECTIONS.md](docs/CONNECTIONS.md)) |
| تطوير المهارات P0+P1: فئات ومراجع، 18 مهارة أصلية جديدة (المجموع 23)، فهرس في البرومبت، كتالوج ومثبّت آمن وقفل وفاحص وتعطيل عبر API وCLI؛ وأداتا `skills_list`/`skill_view` والموجّه الحتمي العربي/الإنجليزي (`skill_router`) وإعداد `skills_auto_route` (افتراضياً `true`) وأحداث `skill_loaded` و`skill_candidates` | ✅ متوفر الآن ([docs/SKILLS.md](docs/SKILLS.md)) |
| بوتات KAI (ملف تعريف وشخصية ونموذج ومهارات لكل بوت، وتعدد بوتات تلغرام) | ⏳ مخطَّط — لم يبدأ تنفيذه بعد ([docs/BOTS.md](docs/BOTS.md)) |
| الاختبارات: pytest وVitest وPlaywright E2E وGitHub Actions CI | ✅ 301 اختبار pytest ناجحاً + 2 مُتخطّيان بدون Ollama الحي · 58 Vitest · 9 E2E |
| قنوات Discord وWhatsApp وSlack وSignal والبريد الإلكتروني وSMS وMatrix وMicrosoft Teams | ⏳ قادمة، غير منفّذة — تظهر «قريباً» ولا تقبل أي تفعيل ([docs/CONNECTIONS.md](docs/CONNECTIONS.md)) |
| الذاكرة المتجهية، الصوت، وحزم لكل الأنظمة | ⏳ إصدارات لاحقة، انظر [ROADMAP.md](ROADMAP.md) |

## لقطات من التطبيق

| المحادثة | الإعدادات |
|:---:|:---:|
| ![محادثة كاي](docs/screenshots/01-chat-ar.png) | ![إعدادات كاي](docs/screenshots/02-settings-ar.png) |
| **المهارات: تبويبا المثبتة والكتالوج** | **المهام** |
| ![المهارات بتبويبي المثبتة والكتالوج](docs/screenshots/04-skills-ar.png) | ![المهام](docs/screenshots/05-tasks-ar.png) |
| **الذاكرة** | **الشاشة الرئيسية** |
| ![الذاكرة](docs/screenshots/06-memory-ar.png) | ![الشاشة الرئيسية](docs/screenshots/07-home-ar.png) |
| **الربط: بطاقة تلغرام تعمل + بطاقات «قريباً»** | **Connections: live Telegram card + coming-soon channels** |
| ![الربط بالعربية — بطاقة تلغرام تعمل وبطاقات القنوات القادمة](docs/screenshots/08-connections-ar.png) | ![الربط بالإنجليزية — بطاقة تلغرام تعمل وبطاقات القنوات القادمة](docs/screenshots/08-connections-en.png) |

لقطة «الربط» تعرض بطاقة تلغرام بحالة «يعمل» مع توكن محفوظ (شارة «التوكن محفوظ بأمان» وحقل فارغ عمداً)، وبطاقات القنوات الأخرى بوسم «قريباً» فقط. جميع اللقطات تُولَّد بأمان عبر `python scripts/capture_screenshots.py` على خادم تجريبي ببيانات وهمية (`kai_demo_bot`) ومن دون أي بيانات مستخدم حقيقية.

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
            -e packages/kai-channels -e packages/kai-api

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
| `kai chat [--model provider:model] [--session ID] [--no-agent] [--skill NAME]` | محادثة من الطرفية |
| `kai telegram [--allow-user ID] [--allow-chat ID] [--config PATH] [--poll-timeout N] [--approval-timeout N] [--once]` | تشغيل جسر تلغرام (long polling) |
| `kai skills list · show · catalog · install · update · enable · disable · uninstall` | إدارة المهارات والكتالوج والتثبيت الآمن (مثال: `kai skills install ./my-skill` أو `kai skills install owner/repo@commit --source github`، أضف `--json`) |
| `kai doctor [--json]` | فحص التثبيت وقاعدة البيانات وOllama وحالة إعداد تلغرام |
| `kai models [list \| active provider:model \| test provider]` | إدارة النماذج والمزودين |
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

**قسم «الربط والتكاملات» داخل التطبيق (الطريقة الثانية المتوفرة):** شغّل `kai serve --open` ثم افتح **الربط** من القائمة الجانبية. بطاقة تلغرام تعرض الحالة واسم البوت، وفيها توكن مخفي لا يُعاد أبداً (كتابة فقط)، وقائمة سماح (الفارغة تعني أن البوت لا يرد على أحد)، واختبار اتصال حقيقي (`getMe`)، ومفتاح تشغيل/إيقاف، وقسم «طلبات تحتاج سماحاً» مع زر **«سماح»** الذي يضيف المستخدم/المحادثة ويحذف الطلب، وقطع اتصال بتأكيد. عند `enabled=true` مع توكن محفوظ يبدأ الجسر ويتوقف تلقائياً داخل عملية `kai serve`. القنوات الأخرى (Discord وWhatsApp وSlack وSignal والبريد وSMS وMatrix وTeams) تظهر بطاقات «قريباً» فقط ولا تقبل التفعيل. لا تشغّل `kai telegram` بنفس التوكن مع الجسر داخل `kai serve` في آن واحد. التفاصيل والعقد الكامل: [docs/CONNECTIONS.md](docs/CONNECTIONS.md) · [docs/BOTS.md](docs/BOTS.md).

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

المكتبة المدمجة تضم **23 مهارة أصلية** (5 أساسية + 18 في 6 فئات)، والفهرس الخفيف يُحقن تلقائياً في رسالة النظام، وتُحمَّل تعليمات المهارة عند تفعيلها صراحة (`kai chat --skill NAME`) أو تلقائياً عبر الموجّه الحتمي (عربي/إنجليزي) عند تفعيل `skills_auto_route` (افتراضياً `true`)، مع إمكانية قراءة المهارات والمراجع عبر أداتي `skills_list` و`skill_view`. راجع [docs/SKILLS.md](docs/SKILLS.md).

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

نتيجة الاختبارات الحالية: **301 اختبار pytest ناجحاً + اختباران مُتخطّيان** (اختبارا Ollama الحيّان يُتخطيان تلقائياً دون `KAI_TEST_OLLAMA=1`)، **58 اختبار Vitest** (منها 12 للوحة الربط و16 للمهارات)، **9 اختبارات Playwright E2E**، وبناء الواجهة ناجح. لقطة إصدار v0.1.0 الأصلية في [PROJECT_STATUS.md](PROJECT_STATUS.md).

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
- الأسرار تُخفى من الرسائل المخزّنة وتُرفض في الذاكرة طويلة المدى.
- توكنات القنوات كتابة فقط: لا تُعاد من أي واجهة API ولا تُكتب في السجلات؛ قائمة السماح الفارغة في تلغرام تعني عدم الرد على أحد، والطلبات المعلقة لا تُمنح صلاحية حتى زر «سماح».
- البوابة تستمع على `127.0.0.1` افتراضياً؛ عيّن `KAI_TOKEN` لطلب رمز حامل عند الاستخدام عبر الشبكة المحلية.

أبلغ عن الثغرات بشكل خاص وفق [SECURITY.md](SECURITY.md).

## خارطة الطريق

**متوفر الآن (أُضيف بعد إصدار v0.1.0):** قسم «الربط والتكاملات» كاملاً في التطبيق والخادم (`packages/kai-channels` + `/api/connections`) مع تشغيل/إيقاف جسر تلغرام تلقائياً داخل `kai serve` والطلبات المعلقة وزر «سماح»؛ ومهارات P0 (الفئات والمراجع، الفهرس التلقائي، الكتالوج والمثبّت الآمن والقفل والفاحص والتعطيل، API وCLI، و18 مهارة أصلية ليصبح المجموع 23)؛ ومهارات P1 (أداتا `skills_list` و`skill_view` للوكيل، والموجّه الحتمي العربي/الإنجليزي `skill_router`، وإعداد `skills_auto_route` الافتراضي `true`، وحدثا `skill_loaded` و`skill_candidates`، والاختيار الصريح `--skill`/`skill_names` يتقدّم دائماً). التفاصيل: [docs/CONNECTIONS.md](docs/CONNECTIONS.md) · [docs/SKILLS.md](docs/SKILLS.md).

**مخطط:** بوتات KAI بملفات تعريف وشخصيات ومهارات لكل بوت وتعدد بوتات تلغرام ([docs/BOTS.md](docs/BOTS.md))؛ قنوات Discord وWhatsApp وSlack وSignal والبريد وSMS وMatrix وMicrosoft Teams (قادمة ولا تعمل الآن)؛ وفي `v0.2.0`: توجيه النماذج حسب نوع المهمة، مراجعة الذاكرة بأسباب مكتوبة وحدود رموز، مخططات مهام DAG وأهداف مستمرة، سجل أدلة قبل إعلان الإنجاز، عزل التنفيذ في حاويات، وتصدير المحادثات. التفاصيل في [ROADMAP.md](ROADMAP.md).

## المساهمة

المساهمات بالعربية والإنجليزية مرحّب بها. ابدأ من [CONTRIBUTING.md](CONTRIBUTING.md) و[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) و[GOVERNANCE.md](GOVERNANCE.md)، واختر مهمة من [ROADMAP.md](ROADMAP.md).

## الترخيص

رخصة [Apache 2.0](LICENSE) مع ملف [NOTICE](NOTICE). أصول العلامة وشخصية كاي مشتقة من الصورة الرسمية التي زوّد بها مالك المشروع.
