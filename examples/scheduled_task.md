# Example: a recurring morning task

From the **Tasks** panel in the UI:

- Name: `ملخص الصباح`
- Prompt: `اكتب لي ملخصاً قصيراً من ثلاث نقاط عن أولويات اليوم بلطف وبالعربية.`
- Schedule type: `cron`
- Schedule expression: `0 9 * * *` (every day at 09:00 local time)
- Tick "notify" to receive a UI notification when it runs.

Or via API:

```bash
curl -X POST http://127.0.0.1:8765/api/tasks \
  -H "Content-Type: application/json" \
  -d '{"name":"Morning brief","prompt":"Write a short 3-point morning brief in Arabic.","schedule_type":"cron","schedule_expr":"0 9 * * *"}'
```

Unattended runs have no approver attached, so they can only use automatic (`read`) tools.
Use **Run now** to test a task immediately.
