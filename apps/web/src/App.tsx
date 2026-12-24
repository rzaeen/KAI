import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity, AlertTriangle, Archive, ArchiveRestore, BarChart3, Blocks, BookOpen, Bot, Brain, CalendarClock, CheckCircle2, Code2, Cpu, FileText, FolderInput, GraduationCap, History, Image as ImageIcon, Images, Keyboard, Languages, Link2, Loader2, Menu,
  MessageSquarePlus, MessagesSquare, Moon, Palette, PanelLeftClose, PanelLeftOpen, RefreshCw, Search,
  Settings as SettingsIcon, ShieldCheck, Sparkles, Sun, Terminal, Upload, WifiOff, Workflow, Wrench, X, XCircle,
} from "lucide-react";
import { api, wsUrl } from "./api";
import { useI18n, type Lang } from "./i18n";
import type {
  ApprovalRequest, BotInfo, BotThread, BotsResponse, EvidenceState, ModelsResponse, ResolvedTheme, RoomSummary, RouteChangedNotice,
  SessionExportFormat, SessionInfo, Settings, SystemInfo, TerminalTreeResponse, TurnReceipt, UIMessage,
} from "./types";
import Sidebar, { type View } from "./components/Sidebar";
import ChatView, { type LiveState } from "./components/ChatView";
import BotSwitcher from "./components/BotSwitcher";
import CommandPalette, { type CommandAction } from "./components/CommandPalette";
import { Modal, Spinner } from "./components/ui";
import {
  applyAppearance, normalizeAppearance, resolveTheme, subscribeAppearance,
} from "./lib/appearance";
import { parseEvidenceEvent, parseEvidenceState } from "./lib/evidence";
import { downloadSessionExport } from "./lib/sessionExport";
import { toUIMessages } from "./lib/convert";
import {
  loadChatStore, newQueuedPrompt, removeSessionData, saveDraft, saveQueue, scopeKey, setPinnedSession,
  NEW_SCOPE, type QueuedPrompt,
} from "./lib/chatStore";
import TasksPanel from "./panels/TasksPanel";
import PlansPanel from "./panels/PlansPanel";
import SkillsPanel from "./panels/SkillsPanel";
import BotsPanel from "./panels/BotsPanel";
import ConnectionsPanel from "./panels/ConnectionsPanel";
import MemoryPanel from "./panels/MemoryPanel";
import ModelsPanel from "./panels/ModelsPanel";
import ToolsPanel from "./panels/ToolsPanel";
import SettingsPanel, { type SettingsGroup } from "./panels/SettingsPanel";
import DesignSystemPanel from "./panels/DesignSystemPanel";
import InsightsPanel from "./panels/InsightsPanel";
import PluginsPanel from "./panels/PluginsPanel";
import ImportWizard from "./panels/ImportWizard";
import LearningPanel from "./panels/LearningPanel";
import AccessPanel from "./panels/AccessPanel";
import MediaPanel from "./panels/MediaPanel";
import PreviewsPanel from "./panels/PreviewsPanel";
import PwaInstallControl, { OfflineBadge } from "./components/PwaInstallControl";
import { useOnlineStatus } from "./lib/pwa";
import { isThreadArchived, normalizeThreadState, threadStateKey, threadStateTone } from "./lib/workspace";
import UnifiedModelPicker from "./components/UnifiedModelPicker";
import DetailsPanel from "./components/DetailsPanel";
import RoomsPanel from "./panels/RoomsPanel";
import TerminalPanel from "./panels/TerminalPanel";
import BenchPanel from "./panels/BenchPanel";

const EMPTY_LIVE: LiveState = { sessionId: null, content: "", tools: [], error: "", status: "idle", usage: null };

function ThreadStateIcon({ state }: { state: string }) {
  if (state === "running") return <Loader2 size={13} className="spin" aria-hidden="true" />;
  if (state === "needs") return <AlertTriangle size={13} aria-hidden="true" />;
  if (state === "failed") return <XCircle size={13} aria-hidden="true" />;
  if (state === "archived") return <Archive size={13} aria-hidden="true" />;
  return <CheckCircle2 size={13} aria-hidden="true" />;
}
const MOBILE_QUERY = "(max-width: 860px)";

function readCollapsed(): boolean {
  try { return localStorage.getItem("kai_sidebar_collapsed") === "1"; } catch { return false; }
}

async function readFileText(file: File): Promise<string> {
  if (typeof file.text === "function") return file.text();
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(reader.error ?? new Error("File read failed"));
    reader.readAsText(file);
  });
}

export default function App() {
  const { t, lang, setLang } = useI18n();
  const online = useOnlineStatus();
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
  const [bots, setBots] = useState<BotInfo[]>([]);
  const [defaultBotId, setDefaultBotId] = useState("");
  const [selectedBotId, setSelectedBotId] = useState<string | null>(null);
  const [botCreateSignal, setBotCreateSignal] = useState(0);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [resolvedTheme, setResolvedTheme] = useState<ResolvedTheme>("dark");
  const [settingsGroup, setSettingsGroup] = useState<SettingsGroup>("general");
  const [settingsReturnView, setSettingsReturnView] = useState<View>("chat");
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [importWizardOpen, setImportWizardOpen] = useState(false);
  const [routeNotice, setRouteNotice] = useState<RouteChangedNotice | null>(null);
  const [evidence, setEvidence] = useState<EvidenceState | null>(null);
  const [previewRefresh, setPreviewRefresh] = useState(0);
  const [threadsByBot, setThreadsByBot] = useState<Record<string, BotThread[]>>({});
  const [activeThread, setActiveThread] = useState<BotThread | null>(null);
  const [threadReceipts, setThreadReceipts] = useState<TurnReceipt[]>([]);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [rooms, setRooms] = useState<RoomSummary[]>([]);
  const [activeRoomId, setActiveRoomId] = useState<number | null>(null);
  const [roomCreateSignal, setRoomCreateSignal] = useState(0);
  const [pendingRoomCreate, setPendingRoomCreate] = useState(false);
  const [terminalOpen, setTerminalOpen] = useState(false);
  const [terminalTree, setTerminalTree] = useState<TerminalTreeResponse | null>(null);
  const [importing, setImporting] = useState(false);
  const [importError, setImportError] = useState("");
  const [pendingImportFile, setPendingImportFile] = useState<File | null>(null);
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
  const selectedBotRef = useRef<string | null>(null);
  const defaultBotIdRef = useRef("");
  const botsRef = useRef<BotInfo[]>([]);
  const sessionsRef = useRef<SessionInfo[]>([]);
  const importFileInputRef = useRef<HTMLInputElement>(null);
  const importInFlightRef = useRef(false);
  const onlineRef = useRef(online);
  onlineRef.current = online;
  const threadsByBotRef = useRef(threadsByBot);
  threadsByBotRef.current = threadsByBot;
  const activeThreadRef = useRef<BotThread | null>(activeThread);
  activeThreadRef.current = activeThread;
  sessionRef.current = sessionId;
  runningRef.current = running;
  liveRef.current = live;
  queuesRef.current = queues;
  pinnedRef.current = pinned;
  selectedBotRef.current = selectedBotId;
  defaultBotIdRef.current = defaultBotId;
  botsRef.current = bots;
  sessionsRef.current = sessions;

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

  const refreshSessions = useCallback(async (botIdOverride?: string | null) => {
    const botId = botIdOverride !== undefined ? botIdOverride : selectedBotRef.current;
    try {
      const d = await api.sessions(botId || undefined);
      const list = botId ? d.sessions.filter((session) => session.bot_id === botId) : d.sessions;
      setSessions(list);
    } catch { /* keep last known */ }
  }, []);

  const syncBots = useCallback((payload: BotsResponse) => {
    const list = Array.isArray(payload.bots) ? payload.bots : [];
    const defaultId = payload.default_bot_id || list.find((bot) => bot.is_default)?.id || "";
    const removed = botsRef.current.some((bot) => !list.some((next) => next.id === bot.id));
    setBots(list);
    setDefaultBotId(defaultId);
    defaultBotIdRef.current = defaultId;
    botsRef.current = list;
    const active = selectedBotRef.current;
    if (active && (active === defaultId || !list.some((bot) => bot.id === active))) {
      selectedBotRef.current = null;
      setSelectedBotId(null);
    }
    // حذف بوت يحذف محادثاته أيضاً، فأعد جلب القائمة حتى لا تبقى جلسات يتيمة في الشريط.
    if (removed) void refreshSessions();
  }, [refreshSessions]);

  const refreshModels = useCallback(async () => {
    try { setModelsData(await api.models()); } catch { /* keep last known */ }
  }, []);

  const applyThreadUpdate = useCallback((updated: BotThread) => {
    setThreadsByBot((prev) => ({ ...prev, [updated.bot_id]: [updated, ...(prev[updated.bot_id] || []).filter((item) => item.id !== updated.id)] }));
    if (activeThreadRef.current?.id === updated.id) setActiveThread(updated);
  }, []);

  const refreshThreads = useCallback(async () => {
    if (typeof api.botThreads !== "function") return;
    const list = botsRef.current;
    if (list.length === 0) {
      setThreadsByBot({});
      return;
    }
    const entries = await Promise.all(list.map(async (bot) => {
      try {
        const res = await api.botThreads(bot.id, true);
        return [bot.id, Array.isArray(res?.threads) ? res.threads : []] as const;
      } catch {
        return [bot.id, threadsByBotRef.current[bot.id] || []] as const;
      }
    }));
    const next = Object.fromEntries(entries) as Record<string, BotThread[]>;
    threadsByBotRef.current = next;
    setThreadsByBot(next);
    const current = activeThreadRef.current;
    if (current) {
      const updated = Object.values(next).flat().find((thread) => thread.id === current.id);
      if (updated) setActiveThread(updated);
    }
  }, []);

  const refreshRooms = useCallback(async () => {
    if (typeof api.rooms !== "function") return;
    try {
      const res = await api.rooms();
      setRooms(Array.isArray(res?.rooms) ? res.rooms : []);
    } catch { /* keep last known */ }
  }, []);

  const refreshTerminalTree = useCallback(async () => {
    if (typeof api.terminalTree !== "function") return;
    try {
      const res = await api.terminalTree();
      setTerminalTree(res);
    } catch { /* keep last known tree */ }
  }, []);

  const toggleTerminal = useCallback(() => {
    setTerminalOpen((open) => {
      if (!open) void refreshTerminalTree();
      return !open;
    });
  }, [refreshTerminalTree]);

  const bootstrap = useCallback(async () => {
    setConnected(null);
    try {
      await api.health();
    } catch {
      setConnected(false);
      return;
    }
    try {
      const botsPromise = typeof api.bots === "function"
        ? Promise.resolve().then(() => api.bots()).catch(() => null)
        : Promise.resolve(null);
      const [sys, sess, st, md, botsData] = await Promise.all([
        api.system(), api.sessions(), api.settings(), api.models(), botsPromise,
      ]);
      setSystem(sys); setSessions(sess.sessions); setSettings(st.settings); setWorkspace(st.workspace);
      setDataDir(st.data_dir); setModelsData(md);
      if (botsData) syncBots(botsData); else { setBots([]); setDefaultBotId(""); }
      if (st.settings.language === "ar" || st.settings.language === "en") setLang(st.settings.language as Lang);
      applyAppearance(st.settings);
      setResolvedTheme(resolveTheme(st.settings.theme));
      setConnected(true);
      if (typeof api.botThreads === "function") void refreshThreads();
    } catch (e) {
      notify((e as Error).message, true);
      setConnected(false);
    }
  }, [notify, refreshThreads, setLang, syncBots]);

  // إعادة جلب المحادثات مفلترة حسب البوت النشط عند تغييره (الافتراضي يبقي السلوك القديم)
  const skipInitialSessionsFetch = useRef(true);
  useEffect(() => {
    if (skipInitialSessionsFetch.current) { skipInitialSessionsFetch.current = false; return; }
    void refreshSessions(selectedBotId);
  }, [refreshSessions, selectedBotId]);

  useEffect(() => { bootstrap(); }, [bootstrap]);

  useEffect(() => {
    if (connected !== true || typeof api.terminalTree !== "function") return;
    void refreshTerminalTree();
  }, [connected, refreshTerminalTree]);

  useEffect(() => {
    if (connected !== true || typeof api.rooms !== "function") return;
    void refreshRooms();
    const timer = window.setInterval(() => { if (!document.hidden) void refreshRooms(); }, 10000);
    return () => window.clearInterval(timer);
  }, [connected, refreshRooms]);

  const botsKey = bots.map((bot) => bot.id).join(",");
  useEffect(() => {
    if (connected !== true || !botsKey || typeof api.botThreads !== "function") return;
    void refreshThreads();
    const timer = window.setInterval(() => {
      if (!document.hidden) void refreshThreads();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [botsKey, connected, refreshThreads]);

  // تطبيق المظهر (ثيم/أكسنت/حجم/كثافة/حركة) ومتابعة تفضيل النظام عند System
  useEffect(() => {
    const unsubscribe = subscribeAppearance((state) => setResolvedTheme(state.resolvedTheme));
    applyAppearance(settings);
    setResolvedTheme(resolveTheme(settings?.theme));
    return unsubscribe;
  }, [settings]);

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
          setEvidence(null);
        } else if (type === "evidence") {
          const nextEvidence = parseEvidenceEvent(ev);
          if (nextEvidence) setEvidence(nextEvidence);
        } else if (type === "route_changed") {
          setRouteNotice({
            task_class: String(ev.task_class || "chat"),
            provider: ev.provider !== null && ev.provider !== undefined && ev.provider !== "" ? String(ev.provider) : null,
            model: ev.model !== null && ev.model !== undefined && ev.model !== "" ? String(ev.model) : null,
            reason: ev.reason !== null && ev.reason !== undefined && ev.reason !== "" ? String(ev.reason) : null,
            previous_model: ev.previous_model !== null && ev.previous_model !== undefined && ev.previous_model !== ""
              ? String(ev.previous_model) : null,
          });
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
          setEvidence(null);
        } else if (type === "done") {
          const sid = String(ev.session_id || sessionRef.current || "");
          const snapshot = liveRef.current;
          const finalContent = String(ev.content || snapshot.content || "");
          let finishedUsage = (ev.usage as LiveState["usage"]) || snapshot.usage;
          if (finishedUsage && finishedUsage.cost_known === undefined && finishedUsage.cost_usd === undefined) {
            const hasDoneCost = Object.prototype.hasOwnProperty.call(ev, "cost_known")
              || Object.prototype.hasOwnProperty.call(ev, "cost_usd");
            if (hasDoneCost) {
              finishedUsage = {
                ...finishedUsage,
                ...(Object.prototype.hasOwnProperty.call(ev, "cost_usd") ? { cost_usd: ev.cost_usd as number | null } : {}),
                ...(Object.prototype.hasOwnProperty.call(ev, "cost_known") ? { cost_known: Boolean(ev.cost_known) } : {}),
              };
            }
          }
          const finishedEvidence = parseEvidenceState(ev.evidence_status, ev.evidence);
          if (finishedEvidence) setEvidence(finishedEvidence);
          setRunning(false);
          setPreviewRefresh((value) => value + 1);
          setApprovals([]);
          if (sid) {
            api.getSession(sid).then((data) => {
              if (sessionRef.current !== sid) return;
              const converted = toUIMessages(data.messages);
              if (finishedUsage) {
                for (let index = converted.length - 1; index >= 0; index -= 1) {
                  if (converted[index].role === "assistant") {
                    converted[index] = { ...converted[index], usage: converted[index].usage ?? finishedUsage };
                    break;
                  }
                }
              }
              setMessages(converted);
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
          if (typeof api.botThreads === "function") void refreshThreads();
          const active = activeThreadRef.current;
          if (active && typeof api.thread === "function") {
            api.thread(active.id).then((detail) => {
              if (activeThreadRef.current?.id !== active.id) return;
              setThreadReceipts(Array.isArray(detail?.receipts) ? detail.receipts : []);
              if (detail?.thread) applyThreadUpdate(detail.thread);
            }).catch(() => { /* keep known receipts */ });
          }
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
  }, [applyThreadUpdate, connected, refreshSessions, refreshSystem, refreshThreads, t]);

  const openSession = useCallback(async (id: string) => {
    if (runningRef.current) { notify(t("running"), true); return; }
    const target = sessionsRef.current.find((session) => session.id === id);
    const targetBot = target?.bot_id || null;
    if (targetBot) {
      const defaultId = defaultBotIdRef.current;
      if (targetBot === defaultId) {
        if (selectedBotRef.current !== null) {
          selectedBotRef.current = null;
          setSelectedBotId(null);
        }
      } else if (targetBot !== selectedBotRef.current && botsRef.current.some((bot) => bot.id === targetBot)) {
        selectedBotRef.current = targetBot;
        setSelectedBotId(targetBot);
      }
    }
    setActiveThread(null); activeThreadRef.current = null; setThreadReceipts([]);
    setView("chat"); setSessionId(id); sessionRef.current = id; setLive(EMPTY_LIVE); setApprovals([]);
    setMessages([]); setQueuePaused(false); setRouteNotice(null); setEvidence(null);
    if (isMobile) setSidebarOpen(false);
    await loadSessionMessages(id);
  }, [isMobile, loadSessionMessages, notify, t]);

  const newChat = useCallback(() => {
    if (runningRef.current && wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "cancel" }));
    }
    setRunning(false);
    setActiveThread(null); activeThreadRef.current = null; setThreadReceipts([]);
    setSessionId(null); sessionRef.current = null;
    setMessages([]); setLive(EMPTY_LIVE); setApprovals([]); setLoadingSession(false);
    setQueuePaused(false); setRouteNotice(null); setEvidence(null);
    setView("chat");
    if (isMobile) setSidebarOpen(false);
  }, [isMobile]);

  const openThread = useCallback(async (thread: BotThread) => {
    if (runningRef.current) { notify(t("running"), true); return; }
    activeThreadRef.current = thread;
    setActiveThread(thread);
    setThreadReceipts([]);
    setView("chat");
    setSessionId(thread.session_id); sessionRef.current = thread.session_id;
    setLive(EMPTY_LIVE); setApprovals([]); setMessages([]); setLoadingSession(true); setQueuePaused(false);
    setRouteNotice(null); setEvidence(null);
    if (thread.bot_id && thread.bot_id !== defaultBotIdRef.current && botsRef.current.some((bot) => bot.id === thread.bot_id)) {
      selectedBotRef.current = thread.bot_id;
      setSelectedBotId(thread.bot_id);
    }
    if (isMobile) setSidebarOpen(false);
    await loadSessionMessages(thread.session_id);
    if (typeof api.thread === "function") {
      try {
        const detail = await api.thread(thread.id);
        if (activeThreadRef.current?.id === thread.id) {
          setThreadReceipts(Array.isArray(detail?.receipts) ? detail.receipts : []);
          if (detail?.thread) applyThreadUpdate(detail.thread);
        }
      } catch { /* receipts are optional */ }
    }
  }, [applyThreadUpdate, isMobile, loadSessionMessages, notify, t]);

  const createThreadForBot = useCallback(async (botId: string) => {
    if (runningRef.current) { notify(t("running"), true); return; }
    if (typeof api.createThread !== "function") { notify(t("errorOccurred"), true); return; }
    try {
      const res = await api.createThread(botId, { title: t("newThreadDefault") });
      const thread = res?.thread;
      if (!thread) throw new Error(t("threadOperationFailed"));
      applyThreadUpdate(thread);
      await openThread(thread);
    } catch (e) {
      notify((e as Error).message || t("threadOperationFailed"), true);
    }
  }, [applyThreadUpdate, notify, openThread, t]);

  const archiveThread = useCallback(async (thread: BotThread) => {
    if (typeof api.archiveThread !== "function") return;
    try {
      const res = await api.archiveThread(thread.id);
      if (res?.thread) applyThreadUpdate(res.thread);
      else applyThreadUpdate({ ...thread, archived: true, state: "archived" });
      notify(t("threadArchivedToast"));
    } catch (e) {
      notify((e as Error).message || t("threadOperationFailed"), true);
    }
  }, [applyThreadUpdate, notify, t]);

  const restoreThread = useCallback(async (thread: BotThread) => {
    if (typeof api.updateThread !== "function") return;
    try {
      const res = await api.updateThread(thread.id, { archived: false });
      if (res?.thread) applyThreadUpdate(res.thread);
      else applyThreadUpdate({ ...thread, archived: false, state: "done" });
      notify(t("threadRestoredToast"));
    } catch (e) {
      notify((e as Error).message || t("threadOperationFailed"), true);
    }
  }, [applyThreadUpdate, notify, t]);

  const openRoom = useCallback((room: RoomSummary) => {
    if (runningRef.current) { notify(t("running"), true); return; }
    setActiveRoomId(room.id);
    setView("rooms");
    if (isMobile) setSidebarOpen(false);
  }, [isMobile, notify, t]);

  const openCreateRoom = useCallback(() => {
    if (runningRef.current) { notify(t("running"), true); return; }
    setView("rooms");
    setPendingRoomCreate(true);
    if (isMobile) setSidebarOpen(false);
  }, [isMobile, notify, t]);

  useEffect(() => {
    if (view !== "rooms" || !pendingRoomCreate) return;
    setPendingRoomCreate(false);
    setRoomCreateSignal((value) => value + 1);
  }, [pendingRoomCreate, view]);

  const selectBot = useCallback((id: string | null) => {
    if (runningRef.current) { notify(t("running"), true); return; }
    const normalized = id && id !== defaultBotIdRef.current ? id : null;
    if (normalized === selectedBotRef.current) return;
    selectedBotRef.current = normalized;
    setSelectedBotId(normalized);
    // تبديل البوت يبدأ محادثة جديدة حتى لا تختلط جلسات البوتات
    newChat();
  }, [newChat, notify, t]);

  const openNewBot = useCallback(() => {
    if (runningRef.current) { notify(t("running"), true); return; }
    setView("bots");
    if (isMobile) setSidebarOpen(false);
    setBotCreateSignal((value) => value + 1);
  }, [isMobile, notify, t]);

  const handleBotCreateSignal = useCallback(() => setBotCreateSignal(0), []);

  const importConversation = useCallback(async (file: File | null) => {
    if (!file || importInFlightRef.current) return;
    importInFlightRef.current = true;
    setImporting(true);
    setImportError("");
    setPendingImportFile(file);
    try {
      const raw = await readFileText(file);
      let payload: unknown;
      try {
        payload = JSON.parse(raw);
      } catch {
        throw new Error(t("importInvalidJson"));
      }
      const res = await api.importSession(payload);
      const importedSession = res?.session;
      if (!importedSession || !importedSession.id) throw new Error(t("importFailed"));
      const nextList = [importedSession, ...sessionsRef.current.filter((session) => session.id !== importedSession.id)];
      sessionsRef.current = nextList;
      setSessions(nextList);
      setPendingImportFile(null);
      setImportError("");
      if (importFileInputRef.current) importFileInputRef.current.value = "";
      await openSession(importedSession.id);
      await refreshSessions();
      const count = Number(res.imported_messages ?? 0);
      notify(`${t("importSuccess")} (${count} ${t("importMessagesUnit")})`);
    } catch (error) {
      const message = (error as Error).message || t("importFailed");
      setImportError(message);
      notify(message, true);
    } finally {
      importInFlightRef.current = false;
      setImporting(false);
    }
  }, [notify, openSession, refreshSessions, t]);

  const sendMessage = useCallback((raw: string): boolean => {
    const text = raw.trim();
    if (!text) return false;
    if (!onlineRef.current) {
      notify(t("pwaOfflineSendBlocked"), true);
      return false;
    }
    if (runningRef.current) return false;
    if (activeThreadRef.current && isThreadArchived(activeThreadRef.current)) {
      notify(t("threadArchivedSendBlocked"), true);
      return false;
    }
    const openWs = wsRef.current;
    if (!openWs || openWs.readyState !== WebSocket.OPEN) {
      notify(t("notConnected"), true);
      return false;
    }
    setView("chat");
    setRunning(true);
    runningRef.current = true;
    const currentThread = activeThreadRef.current;
    if (currentThread) {
      applyThreadUpdate({ ...currentThread, state: "running", last_activity_at: Date.now() / 1000 });
    }
    lastUserTextRef.current = text;
    setApprovals([]);
    setEvidence(null);
    const starting: LiveState = { ...EMPTY_LIVE, status: "thinking" };
    setLive(starting);
    liveRef.current = starting;
    setMessages((prev) => [...prev, { id: `u-live-${Date.now()}`, role: "user", content: text }]);
    const activeBotId = selectedBotRef.current;

    void (async () => {
      let sid = sessionRef.current;
      if (!sid) {
        try {
          const created = await api.createSession(text.replace(/\s+/g, " ").slice(0, 40), activeBotId || undefined);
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
      const payload: Record<string, unknown> = {
        type: "user_message", session_id: sid, text, agent_mode: agentMode,
        model: selectedModel || null,
      };
      if (activeBotId) payload.bot_id = activeBotId;
      ws.send(JSON.stringify(payload));
      if (isMobile) setSidebarOpen(false);
    })();
    return true;
  }, [agentMode, applyThreadUpdate, isMobile, notify, refreshSessions, selectedModel, t]);

  // إرسال تلقائي لأول رسالة في الطابور بعد انتهاء الدور الحالي (يتوقف عند الإيقاف أو الخطأ)
  useEffect(() => {
    if (!online || running || connected !== true || !wsReady || loadingSession || queuePaused) return;
    if (live.status === "error" || live.status === "thinking" || live.status === "tool") return;
    const list = queues[scope] || [];
    if (list.length === 0) return;
    const next = list[0];
    updateScopeQueue(scope, (cur) => cur.filter((q) => q.id !== next.id));
    const accepted = sendMessage(next.text);
    if (!accepted) {
      updateScopeQueue(scope, (cur) => [next, ...cur.filter((q) => q.id !== next.id)]);
    }
  }, [connected, live.status, loadingSession, online, queuePaused, queues, running, scope, sendMessage, updateScopeQueue, wsReady]);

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
    setEvidence(null);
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
    applyAppearance(s);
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
    if (!settings) return;
    const prev = settings;
    const nextTheme = resolvedTheme === "light" ? "dark" : "light";
    const optimistic: Settings = { ...prev, theme: nextTheme };
    setSettings(optimistic);
    applyAppearance(optimistic);
    try {
      const res = await api.updateSettings({ theme: nextTheme });
      if (res?.settings) {
        const merged: Settings = { ...optimistic, ...res.settings };
        const normalized = normalizeAppearance(merged);
        setSettings({ ...merged, ...normalized });
      }
    } catch (e) {
      setSettings(prev);
      applyAppearance(prev);
      notify((e as Error).message, true);
    }
  }, [notify, resolvedTheme, settings]);

  const openImportWizard = useCallback(() => {
    if (runningRef.current) { notify(t("running"), true); return false; }
    setImportWizardOpen(true);
    if (isMobile) setSidebarOpen(false);
    return true;
  }, [isMobile, notify, t]);

  const openSettings = useCallback((group: SettingsGroup = "general") => {
    if (runningRef.current) { notify(t("running"), true); return false; }
    if (view !== "settings") setSettingsReturnView(view);
    setSettingsGroup(group);
    setView("settings");
    if (isMobile) setSidebarOpen(false);
    refreshSystem();
    return true;
  }, [isMobile, notify, refreshSystem, t, view]);

  const closeSettings = useCallback(() => {
    setView(settingsReturnView === "settings" ? "chat" : settingsReturnView);
  }, [settingsReturnView]);

  const switchLanguage = useCallback(async () => {
    if (langBusy) return;
    const prevLang = lang;
    const next: Lang = lang === "ar" ? "en" : "ar";
    const prevSettings = settings;
    setLangBusy(true);
    setLang(next);
    if (prevSettings) setSettings({ ...prevSettings, language: next });
    try {
      const res = await api.updateSettings({ language: next });
      if (res?.settings) {
        const merged: Settings = { ...(prevSettings || {}), ...res.settings };
        const normalized = normalizeAppearance(merged);
        setSettings({ ...merged, ...normalized });
      }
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
      const key = e.key.toLowerCase();
      if (mod && !e.shiftKey && !e.altKey && key === "k") {
        e.preventDefault();
        setPaletteOpen(true);
      } else if (mod && !e.shiftKey && !e.altKey && key === "n") {
        e.preventDefault();
        newChat();
      } else if (mod && !e.shiftKey && !e.altKey && e.key === ",") {
        e.preventDefault();
        if (!runningRef.current) openSettings("general");
      } else if (mod && !e.shiftKey && !e.altKey && key === "b") {
        e.preventDefault();
        toggleSidebar();
      } else if (mod && !e.shiftKey && !e.altKey && (e.key === "`" || e.code === "Backquote")) {
        e.preventDefault();
        toggleTerminal();
      } else if (e.key === "Escape" && view === "settings" && !paletteOpen) {
        e.preventDefault();
        closeSettings();
      } else if (e.key === "Escape" && runningRef.current && !document.querySelector("[role='dialog']")) {
        stopRun();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [closeSettings, newChat, openSettings, paletteOpen, stopRun, toggleSidebar, toggleTerminal, view]);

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

  const title = view === "chat" ? (activeThread ? (activeThread.title || t("threadUntitled")) : (sessions.find((s) => s.id === sessionId)?.title || t("newChat")))
    : t(view === "history" ? "chatHistory" : view);
  const statusText = running ? t("thinking") : connected === true && !wsReady ? t("connecting") : live.status === "error" ? t("errorOccurred") : t("ready");

  const navigateToPanel = (target: View): boolean => {
    if (runningRef.current) { notify(t("running"), true); return false; }
    setView(target);
    if (isMobile) setSidebarOpen(false);
    refreshSystem();
    return true;
  };

  const exportCurrentConversation = (format: SessionExportFormat) => {
    if (!sessionId || messages.length === 0) return;
    void downloadSessionExport(sessionId, format)
      .then(() => notify(format === "json" ? t("exportSuccessJson") : t("exportSuccessMarkdown")))
      .catch((error) => notify(`${t("exportFailed")}: ${(error as Error).message || t("errorOccurred")}`, true));
  };

  const commandActions: CommandAction[] = [
    {
      id: "new-chat", group: t("commandGroupActions"), icon: MessageSquarePlus,
      label: t("newChat"), description: t("cmdNewChatDesc"),
      keywords: "new chat conversation محادثة جديدة محادثات",
      onRun: () => { newChat(); return true; },
    },
    {
      id: "view-history", group: t("commandGroupPanels"), icon: History,
      label: `${t("cmdOpen")} ${t("chatHistory")}`,
      keywords: "history chat سجل المحادثات محادثات",
      onRun: () => navigateToPanel("history"),
    },
    {
      id: "toggle-terminal", group: t("commandGroupPanels"), icon: Terminal,
      label: t("terminalToggle"),
      keywords: "terminal shell console طرفية طرفية الطرفية",
      onRun: () => toggleTerminal(),
    },
    {
      id: "view-rooms", group: t("commandGroupPanels"), icon: MessagesSquare,
      label: `${t("cmdOpen")} ${t("rooms")}`,
      keywords: "rooms multi bot chat الغرف غرف تعاون",
      onRun: () => navigateToPanel("rooms"),
    },
    {
      id: "view-previews", group: t("commandGroupPanels"), icon: Images,
      label: `${t("cmdOpen")} ${t("previews")}`,
      keywords: "previews screenshots captures browser المعاينة لقطات شاشة متصفح",
      onRun: () => navigateToPanel("previews"),
    },
    {
      id: "view-insights", group: t("commandGroupPanels"), icon: BarChart3,
      label: `${t("cmdOpen")} ${t("insights")}`,
      keywords: "insights analytics usage cost التحليلات تحليلات إحصاءات تكلفة",
      onRun: () => navigateToPanel("insights"),
    },
    {
      id: "view-tasks", group: t("commandGroupPanels"), icon: CalendarClock,
      label: `${t("cmdOpen")} ${t("tasks")}`,
      keywords: "tasks scheduler المهام مهام",
      onRun: () => navigateToPanel("tasks"),
    },
    {
      id: "view-plans", group: t("commandGroupPanels"), icon: Workflow,
      label: `${t("cmdOpen")} ${t("plans")}`,
      keywords: "plans dag workflow الخطط مخططات خطة",
      onRun: () => navigateToPanel("plans"),
    },
    {
      id: "view-skills", group: t("commandGroupPanels"), icon: BookOpen,
      label: `${t("cmdOpen")} ${t("skills")}`,
      keywords: "skills المهارات مهارات",
      onRun: () => navigateToPanel("skills"),
    },
    {
      id: "view-bots", group: t("commandGroupPanels"), icon: Bot,
      label: `${t("cmdOpen")} ${t("bots")}`,
      keywords: "bots bot البوتات بوتات",
      onRun: () => navigateToPanel("bots"),
    },
    {
      id: "view-connections", group: t("commandGroupPanels"), icon: Link2,
      label: `${t("cmdOpen")} ${t("connections")}`,
      keywords: "connections channels telegram ربط قنوات تلغرام",
      onRun: () => navigateToPanel("connections"),
    },
    {
      id: "view-memory", group: t("commandGroupPanels"), icon: Brain,
      label: `${t("cmdOpen")} ${t("memory")}`,
      keywords: "memory الذاكرة ذاكرة",
      onRun: () => navigateToPanel("memory"),
    },
    {
      id: "view-learning", group: t("commandGroupPanels"), icon: GraduationCap,
      label: `${t("cmdOpen")} ${t("learning")}`,
      keywords: "learning drafts skills memory review التعلم مسودات المهارات مقترحات",
      onRun: () => navigateToPanel("learning"),
    },
    {
      id: "view-bench", group: t("commandGroupPanels"), icon: Activity,
      label: `${t("cmdOpen")} ${t("benchTitle")}`,
      keywords: "bench benchmark evaluation قياس تقييم اختبار",
      onRun: () => navigateToPanel("bench"),
    },
    {
      id: "view-access", group: t("commandGroupPanels"), icon: ShieldCheck,
      label: `${t("cmdOpen")} ${t("access")}`,
      keywords: "access subagents profiles leases pairing approvals الوصول الوكلاء الحيازات الاقتران",
      onRun: () => navigateToPanel("access"),
    },
    {
      id: "view-models", group: t("commandGroupPanels"), icon: Cpu,
      label: `${t("cmdOpen")} ${t("models")}`,
      keywords: "models providers النماذج نماذج مزودين",
      onRun: () => navigateToPanel("models"),
    },
    {
      id: "view-tools", group: t("commandGroupPanels"), icon: Wrench,
      label: `${t("cmdOpen")} ${t("tools")}`,
      keywords: "tools الأدوات أدوات",
      onRun: () => navigateToPanel("tools"),
    },
    {
      id: "view-plugins", group: t("commandGroupPanels"), icon: Blocks,
      label: `${t("cmdOpen")} ${t("plugins")}`,
      keywords: "plugins extensions الإضافات إضافات ملحقات",
      onRun: () => navigateToPanel("plugins"),
    },
    {
      id: "view-media", group: t("commandGroupPanels"), icon: ImageIcon,
      label: `${t("cmdOpen")} ${t("media")}`,
      keywords: "media image tts stt voice speech الوسائط الصور الصوت الكلام",
      onRun: () => navigateToPanel("media"),
    },
    {
      id: "view-settings", group: t("commandGroupPanels"), icon: SettingsIcon,
      label: `${t("cmdOpen")} ${t("settings")}`,
      keywords: "settings preferences الإعدادات إعدادات",
      onRun: () => openSettings("general"),
    },
    {
      id: "view-design", group: t("commandGroupPanels"), icon: Palette,
      label: `${t("cmdOpen")} ${t("design")}`,
      keywords: "design system tokens نظام التصميم تصميم ألوان",
      onRun: () => navigateToPanel("design"),
    },
    {
      id: "open-shortcuts", group: t("commandGroupPreferences"), icon: Keyboard,
      label: t("shortcutsTitle"), description: t("cmdShortcutsDesc"),
      keywords: "shortcuts keyboard اختصارات مفاتيح لوحة المفاتيح",
      onRun: () => openSettings("shortcuts"),
    },
    {
      id: "toggle-theme", group: t("commandGroupPreferences"),
      icon: resolvedTheme === "dark" ? Sun : Moon,
      label: t("cmdToggleTheme"),
      description: resolvedTheme === "dark" ? t("cmdThemeToLight") : t("cmdThemeToDark"),
      keywords: "theme dark light appearance ثيم سمة مظهر داكن فاتح",
      onRun: () => { void toggleTheme(); return true; },
    },
    {
      id: "toggle-language", group: t("commandGroupPreferences"), icon: Languages,
      label: t("cmdToggleLanguage"),
      description: `${t("cmdToggleLanguageDesc")}${lang === "ar" ? " (English)" : " (العربية)"}`,
      keywords: "language english arabic لغة إنجليزية عربية تبديل",
      onRun: () => { void switchLanguage(); return true; },
    },
    ...(sessionId && messages.length > 0 ? [
      {
        id: "export-markdown", group: t("commandGroupActions"), icon: FileText,
        label: t("commandExportMarkdown"),
        keywords: "export markdown download تصدير ماركداون تنزيل حفظ",
        onRun: () => { exportCurrentConversation("markdown"); return true; },
      },
      {
        id: "export-json", group: t("commandGroupActions"), icon: Code2,
        label: t("commandExportJson"),
        keywords: "export json download تصدير تنزيل حفظ",
        onRun: () => { exportCurrentConversation("json"); return true; },
      },
    ] : []),
    {
      id: "import-wizard", group: t("commandGroupActions"), icon: FolderInput,
      label: t("importWizardOpen"), description: t("cmdImportWizardDesc"),
      keywords: "import wizard openclaw claude codex cursor استيراد معالج",
      onRun: openImportWizard,
    },
    {
      id: "import-conversation", group: t("commandGroupActions"), icon: Upload,
      label: t("importConversation"),
      keywords: "import conversation json استيراد محادثة ملف",
      onRun: () => {
        if (runningRef.current) { notify(t("running"), true); return false; }
        setView("history");
        if (isMobile) setSidebarOpen(false);
        refreshSystem();
        importFileInputRef.current?.click();
        return true;
      },
    },
  ];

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

  const activeModelLabel = modelsData?.models.find((model) => `${model.provider}:${model.id}` === activeModelKey)?.id
    || activeModelKey
    || modelsData?.active?.model
    || "";
  const toolsUsed = [
    ...messages.flatMap((message) => (message.toolCalls || []).map((tool) => tool.name)),
    ...live.tools.map((tool) => tool.name),
  ];
  const lastUsage = live.usage || [...messages].reverse().find((message) => message.usage)?.usage || null;
  const activeSessionInfo = sessions.find((session) => session.id === sessionId) || null;

  const composerTop = (
    <>
      <BotSwitcher
        bots={bots}
        defaultBotId={defaultBotId}
        selectedBotId={selectedBotId}
        disabled={running}
        onSelect={selectBot}
        onNew={openNewBot}
      />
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
      <button
        type="button"
        className={`agent-toggle composer-agent ${agentMode ? "on" : ""}`.trim()}
        onClick={toggleAgent}
        aria-pressed={agentMode}
        title={agentMode ? t("agentOn") : t("agentOff")}
      >
        <Sparkles size={14} aria-hidden="true" /> {agentMode ? t("agentMode") : t("agentOff")}
      </button>
    </>
  );

  if (connected === false) {
    return (
      <div className="app-shell" style={{ alignItems: "center", justifyContent: "center", padding: "1rem" }}>
        <div className="card" style={{ maxWidth: 420, textAlign: "center", display: "grid", gap: "0.7rem", justifyItems: "center" }}>
          <AlertTriangle size={34} color="var(--warn)" aria-hidden="true" />
          {!online && <OfflineBadge />}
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
        theme={resolvedTheme}
        pinned={pinned}
        onTogglePin={togglePin}
        onView={(v) => {
          if (runningRef.current && v !== "chat") { notify(t("running"), true); return; }
          if (v === "settings") {
            if (view !== "settings") setSettingsReturnView(view);
            setSettingsGroup("general");
          }
          setView(v);
          if (isMobile) setSidebarOpen(false);
          refreshSystem();
        }}
        onNewChat={newChat}
        onOpenSession={openSession}
        onDeleteSession={removeSession}
        onToggleAgent={toggleAgent}
        onToggleTheme={toggleTheme}
        onToggleLanguage={() => { void switchLanguage(); }}
        onCloseMobile={isMobile ? () => setSidebarOpen(false) : undefined}
        version={system?.kai_version || "0.1.0"}
        connected={connected}
        running={running}
        statusText={statusText}
        workspace={{
          bots,
          threadsByBot,
          activeThreadId: activeThread?.id ?? null,
          onOpenThread: (thread) => { void openThread(thread); },
          onCreateThread: (botId) => { void createThreadForBot(botId); },
          onArchiveThread: (thread) => { void archiveThread(thread); },
          onRestoreThread: (thread) => { void restoreThread(thread); },
          rooms,
          activeRoomId,
          onOpenRoom: (room) => openRoom(room),
          onCreateRoom: openCreateRoom,
          terminalTree,
          terminalOpen,
          onToggleTerminal: toggleTerminal,
        }}
      />

      <main className="app-main">
        <header className="topbar">
          <button
            type="button"
            className="btn btn-ghost btn-icon mobile-bar"
            onClick={() => setSidebarOpen((v) => !v)}
            aria-label={t("pages")}
            title={t("pages")}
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
          <div className="topbar-heading">
            <span className="topbar-title" title={title}>{title}</span>
          </div>
          <div style={{ flex: 1 }} />
          {view === "chat" && (
            <UnifiedModelPicker
              models={modelsData?.models || []}
              activeKey={activeModelKey}
              onChange={changeModel}
              agentMode={agentMode}
              onToggleAgent={toggleAgent}
              disabled={running}
            />
          )}
          <PwaInstallControl />
          <div
            className="topbar-status"
            role="status"
            aria-live="polite"
            title={!online ? t("pwaOffline") : wsReady ? t("connectedTo") : t("connecting")}
          >
            {!online ? (
              <OfflineBadge />
            ) : (
              <>
                <span className={`status-dot ${running ? "busy" : wsReady ? "ok" : "err"}`} aria-hidden="true" />
                <span className="status-label">{statusText}</span>
              </>
            )}
          </div>
        </header>

        {!online && (
          <div className="connection-banner offline-banner" role="status">
            <WifiOff size={14} aria-hidden="true" /> {t("pwaOfflineHint")}
          </div>
        )}
        {online && connected === true && !wsReady && (
          <div className="connection-banner" role="status">{t("reconnecting")}</div>
        )}

        <div className={`app-stage stage-${view}`}>
        {view === "chat" && (
          <div className={`workspace-chat-layout ${detailsOpen ? "details-open" : ""}`.trim()}>
            <div className="workspace-chat-main">
              {activeThread && (() => {
                const state = normalizeThreadState(activeThread.state, isThreadArchived(activeThread));
                const archived = state === "archived";
                return (
                  <div className="thread-workspace-header">
                    <div className="thread-workspace-title-wrap">
                      <MessagesSquare size={17} aria-hidden="true" />
                      <h1 className="thread-workspace-title" dir="auto" title={activeThread.title || t("threadUntitled")}>
                        {activeThread.title || t("threadUntitled")}
                      </h1>
                      <span className={`badge ${threadStateTone(state)}`.trim()} role="status">
                        <ThreadStateIcon state={state} />
                        {t(threadStateKey(state))}
                      </span>
                    </div>
                    <div className="thread-workspace-actions">
                      {archived ? (
                        <button type="button" className="btn btn-sm" onClick={() => { void restoreThread(activeThread); }}>
                          <ArchiveRestore size={14} aria-hidden="true" /> {t("unarchiveThread")}
                        </button>
                      ) : (
                        <button type="button" className="btn btn-sm" onClick={() => { void archiveThread(activeThread); }}>
                          <Archive size={14} aria-hidden="true" /> {t("archiveThread")}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })()}
              <ChatView
                messages={messages} live={live} connected={connected === true && wsReady} offline={!online} running={running}
                approvals={approvals} agentMode={agentMode} statusText={statusText} loading={loadingSession}
                onSend={sendMessage} onStop={stopRun} onRetry={retry} onApproval={answerApproval}
                onAttach={attach} onSuggestion={(txt) => { sendMessage(txt); }} onToggleAgent={toggleAgent}
                draft={drafts[scope] ?? ""} scopeKey={scope} onDraftChange={updateDraft}
                queue={currentQueue} queuePaused={queuePaused}
                onEnqueue={enqueueMessage} onRemoveQueued={removeQueued}
                onSendQueued={sendQueuedNow} onResumeQueue={resumeQueue}
                routeNotice={routeNotice} evidence={evidence} sessionId={sessionId}
                composerTop={composerTop}
                onOpenPreviews={() => { navigateToPanel("previews"); }}
                onToggleDetails={() => setDetailsOpen((value) => !value)}
                detailsOpen={detailsOpen}
                readOnly={Boolean(activeThread && isThreadArchived(activeThread))}
                receipts={activeThread ? threadReceipts : []}
              />
            </div>
            <DetailsPanel
              open={detailsOpen}
              onClose={() => setDetailsOpen(false)}
              thread={activeThread}
              session={activeSessionInfo}
              sessionId={sessionId}
              modelLabel={activeModelLabel}
              toolsUsed={toolsUsed}
              evidence={evidence}
              usage={lastUsage}
              receipts={activeThread ? threadReceipts : []}
              previewRefreshKey={previewRefresh}
              onOpenPreviews={() => { navigateToPanel("previews"); }}
            />
          </div>
        )}
        {view === "history" && (
          <div className="panel-scroll">
            <div className="panel-inner">
              <div className="panel-head">
                <div className="panel-titles">
                  <h1 className="panel-title">{t("chatHistory")}</h1>
                  <p className="panel-sub">{sessions.length} {t("sessionsCount")}</p>
                </div>
                <div className="panel-actions">
                  <button
                    type="button"
                    className="btn"
                    onClick={() => { openImportWizard(); }}
                    aria-label={t("importWizardOpen")}
                    title={t("importWizardOpen")}
                  >
                    <FolderInput size={16} aria-hidden="true" />
                    {t("importWizardOpen")}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => importFileInputRef.current?.click()}
                    disabled={importing}
                    aria-busy={importing}
                    aria-label={t("importConversation")}
                    title={t("importConversation")}
                  >
                    {importing ? <Spinner /> : <Upload size={16} aria-hidden="true" />}
                    {importing ? t("importingConversation") : t("importConversation")}
                  </button>
                </div>
              </div>
              {importError && (
                <div className="inline-alert error" role="alert" style={{ marginBottom: "1rem", alignItems: "flex-start" }}>
                  <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow">
                    <strong>{t("importFailedTitle")}</strong>
                    <span dir="auto" style={{ overflowWrap: "anywhere" }}>{importError}</span>
                  </div>
                  {pendingImportFile && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => { void importConversation(pendingImportFile); }}
                      disabled={importing}
                    >
                      {importing ? <Spinner /> : <RefreshCw size={16} aria-hidden="true" />} {t("retry")}
                    </button>
                  )}
                </div>
              )}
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
        {view === "plans" && <PlansPanel notify={notify} />}
        {view === "skills" && <SkillsPanel notify={notify} />}
        {view === "bots" && (
          <BotsPanel
            notify={notify}
            openCreateSignal={botCreateSignal}
            onCreateSignalHandled={handleBotCreateSignal}
            onBotsChanged={syncBots}
          />
        )}
        {view === "rooms" && (
          <RoomsPanel
            bots={bots}
            activeRoomId={activeRoomId}
            onActiveRoomChange={setActiveRoomId}
            createSignal={roomCreateSignal}
            onRoomsChanged={setRooms}
            notify={notify}
          />
        )}
        {view === "previews" && <PreviewsPanel sessionId={sessionId} refreshKey={previewRefresh} />}
        {view === "insights" && <InsightsPanel />}
        {view === "plugins" && <PluginsPanel notify={notify} />}
        {view === "connections" && <ConnectionsPanel notify={notify} />}
        {view === "memory" && <MemoryPanel notify={notify} />}
        {view === "learning" && <LearningPanel notify={notify} />}
        {view === "bench" && <BenchPanel notify={notify} />}
        {view === "access" && <AccessPanel notify={notify} />}
        {view === "models" && <ModelsPanel notify={notify} onChanged={() => { refreshModels(); refreshSystem(); }} />}
        {view === "tools" && <ToolsPanel notify={notify} />}
        {view === "media" && <MediaPanel notify={notify} />}
        {view === "design" && (
          <DesignSystemPanel theme={resolvedTheme} accent={settings?.accent || "cyan"} />
        )}
        {view === "settings" && (
          <div className="settings-overlay">
            <section className="settings-frame" aria-label={t("settings")}>
              <button
                type="button"
                className="settings-overlay-close"
                onClick={closeSettings}
                aria-label={t("close")}
                title={t("close")}
              >
                <X size={18} aria-hidden="true" />
              </button>
              <SettingsPanel
                settings={settings} system={system} workspace={workspace} dataDir={dataDir} notify={notify}
                models={modelsData?.models} providers={modelsData?.providers} group={settingsGroup} onGroupChange={setSettingsGroup}
                onSaved={(s) => { applySettings(s); refreshSystem(); refreshModels(); }}
                onOpenDesign={() => { setView("design"); }}
                onOpenImport={() => { openImportWizard(); }}
              />
            </section>
          </div>
        )}
        </div>
      </main>

      <TerminalPanel
        open={terminalOpen}
        tree={terminalTree}
        onTreeChanged={setTerminalTree}
        onClose={() => setTerminalOpen(false)}
        notify={notify}
      />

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

      <input
        ref={importFileInputRef}
        type="file"
        accept=".json,application/json"
        hidden
        aria-label={t("importConversation")}
        disabled={importing}
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (!file) return;
          setPendingImportFile(file);
          void importConversation(file);
        }}
      />

      <ImportWizard
        open={importWizardOpen}
        onClose={() => setImportWizardOpen(false)}
        notify={notify}
        onApplied={() => { refreshSystem(); refreshSessions(); refreshModels(); }}
      />

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} actions={commandActions} />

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
