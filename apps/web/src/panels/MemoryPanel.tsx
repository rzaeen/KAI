import { useCallback, useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import {
  Activity, AlertTriangle, Brain, CheckCircle2, Clock, Eye, Folder, Globe, Inbox, Info, MessageSquare,
  Plus, RotateCcw, Save, Search, Send, Trash2, X, XCircle, type LucideIcon,
} from "lucide-react";
import { api } from "../api";
import { useI18n, type Key } from "../i18n";
import type {
  MemoryItem, MemoryReview, MemorySummaryResponse, RecallPreviewResponse,
} from "../types";
import { ErrorState, Modal, SkeletonCards, Spinner } from "../components/ui";
import IconTile from "../components/IconTile";
import MemorySmartSections from "./MemorySmartSections";

type Notify = (msg: string, isError?: boolean) => void;
type MemoryTab = "active" | "summary" | "review" | "rejected";
type HistoryFilter = "all" | "refused" | "admitted";
type DecisionAction = "admit" | "refuse";

interface DecisionTarget {
  review: MemoryReview;
  action: DecisionAction;
}

const MEMORY_SCOPES = ["global", "project", "session"] as const;
const MEMORY_RECALL_MIN = 100;
const MEMORY_RECALL_MAX = 4000;
const MEMORY_RECALL_DEFAULT = 600;

function kindLabel(kind: string, t: (key: Key) => string): string {
  if (kind === "fact") return t("fact");
  if (kind === "preference") return t("preference");
  if (kind === "summary") return t("summary");
  return kind || "—";
}

function normalizeScope(scope: unknown): string {
  const value = typeof scope === "string" ? scope.trim().toLowerCase() : "";
  return (MEMORY_SCOPES as readonly string[]).includes(value) ? value : "global";
}

function normalizeMemoryRecallTokens(value: unknown): number {
  const parsed = Number(value);
  if (Number.isFinite(parsed) && Number.isInteger(parsed) && parsed >= MEMORY_RECALL_MIN && parsed <= MEMORY_RECALL_MAX) {
    return parsed;
  }
  return MEMORY_RECALL_DEFAULT;
}

function toTimestamp(value: unknown): number {
  if (value === null || value === undefined || value === "") return 0;
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return 0;
    return value < 1e12 ? value * 1000 : value;
  }
  const text = String(value).trim();
  if (/^\d+(\.\d+)?$/.test(text)) {
    const numeric = Number(text);
    if (!Number.isFinite(numeric)) return 0;
    return numeric < 1e12 ? numeric * 1000 : numeric;
  }
  const parsed = Date.parse(text);
  return Number.isFinite(parsed) ? parsed : 0;
}

function formatMemoryTime(value: unknown, lang: "ar" | "en"): string {
  const ms = toTimestamp(value);
  if (!ms) return "";
  const date = new Date(ms);
  try {
    return new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : "en", {
      dateStyle: "short", timeStyle: "short",
    }).format(date);
  } catch {
    return date.toLocaleString();
  }
}

const SCOPE_META: Record<string, { labelKey: Key; icon: LucideIcon }> = {
  global: { labelKey: "memoryScopeGlobal", icon: Globe },
  project: { labelKey: "memoryScopeProject", icon: Folder },
  session: { labelKey: "memoryScopeSession", icon: MessageSquare },
};

function ScopeBadge({ scope }: { scope?: string | null }) {
  const { t } = useI18n();
  const raw = typeof scope === "string" ? scope.trim() : "";
  const known = raw.toLowerCase();
  const meta = SCOPE_META[known];
  if (!meta) {
    const fallback = SCOPE_META.global;
    const Icon = fallback.icon;
    return (
      <span className="badge memory-scope memory-scope-global" data-scope="global">
        <Icon size={16} aria-hidden="true" /> {t(fallback.labelKey)}
      </span>
    );
  }
  const Icon = meta.icon;
  return (
    <span className={`badge memory-scope memory-scope-${known}`} data-scope={known}>
      <Icon size={16} aria-hidden="true" /> {t(meta.labelKey)}
    </span>
  );
}

function scopeLabel(scope: unknown, t: (key: Key) => string): string {
  const raw = typeof scope === "string" ? scope.trim() : "";
  const meta = SCOPE_META[raw.toLowerCase()];
  return meta ? t(meta.labelKey) : (raw || "—");
}

function finiteCount(value: unknown): number {
  const numeric = Number(value);
  return Number.isFinite(numeric) && numeric >= 0 ? numeric : 0;
}

function SummaryDistribution({
  titleKey, entries, labelFor, id,
}: {
  titleKey: Key;
  entries: { key: string; count: number }[];
  labelFor: (key: string) => string;
  id: string;
}) {
  const { t } = useI18n();
  const max = entries.reduce((top, entry) => Math.max(top, entry.count), 0);
  return (
    <section className="memory-summary-block" aria-labelledby={id}>
      <h3 id={id} className="memory-summary-heading">{t(titleKey)}</h3>
      {entries.length === 0 ? (
        <p className="memory-summary-empty">{t("memorySummaryDistributionEmpty")}</p>
      ) : (
        <ul className="memory-summary-bars">
          {entries.map((entry) => {
            const label = labelFor(entry.key);
            const percent = max > 0 ? Math.min(100, Math.round((entry.count / max) * 100)) : 0;
            return (
              <li key={entry.key} className="memory-summary-bar-row">
                <div className="memory-summary-bar-head">
                  <span dir="auto">{label}</span>
                  <bdi className="mono" dir="ltr">{entry.count}</bdi>
                </div>
                <div
                  className="memory-summary-bar-track"
                  role="img"
                  aria-label={`${label}: ${entry.count}`}
                >
                  <span style={{ width: `${percent}%` }} />
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function MemorySummaryPanel() {
  const { t, lang } = useI18n();
  const uid = useId();
  const tRef = useRef(t);
  tRef.current = t;
  const requestRef = useRef(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [summary, setSummary] = useState<MemorySummaryResponse | null>(null);

  const load = useCallback(async () => {
    const requestId = ++requestRef.current;
    setLoading(true);
    setError("");
    try {
      if (typeof api.memorySummary !== "function") throw new Error(tRef.current("errorOccurred"));
      const data = await api.memorySummary();
      if (requestId !== requestRef.current) return;
      setSummary(data);
    } catch (e) {
      if (requestId !== requestRef.current) return;
      setError((e as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === requestRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    return () => { requestRef.current += 1; };
  }, [load]);

  const byKind = summary && summary.by_kind && typeof summary.by_kind === "object"
    ? Object.entries(summary.by_kind).map(([key, value]) => ({ key, count: finiteCount(value) }))
      .sort((a, b) => b.count - a.count || a.key.localeCompare(b.key))
    : [];
  const byScope = summary && summary.by_scope && typeof summary.by_scope === "object"
    ? Object.entries(summary.by_scope).map(([key, value]) => ({ key, count: finiteCount(value) }))
      .sort((a, b) => b.count - a.count || a.key.localeCompare(b.key))
    : [];
  const mostUsed = Array.isArray(summary?.most_used) ? summary!.most_used : [];
  const recentlyUsed = Array.isArray(summary?.recently_used) ? summary!.recently_used : [];
  const totalActive = finiteCount(summary?.total_active);
  const pending = finiteCount(summary?.pending_reviews);
  const refused = finiteCount(summary?.refused_reviews);
  const unused = finiteCount(summary?.unused_count);
  const kindCount = byKind.reduce((total, entry) => total + entry.count, 0);
  const scopeCount = byScope.reduce((total, entry) => total + entry.count, 0);
  const empty = Boolean(summary)
    && totalActive === 0 && pending === 0 && refused === 0 && unused === 0
    && mostUsed.length === 0 && recentlyUsed.length === 0
    && kindCount === 0 && scopeCount === 0;

  return (
    <section className="memory-summary" aria-labelledby={`${uid}-summary-title`}>
      <div className="memory-summary-head">
        <div>
          <h2 id={`${uid}-summary-title`} className="memory-summary-title">{t("memoryTabSummary")}</h2>
          <p className="memory-summary-sub">{t("memorySummarySubtitle")}</p>
        </div>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => { void load(); }}
          disabled={loading}
          aria-label={t("refresh")}
          title={t("refresh")}
        >
          {loading ? <Spinner /> : <RotateCcw size={16} aria-hidden="true" />} {t("refresh")}
        </button>
      </div>

      {loading && !summary ? (
        <>
          <div className="memory-summary-loading" role="status" aria-live="polite">
            <Spinner /> {t("memorySummaryLoading")}
          </div>
          <SkeletonCards count={2} lines={2} />
        </>
      ) : error && !summary ? (
        <ErrorState message={error} onRetry={() => { void load(); }} />
      ) : summary ? (
        <>
          {error && (
            <div style={{ marginBottom: "0.9rem" }}>
              <ErrorState message={error} onRetry={() => { void load(); }} />
            </div>
          )}
          {empty ? (
            <div className="empty-state">
              <IconTile icon={Brain} size={18} />
              <strong>{t("memorySummaryEmptyTitle")}</strong>
              <span>{t("memorySummaryEmptyHint")}</span>
            </div>
          ) : (
            <>
              <div className="memory-summary-stats">
                <div className="memory-summary-stat">
                  <span className="memory-summary-stat-icon"><Brain size={18} aria-hidden="true" /></span>
                  <div>
                    <div className="memory-summary-stat-label">{t("memorySummaryTotalActive")}</div>
                    <div className="memory-summary-stat-value mono" dir="ltr">{totalActive}</div>
                  </div>
                </div>
                <div className="memory-summary-stat">
                  <span className="memory-summary-stat-icon"><Inbox size={18} aria-hidden="true" /></span>
                  <div>
                    <div className="memory-summary-stat-label">{t("memorySummaryPending")}</div>
                    <div className="memory-summary-stat-value mono" dir="ltr">{pending}</div>
                  </div>
                </div>
                <div className="memory-summary-stat">
                  <span className="memory-summary-stat-icon"><XCircle size={18} aria-hidden="true" /></span>
                  <div>
                    <div className="memory-summary-stat-label">{t("memorySummaryRefused")}</div>
                    <div className="memory-summary-stat-value mono" dir="ltr">{refused}</div>
                  </div>
                </div>
                <div className="memory-summary-stat">
                  <span className="memory-summary-stat-icon"><Activity size={18} aria-hidden="true" /></span>
                  <div>
                    <div className="memory-summary-stat-label">{t("memorySummaryUnused")}</div>
                    <div className="memory-summary-stat-value mono" dir="ltr">{unused}</div>
                  </div>
                </div>
              </div>

              <div className="memory-summary-columns">
                <SummaryDistribution
                  titleKey="memorySummaryByKind"
                  entries={byKind}
                  labelFor={(key) => kindLabel(key, t)}
                  id={`${uid}-by-kind`}
                />
                <SummaryDistribution
                  titleKey="memorySummaryByScope"
                  entries={byScope}
                  labelFor={(key) => scopeLabel(key, t)}
                  id={`${uid}-by-scope`}
                />
              </div>

              <div className="memory-summary-columns">
                <section className="memory-summary-block" aria-labelledby={`${uid}-most-used`}>
                  <h3 id={`${uid}-most-used`} className="memory-summary-heading">
                    {t("memorySummaryMostUsed")} <span className="badge">{mostUsed.length}</span>
                  </h3>
                  {mostUsed.length === 0 ? (
                    <p className="memory-summary-empty">{t("memorySummaryMostUsedEmpty")}</p>
                  ) : (
                    <ul className="memory-summary-list">
                      {mostUsed.map((item) => (
                        <li key={`most-${item.id}`} className="memory-card memory-summary-item">
                          <div className="memory-card-head">
                            <span className="badge badge-accent">{kindLabel(item.kind, t)}</span>
                            <ScopeBadge scope={item.scope} />
                            <span className="badge">
                              <Activity size={16} aria-hidden="true" />
                              {t("memorySummaryUseCount")}: <bdi className="mono" dir="ltr">{finiteCount(item.use_count)}</bdi>
                            </span>
                          </div>
                          <p className="memory-content" dir="auto">{item.content}</p>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                <section className="memory-summary-block" aria-labelledby={`${uid}-recently-used`}>
                  <h3 id={`${uid}-recently-used`} className="memory-summary-heading">
                    {t("memorySummaryRecentlyUsed")} <span className="badge">{recentlyUsed.length}</span>
                  </h3>
                  {recentlyUsed.length === 0 ? (
                    <p className="memory-summary-empty">{t("memorySummaryRecentEmpty")}</p>
                  ) : (
                    <ul className="memory-summary-list">
                      {recentlyUsed.map((item) => {
                        const usedAt = formatMemoryTime(item.last_used_at, lang);
                        return (
                          <li key={`recent-${item.id}`} className="memory-card memory-summary-item">
                            <div className="memory-card-head">
                              <span className="badge badge-accent">{kindLabel(item.kind, t)}</span>
                              <ScopeBadge scope={item.scope} />
                              <span className="badge">
                                <Clock size={16} aria-hidden="true" />
                                {t("memorySummaryLastUsed")}:{" "}
                                <bdi className="mono" dir="ltr">{usedAt || "—"}</bdi>
                              </span>
                            </div>
                            <p className="memory-content" dir="auto">{item.content}</p>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </section>
              </div>
            </>
          )}
        </>
      ) : null}
    </section>
  );
}

function DecisionDialog({
  target, onClose, onDone, notify,
}: {
  target: DecisionTarget;
  onClose: () => void;
  onDone: (review: MemoryReview, action: DecisionAction, memory?: MemoryItem) => void;
  notify: Notify;
}) {
  const { t, dir } = useI18n();
  const uid = useId();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const admit = target.action === "admit";
  const canConfirm = reason.trim().length > 0 && !busy;

  const requestClose = () => {
    if (!busy) onClose();
  };

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!canConfirm) return;
    setBusy(true);
    setError("");
    const trimmed = reason.trim();
    try {
      if (admit) {
        const res = await api.admitMemoryReview(target.review.id, trimmed);
        onDone(target.review, "admit", res?.memory);
      } else {
        await api.refuseMemoryReview(target.review.id, trimmed);
        onDone(target.review, "refuse");
      }
    } catch (e) {
      const message = (e as Error).message || t("errorOccurred");
      setError(message);
      notify(message, true);
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      title={admit ? t("memoryReviewAdmitTitle") : t("memoryReviewRefuseTitle")}
      onClose={requestClose}
      maxWidth={520}
    >
      <form className="memory-decision-form" onSubmit={submit}>
        <div className="memory-decision-preview">
          <div className="memory-card-head" dir={dir}>
            <span className="badge badge-accent">{kindLabel(target.review.kind, t)}</span>
            <ScopeBadge scope={target.review.scope} />
            {target.review.tags && <span className="badge">{target.review.tags}</span>}
          </div>
          <p className="memory-review-candidate" dir="auto">{target.review.candidate}</p>
          {target.review.reason?.trim() && (
            <p className="memory-reason">
              <span className="memory-reason-label">{t("memoryReviewProposalReason")}:</span>{" "}
              <span dir="auto">{target.review.reason}</span>
            </p>
          )}
        </div>

        <div className="field">
          <label className="label" htmlFor={`${uid}-decision-reason`}>{t("memoryReviewReasonLabel")}</label>
          <textarea
            id={`${uid}-decision-reason`}
            className="textarea"
            style={{ minHeight: 84 }}
            dir="auto"
            value={reason}
            data-autofocus
            required
            aria-required="true"
            disabled={busy}
            placeholder={t("memoryReviewReasonPlaceholder")}
            onChange={(event) => { setReason(event.target.value); if (error) setError(""); }}
          />
          {!reason.trim() && <div className="field-hint">{t("memoryReviewReasonRequired")}</div>}
        </div>

        {error && (
          <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
            <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <div className="grow">
              <strong>{t("memoryReviewErrorTitle")}</strong>
              <span dir="auto" style={{ overflowWrap: "anywhere" }}>{error}</span>
            </div>
          </div>
        )}

        <div className="memory-decision-actions">
          <button type="button" className="btn" onClick={requestClose} disabled={busy}>{t("cancel")}</button>
          <button type="submit" className={`btn ${admit ? "btn-primary" : "btn-danger"}`} disabled={!canConfirm}>
            {busy ? <Spinner /> : admit ? <CheckCircle2 size={16} aria-hidden="true" /> : <XCircle size={16} aria-hidden="true" />}
            {busy
              ? (admit ? t("memoryReviewAdmitting") : t("memoryReviewRefusing"))
              : (admit ? t("memoryReviewAdmitConfirm") : t("memoryReviewRefuseConfirm"))}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function recallReasonLabel(reason: string, t: (key: Key) => string): string {
  switch (reason) {
    case "scope_mismatch": return t("memoryRecallReasonScopeMismatch");
    case "no_match": return t("memoryRecallReasonNoMatch");
    case "token_budget": return t("memoryRecallReasonTokenBudget");
    case "duplicate": return t("memoryRecallReasonDuplicate");
    default: return reason || "—";
  }
}

function RecallSection({ notify }: { notify: Notify }) {
  const { t } = useI18n();
  const uid = useId();
  const tRef = useRef(t);
  tRef.current = t;
  const [budgetLoading, setBudgetLoading] = useState(true);
  const [budgetLoadError, setBudgetLoadError] = useState("");
  const [budgetLoaded, setBudgetLoaded] = useState(false);
  const [savedBudget, setSavedBudget] = useState(MEMORY_RECALL_DEFAULT);
  const [budgetInput, setBudgetInput] = useState(String(MEMORY_RECALL_DEFAULT));
  const [budgetSaving, setBudgetSaving] = useState(false);
  const [budgetSaveError, setBudgetSaveError] = useState("");
  const [query, setQuery] = useState("");
  const [recallBusy, setRecallBusy] = useState(false);
  const [recallError, setRecallError] = useState("");
  const [recallResult, setRecallResult] = useState<RecallPreviewResponse | null>(null);
  const requestRef = useRef(0);

  const loadBudget = useCallback(async () => {
    setBudgetLoading(true);
    setBudgetLoadError("");
    setBudgetSaveError("");
    try {
      if (typeof api.settings !== "function") {
        setBudgetLoaded(true);
        return;
      }
      const res = await api.settings();
      const value = normalizeMemoryRecallTokens(res?.settings?.memory_recall_tokens);
      setSavedBudget(value);
      setBudgetInput(String(value));
      setBudgetLoaded(true);
    } catch (e) {
      setBudgetLoadError((e as Error).message || tRef.current("errorOccurred"));
    } finally {
      setBudgetLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadBudget();
    return () => { requestRef.current += 1; };
  }, [loadBudget]);

  const parsedBudget = Number(budgetInput);
  const budgetValid = budgetInput.trim() !== ""
    && Number.isInteger(parsedBudget)
    && parsedBudget >= MEMORY_RECALL_MIN
    && parsedBudget <= MEMORY_RECALL_MAX;
  const budgetFieldError = budgetLoaded && !budgetValid ? t("memoryRecallBudgetInvalid") : "";

  const saveBudget = async () => {
    if (!budgetValid || budgetSaving) return;
    setBudgetSaving(true);
    setBudgetSaveError("");
    const previousSaved = savedBudget;
    try {
      const res = await api.updateSettings({ memory_recall_tokens: parsedBudget });
      const value = normalizeMemoryRecallTokens(res?.settings?.memory_recall_tokens ?? parsedBudget);
      setSavedBudget(value);
      setBudgetInput(String(value));
      notify(t("memoryRecallBudgetSaved"));
    } catch (e) {
      const message = (e as Error).message || t("errorOccurred");
      setBudgetSaveError(message);
      setBudgetInput(String(previousSaved));
      notify(`${t("memoryRecallBudgetSaveError")}: ${message}`, true);
    } finally {
      setBudgetSaving(false);
    }
  };

  const runRecall = async () => {
    const text = query.trim();
    if (!text || recallBusy) return;
    const requestId = ++requestRef.current;
    setRecallBusy(true);
    setRecallError("");
    setRecallResult(null);
    try {
      if (typeof api.recallPreview !== "function") throw new Error(t("errorOccurred"));
      const res = await api.recallPreview(text);
      if (requestId !== requestRef.current) return;
      setRecallResult(res);
    } catch (e) {
      if (requestId !== requestRef.current) return;
      setRecallError((e as Error).message || t("errorOccurred"));
    } finally {
      if (requestId === requestRef.current) setRecallBusy(false);
    }
  };

  const items = Array.isArray(recallResult?.items) ? recallResult!.items : [];
  const discarded = Array.isArray(recallResult?.discarded) ? recallResult!.discarded : [];
  const usedTokensRaw = Number(recallResult?.used_tokens ?? 0);
  const budgetTokensRaw = Number(recallResult?.budget ?? 0);
  const usedTokens = Number.isFinite(usedTokensRaw) ? usedTokensRaw : 0;
  const budgetTokens = Number.isFinite(budgetTokensRaw) ? budgetTokensRaw : 0;
  const percent = budgetTokens > 0 ? Math.min(100, Math.max(0, Math.round((usedTokens / budgetTokens) * 100))) : 0;

  return (
    <section className="card memory-recall-section" aria-labelledby={`${uid}-recall-title`}>
      <div className="memory-recall-head">
        <div className="memory-recall-heading">
          <IconTile icon={Eye} size={18} />
          <div className="memory-recall-heading-text">
            <h2 id={`${uid}-recall-title`} className="memory-recall-title">{t("memoryRecallTitle")}</h2>
            <p className="memory-recall-hint">{t("memoryRecallHint")}</p>
          </div>
        </div>

        <div className="memory-budget-box">
          <label className="label" htmlFor={`${uid}-budget`}>{t("memoryRecallBudgetTitle")}</label>
          {budgetLoading ? (
            <div className="routing-models-note" role="status" aria-live="polite">
              <Spinner /> {t("memoryRecallBudgetLoading")}
            </div>
          ) : budgetLoadError ? (
            <div className="inline-alert error" role="alert" style={{ alignItems: "center" }}>
              <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0 }} />
              <div className="grow">
                <strong>{t("memoryRecallBudgetLoadError")}</strong>
                <span dir="auto" style={{ overflowWrap: "anywhere" }}>{budgetLoadError}</span>
              </div>
              <button type="button" className="btn btn-sm" onClick={() => { void loadBudget(); }}>
                <RotateCcw size={16} aria-hidden="true" /> {t("retry")}
              </button>
            </div>
          ) : (
            <>
              <div className="memory-budget-row">
                <input
                  id={`${uid}-budget`}
                  className="input mono memory-budget-input"
                  type="number"
                  inputMode="numeric"
                  min={MEMORY_RECALL_MIN}
                  max={MEMORY_RECALL_MAX}
                  step={1}
                  value={budgetInput}
                  aria-invalid={!budgetValid}
                  aria-describedby={`${uid}-budget-hint${budgetFieldError ? ` ${uid}-budget-error` : ""}`}
                  onChange={(event) => {
                    setBudgetInput(event.target.value);
                    if (budgetSaveError) setBudgetSaveError("");
                  }}
                />
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => { void saveBudget(); }}
                  disabled={budgetSaving || !budgetValid}
                >
                  {budgetSaving ? <Spinner /> : <Save size={16} aria-hidden="true" />}
                  {budgetSaving ? t("memoryRecallBudgetSaving") : t("memoryRecallBudgetSave")}
                </button>
              </div>
              {budgetFieldError ? (
                <div id={`${uid}-budget-error`} className="field-error" role="alert">{budgetFieldError}</div>
              ) : (
                <div id={`${uid}-budget-hint`} className="field-hint">{t("memoryRecallBudgetHint")}</div>
              )}
              {budgetSaveError && (
                <div className="inline-alert error" role="alert" style={{ marginTop: "0.35rem", alignItems: "flex-start" }}>
                  <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow">
                    <strong>{t("memoryRecallBudgetSaveError")}</strong>
                    <span dir="auto" style={{ overflowWrap: "anywhere" }}>{budgetSaveError}</span>
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>

      <form className="memory-recall-form" onSubmit={(event) => { event.preventDefault(); void runRecall(); }}>
        <input
          id={`${uid}-recall-query`}
          className="input"
          dir="auto"
          autoComplete="off"
          value={query}
          placeholder={t("memoryRecallQueryPlaceholder")}
          aria-label={t("memoryRecallQueryLabel")}
          onChange={(event) => {
            setQuery(event.target.value);
            if (recallError) setRecallError("");
          }}
        />
        <button type="submit" className="btn btn-primary" disabled={recallBusy || !query.trim()}>
          {recallBusy ? <Spinner /> : <Search size={16} aria-hidden="true" />}
          {recallBusy ? t("memoryRecallRunning") : t("memoryRecallRun")}
        </button>
      </form>

      {recallBusy && (
        <div className="memory-recall-loading" role="status" aria-live="polite">
          <Spinner /> {t("memoryRecallRunning")}
        </div>
      )}

      {recallError && (
        <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
          <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow">
            <strong>{t("memoryRecallFailedTitle")}</strong>
            <span dir="auto" style={{ overflowWrap: "anywhere" }}>{recallError}</span>
          </div>
          <button type="button" className="btn btn-sm" onClick={() => { void runRecall(); }} disabled={recallBusy || !query.trim()}>
            <RotateCcw size={16} aria-hidden="true" /> {t("retry")}
          </button>
        </div>
      )}

      {!recallBusy && !recallError && !recallResult && (
        <p className="memory-recall-idle">
          <Info size={16} aria-hidden="true" /> {t("memoryRecallIdle")}
        </p>
      )}

      {recallResult && (
        <div className="memory-recall-result" role="status" aria-live="polite">
          <div className="memory-recall-summary">
            <span className="badge memory-recall-token-badge">
              {t("memoryRecallTokens")}: <bdi className="mono" dir="ltr">{usedTokens} / {budgetTokens}</bdi>
            </span>
            <div
              className="memory-recall-meter"
              role="img"
              aria-label={`${t("memoryRecallTokens")}: ${usedTokens} / ${budgetTokens}`}
            >
              <span style={{ width: `${percent}%` }} />
            </div>
          </div>

          <div className="memory-recall-columns">
            <section className="memory-recall-column" aria-labelledby={`${uid}-used-title`}>
              <h3 id={`${uid}-used-title`} className="memory-recall-column-title">
                {t("memoryRecallUsedTitle")} <span className="badge">{items.length}</span>
              </h3>
              {items.length === 0 ? (
                <p className="memory-recall-empty">{t("memoryRecallUsedEmpty")}</p>
              ) : (
                <ul className="memory-recall-list">
                  {items.map((item) => (
                    <li key={`used-${item.id}`} className="memory-recall-item">
                      <div className="memory-recall-item-head">
                        <span className="badge badge-accent">{kindLabel(item.kind, t)}</span>
                        <ScopeBadge scope={item.scope} />
                        {item.tags && <span className="badge">{item.tags}</span>}
                        <span className="badge memory-recall-score">
                          {t("memoryRecallScore")}:{" "}
                          <bdi className="mono" dir="ltr">{item.score !== null && item.score !== undefined ? String(item.score) : "—"}</bdi>
                        </span>
                      </div>
                      <p className="memory-recall-item-content" dir="auto">{item.content}</p>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="memory-recall-column" aria-labelledby={`${uid}-discarded-title`}>
              <h3 id={`${uid}-discarded-title`} className="memory-recall-column-title">
                {t("memoryRecallDiscardedTitle")} <span className="badge">{discarded.length}</span>
              </h3>
              {discarded.length === 0 ? (
                <p className="memory-recall-empty">{t("memoryRecallDiscardedEmpty")}</p>
              ) : (
                <ul className="memory-recall-list">
                  {discarded.map((item) => (
                    <li key={`discarded-${item.id}`} className="memory-recall-item discarded">
                      <div className="memory-recall-item-head">
                        <span className="badge badge-warn memory-recall-reason">
                          <AlertTriangle size={16} aria-hidden="true" />
                          <span className="sr-only">{t("memoryRecallReasonLabel")}: </span>
                          {recallReasonLabel(item.reason, t)}
                        </span>
                        <span className="badge">{kindLabel(item.kind, t)}</span>
                        <ScopeBadge scope={item.scope} />
                      </div>
                      <p className="memory-recall-item-content" dir="auto">{item.content}</p>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </div>
      )}
    </section>
  );
}

function ReviewHistoryPanel() {
  const { t, lang, dir } = useI18n();
  const uid = useId();
  const [filter, setFilter] = useState<HistoryFilter>("all");
  const [reviews, setReviews] = useState<MemoryReview[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const requestRef = useRef(0);

  const load = useCallback(async () => {
    const requestId = ++requestRef.current;
    setLoading(true);
    setError("");
    try {
      let list: MemoryReview[] = [];
      if (filter === "all") {
        const [refused, admitted] = await Promise.all([
          api.memoryReviews("refused"),
          api.memoryReviews("admitted"),
        ]);
        list = [...(refused.reviews || []), ...(admitted.reviews || [])];
        const seen = new Set<number | string>();
        list = list.filter((review) => {
          if (seen.has(review.id)) return false;
          seen.add(review.id);
          return true;
        });
      } else {
        const res = await api.memoryReviews(filter);
        list = Array.isArray(res.reviews) ? res.reviews : [];
      }
      list = [...list].sort((a, b) => toTimestamp(b.decided_at ?? b.created_at) - toTimestamp(a.decided_at ?? a.created_at));
      if (requestId !== requestRef.current) return;
      setReviews(list);
    } catch (e) {
      if (requestId !== requestRef.current) return;
      setError((e as Error).message || t("errorOccurred"));
    } finally {
      if (requestId === requestRef.current) setLoading(false);
    }
  }, [filter, t]);

  useEffect(() => {
    void load();
    return () => { requestRef.current += 1; };
  }, [load]);

  return (
    <div className="memory-history">
      <div className="memory-history-toolbar">
        <label className="label" htmlFor={`${uid}-history-filter`}>{t("memoryReviewsFilterLabel")}</label>
        <select
          id={`${uid}-history-filter`}
          className="select memory-history-filter"
          value={filter}
          onChange={(event) => setFilter(event.target.value as HistoryFilter)}
        >
          <option value="all">{t("memoryReviewFilterAll")}</option>
          <option value="refused">{t("memoryReviewFilterRefused")}</option>
          <option value="admitted">{t("memoryReviewFilterAdmitted")}</option>
        </select>
      </div>

      {loading ? (
        <div className="memory-review-loading" role="status" aria-live="polite">
          <Spinner /> {t("memoryReviewHistoryLoading")}
        </div>
      ) : error ? (
        <ErrorState message={error} onRetry={() => { void load(); }} />
      ) : reviews.length === 0 ? (
        <div className="empty-state">
          <IconTile icon={Inbox} size={18} />
          <strong>{t("memoryReviewHistoryEmpty")}</strong>
        </div>
      ) : (
        <div className="memory-review-list">
          {reviews.map((review) => {
            const admitted = review.decision === "admitted";
            const label = admitted
              ? t("memoryReviewDecisionAdmitted")
              : review.decision === "refused"
                ? t("memoryReviewDecisionRefused")
                : review.decision;
            const decided = formatMemoryTime(review.decided_at, lang);
            return (
              <article key={review.id} className={`memory-card memory-history-card ${admitted ? "admitted" : "refused"}`}>
                <div className="memory-card-head" dir={dir}>
                  <span className={`badge ${admitted ? "badge-ok" : "badge-danger"} memory-review-decision`}>
                    {admitted ? <CheckCircle2 size={16} aria-hidden="true" /> : <XCircle size={16} aria-hidden="true" />}
                    {label}
                  </span>
                  <span className="badge badge-accent">{kindLabel(review.kind, t)}</span>
                  <ScopeBadge scope={review.scope} />
                  {review.tags && <span className="badge">{review.tags}</span>}
                  <div style={{ flex: 1 }} />
                  {decided && (
                    <span className="memory-history-time">
                      <Clock size={16} aria-hidden="true" /> {t("memoryReviewDecidedAt")}: {decided}
                    </span>
                  )}
                </div>
                <p className="memory-review-candidate" dir="auto">{review.candidate}</p>
                {review.reason?.trim() && (
                  <div className="memory-reason">
                    <span className="memory-reason-label">{t("memoryReviewDecisionReason")}:</span>
                    <p className="memory-reason-text" dir="auto">{review.reason}</p>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default function MemoryPanel({ notify }: { notify: Notify }) {
  const { t, lang, dir } = useI18n();
  const [activeTab, setActiveTab] = useState<MemoryTab>("active");
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [kind, setKind] = useState("");
  const [scope, setScope] = useState("");
  const [content, setContent] = useState("");
  const [newKind, setNewKind] = useState("fact");
  const [newScope, setNewScope] = useState("global");
  const [tags, setTags] = useState("");
  const [reason, setReason] = useState("");
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<MemoryItem[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [editing, setEditing] = useState<number | null>(null);
  const [editText, setEditText] = useState("");
  const [busy, setBusy] = useState(false);
  const [proposeBusy, setProposeBusy] = useState(false);
  const [saveBusy, setSaveBusy] = useState(false);
  const [deferredReviews, setDeferredReviews] = useState<MemoryReview[]>([]);
  const [reviewLoading, setReviewLoading] = useState(true);
  const [reviewError, setReviewError] = useState("");
  const [decisionTarget, setDecisionTarget] = useState<DecisionTarget | null>(null);

  const loadMemories = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const data = await api.memories(kind || undefined, scope || undefined);
      const loaded = Array.isArray(data.memories) ? data.memories : [];
      setMemories(loaded.filter((memory) => (
        (!kind || memory.kind === kind)
        && (!scope || normalizeScope(memory.scope) === scope)
      )));
      setLoadError("");
    } catch (e) {
      setLoadError((e as Error).message);
    } finally {
      if (!silent) setLoading(false);
    }
  }, [kind, scope]);

  const loadDeferredReviews = useCallback(async (silent = false) => {
    if (!silent) setReviewLoading(true);
    try {
      const data = await api.memoryReviews("deferred");
      setDeferredReviews(Array.isArray(data.reviews) ? data.reviews : []);
      setReviewError("");
    } catch (e) {
      setReviewError((e as Error).message);
    } finally {
      if (!silent) setReviewLoading(false);
    }
  }, []);

  useEffect(() => { void loadMemories(); }, [loadMemories]);
  useEffect(() => { void loadDeferredReviews(); }, [loadDeferredReviews]);

  const tabs: { id: MemoryTab; label: string }[] = [
    { id: "active", label: t("memoryTabActive") },
    { id: "summary", label: t("memoryTabSummary") },
    { id: "review", label: t("memoryTabReview") },
    { id: "rejected", label: t("memoryTabRejected") },
  ];

  const onTabsKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    const ids = tabs.map((tab) => tab.id);
    const index = ids.indexOf(activeTab);
    if (index < 0) return;
    event.preventDefault();
    const rtl = dir === "rtl";
    let next = index;
    if (event.key === "Home") next = 0;
    else if (event.key === "End") next = ids.length - 1;
    else if (event.key === "ArrowDown") next = (index + 1) % ids.length;
    else if (event.key === "ArrowUp") next = (index - 1 + ids.length) % ids.length;
    else if (event.key === "ArrowRight") next = rtl ? (index - 1 + ids.length) % ids.length : (index + 1) % ids.length;
    else if (event.key === "ArrowLeft") next = rtl ? (index + 1) % ids.length : (index - 1 + ids.length) % ids.length;
    const nextId = ids[next];
    setActiveTab(nextId);
    window.document.getElementById(`memory-tab-${nextId}`)?.focus();
  };

  const errorMessage = (error: unknown): string => {
    const message = (error as Error).message || t("errorOccurred");
    return message.includes("secret") ? t("memorySecretBlocked") : message;
  };

  const manualReason = (): string => reason.trim() || t("memoryReasonManualDefault");

  const add = async () => {
    if (!content.trim() || busy || proposeBusy) return;
    setBusy(true);
    try {
      await api.addMemory(content.trim(), newKind, tags.trim(), newScope, manualReason());
      notify(t("memoryAdded"));
      setContent("");
      setTags("");
      setReason("");
      await loadMemories(true);
    } catch (e) {
      notify(errorMessage(e), true);
    } finally {
      setBusy(false);
    }
  };

  const propose = async () => {
    if (!content.trim() || proposeBusy || busy) return;
    setProposeBusy(true);
    try {
      const res = await api.proposeMemory({
        content: content.trim(),
        kind: newKind,
        tags: tags.trim(),
        scope: newScope,
        reason: manualReason(),
      });
      notify(t("memoryProposed"));
      setContent("");
      setTags("");
      setReason("");
      const review = res?.review;
      if (review && (!review.decision || review.decision === "deferred")) {
        setDeferredReviews((prev) => (prev.some((item) => item.id === review.id) ? prev : [review, ...prev]));
      } else {
        await loadDeferredReviews(true);
      }
    } catch (e) {
      notify(errorMessage(e), true);
    } finally {
      setProposeBusy(false);
    }
  };

  const search = async () => {
    if (!query.trim()) { setResults(null); return; }
    if (searching) return;
    setSearching(true);
    try {
      const data = scope ? await api.searchMemories(query.trim(), scope) : await api.searchMemories(query.trim());
      setResults(Array.isArray(data.results) ? data.results : []);
    } catch (e) {
      notify((e as Error).message, true);
    } finally {
      setSearching(false);
    }
  };

  const saveEdit = async (id: number) => {
    if (!editText.trim() || saveBusy) return;
    setSaveBusy(true);
    try {
      await api.updateMemory(id, { content: editText.trim() });
      setEditing(null);
      await loadMemories(true);
      notify(t("saved"));
    } catch (e) {
      notify((e as Error).message, true);
    } finally {
      setSaveBusy(false);
    }
  };

  const remove = async (id: number) => {
    if (!window.confirm(`${t("deleteMemory")}?`)) return;
    try {
      await api.deleteMemory(id);
      await loadMemories(true);
      notify(t("saved"));
    } catch (e) {
      notify((e as Error).message, true);
    }
  };

  const handleDecisionDone = (review: MemoryReview, action: DecisionAction, memory?: MemoryItem) => {
    setDeferredReviews((prev) => prev.filter((item) => item.id !== review.id));
    if (action === "admit" && memory) {
      setMemories((prev) => (prev.some((item) => item.id === memory.id) ? prev : [memory, ...prev]));
    }
    setDecisionTarget(null);
    notify(action === "admit" ? t("memoryReviewAdmitted") : t("memoryReviewRefused"));
  };

  const list = results ?? memories;

  return (
    <div className="panel-scroll">
      <div className="panel-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <div style={{ display: "flex", alignItems: "center", gap: "0.6rem" }}>
              <IconTile icon={Brain} size={18} />
              <h1 className="panel-title" style={{ margin: 0 }}>{t("memory")}</h1>
            </div>
            <p className="panel-sub" style={{ marginTop: "0.35rem" }}>{t("memorySubtitle")}</p>
          </div>
        </div>

        <div className="skill-tabs memory-tabs" role="tablist" aria-label={t("memoryTabsLabel")} onKeyDown={onTabsKeyDown}>
          {tabs.map((tab) => {
            const selected = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                id={`memory-tab-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={selected}
                aria-controls={`memory-panel-${tab.id}`}
                tabIndex={selected ? 0 : -1}
                className={`skill-tab ${selected ? "active" : ""}`}
                onClick={() => setActiveTab(tab.id)}
              >
                {tab.label}
                {tab.id === "review" && <span className="badge">{deferredReviews.length}</span>}
              </button>
            );
          })}
        </div>

        <div
          id={`memory-panel-${activeTab}`}
          role="tabpanel"
          aria-labelledby={`memory-tab-${activeTab}`}
          className="memory-tabpanel"
        >
          {activeTab === "active" && (
            <>
              <div className="card memory-add-card" style={{ marginBottom: "1.2rem", display: "grid", gap: "0.7rem" }}>
                <textarea
                  className="textarea"
                  style={{ minHeight: 70 }}
                  dir="auto"
                  placeholder={t("memoryPlaceholder")}
                  value={content}
                  onChange={(event) => setContent(event.target.value)}
                  aria-label={t("memoryPlaceholder")}
                  maxLength={4000}
                />
                <div className="memory-form-row">
                  <select
                    className="select"
                    style={{ width: "auto" }}
                    value={newKind}
                    onChange={(event) => setNewKind(event.target.value)}
                    aria-label={t("memoryFormKindLabel")}
                  >
                    <option value="fact">{t("fact")}</option>
                    <option value="preference">{t("preference")}</option>
                  </select>
                  <select
                    className="select"
                    style={{ width: "auto" }}
                    value={newScope}
                    onChange={(event) => setNewScope(event.target.value)}
                    aria-label={t("memoryFormScopeLabel")}
                  >
                    <option value="global">{t("memoryScopeGlobal")}</option>
                    <option value="project">{t("memoryScopeProject")}</option>
                    <option value="session">{t("memoryScopeSession")}</option>
                  </select>
                  <input
                    className="input"
                    style={{ flex: 1, minWidth: 140 }}
                    dir="auto"
                    placeholder="tags"
                    value={tags}
                    onChange={(event) => setTags(event.target.value)}
                    aria-label="tags"
                  />
                </div>
                <div className="memory-form-row">
                  <input
                    className="input"
                    style={{ flex: 1, minWidth: 180 }}
                    dir="auto"
                    placeholder={t("memoryReasonPlaceholder")}
                    value={reason}
                    onChange={(event) => setReason(event.target.value)}
                    aria-label={t("memoryReasonLabel")}
                  />
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={busy || proposeBusy || !content.trim()}
                    onClick={() => { void add(); }}
                  >
                    {busy ? <Spinner /> : <Plus size={16} aria-hidden="true" />} {t("addMemory")}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    disabled={proposeBusy || busy || !content.trim()}
                    onClick={() => { void propose(); }}
                  >
                    {proposeBusy ? <Spinner /> : <Send size={16} aria-hidden="true" />}
                    {proposeBusy ? t("memoryProposing") : t("memoryPropose")}
                  </button>
                </div>
              </div>

              <div className="memory-toolbar">
                <div style={{ position: "relative", flex: 1, minWidth: 220 }}>
                  <input
                    className="input"
                    style={{ paddingInlineStart: "2.1rem" }}
                    placeholder={t("searchMemories")}
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                    onKeyDown={(event) => { if (event.key === "Enter") void search(); }}
                    aria-label={t("searchMemories")}
                    dir="auto"
                  />
                  <Search
                    size={16}
                    aria-hidden="true"
                    style={{ position: "absolute", insetInlineStart: 10, top: "50%", transform: "translateY(-50%)", color: "var(--text-faint)", pointerEvents: "none" }}
                  />
                </div>
                <button type="button" className="btn" onClick={() => { void search(); }} disabled={searching || !query.trim()}>
                  {searching && <Spinner />} {t("search")}
                </button>
                {results !== null && (
                  <button type="button" className="btn btn-ghost" onClick={() => { setResults(null); setQuery(""); }}>
                    <X size={16} aria-hidden="true" /> {t("cancel")}
                  </button>
                )}
                <select
                  className="select"
                  style={{ width: "auto" }}
                  value={kind}
                  onChange={(event) => { setKind(event.target.value); setResults(null); }}
                  aria-label={t("memoryFilterKindLabel")}
                >
                  <option value="">{t("showAll")}</option>
                  <option value="fact">{t("fact")}</option>
                  <option value="preference">{t("preference")}</option>
                </select>
                <select
                  className="select"
                  style={{ width: "auto" }}
                  value={scope}
                  onChange={(event) => { setScope(event.target.value); setResults(null); }}
                  aria-label={t("memoryFilterScopeLabel")}
                >
                  <option value="">{t("memoryScopeAll")}</option>
                  <option value="global">{t("memoryScopeGlobal")}</option>
                  <option value="project">{t("memoryScopeProject")}</option>
                  <option value="session">{t("memoryScopeSession")}</option>
                </select>
              </div>

              {loading && memories.length === 0 && results === null ? (
                <SkeletonCards count={3} lines={2} />
              ) : loadError && memories.length === 0 ? (
                <ErrorState message={loadError} onRetry={() => { void loadMemories(); }} />
              ) : results !== null && results.length === 0 ? (
                <div className="empty-state">
                  <IconTile icon={Search} size={18} />
                  <strong>{t("noSearchResults")}</strong>
                </div>
              ) : list.length === 0 ? (
                <div className="empty-state">
                  <IconTile icon={Brain} size={18} />
                  <strong>{t("noMemories")}</strong>
                </div>
              ) : (
                <>
                  {results !== null && (
                    <div className="panel-sub" role="status" style={{ marginBottom: "0.6rem" }}>
                      {t("searchResults")}: {results.length}
                      {results.length > 0 && results.every((item) => item.match_type === "keyword") && (
                        <span className="memory-keyword-fallback"> · {t("memorySearchKeywordFallback")}</span>
                      )}
                    </div>
                  )}
                  <div className="memory-list">
                    {list.map((memory) => {
                      const lastUsed = formatMemoryTime(memory.last_used_at, lang);
                      return (
                        <div key={memory.id} className="memory-card" dir="auto">
                          <div className="memory-card-head" dir={dir}>
                            <Brain size={16} color="var(--accent)" aria-hidden="true" />
                            <span className="badge badge-accent">{kindLabel(memory.kind, t)}</span>
                            <ScopeBadge scope={memory.scope} />
                            {memory.tags && <span className="badge">{memory.tags}</span>}
                            {results !== null && memory.match_type && (
                              <span className={`badge memory-match-badge ${memory.match_type === "hybrid" ? "badge-accent" : memory.match_type === "vector" ? "badge-ok" : ""}`.trim()}>
                                {memory.match_type === "hybrid"
                                  ? t("memoryMatchHybrid")
                                  : memory.match_type === "vector"
                                    ? t("memoryMatchVector")
                                    : memory.match_type === "keyword"
                                      ? t("memoryMatchKeyword")
                                      : memory.match_type}
                              </span>
                            )}
                            {results !== null && typeof memory.score === "number" && (
                              <span className="badge mono" dir="ltr">{memory.score.toFixed(3)}</span>
                            )}
                            {typeof memory.use_count === "number" && (
                              <span
                                className="badge memory-use-count"
                                title={lastUsed ? `${t("memoryLastUsed")}: ${lastUsed}` : undefined}
                              >
                                <Activity size={16} aria-hidden="true" /> {t("memoryUseCount")}: {memory.use_count}
                              </span>
                            )}
                            <div style={{ flex: 1 }} />
                            {editing === memory.id ? (
                              <>
                                <button
                                  type="button"
                                  className="btn btn-sm btn-primary"
                                  disabled={saveBusy || !editText.trim()}
                                  onClick={() => { void saveEdit(memory.id); }}
                                >
                                  {saveBusy ? <Spinner /> : <Save size={16} aria-hidden="true" />} {t("save")}
                                </button>
                                <button type="button" className="btn btn-sm" onClick={() => setEditing(null)} disabled={saveBusy}>
                                  {t("cancel")}
                                </button>
                              </>
                            ) : (
                              <>
                                <button
                                  type="button"
                                  className="btn btn-sm"
                                  onClick={() => { setEditing(memory.id); setEditText(memory.content); }}
                                >
                                  {t("edit")}
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-sm btn-danger btn-icon"
                                  onClick={() => { void remove(memory.id); }}
                                  aria-label={`${t("deleteMemory")}: ${memory.content.slice(0, 40)}`}
                                  title={t("deleteMemory")}
                                >
                                  <Trash2 size={16} aria-hidden="true" />
                                </button>
                              </>
                            )}
                          </div>
                          {results !== null && memory.scores && (
                            <p className="memory-scores-line" aria-label={t("memorySearchScores")} dir="ltr">
                              <span>{t("memorySearchScoreVector")}: {Number(memory.scores.vector ?? 0).toFixed(3)}</span>
                              <span>{t("memorySearchScoreKeyword")}: {Number(memory.scores.keyword ?? 0).toFixed(3)}</span>
                              <span>{t("memorySearchScoreCombined")}: {Number(memory.scores.combined ?? 0).toFixed(3)}</span>
                              <span>{t("memoryEmbeddingsWeight")}: {Number(memory.scores.vector_weight ?? 0).toFixed(2)}</span>
                            </p>
                          )}
                          {memory.reason?.trim() && (
                            <p className="memory-reason">
                              <span className="memory-reason-label">{t("memoryReasonLabel")}:</span>{" "}
                              <span dir="auto">{memory.reason}</span>
                            </p>
                          )}
                          {editing === memory.id ? (
                            <textarea
                              className="textarea"
                              style={{ minHeight: 70 }}
                              dir="auto"
                              value={editText}
                              onChange={(event) => setEditText(event.target.value)}
                              aria-label={t("edit")}
                              disabled={saveBusy}
                            />
                          ) : (
                            <div className="memory-content">{memory.content}</div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </>
              )}

              <RecallSection notify={notify} />

              <MemorySmartSections
                notify={notify}
                onChanged={() => { void loadMemories(true); void loadDeferredReviews(true); }}
              />
            </>
          )}

          {activeTab === "summary" && <MemorySummaryPanel />}

          {activeTab === "review" && (
            <div className="memory-review-queue">
              {reviewLoading && deferredReviews.length === 0 ? (
                <SkeletonCards count={2} lines={2} />
              ) : reviewError && deferredReviews.length === 0 ? (
                <ErrorState message={reviewError} onRetry={() => { void loadDeferredReviews(); }} />
              ) : (
                <>
                  {reviewError && (
                    <div style={{ marginBottom: "0.9rem" }}>
                      <ErrorState message={reviewError} onRetry={() => { void loadDeferredReviews(); }} />
                    </div>
                  )}
                  {deferredReviews.length === 0 ? (
                    <div className="empty-state">
                      <IconTile icon={Inbox} size={18} />
                      <strong>{t("memoryReviewsEmpty")}</strong>
                    </div>
                  ) : (
                    <div className="memory-review-list">
                      {deferredReviews.map((review) => (
                        <article key={review.id} className="memory-card memory-review-card">
                          <div className="memory-card-head" dir={dir}>
                            <span className="badge badge-accent">{kindLabel(review.kind, t)}</span>
                            <ScopeBadge scope={review.scope} />
                            {review.tags && <span className="badge">{review.tags}</span>}
                            <div style={{ flex: 1 }} />
                            {formatMemoryTime(review.created_at, lang) && (
                              <span className="memory-history-time">
                                <Clock size={16} aria-hidden="true" /> {t("memoryReviewCreatedAt")}: {formatMemoryTime(review.created_at, lang)}
                              </span>
                            )}
                          </div>
                          <p className="memory-review-candidate" dir="auto">{review.candidate}</p>
                          {review.reason?.trim() && (
                            <p className="memory-reason">
                              <span className="memory-reason-label">{t("memoryReviewProposalReason")}:</span>{" "}
                              <span dir="auto">{review.reason}</span>
                            </p>
                          )}
                          <div className="memory-review-actions">
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              onClick={() => setDecisionTarget({ review, action: "admit" })}
                            >
                              <CheckCircle2 size={16} aria-hidden="true" /> {t("memoryReviewAdmit")}
                            </button>
                            <button
                              type="button"
                              className="btn btn-danger btn-sm"
                              onClick={() => setDecisionTarget({ review, action: "refuse" })}
                            >
                              <XCircle size={16} aria-hidden="true" /> {t("memoryReviewRefuse")}
                            </button>
                          </div>
                        </article>
                      ))}
                    </div>
                  )}
                </>
              )}
            </div>
          )}

          {activeTab === "rejected" && <ReviewHistoryPanel />}
        </div>
      </div>

      {decisionTarget && (
        <DecisionDialog
          key={`${decisionTarget.review.id}-${decisionTarget.action}`}
          target={decisionTarget}
          onClose={() => setDecisionTarget(null)}
          onDone={handleDecisionDone}
          notify={notify}
        />
      )}
    </div>
  );
}
