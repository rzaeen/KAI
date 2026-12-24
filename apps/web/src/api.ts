import type {
  BotConversationsResponse, BotCreatePayload, BotDeleteResponse, BotResponse, BotsResponse,
  BotTemplatesResponse, BotUpdatePayload,
  ConnectionAllowPayload, ConnectionInfo, ConnectionTestResult, ConnectionsResponse, ConnectionUpdate,
  McpDeleteResponse, McpServerPayload, McpServerResponse, McpServersResponse, McpTestResult,
  GoalCreatePayload, GoalResponse, GoalsResponse,
  ImportApplyResponse, ImportPreviewResponse, ImportSourcesResponse, InsightsResponse,
  PluginsResponse, PluginMutationResponse, PluginInstallResponse, PluginUninstallResponse,
  MemoryItem, MemoryProposalPayload, MemoryProposalResponse, MemoryReviewAdmitResponse, MemoryReviewsResponse,
  MemorySummaryResponse,
  PlanCreatePayload, PlanResponse, PlansResponse,
  MemoryReviewRefuseResponse, MemoryScope, ModelsResponse, RecallPreviewResponse, RoutePreviewResponse, RunInfo,
  SessionInfo, Settings, SkillFilesResponse, SkillFull,
  SkillInstallPayload, SkillMutationResult, SkillsCatalogResponse, SkillsResponse, SkillStateResponse,
  SessionExportFormat, SessionExportResult, SessionImportResponse,
  SkillUpdatePayload, StoredMessage, SystemInfo, TaskInfo, ToolInfo,
  ProvidersStatusResponse, ProviderKeyResponse, ProviderCatalogResponse,
  LearningStatus, SkillDraftsResponse, SkillDraftDecisionResponse,
  ApprovalLeaseCreatePayload, ApprovalLeasesResponse, ApprovalLeaseCreateResponse, ApprovalLeaseMutationResponse,
  PairingIssuePayload, PairingIssued, PairingCodesResponse,
  ChannelsResponse, ChannelResponse, ChannelTestResult, ChannelSendResponse,
  MediaConfigPayload, MediaConfigResponse, MediaOperationResult, MediaFilesResponse,
  SessionPreviewsResponse,
} from "./types";

const isTauri = typeof location !== "undefined" && (location.protocol === "tauri:" || location.hostname === "tauri.localhost");
export const API_BASE: string = (import.meta.env.VITE_KAI_API as string | undefined) || (isTauri ? "http://127.0.0.1:8765" : "");

export function getToken(): string {
  try { return localStorage.getItem("kai_token") || ""; } catch { return ""; }
}

export function setToken(token: string): void {
  try { localStorage.setItem("kai_token", token); } catch { /* ignore */ }
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function responseError(resp: Response): Promise<ApiError> {
  let detail = `HTTP ${resp.status}`;
  try {
    const raw = await resp.text();
    if (raw) {
      try {
        const data: unknown = JSON.parse(raw);
        if (data && typeof data === "object" && "detail" in data) {
          const value = (data as { detail?: unknown }).detail;
          if (value !== undefined && value !== null && value !== "") {
            detail = typeof value === "string" ? value : JSON.stringify(value);
          }
        } else if (typeof data === "string" && data.trim()) {
          detail = data;
        } else if (raw.trim()) {
          detail = raw.trim();
        }
      } catch {
        if (raw.trim()) detail = raw.trim();
      }
    }
  } catch { /* ignore */ }
  return new ApiError(detail, resp.status);
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { ...(options.headers as Record<string, string> | undefined) };
  if (options.body && !(options.body instanceof FormData)) headers["Content-Type"] = "application/json";
  const token = getToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const resp = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!resp.ok) throw await responseError(resp);
  return resp.json() as Promise<T>;
}

function parseContentDispositionFilename(header: string | null): string | undefined {
  if (!header) return undefined;
  const star = header.match(/filename\*\s*=\s*(?:UTF-8'')?([^;]+)/i);
  if (star?.[1]) {
    const value = star[1].trim().replace(/^"|"$/g, "");
    try { return decodeURIComponent(value); } catch { return value; }
  }
  const quoted = header.match(/filename\s*=\s*"([^"]+)"/i);
  if (quoted?.[1]) return quoted[1].trim();
  const plain = header.match(/filename\s*=\s*([^;]+)/i);
  return plain?.[1]?.trim();
}

export function wsUrl(path: string): string {
  const base = API_BASE || `${location.protocol}//${location.host}`;
  const url = new URL(base);
  const proto = url.protocol === "https:" ? "wss:" : "ws:";
  const token = getToken();
  return `${proto}//${url.host}${path}${token ? `?token=${encodeURIComponent(token)}` : ""}`;
}

function skillTargetQuery(path?: string): string {
  const value = typeof path === "string" ? path.trim() : "";
  return value ? `?path=${encodeURIComponent(value)}` : "";
}

export const api = {
  health: () => request<{ status: string; version: string }>("/api/health"),
  system: () => request<SystemInfo>("/api/system"),
  sessions: (botId?: string) => request<{ sessions: SessionInfo[] }>(`/api/sessions${botId ? `?bot_id=${encodeURIComponent(botId)}` : ""}`),
  createSession: (title?: string, botId?: string) => request<{ session: SessionInfo }>("/api/sessions", { method: "POST", body: JSON.stringify({ title, ...(botId ? { bot_id: botId } : {}) }) }),
  getSession: (id: string) => request<{ session: SessionInfo; messages: StoredMessage[] }>(`/api/sessions/${encodeURIComponent(id)}`),
  renameSession: (id: string, title: string) => request<{ session: SessionInfo }>(`/api/sessions/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify({ title }) }),
  deleteSession: (id: string) => request<{ deleted: boolean }>(`/api/sessions/${encodeURIComponent(id)}`, { method: "DELETE" }),
  exportSession: async (id: string, format: SessionExportFormat): Promise<SessionExportResult> => {
    const headers: Record<string, string> = {};
    const token = getToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const resp = await fetch(
      `${API_BASE}/api/sessions/${encodeURIComponent(id)}/export?format=${encodeURIComponent(format)}`,
      { method: "GET", headers },
    );
    if (!resp.ok) throw await responseError(resp);
    const text = await resp.text();
    return {
      text,
      filename: parseContentDispositionFilename(resp.headers.get("content-disposition")),
      contentType: resp.headers.get("content-type") || undefined,
    };
  },
  importSession: (payload: unknown) => request<SessionImportResponse>("/api/sessions/import", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  importSources: () => request<ImportSourcesResponse>("/api/import/sources"),
  importPreview: (source: string) => request<ImportPreviewResponse>("/api/import/preview", {
    method: "POST",
    body: JSON.stringify({ source }),
  }),
  importApply: (source: string, overwrite: boolean = false) => request<ImportApplyResponse>("/api/import/apply", {
    method: "POST",
    body: JSON.stringify({ source, confirm: true, ...(overwrite ? { overwrite: true } : {}) }),
  }),
  insights: (days: number = 7) => request<InsightsResponse>(`/api/insights?days=${encodeURIComponent(String(days))}`),
  plugins: () => request<PluginsResponse>("/api/plugins"),
  enablePlugin: (id: string) => request<PluginMutationResponse>(`/api/plugins/${encodeURIComponent(id)}/enable`, { method: "POST" }),
  disablePlugin: (id: string) => request<PluginMutationResponse>(`/api/plugins/${encodeURIComponent(id)}/disable`, { method: "POST" }),
  installPlugin: (path: string, overwrite: boolean = false) => request<PluginInstallResponse>("/api/plugins/install", {
    method: "POST",
    body: JSON.stringify({ path, overwrite }),
  }),
  uninstallPlugin: (id: string) => request<PluginUninstallResponse>(`/api/plugins/${encodeURIComponent(id)}`, { method: "DELETE" }),
  search: (q: string, sessionId?: string) => request<{ results: { id: number; session_id: string; role: string; content: string; session_title?: string; created_at: number }[] }>(`/api/search?q=${encodeURIComponent(q)}${sessionId ? `&session_id=${encodeURIComponent(sessionId)}` : ""}`),
  models: () => request<ModelsResponse>("/api/models"),
  setActiveModel: (provider: string, model: string) => request<{ active: { provider: string; model: string } }>("/api/models/active", { method: "POST", body: JSON.stringify({ provider, model }) }),
  saveProvider: (payload: { id: string; kind?: string; label?: string; base_url?: string; api_key?: string; models?: string[]; enabled?: boolean }) => request<{ provider: unknown }>("/api/providers", { method: "POST", body: JSON.stringify(payload) }),
  deleteProvider: (id: string) => request<{ deleted: boolean }>(`/api/providers/${encodeURIComponent(id)}`, { method: "DELETE" }),
  testProvider: (id: string) => request<{ ok: boolean; message: string; latency_ms: number | null; provider: string }>(`/api/providers/${encodeURIComponent(id)}/test`, { method: "POST" }),
  providersStatus: () => request<ProvidersStatusResponse>("/api/providers/status"),
  providerCatalog: () => request<ProviderCatalogResponse>("/api/providers/catalog"),
  addProviderKey: (id: string, key: string) => request<ProviderKeyResponse>(`/api/providers/${encodeURIComponent(id)}/keys`, {
    method: "POST",
    body: JSON.stringify({ key }),
  }),
  removeProviderKey: (id: string, index: number) => request<ProviderKeyResponse>(`/api/providers/${encodeURIComponent(id)}/keys/${encodeURIComponent(String(index))}`, { method: "DELETE" }),
  learningStatus: () => request<LearningStatus>("/api/learning/status"),
  learningDrafts: (status?: string) => request<SkillDraftsResponse>(`/api/learning/drafts${status ? `?status=${encodeURIComponent(status)}` : ""}`),
  skillDrafts: (status?: string) => request<SkillDraftsResponse>(`/api/skills/drafts${status ? `?status=${encodeURIComponent(status)}` : ""}`),
  approveSkillDraft: (id: number | string, reason: string) => request<SkillDraftDecisionResponse>(`/api/learning/drafts/${encodeURIComponent(String(id))}/approve`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  }),
  refuseSkillDraft: (id: number | string, reason: string) => request<SkillDraftDecisionResponse>(`/api/learning/drafts/${encodeURIComponent(String(id))}/refuse`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  }),
  approvalLeases: (includeInactive: boolean = false) => request<ApprovalLeasesResponse>(`/api/approval-leases${includeInactive ? "?active_only=false" : ""}`),
  createApprovalLease: (payload: ApprovalLeaseCreatePayload) => request<ApprovalLeaseCreateResponse>("/api/approval-leases", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  revokeApprovalLease: (id: number) => request<ApprovalLeaseMutationResponse>(`/api/approval-leases/${encodeURIComponent(String(id))}`, { method: "DELETE" }),
  revokeAllApprovalLeases: (sessionId?: string) => request<{ revoked: number }>("/api/approval-leases/revoke-all", {
    method: "POST",
    body: JSON.stringify(sessionId ? { session_id: sessionId } : {}),
  }),
  pairingCodes: (includeInactive: boolean = false) => request<PairingCodesResponse>(`/api/pairing${includeInactive ? "?include_inactive=true" : ""}`),
  issuePairing: (payload: PairingIssuePayload) => request<PairingIssued>("/api/pairing", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  revokePairing: (id: number) => request<{ revoked: boolean }>(`/api/pairing/${encodeURIComponent(String(id))}`, { method: "DELETE" }),
  memories: (kind?: string, scope?: string) => {
    const params = new URLSearchParams();
    if (kind) params.set("kind", kind);
    if (scope) params.set("scope", scope);
    const qs = params.toString();
    return request<{ memories: MemoryItem[] }>(`/api/memories${qs ? `?${qs}` : ""}`);
  },
  searchMemories: (q: string) => request<{ results: MemoryItem[] }>(`/api/memories/search?q=${encodeURIComponent(q)}`),
  addMemory: (content: string, kind: string, tags: string, scope?: string, reason?: string) =>
    request<{ memory: MemoryItem }>("/api/memories", {
      method: "POST",
      body: JSON.stringify({
        content, kind, tags,
        ...(scope ? { scope } : {}),
        ...(reason ? { reason } : {}),
      }),
    }),
  updateMemory: (id: number, patch: { content?: string; kind?: string; tags?: string }) => request<{ memory: MemoryItem }>(`/api/memories/${id}`, { method: "PUT", body: JSON.stringify(patch) }),
  deleteMemory: (id: number) => request<{ deleted: boolean }>(`/api/memories/${id}`, { method: "DELETE" }),
  memorySummary: () => request<MemorySummaryResponse>("/api/memories/summary"),
  memoryReviews: (decision?: string, scope?: MemoryScope | string) => {
    const params = new URLSearchParams();
    if (decision) params.set("decision", decision);
    if (scope) params.set("scope", scope);
    const qs = params.toString();
    return request<MemoryReviewsResponse>(`/api/memories/reviews${qs ? `?${qs}` : ""}`);
  },
  proposeMemory: (payload: MemoryProposalPayload) => request<MemoryProposalResponse>("/api/memories/proposals", { method: "POST", body: JSON.stringify(payload) }),
  admitMemoryReview: (id: number, reason: string) => request<MemoryReviewAdmitResponse>(`/api/memories/reviews/${id}/admit`, { method: "POST", body: JSON.stringify({ reason }) }),
  refuseMemoryReview: (id: number, reason: string) => request<MemoryReviewRefuseResponse>(`/api/memories/reviews/${id}/refuse`, { method: "POST", body: JSON.stringify({ reason }) }),
  recallPreview: (query: string, tokenBudget?: number) => request<RecallPreviewResponse>("/api/memories/recall-preview", {
    method: "POST",
    body: JSON.stringify({ query, ...(tokenBudget !== undefined ? { token_budget: tokenBudget } : {}) }),
  }),
  goals: () => request<GoalsResponse>("/api/goals"),
  goal: (id: string | number) => request<GoalResponse>(`/api/goals/${encodeURIComponent(String(id))}`),
  createGoal: (payload: GoalCreatePayload) => request<GoalResponse>("/api/goals", { method: "POST", body: JSON.stringify(payload) }),
  startGoal: (id: string | number) => request<GoalResponse>(`/api/goals/${encodeURIComponent(String(id))}/start`, { method: "POST" }),
  pauseGoal: (id: string | number) => request<GoalResponse>(`/api/goals/${encodeURIComponent(String(id))}/pause`, { method: "POST" }),
  resumeGoal: (id: string | number) => request<GoalResponse>(`/api/goals/${encodeURIComponent(String(id))}/resume`, { method: "POST" }),
  stopGoal: (id: string | number) => request<GoalResponse>(`/api/goals/${encodeURIComponent(String(id))}/stop`, { method: "POST" }),
  plans: () => request<PlansResponse>("/api/plans"),
  plan: (id: string | number) => request<PlanResponse>(`/api/plans/${encodeURIComponent(String(id))}`),
  createPlan: (payload: PlanCreatePayload) => request<PlanResponse>("/api/plans", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  runPlan: (id: string | number) => request<PlanResponse>(`/api/plans/${encodeURIComponent(String(id))}/run`, { method: "POST" }),
  stopPlan: (id: string | number) => request<PlanResponse>(`/api/plans/${encodeURIComponent(String(id))}/stop`, { method: "POST" }),
  skills: () => request<SkillsResponse>("/api/skills"),
  skillCatalog: () => request<SkillsCatalogResponse>("/api/skills/catalog"),
  skill: (name: string, path?: string) => request<{ skill: SkillFull }>(`/api/skills/${encodeURIComponent(name)}${skillTargetQuery(path)}`),
  skillFiles: (name: string, path?: string) => request<SkillFilesResponse>(`/api/skills/${encodeURIComponent(name)}/files${skillTargetQuery(path)}`),
  installSkill: (payload: SkillInstallPayload) => request<SkillMutationResult>("/api/skills/install", { method: "POST", body: JSON.stringify(payload) }),
  updateSkill: (name: string, payload: SkillUpdatePayload = {}, path?: string) => request<SkillMutationResult>(`/api/skills/${encodeURIComponent(name)}/update${skillTargetQuery(path)}`, { method: "POST", body: JSON.stringify(payload) }),
  enableSkill: (name: string, path?: string) => request<SkillStateResponse>(`/api/skills/${encodeURIComponent(name)}/enable${skillTargetQuery(path)}`, { method: "POST" }),
  disableSkill: (name: string, path?: string) => request<SkillStateResponse>(`/api/skills/${encodeURIComponent(name)}/disable${skillTargetQuery(path)}`, { method: "POST" }),
  createSkill: (payload: { name: string; description: string; instructions: string; version?: string; tools?: string[]; dependencies?: string[] }) => request<{ skill: SkillFull }>("/api/skills", { method: "POST", body: JSON.stringify(payload) }),
  deleteSkill: (name: string, path?: string) => request<{ deleted: boolean }>(`/api/skills/${encodeURIComponent(name)}${skillTargetQuery(path)}`, { method: "DELETE" }),
  connections: () => request<ConnectionsResponse>("/api/connections"),
  channels: () => request<ChannelsResponse>("/api/channels"),
  updateChannel: (id: string, payload: Record<string, unknown>) => request<ChannelResponse>(`/api/channels/${encodeURIComponent(id)}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  }),
  testChannel: (id: string, token?: string) => request<ChannelTestResult>(`/api/channels/${encodeURIComponent(id)}/test`, {
    method: "POST",
    body: JSON.stringify(token ? { token } : {}),
  }),
  sendChannelMessage: (id: string, to: string, text: string) => request<ChannelSendResponse>(`/api/channels/${encodeURIComponent(id)}/send`, {
    method: "POST",
    body: JSON.stringify({ to, text }),
  }),
  mediaConfig: () => request<MediaConfigResponse>("/api/media/config"),
  saveMediaConfig: (payload: MediaConfigPayload) => request<MediaConfigResponse>("/api/media/config", {
    method: "PUT",
    body: JSON.stringify(payload),
  }),
  mediaFiles: () => request<MediaFilesResponse>("/api/media/files"),
  sessionPreviews: (sessionId: string) => request<SessionPreviewsResponse>(`/api/sessions/${encodeURIComponent(sessionId)}/previews`),
  mediaFileBlob: async (pathOrName: string, signal?: AbortSignal): Promise<Blob> => {
    const raw = String(pathOrName || "").trim();
    if (!raw) throw new ApiError("media file path is required", 400);
    const path = raw.startsWith("/api/media/files/") ? raw : `/api/media/files/${encodeURIComponent(raw)}`;
    const headers: Record<string, string> = {};
    const token = getToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const resp = await fetch(`${API_BASE}${path}`, { method: "GET", headers, signal });
    if (!resp.ok) throw await responseError(resp);
    return resp.blob();
  },
  generateMediaImage: (payload: { prompt: string; size?: string }) => request<MediaOperationResult>("/api/media/image", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  mediaTts: (payload: { text: string; voice?: string; format?: string }) => request<MediaOperationResult>("/api/media/tts", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  mediaStt: (payload: { path: string; language?: string }) => request<MediaOperationResult>("/api/media/stt", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  bots: () => request<BotsResponse>("/api/bots"),
  botTemplates: () => request<BotTemplatesResponse>("/api/bots/templates"),
  bot: (id: string) => request<BotResponse>(`/api/bots/${encodeURIComponent(id)}`),
  createBot: (payload: BotCreatePayload) => request<BotResponse>("/api/bots", { method: "POST", body: JSON.stringify(payload) }),
  updateBot: (id: string, payload: BotUpdatePayload) => request<BotResponse>(`/api/bots/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(payload) }),
  deleteBot: (id: string) => request<BotDeleteResponse>(`/api/bots/${encodeURIComponent(id)}`, { method: "DELETE" }),
  applyBotTemplate: (id: string, templateId: string) => request<BotResponse>(`/api/bots/${encodeURIComponent(id)}/templates/apply`, { method: "POST", body: JSON.stringify({ template_id: templateId }) }),
  botConversations: (id: string) => request<BotConversationsResponse>(`/api/bots/${encodeURIComponent(id)}/conversations`),
  updateConnection: (id: string, payload: ConnectionUpdate) => request<{ connection: ConnectionInfo }>(`/api/connections/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(payload) }),
  testConnection: (id: string, token?: string) => request<ConnectionTestResult>(`/api/connections/${encodeURIComponent(id)}/test`, { method: "POST", body: JSON.stringify(token ? { token } : {}) }),
  allowConnection: (id: string, payload: ConnectionAllowPayload) => request<{ connection: ConnectionInfo }>(`/api/connections/${encodeURIComponent(id)}/allow`, { method: "POST", body: JSON.stringify(payload) }),
  disconnectConnection: (id: string) => request<{ connection: ConnectionInfo }>(`/api/connections/${encodeURIComponent(id)}`, { method: "DELETE" }),
  tools: () => request<{ tools: ToolInfo[] }>("/api/tools"),
  mcpServers: () => request<McpServersResponse>("/api/mcp/servers"),
  saveMcpServer: (id: string, payload: McpServerPayload) => request<McpServerResponse>(`/api/mcp/servers/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(payload) }),
  deleteMcpServer: (id: string) => request<McpDeleteResponse>(`/api/mcp/servers/${encodeURIComponent(id)}`, { method: "DELETE" }),
  testMcpServer: (id: string) => request<McpTestResult>(`/api/mcp/servers/${encodeURIComponent(id)}/test`, { method: "POST" }),
  reloadMcp: () => request<McpServersResponse>("/api/mcp/reload", { method: "POST" }),
  tasks: () => request<{ tasks: TaskInfo[]; runs: RunInfo[] }>("/api/tasks"),
  createTask: (payload: { name: string; prompt: string; schedule_type: string; schedule_expr: string; notify?: boolean }) => request<{ task: TaskInfo }>("/api/tasks", { method: "POST", body: JSON.stringify(payload) }),
  pauseTask: (id: number) => request<{ task: TaskInfo }>(`/api/tasks/${id}/pause`, { method: "POST" }),
  resumeTask: (id: number) => request<{ task: TaskInfo }>(`/api/tasks/${id}/resume`, { method: "POST" }),
  runTaskNow: (id: number) => request<{ run: RunInfo }>(`/api/tasks/${id}/run-now`, { method: "POST" }),
  deleteTask: (id: number) => request<{ deleted: boolean }>(`/api/tasks/${id}`, { method: "DELETE" }),
  taskRuns: (id: number) => request<{ runs: RunInfo[] }>(`/api/tasks/${id}/runs`),
  settings: () => request<{ settings: Settings; workspace: string; data_dir: string }>("/api/settings"),
  updateSettings: (patch: Partial<Settings>) => request<{ settings: Settings }>("/api/settings", { method: "PUT", body: JSON.stringify(patch) }),
  routePreview: (text: string) => request<RoutePreviewResponse>("/api/route/preview", { method: "POST", body: JSON.stringify({ text }) }),
  upload: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{ name: string; path: string; relative_path: string; size: number }>("/api/upload", { method: "POST", body: fd });
  },
};
