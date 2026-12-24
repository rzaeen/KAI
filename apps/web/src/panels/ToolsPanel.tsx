import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle, CheckCircle2, ChevronDown, ChevronUp, Clock, Globe, KeyRound, Loader2, Pencil, Plus,
  PlugZap, PowerOff, RefreshCw, Save, Server, ShieldAlert, ShieldCheck, Terminal, Trash2, Unplug,
  Wifi, Wrench, type LucideIcon,
} from "lucide-react";
import { api } from "../api";
import { useI18n, type Key } from "../i18n";
import type { McpServer, McpServerPayload, McpTransport, ToolInfo } from "../types";
import { ErrorState, Modal, SkeletonCards } from "../components/ui";
import IconTile from "../components/IconTile";

type Notify = (msg: string, isError?: boolean) => void;
type PendingAction = "toggle" | "test" | "delete";
type McpStatus = "connected" | "disconnected" | "disabled" | "error";
type McpField = "id" | "transport" | "command" | "args" | "env" | "url" | "headers" | "timeout";
type McpFormTransport = "stdio" | "http";

interface McpTestOutcome {
  ok: boolean;
  tools: string[];
  error: string;
}

interface McpFormState {
  id: string;
  name: string;
  transport: McpFormTransport;
  command: string;
  argsText: string;
  envText: string;
  url: string;
  headersText: string;
  timeout: string;
  enabled: boolean;
}

interface NormalizedMcpServer extends McpServer {
  transport: McpTransport;
  command: string;
  args: string[];
  url: string;
  env_keys: string[];
  header_keys: string[];
}

interface ValidatedMcpForm {
  ok: boolean;
  errors: string[];
  fieldErrors: Partial<Record<McpField, boolean>>;
  id: string;
  transport: McpFormTransport;
  command: string;
  args: string[];
  env?: Record<string, string>;
  url: string;
  headers?: Record<string, string>;
  timeout: number;
}

const MCP_ID_RE = /^[a-z0-9._-]{1,40}$/;
const MCP_MAX_ARGS = 50;
const MCP_MAX_ENV = 64;
const MCP_ENV_KEY_RE = /^[A-Za-z_][A-Za-z0-9_]*$/;
const MCP_MAX_URL = 2048;
const MCP_MAX_HEADERS = 64;
const MCP_MAX_HEADER_KEY = 128;
const MCP_MAX_HEADER_VALUE = 4096;
const MCP_HEADER_NAME_RE = /^[A-Za-z0-9!#$%&'*+.^_`|~-]+$/;
const MCP_TIMEOUT_MIN = 1;
const MCP_TIMEOUT_MAX = 120;
const DEFAULT_TIMEOUT = 30;

function normalizeNameList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value
    .map((item) => {
      if (typeof item === "string") return item;
      if (item && typeof item === "object" && "name" in item) {
        const name = (item as { name?: unknown }).name;
        return typeof name === "string" ? name : "";
      }
      return "";
    })
    .filter((item) => item.length > 0);
}

function inferTransport(raw: McpServer): McpTransport {
  const candidate = typeof raw.transport === "string" ? raw.transport.trim().toLowerCase() : "";
  if (candidate === "stdio" || candidate === "http" || candidate === "auto") return candidate;
  const hasUrl = typeof raw.url === "string" && raw.url.trim().length > 0;
  const hasCommand = typeof raw.command === "string" && raw.command.trim().length > 0;
  return hasUrl && !hasCommand ? "http" : "stdio";
}

function effectiveTransport(server: Pick<McpServer, "transport" | "url" | "command">): McpFormTransport {
  const transport = server.transport;
  if (transport === "http") return "http";
  if (transport === "auto") return server.url && !server.command ? "http" : "stdio";
  return "stdio";
}

function normalizeServer(raw: McpServer): NormalizedMcpServer {
  const id = String(raw.id ?? "");
  const tools = normalizeNameList(raw.tools);
  const envKeys = normalizeNameList(raw.env_keys);
  const headerKeys = normalizeNameList(raw.header_keys);
  const args = Array.isArray(raw.args) ? raw.args.map((item) => String(item)) : [];
  const command = typeof raw.command === "string" ? raw.command : "";
  const url = typeof raw.url === "string" ? raw.url : "";
  const count = typeof raw.tools_count === "number" && Number.isFinite(raw.tools_count)
    ? raw.tools_count
    : tools.length;
  const timeout = typeof raw.timeout === "number" && Number.isFinite(raw.timeout) ? raw.timeout : DEFAULT_TIMEOUT;
  return {
    ...raw,
    id,
    name: raw.name || id,
    transport: inferTransport(raw),
    command,
    args,
    url,
    enabled: raw.enabled !== false,
    connected: raw.connected === true,
    tools_count: Math.max(0, count),
    tools,
    env_keys: envKeys,
    header_keys: headerKeys,
    last_error: raw.last_error ?? null,
    timeout,
  };
}

function normalizeServers(value: unknown): NormalizedMcpServer[] {
  return Array.isArray(value) ? (value as McpServer[]).map(normalizeServer) : [];
}

function mcpStatusOf(server: McpServer): McpStatus {
  if (!server.enabled) return "disabled";
  if (server.connected) return "connected";
  if ((server.last_error || "").trim()) return "error";
  return "disconnected";
}

function emptyForm(): McpFormState {
  return {
    id: "",
    name: "",
    transport: "stdio",
    command: "",
    argsText: "",
    envText: "",
    url: "",
    headersText: "",
    timeout: String(DEFAULT_TIMEOUT),
    enabled: true,
  };
}

function formatArg(arg: string): string {
  if (arg !== "" && !/[\s"']/.test(arg)) return arg;
  let out = '"';
  for (let i = 0; i < arg.length; i += 1) {
    const ch = arg[i];
    if (ch === "\\") {
      const next = arg[i + 1];
      // Keep Windows paths readable; only escape a backslash that would be ambiguous.
      out += next === undefined || next === "\\" || next === '"' ? "\\\\" : "\\";
    } else if (ch === '"') {
      out += '\\"';
    } else {
      out += ch;
    }
  }
  return `${out}"`;
}

function formatArgsText(args: string[]): string {
  return args.map(formatArg).join("\n");
}

/** يفكّ الوسائط: وسيط في كل سطر أو مفصولة بمسافات، مع دعم علامات الاقتباس. */
function parseArgsText(input: string): { args: string[]; unclosedQuote: boolean } {
  const args: string[] = [];
  let current = "";
  let quote: '"' | "'" | null = null;
  let hasToken = false;

  for (let i = 0; i < input.length; i += 1) {
    const ch = input[i];
    if (quote) {
      if (ch === "\\" && quote === '"' && i + 1 < input.length
        && (input[i + 1] === '"' || input[i + 1] === "\\")) {
        current += input[i + 1];
        hasToken = true;
        i += 1;
        continue;
      }
      if (ch === quote) {
        quote = null;
        continue;
      }
      current += ch;
      hasToken = true;
      continue;
    }
    if (ch === '"' || ch === "'") {
      quote = ch;
      hasToken = true;
      continue;
    }
    if (/\s/.test(ch)) {
      if (hasToken) {
        args.push(current);
        current = "";
        hasToken = false;
      }
      continue;
    }
    current += ch;
    hasToken = true;
  }
  if (quote) return { args: [], unclosedQuote: true };
  if (hasToken) args.push(current);
  return { args, unclosedQuote: false };
}

/** يحلل أسطر KEY=VALUE دون إظهار القيم في أي رسالة خطأ. */
function parseEnvText(
  input: string,
  t: (key: Key) => string,
): { env?: Record<string, string>; count: number; errors: string[] } {
  const env: Record<string, string> = {};
  const errors: string[] = [];
  let countEntries = 0;
  const lines = input.split(/\r?\n/);
  lines.forEach((rawLine, index) => {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) return;
    const lineLabel = `${t("mcpEnvLinePrefix")} ${index + 1}`;
    const eq = line.indexOf("=");
    if (eq < 1) {
      errors.push(`${lineLabel}: ${t("mcpEnvInvalidFormat")}`);
      return;
    }
    const key = line.slice(0, eq).trim();
    if (!MCP_ENV_KEY_RE.test(key)) {
      errors.push(`${lineLabel}: ${t("mcpEnvInvalidKey")}`);
      return;
    }
    if (Object.prototype.hasOwnProperty.call(env, key)) {
      errors.push(`${lineLabel}: ${t("mcpEnvDuplicateKey")} ${key}`);
      return;
    }
    countEntries += 1;
    if (countEntries > MCP_MAX_ENV) {
      if (!errors.includes(t("mcpEnvLimit"))) errors.push(t("mcpEnvLimit"));
      return;
    }
    env[key] = line.slice(eq + 1).trim();
  });
  const count = Object.keys(env).length;
  return { env: count > 0 ? env : undefined, count, errors };
}

function parseHeadersText(
  input: string,
  t: (key: Key) => string,
): { headers?: Record<string, string>; count: number; errors: string[] } {
  const headers: Record<string, string> = {};
  const errors: string[] = [];
  const seen = new Set<string>();
  let countEntries = 0;
  const lines = input.split(/\r?\n/);
  lines.forEach((rawLine, index) => {
    const line = rawLine.trim();
    if (!line) return;
    const lineLabel = `${t("mcpEnvLinePrefix")} ${index + 1}`;
    const eq = line.indexOf("=");
    if (eq < 1) {
      errors.push(`${lineLabel}: ${t("mcpHeaderInvalidFormat")}`);
      return;
    }
    const key = line.slice(0, eq).trim();
    const value = line.slice(eq + 1).trim();
    if (!key || key.length > MCP_MAX_HEADER_KEY || !MCP_HEADER_NAME_RE.test(key)) {
      errors.push(`${lineLabel}: ${t("mcpHeaderInvalidKey")}`);
      return;
    }
    const lower = key.toLowerCase();
    if (seen.has(lower)) {
      errors.push(`${lineLabel}: ${t("mcpHeaderDuplicateKey")} ${key}`);
      return;
    }
    if (value.length > MCP_MAX_HEADER_VALUE || /[\r\n\x00]/.test(value)) {
      // لا تُعرض قيمة الترويسة في رسالة الخطأ أبداً.
      errors.push(`${lineLabel}: ${t("mcpHeaderInvalidValue")}`);
      return;
    }
    seen.add(lower);
    countEntries += 1;
    if (countEntries > MCP_MAX_HEADERS) {
      if (!errors.includes(t("mcpHeaderLimit"))) errors.push(t("mcpHeaderLimit"));
      return;
    }
    headers[key] = value;
  });
  const count = Object.keys(headers).length;
  return { headers: count > 0 ? headers : undefined, count, errors };
}

function validateHttpUrl(
  input: string,
  t: (key: Key) => string,
): { url: string; errors: string[] } {
  const url = input.trim();
  if (!url) return { url: "", errors: [t("mcpUrlRequired")] };
  if (url.length > MCP_MAX_URL || /[\x00-\x1f\x7f]/.test(url)) {
    return { url, errors: [t("mcpUrlInvalid")] };
  }
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return { url, errors: [t("mcpUrlInvalid")] };
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return { url, errors: [t("mcpUrlScheme")] };
  }
  if (!parsed.hostname) return { url, errors: [t("mcpUrlInvalid")] };
  if (parsed.username || parsed.password) return { url, errors: [t("mcpUrlCredentials")] };
  return { url, errors: [] };
}

function validateMcpForm(
  form: McpFormState,
  isEdit: boolean,
  t: (key: Key) => string,
): ValidatedMcpForm {
  const errors: string[] = [];
  const fieldErrors: Partial<Record<McpField, boolean>> = {};
  const id = form.id.trim();
  if (!isEdit) {
    if (!id) {
      errors.push(t("mcpIdRequired"));
      fieldErrors.id = true;
    } else if (!MCP_ID_RE.test(id)) {
      errors.push(t("mcpIdInvalid"));
      fieldErrors.id = true;
    }
  }
  const transport: McpFormTransport = form.transport === "http" ? "http" : "stdio";
  let command = "";
  let args: string[] = [];
  let env: Record<string, string> | undefined;
  let url = "";
  let headers: Record<string, string> | undefined;

  if (transport === "stdio") {
    command = form.command.trim();
    if (!command) {
      errors.push(t("mcpCommandRequired"));
      fieldErrors.command = true;
    }
    const parsedArgs = parseArgsText(form.argsText);
    if (parsedArgs.unclosedQuote) {
      errors.push(t("mcpArgsUnclosedQuote"));
      fieldErrors.args = true;
    } else if (parsedArgs.args.length > MCP_MAX_ARGS) {
      errors.push(t("mcpArgsLimit"));
      fieldErrors.args = true;
    }
    args = parsedArgs.args;
    const parsedEnv = parseEnvText(form.envText, t);
    if (parsedEnv.errors.length > 0) {
      errors.push(...parsedEnv.errors);
      fieldErrors.env = true;
    }
    env = parsedEnv.env;
  } else {
    const parsedUrl = validateHttpUrl(form.url, t);
    if (parsedUrl.errors.length > 0) {
      errors.push(...parsedUrl.errors);
      fieldErrors.url = true;
    }
    url = parsedUrl.url;
    const parsedHeaders = parseHeadersText(form.headersText, t);
    if (parsedHeaders.errors.length > 0) {
      errors.push(...parsedHeaders.errors);
      fieldErrors.headers = true;
    }
    headers = parsedHeaders.headers;
  }

  const timeoutRaw = form.timeout.trim();
  let timeout = Number.NaN;
  if (!timeoutRaw) {
    errors.push(t("mcpTimeoutRequired"));
    fieldErrors.timeout = true;
  } else {
    const numeric = Number(timeoutRaw);
    if (!/^\d+$/.test(timeoutRaw) || !Number.isInteger(numeric) || numeric < MCP_TIMEOUT_MIN || numeric > MCP_TIMEOUT_MAX) {
      errors.push(t("mcpTimeoutInvalid"));
      fieldErrors.timeout = true;
    } else {
      timeout = numeric;
    }
  }
  return {
    ok: errors.length === 0,
    errors,
    fieldErrors,
    id,
    transport,
    command,
    args,
    env,
    url,
    headers,
    timeout,
  };
}

function McpServerCard({
  server, pending, testResult, onToggle, onTest, onEdit, onDelete,
}: {
  server: NormalizedMcpServer;
  pending?: PendingAction;
  testResult?: McpTestOutcome;
  onToggle: (server: NormalizedMcpServer) => void;
  onTest: (server: NormalizedMcpServer) => void;
  onEdit: (server: NormalizedMcpServer) => void;
  onDelete: (server: NormalizedMcpServer) => void;
}) {
  const { t } = useI18n();
  const toolsListId = useId();
  const [toolsOpen, setToolsOpen] = useState(false);
  const displayName = (server.name || "").trim() || server.id;
  const tools = server.tools ?? [];
  const envKeys = server.env_keys ?? [];
  const headerKeys = server.header_keys ?? [];
  const transport = effectiveTransport(server);
  const transportLabel = server.transport === "auto"
    ? t("mcpTransportAuto")
    : transport === "http" ? t("mcpTransportHttp") : t("mcpTransportStdio");
  const TransportIcon = transport === "http" ? Globe : Terminal;
  const toolsCount = server.tools_count ?? tools.length;
  const timeout = server.timeout ?? DEFAULT_TIMEOUT;
  const status = mcpStatusOf(server);
  const busy = pending !== undefined;

  const statusMap: Record<McpStatus, { badge: string; label: string; Icon: LucideIcon }> = {
    connected: { badge: "badge-ok", label: t("mcpStatusConnected"), Icon: Wifi },
    disconnected: { badge: "badge-warn", label: t("mcpStatusDisconnected"), Icon: Unplug },
    disabled: { badge: "", label: t("mcpStatusDisabled"), Icon: PowerOff },
    error: { badge: "badge-danger", label: t("mcpStatusError"), Icon: AlertTriangle },
  };
  const meta = statusMap[status];
  const StatusIcon = meta.Icon;
  const lastError = (server.last_error || "").trim();
  const toggleLabel = `${t("mcpToggleAria")}: ${displayName}`;
  const testLabel = `${t("mcpTestConnection")}: ${displayName}`;
  const editLabel = `${t("edit")}: ${displayName}`;
  const deleteLabel = `${t("delete")}: ${displayName}`;

  return (
    <article className="card mcp-server-card" aria-label={displayName} aria-busy={busy}>
      <div className="mcp-server-head">
        <IconTile icon={Server} size={18} />
        <div className="mcp-server-head-main">
          <div className="mcp-server-title-row">
            <h3 className="mcp-server-name" dir="auto">{displayName}</h3>
            <span className="badge mcp-transport-badge" data-transport={server.transport}>
              <TransportIcon size={14} aria-hidden="true" /> {transportLabel}
            </span>
            <span className={`badge ${meta.badge}`.trim()}>
              <StatusIcon size={14} aria-hidden="true" /> {meta.label}
            </span>
          </div>
          <div className="mcp-server-id mono" dir="ltr">{server.id}</div>
        </div>
        <div className="mcp-server-switch-wrap">
          <span className="badge">{server.enabled ? t("stateOn") : t("stateOff")}</span>
          <button
            type="button"
            role="switch"
            aria-checked={server.enabled}
            aria-label={toggleLabel}
            title={toggleLabel}
            className={`switch ${server.enabled ? "on" : ""}`}
            disabled={busy}
            onClick={() => onToggle(server)}
          />
        </div>
      </div>

      {transport === "http" ? (
        <div className="mcp-command mcp-url" dir="ltr">
          <Globe size={16} aria-hidden="true" />
          <code>{server.url || "—"}</code>
        </div>
      ) : (
        <div className="mcp-command" dir="ltr">
          <Terminal size={16} aria-hidden="true" />
          <code>{[server.command, ...server.args].filter(Boolean).join(" ")}</code>
        </div>
      )}

      <div className="mcp-meta-row">
        <span className="badge">
          <Clock size={14} aria-hidden="true" /> {t("mcpTimeoutLabel")}: {timeout}s
        </span>
        <span className="badge">
          <Wrench size={14} aria-hidden="true" /> {toolsCount} · {t("mcpToolsLabel")}
        </span>
      </div>

      {lastError && (
        <div className="inline-alert error mcp-last-error">
          <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow">
            <strong>{t("mcpLastErrorLabel")}</strong>
            <span dir="auto">{lastError}</span>
          </div>
        </div>
      )}

      {transport === "http" ? (
        <>
          <div className="mcp-env-row mcp-header-row">
            <KeyRound size={16} aria-hidden="true" />
            <span className="mcp-env-label">{t("mcpHeaderKeysLabel")}:</span>
            {headerKeys.length > 0 ? (
              headerKeys.map((key) => (
                <span key={key} className="badge mono" dir="ltr">{key}</span>
              ))
            ) : (
              <span className="mcp-env-none">{t("mcpHeaderKeysNone")}</span>
            )}
          </div>
          <p className="mcp-env-hint">{t("mcpHeaderKeysOnlyHint")}</p>
        </>
      ) : (
        <>
          <div className="mcp-env-row">
            <KeyRound size={16} aria-hidden="true" />
            <span className="mcp-env-label">{t("mcpEnvKeysLabel")}:</span>
            {envKeys.length > 0 ? (
              envKeys.map((key) => (
                <span key={key} className="badge mono" dir="ltr">{key}</span>
              ))
            ) : (
              <span className="mcp-env-none">{t("mcpEnvKeysNone")}</span>
            )}
          </div>
          <p className="mcp-env-hint">{t("mcpEnvKeysOnlyHint")}</p>
        </>
      )}

      <div className="mcp-tools-wrap">
        <button
          type="button"
          className="btn btn-sm btn-ghost"
          aria-expanded={toolsOpen}
          aria-controls={toolsListId}
          onClick={() => setToolsOpen((value) => !value)}
        >
          {toolsOpen ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
          {toolsOpen ? t("mcpHideTools") : `${t("mcpShowTools")} (${toolsCount})`}
        </button>
        {toolsOpen && (
          <div id={toolsListId} className="mcp-tools-list">
            {tools.length > 0 ? (
              <ul className="mcp-tool-list">
                {tools.map((tool, index) => (
                  <li key={`${tool}-${index}`}>
                    <code dir="ltr">{tool}</code>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mcp-tools-empty">{t("mcpNoTools")}</p>
            )}
          </div>
        )}
      </div>

      {testResult && (
        <div
          className={`inline-alert mcp-test-result ${testResult.ok ? "ok" : "error"}`}
          role={testResult.ok ? "status" : "alert"}
          aria-live={testResult.ok ? "polite" : undefined}
        >
          {testResult.ok
            ? <CheckCircle2 size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            : <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />}
          <div className="grow">
            <strong>{testResult.ok ? t("mcpTestOk") : t("mcpTestFailed")}</strong>
            <span dir="auto">
              {testResult.ok
                ? (testResult.tools.length > 0
                  ? `${testResult.tools.length} · ${t("mcpToolsLabel")}: ${testResult.tools.join(", ")}`
                  : t("mcpTestOkNoTools"))
                : (testResult.error || t("mcpActionError"))}
            </span>
          </div>
        </div>
      )}

      <div className="mcp-card-actions">
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => onTest(server)}
          disabled={busy}
          aria-busy={pending === "test"}
          aria-label={testLabel}
          title={testLabel}
        >
          {pending === "test"
            ? <Loader2 size={16} className="spin" aria-hidden="true" />
            : <PlugZap size={16} aria-hidden="true" />}
          {pending === "test" ? t("mcpTesting") : t("mcpTestConnection")}
        </button>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => onEdit(server)}
          disabled={busy}
          aria-label={editLabel}
          title={editLabel}
        >
          <Pencil size={16} aria-hidden="true" /> {t("edit")}
        </button>
        <button
          type="button"
          className="btn btn-sm btn-danger"
          onClick={() => onDelete(server)}
          disabled={busy}
          aria-label={deleteLabel}
          title={deleteLabel}
        >
          <Trash2 size={16} aria-hidden="true" /> {t("delete")}
        </button>
      </div>
    </article>
  );
}

export default function ToolsPanel({ notify }: { notify: Notify }) {
  const { t } = useI18n();
  const mcpHeadingId = useId();
  const toolsHeadingId = useId();
  const formUid = useId();
  const errorsId = `${formUid}-errors`;
  const idFieldId = `${formUid}-id`;
  const idHintId = `${formUid}-id-hint`;
  const nameFieldId = `${formUid}-name`;
  const nameHintId = `${formUid}-name-hint`;
  const commandFieldId = `${formUid}-command`;
  const argsFieldId = `${formUid}-args`;
  const argsHintId = `${formUid}-args-hint`;
  const transportFieldId = `${formUid}-transport`;
  const transportHintId = `${formUid}-transport-hint`;
  const envFieldId = `${formUid}-env`;
  const envHintId = `${formUid}-env-hint`;
  const urlFieldId = `${formUid}-url`;
  const urlHintId = `${formUid}-url-hint`;
  const headersFieldId = `${formUid}-headers`;
  const headersHintId = `${formUid}-headers-hint`;
  const timeoutFieldId = `${formUid}-timeout`;
  const timeoutHintId = `${formUid}-timeout-hint`;
  const enabledLabelId = `${formUid}-enabled-label`;
  const enabledHintId = `${formUid}-enabled-hint`;

  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  const [servers, setServers] = useState<NormalizedMcpServer[]>([]);
  const [serversLoading, setServersLoading] = useState(true);
  const [serversError, setServersError] = useState("");
  const [reloading, setReloading] = useState(false);
  const reloadLockRef = useRef(false);
  const [pendingActions, setPendingActions] = useState<Partial<Record<string, PendingAction>>>({});
  const actionLocksRef = useRef<Set<string>>(new Set());
  const [testResults, setTestResults] = useState<Record<string, McpTestOutcome>>({});

  const [dialogOpen, setDialogOpen] = useState(false);
  const [editServer, setEditServer] = useState<NormalizedMcpServer | null>(null);
  const [form, setForm] = useState<McpFormState>(() => emptyForm());
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<McpField, boolean>>>({});
  const [formServerError, setFormServerError] = useState("");
  const [formBusy, setFormBusy] = useState<"save" | "test" | null>(null);
  const formBusyRef = useRef(false);
  const [formTestResult, setFormTestResult] = useState<McpTestOutcome | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<NormalizedMcpServer | null>(null);
  const [deleteError, setDeleteError] = useState("");
  const [deleteBusy, setDeleteBusy] = useState(false);
  const deleteBusyRef = useRef(false);

  const loadTools = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const d = await api.tools();
      setTools(Array.isArray(d.tools) ? d.tools : []);
      setLoadError("");
    } catch (e) {
      const msg = (e as Error).message;
      setLoadError(msg);
      if (!silent) notify(msg, true);
    } finally {
      if (!silent) setLoading(false);
    }
  }, [notify]);

  const loadServers = useCallback(async (silent = false) => {
    if (!silent) setServersLoading(true);
    try {
      const d = await api.mcpServers();
      setServers(normalizeServers(d.servers));
      setServersError("");
    } catch (e) {
      const msg = (e as Error).message;
      setServersError(msg);
      if (!silent) notify(msg, true);
    } finally {
      if (!silent) setServersLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void loadTools();
    void loadServers();
  }, [loadTools, loadServers]);

  const refreshAll = () => {
    void loadTools();
    void loadServers();
  };

  const reloadServers = async () => {
    if (reloadLockRef.current) return;
    reloadLockRef.current = true;
    setReloading(true);
    try {
      const res = await api.reloadMcp();
      setServers(normalizeServers(res.servers));
      setServersError("");
      notify(t("mcpReloadedToast"));
      await loadTools(true);
    } catch (e) {
      const msg = (e as Error).message;
      setServersError(msg);
      notify(msg, true);
    } finally {
      reloadLockRef.current = false;
      setReloading(false);
    }
  };

  const clearPending = (id: string) => {
    setPendingActions((prev) => {
      const next = { ...prev };
      delete next[id];
      return next;
    });
  };

  const toggleServer = async (server: NormalizedMcpServer) => {
    if (actionLocksRef.current.has(server.id)) return;
    actionLocksRef.current.add(server.id);
    setPendingActions((prev) => ({ ...prev, [server.id]: "toggle" }));
    const nextEnabled = !server.enabled;
    const transport = effectiveTransport(server);
    const payload: McpServerPayload = {
      name: server.name || server.id,
      transport,
      ...(transport === "http"
        ? { url: server.url }
        : { command: server.command, args: server.args ?? [] }),
      enabled: nextEnabled,
      timeout: server.timeout ?? DEFAULT_TIMEOUT,
    };
    try {
      const res = await api.saveMcpServer(server.id, payload);
      const saved = res?.server
        ? normalizeServer(res.server)
        : normalizeServer({ ...server, enabled: nextEnabled });
      setServers((prev) => prev.map((item) => (item.id === server.id ? saved : item)));
      setServersError("");
      notify(nextEnabled ? t("mcpEnabledToast") : t("mcpDisabledToast"));
      await loadTools(true);
    } catch (e) {
      notify((e as Error).message, true);
    } finally {
      actionLocksRef.current.delete(server.id);
      clearPending(server.id);
    }
  };

  const testServer = async (server: NormalizedMcpServer) => {
    const lockKey = `${server.id}:test`;
    if (actionLocksRef.current.has(server.id) || actionLocksRef.current.has(lockKey)) return;
    actionLocksRef.current.add(server.id);
    setPendingActions((prev) => ({ ...prev, [server.id]: "test" }));
    try {
      const res = await api.testMcpServer(server.id);
      const foundTools = Array.isArray(res.tools) ? res.tools : [];
      if (res.ok) {
        setTestResults((prev) => ({ ...prev, [server.id]: { ok: true, tools: foundTools, error: "" } }));
        await Promise.all([loadTools(true), loadServers(true)]);
        notify(t("mcpTestOk"));
      } else {
        const error = (res.error || "").trim() || t("mcpActionError");
        setTestResults((prev) => ({ ...prev, [server.id]: { ok: false, tools: foundTools, error } }));
      }
    } catch (e) {
      const msg = (e as Error).message;
      setTestResults((prev) => ({ ...prev, [server.id]: { ok: false, tools: [], error: msg } }));
    } finally {
      actionLocksRef.current.delete(server.id);
      clearPending(server.id);
    }
  };

  const openAddDialog = () => {
    setEditServer(null);
    setForm(emptyForm());
    setFormErrors([]);
    setFieldErrors({});
    setFormServerError("");
    setFormTestResult(null);
    setDialogOpen(true);
  };

  const openEditDialog = (server: NormalizedMcpServer) => {
    setEditServer(server);
    setForm({
      id: server.id,
      name: server.name || "",
      transport: effectiveTransport(server),
      command: server.command || "",
      argsText: formatArgsText(server.args ?? []),
      envText: "",
      url: server.url || "",
      headersText: "",
      timeout: String(server.timeout ?? DEFAULT_TIMEOUT),
      enabled: server.enabled !== false,
    });
    setFormErrors([]);
    setFieldErrors({});
    setFormServerError("");
    setFormTestResult(null);
    setDialogOpen(true);
  };

  const closeDialog = () => {
    if (formBusyRef.current) return;
    setDialogOpen(false);
  };

  const updateField = <K extends keyof McpFormState>(key: K, value: McpFormState[K]) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    const errorKey: Partial<Record<keyof McpFormState, McpField>> = {
      id: "id",
      command: "command",
      argsText: "args",
      envText: "env",
      url: "url",
      headersText: "headers",
      timeout: "timeout",
    };
    const field = errorKey[key];
    if (field) {
      setFieldErrors((prev) => ({ ...prev, [field]: false }));
    }
    setFormServerError("");
    setFormTestResult(null);
  };

  const changeTransport = (next: McpFormTransport) => {
    if (next === form.transport) return;
    setForm((prev) => (
      next === "http"
        ? { ...prev, transport: "http", command: "", argsText: "", envText: "" }
        : { ...prev, transport: "stdio", url: "", headersText: "" }
    ));
    setFormErrors([]);
    setFieldErrors({});
    setFormServerError("");
    setFormTestResult(null);
  };

  const handleFormSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (formBusyRef.current) return;
    const isEdit = editServer !== null;
    const validated = validateMcpForm(form, isEdit, t);
    setFormErrors(validated.errors);
    setFieldErrors(validated.fieldErrors);
    if (!validated.ok) return;
    const serverId = isEdit ? editServer.id : validated.id;
    const transport = validated.transport;
    const payload: McpServerPayload = {
      name: form.name.trim() || serverId,
      transport,
      ...(transport === "http"
        ? { url: validated.url }
        : { command: validated.command, args: validated.args }),
      enabled: form.enabled,
      timeout: validated.timeout,
    };
    if (transport === "stdio" && validated.env) payload.env = validated.env;
    if (transport === "http" && validated.headers) payload.headers = validated.headers;

    formBusyRef.current = true;
    setFormBusy("save");
    setFormServerError("");
    try {
      const res = await api.saveMcpServer(serverId, payload);
      const previousTransport = editServer ? effectiveTransport(editServer) : null;
      const fallback: NormalizedMcpServer = {
        id: serverId,
        name: payload.name || serverId,
        transport,
        command: transport === "stdio" ? (payload.command ?? "") : "",
        args: transport === "stdio" ? (payload.args ?? []) : [],
        url: transport === "http" ? (payload.url ?? "") : "",
        enabled: payload.enabled !== false,
        connected: false,
        tools_count: 0,
        tools: [],
        env_keys: transport === "stdio"
          ? (payload.env ? Object.keys(payload.env) : (previousTransport === "stdio" ? (editServer?.env_keys ?? []) : []))
          : [],
        header_keys: transport === "http"
          ? (payload.headers ? Object.keys(payload.headers) : (previousTransport === "http" ? (editServer?.header_keys ?? []) : []))
          : [],
        last_error: null,
        timeout: payload.timeout ?? DEFAULT_TIMEOUT,
      };
      const saved = res?.server ? normalizeServer(res.server) : normalizeServer(fallback);
      setServers((prev) => (
        prev.some((item) => item.id === serverId)
          ? prev.map((item) => (item.id === serverId ? saved : item))
          : [...prev, saved]
      ));
      setServersError("");
      setDialogOpen(false);
      notify(isEdit ? t("mcpSavedToast") : t("mcpCreatedToast"));
      await loadTools(true);
    } catch (e) {
      setFormServerError((e as Error).message);
    } finally {
      formBusyRef.current = false;
      setFormBusy(null);
    }
  };

  const handleFormTest = async () => {
    if (formBusyRef.current || !editServer) return;
    formBusyRef.current = true;
    setFormBusy("test");
    setFormServerError("");
    setFormTestResult(null);
    try {
      const res = await api.testMcpServer(editServer.id);
      const foundTools = Array.isArray(res.tools) ? res.tools : [];
      if (res.ok) {
        setFormTestResult({ ok: true, tools: foundTools, error: "" });
        await Promise.all([loadTools(true), loadServers(true)]);
      } else {
        const error = (res.error || "").trim() || t("mcpActionError");
        setFormTestResult({ ok: false, tools: foundTools, error });
      }
    } catch (e) {
      setFormTestResult({ ok: false, tools: [], error: (e as Error).message });
    } finally {
      formBusyRef.current = false;
      setFormBusy(null);
    }
  };

  const openDeleteDialog = (server: NormalizedMcpServer) => {
    setDeleteTarget(server);
    setDeleteError("");
  };

  const closeDeleteDialog = () => {
    if (deleteBusyRef.current) return;
    setDeleteTarget(null);
  };

  const confirmDelete = async () => {
    if (!deleteTarget || deleteBusyRef.current) return;
    const target = deleteTarget;
    deleteBusyRef.current = true;
    setDeleteBusy(true);
    setDeleteError("");
    try {
      const res = await api.deleteMcpServer(target.id);
      if (res && res.deleted === false) {
        throw new Error(t("mcpDeleteFailed"));
      }
      setServers((prev) => prev.filter((item) => item.id !== target.id));
      setTestResults((prev) => {
        const next = { ...prev };
        delete next[target.id];
        return next;
      });
      setServersError("");
      setDeleteTarget(null);
      notify(t("mcpDeletedToast"));
      await loadTools(true);
    } catch (e) {
      setDeleteError((e as Error).message);
    } finally {
      deleteBusyRef.current = false;
      setDeleteBusy(false);
    }
  };

  const badge = (permission: string) => permission === "read" ? "badge-ok" : permission === "write" ? "badge-accent" : permission === "execute" ? "badge-warn" : "badge-danger";
  const permLabel = (permission: string) => permission === "read" ? t("permRead") : permission === "write" ? t("permWrite") : permission === "execute" ? t("permExecute") : t("permDangerous");
  const isEditDialog = editServer !== null;
  const savedEnvKeys = editServer?.env_keys ?? [];
  const savedHeaderKeys = editServer?.header_keys ?? [];
  const dialogBusy = formBusy !== null;
  const describedBy = (hintId: string, invalid?: boolean) => (
    formErrors.length > 0 && invalid ? `${hintId} ${errorsId}` : hintId
  );

  return (
    <div className="panel-scroll">
      <div className="panel-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <h1 className="panel-title">{t("tools")}</h1>
            <p className="panel-sub" style={{ display: "flex", alignItems: "flex-start", gap: "0.4rem" }}>
              <ShieldAlert size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 3, color: "var(--warn)" }} />
              <span>{t("toolsSecurityNote")}</span>
            </p>
          </div>
          <div className="panel-actions">
            <button
              type="button"
              className="btn"
              onClick={refreshAll}
              disabled={loading || serversLoading}
              aria-label={t("refresh")}
            >
              <RefreshCw size={15} className={loading || serversLoading ? "spin" : ""} aria-hidden="true" /> {t("refresh")}
            </button>
          </div>
        </div>

        <section className="mcp-section" aria-labelledby={mcpHeadingId}>
          <div className="mcp-section-head">
            <div className="settings-section-head">
              <IconTile icon={Server} size={18} />
              <div className="settings-section-head-text">
                <h2 id={mcpHeadingId} className="mcp-section-title">{t("mcpServersTitle")}</h2>
                <p className="settings-section-sub">{t("mcpServersSubtitle")}</p>
              </div>
            </div>
            <div className="mcp-section-actions">
              <button
                type="button"
                className="btn btn-sm"
                onClick={reloadServers}
                disabled={reloading}
                aria-busy={reloading}
                aria-label={t("mcpReloadServers")}
                title={t("mcpReloadServers")}
              >
                {reloading
                  ? <Loader2 size={16} className="spin" aria-hidden="true" />
                  : <RefreshCw size={16} aria-hidden="true" />}
                {reloading ? t("mcpReloading") : t("mcpReloadServers")}
              </button>
              <button type="button" className="btn btn-sm btn-primary" onClick={openAddDialog}>
                <Plus size={16} aria-hidden="true" /> {t("mcpAddServer")}
              </button>
            </div>
          </div>

          {serversError && (servers.length > 0 || !serversLoading) && (
            <ErrorState message={serversError} onRetry={() => { void loadServers(); }} />
          )}

          {serversLoading && servers.length === 0 ? (
            <SkeletonCards count={2} lines={2} />
          ) : servers.length === 0 ? (
            serversError ? null : (
              <div className="empty-state mcp-empty">
                <Server size={28} aria-hidden="true" />
                <strong>{t("mcpEmptyTitle")}</strong>
                <p>{t("mcpEmptyHint")}</p>
                <div className="state-actions">
                  <button type="button" className="btn btn-sm btn-primary" onClick={openAddDialog}>
                    <Plus size={16} aria-hidden="true" /> {t("mcpAddFirstServer")}
                  </button>
                </div>
              </div>
            )
          ) : (
            <div className="mcp-server-list">
              {servers.map((server) => (
                <McpServerCard
                  key={server.id}
                  server={server}
                  pending={pendingActions[server.id]}
                  testResult={testResults[server.id]}
                  onToggle={toggleServer}
                  onTest={testServer}
                  onEdit={openEditDialog}
                  onDelete={openDeleteDialog}
                />
              ))}
            </div>
          )}
        </section>

        <section className="tools-registry-section" aria-labelledby={toolsHeadingId}>
          <div className="tools-registry-head">
            <IconTile icon={Wrench} size={18} />
            <h2 id={toolsHeadingId} className="mcp-section-title">{t("mcpToolsRegisteredTitle")}</h2>
          </div>

          {loading && tools.length === 0 ? (
            <SkeletonCards count={3} lines={2} />
          ) : loadError && tools.length === 0 ? (
            <ErrorState message={loadError} onRetry={() => { void loadTools(); }} />
          ) : tools.length === 0 ? (
            <div className="empty-state"><Wrench size={28} aria-hidden="true" /><strong>{t("toolsEmpty")}</strong></div>
          ) : (
            <div style={{ display: "grid", gap: "0.65rem" }}>
              {tools.map((tool) => (
                <div key={tool.name} className="card card-interactive">
                  <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                    <Wrench size={16} color="var(--accent)" aria-hidden="true" />
                    <strong className="mono" style={{ fontSize: "0.92rem" }}>{tool.name}</strong>
                    <span className={`badge ${badge(tool.permission)}`}>{tool.permission} · {permLabel(tool.permission)}</span>
                    <span className="badge">{t("timeout")}: {tool.timeout}s</span>
                    <div style={{ flex: 1 }} />
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      aria-expanded={open === tool.name}
                      onClick={() => setOpen(open === tool.name ? null : tool.name)}
                    >
                      {open === tool.name ? t("hideDetails") : t("parameters")}
                    </button>
                  </div>
                  <p style={{ margin: "0.45rem 0 0", fontSize: "0.86rem", color: "var(--text-muted)", overflowWrap: "anywhere" }}>{tool.description}</p>
                  {open === tool.name && (
                    <pre className="pre-block fade-in">{JSON.stringify(tool.parameters, null, 2)}</pre>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <Modal
        open={dialogOpen}
        title={isEditDialog ? t("mcpEditTitle") : t("mcpAddTitle")}
        onClose={closeDialog}
        maxWidth={640}
      >
        <form className="mcp-form" onSubmit={handleFormSubmit} noValidate>
          <div className="mcp-form-grid">
            <div className="field">
              <label className="label" htmlFor={idFieldId}>{t("mcpIdLabel")}</label>
              <input
                id={idFieldId}
                className="input mono"
                dir="ltr"
                value={form.id}
                onChange={(event) => updateField("id", event.target.value)}
                placeholder={t("mcpIdPlaceholder")}
                maxLength={40}
                autoComplete="off"
                spellCheck={false}
                disabled={isEditDialog || dialogBusy}
                aria-required="true"
                aria-invalid={fieldErrors.id ? true : undefined}
                aria-describedby={describedBy(idHintId, fieldErrors.id)}
              />
              <div id={idHintId} className="field-hint">{t("mcpIdHint")}</div>
            </div>

            <div className="field">
              <label className="label" htmlFor={nameFieldId}>{t("mcpNameLabel")}</label>
              <input
                id={nameFieldId}
                className="input"
                dir="auto"
                value={form.name}
                onChange={(event) => updateField("name", event.target.value)}
                placeholder={t("mcpNamePlaceholder")}
                maxLength={120}
                disabled={dialogBusy}
                aria-describedby={nameHintId}
              />
              <div id={nameHintId} className="field-hint">{t("mcpNameHint")}</div>
            </div>

            <div className="field mcp-field-full">
              <label className="label" htmlFor={transportFieldId}>{t("mcpTransportLabel")}</label>
              <select
                id={transportFieldId}
                className="select mcp-transport-select"
                value={form.transport}
                disabled={dialogBusy}
                aria-describedby={transportHintId}
                onChange={(event) => changeTransport(event.target.value as McpFormTransport)}
              >
                <option value="stdio">{t("mcpTransportStdio")}</option>
                <option value="http">{t("mcpTransportHttp")}</option>
              </select>
              <div id={transportHintId} className="field-hint">{t("mcpTransportHint")}</div>
            </div>

            {form.transport === "stdio" && (
              <>
            <div className="field mcp-field-full">
              <label className="label" htmlFor={commandFieldId}>{t("mcpCommandLabel")}</label>
              <input
                id={commandFieldId}
                className="input mono"
                dir="ltr"
                value={form.command}
                onChange={(event) => updateField("command", event.target.value)}
                placeholder={t("mcpCommandPlaceholder")}
                maxLength={1000}
                autoComplete="off"
                spellCheck={false}
                disabled={dialogBusy}
                aria-required="true"
                aria-invalid={fieldErrors.command ? true : undefined}
                aria-describedby={formErrors.length > 0 && fieldErrors.command ? errorsId : undefined}
              />
            </div>

            <div className="field mcp-field-full">
              <label className="label" htmlFor={argsFieldId}>{t("mcpArgsLabel")}</label>
              <textarea
                id={argsFieldId}
                className="textarea mono"
                dir="ltr"
                rows={3}
                value={form.argsText}
                onChange={(event) => updateField("argsText", event.target.value)}
                placeholder={t("mcpArgsPlaceholder")}
                spellCheck={false}
                disabled={dialogBusy}
                aria-invalid={fieldErrors.args ? true : undefined}
                aria-describedby={describedBy(argsHintId, fieldErrors.args)}
              />
              <div id={argsHintId} className="field-hint">{t("mcpArgsHint")}</div>
            </div>

              </>
            )}

            {form.transport === "http" && (
              <>
                <div className="field mcp-field-full">
                  <label className="label" htmlFor={urlFieldId}>{t("mcpUrlLabel")}</label>
                  <input
                    id={urlFieldId}
                    className="input mono"
                    dir="ltr"
                    type="url"
                    value={form.url}
                    onChange={(event) => updateField("url", event.target.value)}
                    placeholder={t("mcpUrlPlaceholder")}
                    maxLength={MCP_MAX_URL}
                    autoComplete="off"
                    spellCheck={false}
                    disabled={dialogBusy}
                    aria-required="true"
                    aria-invalid={fieldErrors.url ? true : undefined}
                    aria-describedby={describedBy(urlHintId, fieldErrors.url)}
                  />
                  <div id={urlHintId} className="field-hint">{t("mcpUrlHint")}</div>
                </div>

                <div className="field mcp-field-full">
                  <label className="label" htmlFor={headersFieldId}>{t("mcpHeadersLabel")}</label>
                  <textarea
                    id={headersFieldId}
                    className="textarea mono"
                    dir="ltr"
                    rows={3}
                    value={form.headersText}
                    onChange={(event) => updateField("headersText", event.target.value)}
                    placeholder={isEditDialog ? t("mcpHeadersPlaceholderEdit") : t("mcpHeadersPlaceholderCreate")}
                    spellCheck={false}
                    autoComplete="off"
                    disabled={dialogBusy}
                    aria-invalid={fieldErrors.headers ? true : undefined}
                    aria-describedby={describedBy(headersHintId, fieldErrors.headers)}
                  />
                  {isEditDialog && savedHeaderKeys.length > 0 && (
                    <div className="mcp-env-saved" aria-label={t("mcpHeadersKeysSavedLabel")}>
                      <span className="badge badge-ok">
                        <ShieldCheck size={14} aria-hidden="true" /> {t("mcpHeadersSavedBadge")}
                      </span>
                      {savedHeaderKeys.map((key) => (
                        <span key={key} className="badge mono" dir="ltr">{key}</span>
                      ))}
                    </div>
                  )}
                  <div id={headersHintId} className="field-hint">
                    {t("mcpHeadersHint")}{isEditDialog ? ` ${t("mcpHeadersEditHint")}` : ""}
                  </div>
                </div>
              </>
            )}

            <div className="field mcp-timeout-field">
              <label className="label" htmlFor={timeoutFieldId}>{t("mcpTimeoutLabel")}</label>
              <input
                id={timeoutFieldId}
                className="input"
                type="number"
                min={MCP_TIMEOUT_MIN}
                max={MCP_TIMEOUT_MAX}
                step={1}
                dir="ltr"
                value={form.timeout}
                onChange={(event) => updateField("timeout", event.target.value)}
                disabled={dialogBusy}
                aria-required="true"
                aria-invalid={fieldErrors.timeout ? true : undefined}
                aria-describedby={describedBy(timeoutHintId, fieldErrors.timeout)}
              />
              <div id={timeoutHintId} className="field-hint">{t("mcpTimeoutHint")}</div>
            </div>

            {form.transport === "stdio" && (
              <>
            <div className="field mcp-field-full">
              <label className="label" htmlFor={envFieldId}>{t("mcpEnvLabel")}</label>
              <textarea
                id={envFieldId}
                className="textarea mono"
                dir="ltr"
                rows={3}
                value={form.envText}
                onChange={(event) => updateField("envText", event.target.value)}
                placeholder={isEditDialog ? t("mcpEnvPlaceholderEdit") : t("mcpEnvPlaceholderCreate")}
                spellCheck={false}
                autoComplete="off"
                disabled={dialogBusy}
                aria-invalid={fieldErrors.env ? true : undefined}
                aria-describedby={describedBy(envHintId, fieldErrors.env)}
              />
              {isEditDialog && savedEnvKeys.length > 0 && (
                <div className="mcp-env-saved" aria-label={t("mcpEnvKeysSavedLabel")}>
                  <span className="badge badge-ok">
                    <ShieldCheck size={14} aria-hidden="true" /> {t("mcpEnvSavedBadge")}
                  </span>
                  {savedEnvKeys.map((key) => (
                    <span key={key} className="badge mono" dir="ltr">{key}</span>
                  ))}
                </div>
              )}
              <div id={envHintId} className="field-hint">
                {t("mcpEnvHint")}{isEditDialog ? ` ${t("mcpEnvEditHint")}` : ""}
              </div>
            </div>

              </>
            )}

            <div className="mcp-field-full">
              <div className="setting-toggle-row mcp-enabled-row">
                <div className="setting-toggle-text">
                  <div id={enabledLabelId} className="setting-toggle-label">{t("mcpEnabledLabel")}</div>
                  <div id={enabledHintId} className="setting-toggle-hint">{t("mcpEnabledHint")}</div>
                </div>
                <span className={`badge ${form.enabled ? "badge-accent" : ""}`}>
                  {form.enabled ? t("stateOn") : t("stateOff")}
                </span>
                <button
                  type="button"
                  role="switch"
                  aria-checked={form.enabled}
                  aria-labelledby={enabledLabelId}
                  aria-describedby={enabledHintId}
                  className={`switch ${form.enabled ? "on" : ""}`}
                  disabled={dialogBusy}
                  onClick={() => updateField("enabled", !form.enabled)}
                />
              </div>
            </div>
          </div>

          {formErrors.length > 0 && (
            <div id={errorsId} className="inline-alert error" role="alert">
              <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{t("mcpValidationTitle")}</strong>
                <ul className="plan-error-list">
                  {formErrors.map((message, index) => (
                    <li key={`${index}-${message}`}>{message}</li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          {formServerError && (
            <div className="inline-alert error" role="alert">
              <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{t("mcpSaveErrorTitle")}</strong>
                <span style={{ overflowWrap: "anywhere" }}>{formServerError}</span>
              </div>
            </div>
          )}

          {formTestResult && (
            <div
              className={`inline-alert ${formTestResult.ok ? "ok" : "error"}`}
              role={formTestResult.ok ? "status" : "alert"}
              aria-live={formTestResult.ok ? "polite" : undefined}
            >
              {formTestResult.ok
                ? <CheckCircle2 size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                : <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />}
              <div className="grow">
                <strong>{formTestResult.ok ? t("mcpTestOk") : t("mcpTestFailed")}</strong>
                <span style={{ overflowWrap: "anywhere" }} dir="auto">
                  {formTestResult.ok
                    ? (formTestResult.tools.length > 0
                      ? `${formTestResult.tools.length} · ${t("mcpToolsLabel")}: ${formTestResult.tools.join(", ")}`
                      : t("mcpTestOkNoTools"))
                    : (formTestResult.error || t("mcpActionError"))}
                </span>
              </div>
            </div>
          )}

          <div className="mcp-dialog-actions">
            <button type="button" className="btn" onClick={closeDialog} disabled={dialogBusy}>
              {t("cancel")}
            </button>
            <span className="mcp-dialog-grow" />
            <button
              type="button"
              className="btn"
              onClick={handleFormTest}
              disabled={dialogBusy || !isEditDialog}
              aria-busy={formBusy === "test"}
              title={isEditDialog ? t("mcpTestSavedHint") : t("mcpTestCreateHint")}
            >
              {formBusy === "test"
                ? <Loader2 size={16} className="spin" aria-hidden="true" />
                : <PlugZap size={16} aria-hidden="true" />}
              {formBusy === "test" ? t("mcpTesting") : t("mcpTestConnection")}
            </button>
            <button type="submit" className="btn btn-primary" disabled={dialogBusy} aria-busy={formBusy === "save"}>
              {formBusy === "save"
                ? <Loader2 size={16} className="spin" aria-hidden="true" />
                : <Save size={16} aria-hidden="true" />}
              {formBusy === "save" ? t("mcpSaving") : t("mcpSave")}
            </button>
          </div>
          <p className="mcp-test-hint">
            {isEditDialog ? t("mcpTestSavedHint") : t("mcpTestCreateHint")}
          </p>
        </form>
      </Modal>

      <Modal
        open={deleteTarget !== null}
        title={t("mcpDeleteTitle")}
        onClose={closeDeleteDialog}
        maxWidth={480}
      >
        {deleteTarget && (
          <div>
            <p className="mcp-dialog-note">{t("mcpDeleteConfirmText")}</p>
            <div className="mcp-delete-details">
              <div>
                <strong dir="auto">{(deleteTarget.name || "").trim() || deleteTarget.id}</strong>
                {" "}
                <span className="mono" dir="ltr">({deleteTarget.id})</span>
              </div>
              <div className="mcp-delete-warn">
                <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <span>{t("mcpDeleteToolsNote")}</span>
              </div>
              <div className="mcp-meta-row">
                <span className="badge">
                  <Wrench size={14} aria-hidden="true" /> {deleteTarget.tools_count ?? (deleteTarget.tools?.length ?? 0)} · {t("mcpToolsLabel")}
                </span>
              </div>
            </div>
            {deleteError && (
              <div className="inline-alert error" role="alert" style={{ marginBottom: "0.7rem" }}>
                <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <strong>{t("mcpDeleteErrorTitle")}</strong>
                  <span style={{ overflowWrap: "anywhere" }}>{deleteError}</span>
                </div>
              </div>
            )}
            <div className="mcp-dialog-actions">
              <button type="button" className="btn" onClick={closeDeleteDialog} disabled={deleteBusy}>
                {t("cancel")}
              </button>
              <span className="mcp-dialog-grow" />
              <button
                type="button"
                className="btn btn-danger"
                onClick={confirmDelete}
                disabled={deleteBusy}
                aria-busy={deleteBusy}
              >
                {deleteBusy
                  ? <Loader2 size={16} className="spin" aria-hidden="true" />
                  : <Trash2 size={16} aria-hidden="true" />}
                {deleteBusy ? t("mcpDeleting") : t("mcpDeleteConfirm")}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
