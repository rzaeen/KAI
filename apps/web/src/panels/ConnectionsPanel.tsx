import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  AlertTriangle, CheckCircle2, Clock, ExternalLink, Link2, MessageCircle, PowerOff,
  RefreshCw, Save, Send, ShieldCheck, UserPlus, Users, type LucideIcon,
} from "lucide-react";
import { api } from "../api";
import { useI18n, type Key } from "../i18n";
import type {
  ChannelStatus, ConnectionInfo, ConnectionTestResult, ConnectionUpdate, PendingConnectionRequest,
} from "../types";
import { ErrorState, Modal, SkeletonCards, Spinner } from "../components/ui";
import ChannelCard from "./ChannelCard";

type Notify = (msg: string, isError?: boolean) => void;
type BusyAction = null | "toggle" | "save" | "disconnect";
type ConnectionStatus = "running" | "stopped" | "needs_token" | "error";

const POLL_MS = 10_000;
const TOKEN_RE = /^[0-9A-Za-z:_-]{3,256}$/;
const TOKEN_LIKE_RE = /\b\d{5,}:[A-Za-z0-9_-]{20,}\b/g;

/** Never render anything that looks like a BotFather token in errors. */
function redactTokenLike(value: unknown): string {
  return String(value ?? "").replace(TOKEN_LIKE_RE, "[REDACTED]");
}

function parseIds(text: string, kind: "users" | "chats"): { ids: number[]; invalid: string[] } {
  const tokens = text.split(/[\s,،]+/).map((part) => part.trim()).filter(Boolean);
  const ids: number[] = [];
  const invalid: string[] = [];
  const seen = new Set<number>();
  for (const raw of tokens) {
    const validShape = kind === "users" ? /^\d+$/.test(raw) : /^-?\d+$/.test(raw);
    const value = validShape ? Number(raw) : Number.NaN;
    const valid = Number.isSafeInteger(value) && (kind === "chats" || value > 0);
    if (!valid) { invalid.push(raw); continue; }
    if (!seen.has(value)) { seen.add(value); ids.push(value); }
  }
  return { ids, invalid };
}

function formatSeenAt(value: PendingConnectionRequest["seen_at"], lang: "ar" | "en"): string {
  if (value === null || value === undefined || value === "") return "";
  let date: Date;
  if (typeof value === "number") {
    date = new Date(value < 1e12 ? value * 1000 : value);
  } else {
    const trimmed = String(value).trim();
    const numeric = /^\d+$/.test(trimmed) ? Number(trimmed) : Number.NaN;
    date = Number.isFinite(numeric)
      ? new Date(numeric < 1e12 ? numeric * 1000 : numeric)
      : new Date(trimmed);
  }
  if (Number.isNaN(date.getTime())) return String(value);
  try {
    return new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : "en", { dateStyle: "short", timeStyle: "short" }).format(date);
  } catch {
    return date.toLocaleString();
  }
}

function statusOf(conn: ConnectionInfo): ConnectionStatus {
  const hasToken = Boolean(conn.token_set ?? conn.configured);
  if (!hasToken) return "needs_token";
  if (conn.last_error && !conn.running) return "error";
  if (conn.running) return "running";
  return "stopped";
}

const STATUS_META: Record<ConnectionStatus, { key: Key; badgeClass: string; icon: LucideIcon }> = {
  running: { key: "connStatusRunning", badgeClass: "badge-ok", icon: CheckCircle2 },
  stopped: { key: "connStatusStopped", badgeClass: "", icon: PowerOff },
  needs_token: { key: "connStatusNeedsToken", badgeClass: "badge-warn", icon: AlertTriangle },
  error: { key: "connStatusError", badgeClass: "badge-danger", icon: AlertTriangle },
};

function ConnectionStatusBadge({ conn }: { conn: ConnectionInfo }) {
  const { t } = useI18n();
  const meta = STATUS_META[statusOf(conn)];
  const Icon = meta.icon;
  return (
    <span className={`badge ${meta.badgeClass}`.trim()}>
      <Icon size={12} aria-hidden="true" /> {t(meta.key)}
    </span>
  );
}

function TelegramCard({ conn, onUpdate, notify }: {
  conn: ConnectionInfo;
  onUpdate: (updated: ConnectionInfo) => void;
  notify: Notify;
}) {
  const { t, lang } = useI18n();
  const uid = useId();
  const [token, setToken] = useState("");
  const [usersText, setUsersText] = useState(() => (conn.allowed_users || []).join(", "));
  const [chatsText, setChatsText] = useState(() => (conn.allowed_chats || []).join(", "));
  const [listsDirty, setListsDirty] = useState(false);
  const [busyAction, setBusyAction] = useState<BusyAction>(null);
  const [testing, setTesting] = useState(false);
  const [allowingKey, setAllowingKey] = useState<string | null>(null);
  const [actionError, setActionError] = useState("");
  const [testResult, setTestResult] = useState<ConnectionTestResult | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const serverUsers = useMemo(() => (conn.allowed_users || []).join(", "), [conn.allowed_users]);
  const serverChats = useMemo(() => (conn.allowed_chats || []).join(", "), [conn.allowed_chats]);

  useEffect(() => {
    if (!listsDirty) {
      setUsersText(serverUsers);
      setChatsText(serverChats);
    }
  }, [serverUsers, serverChats, listsDirty]);

  const usersParsed = useMemo(() => parseIds(usersText, "users"), [usersText]);
  const chatsParsed = useMemo(() => parseIds(chatsText, "chats"), [chatsText]);
  const usersInvalid = usersParsed.invalid.length > 0;
  const chatsInvalid = chatsParsed.invalid.length > 0;
  const tokenTrim = token.trim();
  const tokenInvalid = tokenTrim.length > 0 && !TOKEN_RE.test(tokenTrim);
  const tokenSaved = Boolean(conn.token_set ?? conn.configured);
  const allowlistEmpty = !usersInvalid && !chatsInvalid && usersParsed.ids.length === 0 && chatsParsed.ids.length === 0;
  const isBusy = busyAction !== null || testing || allowingKey !== null;
  const canSave = !isBusy && !tokenInvalid && !usersInvalid && !chatsInvalid && (listsDirty || tokenTrim.length > 0);
  const canTest = !isBusy && !tokenInvalid && (tokenTrim.length > 0 || tokenSaved);
  const botUsername = (conn.bot_username || "").trim().replace(/^@+/, "");
  const pending = conn.pending_requests || [];
  const status = statusOf(conn);
  const headingId = `${uid}-telegram-heading`;
  const tokenId = `${uid}-token`;
  const usersId = `${uid}-users`;
  const chatsId = `${uid}-chats`;

  const save = async () => {
    if (!canSave) return;
    setBusyAction("save");
    setActionError("");
    const savedNewToken = tokenTrim.length > 0;
    try {
      const payload: ConnectionUpdate = { allowed_users: usersParsed.ids, allowed_chats: chatsParsed.ids };
      if (tokenTrim) payload.token = tokenTrim;
      const res = await api.updateConnection(conn.id, payload);
      const updated = res.connection;
      const nextUsers = updated.allowed_users ?? payload.allowed_users ?? [];
      const nextChats = updated.allowed_chats ?? payload.allowed_chats ?? [];
      setToken("");
      setListsDirty(false);
      setUsersText(nextUsers.join(", "));
      setChatsText(nextChats.join(", "));
      onUpdate(updated);
      notify(savedNewToken ? t("connTokenSavedToast") : t("connSaved"));
    } catch (e) {
      const message = redactTokenLike((e as Error).message) || t("errorOccurred");
      setActionError(message);
      notify(message, true);
    } finally { setBusyAction(null); }
  };

  const toggleEnabled = async () => {
    if (isBusy) return;
    const next = !conn.enabled;
    setBusyAction("toggle");
    setActionError("");
    try {
      const res = await api.updateConnection(conn.id, { enabled: next });
      onUpdate(res.connection);
      notify(next ? t("connStarted") : t("connStopped"));
    } catch (e) {
      const message = redactTokenLike((e as Error).message) || t("errorOccurred");
      setActionError(message);
      notify(message, true);
    } finally { setBusyAction(null); }
  };

  const runTest = async () => {
    if (!canTest) return;
    setTesting(true);
    setActionError("");
    setTestResult(null);
    try {
      const result = await api.testConnection(conn.id, tokenTrim || undefined);
      const safeResult: ConnectionTestResult = {
        ...result,
        error: result.error ? redactTokenLike(result.error) : result.error,
      };
      setTestResult(safeResult);
      if (safeResult.ok) notify(t("connTestOk"));
      else notify(safeResult.error || t("connTestFail"), true);
    } catch (e) {
      const message = redactTokenLike((e as Error).message) || t("connTestFail");
      setTestResult({ ok: false, error: message });
      notify(message, true);
    } finally { setTesting(false); }
  };

  const allowRequest = async (request: PendingConnectionRequest) => {
    if (isBusy) return;
    const key = `${request.user_id}:${request.chat_id}`;
    setAllowingKey(key);
    setActionError("");
    try {
      const res = await api.allowConnection(conn.id, { user_id: request.user_id });
      const updated = res.connection;
      const nextUsers = updated.allowed_users ?? Array.from(new Set([...(conn.allowed_users || []), request.user_id]));
      const nextChats = updated.allowed_chats ?? (conn.allowed_chats || []);
      onUpdate(updated);
      if (!listsDirty) {
        setUsersText(nextUsers.join(", "));
        setChatsText(nextChats.join(", "));
      }
      notify(t("connAllowed"));
    } catch (e) {
      const message = redactTokenLike((e as Error).message) || t("errorOccurred");
      setActionError(message);
      notify(message, true);
    } finally { setAllowingKey(null); }
  };

  const disconnect = async () => {
    if (isBusy && busyAction !== "disconnect") return;
    setBusyAction("disconnect");
    setActionError("");
    try {
      const res = await api.disconnectConnection(conn.id);
      const updated = res.connection;
      setToken("");
      setListsDirty(false);
      setTestResult(null);
      setUsersText((updated.allowed_users || []).join(", "));
      setChatsText((updated.allowed_chats || []).join(", "));
      onUpdate(updated);
      setConfirmOpen(false);
      notify(t("connDisconnected"));
    } catch (e) {
      const message = redactTokenLike((e as Error).message) || t("errorOccurred");
      setActionError(message);
      setConfirmOpen(false);
      notify(message, true);
    } finally { setBusyAction(null); }
  };

  return (
    <section className="card conn-card" aria-labelledby={headingId}>
      <div className="conn-card-head">
        <div className="conn-card-icon" aria-hidden="true"><Send size={20} /></div>
        <div style={{ flex: 1, minWidth: 180 }}>
          <h2 id={headingId} className="conn-card-title" dir="auto">{conn.name || "Telegram"}</h2>
          <p className="conn-card-desc" dir="auto">{conn.description || t("connTelegramDesc")}</p>
        </div>
        <div className="conn-card-status"><ConnectionStatusBadge conn={conn} /></div>
      </div>

      {(conn.bot_name || botUsername) && (
        <div className="conn-bot-line">
          {conn.bot_name && <strong dir="auto">{conn.bot_name}</strong>}
          {botUsername && (
            <a
              className="conn-bot-link"
              href={`https://t.me/${encodeURIComponent(botUsername)}`}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={`${t("connOpenBot")}: @${botUsername}`}
            >
              <bdi className="mono" dir="ltr">@{botUsername}</bdi>
              <ExternalLink size={13} aria-hidden="true" />
            </a>
          )}
        </div>
      )}

      {conn.last_error && (
        <div className="inline-alert error" role="alert">
          <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow">
            <strong>{t("connLastError")}</strong>
            <span className="conn-error-text" dir="auto">{redactTokenLike(conn.last_error)}</span>
          </div>
        </div>
      )}

      {actionError && (
        <div className="inline-alert error" role="alert">
          <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span className="conn-error-text" dir="auto">{actionError}</span></div>
        </div>
      )}

      {!tokenSaved && (
        <div className="inline-alert warn" role="status">
          <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span className="conn-warning-text">{t("connNoToken")}</span></div>
        </div>
      )}

      {allowlistEmpty && (
        <div className="inline-alert warn" role="status">
          <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow">
            <strong>{t("connAllowlistEmpty")}</strong>
            <span className="conn-warning-text">{t("connAllowlistEmptyHint")}</span>
          </div>
        </div>
      )}

      <div className="conn-enable-row">
        <div className="conn-enable-text">
          <div className="conn-enable-label" id={`${uid}-enable-label`}>{t("connEnableBot")}</div>
          <div className="conn-enable-hint" id={`${uid}-enable-hint`}>{t("connEnableHint")}</div>
        </div>
        {busyAction === "toggle" && <Spinner />}
        <button
          type="button"
          role="switch"
          aria-checked={conn.enabled}
          aria-labelledby={`${uid}-enable-label`}
          aria-describedby={`${uid}-enable-hint`}
          aria-busy={busyAction === "toggle"}
          className={`switch ${conn.enabled ? "on" : ""}`}
          disabled={isBusy}
          onClick={toggleEnabled}
        />
      </div>

      <div className="field">
        <div className="conn-label-row">
          <label className="label" htmlFor={tokenId}>{t("connTokenLabel")}</label>
          {tokenSaved && (
            <span className="badge badge-ok">
              <ShieldCheck size={12} aria-hidden="true" /> {t("connTokenSaved")}
            </span>
          )}
        </div>
        <input
          id={tokenId}
          type="password"
          className="input conn-input-ltr"
          dir="ltr"
          autoComplete="off"
          autoCorrect="off"
          spellCheck={false}
          maxLength={256}
          placeholder={tokenSaved ? t("connTokenPlaceholderSaved") : t("connTokenPlaceholder")}
          value={token}
          aria-invalid={tokenInvalid}
          aria-describedby={tokenInvalid ? `${uid}-token-error` : `${uid}-token-hint`}
          onChange={(e) => { setToken(e.target.value); if (actionError) setActionError(""); }}
        />
        {tokenInvalid ? (
          <div id={`${uid}-token-error`} className="field-error" role="alert">{t("connTokenInvalid")}</div>
        ) : (
          <div id={`${uid}-token-hint`} className="field-hint">{tokenSaved ? t("connTokenSavedHint") : t("connTokenHint")}</div>
        )}
      </div>

      <div className="conn-form-grid">
        <div className="field">
          <label className="label" htmlFor={usersId}>{t("connAllowedUsers")}</label>
          <input
            id={usersId}
            className="input conn-input-ltr"
            dir="ltr"
            autoComplete="off"
            spellCheck={false}
            placeholder="123456789, 987654321"
            value={usersText}
            aria-invalid={usersInvalid}
            aria-describedby={usersInvalid ? `${uid}-users-error` : `${uid}-users-hint`}
            onChange={(e) => { setUsersText(e.target.value); setListsDirty(true); }}
          />
          {usersInvalid ? (
            <div id={`${uid}-users-error`} className="field-error" role="alert">{t("connUsersInvalid")}</div>
          ) : (
            <div id={`${uid}-users-hint`} className="field-hint">{t("connAllowedUsersHint")}</div>
          )}
        </div>
        <div className="field">
          <label className="label" htmlFor={chatsId}>{t("connAllowedChats")}</label>
          <input
            id={chatsId}
            className="input conn-input-ltr"
            dir="ltr"
            autoComplete="off"
            spellCheck={false}
            placeholder="-1001234567890"
            value={chatsText}
            aria-invalid={chatsInvalid}
            aria-describedby={chatsInvalid ? `${uid}-chats-error` : `${uid}-chats-hint`}
            onChange={(e) => { setChatsText(e.target.value); setListsDirty(true); }}
          />
          {chatsInvalid ? (
            <div id={`${uid}-chats-error`} className="field-error" role="alert">{t("connChatsInvalid")}</div>
          ) : (
            <div id={`${uid}-chats-hint`} className="field-hint">{t("connAllowedChatsHint")}</div>
          )}
        </div>
      </div>

      <div className="conn-actions">
        <button
          type="button"
          className="btn"
          onClick={runTest}
          disabled={!canTest}
          title={!canTest && !isBusy && !tokenInvalid ? t("connTestNeedsToken") : undefined}
        >
          <RefreshCw size={14} className={testing ? "spin" : ""} aria-hidden="true" />
          {testing ? t("connTesting") : t("connTest")}
        </button>
        <button
          type="button"
          className="btn btn-primary"
          onClick={save}
          disabled={!canSave}
          title={!canSave && !isBusy && !tokenInvalid && !usersInvalid && !chatsInvalid ? t("connNoChanges") : undefined}
        >
          {busyAction === "save" ? <Spinner /> : <Save size={14} aria-hidden="true" />}
          {busyAction === "save" ? t("saving") : t("save")}
        </button>
        <button
          type="button"
          className="btn btn-danger"
          onClick={() => { setActionError(""); setConfirmOpen(true); }}
          disabled={isBusy || !tokenSaved}
        >
          {busyAction === "disconnect" ? <Spinner /> : <PowerOff size={14} aria-hidden="true" />}
          {t("connDisconnect")}
        </button>
      </div>

      {conn.enabled && <p className="conn-poll-note">{t("connPollNote")}</p>}

      {testResult && (
        <div
          className={`inline-alert ${testResult.ok ? "ok" : "error"}`}
          role={testResult.ok ? "status" : "alert"}
          aria-live="polite"
        >
          {testResult.ok
            ? <CheckCircle2 size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            : <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />}
          <div className="grow">
            <strong>{testResult.ok ? t("connTestOk") : t("connTestFail")}</strong>
            {testResult.ok ? (
              <div className="conn-test-meta">
                {testResult.bot_name && <span dir="auto">{testResult.bot_name}</span>}
                {testResult.bot_username && (
                  <bdi className="mono" dir="ltr">@{String(testResult.bot_username).replace(/^@+/, "")}</bdi>
                )}
                {testResult.bot_id !== undefined && testResult.bot_id !== null && testResult.bot_id !== "" && (
                  <span className="badge mono">{String(testResult.bot_id)}</span>
                )}
              </div>
            ) : (
              <span className="conn-error-text" dir="auto">{testResult.error || t("connTestFail")}</span>
            )}
          </div>
        </div>
      )}

      <section className="conn-pending" aria-labelledby={`${uid}-pending-title`}>
        <div className="conn-pending-head">
          <Users size={16} aria-hidden="true" />
          <span id={`${uid}-pending-title`}>{t("connPendingTitle")}</span>
          <span className="badge badge-accent">{pending.length}</span>
        </div>
        <p className="conn-pending-hint">{t("connPendingHint")}</p>
        {pending.length === 0 ? (
          <p className="conn-pending-empty">{t("connPendingEmpty")}</p>
        ) : (
          <ul className="conn-pending-list">
            {pending.map((request, index) => {
              const key = `${request.user_id}:${request.chat_id}`;
              const fullName = [request.first_name, request.last_name].filter(Boolean).join(" ").trim();
              const displayName = fullName || `${t("connPendingUser")} ${request.user_id}`;
              const username = (request.username || "").replace(/^@+/, "");
              const seenAt = formatSeenAt(request.seen_at, lang);
              const isAllowing = allowingKey === key;
              return (
                <li key={`${key}-${index}`} className="conn-pending-item">
                  <div className="conn-pending-main">
                    <div className="conn-pending-name">
                      <span dir="auto">{displayName}</span>
                      {username && <bdi className="mono conn-username" dir="ltr">@{username}</bdi>}
                    </div>
                    <div className="conn-pending-meta">
                      <span>{t("connPendingUser")}: <bdi className="mono" dir="ltr">{request.user_id}</bdi></span>
                      <span>{t("connPendingChat")}: <bdi className="mono" dir="ltr">{request.chat_id}</bdi></span>
                      {seenAt && <span>{t("connPendingSeen")}: <bdi className="mono" dir="ltr">{seenAt}</bdi></span>}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-sm btn-primary"
                    onClick={() => allowRequest(request)}
                    disabled={isBusy}
                    aria-label={`${isAllowing ? t("connAllowing") : t("connAllow")}: ${displayName} (${request.user_id})`}
                  >
                    {isAllowing ? <Spinner /> : <UserPlus size={14} aria-hidden="true" />}
                    {isAllowing ? t("connAllowing") : t("connAllow")}
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <Modal
        open={confirmOpen}
        title={t("connDisconnectTitle")}
        onClose={() => { if (busyAction !== "disconnect") setConfirmOpen(false); }}
        maxWidth={440}
      >
        <div style={{ display: "grid", gap: "0.85rem" }}>
          <p style={{ margin: 0, color: "var(--text-muted)", fontSize: "0.88rem", lineHeight: 1.7 }}>
            {t("connDisconnectConfirm")}
          </p>
          <div style={{ display: "flex", gap: "0.5rem", justifyContent: "flex-end", flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn"
              data-autofocus
              onClick={() => setConfirmOpen(false)}
              disabled={busyAction === "disconnect"}
            >
              {t("cancel")}
            </button>
            <button
              type="button"
              className="btn btn-danger"
              onClick={disconnect}
              disabled={busyAction === "disconnect"}
            >
              {busyAction === "disconnect" ? <Spinner /> : <PowerOff size={14} aria-hidden="true" />}
              {t("connDisconnect")}
            </button>
          </div>
        </div>
      </Modal>
    </section>
  );
}

export default function ConnectionsPanel({ notify }: { notify: Notify }) {
  const { t } = useI18n();
  const [connections, setConnections] = useState<ConnectionInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [channels, setChannels] = useState<ChannelStatus[]>([]);
  const [channelsLoading, setChannelsLoading] = useState(false);
  const [channelsError, setChannelsError] = useState("");
  const pollInFlight = useRef(false);
  const hasChannelApi = typeof api.channels === "function";

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const data = await api.connections();
      setConnections(Array.isArray(data.connections) ? data.connections : []);
      if (!silent) setLoadError("");
    } catch (e) {
      if (!silent) setLoadError((e as Error).message);
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  const loadChannels = useCallback(async (silent = false) => {
    if (typeof api.channels !== "function") return;
    if (!silent) setChannelsLoading(true);
    try {
      const data = await api.channels();
      setChannels(Array.isArray(data.channels) ? data.channels : []);
      if (!silent) setChannelsError("");
    } catch (e) {
      if (!silent) setChannelsError((e as Error).message);
    } finally {
      if (!silent) setChannelsLoading(false);
    }
  }, []);

  useEffect(() => { void load(); void loadChannels(); }, [load, loadChannels]);

  const updateUnifiedChannel = useCallback((updated: ChannelStatus) => {
    setChannels((prev) => prev.some((item) => item.id === updated.id)
      ? prev.map((item) => item.id === updated.id ? updated : item)
      : [...prev, updated]);
  }, []);

  const shouldPoll = connections.some((conn) => conn.id === "telegram" && conn.available && conn.enabled);
  useEffect(() => {
    if (!shouldPoll) return;
    const timer = window.setInterval(() => {
      if (pollInFlight.current) return;
      pollInFlight.current = true;
      api.connections()
        .then((data) => { setConnections(Array.isArray(data.connections) ? data.connections : []); })
        .catch(() => undefined)
        .finally(() => { pollInFlight.current = false; });
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [shouldPoll]);

  const updateConnection = useCallback((updated: ConnectionInfo) => {
    setConnections((prev) => prev.map((conn) => conn.id === updated.id ? updated : conn));
  }, []);

  const available = connections.filter((conn) => conn.available);
  const upcoming = connections.filter((conn) => !conn.available);
  const hasAny = connections.length > 0;
  const extraChannels = channels.filter((channel) => channel.available && channel.id !== "telegram");
  const extraChannelIds = new Set(extraChannels.map((channel) => channel.id));

  return (
    <div className="panel-scroll">
      <div className="panel-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <h1 className="panel-title">{t("connections")}</h1>
            <p className="panel-sub">{t("connectionsSub")}</p>
          </div>
          <div className="panel-actions">
            <button type="button" className="btn" onClick={() => { void load(); void loadChannels(); }} disabled={loading || channelsLoading} aria-label={t("refresh")}>
              <RefreshCw size={15} className={loading ? "spin" : ""} aria-hidden="true" /> {t("refresh")}
            </button>
          </div>
        </div>

        {loading && !hasAny ? (
          <SkeletonCards count={3} lines={2} />
        ) : (
          <>
            {loadError && (
              <div className="conn-load-error">
                <ErrorState message={loadError} onRetry={() => load()} />
              </div>
            )}

            {!hasAny && !loadError && (
              <div className="empty-state">
                <Link2 size={28} aria-hidden="true" />
                <strong>{t("connEmpty")}</strong>
                <span>{t("connEmptyHint")}</span>
              </div>
            )}

            {available.length > 0 && (
              <div className="conn-grid">
                {available.map((conn) => conn.id === "telegram" ? (
                  <TelegramCard key={conn.id} conn={conn} onUpdate={updateConnection} notify={notify} />
                ) : extraChannelIds.has(conn.id) ? null : (
                  <article key={conn.id} className="card conn-card" aria-labelledby={`conn-${conn.id}-heading`}>
                    <div className="conn-card-head">
                      <div className="conn-card-icon" aria-hidden="true"><Link2 size={20} /></div>
                      <div style={{ flex: 1, minWidth: 180 }}>
                        <h2 id={`conn-${conn.id}-heading`} className="conn-card-title" dir="auto">{conn.name}</h2>
                        <p className="conn-card-desc" dir="auto">{conn.description}</p>
                      </div>
                      <div className="conn-card-status"><ConnectionStatusBadge conn={conn} /></div>
                    </div>
                    <p className="conn-manage-note">{t("connManageElsewhere")}</p>
                  </article>
                ))}
              </div>
            )}

            {hasChannelApi && (
              <section className="channels-unified-section" aria-labelledby="unified-channels-heading">
                <h2 id="unified-channels-heading" className="conn-coming-section-title">
                  <ShieldCheck size={17} aria-hidden="true" /> {t("chAdditionalTitle")}
                </h2>
                <p className="conn-coming-hint">{t("chAdditionalSub")}</p>
                {channelsLoading && channels.length === 0 ? (
                  <SkeletonCards count={2} lines={2} />
                ) : channelsError && channels.length === 0 ? (
                  <ErrorState message={channelsError} onRetry={() => { void loadChannels(); }} />
                ) : (
                  <>
                    {channelsError && (
                      <div style={{ marginBottom: "0.8rem" }}>
                        <ErrorState message={channelsError} onRetry={() => { void loadChannels(); }} />
                      </div>
                    )}
                    {extraChannels.length === 0 ? (
                      <div className="empty-state">
                        <ShieldCheck size={26} aria-hidden="true" />
                        <span>{t("chNoChannels")}</span>
                      </div>
                    ) : (
                      <div className="conn-grid channels-grid">
                        {extraChannels.map((channel) => (
                          <ChannelCard
                            key={channel.id}
                            channel={channel}
                            notify={notify}
                            onUpdated={updateUnifiedChannel}
                          />
                        ))}
                      </div>
                    )}
                  </>
                )}
              </section>
            )}

            {upcoming.length > 0 && (
              <section className="conn-soon-section" aria-labelledby="conn-upcoming-heading">
                <h2 id="conn-upcoming-heading" className="conn-coming-section-title">
                  <Clock size={17} aria-hidden="true" /> {t("connOtherChannels")}
                </h2>
                <p className="conn-coming-hint">{t("connMoreSoon")}</p>
                <div className="conn-soon-grid">
                  {upcoming.map((conn) => (
                    <article key={conn.id} className="card conn-soon-card">
                      <div className="conn-soon-head">
                        <MessageCircle size={16} aria-hidden="true" />
                        <h3 dir="auto">{conn.name}</h3>
                        <span className="badge conn-soon-badge">
                          <Clock size={11} aria-hidden="true" /> {t("connComingSoon")}
                        </span>
                      </div>
                      <p dir="auto">{conn.description}</p>
                    </article>
                  ))}
                </div>
              </section>
            )}
          </>
        )}
      </div>
    </div>
  );
}
