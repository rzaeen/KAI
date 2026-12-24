import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle, ChevronDown, ChevronRight, Folder, Loader2, Monitor, Plus, RefreshCw, Send, Terminal as TerminalIcon,
  Trash2, Wifi, WifiOff, X,
} from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { TerminalDevice, TerminalStatus, TerminalTreeResponse } from "../types";
import { formatPreviewTime } from "../lib/previews";
import { ErrorState, Modal, Spinner } from "../components/ui";

type Notify = (msg: string, isError?: boolean) => void;

function normalizeTerminal(raw: unknown): TerminalStatus | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = typeof item.id === "string" ? item.id : "";
  if (!id) return null;
  return {
    id,
    device: typeof item.device === "string" ? item.device : "",
    kind: typeof item.kind === "string" ? item.kind : "local",
    folder: typeof item.folder === "string" ? item.folder : "",
    title: typeof item.title === "string" ? item.title : id,
    state: typeof item.state === "string" ? item.state : "running",
    mode: typeof item.mode === "string" ? item.mode : "pipes",
    command: typeof item.command === "string" ? item.command : "",
    created_at: Number(item.created_at) || 0,
    last_activity_at: Number(item.last_activity_at) || 0,
    cols: Number(item.cols) || 100,
    rows: Number(item.rows) || 30,
    exit_code: item.exit_code !== undefined && item.exit_code !== null ? Number(item.exit_code) : undefined,
    output: typeof item.output === "string" ? item.output : undefined,
  };
}

function normalizeTree(raw: unknown): TerminalTreeResponse {
  const source = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  const devices: TerminalDevice[] = Array.isArray(source.devices)
    ? source.devices.filter((d): d is Record<string, unknown> => Boolean(d && typeof d === "object")).map((device) => ({
      id: String(device.id || ""),
      name: String(device.name || device.id || ""),
      kind: String(device.kind || "local"),
      folders: Array.isArray(device.folders)
        ? device.folders.filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object")).map((folder) => ({
          path: String(folder.path || ""),
          sessions: Array.isArray(folder.sessions)
            ? folder.sessions.filter((s): s is Record<string, unknown> => Boolean(s && typeof s === "object")).map((session) => ({
              id: String(session.id || ""),
              title: String(session.title || session.id || ""),
              state: String(session.state || "running"),
              created_at: Number(session.created_at) || 0,
            })).filter((session) => session.id)
            : [],
        }))
        : [],
    })).filter((device) => device.id)
    : [];
  return { devices };
}

export default function TerminalPanel({
  open, tree, onTreeChanged, onClose, notify,
}: {
  open: boolean;
  tree: TerminalTreeResponse | null;
  onTreeChanged: (tree: TerminalTreeResponse) => void;
  onClose: () => void;
  notify: Notify;
}) {
  const { t, lang } = useI18n();
  const uid = useId();
  const tRef = useRef(t);
  tRef.current = t;
  const treeReqRef = useRef(0);
  const wsRef = useRef<WebSocket | null>(null);
  const retryTimerRef = useRef<number | undefined>(undefined);
  const selectedRef = useRef<string | null>(null);
  const closingRef = useRef(false);
  const outputRef = useRef<HTMLPreElement>(null);

  const [treeLoading, setTreeLoading] = useState(false);
  const [treeError, setTreeError] = useState("");
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [terminal, setTerminal] = useState<TerminalStatus | null>(null);
  const [output, setOutput] = useState("");
  const [streamState, setStreamState] = useState<"idle" | "connecting" | "connected" | "reconnecting">("idle");
  const [streamError, setStreamError] = useState("");
  const [outputError, setOutputError] = useState("");
  const [input, setInput] = useState("");
  const [inputError, setInputError] = useState("");
  const [sending, setSending] = useState(false);
  const [closingId, setClosingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState("");

  const [createOpen, setCreateOpen] = useState(false);
  const [device, setDevice] = useState("local");
  const [folder, setFolder] = useState("");
  const [command, setCommand] = useState("");
  const [title, setTitle] = useState("");
  const [createError, setCreateError] = useState("");
  const [createFieldError, setCreateFieldError] = useState("");
  const [creating, setCreating] = useState(false);

  const normalizedTree = tree ? normalizeTree(tree) : { devices: [] };
  const devices = normalizedTree.devices;
  const selectedDevice = devices.find((item) => item.id === device) || devices[0] || null;
  const allSessions = devices.flatMap((d) => d.folders.flatMap((f) => f.sessions.map((s) => ({ ...s, device: d.id, folder: f.path }))));

  const loadTree = useCallback(async () => {
    if (typeof api.terminalTree !== "function") return;
    const requestId = ++treeReqRef.current;
    setTreeLoading(true);
    setTreeError("");
    try {
      const res = await api.terminalTree();
      if (requestId !== treeReqRef.current) return;
      onTreeChanged(normalizeTree(res));
    } catch (error) {
      if (requestId !== treeReqRef.current) return;
      setTreeError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === treeReqRef.current) setTreeLoading(false);
    }
  }, [onTreeChanged]);

  useEffect(() => {
    if (!open) return;
    void loadTree();
  }, [loadTree, open]);

  const closeSocket = useCallback(() => {
    closingRef.current = true;
    if (retryTimerRef.current !== undefined) window.clearTimeout(retryTimerRef.current);
    retryTimerRef.current = undefined;
    const ws = wsRef.current;
    wsRef.current = null;
    if (ws) {
      try { ws.close(); } catch { /* ignore */ }
    }
  }, []);

  const selectTerminal = useCallback(async (id: string) => {
    selectedRef.current = id;
    setSelectedId(id);
    setOutput("");
    setStreamError("");
    setOutputError("");
    setInputError("");
    setActionError("");
    setStreamState("connecting");
    setTerminal(null);
    if (typeof api.terminalOutput === "function") {
      try {
        const res = await api.terminalOutput(id);
        if (selectedRef.current !== id) return;
        const normalized = normalizeTerminal(res?.terminal);
        if (normalized) setTerminal(normalized);
        setOutput(typeof res?.output === "string" ? res.output : normalized?.output || "");
      } catch (error) {
        if (selectedRef.current !== id) return;
        setOutputError((error as Error).message || t("errorOccurred"));
      }
    }
  }, [t]);

  // WebSocket stream with reconnect while the panel is open and a session is selected.
  useEffect(() => {
    if (!open || !selectedId) {
      closeSocket();
      setStreamState("idle");
      return;
    }
    if (typeof api.terminalStreamUrl !== "function" || typeof WebSocket === "undefined") {
      setStreamState("idle");
      return;
    }
    let disposed = false;
    const connect = () => {
      if (disposed) return;
      closingRef.current = false;
      setStreamState(wsRef.current ? "reconnecting" : "connecting");
      let ws: WebSocket;
      try {
        ws = new WebSocket(api.terminalStreamUrl(selectedId));
      } catch {
        setStreamError(tRef.current("terminalStreamError"));
        retryTimerRef.current = window.setTimeout(connect, 1500);
        return;
      }
      wsRef.current = ws;
      ws.onopen = () => {
        if (disposed || wsRef.current !== ws) return;
        setStreamState("connected");
        setStreamError("");
        try { ws.send(JSON.stringify({ type: "resize", cols: 100, rows: 30 })); } catch { /* ignore */ }
      };
      ws.onmessage = (event) => {
        if (disposed || wsRef.current !== ws) return;
        let payload: Record<string, unknown>;
        try { payload = JSON.parse(String(event.data || "{}")); } catch { return; }
        const kind = String(payload.type || "");
        if (kind === "snapshot") {
          setOutput(typeof payload.output === "string" ? payload.output : "");
          const status = normalizeTerminal(payload.terminal);
          if (status) setTerminal(status);
          setStreamState("connected");
          setStreamError("");
        } else if (kind === "output") {
          const chunk = typeof payload.data === "string" ? payload.data : "";
          if (chunk) setOutput((prev) => (prev + chunk).slice(-200_000));
        } else if (kind === "error") {
          setStreamError(String(payload.error || tRef.current("terminalStreamError")));
        }
      };
      ws.onclose = () => {
        if (disposed || wsRef.current !== ws) return;
        wsRef.current = null;
        if (!closingRef.current) {
          setStreamState("reconnecting");
          retryTimerRef.current = window.setTimeout(connect, 1500);
        }
      };
      ws.onerror = () => { /* onclose handles reconnect */ };
    };
    connect();
    return () => {
      disposed = true;
      closeSocket();
    };
  }, [closeSocket, open, selectedId]);

  useEffect(() => {
    if (outputRef.current) outputRef.current.scrollTop = outputRef.current.scrollHeight;
  }, [output]);

  const refreshOutput = async () => {
    if (!selectedId || typeof api.terminalOutput !== "function") return;
    setOutputError("");
    try {
      const res = await api.terminalOutput(selectedId);
      if (selectedRef.current !== selectedId) return;
      const status = normalizeTerminal(res?.terminal);
      if (status) setTerminal(status);
      setOutput(typeof res?.output === "string" ? res.output : status?.output || "");
    } catch (error) {
      setOutputError((error as Error).message || t("errorOccurred"));
    }
  };

  const sendInput = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!selectedId || sending) return;
    if (!input.trim()) {
      setInputError(t("terminalInputRequired"));
      return;
    }
    if (input.length > 4096) {
      setInputError(t("terminalInputTooLong"));
      return;
    }
    setInputError("");
    setActionError("");
    const data = `${input}\n`;
    setSending(true);
    try {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "input", data }));
      } else if (typeof api.terminalInput === "function") {
        await api.terminalInput(selectedId, data);
      } else {
        throw new Error(t("terminalStreamError"));
      }
      setInput("");
    } catch (error) {
      setActionError((error as Error).message || t("errorOccurred"));
    } finally {
      setSending(false);
    }
  };

  const closeTerminal = async (id: string) => {
    if (closingId || typeof api.deleteTerminal !== "function") return;
    setClosingId(id);
    setActionError("");
    try {
      await api.deleteTerminal(id);
      if (selectedRef.current === id) {
        closeSocket();
        selectedRef.current = null;
        setSelectedId(null);
        setTerminal(null);
        setOutput("");
        setStreamState("idle");
      }
      notify(t("terminalClosedToast"));
      await loadTree();
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setActionError(message);
      notify(message, true);
    } finally {
      setClosingId(null);
    }
  };

  const openCreate = () => {
    const first = devices[0] || null;
    setDevice(first?.id || "local");
    setFolder(first?.folders[0]?.path || "");
    setCommand("");
    setTitle("");
    setCreateError("");
    setCreateFieldError("");
    setCreateOpen(true);
  };

  const submitCreate = async (event?: FormEvent) => {
    event?.preventDefault();
    if (creating) return;
    const deviceId = device.trim() || "local";
    if (!devices.some((item) => item.id === deviceId) && devices.length > 0) {
      setCreateFieldError(t("terminalDeviceRequired"));
      return;
    }
    if (command.trim() && /[|&;<>$`(){}]/.test(command)) {
      setCreateFieldError(t("terminalCommandInvalid"));
      return;
    }
    setCreateFieldError("");
    setCreateError("");
    setCreating(true);
    try {
      if (typeof api.createTerminal !== "function") throw new Error(t("errorOccurred"));
      const res = await api.createTerminal({
        device: deviceId,
        ...(folder.trim() ? { folder: folder.trim() } : {}),
        ...(command.trim() ? { command: command.trim() } : {}),
        ...(title.trim() ? { title: title.trim() } : {}),
      });
      const created = normalizeTerminal(res?.terminal);
      if (!created) throw new Error(t("errorOccurred"));
      setCreateOpen(false);
      notify(t("saved"));
      await loadTree();
      await selectTerminal(created.id);
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setCreateError(message);
      notify(message, true);
    } finally {
      setCreating(false);
    }
  };

  if (!open) return null;

  const terminalStateLabel = terminal?.state === "exited" ? t("terminalStateExited") : terminal?.state === "closed" ? t("terminalStateClosed") : t("threadStateRunning");
  const activeSession = allSessions.find((session) => session.id === selectedId);

  return (
    <section className="terminal-panel" aria-label={t("terminalPanelTitle")}>
      <div className="terminal-panel-head">
        <div className="terminal-panel-title-wrap">
          <TerminalIcon size={17} aria-hidden="true" />
          <h2 className="terminal-panel-title">{t("terminalPanelTitle")}</h2>
          {streamState === "connected" && <span className="badge badge-ok" role="status"><Wifi size={11} aria-hidden="true" /> {t("terminalConnected")}</span>}
          {(streamState === "connecting" || streamState === "reconnecting") && (
            <span className="badge badge-warn" role="status"><Loader2 size={11} className="spin" aria-hidden="true" /> {streamState === "reconnecting" ? t("terminalReconnecting") : t("terminalLoading")}</span>
          )}
        </div>
        <div className="terminal-panel-actions">
          <button type="button" className="btn btn-sm" onClick={() => { void loadTree(); }} disabled={treeLoading} aria-label={t("refresh")} title={t("refresh")}>
            {treeLoading ? <Spinner /> : <RefreshCw size={14} aria-hidden="true" />}
          </button>
          <button type="button" className="btn btn-sm btn-primary" onClick={openCreate}>
            <Plus size={14} aria-hidden="true" /> {t("terminalNewTitle")}
          </button>
          <button type="button" className="btn btn-sm btn-icon terminal-close-btn" onClick={onClose} aria-label={t("close")} title={t("close")}>
            <X size={15} aria-hidden="true" />
          </button>
        </div>
      </div>

      {treeError && (
        <div className="terminal-panel-error">
          <ErrorState message={treeError} onRetry={() => { void loadTree(); }} />
        </div>
      )}
      {actionError && (
        <div className="inline-alert error terminal-inline-error" role="alert">
          <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span dir="auto">{actionError}</span></div>
        </div>
      )}

      <div className="terminal-panel-body">
        <aside className="terminal-tree-pane" aria-label={t("terminalTreeLabel")}>
          <p className="terminal-limit-note">{t("terminalLimitNote")}</p>
          {treeLoading && devices.length === 0 ? (
            <p className="terminal-loading" role="status"><Spinner /> {t("terminalLoading")}</p>
          ) : devices.length === 0 ? (
            <p className="details-empty">{t("terminalEmpty")}</p>
          ) : (
            <ul className="terminal-tree" role="tree" aria-label={t("terminalTreeLabel")}>
              {devices.map((dev) => {
                const devOpen = expanded[dev.id] !== false;
                return (
                  <li key={dev.id} role="treeitem" aria-expanded={devOpen} className="terminal-device">
                    <button type="button" className="terminal-node terminal-device-btn" onClick={() => setExpanded((prev) => ({ ...prev, [dev.id]: !devOpen }))}>
                      {devOpen ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />}
                      {dev.kind === "ssh" ? <Wifi size={14} aria-hidden="true" /> : <Monitor size={14} aria-hidden="true" />}
                      <span dir="auto">{dev.name}</span>
                      <span className="badge">{dev.kind}</span>
                    </button>
                    {devOpen && (
                      <ul role="group" className="terminal-folders">
                        {(dev.folders || []).map((folderItem) => (
                          <li key={`${dev.id}-${folderItem.path}`} role="treeitem" aria-expanded="true" className="terminal-folder">
                            <div className="terminal-node terminal-folder-row">
                              <Folder size={13} aria-hidden="true" />
                              <span className="mono" dir="ltr">{folderItem.path}</span>
                              <span className="badge">{folderItem.sessions.length}</span>
                            </div>
                            {folderItem.sessions.length > 0 && (
                              <ul role="group" className="terminal-sessions">
                                {folderItem.sessions.map((session) => (
                                  <li key={session.id} role="treeitem" aria-selected={selectedId === session.id}>
                                    <div className={`terminal-session-row ${selectedId === session.id ? "active" : ""}`.trim()}>
                                      <button type="button" className="terminal-session-btn" onClick={() => { void selectTerminal(session.id); }}>
                                        <TerminalIcon size={13} aria-hidden="true" />
                                        <span dir="auto">{session.title}</span>
                                        <span className={`badge ${session.state === "running" ? "badge-ok" : ""}`}>{session.state === "running" ? t("threadStateRunning") : t("terminalStateExited")}</span>
                                      </button>
                                      <button
                                        type="button"
                                        className="btn btn-ghost btn-icon btn-xs"
                                        onClick={() => { void closeTerminal(session.id); }}
                                        disabled={closingId === session.id}
                                        aria-label={`${t("terminalCloseSession")}: ${session.title}`}
                                        title={t("terminalCloseSession")}
                                      >
                                        {closingId === session.id ? <Spinner /> : <Trash2 size={12} aria-hidden="true" />}
                                      </button>
                                    </div>
                                  </li>
                                ))}
                              </ul>
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </aside>

        <div className="terminal-main-pane">
          {!selectedId ? (
            <div className="terminal-empty"><TerminalIcon size={22} aria-hidden="true" /><span>{t("terminalSelect")}</span></div>
          ) : (
            <>
              <div className="terminal-session-meta">
                <strong dir="auto">{terminal?.title || activeSession?.title || selectedId}</strong>
                {terminal && (
                  <>
                    <span className={`badge ${terminal.state === "running" ? "badge-ok" : ""}`}>{terminalStateLabel}</span>
                    <span className="badge mono" dir="ltr">{terminal.mode === "pty" ? t("terminalModePty") : t("terminalModePipes")}</span>
                  </>
                )}
                <div style={{ flex: 1 }} />
                <button type="button" className="btn btn-sm" onClick={() => { void refreshOutput(); }} disabled={!selectedId} aria-label={t("refresh")} title={t("refresh")}>
                  <RefreshCw size={13} aria-hidden="true" />
                </button>
              </div>
              {streamError && (
                <div className="inline-alert warn terminal-inline-error" role="alert">
                  <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow"><span dir="auto">{streamError}</span></div>
                </div>
              )}
              {outputError && (
                <div className="inline-alert error terminal-inline-error" role="alert">
                  <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow"><span dir="auto">{outputError}</span></div>
                </div>
              )}
              <pre ref={outputRef} className="terminal-output" dir="ltr" aria-label={t("terminalOutputLabel")} tabIndex={0}>
                {output || "—"}
              </pre>
              <form className="terminal-input-row" noValidate onSubmit={(event) => { void sendInput(event); }}>
                <label className="sr-only" htmlFor={`${uid}-terminal-input`}>{t("terminalInputLabel")}</label>
                <input
                  id={`${uid}-terminal-input`}
                  className="input mono"
                  dir="ltr"
                  autoComplete="off"
                  spellCheck={false}
                  value={input}
                  maxLength={4096}
                  disabled={sending}
                  placeholder={t("terminalInputPlaceholder")}
                  aria-invalid={Boolean(inputError)}
                  onChange={(event) => { setInput(event.target.value); if (inputError) setInputError(""); }}
                />
                <button type="submit" className="btn btn-primary btn-sm" disabled={sending}>
                  {sending ? <Spinner /> : <Send size={14} aria-hidden="true" />} {t("terminalInputSend")}
                </button>
              </form>
              {inputError && <div className="field-error" role="alert">{inputError}</div>}
              {terminal?.created_at ? <p className="terminal-created">{formatPreviewTime(terminal.created_at, lang)}</p> : null}
            </>
          )}
        </div>
      </div>

      <Modal open={createOpen} title={t("terminalNewTitle")} onClose={() => { if (!creating) { setCreateOpen(false); setCreateError(""); } }} maxWidth={520}>
        <form className="access-form" noValidate onSubmit={(event) => { void submitCreate(event); }}>
          <div className="ch-config-grid">
            <div className="field">
              <label className="label" htmlFor={`${uid}-term-device`}>{t("terminalDeviceLabel")}</label>
              <select
                id={`${uid}-term-device`}
                className="select"
                value={selectedDevice?.id || device}
                disabled={creating}
                onChange={(event) => {
                  const nextId = event.target.value;
                  setDevice(nextId);
                  const next = devices.find((item) => item.id === nextId);
                  setFolder(next?.folders[0]?.path || "");
                }}
              >
                {devices.length === 0 && <option value="local">local</option>}
                {devices.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-term-folder`}>{t("terminalFolderLabel")}</label>
              <input
                id={`${uid}-term-folder`}
                className="input mono"
                dir="ltr"
                value={folder}
                disabled={creating}
                placeholder={devices.find((item) => item.id === (selectedDevice?.id || device))?.folders[0]?.path || ""}
                onChange={(event) => setFolder(event.target.value)}
              />
            </div>
          </div>
          <p className="field-hint">{t("terminalFolderHint")}</p>
          <div className="ch-config-grid">
            <div className="field">
              <label className="label" htmlFor={`${uid}-term-command`}>{t("terminalCommandLabel")}</label>
              <input
                id={`${uid}-term-command`}
                className="input mono"
                dir="ltr"
                value={command}
                disabled={creating}
                onChange={(event) => { setCommand(event.target.value); if (createFieldError) setCreateFieldError(""); }}
              />
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-term-title`}>{t("terminalTitleLabel")}</label>
              <input
                id={`${uid}-term-title`}
                className="input"
                dir="auto"
                value={title}
                disabled={creating}
                onChange={(event) => setTitle(event.target.value)}
              />
            </div>
          </div>
          <p className="field-hint">{t("terminalCommandHint")}</p>
          {createFieldError && <div className="field-error" role="alert">{createFieldError}</div>}
          {createError && (
            <div className="inline-alert error" role="alert">
              <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow"><span dir="auto">{createError}</span></div>
            </div>
          )}
          <div className="import-actions">
            <button type="button" className="btn" onClick={() => setCreateOpen(false)} disabled={creating}>{t("cancel")}</button>
            <button type="submit" className="btn btn-primary" disabled={creating}>
              {creating ? <Spinner /> : <Plus size={15} aria-hidden="true" />}
              {creating ? t("terminalCreating") : t("terminalCreate")}
            </button>
          </div>
        </form>
      </Modal>
    </section>
  );
}
