import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle, CheckCircle2, Clock, Info, Pencil, Plus, RefreshCw, Sparkles, Trash2, X, XCircle,
} from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { Instinct } from "../types";
import { Modal, Spinner } from "../components/ui";
import { formatPreviewTime } from "../lib/previews";

type Notify = (msg: string, isError?: boolean) => void;
type InstinctDecision = "active" | "rejected" | "pending";
type Filter = "all" | InstinctDecision;

function normalizeInstinct(raw: unknown): Instinct | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = Number(item.id);
  if (!Number.isFinite(id)) return null;
  const tags = Array.isArray(item.tags) ? item.tags.map(String).filter(Boolean) : typeof item.tags === "string" ? item.tags.split(",").map((t) => t.trim()).filter(Boolean) : [];
  return {
    id,
    text: typeof item.text === "string" ? item.text : "",
    tags,
    scope: typeof item.scope === "string" ? item.scope : "global",
    status: typeof item.status === "string" ? item.status : "pending",
    confidence: Number.isFinite(Number(item.confidence)) ? Number(item.confidence) : 0.5,
    evidence: Array.isArray(item.evidence) ? item.evidence : [],
    created_at: Number(item.created_at) || 0,
    updated_at: Number(item.updated_at) || 0,
  };
}

function errorText(error: unknown, fallback: string): string {
  return (error as Error)?.message || fallback;
}

export default function InstinctsSection({ notify }: { notify: Notify }) {
  const { t, lang } = useI18n();
  const uid = useId();
  const tRef = useRef(t); tRef.current = t;
  const reqRef = useRef(0);
  const [filter, setFilter] = useState<Filter>("all");
  const [items, setItems] = useState<Instinct[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [extracting, setExtracting] = useState(false);
  const [extractResult, setExtractResult] = useState<{ count: number; skipped: number } | null>(null);
  const [extractError, setExtractError] = useState("");
  const [reviewingId, setReviewingId] = useState<number | null>(null);
  const [actionError, setActionError] = useState("");

  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<Instinct | null>(null);
  const [text, setText] = useState("");
  const [tags, setTags] = useState("");
  const [scope, setScope] = useState("global");
  const [confidence, setConfidence] = useState("0.5");
  const [fieldError, setFieldError] = useState("");
  const [saveError, setSaveError] = useState("");
  const [saving, setSaving] = useState(false);

  const [deleteTarget, setDeleteTarget] = useState<Instinct | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");

  const load = useCallback(async (silent = false) => {
    if (typeof api.instincts !== "function") return;
    const requestId = ++reqRef.current;
    if (!silent) setLoading(true);
    setError("");
    try {
      const res = await api.instincts(filter === "all" ? undefined : filter);
      if (requestId !== reqRef.current) return;
      setItems(Array.isArray(res?.instincts) ? res.instincts.map(normalizeInstinct).filter((i): i is Instinct => i !== null) : []);
    } catch (e) {
      if (requestId !== reqRef.current) return;
      setError(errorText(e, tRef.current("errorOccurred")));
    } finally {
      if (requestId === reqRef.current) setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    if (typeof api.instincts !== "function") return;
    void load();
  }, [load]);

  useEffect(() => () => { reqRef.current += 1; }, []);

  if (typeof api.instincts !== "function") return null;

  const openCreate = () => {
    setEditing(null);
    setText("");
    setTags("");
    setScope("global");
    setConfidence("0.5");
    setFieldError("");
    setSaveError("");
    setEditorOpen(true);
  };

  const openEdit = (item: Instinct) => {
    setEditing(item);
    setText(item.text);
    setTags(item.tags.join(", "));
    setScope(item.scope || "global");
    setConfidence(String(item.confidence));
    setFieldError("");
    setSaveError("");
    setEditorOpen(true);
  };

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    if (saving) return;
    const value = text.trim();
    if (!value) { setFieldError(t("instinctsTextRequired")); return; }
    if (value.length > 1000) { setFieldError(t("instinctsTextTooLong")); return; }
    const confNum = Number(confidence);
    if (!Number.isFinite(confNum) || confNum < 0 || confNum > 1) { setFieldError(t("instinctsConfidenceInvalid")); return; }
    const tagList = tags.split(",").map((tag) => tag.trim()).filter(Boolean);
    setFieldError("");
    setSaveError("");
    setSaving(true);
    try {
      const payload = { text: value, tags: tagList, scope, confidence: confNum };
      if (editing) {
        if (typeof api.updateInstinct !== "function") throw new Error(t("errorOccurred"));
        const res = await api.updateInstinct(editing.id, payload);
        const updated = normalizeInstinct(res?.instinct);
        if (updated) setItems((prev) => prev.map((item) => item.id === updated.id ? updated : item));
      } else {
        if (typeof api.createInstinct !== "function") throw new Error(t("errorOccurred"));
        const res = await api.createInstinct(payload);
        const created = normalizeInstinct(res?.instinct);
        if (created) setItems((prev) => (filter === "all" || created.status === filter ? [created, ...prev] : prev));
      }
      setEditorOpen(false);
      notify(t("instinctsSavedToast"));
      await load(true);
    } catch (e) {
      const message = errorText(e, t("errorOccurred"));
      setSaveError(message);
      notify(message, true);
    } finally {
      setSaving(false);
    }
  };

  const review = async (item: Instinct, decision: InstinctDecision) => {
    if (reviewingId !== null || item.status === decision) return;
    if (typeof api.reviewInstinct !== "function") return;
    setReviewingId(item.id);
    setActionError("");
    try {
      const res = await api.reviewInstinct(item.id, decision);
      const updated = normalizeInstinct(res?.instinct) || { ...item, status: decision };
      setItems((prev) => {
        if (filter !== "all" && updated.status !== filter) return prev.filter((row) => row.id !== item.id);
        return prev.map((row) => row.id === item.id ? updated : row);
      });
      notify(t("instinctsReviewedToast"));
    } catch (e) {
      const message = errorText(e, t("errorOccurred"));
      setActionError(message);
      notify(message, true);
    } finally {
      setReviewingId(null);
    }
  };

  const extract = async () => {
    if (extracting) return;
    if (typeof api.extractInstincts !== "function") return;
    setExtracting(true);
    setExtractError("");
    setExtractResult(null);
    try {
      const res = await api.extractInstincts();
      const created = Array.isArray(res?.created) ? res.created : [];
      const count = created.length || Number(res?.count || 0);
      setExtractResult({ count, skipped: Number(res?.skipped || 0) });
      notify(count > 0 ? `${tRef.current("instinctsExtractCount")}: ${count}` : tRef.current("instinctsExtractEmpty"));
      if (count > 0 && filter !== "all" && filter !== "pending") setFilter("pending");
      else await load(true);
    } catch (e) {
      const message = errorText(e, t("errorOccurred"));
      setExtractError(message);
      notify(message, true);
    } finally {
      setExtracting(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget || deleting) return;
    setDeleting(true);
    setDeleteError("");
    try {
      if (typeof api.deleteInstinct !== "function") throw new Error(t("errorOccurred"));
      await api.deleteInstinct(deleteTarget.id);
      setItems((prev) => prev.filter((item) => item.id !== deleteTarget.id));
      setDeleteTarget(null);
      notify(t("instinctsDeletedToast"));
    } catch (e) {
      const message = errorText(e, t("errorOccurred"));
      setDeleteError(message);
      notify(message, true);
    } finally {
      setDeleting(false);
    }
  };

  const statusLabel = (status: string) => status === "active" ? t("instinctsStatusActive") : status === "rejected" ? t("instinctsStatusRejected") : t("instinctsStatusPending");
  const statusTone = (status: string) => status === "active" ? "badge-ok" : status === "rejected" ? "badge-danger" : "badge-warn";
  const filters: { id: Filter; key: "instinctsFilterAll" | "instinctsFilterPending" | "instinctsFilterActive" | "instinctsFilterRejected" }[] = [
    { id: "all", key: "instinctsFilterAll" },
    { id: "pending", key: "instinctsFilterPending" },
    { id: "active", key: "instinctsFilterActive" },
    { id: "rejected", key: "instinctsFilterRejected" },
  ];

  return (
    <section className="learning-section instincts-section" aria-labelledby={`${uid}-instincts-title`}>
      <div className="learning-section-head">
        <div>
          <h2 id={`${uid}-instincts-title`} className="learning-section-title">
            <Sparkles size={18} aria-hidden="true" /> {t("instinctsTitle")}
            <span className="badge">{items.length}</span>
          </h2>
          <p className="learning-section-hint">{t("instinctsSub")}</p>
        </div>
        <div className="panel-actions">
          <button type="button" className="btn btn-sm" onClick={() => { void load(); }} disabled={loading} aria-label={t("refresh")} title={t("refresh")}>
            {loading ? <Spinner /> : <RefreshCw size={14} aria-hidden="true" />}
          </button>
          <button type="button" className="btn btn-sm" onClick={() => { void extract(); }} disabled={extracting}>
            {extracting ? <Spinner /> : <Sparkles size={14} aria-hidden="true" />} {extracting ? t("instinctsExtracting") : t("instinctsExtract")}
          </button>
          <button type="button" className="btn btn-sm btn-primary" onClick={openCreate}>
            <Plus size={14} aria-hidden="true" /> {t("instinctsNew")}
          </button>
        </div>
      </div>

      <p className="learning-decision-note" role="note"><Info size={15} aria-hidden="true" /> {t("instinctsExtractNote")}</p>

      <div className="instinct-filter" role="group" aria-label={t("instinctsFilterLabel")}>
        {filters.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`insights-range-btn ${filter === item.id ? "active" : ""}`.trim()}
            aria-pressed={filter === item.id}
            onClick={() => setFilter(item.id)}
          >
            {t(item.key)}
          </button>
        ))}
      </div>

      {extractError && (
        <div className="inline-alert error" role="alert">
          <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span dir="auto">{extractError}</span></div>
        </div>
      )}
      {extractResult && (
        <div className="inline-alert ok" role="status" aria-live="polite">
          <CheckCircle2 size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow">
            {extractResult.count > 0
              ? <span>{t("instinctsExtractCount")}: <bdi className="mono">{extractResult.count}</bdi> · {t("instinctsSkipped")}: <bdi className="mono">{extractResult.skipped}</bdi></span>
              : <span>{t("instinctsExtractEmpty")}</span>}
          </div>
        </div>
      )}
      {actionError && (
        <div className="inline-alert error" role="alert">
          <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span dir="auto">{actionError}</span></div>
        </div>
      )}

      {loading && items.length === 0 ? (
        <p className="plugins-loading-text" role="status"><Spinner /> {t("loading")}</p>
      ) : error && items.length === 0 ? (
        <div className="inline-alert error" role="alert">
          <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span dir="auto">{error}</span></div>
          <button type="button" className="btn btn-sm" onClick={() => { void load(); }}>{t("retry")}</button>
        </div>
      ) : items.length === 0 ? (
        <div className="empty-state learning-empty">
          <Sparkles size={24} aria-hidden="true" />
          <strong>{t("instinctsEmpty")}</strong>
        </div>
      ) : (
        <>
          {error && (
            <div className="inline-alert error" role="alert">
              <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow"><span dir="auto">{error}</span></div>
              <button type="button" className="btn btn-sm" onClick={() => { void load(); }}>{t("retry")}</button>
            </div>
          )}
          <div className="instinct-list">
            {items.map((item) => (
              <article key={item.id} className="card instinct-card">
                <div className="memory-card-head">
                  <span className={`badge ${statusTone(item.status)}`} role="status">
                    {item.status === "active" ? <CheckCircle2 size={12} aria-hidden="true" /> : item.status === "rejected" ? <XCircle size={12} aria-hidden="true" /> : <Clock size={12} aria-hidden="true" />}
                    {statusLabel(item.status)}
                  </span>
                  <span className="badge">{item.scope}</span>
                  <span className="badge mono" dir="ltr">{Math.round(item.confidence * 100)}%</span>
                  {item.tags.map((tag) => <span key={tag} className="badge">{tag}</span>)}
                  {item.created_at ? <span className="learning-time"><Clock size={13} aria-hidden="true" /> {formatPreviewTime(item.created_at, lang)}</span> : null}
                  <div style={{ flex: 1 }} />
                  <button type="button" className="btn btn-sm btn-icon" onClick={() => openEdit(item)} aria-label={`${t("instinctsEdit")}: ${item.text.slice(0, 40)}`} title={t("instinctsEdit")}>
                    <Pencil size={13} aria-hidden="true" />
                  </button>
                  <button type="button" className="btn btn-sm btn-danger btn-icon" onClick={() => { setDeleteError(""); setDeleteTarget(item); }} aria-label={`${t("instinctsDelete")}: ${item.text.slice(0, 40)}`} title={t("instinctsDelete")}>
                    <Trash2 size={13} aria-hidden="true" />
                  </button>
                </div>
                <p className="instinct-text" dir="auto">{item.text}</p>
                {item.evidence.length > 0 && (
                  <ul className="instinct-evidence" aria-label={t("instinctsEvidenceLabel")}>
                    {item.evidence.slice(0, 3).map((ev, index) => (
                      <li key={index} dir="auto">{typeof ev === "string" ? ev : JSON.stringify(ev)}</li>
                    ))}
                  </ul>
                )}
                <div className="learning-card-actions">
                  <button type="button" className="btn btn-sm btn-primary" onClick={() => { void review(item, "active"); }} disabled={reviewingId !== null || item.status === "active"}>
                    {reviewingId === item.id ? <Spinner /> : <CheckCircle2 size={14} aria-hidden="true" />} {t("instinctsReviewActive")}
                  </button>
                  <button type="button" className="btn btn-sm btn-danger" onClick={() => { void review(item, "rejected"); }} disabled={reviewingId !== null || item.status === "rejected"}>
                    {reviewingId === item.id ? <Spinner /> : <XCircle size={14} aria-hidden="true" />} {t("instinctsReviewRejected")}
                  </button>
                  <button type="button" className="btn btn-sm" onClick={() => { void review(item, "pending"); }} disabled={reviewingId !== null || item.status === "pending"}>
                    {reviewingId === item.id ? <Spinner /> : <Clock size={14} aria-hidden="true" />} {t("instinctsReviewPending")}
                  </button>
                </div>
              </article>
            ))}
          </div>
        </>
      )}

      <Modal open={editorOpen} title={editing ? t("instinctsEditTitle") : t("instinctsCreateTitle")} onClose={() => { if (!saving) setEditorOpen(false); }} maxWidth={560}>
        <form className="access-form" noValidate onSubmit={(event) => { void submit(event); }}>
          <div className="field">
            <label className="label" htmlFor={`${uid}-instinct-text`}>{t("instinctsTextLabel")}</label>
            <textarea
              id={`${uid}-instinct-text`}
              className="textarea"
              style={{ minHeight: 110 }}
              dir="auto"
              maxLength={1000}
              value={text}
              disabled={saving}
              aria-invalid={Boolean(fieldError)}
              onChange={(event) => { setText(event.target.value); if (fieldError) setFieldError(""); }}
            />
          </div>
          <div className="ch-config-grid">
            <div className="field">
              <label className="label" htmlFor={`${uid}-instinct-tags`}>{t("instinctsTagsLabel")}</label>
              <input id={`${uid}-instinct-tags`} className="input" dir="auto" value={tags} disabled={saving} onChange={(event) => setTags(event.target.value)} />
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-instinct-scope`}>{t("instinctsScopeLabel")}</label>
              <select id={`${uid}-instinct-scope`} className="select" value={scope} disabled={saving} onChange={(event) => setScope(event.target.value)}>
                <option value="global">{t("memoryScopeGlobal")}</option>
                <option value="project">{t("memoryScopeProject")}</option>
                <option value="session">{t("memoryScopeSession")}</option>
              </select>
            </div>
          </div>
          <div className="field">
            <label className="label" htmlFor={`${uid}-instinct-confidence`}>{t("instinctsConfidenceLabel")}</label>
            <input
              id={`${uid}-instinct-confidence`}
              className="input mono"
              type="number"
              min={0}
              max={1}
              step={0.05}
              dir="ltr"
              value={confidence}
              disabled={saving}
              aria-invalid={Boolean(fieldError) && fieldError === t("instinctsConfidenceInvalid")}
              onChange={(event) => { setConfidence(event.target.value); if (fieldError) setFieldError(""); }}
            />
            <div className="field-hint">{t("instinctsConfidenceHint")}</div>
            {fieldError && <div className="field-error" role="alert">{fieldError}</div>}
          </div>
          {saveError && (
            <div className="inline-alert error" role="alert">
              <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow"><span dir="auto">{saveError}</span></div>
            </div>
          )}
          <div className="import-actions">
            <button type="button" className="btn" onClick={() => setEditorOpen(false)} disabled={saving}>{t("cancel")}</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? <Spinner /> : <CheckCircle2 size={15} aria-hidden="true" />} {saving ? t("saving") : t("instinctsSave")}
            </button>
          </div>
        </form>
      </Modal>

      <Modal open={deleteTarget !== null} title={t("instinctsDeleteTitle")} onClose={() => { if (!deleting) setDeleteTarget(null); }} maxWidth={440}>
        {deleteTarget && (
          <div className="access-form">
            <p>{t("instinctsDeleteConfirm")}</p>
            <div className="memory-smart-item"><p className="instinct-text" dir="auto">{deleteTarget.text}</p></div>
            {deleteError && (
              <div className="inline-alert error" role="alert">
                <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow"><span dir="auto">{deleteError}</span></div>
              </div>
            )}
            <div className="import-actions">
              <button type="button" className="btn" onClick={() => setDeleteTarget(null)} disabled={deleting}>{t("cancel")}</button>
              <button type="button" className="btn btn-danger" onClick={() => { void confirmDelete(); }} disabled={deleting}>
                {deleting ? <Spinner /> : <Trash2 size={15} aria-hidden="true" />} {t("instinctsDelete")}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </section>
  );
}
