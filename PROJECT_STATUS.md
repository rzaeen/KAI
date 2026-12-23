# KAI — PROJECT STATUS

> آخر تحديث: 2026-12-23 (بتوقيت UTC) — مرحلة الإصدار **v0.1.0**
> المسار: `E:\KAI` على الهاردسك الخارجي `E:` (TOSHIBA، مساحة حرة ~980 GB).

## 1. المرحلة الحالية

**Release 0.1.0 — بوابة الإصدار (Tests & Build Gate) مكتملة محلياً.**

- البحث (Phase 1): ✅ Hermes Agent مستنسخ ومحلَّل + 5 وثائق بحث ومراجعة تراخيص.
- المعمارية (Phase 2): ✅ 9 حزم Python مستقلة + بوابة FastAPI + واجهة React + غلاف Tauri.
- Core MVP / Desktop UI / Skills & Memory / Agents & Scheduler / Testing (Phases 3–7): ✅.
- الإصدار v0.1.0 (Phase 8): ✅ وسوم Git + أرشيف مصدري (`releases/KAI-v0.1.0-source.zip`) + مُثبّت Windows من Tauri (`KAI_0.1.0_x64-setup.exe`).

## 2. خط الأساس للمستودعين المرجعيين وما أُسند للوكلاء

| المرجع | الرخصة | خط الأساس | الاستخدام | الحالة |
|---|---|---|---|---|
| `NousResearch/hermes-agent` | MIT | حلّلناه في `89c52017`؛ آخر HEAD في السجل `73cd2bec` (17 التزاماً جديداً) | دراسة معمارية فقط، لا نسخ كود/أصول/نصوص | ✅ محلَّل؛ تحديثات 17 التزاماً أُسندت من الإدارة إلى KAI-UI وKAI-Core |
| `rlaope/oh-my-hermes` | MIT | `b73bc07bdb4e62f025471477a0cdcb38642089c1` | مرجع مفاهيمي فقط لإصدار لاحق | 📖 يُدرس بعد إغلاق v0.1.0 (انظر `research/OH_MY_HERMES_STUDY.md` عند اكتماله) |

التفاصيل الكاملة في `research/UPSTREAM_BASELINES.json` و`research/UPSTREAM_UPDATES.md`.

**الإسناد الإداري (من Kai1):**

- **KAI-UI**: سلوك واجهة المحادثة أثناء انشغال الوكيل (الطوابير، المسودات، التثبيت) وفق تحديثات Hermes الجديدة + تحسينات التصميم والوصول.
- **KAI-Core**: سياسة مصادر المهارات غير الموثوقة، تصنيف أخطاء قواعد الجلسة محلياً، وأولوية CPU أقل لأوامر الوكيل.
- **Kai-agent- (هذا الوكيل)**: إكمال بناء Tauri وPlaywright وCI وملفات المجتمع، تقرير الحالة والإصدار، ثم دراسة oh-my-hermes وتوسعة خارطة الطريق.
- **القيد الإلزامي للجميع**: ممنوع نسخ أي كود أو أصول أو نصوص من المصدرين؛ يُفهم السلوك ثم يُكتب كود KAI خاص مع اختبارات.

## 3. الملفات المُنشأة (أبرزها)

- **الحزم (Python, Apache-2.0)**:
  - `packages/kai-core/` — `types.py`, `errors.py`, `protocols.py`, `permissions.py`, `budget.py`, `context.py`, `router.py`, `prompt.py`, `agent.py`, `tools.py`.
  - `packages/kai-models/` — `ollama.py`, `openai_compat.py`, `anthropic.py`, `factory.py`, `store.py`.
  - `packages/kai-memory/` — `store.py` (SQLite + FTS5 + فلترة الأسرار).
  - `packages/kai-tools/` — `registry.py` + `builtin/{file_manager, terminal, python_runner, git_local, web_search, http_request, system_info, browser}.py`.
  - `packages/kai-skills/` — `loader.py`, `registry.py`, `paths.py` + 5 مهارات في `kai_skills/builtin_skills/`.
  - `packages/kai-agents/` — `delegation.py` (`DelegationManager`, `DelegateTaskTool`).
  - `packages/kai-scheduler/` — `store.py`, `scheduler.py`.
  - `packages/kai-gateway/` — `app.py` (REST + WebSocket + static serving).
  - `packages/kai-api/` — `container.py`, `server.py`, `cli.py`, `__main__.py`.
  - لكل حزمة `pyproject.toml` مستقل.
- **الواجهة**: `apps/web/` — React 18 + TypeScript + Vite 6 + Tailwind 4، `src/App.tsx`, `i18n.tsx` (عربي/إنجليزي)، `components/{Sidebar,ChatView,Brand}.tsx`، `panels/{Tasks,Skills,Memory,Models,Tools,Settings}Panel.tsx`، `styles.css`، `public/brand/*`، اختبارات Vitest.
- **سطح المكتب**: `apps/desktop/` — Tauri 2: `src-tauri/{Cargo.toml,build.rs,src/main.rs,src/lib.rs,tauri.conf.json,capabilities/default.json,icons/*}`؛ مُثبّت NSIS مبني.
- **الهوية**: `assets/brand/` — `kai-character.png` (المرجع الرسمي)، مشتقات PNG/WebP والأيقونات؛ شعار هندسي SVG في `Brand.tsx`.
- **الأصول والوثائق**: `README.md`, `README.ar.md`, `LICENSE` (Apache-2.0), `NOTICE`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `GOVERNANCE.md`, `ROADMAP.md`, `CHANGELOG.md`, `docs/ARCHITECTURE.md`, `docs/DEVELOPMENT.md`, `docs/RELEASE_NOTES_v0.1.0.md`, `docs/screenshots/`.
- **البحث**: `research/{HERMES_ANALYSIS,ARCHITECTURE_COMPARISON,FEATURE_MATRIX,LICENSE_AND_DEPENDENCY_AUDIT,KAI_DESIGN_DECISIONS}.md`, `research/hermes-agent/` (مستنسخ، مستثنى من Git والإصدار).
- **الاختبارات**: `tests/unit/` (7 ملفات)، `tests/integration/` (Gateway + Ollama حي)، `tests/security/`، `tests/e2e/` (Playwright)، `tests/conftest.py`، `pytest.ini`، `pyproject.toml`.
- **السكربتات**: `scripts/{install.ps1,install.sh,dev.ps1,dev.sh,package_release.py}`.
- **الأمثلة والإعدادات**: `examples/{skills/daily-brief/SKILL.md,tools/custom_tool.py,scheduled_task.md}`, `configs/{kai.env.example,settings.example.json}`.
- **CI/المجتمع**: `.github/workflows/{ci.yml,release.yml}`, `.github/ISSUE_TEMPLATE/*`, `.github/PULL_REQUEST_TEMPLATE.md`, `.gitignore`.

## 4. الوظائف المكتملة

- **محرك الوكيل**: حلقة ReAct غير متزامنة مع بث، Tool Calling، إلغاء، مهل، حدود (`max_steps`, `max_seconds`, `max_tool_calls`, `max_tokens`)، تتبع استخدام الرموز، ملخص سياق، حفظ الجلسة.
- **النماذج**: Ollama (اكتشاف/بث/أدوات)، OpenAI-compatible (OpenAI/OpenRouter/مخصص)، Anthropic (بث + tool_use)، اختبار اتصال، تبديل النموذج النشط، حفظ المفاتيح في مجلد بيانات المستخدم وقناعتها في كل الردود.
- **الأدوات**: 9 أدوات مسجلة (`file_manager`, `terminal`, `python_runner`, `git`, `web_search`, `http_request`, `system_info`, `browser` عبر Playwright، `delegate_task`).
- **الصلاحيات**: قراءة تلقائية، كتابة/تشغيل بموافقة، خطيرة بموافقة صريحة دائماً، رفض صلب للأوامر المدمّرة، سجن مجلد العمل، تنظيف متغيرات البيئة الحساسة، تدقيق داخلي.
- **الذاكرة**: SQLite + FTS5 (جلسات، رسائل، ذكريات، ملخصات)، بحث عربي/إنجليزي مع OR fallback، تنقيح/رفض الأسرار.
- **المهارات**: 5 مهارات مدمجة، إنشاء/حذف/تحقق، تضييق الأدوات فقط.
- **الوكلاء الفرعيون**: تفويض متوازٍ بحدود (3 متوازٍ، 6 مهام، 120 ثانية) وجلسات فرعية معزولة.
- **المجدول**: مهام once/interval/cron، إيقاف/استئناف/تنفيذ فوري/حذف، سجل تنفيذ، إشعارات WebSocket.
- **CLI**: `kai serve/chat/doctor/models/version`.
- **الواجهة**: محادثة بث، عرض الأدوات، بطاقات موافقة داخل المحادثة، إعادة محاولة/إيقاف/نسخ/إرفاق، سجل جلسات، لوحات المهام/المهارات/الذاكرة/النماذج/الأدوات/الإعدادات/صحة النظام، تبديل اللغة (ar/en) والمظهر (داكن/فاتح) دون إعادة تشغيل.
- **سطح المكتب**: بناء مُثبّت Tauri NSIS بنجاح؛ التطبيق `kai-desktop.exe` يقلع ويبقى عاملاً ويتصل بالمحرك المحلي (تحقق عملية + فحص `/api/health` على المنفذ 8765).

## 5. الوظائف غير المكتملة (لإصدارات لاحقة)

- توجيه النماذج حسب فئة المهمة، مراجعة الذاكرة بسبب مكتوب وحدود توكن، Agents/DAG/Persistent، وأسلوب Evidence قبل إعلان الإنجاز → خطة v0.2 بعد دراسة oh-my-hermes.
- عزل تنفيذ عبر حاويات (Docker/بعيد) — حالياً عزل على مستوى العملية فقط.
- ذاكرة دلالية (Vector DB) — مؤجلة حتى تثبت الحاجة.
- تكاملات المراسلة (Telegram/Discord...) والصوت.
- مُثبّتات Linux/macOS وتوقيع الحزم.
- `pip-audit` / `npm audit`: لم يُشغّلا بعد؛ مطلوبان في قائمة فحص الإصدار.

## 6. نتائج الاختبارات الحقيقية (آخر تشغيل محلي — 2026-12-23)

| المجموعة | الأمر | النتيجة | الزمن |
|---|---|---|---|
| Python: وحدة + تكامل + أمان (مع Ollama الحي) | `KAI_TEST_OLLAMA=1 KAI_TEST_MODEL=qwen2.5:3b python -m pytest tests/unit tests/integration tests/security` | **91 passed** (89 محلياً بدون شبكة + اختبارا Ollama حيان) | 14.34 ث |
| Python بدون اختبارات Ollama الحي | `python -m pytest tests/unit tests/integration tests/security` | **89 passed, 2 skipped** | 11.55 ث |
| واجهة Vitest | `cd apps/web && npx vitest run` | **15 passed** (4 ملفات) | ~3 ث |
| متصفح E2E (Playwright Chromium) | `python -m pytest tests/e2e -m e2e` | **9 passed** | 29.22 ث |
| بناء الواجهة | `cd apps/web && npm run build` | ✅ نجاح (تحذير حجم حزمة 593 KB فقط) | 2.58 ث |
| فحص TypeScript | `cd apps/web && npx tsc -b` | ✅ بلا أخطاء | — |
| بناء Tauri NSIS | `cd apps/desktop && npx tauri build --bundles nsis` | ✅ `KAI_0.1.0_x64-setup.exe` (3.33 MiB) | ~6 د |
| تحقق حي في المتصفح مع Ollama | يدوي عبر متصفح OpenBot: محادثة عربية، قراءة ملف، كتابة بموافقة، رفض، تبديل اللغة | ✅ | — |

**ملاحظات على الاختبارات:**
- 7 اختبارات وحدة/تكامل/أمان في `tests/unit/test_agent_loop.py` واستُخدم أثناء التطوير كشف أخطاء حقيقية أُصلحت (انظر §7).
- اختبارات Playwright تستخدم بوابة KAI حقيقية في عملية داخلية مع مزود نموذج حتمي (`DynamicProvider`) وتُشغّل الواجهة المبنية `apps/web/dist`.

## 7. الأخطاء المكتشفة والمُصلحة (لا أخطاء مفتوحة حالياً)

| # | الخطأ | السبب الجذري | الإصلاح | التحقق |
|---|---|---|---|---|
| 1 | `file_manager` write يفشل عند تمرير مجلد في `path` واسم ملف في `destination` | تجاهل `destination` في write/append وفتح المجلد كملف | قبول `destination` عند كون `path` مجلداً/منتهياً بشرطة، ورسالة واضحة توجه النموذج | اختبار `test_file_manager_write_to_folder_with_destination` + جلسة حية |
| 2 | تبديل اللغة في الإعدادات يرتد للعربية ويُعيد تحميل الجلسة | `setLang` في مزوّد i18n كان جديد الهوية كل render → `bootstrap` في App يُعاد تنفيذه | تثبيت `setLang` بـ `useCallback` | اختبار E2E `test_language_switch_ar_en_without_reload` + Vitest |
| 3 | الذكريات لا تُسترجع لأسئلة طبيعية متعددة الكلمات | استعلام FTS5 كان AND صارماً | OR fallback ثم LIKE fallback | `test_relevant_memories_injected_into_system_prompt` |
| 4 | كشف `token: xxxxx` في الذاكرة | نمط الأسرار لم يشمل كلمة token المجردة | توسيع النمط | `test_update_refuses_secret_and_summaries` |
| 5 | فشل اختبارات E2E (تعليق عند «يفكر…») | تجهيزة الاختبار لم تضبط `settings.active_model` فاختار التشغيل نموذج Ollama ضخماً | ضبط الإعداد النشط في `tests/e2e/conftest.py` | 9 اختبارات E2E ناجحة |
| 6 | اختبار `test_tool_call_roundtrip` يفشل | مساعد الاختبار كان يحذف `workspace` من kwargs قبل تمريره للـ AgentLoop | قراءة workspace مرة واحدة | pytest أخضر |

## 8. الأخطاء المفتوحة / القيود المعروفة

- **لا أخطاء وظيفية معروفة** في المسارات المختبَرة.
- قيود موثقة (ليست أخطاء): أداة `browser` تحتاج `pip install playwright && playwright install chromium`؛ `ram` في `/api/system` تظهر `—` دون `psutil` (اختياري غير مضاف)؛ المجدول يعمل فقط أثناء تشغيل عملية KAI؛ سطح المكتب يتطلب تشغيل `kai serve`؛ لا حسابات متعددة في البوابة؛ عزل التنفيذ على مستوى العملية فقط.
- اختبارات CI لم تُشغَّل على GitHub بعد (لا يوجد `gh` ولا مستودع بعيد بعد)؛ مُوثَّق في `.github/workflows/`.

## 9. القرارات التقنية

انظر `docs/ARCHITECTURE.md` §13 و`research/KAI_DESIGN_DECISIONS.md` (18 قراراً): `httpx` بدلاً من SDKs المزودين، `sqlite3` القياسي بدلاً من ORM، WebSocket للبث والموافقات، فشل مغلق (fail-closed) في المسارات بلا موافِق، حدود داخل الحلقة نفسها، اختبارات بلا شبكة عبر `MockTransport`/`ScriptedProvider`، ولا نسخ من Hermes.

## 10. الخطوة التالية

1. دراسة `rlaope/oh-my-hermes` (MIT) كمصدر مفاهيمي فقط بعد إغلاق v0.1.0 وتحديث `ROADMAP.md` بميزات v0.2 المطلوبة (توجيه النماذج حسب فئة المهمة، مراجعة الذاكرة بسبب مكتوب وحدود توكن، Agents/DAG/Persistent، Evidence قبل الإعلان).
2. دمج التزامات KAI-UI وKAI-Core الجارية (تحديثات Hermes الـ17) بعد مراجعة وتشغيل الاختبارات كاملة قبل أي وسم إضافي.
3. إعداد `gh auth login` ثم دفع المستودع ووسم `v0.1.0` على GitHub (الخطوة الوحيدة المطلوبة من المستخدم).
