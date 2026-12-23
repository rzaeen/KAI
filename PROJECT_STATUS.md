# KAI — PROJECT STATUS

> آخر تحديث: 2026-12-23 (UTC) — بعد دمج جولتي تقوية الباكإند وتحسين الواجهة وإغلاق بوابة الإصدار **v0.1.0**.
> المسار: `E:\KAI` على الهاردسك الخارجي `E:` (TOSHIBA، مساحة حرة ~975 GB).
> وسم الإصدار: `v0.1.0` (انظر `git log -1 v0.1.0` لمعرّف الالتزام النهائي). الالتزام الأول للبوابة: `4dcbe65`.

## 1. المرحلة الحالية

**Release 0.1.0 — مكتمل ومُختبَر محلياً.** لم يُدفع بعد إلى GitHub (يتطلب مصادقة `gh` من المستخدم).

- Research (Hermes Agent): ✅ مستنسخ ومحلَّل + 5 وثائق + تدقيق تراخيص.
- Research (oh-my-hermes): ✅ دراسة مفاهيمية في `research/OH_MY_HERMES_STUDY.md`، بلا نسخ.
- Architecture + Core MVP + Desktop UI + Skills/Memory + Agents/Scheduler + Hardening + Testing: ✅.
- Release v0.1.0: ✅ وسم Git + أرشيف مصدري `releases/KAI-v0.1.0-source.zip` + مُثبّت Windows `KAI_0.1.0_x64-setup.exe` من Tauri.

## 2. خط الأساس للمستودعين المرجعيين وما أُسند للوكلاء

| المرجع | الرخصة | خط الأساس | الاستخدام | الحالة |
|---|---|---|---|---|
| `NousResearch/hermes-agent` | MIT | حلّلناه عند `89c52017`؛ آخر HEAD في السجل `73cd2bec` (17 التزاماً جديداً) | دراسة معمارية فقط — لا نسخ كود/أصول/نصوص | ✅ 17 التزاماً صُنِّفت؛ المكافئ المناسب لـKAI نُفِّذ في `kai-core` و`kai-skills` و`kai-tools` |
| `rlaope/oh-my-hermes` | MIT (الشعارات والتميمة مستثناة من الترخيص) | `b73bc07bdb4e62f025471477a0cdcb38642089c1` | مرجع مفاهيمي فقط لإصدار لاحق | ✅ دُرس (`research/OH_MY_HERMES_STUDY.md`) وأُضيفت ميزاته إلى خطة v0.2 |

التفاصيل: `research/UPSTREAM_BASELINES.json` و`research/UPSTREAM_UPDATES.md` (إدارة Kai1).

**الإسناد:**

- **KAI-UI**: تحسين واجهة `apps/web/src` (هوية، تباين AA، محادثة: مسودات/تثبيت/طابور رسائل محلي، حالات تحميل/فراغ/خطأ، نوافذ وصولية، اختصارات، تبديل لغة فوري) — ✅ أُنجز.
- **KAI-Core**: تقوية `packages/kai-*` (23 إصلاحاً أمنياً ووظيفياً + مكافئات تحديثات Hermes) — ✅ أُنجز. التقرير: `research/KAI_CORE_REVIEW.md` والتوثيق: `docs/BACKEND_HARDENING.md`.
- **Kai-agent- (هذا الوكيل)**: البحث، الهوية، المحرك الأولي وواجهته، Tauri، Playwright، CI، ملفات المجتمع، الإصدار، دراسة oh-my-hermes وتقارير الحالة.
- **القيد المُلزم للجميع**: ممنوع نسخ أي كود أو أصول أو نصوص من المصدرين؛ يُفهم السلوك ثم يُكتب كود KAI مستقل مع اختبارات — تم الالتزام به.

## 3. الملفات المُنشأة (أبرزها)

- **الحزم (Python, Apache-2.0)**:
  - `packages/kai-core/` — `types.py`, `errors.py`, `error_policy.py`, `protocols.py`, `permissions.py`, `budget.py`, `context.py`, `router.py`, `prompt.py`, `agent.py`, `tools.py`.
  - `packages/kai-models/` — `ollama.py`, `openai_compat.py`, `anthropic.py`, `factory.py`, `store.py`.
  - `packages/kai-memory/` — `store.py` (SQLite + FTS5 + هجرة `source` + تنقية الأسرار).
  - `packages/kai-tools/` — `registry.py` (+ `without()`) و`builtin/{file_manager, terminal, python_runner, git_local, web_search, http_request, system_info, browser}.py`.
  - `packages/kai-skills/` — `loader.py`, `registry.py`, `sources.py`, `paths.py` + 5 مهارات في `kai_skills/builtin_skills/`.
  - `packages/kai-agents/` — `delegation.py`.
  - `packages/kai-scheduler/` — `store.py` (claim ذرّي), `scheduler.py`.
  - `packages/kai-gateway/` — `app.py` (REST + WebSocket + فحص Origin + static).
  - `packages/kai-api/` — `container.py`, `server.py`, `cli.py`, `__main__.py`.
- **الواجهة**: `apps/web/` — React 18 + TypeScript + Vite 6 + Tailwind 4؛ `src/{App.tsx,i18n.tsx,styles.css,tokens.css,types.ts}`, `src/lib/{convert,clipboard,chatStore}.ts`, `src/components/{Sidebar,ChatView,Brand,ui}.tsx`, `src/panels/{Tasks,Skills,Memory,Models,Tools,Settings}Panel.tsx`, `public/brand/*`, واختبارات Vitest في `src/test/`.
- **سطح المكتب**: `apps/desktop/` — Tauri 2: `src-tauri/{Cargo.toml,build.rs,src/main.rs,src/lib.rs,tauri.conf.json,capabilities/default.json,icons/*}` + `package.json`.
- **الهوية**: `assets/brand/{kai-character.png,kai-character.webp,kai-avatar*.png,kai-icon-*.png,kai-og-1024.png,design-tokens.css}`؛ شعار هندسي SVG في `Brand.tsx`.
- **التوثيق**: `README.md`, `README.ar.md`, `LICENSE` (Apache-2.0), `NOTICE`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `GOVERNANCE.md`, `ROADMAP.md`, `CHANGELOG.md`, `docs/{ARCHITECTURE.md,BACKEND_HARDENING.md,DEVELOPMENT.md,UI_UX_SPEC.md,RELEASE_NOTES_v0.1.0.md,screenshots/}`.
- **البحث**: `research/{HERMES_ANALYSIS,ARCHITECTURE_COMPARISON,FEATURE_MATRIX,LICENSE_AND_DEPENDENCY_AUDIT,KAI_DESIGN_DECISIONS,OH_MY_HERMES_STUDY,KAI_CORE_REVIEW}.md`, `research/HERMES` clone (مستثنى من Git/الأرشيف)، وملفات خط الأساس من الإدارة.
- **الاختبارات**: `tests/unit/` (8 ملفات)، `tests/integration/` (Gateway + Ollama حي)، `tests/security/` (ملفان)، `tests/e2e/` (Playwright)، `tests/conftest.py`, `pytest.ini`, `pyproject.toml`.
- **السكربتات والأمثلة**: `scripts/{install.ps1,install.sh,dev.ps1,dev.sh,package_release.py}`, `examples/`, `configs/`, `.github/`.

## 4. الوظائف المكتملة

- **المحرك**: حلقة ReAct غير متزامنة مع بث، Tool Calling، إلغاء فوري أثناء الانتظار/البث، إعادة محاولة للأخطاء العابرة فقط، مهل صارمة أثناء البث والأدوات، حدود (خطوات/وقت/استدعاءات/رموز)، إدارة سياق بلا رسائل `tool` يتيمة، استخدام رموز.
- **النماذج**: Ollama (اكتشاف/بث/أدوات + `extra.num_ctx`)، OpenAI-compatible (OpenAI/OpenRouter/مخصص + إعادة محاولة بلا `stream_options`)، Anthropic (بث + tool_use)، اختبار اتصال، تبديل نشط، حفظ المفاتيح في مجلد المستخدم وقناعتها (آخر 4 أحرف فقط).
- **الأدوات (9)**: `file_manager`, `terminal`, `python_runner`, `git`, `web_search`, `http_request`, `system_info`, `browser`, `delegate_task`.
- **الصلاحيات والأمان**: قراءة تلقائية؛ كتابة/تنفيذ بموافقة؛ خطير بموافقة صريحة دائماً؛ قائمة منع صلبة موسّعة؛ سجن مساحة العمل + `allowed_roots` فعّال؛ منع حذف/نقل جذر المساحة؛ تنظيف بيئة العمليات؛ قتل شجرة العمليات عند المهلة؛ فحص Origin لـWebSocket (4403)؛ مقارنة توكن ثابتة الزمن؛ تنقية وسائط tool_calls قبل التخزين؛ رفض الأسرار في الذاكرة؛ سياسة مصادر المهارات.
- **الذاكرة**: SQLite + FTS5، بحث عربي/إنجليزي مع OR/LIKE fallback مهرّب، جلسات الوكلاء الفرعيين `source=subagent` مخفية عن السجل/البحث مع ترحيل تلقائي.
- **المهارات**: 5 مدمجة، إنشاء/حذف/تحقق، تضييق الأدوات فقط، منع انتحال أسماء المدمجة، تحييد حقن frontmatter.
- **الوكلاء الفرعيون**: تفويض متوازٍ بحدود، بلا تفويض متداخل، جلسات معزولة.
- **المجدول**: once/interval/cron، claim ذرّي (at-most-once)، 409 لـrun-now المتزامن، إيقاف/استئناف/حذف، سجل وإشعارات.
- **CLI**: `kai serve/chat/doctor/models/version`.
- **الواجهة**: محادثة بث مع مؤشر كتابة وأدوات وبطاقات موافقة وإيقاف/إعادة/نسخ/نسخ كود/إرفاق، مسودات لكل محادثة، محادثات مثبتة، طابور رسائل محلي يُرسل بعد انتهاء الرد ويتوقف عند Stop/الخطأ، لوحات كاملة بحالات تحميل/فراغ/خطأ، نوافذ وصولية، اختصارات، تبديل لغة (ar/en) ومظهر (داكن/فاتح) فوري، شريط إعادة اتصال.
- **سطح المكتب**: مُثبّت Tauri NSIS مبني من الواجهة النهائية؛ `kai-desktop.exe` يقلع ويبقى عاملاً.

## 5. الوظائف غير المكتملة (إصدارات لاحقة — خطة v0.2 في ROADMAP.md)

- توجيه النماذج حسب فئة المهمة (TaskRouter + سلاسل نماذج لكل فئة + fall-through مرئي).
- مراجعة الذاكرة بسبب مكتوب (`admitted/refused/deferred`) + حدود توكن للاسترجاع + شرح «لماذا لم تُستدعَ؟».
- Agents/DAG/Persistent: رسم مهام متحقَّق من الدورات والتعارضات، تنفيذ بترتيب الاعتماد، عقد تحقق، أهداف مستمرة بجولات وتغيير أسلوب موثّق.
- Evidence قبل الإعلان: `EvidenceLedger` وحالات `answered/reported_done/verified` وشارة في الواجهة.
- عزل تنفيذ عبر حاويات؛ ذاكرة دلالية؛ مراسلة/صوت؛ مثبتات Linux/macOS؛ MCP.
- `pip-audit`/`npm audit`: لم تُشغَّل بعد (بند في قائمة فحص الإصدار).

## 6. نتائج الاختبارات الحقيقية (آخر تشغيل — 2026-12-23، على الشجرة النهائية)

| المجموعة | الأمر | النتيجة | الزمن |
|---|---|---|---|
| Python: وحدة + تكامل + أمان (مع Ollama الحي) | `KAI_TEST_OLLAMA=1 KAI_TEST_MODEL=qwen2.5:3b python -m pytest tests/unit tests/integration tests/security` | **132 passed** | 15.72 ث |
| Python بدون اختبارات Ollama الحي | `python -m pytest tests/unit tests/integration tests/security` | **130 passed, 2 skipped** (تقرير KAI-Core المتطابق) | ~11–16 ث |
| واجهة Vitest | `cd apps/web && npx vitest run` | **30 passed** (6 ملفات) | ~3 ث |
| فحص TypeScript | `cd apps/web && npx tsc -b` | ✅ بلا أخطاء | — |
| بناء الواجهة | `cd apps/web && npm run build` | ✅ نجاح (تحذير حجم الحزمة >500KB فقط) | 2.46 ث |
| متصفح E2E (Playwright Chromium) | `python -m pytest tests/e2e -m e2e` | **9 passed** | 28.53 ث |
| بناء Tauri NSIS | `cd apps/desktop && npx tauri build --bundles nsis` | ✅ `KAI_0.1.0_x64-setup.exe` (3.35 MiB) | ~6 د (يبقى البناء التزايدي بعد تعديل الواجهة) |
| تحقق حي بالمتصفح مع Ollama | محادثة عربية، قراءة/كتابة بموافقة، رفض، تبديل لغة/مظهر | ✅ | — |

**الإجمالي:** 132 اختبار pytest ناجحاً (منها اختباران حيّان لـOllama) + 9 اختبارات E2E = 141 اختبار بايثون، و30 اختبار واجهة — بلا أي فشل.

**إصلاحات GHI التي تمت أثناء التطوير (32+ إصلاحاً):**
- 6 إصلاحات كشفها Kai-agent- (تفاصيلها في §7).
- 23 إصلاحاً/تقوية في مراجعة KAI-Core (41 اختباراً جديداً: 33 وحدة + 8 أمان) — القائمة الكاملة بالأدلة في `research/KAI_CORE_REVIEW.md` §2، وتشمل: CSWSH، تمديد قائمة المنع الصلبة، منع حذف جذر المساحة، تنقية أسرار وسائط tool_calls، حدود memory/upload، قتل شجرة العمليات، `allowed_roots`، منع تفويض متداخل، `source` للجلسات الفرعية، claim ذرّي للجدولة، `num_ctx`، إخفاء key_hint.
- تحسينات واجهة KAI-UI (30 اختباراً إجمالاً بعد إضافة 14) — ملخصها في §4/§11 و`docs/UI_UX_SPEC.md`.

## 7. الأخطاء التي كشفها Kai-agent- وأُصلحت

| # | الخطأ | السبب الجذري | الإصلاح | التحقق |
|---|---|---|---|---|
| 1 | `file_manager` write يفشل عند تمرير مجلد في `path` | تجاهل `destination` في write/append | قبول `destination` عند كون `path` مجلداً + رسالة توجيه | اختبار + جلسة حية |
| 2 | تبديل اللغة يرتد ويُعيد تحميل الجلسة | `setLang` جديد الهوية → `bootstrap` يُعاد تنفيذه | تثبيت `setLang` بـ`useCallback` | E2E لغة + Vitest |
| 3 | الذكريات لا تُسترجع لسؤال طبيعي | FTS5 AND صارم | OR ثم LIKE fallback | اختبار الذاكرة |
| 4 | `token: …` يمر للذاكرة | نمط الأسرار لا يشمل token المجردة | توسيع النمط | اختبار الأسرار |
| 5 | E2E يعلق عند «يفكر…» | تجهيزة الاختبار لم تضبط الإعداد النشط فاستُخدم نموذج Ollama كبير | ضبط `settings.active_model` في conftest | 9 E2E ناجحة |
| 6 | `test_tool_call_roundtrip` يفشل | مساعد الاختبار يحذف workspace من kwargs | قراءة workspace مرة واحدة | pytest |

## 8. الأخطاء/الملاحظات المفتوحة (غير مانعة، موثقة من مراجعة KAI-Core §4)

1. `BrowserTool` يستخدم صفحة متصفح عالمية واحدة لكل الجلسات (جلستان متزامنتان تتشاركانها) → فصل لكل `session_id` مخطط في v0.2.
2. `HttpRequestTool` يسمح بأي مضيف http(s) بما فيه الشبكة المحلية (سطح SSRF) مضبوط فقط بموافقة `execute`.
3. سجل تدقيق `PermissionEngine.audit` غير محدود الحجم في خادم طويل العمر.
4. جلسات المهام المجدولة تظهر في سجل المحادثات (قرار مقصود).
5. اكتشاف `num_ctx` تلقائياً لـOllama غير منفّذ (يُضبط يدوياً عبر `extra.num_ctx`).
6. `MemoryStore.stats()["sessions"]` يعدّ جلسات الوكلاء الفرعيين المخفية أيضاً.
7. الجدولة مصممة لعملية بوابة واحدة (رغم أن claim الذرّي يمنع التكرار).
8. خط الواجهة: Cairo/Inter المضمّنان بدل IBM Plex Sans Arabic المذكور في وثيقة التصميم الأولى (لتفادي اعتماد شبكي جديد).
9. `pip-audit`/`npm audit` غير مُشغَّلين بعد.
10. لا اختبار CI فعلي على GitHub بعد (لا مستودع بعيد/`gh`)؛ ملفات Workflows جاهزة.

## 9. القرارات التقنية

انظر `docs/ARCHITECTURE.md` §13–§15 و`research/KAI_DESIGN_DECISIONS.md` (18 قراراً). إضافات جولة التقوية: `error_policy.py` لتصنيف أخطاء المزود، claim ذرّي للمهام، سياسة مصادر المهارات، فحص Origin للـWebSocket، وحالة واجهة محلية (مسودات/طابور) لعدم وجود طابور خادم بعد.

## 10. خطة oh-my-hermes → v0.2

دُرس المرجع `b73bc07b` (MIT، التميمة والشعارات مستثناة) وكُتبت خطة KAI الأصلية في `research/OH_MY_HERMES_STUDY.md` وأُضيفت عناصرها إلى `ROADMAP.md` (v0.2.0):

1. **توجيه النماذج حسب فئة المهمة**: `TaskRouter` بتصنيف حتمي عربي/إنجليزي + سلاسل نماذج لكل فئة + fall-through عند تعذّر المزود فقط + حدث `route_changed` ظاهر.
2. **مراجعة الذاكرة بسبب مكتوب وحدود توكن**: `memory_reviews` (admit/refuse/defer + سبب إلزامي + نطاق global/project/session) + `build_recall_pack` بميزانية توكن (افتراضي 600) + شرح «لماذا لم تُستدعَ؟».
3. **Agents/DAG/Persistent**: `TaskGraph` متحقَّق من الدورات والتعارضات + تنفيذ متوازٍ بترتيب الاعتماد + عقد تحقق + أهداف مستمرة بجولات وتغيير أسلوب موثّق بعد تكرار الفشل.
4. **Evidence قبل إعلان الإنجاز**: `EvidenceLedger` وحالات `answered/reported_done/verified` وشارة/تحذير في الواجهة.

## 11. الخطوة التالية

1. **نشر GitHub** (يتطلب من المستخدم: `gh auth login` ثم `gh repo create KAI --source . --push` أو رفع يدوي؛ سكربت/أوامر جاهزة: `scripts/package_release.py` + `.github/workflows/release.yml`). الوسم والأرشيف المحلي جاهزان: `v0.1.0`, `releases/KAI-v0.1.0-source.zip`.
2. تنفيذ خطة v0.2 (التوجيه، مراجعة الذاكرة، DAG/Persistent، Evidence) بكود مستقل واختبارات لكل بند.
3. تشغيل `pip-audit` و`npm audit` قبل الوسم التالي.
