# KAI-Core — تقرير مراجعة الباكإند وتقويته (الجولة الثانية)

> كاتبه: KAI-Core (مهندس Python/Backend)
> النطاق: `packages/kai-*` فقط. لم ألمس `apps/web/src` ولا `apps/desktop` ولا الوثائق المشتركة القائمة.
> التاريخ: 2026-12-23
> الملفات الجديدة: `docs/BACKEND_HARDENING.md` (توثيق تقني مختصر)، `tests/unit/test_review_fixes.py`، `tests/security/test_review_security.py`، `packages/kai-skills/kai_skills/sources.py`، `packages/kai-core/kai_core/error_policy.py`.

---

## 1) نتائج الاختبارات الفعلية

البيئة: Python 3.12.10، pytest 9.2.0، Windows. لم تكن الحزم مثبتة في البيئة ولا `pytest-asyncio` موجوداً، فثبّتُ `pytest-asyncio` وثبّتُ الحزم التسع بوضع editable (`pip install --no-build-isolation -e packages/kai-*`) ثم شغّلت الاختبارات فعلياً.

| الجولة | الأمر | النتيجة |
|---|---|---|
| خط الأساس قبل أي تعديل | `python -m pytest tests/unit tests/integration tests/security -o addopts="" -q` | **89 passed, 2 skipped** (المتخطّاة: اختبار Ollama الحيّ بدون `KAI_TEST_OLLAMA=1`) |
| بعد كل الإصلاحات | نفس الأمر | **130 passed, 2 skipped** (41 اختباراً جديداً: 33 وحدة + 8 أمان) |
| اختبارات e2e | لم تُشغَّل | تعليمات Kai1: تجنّب e2e إذا كان Playwright قيد الاستخدام؛ وهي اختبارات واجهة تملكها KAI-UI |

كل الاختبارات الجديدة والقائمة تنجح. لم تُشغّل اختبارات Ollama الحيّة (تحتاج خادم Ollama ونموذجاً محلياً).

---

## 2) ما أُصلح (أخطاء حقيقية وثغرات) بالأدلة

### 2.1 حلقة الوكيل والحدود والإلغاء وإعادة المحاولة — `packages/kai-core`
| # | المشكلة | الإصلاح | الاختبار |
|---|---|---|---|
| 1 | `ContextManager.fit` كان يمكن أن يعيد رسالة `tool` يتيمة بلا `assistant(tool_calls)` عند ضيق الميزانية (يرفضه المزودون: OpenAI/Anthropic) | إعادة كتابة `fit`: يبدأ دائماً من أحدث رسالة `user`، وإن لم يتّسع شيء يعيد آخر رسالة مستخدم (مقتطعة إن لزم) | `test_context_fit_never_returns_orphan_tool_message` |
| 2 | `max_seconds` كان يُفحص فقط بين الخطوات؛ بثّ نموذج بطيء أو أداة طويلة يتجاوز الحد | `RunBudget.remaining_seconds()` + `asyncio.timeout` حول بثّ النموذج + تقييد مهلة الأداة بالمتبقي | `test_budget_remaining_seconds`, `test_wall_clock_budget_interrupts_slow_model_stream` |
| 3 | لا إعادة محاولة لأخطاء المزود العابرة، وخطأ محلي كان يُصنّف `provider_error` | `error_policy.py`: تصنيف `provider_retryable` (timeout/unreachable/http/network/rate_limit فقط) و`local` (أخطاء المعالجة المحلية عبر التتبّع أو `LocalProcessingError`)؛ إعادة محاولة محدودة بتراجع أسّي (2 افتراضياً، بلا تكرار إن بدأ البث أو انتهت الميزانية)؛ رفض إعادة محاولة أخطاء المصادقة والطلبات المحلية | `test_error_classification`, `test_provider_transient_error_is_retried_then_succeeds`, `test_provider_auth_error_not_retried`, `test_local_processing_error_not_retried_as_provider_error` |
| 4 | استثناء في فحص الصلاحية أو خطأ غير متوقع في أداة يقتل الـgenerator بلا حدث `done` | كل أخطاء الصلاحية/الأداة تُعاد `ToolResult` فاشلاً؛ رفض الوسائط غير الكائنية | `test_tool_exception_never_crashes_the_run` |
| 5 | طلب الموافقة لا يُلغى عند `cancel` (كان ينتظر حتى 300 ثانية) | `PermissionEngine.check(..., cancel_event=...)` يتسابق مع المستقبل ويلغي الانتظار فوراً؛ البوابة أيضاً تنتظر `cancel` وتنهي الموافقة المعلّقة | `test_cancel_interrupts_pending_approval`, `test_websocket_cancel_releases_pending_approval` |
| 6 | إعداد `allowed_roots` كان ميتاً: لا يُمرَّر من الحاوية إلى `ToolContext` | تمريره `Container.make_loop`/`_run_subagent` → `AgentLoop` → `ToolContext`، واختبار عبر الـAPI | `test_allowed_roots_setting_reaches_tools`, `test_gateway_allowed_roots_setting_enforced` |

### 2.2 الأمان والصلاحيات — `kai_core/permissions.py`, `kai-tools`, `kai-gateway`
| # | المشكلة | الإصلاح | الاختبار |
|---|---|---|---|
| 7 | **ثغرة CSWSH:** `/ws/chat` و`/ws/notifications` يقبلان اتصال أي أصل (CORS لا ينطبق على WebSocket) وبلا توكن افتراضياً → موقع خبيث يستطيع قيادة الوكيل والموافقة على عملياته بنفسه | فحص `Origin` قبل `accept`: يُرفض (4403) أي أصل غير localhost/127.0.0.1/::1/tauri وأصول CORS المكوّنة؛ غياب Origin مسموح لعملاء غير المتصفح | `test_websocket_rejects_cross_origin_handshake` |
| 8 | قائمة الحظر الصلبة تفوت متغيرات خطرة: `rm -rf /*`, `rm -fr /`, `rm -r -f /`, `sudo rm -rf "/"`, `rm --no-preserve-root -rf /`, `rm -rf ~`, `Remove-Item -Recurse -Force C:\`, `del /f /s /q C:\*`, `rd /s /q C:\`, `reboot`, `Stop-Computer` | توسيع `TERMINAL_DENY_PATTERNS` مع إبقاء `rm -rf build` و`echo hi` أوامر عادية تحتاج موافقة فقط (لا حظر صلب) | `test_hard_deny_variants_blocked_without_prompting` |
| 9 | `file_manager(action="delete", path=".")` يمسح جذر مساحة العمل كاملاً بعد الموافقة | رفض `delete`/`move` لجذر مساحة العمل أو أي جذر مسموح، ورفض `move` فوق جذر أو نفس المسار | `test_file_manager_refuses_to_delete_or_move_workspace_root` |
| 10 | `search` داخل جذر مسموح خارج مساحة العمل كان يفشل (`relative_to(workspace)` يرمي) | إظهار المسار المطلق عند تعذّر النسبة لمساحة العمل | `test_file_search_in_allowed_root_outside_workspace` |
| 11 | **تسريب أسرار للتخزين:** وسائط `tool_calls` (ترويسات Authorization، مفاتيح، كلمات مرور) كانت تُحفظ خاماً في SQLite | تنقية عميقة قبل الحفظ: مفاتيح حساسة تُقنَّع بالكامل مهما كان طول القيمة + أنماط الأسرار العامة (JWT أضيف أيضاً) | `test_memory_redacts_secrets_in_tool_call_arguments`, `test_memory_like_escape_empty_update_and_jwt` |
| 12 | رفع الملفات: قراءة كامل الملف في الذاكرة قبل فحص 25MB (استهلاك ذاكرة)، واسم `..` يسبب 500/كتابة خارج `uploads` | قراءة بحد أقصى `MAX_UPLOAD_BYTES+1`، وتنقية أسماء `.`/`..`/التجاوز داخل `uploads/` فقط | `test_upload_size_limit_and_dot_names` |
| 13 | مقارنة توكن غير ثابتة الزمن، ومعرّفات طلبات الموافقة قد تتصادم بين وكلاء فرعيين يعيدون نفس `tool_call_id` في خريطة `pending` | `hmac.compare_digest`، ومفتاح سلكي فريد `<id>:<عشوائي>` لكل طلب موافقة | `test_gateway_token_auth` (قائم)، `test_websocket_streaming_approval_flow` (قائم) |
| 14 | رسالة `internal_error` على WebSocket كانت تعيد نص الاستثناء (قد يحوي جسم استجابة/روابط/أسرار) | إرسال نوع الاستثناء فقط | — |
| 15 | إيقاف عملية طرفية مهلةً كان يقتل `cmd.exe` فقط ويترك الطفل يعمل (Windows)، والإلغاء لم يكن يعمل أثناء أمر طويل | `run_process` يقتل شجرة العمليات (`taskkill /F /T` ويندوز، مجموعة العمليات POSIX)، ويدعم `cancel_event`، ويمرّره `terminal`/`python_runner` | `test_terminal_cancel_kills_process`, `test_terminal_runs_and_times_out` (قائم) |
| 16 | `SkillsRegistry.create` كان يستطيع حقن مفاتيح frontmatter عبر `author`/`description` (قوالب نصية)، وإنشاء مهارة باسم مهارة مدمجة يعيد المدمجة بصمت، و`delete` يستخدم `str.startswith` | بناء الترويسة بـ `yaml.safe_dump`، رفض إنشاء/استبدال اسم مدمج، حماية الجذور بـ `Path.is_relative_to` | `test_skill_yaml_frontmatter_cannot_be_injected`, `test_builtin_skill_cannot_be_shadowed_or_overwritten` |
| 17 | `LIKE %query%` بلا هروب رموز `%`/`_`؛ `update_memory` يقبل محتوى فارغاً | `_like_pattern` + `ESCAPE '\'`، ورفض الفراغ | `test_memory_like_escape_empty_update_and_jwt` |

### 2.3 الوكلاء الفرعيون والجدولة والذاكرة — `kai-agents`/`kai-api`, `kai-scheduler`, `kai-memory`
| # | المشكلة | الإصلاح | الاختبار |
|---|---|---|---|
| 18 | **الوكيل الفرعي كان يستطيع استدعاء `delegate_task` نفسه** (التوصيف يقول «لا يفوض» لكن السجل كان كاملاً) → تفريخ غير محدود | `ToolRegistry.without({"delegate_task"})` وتمرير عرض منقوص لطفل `_run_subagent` | `test_subagent_cannot_delegate_and_is_hidden`, `test_tool_registry_without_is_a_view` |
| 19 | جلسات الوكلاء الفرعيين تظهر في قائمة المحادثات والبحث وتزدحم بها | عمود `sessions.source` (مع ترحيل قواعد البيانات القديمة)، `ensure_session(source=...)`، إخفاء `subagent` من `list_sessions/search_messages` افتراضياً | `test_memory_hides_subagent_sessions_and_migrates_old_schema`, `test_subagent_cannot_delegate_and_is_hidden` |
| 20 | **الجدولة at-least-once:** `next_run_at` كان يُحدَّث بعد انتهاء التنفيذ؛ انهيار وسط المهمة يعيد تشغيلها عند الإقلاع، و`run-now` يستطيع مضاعفة التنفيذ أثناء دور قائم | `claim_task` ذرّي (`UPDATE ... status='running', next_run_at=NULL` قبل الأثر)، `recover_interrupted` يسجّل `interrupted` ولا يعيد التشغيل، `run_now` يرفض 409 إن كانت تعمل، مهمة متوقفة يدوياً تبقى متوقفة | `test_scheduler_claims_before_executing_and_never_double_runs`, `test_scheduler_recovers_interrupted_runs_without_rerunning`, `test_tasks_api` (قائم) |
| 21 | مزوّد Ollama لا يرسل `num_ctx` → نافذة Ollama الافتراضية الصغيرة تقتطع السياق الطويل بصمت | `OllamaProvider(num_ctx=...)` يرسل `options.num_ctx`، ويُقرأ من `ProviderConfig.extra.num_ctx`، ويمرَّر عبر API (`ProviderBody.extra`) | `test_ollama_sends_configured_num_ctx` |
| 22 | خوادم OpenAI-compatible كثيرة ترفض `stream_options` (400)، وأخطاء النقل العامة لم تكن مغلّفة كـ`ProviderError` | إعادة محاولة تلقائية مرة واحدة بدون `stream_options` عند رفضه، وتغليف `httpx.HTTPError` بـ`provider_network_error` في المزودين الثلاثة | `test_openai_compat_retries_without_stream_options_when_rejected`, `test_openai_compat_wraps_transport_errors_as_provider_errors` |
| 23 | `key_hint` في واجهة المزودين كان يكشف 3 أحرف من بداية المفتاح | إظهار آخر 4 أحرف فقط للمفاتيح الطويلة | `test_provider_store_masks_and_persists_keys` (قائم) |

---

## 3) مكافئات التزامات Hermes الـ17 (upstream `89c52017…73cd2bec`)

قرأت المقارنة عبر GitHub Compare API (للقراءة فقط؛ الملف المؤقت حُذف بعد الاستخراج). **لم يُنسخ أي كود**؛ فُهم السلوك وكُتب تنفيذ KAI مستقل.

| التزامات Hermes | السلوك | مكافئ KAI المنفَّذ | ما لم يناسب KAI ولماذا |
|---|---|---|---|
| `2ab4eebb` `e230c961` `438d3a34` `c4dbdfad` — رفض مصادر المهارات غير الموثوقة (skills.sh وClawHub) وسياسة مصادر التثبيت | منع البحث/التثبيت/الفلاتر/استيراد اللقطات/فحص التحديث من السجلّين مع رسالة واضحة، وإبقاء النسخ المثبتة دون حذف، وتوجيه `owner/repo/skill` إلى GitHub | `kai_skills/sources.py`: قائمة السماح (`builtin/local/github`) والسجلّان المستبعدان (`skills.sh`, `ClawHub` بأشكال `skills-sh/...`، `clawhub/...`، `@slug`، الروابط)؛ الرفض في `SkillsRegistry.create` و`POST /api/skills`؛ `install_refusal()` جاهزة لأي مثبّت مستقبلي؛ النسخ المحلية غير الموثوقة تُحمَّل لكن `source_trusted=false` في العرض | KAI v0.1 لا يملك hub بحث/فهارس/مثبّت عن بعد/آلية تحديث، فلا توجد أسطح «بحث وفلاتر واستيراد لقطات وتحديث» لفلترتها؛ غطّيت نقاط الدخول الموجودة فعلاً. لا يوجد «GitHub adapter» بعد لأن التثبيت من GitHub لم يُنفَّذ أصلاً |
| `f71506ff` `6aafbdae` — تصنيف أخطاء `session_rules.turns` كأخطاء محلية بدل استنزاف إعادة محاولات API | استثناءات المعالجة المحلية الحتمية لا تُعاد محاولتها ولا تُنسب لمزود النموذج | `kai_core/error_policy.py`: `classify_exception` و`is_retryable_provider_error` و`is_local_exception` (وحدات `kai_core.context/prompt/types/...` + `LocalProcessingError`)؛ الحلقة تُخرج `code="local_error"` فوراً بلا إعادة محاولة، والمزودات تغلّف أخطاء النقل بـ`ProviderError` | لا يوجد في KAI نظام `session_rules.turns` بتلك البنية؛ المكافئ هو فصل أخطاء المعالجة المحلية عن أخطاء النقل عبر وحدات `kai_core` |
| `77245f3b` `ec18eb93` `e6822308` `0ccda120` `f203d997` — أولوية CPU أخفض لأوامر الوكيل مع إبقاء الخادم بأولوية عادية | `nice -n 10` على POSIX (بلا `preexec_fn`)، استثناء أوامر تشغيل خادم Hermes، والتحقق من وجود البرنامج قبل إضافة البادئة | `terminal.run_process`: `BELOW_NORMAL_PRIORITY_CLASS` على Windows، `nice -n 10` على POSIX مع بديل `os.setpriority`، استثناء `kai serve`/`uvicorn`/`python -m kai_api|kai_gateway` عبر محلل أوامر بسيط، تحقق من وجود البرنامج، وتعطيل عبر `KAI_CHILD_PRIORITY=normal` | لا نظام `nice` أصلي على Windows فاستُخدمت أعلام إنشاء العملية (نفس فكرة Hermes التي تركته فارغاً هناك). لا حاجة لمحلل shell كامل كما في `server_commands.py` لأن KAI لا يغلّف الخادم بأوامر مركّبة معقدة؛ النمط يغطي الأشكال الشائعة |
| `77e66b45` (nix)، `80f9d72a` `023e2eb5` `f41bffb9` `73cd2bec` (Desktop/UI)، `d2ad2d51` (توافق plugins) | واجهة سطح المكتب وإعدادات Nix والتوافق | — | خارج نطاق `packages/kai-*` (واجهة/تغليف)؛ لم ألمسها |

التوثيق: `docs/BACKEND_HARDENING.md` (جديد) يشرح السياسات الثلاث والقواعد الأمنية.

---

## 4) ملاحظات معمارية من المراجعة (غير مُصلَحة، موثقة)

1. **`BrowserTool` يستخدم صفحة متصفح واحدة عالمية** لكل الجلسات؛ جلستان متزامنتان تتشاركان الصفحة و`close` من إحداهما يغلق الأخرى. يحتاج فصلاً بـ`session_id` كخطة لاحقة (غير حرج لـv0.1 لأن `browser` يتطلب موافقة execute).
2. **`HttpRequestTool` يسمح بأي مضيف http(s) بما فيه الشبكة المحلية** (سطح SSRF) ويُقيَّد فقط بموافقة `execute`؛ لم أضف حظر عناوين خاصة لأن ذلك قد يمنع الاستخدام المحلي المقصود (Ollama/خدمات محلية)؛ يُترك كسياسة إعداد مستقبلية.
3. **سجل التدقيق `PermissionEngine.audit` قائمة بلا حد أقصى** في عملية خادم طويلة العمر؛ نمو بطيء بالذاكرة وليس تسريباً حاداً.
4. **جلسات المهام المجدولة** تُحفظ كمصدر `chat` وتظهر في سجل المحادثات (قرار مقصود ليقرأ المستخدم المخرجات)؛ بخلاف جلسات الوكلاء الفرعيين المخفية.
5. **اكتشاف `num_ctx` تلقائياً لـOllama** (عبر `/api/show`) غير منفَّذ؛ Mُعرَّض يدوياً عبر `extra.num_ctx`.
6. **`MemoryStore.stats()["sessions"]`** يحسب كل الجلسات بما فيها الفرعية المخفية.
7. **الجدولة**: `claim_task` يمنع التكرار عبر أكثر من عملية تتشارك ملف SQLite، لكن لا يوجد ticker متعدد العمليات مصمم أصلاً (خادم واحد). لا قفل tick منفصل كما في Hermes.
8. **اختبارات e2e لم تُشغَّل** في هذه الجولة؛ تدفّق الموافقة/البث عبر WebSocket مغطّى باختبارات FastAPI TestClient.
9. **`pytest-asyncio` والحزم** ثُبِّتت في بيئة Python الحالية لتشغيل الاختبارات؛ لم تُضف اعتماديات جديدة إلى `pyproject.toml`.

---

## 5) الخلاصة

- 23 إصلاحاً/تقوية موزعة على `kai-core` (النواة/الأخطاء/الصلاحيات/الحدود)، `kai-tools` (الملفات/الطرفية/AI priority)، `kai-memory` (تنقية/جلسات/هجرة)، `kai-models` (Ollama/OpenAI-compat/httpx)، `kai-skills` (سياسة المصادر + YAML آمن + حماية المدمج)، `kai-scheduler` (at-most-once)، `kai-gateway` (أصل WebSocket/الرفع/الإلغاء/التوكن)، `kai-api` (allowed_roots/حدود).
- كلها مغطاة باختبارات جديدة أو قائمة: **130 passed, 2 skipped**.
- مكافئات التزامات Hermes الثلاثة المطلوبة منفَّذة بكود KAI مستقل وموثقة أعلاه وفي `docs/BACKEND_HARDENING.md`.
- لم يُجرَ أي تعديل على `apps/web/src` أو `apps/desktop`.

---

## 6) إضافة لاحقة: قائمة سحب المهارات المحلية (`revoked_skills.json`)

> تحديث بعد مراقبة مستودع Hermes من `3178c1b6` إلى `383114b6` (21 التزاماً). الفهم فقط من الالتزامات `e3725fcb, 8885dca8, 9c3ff4ea, 59707ede, 4af3c8e7, 40d09731, 25d84db1, fb49aa4f, 3f6c80cc, 064c0c9d`؛ **لم يُنسخ أي كود أو نص أو أسماء أو قائمة بيانات** من Hermes.

- `packages/kai-skills/kai_skills/revocation.py` (جديد): `SkillRevocations` + `RevocationEntry` + `revocation_refusal`، صيغة KAI خاصة `{"schema": 1, "revoked": [{"name", "reason", "revoked_at"?, "versions"?}]}` في `<data_dir>/revoked_skills.json` مع أولوية: وسيط الحاوية > `KAI_REVOKED_SKILLS` > إعداد `revoked_skills_file` > المسار الافتراضي.
- `registry.py`: المهارة المسحوبة تُرفض عند التحميل (لا تظهر ولا تُشغَّل ولا تُقيّد الأدوات) ويُسجَّل السبب في `errors[<name>]`؛ `create()`/`overwrite` يرفضان الاسم/الإصدار المسحوب؛ الملف التالف/المفقود لا يعطّل المهارات الأخرى (`revocation_errors` + `errors["revoked_skills"]`)؛ دعم تحديد إصدارات معنية؛ إعادة القراءة عبر `reload()` / `configure_revocations()`.
- `kai-api/container.py`: التحميل من `data_dir` + متغير البيئة + الإعداد + وسيط اختياري، و`reload_skills()`، وتحديث الإعداد يعيد التحميل فوراً.
- `kai-gateway/app.py`: `GET /api/skills` يعرض `revoked` و`revocation_errors`، `GET /api/skills/{name}` يرجع 404 مع السبب، `POST /api/skills` يرجع 400 مع السبب، وحقل `revoked_skills_file` في إعدادات API.
- اختبارات: `tests/security/test_skill_revocation.py` (19 اختباراً)، منها اختبار يمنع وجود أي أثر لأسماء/ملفات/قوائم Hermes في الحزم. الإجمالي بعد الإضافة: **149 passed, 2 skipped**.
- التوثيق: القسم 8 في `docs/BACKEND_HARDENING.md`.
