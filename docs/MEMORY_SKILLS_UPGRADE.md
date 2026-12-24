# KAI Memory & Skills Upgrade — REST/CLI Contract (Wave E)

جميع المسارات تتطلب مصادقة الـ gateway القائمة. كل الميزات الجديدة آمنة افتراضياً حيث ينطبق، ولا تُرجع أسراراً، ولا تغيّر أي عقد قديم (إضافة حقول فقط).

## 1) الذاكرة الذكية

### الإعدادات (settings)
`memory_embedding_model` (افتراضي `nomic-embed-text`؛ فارغ = تعطيل التضمين)، `memory_hybrid_search` (bool، افتراضي true)، `memory_vector_weight` (0..1، افتراضي 0.55)، `memory_conflict_threshold` (0.5..0.99، افتراضي 0.86)، `memory_embedding_base_url` (اختياري؛ افتراضي Ollama `http://127.0.0.1:11434`)، `memory_reflect_enabled` (افتراضي false)، `memory_reflect_days` (1..365، افتراضي 7)، `memory_reflect_limit` (1..20، افتراضي 5)، `memory_graph_enabled` (افتراضي false).

- التضمين محلي عبر Ollama (`/api/embed` ثم `/api/embeddings` fallback) عبر urllib فقط. إن كان Ollama غير متاح: يُرجع البحث FTS بلا فشل، مع cooldown قصير.
- جدول `memory_embeddings(memory_id, model, dim, vector BLOB, updated_at)` (migration 7، حذف متتالٍ). يُحدَّث عند الإضافة/التعديل.
- `GET /api/memories/embeddings/status` → `{"model","hybrid_search","vector_weight","total_memories","embedded","missing","available"}`.
- `POST /api/memories/embeddings/backfill` body `{"limit"?:50}` → `{"model","total","embedded","skipped","failed","available"}`.
- البحث الهجين: `GET /api/memories/search?q=&limit=&scope=` يعيد كل صف بحقول إضافية `score`, `match_type` (`hybrid|keyword|vector`), `scores:{vector,keyword,combined,vector_weight}`. `POST /api/memories/recall-preview` يعيد `search_mode` (`hybrid|keyword`)، `vector_weight`، `graph_relations`، ولكل عنصر `scores` و`match_type` عند توفرها. الوزن: `vector_weight * تشابه جيب التمام + (1 - vector_weight) * درجة الكلمات`.

### التكرار والتعارض
- `POST /api/memories` يستخدم `add_memory_smart`: التطبيع العربي + المسافات؛ التطابق الدقيق (نفس النطاق/المسار/الجلسة) لا يُنشئ نسخة جديدة ويعيد `{"memory": existing, "action":"duplicate", "deduplicated":true, "conflict":null}`. التشابه الدلالي ≥ `memory_conflict_threshold` لا يستبدل شيئاً: يُنشئ الذكرى الجديدة (القديمة تبقى) + صف `memory_conflicts` `pending` + مراجعة `deferred` في طابور المراجعة مع سبب/دليل (`old_memory_id,new_memory_id,similarity,evidence`) ويعيد `action:"conflict"`, `conflict:{...}`.
- `GET /api/memories/conflicts?status=pending|resolved|all` → `{"conflicts":[{"id","kind":"supersede|merge","old_memory_id","new_memory_id","similarity","method","status","resolution","resolved_memory_id","reason","evidence",...,"review_id"}]}`.
- `POST /api/memories/conflicts/{id}/resolve` body `{"action":"keep_old|use_new|merge", "confirm":true, "merged_content"?, "reviewer"?}` → `{"conflict","action","memory","old_memory","lineage"}`. بدون `confirm:true` → 400.
  - `keep_old`: حذف الذكرى الجديدة وإبقاء القديمة. `use_new`: إبقاء الجديدة وإضافة `memory_lineage(new→old, relation="supersedes")`. `merge`: تحديث الجديدة بالمحتوى المدمج وإضافة `relation="merged_from"`. القديم يبقى قابلاً للتتبع في كل الحالات. تعارض محسوم → 409.

### دورة reflect
- `POST /api/memories/reflect` body `{"days"?, "limit"?}` (يتطلب `memory_reflect_enabled=true` وإلا 400 واضح) → `{"ok":true,"source":"reflect","days","created":[review...],"skipped","count","model"}`. يقرأ ملخصات الجلسات/الذكريات/الإيصالات الأخيرة ويرسلها للنموذج؛ المقترحات تُنشأ كمراجعات `deferred` فقط (لا اعتماد تلقائي)، مع سبب يتضمن الدليل، وتُرفض الأسرار. CLI: `kai memory reflect [--json]` و`kai memory backfill [--json]`.

### الرسم المعرفي الزمني
- الجداول: `memory_entities(id,name,normalized_name,kind,created_at,updated_at)`، `memory_relations(id,source_entity_id,target_entity_id,relation_type,source_memory_id,valid_from,valid_to,created_at)`.
- `GET /api/memories/graph?query=&valid_at=&limit=` → `{"query","valid_at","entities":[{"id","name","kind"}],"relations":[{"id","source_entity_id","target_entity_id","source","target","relation_type","source_memory_id","valid_from","valid_to"}]}`؛ يُرجع فقط العلاقات الصالحة عند `valid_at` (افتراضي الآن) (`valid_from <= t` و`valid_to IS NULL OR valid_to > t`).
- `POST /api/memories/graph/extract` body `{"memory_id"?|"text"?}` (يتطلب `memory_graph_enabled=true`) يستخرج كيانات/علاقات مبسطة عبر النموذج ويحفظها مع `source_memory_id`.
- CRUD يدوي: `GET/POST /api/memories/graph/entities`، `DELETE /api/memories/graph/entities/{id}`، `POST /api/memories/graph/relations` body `{"source"|"source_entity_id","target"|"target_entity_id","relation_type","source_memory_id"?,"valid_from"?,"valid_to"?}`، `DELETE /api/memories/graph/relations/{id}`.
- عند `memory_graph_enabled=true` يضيف recall العلاقات الصالحة المرتبطة بالذكريات المسترجعة في `graph_relations` (وتُحقن في سياق الوكيل).

### كتل الذاكرة الأساسية
`memory_blocks_enabled` (افتراضي false). جداول `memory_blocks(id,kind=persona|project|user,title,content,created_at,updated_at)` بحد 2000 حرف ورفض الأسرار.
- `GET /api/memory-blocks` → `{"blocks":[...]}`؛ `POST /api/memory-blocks` body `{"kind","title","content"}` → `{"block":...}`؛ `GET/PATCH/DELETE /api/memory-blocks/{id}` (PATCH يقبل kind/title/content). عند تفعيل الإعداد تُحقن الكتل في سياق الوكيل (سقف 4000 حرف).

### تطبيع عربي
`kai_memory.arabic.normalize_arabic`: إزالة التشكيل والتطويل، توحيد أ/إ/آ/ٱ→ا، ة→ه، ى→ي، ؤ→و، ئ→ي، وتوحيد المسافات. يُستخدم في فهرسة `memories_fts` (triggers + إعادة بناء في migration 7) وفي الاستعلام/البحث LIKE.

## 2) تعلّم المهارات والحدوس

### Curator
- `POST /api/skills/{id}/improve` → `{"ok":true,"draft":{id,name,base_skill,kind:"improvement",description,instructions,status:"pending",...,"diff","base_version","evidence_count","skill"},"diff","skill","base_version","evidence_count"}`. يجمع أدلة الإيصالات/الذكريات، يطلب من النموذج JSON `{description,instructions}`، يحدّ الاقتراح (تعليمات ≤12000 ووصف ≤500)، يرفض الأسرار/عدم التغيير، وينشئ draft في `skill_drafts` فقط (لا يعدّل المهارة). CLI: `kai skills improve <id> [--json]`.
- الاعتماد: `POST /api/learning/drafts/{id}/approve` (أو `/api/skills/drafts/{id}/approve`) مع `reason` يطبّق تحسين المهارة عبر `apply_skill_draft` لمهارات المستخدم فقط (المهارات المدمجة تُرفض)، بعد حفظ النسخة السابقة في `skill_versions`، ويرفع رقم الإصدار. `GET /api/skills/{name}/versions` و`POST /api/skills/{name}/rollback` لاستعادة آخر نسخة محفوظة (مع حفظ الحالية).

### Instincts
الإعدادات: `instincts_enabled` (افتراضي false)، `instincts_max_tokens` (50..4000، افتراضي 500).
جدول `agent_instincts(id,text,tags,scope,status=pending|active|rejected,confidence,evidence_json,created_at,updated_at)`.
- `GET /api/instincts?status=` → `{"instincts":[...]}`؛ `POST /api/instincts` body `{"text","tags"?:[...]|"a,b","scope"?,"status"?,"confidence"?,"evidence"?}` → `{"instinct":...}`.
- `PATCH /api/instincts/{id}`؛ `POST /api/instincts/{id}/review` body `{"decision":"active|rejected|pending"}`؛ `DELETE /api/instincts/{id}`.
- `POST /api/instincts/extract` body `{"limit"?<=10}`: يستخرج مقترحات من المهام الناجحة (receipts) عبر النموذج وينشئها `pending` فقط.
- عند `instincts_enabled=true` يحقن الوكيل الحدوس النشطة المطابقة فقط (وسم يطابق نص المهمة/الوسوم، أو حدس بلا وسوم كعام) مع سقف `instincts_max_tokens` (3 أحرف/توكن تقديرياً) وحد 5 حدوس.
- CLI: `kai instincts list [status] [--json]` و`kai instincts review <id> <active|rejected> [--json]`.

## 3) التقييم المحلي (Bench)
- `GET /api/bench/suites` → `{"suites":[{"id":"local","name","description","categories","tasks":[{"id","name","category","prompt","validator"}]}]}` (الفئات: reasoning, tool_use, memory, arabic, security؛ بلا إنترنت).
- `POST /api/bench/run` body `{"suite":"local","limit"?,"mock"?=true,"model"?}` → `{"ok":true,"run_id","suite","mock","model","score","passed","total","duration_ms","cost_usd","results":[{"id","name","category","prompt","mock","output","passed","validator","detail","error"}],"comparison":null|{"previous_run_id","previous_score","delta","regression","regressed_tasks"}}`. mock=true افتراضي (حتمي بدون شبكة)؛ mock=false يستخدم النموذج المكوّن لمهام النص (أدوات/ذاكرة تبقى حتمية محلية). `regression=true` عند هبوط الدرجة >0.05 أو فشل مهمة كانت ناجحة. النتائج في `bench_runs`.
- `GET /api/bench/runs?limit=&suite=`.
- CLI: `kai bench [--suite local] [--limit N] [--mock|--live] [--json]`. لا يغيّر إعدادات ولا يتصل بمصادر خارجية في وضع mock.
