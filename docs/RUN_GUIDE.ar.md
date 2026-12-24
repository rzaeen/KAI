# دليل تشغيل KAI · كاي

هذا الدليل يشرح كيف تشغّل تطبيق **KAI** على جهاز Windows خطوة بخطوة، مع أوامر النسخ من المصدر للنظام نفسه.

> **باختصار:** شغّل الخادم أولاً (`kai serve`)، ثم افتح تطبيق سطح المكتب أو المتصفح على `http://127.0.0.1:8765`. لا تحتاج أي مفتاح API إذا استخدمت نموذجاً محلياً عبر Ollama.

---

## 1) المتطلبات

| المتطلب | ملاحظة |
|---|---|
| Windows 10/11 | التطبيق يعمل أيضاً على لينكس وماك من المصدر |
| Python 3.11 أو أحدث | مطلوب لتشغيل المحرك |
| Node.js 20 أو أحدث | مطلوب فقط لبناء واجهة الويب من المصدر |
| Ollama | اختياري للنماذج المحلية، وهو الأسهل والأكثر خصوصية |
| نموذج يدعم استدعاء الأدوات | مثل `qwen2.5:3b` أو `qwen4:35b-a3b-120k` |

للتحقق من Ollama والنماذج المتوفرة:

```powershell
ollama list
```

---

## 2) أسرع طريقة للتشغيل على جهازك

### الطريقة الأولى: تطبيق سطح المكتب (KAI Desktop)

1. تأكد من أن Ollama يعمل (عادةً يعمل تلقائياً في الخلفية). للتحقق:

   ```powershell
   kai doctor
   ```

   يجب أن تظهر رسالة `[OK] ollama: Connected`.

2. شغّل خادم KAI في نافذة طرفية:

   ```powershell
   kai serve --host 127.0.0.1 --port 8765
   ```

   اترك هذه النافذة مفتوحة أثناء استخدام البرنامج.

3. شغّل تطبيق سطح المكتب من مجلد المشروع:

   ```powershell
   .\apps\desktop\src-tauri\target\release\kai-desktop.exe
   ```

   أو إن كان المُثبّت جاهزاً:

   ```powershell
   .\apps\desktop\src-tauri\target\release\bundle\nsis\KAI_0.1.0_x64-setup.exe
   ```

4. اختر النموذج من القائمة العلوية، ثم اكتب رسالتك واضغط **Enter**.

### الطريقة الثانية: المتصفح مباشرة

بدلاً من تطبيق سطح المكتب، افتح المتصفح على:

```text
http://127.0.0.1:8765
```

أو شغّل الخادم مع فتح المتصفح تلقائياً:

```powershell
kai serve --open
```

---

## 3) اختيار النموذج

### نموذج محلي عبر Ollama

```powershell
kai models list
kai models active ollama:qwen2.5:3b
```

أو اختر النموذج مباشرة من شارة النموذج في الصف العلوي لصندوق الإدخال. إذا لم تختر نموذجاً، يختار KAI أول نموذج محلي متاح عند التشغيل.

### نموذج سحابي

من الواجهة:

1. افتح **النماذج** من رف الأيقونات (أيقونة النماذج).
2. اضغط **إضافة مزود**.
3. اختر المزود: OpenAI أو OpenRouter أو Anthropic أو نقطة نهاية مخصصة.
4. أدخل مفتاح API واضغط حفظ.

تُحفظ المفاتيح في مجلد بيانات KAI على جهازك فقط، ولا تُكتب في المستودع ولا تظهر في واجهات API.

---

## 4) التثبيت من المصدر

هذه الخطوات مطلوبة إذا أردت تشغيل المشروع من نسخة GitHub أو تعديل الكود.

### 4.1 جلب المشروع

```powershell
git clone https://github.com/rzaeen/KAI.git
cd KAI
```

### 4.2 تجهيز بيئة Python

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

إن منع PowerShell تشغيل السكربت، نفّذ مرة واحدة في النافذة الحالية:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
```

ثم ثبّت حزم KAI:

```powershell
pip install -e packages/kai-core -e packages/kai-models -e packages/kai-memory `
            -e packages/kai-tools -e packages/kai-skills -e packages/kai-agents `
            -e packages/kai-scheduler -e packages/kai-gateway -e packages/kai-telegram `
            -e packages/kai-channels -e packages/kai-bots -e packages/kai-api
```

### 4.3 بناء واجهة الويب

```powershell
cd apps\web
npm install
npm run build
cd ..\..
```

### 4.4 التشغيل

```powershell
kai serve --open
```

أو استخدم السكربتات الجاهزة:

```powershell
.\scripts\install.ps1
.\scripts\dev.ps1
```

### 4.5 بوت تلغرام (اختياري)

للتحدث مع KAI من تلغرام على جهازك، أنشئ بوتًا عبر [@BotFather](https://t.me/BotFather) ثم استخدم قسم **الربط** داخل التطبيق (الخطوات في 4.6) أو شغّل الجسر من الطرفية:

```powershell
$env:KAI_TELEGRAM_TOKEN = "123456789:ABCdef..."
kai telegram --allow-user 123456789
```

البوت لا يستجيب لأي شخص خارج قائمة السماح، وأي كتابة أو أمر يتطلب موافقتك بأزرار الموافقة/الرفض داخل تلغرام. الدليل الكامل: [TELEGRAM.md](TELEGRAM.md).

**تعدد البوتات والمجموعات (متوفر الآن):** يمكنك تسجيل بوتات إضافية (حتى 20 بوتاً إضافياً مع البوت الافتراضي) عبر REST `/api/telegram/bots` أو CLI، ولكل بوت توكنه وقائمة سماحه وجلساته وملف حالته ومهمة polling مستقلة داخل `kai serve` (أمر `kai telegram` المفرد يشغّل البوت الافتراضي فقط):

```powershell
kai telegram bots list
kai telegram bots add support --name "Support" --token "123456:ABC..." --allowed-user 111 --enable
kai telegram bots update support --bot-profile helper   # ربط اختياري ببوت KAI مع رجوع للافتراضي
kai telegram bots test support
```

قواعد المجموعات (Mention/entities أو رد على البوت أو الأوامر، تجاهل البوتات والتكرار، حد 20/دقيقة لكل دردشة/مستخدم، مواضيع `thread_id`) تُفعّل تلقائياً عند معرفة هوية البوت من `getMe` عبر `kai serve`. البوتات الإضافية لا تُدار من لوحة «الربط» بعد، بل عبر REST/CLI فقط. لا تُظهر REST/CLI التوكنات أبداً (`token_set`/`last4` فقط).

### 4.6 ربط تلغرام من داخل التطبيق (قسم «الربط والتكاملات»)

لم تعد بحاجة لطرفية ثانية: يمكنك إدارة البوت من التطبيق مباشرة.

1. شغّل الخادم: `kai serve --open` (أو `kai serve` مع تطبيق سطح المكتب).
2. من رف الأيقونات افتح **الربط** (أيقونة الربط)، ثم بطاقة **تلغرام**.
3. الصق توكن BotFather في حقل التوكن (يُخفى ولا يُعاد عرضه أبداً بعد الحفظ)، وأدخل معرّف حسابك في «معرّفات المستخدمين المسموحين». **إن تركت القائمة فارغة فلن يرد البوت على أحد**.
4. اضغط **اختبار الاتصال** للتأكد من صحة التوكن (يرجع اسم البوت و`@username`)، ثم فعّل مفتاح **التشغيل** واحفظ.
5. ما دام `kai serve` يعمل والقناة مفعّلة (`enabled=true`) مع توكن محفوظ، يعمل الجسر تلقائياً ويتوقف عند إغلاق الخادم.
6. إذا راسل البوت حساب غير مسموح، يظهر طلبه في «طلبات تحتاج سماحاً» مع زر **«سماح»**؛ اضغطه لإضافة الحساب إلى القائمة. زر **«قطع الاتصال»** يوقف البوت ويمسح التوكن المحفوظ بعد تأكيد.

لا تشغّل `kai telegram` في الطرفية بنفس التوكن في الوقت نفسه (تعارض polling، وينطبق على كل بوت إضافي كذلك). لوحة «الربط» تدير البوت الافتراضي فقط؛ إدارة البوتات الإضافية وقواعد المجموعات وربط KAI bot متاحة عبر REST/CLI. القنوات الأخرى (Discord وWhatsApp وغيرها) تظهر كبطاقات «قريباً» فقط ولا تعمل بعد. التفاصيل الكاملة: [CONNECTIONS.md](CONNECTIONS.md).

### 4.7 خادم MCP لذاكرة KAI (اختياري)

يتضمن KAI خادم MCP محلياً أصلياً عبر **stdio** يتيح لك ولأي عميل MCP آخر البحث في ذاكرة KAI وإضافة ذكريات نشطة (وفق موافقات KAI). يعمل من `kai.db` فقط بلا shell أو شبكة:

```powershell
# فحص سريع / تشغيل يدوي عبر stdio (يتوقف بانتظار JSON-RPC على المدخل)
python -m kai_tools.mcp_memory_server --help
kai mcp-memory --help

# أضفه كخادم stdio داخل KAI (أو من حقل «أمر/وسائط» في لوحة الأدوات → خوادم MCP)
kai mcp add kai-memory --command python --arg=-m --arg=kai_tools.mcp_memory_server --transport stdio
# أو إن كان أمر kai في PATH:
kai mcp add kai-memory --command kai --arg mcp-memory --transport stdio
```

- الخادم يتبع مجلد بيانات KAI (`KAI_DATA_DIR`)، أو مرّر `--data-dir PATH` ضمن الوسائط، أو اضبط `KAI_DATA_DIR` في `env` الخاص بالخادم إذا كان KAI يعمل بمجلد بيانات مخصص.
- الأدوات: `memory_search` (قراءة FTS مع `kind`/`scope`/`limit` حتى 50)، `memory_add` (يتطلب موافقة `execute`؛ `content` ≤4000 و`kind` ≤64 و`source` ≤200، يضيف ذكرى نشطة فوراً ويرفض الأسرار)، `memory_summary` (قراءة فقط) و`memory_get`.
- لا يعيد المحتوى المخزّن أو المسارات داخل الأخطاء، وحد السطر/الرد 2MB. راجع [README.md](../README.md) و[ARCHITECTURE.md](ARCHITECTURE.md).

### 4.8 النسخ الاحتياطي والاستعادة والاسترداد (مهم قبل الترقيات)

- **نسخة احتياطية بأمر واحد (أوقف KAI أولاً):**

```powershell
kai backup "D:\KAI-Backups\kai-backup.zip"
# أو لمجلد بيانات مخصص:
kai --data-dir "D:\KAI-Data" backup "D:\KAI-Backups\kai-backup.zip"
```

  الأرشيف ZIP بصيغة `kai.backup.v1` مع `manifest.json` وبصمات SHA-256؛ يشمل **ملفات `*.db` في جذر مجلد البيانات** (`kai.db` و`plans.db` و`scheduler.db` وأي `tasks.db` قديم) و`settings.json` و`mcp.json` بعد حذف `headers`/`env`. **لا يشمل** `telegram.json` ولا `providers.json` (الأسرار تبقى محلية ولا تُنسخ) ولا `telegram_state*.json` ولا مجلد `skills/` ولا `workspace/` ولا المرفقات؛ أعد إدخال توكن تلغرام ومفاتيح المزودين وترويسات MCP بعد الاستعادة. الأرشيف غير مشفّر وقد يحوي محادثات وذكريات ومهاماً حساسة، فاحفظه في مكان آمن.

- **الاستعادة (تستبدل قواعد البيانات/الإعدادات المستوردة فقط):**

```powershell
kai restore "D:\KAI-Backups\kai-backup.zip" --yes
```

  `--yes` إلزامي؛ بدونه يرفض الأمر (رمز خروج 2) ولا يلمس أي ملف. يتحقق الأمر من البنية والبصمات والأحجام و`PRAGMA integrity_check` قبل الكتابة، ثم يستبدل الملفات عبر مجلدات مؤقتة مع تراجع عند الفشل (بما في ذلك ملفات SQLite الجانبية `-wal`/`-shm`/`-journal`). لا يحذف الملفات غير الموجودة في الأرشيف مثل `providers.json` أو `telegram.json` أو `skills/`، ولا يتحقق من أن البوابة متوقفة، لذا **أوقف KAI قبل الاستعادة**.

- **الاسترداد بعد توقف مفاجئ:** عند تشغيل KAI من جديد تُعلَّم الخطط والأهداف التي كانت قيد التشغيل أو في الانتظار بحالة `interrupted` مع سبب مسجّل؛ تبقى العقد المنجزة والجولات المحفوظة. لا يوجد استئناف تلقائي: استأنف يدوياً:

```powershell
kai plan resume 1          # يعيد تشغيل خطة محفوظة/مقاطعة من البداية
kai goal resume 1          # يكمل هدفاً مقاطعاً/متوقفاً من الجولة التالية
kai goal pause 1           # إيقاف مؤقت عند حد الجولة
kai goal stop 1            # إيقاف نهائي
```

  كما يتوفر `POST /api/plans/{id}/resume` و`POST /api/goals/{id}/resume`. واجهة الخطط/الأهداف الحالية لا تعرض حالة `interrupted` ولا زر استئناف بعد. المهام المجدولة النشطة تستعيد موعدها المحفوظ دون إعادة تشغيل مزدوجة، والمحاولة التي قوطعت أثناء التنفيذ تُسجَّل `interrupted` ولا تُعاد تلقائياً (at-most-once). حالة الاسترداد (`recovery_report`) تظهر ضمن `GET /api/system`.

- **أدلة الإنجاز بعد إعادة تحميل المحادثة:** تُحفظ الأدلة المنقّاة مع الجلسة/الرد النهائي في `session_evidence` وتُعاد عبر `GET /api/sessions/{id}` (`evidence_status` و`evidence` و`evidence_runs`) بعد إعادة تشغيل الخادم؛ الجلسات القديمة بلا أدلة تعمل وتعيد قيماً فارغة. شريط الدليل في الواجهة ما زال يعتمد على البث الحي فقط ولا يُعاد رسمه بعد إعادة تحميل الصفحة.

### 4.9 CLI وTUI الاحترافية (أوامر الطرفية الجديدة)

أصبح بإمكانك تشغيل KAI كتجربة طرفية كاملة بدل أوامر متفرقة:

```powershell
kai                          # داخل طرفية تفاعلية (TTY): يفتح TUI كاملة بشعار KAI
kai --help                   # مساعدة عربية/إنجليزية مجمعة بهوية KAI (شعار + مجموعات + إصدار)
kai help config              # مساعدة أمر محدد (وكذلك kai config --help)
kai tui                      # فتح TUI صراحةً؛ خارج TTY يعرض لقطة نصية آمنة بدل التعليق
kai tui --snapshot --screen dashboard --plain --width 100 --height 32
kai status                   # لوحة حالة حقيقية للقراءة فقط (أضف --json)
kai setup --check            # فحص Ollama والنماذج دون كتابة أي ملف
kai setup --model ollama:qwen2.5:3b   # تعيين النموذج الافتراضي (أو اختيار تفاعلي داخل TTY)
kai tools                    # الأدوات المسجّلة وصلاحياتها (read / execute)
kai memory stats             # إحصاءات الذاكرة؛ أو: memory search "استعلام" / memory list
kai config show              # الإعدادات الفعلية مع إخفاء القيم الحساسة
kai config set theme light   # تعديل مفتاح مسموح فقط مع تحقق قبل الحفظ
kai completion powershell    # سكربت إكمال للطرفية (powershell أو bash أو zsh)
kai tasks                    # المهام المجدولة الحقيقية (وكذلك kai schedule)
kai connections              # حالة القنوات محلياً (دون توكنات؛ القنوات المتاحة وغير المتاحة)
kai gateway                  # هل البوابة تعمل؟ فحص قصير لـ /api/health
kai logs --lines 50          # آخر أسطر ملف سجل محلي إن وُجد
kai update --check           # فحص إصدار أحدث فقط؛ لا يثبّت أي شيء
kai update --install --yes   # تنزيل الحزمة والتحقق من checksum واستخراج آمن إلى <data_dir>/updates/<version> (لا يستبدل التثبيت الجاري)
```

- **المساعدة والألوان:** `kai --help` و`kai help <command>` يعرضان مجموعات (البدء، الوكيل، الأتمتة، التكاملات، البيانات والاسترداد، الخدمة) بعرض مناسب للطرفية وبلا إيموجي. الخيارات العامة `--data-dir` و`--workspace` و`--no-color` (أو متغير `NO_COLOR`) و`--quiet` تُقبل قبل الأمر أو بعده.
- **TUI:** لوحة افتتاح بشعار KAI ومجموعات الأدوات والمهارات الحقيقية، ونموذج/سياق/Ollama/مساحة عمل وشريط حالة؛ شاشة محادثة ببث Markdown وأدوات ومخرجات ونافذة موافقة أمنية؛ شاشة محدّد أدوات لكل جلسة (`tool_allowlist`) لا تغيّر السجل أو الإعدادات المشتركة. أوامر داخلية عبر `/help` تشمل `/new` و`/status` و`/sessions` و`/resume` و`/model` و`/tools` و`/skills` و`/memory` و`/goal` و`/cron` و`/background` و`/queue` و`/stop` و`/diff` و`/snapshot` و`/rollback` و`/save` و`/usage` و`/compress` و`/steer` و`/update` و`/quit`.
- **حدود بصراحة:** حلقة TTY التفاعلية غير مختبرة آلياً (اختُبرت النواة والـsnapshots والاختبارات)؛ `/steer` يرشد الدور التالي فقط ولا يحقن أثناء التشغيل؛ `/compress` تقليم آمن صريح مع ملخص محفوظ؛ `/update` فحص فقط داخل TUI (أما `kai update --install --yes` فيحمّل ويستخرج بأمان دون استبدال التثبيت الجاري)؛ `/reasoning` و`/fast` و`/voice` و`/kanban` غير مدعومة؛ `/diff`/`/snapshot`/`/rollback` تحتاج مساحة عمل Git وتأكيداً؛ `KAI_NO_TUI=1` أو `TERM=dumb` يعطّلان الوضع التفاعلي. تطبيق سطح المكتب والويب لم يُلمسا في هذه الدفعة.

---

### 4.10 موجة تكافؤ Hermes: القنوات والوسائط والمزايا الجديدة

آخر موجة (`HEAD 56f009c`، وتشمل Wave D: `76120d7` للباكند و`ff3b05f` لواجهة المعاينة) أضافت قدرات واسعة مطابقة وظيفياً لـHermes بتنفيذ KAI أصلي، وكلها `TESTED` آلياً وليست `VERIFIED` (تحتاج حسابات/أجهزة حقيقية للقبول). الدليل التفصيلي: [HERMES_PARITY_CHECKLIST.md](HERMES_PARITY_CHECKLIST.md) و[CHANNELS.md](CHANNELS.md).

**1) القنوات الإضافية (REST والواجهة):** Discord وSlack وWhatsApp وSignal والبريد الإلكتروني وHome Assistant متاحة عبر `/api/channels/{id}` (إعداد/اختبار/إرسال/سماح/حذف) وبطاقاتها في لوحة «الربط». الأسرار حقول كتابة فقط وتُعرض حالتها كـ`{set, last4}`؛ القائمة الفارغة ترفض الجميع؛ الاستقبال يتم عبر polling أو Webhooks عامة موقّعة (Slack/WhatsApp/Home Assistant). لإعداد قناة من الطرفية استخدم REST المحمي، مثلاً:

```powershell
# مثال عام (استبدل القيم وعنوان البوابة حسب إعدادك)
curl -X PUT http://127.0.0.1:8765/api/channels/discord -H "Authorization: Bearer $env:KAI_TOKEN" -H "Content-Type: application/json" -d '{"bot_token":"<TOKEN>","allowed_channels":["123"],"enabled":true}'
curl -X POST http://127.0.0.1:8765/api/channels/discord/test -H "Authorization: Bearer $env:KAI_TOKEN"
```

- SMS وMatrix وMicrosoft Teams غير متاحة بعد (بطاقات غير مفعّلة).
- الرد الصوتي في تلغرام وDiscord وWhatsApp والبريد يتطلب ضبط `settings.media_providers.stt`؛ بدونه تظهر رسالة خطأ واضحة ولا تُسقط الرسالة.

**2) الوسائط:** أدوات `generate_image` و`text_to_speech` و`transcribe_audio` تعمل عند ضبط `settings.media_providers` (base_url + api_key + model لكل قدرة) عبر `PUT /api/media/config` أو لوحة «الوسائط»؛ الملفات تُحفظ في `<data_dir>/media` بحدود 20MB للصورة و25MB للصوت. `computer_use` أداة اختيارية **معطّلة افتراضياً** وخطرة تتطلب موافقة صريحة (لا تُختبر آلياً على سطح مكتب حقيقي)، و`cloud_browser` إعداد فقط بلا عميل مزوّد.

**3) المزودون والنماذج:** من «النماذج» أضف/احذف مزودين من الكتالوج (OpenAI/OpenRouter/DeepSeek/Groq/Mistral/xAI/Together/Fireworks/Nous Portal/Ollama/Anthropic/مخصص) وأدر عدة مفاتيح لكل مزود مع حالتها وآخر 4 أحرف فقط؛ يدعم المحرك تدوير المفاتيح تلقائياً عند 401/403/429/5xx وتراجعاً بين النماذج عبر `model_fallback` (حتى 5 عناصر) وضغط السياق مع نقاط استرجاع (`context_compression=true` و`context_compression_ratio` 0.3..0.8 و`context_keep_recent` 2..20).

**4) الواجهات الجديدة:** لوحات «التحليلات» (`insights`)، «الإضافات» (`plugins`)، «التعلّم» (`learning`)، «الوصول» (`access`: عقود الموافقة والاقتران)، «الوسائط» (`media`)، ومعالج الاستيراد (OpenClaw/Claude/Codex/Cursor بمعاينة ثم تأكيد)، وإعدادات كتالوج المزودين والمفاتيح. `computer_use`/`cloud_browser`/إعدادات الوسائط تُدار عبر API/الإعدادات ولوحة الوسائط حسب الحالة.

**5) التعلّم والإضافات والاستيراد والتحليلات:** حلقة التعلّم معطّلة افتراضياً (`learning_loop_enabled=false`) وتنتج مسودات مهارات/مراجعة ذاكرة لا تُفعَّل تلقائياً؛ الإضافات المحلية (`kai plugins`) لا تُنفّذ كوداً تلقائياً؛ الاستيراد لا ينسخ الأسرار ويكتب فقط المفاتيح غير السرية من قائمة سماح و`AGENTS.md` مع `.bak`؛ `kai insights` و`GET /api/insights` يعرضان تحليلات 7/30/90 يوماً.

**6) بيئات الطرفية:** `terminal_backend` يقبل `local` (افتراضي) أو `docker` أو `ssh` أو محوّلات أوامر (Modal/Daytona/Vercel/Plugin) بإعداد `terminal_backends` عبر `PUT /api/settings`؛ Docker يمنع شبكة host ويستخدم `none` افتراضياً بحدود ذاكرة/معالج؛ SSH يتطلب `known_hosts` و`StrictHostKeyChecking=yes`. هذه المحوّلات لا تُختبر على بنى خارجية حقيقية في CI.

**7) الجدولة والتسليم:** سجل تسليم للمهام (`GET /api/tasks/{id}/deliveries`) مع إعادة محاولة وbackoff وسياسة missed-run (`run_once`/`skip`)، وجدولة بلغة طبيعية عبر `POST /api/schedule/natural/preview` ثم `confirm` (لا تُنشأ مهمة قبل التأكيد)، وتوجيه وسط الدور (`/steer`).

**8) التحديث والتوزيع وPWA:** `kai update --install --yes` يتحقق من checksum إن وُجد ويستخرج `.zip/.tar.gz` بأمان إلى `<data_dir>/updates/<version>` دون استبدال التثبيت الجاري؛ PWA قابلة للتثبيت من المتصفح مع حراسة عدم اتصال (بلا نشر متاجر)؛ سكربت/سير عمل بناء Linux/macOS غير موقّعَين ([DISTRIBUTION.md](DISTRIBUTION.md)).

**9) حدود صريحة:** اختبارات القنوات بمحاكاة HTTP/IMAP/SMTP وsignal-cli وهمي وليست حسابات حقيقية؛ لا SDK سحابي رسمي لمنصات Modal/Daytona/Vercel؛ لا متجر إضافات؛ لا استيراد كامل للإعدادات (قائمة سماح فقط)؛ لا تطبيقات جوال ولا توقيع/تصديق حقيقي ولا حزم موقّعة؛ لا يوجد بند `VERIFIED` بعد؛ ولا توجد صفحة متصفح حية قابلة للتفاعل لكل جلسة (المتاح الآن لقطات محفوظة تُعرض في لوحة «المعاينة»). كما أُعيد التقاط 12 صورة فقط (04/08/09/10/11/12) ولم تُضف لقطات جديدة للوحات.

---

### 4.11 Wave D: cache المطالبات، إعادة المحاولة، ومعاينة الجلسة

أُضيفت موجة Wave D في `76120d7` (الباكند) و`ff3b05f` (لوحة المعاينة) ضمن `HEAD 56f009c`، وكلها مغطاة آلياً (778 pytest + 3 متخطيات، 273 Vitest/31، 9 E2E) وليست `VERIFIED`.

**1) تخطيط cache المطالبات:** إعداد `settings.prompt_cache` (افتراضي `true`). يبني `kai_core/prompt_cache.py` بصمة SHA-256 حتمية للبادئة المستقرة (رسالة النظام + الأدوات + الرسائل السابقة دون آخر رسالة مستخدم) ويطلق حدث `cache_plan` بلا محتوى أو أسرار. عند تفعيله ترسل طلبات Anthropic `cache_control: {"type":"ephemeral"}` على رسالة النظام وآخر أداة؛ ومزودو OpenAI المتوافقون يحصلون على `prompt_cache_key` فقط عند تفعيلهم الصريح له (مع إعادة محاولة دون الحقل إن رُفض)؛ بقية المزودين بلا تغيير. الخطة إرشادية ولا تضمن إصابة cache لدى المزود.

**2) إيصالات إعادة المحاولة (`/retry` و`kai retry`):** جدول `turn_receipts` (هجرة `kai.db` 5 `turn_receipts_previews`) يحفظ لكل محاولة: `submission_id`، الجلسة/التشغيل، الحالة (running/succeeded/failed/cancelled/interrupted)، نص المستخدم منقّى، الخطأ، `effect_fence`، وقائمة الأدوات `{call_id,name,ok,level,fenced}`. `GET /api/sessions/{id}/receipts?limit=` يعيد الإيصالات (الأحدث أولاً)، و`POST /api/sessions/{id}/retry` (اختياري `{text, model}`) أو `POST /api/chat` مع `retry`/`submission_id` يعيد الدور بمحاولة جديدة ويستخدم `effect_fence` السابق: الأداة التي نجحت سابقاً تعيد نتيجتها المحفوظة بلا تنفيذ الأثر مرة أخرى.

```powershell
kai retry <session_id>                 # إعادة آخر دور مع إعادة استخدام نتائج الأدوات الناجحة
kai retry --session <id> --text "أعد المحاولة مع اختبار آخر" --model ollama:qwen2.5:3b
```

  داخل TUI: `/retry`. تفاصيل الجلسة `GET /api/sessions/{id}` تتضمن الآن `receipts` إضافة إلى الأدلّة.

**3) معاينات المتصفح/الكمبيوتر لكل جلسة:** إعداد `settings.browser_screenshots` (افتراضي `true`). يلتقط المتصفح (Playwright) لقطة PNG بعد `open`/`click` وعند إجراء `screenshot`، وتسجّل أداة `computer_use` لقطاتها أيضاً. تحفظ الملفات في `<data_dir>/media` (`browser-*.png`/`screen-*.png`)، وترتبط بـ`session_id` عبر سياق الأداة بحد أقصى 50 لقطة لكل جلسة (تُحذف الأقدم بأمان)، ويُنقّى `url` من query/fragment/userinfo.

- `GET /api/sessions/{id}/previews` (مصادقة عند تفعيلها) → `{"previews":[{"id","url","title","kind":"screenshot","created_at","filename"}]}` الأحدث أولاً بلا مسارات مطلقة، و404 لجلسة غير موجودة.
- `GET /api/media/files/{name}` يقدّم الملف من `<data_dir>/media` فقط بأسماء آمنة وامتدادات مسموحة (`.png,.jpg,.jpeg,.webp,.gif,.mp3,.wav,.ogg`)، ويرفض traversal والروابط الرمزية (400/404) ويعيد `X-Content-Type-Options: nosniff`.
- لوحة **«المعاينة»** (`previews`) متاحة من رف الأيقونات ولوحة الأوامر وزر المعاينة في المحادثة، وتعرض معرض لقطات الجلسة الحالية مع التحديث/الحالات الفارغة. هي لقطات محفوظة وليست بثاً حياً أو متصفحاً تفاعلياً؛ أداة المتصفح ما زالت تستخدم صفحة عالمية واحدة.

**4) اللقطات:** اللقطات المحدّثة هي 12 صورة فقط (`04-skills`, `08-connections`, `09-settings`, `10-command-palette`, `11-bots`, `12-routing` بالعربية والإنجليزية)؛ لم تُضف لقطات جديدة للوحة «المعاينة» أو غيرها من اللوحات الجديدة.

---

## 5) التعرف على الواجهة

الهيكل الحالي بهوية KAI الجديدة: **رف أيقونات رفيع (56px)** على الحافة الأمامية (يمين في العربية ويسار في الإنجليزية) يضم أيقونات الوجهات والإعدادات والمظهر واللغة، وبجانبه **لوحة محادثات (300px)** بعنوان KAI وسطر فرعي وزر «محادثة جديدة» وبحث ومثبتة/الأخيرة ووضع الوكيل والحالة؛ وعلى سطح المكتب تظهر المحادثة في عمود مركزي هادئ (780px) مع صندوق إدخال docked (720px) يضم صفاً علوياً للبوت/النموذج/وضع الوكيل، وتُفتح الإعدادات كبطاقة overlay داخل المسرح بزر إغلاق X أو Esc. على الجوال (أقل من 900px) يصبح رف الأيقونات شريط تنقل سفلياً (60px) وتُفتح لوحة المحادثات كـsheet منزلقة، والإعدادات بعرض كامل مع تبويبات أفقية.

| القسم | الوظيفة |
|---|---|
| **محادثة جديدة** | بدء محادثة فارغة |
| **سجل المحادثات** | العودة إلى المحادثات السابقة أو تثبيتها |
| **وضع الوكيل** | السماح لـKAI باستخدام الأدوات لتنفيذ المهام |
| **المهام** | جدولة مهام متكررة أو تنفيذها الآن؛ يمكن تمكين webhook للمهمة عبر REST (إنشاء/تحديث/تدوير/تعطيل) والرابط العام `POST /api/webhooks/{token}` سرّي بحد 30/دقيقة لكل رمز — لا إدارة webhooks في الواجهة/CLI بعد |
| **الخطط** | تبويبان: «الخطط» لإنشاء مخطط مهام DAG (هدف وعقد واعتماديات وتحقق بالدليل) ومتابعة حالات العقد والطبقات والمخرجات وتشغيلها/إيقافها، و«الأهداف الدائمة» لإنشاء أهداف طويلة المدى بجولات وميزانية وقت وتوكنات ومعيار إنجاز، ومتابعة الجولات والأساليب والاستهلاك وبدء/إيقاف مؤقت/استئناف/إيقاف نهائي |
| **المهارات** | عرض 23 مهارة مدمجة وإنشاء مهارات جديدة وتفاصيلها ومهاراتها المسحوبة |
| **البوتات** | إنشاء بوتات مخصصة من قوالب أو فارغة (شخصية، نموذج، مهارات، مساحة عمل، سياسة موافقات) وعرض محادثاتها؛ يتحدث معها من مبدّل البوت أعلى صندوق الإدخال |
| **الربط** | بطاقة تلغرام (توكن مخفي، قائمة سماح، اختبار الاتصال، تشغيل/إيقاف، الطلبات المعلقة وزر «سماح»، قطع الاتصال) وبطاقات القنوات المتاحة (Discord/Slack/WhatsApp/Signal/Email/Home Assistant) لإعدادها واختبارها، وبطاقات SMS/Matrix/Teams بوسم «قريباً» بلا أي تفاعل |
| **التحليلات** | لوحة `insights`: الاستخدام والتكلفة والأدوات خلال 7/30/90 يوماً من `/api/insights` |
| **الإضافات** | لوحة `plugins`: الإضافات المحلية (تركيب من مجلد/ZIP، تمكين/تعطيل/إزالة) — لا تنفيذ تلقائي |
| **التعلّم** | لوحة `learning`: حالة الحلقة ومسودات المهارات/مراجعة الذاكرة (موافقة أو رفض بسبب مكتوب) |
| **الوصول** | لوحة `access`: عقود الموافقة (كتابة/تنفيذ فقط، إبطال فوري) ورموز الاقتران أحادية الاستخدام |
| **الوسائط** | لوحة `media`: إعداد مزوّدي الصورة/النطق/التفريغ واختبارها وحالة الملفات (الأسرار كتابة فقط) |
| **المعاينة** | لوحة `previews`: معرض لقطات المتصفح/الكمبيوتر المحفوظة للجلسة الحالية (حتى 50، الأحدث أولاً، تحميل آمن عبر `/api/media/files/{name}`) — لقطات محفوظة لا بث حي |
| **الذاكرة** | الحقائق والتفضيلات التي يتذكرها KAI (نطاقات، مراجعة مكتوبة، ميزانية توكنات، ومعاينة «لماذا لم تُستدعَ؟»)؛ أربعة تبويبات منها «الملخص» الجديد (قراءة فقط: إجماليات وتوزيعات حسب النوع والنطاق والأكثر/آخر استخدام) |
| **النماذج** | النماذج المحلية والسحابية وكتالوج المزودين (إضافة/حذف) وإدارة مفاتيح متعددة مع الحالة وآخر 4 أحرف فقط |
| **الأدوات** | الأدوات المتاحة وصلاحياتها (read/execute) وقائمة «الأدوات المسجلة» (16 أداة مدمجة) |
| **خوادم MCP** | داخل لوحة الأدوات: إدارة خوادم stdio وStreamable HTTP (حقل `transport`، أمر/وسائط/env لـstdio أو `url` و`headers` بصيغة KEY=VALUE لـHTTP، شارات أسماء `env_keys`/`header_keys` فقط دون القيم؛ ترك headers فارغاً عند التعديل يحفظ المحفوظ)، وحالاتها وأدواتها وآخر خطأ. لا WebSocket ولا GET SSE مستقل ولا إعادة اتصال تلقائية |
| **نظام التصميم** | صفحة مرجعية للقراءة فقط تُفتح من لوحة الأوامر («فتح نظام التصميم») أو من الإعدادات ← حول: الألوان والأحجام والحدود والزوايا والأزرار والحقول والشارات و49 أيقونة وقواعد الاستخدام |
| **الإعدادات** | بطاقة overlay داخل المسرح بزر إغلاق X وEsc، تضم 8 تبويبات (عام · المظهر · التوجيه · الوكيل · الأمان · البيانات · الاختصارات · حول) مع بحث داخلي؛ المظهر يشمل داكن/فاتح/النظام و4 مجموعات ألوان وحجم الخط وكثافة الشريط الجانبي وتقليل الحركة؛ والتوجيه يشمل مفتاح التفعيل وسلاسل النماذج حسب الفئة والمعاينة. اضغط `Ctrl/Cmd+K` لفتح لوحة الأوامر. |

### الموافقات على الأدوات

- قراءة الملفات والمعلومات العامة تتم تلقائياً.
- كتابة الملفات وتشغيل الأوامر تطلب **موافقة** تظهر في بطاقة داخل المحادثة.
- العمليات الخطرة تطلب موافقة صريحة دائماً، وبعض الأوامر المدمّرة مرفوضة نهائياً.
- يمكنك الضغط على **رفض** لإلغاء العملية.
- أداة `http_request` ترفض افتراضياً العناوين غير العامة والأسماء المحلية (localhost/private/link-local وغيرها) وتفحص كل تحويل حتى 5؛ لفتح العناوين الخاصة صراحةً استخدم `PUT /api/settings` بالقيمة `{"http_allow_private": true}` (غير معروض حالياً في لوحة الإعدادات).
- **التكلفة التقديرية:** إن أدخلت أسعار النماذج يدوياً في `model_prices` عبر `PUT /api/settings` أو `settings.json` (لا جدول أسعار مضمّن ولا حقل في لوحة الإعدادات)، يعرض KAI تحت رد المساعد «التكلفة التقديرية: $x.xxxx»؛ إن غاب السعر أو التوكنات أو حدث خطأ مبكر يعرض «التكلفة غير معروفة» ولا يعرض صفراً مضللاً. التكلفة تقديرية من توكنات المزوّد وليست فاتورة فعلية.
- **MCP عبر HTTP:** يمكن إضافة خادم Streamable HTTP من لوحة الأدوات (اختر HTTP وأدخل `url` و`headers` بصيغة سطر KEY=VALUE لكل ترويسة) أو من الطرفية، مثلاً `kai mcp add web --url https://example.com/mcp --header "Authorization=Bearer <token>" --transport http` ثم `kai mcp test web`؛ قيم headers/env لا تُعرض في أي حالة وتُخزَّن في `mcp.json` بصلاحية 0600 أفضل جهد، وروابط MCP لا تمر عبر حارس SSRF وتُضبط من المشغّل.
- **Webhook routines:** لتمكين رابط عام لتشغيل مهمة استخدم REST المحمي (لا واجهة/CLI بعد): أنشئ/عدّل المهمة بحقل `webhook_enabled: true` (أو `schedule_type: "webhook"`) واستلم `webhook_token`/`webhook_url` **مرة واحدة**؛ ثم `POST /api/webhooks/{token}` بلا Authorization وجسم JSON اختياري `{"message": "..."}` (≤4000 حرف، والجسم كله ≤64KB). الرابط سرّي بالكامل؛ التدوير عبر `POST /api/tasks/{id}/webhook/rotate`، والتعطيل/حذف المهمة يبطل الرابط، والحد 30/دقيقة لكل رمز في ذاكرة العملية.

---

## 6) أماكن حفظ البيانات

| النوع | المكان في Windows |
|---|---|
| مجلد البيانات | `%APPDATA%\KAI` |
| قاعدة البيانات والذكريات | `%APPDATA%\KAI\kai.db` |
| الإعدادات | `%APPDATA%\KAI\settings.json` |
| مجلد عمل الوكيل | `%APPDATA%\KAI\workspace` |
| ملفات القنوات | `%APPDATA%\KAI\<channel>.json` (0600؛ تلغرام في `telegram.json`؛ الأسرار كتابة فقط) |
| الوسائط والمسارات | `%APPDATA%\KAI\media` (صور/صوت/لقطات متصفح `browser-*.png` ولقطات حاسوب `screen-*.png` بحد 50/جلسة) و`%APPDATA%\KAI\trajectories` (JSONL منقّى) |
| الإضافات والسيناريوهات | `%APPDATA%\KAI\plugins` و`plugins_state.json` و`rpc_scripts/` |
| التحديثات المستخرجة | `%APPDATA%\KAI\updates\<version>` مع `current.json` (لا تستبدل التثبيت) |

بياناتك لا تُرفع إلى أي خادم إلا إذا اخترت نموذجاً سحابياً وأرسلت رسالة تستدعي ذلك. النماذج المحلية عبر Ollama تعمل على جهازك دون إنترنت.

---

## 7) أوامر مفيدة

```powershell
kai version                 # إصدار KAI
kai doctor                  # فحص التثبيت وقاعدة البيانات وOllama
kai models list             # النماذج المتاحة
kai models active ollama:qwen2.5:3b   # تعيين النموذج النشط
kai chat                    # محادثة من الطرفية
kai telegram --allow-user ID # تشغيل بوت تلغرام (يحتاج KAI_TELEGRAM_TOKEN)
kai skills list             # عرض المهارات المفعّلة والمعطّلة
kai skills catalog          # الكتالوج الكامل للمهارات
kai skills show research    # تفاصيل مهارة ونص تعليماتها
kai skills disable NAME     # تعطيل مهارة (قابل للعكس)
kai skills enable NAME      # تمكين مهارة معطّلة
kai skills install ./my-skill   # تثبيت مهارة من مجلد أو ZIP
kai skills install owner/repo@COMMIT --source github
kai route preview "اكتب دالة بايثون" --json   # معاينة فئة المهمة والنموذج المختار
kai bots list               # عرض بوتات KAI والقوالب الستة
kai bots create --template mail-assistant --name "مساعد البريد"
kai chat --bot mail-assistant   # محادثة ببوت محدد
kai plan run plan.json      # إنشاء خطة DAG من ملف JSON وانتظار انتهائها
kai plan resume 1           # إعادة تشغيل خطة محفوظة/مقاطعة من البداية
kai plan list               # عرض الخطط المحفوظة وحالتها
kai plan show 1             # تفاصيل خطة وعقدها
kai goal start --goal "هدف تجريبي" --criteria "نجاح الفحص بدليل" --max-rounds 3  # إنشاء هدف دائم وتشغيله وانتظار النتيجة
kai goal resume 1           # استئناف هدف مقاطع/متوقف مؤقتاً من الحالة المحفوظة
kai goal pause 1            # إيقاف مؤقت عند حد الجولة
kai goal stop 1             # إيقاف نهائي
kai goal list               # عرض الأهداف الدائمة وتقدمها
kai goal show 1             # تفاصيل هدف وجولاته
kai backup "D:\KAI-Backups\kai-backup.zip"   # نسخة احتياطية موثقة (أوقف KAI أولاً؛ الأسرار مستبعدة)
kai restore "D:\KAI-Backups\kai-backup.zip" --yes   # استعادة موثقة تستبدل ملفات الأرشيف فقط
kai status --json           # لوحة حالة حقيقية بصيغة JSON
kai setup --check           # فحص الإعداد دون كتابة
kai tools                   # الأدوات وصلاحياتها
kai memory search "استعلام" --limit 10
kai config show             # الإعدادات مع كتم الأسرار
kai config set theme light  # تعيين إعداد مسموح فقط
kai completion bash         # سكربت إكمال لصدفة bash (أو powershell/zsh)
kai tasks                   # المهام المجدولة الحقيقية
kai schedule                # الجدولة الحقيقية
kai connections             # حالة القنوات المحلية دون توكن
kai gateway                 # فحص عمل البوابة
kai logs --lines 100        # آخر السجلات المحلية إن وجدت
kai update --check          # فحص التحديث فقط بلا تثبيت
kai update --install --yes  # تنزيل/تحقق checksum/استخراج آمن إلى مجلد بيانات KAI دون استبدال التثبيت الجاري
kai insights --days 30      # تحليلات الاستخدام والتكلفة والأدوات
kai plugins list            # الإضافات المحلية (install/enable/disable/uninstall)
kai retry <session_id>     # إعادة آخر دور مع effect fence دون تكرار أثر الأدوات الناجحة
kai rpc script.py --args '{"x": 1}'   # سكربت RPC معزول بلا سياق محادثة (قراءة فقط افتراضياً)
kai                         # فتح TUI داخل TTY
kai tui --snapshot --plain --width 100 --height 32
kai mcp list                # عرض خوادم MCP المحلية وحالتها
kai mcp add docs --command demo-mcp --arg=--profile --arg=demo --env DEMO_KEY=...  # إضافة/تحديث خادم MCP
kai mcp test docs           # اختبار المصافحة والأدوات
kai mcp disable docs        # تعطيل وفصل الخادم وإزالة أدواته
kai mcp add web --url https://example.com/mcp --header "Authorization=Bearer <token>" --transport auto
kai mcp-memory             # تشغيل خادم MCP لذاكرة KAI عبر stdio (أو python -m kai_tools.mcp_memory_server)
kai telegram bots list     # عرض بوتات تلغرام (بلا توكنات)
kai telegram bots add support --name "Support" --token "123456:ABC..." --allowed-user 111 --enable
kai serve --open            # تشغيل الخادم وفتح الواجهة
```

خيارات عامة:

```powershell
kai --data-dir "D:\KAI-Data" --workspace "D:\KAI-Workspace" serve
```

---

## 8) حل المشكلات الشائعة

| المشكلة | الحل |
|---|---|
| `kai` غير معروف في الطرفية | فعّل البيئة `.\.venv\Scripts\Activate.ps1` ثم أعد المحاولة، أو أعد فتح الطرفية بعد التثبيت |
| `kai doctor` يعرض Ollama غير متصل | شغّل تطبيق Ollama أو نفّذ `ollama serve` ثم أعد الفحص |
| المنفذ 8765 مستخدم | أغلق نسخة KAI القديمة، أو استخدم `kai serve --port 8766` مؤقتاً |
| صفحة الواجهة فارغة | أعد بناء الواجهة: `cd apps\web; npm run build` |
| تطبيق سطح المكتب لا يتصل | تأكد من أن `kai serve` يعمل على المنفذ 8765 |
| الردود بطيئة | اختر نموذجاً أصغر مثل `qwen2.5:3b` أو قلّل حد السياق من الإعدادات |
| سكربت PowerShell مرفوض | `Set-ExecutionPolicy -Scope Process Bypass` ثم أعد تشغيل السكربت |
| انقطعت الكهرباء/أُغلق KAI أثناء خطة أو هدف | عند إعادة التشغيل تصبح الخطة/الهدف `interrupted` مع سبب محفوظ؛ استخدم `kai goal resume <id>` أو `kai plan resume <id>` (الخطة تعاد من البداية) |
| `kai restore` يرفض العمل | أضف `--yes` صراحةً؛ وتأكد من إيقاف `kai serve` قبل الاستعادة |
| توقفت مهمة مجدولة فجأة | المحاولة المنقطعة تُسجَّل `interrupted` ولا تُعاد تلقائياً؛ راجع سجل تشغيل المهمة و`GET /api/system` (`recovery_report`)، وشغّلها يدوياً إن لزم |
| `kai` لا يفتح TUI أو تظهر المساعدة فقط | هذا متوقع خارج طرفية تفاعلية (TTY) أو عند ضبط `KAI_NO_TUI`/`TERM=dumb`؛ شغّله في Windows Terminal/PowerShell تفاعلي أو استخدم `kai tui --snapshot --plain` للفحص |
| `kai logs` يقول لا يوجد ملف سجل | التسجيل على القرص غير مفعّل افتراضياً أو لم يُنشأ ملف بعد؛ استخدم `KAI_LOG_FILE` أو شغّل عبر خدمة تكتب السجلات |
| `kai config set` يرفض المفتاح | تُسمح فقط المفاتيح القابلة للتعديل؛ اعرض القائمة عبر `kai config show` أو استخدم `PUT /api/settings` |
| `kai update` يفشل | فحص GitHub يحتاج شبكة؛ الفشل آمن ولا يعدّل شيئاً ولا يثبّت تحديثاً (التثبيت التلقائي غير مدعوم) |
| قناة Discord/Slack/WhatsApp/Signal/Email/HA لا تعمل | تأكد من تفعيلها وحفظ أسرارها (تُعرض `set,last4` فقط)، وقائمة السماح غير الفارغة، وأن القناة مدعومة في `.github`/الوثائق؛ اختبار `POST /api/channels/{id}/test` يعرض السبب الآمن. القنوات مختبرة بمحاكاة ولا يوجد اختبار حي تلقائي |
| أداة الصورة/الصوت تقول provider not configured | اضبط `base_url` و`api_key` و`model` في `settings.media_providers` عبر `/api/media/config` أو لوحة الوسائط؛ لا يوجد مزوّد مضمّن |
| لوحة «المعاينة» فارغة أو لا تظهر لقطة | تأكد من `browser_screenshots=true`، وأن الإجراء ولّد لقطة (`open`/`click`/`screenshot` للمتصفح أو لقطة من `computer_use`)، وأنك في جلسة التشغيل نفسها؛ اللقطات محفوظة في `<data_dir>/media` بحد 50/جلسة وتتطلب مصادقة عند تفعيل `KAI_TOKEN` |
| إعادة المحاولة لا تعيد الأداة الناجحة | هذا مقصود: `effect_fence` يعيد النتيجة المحفوظة للأداة التي نجحت في المحاولة السابقة بدل تنفيذ الأثر مرة أخرى؛ استخدم وصفاً/نصاً جديداً في `--text` لتنفيذ أداة مختلفة |
| فشل استيراد أو إضافة | الاستيراد يتطلب `confirm:true` ويفحص المصدر؛ الإضافات تتطلب بيان `kai.plugin.v1` صالحاً وحدود 200 ملف/5MB/20MB ولا تُنفّذ تلقائياً؛ راجع الخطأ الآمن دون أسرار |
| `/pair` أو عقد الموافقة لا يعمل | رموز الاقتران أحادية الاستخدام وتُخزَّن مجزأة؛ العقود للكتابة/التنفيذ فقط وقابلة للإبطال الفوري ولا تشمل العمليات الخطرة |
| `/reasoning` أو `/voice` أو `/fast` أو `/kanban` لا تعمل | هذه الأوامر غير مدعومة حالياً في TUI وتُظهر رسالة صريحة؛ `/steer` يوجّه الدور التالي فقط |

---

## 9) إيقاف البرنامج

- أغلق نافذة تطبيق سطح المكتب.
- في نافذة الطرفية التي يشغّل فيها `kai serve`، اضغط `Ctrl + C`.

---

## 10) ملفات مفيدة

- [README.md](../README.md): نظرة شاملة على المشروع
- [docs/CONNECTIONS.md](CONNECTIONS.md): قسم الربط والتكاملات وتلغرام من داخل التطبيق
- [docs/SKILLS.md](SKILLS.md): دليل المهارات والكتالوج والمثبّت الآمن
- [docs/CHANNELS.md](CHANNELS.md): عقد القنوات (Discord/Slack/WhatsApp/Signal/Email/Home Assistant) والوسائط والـWebhooks
- [docs/HERMES_PARITY_CHECKLIST.md](HERMES_PARITY_CHECKLIST.md): قائمة تكافؤ Hermes وحالاتها الصادقة
- [docs/DISTRIBUTION.md](DISTRIBUTION.md): التوزيع والتحديث والتوقيع
- [docs/BOTS.md](BOTS.md):
- [docs/ARCHITECTURE.md](ARCHITECTURE.md): المعمارية والقرارات التقنية
- [docs/DEVELOPMENT.md](DEVELOPMENT.md): دليل التطوير والاختبارات
- [ROADMAP.md](../ROADMAP.md): خارطة الطريق
- [SECURITY.md](../SECURITY.md): سياسة الأمان والإبلاغ عن الثغرات
