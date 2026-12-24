import { useCallback, useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle, Brain, CheckCircle2, Clock, Database, FileText, GitBranch, Info, Link2, Pencil, Plus,
  RefreshCw, Search, Sparkles, Trash2, X, XCircle,
} from "lucide-react";
import { ApiError, api } from "../api";
import { useI18n } from "../i18n";
import type {
  GraphEntity, GraphRelation, MemoryBlock, MemoryConflict, MemoryEmbeddingsBackfillResult,
  MemoryEmbeddingsStatus, MemoryReflectResponse,
} from "../types";
import { Modal, Spinner } from "../components/ui";
import { formatPreviewTime } from "../lib/previews";

type Notify = (msg: string, isError?: boolean) => void;
type ConflictStatus = "pending" | "resolved" | "all";
type ResolveAction = "keep_old" | "use_new" | "merge";

const BLOCK_MAX = 2000;

function errorText(error: unknown, fallback: string): string {
  return (error as Error)?.message || fallback;
}

function normalizeEmbeddingStatus(raw: unknown): MemoryEmbeddingsStatus {
  const src = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  const num = (v: unknown) => (Number.isFinite(Number(v)) ? Number(v) : 0);
  return {
    model: typeof src.model === "string" ? src.model : "",
    hybrid_search: Boolean(src.hybrid_search),
    vector_weight: num(src.vector_weight),
    total_memories: num(src.total_memories),
    embedded: num(src.embedded),
    missing: num(src.missing),
    available: Boolean(src.available),
  };
}

function formatPercent(value: number): string {
  if (!Number.isFinite(value)) return "—";
  return `${(value <= 1 ? value * 100 : value).toFixed(1)}%`;
}

function normalizeConflict(raw: unknown): MemoryConflict | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = Number(item.id);
  if (!Number.isFinite(id)) return null;
  return {
    ...item,
    id,
    kind: typeof item.kind === "string" ? item.kind : "supersede",
    old_memory_id: Number(item.old_memory_id) || 0,
    new_memory_id: Number(item.new_memory_id) || 0,
    similarity: Number.isFinite(Number(item.similarity)) ? Number(item.similarity) : 0,
    status: typeof item.status === "string" ? item.status : "pending",
    evidence: item.evidence,
    old_content: typeof item.old_content === "string" ? item.old_content : undefined,
    new_content: typeof item.new_content === "string" ? item.new_content : undefined,
  } as MemoryConflict;
}

function normalizeBlock(raw: unknown): MemoryBlock | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = Number(item.id);
  if (!Number.isFinite(id)) return null;
  return {
    id,
    kind: typeof item.kind === "string" ? item.kind : "project",
    title: typeof item.title === "string" ? item.title : "",
    content: typeof item.content === "string" ? item.content : "",
    created_at: Number(item.created_at) || 0,
    updated_at: Number(item.updated_at) || 0,
  };
}

function normalizeEntity(raw: unknown): GraphEntity | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = Number(item.id);
  if (!Number.isFinite(id)) return null;
  return { id, name: typeof item.name === "string" ? item.name : "", kind: typeof item.kind === "string" ? item.kind : "thing" };
}

function normalizeRelation(raw: unknown): GraphRelation | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = Number(item.id);
  if (!Number.isFinite(id)) return null;
  return {
    id,
    source_entity_id: Number(item.source_entity_id) || 0,
    target_entity_id: Number(item.target_entity_id) || 0,
    source: typeof item.source === "string" ? item.source : "",
    target: typeof item.target === "string" ? item.target : "",
    relation_type: typeof item.relation_type === "string" ? item.relation_type : "",
    source_memory_id: item.source_memory_id !== undefined && item.source_memory_id !== null ? Number(item.source_memory_id) : null,
    valid_from: item.valid_from !== undefined ? Number(item.valid_from) : undefined,
    valid_to: item.valid_to !== null && item.valid_to !== undefined ? Number(item.valid_to) : null,
  };
}

function evidenceText(evidence: unknown): string {
  if (evidence === null || evidence === undefined || evidence === "") return "—";
  if (typeof evidence === "string") return evidence;
  try { return JSON.stringify(evidence, null, 2); } catch { return String(evidence); }
}

function EmbeddingSection({ notify }: { notify: Notify }) {
  const { t } = useI18n();
  const tRef = useRef(t); tRef.current = t;
  const reqRef = useRef(0);
  const [status, setStatus] = useState<MemoryEmbeddingsStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [backfill, setBackfill] = useState<MemoryEmbeddingsBackfillResult | null>(null);
  const [backfillError, setBackfillError] = useState("");

  const load = useCallback(async (silent = false) => {
    const requestId = ++reqRef.current;
    if (!silent) setLoading(true);
    setError("");
    try {
      if (typeof api.memoryEmbeddingsStatus !== "function") return;
      const res = await api.memoryEmbeddingsStatus();
      if (requestId !== reqRef.current) return;
      setStatus(normalizeEmbeddingStatus(res));
    } catch (e) {
      if (requestId !== reqRef.current) return;
      setError(errorText(e, tRef.current("errorOccurred")));
    } finally {
      if (requestId === reqRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    return () => { reqRef.current += 1; };
  }, [load]);

  const runBackfill = async () => {
    if (busy) return;
    if (typeof api.memoryEmbeddingsBackfill !== "function") return;
    setBusy(true);
    setBackfillError("");
    setBackfill(null);
    try {
      const res = await api.memoryEmbeddingsBackfill({ limit: 50 });
      setBackfill(res);
      notify(tRef.current("memoryEmbeddingsBackfillResult"));
      await load(true);
    } catch (e) {
      const message = errorText(e, tRef.current("errorOccurred"));
      setBackfillError(message);
      notify(message, true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="memory-smart-card" aria-labelledby="memory-embeddings-title">
      <div className="memory-smart-head">
        <div>
          <h3 id="memory-embeddings-title" className="memory-smart-title"><Brain size={16} aria-hidden="true" /> {t("memoryEmbeddingsTitle")}</h3>
          <p className="memory-smart-hint">{t("memorySmartSectionSub")}</p>
        </div>
        <div className="memory-smart-actions">
          <button type="button" className="btn btn-sm" onClick={() => { void load(); }} disabled={loading} aria-label={t("refresh")} title={t("refresh")}>
            {loading ? <Spinner /> : <RefreshCw size={14} aria-hidden="true" />}
          </button>
          <button type="button" className="btn btn-sm btn-primary" onClick={() => { void runBackfill(); }} disabled={busy}>
            {busy ? <Spinner /> : <Database size={14} aria-hidden="true" />} {busy ? t("memoryEmbeddingsBackfilling") : t("memoryEmbeddingsBackfill")}
          </button>
        </div>
      </div>

      {loading && !status ? (
        <p className="memory-smart-loading" role="status"><Spinner /> {t("loading")}</p>
      ) : error && !status ? (
        <div className="inline-alert error" role="alert">
          <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span dir="auto">{error}</span></div>
          <button type="button" className="btn btn-sm" onClick={() => { void load(); }}>{t("retry")}</button>
        </div>
      ) : status ? (
        <>
          {error && (
            <div className="inline-alert error" role="alert">
              <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow"><span dir="auto">{error}</span></div>
            </div>
          )}
          <dl className="memory-smart-stats">
            <div><dt>{t("memoryEmbeddingsModel")}</dt><dd className="mono" dir="ltr">{status.model || t("memoryEmbeddingsNone")}</dd></div>
            <div><dt>{t("memoryEmbeddingsHybrid")}</dt><dd>{status.hybrid_search ? t("stateOn") : t("stateOff")}</dd></div>
            <div><dt>{t("memoryEmbeddingsWeight")}</dt><dd className="mono" dir="ltr">{status.vector_weight.toFixed(2)}</dd></div>
            <div><dt>{t("memoryEmbeddingsTotal")}</dt><dd className="mono" dir="ltr">{status.total_memories}</dd></div>
            <div><dt>{t("memoryEmbeddingsEmbedded")}</dt><dd className="mono" dir="ltr">{status.embedded}</dd></div>
            <div><dt>{t("memoryEmbeddingsMissing")}</dt><dd className="mono" dir="ltr">{status.missing}</dd></div>
          </dl>
          {!status.model ? (
            <p className="inline-alert warn" role="note"><AlertTriangle size={15} aria-hidden="true" /><span>{t("memoryEmbeddingsDisabled")}</span></p>
          ) : status.available ? (
            <p className="memory-smart-badge badge badge-ok" role="status"><CheckCircle2 size={12} aria-hidden="true" /> {t("memoryEmbeddingsAvailable")}</p>
          ) : (
            <p className="inline-alert warn" role="note"><AlertTriangle size={15} aria-hidden="true" /><span>{t("memoryEmbeddingsUnavailable")}</span></p>
          )}
        </>
      ) : null}

      {backfillError && (
        <div className="inline-alert error" role="alert">
          <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span dir="auto">{backfillError}</span></div>
        </div>
      )}
      {backfill && (
        <div className="memory-backfill-result" role="status">
          <strong>{t("memoryEmbeddingsBackfillResult")}</strong>
          <div className="memory-smart-stats memory-smart-stats-compact">
            <div><dt>{t("memoryEmbeddingsTotal")}</dt><dd className="mono">{backfill.total}</dd></div>
            <div><dt>{t("memoryEmbeddingsBackfillEmbedded")}</dt><dd className="mono">{backfill.embedded}</dd></div>
            <div><dt>{t("memoryEmbeddingsBackfillSkipped")}</dt><dd className="mono">{backfill.skipped}</dd></div>
            <div><dt>{t("memoryEmbeddingsBackfillFailed")}</dt><dd className="mono">{backfill.failed}</dd></div>
          </div>
          {!backfill.available && <p className="memory-smart-hint">{t("memoryEmbeddingsUnavailable")}</p>}
        </div>
      )}
    </section>
  );
}

function ReflectSection({ notify, onChanged }: { notify: Notify; onChanged?: () => void }) {
  const { t } = useI18n();
  const tRef = useRef(t); tRef.current = t;
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<MemoryReflectResponse | null>(null);
  const [error, setError] = useState("");

  const run = async () => {
    if (busy) return;
    if (typeof api.memoryReflect !== "function") return;
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const res = await api.memoryReflect();
      setResult(res || { ok: true });
      const count = Array.isArray(res?.created) ? res.created.length : Number(res?.count || 0);
      notify(count > 0 ? `${tRef.current("memoryReflectResult")}: ${count}` : tRef.current("memoryReflectEmpty"));
      if (count > 0) onChanged?.();
    } catch (e) {
      const message = errorText(e, tRef.current("errorOccurred"));
      setError(message);
      notify(message, true);
    } finally {
      setBusy(false);
    }
  };

  const created = Array.isArray(result?.created) ? result?.created : [];

  return (
    <section className="memory-smart-card" aria-labelledby="memory-reflect-title">
      <div className="memory-smart-head">
        <div>
          <h3 id="memory-reflect-title" className="memory-smart-title"><Sparkles size={16} aria-hidden="true" /> {t("memoryReflectTitle")}</h3>
          <p className="memory-smart-hint">{t("memoryReflectHint")}</p>
        </div>
        <div className="memory-smart-actions">
          <button type="button" className="btn btn-sm btn-primary" onClick={() => { void run(); }} disabled={busy}>
            {busy ? <Spinner /> : <Sparkles size={14} aria-hidden="true" />} {busy ? t("memoryReflectRunning") : t("memoryReflectButton")}
          </button>
        </div>
      </div>
      <p className="memory-smart-hint" role="note">{t("memoryReflectDisabledHint")}</p>
      {error && (
        <div className="inline-alert error" role="alert">
          <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span dir="auto">{error}</span></div>
        </div>
      )}
      {result && (
        <div className="memory-reflect-result" role="status" aria-live="polite">
          {created.length > 0 || Number(result.count || 0) > 0 ? (
            <>
              <div className="memory-smart-stats memory-smart-stats-compact">
                <div><dt>{t("memoryReflectResult")}</dt><dd className="mono">{created.length || Number(result.count || 0)}</dd></div>
                <div><dt>{t("memoryReflectSkipped")}</dt><dd className="mono">{Number(result.skipped || 0)}</dd></div>
              </div>
              {created.length > 0 && (
                <ul className="memory-reflect-list">
                  {created.map((item) => (
                    <li key={item.id} className="memory-reflect-item" dir="auto">{item.candidate}</li>
                  ))}
                </ul>
              )}
            </>
          ) : (
            <span>{result.message || t("memoryReflectEmpty")}</span>
          )}
        </div>
      )}
    </section>
  );
}

function ConflictsSection({ notify, onChanged, bumpMemories }: { notify: Notify; onChanged?: () => void; bumpMemories: number }) {
  const { t, lang } = useI18n();
  const uid = useId();
  const tRef = useRef(t); tRef.current = t;
  const reqRef = useRef(0);
  const [statusFilter, setStatusFilter] = useState<ConflictStatus>("pending");
  const [conflicts, setConflicts] = useState<MemoryConflict[]>([]);
  const [memoryText, setMemoryText] = useState<Record<number, string>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [target, setTarget] = useState<MemoryConflict | null>(null);
  const [action, setAction] = useState<ResolveAction>("keep_old");
  const [merged, setMerged] = useState("");
  const [fieldError, setFieldError] = useState("");
  const [resolveError, setResolveError] = useState("");
  const [resolving, setResolving] = useState(false);

  const loadMemoriesText = useCallback(async () => {
    if (typeof api.memories !== "function") return;
    try {
      const res = await api.memories();
      const list = Array.isArray(res?.memories) ? res.memories : [];
      const map: Record<number, string> = {};
      for (const memory of list) map[Number(memory.id)] = memory.content;
      setMemoryText((prev) => ({ ...prev, ...map }));
    } catch { /* fall back to conflict-provided content or id */ }
  }, []);

  const load = useCallback(async (silent = false) => {
    const requestId = ++reqRef.current;
    if (!silent) setLoading(true);
    setError("");
    try {
      if (typeof api.memoryConflicts !== "function") return;
      const res = await api.memoryConflicts(statusFilter);
      if (requestId !== reqRef.current) return;
      const list = Array.isArray(res?.conflicts) ? res.conflicts.map(normalizeConflict).filter((c): c is MemoryConflict => c !== null) : [];
      setConflicts(list);
    } catch (e) {
      if (requestId !== reqRef.current) return;
      setError(errorText(e, tRef.current("errorOccurred")));
    } finally {
      if (requestId === reqRef.current) setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => { void loadMemoriesText(); }, [loadMemoriesText, bumpMemories]);

  const oldText = (conflict: MemoryConflict) => conflict.old_content || memoryText[conflict.old_memory_id] || `#${conflict.old_memory_id}`;
  const newText = (conflict: MemoryConflict) => conflict.new_content || memoryText[conflict.new_memory_id] || `#${conflict.new_memory_id}`;

  const openResolve = (conflict: MemoryConflict) => {
    setTarget(conflict);
    setAction("keep_old");
    setMerged(`${oldText(conflict)}\n${newText(conflict)}`);
    setFieldError("");
    setResolveError("");
  };

  const submitResolve = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!target || resolving) return;
    const mergedText = merged.trim();
    if (action === "merge" && !mergedText) {
      setFieldError(t("memoryConflictMergedRequired"));
      return;
    }
    setFieldError("");
    setResolveError("");
    setResolving(true);
    try {
      if (typeof api.resolveMemoryConflict !== "function") throw new Error(t("errorOccurred"));
      await api.resolveMemoryConflict(target.id, {
        action,
        confirm: true,
        ...(action === "merge" ? { merged_content: mergedText } : {}),
      });
      setTarget(null);
      notify(t("memoryConflictResolvedToast"));
      await load(true);
      await loadMemoriesText();
      onChanged?.();
    } catch (e) {
      const message = errorText(e, t("errorOccurred"));
      setResolveError(message);
      if (e instanceof ApiError && e.status === 409) {
        await load(true);
      }
    } finally {
      setResolving(false);
    }
  };

  const actionLabels: Record<ResolveAction, string> = {
    keep_old: t("memoryConflictKeepOld"),
    use_new: t("memoryConflictUseNew"),
    merge: t("memoryConflictMerge"),
  };
  const actionHints: Record<ResolveAction, string> = {
    keep_old: t("memoryConflictKeepOldHint"),
    use_new: t("memoryConflictUseNewHint"),
    merge: t("memoryConflictMergeHint"),
  };

  return (
    <section className="memory-smart-card" aria-labelledby="memory-conflicts-title">
      <div className="memory-smart-head">
        <div>
          <h3 id="memory-conflicts-title" className="memory-smart-title"><GitBranch size={16} aria-hidden="true" /> {t("memoryConflictsTitle")}</h3>
          <p className="memory-smart-hint">{t("memoryConflictsHint")}</p>
        </div>
        <div className="memory-smart-actions">
          <label className="sr-only" htmlFor={`${uid}-conflict-status`}>{t("memoryConflictsStatusLabel")}</label>
          <select
            id={`${uid}-conflict-status`}
            className="select select-sm"
            value={statusFilter}
            aria-label={t("memoryConflictsStatusLabel")}
            onChange={(event) => setStatusFilter(event.target.value as ConflictStatus)}
          >
            <option value="pending">{t("memoryConflictStatusPending")}</option>
            <option value="resolved">{t("memoryConflictStatusResolved")}</option>
            <option value="all">{t("memoryConflictStatusAll")}</option>
          </select>
          <button type="button" className="btn btn-sm" onClick={() => { void load(); }} disabled={loading} aria-label={t("refresh")} title={t("refresh")}>
            {loading ? <Spinner /> : <RefreshCw size={14} aria-hidden="true" />}
          </button>
        </div>
      </div>

      {loading && conflicts.length === 0 ? (
        <p className="memory-smart-loading" role="status"><Spinner /> {t("loading")}</p>
      ) : error && conflicts.length === 0 ? (
        <div className="inline-alert error" role="alert">
          <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span dir="auto">{error}</span></div>
          <button type="button" className="btn btn-sm" onClick={() => { void load(); }}>{t("retry")}</button>
        </div>
      ) : conflicts.length === 0 ? (
        <div className="empty-state memory-smart-empty">
          <CheckCircle2 size={22} aria-hidden="true" />
          <strong>{t("memoryConflictsEmpty")}</strong>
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
          <div className="memory-conflict-list">
            {conflicts.map((conflict) => (
              <article key={conflict.id} className="memory-smart-item memory-conflict-card">
                <div className="memory-card-head">
                  <span className="badge badge-warn">{conflict.kind}</span>
                  <span className={`badge ${conflict.status === "resolved" ? "badge-ok" : "badge-warn"}`} role="status">
                    {conflict.status === "resolved" ? <CheckCircle2 size={12} aria-hidden="true" /> : <Clock size={12} aria-hidden="true" />}
                    {conflict.status === "resolved" ? t("memoryConflictStatusResolved") : t("memoryConflictStatusPending")}
                  </span>
                  <span className="badge mono" dir="ltr">{t("memoryConflictSimilarity")}: {formatPercent(conflict.similarity)}</span>
                  {conflict.created_at && (
                    <span className="memory-history-time"><Clock size={13} aria-hidden="true" /> {formatPreviewTime(conflict.created_at, lang)}</span>
                  )}
                  <div style={{ flex: 1 }} />
                  {conflict.status === "pending" && (
                    <button type="button" className="btn btn-sm btn-primary" onClick={() => openResolve(conflict)}>
                      {t("memoryConflictResolve")}
                    </button>
                  )}
                </div>
                <div className="memory-conflict-sides">
                  <div className="memory-conflict-side">
                    <span className="memory-reason-label">{t("memoryConflictOld")} #{conflict.old_memory_id}</span>
                    <p dir="auto">{oldText(conflict)}</p>
                  </div>
                  <div className="memory-conflict-side">
                    <span className="memory-reason-label">{t("memoryConflictNew")} #{conflict.new_memory_id}</span>
                    <p dir="auto">{newText(conflict)}</p>
                  </div>
                </div>
                <div className="memory-conflict-meta">
                  {conflict.method && <span className="badge">{t("memoryConflictMethod")}: {conflict.method}</span>}
                  {conflict.status === "resolved" && conflict.resolution && <span className="badge badge-ok">{conflict.resolution}</span>}
                  {conflict.reason && <span className="memory-smart-hint" dir="auto">{conflict.reason}</span>}
                </div>
                <details className="memory-evidence-details">
                  <summary>{t("memoryConflictEvidence")}</summary>
                  <pre className="memory-evidence-pre" dir="ltr">{evidenceText(conflict.evidence)}</pre>
                </details>
              </article>
            ))}
          </div>
        </>
      )}

      <Modal open={target !== null} title={t("memoryConflictResolveTitle")} onClose={() => { if (!resolving) setTarget(null); }} maxWidth={620}>
        {target && (
          <form className="access-form" noValidate onSubmit={(event) => { void submitResolve(event); }}>
            <p className="memory-smart-hint">{t("memoryConflictResolveHint")}</p>
            <div className="memory-conflict-sides">
              <div className="memory-conflict-side">
                <span className="memory-reason-label">{t("memoryConflictOld")} #{target.old_memory_id}</span>
                <p dir="auto">{oldText(target)}</p>
              </div>
              <div className="memory-conflict-side">
                <span className="memory-reason-label">{t("memoryConflictNew")} #{target.new_memory_id}</span>
                <p dir="auto">{newText(target)}</p>
              </div>
            </div>
            <fieldset className="memory-smart-fieldset">
              <legend className="label">{t("memoryConflictActionLabel")}</legend>
              {(["keep_old", "use_new", "merge"] as ResolveAction[]).map((item) => (
                <label key={item} className={`memory-action-option ${action === item ? "active" : ""}`.trim()}>
                  <input
                    type="radio"
                    name={`${uid}-resolve-action`}
                    value={item}
                    checked={action === item}
                    disabled={resolving}
                    onChange={() => { setAction(item); setFieldError(""); }}
                  />
                  <span>
                    <strong>{actionLabels[item]}</strong>
                    <span className="field-hint">{actionHints[item]}</span>
                  </span>
                </label>
              ))}
            </fieldset>
            {action === "merge" && (
              <div className="field">
                <label className="label" htmlFor={`${uid}-merged-content`}>{t("memoryConflictMergedLabel")}</label>
                <textarea
                  id={`${uid}-merged-content`}
                  className="textarea"
                  style={{ minHeight: 110 }}
                  dir="auto"
                  value={merged}
                  maxLength={8000}
                  disabled={resolving}
                  aria-invalid={Boolean(fieldError)}
                  onChange={(event) => { setMerged(event.target.value); if (fieldError) setFieldError(""); }}
                />
                {fieldError && <div className="field-error" role="alert">{fieldError}</div>}
              </div>
            )}
            <p className="inline-alert warn" role="note"><AlertTriangle size={15} aria-hidden="true" /><span>{t("memoryConflictConfirmNote")}</span></p>
            {resolveError && (
              <div className="inline-alert error" role="alert">
                <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow"><span dir="auto">{resolveError}</span></div>
              </div>
            )}
            <div className="import-actions">
              <button type="button" className="btn" onClick={() => setTarget(null)} disabled={resolving}>{t("cancel")}</button>
              <button type="submit" className="btn btn-primary" disabled={resolving}>
                {resolving ? <Spinner /> : <CheckCircle2 size={15} aria-hidden="true" />}
                {resolving ? t("memoryConflictSubmitting") : t("memoryConflictSubmit")}
              </button>
            </div>
          </form>
        )}
      </Modal>
    </section>
  );
}

function BlocksSection({ notify, onChanged, blocksEnabled, bumpMemories }: {
  notify: Notify; onChanged?: () => void; blocksEnabled?: boolean; bumpMemories: number;
}) {
  const { t } = useI18n();
  const uid = useId();
  const tRef = useRef(t); tRef.current = t;
  const reqRef = useRef(0);
  const [blocks, setBlocks] = useState<MemoryBlock[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<MemoryBlock | null>(null);
  const [kind, setKind] = useState("project");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [fieldError, setFieldError] = useState("");
  const [saveError, setSaveError] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<MemoryBlock | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");

  const load = useCallback(async (silent = false) => {
    const requestId = ++reqRef.current;
    if (!silent) setLoading(true);
    setError("");
    try {
      if (typeof api.memoryBlocks !== "function") return;
      const res = await api.memoryBlocks();
      if (requestId !== reqRef.current) return;
      setBlocks(Array.isArray(res?.blocks) ? res.blocks.map(normalizeBlock).filter((b): b is MemoryBlock => b !== null) : []);
    } catch (e) {
      if (requestId !== reqRef.current) return;
      setError(errorText(e, tRef.current("errorOccurred")));
    } finally {
      if (requestId === reqRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => { if (bumpMemories > 0) void load(true); }, [bumpMemories, load]);

  const openCreate = () => {
    setEditing(null);
    setKind("project");
    setTitle("");
    setContent("");
    setFieldError("");
    setSaveError("");
    setEditorOpen(true);
  };

  const openEdit = (block: MemoryBlock) => {
    setEditing(block);
    setKind(block.kind);
    setTitle(block.title);
    setContent(block.content);
    setFieldError("");
    setSaveError("");
    setEditorOpen(true);
  };

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    if (saving) return;
    const text = content.trim();
    if (!text) { setFieldError(t("memoryBlockContentRequired")); return; }
    if (text.length > BLOCK_MAX) { setFieldError(t("memoryBlockTooLong")); return; }
    setFieldError("");
    setSaveError("");
    setSaving(true);
    try {
      const payload = { kind, title: title.trim(), content: text };
      if (editing) {
        if (typeof api.updateMemoryBlock !== "function") throw new Error(t("errorOccurred"));
        const res = await api.updateMemoryBlock(editing.id, payload);
        const updated = normalizeBlock(res?.block);
        if (updated) setBlocks((prev) => prev.map((item) => item.id === updated.id ? updated : item));
      } else {
        if (typeof api.createMemoryBlock !== "function") throw new Error(t("errorOccurred"));
        const res = await api.createMemoryBlock(payload);
        const created = normalizeBlock(res?.block);
        if (created) setBlocks((prev) => [...prev, created]);
      }
      setEditorOpen(false);
      notify(t("saved"));
      await load(true);
      onChanged?.();
    } catch (e) {
      const message = errorText(e, t("errorOccurred"));
      setSaveError(message);
      notify(message, true);
    } finally {
      setSaving(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget || deleting) return;
    setDeleting(true);
    setDeleteError("");
    try {
      if (typeof api.deleteMemoryBlock !== "function") throw new Error(t("errorOccurred"));
      await api.deleteMemoryBlock(deleteTarget.id);
      setBlocks((prev) => prev.filter((item) => item.id !== deleteTarget.id));
      setDeleteTarget(null);
      notify(t("memoryBlockDeletedToast"));
      await load(true);
      onChanged?.();
    } catch (e) {
      const message = errorText(e, t("errorOccurred"));
      setDeleteError(message);
      notify(message, true);
    } finally {
      setDeleting(false);
    }
  };

  return (
    <section className="memory-smart-card" aria-labelledby="memory-blocks-title">
      <div className="memory-smart-head">
        <div>
          <h3 id="memory-blocks-title" className="memory-smart-title"><FileText size={16} aria-hidden="true" /> {t("memoryBlocksTitle")}</h3>
          <p className="memory-smart-hint">{t("memoryBlocksHint")}</p>
        </div>
        <div className="memory-smart-actions">
          <button type="button" className="btn btn-sm" onClick={() => { void load(); }} disabled={loading} aria-label={t("refresh")} title={t("refresh")}>
            {loading ? <Spinner /> : <RefreshCw size={14} aria-hidden="true" />}
          </button>
          <button type="button" className="btn btn-sm btn-primary" onClick={openCreate}>
            <Plus size={14} aria-hidden="true" /> {t("memoryBlockNew")}
          </button>
        </div>
      </div>
      {blocksEnabled === false && (
        <p className="inline-alert warn" role="note"><Info size={15} aria-hidden="true" /><span>{t("memoryBlocksDisabledHint")}</span></p>
      )}
      {loading && blocks.length === 0 ? (
        <p className="memory-smart-loading" role="status"><Spinner /> {t("loading")}</p>
      ) : error && blocks.length === 0 ? (
        <div className="inline-alert error" role="alert">
          <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span dir="auto">{error}</span></div>
          <button type="button" className="btn btn-sm" onClick={() => { void load(); }}>{t("retry")}</button>
        </div>
      ) : blocks.length === 0 ? (
        <div className="empty-state memory-smart-empty">
          <FileText size={22} aria-hidden="true" />
          <strong>{t("memoryBlocksEmpty")}</strong>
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
          <div className="memory-block-grid">
            {blocks.map((block) => (
              <article key={block.id} className="memory-smart-item memory-block-card">
                <div className="memory-card-head">
                  <span className="badge badge-accent">{block.kind === "persona" ? t("memoryBlockKindPersona") : block.kind === "project" ? t("memoryBlockKindProject") : block.kind === "user" ? t("memoryBlockKindUser") : block.kind}</span>
                  <strong className="memory-block-title" dir="auto">{block.title || block.kind}</strong>
                  <div style={{ flex: 1 }} />
                  <button type="button" className="btn btn-sm btn-icon" onClick={() => openEdit(block)} aria-label={`${t("memoryBlockEdit")}: ${block.title}`} title={t("memoryBlockEdit")}>
                    <Pencil size={13} aria-hidden="true" />
                  </button>
                  <button type="button" className="btn btn-sm btn-danger btn-icon" onClick={() => { setDeleteError(""); setDeleteTarget(block); }} aria-label={`${t("memoryBlockDelete")}: ${block.title}`} title={t("memoryBlockDelete")}>
                    <Trash2 size={13} aria-hidden="true" />
                  </button>
                </div>
                <p className="memory-block-content" dir="auto">{block.content}</p>
                <span className="memory-smart-hint mono" dir="ltr">{block.content.length}/{BLOCK_MAX}</span>
              </article>
            ))}
          </div>
        </>
      )}

      <Modal open={editorOpen} title={editing ? t("memoryBlockEdit") : t("memoryBlockNew")} onClose={() => { if (!saving) setEditorOpen(false); }} maxWidth={560}>
        <form className="access-form" noValidate onSubmit={(event) => { void submit(event); }}>
          <div className="ch-config-grid">
            <div className="field">
              <label className="label" htmlFor={`${uid}-block-kind`}>{t("memoryBlockKindLabel")}</label>
              <select id={`${uid}-block-kind`} className="select" value={kind} disabled={saving} onChange={(event) => setKind(event.target.value)}>
                <option value="persona">{t("memoryBlockKindPersona")}</option>
                <option value="project">{t("memoryBlockKindProject")}</option>
                <option value="user">{t("memoryBlockKindUser")}</option>
              </select>
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-block-title`}>{t("memoryBlockTitleLabel")}</label>
              <input id={`${uid}-block-title`} className="input" dir="auto" maxLength={120} value={title} disabled={saving} onChange={(event) => setTitle(event.target.value)} />
            </div>
          </div>
          <div className="field">
            <label className="label" htmlFor={`${uid}-block-content`}>{t("memoryBlockContentLabel")}</label>
            <textarea
              id={`${uid}-block-content`}
              className="textarea"
              style={{ minHeight: 130 }}
              dir="auto"
              value={content}
              maxLength={BLOCK_MAX}
              disabled={saving}
              aria-invalid={Boolean(fieldError)}
              onChange={(event) => { setContent(event.target.value); if (fieldError) setFieldError(""); }}
            />
            <div className="field-hint mono" dir="ltr">{content.length}/{BLOCK_MAX} {t("memoryBlockCharCount")}</div>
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
              {saving ? <Spinner /> : <CheckCircle2 size={15} aria-hidden="true" />}
              {saving ? t("memoryBlockSaving") : t("memoryBlockSave")}
            </button>
          </div>
        </form>
      </Modal>

      <Modal open={deleteTarget !== null} title={t("memoryBlockDeleteTitle")} onClose={() => { if (!deleting) setDeleteTarget(null); }} maxWidth={440}>
        {deleteTarget && (
          <div className="access-form">
            <p dir="auto">{t("memoryBlockDeleteConfirm")}</p>
            <div className="memory-smart-item">
              <strong dir="auto">{deleteTarget.title || deleteTarget.kind}</strong>
              <p className="memory-block-content" dir="auto">{deleteTarget.content}</p>
            </div>
            {deleteError && (
              <div className="inline-alert error" role="alert">
                <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow"><span dir="auto">{deleteError}</span></div>
              </div>
            )}
            <div className="import-actions">
              <button type="button" className="btn" onClick={() => setDeleteTarget(null)} disabled={deleting}>{t("cancel")}</button>
              <button type="button" className="btn btn-danger" onClick={() => { void confirmDelete(); }} disabled={deleting}>
                {deleting ? <Spinner /> : <Trash2 size={15} aria-hidden="true" />} {t("memoryBlockDelete")}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </section>
  );
}

type DeleteGraphTarget = { kind: "entity"; item: GraphEntity } | { kind: "relation"; item: GraphRelation };

function GraphSection({ notify, graphEnabled }: { notify: Notify; graphEnabled?: boolean }) {
  const { t } = useI18n();
  const uid = useId();
  const tRef = useRef(t); tRef.current = t;
  const reqRef = useRef(0);
  const [query, setQuery] = useState("");
  const [applied, setApplied] = useState("");
  const [entities, setEntities] = useState<GraphEntity[]>([]);
  const [relations, setRelations] = useState<GraphRelation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [entityName, setEntityName] = useState("");
  const [entityKind, setEntityKind] = useState("thing");
  const [entityError, setEntityError] = useState("");
  const [entityBusy, setEntityBusy] = useState(false);
  const [source, setSource] = useState("");
  const [target, setTarget] = useState("");
  const [relationType, setRelationType] = useState("related_to");
  const [relationError, setRelationError] = useState("");
  const [relationBusy, setRelationBusy] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<DeleteGraphTarget | null>(null);
  const [deleteError, setDeleteError] = useState("");
  const [deleting, setDeleting] = useState(false);

  const load = useCallback(async (searchText: string, silent = false) => {
    const requestId = ++reqRef.current;
    if (!silent) setLoading(true);
    setError("");
    try {
      if (typeof api.memoryGraph !== "function") return;
      const res = await api.memoryGraph(searchText.trim() || undefined);
      if (requestId !== reqRef.current) return;
      setEntities(Array.isArray(res?.entities) ? res.entities.map(normalizeEntity).filter((e): e is GraphEntity => e !== null) : []);
      setRelations(Array.isArray(res?.relations) ? res.relations.map(normalizeRelation).filter((r): r is GraphRelation => r !== null) : []);
    } catch (e) {
      if (requestId !== reqRef.current) return;
      setError(errorText(e, tRef.current("memoryGraphError")));
    } finally {
      if (requestId === reqRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load("");
    return () => { reqRef.current += 1; };
  }, [load]);

  const search = (event?: FormEvent) => {
    event?.preventDefault();
    setApplied(query.trim());
    void load(query);
  };

  const addEntity = async (event?: FormEvent) => {
    event?.preventDefault();
    if (entityBusy) return;
    const name = entityName.trim();
    if (!name) { setEntityError(t("memoryGraphEntityNameRequired")); return; }
    setEntityError("");
    setEntityBusy(true);
    try {
      if (typeof api.memoryGraphAddEntity !== "function") throw new Error(t("errorOccurred"));
      await api.memoryGraphAddEntity({ name, kind: entityKind.trim() || "thing" });
      setEntityName("");
      notify(t("saved"));
      await load(applied, true);
    } catch (e) {
      const message = errorText(e, t("errorOccurred"));
      setEntityError(message);
      notify(message, true);
    } finally {
      setEntityBusy(false);
    }
  };

  const addRelation = async (event?: FormEvent) => {
    event?.preventDefault();
    if (relationBusy) return;
    const src = source.trim();
    const dst = target.trim();
    const rel = relationType.trim();
    if (!src || !dst || !rel) { setRelationError(t("memoryGraphRelationRequired")); return; }
    setRelationError("");
    setRelationBusy(true);
    try {
      if (typeof api.memoryGraphAddRelation !== "function") throw new Error(t("errorOccurred"));
      await api.memoryGraphAddRelation({ source: src, target: dst, relation_type: rel });
      setSource("");
      setTarget("");
      notify(t("saved"));
      await load(applied, true);
    } catch (e) {
      const message = errorText(e, t("errorOccurred"));
      setRelationError(message);
      notify(message, true);
    } finally {
      setRelationBusy(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget || deleting) return;
    setDeleting(true);
    setDeleteError("");
    try {
      if (deleteTarget.kind === "entity") {
        if (typeof api.memoryGraphDeleteEntity !== "function") throw new Error(t("errorOccurred"));
        await api.memoryGraphDeleteEntity(deleteTarget.item.id);
      } else {
        if (typeof api.memoryGraphDeleteRelation !== "function") throw new Error(t("errorOccurred"));
        await api.memoryGraphDeleteRelation(deleteTarget.item.id);
      }
      setDeleteTarget(null);
      notify(t("saved"));
      await load(applied, true);
    } catch (e) {
      const message = errorText(e, t("errorOccurred"));
      setDeleteError(message);
      notify(message, true);
    } finally {
      setDeleting(false);
    }
  };

  const entityNames = useMemo(() => Array.from(new Set(entities.map((entity) => entity.name).filter(Boolean))), [entities]);

  return (
    <section className="memory-smart-card" aria-labelledby="memory-graph-title">
      <div className="memory-smart-head">
        <div>
          <h3 id="memory-graph-title" className="memory-smart-title"><Link2 size={16} aria-hidden="true" /> {t("memoryGraphTitle")} <span className={`badge ${graphEnabled === false ? "badge-warn" : "badge-ok"}`}>{graphEnabled === false ? t("memoryGraphDisabled") : t("memoryGraphEnabled")}</span></h3>
          <p className="memory-smart-hint">{t("memoryGraphHint")}</p>
        </div>
        <form className="memory-graph-search" onSubmit={search}>
          <label className="sr-only" htmlFor={`${uid}-graph-query`}>{t("memoryGraphSearchLabel")}</label>
          <input
            id={`${uid}-graph-query`}
            className="input"
            dir="auto"
            value={query}
            placeholder={t("memoryGraphSearchPlaceholder")}
            aria-label={t("memoryGraphSearchLabel")}
            onChange={(event) => setQuery(event.target.value)}
          />
          <button type="submit" className="btn btn-sm" disabled={loading}>
            {loading ? <Spinner /> : <Search size={14} aria-hidden="true" />} {t("search")}
          </button>
        </form>
      </div>
      {graphEnabled === false && (
        <p className="inline-alert warn" role="note"><Info size={15} aria-hidden="true" /><span>{t("memoryGraphDisabledHint")}</span></p>
      )}
      {error && (
        <div className="inline-alert error" role="alert">
          <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span dir="auto">{error}</span></div>
          <button type="button" className="btn btn-sm" onClick={() => { void load(applied); }}>{t("retry")}</button>
        </div>
      )}

      <div className="memory-graph-grid">
        <div className="memory-graph-pane">
          <h4 className="memory-graph-subtitle">{t("memoryGraphEntities")} <span className="badge">{entities.length}</span></h4>
          {loading && entities.length === 0 ? (
            <p className="memory-smart-loading" role="status"><Spinner /> {t("loading")}</p>
          ) : entities.length === 0 ? (
            <p className="memory-smart-hint">{t("memoryGraphEntitiesEmpty")}</p>
          ) : (
            <ul className="memory-graph-list">
              {entities.map((entity) => (
                <li key={entity.id} className="memory-graph-row">
                  <span className="badge badge-accent">{entity.kind}</span>
                  <bdi className="memory-graph-name" dir="auto">{entity.name}</bdi>
                  <span className="mono memory-smart-hint">#{entity.id}</span>
                  <div style={{ flex: 1 }} />
                  <button
                    type="button"
                    className="btn btn-sm btn-danger btn-icon"
                    onClick={() => { setDeleteError(""); setDeleteTarget({ kind: "entity", item: entity }); }}
                    aria-label={`${t("memoryGraphDeleteEntity")}: ${entity.name}`}
                    title={t("memoryGraphDeleteEntity")}
                  >
                    <Trash2 size={13} aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          <form className="memory-graph-form" noValidate onSubmit={(event) => { void addEntity(event); }}>
            <div className="field">
              <label className="label" htmlFor={`${uid}-entity-name`}>{t("memoryGraphEntityNameLabel")}</label>
              <input
                id={`${uid}-entity-name`}
                className="input"
                dir="auto"
                maxLength={120}
                value={entityName}
                disabled={entityBusy}
                aria-invalid={Boolean(entityError)}
                onChange={(event) => { setEntityName(event.target.value); if (entityError) setEntityError(""); }}
              />
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-entity-kind`}>{t("memoryGraphEntityKindLabel")}</label>
              <input id={`${uid}-entity-kind`} className="input mono" dir="ltr" maxLength={40} value={entityKind} disabled={entityBusy} onChange={(event) => setEntityKind(event.target.value)} />
            </div>
            <button type="submit" className="btn btn-sm" disabled={entityBusy}>
              {entityBusy ? <Spinner /> : <Plus size={14} aria-hidden="true" />} {t("memoryGraphAddEntityButton")}
            </button>
          </form>
          {entityError && <div className="field-error" role="alert">{entityError}</div>}
        </div>

        <div className="memory-graph-pane">
          <h4 className="memory-graph-subtitle">{t("memoryGraphRelations")} <span className="badge">{relations.length}</span></h4>
          {loading && relations.length === 0 ? (
            <p className="memory-smart-loading" role="status"><Spinner /> {t("loading")}</p>
          ) : relations.length === 0 ? (
            <p className="memory-smart-hint">{t("memoryGraphRelationsEmpty")}</p>
          ) : (
            <ul className="memory-graph-list">
              {relations.map((relation) => (
                <li key={relation.id} className="memory-graph-row memory-graph-rel">
                  <bdi className="memory-graph-name" dir="auto">{relation.source}</bdi>
                  <span className="badge badge-accent" dir="auto">{relation.relation_type}</span>
                  <bdi className="memory-graph-name" dir="auto">{relation.target}</bdi>
                  <span className="mono memory-smart-hint">#{relation.id}</span>
                  <div style={{ flex: 1 }} />
                  <button
                    type="button"
                    className="btn btn-sm btn-danger btn-icon"
                    onClick={() => { setDeleteError(""); setDeleteTarget({ kind: "relation", item: relation }); }}
                    aria-label={`${t("memoryGraphDeleteRelation")}: ${relation.source} ${relation.relation_type} ${relation.target}`}
                    title={t("memoryGraphDeleteRelation")}
                  >
                    <Trash2 size={13} aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          <form className="memory-graph-form memory-graph-form-relation" noValidate onSubmit={(event) => { void addRelation(event); }}>
            <div className="field">
              <label className="label" htmlFor={`${uid}-rel-source`}>{t("memoryGraphRelationSourceLabel")}</label>
              <input id={`${uid}-rel-source`} className="input" dir="auto" list={`${uid}-entity-names`} value={source} disabled={relationBusy} onChange={(event) => { setSource(event.target.value); if (relationError) setRelationError(""); }} />
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-rel-type`}>{t("memoryGraphRelationTypeLabel")}</label>
              <input id={`${uid}-rel-type`} className="input mono" dir="ltr" value={relationType} disabled={relationBusy} onChange={(event) => { setRelationType(event.target.value); if (relationError) setRelationError(""); }} />
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-rel-target`}>{t("memoryGraphRelationTargetLabel")}</label>
              <input id={`${uid}-rel-target`} className="input" dir="auto" list={`${uid}-entity-names`} value={target} disabled={relationBusy} onChange={(event) => { setTarget(event.target.value); if (relationError) setRelationError(""); }} />
            </div>
            <datalist id={`${uid}-entity-names`}>
              {entityNames.map((name) => <option key={name} value={name} />)}
            </datalist>
            <button type="submit" className="btn btn-sm" disabled={relationBusy}>
              {relationBusy ? <Spinner /> : <Plus size={14} aria-hidden="true" />} {t("memoryGraphAddRelationButton")}
            </button>
          </form>
          {relationError && <div className="field-error" role="alert">{relationError}</div>}
        </div>
      </div>

      <Modal
        open={deleteTarget !== null}
        title={deleteTarget?.kind === "entity" ? t("memoryGraphDeleteEntityTitle") : t("memoryGraphDeleteRelationTitle")}
        onClose={() => { if (!deleting) setDeleteTarget(null); }}
        maxWidth={440}
      >
        {deleteTarget && (
          <div className="access-form">
            <p>{deleteTarget.kind === "entity" ? t("memoryGraphDeleteEntityConfirm") : t("memoryGraphDeleteRelationConfirm")}</p>
            <div className="memory-smart-item">
              {deleteTarget.kind === "entity" ? (
                <strong dir="auto">{deleteTarget.item.name}</strong>
              ) : (
                <strong dir="auto">{deleteTarget.item.source} · {deleteTarget.item.relation_type} · {deleteTarget.item.target}</strong>
              )}
            </div>
            {deleteError && (
              <div className="inline-alert error" role="alert">
                <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow"><span dir="auto">{deleteError}</span></div>
              </div>
            )}
            <div className="import-actions">
              <button type="button" className="btn" onClick={() => setDeleteTarget(null)} disabled={deleting}>{t("cancel")}</button>
              <button type="button" className="btn btn-danger" onClick={() => { void confirmDelete(); }} disabled={deleting}>
                {deleting ? <Spinner /> : <Trash2 size={15} aria-hidden="true" />} {deleteTarget.kind === "entity" ? t("memoryGraphDeleteEntity") : t("memoryGraphDeleteRelation")}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </section>
  );
}

export default function MemorySmartSections({ notify, onChanged }: { notify: Notify; onChanged?: () => void }) {
  const { t } = useI18n();
  const hasEmbedding = typeof api.memoryEmbeddingsStatus === "function";
  const hasConflicts = typeof api.memoryConflicts === "function";
  const hasReflect = typeof api.memoryReflect === "function";
  const hasBlocks = typeof api.memoryBlocks === "function";
  const hasGraph = typeof api.memoryGraph === "function";
  const hasAny = hasEmbedding || hasConflicts || hasReflect || hasBlocks || hasGraph;
  const [flags, setFlags] = useState<{ reflect?: boolean; graph?: boolean; blocks?: boolean }>({});
  const [bump, setBump] = useState(0);

  useEffect(() => {
    if (!hasAny || typeof api.settings !== "function") return;
    let cancelled = false;
    api.settings().then((res) => {
      if (cancelled) return;
      const settings = res?.settings as Record<string, unknown> | undefined;
      if (!settings) return;
      setFlags({
        ...(typeof settings.memory_reflect_enabled === "boolean" ? { reflect: settings.memory_reflect_enabled } : {}),
        ...(typeof settings.memory_graph_enabled === "boolean" ? { graph: settings.memory_graph_enabled } : {}),
        ...(typeof settings.memory_blocks_enabled === "boolean" ? { blocks: settings.memory_blocks_enabled } : {}),
      });
    }).catch(() => undefined);
    return () => { cancelled = true; };
  }, [hasAny]);

  if (!hasAny) return null;

  const refreshParent = () => {
    setBump((value) => value + 1);
    onChanged?.();
  };

  return (
    <section className="memory-smart" aria-labelledby="memory-smart-title">
      <div className="memory-smart-section-head">
        <h2 id="memory-smart-title" className="memory-smart-section-title"><Brain size={18} aria-hidden="true" /> {t("memorySmartSectionTitle")}</h2>
        <p className="memory-smart-hint">{t("memorySmartSectionSub")}</p>
      </div>
      <div className="memory-smart-stack">
        {hasEmbedding && <EmbeddingSection notify={notify} />}
        {hasReflect && <ReflectSection notify={notify} onChanged={refreshParent} />}
        {hasConflicts && <ConflictsSection notify={notify} onChanged={refreshParent} bumpMemories={bump} />}
        {hasBlocks && <BlocksSection notify={notify} onChanged={refreshParent} blocksEnabled={flags.blocks} bumpMemories={bump} />}
        {hasGraph && <GraphSection notify={notify} graphEnabled={flags.graph} />}
      </div>
    </section>
  );
}
