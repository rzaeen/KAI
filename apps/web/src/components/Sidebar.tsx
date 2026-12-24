import { useMemo, useState, type ReactNode } from "react";
import {
  BarChart3, Blocks, Brain, BookOpen, Bot, CalendarClock, Cpu, GraduationCap, History, Image as ImageIcon, Images, Languages, Link2,
  MessageSquare, MessageSquarePlus, Moon, Pin, Search, Settings as SettingsIcon, ShieldCheck, Sparkles, Sun, Trash2,
  Workflow, Wrench, X,
} from "lucide-react";
import { useI18n } from "../i18n";
import type { SessionInfo } from "../types";
import { KaiMark } from "./Brand";

export type View = "chat" | "history" | "previews" | "insights" | "plugins" | "tasks" | "plans" | "skills" | "bots" | "connections" | "memory" | "learning" | "access" | "models" | "tools" | "media" | "settings" | "design";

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
    { id: "previews", icon: <Images size={19} aria-hidden="true" />, label: t("previews") },
    { id: "insights", icon: <BarChart3 size={19} aria-hidden="true" />, label: t("insights") },
    { id: "plans", icon: <Workflow size={19} aria-hidden="true" />, label: t("plans") },
    { id: "tasks", icon: <CalendarClock size={19} aria-hidden="true" />, label: t("tasks") },
    { id: "skills", icon: <BookOpen size={19} aria-hidden="true" />, label: t("skills") },
    { id: "bots", icon: <Bot size={19} aria-hidden="true" />, label: t("bots") },
    { id: "connections", icon: <Link2 size={19} aria-hidden="true" />, label: t("connections") },
    { id: "memory", icon: <Brain size={19} aria-hidden="true" />, label: t("memory") },
    { id: "learning", icon: <GraduationCap size={19} aria-hidden="true" />, label: t("learning") },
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
