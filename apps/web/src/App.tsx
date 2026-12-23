import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Bot, Menu, MessagesSquare, PanelLeftClose, PanelLeftOpen, RefreshCw, Search, Sparkles, X } from "lucide-react";
import { api, wsUrl } from "./api";
import { useI18n, type Lang } from "./i18n";
import type {
  ApprovalRequest, ModelsResponse, SessionInfo, Settings, SystemInfo, UIMessage,
} from "./types";
import Sidebar, { type View } from "./components/Sidebar";
import ChatView, { type LiveState } from "./components/ChatView";
import { Modal } from "./components/ui";
import { toUIMessages } from "./lib/convert";
import {
  loadChatStore, newQueuedPrompt, removeSessionData, saveDraft, saveQueue, scopeKey, setPinnedSession,
  NEW_SCOPE, type QueuedPrompt,
} from "./lib/chatStore";
import TasksPanel from "./panels/TasksPanel";
import SkillsPanel from "./panels/SkillsPanel";
import ConnectionsPanel from "./panels/ConnectionsPanel";
import MemoryPanel from "./panels/MemoryPanel";
import ModelsPanel from "./panels/ModelsPanel";
import ToolsPanel from "./panels/ToolsPanel";
import SettingsPanel from "./panels/SettingsPanel";

const EMPTY_LIVE: LiveState = { sessionId: null, content: "", tools: [], error: "", status: "idle", usage: null };
const MOBILE_QUERY = "(max-width: 860px)";

function readCollapsed(): boolean {
  try { return localStorage.getItem("kai_sidebar_collapsed") === "1"; } catch { return false; }
}

export default function App() {
  const { t, lang, setLang } = useI18n();
  const [view, setView] = useState<View>("chat");
  const [connected, setConnected] = useState<boolean | null>(null);
  const [wsReady, setWsReady] = useState(false);
  const [sessions, setSessions] = useState<SessionInfo[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<UIMessage[]>([]);
  const [live, setLive] = useState<LiveState>(EMPTY_LIVE);
  const [running, setRunning] = useState(false);
  const [approvals, setApprovals] = useState<ApprovalRequest[]>([]);
  const [agentMode, setAgentMode] = useState(true);
  const [modelsData, setModelsData] = useState<ModelsResponse | null>(null);
  const [selectedModel, setSelectedModel] = useState("");
  const [settings, setSettings] = useState<Settings | null>(null);
  const [system, setSystem] = useState<SystemInfo | null>(null);
  const [workspace, setWorkspace] = useState("");
  const [dataDir, setDataDir] = useState("");
  const [toast, setToast] = useState<{ msg: string; err: boolean } | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState<boolean>(() => (typeof window !== "undefined" ? window.innerWidth > 860 : true));
  const [isMobile, setIsMobile] = useState<boolean>(() => (typeof window !== "undefined" && typeof window.matchMedia === "function" ? window.matchMedia(MOBILE_QUERY).matches : false));
  const [collapsed, setCollapsed] = useState<boolean>(readCollapsed);
  const [loadingSession, setLoadingSession] = useState(false);
  const [langBusy, setLangBusy] = useState(false);
  const [historyQuery, setHistoryQuery] = useState("");
  const [renameTarget, setRenameTarget] = useState<SessionInfo | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [renameBusy, setRenameBusy] = useState(false);
  const [renameError, setRenameError] = useState("");
  const [chatStore] = useState(loadChatStore);
  const [drafts, setDrafts] = useState<Record<string, string>>(() => chatStore.drafts);
  const [pinned, setPinned] = useState<string[]>(() => chatStore.pins);
  const [queues, setQueues] = useState<Record<string, QueuedPrompt[]>>(() => chatStore.queues);
  const [queuePaused, setQueuePaused] = useState(false);
  const scope = scopeKey(sessionId);
  const currentQueue = queues[scope] || [];

  const wsRef = useRef<WebSocket | null>(null);
  const sessionRef = useRef<string | null>(null);
  const runningRef = useRef(false);
  const lastUserTextRef = useRef("");
  const liveRef = useRef<LiveState>(EMPTY_LIVE);
  const toastTimer = useRef<number | undefined>(undefined);
  const queuesRef = useRef(queues);
  const pinnedRef = useRef(pinned);
  sessionRef.current = sessionId;
  runningRef.current = running;
  liveRef.current = live;
  queuesRef.current = queues;
  pinnedRef.current = pinned;

  /** تحديث طابور محادثة واحدة ومزامنته مع التخزين المحلي (دون فقدان طوابير المحادثات الأخرى). */
  const updateScopeQueue = useCallback((forScope: string, updater: (list: QueuedPrompt[]) => QueuedPrompt[]) => {
    const nextList = updater(queuesRef.current[forScope] || []);
    const nextAll = { ...queuesRef.current };
    if (nextList.length === 0) delete nextAll[forScope]; else nextAll[forScope] = nextList;
    queuesRef.current = nextAll;
    saveQueue(forScope, nextList);
    setQueues(nextAll);
  }, []);

  const updateDraft = useCallback((value: string) => {
    const s = sessionRef.current ? scopeKey(sessionRef.current) : NEW_SCOPE;
    saveDraft(s, value);
    setDrafts((prev) => {
      const next = { ...prev };
      if (!value) delete next[s]; else next[s] = value;
      return next;
    });
  }, []);

  const enqueueMessage = useCallback((text: string) => {
    const value = text.trim();
    if (!value) return;
    const s = sessionRef.current ? scopeKey(sessionRef.current) : NEW_SCOPE;
    updateScopeQueue(s, (list) => [...list, newQueuedPrompt(value)]);
    setQueuePaused(false);
  }, [updateScopeQueue]);

  const removeQueued = useCallback((id: string) => {
    const s = sessionRef.current ? scopeKey(sessionRef.current) : NEW_SCOPE;
    updateScopeQueue(s, (list) => list.filter((q) => q.id !== id));
  }, [updateScopeQueue]);

  const resumeQueue = useCallback(() => {
    setQueuePaused(false);
    setLive((prev) => (prev.status === "error" && !runningRef.current ? { ...EMPTY_LIVE, sessionId: prev.sessionId } : prev));
  }, []);

  const togglePin = useCallback((id: string) => {
    const nextPinned = !pinnedRef.current.includes(id);
    const next = setPinnedSession(id, nextPinned);
    pinnedRef.current = next;
    setPinned(next);
  }, []);

  const dismissToast = useCallback(() => {
    window.clearTimeout(toastTimer.current);
    setToast(null);
  }, []);

  const notify = useCallback((msg: string, isError = false) => {
    setToast({ msg, err: isError });
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), isError ? 5000 : 3200);
  }, []);

  useEffect(() => () => window.clearTimeout(toastTimer.current), []);

  // تتبع حجم النافذة لسلوك الشريط الجانبي
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia(MOBILE_QUERY);
    const onChange = (e: MediaQueryListEvent) => {
      setIsMobile(e.matches);
      if (!e.matches) setSidebarOpen(true);
    };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  const refreshSystem = useCallback(async () => {
    try { setSystem(await api.system()); } catch { /* keep last known */ }
  }, []);

  const refreshSessions = useCallback(async () => {
    try { const d = await api.sessions(); setSessions(d.sessions); } catch { /* keep last known */ }
  }, []);

  const refreshModels = useCallback(async () => {
    try { setModelsData(await api.models()); } catch { /* keep last known */ }
  }, []);

  const bootstrap = useCallback(async () => {
    setConnected(null);
    try {
      await api.health();
    } catch {
      setConnected(false);
      return;
    }
    try {
      const [sys, sess, st, md] = await Promise.all([api.system(), api.sessions(), api.settings(), api.models()]);
      setSystem(sys); setSessions(sess.sessions); setSettings(st.settings); setWorkspace(st.workspace);
      setDataDir(st.data_dir); setModelsData(md);
      if (st.settings.language === "ar" || st.settings.language === "en") setLang(st.settings.language as Lang);
      if (st.settings.theme) document.documentElement.dataset.theme = st.settings.theme;
      setConnected(true);
    } catch (e) {
      notify((e as Error).message, true);
      setConnected(false);
    }
  }, [notify, setLang]);

  useEffect(() => { bootstrap(); }, [bootstrap]);

  // keep theme in sync
  useEffect(() => {
    if (settings?.theme) document.documentElement.dataset.theme = settings.theme;
  }, [settings?.theme]);

  const loadSessionMessages = useCallback(async (sid: string) => {
    setLoadingSession(true);
    try {
      const data = await api.getSession(sid);
      if (sessionRef.current === sid) setMessages(toUIMessages(data.messages));
    } catch (e) {
      if (sessionRef.current === sid) notify((e as Error).message, true);
    } finally {
      if (sessionRef.current === sid) setLoadingSession(false);
    }
  }, [notify]);

  // chat websocket with auto-reconnect
  useEffect(() => {
    if (connected !== true) return;
    let unmounted = false;
    let retry: number | undefined;

    const connect = () => {
      if (unmounted) return;
      let ws: WebSocket;
      try { ws = new WebSocket(wsUrl("/ws/chat")); } catch { retry = window.setTimeout(connect, 2000); return; }
      wsRef.current = ws;
      ws.onopen = () => setWsReady(true);
      ws.onclose = () => {
        setWsReady(false);
        if (wsRef.current === ws) wsRef.current = null;
        if (!unmounted) retry = window.setTimeout(connect, 1800);
      };
      ws.onerror = () => { /* onclose handles retry */ };
      ws.onmessage = (event) => {
        let ev: Record<string, unknown>;
        try { ev = JSON.parse(event.data); } catch { return; }
        const type = ev.type as string;
        if (type === "start") {
          const sid = String(ev.session_id || "");
          if (sid) {
            sessionRef.current = sid;
            setSessionId((cur) => cur ?? sid);
          }
          setLive({ ...EMPTY_LIVE, sessionId: sid || null, status: "thinking" });
        } else if (type === "status") {
          setLive((prev) => ({ ...prev, status: "thinking" }));
        } else if (type === "token") {
          const text = String(ev.text || "");
          setLive((prev) => ({ ...prev, content: prev.content + text }));
        } else if (type === "tool_call") {
          setLive((prev) => ({
            ...prev,
            status: "tool",
            tools: [...prev.tools, {
              id: String(ev.id || ""), name: String(ev.name || ""),
              arguments: (ev.arguments as Record<string, unknown>) || {}, status: "running",
            }],
          }));
        } else if (type === "tool_result") {
          setLive((prev) => ({
            ...prev,
            tools: prev.tools.map((tool) => tool.id === ev.id ? {
              ...tool,
              status: ev.ok ? "ok" : ((ev.metadata as { denied?: boolean } | undefined)?.denied ? "denied" : "error"),
              output: String(ev.output || ""),
              error: String(ev.error || ""),
            } : tool),
          }));
        } else if (type === "approval_required") {
          setApprovals((prev) => [...prev.filter((a) => a.id !== ev.id), {
            id: String(ev.id), tool: String(ev.tool), arguments: (ev.arguments as Record<string, unknown>) || {},
            level: String(ev.level || ""), summary: String(ev.summary || ""),
          }]);
        } else if (type === "approval_resolved") {
          setApprovals((prev) => prev.filter((a) => a.id !== ev.id));
        } else if (type === "usage") {
          setLive((prev) => ({ ...prev, usage: ev.usage as LiveState["usage"] }));
        } else if (type === "error") {
          setLive((prev) => ({ ...prev, status: "error", error: `${ev.code ? `[${ev.code}] ` : ""}${ev.message || t("errorOccurred")}` }));
        } else if (type === "cancelled") {
          setLive((prev) => ({ ...prev, status: "error", error: t("interrupted") }));
        } else if (type === "done") {
          const sid = String(ev.session_id || sessionRef.current || "");
          const snapshot = liveRef.current;
          const finalContent = String(ev.content || snapshot.content || "");
          const finishedUsage = (ev.usage as LiveState["usage"]) || snapshot.usage;
          setRunning(false);
          setApprovals([]);
          if (sid) {
            api.getSession(sid).then((data) => {
              if (sessionRef.current === sid) setMessages(toUIMessages(data.messages));
            }).catch(() => {
              // engine unreachable: keep what we streamed
              if (finalContent) {
                setMessages((prev) => [...prev, { id: `live-${Date.now()}`, role: "assistant", content: finalContent, usage: finishedUsage || undefined }]);
              }
            });
          }
          setLive({ ...EMPTY_LIVE, sessionId: sid || null, usage: finishedUsage });
          refreshSessions();
          refreshSystem();
        }
      };
    };
    connect();
    return () => {
      unmounted = true;
      window.clearTimeout(retry);
      if (wsRef.current) { try { wsRef.current.close(); } catch { /* ignore */ } }
      wsRef.current = null;
      setWsReady(false);
    };
  }, [connected, refreshSessions, refreshSystem, t]);

  const openSession = useCallback(async (id: string) => {
    if (runningRef.current) { notify(t("running"), true); return; }
    setView("chat"); setSessionId(id); sessionRef.current = id; setLive(EMPTY_LIVE); setApprovals([]);
    setMessages([]); setQueuePaused(false);
    if (isMobile) setSidebarOpen(false);
    await loadSessionMessages(id);
  }, [isMobile, loadSessionMessages, notify, t]);

  const newChat = useCallback(() => {
    if (runningRef.current && wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "cancel" }));
    }
    setRunning(false);
    setSessionId(null); sessionRef.current = null;
    setMessages([]); setLive(EMPTY_LIVE); setApprovals([]); setLoadingSession(false);
    setQueuePaused(false);
    setView("chat");
    if (isMobile) setSidebarOpen(false);
  }, [isMobile]);

  const sendMessage = useCallback((raw: string): boolean => {
    const text = raw.trim();
    if (!text) return false;
    if (runningRef.current) return false;
    const openWs = wsRef.current;
    if (!openWs || openWs.readyState !== WebSocket.OPEN) {
      notify(t("notConnected"), true);
      return false;
    }
    setView("chat");
    setRunning(true);
    runningRef.current = true;
    lastUserTextRef.current = text;
    setApprovals([]);
    const starting: LiveState = { ...EMPTY_LIVE, status: "thinking" };
    setLive(starting);
    liveRef.current = starting;
    setMessages((prev) => [...prev, { id: `u-live-${Date.now()}`, role: "user", content: text }]);

    void (async () => {
      let sid = sessionRef.current;
      if (!sid) {
        try {
          const created = await api.createSession(text.replace(/\s+/g, " ").slice(0, 40));
          sid = created.session.id;
          setSessionId(sid);
          sessionRef.current = sid;
          refreshSessions();
        } catch (e) {
          setRunning(false); runningRef.current = false;
          setLive({ ...EMPTY_LIVE, status: "error", error: (e as Error).message });
          return;
        }
      }
      const ws = wsRef.current;
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        setRunning(false); runningRef.current = false;
        setLive({ ...EMPTY_LIVE, status: "error", error: t("notConnected") });
        return;
      }
      ws.send(JSON.stringify({
        type: "user_message", session_id: sid, text, agent_mode: agentMode,
        model: selectedModel || null,
      }));
      if (isMobile) setSidebarOpen(false);
    })();
    return true;
  }, [agentMode, isMobile, notify, refreshSessions, selectedModel, t]);

  // إرسال تلقائي لأول رسالة في الطابور بعد انتهاء الدور الحالي (يتوقف عند الإيقاف أو الخطأ)
  useEffect(() => {
    if (running || connected !== true || !wsReady || loadingSession || queuePaused) return;
    if (live.status === "error" || live.status === "thinking" || live.status === "tool") return;
    const list = queues[scope] || [];
    if (list.length === 0) return;
    const next = list[0];
    updateScopeQueue(scope, (cur) => cur.filter((q) => q.id !== next.id));
    const accepted = sendMessage(next.text);
    if (!accepted) {
      updateScopeQueue(scope, (cur) => [next, ...cur.filter((q) => q.id !== next.id)]);
    }
  }, [connected, live.status, loadingSession, queuePaused, queues, running, scope, sendMessage, updateScopeQueue, wsReady]);

  const sendQueuedNow = useCallback((id: string) => {
    const s = sessionRef.current ? scopeKey(sessionRef.current) : NEW_SCOPE;
    const item = (queuesRef.current[s] || []).find((q) => q.id === id);
    if (!item) return;
    if (runningRef.current) { notify(t("running"), true); return; }
    updateScopeQueue(s, (list) => list.filter((q) => q.id !== id));
    if (liveRef.current.status === "error") setLive({ ...EMPTY_LIVE, sessionId: sessionRef.current });
    const accepted = sendMessage(item.text);
    if (!accepted) updateScopeQueue(s, (list) => [item, ...list]);
  }, [notify, sendMessage, t, updateScopeQueue]);

  const stopRun = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "cancel" }));
    }
    // الإيقاف يجمّد الطابور حتى يستأنف المستخدم، ولا يرسل ما بعده تلقائياً
    setQueuePaused(true);
  }, []);

  const retry = useCallback(() => {
    if (lastUserTextRef.current) sendMessage(lastUserTextRef.current);
  }, [sendMessage]);

  const answerApproval = useCallback((id: string, approved: boolean) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "approval_response", id, approved }));
    }
    setApprovals((prev) => prev.filter((a) => a.id !== id));
  }, []);

  const attach = useCallback(async (file: File): Promise<string> => {
    try {
      const res = await api.upload(file);
      notify(`${t("fileAttached")}: ${res.name}`);
      return `[${t("attached")}: ${res.relative_path}]`;
    } catch (e) {
      notify((e as Error).message, true);
      return "";
    }
  }, [notify, t]);

  const removeSession = useCallback(async (id: string) => {
    if (!window.confirm(t("deleteSessionConfirm"))) return;
    try {
      await api.deleteSession(id);
      const cleaned = removeSessionData(id);
      setDrafts(cleaned.drafts);
      setPinned(cleaned.pins);
      pinnedRef.current = cleaned.pins;
      setQueues(cleaned.queues);
      queuesRef.current = cleaned.queues;
      if (id === sessionRef.current) newChat();
      await refreshSessions();
      refreshSystem();
      notify(t("saved"));
    } catch (e) { notify((e as Error).message, true); }
  }, [newChat, notify, refreshSessions, refreshSystem, t]);

  const applySettings = useCallback((s: Settings) => {
    setSettings(s);
    if (s.language === "ar" || s.language === "en") setLang(s.language as Lang);
    document.documentElement.dataset.theme = s.theme;
  }, [setLang]);

  const toggleAgent = useCallback(() => setAgentMode((v) => !v), []);

  const toggleSidebar = useCallback(() => {
    if (isMobile) {
      setSidebarOpen((v) => !v);
    } else {
      setCollapsed((v) => {
        const next = !v;
        try { localStorage.setItem("kai_sidebar_collapsed", next ? "1" : "0"); } catch { /* ignore */ }
        return next;
      });
    }
  }, [isMobile]);

  const toggleTheme = useCallback(async () => {
    const prev = settings;
    const nextTheme = prev?.theme === "light" ? "dark" : "light";
    setSettings({ ...(prev || {}), theme: nextTheme } as Settings);
    document.documentElement.dataset.theme = nextTheme;
    try {
      const res = await api.updateSettings({ theme: nextTheme });
      if (res?.settings) setSettings(res.settings);
    } catch (e) {
      if (prev) setSettings(prev);
      document.documentElement.dataset.theme = prev?.theme || "dark";
      notify((e as Error).message, true);
    }
  }, [notify, settings]);

  const switchLanguage = useCallback(async () => {
    if (langBusy) return;
    const prevLang = lang;
    const next: Lang = lang === "ar" ? "en" : "ar";
    const prevSettings = settings;
    setLangBusy(true);
    setLang(next);
    if (settings) setSettings({ ...settings, language: next });
    try {
      const res = await api.updateSettings({ language: next });
      if (res?.settings) setSettings(res.settings);
    } catch (e) {
      setLang(prevLang);
      if (prevSettings) setSettings(prevSettings);
      notify((e as Error).message, true);
    } finally {
      setLangBusy(false);
    }
  }, [lang, langBusy, notify, setLang, settings]);

  const changeModel = useCallback((val: string) => {
    if (!val) return;
    const sep = val.indexOf(":");
    if (sep < 0) return;
    const provider = val.slice(0, sep);
    const model = val.slice(sep + 1);
    const prev = selectedModel;
    setSelectedModel(val);
    api.setActiveModel(provider, model)
      .then(() => { refreshModels(); refreshSystem(); })
      .catch((err) => { setSelectedModel(prev); notify((err as Error).message, true); });
  }, [notify, refreshModels, refreshSystem, selectedModel]);

  // اختصارات لوحة المفاتيح
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.defaultPrevented) return;
      const mod = e.ctrlKey || e.metaKey;
      if (mod && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "n") {
        e.preventDefault();
        newChat();
      } else if (mod && e.key === ",") {
        e.preventDefault();
        if (!runningRef.current) { setView("settings"); refreshSystem(); }
      } else if (mod && e.key.toLowerCase() === "b") {
        e.preventDefault();
        toggleSidebar();
      } else if (e.key === "Escape" && runningRef.current && !document.querySelector("[role='dialog']")) {
        stopRun();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [newChat, refreshSystem, stopRun, toggleSidebar]);

  const submitRename = async () => {
    if (!renameTarget) return;
    const next = renameValue.trim();
    if (!next) { setRenameError(t("renameHint")); return; }
    setRenameBusy(true);
    setRenameError("");
    try {
      await api.renameSession(renameTarget.id, next);
      setRenameTarget(null);
      await refreshSessions();
      notify(t("saved"));
    } catch (e) {
      setRenameError((e as Error).message);
    } finally {
      setRenameBusy(false);
    }
  };

  const activeModelKey = selectedModel || (modelsData?.active?.model ? `${modelsData.active.provider}:${modelsData.active.model}` : "");
  const groupedModels = (modelsData?.models || []).reduce<Record<string, NonNullable<typeof modelsData>["models"]>>((acc, m) => {
    (acc[m.provider] ||= []).push(m);
    return acc;
  }, {});

  const title = view === "chat" ? (sessions.find((s) => s.id === sessionId)?.title || t("newChat"))
    : t(view === "history" ? "chatHistory" : view);
  const statusText = running ? t("thinking") : connected === true && !wsReady ? t("connecting") : live.status === "error" ? t("errorOccurred") : t("ready");

  const filteredSessions = useMemo(() => {
    const q = historyQuery.trim().toLowerCase();
    if (!q) return sessions;
    return sessions.filter((s) => s.title.toLowerCase().includes(q));
  }, [historyQuery, sessions]);

  const dateLabel = (ts: number) => {
    try {
      return new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : "en", { dateStyle: "medium", timeStyle: "short" }).format(new Date(ts * 1000));
    } catch { return new Date(ts * 1000).toLocaleString(); }
  };

  if (connected === false) {
    return (
      <div className="app-shell" style={{ alignItems: "center", justifyContent: "center", padding: "1rem" }}>
        <div className="card" style={{ maxWidth: 420, textAlign: "center", display: "grid", gap: "0.7rem", justifyItems: "center" }}>
          <AlertTriangle size={34} color="var(--warn)" aria-hidden="true" />
          <strong style={{ fontSize: "1.05rem" }}>{t("notConnected")}</strong>
          <p style={{ color: "var(--text-muted)", fontSize: "0.85rem", margin: 0 }}>{API_HINT}</p>
          <button type="button" className="btn btn-primary" onClick={bootstrap}><RefreshCw size={15} aria-hidden="true" /> {t("reload")}</button>
        </div>
      </div>
    );
  }

  return (
    <div className="app-shell">
      {isMobile && sidebarOpen && (
        <button type="button" className="sidebar-backdrop" aria-label={t("close")} onClick={() => setSidebarOpen(false)} />
      )}
      <Sidebar
        open={isMobile ? sidebarOpen : true}
        collapsed={!isMobile && collapsed}
        view={view}
        sessions={sessions}
        currentSessionId={sessionId}
        agentMode={agentMode}
        theme={(settings?.theme as "dark" | "light") || "dark"}
        pinned={pinned}
        onTogglePin={togglePin}
        onView={(v) => {
          if (runningRef.current && v !== "chat") { notify(t("running"), true); return; }
          setView(v);
          if (isMobile) setSidebarOpen(false);
          refreshSystem();
        }}
        onNewChat={newChat}
        onOpenSession={openSession}
        onDeleteSession={removeSession}
        onToggleAgent={toggleAgent}
        onToggleTheme={toggleTheme}
        onCloseMobile={isMobile ? () => setSidebarOpen(false) : undefined}
        version={system?.kai_version || "0.1.0"}
      />

      <main style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", height: "100%" }}>
        <header className="topbar">
          <button
            type="button"
            className="btn btn-ghost btn-icon mobile-bar"
            onClick={() => setSidebarOpen((v) => !v)}
            aria-label={t("pages")}
            aria-expanded={sidebarOpen}
          >
            <Menu size={19} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-icon desktop-bar"
            onClick={toggleSidebar}
            aria-label={collapsed ? t("expandSidebar") : t("collapseSidebar")}
            title={collapsed ? t("expandSidebar") : t("collapseSidebar")}
            aria-expanded={!collapsed}
          >
            {collapsed ? <PanelLeftOpen size={18} aria-hidden="true" /> : <PanelLeftClose size={18} aria-hidden="true" />}
          </button>
          <div style={{ display: "flex", alignItems: "center", gap: "0.55rem", minWidth: 0 }}>
            <span className="topbar-title" title={title}>{title}</span>
            <span className={`badge agent-badge-top ${agentMode ? "badge-accent" : ""}`}>
              {agentMode ? <Sparkles size={11} aria-hidden="true" /> : <Bot size={11} aria-hidden="true" />} {agentMode ? t("agentMode") : t("agentOff")}
            </span>
          </div>
          <div style={{ flex: 1 }} />
          <div className="model-pill" title={t("topBarModel")}>
            <span className={`status-dot ${activeModelKey ? "ok" : "err"}`} aria-hidden="true" />
            <select
              aria-label={t("selectModel")}
              value={activeModelKey}
              disabled={!modelsData || modelsData.models.length === 0}
              onChange={(e) => changeModel(e.target.value)}
            >
              {!activeModelKey && <option value="">{modelsData?.models.length ? t("selectModel") : t("noModels")}</option>}
              {Object.entries(groupedModels).map(([provider, models]) => (
                <optgroup key={provider} label={provider}>
                  {models.map((m) => <option key={m.key} value={`${m.provider}:${m.id}`}>{m.id}{m.local ? " · local" : ""}</option>)}
                </optgroup>
              ))}
            </select>
          </div>
          <div
            role="status"
            aria-live="polite"
            style={{ display: "flex", alignItems: "center", gap: "0.4rem", flexShrink: 0 }}
            title={wsReady ? t("connectedTo") : t("connecting")}
          >
            <span className={`status-dot ${running ? "busy" : wsReady ? "ok" : "err"}`} aria-hidden="true" />
            <span className="status-label">{statusText}</span>
          </div>
          <div className="topbar-divider" aria-hidden="true" />
          <button
            type="button"
            className="btn btn-ghost lang-btn"
            onClick={switchLanguage}
            disabled={langBusy}
            aria-label={t("language")}
            title={t("language")}
          >
            {lang === "ar" ? "EN" : "ع"}
          </button>
        </header>

        {connected === true && !wsReady && (
          <div className="connection-banner" role="status">{t("reconnecting")}</div>
        )}

        {view === "chat" && (
          <ChatView
            messages={messages} live={live} connected={connected === true && wsReady} running={running}
            approvals={approvals} agentMode={agentMode} statusText={statusText} loading={loadingSession}
            onSend={sendMessage} onStop={stopRun} onRetry={retry} onApproval={answerApproval}
            onAttach={attach} onSuggestion={(txt) => { sendMessage(txt); }} onToggleAgent={toggleAgent}
            draft={drafts[scope] ?? ""} scopeKey={scope} onDraftChange={updateDraft}
            queue={currentQueue} queuePaused={queuePaused}
            onEnqueue={enqueueMessage} onRemoveQueued={removeQueued}
            onSendQueued={sendQueuedNow} onResumeQueue={resumeQueue}
          />
        )}
        {view === "history" && (
          <div className="panel-scroll">
            <div className="panel-inner">
              <div className="panel-head">
                <div className="panel-titles">
                  <h1 className="panel-title">{t("chatHistory")}</h1>
                  <p className="panel-sub">{sessions.length} {t("sessionsCount")}</p>
                </div>
              </div>
              <div style={{ position: "relative", marginBottom: "1rem", maxWidth: 420 }}>
                <input
                  className="input"
                  style={{ paddingInlineStart: "2.1rem" }}
                  placeholder={t("searchSessions")}
                  aria-label={t("searchSessions")}
                  value={historyQuery}
                  onChange={(e) => setHistoryQuery(e.target.value)}
                />
                <Search size={15} aria-hidden="true" style={{ position: "absolute", insetInlineStart: 10, top: "50%", transform: "translateY(-50%)", color: "var(--text-faint)", pointerEvents: "none" }} />
              </div>
              {sessions.length === 0 ? (
                <div className="empty-state">
                  <MessagesSquare size={28} aria-hidden="true" />
                  <strong>{t("historyEmpty")}</strong>
                </div>
              ) : filteredSessions.length === 0 ? (
                <div className="empty-state">{t("noSessionResults")}</div>
              ) : (
                <div style={{ display: "grid", gap: "0.55rem" }}>
                  {filteredSessions.map((s) => (
                    <div key={s.id} className="card card-interactive" style={{ display: "flex", alignItems: "center", gap: "0.6rem", padding: "0.75rem 0.9rem", flexWrap: "wrap" }}>
                      <button
                        type="button"
                        style={{ flex: 1, minWidth: 160, background: "transparent", border: "none", color: "var(--text)", textAlign: "start", cursor: "pointer", padding: 0 }}
                        onClick={() => openSession(s.id)}
                      >
                        <div style={{ fontWeight: 700, fontSize: "0.92rem" }}>{s.title}</div>
                        <div style={{ fontSize: "0.78rem", color: "var(--text-faint)" }}>{s.message_count ?? 0} · {dateLabel(s.updated_at)}</div>
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => { setRenameTarget(s); setRenameValue(s.title); setRenameError(""); }}
                      >
                        {t("rename")}
                      </button>
                      <button type="button" className="btn btn-sm btn-danger" onClick={() => removeSession(s.id)} aria-label={`${t("delete")}: ${s.title}`}>
                        {t("delete")}
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
        {view === "tasks" && <TasksPanel notify={notify} />}
        {view === "skills" && <SkillsPanel notify={notify} />}
        {view === "connections" && <ConnectionsPanel notify={notify} />}
        {view === "memory" && <MemoryPanel notify={notify} />}
        {view === "models" && <ModelsPanel notify={notify} onChanged={() => { refreshModels(); refreshSystem(); }} />}
        {view === "tools" && <ToolsPanel notify={notify} />}
        {view === "settings" && (
          <SettingsPanel settings={settings} system={system} workspace={workspace} dataDir={dataDir} notify={notify}
            onSaved={(s) => { applySettings(s); refreshSystem(); refreshModels(); }} />
        )}
      </main>

      <Modal
        open={renameTarget !== null}
        title={t("rename")}
        onClose={() => { if (!renameBusy) setRenameTarget(null); }}
        maxWidth={420}
      >
        <form onSubmit={(e) => { e.preventDefault(); if (!renameBusy) submitRename(); }} style={{ display: "grid", gap: "0.7rem" }}>
          <div className="field">
            <label className="label" htmlFor="rename-session">{t("name")}</label>
            <input
              id="rename-session"
              className="input"
              value={renameValue}
              maxLength={120}
              data-autofocus
              aria-invalid={Boolean(renameError)}
              aria-describedby={renameError ? "rename-error" : "rename-hint"}
              onChange={(e) => { setRenameValue(e.target.value); setRenameError(""); }}
            />
            {renameError ? (
              <div id="rename-error" className="field-error" role="alert">{renameError}</div>
            ) : (
              <div id="rename-hint" className="field-hint">{t("renameHint")}</div>
            )}
          </div>
          <div style={{ display: "flex", gap: "0.5rem", justifyContent: "flex-end" }}>
            <button type="button" className="btn" onClick={() => setRenameTarget(null)} disabled={renameBusy}>{t("cancel")}</button>
            <button type="submit" className="btn btn-primary" disabled={renameBusy || !renameValue.trim()}>
              {renameBusy ? t("saving") : t("saveTitle")}
            </button>
          </div>
        </form>
      </Modal>

      {toast && (
        <div className={`toast ${toast.err ? "error" : ""} fade-in`} role={toast.err ? "alert" : "status"} aria-live={toast.err ? "assertive" : "polite"}>
          <span>{toast.msg}</span>
          <button type="button" className="btn btn-ghost btn-icon btn-xs toast-close" onClick={dismissToast} aria-label={t("close")} title={t("close")}>
            <X size={14} aria-hidden="true" />
          </button>
        </div>
      )}
    </div>
  );
}

const API_HINT = "kai serve --port 8765";
