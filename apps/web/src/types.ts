export interface ToolCall {
  id: string;
  name: string;
  arguments: Record<string, unknown>;
}

export interface SessionInfo {
  id: string;
  title: string;
  created_at: number;
  updated_at: number;
  message_count?: number;
  preview?: string | null;
}

export interface StoredMessage {
  role: "system" | "user" | "assistant" | "tool";
  content: string;
  tool_calls?: ToolCall[] | string | null;
  tool_call_id?: string | null;
  name?: string | null;
  /** مصدر الرسالة إن وفّره الخادم: user | gateway | scheduler … */
  source?: string | null;
  /** رسالة أضافها النظام/البوابة تلقائياً وليست من المستخدم. */
  automatic?: boolean;
}

export interface ModelEntry {
  provider: string;
  id: string;
  label: string;
  size: string;
  family: string;
  local: boolean;
  key: string;
}

export interface ProviderInfo {
  id: string;
  kind: string;
  label: string;
  base_url: string;
  has_key: boolean;
  key_hint: string;
  models: string[];
  enabled: boolean;
  requires_key: boolean;
}

export interface ModelsResponse {
  models: ModelEntry[];
  errors: { provider: string; error: string }[];
  active: { provider: string; model: string };
  providers: ProviderInfo[];
}

export interface MemoryItem {
  id: number;
  kind: string;
  content: string;
  tags: string;
  created_at: number;
  updated_at: number;
}

export interface SkillSummary {
  name: string;
  version: string;
  description: string;
  tools: string[];
  dependencies: string[];
  author: string;
  license: string;
  path: string;
  /** المصدر المعلن في SKILL.md (builtin / local / github / رابط…). */
  source?: string;
  /** هل المصدر ضمن قائمة المصادر الموثوقة في الخادم؟ */
  source_trusted?: boolean;
  /** فئة اختيارية إن وفّرها الخادم أو ملف المهارة. */
  category?: string;
}

export interface SkillFull extends SkillSummary {
  instructions: string;
  metadata: Record<string, unknown>;
}

export interface RevokedSkill {
  name: string;
  reason: string;
  revoked_at?: string;
  versions?: string[];
}

export interface SkillsResponse {
  skills: SkillSummary[];
  errors: Record<string, string[]>;
  revoked?: RevokedSkill[];
  revocation_errors?: string[];
}

export interface PendingConnectionRequest {
  user_id: number;
  chat_id: number;
  username?: string | null;
  first_name?: string | null;
  last_name?: string | null;
  seen_at?: number | string | null;
}

export interface ConnectionInfo {
  id: string;
  name: string;
  description: string;
  available: boolean;
  configured: boolean;
  token_set?: boolean;
  enabled: boolean;
  running: boolean;
  bot_username?: string | null;
  bot_name?: string | null;
  allowed_users?: number[];
  allowed_chats?: number[];
  allowlist_empty?: boolean;
  pending_requests?: PendingConnectionRequest[];
  last_error?: string | null;
  poll_timeout?: number;
  approval_timeout?: number;
}

export interface ConnectionsResponse {
  connections: ConnectionInfo[];
}

export interface ConnectionUpdate {
  token?: string;
  allowed_users?: number[];
  allowed_chats?: number[];
  enabled?: boolean;
  poll_timeout?: number;
  approval_timeout?: number;
}

export interface ConnectionTestResult {
  ok: boolean;
  bot_username?: string | null;
  bot_name?: string | null;
  bot_id?: number | string | null;
  error?: string | null;
}

export interface ConnectionAllowPayload {
  user_id?: number;
  chat_id?: number;
}

export interface TaskInfo {
  id: number;
  name: string;
  prompt: string;
  schedule_type: "once" | "interval" | "cron";
  schedule_expr: string;
  next_run_at: number | null;
  status: "active" | "paused" | "completed" | "failed";
  created_at: number;
  last_run_at: number | null;
  run_count: number;
  notify: boolean;
}

export interface RunInfo {
  id: number;
  task_id: number;
  task_name?: string;
  started_at: number;
  finished_at: number | null;
  status: string;
  output: string;
  error: string;
}

export interface ToolInfo {
  name: string;
  description: string;
  permission: string;
  timeout: number;
  parameters: Record<string, unknown>;
}

export interface Settings {
  language: "ar" | "en";
  theme: "dark" | "light";
  active_provider?: string;
  active_model?: string;
  auto_approve: string[];
  allowed_roots: string[];
  max_steps: number;
  max_seconds: number;
  max_tool_calls: number;
  max_tokens: number;
  temperature: number;
  max_output_tokens: number;
  max_context_tokens: number;
  [k: string]: unknown;
}

export interface SystemInfo {
  os: string;
  os_release: string;
  platform: string;
  machine: string;
  python: string;
  cpu_count: number;
  workspace: string;
  disk?: { total_gb: number; free_gb: number };
  ram?: { total_gb: number; available_gb: number; percent: number } | null;
  kai_version: string;
  data_dir: string;
  active_provider: string;
  active_model: string;
  memory_stats: { sessions: number; messages: number; memories: number; summaries: number };
  tools: number;
  skills: number;
  scheduler_running: boolean;
}

export interface ApprovalRequest {
  id: string;
  tool: string;
  arguments: Record<string, unknown>;
  level: string;
  summary: string;
}

export interface LiveTool {
  id: string;
  name: string;
  arguments: Record<string, unknown>;
  status: "running" | "ok" | "error" | "denied";
  output?: string;
  error?: string;
}

export interface UIMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  automatic?: boolean;
  streaming?: boolean;
  error?: string;
  toolCalls?: ToolCall[];
  toolResults?: { id: string; name: string; ok: boolean; output?: string; error?: string }[];
  usage?: { prompt_tokens: number; completion_tokens: number; total_tokens: number };
}
