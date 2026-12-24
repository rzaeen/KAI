import { useMemo, useState, type ReactNode } from "react";
import {
  Activity, AlertTriangle, Archive, ArchiveRestore, BarChart3, Blocks, Brain, BookOpen, Bot, CalendarClock, CheckCircle2, Cpu,
  GraduationCap, History, Image as ImageIcon, Images, Languages, Link2, Loader2, MessageSquare, MessageSquarePlus,
  MessagesSquare, Moon, Pin, Plus, Search, Settings as SettingsIcon, ShieldCheck, Sparkles, Sun, Terminal, Trash2,
  Workflow, Wrench, X, XCircle, type LucideIcon,
} from "lucide-react";
import { useI18n } from "../i18n";
import type { BotInfo, BotThread, RoomSummary, SessionInfo, TerminalTreeResponse } from "../types";
import { KaiMark } from "./Brand";
import { isThreadArchived, normalizeThreadState, threadStateKey, threadStateTone } from "../lib/workspace";

export type View = "chat" | "history" | "rooms" | "previews" | "insights" | "plugins" | "tasks" | "plans" | "skills" | "bots" | "connections" | "memory" | "learning" | "bench" | "access" | "models" | "tools" | "media" | "settings" | "design";

interface Props {
  open: boolean;
  view: View;
  sessions: SessionInfo[];
  currentSessionId: string | null;
  agentMode: boolean;
  theme: "dark" | "light";
  collapsed?: boolean;
  pinned?: string[];
  onTogglePin?: (id: string) => void;
  onView: (v: View) => void;
  onNewChat: () => void;
  onOpenSession: (id: string) => void;
  onDeleteSession: (id: string) => void;
  onToggleAgent: () => void;
  onToggleTheme: () => void;
  onToggleLanguage?: () => void;
  onCloseMobile?: () => void;
  version: string;
  connected?: boolean | null;
  running?: boolean;
  statusText?: string;
  workspace?: {
    bots: BotInfo[];
    threadsByBot: Record<string, BotThread[]>;
    activeThreadId: number | null;
    onOpenThread: (thread: BotThread) => void;
    onCreateThread: (botId: string) => void;
    onArchiveThread: (thread: BotThread) => void;
    onRestoreThread: (thread: BotThread) => void;
    rooms?: RoomSummary[];
    activeRoomId?: number | null;
    onOpenRoom?: (room: RoomSummary) => void;
    onCreateRoom?: () => void;
    terminalTree?: TerminalTreeResponse | null;
    terminalOpen?: boolean;
    onToggleTerminal?: () => void;
  };
}

export default function Sidebar(props: Props) {
  const { t } = useI18n();
  const { view, sessions, collapsed = false, pinned = [] } = props;
  const [sessionQuery, setSessionQuery] = useState("");
  const brandTitle = t("appName") === t("appLatin") ? "KAI" : `KAI · ${t("appName")}`;

  // المثبتة أولاً مع بقاء ترتيب الأحدث داخل كل مجموعة
  const ordered = useMemo(
    () => [...sessions].sort((a, b) => Number(pinned.includes(b.id)) - Number(pinned.includes(a.id))),
    [sessions, pinned],
  );
  const filtered = useMemo(() => {
    const query = sessionQuery.trim().toLowerCase();
    if (!query) return ordered;
    return ordered.filter((session) => session.title.toLowerCase().includes(query));
  }, [ordered, sessionQuery]);
  const pinnedItems = filtered.filter((session) => pinned.includes(session.id));
  const recentItems = filtered.filter((session) => !pinned.includes(session.id));

  const navItems: { id: View; icon: ReactNode; label: string }[] = [
    { id: "chat", icon: <MessageSquare size={19} aria-hidden="true" />, label: t("navChat") },
    { id: "history", icon: <History size={19} aria-hidden="true" />, label: t("navHistory") },
    { id: "rooms", icon: <MessagesSquare size={19} aria-hidden="true" />, label: t("rooms") },
    { id: "previews", icon: <Images size={19} aria-hidden="true" />, label: t("previews") },
    { id: "insights", icon: <BarChart3 size={19} aria-hidden="true" />, label: t("insights") },
    { id: "plans", icon: <Workflow size={19} aria-hidden="true" />, label: t("plans") },
    { id: "tasks", icon: <CalendarClock size={19} aria-hidden="true" />, label: t("tasks") },
    { id: "skills", icon: <BookOpen size={19} aria-hidden="true" />, label: t("skills") },
    { id: "bots", icon: <Bot size={19} aria-hidden="true" />, label: t("bots") },
    { id: "connections", icon: <Link2 size={19} aria-hidden="true" />, label: t("connections") },
    { id: "memory", icon: <Brain size={19} aria-hidden="true" />, label: t("memory") },
    { id: "learning", icon: <GraduationCap size={19} aria-hidden="true" />, label: t("learning") },
    { id: "bench", icon: <Activity size={19} aria-hidden="true" />, label: t("benchTitle") },
    { id: "access", icon: <ShieldCheck size={19} aria-hidden="true" />, label: t("access") },
    { id: "models", icon: <Cpu size={19} aria-hidden="true" />, label: t("models") },
    { id: "tools", icon: <Wrench size={19} aria-hidden="true" />, label: t("tools") },
    { id: "media", icon: <ImageIcon size={19} aria-hidden="true" />, label: t("media") },
    { id: "plugins", icon: <Blocks size={19} aria-hidden="true" />, label: t("plugins") },
  ];

  const railButton = (item: { id: View; icon: ReactNode; label: string }, options?: { withText?: boolean }) => {
    const active = view === item.id;
    return (
      <button
        key={item.id}
        type="button"
        className={`rail-item ${active ? "active" : ""}`.trim()}
        onClick={() => props.onView(item.id)}
        aria-label={item.label}
        title={item.label}
        aria-current={active ? "page" : undefined}
      >
        {item.icon}
        {options?.withText !== false && <span className="sr-only">{item.label}</span>}
      </button>
    );
  };

  const connectionLabel = props.statusText || t("ready");
  const connectionDot = props.running ? "busy" : props.connected === false ? "err" : "ok";


  const threadStateIcon = (state: string): LucideIcon => {
    if (state === "running") return Loader2;
    if (state === "needs") return AlertTriangle;
    if (state === "failed") return XCircle;
    if (state === "archived") return Archive;
    return CheckCircle2;
  };

  const renderSession = (session: SessionInfo) => {
    const isPinned = pinned.includes(session.id);
    return (
      <div key={session.id} className="session-row">
        <button
          type="button"
          className={`session-item ${session.id === props.currentSessionId && view === "chat" ? "active" : ""}`.trim()}
          onClick={() => props.onOpenSession(session.id)}
          title={session.title}
        >
          <span className="session-dot" aria-hidden="true" />
          <span className="title">{session.title}</span>
        </button>
        {props.onTogglePin && (
          <button
            type="button"
            className="btn btn-ghost btn-icon btn-xs session-pin"
            aria-label={`${isPinned ? t("unpin") : t("pin")}: ${session.title}`}
            title={isPinned ? t("unpin") : t("pin")}
            aria-pressed={isPinned}
            onClick={() => props.onTogglePin?.(session.id)}
          >
            <Pin size={12} aria-hidden="true" fill={isPinned ? "currentColor" : "none"} />
          </button>
        )}
        <button
          type="button"
          className="btn btn-ghost btn-icon btn-xs session-delete"
          aria-label={`${t("deleteSession")}: ${session.title}`}
          title={t("deleteSession")}
          onClick={() => props.onDeleteSession(session.id)}
        >
          <Trash2 size={13} aria-hidden="true" />
        </button>
      </div>
    );
  };

  return (
    <>
      <nav className="icon-rail" aria-label={t("pages")}>
        <div className="icon-rail-logo" aria-hidden="true" title="KAI">
          <KaiMark size={27} />
        </div>
        <div className="icon-rail-nav">
          {navItems.map((item) => railButton(item, { withText: item.id !== "history" }))}
        </div>
        <div className="icon-rail-foot">
          {props.workspace?.onToggleTerminal && (
            <button
              type="button"
              className={`rail-item rail-terminal ${props.workspace.terminalOpen ? "active" : ""}`.trim()}
              onClick={props.workspace.onToggleTerminal}
              aria-label={t("terminalToggle")}
              title={t("terminalToggle")}
              aria-pressed={Boolean(props.workspace.terminalOpen)}
            >
              <Terminal size={18} aria-hidden="true" />
            </button>
          )}
          {railButton({ id: "settings", icon: <SettingsIcon size={19} aria-hidden="true" />, label: t("settings") })}
          <button
            type="button"
            className="rail-item rail-theme"
            onClick={props.onToggleTheme}
            title={t("theme")}
            aria-label={t("theme")}
          >
            {props.theme === "dark" ? <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}
          </button>
          {props.onToggleLanguage && (
            <button
              type="button"
              className="rail-item rail-lang"
              onClick={props.onToggleLanguage}
              title={t("language")}
              aria-label={t("language")}
            >
              <Languages size={18} aria-hidden="true" />
            </button>
          )}
        </div>
      </nav>

      <aside
        className={`sidebar ${props.open ? "" : "closed"} ${collapsed ? "collapsed" : ""}`.trim()}
        aria-label={t("pages")}
      >
        <header className="sidebar-head">
          <div className="sidebar-brand-text">
            <div className="sidebar-brand-title">{brandTitle}</div>
            <div className="sidebar-brand-sub">{t("sidebarSubtitle")}</div>
            <div className="sidebar-version">v{props.version}</div>
          </div>
          {props.onCloseMobile && (
            <button
              type="button"
              className="btn btn-ghost btn-icon sidebar-close-mobile"
              onClick={props.onCloseMobile}
              title={t("close")}
              aria-label={t("close")}
            >
              <X size={17} aria-hidden="true" />
            </button>
          )}
        </header>

        <div className="sidebar-new">
          <button type="button" className="btn btn-primary" onClick={props.onNewChat} title={t("newChat")}>
            <MessageSquarePlus size={17} aria-hidden="true" /> <span>{t("newChat")}</span>
          </button>
        </div>

        <div className="sidebar-search">
          <Search size={15} aria-hidden="true" className="sidebar-search-icon" />
          <input
            className="input"
            type="search"
            dir="auto"
            value={sessionQuery}
            placeholder={t("searchSessions")}
            aria-label={t("searchSessions")}
            onChange={(event) => setSessionQuery(event.target.value)}
          />
        </div>

        {props.workspace && (
          <div className="sidebar-workspace">
            <section className="sidebar-ws-section" aria-labelledby="sidebar-ws-bots-title">
              <div className="sidebar-section-label">
                <span id="sidebar-ws-bots-title">{t("workspaceBots")}</span>
                <span>{props.workspace.bots.length}</span>
              </div>
              <div className="ws-bot-list">
                {props.workspace.bots.map((bot) => {
                  const threads = props.workspace?.threadsByBot[bot.id] || [];
                  return (
                    <div key={bot.id} className="ws-bot-group">
                      <div className="ws-bot-head">
                        <span className="ws-bot-avatar" aria-hidden="true"><Bot size={13} /></span>
                        <span className="ws-bot-name" dir="auto">{bot.name}</span>
                        <button
                          type="button"
                          className="btn btn-ghost btn-icon btn-xs ws-bot-add"
                          onClick={() => props.workspace?.onCreateThread(bot.id)}
                          aria-label={`${t("newThread")}: ${bot.name}`}
                          title={t("newThread")}
                        >
                          <Plus size={13} aria-hidden="true" />
                        </button>
                      </div>
                      {threads.length > 0 && (
                        <ul className="ws-thread-list">
                          {threads.map((thread) => {
                            const state = normalizeThreadState(thread.state, isThreadArchived(thread));
                            const StateIcon = threadStateIcon(state);
                            const active = props.workspace?.activeThreadId === thread.id && view === "chat";
                            const label = thread.title || t("threadUntitled");
                            return (
                              <li key={thread.id} className={`ws-thread-row ${active ? "active" : ""}`.trim()}>
                                <button
                                  type="button"
                                  className="thread-item"
                                  onClick={() => props.workspace?.onOpenThread(thread)}
                                  aria-current={active ? "true" : undefined}
                                  title={label}
                                >
                                  <span className={`badge ws-thread-state ${threadStateTone(state)}`.trim()}>
                                    <StateIcon size={11} className={state === "running" ? "spin" : undefined} aria-hidden="true" />
                                    {t(threadStateKey(state))}
                                  </span>
                                  <span className="title" dir="auto">{label}</span>
                                </button>
                                {state === "archived" ? (
                                  <button
                                    type="button"
                                    className="btn btn-ghost btn-icon btn-xs ws-thread-action"
                                    onClick={() => props.workspace?.onRestoreThread(thread)}
                                    aria-label={`${t("unarchiveThread")}: ${label}`}
                                    title={t("unarchiveThread")}
                                  >
                                    <ArchiveRestore size={12} aria-hidden="true" />
                                  </button>
                                ) : (
                                  <button
                                    type="button"
                                    className="btn btn-ghost btn-icon btn-xs ws-thread-action"
                                    onClick={() => props.workspace?.onArchiveThread(thread)}
                                    aria-label={`${t("archiveThread")}: ${label}`}
                                    title={t("archiveThread")}
                                  >
                                    <Archive size={12} aria-hidden="true" />
                                  </button>
                                )}
                              </li>
                            );
                          })}
                        </ul>
                      )}
                    </div>
                  );
                })}
                {props.workspace.bots.length === 0 && <div className="sidebar-empty">{t("threadsEmpty")}</div>}
              </div>
            </section>

            {props.workspace.rooms && (
              <section className="sidebar-ws-section" aria-labelledby="sidebar-ws-rooms-title">
                <div className="sidebar-section-label">
                  <span id="sidebar-ws-rooms-title">{t("workspaceRooms")}</span>
                  {props.workspace.onCreateRoom && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-icon btn-xs"
                      onClick={() => props.workspace?.onCreateRoom?.()}
                      aria-label={t("roomCreate")}
                      title={t("roomCreate")}
                    >
                      <Plus size={13} aria-hidden="true" />
                    </button>
                  )}
                </div>
                {props.workspace.rooms.length === 0 ? (
                  <div className="sidebar-empty">{t("roomsEmpty")}</div>
                ) : (
                  <ul className="ws-room-list">
                    {props.workspace.rooms.map((room) => (
                      <li key={room.id}>
                        <button
                          type="button"
                          className={`room-item ${props.workspace?.activeRoomId === room.id && view === "rooms" ? "active" : ""}`.trim()}
                          onClick={() => props.workspace?.onOpenRoom?.(room)}
                          title={room.title}
                        >
                          <MessagesSquare size={13} aria-hidden="true" />
                          <span className="title" dir="auto">{room.title}</span>
                          {room.members?.length > 0 && <span className="badge">{room.members.length}</span>}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            )}

            {props.workspace.onToggleTerminal && (
              <section className="sidebar-ws-section" aria-labelledby="sidebar-ws-terminals-title">
                <div className="sidebar-section-label">
                  <span id="sidebar-ws-terminals-title">{t("workspaceTerminals")}</span>
                </div>
                <button
                  type="button"
                  className={`sidebar-terminal-toggle ${props.workspace.terminalOpen ? "active" : ""}`.trim()}
                  onClick={props.workspace.onToggleTerminal}
                  aria-expanded={Boolean(props.workspace.terminalOpen)}
                  aria-label={t("terminalToggle")}
                >
                  <Terminal size={14} aria-hidden="true" />
                  <span>{t("terminalPanelTitle")}</span>
                  {(() => {
                    const count = (props.workspace.terminalTree?.devices || [])
                      .reduce((sum, device) => sum + (device.folders || []).reduce((n, folder) => n + (folder.sessions?.length || 0), 0), 0);
                    return count > 0 ? <span className="badge">{count}</span> : null;
                  })()}
                </button>
              </section>
            )}
          </div>
        )}

        <button
          type="button"
          className={`nav-item sidebar-history-heading ${view === "history" ? "active" : ""}`.trim()}
          onClick={() => props.onView("history")}
          aria-current={view === "history" ? "page" : undefined}
        >
          <History size={16} aria-hidden="true" />
          <span className="sidebar-label" style={{ flex: 1 }}>{t("chatHistory")}</span>
          {sessions.length > 0 && <span className="badge sidebar-badge">{sessions.length}</span>}
        </button>

        <div className="sidebar-conversations">
          {sessions.length === 0 ? (
            <div className="sidebar-empty">{t("historyEmpty")}</div>
          ) : filtered.length === 0 ? (
            <div className="sidebar-empty">{t("noSessionResults")}</div>
          ) : (
            <>
              {pinnedItems.length > 0 && (
                <section className="sidebar-conv-section" aria-label={t("sidebarPinned")}>
                  <div className="sidebar-section-label">
                    <span>{t("sidebarPinned")}</span>
                    <span>{pinnedItems.length}</span>
                  </div>
                  <div className="sidebar-list">{pinnedItems.map(renderSession)}</div>
                </section>
              )}
              <section className="sidebar-conv-section" aria-label={t("sidebarRecent")}>
                <div className="sidebar-section-label">
                  <span>{t("sidebarRecent")}</span>
                  <span>{recentItems.length}</span>
                </div>
                {recentItems.length === 0 ? (
                  <div className="sidebar-empty">{t("historyEmpty")}</div>
                ) : (
                  <div className="sidebar-list">{recentItems.map(renderSession)}</div>
                )}
              </section>
            </>
          )}
        </div>

        <footer className="sidebar-footer">
          <button
            type="button"
            className={`sidebar-agent-toggle ${props.agentMode ? "on" : ""}`.trim()}
            onClick={props.onToggleAgent}
            aria-pressed={props.agentMode}
            title={props.agentMode ? t("agentOn") : t("agentOff")}
          >
            <Sparkles size={15} aria-hidden="true" />
            <span className="sidebar-agent-label">{t("agentMode")}</span>
            <span className={`badge ${props.agentMode ? "badge-accent" : ""}`.trim()}>
              {props.agentMode ? t("agentOn") : t("agentOff")}
            </span>
          </button>
          <div className="sidebar-connection" role="status" aria-live="polite">
            <span className={`status-dot ${connectionDot}`} aria-hidden="true" />
            <span className="sidebar-connection-text">{connectionLabel}</span>
          </div>
          <div className="sidebar-footer-text">{t("brandTag")}</div>
        </footer>
      </aside>
    </>
  );
}
