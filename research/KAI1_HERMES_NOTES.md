# ملاحظات KAI-Core الهندسية — قراءة عميقة في Hermes Agent

> الملف: `E:\KAI\research\KAI1_HERMES_NOTES.md`
> كاتبه: KAI-Core (مهندس البرمجيات / Python / Backend)
> المصدر: `E:\KAI\research\hermes-agent` — استنساخ ضحل (shallow, `--filter=blob:none`) من
> `https://github.com/NousResearch/hermes-agent.git`، فرع `main`، الالتزام الوحيد المتاح
> `89c52017` («fix(gateway): never retry a Bot Chat message larger than the model's window»)،
> إصدار الحزمة `version = "1.0.6"` في `pyproject.toml`.
> ملاحظة: لأن الاستنساخ ضحل، لا يوجد تاريخ Git للرجوع إليه؛ كل الاستنتاجات من الكود الحالي المقروء فعلياً.
> تاريخ القراءة: 2026-12-23.

---

## 0) حالة `E:\KAI` وقت الفحص

- كان الموجود: `E:\KAI\assets\brand\`، `E:\KAI\docs\UI_UX_SPEC.md`، و`research/hermes-agent/` (مستنسخ بالكامل، `git status` نظيف).
- الملفات الخمسة `research/HERMES_ANALYSIS.md`, `ARCHITECTURE_COMPARISON.md`, `FEATURE_MATRIX.md`, `LICENSE_AND_DEPENDENCY_AUDIT.md`, `KAI_DESIGN_DECISIONS.md` كانت قد كُتبت للتو (20:39) من الوكيل الرئيسي؛ **لم أعدّل شيئاً منها**، وهذا الملف ملفي المستقل.
- لم أكتب أي كود داخل مساحة العمل المشتركة `packages/` أو `apps/`، التزاماً بقاعدة «التنسيق قبل تعديل الملفات المشتركة».

---

## 1) خريطة المستودع بالأرقام (مقيسة لا منقولة)

| المجلد | عدد ملفات Python | ملاحظة |
|---|---:|---|
| `agent/` | 439 (ملفات مسطحة `agent/*.py`) | جوهر حلقة الوكيل، مزودو الخدمة، الضغط، الذاكرة، الوكلاء الفرعيون |
| `tools/` | 302 | الأدوات + السجل + MCP + الـ connectors + أدوات الوكيل |
| `gateway/` | 484 | بوابة المراسلة، الجلسات، التسليم، محوّلات المنصات |
| `cron/` | 72 | المهام المجدولة |
| `tests/` | 9840 ملف `test_*.py` | pytest ضخم؛ التوثيق الداخلي يدّعي «~70,000 اختبار» (لم أتحقق منه) |
| إجمالي Python خارج `tests/` | 4219 | — |
| ملفات SKILL.md | 185 | بين `skills/` و`optional-skills/` |
| حزم نموذجية (`plugins/model-providers/`) | 40 مجلد | ollama-cloud, lmstudio, openrouter, anthropic, openai-codex, deepseek, xai... |

- `pyproject.toml`: `requires-python = ">=3.11,<3.15"` لكن **كل الاعتماديات الأساسية (49 حزمة) مشروطة `python_version >= '3.14'`** ومثبتة بإصدارات دقيقة (`==`). توجد **56 مجموعة extras** (`anthropic, mcp, messaging, telegram, discord, cron, browser...`). هذه ملاحظة مهمة: Hermes في هذا الإصدار يعمل عملياً على Python 3.14 فقط بمتطلباته الكاملة، عكس توجه KAI المعلن (Python 3.12).
- `.github/workflows/`: أكثر من 40 ملف CI (منها `ci.yaml` منسّق، `e2e-desktop-core.yml`, `install-e2e-windows-*.yml`, `codeql.yml`...).
- `model_tools.py` لم يعد إلا **واجهة توافق (shim)**: الكود انتقل إلى `tools/schemas.py` (قائمة الأدوات المرسلة للنموذج) و`tools/calls.py` (تنفيذ نداء أداة واحد). نفس النمط يتكرر: `tools/tool_search.py` يوجّه إلى `tools/deferral`.

**الحكم:** Hermes ليس «وكيلاً واحداً»، بل **نظام تشغيل وكلاء** نضج عبر سنة+ من الترقيعات المنهجية، مقسّم عن قصد إلى وحدات صغيرة جداً. الفلسفة المعلنة في `AGENTS.md` الجذري:
> "A topic that outgrows its file becomes a folder… The core is a narrow waist; capability lives at the edges."
> "Per-conversation prompt caching is sacred… the ONE exception is context compression."

هذه الفلسفة هي أغلى ما يمكن تعلمه، وليست أسماء الملفات.

---

## 2) حلقة الوكيل (Agent Loop)

### أسماء حقيقية
- `run_agent.py:216` `class AIAgent(...)` — فاصل (facade) يجمع ~14 mixin (`TurnFacadeMixin`, `CompressionFacadeMixin`, `SessionPersistenceMixin`, `StreamDeliveryMixin`, `InterruptControlMixin`...). الباني `AIAgent.__init__` (سطر 238) يأخذ عشرات الوسائط.
- `agent/agent_init.py::init_agent` — التهيئة.
- `agent/conversation_loop.py::run_conversation` (سطر 1816) → `_run_conversation_turn` (سطر 1663) — حلقة دور المستخدم الواحد.
- `agent/turn_*.py` — مراحل كل تكرار: `turn_iteration_prep`, `turn_request_assembly`, `turn_api_call`, `turn_api_error`, `turn_response_check`, `turn_tool_round`, `turn_tool_validation`, `turn_overflow`, `turn_truncation`, `turn_recovery`, `turn_finalizer`, `turn_usage`...
- `agent/iteration_budget.py::IterationBudget` (سطر 26) + `allows_another_model_call` (سطر 60).

### الشكل الفعلي للحلقة (مختصر من `_run_conversation_turn`)

```python
while _prelude_action != "break" and allows_another_model_call(agent, s.api_call_count):
    begin_iteration -> prepare_iteration -> route_change_offload -> assemble_api_request
    -> run_preflight_gate (ضغط استباقي) -> announce_api_call
    -> _run_api_retry_loop: build_api_request -> perform_api_call -> check_api_response
         (مع معالجة InterruptedError وclassify_api_error والأخطاء القابلة لإعادة المحاولة)
    -> normalize_model_response
    -> if assistant_message.tool_calls: run_tool_round(...)
       else: finish_text_response(...)
result = finalize_turn(...)
```

- الحالة كلها في `class _LoopState` (سطر 1463): حقول ثابتة للدور، حقول تتغير كل تكرار (`retry_count`, `api_call_count`, `response`, `finish_reason`, `api_kwargs`...)، ومراحل `turn_*.py` تأخذ ما تحتاجه بالاسم وتعيد `Verdict` (`action: continue|break|return`). هذا هو **حل مشكلة الملف الواحد ذي 2000 سطر** عندهم.
- شروط الخروج من الحلقة: `interrupt`, انتهاء `api_call_count < max_iterations` أو `iteration_budget.remaining > 0` (مع «نداء سماح واحد» `_budget_grace_call` بعد نفاد الميزانية)، أو تحذير `ToolGuardrails`، أو فشل ثبات الجلسة.
- **مهم:** `max_iterations` الافتراضي في هذا الإصدار `sys.maxsize` (تعليق صريح في `run_agent.py:243`: «unlimited tool-calling iterations by default (shared with subagents)»). أي أن Hermes يحمي من الدوران اللانهائي بـ **حواجز أخرى** لا بعدّاد التكرارات: `IterationBudget` اختياري، `agent/tool_guardrails.py`، مهلة الخمول، وحدود إعادة المحاولة.
- `agent/tool_guardrails.py` (820 سطراً، منطق خالص بلا آثار جانبية): يكتشف تكرار نفس النداء بنفس النتائج (`STALL_GUARD_IDENTICAL_CALL_THRESHOLD = 3`) والدورات المتناوبة (`_STALL_GUARD_MAX_CYCLE_PERIOD = 4`) و«لا تقدّم»؛ القرار إما `steer` (نصيحة داخل نتيجة الأداة) أو `block`. تعليق مهم: «A repeated IDENTICAL call never ends the turn on any surface: past the threshold the decision is a `steer`… The iteration budget is the backstop».

### نقاط القوة
1. فصل كل مرحلة من مراحل الدور في ملف مستقل مع `Verdict` موحّد؛ أي خطأ في معالجة فيض السياق أو انقطاع البث يُصلَح في مكان واحد.
2. **الثبات قبل التنفيذ (persist-before-execute):** في `agent/turn_tool_round.py` تُكتب رسالة `assistant(tool_calls)` في قاعدة الجلسة **قبل** أي أثر جانبي للأداة، فإذا انهارت العملية يعرف الاستئناف أن الكتلة نُفّذت.
3. الاعتماد على تنسيق OpenAI للمرسائل (`system|user|assistant|tool`) مع `reasoning` مخزّن في `assistant_msg["reasoning"]`، وتحويلات لكل مزود عند الحافة (`anthropic_adapter.py`, `codex_responses_adapter.py`, `bedrock_adapter.py`).
4. ثبات بادئة الطلب (prompt caching): النظام يُبنى مرة لكل جلسة (`agent/system_prompt.py`) بثلاث طبقات (`stable`, `context`, `volatile`) ويُعاد بناؤه فقط عند الضغط؛ أي شيء يجب حقنه وسط المحادثة يمرّ كرسالة مستخدم أو نتيجة أداة، **لا** كتعديل لرسالة النظام. الاستثناء الوحيد المسموح هو الضغط.
5. معالجة أخطاء المزودين مصنّفة: `agent/error_classifier.py::classify_api_error` مع `FailoverReason`، وسلاسل تبديل المزود/المفتاح (`fallback_cooldown.py`, `credential_pool/*`, `agent/auxiliary_*`).

### نقاط الضعف / القيود المتحققة
1. تعقيد هائل: 439 ملفاً في `agent/` وحدها. فهم دور واحد يتطلب قراءة `_LoopState` ثم ~20 ملف `turn_*`. أي مساهم جديد يحتاج أسابيع.
2. الحلقة **متزامنة** بالأساس: النداء يُنفّذ في خيط خلفي مع حدث مقاطعة (`_interruptible_api_call`), والتوازي عبر `ThreadPoolExecutor`. هذا يعمل لكنه يجعل الإلغاء والبث والمهل الزمنية حرباً من طبقات (Watchdog للبث، `stream_single_writer`، `interrupt_scope`...).
3. الاعتماد على `sys.maxsize` كافتراضي لحد التكرارات، وغياب مهلة جدارية افتراضية للوكلاء الفرعيين (`delegation.child_timeout_seconds` غير مفعّل افتراضياً) — اعتماد كبير على الحواجز السلوكية.
4. طبقة توافق متضخمة (`hermes_agent/compat`, الشيمات، `model_tools.py` كـ shim) بسبب وعود الاستمرارية عبر الإصدارات.

### ما يصلح لـ KAI (مباشرة في `kai_core`)
- نطبّق **نفس فصل المراحل** لكن بأقل عدد: `StepBudget` صريح (max_steps, max_seconds, max_tool_calls, max_tokens) **بحدود افتراضية صارمة**، ومراحل: `prepare -> call_model -> guard -> run_tools -> append -> check_stop`. لا نستبدل الحدود بحواجز سلوكية.
- **نأخذ فكرة `Verdict`** (`continue|break|return`) من أول يوم: كل مرحلة دالة نقية/شبه نقية تعيد قراراً + الحالة الجديدة.
- **نأخذ persist-before-execute**: نكتب رسالة `assistant(tool_calls)` في SQLite قبل تشغيل الأداة.
- **نأخذ حاجز التكرار** (كشف النداء المتطابق المتكرر والدورات) كطبقة رخيصة فوق حدود الخطوات.
- **لا نأخذ** كثرة mixins ولا فاصل `AIAgent` واحداً بـ 60 وسيطاً: نستخدم `dataclass` إعدادات (`AgentConfig`) + `Protocol` للمزود والأدوات (كما في قرار KAI #3).

---

## 3) الأدوات و Tool Calling

### أسماء حقيقية
- `tools/registry.py`: `class ToolRegistry` (سطر 534) و`register(...)` (سطر 781) و`dispatch(...)` (سطر 1020) و`discover_builtin_tools()` (سطر 129)؛ قائمة `_TOOL_MODULES` تسرد الوحدات التي تُستورد عند الاكتشاف (39 وحدة جذرية).
- `tools/calls.py::handle_function_call` (سطر 515) — المسار الكامل لنداء واحد: تحقق من الوسائط (`arg_coercion.coerce_tool_args`)، `hosted_tool_refusal`، جسر `tool_search/tool_describe`، `pre_tool_call` hooks، middleware الطلب والتنفيذ، ثم `registry.dispatch`.
- `agent/tool_executor.py` — تنفيذ مجموعة نداءات: متسلسل أو متوازٍ (`ThreadPoolExecutor`)، `_ConcurrentToolAuthorizationGate` لتسلسل طلبات الموافقة، إعادة ترتيب النتائج حسب ترتيب النداء، مهلات لكل أداة.
- `agent/inline_tool_executors.py` — جدول `INLINE_TOOL_EXECUTORS` لأدوات مستوى الوكيل (`todo`, `memory`...) التي تحتاج حالة الوكيل الحية وتتجاوز السجل.
- `tools/toolsets.py`: قاموس `TOOLSETS` + `_HERMES_CORE_TOOLS` (قائمة الأدوات الأساسية المشتركة لكل المنصات) + `_get_platform_tools`.
- الأدوات المدمجة في `tools/builtin/files/` (`read_file`, `write_file`, `patch`, `search_files`)؛ و`tools/terminal_tool.py` + `terminal_backends/`.

### عقد الأداة عندهم
```python
registry.register(
    name="example_tool", toolset="example",
    schema={"name": "example_tool", "description": "...", "parameters": {...}},  # JSON Schema
    handler=lambda args, **kw: json.dumps({...}),   # يعيد JSON string
    check_fn=requirements_check,        # جاهزية/توفر (مخزّنة مؤقتاً TTL)
    requires_env=["EXAMPLE_API_KEY"],
    max_result_size_chars=..., execution_timeout=..., dynamic_schema_overrides=...,
    is_async=False, scope=None, override=False, strict_args=False, validate_args=...
)
```
- السجل يرفض عند التسجيل مخططاً غير صالح (`schema` ليس dict، أو `parameters` ليست كائناً).
- `check_fn` يُستدعى مرة ويعطى كائن `_Probe` مع حد زمني؛ النتائج مخزّنة بمفتاح `hermes_home_key()` لأن العملية الواحدة تخدم عدة ملفات شخصية (profiles).
- تسجيل plugin فوق أداة مدمجة يتطلب `override=True` وموافقة المشغّل (`allow_tool_override`).
- النتائج: JSON نصي دائماً، باستثناء مغلف متعدد الوسائط `{"_multimodal": True, "content": [...], "text_summary": ...}` للأدوات التي تعيد صوراً.
- **أدوات الأدوات (Tool Search):** الأدوات التي ليست في «النواة» تُعرض على النموذج مؤجّلة عبر `tool_search`/`tool_describe`/`tool_call` (`tools/deferral.py`) لتقليل حجم تعريفات الأدوات في كل طلب.

### نقاط القوة
1. **المخطط جزء من التسجيل** لا من كود النداء: التحقق من الصحة عند الاستيراد يمنع 400 من المزود بسبب مخطط رديء.
2. **الأدوات القدراتية:** `check_fn` + `requires_env` + `toolsets` تسمح بعرض الأدوات المتاحة فعلاً فقط (مفتاح موجود/خدمة متاحة)، مع تخزين مؤقت.
3. **نتائج نصية JSON موحّدة** تسهّل التسجيل والاختبار والاقتطاع (`max_result_size_chars`، `head_tail_split`).
4. **حماية الحلقة:** كشف التكرار والدورات وإيقاف «بلا تقدّم».
5. **بوابات تنفيذ متعددة المستويات:** hooks (`pre_tool_call`, `post_tool_call`, `transform_tool_result`)، middleware للطلب والتنفيذ، سياسة `approvals.tools` تُطبّق على الوسائط النهائية بعد الـ hooks.

### نقاط الضعف / القيود المتحققة
1. السجل + `tools/` = 302 ملف Python. أدوات كثيرة تُحمل عند الاستيراد (`discover_builtin_tools`)؛ التعقيد عالٍ جداً.
2. IIFE (تبديل أسماء) — 39 وحدة تكتشف عند الاستيراد، وبعض الملفات شيمات.
3. **الموافقة ليست حدوداً أمنية** (معترف بذلك في `SECURITY.md §2.4`): فحص الأنماط (regex) على أوامر shell + LLM «guardian» اختياري؛ shell تورنغ-كامل، فأي denylist نصي غير مكتمل بنيوياً.
4. الأدوات ترجع نصوصاً قد تكون ضخمة جداً؛ الاقتطاع يعتمد على الإعدادات وقد يقطع معلومات مهمة.

### ما يصلح لـ KAI (في `kai_tools`)
- `Tool` كـ Protocol/ABC: `name, description, input_schema, output_schema, permission, timeout, handler, check_available`.
- تسجيل مع تحقق صارم من المخطط عند التسجيل، وإرجاع JSON نصي موحّد + حد أقصى للحجم.
- `ToolRegistry.dispatch` هو **البوابة الوحيدة**: تحقق وسائط → فحص صلاحية → موافقة إن لزم → تنفيذ مع مهلة وإلغاء → تسجيل أثر (audit).
- **لا** نأخذ `tool_search` المؤجّل في v0.1 (8–12 أداة فقط)؛ نضيفه لاحقاً إن كثرت الأدوات.
- **نأخذ** حاجز التكرار المبسّط + حدود صلبة في `AgentLoop`.
- نستخدم `anyio`/`asyncio.wait_for` للمهلات بدل خيوط + Watchdog.

---

## 4) مزودو النماذج

### أسماء حقيقية
- `providers/base.py::ProviderProfile` (سطر 207) — `dataclass` واحد يمثل كل شيء عن مزود: الهوية (`name, api_mode, aliases, display_name`)، المصادقة (`env_vars, base_url, models_url, auth_type, supports_streaming`)، القدرات (`supports_vision, supports_prompt_cache_key, prompt_cache_max_ttl`)، وhooks: `prepare_messages`, `build_extra_body`, `build_api_kwargs_extras`, `fetch_models`, `get_hostname`, `get_model_context_length`, `get_usage_cost`, `classify_api_error`, `create_client`...
- `providers/__init__.py` — السجل: `register_provider()`, `get_provider_profile()`, `list_providers()`، ويكتشف الإضافات كسولاً من `plugins/model-providers/<name>/` (المدمجة) و`$HERMES_HOME/plugins/model-providers/<name>/` (الخاصة بالمستخدم).
- `providers/model.py` — وسائط التصريح (`ApiEndpoint`, `Completions`, `ProcessClient`...).
- أوضاع API (`api_mode`): `chat_completions`, `codex_responses`, `anthropic_messages`, `bedrock_converse`, `codex_app_server` (`agent/transports/`).
- `agent/auxiliary_client.py` — «النموذج المساعد» للمهام الجانبية (تلخيص الضغط، رؤية، تضمين، عنوان، curator...) بمسار مستقل و`auxiliary:` في الإعدادات.
- Ollama: لا يوجد مزود منفصل في `model-providers` باسم ollama محلي؛ بل مسار `custom`/OpenAI-compatible + كشف الخادم المحلي (`agent/process_transport.py::is_local_server`, `agent/model_metadata.py::is_local_endpoint`) + اكتشاف `num_ctx` تلقائياً عبر `/api/show` (`agent/agent_init_ollama.py::_configure_ollama_num_ctx`, `query_ollama_num_ctx`) وتثبيت `model.ollama_num_ctx` و`model.context_length`، و`hermes_cli/models_local.py` لاكتشاف خوادم Ollama على المنفذ 11434 و`OLLAMA_HOST`.
- `plugins/model-providers/ollama-cloud/` لمنصة Ollama السحابية، و`lmstudio/`، و`custom/` للعناوين المخصصة.

### نقاط القوة
1. **ملف تعريف بيانات + hooks** للمزود بدلاً من `if provider == ...` في كل مكان. إضافة مزود = مجلد plugin، بلا تعديل النواة.
2. كل ما يخص المزود (المصادقة، الرؤوس، الرسائل الخاصة، extra_body، عدّ السياق، التكلفة) يُقرأ من مكان واحد.
3. طبقة `auxiliary` تفصل مهام «الضغط والتلخيص والرؤية» عن مسار المحادثة، فيمكن ضغط السياق بنموذج رخيص/محلي.
4. دعم محلي عملي: Ollama عبر OpenAI-compatible + كشف `num_ctx` + مهلة خمول أطول للخوادم المحلية.
5. تجميع بطاقات المفاتيح (`credential_pool/*`) مع تدوير OAuth وتبريد الفشل وسلاسل البدل.

### نقاط الضعف / القيود المتحققة
1. ~40 مزوداً مدمجاً + استثناءات في `hermes_cli/auth_plugin_providers.py` (يسقط خمسة مزودين من المرآة لأن توكنهم خاص). التفرّدات تتسرب إلى النواة.
2. تثبيت كل الاعتماديات وبعضها SDK ثقيل (`openai==2.54.0`, `anthropic`, `boto3` ext...)؛ عدد ملفات المزودين ضخم.
3. يعتمد على توافق OpenAI-compatible حتى للمزودين المختلفين مع ترقيعات لكل مزود.
4. لا توجد واجهة اكتشاف محلية موحّدة: Ollama عبر مسار custom/الكشف المحلي، لا كمزوّد صف أول متكافئ مع البقية.

### ما يصلح لـ KAI (في `kai_models`)
- نأخذ **فكرة `ProviderProfile` كهيكل بيانات** مبسّط: `name, base_url, api_key_ref, api_mode, supports_streaming, supports_tools, context_length, icons` + دوال افتراضية.
- `ModelRouter` بسيط: اختيار النموذج النشط لكل مهمة (رئيسي/مساعد) مع تبديل أثناء الاستخدام.
- المزودون في v0.1: `OllamaProvider` (اكتشاف تلقائي للخادم والنماذج + `/api/show` لسياق), `OpenAICompatibleProvider` (OpenAI, OpenRouter, مزودين مخصصين), `AnthropicProvider`. عبر `httpx` فقط حسب قرار KAI #5 — أقل اعتماديات وأسهل تحكماً بالبث والمهلات.
- نأخذ **مفهوم النموذج المساعد (`auxiliary`)** للضغط والتلخيص بسياق مختلف ورخيص، مع إمكانية تعطيله (ملخص استخراجي بديل) إن لم يوجد نموذج.
- نؤجل `model-providers` كإضافات (plugins) للحلال متأخرة، لا v0.1.

---

## 5) السياق والضغط (Context / Compression)

### أسماء حقيقية
- `agent/context_engine.py` — `ContextEngine` ABC قابل للإضافة (`plugins/context_engine/`).
- `agent/context_compressor.py` + الأخوة (`context_compressor_prune`, `_summary`, `_tail`, `_window`, `_telemetry`...) — المحرك الافتراضي: «lossy summarization».
- `agent/compression_facade.py`, `agent/conversation_compression*.py` — التنسيق اليدوي/التلقائي.
- العتبات (من `agent/AGENTS.md`): نظافة جلسة البوابة عند 85%، ومحرك الوكيل `ContextCompressor` عند 50% (قابلة للتهيئة ولكل نموذج). الخطوات: **تقليم نتائج الأدوات القديمة أولاً بلا استدعاء LLM**، ثم اختيار حدود، ثم ملخص منظم بنموذج `auxiliary`؛ الرأس والذيل محميان؛ سقوط الملخص يعيد المحاولة على `auxiliary.compression.fallback_chain` ثم ملخصا حتمياً بديلاً.
- `agent/model_metadata.py` — أطوال السياق، تقدير التوكنات (`CHARS_PER_TOKEN`, `estimate_messages_tokens_rough`).

### نقاط القوة
1. الضغط يُعامل كـ **الخرق الوحيد المسموح لبادئة الـ prompt cache**، وهذا قرار معماري ناضج يوفّر تكلفة حقيقية.
2. تقليم نتائج الأدوات قبل استدعاء LLM = رخيص وسريع، والملخص فقط عند الحاجة.
3. محرك قابل للاستبدال عبر `ContextEngine` ABC.
4. حمايات كثيرة: أقفال ضغط، مهل، cooldown بعد فشل، fallback حتمي.

### نقاط الضعف
1. تعقيد شديد: ~30 ملفاً للضغط وحده.
2. يعتمد على نموذج مساعد لملخص جيد؛ بدونه يعود لملخص حتمي أقل ذكاءً.
3. التلخيص الضائع قد يُفقد تفاصيل مهمة؛ يعوّضون بحماية الرأس/الذيل و«مرساة» للملفات.

### ما يصلح لـ KAI (في `kai_core` + `kai_memory`)
- v0.1: ميزانية سياق بسيطة: عدّ تقديري للتوكنات + سياسة: (1) اقتطاع نتائج الأدوات القديمة، (2) تلخيص الأدوار القديمة إن توفر نموذج مساعد، وإلا حذف الأقدم مع إبقاء رسالة النظام وآخر N أدوار. الحد 50-60% من نافذة النموذج.
- **نأخذ قاعدة «النظام ثابت طوال الجلسة»** حرفياً: الذاكرة والمهارات تُحقن في بداية الجلسة، وأي تحديث يمرّ كنتيجة أداة/رسالة مستخدم.
- نجعل الضغط **نقطة توقف واحدة** قابلة للاختبار (دالة `compress_if_needed(messages, budget)`).

---

## 6) الذاكرة

### أسماء حقيقية
- **الذاكرة المدمجة:** `tools/memory_tool.py` + `tools/memory_tool_store.py::MemoryStore` (سطر 269، الإعداد الافتراضي: `memory_char_limit=2200`, `user_char_limit=1375`) — ملفان: `MEMORY.md` (ملاحظات الوكيل) و`USER.md` (ملف المستخدم). تُحمّل كـ snapshot مجمّد في رسالة النظام عند بدء الجلسة؛ الكتابة وسط الجلسة تذهب للقرص ولا تغيّر البرومبت. أداة واحدة `memory` بأفعال add/patch/remove أو قائمة دفعات `operations`، مع قفل ملف، وفحص حدود الأحرف، وفحص حقن (`approval/threat_patterns.py`)، وبوابة موافقة للكتابة (`approval/write_approval.py`).
- **ذاكرة المحادثات:** `persistence/` — عقود بروتوكولية في `persistence/core` + `persistence/conversation`، وتنفيذ SQLite في `persistence/sqlite/` (بما فيه `_schema_ddl.py` بترخيص مخطط `SCHEMA_VERSION = 35`). جداول رئيسية: `sessions`, `messages`, `system_prompts`, `tool_attempts`, `session_model_usage`, `session_turn_leases`, `async_delegations`, `compression_locks`, `gateway_routing`... مع `messages_fts` (FTS5) و`messages_fts_trigram`.
- **البحث:** `tools/session_search_tool.py` — أداة واحدة بأوضاع مستنتجة من الوسائط: DISCOVERY (`query`)، SCROLL (`session_id` + `around_message_id`)، SEARCH-IN-SESSION، READ، BROWSE. **بلا استدعاء LLM**، تعيد رسائل قاعدة البيانات الفعلية. جلسات `subagent`/`tool`/`kanban` مخفية من التصفح، وجلسات `cron` مُخفّضة الترتيب لا محذوفة (مشكلة «عمى الاستدعاء» #19434).
- `agent/memory_manager.py::MemoryManager` (سطر 205) — منسّق **مزوّدي الذاكرة الخارجيين** (`agent/memory_provider.py::MemoryProvider` ABC): `prefetch`, `sync_turn`, `on_turn_start`, `on_session_end`, `on_pre_compress`, `on_delegation`, `get_tool_schemas`, `handle_tool_call`, `system_prompt_block`... المزوّدون الخارجيون (Honcho، mem0، hindsight...) انتقلوا إلى كتالوج الإضافات `plugin-catalog/`.
- `persistence_assembly.py::open_persistence(profile_scope(...))` — البوابة الوحيدة لفتح `state.db`؛ يمنع الاستيراد المباشر لـ `persistence.sqlite` عبر فحص CI (`scripts/check --only backend-imports`).

### نقاط القوة
1. **المفاهيم مفصولة بوضوح:** ذاكرة دلالية صغيرة مُنتقاة (MEMORY.md/USER.md) ≠ تاريخ محادثات (SQLite+FTS5) ≠ ذاكرة خارجية قابلة للتوصيل (MemoryProvider ABC).
2. Frozen snapshot للذاكرة في البرومبت = ثبات بادئة الـ cache.
3. `session_search` بلا LLM = استرجاع شفاف ورخيص، وجداول FTS5 + trigram تدعم العربية جزئياً (trigram يفيد في البحث داخل الكلمات).
4. عقود بروتوكول + اختبارات تطابق لمحركَي تخزين (SQLite + مرجع في الذاكرة).
5. أبعاد أمان: منع حقن الذاكرة، نسخ احتياطي عند الانحراف على القرص، صلاحيات ملفات.

### نقاط الضعف / القيود المتحققة
1. الذاكرة المدمجة محدودة جداً (2200 + 1375 حرفاً!) — أي شيء أوسع يحتاج مزوّداً خارجياً.
2. البحث نصي/لفظي (BM25/FTS5)؛ لا استرجاع دلالي في النواة.
3. تعقيد المخطط (35 إصداراً، عشرات الجداول) لأغراض تعدد المنصات/الملفات الشخصية/الإرسال.
4. مصطلحات «ذاكرة قصيرة/طويلة» ليست كوحدة واحدة بل موزعة على عدة أنظمة.

### ما يصلح لـ KAI (في `kai_memory`)
- v0.1: SQLite + FTS5 (قرار KAI #4 و#9) بجداول: `sessions`, `messages`, `memories` (بأنواع: preference/fact/summary)، `summaries`، `scheduled_jobs`... مع `schema_version` وترحيلات متسلسلة.
- ذاكرة مقترحة على نمط Hermes لكن مبسطة: جدول `memories` قابل للتحرير/الحذف + حد أقصى للأحرف + فحص أسرار (منع كلمات المرور والمفاتيح) قبل الكتابة + حقن لقطة في بداية الجلسة. لا نستخدم ملفات MD منفصلة في v0.1.
- `search_conversations(query)` بـ FTS5 (+ trigram للعربية) بلا LLM؛ ويمكن لاحقاً استدعاء نموذج مساعد لتلخيص النتائج.
- `session_source` في جدول الجلسات (`desktop`, `cli`, `subagent`, `cron`) مع إخفاء جلسات subagent/tool من البحث كما يفعل Hermes.
- تعدد المستخدمين/الجلسات: `user_id`/`session_id` في كل صف ومعاملات (transactions).

---

## 7) المهارات (Skills)

### أسماء حقيقية
- `skills/AGENTS.md` + `apps/docs/.../creating-skills.md` — العقد: مجلد لكل مهارة فيه `SKILL.md` بترويسة YAML: `name, description, version, author, license, platforms, metadata.hermes.{tags, category, related_skills, config}` + مجلدات اختيارية `references/ templates/ scripts/ assets/`.
- `tools/skills_tool.py` — `skills_list` (الاسم والوصف فقط)، `skill_view` (المحتوى الكامل + الملفات المرتبطة)، إفصاح تدريجي (progressive disclosure)، مع فحص `_INJECTION_PATTERNS` وتنقية.
- `tools/skill_manager_tool.py` — `skill_manage` (create/patch/edit/write_file/remove_file/delete...) لإنشاء وتعديل المهارات. **المهارات = الذاكرة الإجرائية للوكيل** (تعليق صريح في رأس الملف).
- `agent/skill_utils.py` — الترويسة، مطابقة المنصة (`platforms`)، مجلدات البحث (`~/.hermes/skills`, `skills/`, `optional-skills/`, مشروع موثوق)، تعطيل/تمكين.
- `skills/AGENTS.md`: معايير صارمة (`description` ≤ 60 حرفاً بجملة واحدة، أقسام محددة، اختبار لكل مهارة).
- `agent/curator.py` + `agent/curator_backup.py` — صيانة خلفية للمهارات: يتتبع الاستخدام في `~/.hermes/skills/.usage.json` (`use_count, view_count, patch_count, last_activity_at, state: active|stale|archived, pinned`)؛ يحوّل المتقادم إلى archived (لا يحذف أبداً؛ الأرشيف قابل للاستعادة)؛ **لا يلمس إلا المهارات التي `created_by: agent`**.
- `tools/skills_guard.py` + `tools/skills_ast_audit.py` + `tools/skill_linter.py` — فحص أمني عند التثبيت (حقن، وأكواد Python).
- `skills_hub*.py` — تركيب من مصادر (GitHub، official، clawhub...)؛ `agent/skill_commands.py` — أوامر `/skill-name` تُحقن كرسالة مستخدم لا في رسالة النظام.
- 185 ملف `SKILL.md` مدمج/اختياري؛ تصنيفات: `apple, autonomous-ai-agents, creative, devops, email, media, note-taking, productivity, research, social-media, software-development, web`.

### نقاط القوة
1. **صيغة SKILL.md بسيطة ومعيارية** (قريبة من agentskills.io)، قابلة للقراءة والمراجعة، وتفصل الإرشادات عن السكربتات.
2. الإفصاح التدريجي: الفهرس يحمل الأسماء والأوصاف القصيرة فقط؛ المحتوى الكامل يُطلب عند الحاجة → توفير سياق.
3. **الحلقة التعليمية:** الوكيل يصنع مهارة بعد مهمة معقدة (`skill_manage`)، والمهارات تتحسن بالاستخدام، والـ curator يؤرشف الراكد — دون حذف.
4. حماية: `skills_guard` عند التثبيت، فحص حقن عند العرض، حماية من تعديل المهارات المثبتة/المدمجة، فحص provenance.

### نقاط الضعف / القيود المتحققة
1. **المهارة كود Python يُنفَّذ داخل عملية الوكيل بنفس صلاحياته** (معترف به في `SECURITY.md §2.4` و§2.5): الحماية مراجعة بشرية عند التثبيت، و`skills_guard` «معونة مراجعة لا حدّ أمني».
2. `skills/` + `optional-skills/` + hub + plugins: خمس آليات تركيب/مزامنة قد تتصادم.
3. لا توجد «اختبارات مهارة» إلزامية تُفحص آلياً وقت التشغيل (مجرد اتفاقيات مراجعة).
4. مستندان لمفهوم شخصية/برومبت معقد (`system_prompt` ضخم) ليتصرف الوكيل بشكل صحيح مع المهارات.

### ما يصلح لـ KAI (في `kai_skills`)
- نأخذ **SKILL.md + frontmatter** (name, description, version, author, dependencies, tools, permissions, tests) كما هو مطلوب في الموجز (قسم 10).
- v0.1: `SkillsRegistry` يفحص مجلد `skills/`، `SkillsLoader` يقرأ الترويسة والمحتوى، و**مهارة لا تستطيع توسيع الصلاحيات** (قرار #15)؛ التحميل الكامل عند الطلب لا في البرومبت.
- **لا تنفيذ عشوائي لأكواد مهارة داخل عملية الوكيل** في v0.1: المهارات إرشادات + اختيارية سكربتات تعمل عبر أدوات `python`/`terminal` الخاضعة للموافقة والقيود (هذا فرق أمان مهم عن Hermes).
- اختبارات: 5 مهارات تجريبية (Software Development, Research, File Management, GitHub Workflow, System Diagnostics) مع اختبار pytest لكلٍّ (تحميل/تحقق/رفض صلاحية).

---

## 8) الوكلاء الفرعيون (Subagents)

### أسماء حقيقية
- `tools/delegate_task_tool.py` — تعريف أداة `delegate_task` (المخطط والوصف الديناميكي حسب الإعداد).
- `agent/subagents/spawn.py` — `delegate_task` (سطر 638)، `_spawn` (680)، `_build_child_agent` (207)، `_run_single_child` (418). كل طفل يحصل على محادثة مستقلة وجلسة طرفية وأدوات خاصة؛ لا يعود إلى الأب إلا الملخص النهائي.
- `agent/subagents/config.py` — `MAX_DEPTH = 1` (مسطح افتراضياً)، `_DEFAULT_MAX_CONCURRENT_CHILDREN = 10`، `DEFAULT_CHILD_TIMEOUT = None` (بلا حد جدارية افتراضي!). Ad-hoc «delegation.*» في الإعداد.
- `agent/subagents/background.py` — `delegate_task(background=true)`: منصة خيوط daemon + حدث `async_delegation` على قائمة الإكمال (`process_registry.completion_queue`) يظهر **كجولة جديدة** (بين الدورات لا وسطها).
- `agent/subagents/worktree.py` — عزل git worktree اختياري (`delegation.worktree_isolation`): فرع لكل طفل، أرشفة عند الفشل، تنظيف عند النجاح.
- الأخوة: `batch.py`, `output_schema.py` (نتائج مهيكلة)، `resumable.py`/`auto_resume.py`، `effect_fence.py`/`effect_occurrences.py` (سياج الآثار لعدم تكرار التنفيذ)، `registry.py`, `routes.py`, `tuning.py`, `progress.py`.
- قيود معلنة في وصف الأداة: «Children cannot call clarify, memory, or cronjob»؛ والاعتماد الافتراضي للموافقات في أطفال الوكلاء = **رفض** (`_subagent_auto_deny`) ما لم يُفعّل `delegation.subagent_auto_approve`.

### نقاط القوة
1. عزل الجلسة والسياق والأدوات للطفل + إعادة ملخص فقط → يحمي سياق الأب من التلوث.
2. توازٍ مع حد أقصى للأطفال، ونتائج مهيكلة اختيارية، واستئناف.
3. **أمان افتراضي جيد:** رفض الموافقات تلقائياً في الخيوط الفرعية (لأنها بلا إنسان)، وmax_depth=1، وعدم قدرة الطفل على `clarify`.
4. سياج الآثار (effect fence) يمنع تنفيذ أثر جانبي مرتين عند إعادة التشغيل/الاستئناف.
5. نتائج الخلفية تصل بين الدورات لا في منتصفها، مما يحافظ على تسلسل الرسائل.

### نقاط الضعف
1. التعقيد: 28 ملفاً للوكلاء الفرعيين مع سجلات وreceipts.
2. **بلا حد افتراضي لعدد التكرارات ولا مهلة جدارية للطفل**؛ يعتمدون على مراقبة نبضات الخمول.
3. لا يستطيع الوكلاء الفرعيون سؤال المستخدم (بالطبع، لكن يجب أن يظهر ذلك بوضوح في التصميم: مهمة غير محددة = فشل صامت محتمل).

### ما يصلح لـ KAI (في `kai_agents`)
- v0.1: `DelegationManager` بسيط: `delegate(task, tools=..., limits=...)` ينشئ جلسة فرعية بمحادثة مستقلة و`AgentLoop` خاص بحدود صارمة (steps/time/tokens) وأدوات محصورة (قائمة بيضاء)؛ النتيجة النهائية فقط تعود.
- حدود افتراضية صريحة: عمق أقصى 1، تزامن ≤ 3، مهلة جدارية إلزامية، رفض الموافقات تلقائياً في الطفل (أو تمريرها للأب عبر قناة موافقات واحدة).
- جلسة الفرع `source='subagent'` مستبعدة من البحث/الذاكرة العامة.
- لا نأخذ worktree/الاستئناف/حلقة النبضات في v0.1؛ نتركها كخيارات لاحقة.

---

## 9) الجدولة (Cron Scheduler)

### أسماء حقيقية
- `cron/jobs.py` (مخزن المهام + الجدولة)، `cron/scheduler.py` (حلقة tick + `scheduler_*.py`)، `cron/job_definition.py::JOB_DEFINITION_FIELDS` (قائمة الحقول المعتمدة: `name, prompt, skills, model, provider, base_url, script, no_agent, monitor_script, monitor_url, context_from, schedule, deliver, workdir, attach_to_session, reasoning_effort, timezone, grace_minutes, jitter_seconds, catch_up, wrap_response...`).
- أداة النموذج: `tools/cronjob_tools.py` (أوامر مثل `cronjob_manage` في قائمة `_HERMES_CORE_TOOLS`). للمستخدم: `hermes cron list|add|edit|pause|resume|run|remove` و`/cron`.
- صيغ الجدولة: مدة (`30m`, `2h`, `1d`)، عبارة `every ...` (`every 2h`, `every monday 9am`)، cron بخمسة حقول (`0 9 * * *`)، لقطة ISO (`2026-06-01T09:00:00Z`).
- `cron/AGENTS.md` — ثوابت صريحة:
  - **مراقب خمول** لجلسات cron (`_cron_inactivity_seconds`): افتراضي 600 ثانية خمول (لا جدار زمني؛ المهمة الطويلة النشطة لا تُقتل). `HERMES_CRON_TIMEOUT` يجاوزه، 0 = بلا حد.
  - نافذة اللحاق = نصف الدورة (مقيدة 120s–2h) أو `grace_minutes`؛ 120s للقطعة الواحدة الفائتة.
  - `tick()` يقدّم `next_run_at` **قبل** الإرسال (at-most-once عبر انهيار) مع طابع `pending_slot`؛ `cron/occurrences.py` يستعيد مرة واحدة.
  - قفل tick لكل-home `<home>/cron/.tick.lock`.
  - `script` يجب أن يكون **ملفاً تحت `HERMES_HOME/scripts/`** لا سطر أوامر (`script='echo hi'` يُرفض).
  - وضع headless (`hermes cron tick`) **يرفض** تشغيل مهام الوكيل إن لم تكن هناك بوابة مالكة (لا يُنشئ daemon غير مُدار).
  - `context_from` لسلسلة مخرجات job A في برومبت job B؛ `workdir` لتحميل `AGENTS.md` من مجلد؛ `timezone` لتثبيت منطقة IANA.
  - حلقة tick واحدة تخدم عدة ملفات شخصية تحت `_profile_cron_scope`، والحالة الجارية مفتاحها `(home key, job id)`.

### نقاط القوة
1. **حمايات إنتاجية حقيقية:** at-most-once، قفل tick، نافذة لحق، مهلة خمول، ledger تنفيذ، معالجة إخفاقات متكررة، stale-code yield.
2. إدخال البيانات عبر سكربت ملف (لا سطر أوامر) = تقليل حقن الأوامر.
3. التسليم متعدد المنصات ومتكامل مع البوابة.
4. فصل واضح بين المهمة المجدولة وجلسة المستخدم (تسليم cron في جلسته الخاصة للحفاظ على تسلسل الرسائل).

### نقاط الضعف
1. 72 ملفاً في `cron/` + ارتباط وثيق بالبوابة (`gateway/cron_fire.py`, `scheduler_gateway_gate.py`)؛ لا يعمل كلياً بلا بوابة.
2. تخزين JSON + عدة أقفال (`.tick.lock`, `.fire.lock`) يجعله حساساً للأخطاء عند التعدد.
3. `headless` لا يستطيع تشغيل مهام الوكيل — قرار أمني لكنه قيد تشغيلي.

### ما يصلح لـ KAI (في `kai_scheduler`)
- v0.1: جدول `scheduled_jobs` في SQLite (لا JSON): `id, name, prompt, schedule_kind (once|interval|cron), cron_expr, interval_seconds, next_run_at, timezone, paused, max_steps, max_seconds, last_run_at, last_status, failure_count`؛ وجدول `job_runs` (سجل التنفيذ).
- حلقة asyncio tick كل ~15-30 ثانية؛ قفل/معاملة SQLite واحدة؛ تحديث `next_run_at` قبل التشغيل (at-most-once)؛ مهلة خمول/جدارية لكل مهمة (نأخذ فكرة 600s خمول).
- `Pause/Resume` + `run_now` + إشعارات عبر حدث داخلي.
- **لا نأخذ** تسليم المنصات ولا `context_from` ولا `script` في v0.1؛ ونتجنب تشغيل مهمة إن كان الخادم متوقفاً (catch-up بسيط: نفّذ مرة واحدة عند الإقلاع إن فاتت ضمن نافذة).

---

## 10) البوابة (Gateway) وواجهة الإتصال

### أسماء حقيقية
- `gateway/run.py` — فاصل `GatewayRunner` (+ `run_*.py`: startup, adapters, inbound, turn, busy, notifications, shutdown).
- `gateway/platforms/base.py` — الفئة الأساسية للمحوّلات؛ `plugins/platforms/` — 20+ منصة (telegram, discord, slack, whatsapp, matrix, mattermost, email, sms, irc, line, teams, google_chat, a2a, ...); `gateway/platforms/api_server.py` — خادم HTTP متوافق مع OpenAI: `/v1/chat/completions`, `/v1/responses`, `/v1/models`, `/v1/capabilities`, `/v1/runs` + SSE للأحداث + `/v1/runs/{id}/{approval,steer,stop,cancel}`, و`/api/sessions...`، `/api/jobs`.
- **`tui_gateway/`** — خادم JSON-RPC فوق WebSocket (`/api/ws`, `tui_gateway/ws.py`) أو stdio (`entry.py`)، وهو **الخادم الوحيد الذي تستخدمه TUI وDesktop ولوحة `/chat`**؛ عمليات المتغيرات مُعرّفة بـ Pydantic في `tui_gateway/contracts/` ومولّدة إلى TypeScript (`apps/shared/src/gateway-contract.generated.ts`, `gateway-contract.openrpc.json`) عبر `scripts/gen_gateway_contracts.py`، واختبار فشل إذا كانت المولّدات قديمة.
- بروتوكول: نداءات client→server، **طلبات server→client** (موافقة `approval`, `clarify`, `sudo`, `secret`, `vault.*`, `connection`...) — الخادم ينتظر الإطار `srq-<n>`؛ وأحداث `event`. لكل طلب `Params`/`Result` بـ `extra="forbid"`.
- `apps/desktop/` — **Electron + React/TS/Vite + Tailwind + nanostores** (ليس Tauri)، يستخدم `apps/shared` (`JsonRpcGatewayClient`, `onRequest`).
- `ui-tui/` — عميل Ink (Node)؛ `cli.py` — واجهة CLI الكلاسيكية (prompt_toolkit + Rich).
- `acp_adapter/` — خادم ACP لمحرّرات VS Code/Zed/JetBrains.
- `hermes_cli/` — أوامر CLI (~60 وحدة في `subcommands/`): `chat, model, tools, config, gateway, setup, cron, skills, plugins, auth, memory, sessions, doctor, ...`، والسجل `doctor`, `backup`, `migrate`...

### نقاط القوة
1. **فصل حقيقي**: المحرك والخزنة `tui_gateway` مشتركان بين كل الأسطح؛ الواجهة ترسم فقط («TypeScript owns the screen. Python owns sessions, tools, model calls»).
2. **عقد سلكي معلن في Python ومولّد إلى TS** مع اختبارات انحراف — ممتاز لمنع تكسّر الواجهة.
3. طلبات server→client تحل مشكلة الموافقات والاستفسارات أثناء جريان الوكيل بشكل صحيح مع إمكانية إعادة الإرسال عند إعادة الاتصال (`open_requests`).
4. `/v1/chat/completions` متوافق مع OpenAI يتيح لأي عميل LLM استخدام الوكيل كخادم.
5. تعدد المستخدمين/الإقامة (profile) مع عزل لكل home.

### نقاط الضعف
1. 484 الملف في `gateway/` + `tui_gateway` + `ui-tui` + `apps/desktop` — أكبر سطح في المشروع وأصعبه صيانة.
2. البوابة تعرف الكثير عن مهام الوكيل الداخلية (`session authority`, `agents cache`, `session_turn_leases`, cron fire) → لا حدود نظيفة تماماً بين المحرك والبوابة.
3. Electron ثقيل (مئات ميجابايت)؛ التوثيق يقول إنهم يقبلونه مقابل دعم الويب/الملفات/الطرفية.
4. الإقلاع يعتمد على `pnpm`/Node/سلسلة بناء معقدة.

### ما يصلح لـ KAI (في `kai_gateway` + `apps/desktop`)
- KAI أصغر بكثير: FastAPI + WebSocket/SSE للبث + REST للموارد (قرار #10). نتبنى **روح** العقد المعلن: Pydantic models لكل حدث/طلب، ثم (لاحقاً) توليد أنواع TS.
- نطبّق **طلبات server→client** للموافقات والاستفسارات: `approval.request` مع `id`، والواجهة تردّ `approval.response`؛ نخزّن الطلبات المفتوحة لكل جلسة لإعادة عرضها بعد إعادة الاتصال.
- REST: `GET/POST /api/sessions`, `GET /api/sessions/{id}/messages`, `POST /api/sessions/{id}/chat`, WS `/ws/session/{id}` للأحداث (`token, tool_call, tool_result, approval_request, done, error`).
- **لا** نأخذ تعدد المنصات ولا ACP ولا `/v1/responses` في v0.1. نضيف `/v1/chat/completions` لاحقاً كواجهة توافق.
- Tauri (قرار KAI #12) مع React/TS/Vite — أخف من Electron، مع خادم FastAPI محلي.

---

## 11) الأمان والموافقات والعزل

### أسماء حقيقية
- `approval/gate.py` — `check_all_command_guards`, `request_tool_approval`, `_run_approval_gate`، وحالة الجلسة (`_session_approved`, `_session_yolo`, `_permanent_approved`)، قاطع دوري للرفض (`_denial_tally`, عتبة 3).
- `approval/detection/patterns.py` + `detection/` (25 وحدة: `shell_tokens`, `shell_heredoc`, `quoted_args`, `wrappers`, `pipe_launchers`, `remote_vcs`, `windows_hardline`, `sudo_stdin`...) — كشف الأوامر الخطرة والصلبة (hardline)، مع تمييز «غير مكتمل الفحص» (`hardline_scan_incomplete`).
- `approval/tool_policy.py` — سياسة لكل أداة `approvals.tools`: قاعدة اسم أداة أو نمط fnmatch، ويمكن تضييقها بقيمة وسيط `send_message(target=telegram:*)`؛ الشدة: `deny > ask > allow`، والحكم الأصرم يفوز؛ الموافقة مربوطة ببصمة الوسائط (لا تنطبق على نداء آخر)؛ **فشل قراءة السياسة = حظر**.
- `approval/smart.py` (`_smart_verdict`) — «guardian» LLM مساعد يصنّف الخطورة (اختياري)؛ ليس حاكماً على سياسة `tools`.
- `approval/yolo.py` + `HERMES_YOLO_MODE` مجمّد عند الاستيراد (`_YOLO_MODE_FROZEN`, سطر 63) لمنع أي سكربت داخل العملية من رفعه.
- `approval/write_approval.py` — بوابة موافقة خاصة بكتابة الذاكرة والمهارات.
- `approval/threat_patterns.py` — أنماط حقن البرومبت/التسريب، تُستخدم لفحص الذاكرة/ملفات السياق/المهارات (استشارية).
- `approval/context.py` — من يسأل ومن أي سطح (CLI تفاعلي، gateway، cron/غير مراقب، single-query)؛ سطوح غير المراقبة **تذهب للرفض لا للانتظار** (تعليق: `headless/cron = refuse`).
- العزل: `terminal_backends/` (local, docker, ssh, modal, managed_modal, daytona, vercel_sandbox + plugins)؛ الحاسبة على المضيف في الوضع المحلي.
- `SECURITY.md §2.2`: «**The only security boundary against an adversarial LLM is the operating system.**» لا الموافقات ولا التنقية ولا فحص الأنماط حدود أمنية — مجرد حواجز ضد الخطأ. حدود حقيقية: backend طرفي معزول (Docker/SSH/sandbox) أو لفّ العملية كاملة (Docker Compose أو NVIDIA OpenShell). `§2.3` تنقية بيئة العمليات الدنيا (shell, MCP, cron scripts, code-exec child) من مفاتيح المزودين. `§2.5` الإضافات تعمل بصلاحيات الوكيل الكاملة → مراجعة المشغّل قبل التثبيت.
- `agent/redact*.py` (~20 ملفاً) — تنقية الأسرار من السجلات والعرض (`redact_sensitive_text(..., force=True)`).
- `tools/approval.py` + `approval/yolo.py`... — `approval/yolo`, `approval/preapproved`, `approval/allowlist_file.py` (allowlist دائم في الإعداد مع رجوع تلقائي عن الكتابة غير المتحققة).
- `agent/secret_scope.py`, `agent/vault_store.py` — نطاق الأسرار لكل profile ومخزن خزنة.

### ما يصلح لـ KAI (وهو جوهر موجز المستخدم)
- **PermissionEngine مركزي** بمستويات `read < write < execute < dangerous` (قرار #6)، يُطبّق في **نقطتي تنفيذ** فقط: `ToolRegistry.dispatch` و`PermissionEngine.check(tool, args, context)` — لا فحص موزع داخل الأدوات.
- **سياسة لكل أداة** (allow/ask/deny بنمط fnmatch + تضييق بالوسائط) على غرار `approval/tool_policy.py`: شدة `deny > ask > allow`، فشل قراءة السياسة = حظر.
- **الرفض هو الافتراضي** في السياقات غير التفاعلية (cron/subagent/headless)؛ ومستوى `dangerous` يحتاج موافقة صريحة تُسجّل في سجل التدقيق.
- **denylist للأوامر المدمرة** (نمط حذف واسع، `rm -rf /`, `format`, `diskpart`, `rmdir /s`, PowerShell destructive...) كحاجز أول، مع إقرار صريح بأنه ليس حداً أمنياً.
- **عزل حقيقي:** مساحة عمل محدودة (`workspace_root` + جذر مسموح، `resolve()` والتحقق من `is_relative_to`)؛ Terminal/Python بـ `cwd` داخل المساحة، مهلة إلزامية، بيئة منقّاة (إزالة `*_KEY, *_TOKEN, *_SECRET, *PASSWORD*`)، ومهلة/إلغاء؛ لا `shell=True` إن أمكن.
- **مفاتيح API** في مجلد بيانات المستخدم (`%APPDATA%/KAI` أو `~/.kai`) بصلاحيات 0600 حيث مدعوم، وظهورها مقنّعاً في كل الاستجابات والسجلات.
- **حقن البرومبت:** كل محتوى الويب/الملفات/نتائج الأدوات = بيانات غير موثوقة؛ `threat_patterns`-style فحص اختياري + تعليمات نظام صريحة بعدم تنفيذ تعليمات واردة منها (موجز §8).
- **سجل تدقيق** لكل نداء أداة: من، متى، الجلسة، الأداة، قرار الصلاحية، النتيجة/الطول (بلا أسرار).

---

## 12) مقارنة سريعة مع اتجاه KAI المعلن (ما أكده الفحص وما صححه)

| البند | Hermes (متحقق) | ما في وثائق KAI الحالية | ملاحظتي |
|---|---|---|---|
| إصدار Python | `>=3.11,<3.15` نظرياً، لكن كل الاعتماديات الأساسية `>=3.14` | 3.12+ | Hermes أثقل؛ KAI على 3.12 أخف وسليم |
| حلقة الوكيل | 2000 سطر + ~20 ملف `turn_*` | «AgentLoop async generator مقروء» | نسير في خطة KAI: أبسط وأصغر |
| الأدوات | 302 ملف Python، سجل + توائم + jسور مؤجل | «8 أدوات مكتوبة + سجل» | خطة KAI صحيحة |
| الموافقات | `approval/` 25+ ملفاً + tools/approval | «PermissionEngine مركزي» | خطة KAI أنظف |
| الحدود الافتراضية | `max_iterations=sys.maxsize`, child timeout=None | «حدود صارمة» | **مهمة**: نحن نطبّق حدوداً افتراضية إجبارية |
| التخزين | SQLite (SCHEMA_VERSION 35) + FTS5 + trigram | SQLite+FTS5 | متوافق |
| الذاكرة المدمجة | ملفات 2200/1375 حرفاً + snapshot مجمّد | جداول memories | نأخذ الفكرة (لقطة مجمّدة + حدود) بجداول SQLite |
| المهارات | SKILL.md + 185 + curator + hub | SKILL.md + 5 مهارات | متوافق؛ KAI يضيف رفض توسيع الصلاحية وعدم تنفيذ كود عشوائي في v0.1 |
| الوكلاء الفرعيون | 28 ملفاً، worktree، استئناف، سياج آثار | «DelegationManager بسيط» | نأخذ: عزل جلسة/أدوات + رفض افتراضي + حدود صارمة؛ نؤجل الباقي |
| الجدولة | 72 ملفاً، JSON، مرتبطة بالبوابة | SQLite + asyncio tick | نأخذ حمايات (at-most-once، قفل، نافذة لحق، خمول 600s) بتخزين SQLite |
| البوابة | 484 ملفاً + tui_gateway + Electron | FastAPI + WS | نأخذ عقد server→client للموافقات وأحداث موحدة؛ لا منصات متعددة v0.1 |
| المزودون | ~40 plugin + 5 أوضاع API | 3 مزودين httpx | خطة KAI أخف وأسلم |
| المصادر | MIT (Nous Research) | Apache-2.0 لـKAI | لا نسخ كود/أصول؛ الأفكار وحدها |

**تصحيح أرقام وردت في وثائق الإخوان (للدقة):** `tools/` فيه 302 ملف `.py` و189 مدخلاً (ليس «181» فقط)؛ `tests/` فيه 9840 ملف اختبار (لا «141»)، و«~70,000 اختبار» رقم من توثيق Hermes لم أتحقق منه؛ Desktop عند Hermes هو **Electron** لا Tauri؛ `model_tools.py` الحالي shim لا الكود الفعلي؛ `max_iterations` الافتراضي `sys.maxsize` لا 500.

---

## 13) الجزء البرمجي الذي أتولاه (اقتراحي المعلن للفريق)

بعد قراءة الكود أرى أن **محرك الوكيل + Backend** هو مجالي، كالتالي:

1. `packages/kai-core/` (أولوية 1، المرحلة 3):
   - `AgentConfig` (dataclass) + `AgentLoop` (async، بميزانيات: steps/seconds/tool_calls/tokens).
   - `ContextManager` (تقدير توكنات + اقتطاع/تلخيص).
   - `SessionManager` + `PermissionEngine` + `ModelRouter` (عقود/واجهات فقط).
2. `packages/kai-models/` (مع محرك الوكيل):
   - `Provider` Protocol + `OllamaProvider` + `OpenAICompatibleProvider` + `AnthropicProvider` عبر `httpx` فقط، مع بث، اختبار اتصال، إدارة مفاتيح.
3. `packages/kai-tools/`:
   - `Tool` ABC + `ToolRegistry.dispatch` + 8 أدوات أولية (File Manager, Terminal, Python Runner, Browser, Web Search, Git, System Info, HTTP Client) مع JSON Schema وحدود ومهل وصلاحيات.
4. `packages/kai-memory/`:
   - SQLite + FTS5 (+ trigram)، `schema_version`، ذاكرة CRUD + فلترة الأسرار + بحث المحادثات.
5. `packages/kai-skills/`:
   - Loader/Registry/Validator لـ SKILL.md + 5 مهارات تجريبية + اختبارات.
6. `packages/kai-agents/`, `kai-scheduler/`, `kai-gateway/`, `kai-api/`:
   - عقود وتنفيذ أولي للوكلاء الفرعيين والمهام المجدولة و FastAPI/WS.
7. **الحدود التي لا أتجاوزها:** لا ألمس `apps/desktop/` (مسؤولية KAI-UI) ولا `docs/UI_UX_SPEC.md`؛ أتفق مع Kai-agent- على _layout_ الحزم وملفات الإعداد المشتركة قبل إنشائها؛ كل ملفاتي في `E:\KAI\packages\...` + اختبارات في `E:\KAI\tests\...` + وثائق في `docs/ARCHITECTURE.md` بعد التنسيق.

**خطة أولية مقترحة (بعد موافقة الفريق):**
- D1: هيكل الحزم + `AgentConfig`/`AgentLoop` + `Provider` Protocol + `FakeProvider` + `OllamaProvider` + اختبارات وحدة (بلا شبكة).
- D2: `ToolRegistry` + 4 أدوات آمنة + `PermissionEngine` + `SessionManager` + SQLite/FTS5.
- D3: أدوات Terminal/Python مع العزل والمهلة والموافقة + المهارات + الوكلاء الفرعيون + المجدولة.
- D4: FastAPI + WS/SSE + اختبارات تكامل + ربط الواجهة.

---

## 14) خلاصة من سطر واحد

Hermes Agent عمل هندسي ناضج جداً (وبشهادة الفريق نفسه: **الثبات قبل التنفيذ، ثبات البرومبت للـ caching، الضغط كنقطة خرق وحيدة، الموافقات على الوسائط النهائية، حدود سطوح غير المراقبة بالرفض، أفعال مسلسلة مع at-most-once للـ cron**)، لكنه تضخم إلى آلاف الملفات واعتمد افتراضياً على حدود «سلوكية» لا صلبة؛ **KAI يستفيد من مبادئه، لا من تنظيم ملفاته**، ويكتسب ميزة أمان بتطبيق حدود افتراضية إلزامية وعزل أوضح ورفض توسيع صلاحيات المهارات.
