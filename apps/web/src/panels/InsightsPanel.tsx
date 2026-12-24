import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  Activity, AlertTriangle, BarChart3, Coins, Cpu, Hash, RefreshCw, Wrench,
} from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { InsightsDay, InsightsModel, InsightsResponse, InsightsTool, InsightsTotals } from "../types";
import { ErrorState, SkeletonCards, Spinner } from "../components/ui";

const DAY_OPTIONS = [7, 30, 90] as const;
type DayRange = typeof DAY_OPTIONS[number];

const DAY_LABEL_KEYS = {
  7: "insightsDays7",
  30: "insightsDays30",
  90: "insightsDays90",
} as const;

function num(value: unknown): number {
  if (typeof value === "number") return Number.isFinite(value) ? value : 0;
  if (typeof value === "string" && value.trim()) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : 0;
  }
  return 0;
}

function nullableNum(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function normalizeInsights(raw: InsightsResponse | undefined, fallbackDays: number): InsightsResponse {
  const source = raw && typeof raw === "object" ? raw : ({} as Partial<InsightsResponse>);
  const totalsRaw = source.totals && typeof source.totals === "object" ? source.totals : ({} as Partial<InsightsTotals>);
  const totals: InsightsTotals = {
    runs: num(totalsRaw.runs),
    tokens: num(totalsRaw.tokens),
    prompt_tokens: num(totalsRaw.prompt_tokens),
    completion_tokens: num(totalsRaw.completion_tokens),
    known_cost_usd: num(totalsRaw.known_cost_usd),
    unknown_cost_runs: num(totalsRaw.unknown_cost_runs),
  };
  const byDay: InsightsDay[] = Array.isArray(source.by_day)
    ? source.by_day
      .filter((item): item is InsightsDay => Boolean(item && typeof item === "object"))
      .map((item) => ({
        date: typeof item.date === "string" ? item.date : String(item.date ?? ""),
        runs: num(item.runs),
        tokens: num(item.tokens),
        cost_usd: nullableNum(item.cost_usd),
      }))
    : [];
  const byModel: InsightsModel[] = Array.isArray(source.by_model)
    ? source.by_model
      .filter((item): item is InsightsModel => Boolean(item && typeof item === "object"))
      .map((item) => ({
        model: typeof item.model === "string" ? item.model : String(item.model ?? ""),
        runs: num(item.runs),
        tokens: num(item.tokens),
        cost_usd: nullableNum(item.cost_usd),
      }))
    : [];
  const byTool: InsightsTool[] = Array.isArray(source.by_tool)
    ? source.by_tool
      .filter((item): item is InsightsTool => Boolean(item && typeof item === "object"))
      .map((item) => ({
        tool: typeof item.tool === "string" ? item.tool : String(item.tool ?? ""),
        calls: num(item.calls),
      }))
    : [];
  return {
    days: typeof source.days === "number" && Number.isFinite(source.days) ? source.days : fallbackDays,
    totals,
    by_day: byDay,
    by_model: byModel,
    by_tool: byTool,
  };
}

function formatNumber(value: number, lang: "ar" | "en"): string {
  try {
    return new Intl.NumberFormat(lang === "ar" ? "ar-u-nu-latn" : "en").format(value);
  } catch {
    return String(value);
  }
}

function formatCompact(value: number): string {
  try {
    return new Intl.NumberFormat("en", {
      notation: "compact",
      maximumFractionDigits: 1,
    }).format(value);
  } catch {
    return String(value);
  }
}

function formatUsd(value: number): string {
  return `$${value.toFixed(4)}`;
}

function parseDay(value: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!match) return null;
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  return Number.isNaN(date.getTime()) ? null : date;
}

function formatDayLabel(value: string, lang: "ar" | "en", short = false): string {
  const date = parseDay(value);
  if (!date) return value;
  if (short) return `${date.getDate()}/${date.getMonth() + 1}`;
  try {
    return new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : "en", { dateStyle: "medium" }).format(date);
  } catch {
    return value;
  }
}

export default function InsightsPanel() {
  const { t, lang } = useI18n();
  const uid = useId();
  const [days, setDays] = useState<DayRange>(7);
  const [data, setData] = useState<InsightsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const reqRef = useRef(0);
  const tRef = useRef(t);
  tRef.current = t;

  const load = useCallback(async (range: number) => {
    const requestId = ++reqRef.current;
    setLoading(true);
    setError("");
    setData(null);
    try {
      if (typeof api.insights !== "function") throw new Error(tRef.current("errorOccurred"));
      const res = await api.insights(range);
      if (requestId !== reqRef.current) return;
      setData(normalizeInsights(res, range));
    } catch (e) {
      if (requestId !== reqRef.current) return;
      setError((e as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === reqRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(days);
  }, [days, load]);

  useEffect(() => () => { reqRef.current += 1; }, []);

  const sortedDays = useMemo(
    () => (data ? [...data.by_day].sort((a, b) => a.date.localeCompare(b.date)) : []),
    [data],
  );

  const totals = data?.totals;
  const isEmpty = Boolean(data) && (
    (totals?.runs ?? 0) === 0
    && (totals?.tokens ?? 0) === 0
    && (totals?.unknown_cost_runs ?? 0) === 0
    && (data?.by_model.length ?? 0) === 0
    && (data?.by_tool.length ?? 0) === 0
    && sortedDays.every((day) => day.runs === 0 && day.tokens === 0)
  );

  const totalDayTokens = sortedDays.reduce((sum, day) => sum + day.tokens, 0);
  const useRunMetric = totalDayTokens <= 0 && (totals?.runs ?? 0) > 0;
  const chartTotalValue = useRunMetric ? sortedDays.reduce((sum, day) => sum + day.runs, 0) : totalDayTokens;
  const dayValue = (day: InsightsDay) => (useRunMetric ? day.runs : day.tokens);
  const maxDayValue = Math.max(1, ...sortedDays.map(dayValue));
  const chartHasData = sortedDays.length > 0 && sortedDays.some((day) => dayValue(day) > 0);

  const allUnknown = Boolean(totals && totals.runs > 0 && totals.unknown_cost_runs >= totals.runs);
  const costIsUnclear = Boolean(totals && (allUnknown || (totals.known_cost_usd === 0 && totals.unknown_cost_runs > 0)));
  const costValue = !totals || costIsUnclear ? t("costUnknown") : formatUsd(totals.known_cost_usd);

  const chartGeometry = () => {
    const width = 640;
    const height = 210;
    const left = 46;
    const right = 12;
    const top = 14;
    const bottom = 34;
    const plotW = width - left - right;
    const plotH = height - top - bottom;
    const count = Math.max(1, sortedDays.length);
    const slot = plotW / count;
    const barWidth = Math.max(2, Math.min(28, slot * 0.62));
    const labelStep = Math.max(1, Math.ceil(sortedDays.length / 6));
    return { width, height, left, right, top, bottom, plotW, plotH, slot, barWidth, labelStep };
  };

  return (
    <div className="panel-scroll">
      <div className="panel-inner insights-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <h1 className="panel-title">{t("insights")}</h1>
            <p className="panel-sub">{t("insightsSub")}</p>
          </div>
          <div className="panel-actions">
            <div className="insights-range" role="group" aria-label={t("insightsRangeLabel")}>
              {DAY_OPTIONS.map((option) => (
                <button
                  key={option}
                  type="button"
                  className={`insights-range-btn ${days === option ? "active" : ""}`.trim()}
                  aria-pressed={days === option}
                  onClick={() => setDays(option)}
                >
                  {t(DAY_LABEL_KEYS[option])}
                </button>
              ))}
            </div>
            <button
              type="button"
              className="btn"
              onClick={() => { void load(days); }}
              disabled={loading}
              aria-label={t("refresh")}
              title={t("refresh")}
            >
              {loading ? <Spinner /> : <RefreshCw size={15} aria-hidden="true" />}
              {t("refresh")}
            </button>
          </div>
        </div>

        {loading && (
          <div className="insights-loading">
            <div className="insights-loading-text" role="status" aria-live="polite">
              <Spinner /> {t("insightsLoading")}
            </div>
            <SkeletonCards count={3} lines={2} />
          </div>
        )}

        {!loading && error && (
          <ErrorState message={error} onRetry={() => { void load(days); }} />
        )}

        {!loading && !error && data && isEmpty && (
          <div className="empty-state">
            <BarChart3 size={28} aria-hidden="true" />
            <strong>{t("insightsEmptyTitle")}</strong>
            <span>{t("insightsEmptyHint")}</span>
          </div>
        )}

        {!loading && !error && data && !isEmpty && totals && (
          <div className="insights-body">
            <div className="insights-stats">
              <article className="insights-stat">
                <span className="insights-stat-icon" aria-hidden="true"><Activity size={18} /></span>
                <div className="insights-stat-text">
                  <span className="insights-stat-label">{t("insightsRuns")}</span>
                  <span className="insights-stat-value">{formatNumber(totals.runs, lang)}</span>
                </div>
              </article>
              <article className="insights-stat">
                <span className="insights-stat-icon" aria-hidden="true"><Hash size={18} /></span>
                <div className="insights-stat-text">
                  <span className="insights-stat-label">{t("insightsTokens")}</span>
                  <span className="insights-stat-value">{formatNumber(totals.tokens, lang)}</span>
                  <span className="insights-stat-sub">
                    {t("insightsPromptShort")}: {formatNumber(totals.prompt_tokens, lang)} · {t("insightsCompletionShort")}: {formatNumber(totals.completion_tokens, lang)}
                  </span>
                </div>
              </article>
              <article className="insights-stat">
                <span className="insights-stat-icon" aria-hidden="true"><Coins size={18} /></span>
                <div className="insights-stat-text">
                  <span className="insights-stat-label">{t("insightsEstimatedCost")}</span>
                  <span className="insights-stat-value">{costValue}</span>
                  <span className="insights-stat-sub" title={t("insightsEstimatedCostHint")}>{t("insightsEstimatedCostNote")}</span>
                </div>
              </article>
              <article className="insights-stat">
                <span className="insights-stat-icon insights-stat-icon-warn" aria-hidden="true"><AlertTriangle size={18} /></span>
                <div className="insights-stat-text">
                  <span className="insights-stat-label">{t("insightsUnknownCostRuns")}</span>
                  <span className="insights-stat-value">{formatNumber(totals.unknown_cost_runs, lang)}</span>
                </div>
              </article>
            </div>

            {totals.unknown_cost_runs > 0 && (
              <div className="inline-alert warn insights-unknown-note" role="status">
                <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <span>{`${t("insightsUnknownCostRuns")}: ${formatNumber(totals.unknown_cost_runs, lang)}`}</span>
                </div>
              </div>
            )}

            <section className="card insights-card" aria-labelledby={`${uid}-chart-title`}>
              <div className="insights-section-head">
                <h2 id={`${uid}-chart-title`} className="insights-section-title">
                  <BarChart3 size={18} aria-hidden="true" /> {t("insightsChartTitle")}
                </h2>
                <span className="badge">{useRunMetric ? t("insightsChartRuns") : t("insightsChartTokens")}</span>
              </div>
              {chartHasData ? (
                <div className="insights-chart-wrap" dir="ltr">
                  {(() => {
                    const geo = chartGeometry();
                    const compactMax = Math.max(1, ...sortedDays.map(dayValue));
                    return (
                      <svg
                        className="insights-chart-svg"
                        viewBox={`0 0 ${geo.width} ${geo.height}`}
                        role="img"
                        aria-label={`${t("insightsChartAria")}: ${t(useRunMetric ? "insightsChartRuns" : "insightsChartTokens")} ${formatNumber(chartTotalValue, lang)}`}
                      >
                        <title>{t("insightsChartAria")}</title>
                        {[0, 0.5, 1].map((ratio) => {
                          const y = geo.top + geo.plotH - ratio * geo.plotH;
                          return (
                            <g key={ratio}>
                              <line
                                x1={geo.left}
                                x2={geo.left + geo.plotW}
                                y1={y}
                                y2={y}
                                className="insights-chart-grid"
                              />
                              <text x={geo.left - 8} y={y + 3} textAnchor="end" className="insights-chart-axis">
                                {formatCompact(compactMax * ratio)}
                              </text>
                            </g>
                          );
                        })}
                        {sortedDays.map((day, index) => {
                          const value = dayValue(day);
                          const height = (value / maxDayValue) * geo.plotH;
                          const x = geo.left + index * geo.slot + (geo.slot - geo.barWidth) / 2;
                          const y = geo.top + geo.plotH - height;
                          const showLabel = index % geo.labelStep === 0;
                          return (
                            <g key={`${day.date}-${index}`}>
                              {height > 0 && (
                                <rect
                                  x={x}
                                  y={y}
                                  width={geo.barWidth}
                                  height={Math.max(1, height)}
                                  rx={Math.min(4, geo.barWidth / 2)}
                                  className="insights-chart-bar"
                                >
                                  <title>
                                    {`${formatDayLabel(day.date, lang)} · ${t("insightsRuns")}: ${formatNumber(day.runs, lang)} · ${t("insightsTokens")}: ${formatNumber(day.tokens, lang)}${day.cost_usd !== null && day.cost_usd !== undefined ? ` · ${t("insightsEstimatedCost")}: ${formatUsd(day.cost_usd)}` : ""}`}
                                  </title>
                                </rect>
                              )}
                              {showLabel && (
                                <text
                                  x={geo.left + index * geo.slot + geo.slot / 2}
                                  y={geo.height - 12}
                                  textAnchor="middle"
                                  className="insights-chart-axis"
                                >
                                  {formatDayLabel(day.date, lang, true)}
                                </text>
                              )}
                            </g>
                          );
                        })}
                      </svg>
                    );
                  })()}
                </div>
              ) : (
                <p className="insights-empty-note">{t("insightsChartEmpty")}</p>
              )}
            </section>

            <div className="insights-tables">
              <section className="card insights-card" aria-labelledby={`${uid}-models-title`}>
                <h2 id={`${uid}-models-title`} className="insights-section-title">
                  <Cpu size={18} aria-hidden="true" /> {t("insightsByModelTitle")}
                </h2>
                <div className="insights-table-wrap">
                  <table className="insights-table" aria-labelledby={`${uid}-models-title`}>
                    <thead>
                      <tr>
                        <th scope="col">{t("insightsColModel")}</th>
                        <th scope="col">{t("insightsColRuns")}</th>
                        <th scope="col">{t("insightsColTokens")}</th>
                        <th scope="col">{t("insightsColCost")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.by_model.length === 0 ? (
                        <tr><td colSpan={4} className="insights-table-empty">{t("insightsNoModels")}</td></tr>
                      ) : data.by_model.map((model, index) => (
                        <tr key={`${model.model}-${index}`}>
                          <th scope="row"><bdi className="mono" dir="ltr">{model.model || "—"}</bdi></th>
                          <td className="mono">{formatNumber(model.runs, lang)}</td>
                          <td className="mono">{formatNumber(model.tokens, lang)}</td>
                          <td className="mono" title={t("insightsEstimatedCostNote")}>
                            {model.cost_usd === null || model.cost_usd === undefined ? "—" : formatUsd(model.cost_usd)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="card insights-card" aria-labelledby={`${uid}-tools-title`}>
                <h2 id={`${uid}-tools-title`} className="insights-section-title">
                  <Wrench size={18} aria-hidden="true" /> {t("insightsByToolTitle")}
                </h2>
                <div className="insights-table-wrap">
                  <table className="insights-table" aria-labelledby={`${uid}-tools-title`}>
                    <thead>
                      <tr>
                        <th scope="col">{t("insightsColTool")}</th>
                        <th scope="col">{t("insightsColCalls")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.by_tool.length === 0 ? (
                        <tr><td colSpan={2} className="insights-table-empty">{t("insightsNoTools")}</td></tr>
                      ) : data.by_tool.map((tool, index) => (
                        <tr key={`${tool.tool}-${index}`}>
                          <th scope="row"><bdi className="mono" dir="ltr">{tool.tool || "—"}</bdi></th>
                          <td className="mono">{formatNumber(tool.calls, lang)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
