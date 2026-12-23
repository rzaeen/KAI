import {
  Brain, BookOpen, Bot, CalendarClock, History, MessageSquarePlus, MessagesSquare,
  Settings as SettingsIcon, Sparkles, Wrench, Cpu, Trash2, Moon, Sun, X, Pin, Link2, Workflow,
} from "lucide-react";
import { useI18n } from "../i18n";
import type { SessionInfo } from "../types";
import { KaiMark } from "./Brand";

export type View = "chat" | "history" | "tasks" | "plans" | "skills" | "bots" | "connections" | "memory" | "models" | "tools" | "settings";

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
  onCloseMobile?: () => void;
  version: string;
}

export default function Sidebar(props: Props) {
  const { t } = useI18n();
  const { view, sessions, collapsed = false, pinned = [] } = props;
  // المحادثات المثبتة تظهر أولاً مع بقاء ترتيب الأحدث داخل كل مجموعة
  const ordered = [...sessions].sort((a, b) => Number(pinned.includes(b.id)) - Number(pinned.includes(a.id)));
  const recent = ordered.slice(0, 8);

  const Item = ({ id, icon, label, badge }: { id: View; icon: React.ReactNode; label: string; badge?: string }) => (
    <button
      type="button"
      className={`nav-item ${view === id ? "active" : ""}`}
      onClick={() => props.onView(id)}
      aria-current={view === id ? "page" : undefined}
      title={collapsed ? label : undefined}
    >
      {icon}
      <span className="sidebar-label" style={{ flex: 1 }}>{label}</span>
      {badge && <span className="badge sidebar-badge">{badge}</span>}
    </button>
  );

  return (
    <aside className={`sidebar ${props.open ? "" : "closed"} ${collapsed ? "collapsed" : ""}`} aria-label={t("pages")}>
      <div className="sidebar-head">
        <KaiMark size={34} />
        <div className="sidebar-brand-text" style={{ lineHeight: 1.25, minWidth: 0 }}>
          <div style={{ fontWeight: 800, fontSize: "1.05rem", letterSpacing: 0, whiteSpace: "nowrap" }}>{`KAI · ${t("appName")}`}</div>
          <div className="sidebar-version" style={{ fontSize: "0.68rem", color: "var(--text-faint)" }}>v{props.version}</div>
        </div>
        <div style={{ flex: 1 }} />
        <button
          type="button"
          className="btn btn-ghost btn-icon sidebar-theme"
          onClick={props.onToggleTheme}
          title={t("theme")}
          aria-label={t("theme")}
        >
          {props.theme === "dark" ? <Sun size={16} aria-hidden="true" /> : <Moon size={16} aria-hidden="true" />}
        </button>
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
      </div>

      <div className="sidebar-section sidebar-new" style={{ paddingBottom: "0.5rem" }}>
        <button type="button" className="btn btn-primary" style={{ width: "100%" }} onClick={props.onNewChat} title={collapsed ? t("newChat") : undefined}>
          <MessageSquarePlus size={17} aria-hidden="true" /> <span>{t("newChat")}</span>
        </button>
      </div>

      <div className="sidebar-section">
        <Item id="history" icon={<History size={17} aria-hidden="true" />} label={t("chatHistory")} badge={sessions.length > 0 ? String(sessions.length) : undefined} />
      </div>

      <div className="sidebar-list">
        {recent.length === 0 ? (
          <div className="sidebar-label" style={{ fontSize: "0.76rem", color: "var(--text-faint)", padding: "0.35rem 0.6rem" }}>{t("historyEmpty")}</div>
        ) : recent.map((s) => (
          <div key={s.id} className="session-row">
            <button
              type="button"
              className={`session-item ${s.id === props.currentSessionId && view === "chat" ? "active" : ""}`}
              onClick={() => props.onOpenSession(s.id)}
              title={s.title}
            >
              <MessagesSquare size={14} aria-hidden="true" style={{ flexShrink: 0, opacity: 0.7 }} />
              <span className="title">{s.title}</span>
            </button>
            {props.onTogglePin && (
              <button
                type="button"
                className="btn btn-ghost btn-icon btn-xs session-pin"
                aria-label={`${pinned.includes(s.id) ? t("unpin") : t("pin")}: ${s.title}`}
                title={pinned.includes(s.id) ? t("unpin") : t("pin")}
                aria-pressed={pinned.includes(s.id)}
                onClick={() => props.onTogglePin?.(s.id)}
              >
                <Pin size={12} aria-hidden="true" fill={pinned.includes(s.id) ? "currentColor" : "none"} />
              </button>
            )}
            <button
              type="button"
              className="btn btn-ghost btn-icon btn-xs session-delete"
              aria-label={`${t("deleteSession")}: ${s.title}`}
              title={t("deleteSession")}
              onClick={() => props.onDeleteSession(s.id)}
            >
              <Trash2 size={13} aria-hidden="true" />
            </button>
          </div>
        ))}
      </div>

      <div className="divider" style={{ margin: "0.2rem 0.9rem 0.5rem" }} />

      <nav style={{ padding: "0 0.75rem", display: "flex", flexDirection: "column", gap: "0.15rem", overflowY: "auto", flex: 1 }} aria-label={t("pages")}>
        <button
          type="button"
          className={`nav-item ${props.agentMode ? "active" : ""}`}
          onClick={props.onToggleAgent}
          aria-pressed={props.agentMode}
          title={collapsed ? t("agentMode") : agentMenuHint(props.agentMode, t)}
        >
          <Sparkles size={17} aria-hidden="true" />
          <span className="sidebar-label" style={{ flex: 1 }}>{t("agentMode")}</span>
          <span className={`badge sidebar-badge ${props.agentMode ? "badge-accent" : ""}`}>{props.agentMode ? t("agentOn") : t("agentOff")}</span>
        </button>
        <Item id="tasks" icon={<CalendarClock size={17} aria-hidden="true" />} label={t("tasks")} />
        <Item id="plans" icon={<Workflow size={17} aria-hidden="true" />} label={t("plans")} />
        <Item id="skills" icon={<BookOpen size={17} aria-hidden="true" />} label={t("skills")} />
        <Item id="bots" icon={<Bot size={17} aria-hidden="true" />} label={t("bots")} />
        <Item id="connections" icon={<Link2 size={17} aria-hidden="true" />} label={t("connections")} />
        <Item id="memory" icon={<Brain size={17} aria-hidden="true" />} label={t("memory")} />
        <Item id="models" icon={<Cpu size={17} aria-hidden="true" />} label={t("models")} />
        <Item id="tools" icon={<Wrench size={17} aria-hidden="true" />} label={t("tools")} />
      </nav>

      <div className="sidebar-footer">
        <Item id="settings" icon={<SettingsIcon size={17} aria-hidden="true" />} label={t("settings")} />
        <div className="sidebar-footer-text" style={{ fontSize: "0.68rem", color: "var(--text-faint)", textAlign: "center", marginTop: "0.45rem", lineHeight: 1.5 }}>
          {t("brandTag")}
        </div>
      </div>
    </aside>
  );
}

function agentMenuHint(on: boolean, t: (k: "agentOn" | "agentOff") => string): string {
  return on ? t("agentOn") : t("agentOff");
}
