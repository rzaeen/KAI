import { useCallback, useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle, BookOpen, Brain, CheckCircle2, Clock, FileText, GraduationCap, Info, RefreshCw, Sparkles, XCircle,
} from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type {
  LearningStatus, MemoryReview, SkillDraft, SkillDraftActivation, SkillDraftDecisionResponse,
} from "../types";
import { ErrorState, Modal, SkeletonCards, Spinner } from "../components/ui";
import IconTile from "../components/IconTile";
import InstinctsSection from "./InstinctsSection";

type Notify = (msg: string, isError?: boolean) => void;
type DraftFilter = "all" | "pending" | "approved" | "refused";
type DecisionTarget =
  | { kind: "memory"; action: "admit" | "refuse"; review: MemoryReview }
  | { kind: "draft"; action: "approve" | "refuse"; draft: SkillDraft };

const FILTERS: DraftFilter[] = ["all", "pending", "approved", "refused"];
const FILTER_KEYS = {
  all: "learningDraftFilterAll",
  pending: "learningDraftFilterPending",
  approved: "learningDraftFilterApproved",
  refused: "learningDraftFilterRefused",
} as const;

function finiteNumber(value: unknown): number {
  const num = Number(value);
  return Number.isFinite(num) ? num : 0;
}

function normalizeStatus(raw: LearningStatus | undefined): LearningStatus {
  const src = raw && typeof raw === "object" ? raw : ({} as Partial<LearningStatus>);
  return {
    learning_loop_enabled: Boolean(src.learning_loop_enabled),
    memory_nudges: Boolean(src.memory_nudges),
    session_summaries: Boolean(src.session_summaries),
    pending_memory_reviews: finiteNumber(src.pending_memory_reviews),
    pending_skill_drafts: finiteNumber(src.pending_skill_drafts),
  };
}

function normalizeDraft(raw: unknown): SkillDraft | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = Number(item.id);
  if (!Number.isFinite(id)) return null;
  return {
    id,
    name: typeof item.name === "string" ? item.name : "",
    base_skill: typeof item.base_skill === "string" ? item.base_skill : "",
    kind: typeof item.kind === "string" ? item.kind : "new",
    description: typeof item.description === "string" ? item.description : "",
    instructions: typeof item.instructions === "string" ? item.instructions : "",
    tags: typeof item.tags === "string" ? item.tags : "",
    status: typeof item.status === "string" ? item.status : "pending",
    source_session_id: typeof item.source_session_id === "string" ? item.source_session_id : "",
    source_run_id: typeof item.source_run_id === "string" ? item.source_run_id : "",
    reason: typeof item.reason === "string" ? item.reason : "",
    reviewer: typeof item.reviewer === "string" ? item.reviewer : "",
    created_at: item.created_at !== undefined && item.created_at !== null ? finiteNumber(item.created_at) : undefined,
    decided_at: item.decided_at !== undefined && item.decided_at !== null ? finiteNumber(item.decided_at) : null,
  };
}

function normalizeDrafts(raw: { drafts?: unknown; skill_drafts?: unknown } | undefined): SkillDraft[] {
  const list = Array.isArray(raw?.drafts) ? raw.drafts : Array.isArray(raw?.skill_drafts) ? raw.skill_drafts : [];
  return list.map(normalizeDraft).filter((draft): draft is SkillDraft => draft !== null);
}

function toMillis(value: unknown): number {
  if (value === null || value === undefined || value === "") return 0;
  const num = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(num)) return 0;
  return num < 1e12 ? num * 1000 : num;
}

function formatTime(value: unknown, lang: "ar" | "en"): string {
  const ms = toMillis(value);
  if (!ms) return "";
  try {
    return new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : "en", {
      dateStyle: "short", timeStyle: "short",
    }).format(new Date(ms));
  } catch {
    return new Date(ms).toLocaleString();
  }
}

function kindLabel(kind: string, t: (key: "fact" | "preference" | "summary") => string): string {
  if (kind === "fact") return t("fact");
  if (kind === "preference") return t("preference");
  if (kind === "summary") return t("summary");
  return kind || "—";
}

function scopeLabel(scope: unknown, t: (key: "memoryScopeGlobal" | "memoryScopeProject" | "memoryScopeSession") => string): string {
  const value = typeof scope === "string" ? scope.toLowerCase() : "global";
  if (value === "project") return t("memoryScopeProject");
  if (value === "session") return t("memoryScopeSession");
  return t("memoryScopeGlobal");
}

function draftStatusLabel(status: string, t: (key: "learningDraftStatusPending" | "learningDraftStatusApproved" | "learningDraftStatusRefused") => string): string {
  if (status === "approved") return t("learningDraftStatusApproved");
  if (status === "refused") return t("learningDraftStatusRefused");
  return t("learningDraftStatusPending");
}

function draftKindLabel(kind: string, t: (key: "learningDraftKindNew" | "learningDraftKindImprovement") => string): string {
  return kind === "improvement" ? t("learningDraftKindImprovement") : t("learningDraftKindNew");
}

function DecisionDialog({
  target, onClose, onDone, notify,
}: {
  target: DecisionTarget;
  onClose: () => void;
  onDone: (target: DecisionTarget, response: unknown) => void;
  notify: Notify;
}) {
  const { t, lang } = useI18n();
  const uid = useId();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const trimmed = reason.trim();
  const canConfirm = trimmed.length > 0 && !busy;

  const title = target.kind === "memory"
    ? (target.action === "admit" ? t("memoryReviewAdmitTitle") : t("memoryReviewRefuseTitle"))
    : (target.action === "approve" ? t("learningDraftApproveTitle") : t("learningDraftRefuseTitle"));
  const confirmLabel = target.kind === "memory"
    ? (target.action === "admit" ? t("memoryReviewAdmitConfirm") : t("memoryReviewRefuseConfirm"))
    : (target.action === "approve" ? t("learningDraftApprove") : t("learningDraftRefuse"));

  const requestClose = () => { if (!busy) onClose(); };

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!canConfirm) return;
    setBusy(true);
    setError("");
    try {
      let response: unknown;
      if (target.kind === "memory") {
        if (typeof api[target.action === "admit" ? "admitMemoryReview" : "refuseMemoryReview"] !== "function") {
          throw new Error(t("errorOccurred"));
        }
        response = target.action === "admit"
          ? await api.admitMemoryReview(target.review.id, trimmed)
          : await api.refuseMemoryReview(target.review.id, trimmed);
      } else {
        if (typeof api[target.action === "approve" ? "approveSkillDraft" : "refuseSkillDraft"] !== "function") {
          throw new Error(t("errorOccurred"));
        }
        response = target.action === "approve"
          ? await api.approveSkillDraft(target.draft.id, trimmed)
          : await api.refuseSkillDraft(target.draft.id, trimmed);
      }
      onDone(target, response);
    } catch (e) {
      const message = (e as Error).message || t("errorOccurred");
      setError(message);
      notify(message, true);
      setBusy(false);
    }
  };

  return (
    <Modal open title={title} onClose={requestClose} maxWidth={540}>
      <form className="learning-decision-form" onSubmit={submit}>
        <div className="memory-decision-preview">
          <div className="memory-card-head">
            {target.kind === "memory" ? (
              <>
                <span className="badge badge-accent">{kindLabel(target.review.kind, t)}</span>
                <span className="badge">{scopeLabel(target.review.scope, t)}</span>
                {target.review.tags && <span className="badge">{target.review.tags}</span>}
              </>
            ) : (
              <>
                <span className="badge badge-accent">{draftKindLabel(target.draft.kind, t)}</span>
                <span className="badge">{draftStatusLabel(target.draft.status, t)}</span>
                {target.draft.base_skill && (
                  <span className="badge">
                    {t("learningDraftBaseSkill")}: <bdi className="mono" dir="ltr">{target.draft.base_skill}</bdi>
                  </span>
                )}
              </>
            )}
          </div>
          {target.kind === "memory" ? (
            <>
              <p className="memory-review-candidate" dir="auto">{target.review.candidate}</p>
              {target.review.reason?.trim() && (
                <p className="memory-reason">
                  <span className="memory-reason-label">{t("memoryReviewProposalReason")}:</span>{" "}
                  <span dir="auto">{target.review.reason}</span>
                </p>
              )}
            </>
          ) : (
            <>
              <p className="learning-draft-name" dir="auto">{target.draft.name}</p>
              {target.draft.description && <p className="learning-draft-desc" dir="auto">{target.draft.description}</p>}
              <div className="learning-draft-preview-block">
                <span className="memory-reason-label">{t("learningDraftContentPreview")}</span>
                <pre className="learning-draft-instructions" dir="auto">
                  {target.draft.instructions?.trim() ? target.draft.instructions : t("learningDraftInstructionsEmpty")}
                </pre>
              </div>
              {target.draft.created_at && (
                <p className="learning-draft-meta">
                  <Clock size={14} aria-hidden="true" /> {t("learningDraftCreated")}: {formatTime(target.draft.created_at, lang)}
                </p>
              )}
            </>
          )}
        </div>

        <div className="field">
          <label className="label" htmlFor={`${uid}-learning-reason`}>{t("memoryReviewReasonLabel")}</label>
          <textarea
            id={`${uid}-learning-reason`}
            className="textarea"
            style={{ minHeight: 82 }}
            dir="auto"
            data-autofocus
            value={reason}
            maxLength={500}
            placeholder={t("memoryReviewReasonPlaceholder")}
            aria-invalid={Boolean(error) || (reason.length > 0 && !trimmed)}
            aria-describedby={`${uid}-learning-reason-hint`}
            disabled={busy}
            onChange={(event) => {
              setReason(event.target.value);
              if (error) setError("");
            }}
          />
          <div id={`${uid}-learning-reason-hint`} className="field-hint">{t("learningDecisionHint")}</div>
          {reason.length > 0 && !trimmed && (
            <div className="field-error" role="alert">{t("memoryReviewReasonRequired")}</div>
          )}
        </div>

        {error && (
          <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
            <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <div className="grow">
              <strong>{t("learningDecisionErrorTitle")}</strong>
              <span dir="auto" style={{ overflowWrap: "anywhere" }}>{error}</span>
            </div>
          </div>
        )}

        <div className="import-actions">
          <button type="button" className="btn" onClick={requestClose} disabled={busy}>
            {t("cancel")}
          </button>
          <button type="submit" className="btn btn-primary" disabled={!canConfirm}>
            {busy ? <Spinner /> : target.action === "admit" || target.action === "approve"
              ? <CheckCircle2 size={15} aria-hidden="true" />
              : <XCircle size={15} aria-hidden="true" />}
            {busy ? t("saving") : confirmLabel}
          </button>
        </div>
      </form>
    </Modal>
  );
}

export default function LearningPanel({ notify }: { notify: Notify }) {
  const { t, lang } = useI18n();
  const uid = useId();
  const tRef = useRef(t);
  tRef.current = t;
  const reqRef = useRef(0);
  const [status, setStatus] = useState<LearningStatus | null>(null);
  const [reviews, setReviews] = useState<MemoryReview[]>([]);
  const [drafts, setDrafts] = useState<SkillDraft[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<DraftFilter>("all");
  const [target, setTarget] = useState<DecisionTarget | null>(null);
  const [activationError, setActivationError] = useState("");
  const [activationNotice, setActivationNotice] = useState("");

  const load = useCallback(async () => {
    const requestId = ++reqRef.current;
    setLoading(true);
    setError("");
    setActivationError("");
    setActivationNotice("");
    try {
      if (
        typeof api.learningStatus !== "function"
        || typeof api.memoryReviews !== "function"
        || (typeof api.learningDrafts !== "function" && typeof api.skillDrafts !== "function")
      ) throw new Error(tRef.current("errorOccurred"));
      const draftsPromise = (typeof api.learningDrafts === "function"
        ? api.learningDrafts().catch((error: unknown) => {
          if (typeof api.skillDrafts === "function") return api.skillDrafts();
          throw error;
        })
        : api.skillDrafts());
      const [statusRes, draftsRes, reviewsRes] = await Promise.all([
        api.learningStatus(),
        draftsPromise,
        api.memoryReviews("deferred"),
      ]);
      if (requestId !== reqRef.current) return;
      setStatus(normalizeStatus(statusRes));
      setDrafts(normalizeDrafts(draftsRes));
      const reviewList = Array.isArray(reviewsRes?.reviews) ? reviewsRes.reviews : [];
      setReviews(reviewList.filter((review) => !review.decision || review.decision === "deferred"));
    } catch (e) {
      if (requestId !== reqRef.current) return;
      setError((e as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === reqRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    return () => { reqRef.current += 1; };
  }, [load]);

  const filteredDrafts = useMemo(
    () => drafts.filter((draft) => filter === "all" || draft.status === filter),
    [drafts, filter],
  );

  const handleDone = (decided: DecisionTarget, response: unknown) => {
    setTarget(null);
    setActivationError("");
    setActivationNotice("");
    if (decided.kind === "memory") {
      const admitted = decided.action === "admit";
      setReviews((prev) => prev.filter((review) => review.id !== decided.review.id));
      setStatus((prev) => prev ? {
        ...prev,
        pending_memory_reviews: Math.max(0, prev.pending_memory_reviews - 1),
      } : prev);
      notify(admitted ? t("memoryReviewAdmitted") : t("memoryReviewRefused"));
      return;
    }
    const res = response && typeof response === "object" ? response as SkillDraftDecisionResponse : null;
    const updated = normalizeDraft(res?.draft);
    if (updated) {
      setDrafts((prev) => prev.map((draft) => draft.id === updated.id ? updated : draft));
    }
    if (decided.draft.status === "pending" && updated && updated.status !== "pending") {
      setStatus((prev) => prev ? {
        ...prev,
        pending_skill_drafts: Math.max(0, prev.pending_skill_drafts - 1),
      } : prev);
    }
    const approval = decided.action === "approve";
    notify(approval ? t("learningDraftApprovedToast") : t("learningDraftRefusedToast"));
    if (approval) {
      const activation: SkillDraftActivation | null | undefined = res?.activation;
      if (activation && activation.ok === false) {
        setActivationError(activation.error || t("learningDraftActivationFailed"));
      } else if (activation && activation.ok === true) {
        const skillName = activation.skill && typeof activation.skill.name === "string" ? activation.skill.name : "";
        setActivationNotice(skillName ? `${t("learningDraftActivated")} (${skillName})` : t("learningDraftActivated"));
      }
    }
  };

  const pendingReviewsCount = status ? status.pending_memory_reviews : reviews.length;
  const pendingDraftsCount = status ? status.pending_skill_drafts : drafts.filter((draft) => draft.status === "pending").length;

  return (
    <div className="panel-scroll">
      <div className="panel-inner learning-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <div className="learning-head-title">
              <IconTile icon={GraduationCap} size={18} />
              <h1 className="panel-title" style={{ margin: 0 }}>{t("learning")}</h1>
            </div>
            <p className="panel-sub" style={{ marginTop: "0.35rem" }}>{t("learningSub")}</p>
          </div>
          <div className="panel-actions">
            <button
              type="button"
              className="btn"
              onClick={() => { void load(); }}
              disabled={loading}
              aria-label={t("refresh")}
              title={t("refresh")}
            >
              {loading ? <Spinner /> : <RefreshCw size={15} aria-hidden="true" />} {t("refresh")}
            </button>
          </div>
        </div>

        <p className="learning-decision-note" role="note">
          <Info size={16} aria-hidden="true" /> {t("learningDecisionHint")}
        </p>

        {loading && !status ? (
          <div role="status" aria-live="polite">
            <p className="plugins-loading-text"><Spinner /> {t("learningLoading")}</p>
            <SkeletonCards count={2} lines={3} />
          </div>
        ) : error && !status ? (
          <ErrorState message={error} onRetry={() => { void load(); }} />
        ) : (
          <>
            {error && <div style={{ marginBottom: "0.9rem" }}><ErrorState message={error} onRetry={() => { void load(); }} /></div>}

            {status && (
              <div className="learning-status-grid">
                <div className="learning-stat">
                  <span className="learning-stat-icon" aria-hidden="true"><Brain size={18} /></span>
                  <div className="learning-stat-text">
                    <span className="learning-stat-label">{t("learningPendingMemory")}</span>
                    <span className="learning-stat-value mono" dir="ltr">{pendingReviewsCount}</span>
                  </div>
                </div>
                <div className="learning-stat">
                  <span className="learning-stat-icon" aria-hidden="true"><BookOpen size={18} /></span>
                  <div className="learning-stat-text">
                    <span className="learning-stat-label">{t("learningPendingDrafts")}</span>
                    <span className="learning-stat-value mono" dir="ltr">{pendingDraftsCount}</span>
                  </div>
                </div>
                <div className="learning-flags" role="status">
                  <span className={`badge ${status.learning_loop_enabled ? "badge-ok" : ""}`}>
                    {status.learning_loop_enabled
                      ? <CheckCircle2 size={12} aria-hidden="true" />
                      : <XCircle size={12} aria-hidden="true" />}
                    {status.learning_loop_enabled ? t("learningLoopOn") : t("learningLoopOff")}
                  </span>
                  <span className={`badge ${status.memory_nudges ? "badge-accent" : ""}`}>
                    {t("learningMemoryNudges")}: {status.memory_nudges ? t("stateOn") : t("stateOff")}
                  </span>
                  <span className={`badge ${status.session_summaries ? "badge-accent" : ""}`}>
                    {t("learningSessionSummaries")}: {status.session_summaries ? t("stateOn") : t("stateOff")}
                  </span>
                </div>
              </div>
            )}

            {activationError && (
              <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
                <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <strong>{t("learningDraftActivationFailed")}</strong>
                  <span dir="auto" style={{ overflowWrap: "anywhere" }}>{activationError}</span>
                </div>
              </div>
            )}
            {activationNotice && (
              <div className="inline-alert ok" role="status" aria-live="polite">
                <CheckCircle2 size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow"><span dir="auto">{activationNotice}</span></div>
              </div>
            )}

            <section className="learning-section" aria-labelledby={`${uid}-memory-title`}>
              <div className="learning-section-head">
                <h2 id={`${uid}-memory-title`} className="learning-section-title">
                  <Brain size={18} aria-hidden="true" /> {t("learningMemorySection")}
                  <span className="badge">{reviews.length}</span>
                </h2>
              </div>
              {reviews.length === 0 ? (
                <div className="empty-state learning-empty">
                  <Brain size={26} aria-hidden="true" />
                  <strong>{t("learningMemoryEmpty")}</strong>
                </div>
              ) : (
                <div className="learning-card-list">
                  {reviews.map((review) => (
                    <article key={review.id} className="card memory-card learning-card">
                      <div className="memory-card-head">
                        <span className="badge badge-accent">{kindLabel(review.kind, t)}</span>
                        <span className="badge">{scopeLabel(review.scope, t)}</span>
                        {review.tags && <span className="badge">{review.tags}</span>}
                        {formatTime(review.created_at, lang) && (
                          <span className="learning-time"><Clock size={14} aria-hidden="true" /> {formatTime(review.created_at, lang)}</span>
                        )}
                      </div>
                      <p className="memory-review-candidate" dir="auto">{review.candidate}</p>
                      {review.reason?.trim() && (
                        <p className="memory-reason">
                          <span className="memory-reason-label">{t("memoryReviewProposalReason")}:</span>{" "}
                          <span dir="auto">{review.reason}</span>
                        </p>
                      )}
                      <div className="learning-card-actions">
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          onClick={() => setTarget({ kind: "memory", action: "admit", review })}
                        >
                          <CheckCircle2 size={15} aria-hidden="true" /> {t("learningMemoryApprove")}
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={() => setTarget({ kind: "memory", action: "refuse", review })}
                        >
                          <XCircle size={15} aria-hidden="true" /> {t("learningMemoryRefuse")}
                        </button>
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </section>

            <section className="learning-section" aria-labelledby={`${uid}-drafts-title`}>
              <div className="learning-section-head">
                <h2 id={`${uid}-drafts-title`} className="learning-section-title">
                  <BookOpen size={18} aria-hidden="true" /> {t("learningDraftsSection")}
                  <span className="badge">{filteredDrafts.length}</span>
                </h2>
                <div className="learning-filter" role="group" aria-label={t("learningDraftFilterLabel")}>
                  {FILTERS.map((item) => (
                    <button
                      key={item}
                      type="button"
                      className={`insights-range-btn ${filter === item ? "active" : ""}`.trim()}
                      aria-pressed={filter === item}
                      onClick={() => setFilter(item)}
                    >
                      {t(FILTER_KEYS[item])}
                    </button>
                  ))}
                </div>
              </div>
              {filteredDrafts.length === 0 ? (
                <div className="empty-state learning-empty">
                  <BookOpen size={26} aria-hidden="true" />
                  <strong>{t("learningDraftsEmpty")}</strong>
                </div>
              ) : (
                <div className="learning-card-list">
                  {filteredDrafts.map((draft) => {
                    const pending = draft.status === "pending";
                    const approved = draft.status === "approved";
                    const refused = draft.status === "refused";
                    return (
                      <article key={draft.id} className="card learning-card learning-draft-card">
                        <div className="learning-draft-head">
                          <div className="learning-draft-title-wrap">
                            <h3 className="learning-draft-name" dir="auto">{draft.name || "—"}</h3>
                            <div className="memory-card-head">
                              <span className="badge badge-accent">
                                {draft.kind === "improvement" ? <Sparkles size={12} aria-hidden="true" /> : <BookOpen size={12} aria-hidden="true" />}
                                {draftKindLabel(draft.kind, t)}
                              </span>
                              {draft.base_skill && (
                                <span className="badge">
                                  {t("learningDraftBaseSkill")}: <bdi className="mono" dir="ltr">{draft.base_skill}</bdi>
                                </span>
                              )}
                              {draft.tags && <span className="badge">{draft.tags}</span>}
                            </div>
                          </div>
                          <span className={`badge ${approved ? "badge-ok" : refused ? "badge-danger" : "badge-warn"}`} role="status">
                            {approved
                              ? <CheckCircle2 size={12} aria-hidden="true" />
                              : refused
                                ? <XCircle size={12} aria-hidden="true" />
                                : <Clock size={12} aria-hidden="true" />}
                            {draftStatusLabel(draft.status, t)}
                          </span>
                        </div>

                        {draft.description && <p className="learning-draft-desc" dir="auto">{draft.description}</p>}

                        <div className="learning-draft-preview-block">
                          <span className="memory-reason-label"><FileText size={14} aria-hidden="true" /> {t("learningDraftContentPreview")}</span>
                          <pre className="learning-draft-instructions" dir="auto">
                            {draft.instructions?.trim() ? draft.instructions : t("learningDraftInstructionsEmpty")}
                          </pre>
                        </div>

                        <div className="learning-draft-meta-row">
                          {draft.reason?.trim() && (
                            <span>
                              <span className="memory-reason-label">{t("learningDraftProposedReason")}:</span>{" "}
                              <span dir="auto">{draft.reason}</span>
                            </span>
                          )}
                          {draft.created_at && (
                            <span><Clock size={14} aria-hidden="true" /> {t("learningDraftCreated")}: {formatTime(draft.created_at, lang)}</span>
                          )}
                          {draft.decided_at && (
                            <span><Clock size={14} aria-hidden="true" /> {t("learningDraftDecided")}: {formatTime(draft.decided_at, lang)}</span>
                          )}
                          {draft.reviewer?.trim() && (
                            <span>{t("learningDraftReviewer")}: <bdi dir="auto">{draft.reviewer}</bdi></span>
                          )}
                          {draft.source_session_id && (
                            <span>{t("learningDraftSourceSession")}: <bdi className="mono" dir="ltr">{draft.source_session_id}</bdi></span>
                          )}
                          {draft.source_run_id && (
                            <span>{t("learningDraftSourceRun")}: <bdi className="mono" dir="ltr">{draft.source_run_id}</bdi></span>
                          )}
                        </div>

                        {pending && (
                          <div className="learning-card-actions">
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              onClick={() => setTarget({ kind: "draft", action: "approve", draft })}
                            >
                              <CheckCircle2 size={15} aria-hidden="true" /> {t("learningDraftApprove")}
                            </button>
                            <button
                              type="button"
                              className="btn btn-danger btn-sm"
                              onClick={() => setTarget({ kind: "draft", action: "refuse", draft })}
                            >
                              <XCircle size={15} aria-hidden="true" /> {t("learningDraftRefuse")}
                            </button>
                          </div>
                        )}
                      </article>
                    );
                  })}
                </div>
              )}
            </section>

            <InstinctsSection notify={notify} />
          </>
        )}
      </div>

      {target && (
        <DecisionDialog
          target={target}
          onClose={() => setTarget(null)}
          onDone={handleDone}
          notify={notify}
        />
      )}
    </div>
  );
}
