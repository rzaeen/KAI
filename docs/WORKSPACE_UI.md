# KAI Workspace UI REST Contract (Phase 1)

كل المسارات تتطلب مصادقة الـ gateway القائمة (`Authorization: Bearer <KAI_TOKEN>` عند تفعيلها)، ما عدا WebSocket الطرفية الذي يقبل `?token=` أو ترويسة Bearer. كل الردود JSON بلا أسرار. الحالات النصية للخيوط: `running | needs | done | failed | archived`.

## 1) مواضيع البوتات (Threads)

`Thread`:
```json
{
  "id": 1, "bot_id": "bot-...", "title": "...", "session_id": "thread-...",
  "state": "done", "archived": false, "parent_thread_id": null,
  "last_activity_at": 0.0, "created_at": 0.0, "updated_at": 0.0, "meta": {}
}
```
- `GET /api/bots/{bot_id}/threads?include_archived=true` → `{"threads":[Thread]}` (الأحدث نشاطاً أولاً؛ bot_id يقبل id أو slug).
- `POST /api/bots/{bot_id}/threads` body `{"title"?, "session_id"?, "parent_thread_id"?, "state"?, "meta"?}` → `{"thread": Thread}`. ينشئ جلسة KAI إن لم تكن session_id موجودة.
- `GET /api/threads/{id}` → `{"thread": Thread, "messages":[...], "receipts":[...]}`.
- `PATCH /api/threads/{id}` body `{"title"?, "state"?, "archived"?, "meta"?, "bot_id"?}` → `{"thread": Thread}`. `meta` تُدمج. archived=false مع state=archived يعيد done.
- `DELETE /api/threads/{id}` = أرشفة فقط → `{"thread": Thread(state="archived", archived=true), "archived": true}`.
- `POST /api/threads/{id}/messages` body `{"text":"...", "model"?, "agent_mode"?=true, "approve_tools"?=false}` → `{"thread": Thread, "content":"...", "events":[...], "approval_requested": bool}`. يرسل في جلسة الموضوع ويفتحها، ويحدّث الحالة تلقائياً: running أثناء الدور، needs عند طلب موافقة/توضيح، done عند النجاح، failed عند الخطأ. الخيط المؤرشف يُرفض بـ 400.

## 2) الغرف متعددة البوتات (Rooms)

`Room`:
```json
{
  "id": 1, "title": "...", "revision": 3, "members": ["bot-1","bot-2"],
  "member_details": [{"bot_id":"bot-1","role":"member","joined_at":0.0}],
  "created_at": 0.0, "updated_at": 0.0
}
```
في قائمة الغرف تُضاف `memory_count`, `message_count`, `last_message_at`. في `GET /api/rooms/{id}` تُضاف `memory:[RoomMemory]` و`messages:[RoomMessage]` (آخر 100).

`RoomMessage`: `{"id","room_id","sender_type":"user|bot|system","sender_id","content","mentions":["bot-id"],"created_at"}`.
`RoomMemory`: `{"id","room_id","content","kind","tags","created_by","created_at"}`.

- `GET /api/rooms` → `{"rooms":[Room+summary]}`.
- `POST /api/rooms` body `{"title":"...", "member_ids":["bot-id"...]}` → `{"room": Room}` (حد 20 عضواً).
- `GET /api/rooms/{id}` → `{"room": RoomDetail}`.
- `PATCH /api/rooms/{id}` body `{"title"?, "revision"?}` → `{"room": Room}`؛ إن أُرسل revision مخالف للحالي → `409` (revision fencing).
- `POST /api/rooms/{id}/members` body `{"bot_id":"...", "revision"?, "role"?="member"}` → `{"room": Room}`؛ `revision` غير مطابق → `409`، تجاوز الحد → `400`.
- `DELETE /api/rooms/{id}/members/{bot_id}?revision=` → `{"room": Room}`؛ تعارض revision → `409`.
- `GET /api/rooms/{id}/messages?limit=100&after_id=` → `{"messages":[RoomMessage]}`.
- `POST /api/rooms/{id}/messages` body `{"text":"...", "sender_type"?="user", "sender_id"?="user"}` → `{"message": RoomMessage, "replies":[RoomMessage], "mentioned":[bot-id], "unmatched_mentions":[token], "room": Room}`. يوجّه `@bot-id` (أو `@slug`) للأعضاء فقط عبر BotDispatcher/جلسة القناة `room`، ويسجل ردود البوتات، ويضيف ذاكرة الغرفة المشتركة إلى سياق البوت. حدود: 20 عضواً، 4000 حرف للرسالة، 20 رسالة/60 ثانية لكل غرفة (429 عند التجاوز).
- `GET /api/rooms/{id}/stream?once=false&timeout=30` (SSE): `event: ready` ثم `event: message` لكل رسالة جديدة (حقول RoomMessage)، و`: ping` دورياً؛ مع `once=true` يرسل `event: snapshot` بالشكل `{"room": Room, "messages":[RoomMessage]}` ثم يغلق. `timeout` 0.1..60.
- `GET /api/rooms/{id}/memory` → `{"memory":[RoomMemory]}`.
- `POST /api/rooms/{id}/memory` body `{"content":"...", "kind"?="fact", "tags"?, "created_by"?, "confirm": true}` → `{"memory": RoomMemory}`؛ بدون `confirm:true` → 400، الأسرار مرفوضة.
- `DELETE /api/rooms/{id}/memory/{memory_id}?confirm=true` → `{"deleted": true, "id": ...}`؛ بدون تأكيد 400، غير موجود 404.

## 3) الطرفية (Terminals)

- `GET /api/terminals/tree` →
```json
{"devices":[
  {"id":"local","name":"هذا الجهاز · This device","kind":"local",
   "folders":[{"path":"C:/workspace","sessions":[{"id":"...","title":"...","state":"running","created_at":0.0}]}]},
  {"id":"ssh:prod","name":"prod","kind":"ssh","folders":[{"path":"~","sessions":[]}]}
]}
```
(المضيفون يُقرؤون من `~/.ssh/config` عبر `Host`؛ الجلسات المغلقة لا تظهر).
- `POST /api/terminals` body `{"device":"local"|"ssh:<alias>", "folder"?, "command"?, "cols"?=100, "rows"?=30, "title"?}` → `{"terminal": TerminalStatus}`. `command` اختياري ويجب أن يكون اسم برنامج بسيطاً من قائمة سماح (bash/sh/zsh/fish/pwsh/powershell/cmd/python/python3/node + `settings.terminal_allowed_commands`)؛ رفض أي metacharacter/مسار/حقن. مجلد local يجب أن يكون داخل مساحة العمل/`allowed_roots`؛ مجلد ssh يُقتبس بأمان.
- `TerminalStatus`: `{"id","device","kind":"local"|"ssh","folder","title","state":"running"|"exited"|"closed","mode":"pty"|"pipes","command","created_at","last_activity_at","cols","rows","exit_code"?}` (`GET /api/terminals/{id}` يضيف `output`).
- `GET /api/terminals/{id}` → `{"terminal": TerminalStatus}`؛ `DELETE /api/terminals/{id}` → `{"deleted": true, "id": ...}`.
- `POST /api/terminals/{id}/input` body `{"data":"..."}` → `{"ok": true, "id","state"}` (حد 4096 حرفاً).
- `POST /api/terminals/{id}/resize` body `{"cols":100,"rows":30}` → `{"ok": true,"cols","rows"}` (cols 20..240، rows 5..100).
- `GET /api/terminals/{id}/output` → `{"terminal": TerminalStatus+output, "output": "..."}` (بديل polling).
- `WS /api/terminals/{id}/stream?token=<KAI_TOKEN>`: أول رسالة `{"type":"snapshot","output":"...","terminal":TerminalStatus}` ثم `{"type":"output","data":"..."}`؛ يستقبل JSON `{"type":"input","data":"..."}` أو `{"type":"resize","cols":..,"rows":..}` أو `{"type":"ping"}` (JSON نص خام يُعامل كإدخال). رموز الإغلاق: 4401 غير مصرح، 4404 جلسة غير موجودة.
- حدود: 8 جلسات نشطة، مدة قصوى 3600 ثانية، خمول 1800 ثانية (تُنظّف عند الطلب/الإغلاق)، مخرج محفوظ آخر 200KB، بيئة منقّاة بلا أسرار. **حد Windows**: PTY حقيقي عبر `pty` على POSIX؛ على Windows تُستخدم pipes كبديل آمن معلن (`mode:"pipes"`) لعدم توفر ConPTY في stdlib. SSH يُشغّل `ssh` كـ argv بلا shell مع `BatchMode=yes` و`StrictHostKeyChecking=yes`.

## 4) صفحات الإدارة

- `GET /api/usage/summary?days=7|30|90` → نفس عقد `/api/insights` بالضبط: `{"days","totals":{"runs","tokens","prompt_tokens","completion_tokens","known_cost_usd","unknown_cost_runs"},"by_day":[{"date","runs","tokens","cost_usd"}],"by_model":[{"model","runs","tokens","cost_usd"}],"by_tool":[{"tool","calls"}]}`؛ أيام أخرى → 400.
- `GET /api/backup/preview` (قراءة فقط بلا كتابة) →
```json
{"schema":"kai.backup.preview.v1","data_dir":"...","included":[{"name":"kai.db","kind":"database","exists":true,"size":123,"sanitized":false,"will_be_created":false}],
 "excluded":["..."],"warnings":["..."],"total_bytes":123}
```
- `GET /api/commands/shortcuts` → `{"shortcuts":[{"id","keys","keys_mac","scope","description"}]}` (اختصارات عامة/المحرر/الدور؛ ليست نصوصاً منسوخة).
