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
  /** البوت المالك للجلسة إن وفّره الخادم. */
  bot_id?: string | null;
}

export interface BotInfo {
  id: string;
  slug: string;
  name: string;
  title: string;
  description: string;
  avatar: string;
  persona: string;
  provider: string | null;
  model: string | null;
  skill_names: string[];
  disabled_skills: string[];
  allowed_tools: string[] | null;
  workspace_subdir: string | null;
  language: "ar" | "en";
  approval_policy: "inherit" | "always_ask";
  /** قد يعيدها الخادم قائمة معرّفات أو خريطة قنوات. */
  channels: string[] | Record<string, unknown> | null;
  is_default: boolean;
  created_at: number | string;
  updated_at: number | string;
}

export interface BotTemplate {
  id: string;
  name: string;
  title: string;
  description: string;
  icon?: string | null;
  persona: string;
  skill_names: string[];
  language: "ar" | "en";
}

export interface BotsResponse {
  bots: BotInfo[];
  templates: BotTemplate[];
  default_bot_id: string;
}

export interface BotTemplatesResponse {
  templates: BotTemplate[];
}

export interface BotResponse {
  bot: BotInfo;
}

export interface BotCreatePayload {
  name: string;
  slug?: string;
  title?: string;
  description?: string;
  avatar?: string;
  persona?: string;
  provider?: string | null;
  model?: string | null;
  skill_names?: string[];
  disabled_skills?: string[];
  allowed_tools?: string[];
  workspace_subdir?: string;
  language?: "ar" | "en";
  approval_policy?: "inherit" | "always_ask";
  template_id?: string;
}

export type BotUpdatePayload = Omit<Partial<BotCreatePayload>, "template_id">;

export interface BotConversation {
  session_id: string;
  bot_id: string;
  channel: string;
  chat_id: string | number;
  title: string;
  updated_at: number | string;
  /** اسم بديل لمعرّف الجلسة قد يعيده الخادم في قائمة محادثات البوت. */
  id?: string;
}

export interface BotConversationsResponse {
  conversations: BotConversation[];
}

export interface BotDeleteResponse {
  deleted: boolean;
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
  key_count?: number;
  last4?: string[];
}

export interface ProviderStatus {
  id: string;
  configured: boolean;
  key_count: number;
  last4: string[];
}

export interface ProvidersStatusResponse {
  providers: ProviderStatus[];
}

export interface ProviderCatalogEntry {
  id: string;
  label: string;
  kind: string;
  base_url: string;
  default_models: string[];
  docs_url: string;
  requires_key: boolean;
  configurable: boolean;
  notes: string;
  has_key: boolean;
  configured: boolean;
}

export interface ProviderCatalogResponse {
  providers: ProviderCatalogEntry[];
}

export interface ProviderKeyResponse {
  provider?: ProviderInfo | Record<string, unknown>;
  status?: ProvidersStatusResponse;
}

export interface ModelsResponse {
  models: ModelEntry[];
  errors: { provider: string; error: string }[];
  active: { provider: string; model: string };
  providers: ProviderInfo[];
}

export type MemoryScope = "global" | "project" | "session";
export type MemoryReviewDecision = "deferred" | "admitted" | "refused";
export type RecallDiscardReason = "scope_mismatch" | "no_match" | "token_budget" | "duplicate";

export interface MemoryScoreBreakdown {
  vector?: number;
  keyword?: number;
  combined?: number;
  vector_weight?: number;
}

export interface MemoryItem {
  id: number;
  kind: string;
  content: string;
  tags: string;
  scope?: MemoryScope | string;
  reason?: string;
  use_count?: number;
  last_used_at?: number | string | null;
  created_at: number;
  updated_at: number;
  score?: number;
  match_type?: "hybrid" | "keyword" | "vector" | string;
  scores?: MemoryScoreBreakdown;
}

export interface MemoryReview {
  id: number;
  candidate: string;
  kind: string;
  tags: string;
  scope: MemoryScope | string;
  decision: MemoryReviewDecision | string;
  reason: string;
  created_at: number | string;
  decided_at?: number | string | null;
}

export interface MemoryReviewsResponse {
  reviews: MemoryReview[];
}

export interface MemoryReviewAdmitResponse {
  review: MemoryReview;
  memory: MemoryItem;
}

export interface MemoryReviewRefuseResponse {
  review: MemoryReview;
}

export interface MemoryProposalResponse {
  review?: MemoryReview;
  memory?: MemoryItem;
}

export interface RecallPreviewItem {
  id: number;
  content: string;
  kind: string;
  scope: MemoryScope | string;
  tags: string;
  score: number;
}

export interface RecallDiscardedItem {
  id: number;
  content: string;
  kind: string;
  scope: MemoryScope | string;
  reason: RecallDiscardReason | string;
}

export interface RecallPreviewResponse {
  items: RecallPreviewItem[];
  used_tokens: number;
  budget: number;
  discarded: RecallDiscardedItem[];
}

export interface MemorySummaryMostUsed {
  id: number | string;
  content: string;
  kind: string;
  scope: MemoryScope | string;
  use_count: number;
}

export interface MemorySummaryRecentlyUsed {
  id: number | string;
  content: string;
  kind: string;
  scope: MemoryScope | string;
  last_used_at?: number | string | null;
}

export interface MemorySummaryResponse {
  total_active: number;
  pending_reviews: number;
  refused_reviews: number;
  by_kind: Record<string, number>;
  by_scope: Record<string, number>;
  most_used: MemorySummaryMostUsed[];
  recently_used: MemorySummaryRecentlyUsed[];
  unused_count: number;
}

export interface MemoryProposalPayload {
  content: string;
  kind?: string;
  tags?: string;
  scope?: MemoryScope | string;
  reason?: string;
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
  /** المجلد الحقيقي إن أعاده الخادم (بديل/إضافة إلى path) لإزالة التكرار واستهداف المهارة. */
  real_path?: string;
  realpath?: string;
  resolved_path?: string;
  /** حالة التفعيل من السجل (GET /api/skills و /api/skills/catalog). */
  enabled?: boolean;
  disabled?: boolean;
  revoked?: boolean;
  revocation_reason?: string;
  /** حقول سحب إضافية إن أعادها الخادم مع صف المهارة. */
  revoked_at?: string;
  revoked_versions?: string[];
  tags?: string[];
  triggers?: string[];
  platforms?: string[];
  related_skills?: string[];
  requires_tools?: string[];
  references_count?: number;
  files_count?: number;
  /** تظهر في استجابة الكتالوج. */
  builtin?: boolean;
  installed?: boolean;
  managed?: boolean;
}

export interface SkillFile {
  path: string;
  kind: string;
  size: number;
  /** اختياري إن أضافه الخادم مستقبلاً لعرض محتوى المرجع. */
  content?: string;
}

export interface SkillFull extends SkillSummary {
  instructions: string;
  metadata: Record<string, unknown>;
  /** نص SKILL.md الخام كما يعيده GET /api/skills/{name}. */
  content?: string;
  files?: SkillFile[];
}

export interface RevokedSkill {
  name: string;
  reason: string;
  revoked_at?: string;
  versions?: string[];
  /** قد يعيد الخادم حظر مصدر (repo/url) دون اسم مهارة محدد. */
  repos?: string[];
  urls?: string[];
}

export interface SkillsResponse {
  skills: SkillSummary[];
  errors: Record<string, string[]>;
  revoked?: RevokedSkill[];
  revocation_errors?: string[];
  disabled?: string[];
  disabled_errors?: string[];
  lock_errors?: string[];
}

export interface SkillsCatalogResponse {
  skills: SkillSummary[];
  disabled: string[];
  errors: Record<string, string[]>;
  revocation_errors: string[];
}

export interface SkillScanFinding {
  rule: string;
  severity: string;
  message: string;
  path?: string;
  line?: number;
}

export interface SkillScanResult {
  severity: string;
  findings: SkillScanFinding[];
  scanned_files?: number;
  scanned_bytes?: number;
  truncated?: boolean;
}

export interface SkillMutationResult {
  skill: SkillFull;
  scan: SkillScanResult | null;
}

export interface SkillInstallPayload {
  source: "local" | "github" | "zip";
  identifier: string;
  commit?: string;
  allow_branch?: boolean;
  allow_dangerous?: boolean;
}

export interface SkillUpdatePayload {
  force?: boolean;
  allow_dangerous?: boolean;
}

export interface SkillStateResponse {
  name: string;
  enabled: boolean;
  disabled: boolean;
  skill: SkillSummary | null;
}

export interface SkillFilesResponse {
  name: string;
  files: SkillFile[];
  references_count: number;
  enabled: boolean;
  disabled: boolean;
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

export type McpTransport = "stdio" | "http" | "auto";

export interface McpServer {
  id: string;
  name: string;
  /** نقل الخادم: stdio محلي أو http (Streamable HTTP) أو auto (يحسمه الخادم). */
  transport?: McpTransport | string;
  command?: string | null;
  args?: string[] | null;
  url?: string | null;
  enabled: boolean;
  connected: boolean;
  tools_count?: number;
  tools?: string[];
  env_keys?: string[];
  /** أسماء ترويسات HTTP المحفوظة فقط؛ القيم سرية ولا يعيدها الخادم. */
  header_keys?: string[];
  last_error?: string | null;
  timeout?: number;
}

export interface McpServerPayload {
  name?: string;
  transport?: McpTransport;
  command?: string;
  args?: string[];
  env?: Record<string, string>;
  url?: string;
  headers?: Record<string, string>;
  enabled?: boolean;
  timeout?: number;
}

export interface McpServersResponse {
  servers: McpServer[];
}

export interface McpServerResponse {
  server: McpServer;
}

export interface McpDeleteResponse {
  deleted: boolean;
}

export interface McpTestResult {
  ok: boolean;
  tools?: string[];
  error?: string | null;
}

export type PlanStatus = "queued" | "running" | "completed" | "verified" | "reported_done" | "failed" | "stopped";
export type PlanNodeStatus = "pending" | "running" | "done" | "failed" | "skipped";

export interface PlanSummary {
  id: string | number;
  goal: string;
  status: PlanStatus | string;
  nodes_total?: number;
  nodes_done?: number;
  nodes_failed?: number;
  /** أسماء بديلة تعيدها بعض إصدارات الخادم في ملخص القائمة. */
  node_count?: number;
  done_count?: number;
  max_parallel: number;
  created_at: number | string;
  updated_at: number | string;
  error?: string | null;
}

export interface PlanNode {
  node_id: string;
  title: string;
  prompt: string;
  depends_on: string[];
  verify: boolean;
  status: PlanNodeStatus | string;
  output?: string | null;
  error?: string | null;
  evidence_status?: string | null;
  started_at?: number | string | null;
  finished_at?: number | string | null;
}

export interface PlanDetail extends PlanSummary {
  nodes: PlanNode[];
}

export interface PlansResponse {
  plans: PlanSummary[];
}

export interface PlanResponse {
  plan: PlanDetail | PlanSummary;
}

export interface PlanCreateNodePayload {
  id: string;
  title: string;
  prompt: string;
  depends_on: string[];
  verify?: boolean;
}

export interface PlanCreatePayload {
  goal: string;
  nodes: PlanCreateNodePayload[];
  max_parallel?: number;
}

export type GoalStatus =
  | "queued"
  | "running"
  | "paused"
  | "completed"
  | "completed_unverified"
  | "failed"
  | "stopped";

export interface GoalSummary {
  id: string | number;
  goal: string;
  done_criteria: string;
  status: GoalStatus | string;
  max_rounds: number;
  current_round: number;
  used_seconds: number;
  used_tokens: number;
  max_seconds: number;
  max_tokens: number;
  created_at: number | string;
  updated_at: number | string;
  error?: string | null;
}

export interface GoalRound {
  round_no: number;
  approach: string;
  prompt: string;
  output?: string | null;
  evidence_status?: string | null;
  ok: boolean | null;
  failure_signature?: string | null;
  tokens?: number | null;
  seconds?: number | null;
  started_at?: number | string | null;
  finished_at?: number | string | null;
}

export interface GoalDetail extends GoalSummary {
  approach_history?: unknown;
  rounds?: GoalRound[];
}

export interface GoalsResponse {
  goals: GoalSummary[];
}

export interface GoalResponse {
  goal: GoalDetail | GoalSummary;
}

export interface GoalCreatePayload {
  goal: string;
  done_criteria: string;
  max_rounds?: number;
  max_seconds?: number;
  max_tokens?: number;
}

export type SessionExportFormat = "markdown" | "json";

export interface SessionExportResult {
  text: string;
  filename?: string;
  contentType?: string;
}

export interface SessionImportResponse {
  session: SessionInfo;
  imported_messages: number;
}

export type EvidenceStatus = "answered" | "reported_done" | "verified";
export type EvidenceKind = "tool_result" | "command_exit" | "test_summary" | "user_accepted";

export interface EvidenceEntry {
  kind: EvidenceKind | string;
  source: string;
  ok: boolean;
  detail: string;
  ts: number | string;
}

export interface EvidenceState {
  status: EvidenceStatus;
  entries: EvidenceEntry[];
}

export type RouteTaskClass = "chat" | "research" | "code" | "tools-heavy" | "summarize";
export type RoutingChains = Record<RouteTaskClass, string[]>;

export interface RoutePreviewResponse {
  task_class: string;
  reason: string;
  model: string | null;
  provider: string | null;
  chain: string[];
  enabled: boolean;
}

export interface RouteChangedNotice {
  task_class: string;
  provider?: string | null;
  model?: string | null;
  reason?: string | null;
  previous_model?: string | null;
}

export type ThemePreference = "dark" | "light" | "system";
export type ResolvedTheme = "dark" | "light";
export type AccentName = "cyan" | "azure" | "emerald" | "amber";
export type FontScale = "small" | "medium" | "large";
export type SidebarDensity = "comfortable" | "compact";

export interface AppearanceSettings {
  theme: ThemePreference;
  accent: AccentName;
  font_scale: FontScale;
  sidebar_density: SidebarDensity;
  reduce_motion: boolean;
}

export interface Settings {
  language: "ar" | "en";
  theme: ThemePreference;
  accent?: AccentName;
  font_scale?: FontScale;
  sidebar_density?: SidebarDensity;
  reduce_motion?: boolean;
  routing_enabled?: boolean;
  routing_chains?: Partial<RoutingChains>;
  memory_recall_tokens?: number;
  context_compression?: boolean;
  context_compression_ratio?: number;
  context_keep_recent?: number;
  model_fallback?: string[];
  subagent_profiles?: Record<string, SubagentProfile>;
  subagent_auto_resume?: boolean;
  learning_loop_enabled?: boolean;
  memory_nudges?: boolean;
  memory_nudge_interval?: number;
  session_summaries?: boolean;
  memory_embedding_model?: string;
  memory_hybrid_search?: boolean;
  memory_vector_weight?: number;
  memory_conflict_threshold?: number;
  memory_embedding_base_url?: string;
  memory_reflect_enabled?: boolean;
  memory_reflect_days?: number;
  memory_reflect_limit?: number;
  memory_graph_enabled?: boolean;
  memory_blocks_enabled?: boolean;
  instincts_enabled?: boolean;
  instincts_max_tokens?: number;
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

export interface UsageInfo {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd?: number | null;
  cost_known?: boolean;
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
  usage?: UsageInfo;
}

export type ImportSourceId = "openclaw" | "claude" | "codex" | "cursor" | string;

export interface ImportSourceSummary {
  memories?: number;
  skills?: number;
  settings?: number;
  instructions?: boolean;
}

export interface ImportSource {
  id: ImportSourceId;
  name: string;
  available: boolean;
  path: string | null;
  description?: string;
  root?: string | null;
  summary?: ImportSourceSummary;
}

export interface ImportSourcesResponse {
  sources: ImportSource[];
}

export interface ImportPreviewItems {
  memories?: unknown;
  skills?: unknown;
  settings?: unknown;
  instructions?: unknown;
}

export interface ImportPreviewCounts {
  memories?: number;
  skills?: number;
  settings?: number;
  instructions?: boolean | number;
  skipped?: number;
}

export interface ImportPreviewResponse {
  source: ImportSourceId;
  items?: ImportPreviewItems;
  warnings?: string[];
  available?: boolean;
  root?: string;
  memories?: unknown[] | number;
  skills?: unknown[] | number;
  settings?: unknown;
  instructions?: unknown;
  counts?: ImportPreviewCounts;
  skipped?: number;
}

export interface ImportApplyResponse {
  imported?: Record<string, unknown> | unknown[] | number;
  skipped?: unknown[] | number;
  warnings?: string[];
}

export interface InsightsTotals {
  runs: number;
  tokens: number;
  prompt_tokens: number;
  completion_tokens: number;
  known_cost_usd: number;
  unknown_cost_runs: number;
}

export interface InsightsDay {
  date: string;
  runs: number;
  tokens: number;
  cost_usd?: number | null;
}

export interface InsightsModel {
  model: string;
  runs: number;
  tokens: number;
  cost_usd?: number | null;
}

export interface InsightsTool {
  tool: string;
  calls: number;
}

export interface InsightsResponse {
  days: number;
  totals: InsightsTotals;
  by_day: InsightsDay[];
  by_model: InsightsModel[];
  by_tool: InsightsTool[];
}

export interface PluginInfo {
  id: string;
  name: string;
  version: string;
  description: string;
  enabled: boolean;
  last_error: string | null;
  valid?: boolean;
  errors?: string[];
}

export interface PluginsResponse {
  plugins: PluginInfo[];
}

export interface PluginInstallResponse {
  ok: boolean;
  plugin: PluginInfo;
}

export interface PluginUninstallResponse {
  ok: boolean;
  deleted: boolean;
  id: string;
}

export interface PluginMutationResponse {
  ok?: boolean;
  plugin?: PluginInfo;
  plugins?: PluginInfo[];
  id?: string;
  enabled?: boolean;
  last_error?: string | null;
  valid?: boolean;
  errors?: string[];
}

export interface SubagentProfile {
  provider?: string;
  model?: string;
  max_steps?: number;
  max_seconds?: number;
  max_tool_calls?: number;
  max_tokens?: number;
  temperature?: number;
  max_output_tokens?: number;
}

export interface LearningStatus {
  learning_loop_enabled: boolean;
  memory_nudges: boolean;
  session_summaries: boolean;
  pending_memory_reviews: number;
  pending_skill_drafts: number;
}

export interface SkillDraft {
  id: number;
  name: string;
  base_skill?: string;
  kind: "new" | "improvement" | string;
  description?: string;
  instructions?: string;
  tags?: string;
  status: "pending" | "approved" | "refused" | string;
  source_session_id?: string;
  source_run_id?: string;
  reason?: string;
  reviewer?: string;
  created_at?: number;
  decided_at?: number | null;
}

export interface SkillDraftActivation {
  ok: boolean;
  skill?: Record<string, unknown>;
  error?: string;
}

export interface SkillDraftDecisionResponse {
  draft: SkillDraft;
  activation?: SkillDraftActivation | null;
}

export interface SkillDraftsResponse {
  drafts: SkillDraft[];
  skill_drafts?: SkillDraft[];
}

export interface ApprovalLease {
  id: number;
  tool: string;
  session_id: string;
  level: "write" | "execute" | string;
  reason?: string;
  created_by?: string;
  created_at: number;
  expires_at: number;
  revoked_at?: number | null;
  active?: boolean;
}

export interface ApprovalLeaseCreatePayload {
  tool: string;
  session_id: string;
  level: "write" | "execute";
  ttl_seconds: number;
  reason?: string;
}

export interface ApprovalLeasesResponse {
  leases: ApprovalLease[];
}

export interface ApprovalLeaseCreateResponse {
  lease?: ApprovalLease;
  [key: string]: unknown;
}

export interface ApprovalLeaseMutationResponse {
  revoked: boolean | number;
  lease?: ApprovalLease;
}

export interface PairingIssuePayload {
  user_id: number;
  chat_id?: number;
  ttl_seconds: number;
}

export interface PairingIssued {
  id: number;
  platform: string;
  user_id: number;
  chat_id: number | null;
  code: string;
  created_at: number;
  expires_at: number;
  ttl_seconds?: number;
}

export interface PairingCode {
  id: number;
  platform: string;
  user_id: number;
  chat_id: number | null;
  created_at: number;
  expires_at: number;
  expired: boolean;
  used: boolean;
  revoked: boolean;
}

export interface PairingCodesResponse {
  codes: PairingCode[];
}

export interface ChannelSecretInfo {
  set: boolean;
  last4: string;
}

export interface ChannelStatus {
  id: string;
  name: string;
  description: string;
  available: boolean;
  configured?: boolean;
  configured_enabled?: boolean;
  enabled?: boolean;
  running?: boolean;
  token_set?: boolean;
  last4?: string;
  secrets?: Record<string, ChannelSecretInfo>;
  errors?: string[];
  pending_requests?: unknown[];
  last_error?: string | null;
  bot_profile_id?: string | null;
  [key: string]: unknown;
}

export interface ChannelsResponse {
  channels: ChannelStatus[];
}

export interface ChannelResponse {
  channel: ChannelStatus;
}

export interface ChannelTestResult {
  ok: boolean;
  id?: string;
  message?: string;
  error?: string | null;
  latency_ms?: number | null;
  details?: Record<string, unknown>;
}

export interface ChannelSendResponse {
  ok: boolean;
  message_id?: string | null;
}

export interface MediaCapabilityConfig {
  base_url: string;
  model: string;
  mime: string;
  timeout: number;
  api_key_set: boolean;
  api_key_last4: string;
  configured: boolean;
  size?: string;
  voice?: string;
  language?: string;
}

export interface MediaConfigResponse {
  media: {
    image: MediaCapabilityConfig;
    tts: MediaCapabilityConfig;
    stt: MediaCapabilityConfig;
  };
}

export interface MediaConfigPayload {
  image?: Record<string, unknown>;
  tts?: Record<string, unknown>;
  stt?: Record<string, unknown>;
}

export interface MediaOperationResult {
  ok: boolean;
  error?: string | null;
  output?: string;
  path?: string;
  relative_path?: string;
  name?: string;
  mime?: string;
  bytes?: number;
  metadata?: Record<string, unknown>;
  text?: string;
  [key: string]: unknown;
}

export interface MediaFileInfo {
  name: string;
  relative_path: string;
  size: number;
  modified_at: number;
  mime: string;
}

export interface MediaFilesResponse {
  files: MediaFileInfo[];
}

export interface SessionPreview {
  id: string | number;
  url: string;
  title?: string;
  kind?: string;
  created_at?: number | string | null;
  /** Optional filename when served by the backend's session preview API. */
  filename?: string;
}

export interface SessionPreviewsResponse {
  previews: SessionPreview[];
}

export type ThreadState = "running" | "needs" | "done" | "failed" | "archived";

export interface BotThread {
  id: number;
  bot_id: string;
  title: string;
  session_id: string;
  state: ThreadState | string;
  archived: boolean;
  parent_thread_id?: number | null;
  last_activity_at: number;
  created_at: number;
  updated_at: number;
  meta?: Record<string, unknown>;
}

export interface ThreadsResponse {
  threads: BotThread[];
}

export interface ThreadResponse {
  thread: BotThread;
}

export interface TurnReceipt {
  id: number;
  submission_id?: string;
  session_id?: string;
  run_id?: string;
  attempt?: number;
  status?: string;
  user_text?: string;
  error?: string;
  tools?: unknown[];
  created_at?: number;
  updated_at?: number;
  finished_at?: number | null;
  [key: string]: unknown;
}

export interface ThreadDetailResponse {
  thread: BotThread;
  messages: StoredMessage[];
  receipts?: TurnReceipt[];
}

export interface ThreadCreatePayload {
  title?: string;
  session_id?: string;
  parent_thread_id?: number | null;
  state?: string;
  meta?: Record<string, unknown>;
}

export interface ThreadPatchPayload {
  title?: string;
  state?: string;
  archived?: boolean;
  meta?: Record<string, unknown>;
  bot_id?: string;
}

export interface ThreadMessagePayload {
  text: string;
  model?: string | null;
  agent_mode?: boolean;
  approve_tools?: boolean;
}

export interface ThreadMessageResponse {
  thread: BotThread;
  content: string;
  events: Record<string, unknown>[];
  approval_requested?: boolean;
}

export interface RoomMemberDetail {
  bot_id: string;
  role?: string;
  joined_at?: number;
}

export interface RoomMemory {
  id: number;
  room_id?: number;
  content: string;
  kind?: string;
  tags?: string;
  created_by?: string;
  created_at?: number;
}

export interface RoomMessage {
  id: number;
  room_id?: number;
  sender_type: "user" | "bot" | "system" | string;
  sender_id: string;
  content: string;
  mentions?: string[];
  created_at: number;
}

export interface RoomSummary {
  id: number;
  title: string;
  revision: number;
  members: string[];
  member_details?: RoomMemberDetail[];
  created_at: number;
  updated_at: number;
  memory_count?: number;
  message_count?: number;
  last_message_at?: number | null;
}

export interface RoomDetail extends RoomSummary {
  memory?: RoomMemory[];
  messages?: RoomMessage[];
}

export interface RoomsResponse {
  rooms: RoomSummary[];
}

export interface RoomResponse {
  room: RoomDetail;
}

export interface RoomMessagesResponse {
  messages: RoomMessage[];
}

export interface RoomPostMessageResponse {
  message: RoomMessage;
  replies: RoomMessage[];
  mentioned: string[];
  unmatched_mentions: string[];
  room: RoomSummary;
}

export interface TerminalStatus {
  id: string;
  device: string;
  kind: "local" | "ssh" | string;
  folder: string;
  title: string;
  state: "running" | "exited" | "closed" | string;
  mode: "pty" | "pipes" | string;
  command?: string;
  created_at: number;
  last_activity_at: number;
  cols: number;
  rows: number;
  exit_code?: number;
  output?: string;
}

export interface TerminalTreeSession {
  id: string;
  title: string;
  state: string;
  created_at: number;
}

export interface TerminalFolder {
  path: string;
  sessions: TerminalTreeSession[];
}

export interface TerminalDevice {
  id: string;
  name: string;
  kind: "local" | "ssh" | string;
  folders: TerminalFolder[];
}

export interface TerminalTreeResponse {
  devices: TerminalDevice[];
}

export interface TerminalResponse {
  terminal: TerminalStatus;
}

export interface BackupPreviewItem {
  name: string;
  kind: string;
  exists: boolean;
  size: number;
  sanitized: boolean;
  will_be_created: boolean;
}

export interface BackupPreviewResponse {
  schema: string;
  data_dir: string;
  included: BackupPreviewItem[];
  excluded: string[];
  warnings: string[];
  total_bytes: number;
}

export interface CommandShortcut {
  id: string;
  keys: string;
  keys_mac?: string;
  scope?: string;
  description: string;
}

export interface ShortcutsResponse {
  shortcuts: CommandShortcut[];
}


export interface MemoryEmbeddingsStatus {
  model: string;
  hybrid_search: boolean;
  vector_weight: number;
  total_memories: number;
  embedded: number;
  missing: number;
  available: boolean;
}

export interface MemoryEmbeddingsBackfillResult {
  model: string;
  total: number;
  embedded: number;
  skipped: number;
  failed: number;
  available: boolean;
}

export interface MemoryConflict {
  id: number;
  kind: "supersede" | "merge" | string;
  old_memory_id: number;
  new_memory_id: number;
  similarity: number;
  method?: string;
  status: "pending" | "resolved" | string;
  resolution?: string | null;
  resolved_memory_id?: number | null;
  reason?: string;
  evidence?: unknown;
  review_id?: number | null;
  old_content?: string;
  new_content?: string;
  created_at?: number;
  resolved_at?: number | null;
  [key: string]: unknown;
}

export interface MemoryConflictsResponse {
  conflicts: MemoryConflict[];
}

export interface MemoryConflictResolvePayload {
  action: "keep_old" | "use_new" | "merge";
  confirm: true;
  merged_content?: string;
  reviewer?: string;
}

export interface MemoryConflictResolveResponse {
  conflict: MemoryConflict;
  action: string;
  memory?: MemoryItem | null;
  old_memory?: MemoryItem | null;
  lineage?: Record<string, unknown>[];
}

export interface MemoryReflectResponse {
  ok: boolean;
  source?: string;
  days?: number;
  created?: MemoryReview[];
  skipped?: number;
  count?: number;
  model?: string;
  message?: string;
}

export interface MemoryBlock {
  id: number;
  kind: "persona" | "project" | "user" | string;
  title: string;
  content: string;
  created_at: number;
  updated_at: number;
}

export interface MemoryBlocksResponse {
  blocks: MemoryBlock[];
}

export interface MemoryBlockResponse {
  block: MemoryBlock;
}

export interface GraphEntity {
  id: number;
  name: string;
  kind: string;
  normalized_name?: string;
  created_at?: number;
  updated_at?: number;
}

export interface GraphRelation {
  id: number;
  source_entity_id: number;
  target_entity_id: number;
  source: string;
  target: string;
  relation_type: string;
  source_memory_id?: number | null;
  valid_from?: number;
  valid_to?: number | null;
  created_at?: number;
}

export interface MemoryGraphResponse {
  query: string;
  valid_at: number;
  entities: GraphEntity[];
  relations: GraphRelation[];
}

export interface GraphEntityResponse {
  entity: GraphEntity;
}

export interface GraphRelationResponse {
  relation: GraphRelation;
}

export interface Instinct {
  id: number;
  text: string;
  tags: string[];
  scope: string;
  status: "pending" | "active" | "rejected" | string;
  confidence: number;
  evidence: unknown[];
  created_at: number;
  updated_at: number;
}

export interface InstinctsResponse {
  instincts: Instinct[];
}

export interface InstinctResponse {
  instinct: Instinct;
}

export interface InstinctCreatePayload {
  text: string;
  tags?: string[] | string;
  scope?: string;
  status?: string;
  confidence?: number;
  evidence?: unknown[];
}

export interface InstinctExtractResponse {
  ok: boolean;
  created: Instinct[];
  skipped?: number;
  source?: string;
  count?: number;
}

export interface BenchTask {
  id: string;
  name: string;
  category: string;
  prompt: string;
  validator: string;
}

export interface BenchSuite {
  id: string;
  name: string;
  description: string;
  categories: string[];
  tasks: BenchTask[];
}

export interface BenchSuitesResponse {
  suites: BenchSuite[];
}

export interface BenchResult {
  id: string;
  name: string;
  category: string;
  prompt: string;
  mock: boolean;
  output: string;
  passed: boolean;
  validator: string;
  detail: string;
  error?: string | null;
  duration_ms?: number | null;
}

export interface BenchComparison {
  previous_run_id: number;
  previous_score: number;
  delta: number;
  regression: boolean;
  regressed_tasks: string[];
}

export interface BenchRunResponse {
  ok: boolean;
  run_id?: number;
  suite: string;
  mock: boolean;
  model: string;
  score: number;
  passed: number;
  total: number;
  duration_ms: number;
  cost_usd?: number | null;
  results: BenchResult[];
  comparison?: BenchComparison | null;
}

export interface BenchRunRecord {
  id: number;
  suite: string;
  model: string;
  score: number;
  passed: number;
  total: number;
  duration_ms: number;
  cost_usd?: number | null;
  results?: BenchResult[];
  created_at: number;
}

export interface BenchRunsResponse {
  runs: BenchRunRecord[];
}

export interface SkillImprovementDraft extends SkillDraft {
  diff?: string;
  base_version?: string;
  evidence_count?: number;
  skill?: string;
}

export interface SkillImprovementResponse {
  ok: boolean;
  draft: SkillImprovementDraft;
  diff?: string;
  skill: string;
  base_version?: string;
  evidence_count?: number;
}

export interface SkillVersion {
  id: number;
  skill_name: string;
  version: string;
  description: string;
  instructions: string;
  source_draft_id?: number | null;
  created_at: number;
}

export interface SkillVersionsResponse {
  versions: SkillVersion[];
}

export interface SkillRollbackResponse {
  ok: boolean;
  skill: SkillFull;
  restored_version_id: number;
  replaced_version_id: number;
}
