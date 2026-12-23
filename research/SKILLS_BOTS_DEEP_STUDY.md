# دراسة معمّقة: المهارات (Skills) والبوتات (Bots) في Hermes Agent و oh-my-hermes — وخطة KAI الأصلية

> **نوع الوثيقة:** بحث/توثيق فقط. لم يُعدَّل أي كود ضمن هذه المهمة، ولم يُنفَّذ commit أو push.
> **تاريخ الدراسة:** 2026-12-23.
> **المصدران (مستنسخان محلياً ومحدَّثان):**
> - `E:\KAI\research\hermes-agent` — NousResearch/hermes-agent، رخصة MIT — `HEAD = 8b4caefc3c8939509164394f32bfa74999986ecd`.
> - `E:\KAI\research\oh-my-hermes` — rlaope/oh-my-hermes، رخصة MIT (مع استثناء صريح لشعارات omher والتميمة «Kami») — `HEAD = b73bc07bdb4e62f025471477a0cdcb38642089c1`.
> **منهجية القراءة:** قراءة الملفات من مستودع Git الخاص بكل مصدر (`git show HEAD:<path>` و`git ls-tree`) لأن شجرة oh-my-hermes المحلية جزئية (sparse)، مع العدّ الفعلي للملفات وقراءة الوثائق والكود. كل الأرقام أدناه محسوبة من هذين الالتزامين تحديداً.
> **القيد:** لم يُنسخ أي كود أو نص مهارة أو برومبت أو قائمة بيانات من أيٍّ من المصدرين. ما يلي **فهم للسلوك** ثم **تصميم KAI أصلي** يُكتب من الصفر لاحقاً.

---

## 0) أبرز خمس استنتاجات

1. **مهارات Hermes نظام تشغيل كامل للمعرفة الإجرائية، لا مجرد ملفات تعليمات:** 185 مهارة (43 مدمجة + 142 اختيارية) بصيغة `SKILL.md` متحقق منها، تُنسخ المدمجة إلى `~/.hermes/skills/` ببيانات بصمة، وتُحمَّل على ثلاث مراحل (فهرس النظام ← `skill_view` ← الملفات المرجعية)، مع إنشاء وتعديل ذاتي محكوم (`skill_manage`)، وفهرس/سوق مصادر موثوقة، وقائمة سحب (72 مدخلاً) تمنع التثبيت والتحديث والتحميل.
2. **oh-my-hermes لا يملك محرك مهارات مستقلاً، بل «كتالوجاً مولَّداً + موجّهًا حتميًا + إسقاطاً محمولاً»:** 157 مهارة لـHermes و123 مهارة مسقطة لـ7 مضيفين خارج Hermes، كلها مولَّدة من مصدر واحد (`src/skills/catalog*.py`) مع بوابات انحراف بايتية. التمييز الحقيقي: تصنيف `role/phase/category/quality_tier`، وموجّه حتمي متعدد اللغات (6 حِزم لغة، بلا حزمة عربية بعد) مع بديل BM25 للفهم غير المطابق، وإسقاط مثبّت بمانيفست SHA-256 إلى `.agents/skills` و`.claude/skills`.
3. **«البوتات» تعني شيئين مختلفين تماماً:** في Hermes = (أ) «وكلاء» (Agents/Bot Mode) كل منهم منزل معزول `~/.hermes/profiles/<name>/` بشخصية `SOUL.md` ونموذج ومهارات وذاكرة وصلاحيات وقنوات، و(ب) حسابات منصات مراسلة (34 وثيقة منصة؛ 21 حزمة منصة في `plugins/platforms/`) تُدار عبر بوابة واحدة لكل جهاز مع قفل توكنات بين الوكلاء. في oh-my-hermes = تطبيق سطح المكتب `omher` كعميل لبوابات Hermes فقط؛ لا يشغّل بوتات بنفسه، وما يميزه هو «Thread mode» الذي يقسّم المحادثة الرئيسية إلى خيوط مستقلة (حتى 3) عبر كتل يخرجها النموذج، و«قوالب بوتات» (7 قوالب) تُطبَّق بمهارة `omh-bot-template` بموافقات المستخدم.
4. **الفجوة الأكبر في KAI اليوم ليست في الأمان بل في «تجربة المهارة»:** KAI يملك بالفعل أساساً جيداً (تحقق، إنشاء/حذف، سياسة مصادر ترفض skills.sh وClawHub، قائمة سحب أصلية، جسر تلغرام نواته جاهزة في شجرة العمل). الناقص: مكتبة مهارات أصلية غنية بالعربية، فهرس وأدوات تحميل عند الطلب (`skills_list`/`skill_view`)، كتالوج/تثبيت/تحديث/تعطيل مع إثبات مصدر، توجيه المهارة حسب المهمة، ثم إطار «بوتات KAI» (ملف تعريف لكل بوت: شخصية، نموذج، مهارات، قناة).
5. **البناء الأصلي ممكن وآمن قانونياً:** كلاهما MIT، والأفكار/السلوكيات غير محمية بحق المؤلف؛ المحمي هو التعبير (الكود، النصوص، الشعارات، قوائم البيانات). يجب عدم نقل نصوص المهارات أو أسماء `omh-*`/`ulw-*` أو قائمة السحب الـ72 أو تخطيط كتل `omher-thread`؛ وتُكتب بدائل KAI بلغتها وهوية KAI.

---

## 1) المهارات في Hermes Agent (`8b4caefc`)

### 1.1 التنظيم والأعداد الفعلية

| المسار | العدد | الدور |
|---|---:|---|
| `skills/` | **43** مهارة في **12** فئة | مدمجة، تُنسخ تلقائياً إلى `~/.hermes/skills/` |
| `optional-skills/` | **142** مهارة في **21** فئة | اختيارية/ثقيلة، تُشترى عند الطلب عبر `hermes skills install official/<category>/<skill>` |
| `skills/index-cache/` | 3 ملفات | ذواكر فهارس خارجية: `anthropics_skills_skills_.json` (16 عنصراً)، `lobehub_index.json`، `openai_skills_skills_.json` (فارغ) |
| `scripts/build_skills_index.py` | — | يبني `apps/docs/public/api/skills-index.json` لموقع التوثيق (الإصدار 1) |
| `skills/AGENTS.md` | — | مرجع تأليف المهارات (المدمجة + الاختيارية) |

**توزيع فئات `skills/` (43):** creative 9، software-development 8، productivity 8، autonomous-ai-agents 4، apple 4، research 3، email 2، web 1، social-media 1، note-taking 1، media 1، devops 1.

**توزيع فئات `optional-skills/` (142):** creative 31، mlops 23، research 13، productivity 11، software-development 10، finance 9، devops 7، autonomous-ai-agents 7، security 6، web-development 5، mcp 3، blockchain 3، payments 2، media 2، health 2، gaming 2، social-media 1، smart-home 1، email 1، dogfood 1، data-science 1، communication 1.

**بنية مجلد المهارة:** `SKILL.md` + مجلدات دعم مسموحة فقط: `references/`، `templates/`، `assets/`، `scripts/` (`SKILL_SUPPORT_DIRS` في `agent/skill_utils.py`). المجلدات المستثناة (`EXCLUDED_SKILL_DIRS`) تمنع تسريب ذواكر التشغيل. المهارة المدمجة تُنظَّم تحت `<category>/<skill>/SKILL.md`، والاختيارية مثل `optional-skills/mlops/<skill>/SKILL.md`.

### 1.2 صيغة `SKILL.md` وحقولها

**الحقول الإلزامية/الشائعة عبر 185 ملفاً (عدّ فعلي من الـfrontmatter):**

| الحقل | عدد المهارات | ملاحظة |
|---|---:|---|
| `name`, `description`, `version`, `license`, `author`, `platforms` | 185/185 | أساسية في كل المهارات |
| `metadata` | 180 | يحتوي عادة `metadata.hermes` |
| `dependencies` | 30 | معلوماتية/تشغيلية |
| `prerequisites` | 25 | متطلبات بشرية/بيئية |
| `tags` (أعلى المستوى) | 6 | يُقبل بديلاً عن `metadata.hermes.tags` |
| `triggers` | 4 | عبارات تشغيل |
| `required_environment_variables` | 3 | مفاتيح بيئة مطلوبة |
| `category` (أعلى المستوى) | 3 | يُعكس من `metadata.hermes.category` |
| `toolsets` | 2 | أدوات مرتبطة |
| `title` / `required_commands` / `environments` | 2 لكلٍّ | بيئات/أوامر |
| `when_to_use`, `when_not_to_use`, `setup`, `requires`, `required_credential_files`, `compatibility`, `authors` | 1 لكلٍّ | حقول موضعية/قياسية |

**داخل `metadata.hermes` (حسب `agent/skill_utils.py`):**
- `tags`، `category`، `related_skills` (تُقرأ أيضاً من أعلى المستوى كبديل).
- `config`: إعدادات يطلبها الـskill (قائمة `{key, description, default, prompt}`) تُخزَّن تحت `skills.config.<key>` وتُحقن عند التحميل.
- شروط التفعيل (`_CONDITION_KEYS`): `fallback_for_toolsets`، `requires_toolsets`، `fallback_for_tools`، `requires_tools`، `session_platforms` (بوابة قناة الجلسة، مختلفة عن `platforms` التي هي نظام التشغيل).
- حقول قياسية إضافية (agentskills.io): `compatibility`.

**معايير التأليف الصارمة (`skills/AGENTS.md`):**
- `description` ≤ 60 حرفاً، جملة واحدة تنتهي بنقطة، بلا كلمات تسويقية ولا تكرار لاسم المهارة/الفئة؛ الافتراضي أن الفهرس يعرض 60 حرفاً (`index_desc_limit` قابل للرفع حتى 1024).
- ذكر أدوات Hermes الأصلية بأسماء الـbackticks لا أوامر الصدف (`read_file` بدل `cat`...).
- فحص `platforms:` مقابل الاستيرادات الفعلية (POSIX-only تستوجب تعريف منصة).
- ترتيب أقسام موحّد: `# <Skill> Skill`، مقدمة 2–3 جمل، `## When to Use`، `## Prerequisites`، `## How to Run`، `## Quick Reference`، `## Procedure`...
- تُفرض هذه المعايير باختبارات (`tests/skills/test_authoring_standards.py`).

### 1.3 التحميل والتحقق والبوابات

- **التحليل:** `parse_frontmatter` (في `agent/skill_utils.py`) يزيل BOM، يفصل بين `---`، يحلل YAML، وإن فشل يرجع إلى تقسيم `key: value` سطري.
- **بوابات الأهلية عند العرض/التحميل:** `platforms` (نظام OS)، `environments` (بوابة صلة لا توافق: التحميل الصريح ينجح دائماً)، `apps`، `session_platforms`، الشروط (`requires_*`/`fallback_for_*`)، والمهارات المعطّلة (`get_disabled_skill_names`).
- **مواقع البحث:** `get_skill_search_roots` يشمل skills المحلية (`~/.hermes/skills`)، `skills.external_dirs`، مهارات المشروع (`.hermes/skills` و`.agents/skills` مع **بوابة ثقة للمشروع**: `hermes skills trust/untrust` وحجر صحي للمهارات غير الموثوقة)، ومهارات الإضافات/البوابة (`plugin:skill`).
- **حدود `skill_manage` (`tools/skill_manager_tool.py`):** الاسم ≤ 64 (`^[a-z0-9][a-z0-9._-]*$`)، الوصف ≤ 1024، نص `SKILL.md` ≤ 100,000 حرف (~36k توكن)، ملف دعم ≤ 1 MiB، والمجلدات المسموحة `references/templates/scripts/assets` فقط. `skill_view` يرفض: مسار بحث غير آمن، اسم غير موجود/غامض، منصة غير مدعومة، مهارة معطّلة، مهارة مسحوبة (revoked)، أو ملف مرجعي خارج حدود المهارة.
- **منع الانتحال/الازدواج:** عند تكرار (الاسم + المسار النسبي) في نفس الطبقة يُستبعد من الفهرس مع ملاحظة إعادة تسمية (`unloadable`)، والطبقات مرتبة (`skill_candidate_rank` / `pick_skill_candidate`).

### 1.4 الفهرس والكتالوج والتحميل التدريجي (Progressive Disclosure)

هذا أهم ما يميز تصميم Hermes:

1. **فهرس في رسالة النظام (`agent/prompt_builder.py`):** كتلة `<available_skills>` مجمّعة حسب الفئة: `- name: description` (الوصف مقصوص عند 60 حرفاً افتراضياً مع احترام حدود الكلمات). الفئات البعيدة عن سياق البرمجة تُطوى إلى صيغة `category [names only]: a, b, c` بدل حذفها (كي لا تضيع مهارات أنشأها الوكيل). عند كون الطلب لمرة واحدة (`is_single_query_session`) تُستبدل التعليمات المطوّلة بتوجيه مختصر.
2. **أداة `skills_list(category=None)`** (المستوى الأول): تعيد JSON بالاسم + الوصف + الفئة + الوسوم + الحالة (بلا نص المهارة). تُدمج مهارات الإضافات ومهارات البوابة المُدارة.
3. **أداة `skill_view(name, file_path=None)`** (المستوى الثاني): تُعيد `SKILL.md` كاملاً + `tags` + `related_skills` + `linked_files` (قائمة ملفات الدعم في المجلدات الأربعة) + `readiness` (المتطلبات الناقصة) + `metadata`. تُطبّق المعالجة المسبقة: تعويض `${HERMES_SKILL_DIR}` و`${HERMES_SESSION_ID}`، وتوسيع أوامر الصدف المضمّنة `` !`cmd` `` إن كانت مفعّلة (`agent/skill_preprocessing.py`). عند تمرير `file_path` تُخدم النسخة المرجعية من داخل المهارة فقط (`references/api.md`...). التحميل هو لحظة التفعيل: تُثبَّت تبعيات `deps` عبر `pm.ensure` دون إسقاط المحتوى عند الفشل.
4. **`skill_manage`** (الإنشاء/التعديل): عملية واحدة معلنة هي مصفوفة `operations` بأشكال مستقلة لكل فعل (`additionalProperties:false` لكل شكل)، والأفعال: `create` (مع فئة اختيارية)، `patch` (استبدال جزئي أو إعادة كتابة كاملة بـ`content`)، `write_file`، `remove_file`، `delete` (مع `absorbed_into` لعملية الدمج). الشكل القديم المسطّح يُقبل للتوافق مع السجلات القديمة ولا يُعلن. سجل النجاحات يُدوَّن (`skill_ledger`).
5. **تحديث الفهرس بعد التغيير:** `agent/skills_index_delta.py` يحسب فرق أسماء/أوصاف المهارات بين الرسالة الأولى والحالية ويحقن ملاحظة نظام قصيرة (`added`/`removed`) حتى يعرف الوكيل ما استجد دون إعادة بناء الرسالة.
6. **أوامر الشرطة المائلة والحِزم:** `agent/skill_commands.py` يسجّل لكل مهارة أمر `/<name>`، ويدعم الأوامر المتراكمة (`/a /b`)، والتحميل المسبق `--skills`، والتحميل التلقائي من الإعدادات (`build_auto_load_prompt`). `agent/skill_bundles.py` يدير «حِزم مهارات» (ملفات في مجلد الحِزم) تُستدعى كأمر واحد وتبني رسالة تحميل جماعية.
7. **أدوات مرتبطة:** الأدوات التي تعلنها المهارة عبر `requires_tools`/`toolsets` تظهر/تُخفى في الفهرس حسب توفرها؛ `session_platforms` يخفي مهارة خاصة بمنصة مراسلة عن بقية المنصات.

### 1.5 الإنشاء والحياة والصيانة (Curator / Ledger / Provenance)

- **`tools/skill_ledger.py`** (659 سطراً): سجل تغييرات مع نسخ احتياطية ومحتوى blobs بصمات SHA-256، حد افتراضي 5 MB، وحذف نفايات للملفات الأقدم من ساعة، وأدوار (`curator`, `agent`, `user`) لتحديد من عدّل.
- **`tools/skill_usage.py`** (800 سطراً): حالات المهارة (`active`, `stale`, `archived`)؛ المهارة التي ينشئها الوكيل قابلة للتعديل/الأرشفة، أما المدمجة فمحمية (`is_protected_builtin`). الدمج/الأرشفة بدل الحذف النهائي (`curator` يؤرشف ولا يحذف، ولا يلمس إلا ما أنشأه الوكيل).
- **`tools/skill_linter.py` و`tools/skill_manager_scan.py` و`tools/skills_guard.py`** (1280 سطراً، `SCANNER_VERSION = "skills-guard-v19"`): فحص أمني بنمط تعبيرات لعمليات الكتابة على إعدادات الوكلاء، تسريب بيانات، أوامر خطرة، تثبيت/تعديل ملفات اعتماد، إلخ. تُنتج حكماً `safe` / `caution` / `dangerous`.
- **سياسة التثبيت (`INSTALL_POLICY`):**
  - `builtin`: allow لكل الأحكام.
  - `trusted`: allow لـsafe/caution، **block** لـdangerous.
  - `community`: allow لـsafe فقط، **block** لـcaution/dangerous.
  - `agent-created`: allow لـsafe/caution، `ask` (خطأ للوكيل لإعادة المحاولة بلا المحتوى المُبلَّغ عنه) لـdangerous.
  - قائمة المستودعات الموثوقة (10): `openai/skills`, `anthropics/skills`, `huggingface/skills`, `NVIDIA/skills`, `wandb/skills`, `qdrant/skills`, `pinecone-io/skills`, `makenotion/skills`, `Airtable/skills`, `Shopify/Shopify-AI-Toolkit` (بعضها يحمل توقيع `skill.oms.sig`).
- **حدود الثقة:** المستويات `builtin` / `trusted` / `community` (`tools/skills_hub.py`)؛ `skill_provenance.py` يمنع انتحال المصدر builtin من قبل مدخلات السوق.

### 1.6 المصادر والبحث والتثبيت والتحديث

- **أوامر CLI:** `hermes skills` بفروع: `browse`, `search`, `install`, `inspect`, `audit`, `configure`, `list`, `check`, `update`, `uninstall`, `tap list|add|remove`, `trust`, `untrust`, `publish` (نشر إلى GitHub فقط؛ ClawHub غير مدعوم).
- **المصادر المُبحَث فيها:** فهرس Hermes المركزي (`official`)، `optional-skills` الرسمية (`OptionalSkillSource`)، `github` (بما فيه taps)، `well-known` (`/.well-known/skills/index.json`)، `url` (رابط `SKILL.md` مباشر)، `lobehub`، `browse-sh`.
- **المصدران المرفوضان:** **`skills.sh` و`ClawHub` لم يعودا مصدرين** (`tools/skills_hub_search.py::_UNSEARCHED_REGISTRIES`): يُستبعدان من البحث، وتُرشَّح صفوف الفهرس المخزّنة، وتُرفض الطلبات الصريحة؛ النسخ المثبتة سابقاً تبقى محلياً ولا تُحدَّث. هذا مثبت في التزامات حديثة منها `25d84db1 fix(skills): put revocation ahead of the skills.sh and ClawHub refusal`.
- **قفل التثبيت (`HubLockFile` في `tools/skills_hub.py`):** يسجّل لكل مهارة مثبتة: `install_path` مُتحقَّق منه (يمنع الهروب من المجلد عند إلغاء التثبيت)، المصدر، المعرّف، نسخة/بصمة، تاريخ. تُحفظ المهارة في `~/.hermes/skills/` تحت فئة، وتُدار الملفات المكتوبة عبر بصمات `dir_hash` ومخزون المراجع `.bundled_references.json`.
- **مزامنة المدمج (`tools/skills_sync.py`):** يقارن بصمة كل مهارة مدمجة بمانيفست `.bundled_manifest`؛ يثبّت الجديد، يحدّث غير المعدّل، يحترم تعديلات المستخدم، يتعافى من إعادة التسمية، يحذف المُزال من المصدر، ويدعم `.no-bundled-skills` (يبقي المهارات الأساسية فقط). مهارات `external_dirs` تتقدّم على المدمجة عند نفس الاسم.
- **`optional-skills`:** المصدر يقرأ النسخة الحية من الفرع الرئيسي (مع ذاكرة مؤقتة لأسماء المجلدات)، ويثبّت إلى `~/.hermes/skills/`؛ إلغاء التثبيت/الاسترجاع مُدار عبر `tools/skills_sync_optional.py`.

### 1.7 السحب الأمني (Revocation)

- **الملف:** `hermes_cli/data/revoked-skills.json` — **72 مدخلاً**، كلها بتاريخ `2026-12-23`، بأسباب وإجراءات موحّدة (حملة مهارات خبيثة في ديسمبر 2026: «إن كانت المهارة قد عملت فقد يكون الجهاز مخترقاً؛ غيّر كلمات المرور والمفاتيح من جهاز نظيف»).
- **الآلية (`tools/skill_revocation.py`، 518 سطراً):**
  - قائمة مُشحونة داخل الحزمة + روابط حية (تحديث كل ساعة، وعند محاولة التثبيت كل 5 دقائق، بتنزيل محدود 10 ثوانٍ).
  - المطابقة بـ: مستودع GitHub (`owner/repo`)، بصمة `sha256:`، اسم مهارة، أو معرّف مسجّل (ClawHub/LobeHub/سوق).
  - **الرفض على ثلاثة أسطح:** التثبيت والتحديث (`refuse_install` / `refuse_resolved` / `split_revoked`)، والتحميل (`load_refusal`: المهارة المثبتة المسحوبة تختفي من الفهرسة والتحميل كأنها معطّلة **دون حذف ملفاتها**)، وأوامر الشرطة المائلة (رسالة سبب بدل الصمت — `revoked_command_notices`). لا يمكن الاعتماد على القائمة إن كانت المهارة مثبتة بدون سجل قفل؛ يُربط السحب بمالك القفل (`apply revocation through the hub lock that owns each skill` — `40d09731`).
  - الالتزامات الدالة: `e3725fcb` (رفض عند التثبيت/التحديث/التحميل)، `25d84db1` (السحب قبل رفض skills.sh/ClawHub)، `30d4…`/`40d09731` (ربط السحب بالقفل)، `4af3c8e7` (رسالة السبب في المعاينات).

---

## 2) المهارات في oh-my-hermes (`b73bc07b`)

### 2.1 الأعداد والبنية

| المسار | العدد | الدور |
|---|---:|---|
| `skills/` | **157** مهارة | مهارات Hermes المُدارة (تُسجَّل في `skills.external_dirs` عبر `omh setup`) |
| `agent-skills/` | **123** مجلداً/`SKILL.md` | الإسقاط المحمول لـ7 مضيفين (Claude Code، Codex، Cursor، opencode، OpenClaw، pi، Antigravity) |
| `.claude/agent-skills/` | 123 | نسخة مرآة تُقرأ من Claude Code |
| `.claude/skills/` | 3 | مهارات صيانة للمستودع نفسه (`model-onboarding`, `review-sweep`, `triage-sweep`) |
| `agent-skills/*/references/` | **75** مهارة تحوي مراجع، **214** ملف مرجعي | معرفة تفصيلية تُقرأ عند الحاجة |
| `agent-skills/*/toolkit/` | **12** مهارة تحوي حزمة أدوات، **75** ملفاً | كود مساعد/بيثون للمهارات التي تحتاجه |

**صيغة `SKILL.md` في `agent-skills/` (123 ملفاً):**
- الحقول العلوية: `name`, `description`, `license`, `metadata` في 123/123؛ `compatibility` في 19.
- `metadata.hermes` (123/123) يحمل: `tags`, `category`, `phase`, `role`, `quality_tier`, `related_skills`, وأحياناً `fallback_for_tools`.
- **توزيع الأدوار (`role`):** operator 40، planner 25، reviewer 20، tracker 11، researcher 10، guide 10، memory-keeper 4، handoff-guide 3 (المجموع 123).
- **أبرز الفئات (`category`):** planning 22، operations 14، review 11، research 10، verification 7، materials 5، analysis 5، operator 4، observability 4، strategy 3، maintenance 3، ثم: triage، reliability، optimization، memory، knowledge، github-ops، delivery، connector، clarification، accessibility... (فئات أصغر 1–2).
- **طبقات الجودة (`quality_tier`)** ليست شعارات بل بوابات مخرجات: `workflow-surface-gated` 26، `evidence-gated` 13، `decision-gated` 7، `source-gated` 6، ثم `baseline-comparison-gated`, `security-safety-gated`, `finding-evidence-gated`, `execution-evidence-gated`, `delivery-gated`, `codegraph-gated`... أي أن كل مهارة تعلن نوع الدليل الذي يجعل نتيجتها مقبولة.
- **بنية النص:** مقدمة `# Title`، ثم `## Why This Exists`، `## Do Not Use When`، `## Examples` (أمثلة جيدة/سيئة مع سبب)، `## First Steps`/`## Workflow Lane`، `## When to Use`، `## Strong routing signals` (عبارات إطلاق للموجّه)، `## Catalog Metadata`، ثم `## Quality bar` ومرجع العقد الكامل `references/full-contract.md`. المهارات متعددة اللغات في عبارات الإطلاق («Strong routing signals» تشمل الكورية والروسية...).

### 2.2 الكتالوج الأحادي والمصدر والتوليد

- **المصدر الواحد:** `src/skills/catalog.py` يجمّع بالترتيب: `catalog_definitions.py` (اليدوية) ثم `catalog_feature_surfaces.py` ثم `catalog_harnesses.py` + `native_capability_surfaces.py`، مع `catalog_types.py` و`catalog_portable.py` (تصنيف قابلية النقل) و`catalog_harnesses.py` (عقود بيئات التشغيل).
- **كل شيء مولَّد من هذا المصدر:** ملفات `skills/*/SKILL.md`، `agent-skills/*/SKILL.md`، صفحات الوثائق، جداول التوجيه، وملفات `trigger packs`. توجد **بوابات انحراف (drift gates)** في CI تفشل عند اختلاف بايت واحد بين المصدر والمولَّد (README: «a hundred-plus installable skills generated from one source, routing precision corpora with negative controls, and drift gates that fail CI on a single divergent byte»).
- **تصنيف القابلية للنقل (`catalog_portable.py`):** `portable` (منطق/ملفات/أدوات عادية)، `requires-omh-cli` (يحتاج أوامر OMH المحلية)، `hermes-only` (يحتاج بيئة Hermes أو أدوات إضافاتها؛ يُستبعد من الإسقاط المحمول). أمثلة: `ulw-work` (Agents) و`ulw-loop` (Persistent) محمولان، أما `dag-ulw` (DAG) فـ`hermes-only`.
- **عائلات القدرات (CAPABILITY-TOGGLES):** ست عائلات يمكن تعطيلها دون إلغاء التثبيت: `plan_and_decide`، `learn_and_gather`، `retain_knowledge`، `create_materials_and_visuals`، `delegate_coding_and_ship`، `operate_and_observe` — تُدار عبر سياسة قدرات/أمر محادثة طبيعي.
- **تتبع المنشأ (`docs/SKILL-SOURCES.md` و`skill-source-receipts.json`):** سجل مرجعي للمهارات التي أُعيد بناؤها من منظومات مهارات خارجية: لكل زوج (مهارة، مصدر علوي) `reviewed_ref` (commit) و`license`، وتتبع آلي يفتح قضية عند تغيّر المسارات المرجعية. النص نفسه مكتوب بصياغة OMH («Reconstruction, never copying»).

### 2.3 التوجيه (Router) واختيار المهارة/النموذج

- **الفكرة المعلنة:** «Expert skills on demand… You never call them; the router loads the right ones into the run as tool calls». التوجيه عند OMH طبقتان منفصلتان:
  - **توجيه المهارة/المسار (Workflow routing):** حتمي محلي (ليس LLM): جداول عبارات إطلاق لكل مهارة داخل الكتالوج (+ «Strong routing signals» في نص المهارة)، مُجمَّعة حسب اللغة في `src/routing/trigger_packs/*.json` — **6 حِزم: id (19 مهارة)، ja (20)، ko (120)، ru (48)، vi (18)، zh (20)**؛ لا توجد حزمة عربية منشورة بعد. المحرك في `src/routing/` (أكثر من 45 ملفاً؛ `recommend.py` 6,917 سطراً، `policy.py` 11,726، `route_plan.py` 654): نية → مرشّحون → ثقة/هامش → قرار (توجيه أو استيضاح).
  - **بديل BM25 (`lexical_shortlist.py`, 388 سطراً):** عندما لا تنطبق أي عبارة إطلاق (المستخدم يصف الموقف بكلماته: «keep a note that our API uses snake_case») يرتّب الكتالوج كـ«كيس كلمات» على الاسم + الإطلاقات الإنجليزية + الوصف + `use_when` + `situations`. مهم: **الترتيب ليس اعتماداً**: `candidate_handoff` لا يستخدمه إلا بعد أن يصبح القرار «استيضاح»، فلا يستطيع أن يرسل مهارة بالخطأ.
  - **حواجز الغموض وقياس الجودة (`docs/routing-quality.md`):** بوابة ذهبية في `tests/test_routing_quality.py` تقيس دقة المسارات المعروفة، وسلوك حاجز الغموض (مرشحون محدودون + عتبة ثقة عالية)، وارتداد المدخلات المجهولة ببيانات وصفية صريحة. خط الأساس 100% لحالات `DISPATCH_CASES` وهو «خط أساس انحدار» لا ادعاء عن الإنتاج. تُقرأ مقاييس التعلم محلياً بأوامر مثل `omh learning metrics` (بيانات وصفية بلا نصوص مطالبات).
  - **توجيه النموذج/الفئة (Model routing) منفصل:** لكل مسار عمل فئة (`ultrabrain`, `deep`, `visual-engineering`, `quick`...) تختار (نموذج + جهد استدلال) عند الإرسال، مع سلاسل احتياط (fall-through) عند رفض المزود للنموذج، و`omh model` لاختيار السلسلة، و`omh model-chains set` لإعادة الترتيب. القراران منفصلان: **اختيار النموذج ≠ ملكية تعديل الكود**.
- **ما يميز التوجيه في OMH عن Hermes:** Hermes يترك الاختيار لنموذج يقرأ فهرس `<available_skills>` ويقرر `skill_view` (اختيار نموذجي واسع)، بينما OMH يضيف طبقة حتمية قابلة للاختبار والتدقيق قبل الوصول إلى Hermes (توجيه + استيضاح + مسارات مساعدة للوحات/الوسطاء: `omh chat route`, `omh playbook recommend`, `omh_task_card/v1`).

### 2.4 التثبيت والتحديث والمانيفست

- **التثبيت في Hermes:** `omh setup` يثبّت الـ157 مهارة المُدارة ويسجّل مجلدها في `skills.external_dirs` في إعداد Hermes. ويمكن أيضاً مسار «tap» الخاص بـHermes:
  ```sh
  hermes skills tap add rlaope/oh-my-hermes
  hermes skills install rlaope/oh-my-hermes/skills/omh-routing --yes
  ```
- **التحديث:** `omh update` يكتشف طريقة التثبيت، يرقّي الحزمة/الأداة عبر مثبّتها، ثم **يحدّث المهارات المُدارة وحزمة الإضافات (plugin bundle) وتسجيل Hermes**. قناتا `main` و`release` (`omh update --set-channel main|release`). `omh doctor` للتحقق. لا توجد مزامنة خلفية تلقائية لمهارات الإسقاط المحمول.
- **إسقاط Agent Skills (لـ7 مضيفين):**
  - `omh install --target agents --scope repo` ← يكتب `.agents/skills/<name>/SKILL.md` + نسخة `.claude/skills/` في جذر المستودع، ويفشل مغلقاً خارج مستودع Git.
  - `--scope user` ← يكتب `~/.agents/skills/` + `~/.claude/skills/` (نسختان مستقلتان لا روابط رمزية).
  - `--host` لهدف واحد، `--dry-run` و`--status [--json]` للفحص.
  - **المانيفست `.omh-agent-skills-manifest.json`:** `schema_version: omh_agent_skills_projection/v1`، `catalog_revision` معنون بالمحتوى، `target_dirs`، و`files` (مسار ← SHA-256). الحالة تفصل `projection` (`fresh`, `stale`, `missing`) عن `drift` (`clean`, `locally_modified`, `unknown`) مع `next_action`. التثبيت الصريح يستبدل ملفات المانيفست (ويمسح الملفات المتقاعدة) ولا يستورد تعديلات المستخدم؛ **يرفض** إعادة تثبيت toolkit معدّل. مسارات المانيفست لا تختار وجهة الكتابة.
  - **سكربتات النسخ والتشغيل:** `.claude/install.sh|ps1|manifest.json`, `.cursor/...`, `.codex/...`, `.opencode/...`, `.openclaw/...`, `.pi/...`, `.antigravity/...` — تُشغَّل من جذر المشروع بلا Python أو omh أو شبكة.
  - **مصفوفة المضيفين (`docs/AGENT-SKILLS.md`):** Claude Code (`.claude/skills` مرآة — لوحظ أن `.agents/skills` وحدها لم تُكتشف في 2.1.270)، Codex (`.agents/skills` + `skills/list`)، Cursor، opencode (أداة skill بصلاحيات)، OpenClaw (قد يتفوق مجلد workspace)، pi (يتطلب مشاريع موثوقة)، Antigravity (اكتشاف تدريجي). الوصف في الفهرس 1–1024 حرفاً.
  - **تصنيف النقل:** تسعة مهارات ULW محمولة (`ulw-work`, `ulw-plan`, `ulw-loop`, `ulw-qa`, `ulw-research`, `ulw-perf`, `ulw-context`, `ulw-interview`)؛ `dag-ulw` يبقى Hermes-only.
- **فحص الملاءمة:** `docs/SKILL-EVAL.md` و`src/skills/harness_fit.py` لفحص هل مجلد مهارة يُحمَّل في Hermes/Claude Code/Codex... دون اتصال.

### 2.5 ما يميزها عن مهارات Hermes (خلاصة)

| البُعد | Hermes Agent | oh-my-hermes |
|---|---|---|
| من يكتب المهارات؟ | 185 يدوية (مدمجة + اختيارية) + إنشاء ذاتي وسوق | 157/123 مولَّدة من كتالوج برمجي واحد |
| التصنيف | فئة مجلد + `metadata.hermes` (tags, category, related_skills, conditions) | `category` + `phase` + `role` + `quality_tier` (بوابة دليل) |
| الموجّه | اختيار نموذجي من فهرس `<available_skills>` + `skill_view` | حتمي: إطلاقات متعددة اللغات + BM25 + استيضاح + بوابة ذهبية |
| التثبيت | `hermes skills` (فهرس/سوق/GitHub taps/URL...) + `skills_guard` + قفل + سحب | `omh setup` + إسقاط مثبّت بمانيفست SHA-256 + سكربتات مضيفين |
| التحديث | `hermes skills update` + مزامنة المدمج بالبصمات | `omh update` يعيد توليد/يثبّت الحزمة والمهارات؛ إعادة تثبيت صريحة للإسقاط |
| التوسعة | `references/templates/assets/scripts` + `deps` + إعدادات `config` + حِزم مهارات | `references/` (214 ملفاً) + `toolkit/` (75 ملفاً) + قدرات قابلة للتعطيل |
| السحب الأمني | قائمة 72 مدخلاً + رفض تثبيت/تحديث/تحميل | لا يملك آلية سحب خاصة (يستخدم حماية Hermes) |
| المضيفون | Hermes فقط (مع إسقاط TUI/Desktop/Web) | Hermes + 7 مضيفين آخرين |

---

## 3) «البوتات» في المشروعين

### 3.1 Hermes Agent — معنيان وثلاث طبقات

وثيقة `apps/docs/content/en/user-guide/profiles.md` (§ Agents, running agents, and bots) تفصل بدقة:
- **Agent (سابقاً profile):** منزل Hermes مستقل `~/.hermes/profiles/<name>/` يحوي `config.yaml`, `.env`, `SOUL.md`, `memories/`, sessions, skills, cron, `state.db` (يُعرف بوجود أحد ملفات الهوية: `config.yaml`, `.env`, `SOUL.md`, `profile.yaml`, `auth.json`, `state.db`). لا يجوز تشغيل عمليتين على منزل واحد.
- **Running agent:** العملية التي تستخدم ذلك المنزل.
- **Roster agent (Bot Mode):** الوكيل المعروض كبطاقة مسماة في قائمة Desktop/Webapp مع شعار وعنوان و«محادثة وكيل» دائمة (Bot Chat) ووصف.
- **Messaging bot:** حساب منصة (Telegram/Discord/Slack...) مرتبط عبر البوابة؛ توكنه في `.env` الخاص بمنزل الوكيل.
- **Subagent:** ابن يفوضه `delegate_task` بمحادثة جديدة؛ ليس وكيلاً مستقلاً.

**أ) نظام الوكلاء/البوتات (Bot Mode / Agents):**
- **الإنشاء:** من Desktop/Webapp («+ New agent») أو CLI (`hermes profile create` + أوامر `hermes -p <name> ...` التي تصبح مختصرات مثل `coder chat`). خيارات متقدمة: `Clone from agent` (إعدادات + مهارات + SOUL + ذاكرة)، `Fresh agent`، `Create empty` (بلا المهارات المدمجة)، تثبيت نموذج/مزود خاص، `SOUL.md` مخصص، تفعيل/تعطيل كل مهارة وأداة وخادم MCP على حدة، نسخ مفاتيح API من الوكيل الرئيسي (مفاتيح OAuth لا تُنسخ — كل وكيل يسجّل دخوله).
- **الملفات:** `bots/` (roster_probe, dm_delivery, dm_chain, dm_coordination, dm_outcome, live_delivery, delivery_status, failure_reasons, relay, `desktop/{idle_watch,install,lease,placement,resources,rfb_filter,runtime,sandbox_host,thumbnail,...}`)، `agent/bot_chain.py` (بوابة سلسلة رسائل الوكلاء)، `agent/system_prompt.py` + `agent/prompt_builder.py` (قسم بروتوكول Bot Mode)، `tools/message_agent_tool.py` + `tools/bot_live_delivery.py` + `tools/bot_desktop.py`. الوثائق: `docs/content/en/user-guide/bot-mode.md`، `features/bot-screen.md`، `features/kanban-multi-gateway.md`.
- **التواصل بين الوكلاء:** أداة `message_agent` (تسليم DM عبر مسارات `bots/dm_*` وسجلات تسليم متينة `live_delivery`)، قناة ترحيل بين اتصالات Desktop (`bots/relay.py` بملفات `bot_relay/{roster.json,outbox,claimed,replies}`)، و`hermes peer` للتسليم الدائم بلا سطح مكتب متصل. لكل وكيل «Bot Chat» قانونية دائمة: `/new` فيها يُحوَّل إلى `/compact` بدل فتح جلسة جديدة، والأرشفة تُعتبر تقاعداً.
- **المجموعات والأقسام:** «Group chats» مع `@mentions` وقرارات جماعية، وأقسام (sections) في `ui_meta` تُخزَّن في ميتاداتا الوكيل فتتبع الوكيل عبر الأجهزة؛ إخفاء الوكيل عرضي فقط (الذكر والجداول والجداول الدورية تستمر).
- **المهام الدورية (Routines):** جدولة `cron` لكل وكيل تظهر بجانب محادثته وتُدار من الواجهة (`cron.manage`).
- **Bot Desktop:** شاشة Xfce بلا واجهة لكل وكيل تُعرض عبر RFB (`bots/desktop/*`) — «Agent Screen»؛ «Bot Mode» و«Bot Desktop» مفهومان في `bots/__init__.py`.

**ب) بوتات المراسلة (Messaging bots) والبوابة:**
- **منصات:** `plugins/platforms/` تحوي **21** حزمة منصة: a2a, bluebubbles, buzz, discord, email, google_chat, irc, line, matrix, mattermost, ntfy, photon, raft, signal, simplex, slack, sms, teams, telegram, whatsapp, whatsapp_cloud — إضافة إلى `api_server` (OpenAI-compatible/REST) وwebhooks. وثائق المراسلة في `apps/docs/content/en/user-guide/messaging/`: **34** صفحة (Telegram, Discord, Slack, WhatsApp/WhatsApp Cloud, Signal, Matrix, Teams + Teams Meetings, Email, SMS, IRC, LINE, Feishu, DingTalk, WeCom/WeCom Callback, Weixin, QQ, Google Chat, Mattermost, SimpleX, BlueBubbles, Photon, Buzz, Raft, ntfy, HomeAssistant, Open-WebUI, Webhooks, A2A, MSGraph Webhook, Relay...).
- **بوابة واحدة لكل جهاز تخدم كل الوكلاء:** `gateway/` ضخم جداً (مئات الوحدات: `run_*`, `session_*`, `platform_*`, `authz_mixin.py`, `access_policy_mixin.py`...). الوثيقة: «One gateway per machine serves every agent… connects each agent's own bot tokens and keeps each agent's sessions, memory and config separate». تشغيل وكيل باسمه: `hermes -p research gateway stop/start/status` يتحكم بحياته وحده.
- **توكنات مختلفة وقفل التوكنات:** لكل وكيل `.env` خاص؛ إذا استخدم وكيلان نفس توكن Bot Token تُمنع البوابة الثانية برسالة خطأ تسمّي الوكيل المتعارض — مدعوم لـ Telegram وDiscord وSlack وWhatsApp وSignal (`token locks`). إنشاء البوت: BotFather يدوياً أو زر **Create with QR** في صفحة Messaging → Telegram (ينشئ البوت ويسجّل التوكن)، ووضع «Hermes Cloud Team Gateway» يشارك بوتاً واحداً مع ربط حساب عبر `/link AB12CD`.
- **الأمان والتحكم (بTelegram كمثال، من `messaging/telegram.md`):**
  - `TELEGRAM_ALLOWED_USERS` يظل فعّالاً حتى في المجموعات؛ `PRIVACY MODE` يحدد ما يراه البوت في المجموعات.
  - `telegram.require_mention: true` لقبول المجموعات فقط عند: رد على رسالة البوت، أو `@botusername`، أو `/command@botusername`، أو تطابق `mention_patterns` (تعبيرات نمطية).
  - `exclusive_bot_mentions` لتوجيه الرسالة للبوتات المذكورة فقط عند وجود عدة بوتات في مجموعة؛ `bots_require_mention`؛ `allowed_topics`/`ignored_threads`/`free_response_chats`/`free_response_topics`؛ مواضيع المنتدى (Forum topics) و«Private Chat Topics» (Bot API 9.4) و«Home Channel»؛ `bot_loop_guard` (20 رسالة بوت لكل محادثة كل 5 دقائق، تهدئة 600 ثانية، `max_hops` افتراضي 4)؛ `TELEGRAM_ALLOW_BOTS` = `none|mentions|all`؛ كتم البوت بـ`[SILENT]` مع قواعد صارمة (الرسالة الموجّهة للبوت لا تختفي بل تُستبدل بملاحظة قصيرة).
  - أنماط أخرى: Webhook mode، خادم Bot API محلي للملفات >20MB، تحويل صوتي STT/TTS، إرسال ملفات عبر `MEDIA:`، تسليم Cron إلى مواضيع، مجموعات متعددة البوتات مع توصية `require_mention: true` + `exclusive_bot_mentions: true`.
- **ملاحظة أمنية مصرَّح بها في `SECURITY.md`:** «الحد الأمني الوحيد هو نظام التشغيل»؛ الموافقات والفحص النصي ليست حدوداً أمنية (نفس ما لخّصه KAI-Core في `research/KAI1_HERMES_NOTES.md`).

### 3.2 oh-my-hermes — البوتات عبر `omher` + قوالب البوتات

- **لا يملك OMH تشغيل بوتات خاصة به:** «البوتات» هنا هي ملفات Hermes الشخصية (`~/.hermes/profiles/<bot>/`). تطبيق سطح المكتب **omher** (`apps/omher/`، Tauri؛ ~1,943 ملفاً) هو **عميل** لبوابات Hermes:
  - **الجسر:** `apps/omher/bridge/omher_bridge.py` (بايثون) يستمع على `127.0.0.1` فقط بمنفذ عشوائي ورمز عشوائي 32-hex يُمرَّر في متغير بيئة عند الإطلاق (لا يُكتب لملف)، ويُرفض أي اتصال بلا الرمز (403، مقارنة ثابتة الزمن). التطبيق لا يكلم Hermes مباشرة؛ الجسر يكلم بوابة كل بروفايل عبر JSON-RPC. البروتوكول موثّق في `docs/omher/api.md` (WebSocket، إطار `{id, op, ...params}`).
  - **حدود صارمة (97 قاعدة في `docs/OMHER-BOUNDARY.md` مثبتة باختبارات):** omher لا يرقّع Hermes ولا يكتب في جلسات Slack/Discord؛ لا يجري أي نداء LLM ولا يحمل مفتاح API؛ لا يكتب في ملف البروفايل سوى `display_name` في `profile.yaml` والصورة `assets/avatar.*`؛ لا يبدّل النماذج أو يضيف مهارات؛ إنما **يعرض** ويقود عبر أدوات Hermes نفسها وبموافقة المستخدم (تشغيل/إيقاف/إعادة تشغيل البوابة، إضافة Cron عبر `cron.manage`، إدارة الإضافات عبر `plugins.manage`، تركيب MCP عبر `hermes -p <bot> mcp install|login|remove <name>`، قراءة `SOUL.md` و`memories/MEMORY.md|USER.md`).
  - **الواجهة:** قائمة بوتات («bots Kami, Friren, Juno, Pip...») مع خيوط حية و«Thread mode» لكل بوت، معاينات إجابات داخلية، عناصر تحكم `/new` و`/undo`، ولوحة تفاصيل (Plans) تقرأ سجلات DAG و`subagent.*` من بروتوكول Hermes (بلا كتابتها).
- **Thread mode (أبرز ميزة محادثة في OMH):**
  - الجسر يحقن ملاحظة نظام في محادثة البوت الرئيسية عنوانها `[omher] Open threads:` تحدّد الخيوط المفتوحة (حتى 8 صفوف) وقاعدتين بصيغة كتل محددة: كتلة ```omher-thread {"title": "...", "task": "..."}``` لكل جزء مستقل (بحد أقصى 3 أجزاء في الجولة)، أو ```omher-thread-route {"thread": "<id>"}``` لتحويل رسالة إلى خيط قائم (يتطلب نقرة المستخدم قبل النقل).
  - حدود مضبوطة في الكود: `THREAD_HINT_MAX = 900` حرفاً للملاحظة كاملة (يُختصر إلى `THREAD_HINT_SHORT` عند التجاوز)، `SPLIT_MAX = 3`، `SPLIT_TITLE = 80`، `SPLIT_TASK = 4000`، ومهام الخيوط تُوسم برأس `[omher split]` وذيل يحتوي كلمات المستخدم (حتى 300 حرف). عند إيقاف الوضع ترسل ملاحظة `THREAD_HINT_OFF` ليتوقف النموذج عن إخراج الكتل. ذاكرة الواجهة تحفظ التبديل لكل بوت (تختبره `apps/omher/e2e/thread-entry.spec.ts`).
  - هذا التصميم يعتمد على **تعليمات نصية + وسوم في نص النموذج** (وليست أداة أصلية أو Tool Call)، مع حراسة: لا يتصرف الجسر بالكتل إلا وفق القواعد، والتحويل لخيط قائم لا يحدث إلا بموافقة.
- **قوالب البوتات (Bot Templates):**
  - مهارة `skills/omh-bot-template/SKILL.md` (فئة `operations`، `phase: bot-template`، `role: operator`، `quality_tier: evidence-gated`، `fallback_for_tools: [skill_view]`) تحمل العقد الكامل في `references/full-contract.md` وقائمة **7 قوالب** في `references/templates.md`: `pr-review` (مراجع Pull Requests)، `inbox-triage` (فرز الوارد)، `release-notes` (ملاحظات الإصدار)، `alert-triage` (فرز تنبيهات الطوارئ)، `meeting-to-issues` (محاضر الاجتماعات إلى مهام)، `research-vault` (خزانة بحث ومعرفة)، `channel-watch` (مراقبة قناة).
  - التدفق: معرض «Add bot» في omher ينشئ البوت ثم يرسل `/omh-bot-template <id>` إلى محادثة البوت نفسه؛ المهارة تفحص توفر مهارات القالب أولاً، تعرض خطة (بذرة `SOUL.md`، الجداول التي ستُنشأ **موقوفة**، اقتراحات webhooks/تطبيقات)، تطلب تأكيداً بشرياً واحداً، ثم تكتب الشخصية عبر Hermes وموافقاته وتنشئ الجداول الموقوفة وتقترح الروابط — ولا تشغّل شيئاً تلقائياً.
- **بقية السطح:** `apps/omh-mobile` (167 ملفاً)، `docs/omher/` (api.md, harness-identification.md)، TUI خاص (`omh`)، وتكامل مع محرري الأكواد (Claude Code/Codex...) عبر طرفيات — لكن كل هذا ليس «بوابة مراسلة» خاصة بـOMH؛ المراسلة تبقى عبر إضافات Hermes.

### 3.3 مقارنة سريعة لـ«البوتات»

| البُعد | Hermes Agent | oh-my-hermes (omher) |
|---|---|---|
| ما هو «البوت»؟ | Hermes home معزول + حساب منصة (توكن) | بوت Hermes كما يعرضه omher + قالب شخصية/مهام |
| الشخصية | `SOUL.md` + قدرات/مهارات/أدوات لكل وكيل | قوالب `omh-bot-template` (7) تكتب `SOUL.md` بموافقة |
| النموذج | لكل وكيل مزود/نموذج خاص (أو موروث) | لا يضيف OMH اختياراً خاصاً به؛ يعدّل سلاسل النماذج كطبقة فوق Hermes (`omh model`) |
| القنوات | 21 حزمة منصة + API + Webhooks؛ بوابة واحدة لكل الأجهزة | يستخدم قنوات Hermes كما هي؛ omher سطح مكتب/جوال فوق البوابة |
| تعدد البوتات | غير محدود (بروفايلات) مع قفل توكنات لكل منصة | غير محدود بعدد بروفايلات Hermes المعروضة؛ Thread mode لكل بوت |
| المحادثات الجماعية | مجموعة + @mentions + بوت-لبوت + حراسة حلقات | مجموعات/قنوات هي قنوات Hermes؛ omher يربط سلاسل Slack/Discord كروابط فقط |
| الخيوط | جلسات/مواضيع منتدى/Subagents | Thread mode: تقسيم المحادثة الرئيسية إلى ≤3 خيوط عبر كتل نصية |
| الأمان | allowlists، pairing، موافقات لكل وكيل، قفل توكنات، loop guard | عقد حدود صارم (97 قاعدة) + جسر محلي برمز + لا مفاتيح API فيه |

---

## 4) المقارنة مع KAI الحالي والفجوات

### 4.1 الحالة الفعلية لـKAI (من الشجرة الحالية)

> ملاحظة: أثناء هذه الدراسة أضاف KAI-Core (بإذن Kai1) جسر تلغرام `packages/kai-telegram` وعدّل `README.md`/`README.en.md`/`ROADMAP.md`؛ هذه التغييرات **في شجرة العمل ولم تُلتزم بعد** ولم أغيّرها. عدد الاختبارات الذي أعلنه KAI-Core (185 passed, 2 skipped) لم يُعَد تشغيله في مهمة البحث هذه.

**المهارات في KAI (`packages/kai-skills/kai_skills/`):**
- 5 مهارات مدمجة فقط تحت `builtin_skills/<name>/SKILL.md`: `file-management`, `github-workflow`, `research`, `software-development`, `system-diagnostics`.
- صيغة `SKILL.md`: `name`, `version` (semver), `description` (≤240 حرفاً), `tools` (قائمة أدوات مسموحة **تضيّق فقط** عند تفعيل المهارة), `dependencies` (وصفية), `author`, `license`, `source`/`install_source`, وبقية الحقول في `metadata`.
- التحقق (`loader.py::validate_skill`): الاسم `^[a-z0-9][a-z0-9\-]{1,48}$`، semver، وصف غير فارغ ≤240، تعليمات ≥20 حرفاً، الأدوات يجب أن تكون معروفة، وقائمة `dependencies` نصوص.
- التخزين والتحميل (`registry.py`): يمسح `*/SKILL.md` في مستويين فقط (مدمج ثم `<data_dir>/skills` لإنشاء المستخدم) — **لا يفهم الفئات المتداخلة** `<category>/<name>/SKILL.md`، ولا ملفات مراجع/سكربتات/قوالب.
- المصدر والثقة (`sources.py`): يقبل `builtin`/`local`/`github` فقط، ويرفض `skills.sh`/`ClawHub` (روابط ومعرّفات)؛ يحتفظ بالنسخ المحلية القديمة ويعرض `source_trusted: false`.
- السحب (`revocation.py` + `revoked_skills.json` في مجلد البيانات): **منفَّذ أصلاً** (مخطط KAI خاص، رفض التحميل والإنشاء/الكتابة، إخفاء المهارة المسحوبة دون حذف الملفات، أخطاء قابلة للعرض) — لذلك لا نقترح إعادة بناءه.
- واجهات API: `GET /api/skills` (يشمل `revoked` و`errors`)، `GET /api/skills/{name}`، `POST /api/skills` (إنشاء)، `DELETE /api/skills/{name}`؛ CLI `kai doctor` يعرض المهارات.
- التفعيل: المهارات **لا تُعرض على النموذج كفهرس ولا تُحمَّل عند الطلب**؛ تُمرَّر فقط أسماء مهارات مختارة صريحة في الطلب (`--skill` في `kai chat` أو `skill_names` في REST/WS) فتُحقن تعليماتها كاملة في رسالة النظام بمقطع `## Skill: name (vX)` مقتطع عند **4000 حرف** فقط، وتُضيّق الأدوات إلى اتحاد `tools` المعلنة.

**البوتات/القنوات في KAI:**
- لا يوجد مفهوم «بوت KAI» أو ملفات شخصية متعددة؛ إعداد واحد عام (مزود/نموذج نشط، مساحة عمل، صلاحيات) وذاكرة محادثات مشتركة.
- جسر تلغرام الأصلي الجديد (`packages/kai-telegram`: `client.py`, `config.py`, `security.py`, `bridge.py` + `docs/TELEGRAM.md`): long polling بلا webhook، توكن عبر `KAI_TELEGRAM_TOKEN` أو `telegram.json`، قائمة سماح إلزامية افتراضياً، جلسة KAI مستقلة لكل محادثة (`telegram-<chat_id>`)، أوامر `/start` `/help` `/new`، موافقات أدوات دائماً عبر أزرار Inline مربوطة بصاحب الطلب ومهلة = رفض، تقسيم الردود 4096 وحدة، تنقية أسرار/مسارات/توكن، حالة `update_id` محفوظة. **الحدود الموثقة:** عملية/توكن واحد (لا بوتات متعددة)، لا وسائط، لا أوامر لتغيير النموذج/المهارات، لا مجموعات بذكاء mentions، لا Discord ولا قنوات أخرى، لا Thread mode.
- التخطيط الحالي (`ROADMAP.md`): v0.2 يشمل توجيه النموذج حسب فئة المهمة، مراجعة الذاكرة، DAG/Persistent، Evidence؛ v0.3 Discord/MCP/Webhooks/LSP؛ لا يوجد بند مخصص لمكتبة المهارات أو إطار البوتات حتى الآن (عدا جسر تلغرام المنجز).

### 4.2 جدول الفجوات

| القدرة | Hermes | OMH | KAI اليوم | الفجوة في KAI |
|---|---|---|---|---|
| عدد/ثراء المهارات | 185 | 157+123 | 5 | ❌ مكتبة أصلية شبه غائبة |
| صيغة/تحقق متقدم | frontmatter غني + gates + حدود | metadata موسّع + quality tiers | بسيط (≤240 وصف) | ⚠️ حقول فئات/وسوم/إطلاقات/منصات/مراجع |
| مراجع/سكربتات/قوالب | `references/templates/assets/scripts` | `references/toolkit` | لا | ❌ دعم مجلدات المهارة |
| فهرس في البرومبت + تحميل عند الطلب | ✅ `<available_skills>` + `skills_list`/`skill_view` | ✅ (إسقاطات + توجيه) | ❌ حقن كامل صريح فقط | ❌ **أهم فجوة وظيفية** |
| إنشاء/تعديل بواسطة الوكيل | `skill_manage` محكوم + curator | لا (مولَّد) | API create/delete فقط (بلا أدوات للوكيل) | ⚠️ أدوات مهارة للوكيل + حوكمة |
| كتالوج/تثبيت/تحديث | سوق + taps + قفل + فحص أمني | `omh setup`/`omh install` بمانيفست | لا تثبيت/تحديث | ❌ مثبّت آمن مع إثبات مصدر |
| تعطيل/تفعيل | disabled names + trust | capability families | لا (حذف فقط) | ❌ قائمة تعطيل قابلة للعكس |
| السحب الأمني | ✅ 72 مدخلاً | يعتمد على Hermes | ✅ KAI-native | ✅ منفَّذ — لا يُعاد |
| توجيه المهارة للمهمة | اختيار نموذجي عبر الفهرس | حتمي + BM25 + استيضاح | لا | ❌ موجّه KAI عربي/إنجليزي |
| بوتات متعددة/شخصيات | ✅ بروفايلات + Bot Mode | ✅ عرض/قوالب فوق Hermes | ❌ | ❌ **إطار بوتات KAI** |
| قناة تلغرام | ✅ متقدم جداً (مجموعات/مواضيع/بوتات) | عبر Hermes | ✅ أساسي (long polling) | ⚠️ بوت لكل ملف + مجموعات/إشارات |
| قنوات أخرى | 21+ | عبر Hermes | لا | ❌ Discord لاحقاً (v0.3) |
| مجموعات/بوت-لبوت/خيوط | مجموعات + message_agent + Bot Chat | Thread mode ≤3 خيوط | لا | ❌ لاحقاً (أولوية دنيا) |
| تعدد النماذج لكل بوت | ✅ | سلاسل فئات فوق Hermes | نموذج عالمي واحد | ⚠️ جزء من ملف البوت |

---

## 5) خطة تنفيذ KAI الأصلية (مرتّبة بالأولوية)

> كل ما يلي **تصميم جديد بصياغة وأسماء KAI**؛ لا يُنقل أي كود أو نص أو اسم مهارة/قالب من المرجعين. المسارات المقترحة تحت `E:\KAI` ضمن ملكية كل مساحة وفق `docs/OWNERSHIP.md` (المهارات/الباكإند لـKAI-Core، الواجهة لـKAI-UI، سطح المكتب/الاختبارات الشاملة/الإصدار لـKai-agent-).

### المرحلة P0 — أساس المهارات + مكتبة KAI الأصلية (أسبوع تقريباً)

**1) تطوير `packages/kai-skills`:**
- `kai_skills/loader.py`: دعم بنية `<category>/<name>/SKILL.md` مع إبقاء `<name>/SKILL.md` متوافقاً؛ قراءة مجلدات `references/`, `templates/`, `assets/`, `scripts/` والتحقق من احتواء كل مسار داخل مجلد المهارة ومنع الروابط الرمزية والهروب (`..`). حقول frontmatter جديدة اختيارية: `category`, `tags`, `triggers` (عبارات إطلاق عربية/إنجليزية), `platforms`, `related_skills`, `requires_tools` (معلوماتي), `license`, `author`. إبقاء صلاحية `tools` كتضييق فقط.
- `kai_skills/index.py` (جديد): بناء فهرس خفيف من السجل (اسم، وصف ≤100 حرف، فئة، وسوم، أدوات) وتسلسله بترتيب ثابت للحقن في رسالة النظام ضمن ميزانية (مثلاً 1200 توكن) مع طيّ الفئات الزائدة إلى «أسماء فقط» عند التجاوز.
- `kai_skills/revocation.py`: يبقى كما هو (منفَّذ)؛ يُضاف فقط اختبار تكامل أن المهارة المثبتة الجديدة تُحترم بنفس الآلية.
- `kai_skills/package.py` (جديد): مثبّت آمن محلي/من GitHub:
  - تثبيت من مجلد محلي أو أرشيف ZIP أو مستودع GitHub (`owner/repo@<commit>` مثبت على commit/branch مع سماح صريح بالفرع)، مع رفض `skills.sh`/`ClawHub` عبر `sources.py` الحالي.
  - حماية zip-slip (رفض `..` والمسارات المطلقة والروابط الرمزية)، حدود حجم (مثلاً 200 ملف / 5 MB للمهارة / 1 MB للملف)، فحص `SKILL.md` وحقولها، قراءة/كتابة فقط داخل `<data_dir>/skills/<category>/<name>/`.
  - سجل `<data_dir>/skills_lock.json`: `{name: {source, identifier, commit, sha256, install_path, installed_at, version, trusted}}`؛ التحديث مسموح فقط إذا كان المصدر مُداراً وبصمة المستخدم الحالية مطابقة (وإلا يُطلب تأكيد صريح «سيُستبدل تعديلك المحلي»)؛ الحذف/التراجع عن التثبيت يتحقق أن المسار داخل مجلد المهارات وأن الاسم ليس مدمجاً.
  - `scanner.py` (جديد): فحص ثابت بقواعد KAI أصلية (أوامر خطرة، `curl|sh`، قراءة ملفات اعتماد `.ssh`/`.env`، إرسال بيانات خارجية، إخفاء base64) يعطي `safe/caution/dangerous` ويرفض التثبيت عالي الخطورة افتراضياً.
- `kai_skills/registry.py`: قائمة تعطيل `<data_dir>/disabled_skills.json` (تعطيل/تمكين قابلة للعكس؛ المدمجة تُعطَّل ولا تُحذف)؛ `install`, `update`, `uninstall`, `enable`, `disable`, `catalog` (للمدمجة/المثبتة)، وربط `is_revoked` و`check` معاً.
- `packages/kai-core/kai_core/agent.py` + `prompt.py`: حقن فهرس المهارات في البرومبت، وتسجيل `active_skills` وحالة `skill_loaded` في الأحداث (لا تحميل كامل تلقائي بعد — هذه مرحلة P1).
- `packages/kai-gateway` + `kai-api`: نقاط جديدة `GET /api/skills/catalog`، `POST /api/skills/install` (body: source, identifier/commit)، `POST /api/skills/{name}/update`، `POST /api/skills/{name}/enable|disable`، `GET /api/skills/{name}/files` (قائمة مراجع)، وتوسيع `GET /api/skills/{name}` ليعرض نص/مراجع عند الطلب؛ أوامر CLI: `kai skills list|show|install|update|disable|enable|uninstall|catalog`. تعديل `AppContainer` لتمرير `disabled_path`/`lock_path`.
- `apps/web/src/panels/SkillsPanel.tsx` (KAI-UI): تبويبان «المثبتة» و«الكتالوج»؛ زر تعطيل/تمكين، زر تثبيت (مصدر GitHub/مجلد)، نافذة عرض المهارة ومراجعها، حالة `source_trusted` وشارة المسحوبة، وترجمة ar/en.

**2) مكتبة مهارات KAI الأصلية (16–18 مهارة، محتوى عربي أولاً مع عناوين إنجليزية):**
توضع في `packages/kai-skills/kai_skills/builtin_skills/<category>/<name>/SKILL.md` بعد دعم الفئات، وكل مهارة ≤ 80 سطراً + `references/` عند الحاجة. **عناوين وأهداف مقترحة (صياغة KAI، غير منقولة):**

| الفئة | المعرّف | العنوان (عربي / English) | الهدف | أدوات مقترحة |
|---|---|---|---|---|
| الإنتاجية | `daily-digest` | الموجز اليومي / Daily Digest | تجميع ملاحظات اليوم ومهامه في موجز قصير: ما أُنجز، ما تأجل، أولويات الغد | file_manager |
| الإنتاجية | `week-wrap` | مراجعة الأسبوع / Week Wrap | تلخيص إنجازات الأسبوع وعوائقه ودرس مستفاد وخطة الأسبوع القادم | file_manager |
| الإنتاجية | `learning-plan` | خطة تعلّم / Learning Plan | تقييم مستوى المستخدم ثم خطة أسبوعية بتمارين ومعايير إنجاز | file_manager |
| التواصل | `mail-sorter` | فرز البريد والرسائل / Mail Sorter | تصنيف الرسائل (عاجل/يحتاج رداً/أرشيف) وصياغة مسودات رد تُحفظ للموافقة | file_manager |
| التواصل | `support-reply` | ردود الدعم / Support Reply | رد مهذب دقيق على أسئلة العملاء من قاعدة معرفة محددة، مع قاعدة تصعيد واضحة | file_manager |
| الكتابة | `doc-drafting` | صياغة المستندات / Document Drafting | مسودات خطابات وتقارير وعروض حسب الجمهور والنبرة والطول المطلوب | file_manager |
| الكتابة | `arabic-style` | تحرير النص العربي / Arabic Style | تصحيح لغوي وأسلوبي، تحويل بين الفصحى والعامية مع الحفاظ على المعنى، بلا تشكيل زائد | file_manager |
| الكتابة | `bilingual-review` | مراجعة الترجمة / Bilingual Review | مطابقة عربي↔إنجليزي، جدول مصطلحات موحّد، رصد الحذف/الإضافة | file_manager |
| البحث | `research-brief` | موجز بحثي موثّق / Research Brief | بحث منظم بمصادر وروابط، فصل الحقائق عن الاستنتاجات، تسجيل التناقضات وحدود الثقة | web_search, http_request, file_manager |
| البحث | `meeting-minutes` | محضر اجتماع / Meeting Minutes | تحويل notes إلى قرارات ومسؤوليات ومواعيد ومتابعات قابلة للحفظ | file_manager |
| البيانات | `data-insights` | تحليل البيانات / Data Insights | فحص CSV/جداول عبر Python: تنظيف، ملخص إحصائي، تحذيرات جودة، جداول جاهزة للعرض | python_runner, file_manager |
| البيانات | `report-builder` | بناء التقارير / Report Builder | تجميع تقرير منظم من بيانات مُتحقَّقة إلى Markdown/HTML/PDF مع فهرس ومصادر | python_runner, file_manager |
| التطوير | `code-review` | مراجعة الكود / Code Review | مراجعة تجد الأخطاء أولاً بأدلة (ملف/سطر/أمر)، بلا تعديل إلا بطلب، وقائمة ما لم يُفحص | file_manager, terminal |
| التطوير | `test-authoring` | كتابة الاختبارات / Test Authoring | إعادة إنتاج العلة باختبار فاشل ثم أصغر إصلاح، وتشغيل الاختبارات والإبلاغ عن النتيجة الحقيقية فقط | file_manager, terminal, python_runner |
| التطوير | `bug-isolation` | عزل الأخطاء / Bug Isolation | خطوات تكرار، تضييق السبب، فرضيات مرتبة، تحقق من الإصلاح بأمر فعلي | file_manager, terminal, python_runner |
| التطوير | `project-docs` | توثيق المشروع / Project Docs | README/دليل API من أدلة المستودع الفعلية (ملفات، أوامر، اختبارات) بلا اختلاق | file_manager, git |
| التطوير | `release-notes` | ملاحظات الإصدار / Release Notes | تجميع تغييرات من سجل Git إلى ملاحظات إصدار مصنفة (جديد/إصلاح/أمان) | git, file_manager |
| الملفات | `file-tidy` | تنظيم الملفات / File Tidy | خطة تنظيم مقترحة قبل النقل (بلا حذف)، تنفيذ بموافقات، تقرير بما نُقل | file_manager |

> أسماء المعرّفات مقصودة لتكون عامة/مختلفة عن `omh-*` و`ulw-*` وعن أسماء قوالب OMH. تُراجع نصوصها الـ18 لغوياً (عربي فصيح مبسط) وتُختبر آلياً (حد الوصف، وجود قسم «متى تستخدم» و«خطوات» و«معايير الإنجاز»).

**اختبارات P0:** `tests/unit/test_skill_loader_v2.py` (فئات/مراجع/رفض الهروب)، `test_skill_package.py` (تثبيت/تحديث/تعطيل/إلغاء، بصمات، رفض التعديل المحلي)، `tests/security/test_skill_package_security.py` (zip-slip، روابط رمزية، حجم زائد، مصادر مرفوضة، scanner)، `test_builtin_skills_library.py` (كل مهارة تمرّ `validate_skill` وتُحمَّل؛ العدد المتوقع؛ فحص حدود الميزانية)، `tests/integration/test_skills_api.py`.

### المرحلة P1 — التفعيل عند الطلب وتوجيه المهارات (3–4 أيام)

- **أداتان للوكيل في `kai-tools`/`kai-skills`:** `skills_list()` (فهرس مختصر مختوم ضمن ميزانية) و`skill_view(name, file_path=None)` (يُعيد نص المهارة + قائمة ملفات المراجع؛ `read=true` لا يحتاج موافقة، ويُقيَّد بالمسار داخل مجلد المهارة). تُسجَّلان بأمان `read` فقط، وتُفعَّل المهارة المختارة ضمن `active_skills` فتضيّق أدواتها كما في العقد الحالي (مهارة واحدة نشطة افتراضياً؛ يمكن السماح بأكثر من مهارة صريحة).
- **موجّه KAI (`kai_core/skill_router.py`):** حتمي عربي/إنجليزي: تطبيع عربي (تشكيل/همزات/تطويل)، مطابقة عبارات `triggers` بوزن أعلى، ثم BM25 على الاسم/الوصف/الوسوم/العبارات مع عتبة ثقة وفرق عن التالي؛ النتائج: `load_one` / `suggest` (قائمة ≤3) / `none`. عند الغموض يظهر للمستخدم اختيار (أو حدث `skill_candidates`) ولا تُحمَّل مهارة عشوائياً. المهارات المعطّلة/المسحوبة/غير الموثوقة تُستبعد من الموجّه. اختيار المستخدم الصريح (`skill_names`/`--skill`) يتقدّم دائماً.
- **قرار التصميم:** يظل النموذج قادراً على طلب مهارة عبر `skill_view` من الفهرس؛ الموجّه يوفّر «تحميلاً تلقائياً» اختيارياً في الإعدادات (`skills.auto_route` مفعّل افتراضياً، مع `skill_loaded` event يبين السبب) — وهو أقرب لأسلوب OMH دون التخلي عن حرية Hermes.
- **الميزانية:** فهرس ≤1200 توكن، كل مهارة عند التحميل ≤4000 توكن (مع إشارة لبقية النص في الملف)، ومراجع تُقرأ عند الطلب فقط.
- **اختبارات:** `tests/unit/test_skill_router.py` (حالات عربية/إنجليزية، تعارض، تعطيل، عتبات)، `test_skill_tools.py` (صلاحيات القراءة/الهروب من المسار)، `tests/integration/test_skill_activation.py` (تضييق الأدوات + الأحداث + عدم تجاوز الميزانية).

### المرحلة P2 — إطار «بوتات KAI» (4–6 أيام)

**المفهوم الأصلي:** «بوت KAI» = ملف تعريف شخصي + محادثة دائمة + قناة اختيارية، فوق نفس محرك KAI. لا بروفايلات Hermes منزلية منفصلة ثقيلة؛ تُخزَّن الملفات في قاعدة البيانات و/أو `<data_dir>/bots/<slug>/`:

- **حزمة جديدة `packages/kai-bots/`:**
  - `profile.py`: `BotProfile(id, slug, name, title, description, avatar, persona (SOUL/تعليمات دائمة), provider|null, model|null, skill_names, disabled_skills, allowed_tools|null, workspace_subdir|null, language ("ar"|"en"), approval_policy ("always_ask"|"inherit"), channels, created_at, updated_at)` مع تحقق (slug فريد، طول الشخصية ≤ 8000 حرف، أسماء مهارات موجودة غير معطّلة/مسحوبة، النموذج موجود في المزودين).
  - `store.py`: جداول SQLite في نفس قاعدة بيانات KAI (`bots`, `bot_channels` مع قيود فريدة على `(channel, external_bot_id)` و`(channel, chat_id) -> bot_id`، `bot_sessions` تربط `(bot_id, channel, chat_id)` بجلسة `sessions.id`) مع ترحيل تلقائي.
  - `resolver.py`: يحدد البوت من `bot_id` (الواجهة/CLI) أو من `(channel, external_bot_id)` ثم `(channel, chat_id)`؛ البوت الافتراضي يُنشأ تلقائياً عند الترقية ويستعمل الإعدادات الحالية (توافق كامل مع محادثات KAI الحالية).
  - `persona.py`: تركيب رسالة النظام: تعليمات KAI الأساسية + شخصية البوت + فهرس مهارات البوت (لا كل المهارات) + لغة البوت؛ وتضييق النماذج والمهارات والأدوات المسموحة للبوت.
  - `dispatcher.py`: `BotDispatcher.chat(bot_id, session_key, text, ...)` يبني حلقة وكيل بالسياق الصحيح (نموذج البوت أو النموذج العام، مهارات البوت، مساحة عمل اختيارية داخل مساحة العمل العامة `<workspace>/bots/<slug>` مع سجن المسار)، ويوزّع الموافقات على واجهة البوت (Desktop أزرار أو تلغرام Inline).
  - `templates.py`: قوالب بوتات KAI أصلية تُنشئ بروفايل جاهزاً (مالك القرار: المستخدم يؤكد ويستطيع التعديل قبل الإنشاء) — أمثلة أصلية: «مساعد البريد»، «مراجع الكود»، «باحث المصادر»، «مدير الملفات»، «محرر التقارير»، «مساعد الدعم» (كلها برومبتات KAI أصلية، بلا نقل من قوالب OMH).
- **التكامل مع `kai-api`/`kai-gateway`:**
  - `AppContainer`: `bots` registry، `build_loop(bot_id=...)` أو `chat_once(..., bot_id=None)`، و`chat`/`ws` يمرّان عبر `BotDispatcher`.
  - REST: `GET/POST /api/bots`، `GET/PATCH/DELETE /api/bots/{id}`، `POST /api/bots/{id}/skills` (أو ضمن PATCH)، `POST /api/bots/{id}/templates/apply`، `GET /api/bots/{id}/conversations`؛ WebSocket `/ws/chat` يقبل `bot_id` ويُصدر الأحداث بنفس العقد. حماية: لا يستطيع بوت الوصول لمهارات/أدوات/مزود غير موجود؛ سرقة/تسريب المفاتيح لا تتغير.
  - CLI: `kai bots list|create|show|edit|delete`، `kai chat --bot <slug>`، `kai serve` بدون تغيير، `kai telegram` يقرأ بوتات القنوات.
- **تلغرام متعدد البوتات (تعديل `packages/kai-telegram`):**
  - `config.py`: دعم إعداد جديد `telegram.json` متعدد البوتات `{bots: [{bot_id, token_env|token, allow_users, allow_chats, require_mention, allowed_topics, ...}]}` مع بقاء الصيغة القديمة (توكن واحد = البوت الافتراضي). التوكن لا يُسجَّل ولا يُعرض.
  - `bridge.py`: `MultiBotBridge` يدير Long Polling لكل توكن (asyncio tasks)؛ يوزّع التحديث حسب `external_bot_id`/chat mapping إلى `BotDispatcher`؛ ملف `telegram_state.json` يصبح `{bot_key: {update_id, sessions}}` مع ترحيل. لكل بوت قائمة سماح مستقلة (الافتراضي رفض)؛ الموافقات مربوطة بـ`(chat_id, requester_id, bot_id, approval_id)`.
  - مجموعات (P2 متقدم): `require_mention` (رد/`@bot`/`/cmd@bot`/أنماط KAI)، `exclusive_bot_mentions`، `allowed_topics`، `allowed_chats`، حراسة تكرار (حد رسائل/نافذة + قفزات، مع قيم KAI خاصة) — تُكتب من الصفر.
  - لا أوامر تلغرام لتغيير النموذج/المهارات إلا بطلب صريح لاحقاً؛ تُدار من لوحة KAI.
- **الواجهة (KAI-UI):** `apps/web/src/panels/BotsPanel.tsx` (قائمة بطاقات + إنشاء/تعديل + اختيار قالب)، `components/BotSwitcher.tsx` أعلى المحادثة، ربط `Sidebar` بقائمة بوتات، `types.ts`/`api.ts`، ترجمات ar/en، واختبارات Vitest + E2E.
- **التوثيق:** `docs/BOTS.md` (عربي/إنجليزي مختصر) + `docs/SKILLS.md` (الصيغة، الكتالوج، المصادر، التوجيه) + تحديث README/ROADMAP/ARCHITECTURE.
- **اختبارات P2:** `tests/unit/test_bots_profiles.py` (تحقق الحقول، slug فريد، مهارات معطّلة/مسحوبة مرفوضة)، `test_bot_store.py` (ترحيل + قيود فريدة + عزل جلسات)، `test_bot_dispatcher.py` (نموذج/شخصية/مهارات/أدوات لكل بوت، البوت الافتراضي متوافق)، `tests/security/test_bots_isolation.py` (بوت لا يرى ملفات/جلسات بوت آخر إلا ضمن مساره؛ لا تجاوز صلاحيات بتبديل `bot_id`؛ التوكنات لا تظهر في أخطاء/API)، `tests/unit/test_telegram_multi.py` (تحديث متعدد البوتات، allowlist مستقل، رفض غير المصرح، حالة منفصلة)، `tests/integration/test_bots_api.py`، وتوسيع Playwright E2E.

### المرحلة P3 — لاحقاً (بعد P2)

- **قنوات إضافية عبر واجهة موحدة:** `ChannelAdapter` protocol في `kai-bots` ثم `packages/kai-discord` (long-lived gateway أو interactions) على نفس `BotDispatcher`؛ مصفوفة قنوات في إعدادات البوت.
- **«وضع الخيوط» (Thread mode) لـKAI:** بديل أصلي لا يعتمد على كتلة ```omher-thread```: أداة/حدث `propose_threads` (≤3 عناصر: عنوان + مهمة) يُطلب من النموذج عبر Tool Call اختياري، تظهر بطاقات اقتراح في الواجهة، وبعد موافقة المستخدم تُنشأ محادثات فرعية مربوطة بالمحادثة الأم (`threads` table + `parent_session_id`) وتُرسل المهام إليها؛ لا تنفيذ تلقائي بلا نقرة. هذا يتقاطع مع خطة DAG/Persistent في ROADMAP.
- **أسواق مهارات خارجية** تبقى مرفوضة (skills.sh/ClawHub)؛ إن أُضيف فهرس KAI لاحقاً فليكن GitHub فقط بسياسة `sources.py` + توقيعات/بصمات.

### جدول أولويات التسليم

| الأولوية | العمل | تقدير | الاعتماد |
|---|---|---|---|
| P0 | loader v2 (فئات/مراجع) + فهرس + 18 مهارة أصلية + اختبارات | 3–4 أيام | لا شيء |
| P0 | مثبّت آمن + قفل + تعطيل + فاحص + API/CLI/لوحة المهارات | 3–4 أيام | loader v2 |
| P1 | أدوات `skills_list`/`skill_view` + موجّه عربي/إنجليزي + أحداث | 3–4 أيام | P0 |
| P2 | حزمة `kai-bots` (بروفايل/مخزن/موزّع/قوالب) + API/CLI/UI | 4–6 أيام | P1 (اختياري) |
| P2 | تلغرام متعدد البوتات + مجموعات/إشارات + حدود | 2–3 أيام | `kai-bots` |
| P3 | Discord + وضع الخيوط + مزامنة خلفية/تحديث تلقائي | لاحقاً | P2 |

**ملاحظة مسؤوليات:** أعمال `packages/kai-skills` و`packages/kai-core` و`packages/kai-tools` و`packages/kai-bots` و`packages/kai-telegram` و`packages/kai-api` و`packages/kai-gateway` تقع في مساحة **KAI-Core**، وواجهة `apps/web` في مساحة **KAI-UI**، و`tests/e2e` و`apps/desktop` والتوثيق الجذري/الإصدار في مساحة **Kai-agent-** (وفق `docs/OWNERSHIP.md`). يُنصح بأن يتولى KAI-Core P0/P1/P2-Backend، وKAI-UI لوحة المهارات وواجهة البوتات، وKai-agent- التنسيق والاختبارات الشاملة والتوثيق والإصدار.

---

## 6) التراخيص والاستخدام المسموح

- **Hermes Agent:** رخصة MIT (ملفات `LICENSE` في المستودع) — تسمح بالاستخدام والتعديل وإعادة التوزيع مع حفظ الإشعار. KAI يلتزم بسياسة **الدراسة فقط دون إعادة استخدام**: لا كود، ولا نصوص مهارات، ولا برومبتات، ولا قوائم بيانات (بما فيها `revoked-skills.json` الـ72 ومحتوى الفهرس). الأفكار (الفهرس التدريجي، الأدوات الثلاث، الحوكمة، السحب) تُنفَّذ بتصميم وكتابة KAI الأصلية.
- **oh-my-hermes:** رخصة MIT لحزمتها وأكوادها (`LICENSE`)، لكن README و`apps/omher/THIRD_PARTY_NOTICES.md` ينصان صراحة أن شعارات oh-my-hermes/omher وتميمة «Kami» **أصول علامة تجارية غير مشمولة برخصة MIT**؛ لذلك لا تُستخدم أو تُقارب. KAI لا ينقل: نصوص المهارات الـ157/123، ولا أسماء `omh-*`/`ulw-*`، ولا قوالب البوتات السبعة أو صيغة كتل `omher-thread`، ولا سجل `SKILL-SOURCES`، ولا أي كود من `src/`/`apps/omher`.
- **الالتزام العملي عند التنفيذ:** (1) كتابة نصوص المهارات الـ18 من الصفر بالعربية/الإنجليزية بصياغة فريق KAI؛ (2) عدم استخدام أسماء معرّفات من المرجعين؛ (3) استخدام مخطط KAI خاص للسحب (`revoked_skills.json` الموجود) وليس قائمة Hermes؛ (4) الإبقاء على مستنسخات البحث خارج Git والأرشيف (`research/hermes-agent`, `research/oh-my-hermes` في `.gitignore`)؛ (5) تحديث `research/LICENSE_AND_DEPENDENCY_AUDIT.md` بخط الأساس الجديد `8b4caefc` عند التنفيذ؛ (6) اختبار/مراجعة بشرية لنصوص المهارات قبل الدمج.
- **الخلاصة:** إعادة استخدام **الأفكار والسلوك** مشروعة، والتنفيذ سيكون كتابة أصلية بالكامل مع نسبة الفضل في `NOTICE` للدراسة فقط، بلا أي نقل تعبيري من المرجعين.

---

## 7) المصادر الرئيسية المقروءة

**Hermes Agent (`8b4caefc`):** `skills/AGENTS.md`، `agent/skill_utils.py`، `agent/skill_commands.py`، `agent/skill_preprocessing.py`، `agent/skill_bundles.py`، `agent/skills_index_delta.py`، `agent/prompt_builder.py` (كتلة `<available_skills>`)، `tools/skills_tool.py`، `tools/skill_manager_tool.py`، `tools/skill_manager_scan.py`، `tools/skill_ledger.py`، `tools/skill_usage.py`، `tools/skills_guard.py`، `tools/skill_revocation.py`، `tools/skills_sync.py`، `tools/skills_sync_optional.py`، `tools/skills_hub*.py`، `hermes_cli/skills_hub.py`، `hermes_cli/skill_catalog/*`، `hermes_cli/subcommands/skills.py`، `hermes_cli/data/revoked-skills.json`، `scripts/build_skills_index.py`، `skills/` و`optional-skills/` (185 ملفاً)، `bots/*`، `gateway/*`، `plugins/platforms/`، `apps/docs/content/en/user-guide/{bot-mode.md,profiles.md,multi-profile-gateways.md}`، `messaging/*` (34 صفحة)، `gateway/platform_registry.py`، `tools/message_agent_tool.py`.

**oh-my-hermes (`b73bc07b`):** `README.md`، `docs/{AGENT-SKILLS.md,ADDING-A-SKILL.md,INSTALLATION.md,ARCHITECTURE.md,routing-quality.md,CAPABILITY-TOGGLES.md,SKILL-SOURCES.md,OMHER-BOUNDARY.md,omher/api.md}`، `skills/` (157)، `agent-skills/` (123 + 214 مرجعاً + 75 ملف toolkit)، `src/skills/catalog*.py`، `src/routing/*` و`trigger_packs/*.json`، `.claude/agent-skills/`، `apps/omher/{bridge/omher_bridge.py,src/i18n,THIRD_PARTY_NOTICES.md}`، `skills/omh-bot-template/{SKILL.md,references/templates.md}`، `docs/WORKFLOWS.md`، `LICENSE`.

**وثائق KAI المرتبطة:** `research/OH_MY_HERMES_STUDY.md`، `research/FEATURE_MATRIX.md`، `research/LICENSE_AND_DEPENDENCY_AUDIT.md`، `docs/ARCHITECTURE.md`، `docs/TELEGRAM.md`، `docs/OWNERSHIP.md`، `packages/kai-skills/kai_skills/{loader.py,registry.py,sources.py,revocation.py}`، `packages/kai-core/kai_core/agent.py`، `packages/kai-gateway/kai_gateway/app.py`، `ROADMAP.md`.
