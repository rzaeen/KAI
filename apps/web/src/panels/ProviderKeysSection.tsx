import { useCallback, useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle, CheckCircle2, Eye, EyeOff, KeyRound, Plus, RefreshCw, ShieldCheck, Trash2,
} from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { ProviderInfo, ProviderKeyResponse, ProviderStatus, ProvidersStatusResponse } from "../types";
import { ErrorState, Modal, SkeletonCards, Spinner } from "../components/ui";

type Notify = (msg: string, isError?: boolean) => void;
const MAX_KEYS = 20;
const MAX_KEY_LENGTH = 4096;

interface Props {
  providers?: ProviderInfo[];
  notify: Notify;
}

function normalizeStatusList(raw: unknown): ProviderStatus[] {
  if (!Array.isArray(raw)) return [];
  const out: ProviderStatus[] = [];
  for (const item of raw) {
    if (!item || typeof item !== "object") continue;
    const record = item as Record<string, unknown>;
    const id = typeof record.id === "string" ? record.id.trim() : "";
    if (!id) continue;
    const last4 = Array.isArray(record.last4)
      ? record.last4.filter((entry): entry is string => typeof entry === "string")
      : [];
    const count = Number(record.key_count);
    out.push({
      id,
      configured: Boolean(record.configured),
      key_count: Number.isFinite(count) && count >= 0 ? Math.trunc(count) : last4.length,
      last4,
    });
  }
  return out;
}

function mergeKeyResponse(
  response: ProviderKeyResponse | undefined,
  providerId: string,
  previous: ProviderStatus[],
): ProviderStatus[] | null {
  const fromStatus = normalizeStatusList(response?.status?.providers);
  if (fromStatus.length > 0) return fromStatus;
  const provider = response?.provider && typeof response.provider === "object"
    ? response.provider as Record<string, unknown> : null;
  if (!provider) return null;
  const last4 = Array.isArray(provider.last4)
    ? provider.last4.filter((entry): entry is string => typeof entry === "string")
    : null;
  const count = Number(provider.key_count);
  if (last4 === null && !Number.isFinite(count)) return null;
  return previous.map((item) => item.id === providerId ? {
    ...item,
    key_count: Number.isFinite(count) ? Math.trunc(count) : last4!.length,
    configured: typeof provider.has_key === "boolean" ? provider.has_key : (Number.isFinite(count) ? count > 0 : last4!.length > 0),
    last4: last4 ?? [],
  } : item);
}

function maskLast4(value: string): string {
  if (!value) return "••••";
  if (value.startsWith("•")) return value;
  return `••••${value}`;
}

export default function ProviderKeysSection({ providers = [], notify }: Props) {
  const { t } = useI18n();
  const uid = useId();
  const [statuses, setStatuses] = useState<ProviderStatus[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [addTarget, setAddTarget] = useState<string | null>(null);
  const [keyValue, setKeyValue] = useState("");
  const [showKey, setShowKey] = useState(false);
  const [addBusy, setAddBusy] = useState(false);
  const [addError, setAddError] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<{ providerId: string; index: number; last4: string; label: string } | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const reqRef = useRef(0);
  const tRef = useRef(t);
  tRef.current = t;

  const load = useCallback(async (showSkeleton = true) => {
    const requestId = ++reqRef.current;
    if (showSkeleton) setLoading(true);
    setLoadError("");
    try {
      if (typeof api.providersStatus !== "function") throw new Error(tRef.current("errorOccurred"));
      const res: ProvidersStatusResponse = await api.providersStatus();
      if (requestId !== reqRef.current) return;
      setStatuses(normalizeStatusList(res?.providers));
    } catch (error) {
      if (requestId !== reqRef.current) return;
      setLoadError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === reqRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    return () => { reqRef.current += 1; };
  }, [load]);

  const infoById = useMemo(() => new Map(providers.map((provider) => [provider.id, provider])), [providers]);
  const labelFor = (id: string) => infoById.get(id)?.label || id;

  const openAdd = (providerId: string) => {
    if (addBusy || deleteBusy) return;
    setAddTarget(providerId);
    setKeyValue("");
    setShowKey(false);
    setAddError("");
  };

  const closeAdd = () => {
    if (addBusy) return;
    setAddTarget(null);
    setKeyValue("");
    setShowKey(false);
    setAddError("");
  };

  const submitKey = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!addTarget || addBusy) return;
    const target = statuses.find((item) => item.id === addTarget);
    const trimmed = keyValue.trim();
    if (target && target.key_count >= MAX_KEYS) {
      setAddError(t("providerKeyLimit"));
      return;
    }
    if (!trimmed) {
      setAddError(t("providerKeyRequired"));
      return;
    }
    if (trimmed.length > MAX_KEY_LENGTH) {
      setAddError(t("providerKeyTooLong"));
      return;
    }
    setAddBusy(true);
    setAddError("");
    try {
      if (typeof api.addProviderKey !== "function") throw new Error(t("errorOccurred"));
      const res = await api.addProviderKey(addTarget, trimmed);
      const next = mergeKeyResponse(res, addTarget, statuses);
      setKeyValue("");
      setShowKey(false);
      setAddTarget(null);
      if (next) setStatuses(next);
      else await load(false);
      notify(t("providerKeySavedToast"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setAddError(message);
      notify(message, true);
    } finally {
      setAddBusy(false);
    }
  };

  const openDelete = (providerId: string, index: number, last4: string) => {
    if (addBusy || deleteBusy) return;
    setDeleteError("");
    setDeleteTarget({ providerId, index, last4, label: labelFor(providerId) });
  };

  const closeDelete = () => {
    if (deleteBusy) return;
    setDeleteTarget(null);
    setDeleteError("");
  };

  const confirmDelete = async () => {
    if (!deleteTarget || deleteBusy) return;
    setDeleteBusy(true);
    setDeleteError("");
    try {
      if (typeof api.removeProviderKey !== "function") throw new Error(t("errorOccurred"));
      const res = await api.removeProviderKey(deleteTarget.providerId, deleteTarget.index);
      const next = mergeKeyResponse(res, deleteTarget.providerId, statuses);
      if (next) setStatuses(next);
      else await load(false);
      setDeleteTarget(null);
      notify(t("providerKeyRemovedToast"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setDeleteError(message);
      notify(message, true);
    } finally {
      setDeleteBusy(false);
    }
  };

  const targetStatus = addTarget ? statuses.find((item) => item.id === addTarget) || null : null;
  const inputId = `${uid}-provider-key`;
  const errorId = `${uid}-provider-key-error`;
  const hintId = `${uid}-provider-key-hint`;

  return (
    <div className="provider-keys-section">
      <div className="provider-keys-toolbar">
        <p className="settings-field-hint provider-keys-secret" role="note">
          <ShieldCheck size={15} aria-hidden="true" /> {t("providersKeysSecretNote")}
        </p>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => { void load(); }}
          disabled={loading}
          aria-label={t("refresh")}
          title={t("refresh")}
        >
          {loading ? <Spinner /> : <RefreshCw size={14} aria-hidden="true" />}
          {t("refresh")}
        </button>
      </div>

      {loading && statuses.length === 0 ? (
        <SkeletonCards count={2} lines={2} />
      ) : loadError && statuses.length === 0 ? (
        <ErrorState message={loadError} onRetry={() => { void load(); }} />
      ) : (
        <>
          {loadError && (
            <div style={{ marginBottom: "0.75rem" }}>
              <ErrorState message={loadError} onRetry={() => { void load(); }} />
            </div>
          )}
          {statuses.length === 0 ? (
            <div className="empty-state">
              <KeyRound size={26} aria-hidden="true" />
              <strong>{t("providersEmpty")}</strong>
            </div>
          ) : (
            <div className="provider-key-list">
              {statuses.map((status) => {
                const info = infoById.get(status.id);
                const label = labelFor(status.id);
                const atLimit = status.key_count >= MAX_KEYS;
                const adding = addTarget === status.id;
                return (
                  <section key={status.id} className="provider-key-card" aria-labelledby={`${uid}-provider-${status.id}`}>
                    <div className="provider-key-head">
                      <div className="provider-key-title-wrap">
                        <h3 id={`${uid}-provider-${status.id}`} className="provider-key-title" dir="auto">
                          {label}
                        </h3>
                        <div className="provider-key-meta">
                          <span className="mono provider-key-id" dir="ltr">{status.id}</span>
                          {info?.kind && <span className="badge">{info.kind}</span>}
                          {info?.base_url && <span className="mono provider-key-url" dir="ltr">{info.base_url}</span>}
                        </div>
                      </div>
                      <span className={`badge ${status.configured ? "badge-ok" : "badge-warn"}`} role="status">
                        {status.configured
                          ? <CheckCircle2 size={12} aria-hidden="true" />
                          : <AlertTriangle size={12} aria-hidden="true" />}
                        {status.configured ? t("providerConfigured") : t("providerNotConfigured")}
                      </span>
                    </div>

                    <div className="provider-key-summary">
                      <span className="provider-key-count">
                        {t("providerKeysCount")}: <bdi className="mono" dir="ltr">{status.key_count}</bdi>
                      </span>
                      {status.last4.length === 0 ? (
                        <span className="provider-key-none">{t("providerNoKeys")}</span>
                      ) : (
                        <ul className="provider-key-hints" aria-label={t("providerKeyLast4")}>
                          {status.last4.map((last4, index) => (
                            <li key={`${status.id}-${index}-${last4}`} className="provider-key-row">
                              <span className="badge mono provider-key-hint" dir="ltr" title={t("providerKeyLast4")}>
                                {maskLast4(last4)}
                              </span>
                              <button
                                type="button"
                                className="btn btn-sm btn-danger btn-icon"
                                onClick={() => openDelete(status.id, index, last4)}
                                disabled={addBusy || deleteBusy}
                                aria-label={`${t("providerKeyRemove")}: ${label} ${t("providerKeyIndex")} ${index + 1}`}
                                title={`${t("providerKeyRemove")}: ${label} ${t("providerKeyIndex")} ${index + 1}`}
                              >
                                <Trash2 size={14} aria-hidden="true" />
                              </button>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>

                    {!adding && (
                      <div className="provider-key-actions">
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => openAdd(status.id)}
                          disabled={addBusy || deleteBusy || atLimit}
                          aria-label={`${t("providerKeyAdd")}: ${label}`}
                          title={atLimit ? t("providerKeyLimit") : undefined}
                        >
                          <Plus size={14} aria-hidden="true" /> {t("providerKeyAdd")}
                        </button>
                        {atLimit && <span className="field-hint">{t("providerKeyLimit")}</span>}
                      </div>
                    )}

                    {adding && (
                      <form className="provider-key-form" onSubmit={(event) => { void submitKey(event); }}>
                        <div className="field">
                          <label className="label" htmlFor={inputId}>{t("providerKeyLabel")}</label>
                          <div className="provider-key-input-row">
                            <input
                              id={inputId}
                              className="input mono"
                              dir="ltr"
                              type={showKey ? "text" : "password"}
                              autoComplete="off"
                              spellCheck={false}
                              maxLength={MAX_KEY_LENGTH}
                              placeholder={t("providerKeyPlaceholder")}
                              value={keyValue}
                              disabled={addBusy}
                              aria-invalid={Boolean(addError)}
                              aria-describedby={addError ? errorId : hintId}
                              onChange={(event) => {
                                setKeyValue(event.target.value);
                                if (addError) setAddError("");
                              }}
                            />
                            <button
                              type="button"
                              className="btn btn-sm btn-icon"
                              onClick={() => setShowKey((value) => !value)}
                              disabled={addBusy}
                              aria-label={showKey ? t("providerKeyHide") : t("providerKeyShow")}
                              title={showKey ? t("providerKeyHide") : t("providerKeyShow")}
                              aria-pressed={showKey}
                            >
                              {showKey ? <EyeOff size={15} aria-hidden="true" /> : <Eye size={15} aria-hidden="true" />}
                            </button>
                          </div>
                          {addError ? (
                            <div id={errorId} className="field-error" role="alert">{addError}</div>
                          ) : (
                            <div id={hintId} className="field-hint">{t("providerKeyHint")}</div>
                          )}
                        </div>
                        <div className="provider-key-form-actions">
                          <button type="button" className="btn btn-sm" onClick={closeAdd} disabled={addBusy}>
                            {t("cancel")}
                          </button>
                          <button type="submit" className="btn btn-sm btn-primary" disabled={addBusy}>
                            {addBusy ? <Spinner /> : <KeyRound size={14} aria-hidden="true" />}
                            {addBusy ? t("providerKeySaving") : t("providerKeyAdd")}
                          </button>
                        </div>
                      </form>
                    )}
                    {targetStatus && targetStatus.id === status.id && targetStatus.key_count >= MAX_KEYS && !adding && (
                      <span className="sr-only">{t("providerKeyLimit")}</span>
                    )}
                  </section>
                );
              })}
            </div>
          )}
        </>
      )}

      <Modal
        open={deleteTarget !== null}
        title={t("providerKeyRemoveTitle")}
        onClose={closeDelete}
        maxWidth={440}
      >
        {deleteTarget && (
          <div className="provider-key-delete">
            <div className="inline-alert warn" role="alert">
              <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{deleteTarget.label}</strong>
                <span>{t("providerKeyRemoveConfirm")}</span>
              </div>
            </div>
            <p className="provider-key-delete-meta">
              {t("providerKeyIndex")} #{deleteTarget.index + 1} · <bdi className="mono" dir="ltr">{maskLast4(deleteTarget.last4)}</bdi>
            </p>
            {deleteError && (
              <div className="inline-alert error" role="alert">
                <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <strong>{t("providerKeyRemoveError")}</strong>
                  <span dir="auto" style={{ overflowWrap: "anywhere" }}>{deleteError}</span>
                </div>
              </div>
            )}
            <div className="provider-key-form-actions">
              <button type="button" className="btn" onClick={closeDelete} disabled={deleteBusy} data-autofocus>
                {t("cancel")}
              </button>
              <button type="button" className="btn btn-danger" onClick={() => { void confirmDelete(); }} disabled={deleteBusy}>
                {deleteBusy ? <Spinner /> : <Trash2 size={15} aria-hidden="true" />}
                {deleteBusy ? t("providerKeyRemoving") : t("providerKeyRemove")}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
