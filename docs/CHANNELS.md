# KAI Channels & Media REST Contract (Batch B)

عقد REST الرسمي الذي تعتمد عليه واجهة KAI-UI. كل المسارات (ما عدا Webhooks العامة) تتطلب نفس مصادقة الـ gateway القائمة (`Authorization: Bearer <KAI_TOKEN>` عند تفعيلها). لا تُعاد أي قيمة سرية أبداً؛ الأسرار حقول كتابة فقط.

## 1) Channels

### القنوات المتاحة
`telegram`, `discord`, `slack`, `whatsapp`, `signal`, `email`, `homeassistant`.
قنوات معلنة غير متاحة بعد: `sms`, `matrix`, `teams` (شكلها فقط `id,name,description,available:false`).

### ChannelStatus (الشكل العام)
```json
{
  "id": "discord",
  "name": "Discord",
  "description": "...",
  "available": true,
  "configured": true,
  "enabled": true,
  "configured_enabled": true,
  "running": true,
  "token_set": true,
  "last4": "1234",
  "secrets": {"bot_token": {"set": true, "last4": "1234"}, "public_key": {"set": false, "last4": ""}},
  "enabled": true,
  "bot_profile_id": "",
  "allowed_channels": ["123456789012345678"],
  "allowed_users": [],
  "poll_interval": 30.0,
  "rate_limit": 20,
  "rate_window": 60.0,
  "errors": [],
  "pending_requests": [],
  "last_error": null
}
```
- `secrets`: لكل حقل سري `{set: bool, last4: string}` فقط. `token_set` و`last4` مختصران للتوافق.
- `pending_requests`: طلبات مرسلين غير مصرح لهم (بلا نص الرسالة، بحد أقصى 20).
- قناة Telegram تحتفظ بحقولها الحالية كاملة (`allowed_users`, `allowed_chats`, `allowlist_empty`, `bot_username`, `bot_name`, `telegram_bot_id`, `session_prefix`, `bots`... إلخ).

### مسارات القنوات
| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/api/channels` | — | `{"channels": [ChannelStatus...]}` |
| GET | `/api/channels/{id}` | — | `{"channel": ChannelStatus}` |
| PUT | `/api/channels/{id}` | كائن الإعداد (أو `{"config": {...}}`) | `{"channel": ChannelStatus}` |
| DELETE | `/api/channels/{id}` | — | `{"deleted": true, "channel": ChannelStatus}` |
| POST | `/api/channels/{id}/test` | `{}` أو `{"token": "..."}` (اختياري للاختبار بلا حفظ) | `{"ok": bool, "id": id, "message": "...", "error": null أو "...", "latency_ms": int أو null, "details": {}}` |
| POST | `/api/channels/{id}/send` | `{"to": "...", "text": "..."}` | `{"ok": true, "message_id": "..." أو null}` |
| POST | `/api/channels/{id}/allow` | `{"user_id": 123}` أو `{"chat_id": 456}` | `{"channel": ChannelStatus}` |

أخطاء: `400` إعداد غير صالح، `404` قناة غير موجودة/غير متاحة، `502` فشل المزود الخارجي. `detail` رسالة آمنة بلا أسرار.

المسارات القديمة تبقى متوافقة: `GET /api/connections`، `PUT/DELETE /api/connections/{id}` (حقول Telegram القديمة)، `POST /api/connections/{id}/test` (يحافظ على الشكل القديم الدقيق لـ Telegram: `ok,bot_username,bot_name,bot_id,error`؛ للقنوات الجديدة يضيف `message,latency_ms,details`)، `POST /api/connections/{id}/allow`. للقنوات الجديدة استخدم `/api/channels/{id}`.

### حقول إعداد كل قناة
الأسرار بين أقواس **[سري: كتابة فقط]**؛ إرسال `""` أو حذف الحقل يبقي السر المحفوظ. حقول مجهولة تُتجاهل بأمان. الملف `<data_dir>/<id>.json` بصلاحيات `0600`؛ إذا ضُبط `KAI_CHANNEL_KEY` يُشفّر الملف بمصادقة HMAC-SHA256.

- **discord**: `bot_token` [سري]، `public_key` [سري اختياري]، `application_id`، `api_base` (https، افتراضي `https://discord.com/api/v10`)، `allowed_channels` (قائمة IDs رقمية)، `allowed_users` (قائمة IDs؛ فارغة = كل من في القنوات المسموحة)، `enabled`، `bot_profile_id`، `poll_interval` (1..3600)، `rate_limit` (1..1000)، `rate_window` (1..3600). استقبال بالاستطلاع REST، إرسال `POST /channels/{id}/messages`.
- **slack**: `bot_token` [سري]، `signing_secret` [سري]، `api_base` (افتراضي `https://slack.com/api`)، `allowed_channels`، `allowed_users`، `enabled`، `bot_profile_id`، `poll_interval`, `rate_limit`, `rate_window`. الإرسال `chat.postMessage`، الاستقبال Webhook موقّع.
- **whatsapp**: `access_token` [سري]، `verify_token` [سري]، `app_secret` [سري اختياري للتحقق من التوقيع]، `phone_number_id` (أرقام)، `api_base` (افتراضي `https://graph.facebook.com/v18.0`)، `allowed_numbers` (قائمة أرقام)، `enabled`، `bot_profile_id`, `poll_interval`, `rate_limit`, `rate_window`. الإرسال Cloud API `/messages`، الاستقبال Webhook.
- **signal**: `signal_cli_path` (افتراضي `signal-cli`)، `account_number` [سري]، `allowed_numbers`، `enabled`، `bot_profile_id`، `poll_interval`، `rpc_timeout` (0.5..120)، `rate_limit`, `rate_window`. JSON-RPC عبر subprocess بلا shell (`-a <account> jsonRpc`)، إرسال/استقبال ومعالجة الفوائت.
- **email**: `imap_host`، `imap_port` (993)، `imap_username`، `imap_password` [سري]، `imap_ssl` (bool)، `smtp_host`، `smtp_port` (587)، `smtp_username`، `smtp_password` [سري]، `smtp_tls` (`none|starttls|ssl`)، `from_address`، `folder`، `allowed_senders` (بريد إلكتروني؛ فارغة = رفض الكل)، `subject_prefix`، `enabled`، `bot_profile_id`, `poll_interval`, `rate_limit`, `rate_window`. استقبال IMAP UNSEEN، إرسال SMTP.
- **homeassistant**: `base_url` (http/https)، `token` [سري]، `notify_service` (مثل `notify.persistent_notification`)، `reply_service` (اختياري)، `webhook_secret` [سري اختياري، ≥8 محارف للاستقبال]، `allowed_entities`، `enabled`، `bot_profile_id`, `poll_interval`, `rate_limit`, `rate_window`. الإرسال عبر `/api/services/{domain}/{service}`، الاستقبال Webhook أو استطلاع `/api/states`.

### قواعد الاستقبال الآمنة
- كل قناة تتطلب قائمة سماح غير فارغة للاستقبال: Discord قناة + مستخدمين اختياريين؛ Slack قناة + مستخدمين اختياريين؛ WhatsApp أرقام؛ Signal أرقام؛ Email مرسلين؛ Home Assistant كيانات. الفارغ = رفض ووضع الطلب في `pending_requests`.
- حد معدل لكل (محادثة/مرسل) حسب `rate_limit`/`rate_window`؛ الرسائل التي تتجاوز الحد تُهمل بلا استدعاء النموذج.
- رسائل البوتات/نفسها تُهمل؛ التكرار يُمنع عبر معرّف الرسالة.
- ربط اختياري ببوت KAI عبر `bot_profile_id` (جلسة `"<channel>-<chat_id>"`).

### Webhooks العامة (بلا Bearer؛ كل قناة تتحقق بنفسها)
- **Slack**: `POST /api/channels/slack/webhook` برؤوس Slack الأصلية `X-Slack-Request-Timestamp` و`X-Slack-Signature` (`v0=HMAC-SHA256(signing_secret, "v0:ts:raw_body")`، نافذة 300 ثانية). يعيد `{"ok":true,"challenge":"..."}` لـ `url_verification` أو `{"ok":true,"ignored":bool,"reason":"...","replied":bool,"reply":"..."}`. أخطاء: `401` توقيع/طابع مرفوض، `400` JSON غير صالح.
- **WhatsApp**: `GET /api/channels/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=...&hub.challenge=...` يعيد `text/plain` بالـ challenge أو `403`. `POST` بنفس المسار مع `X-Hub-Signature-256` (مطلوب إذا ضُبط `app_secret`) يعيد `{"ok":true,"handled":n}`؛ `401` توقيع مرفوض.
- **Home Assistant**: `POST /api/channels/homeassistant/webhook?secret=...` أو ترويسة `X-Kai-Webhook-Secret` (تطابق `webhook_secret`) مع JSON `{"message": "...", "sender": "..."}`؛ يعيد `{"ok":true,"ignored":bool,"reply":"..."}`؛ `401` سر مرفوض.

## 2) Media tools (STT / TTS / Image)

الإعداد في `settings.media_providers` (ثلاث قدرات `image`, `tts`, `stt`)؛ كل قدرة:
`base_url` (http/https، مطلوب)، `api_key` [سري، مطلوب]، `model` (مطلوب)، `mime`، `timeout` (1..600)،
وللصورة `size` (افتراضي `1024x1024`)، وللـTTS `voice` (افتراضي `alloy`)، وللـSTT `language` (اختياري).
بدون `base_url` أو `api_key` تعيد الأداة/الـAPI خطأ واضحاً (`... provider is not configured: missing ...`) بلا أي طلب خارجي.

الأدوات: `generate_image` (`{"prompt","size?"}`)، `text_to_speech` (`{"text","voice?"}`)، `transcribe_audio` (`{"path","language?"}`؛ المسار داخل مساحة العمل أو `allowed_roots`، حد 25MB). الصلاحية `execute` (تحتاج موافقة كبقية أدوات الشبكة). الملفات تُحفظ في `<data_dir>/media/` بأسماء `image-*`, `tts-*` (حد 20MB).

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/api/media/config` | — | `{"media": {"image": {base_url,model,mime,size,timeout,api_key_set,api_key_last4,configured}, "tts": {...voice}, "stt": {...language}}}` |
| PUT | `/api/media/config` | `{"image": {...}, "tts": {...}, "stt": {...}}` (نفس الشكل أو تحت `media`؛ `api_key: ""` أو `"[REDACTED]"` يبقي المحفوظ) | `{"media": ...}` أو `400` |
| POST | `/api/media/image` | `{"prompt": "...", "size"?: "1024x1024"}` | `{"ok":true,"path","relative_path":"media/...","name","mime","bytes","metadata", "error":null}` أو `{"ok":false,"error":"..."}` |
| POST | `/api/media/tts` | `{"text": "...", "voice"?, "format"?}` | نفس شكل الملف الصوتي |
| POST | `/api/media/stt` | `{"path": "uploads/note.mp3", "language"?}` | `{"ok":true,"text": "...", "metadata": {text,model,mime}, "error":null}` |
| GET | `/api/media/files` | — | `{"files": [{"name","relative_path","size","modified_at","mime"}]}` |

## 3) Wave C إضافات (Plugins / Importers / RPC / Providers / Update / Voice)

- **Plugin install/uninstall**:
  - `POST /api/plugins/install` body `{"path": "/local/folder-or.zip", "overwrite": false}` → `{"ok": true, "plugin": PluginInfo}`. يقبل مجلدًا محليًا أو `.zip` فقط؛ يرفض zip slip والروابط الرمزية والملفات غير المنتظمة وتجاوز 200 ملف/5MB للملف/20MB إجمالًا، ويتحقق من manifest قبل التثبيت الذري. لا يُنفّذ أي كود.
  - `DELETE /api/plugins/{id}` → `{"ok": true, "deleted": true, "id": "..."}`؛ `404` غير موجود. CLI: `kai plugins list|install <path> [--overwrite]|enable <id>|disable <id>|uninstall <id> [--json]`.
- **Importers** (توسعة): `POST /api/import/preview` يعيد أيضًا `settings` (مفاتيح غير سرية من قائمة سماح فقط) و`instructions` (ملفات AGENTS.md/CLAUDE.md/تعليمات). `POST /api/import/apply` يقبل `{"source": "...", "confirm": true, "overwrite": false}`؛ يكتب `AGENTS.md` في مساحة العمل فقط إذا لم يكن موجودًا أو مع `overwrite:true` (ينشئ `AGENTS.md.bak` ذريًا أولًا)، ويطبّق الإعدادات الآمنة عبر مسار settings القائم. الأسرار لا تُستورد أبدًا (تُتجاهل مفاتيح مثل api_key/token/secret).
- **RPC zero-context**: `POST /api/rpc/turn` body `{"script": "name.py", "arguments": {}, "allow_execute": false, "allowed_tools": null}` يشغّل سكربتًا من `<data_dir>/rpc_scripts` في subprocess معزول بلا سياق محادثة؛ السكربت يستقبل `run(arguments, call_tool)` ويستدعي الأدوات عبر JSON-RPC. الأدوات read فقط افتراضيًا؛ write/execute/dangerous تحتاج `allow_execute:true` (إذن صريح). CLI: `kai rpc <script> [--args JSON] [--allow-execute] [--allowed-tools ...] [--json]`.
- **Provider catalog**: `GET /api/providers/catalog` → `{"providers": [{id,label,kind,base_url,default_models,docs_url,requires_key,configurable,notes,has_key,configured}]}`. Presets: openai, openrouter, deepseek, groq, mistral, xai, together, fireworks, nous-portal (base_url فارغ قابل للتهيئة عمدًا)، ollama, custom, anthropic. لا تُعاد أي أسرار؛ `POST /api/providers` بالمعرّف يستخدم base_url/label/kind الافتراضية للـpreset عند غيابها.
- **Update**: `kai update --check [--json]` كما هو؛ `kai update --install --yes [--json]` يتحقق من asset/checksum إن وُجد، يستخرج `.zip/.tar.gz` بأمان (بلا traversal/روابط رمزية) إلى `<data_dir>/updates/<version>` ويكتب `updates/current.json`؛ بدونه `--yes` يعيد رمز 2 ولا يحمّل شيئًا. لا يُنفّذ أي كود تلقائيًا ولا يستبدل التثبيت الجاري في مكانه.
- **Voice memo transcripts**: القنوات التي تدعم مرفقات/رسائل صوتية (Telegram voice/audio/video_note، Discord audio attachment، WhatsApp audio، Email audio attachment) تنزّل الملف بحد 20MB وتستدعي STT المضبوط في `settings.media_providers.stt`؛ النص يُمرّر للمحادثة بوسم `[رسالة صوتية منسوخة · voice transcript]`. عند غياب STT أو فشله تُرسل رسالة خطأ واضحة ولا تُسقط الرسالة.
- **Cron delivery retry**: حقول المهمة `delivery_max_attempts` (1..10، افتراضي 3) و`delivery_retry_backoff` (ثوانٍ، افتراضي 30، backoff أسي محدود)؛ حالات ledger: pending/retrying/delivered/failed، و`GET /api/tasks/{id}/deliveries` يعرض `attempts`, `max_attempts`, `next_retry_at`, `status`.

## 4) Wave D إضافات (Prompt cache / Turn receipts & retry / Browser previews)

- **Prompt cache planning**: إعداد `settings.prompt_cache` (bool، افتراضي true) و`settings.browser_screenshots` (bool، افتراضي true). يبني AgentLoop خطة cache حتمية (بصمة SHA-256 للبادئة المستقرة: system + tools + الرسائل السابقة دون آخر رسالة مستخدم) ويطلق حدث `{"type":"cache_plan", "enabled", "fingerprint", "stable_messages", "system_chars", "tools_count", "provider", "model", "anthropic_cache", "cache_key", "cache_key_applied", "supported", ...}` بلا أي محتوى/أسرار. Anthropic: عند `cache_plan.enabled` يرسل `cache_control: {"type":"ephemeral"}` على كتلة system وعلى آخر tool (وبدونه يبقى الطلب القديم حرفياً). OpenAI-compatible: لا يُضاف `prompt_cache_key` إلا عند تفعيل `extra.supports_prompt_cache_key`/`prompt_cache_key_enabled` للمزود؛ وإن رفضه المزود يُعاد المحاولة مرة دون الحقل. المزودون الآخرون لا يتغير طلبهم.
- **Turn retry receipts**: جدول `turn_receipts` (migration 5) لكل محاولة: `submission_id, session_id, run_id, attempt, status (running/succeeded/failed/cancelled/interrupted), user_text[redacted], error, effect_fence, tools[{call_id,name,ok,level,fenced}], created_at, updated_at, finished_at` — كل النصوص/الأثر منقّاة من الأسرار. `POST /api/chat` يقبل `retry: bool` و`submission_id` اختيارياً؛ `POST /api/sessions/{id}/retry` (body اختياري `{"text": "...", "model": "..."}`) يعيد آخر دور بمحاولة جديدة مع تحميل effect fence السابق (الأداة التي نجحت سابقاً تعيد نتيجتها المحفوظة بلا تنفيذ مكرر). `GET /api/sessions/{id}/receipts` → `{"receipts":[...]}` (الأحدث أولاً)، وتُضاف `receipts` و`previews` لتفاصيل الجلسة. CLI: `kai retry --session <id> [--json]`.
- **Browser/computer previews**: عند `browser_screenshots=true` تلتقط أداة `browser` لقطة PNG بعد `open`/`click` وعند action `screenshot` وتحفظها في `<data_dir>/media/browser-*.png`؛ أداة `computer_use` تسجل لقطاتها `screen-*.png` أيضاً. تُربط الـpreview بـ`session_id` عبر سياق الأداة، بحد 50 لكل جلسة (تُحذف الأقدم بأمان)، و`url` يُنقّى من query/fragment/userinfo.
  - `GET /api/sessions/{id}/previews` → `{"previews":[{"id","url","title","kind":"screenshot","created_at","filename"}]}` (الأحدث أولاً؛ `url` هو مصدر الصفحة منقّى أو فارغ لسطح المكتب، و`filename` اسم الملف الآمن داخل `<data_dir>/media` لبناء `/api/media/files/<encoded filename>`؛ لا مسارات مطلقة؛ 404 لجلسة غير موجودة).
  - `GET /api/media/files/{name}` (يتطلب auth) يقدّم الملف من `<data_dir>/media` فقط للأسماء الآمنة والامتدادات المسموحة (`.png,.jpg,.jpeg,.webp,.gif,.mp3,.wav,.ogg`)، يرفض traversal/الروابط الرمزية (400/404)، ويعيد `X-Content-Type-Options: nosniff`.
