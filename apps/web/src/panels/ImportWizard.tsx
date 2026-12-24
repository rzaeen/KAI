import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  AlertTriangle, ArrowLeft, ArrowRight, BookOpen, Bot, Brain, CheckCircle2, Code2, Database, Eye,
  FileText, FolderInput, Info, RefreshCw, RotateCcw, ShieldCheck, Sparkles, type LucideIcon,
} from "lucide-react";
import { api } from "../api";
import { useI18n, type Key } from "../i18n";
import type {
  ImportApplyResponse, ImportPreviewItems, ImportPreviewResponse, ImportSource, ImportSourceSummary,
} from "../types";
import { Modal, Spinner } from "../components/ui";

type Notify = (msg: string, isError?: boolean) => void;
type Step = "sources" | "preview" | "confirm" | "done";

interface Props {
  open: boolean;
  onClose: () => void;
  notify?: Notify;
  onApplied?: (result: ImportApplyResponse) => void;
}

const IMPORT_KEYS = ["memories", "skills", "settings", "instructions"] as const;
type ImportKey = typeof IMPORT_KEYS[number];

const KEY_META: Record<ImportKey, { label: Key; icon: LucideIcon }> = {
  memories: { label: "importSourceMemories", icon: Brain },
  skills: { label: "importSourceSkills", icon: BookOpen },
  settings: { label: "importSourceSettings", icon: Database },
  instructions: { label: "importSourceInstructions", icon: FileText },
};

const SOURCE_ICONS: Record<string, LucideIcon> = {
  openclaw: Sparkles,
  claude: Bot,
  codex: Code2,
  cursor: FolderInput,
};

const STEPS: { id: Step; label: Key }[] = [
  { id: "sources", label: "importStepSources" },
  { id: "preview", label: "importStepPreview" },
  { id: "confirm", label: "importStepConfirm" },
  { id: "done", label: "importStepDone" },
];

/** Extract only a safe human label from skipped/warning objects; never dump arbitrary values. */
function safeItemText(value: unknown): string {
  if (typeof value === "string") return value.trim();
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (value && typeof value === "object" && !Array.isArray(value)) {
    const obj = value as Record<string, unknown>;
    for (const key of ["message", "warning", "reason", "detail", "name", "title", "skill", "memory", "setting", "item", "id", "source", "path"]) {
      const field = obj[key];
      if (typeof field === "string" && field.trim()) return field.trim();
      if (typeof field === "number" || typeof field === "boolean") return String(field);
    }
  }
  return "";
}

function safeList(values: unknown): string[] {
  if (!Array.isArray(values)) return [];
  return values.map(safeItemText).filter(Boolean);
}

function itemCount(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return Math.max(0, Math.trunc(value));
  if (Array.isArray(value)) return value.length;
  if (typeof value === "boolean") return value ? 1 : 0;
  if (value && typeof value === "object" && !Array.isArray(value)) {
    const obj = value as Record<string, unknown>;
    for (const candidate of [obj.count, obj.imported, obj.added, obj.total]) {
      if (typeof candidate === "number" && Number.isFinite(candidate)) return Math.max(0, Math.trunc(candidate));
    }
    return Object.keys(obj).length;
  }
  return null;
}

function formatNumber(value: number, lang: "ar" | "en"): string {
  try {
    return new Intl.NumberFormat(lang === "ar" ? "ar-u-nu-latn" : "en").format(value);
  } catch {
    return String(value);
  }
}

function normalizedSource(raw: ImportSource): ImportSource {
  const root = typeof raw.root === "string" && raw.root ? raw.root : null;
  const path = typeof raw.path === "string" && raw.path ? raw.path : root;
  return {
    ...raw,
    id: raw.id,
    name: typeof raw.name === "string" && raw.name.trim() ? raw.name : raw.id,
    available: Boolean(raw.available),
    path,
    root,
    description: typeof raw.description === "string" ? raw.description : undefined,
  };
}

function normalizedPreview(raw: ImportPreviewResponse, sourceId: string): ImportPreviewResponse {
  const source = raw && typeof raw === "object" ? raw : ({} as ImportPreviewResponse);
  let items: ImportPreviewItems = {};
  if (source.items && typeof source.items === "object" && !Array.isArray(source.items)) {
    items = source.items;
  } else {
    const counts = source.counts && typeof source.counts === "object" ? source.counts : undefined;
    items = {
      memories: source.memories !== undefined ? source.memories : counts?.memories,
      skills: source.skills !== undefined ? source.skills : counts?.skills,
      settings: source.settings !== undefined ? source.settings : counts?.settings,
      instructions: source.instructions !== undefined ? source.instructions : counts?.instructions,
    };
  }
  return {
    source: typeof source.source === "string" && source.source ? source.source : sourceId,
    items,
    warnings: Array.isArray(source.warnings) ? source.warnings.filter((warning): warning is string => typeof warning === "string") : [],
  };
}

export default function ImportWizard({ open, onClose, notify, onApplied }: Props) {
  const { t, lang } = useI18n();
  const uid = useId();
  const [step, setStep] = useState<Step>("sources");
  const [sources, setSources] = useState<ImportSource[]>([]);
  const [sourcesLoading, setSourcesLoading] = useState(false);
  const [sourcesError, setSourcesError] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const [applyLoading, setApplyLoading] = useState(false);
  const [applyError, setApplyError] = useState("");
  const [result, setResult] = useState<ImportApplyResponse | null>(null);
  const [overwriteInstructions, setOverwriteInstructions] = useState(false);

  const openRef = useRef(open);
  openRef.current = open;
  const tRef = useRef(t);
  tRef.current = t;
  const notifyRef = useRef(notify);
  notifyRef.current = notify;
  const sourceReqRef = useRef(0);
  const previewReqRef = useRef(0);
  const applyLockRef = useRef(false);

  const loadSources = useCallback(async () => {
    const requestId = ++sourceReqRef.current;
    setSourcesLoading(true);
    setSourcesError("");
    try {
      if (typeof api.importSources !== "function") throw new Error(tRef.current("errorOccurred"));
      const res = await api.importSources();
      if (requestId !== sourceReqRef.current || !openRef.current) return;
      const list = Array.isArray(res?.sources)
        ? res.sources
          .filter((source): source is ImportSource => Boolean(source && typeof source.id === "string" && source.id))
          .map(normalizedSource)
        : [];
      setSources(list);
      const firstAvailable = list.find((source) => source.available);
      setSelectedId(firstAvailable ? firstAvailable.id : "");
    } catch (error) {
      if (requestId !== sourceReqRef.current || !openRef.current) return;
      const message = (error as Error).message || tRef.current("errorOccurred");
      setSourcesError(message);
      notifyRef.current?.(message, true);
    } finally {
      if (requestId === sourceReqRef.current) setSourcesLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open) {
      sourceReqRef.current += 1;
      previewReqRef.current += 1;
      return;
    }
    setStep("sources");
    setSources([]);
    setSourcesError("");
    setSelectedId("");
    setPreview(null);
    setPreviewError("");
    setPreviewLoading(false);
    setApplyError("");
    setApplyLoading(false);
    setResult(null);
    setOverwriteInstructions(false);
    applyLockRef.current = false;
    void loadSources();
    return () => {
      sourceReqRef.current += 1;
      previewReqRef.current += 1;
    };
  }, [open, loadSources]);

  const selectedSource = useMemo(
    () => sources.find((source) => source.id === selectedId) || null,
    [selectedId, sources],
  );

  const handleClose = () => {
    if (applyLoading || applyLockRef.current) return;
    onClose();
  };

  const runPreview = async (sourceId?: string) => {
    const targetId = sourceId ?? selectedId;
    const target = sources.find((source) => source.id === targetId);
    if (!targetId || !target || !target.available) return;
    const requestId = ++previewReqRef.current;
    setStep("preview");
    setPreview(null);
    setPreviewError("");
    setPreviewLoading(true);
    try {
      if (typeof api.importPreview !== "function") throw new Error(tRef.current("errorOccurred"));
      const res = await api.importPreview(targetId);
      if (requestId !== previewReqRef.current || !openRef.current) return;
      setPreview(normalizedPreview(res, targetId));
    } catch (error) {
      if (requestId !== previewReqRef.current || !openRef.current) return;
      const message = (error as Error).message || tRef.current("errorOccurred");
      setPreviewError(message);
      notifyRef.current?.(message, true);
    } finally {
      if (requestId === previewReqRef.current) setPreviewLoading(false);
    }
  };

  const backToSources = () => {
    previewReqRef.current += 1;
    setPreviewLoading(false);
    setPreview(null);
    setPreviewError("");
    setApplyError("");
    setStep("sources");
  };

  const runApply = async () => {
    if (!preview || applyLockRef.current) return;
    const sourceId = preview.source || selectedId;
    if (!sourceId) return;
    applyLockRef.current = true;
    setApplyLoading(true);
    setApplyError("");
    try {
      if (typeof api.importApply !== "function") throw new Error(tRef.current("errorOccurred"));
      const res = overwriteInstructions ? await api.importApply(sourceId, true) : await api.importApply(sourceId);
      if (!openRef.current) return;
      const normalized: ImportApplyResponse = res && typeof res === "object" ? res : {};
      setResult(normalized);
      setStep("done");
      notify?.(tRef.current("importSuccessToast"));
      onApplied?.(normalized);
    } catch (error) {
      if (!openRef.current) return;
      const message = (error as Error).message || tRef.current("errorOccurred");
      setApplyError(message);
      notifyRef.current?.(message, true);
    } finally {
      applyLockRef.current = false;
      if (openRef.current) setApplyLoading(false);
    }
  };

  const importAnother = () => {
    previewReqRef.current += 1;
    setStep("sources");
    setPreview(null);
    setPreviewError("");
    setPreviewLoading(false);
    setApplyError("");
    setResult(null);
    setOverwriteInstructions(false);
    void loadSources();
  };

  const formatCount = (value: unknown): string => {
    const count = itemCount(value);
    return count === null ? "—" : formatNumber(count, lang);
  };

  const formatItem = (value: unknown, key: ImportKey): string => {
    if (key === "instructions" && typeof value === "boolean") return value ? t("importYes") : t("importNo");
    return formatCount(value);
  };

  const hasPreviewDetails = (items: ImportPreviewItems | undefined): boolean => {
    if (!items) return false;
    return IMPORT_KEYS.some((key) => items[key] !== undefined && items[key] !== null);
  };

  const summaryChips = (summary: ImportSourceSummary | undefined): string[] => {
    if (!summary) return [];
    const chips: string[] = [];
    if (typeof summary.memories === "number" && Number.isFinite(summary.memories)) {
      chips.push(`${t("importSourceMemories")}: ${formatNumber(summary.memories, lang)}`);
    }
    if (typeof summary.skills === "number" && Number.isFinite(summary.skills)) {
      chips.push(`${t("importSourceSkills")}: ${formatNumber(summary.skills, lang)}`);
    }
    if (typeof summary.settings === "number" && Number.isFinite(summary.settings)) {
      chips.push(`${t("importSourceSettings")}: ${formatNumber(summary.settings, lang)}`);
    }
    if (typeof summary.instructions === "boolean") {
      chips.push(`${t("importSourceInstructions")}: ${summary.instructions ? t("importYes") : t("importNo")}`);
    }
    return chips;
  };

  const previewItemsGrid = (items: ImportPreviewItems) => (
    <div className="import-count-grid">
      {IMPORT_KEYS.map((key) => {
        const meta = KEY_META[key];
        const Icon = meta.icon;
        return (
          <div className="import-count-card" key={key}>
            <span className="import-count-icon" aria-hidden="true"><Icon size={17} /></span>
            <div className="import-count-text">
              <span className="import-count-label">{t(meta.label)}</span>
              <span className="import-count-value">{formatItem(items[key], key)}</span>
            </div>
          </div>
        );
      })}
    </div>
  );

  const warningsBlock = (warnings: string[]) => (
    warnings.length > 0 ? (
      <section className="import-warnings" aria-labelledby={`${uid}-warnings-title`}>
        <h4 id={`${uid}-warnings-title`} className="import-subheading">
          <AlertTriangle size={16} aria-hidden="true" /> {t("importWarningsTitle")}
          <span className="badge badge-warn">{formatNumber(warnings.length, lang)}</span>
        </h4>
        <ul className="import-warning-list">
          {warnings.map((warning, index) => (
            <li key={`${index}-${warning}`}><AlertTriangle size={14} aria-hidden="true" /><span dir="auto">{warning}</span></li>
          ))}
        </ul>
      </section>
    ) : null
  );

  const importedEntries = useMemo(() => {
    const imported = result?.imported;
    if (!imported || typeof imported !== "object" || Array.isArray(imported)) return [];
    const obj = imported as Record<string, unknown>;
    return IMPORT_KEYS.filter((key) => key in obj).map((key) => ({
      key,
      label: t(KEY_META[key].label),
      icon: KEY_META[key].icon,
      value: formatItem(obj[key], key),
    }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [result, lang, t]);
  const importedTotal = useMemo(() => {
    const imported = result?.imported;
    if (typeof imported === "number" && Number.isFinite(imported)) return Math.max(0, Math.trunc(imported));
    if (Array.isArray(imported)) return imported.length;
    return null;
  }, [result]);

  const previewWarnings = safeList(preview?.warnings);
  const resultWarnings = safeList(result?.warnings);
  const skippedItems = safeList(result?.skipped);
  const skippedCount = Array.isArray(result?.skipped)
    ? result.skipped.length
    : typeof result?.skipped === "number" && Number.isFinite(result.skipped) ? Math.max(0, Math.trunc(result.skipped)) : 0;
  const previewSource = preview
    ? (sources.find((source) => source.id === preview.source)?.name || preview.source)
    : (selectedSource?.name || selectedId);

  return (
    <Modal open={open} title={t("importWizardTitle")} onClose={handleClose} maxWidth={640}>
      <div className="import-wizard">
        <p className="import-sub">{t("importWizardSub")}</p>
        <ol className="import-steps" aria-label={t("importStepLabel")}>
          {STEPS.map((item, index) => (
            <li
              key={item.id}
              className={`import-step ${step === item.id ? "current" : ""} ${STEPS.findIndex((s) => s.id === step) > index ? "done" : ""}`.trim()}
              aria-current={step === item.id ? "step" : undefined}
            >
              <span className="import-step-num" aria-hidden="true">{index + 1}</span>
              <span>{t(item.label)}</span>
            </li>
          ))}
        </ol>

        {step === "sources" && (
          <section aria-labelledby={`${uid}-sources-title`}>
            <h3 id={`${uid}-sources-title`} className="import-heading">
              {t("importSourcesHeading")}
            </h3>
            {sourcesLoading ? (
              <div className="import-loading" role="status" aria-live="polite">
                <Spinner /> {t("importSourcesLoading")}
              </div>
            ) : sourcesError ? (
              <div className="import-error-block" role="alert">
                <div className="inline-alert error">
                  <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow">
                    <strong>{t("importSourcesErrorTitle")}</strong>
                    <span dir="auto" style={{ overflowWrap: "anywhere" }}>{sourcesError}</span>
                  </div>
                </div>
                <div className="import-actions">
                  <button type="button" className="btn" onClick={handleClose}>{t("cancel")}</button>
                  <button type="button" className="btn" onClick={() => { void loadSources(); }}>
                    <RotateCcw size={15} aria-hidden="true" /> {t("retry")}
                  </button>
                </div>
              </div>
            ) : sources.length === 0 ? (
              <div className="import-empty">
                <div className="empty-state">
                  <FolderInput size={28} aria-hidden="true" />
                  <strong>{t("importSourcesEmpty")}</strong>
                  <span>{t("importSourcesEmptyHint")}</span>
                </div>
                <div className="import-actions">
                  <button type="button" className="btn" onClick={handleClose}>{t("cancel")}</button>
                  <button type="button" className="btn" onClick={() => { void loadSources(); }}>
                    <RotateCcw size={15} aria-hidden="true" /> {t("retry")}
                  </button>
                </div>
              </div>
            ) : (
              <>
                <fieldset className="import-source-fieldset">
                  <legend className="sr-only">{t("importSourceSelectLabel")}</legend>
                  <div className="import-source-list">
                    {sources.map((source) => {
                      const Icon = SOURCE_ICONS[source.id] || FolderInput;
                      const chips = summaryChips(source.summary);
                      const sourcePath = source.path || source.root || null;
                      const checked = selectedId === source.id;
                      const radioId = `${uid}-source-${source.id}`;
                      return (
                        <label
                          key={source.id}
                          htmlFor={radioId}
                          className={`import-source-card ${checked ? "selected" : ""} ${source.available ? "" : "unavailable"}`.trim()}
                        >
                          <input
                            id={radioId}
                            type="radio"
                            name={`${uid}-import-source`}
                            value={source.id}
                            checked={checked}
                            disabled={!source.available}
                            onChange={() => {
                              setSelectedId(source.id);
                              setPreview(null);
                              setPreviewError("");
                            }}
                          />
                          <span className="import-source-icon" aria-hidden="true"><Icon size={19} /></span>
                          <span className="import-source-main">
                            <span className="import-source-title-row">
                              <strong dir="auto">{source.name || source.id}</strong>
                              <span className={`badge ${source.available ? "badge-ok" : "badge-warn"}`}>
                                {source.available
                                  ? <CheckCircle2 size={12} aria-hidden="true" />
                                  : <AlertTriangle size={12} aria-hidden="true" />}
                                {source.available ? t("importSourceAvailable") : t("importSourceUnavailable")}
                              </span>
                            </span>
                            <span className="import-source-meta">
                              <span className="import-source-id mono" dir="ltr">{source.id}</span>
                              {sourcePath && (
                                <span className="import-source-path">
                                  <span>{t("importSourcePath")}: </span>
                                  <code dir="ltr">{sourcePath}</code>
                                </span>
                              )}
                            </span>
                            {source.description && <span className="import-source-desc" dir="auto">{source.description}</span>}
                            {!source.available && (
                              <span className="import-source-hint">{t("importSourceUnavailableHint")}</span>
                            )}
                            {chips.length > 0 && (
                              <span className="import-source-summary" aria-label={t("importSourceSummary")}>
                                {chips.map((chip) => <span key={chip} className="badge">{chip}</span>)}
                              </span>
                            )}
                          </span>
                        </label>
                      );
                    })}
                  </div>
                </fieldset>
                <div className="import-actions">
                  <button type="button" className="btn" onClick={handleClose}>{t("cancel")}</button>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => { void runPreview(); }}
                    disabled={!selectedSource || !selectedSource.available || previewLoading}
                  >
                    <Eye size={15} aria-hidden="true" /> {t("importPreviewAction")}
                  </button>
                </div>
              </>
            )}
          </section>
        )}

        {step === "preview" && (
          <section aria-labelledby={`${uid}-preview-title`}>
            <h3 id={`${uid}-preview-title`} className="import-heading">{t("importPreviewTitle")}</h3>
            <p className="import-hint"><Info size={15} aria-hidden="true" /> {t("importPreviewHint")}</p>
            {previewLoading ? (
              <div className="import-loading" role="status" aria-live="polite">
                <Spinner /> {t("importPreviewing")}
              </div>
            ) : previewError ? (
              <div className="import-error-block" role="alert">
                <div className="inline-alert error">
                  <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow">
                    <strong>{t("importPreviewErrorTitle")}</strong>
                    <span dir="auto" style={{ overflowWrap: "anywhere" }}>{previewError}</span>
                  </div>
                </div>
                <div className="import-actions">
                  <button type="button" className="btn import-back" onClick={backToSources}>
                    <ArrowLeft size={15} className="import-nav-icon" aria-hidden="true" /> {t("importPreviewBack")}
                  </button>
                  <button type="button" className="btn" onClick={() => { void runPreview(); }}>
                    <RotateCcw size={15} aria-hidden="true" /> {t("importPreviewRefresh")}
                  </button>
                </div>
              </div>
            ) : preview ? (
              <>
                <div className="import-source-banner">
                  <span>{t("importConfirmSource")}:</span>
                  <strong dir="auto">{previewSource}</strong>
                </div>
                {hasPreviewDetails(preview.items) ? previewItemsGrid(preview.items || {}) : (
                  <p className="import-empty-note">{t("importNoSummary")}</p>
                )}
                {previewWarnings.length > 0 ? warningsBlock(previewWarnings) : (
                  <p className="import-empty-note">{t("importWarningsNone")}</p>
                )}
                <div className="import-actions">
                  <button type="button" className="btn import-back" onClick={backToSources}>
                    <ArrowLeft size={15} className="import-nav-icon" aria-hidden="true" /> {t("importPreviewBack")}
                  </button>
                  <button type="button" className="btn" onClick={() => { void runPreview(); }}>
                    <RefreshCw size={15} aria-hidden="true" /> {t("importPreviewRefresh")}
                  </button>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => { setApplyError(""); setStep("confirm"); }}
                  >
                    <ArrowRight size={15} className="import-nav-icon" aria-hidden="true" /> {t("importPreviewContinue")}
                  </button>
                </div>
              </>
            ) : (
              <div className="import-actions">
                <button type="button" className="btn import-back" onClick={backToSources}>
                  <ArrowLeft size={15} className="import-nav-icon" aria-hidden="true" /> {t("importPreviewBack")}
                </button>
              </div>
            )}
          </section>
        )}

        {step === "confirm" && preview && (
          <section aria-labelledby={`${uid}-confirm-title`}>
            <h3 id={`${uid}-confirm-title`} className="import-heading">{t("importConfirmTitle")}</h3>
            <div className="inline-alert warn import-confirm-warning" role="alert">
              <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{t("importConfirmWarningTitle")}</strong>
                <span>{t("importConfirmWarningText")}</span>
              </div>
            </div>
            <div className="import-source-banner">
              <span>{t("importConfirmSource")}:</span>
              <strong dir="auto">{previewSource}</strong>
            </div>
            <div className="import-overwrite">
              <label className="access-check" htmlFor={`${uid}-overwrite`}>
                <input
                  id={`${uid}-overwrite`}
                  type="checkbox"
                  checked={overwriteInstructions}
                  disabled={applyLoading}
                  onChange={(event) => setOverwriteInstructions(event.target.checked)}
                />
                <span>{t("importOverwriteLabel")}</span>
              </label>
              <p className="import-overwrite-warning" role="note">
                <Info size={14} aria-hidden="true" /> {t("importOverwriteWarning")}
              </p>
            </div>
            {hasPreviewDetails(preview.items) && previewItemsGrid(preview.items || {})}
            {previewWarnings.length > 0 && warningsBlock(previewWarnings)}
            {applyError && (
              <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
                <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <strong>{t("importApplyErrorTitle")}</strong>
                  <span dir="auto" style={{ overflowWrap: "anywhere" }}>{applyError}</span>
                </div>
              </div>
            )}
            <div className="import-actions">
              <button type="button" className="btn" onClick={() => { setApplyError(""); setStep("preview"); }} disabled={applyLoading}>
                {t("importConfirmBack")}
              </button>
              <button
                type="button"
                className="btn btn-danger"
                onClick={() => { void runApply(); }}
                disabled={applyLoading}
                aria-busy={applyLoading}
              >
                {applyLoading ? <Spinner /> : <ShieldCheck size={15} aria-hidden="true" />}
                {applyLoading ? t("importApplying") : t("importConfirmApply")}
              </button>
            </div>
          </section>
        )}

        {step === "done" && result && (
          <section aria-labelledby={`${uid}-done-title`}>
            <h3 id={`${uid}-done-title`} className="import-heading">{t("importDoneTitle")}</h3>
            <div className="inline-alert ok" role="status" aria-live="polite">
              <CheckCircle2 size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <span>{t("importDoneHint")}</span>
              </div>
            </div>
            {importedEntries.length > 0 ? (
              <section aria-labelledby={`${uid}-imported-title`}>
                <h4 id={`${uid}-imported-title`} className="import-subheading">{t("importImportedTitle")}</h4>
                <div className="import-count-grid">
                  {importedEntries.map((entry) => {
                    const Icon = entry.icon;
                    return (
                      <div className="import-count-card" key={entry.key}>
                        <span className="import-count-icon" aria-hidden="true"><Icon size={17} /></span>
                        <div className="import-count-text">
                          <span className="import-count-label">{entry.label}</span>
                          <span className="import-count-value">{entry.value}</span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            ) : importedTotal !== null ? (
              <section aria-labelledby={`${uid}-imported-title`}>
                <h4 id={`${uid}-imported-title`} className="import-subheading">{t("importImportedTitle")}</h4>
                <div className="import-count-grid">
                  <div className="import-count-card">
                    <span className="import-count-icon" aria-hidden="true"><ShieldCheck size={17} /></span>
                    <div className="import-count-text">
                      <span className="import-count-label">{t("importImportedTotal")}</span>
                      <span className="import-count-value">{formatNumber(importedTotal, lang)}</span>
                    </div>
                  </div>
                </div>
              </section>
            ) : (
              <p className="import-empty-note">{t("importNoSummary")}</p>
            )}
            {resultWarnings.length > 0 && warningsBlock(resultWarnings)}
            <section className="import-skipped" aria-labelledby={`${uid}-skipped-title`}>
              <h4 id={`${uid}-skipped-title`} className="import-subheading">
                {t("importSkippedTitle")}
                <span className="badge">{formatNumber(skippedCount, lang)}</span>
              </h4>
              {skippedItems.length > 0 ? (
                <ul className="import-skip-list">
                  {skippedItems.map((item, index) => <li key={`${index}-${item}`} dir="auto">{item}</li>)}
                </ul>
              ) : skippedCount > 0 ? (
                <p className="import-empty-note">{`${t("importSkippedCount")}: ${formatNumber(skippedCount, lang)}`}</p>
              ) : (
                <p className="import-empty-note">{t("importSkippedEmpty")}</p>
              )}
            </section>
            <div className="import-actions">
              <button type="button" className="btn" onClick={importAnother}>
                <RotateCcw size={15} aria-hidden="true" /> {t("importAnotherSource")}
              </button>
              <button type="button" className="btn btn-primary" onClick={handleClose}>{t("importDoneClose")}</button>
            </div>
          </section>
        )}
      </div>
    </Modal>
  );
}
