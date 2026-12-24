# أفكار مشاريع GitHub لدمجها في KAI

بحث في GitHub بتاريخ 2026-12-24. الأرقام (النجوم) والتراخيص كما أعادها GitHub API في ذلك الوقت. **كل الاقتراحات مفاهيم/أنماط تُنفَّذ في KAI بكود أصلي**؛ لا يُنسخ كود من مشروع برخصة AGPL/GPL أو بلا ترخيص، وحتى MIT/Apache يُستلهم النمط فقط مع الالتزام بهوية KAI.

## 1. الذاكرة (أعلى أولوية)
| المشروع | النجوم/الترخيص | الفكرة القابلة للدمج في KAI |
|---|---|---|
| [mem0ai/mem0](https://github.com/mem0ai/mem0) | 70.9k · Apache-2.0 | دورة حياة الذاكرة: استخراج حقائق من الجلسة، إضافة/تحديث/حذف، تكرار بدون ازدواج، نطاقات user/session/agent، بحث هجين. KAI لديه نطاقات ومراجعة وFTS؛ الناقص الاستخراج التلقائي وحل التعارض والبحث الدلالي. |
| [getzep/graphiti](https://github.com/getzep/graphiti) | 33.9k · Apache-2.0 | ذاكرة كرسم معرفة زمني (كيانات وعلاقات بصلاحية زمنية). يمكن إضافة «رسم ذاكرة» اختياري في SQLite بجانب الذكريات الحالية: من/إلى/نوع العلاقة/صالح من/إلى. |
| [hindsightai/hindsight](https://github.com/hindsightai/hindsight) | 76.2k · MIT | دورة retain → recall → reflect: تخزين ثم استرجاع ثم تأمل يحوّل التجارب إلى استنتاجات. مناسب لمقترحات KAI الدورية (nudges) بمراجعة بشرية. |
| [letta-ai/letta](https://github.com/letta-ai/letta) | 25.8k · Apache-2.0 | «كتل ذاكرة أساسية» قابلة للتحرير + معالجة خلفية (sleep-time) لدمج الذكريات. KAI يمكنه إضافة كتل شخصية/مشروع يحرّرها المستخدم والوكيل. |
| [topoteretes/cognee](https://github.com/topoteretes/cognee) | 34.2k · Apache-2.0 | خط أنابيب ذاكرة Extract → Cognify → Load يجمع الرسم والمتجهات. فكرة: مشغّل ذاكرة قابل للتوصيل (مزوّدات FTS/رسم/متجهات). |
| [MemTensor/MemOS](https://github.com/MemTensor/MemOS) | 12.7k · Apache-2.0 | طبقات ذاكرة: عاملة/حدثية/دلالية/إجرائية + بحث هجين + نقل مهارات بين المهام. |
| [volcengine/OpenViking](https://github.com/volcengine/OpenViking) | 44k · AGPL-3.0 | قاعدة سياق موحّدة للذاكرة وRAG والمهارات. **فكرة فقط**؛ لا كود بسبب AGPL. |
| [langchain-ai/langmem](https://github.com/langchain-ai/langmem) | 1.8k · MIT | تصنيف الذاكرة: حقائق/تفضيلات/إجراءات (procedural) وتحديثها. |
| [doobidoo/mcp-memory-service](https://github.com/doobidoo/mcp-memory-service) | 2.2k · Apache-2.0 | مزود ذاكرة عبر MCP + REST — KAI لديه سيرفر ذاكرة MCP، يمكن توسيعه بـgraph/reflect. |
| [NirDiamant/Agent_Memory_Techniques](https://github.com/NirDiamant/Agent_Memory_Techniques) | 1.2k · Apache-2.0 | 30 دفتراً لأنماط الذاكرة (buffers، متجهات، رسوم، سياق). مرجع تعليمي لتصميم محرك الذاكرة. |

**اقتراح KAI:** ترقية الذاكرة إلى محرك ثلاثي: FTS (موجود) + متجهات محلية عبر Ollama embeddings + رسم زمني اختياري، مع دورة retain/reflect وكتل ذاكرة أساسية، ومراجعة بشرية قبل أي دمج.

## 2. تعلّم المهارات وهندسة السياق
| المشروع | النجوم/الترخيص | الفكرة |
|---|---|---|
| [ace-agent/ace](https://github.com/ace-agent/ace) | 1.5k · Apache-2.0 | Agentic Context Engineering: حافظ «playbook» يتطور بثلاثة أدوار Generator/Reflector/Curator وتحديثات تفاضلية تمنع تضخم السياق. مناسب جداً لتحسين المهارات في KAI مع موافقة قبل النشر. |
| [affaan-m/ECC](https://github.com/affaan-m/ECC) | 327.6k · MIT | Harness أداء: مهارات + «instincts» (حدوس مستفادة تُحقن حسب المهمة) + ذاكرة + أمان. KAI يمكنه إضافة طبقة حدوس قصيرة تُستنتج من الجلسات الناجحة. |
| [obra/superpowers](https://github.com/obra/superpowers) | 343k · MIT | إطار مهارات ومنهجية تطوير: تخطيط ← تنفيذ ← تحقق. يمكن تحويله لأوامر TUI ومهارات KAI أصلية. |
| [lsdefine/GenericAgent](https://github.com/lsdefine/GenericAgent) | 14.6k · MIT | نمو شجرة مهارات من نواة صغيرة. فكرة: شجرة مهارات KAI (مهارة أم ← مهارات فرعية). |
| [zhayujie/CowAgent](https://github.com/zhayujie/CowAgent) | 48.5k · MIT | وكيل شخصي يتطور ذاتياً بالمهارات والذاكرة. |
| [anthropics/skills](https://github.com/anthropics/skills) | 211k · بلا ترخيص محدد | معيار Agent Skills (`SKILL.md`) — KAI متوافق معه أصلاً؛ لا ننسخ محتواه. |
| [FrancyJGLisboa/agent-skills-platform](https://github.com/FrancyJGLisboa/agent-skills-platform) | 2.4k · MIT | حوكمة دورة حياة المهارة: أدلة، إصدارات، تحقق. |
| [stanfordnlp/dspy](https://github.com/stanfordnlp/dspy) | 39.6k · MIT | تحسين تعليمات/برامج النماذج بالأمثلة والمقاييس — لتحسين نص مهارة KAI تلقائياً قبل اقتراحها للمراجعة. |
| [phuryn/pm-skills](https://github.com/phuryn/pm-skills) | 28.9k · MIT | سوق مهارات عملية؛ فكرة كتالوج مهارات محلي منظم لـKAI. |

**اقتراح KAI:** محرك «playbook + curator» يتعلم من المهام، يقترح تحديثات تفاضلية للمهارة، يقيّمها على مجموعة اختبار، ثم تعتمدها أنت.

## 3. التقييم والمراقبة
| المشروع | النجوم/الترخيص | الفكرة |
|---|---|---|
| [promptfoo/promptfoo](https://github.com/promptfoo/promptfoo) | 28.8k · MIT | اختبار المطالبات والوكلاء وRAG + فحص أحمر أمني. |
| [UKGovernmentBEIS/inspect_ai](https://github.com/UKGovernmentBEIS/inspect_ai) | 3.6k · MIT | إطار تقييم منظم بمهام ومسجلات ونتائج. |
| [comet-ml/opik](https://github.com/comet-ml/opik) | 23.7k · Apache-2.0 | تتبع/تقييم/مراقبة سير عمل الوكلاء محلياً. |
| [AgentOps-AI/agentops](https://github.com/AgentOps-AI/agentops) | 6.0k · MIT | تتبع تكلفة وزمن ومقارنة وكلاء. |
| [langfuse/langfuse](https://github.com/langfuse/langfuse) | 39k · NOASSERTION | منصة مراقبة وتقييم وإدارة مطالبات ومهارات (رخصة غير قياسية؛ مرجع مفاهيم). |

**اقتراح KAI:** مجموعة تقييم محلية `kai bench` (مهام ناجحة/فاشلة، تكلفة، زمن، استخدام أدوات) + سجل تتبع شجري لكل دور + فحص أحمر أمني قبل كل إصدار.

## 4. تشغيل الحاسوب والمتصفح والبيئات المعزولة
| المشروع | النجوم/الترخيص | الفكرة |
|---|---|---|
| [browser-use/browser-use](https://github.com/browser-use/browser-use) | 124k · MIT | أتمتة متصفح قوية بواجهة وكلاء + إدراك بصري. KAI لديه Playwright؛ نضيف «رؤية» للقطات الشاشة وتحديد العناصر بالنص/الصورة. |
| [trycua/cua](https://github.com/trycua/cua) | 37k · MIT | مشغلات computer-use متعددة الأنظمة + صناديق + معايير. |
| [simular-ai/Agent-S](https://github.com/simular-ai/Agent-S) | 13.3k · Apache-2.0 | وكيل يحوس الحاسوب من الشاشة. |
| [NVIDIA/NOCA](https://github.com/NVIDIA/NOCA) | 11.6k · Apache-2.0 | وكيل حاسوب مفتوح لسطح المكتب والمتصفح والطرفية. |
| [e2b-dev/E2B](https://github.com/e2b-dev/E2B) | 15.4k · Apache-2.0 | بيئات تنفيذ معزولة؛ فكرة مزود sandbox قابل للتبديل. |
| [BitMiracle-AI/Dormice](https://github.com/BitMiracle-AI/Dormice) | 1.9k · Apache-2.0 | «SQLite للصناديق»: بديل E2B مستضاف ذاتياً. |

**اقتراح KAI:** طبقة إدراك للقطات (عناصر قابلة للنقر + تحقق بصري) في browser/computer_use، وواجهة مزوّد sandbox موحدة مع Docker المحلي.

## 5. العربية (فرصة تميّز KAI)
| المشروع | النجوم/الترخيص | الفكرة |
|---|---|---|
| [OmarSalah26/Awesome-Arabic-AI](https://github.com/OmarSalah26/Awesome-Arabic-AI) | 354 · Apache-2.0 | فهرس نماذج وأدوات عربية لاختيار نماذج embedding/STT/OCR. |
| [h9-tec/arabic-ai-atlas](https://github.com/h9-tec/arabic-ai-atlas) | 55 · MIT | خريطة منظومة الذكاء العربي + مهارة للوكيل. |
| [anasAsh/Sibawayh](https://github.com/anasAsh/Sibawayh) | 12 · NOASSERTION | مهارة لتحسين الكتابة العربية والتحقق منها قبل الإرسال. فكرة: مهارة KAI أصلية «تدقيق عربي». |
| [test-bit-sys/darja-nlp-kit](https://github.com/test-bit-sys/darja-nlp-kit) | 21 · MIT | معالجة لهجة/عربية عامية — تطبيع لهجات. |
| [KazmaAI/kazma](https://github.com/KazmaAI/kazma) | 11 · MIT | وكيل ذاتي الاستضافة ثنائي اللغة يتذكر ويسأل قبل الفعل. |

**اقتراح KAI:** حزمة عربية أصلية: تطبيع لهجات، تدقيق لغوي قبل الإرسال، embeddings عربية محلية، STT/TTS وOCR عربي — لا يوجد منافس عربي مكتمل في هذه الفئة.

## 6. أولويات الدمج المقترحة
1. **ذاكرة ذكية (2–3 أيام):** embeddings عبر Ollama + حل التعارض + دورة retain/reflect مع مراجعة.
2. **تعلّم المهارات (2–3 أيام):** playbook/curator بفروق محدودة + تقييم قبل الاعتماد.
3. **تقييم ومراقبة (1–2 يوم):** `kai bench` + تتبع شجري + فحص أحمر.
4. **إدراك المتصفح/الحاسوب (2 أيام):** تحليل لقطة الشاشة وتحديد العناصر.
5. **الحزمة العربية (3 أيام):** تطبيع + تدقيق عربي + اختيار نموذج embeddings.

كل بند يُنفَّذ ككود KAI أصلي مع اختبارات ووثيقة، دون إضافة تبعيات ثقيلة إلا بمبرر، مع بقاء العمل المحلي بلا إنترنت هو الافتراضي.
