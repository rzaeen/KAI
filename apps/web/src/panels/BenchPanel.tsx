import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  Activity, AlertTriangle, CheckCircle2, Clock, Play, RefreshCw, XCircle,
} from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { BenchResult, BenchRunRecord, BenchRunResponse, BenchSuite, BenchTask } from "../types";
import { ErrorState, SkeletonCards, Spinner } from "../components/ui";
import IconTile from "../components/IconTile";
import { formatPreviewTime } from "../lib/previews";

type Notify = (msg: string, isError?: boolean) => void;
type BenchMode = "mock" | "live";

function normalizeSuite(raw: unknown): BenchSuite | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = typeof item.id === "string" ? item.id : "";
  if (!id) return null;
  const tasks: BenchTask[] = Array.isArray(item.tasks)
    ? item.tasks.filter((task): task is Record<string, unknown> => Boolean(task && typeof task === "object")).map((task) => ({
      id: typeof task.id === "string" ? task.id : "",
      name: typeof task.name === "string" ? task.name : "",
      category: typeof task.category === "string" ? task.category : "",
      prompt: typeof task.prompt === "string" ? task.prompt : "",
      validator: typeof task.validator === "string" ? task.validator : "",
    })).filter((task) => task.id)
    : [];
  return {
    id,
    name: typeof item.name === "string" ? item.name : id,
    description: typeof item.description === "string" ? item.description : "",
    categories: Array.isArray(item.categories) ? item.categories.map(String) : [],
    tasks,
  };
}

function normalizeResult(raw: unknown): BenchResult | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = typeof item.id === "string" ? item.id : "";
  if (!id) return null;
  return {
    id,
    name: typeof item.name === "string" ? item.name : id,
    category: typeof item.category === "string" ? item.category : "",
    prompt: typeof item.prompt === "string" ? item.prompt : "",
    mock: Boolean(item.mock),
    output: typeof item.output === "string" ? item.output : "",
    passed: Boolean(item.passed),
    validator: typeof item.validator === "string" ? item.validator : "",
    detail: typeof item.detail === "string" ? item.detail : "",
    error: typeof item.error === "string" ? item.error : null,
    duration_ms: item.duration_ms !== undefined && item.duration_ms !== null && Number.isFinite(Number(item.duration_ms)) ? Number(item.duration_ms) : null,
  };
}

function normalizeRun(raw: unknown): BenchRunRecord | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = Number(item.id);
  if (!Number.isFinite(id)) return null;
  return {
    id,
    suite: typeof item.suite === "string" ? item.suite : "local",
    model: typeof item.model === "string" ? item.model : "",
    score: Number.isFinite(Number(item.score)) ? Number(item.score) : 0,
    passed: Number(item.passed) || 0,
    total: Number(item.total) || 0,
    duration_ms: Number(item.duration_ms) || 0,
    cost_usd: item.cost_usd !== undefined && item.cost_usd !== null && Number.isFinite(Number(item.cost_usd)) ? Number(item.cost_usd) : null,
    results: Array.isArray(item.results) ? item.results.map(normalizeResult).filter((r): r is BenchResult => r !== null) : [],
    created_at: Number(item.created_at) || 0,
  };
}

function normalizeRunResponse(raw: unknown): BenchRunResponse {
  const item = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  const results = Array.isArray(item.results) ? item.results.map(normalizeResult).filter((r): r is BenchResult => r !== null) : [];
  const comp = item.comparison && typeof item.comparison === "object" ? item.comparison as Record<string, unknown> : null;
  return {
    ok: Boolean(item.ok ?? true),
    run_id: Number.isFinite(Number(item.run_id)) ? Number(item.run_id) : undefined,
    suite: typeof item.suite === "string" ? item.suite : "local",
    mock: Boolean(item.mock),
    model: typeof item.model === "string" ? item.model : "",
    score: Number.isFinite(Number(item.score)) ? Number(item.score) : 0,
    passed: Number(item.passed) || 0,
    total: Number(item.total) || 0,
    duration_ms: Number(item.duration_ms) || 0,
    cost_usd: item.cost_usd !== undefined && item.cost_usd !== null && Number.isFinite(Number(item.cost_usd)) ? Number(item.cost_usd) : null,
    results,
    comparison: comp ? {
      previous_run_id: Number(comp.previous_run_id) || 0,
      previous_score: Number.isFinite(Number(comp.previous_score)) ? Number(comp.previous_score) : 0,
      delta: Number.isFinite(Number(comp.delta)) ? Number(comp.delta) : 0,
      regression: Boolean(comp.regression),
      regressed_tasks: Array.isArray(comp.regressed_tasks) ? comp.regressed_tasks.map(String) : [],
    } : null,
  };
}

function scorePercent(score: number): string {
  return `${Math.round((Number.isFinite(score) ? score : 0) * 100)}%`;
}

function formatDuration(ms: number): string {
  const n = Number.isFinite(ms) ? Math.max(0, ms) : 0;
  if (n < 1000) return `${Math.round(n)} ms`;
  return `${(n / 1000).toFixed(2)} s`;
}

export default function BenchPanel({ notify }: { notify: Notify }) {
  const { t, lang } = useI18n();
  const tRef = useRef(t); tRef.current = t;
  const suitesReqRef = useRef(0);
  const runsReqRef = useRef(0);
  const [suites, setSuites] = useState<BenchSuite[]>([]);
  const [suitesLoading, setSuitesLoading] = useState(true);
  const [suitesError, setSuitesError] = useState("");
  const [selectedSuite, setSelectedSuite] = useState("");
  const [limit, setLimit] = useState("");
  const [limitError, setLimitError] = useState("");
  const [mode, setMode] = useState<BenchMode>("mock");
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState("");
  const [result, setResult] = useState<BenchRunResponse | null>(null);
  const [runs, setRuns] = useState<BenchRunRecord[]>([]);
  const [runsLoading, setRunsLoading] = useState(true);
  const [runsError, setRunsError] = useState("");
  const [expandedRunId, setExpandedRunId] = useState<number | null>(null);

  const loadSuites = useCallback(async () => {
    if (typeof api.benchSuites !== "function") return;
    const requestId = ++suitesReqRef.current;
    setSuitesLoading(true);
    setSuitesError("");
    try {
      const res = await api.benchSuites();
      if (requestId !== suitesReqRef.current) return;
      const list = Array.isArray(res?.suites) ? res.suites.map(normalizeSuite).filter((s): s is BenchSuite => s !== null) : [];
      setSuites(list);
      setSelectedSuite((prev) => (prev && list.some((s) => s.id === prev) ? prev : list[0]?.id || ""));
    } catch (e) {
      if (requestId !== suitesReqRef.current) return;
      setSuitesError((e as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === suitesReqRef.current) setSuitesLoading(false);
    }
  }, []);

  const loadRuns = useCallback(async (silent = false) => {
    if (typeof api.benchRuns !== "function") return;
    const requestId = ++runsReqRef.current;
    if (!silent) setRunsLoading(true);
    setRunsError("");
    try {
      const res = await api.benchRuns(20);
      if (requestId !== runsReqRef.current) return;
      setRuns(Array.isArray(res?.runs) ? res.runs.map(normalizeRun).filter((r): r is BenchRunRecord => r !== null) : []);
    } catch (e) {
      if (requestId !== runsReqRef.current) return;
      setRunsError((e as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === runsReqRef.current) setRunsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSuites();
    void loadRuns();
    return () => { suitesReqRef.current += 1; runsReqRef.current += 1; };
  }, [loadRuns, loadSuites]);

  const activeSuite = suites.find((suite) => suite.id === selectedSuite) || suites[0] || null;

  const run = async (event?: FormEvent) => {
    event?.preventDefault();
    if (running) return;
    if (!selectedSuite) return;
    let parsedLimit: number | undefined;
    if (limit.trim()) {
      const value = Number(limit);
      if (!Number.isInteger(value) || value < 1) {
        setLimitError(t("benchLimitInvalid"));
        return;
      }
      parsedLimit = value;
    }
    setLimitError("");
    setRunError("");
    setRunning(true);
    try {
      if (typeof api.benchRun !== "function") throw new Error(t("errorOccurred"));
      const res = await api.benchRun({
        suite: selectedSuite,
        mock: mode === "mock",
        ...(parsedLimit !== undefined ? { limit: parsedLimit } : {}),
      });
      const normalized = normalizeRunResponse(res);
      setResult(normalized);
      notify(t("saved"));
      await loadRuns(true);
    } catch (e) {
      const message = (e as Error).message || t("errorOccurred");
      setRunError(message);
      notify(message, true);
    } finally {
      setRunning(false);
    }
  };

  const renderResult = (data: BenchRunResponse, title: string) => (
    <section className="bench-result" aria-labelledby="bench-result-title">
      <div className="bench-result-head">
        <h2 id="bench-result-title" className="skill-section-title"><Activity size={18} aria-hidden="true" /> {title}</h2>
        <div className="skill-chip-row">
          <span className="badge badge-accent">{data.suite}</span>
          <span className="badge">{data.mock ? t("benchMockBadge") : t("benchLiveBadge")}</span>
          {data.model && <span className="badge mono" dir="ltr">{data.model}</span>}
          {data.run_id !== undefined && <span className="badge mono" dir="ltr">{t("benchRunId")}: #{data.run_id}</span>}
        </div>
      </div>
      <div className="bench-result-grid">
        <div className="bench-stat"><span>{t("benchScore")}</span><strong>{scorePercent(data.score)}</strong><span className="mono" dir="ltr">{data.score.toFixed(4)}</span></div>
        <div className="bench-stat"><span>{t("benchPassed")}</span><strong className="mono" dir="ltr">{data.passed}/{data.total}</strong></div>
        <div className="bench-stat"><span>{t("benchDuration")}</span><strong className="mono" dir="ltr">{formatDuration(data.duration_ms)}</strong></div>
        <div className="bench-stat"><span>{t("benchCost")}</span><strong className="mono" dir="ltr">{data.cost_usd === null || data.cost_usd === undefined ? t("benchCostUnknown") : `$${data.cost_usd.toFixed(4)}`}</strong></div>
      </div>
      <div className="bench-comparison" role="note">
        <h3 className="skill-detail-heading">{t("benchComparisonTitle")}</h3>
        {data.comparison ? (
          <>
            <div className="skill-chip-row">
              <span className="badge mono" dir="ltr">{t("benchComparisonPrevious")}: #{data.comparison.previous_run_id} · {scorePercent(data.comparison.previous_score)}</span>
              <span className="badge mono" dir="ltr">{t("benchComparisonDelta")}: {data.comparison.delta > 0 ? "+" : ""}{data.comparison.delta.toFixed(4)}</span>
              <span className={`badge ${data.comparison.regression ? "badge-danger" : "badge-ok"}`} role="status">
                {data.comparison.regression ? <AlertTriangle size={12} aria-hidden="true" /> : <CheckCircle2 size={12} aria-hidden="true" />}
                {data.comparison.regression ? t("benchRegressionYes") : t("benchRegressionNo")}
              </span>
            </div>
            {data.comparison.regressed_tasks.length > 0 && (
              <p className="field-hint" dir="auto">{t("benchRegressedTasks")}: {data.comparison.regressed_tasks.join("، ")}</p>
            )}
          </>
        ) : (
          <p className="field-hint">{t("benchComparisonNone")}</p>
        )}
      </div>
      <div>
        <h3 className="skill-detail-heading">{t("benchResultsTitle")} <span className="badge">{data.results.length}</span></h3>
        {data.results.length === 0 ? (
          <div className="empty-state learning-empty"><strong>{t("benchResultsEmpty")}</strong></div>
        ) : (
          <div className="bench-task-list">
            {data.results.map((item) => (
              <article key={item.id} className="bench-task">
                <div className="bench-task-head">
                  <span className={`badge ${item.passed ? "badge-ok" : "badge-danger"}`} role="status">
                    {item.passed ? <CheckCircle2 size={12} aria-hidden="true" /> : <XCircle size={12} aria-hidden="true" />}
                    {item.passed ? t("benchTaskPassed") : t("benchTaskFailed")}
                  </span>
                  <strong dir="auto">{item.name}</strong>
                  <span className="badge mono" dir="ltr">{item.category}</span>
                  {item.mock && <span className="badge">{t("benchMockBadge")}</span>}
                  {typeof item.duration_ms === "number" && (
                    <span className="badge mono" dir="ltr"><Clock size={12} aria-hidden="true" /> {formatDuration(item.duration_ms)}</span>
                  )}
                </div>
                <p className="field-hint" dir="auto"><strong>{t("benchTaskDetail")}:</strong> {item.detail || "—"}</p>
                {item.error && (
                  <div className="inline-alert error" role="alert">
                    <AlertTriangle size={14} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                    <div className="grow"><span dir="auto">{item.error}</span></div>
                  </div>
                )}
                <details className="memory-evidence-details">
                  <summary>{t("benchTaskOutput")} · {t("benchTaskValidator")}</summary>
                  <p className="field-hint" dir="auto">{t("benchTaskPrompt")}: {item.prompt}</p>
                  <p className="field-hint" dir="auto">{t("benchTaskValidator")}: {item.validator}</p>
                  <pre className="bench-task-output" dir="auto">{item.output || "—"}</pre>
                </details>
              </article>
            ))}
          </div>
        )}
      </div>
    </section>
  );

  return (
    <div className="panel-scroll">
      <div className="panel-inner bench-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <div className="learning-head-title">
              <IconTile icon={Activity} size={18} />
              <h1 className="panel-title" style={{ margin: 0 }}>{t("benchTitle")}</h1>
            </div>
            <p className="panel-sub" style={{ marginTop: "0.35rem" }}>{t("benchSub")}</p>
          </div>
          <div className="panel-actions">
            <button type="button" className="btn" onClick={() => { void loadSuites(); void loadRuns(); }} disabled={suitesLoading || runsLoading} aria-label={t("refresh")} title={t("refresh")}>
              {suitesLoading || runsLoading ? <Spinner /> : <RefreshCw size={15} aria-hidden="true" />} {t("refresh")}
            </button>
          </div>
        </div>

        <div className="bench-layout">
          <section className="card settings-card" aria-labelledby="bench-suites-title">
            <div className="settings-section-head">
              <IconTile icon={Activity} size={18} />
              <div className="settings-section-head-text">
                <h2 id="bench-suites-title">{t("benchSuitesTitle")}</h2>
                <p className="settings-section-sub">{t("benchTasksTitle")}</p>
              </div>
            </div>
            {suitesLoading && suites.length === 0 ? (
              <SkeletonCards count={1} lines={3} />
            ) : suitesError && suites.length === 0 ? (
              <ErrorState message={suitesError} onRetry={() => { void loadSuites(); }} />
            ) : suites.length === 0 ? (
              <div className="empty-state learning-empty"><Activity size={24} aria-hidden="true" /><strong>{t("benchSuitesEmpty")}</strong></div>
            ) : (
              <>
                {suitesError && <div style={{ marginBottom: "0.6rem" }}><ErrorState message={suitesError} onRetry={() => { void loadSuites(); }} /></div>}
                <div className="bench-suite-grid">
                  {suites.map((suite) => (
                    <article key={suite.id} className={`bench-suite-card ${activeSuite?.id === suite.id ? "active" : ""}`.trim()}>
                      <div className="memory-card-head">
                        <strong dir="auto">{suite.name}</strong>
                        <span className="badge mono" dir="ltr">{suite.id}</span>
                        <div style={{ flex: 1 }} />
                        <span className="badge">{suite.tasks.length} {t("benchTaskCount")}</span>
                      </div>
                      {suite.description && <p className="field-hint" dir="auto">{suite.description}</p>}
                      <div className="skill-chip-row">
                        {suite.categories.map((category) => <span key={category} className="badge mono" dir="ltr">{category}</span>)}
                      </div>
                    </article>
                  ))}
                </div>
              </>
            )}
          </section>

          {activeSuite && (
            <section className="card settings-card" aria-labelledby="bench-tasks-title">
              <div className="settings-section-head">
                <IconTile icon={Activity} size={18} />
                <div className="settings-section-head-text">
                  <h2 id="bench-tasks-title">{t("benchTasksTitle")}</h2>
                  <p className="settings-section-sub">{activeSuite.name}</p>
                </div>
              </div>
              <div className="settings-table-wrap">
                <table className="settings-table">
                  <thead><tr><th>{t("benchTaskCount")}</th><th>{t("benchTaskCategory")}</th><th>{t("benchTaskPrompt")}</th><th>{t("benchTaskValidator")}</th></tr></thead>
                  <tbody>
                    {activeSuite.tasks.map((task) => (
                      <tr key={task.id}>
                        <td dir="auto"><strong>{task.name}</strong><div className="mono field-hint" dir="ltr">{task.id}</div></td>
                        <td><span className="badge mono" dir="ltr">{task.category}</span></td>
                        <td dir="auto">{task.prompt}</td>
                        <td dir="auto" className="mono">{task.validator}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <section className="card settings-card" aria-labelledby="bench-run-title">
            <div className="settings-section-head">
              <IconTile icon={Activity} size={18} />
              <div className="settings-section-head-text">
                <h2 id="bench-run-title">{t("benchRun")}</h2>
                <p className="settings-section-sub">{t("benchSub")}</p>
              </div>
            </div>
            <form className="bench-controls" noValidate onSubmit={(event) => { void run(event); }}>
              <div className="bench-controls-row">
                <div className="field">
                  <label className="label" htmlFor="bench-suite">{t("benchSuiteLabel")}</label>
                  <select id="bench-suite" className="select" value={selectedSuite} disabled={running || suites.length === 0} onChange={(event) => setSelectedSuite(event.target.value)}>
                    {suites.length === 0 && <option value="">—</option>}
                    {suites.map((suite) => <option key={suite.id} value={suite.id}>{suite.name}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label className="label" htmlFor="bench-limit">{t("benchLimitLabel")}</label>
                  <input
                    id="bench-limit"
                    className="input mono"
                    type="number"
                    min={1}
                    step={1}
                    dir="ltr"
                    value={limit}
                    disabled={running}
                    aria-invalid={Boolean(limitError)}
                    onChange={(event) => { setLimit(event.target.value); if (limitError) setLimitError(""); }}
                  />
                  {limitError ? <div className="field-error" role="alert">{limitError}</div> : <div className="field-hint">{t("benchLimitHint")}</div>}
                </div>
              </div>
              <fieldset className="memory-smart-fieldset">
                <legend className="label">{t("benchModeLegend")}</legend>
                <div className="bench-mode-row">
                  <label className="bench-radio">
                    <input type="radio" name="bench-mode" value="mock" checked={mode === "mock"} disabled={running} onChange={() => setMode("mock")} />
                    {t("benchModeMock")}
                  </label>
                  <label className="bench-radio">
                    <input type="radio" name="bench-mode" value="live" checked={mode === "live"} disabled={running} onChange={() => setMode("live")} />
                    {t("benchModeLive")}
                  </label>
                </div>
              </fieldset>
              {mode === "live" && (
                <p className="inline-alert warn" role="note">
                  <AlertTriangle size={15} aria-hidden="true" />
                  <span>{t("benchLiveWarning")}</span>
                </p>
              )}
              {runError && (
                <div className="inline-alert error" role="alert">
                  <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow"><strong>{t("benchRunFailed")}</strong><span dir="auto">{runError}</span></div>
                </div>
              )}
              <div>
                <button type="submit" className="btn btn-primary" disabled={running || suitesLoading || !activeSuite}>
                  {running ? <Spinner /> : <Play size={15} aria-hidden="true" />} {running ? t("benchRunning") : t("benchRun")}
                </button>
              </div>
            </form>
          </section>

          {runError && result && (
            <div className="inline-alert error" role="alert">
              <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow"><span dir="auto">{runError}</span></div>
            </div>
          )}
          {result && renderResult(result, t("benchResultTitle"))}

          <section className="card settings-card" aria-labelledby="bench-history-title">
            <div className="settings-section-head">
              <IconTile icon={Clock} size={18} />
              <div className="settings-section-head-text">
                <h2 id="bench-history-title">{t("benchHistoryTitle")}</h2>
                <p className="settings-section-sub">{t("benchHistoryRun")}</p>
              </div>
            </div>
            {runsLoading && runs.length === 0 ? (
              <p className="memory-smart-loading" role="status"><Spinner /> {t("benchHistoryLoading")}</p>
            ) : runsError && runs.length === 0 ? (
              <ErrorState message={runsError} onRetry={() => { void loadRuns(); }} />
            ) : runs.length === 0 ? (
              <div className="empty-state learning-empty"><Clock size={24} aria-hidden="true" /><strong>{t("benchHistoryEmpty")}</strong></div>
            ) : (
              <>
                {runsError && <div style={{ marginBottom: "0.6rem" }}><ErrorState message={runsError} onRetry={() => { void loadRuns(); }} /></div>}
                <ul className="bench-history-list">
                  {runs.map((item) => {
                    const expanded = expandedRunId === item.id;
                    return (
                      <li key={item.id} className="bench-history-row">
                        <span className="badge mono" dir="ltr">#{item.id}</span>
                        <span className="badge badge-accent mono" dir="ltr">{item.suite}</span>
                        <strong className="mono" dir="ltr">{scorePercent(item.score)} · {item.passed}/{item.total}</strong>
                        <span className="badge">{item.model === "mock" || !item.model ? t("benchMockBadge") : item.model}</span>
                        <span className="mono" dir="ltr">{formatDuration(item.duration_ms)}</span>
                        {item.created_at ? <span className="memory-history-time"><Clock size={13} aria-hidden="true" /> {formatPreviewTime(item.created_at, lang)}</span> : null}
                        <div style={{ flex: 1 }} />
                        <button type="button" className="btn btn-sm" aria-expanded={expanded} onClick={() => setExpandedRunId(expanded ? null : item.id)}>
                          {t("benchHistoryView")}
                        </button>
                        {expanded && item.results && item.results.length > 0 && (
                          <div className="bench-history-detail">
                            {item.results.map((task) => (
                              <div key={task.id} className="bench-task-head">
                                <span className={`badge ${task.passed ? "badge-ok" : "badge-danger"}`}>
                                  {task.passed ? <CheckCircle2 size={12} aria-hidden="true" /> : <XCircle size={12} aria-hidden="true" />}
                                  {task.passed ? t("benchTaskPassed") : t("benchTaskFailed")}
                                </span>
                                <span dir="auto">{task.name}</span>
                                <span className="badge mono" dir="ltr">{task.category}</span>
                              </div>
                            ))}
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
