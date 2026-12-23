# KAI · كاي

**إطار عمل مفتوح المصدر وقابل للتوسعة لوكلاء الذكاء الاصطناعي، عربي أولاً.**

*Built by Arabs. For a Smarter Future.*

[English](README.md) · [المعمارية](docs/ARCHITECTURE.md) · [المساهمة](CONTRIBUTING.md) · [الأمان](SECURITY.md) · [خارطة الطريق](ROADMAP.md)

![واجهة محادثة كاي](docs/screenshots/01-chat-ar.png)

يشغّل كاي حلقة وكيل حقيقية فوق النماذج المحلية (Ollama) أو السحابية (OpenAI وOpenRouter وAnthropic وأي نقطة نهاية متوافقة مع OpenAI). يستخدم أدوات مع بوابات صلاحيات صريحة، ويتذكر المحادثات في SQLite مع بحث FTS5 عربي وإنجليزي، ويحمّل مهارات موثّقة، ويفوّض المهام لوكلاء فرعيين، ويجدول مهام متكررة، ويأتي بواجهة سطح مكتب ثنائية اللغة (عربية RTL / إنجليزية LTR).

> كاي تنفيذ مستقل. يدرس معمارية Hermes Agent كأفكار فقط؛ لم يُنسخ أي كود أو أصول أو واجهة من Hermes. انظر [research/](research/).

## ما يعمل فعلياً في الإصدار 0.1.0

| المجال | الحالة |
|---|---|
| حلقة الوكيل: بث الردود، استدعاء الأدوات، الإلغاء، إعادة المحاولة، المهل الزمنية، وحدود صارمة (خطوات / وقت / استدعاءات / رموز) | ✅ منفّذ ومختبَر |
| مزودو النماذج: Ollama المحلي، OpenAI، OpenRouter، Anthropic، ونقاط نهاية مخصصة متوافقة مع OpenAI مع اختبار اتصال وحفظ آمن للمفاتيح خارج المستودع | ✅ |
| الأدوات: `file_manager`، `terminal`، `python_runner`، `git`، `web_search`، `http_request`، `system_info`، `browser` (Playwright)، `delegate_task` | ✅ (أداة المتصفح تحتاج تثبيت Playwright الاختياري) |
| صلاحيات: القراءة تلقائية، الكتابة والتشغيل بموافقة، العمليات الخطرة بموافقة صريحة، قائمة منع صارمة للأوامر المدمّرة، وسجن مجلد العمل | ✅ |
| الذاكرة: المحادثات، الحقائق والتفضيلات، ملخصات الجلسات، بحث عربي/إنجليزي، إخفاء الأسرار ورفض تخزينها | ✅ |
| المهارات: ملف `SKILL.md` مع بيانات YAML، تحقق، إصدارات، 5 مهارات مدمجة، وإنشاء مهارات المستخدم؛ المهارة تستطيع تضييق الأدوات فقط لا توسيعها | ✅ |
| الوكلاء الفرعيون: تفويض متوازٍ، جلسات فرعية معزولة، حدود ومهل | ✅ |
| المجدول: مهام مرة واحدة / كل فترة / Cron، إيقاف مؤقت واستئناف، سجل تنفيذ، وإشعارات في الواجهة | ✅ |
| البوابة: FastAPI REST + WebSocket للبث وبطاقات الموافقة، محلية افتراضياً، ورمز اختياري للشبكة المحلية | ✅ |
| واجهة سطح المكتب: React + TypeScript + Vite + Tailwind، دعم RTL/LTR، داكن/فاتح، محادثة، سجل، مهام، مهارات، ذاكرة، نماذج، أدوات، إعدادات، صحة النظام | ✅ |
| هيكل سطح المكتب: Tauri 2 (`apps/desktop`) | ✅ (انظر [سطح المكتب](#سطح-المكتب-tauri)) |
| سطر الأوامر: `kai serve`، `kai chat`، `kai doctor`، `kai models`، `kai version` | ✅ |
| الاختبارات: pytest (وحدة، تكامل، أمان)، Vitest، Playwright، وGitHub Actions | ✅ |
| بوتات المراسلة، ذاكرة متجهية، الصوت، حزم لكل الأنظمة | ⏳ إصدارات لاحقة (انظر [ROADMAP.md](ROADMAP.md)) |

## البدء السريع

المتطلبات: **Python 3.11+**، **Node.js 20+** (لبناء الواجهة فقط)، **Ollama** (اختياري للنماذج المحلية).

```bash
git clone <رابط-النسخة> KAI
cd KAI

# 1) بيئة بايثون
python -m venv .venv
# ويندوز: .venv\Scripts\activate     لينكس/ماك: source .venv/bin/activate
pip install -e packages/kai-core -e packages/kai-models -e packages/kai-memory \
            -e packages/kai-tools -e packages/kai-skills -e packages/kai-agents \
            -e packages/kai-scheduler -e packages/kai-gateway -e packages/kai-api

# 2) الواجهة (تُقدَّم من البوابة بعد البناء)
cd apps/web && npm install && npm run build && cd ../..

# 3) التشغيل
kai serve --open            # http://127.0.0.1:8765
```

أو استخدم سكربتات التثبيت:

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
ollama pull qwen2.5:3b
ollama serve
kai models list
kai models active ollama:qwen2.5:3b
kai chat
```

لا يحتاج كاي إلى أي مفتاح API للعمل مع Ollama، وإذا لم تختر نموذجاً يختار أول نموذج محلي متاح عند التشغيل.

### المزودون السحابيون

من الواجهة: **النماذج ← إضافة مزود**، أو عدّل `providers.json` في مجلد البيانات:

- **OpenAI**: `https://api.openai.com/v1`
- **OpenRouter**: `https://openrouter.ai/api/v1`
- **Anthropic**: `https://api.anthropic.com`
- **مخصص**: أي نقطة نهاية متوافقة مع OpenAI (الخوادم المحلية مثل vLLM أو LM Studio لا تحتاج مفتاحاً)

تُحفظ المفاتيح فقط في مجلد بيانات كاي (`%APPDATA%\KAI` في ويندوز أو `~/.kai` في غيره)، ولا تُكتب في المستودع أبداً، وتُخفيها كل واجهات API.

## سطر الأوامر

```text
kai serve [--host 127.0.0.1] [--port 8765] [--open]
kai chat [--model provider:model] [--session ID] [--no-agent] [--skill NAME]
kai doctor [--json]
kai models [list | active provider:model | test provider]
kai version
```

خيارات عامة: `--data-dir PATH`، `--workspace PATH`.

## هيكل المشروع

```text
KAI/
├── apps/
│   ├── web/               # واجهة React + TypeScript + Vite + Tailwind
│   └── desktop/           # غلاف Tauri 2 للواجهة
├── packages/
│   ├── kai-core/          # حلقة الوكيل، الصلاحيات، السياق، موجه النماذج
│   ├── kai-models/        # مزودو Ollama وOpenAI المتوافق وAnthropic + مخزن الإعدادات
│   ├── kai-memory/        # ذاكرة SQLite + FTS5 مع حماية الأسرار
│   ├── kai-tools/         # سجل الأدوات و8 أدوات مدمجة
│   ├── kai-skills/        # سجل SKILL.md والتحقق و5 مهارات مدمجة
│   ├── kai-agents/        # تفويض الوكلاء الفرعيين
│   ├── kai-scheduler/     # المهام المجدولة والمتكررة
│   ├── kai-gateway/       # بوابة FastAPI REST + WebSocket
│   └── kai-api/           # حاوية التطبيق + CLI
├── assets/brand/          # شخصية كاي الرسمية والأصول المشتقة
├── docs/                  # المعمارية، دليل التطوير، ملاحظات الإصدار
├── research/              # دراسة Hermes Agent وتدقيق الترخيص
├── tests/                 # وحدة / تكامل / أمان / e2e
├── scripts/               # التثبيت والإصدار
├── examples/              # مهارة وأداة ومهمة مجدولة نموذجية
├── configs/               # أمثلة إعدادات
└── .github/               # CI والإصدار والقوالب
```

## الاختبارات

```bash
# بايثون: 130 اختباراً (وحدة، تكامل مع FastAPI TestClient حقيقي، أمان)
pip install pytest pytest-asyncio
python -m pytest

# اختبار Ollama الحي (اختياري)
KAI_TEST_OLLAMA=1 KAI_TEST_MODEL=qwen2.5:3b python -m pytest tests/integration/test_ollama_live.py

# اختبارات الواجهة (Vitest)
cd apps/web && npm test

# اختبارات المتصفح الشاملة (Playwright)
pip install playwright && python -m playwright install chromium
python -m pytest tests/e2e -m e2e
```

نتائج آخر تشغيل محلي مسجلة في [PROJECT_STATUS.md](PROJECT_STATUS.md) (بوابة v0.1.0 النهائية: 132 اختبار pytest ناجحاً منها اختبارا Ollama حيّان، و30 اختبار Vitest، و9 اختبارات Playwright E2E، وبناء مُثبّت Tauri NSIS).

## سطح المكتب (Tauri)

```bash
kai serve                 # 1) شغّل المحرك

cd apps/desktop           # 2) ابنِ غلاف سطح المكتب (يتطلب Rust وWebView2 في ويندوز)
npm install
npm run build             # المُثبّت في src-tauri/target/release/bundle/
```

يحمّل غلاف سطح المكتب نفس الواجهة ويتصل بمحرك كاي على `http://127.0.0.1:8765`. للتطوير: `npm run dev`.

## المعمارية باختصار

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
```

اقرأ التصميم الكامل والقرارات التقنية في [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## أبرز جوانب الأمان

- الأدوات الحساسة لا تعمل دون موافقة صريحة، وبطاقة الموافقة تعرض الأداة والمعاملات بدقة.
- أنماط الأوامر المدمّرة (`rm -rf /`، `mkfs`، `dd ... of=/dev/...`، `shutdown`، `format`، حذف مفاتيح التسجيل...) مرفوضة صلبة حتى لو وافق المستخدم.
- عمليات الملفات محصورة في مجلد العمل والمجلدات المسموح بها.
- أدوات الطرفية وبايثون تعمل ببيئة منظّفة من المفاتيح والرموز، وبمهلة زمنية، وداخل مجلد العمل فقط.
- محتوى الويب والملفات يُعامل كبيانات غير موثوقة في توجيه النظام.
- الأسرار تُخفى من الرسائل المخزّنة وتُرفض في الذاكرة طويلة المدى.
- البوابة تستمع على `127.0.0.1` افتراضياً؛ عيّن `KAI_TOKEN` لطلب رمز حامل عند الاستخدام عبر الشبكة المحلية.

أبلغ عن الثغرات بشكل خاص وفق [SECURITY.md](SECURITY.md).

## المساهمة

المساهمات بالعربية والإنجليزية مرحّب بها. ابدأ من [CONTRIBUTING.md](CONTRIBUTING.md) و[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) و[ROADMAP.md](ROADMAP.md).

## الترخيص

رخصة Apache 2.0 — انظر [LICENSE](LICENSE). أصول العلامة مشتقة من صورة شخصية كاي الرسمية التي زوّدنا بها مالك المشروع.
