import { useCallback, useEffect, useMemo, useState } from "react";
import { CalendarClock, CheckCircle2, Clock, History, Pause, Play, Plus, RefreshCw, Trash2, XCircle, Zap } from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { RunInfo, TaskInfo } from "../types";
import { ErrorState, SkeletonCards, Spinner } from "../components/ui";

type Notify = (msg: string, isError?: boolean) => void;
type Filter = "all" | "active" | "paused" | "done";

export default function TasksPanel({ notify }: { notify: Notify }) {
  const { t, lang } = useI18n();
  const [tasks, setTasks] = useState<TaskInfo[]>([]);
  const [runs, setRuns] = useState<RunInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [pollError, setPollError] = useState(false);
  const [showForm, setShowForm] = useState(false);
  const [busy, setBusy] = useState<number | "new" | null>(null);
  const [openRun, setOpenRun] = useState<number | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [form, setForm] = useState({ name: "", prompt: "", schedule_type: "interval", schedule_expr: "300", notify: true });

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const data = await api.tasks();
      setTasks(data.tasks);
      setRuns(data.runs);
      setLoadError("");
      setPollError(false);
    } catch (e) {
      if (silent) setPollError(true);
      else setLoadError((e as Error).message);
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(() => load(true), 5000);
    return () => clearInterval(timer);
  }, [load]);

  const fmt = (ts: number | null | undefined) => {
    if (!ts) return t("never");
    try {
      return new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : "en", { dateStyle: "medium", timeStyle: "short" }).format(new Date(ts * 1000));
    } catch { return new Date(ts * 1000).toLocaleString(); }
  };

  const create = async () => {
    if (!form.prompt.trim() || !form.schedule_expr.trim() || busy === "new") return;
    setBusy("new");
    try {
      await api.createTask({ ...form, name: form.name.trim() || form.prompt.trim().slice(0, 30), schedule_expr: form.schedule_expr.trim() });
      notify(t("taskCreated"));
      setForm({ name: "", prompt: "", schedule_type: "interval", schedule_expr: "300", notify: true });
      setShowForm(false);
      await load(true);
    } catch (e) { notify((e as Error).message, true); } finally { setBusy(null); }
  };

  const act = async (id: number, action: "pause" | "resume" | "run" | "delete") => {
    if (action === "delete" && !window.confirm(t("deleteTaskConfirm"))) return;
    setBusy(id);
    try {
      if (action === "pause") await api.pauseTask(id);
      else if (action === "resume") await api.resumeTask(id);
      else if (action === "run") { await api.runTaskNow(id); notify(t("taskRunDone")); }
      else await api.deleteTask(id);
      await load(true);
    } catch (e) { notify((e as Error).message, true); } finally { setBusy(null); }
  };

  const statusBadge = (s: string) => {
    const cls = s === "active" ? "badge-ok" : s === "paused" ? "badge-warn" : s === "failed" ? "badge-danger" : "badge-accent";
    const label = s === "active" ? t("activeStatus") : s === "paused" ? t("paused") : s === "failed" ? t("failedStatus") : s === "running" ? t("running") : t("completed");
    return <span className={`badge ${cls}`}>{label}</span>;
  };

  const counts = useMemo(() => ({
    all: tasks.length,
    active: tasks.filter((x) => x.status === "active").length,
    paused: tasks.filter((x) => x.status === "paused").length,
    done: tasks.filter((x) => x.status === "completed" || x.status === "failed").length,
  }), [tasks]);

  const visibleTasks = useMemo(() => tasks.filter((x) => {
    if (filter === "all") return true;
    if (filter === "active") return x.status === "active";
    if (filter === "paused") return x.status === "paused";
    return x.status === "completed" || x.status === "failed";
  }), [filter, tasks]);

  const filters: { id: Filter; label: string; count: number }[] = [
    { id: "all", label: t("filterAll"), count: counts.all },
    { id: "active", label: t("filterActive"), count: counts.active },
    { id: "paused", label: t("filterPaused"), count: counts.paused },
    { id: "done", label: t("filterDone"), count: counts.done },
  ];

  return (
    <div className="panel-scroll">
      <div className="panel-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <h1 className="panel-title">{t("tasks")}</h1>
            <p className="panel-sub">{t("tasksScheduled")}</p>
          </div>
          <div className="panel-actions">
            <button type="button" className="btn" onClick={() => load()} disabled={loading} aria-label={t("refresh")}>
              <RefreshCw size={15} className={loading ? "spin" : ""} aria-hidden="true" /> {t("refresh")}
            </button>
            <button type="button" className="btn btn-primary" onClick={() => setShowForm((v) => !v)} aria-expanded={showForm}>
              <Plus size={16} aria-hidden="true" /> {t("createTask")}
            </button>
          </div>
        </div>

        {showForm && (
          <div className="card fade-in" style={{ marginBottom: "1.2rem", display: "grid", gap: "0.8rem" }}>
            <div className="field-row-2">
              <div className="field">
                <label className="label" htmlFor="task-name">{t("taskName")} <span style={{ fontWeight: 400 }}>({t("optional")})</span></label>
                <input id="task-name" className="input" value={form.name} maxLength={80} onChange={(e) => setForm({ ...form, name: e.target.value })} />
              </div>
              <div className="field">
                <label className="label" htmlFor="task-type">{t("scheduleType")}</label>
                <select id="task-type" className="select" value={form.schedule_type} onChange={(e) => setForm({ ...form, schedule_type: e.target.value })}>
                  <option value="interval">{t("interval")}</option>
                  <option value="cron">{t("cron")}</option>
                  <option value="once">{t("once")}</option>
                </select>
              </div>
            </div>
            <div className="field">
              <label className="label" htmlFor="task-expr">{t("scheduleExpr")} <span style={{ color: "var(--danger)" }}>*</span></label>
              <input id="task-expr" className="input mono" dir="ltr" required aria-required="true" placeholder={form.schedule_type === "cron" ? "0 9 * * *" : form.schedule_type === "once" ? String(Math.floor(Date.now() / 1000) + 3600) : "300"} value={form.schedule_expr} onChange={(e) => setForm({ ...form, schedule_expr: e.target.value })} />
            </div>
            <div className="field">
              <label className="label" htmlFor="task-prompt">{t("taskPrompt")} <span style={{ color: "var(--danger)" }}>*</span></label>
              <textarea id="task-prompt" className="textarea" dir="auto" required aria-required="true" value={form.prompt} onChange={(e) => setForm({ ...form, prompt: e.target.value })} />
            </div>
            <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
              <button type="button" className="btn btn-primary" disabled={busy === "new" || !form.prompt.trim() || !form.schedule_expr.trim()} onClick={create}>
                {busy === "new" ? <Spinner /> : <CalendarClock size={15} aria-hidden="true" />}
                {busy === "new" ? t("creating") : t("createTask")}
              </button>
              <button type="button" className="btn" onClick={() => setShowForm(false)} disabled={busy === "new"}>{t("cancel")}</button>
            </div>
          </div>
        )}

        {pollError && (
          <div className="inline-alert warn" role="status" style={{ marginBottom: "0.9rem", alignItems: "center" }}>
            <div className="grow">{t("reconnecting")}</div>
            <button type="button" className="btn btn-sm" onClick={() => load(true)}><RefreshCw size={13} aria-hidden="true" /> {t("retry")}</button>
          </div>
        )}

        {loading && tasks.length === 0 ? (
          <div style={{ marginBottom: "1.6rem" }}><SkeletonCards count={2} lines={3} /></div>
        ) : loadError && tasks.length === 0 ? (
          <div style={{ marginBottom: "1.6rem" }}><ErrorState message={loadError} onRetry={() => load()} /></div>
        ) : tasks.length === 0 ? (
          <div className="empty-state" style={{ marginBottom: "1.6rem" }}>
            <CalendarClock size={28} aria-hidden="true" />
            <strong>{t("noTasks")}</strong>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => setShowForm(true)}>
              <Plus size={14} aria-hidden="true" /> {t("createTask")}
            </button>
          </div>
        ) : (
          <>
            <div className="filter-tabs" role="group" aria-label={t("status")}>
              {filters.map((f) => (
                <button key={f.id} type="button" className="filter-tab" aria-pressed={filter === f.id} onClick={() => setFilter(f.id)}>
                  {f.label} <span style={{ opacity: 0.7 }}>{f.count}</span>
                </button>
              ))}
            </div>
            {visibleTasks.length === 0 ? (
              <div className="empty-state" style={{ marginBottom: "1.6rem" }}>{t("noTasks")}</div>
            ) : (
              <div style={{ display: "grid", gap: "0.7rem", marginBottom: "1.6rem" }}>
                {visibleTasks.map((task) => (
                  <div key={task.id} className="card card-interactive" style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.55rem", flexWrap: "wrap" }}>
                      {task.status === "active" ? <Clock size={16} color="var(--accent)" aria-hidden="true" /> : task.status === "failed" ? <XCircle size={16} color="var(--danger)" aria-hidden="true" /> : <CheckCircle2 size={16} color="var(--text-muted)" aria-hidden="true" />}
                      <strong style={{ fontSize: "0.98rem" }}>{task.name}</strong>
                      {statusBadge(task.status)}
                      <span className="badge mono" dir="ltr">{task.schedule_type === "interval" ? `${task.schedule_expr}s` : task.schedule_expr}</span>
                      <div style={{ flex: 1 }} />
                      {task.status === "active" && (
                        <button type="button" className="btn btn-sm" disabled={busy === task.id} onClick={() => act(task.id, "pause")}>
                          <Pause size={13} aria-hidden="true" /> {t("pause")}
                        </button>
                      )}
                      {(task.status === "paused" || task.status === "failed") && (
                        <button type="button" className="btn btn-sm" disabled={busy === task.id} onClick={() => act(task.id, "resume")}>
                          <Play size={13} aria-hidden="true" /> {t("resume")}
                        </button>
                      )}
                      <button type="button" className="btn btn-sm" disabled={busy === task.id} onClick={() => act(task.id, "run")}>
                        <Zap size={13} aria-hidden="true" /> {t("runNow")}
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm btn-danger btn-icon"
                        disabled={busy === task.id}
                        onClick={() => act(task.id, "delete")}
                        aria-label={`${t("delete")}: ${task.name}`}
                        title={t("delete")}
                      >
                        {busy === task.id ? <Spinner /> : <Trash2 size={13} aria-hidden="true" />}
                      </button>
                    </div>
                    <div style={{ fontSize: "0.87rem", color: "var(--text-muted)", whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{task.prompt}</div>
                    <div style={{ display: "flex", gap: "1rem", flexWrap: "wrap", fontSize: "0.76rem", color: "var(--text-faint)" }}>
                      <span>{t("nextRun")}: {fmt(task.next_run_at)}</span>
                      <span>{t("lastRun")}: {fmt(task.last_run_at)}</span>
                      <span>{t("runs")}: {task.run_count}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        <h2 className="section-title" style={{ marginTop: 0 }}>
          <History size={17} color="var(--accent)" aria-hidden="true" /> {t("taskHistory")}
        </h2>
        {runs.length === 0 ? (
          <div className="empty-state">{t("noRuns")}</div>
        ) : (
          <div style={{ display: "grid", gap: "0.5rem" }}>
            {runs.map((run) => (
              <div key={run.id} className="card" style={{ padding: "0.7rem 0.9rem" }}>
                <button
                  type="button"
                  aria-expanded={openRun === run.id}
                  style={{ display: "flex", alignItems: "center", gap: "0.5rem", width: "100%", background: "transparent", border: "none", color: "var(--text)", textAlign: "start", flexWrap: "wrap", padding: 0 }}
                  onClick={() => setOpenRun(openRun === run.id ? null : run.id)}
                >
                  <span style={{ fontWeight: 700, fontSize: "0.87rem" }}>{tasks.find((x) => x.id === run.task_id)?.name || `#${run.task_id}`}</span>
                  {statusBadge(run.status)}
                  <span style={{ fontSize: "0.76rem", color: "var(--text-faint)" }}>{fmt(run.finished_at || run.started_at)}</span>
                </button>
                {openRun === run.id && (
                  <div style={{ marginTop: "0.5rem" }} className="fade-in">
                    {run.error && <div className="inline-alert error" role="alert" style={{ marginBottom: "0.4rem" }}>{run.error}</div>}
                    <pre className="pre-block" dir="auto">{run.output || "—"}</pre>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
