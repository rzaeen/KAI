import { useCallback, useEffect, useId, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import {
  AlertTriangle, CheckCircle2, Clock, Copy, Info, Link2, Lock, Pencil, Plus, RefreshCw, RotateCcw,
  Shield, ShieldCheck, Timer, Trash2, UserPlus, Users, XCircle,
} from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type {
  ApprovalLease, ApprovalLeaseCreateResponse, PairingCode, PairingIssued, SkillDraftsResponse, SubagentProfile,
} from "../types";
import {
  MAX_SUBAGENT_PROFILES, SUBAGENT_BOUNDS, SUBAGENT_PROFILE_NAME_RE, normalizeSubagentProfiles,
  serializeSubagentProfile, type SubagentLimitKey,
} from "../lib/featureSettings";
import { copyText } from "../lib/clipboard";
import { ErrorState, Modal, SkeletonCards, Spinner } from "../components/ui";
import IconTile from "../components/IconTile";

type Notify = (msg: string, isError?: boolean) => void;
type AccessTab = "profiles" | "leases" | "pairing";

const TABS: { id: AccessTab; labelKey: "accessTabProfiles" | "accessTabLeases" | "accessTabPairing"; icon: typeof Users }[] = [
  { id: "profiles", labelKey: "accessTabProfiles", icon: Users },
  { id: "leases", labelKey: "accessTabLeases", icon: ShieldCheck },
  { id: "pairing", labelKey: "accessTabPairing", icon: Link2 },
];

function formatTime(value: unknown, lang: "ar" | "en"): string {
  if (value === null || value === undefined || value === "") return "";
  const num = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(num)) return "";
  const ms = num < 1e12 ? num * 1000 : num;
  try {
    return new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : "en", {
      dateStyle: "short", timeStyle: "short",
    }).format(new Date(ms));
  } catch {
    return new Date(ms).toLocaleString();
  }
}

function parseOptionalLimit(raw: string, key: SubagentLimitKey): { value?: number; error: boolean } {
  const text = raw.trim();
  if (!text) return { value: undefined, error: false };
  const num = Number(text);
  const bounds = SUBAGENT_BOUNDS[key];
  if (!Number.isFinite(num) || num < bounds.min || num > bounds.max || (bounds.integer && !Number.isInteger(num))) {
    return { error: true };
  }
  return { value: num, error: false };
}

interface ProfileForm {
  name: string;
  provider: string;
  model: string;
  max_steps: string;
  max_seconds: string;
  max_tool_calls: string;
  max_tokens: string;
  temperature: string;
  max_output_tokens: string;
}

const EMPTY_PROFILE_FORM: ProfileForm = {
  name: "", provider: "", model: "", max_steps: "", max_seconds: "", max_tool_calls: "",
  max_tokens: "", temperature: "", max_output_tokens: "",
};

function formFromProfile(name: string, cfg: SubagentProfile): ProfileForm {
  const str = (value: number | undefined) => value === undefined || value === null ? "" : String(value);
  return {
    name,
    provider: cfg.provider || "",
    model: cfg.model || "",
    max_steps: str(cfg.max_steps),
    max_seconds: str(cfg.max_seconds),
    max_tool_calls: str(cfg.max_tool_calls),
    max_tokens: str(cfg.max_tokens),
    temperature: str(cfg.temperature),
    max_output_tokens: str(cfg.max_output_tokens),
  };
}

function ProfilesTab({ notify }: { notify: Notify }) {
  const { t, lang } = useI18n();
  const uid = useId();
  const [profiles, setProfiles] = useState<Record<string, SubagentProfile>>({});
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [form, setForm] = useState<ProfileForm | null>(null);
  const [editingName, setEditingName] = useState<string | null>(null);
  const [formErrors, setFormErrors] = useState<Record<string, string>>({});
  const [saveBusy, setSaveBusy] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [deleteName, setDeleteName] = useState<string | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const reqRef = useRef(0);
  const tRef = useRef(t);
  tRef.current = t;

  const load = useCallback(async () => {
    const requestId = ++reqRef.current;
    setLoading(true);
    setLoadError("");
    try {
      if (typeof api.settings !== "function") throw new Error(tRef.current("errorOccurred"));
      const res = await api.settings();
      if (requestId !== reqRef.current) return;
      setProfiles(normalizeSubagentProfiles(res?.settings?.subagent_profiles));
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

  const entries = useMemo(() => Object.entries(profiles), [profiles]);

  const openAdd = () => {
    setEditingName(null);
    setForm({ ...EMPTY_PROFILE_FORM });
    setFormErrors({});
    setSaveError("");
  };

  const openEdit = (name: string, cfg: SubagentProfile) => {
    setEditingName(name);
    setForm(formFromProfile(name, cfg));
    setFormErrors({});
    setSaveError("");
  };

  const closeForm = () => {
    if (saveBusy) return;
    setForm(null);
    setEditingName(null);
    setFormErrors({});
    setSaveError("");
  };

  const validateForm = (current: ProfileForm, editing: string | null): {
    errors: Record<string, string>;
    cfg: SubagentProfile | null;
  } => {
    const errors: Record<string, string> = {};
    const name = current.name.trim();
    if (!SUBAGENT_PROFILE_NAME_RE.test(name)) errors.name = t("profileNameInvalid");
    else if (!editing && profiles[name]) errors.name = t("profileNameDuplicate");
    else if (!editing && Object.keys(profiles).length >= MAX_SUBAGENT_PROFILES) errors.name = t("profileLimit");
    const provider = current.provider.trim();
    const model = current.model.trim();
    if (provider.length > 200) errors.provider = t("profileProviderTooLong");
    if (model.length > 200) errors.model = t("profileModelTooLong");
    const cfg: SubagentProfile = {};
    if (provider) cfg.provider = provider;
    if (model) cfg.model = model;
    for (const key of Object.keys(SUBAGENT_BOUNDS) as SubagentLimitKey[]) {
      const parsed = parseOptionalLimit(current[key], key);
      if (parsed.error) errors[key] = t("profileNumberInvalid");
      else if (parsed.value !== undefined) cfg[key] = parsed.value;
    }
    if (Object.keys(errors).length > 0) return { errors, cfg: null };
    return { errors, cfg: serializeSubagentProfile(cfg) as SubagentProfile };
  };

  const submitForm = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!form || saveBusy) return;
    const result = validateForm(form, editingName);
    if (!result.cfg) {
      setFormErrors(result.errors);
      return;
    }
    const name = form.name.trim();
    const next: Record<string, SubagentProfile> = { ...profiles, [name]: result.cfg };
    if (editingName && editingName !== name) delete next[editingName];
    setSaveBusy(true);
    setSaveError("");
    try {
      if (typeof api.updateSettings !== "function") throw new Error(t("errorOccurred"));
      const res = await api.updateSettings({ subagent_profiles: next });
      const saved = normalizeSubagentProfiles(res?.settings?.subagent_profiles ?? next);
      setProfiles(saved);
      setForm(null);
      setEditingName(null);
      setFormErrors({});
      notify(t("profileSavedToast"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setSaveError(message);
      notify(message, true);
    } finally {
      setSaveBusy(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteName || deleteBusy) return;
    setDeleteBusy(true);
    setDeleteError("");
    const next = { ...profiles };
    delete next[deleteName];
    try {
      if (typeof api.updateSettings !== "function") throw new Error(t("errorOccurred"));
      const res = await api.updateSettings({ subagent_profiles: next });
      setProfiles(normalizeSubagentProfiles(res?.settings?.subagent_profiles ?? next));
      setDeleteName(null);
      notify(t("profileDeletedToast"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setDeleteError(message);
      notify(message, true);
    } finally {
      setDeleteBusy(false);
    }
  };

  const fieldError = (key: string) => formErrors[key] ? (
    <div id={`${uid}-${key}-err`} className="field-error" role="alert">{formErrors[key]}</div>
  ) : null;

  const numericField = (key: SubagentLimitKey, labelKey: string, step: number) => {
    const bounds = SUBAGENT_BOUNDS[key];
    const id = `${uid}-profile-${key}`;
    return (
      <div className="field" key={key}>
        <label className="label" htmlFor={id}>{t(labelKey as never)}</label>
        <input
          id={id}
          className="input mono"
          type="number"
          step={step}
          min={bounds.min}
          max={bounds.max}
          value={form ? form[key] : ""}
          disabled={saveBusy}
          aria-invalid={Boolean(formErrors[key])}
          aria-describedby={formErrors[key] ? `${uid}-${key}-err` : undefined}
          onChange={(event) => {
            if (!form) return;
            setForm({ ...form, [key]: event.target.value });
            if (formErrors[key]) setFormErrors((prev) => { const next = { ...prev }; delete next[key]; return next; });
          }}
        />
        {fieldError(key)}
      </div>
    );
  };

  return (
    <div className="access-tab-body">
      <div className="access-toolbar">
        <p className="settings-field-hint" role="note">
          <Info size={15} aria-hidden="true" /> {t("profilesEmptyHint")}
        </p>
        <div className="access-toolbar-actions">
          <button type="button" className="btn btn-sm" onClick={() => { void load(); }} disabled={loading} aria-label={t("refresh")} title={t("refresh")}>
            {loading ? <Spinner /> : <RefreshCw size={14} aria-hidden="true" />} {t("refresh")}
          </button>
          <button
            type="button"
            className="btn btn-sm btn-primary"
            onClick={openAdd}
            disabled={loading || Object.keys(profiles).length >= MAX_SUBAGENT_PROFILES}
          >
            <Plus size={14} aria-hidden="true" /> {t("profileAdd")}
          </button>
        </div>
      </div>

      {loading && entries.length === 0 ? (
        <SkeletonCards count={2} lines={2} />
      ) : loadError && entries.length === 0 ? (
        <ErrorState message={loadError} onRetry={() => { void load(); }} />
      ) : (
        <>
          {loadError && <div style={{ marginBottom: "0.75rem" }}><ErrorState message={loadError} onRetry={() => { void load(); }} /></div>}
          {entries.length === 0 ? (
            <div className="empty-state">
              <IconTile icon={Users} size={18} />
              <strong>{t("profilesEmptyTitle")}</strong>
              <span>{t("profilesEmptyHint")}</span>
            </div>
          ) : (
            <div className="access-card-grid">
              {entries.map(([name, cfg]) => {
                const limitChips = [
                  cfg.max_steps !== undefined ? `${t("profileMaxSteps")}: ${cfg.max_steps}` : "",
                  cfg.max_seconds !== undefined ? `${t("profileMaxSeconds")}: ${cfg.max_seconds}` : "",
                  cfg.max_tool_calls !== undefined ? `${t("profileMaxToolCalls")}: ${cfg.max_tool_calls}` : "",
                  cfg.max_tokens !== undefined ? `${t("profileMaxTokens")}: ${cfg.max_tokens}` : "",
                  cfg.temperature !== undefined ? `${t("profileTemperature")}: ${cfg.temperature}` : "",
                  cfg.max_output_tokens !== undefined ? `${t("profileMaxOutputTokens")}: ${cfg.max_output_tokens}` : "",
                ].filter(Boolean);
                return (
                  <article key={name} className="card access-card">
                    <div className="access-card-head">
                      <div style={{ minWidth: 0, flex: 1 }}>
                        <h3 className="access-card-title mono" dir="ltr">{name}</h3>
                        <div className="access-badges">
                          {cfg.provider && (
                            <span className="badge">
                              {t("profileProviderBadge")}: <bdi className="mono" dir="ltr">{cfg.provider}</bdi>
                            </span>
                          )}
                          {cfg.model && (
                            <span className="badge">
                              {t("profileModelBadge")}: <bdi className="mono" dir="ltr">{cfg.model}</bdi>
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="access-card-actions">
                        <button
                          type="button"
                          className="btn btn-sm btn-icon"
                          onClick={() => openEdit(name, cfg)}
                          aria-label={`${t("edit")}: ${name}`}
                          title={t("edit")}
                        >
                          <Pencil size={14} aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm btn-danger btn-icon"
                          onClick={() => { setDeleteError(""); setDeleteName(name); }}
                          aria-label={`${t("delete")}: ${name}`}
                          title={t("delete")}
                        >
                          <Trash2 size={14} aria-hidden="true" />
                        </button>
                      </div>
                    </div>
                    <div className="access-limits">
                      {limitChips.length === 0 ? (
                        <span className="access-muted">{t("profileNoLimits")}</span>
                      ) : limitChips.map((chip) => <span key={chip} className="badge mono" dir="ltr">{chip}</span>)}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </>
      )}

      <Modal
        open={form !== null}
        title={editingName ? `${t("profileEdit")}: ${editingName}` : t("profileAdd")}
        onClose={closeForm}
        maxWidth={620}
      >
        {form && (
          <form className="access-form" noValidate onSubmit={(event) => { void submitForm(event); }}>
            <div className="field">
              <label className="label" htmlFor={`${uid}-profile-name`}>{t("profileNameLabel")}</label>
              <input
                id={`${uid}-profile-name`}
                className="input mono"
                dir="ltr"
                value={form.name}
                disabled={saveBusy || editingName !== null}
                maxLength={41}
                aria-invalid={Boolean(formErrors.name)}
                aria-describedby={formErrors.name ? `${uid}-name-err` : `${uid}-name-hint`}
                data-autofocus
                onChange={(event) => {
                  setForm({ ...form, name: event.target.value });
                  if (formErrors.name) setFormErrors((prev) => { const next = { ...prev }; delete next.name; return next; });
                }}
              />
              {fieldError("name") || <div id={`${uid}-name-hint`} className="field-hint">{t("profileNameHint")}</div>}
            </div>
            <div className="access-form-grid">
              <div className="field">
                <label className="label" htmlFor={`${uid}-profile-provider`}>{t("profileProviderLabel")}</label>
                <input
                  id={`${uid}-profile-provider`}
                  className="input mono"
                  dir="ltr"
                  value={form.provider}
                  disabled={saveBusy}
                  aria-invalid={Boolean(formErrors.provider)}
                  aria-describedby={formErrors.provider ? `${uid}-provider-err` : undefined}
                  onChange={(event) => {
                    setForm({ ...form, provider: event.target.value });
                    if (formErrors.provider) setFormErrors((prev) => { const next = { ...prev }; delete next.provider; return next; });
                  }}
                />
                {fieldError("provider")}
              </div>
              <div className="field">
                <label className="label" htmlFor={`${uid}-profile-model`}>{t("profileModelLabel")}</label>
                <input
                  id={`${uid}-profile-model`}
                  className="input mono"
                  dir="ltr"
                  value={form.model}
                  disabled={saveBusy}
                  aria-invalid={Boolean(formErrors.model)}
                  aria-describedby={formErrors.model ? `${uid}-model-err` : undefined}
                  onChange={(event) => {
                    setForm({ ...form, model: event.target.value });
                    if (formErrors.model) setFormErrors((prev) => { const next = { ...prev }; delete next.model; return next; });
                  }}
                />
                {fieldError("model")}
              </div>
            </div>
            <fieldset className="access-limits-fieldset">
              <legend className="label">{t("profileLimitsLabel")}</legend>
              <div className="access-form-grid">
                {numericField("max_steps", "profileMaxSteps", 1)}
                {numericField("max_seconds", "profileMaxSeconds", 1)}
                {numericField("max_tool_calls", "profileMaxToolCalls", 1)}
                {numericField("max_tokens", "profileMaxTokens", 100)}
                {numericField("temperature", "profileTemperature", 0.1)}
                {numericField("max_output_tokens", "profileMaxOutputTokens", 64)}
              </div>
            </fieldset>
            {saveError && (
              <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
                <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <strong>{t("profileErrorTitle")}</strong>
                  <span dir="auto" style={{ overflowWrap: "anywhere" }}>{saveError}</span>
                </div>
              </div>
            )}
            <div className="import-actions">
              <button type="button" className="btn" onClick={closeForm} disabled={saveBusy}>{t("cancel")}</button>
              <button type="submit" className="btn btn-primary" disabled={saveBusy}>
                {saveBusy ? <Spinner /> : <Shield size={15} aria-hidden="true" />}
                {saveBusy ? t("saving") : t("profileSave")}
              </button>
            </div>
          </form>
        )}
      </Modal>

      <Modal
        open={deleteName !== null}
        title={t("profileDeleteTitle")}
        onClose={() => { if (!deleteBusy) { setDeleteName(null); setDeleteError(""); } }}
        maxWidth={440}
      >
        {deleteName && (
          <div className="access-form">
            <div className="inline-alert warn" role="alert">
              <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong className="mono" dir="ltr">{deleteName}</strong>
                <span>{t("profileDeleteConfirm")}</span>
              </div>
            </div>
            {deleteError && (
              <div className="inline-alert error" role="alert">
                <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow"><span dir="auto" style={{ overflowWrap: "anywhere" }}>{deleteError}</span></div>
              </div>
            )}
            <div className="import-actions">
              <button type="button" className="btn" onClick={() => { setDeleteName(null); setDeleteError(""); }} disabled={deleteBusy} data-autofocus>
                {t("cancel")}
              </button>
              <button type="button" className="btn btn-danger" onClick={() => { void confirmDelete(); }} disabled={deleteBusy}>
                {deleteBusy ? <Spinner /> : <Trash2 size={15} aria-hidden="true" />}
                {deleteBusy ? t("saving") : t("profileDelete")}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}

type LeaseStatus = "active" | "revoked" | "expired";

function leaseStatus(lease: ApprovalLease): LeaseStatus {
  if (lease.revoked_at !== null && lease.revoked_at !== undefined) return "revoked";
  const expiresMs = Number(lease.expires_at) * 1000;
  if (lease.active === false || (Number.isFinite(expiresMs) && expiresMs <= Date.now())) return "expired";
  return "active";
}

function normalizeLease(raw: unknown): ApprovalLease | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = Number(item.id);
  if (!Number.isFinite(id)) return null;
  const level = typeof item.level === "string" ? item.level : "write";
  return {
    id,
    tool: typeof item.tool === "string" ? item.tool : "*",
    session_id: typeof item.session_id === "string" ? item.session_id : "*",
    level,
    reason: typeof item.reason === "string" ? item.reason : "",
    created_by: typeof item.created_by === "string" ? item.created_by : undefined,
    created_at: Number(item.created_at) || 0,
    expires_at: Number(item.expires_at) || 0,
    revoked_at: item.revoked_at !== null && item.revoked_at !== undefined ? Number(item.revoked_at) || 0 : null,
    active: typeof item.active === "boolean" ? item.active : undefined,
  };
}

function LeasesTab({ notify }: { notify: Notify }) {
  const { t, lang } = useI18n();
  const uid = useId();
  const [leases, setLeases] = useState<ApprovalLease[]>([]);
  const [includeInactive, setIncludeInactive] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [tool, setTool] = useState("*");
  const [sessionId, setSessionId] = useState("*");
  const [level, setLevel] = useState<"write" | "execute">("write");
  const [ttl, setTtl] = useState("300");
  const [reason, setReason] = useState("");
  const [formErrors, setFormErrors] = useState<Record<string, string>>({});
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState("");
  const [revokingId, setRevokingId] = useState<number | null>(null);
  const [actionError, setActionError] = useState("");
  const [confirmAll, setConfirmAll] = useState(false);
  const [revokeAllBusy, setRevokeAllBusy] = useState(false);
  const [revokeAllError, setRevokeAllError] = useState("");
  const reqRef = useRef(0);
  const tRef = useRef(t);
  tRef.current = t;

  const load = useCallback(async (inactive: boolean) => {
    const requestId = ++reqRef.current;
    setLoading(true);
    setLoadError("");
    try {
      if (typeof api.approvalLeases !== "function") throw new Error(tRef.current("errorOccurred"));
      const res = await api.approvalLeases(inactive);
      if (requestId !== reqRef.current) return;
      const list = Array.isArray(res?.leases)
        ? res.leases.map(normalizeLease).filter((lease): lease is ApprovalLease => lease !== null)
        : [];
      setLeases(list);
    } catch (error) {
      if (requestId !== reqRef.current) return;
      setLoadError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === reqRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(includeInactive);
    return () => { reqRef.current += 1; };
  }, [includeInactive, load]);

  const submitCreate = async (event?: FormEvent) => {
    event?.preventDefault();
    if (createBusy) return;
    const errors: Record<string, string> = {};
    const toolValue = tool.trim() || "*";
    const sessionValue = sessionId.trim() || "*";
    const ttlValue = Number(ttl);
    const reasonValue = reason.trim();
    if (toolValue.length > 120) errors.tool = t("leaseToolTooLong");
    if (sessionValue.length > 200) errors.session = t("leaseSessionTooLong");
    if (level !== "write" && level !== "execute") errors.level = t("leaseLevelInvalid");
    if (!Number.isFinite(ttlValue) || ttlValue < 1 || ttlValue > 86400) errors.ttl = t("leaseTtlInvalid");
    if (reasonValue.length > 300) errors.reason = t("leaseReasonTooLong");
    if (Object.keys(errors).length > 0) {
      setFormErrors(errors);
      return;
    }
    setFormErrors({});
    setCreateError("");
    setActionError("");
    setCreateBusy(true);
    try {
      if (typeof api.createApprovalLease !== "function") throw new Error(t("errorOccurred"));
      const res: ApprovalLeaseCreateResponse = await api.createApprovalLease({
        tool: toolValue,
        session_id: sessionValue,
        level,
        ttl_seconds: ttlValue,
        reason: reasonValue,
      });
      const created = normalizeLease(res?.lease ?? res);
      if (created) {
        setLeases((prev) => includeInactive || leaseStatus(created) === "active"
          ? [created, ...prev.filter((lease) => lease.id !== created.id)]
          : prev);
      } else {
        await load(includeInactive);
      }
      setReason("");
      notify(t("leaseCreatedToast"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setCreateError(message);
      notify(message, true);
    } finally {
      setCreateBusy(false);
    }
  };

  const revokeLease = async (lease: ApprovalLease) => {
    if (revokingId !== null) return;
    setRevokingId(lease.id);
    setActionError("");
    try {
      if (typeof api.revokeApprovalLease !== "function") throw new Error(t("errorOccurred"));
      const res = await api.revokeApprovalLease(lease.id);
      const updated = normalizeLease(res?.lease);
      if (!includeInactive) {
        setLeases((prev) => prev.filter((item) => item.id !== lease.id));
      } else {
        setLeases((prev) => prev.map((item) => item.id === lease.id
          ? (updated ? { ...updated, active: false } : { ...item, revoked_at: Date.now() / 1000, active: false })
          : item));
      }
      notify(t("leaseRevokedToast"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setActionError(message);
      notify(message, true);
    } finally {
      setRevokingId(null);
    }
  };

  const confirmRevokeAll = async () => {
    if (revokeAllBusy) return;
    setRevokeAllBusy(true);
    setRevokeAllError("");
    try {
      if (typeof api.revokeAllApprovalLeases !== "function") throw new Error(t("errorOccurred"));
      await api.revokeAllApprovalLeases();
      const now = Date.now() / 1000;
      if (!includeInactive) setLeases([]);
      else setLeases((prev) => prev.map((lease) => leaseStatus(lease) === "active"
        ? { ...lease, revoked_at: now, active: false }
        : lease));
      setConfirmAll(false);
      notify(t("leaseRevokeAllDone"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setRevokeAllError(message);
      notify(message, true);
    } finally {
      setRevokeAllBusy(false);
    }
  };

  const activeCount = leases.filter((lease) => leaseStatus(lease) === "active").length;

  return (
    <div className="access-tab-body">
      <section className="card access-card" aria-labelledby={`${uid}-lease-create-title`}>
        <div className="access-section-head">
          <h2 id={`${uid}-lease-create-title`} className="access-section-title">
            <ShieldCheck size={18} aria-hidden="true" /> {t("leasesCreateTitle")}
          </h2>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => { void load(includeInactive); }}
            disabled={loading}
            aria-label={t("refresh")}
            title={t("refresh")}
          >
            {loading ? <Spinner /> : <RefreshCw size={14} aria-hidden="true" />} {t("refresh")}
          </button>
        </div>
        <p className="settings-field-hint">{t("leasesCreateHint")}</p>
        <p className="access-danger-note" role="note">
          <Shield size={15} aria-hidden="true" /> {t("leaseDangerNote")}
        </p>
        <form className="access-form" noValidate onSubmit={(event) => { void submitCreate(event); }}>
          <div className="access-form-grid">
            <div className="field">
              <label className="label" htmlFor={`${uid}-lease-tool`}>{t("leaseToolLabel")}</label>
              <input
                id={`${uid}-lease-tool`}
                className="input mono"
                dir="ltr"
                value={tool}
                maxLength={121}
                disabled={createBusy}
                aria-invalid={Boolean(formErrors.tool)}
                aria-describedby={formErrors.tool ? `${uid}-lease-tool-err` : `${uid}-lease-tool-hint`}
                onChange={(event) => { setTool(event.target.value); if (formErrors.tool) setFormErrors((p) => { const n = { ...p }; delete n.tool; return n; }); }}
              />
              {formErrors.tool ? <div id={`${uid}-lease-tool-err`} className="field-error" role="alert">{formErrors.tool}</div> : <div id={`${uid}-lease-tool-hint`} className="field-hint">{t("leaseToolHint")}</div>}
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-lease-session`}>{t("leaseSessionLabel")}</label>
              <input
                id={`${uid}-lease-session`}
                className="input mono"
                dir="ltr"
                value={sessionId}
                maxLength={201}
                disabled={createBusy}
                aria-invalid={Boolean(formErrors.session)}
                aria-describedby={formErrors.session ? `${uid}-lease-session-err` : `${uid}-lease-session-hint`}
                onChange={(event) => { setSessionId(event.target.value); if (formErrors.session) setFormErrors((p) => { const n = { ...p }; delete n.session; return n; }); }}
              />
              {formErrors.session ? <div id={`${uid}-lease-session-err`} className="field-error" role="alert">{formErrors.session}</div> : <div id={`${uid}-lease-session-hint`} className="field-hint">{t("leaseSessionHint")}</div>}
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-lease-level`}>{t("leaseLevelLabel")}</label>
              <select
                id={`${uid}-lease-level`}
                className="select"
                value={level}
                disabled={createBusy}
                onChange={(event) => setLevel(event.target.value === "execute" ? "execute" : "write")}
              >
                <option value="write">{t("leaseLevelWrite")}</option>
                <option value="execute">{t("leaseLevelExecute")}</option>
              </select>
              {formErrors.level && <div className="field-error" role="alert">{formErrors.level}</div>}
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-lease-ttl`}>{t("leaseTtlLabel")}</label>
              <input
                id={`${uid}-lease-ttl`}
                className="input mono"
                type="number"
                min={1}
                max={86400}
                step={1}
                value={ttl}
                disabled={createBusy}
                aria-invalid={Boolean(formErrors.ttl)}
                aria-describedby={formErrors.ttl ? `${uid}-lease-ttl-err` : `${uid}-lease-ttl-hint`}
                onChange={(event) => { setTtl(event.target.value); if (formErrors.ttl) setFormErrors((p) => { const n = { ...p }; delete n.ttl; return n; }); }}
              />
              {formErrors.ttl ? <div id={`${uid}-lease-ttl-err`} className="field-error" role="alert">{formErrors.ttl}</div> : <div id={`${uid}-lease-ttl-hint`} className="field-hint">{t("leaseTtlHint")}</div>}
            </div>
          </div>
          <div className="field">
            <label className="label" htmlFor={`${uid}-lease-reason`}>{t("leaseReasonLabel")}</label>
            <input
              id={`${uid}-lease-reason`}
              className="input"
              dir="auto"
              value={reason}
              maxLength={300}
              disabled={createBusy}
              placeholder={t("leaseReasonPlaceholder")}
              aria-invalid={Boolean(formErrors.reason)}
              onChange={(event) => { setReason(event.target.value); if (formErrors.reason) setFormErrors((p) => { const n = { ...p }; delete n.reason; return n; }); }}
            />
            {formErrors.reason && <div className="field-error" role="alert">{formErrors.reason}</div>}
          </div>
          {createError && (
            <div className="inline-alert error" role="alert">
              <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow"><span dir="auto" style={{ overflowWrap: "anywhere" }}>{createError}</span></div>
            </div>
          )}
          <div className="access-form-actions">
            <button
              type="button"
              className="btn btn-danger btn-sm"
              onClick={() => { setRevokeAllError(""); setConfirmAll(true); }}
              disabled={createBusy || revokingId !== null || activeCount === 0}
            >
              <Shield size={14} aria-hidden="true" /> {t("leaseRevokeAll")}
            </button>
            <button type="submit" className="btn btn-primary btn-sm" disabled={createBusy}>
              {createBusy ? <Spinner /> : <Plus size={14} aria-hidden="true" />}
              {createBusy ? t("leaseCreating") : t("leaseCreate")}
            </button>
          </div>
        </form>
      </section>

      <div className="access-toolbar">
        <label className="access-check">
          <input
            type="checkbox"
            checked={includeInactive}
            onChange={(event) => setIncludeInactive(event.target.checked)}
          />
          <span>{t("leasesIncludeInactive")}</span>
        </label>
        <span className="access-muted">{t("leaseStatusActive")}: <bdi className="mono" dir="ltr">{activeCount}</bdi></span>
      </div>

      {actionError && (
        <div className="inline-alert error" role="alert">
          <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span dir="auto" style={{ overflowWrap: "anywhere" }}>{actionError}</span></div>
        </div>
      )}

      {loading && leases.length === 0 ? (
        <SkeletonCards count={2} lines={2} />
      ) : loadError && leases.length === 0 ? (
        <ErrorState message={loadError} onRetry={() => { void load(includeInactive); }} />
      ) : (
        <>
          {loadError && <ErrorState message={loadError} onRetry={() => { void load(includeInactive); }} />}
          {leases.length === 0 ? (
            <div className="empty-state">
              <IconTile icon={Timer} size={18} />
              <strong>{t("leasesEmptyTitle")}</strong>
              <span>{t("leasesEmptyHint")}</span>
            </div>
          ) : (
            <div className="access-card-grid">
              {leases.map((lease) => {
                const status = leaseStatus(lease);
                const statusLabel = status === "active" ? t("leaseStatusActive") : status === "revoked" ? t("leaseStatusRevoked") : t("leaseStatusExpired");
                const busy = revokingId === lease.id;
                return (
                  <article key={lease.id} className="card access-card">
                    <div className="access-card-head">
                      <div style={{ minWidth: 0, flex: 1 }}>
                        <h3 className="access-card-title">
                          {t("leaseId")} <bdi className="mono" dir="ltr">#{lease.id}</bdi>
                        </h3>
                        <div className="access-badges">
                          <span className={`badge ${lease.level === "execute" ? "badge-warn" : "badge-accent"}`}>
                            {lease.level === "execute" ? t("leaseLevelExecute") : t("leaseLevelWrite")}
                          </span>
                          <span className="badge">
                            {t("leaseToolLabel")}: <bdi className="mono" dir="ltr">{lease.tool || "*"}</bdi>
                          </span>
                          <span className="badge">
                            {t("leaseSessionLabel")}: <bdi className="mono" dir="ltr">{lease.session_id || "*"}</bdi>
                          </span>
                        </div>
                      </div>
                      <span className={`badge ${status === "active" ? "badge-ok" : status === "revoked" ? "badge-danger" : "badge-warn"}`} role="status">
                        {status === "active" ? <CheckCircle2 size={12} aria-hidden="true" /> : status === "revoked" ? <XCircle size={12} aria-hidden="true" /> : <Clock size={12} aria-hidden="true" />}
                        {statusLabel}
                      </span>
                    </div>
                    {lease.reason?.trim() && <p className="access-reason" dir="auto">{lease.reason}</p>}
                    <div className="access-lease-meta">
                      {lease.created_at > 0 && <span><Clock size={14} aria-hidden="true" /> {t("leaseCreatedAt")}: {formatTime(lease.created_at, lang)}</span>}
                      {lease.expires_at > 0 && <span><Clock size={14} aria-hidden="true" /> {t("leaseExpiresAt")}: {formatTime(lease.expires_at, lang)}</span>}
                    </div>
                    {status === "active" && (
                      <div className="access-card-actions">
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={() => { void revokeLease(lease); }}
                          disabled={busy || revokingId !== null}
                          aria-busy={busy}
                        >
                          {busy ? <Spinner /> : <XCircle size={14} aria-hidden="true" />}
                          {busy ? t("leaseRevoking") : t("leaseRevoke")}
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </>
      )}

      <Modal
        open={confirmAll}
        title={t("leaseRevokeAllTitle")}
        onClose={() => { if (!revokeAllBusy) { setConfirmAll(false); setRevokeAllError(""); } }}
        maxWidth={440}
      >
        <div className="access-form">
          <div className="inline-alert warn" role="alert">
            <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <div className="grow"><span>{t("leaseRevokeAllConfirm")}</span></div>
          </div>
          {revokeAllError && (
            <div className="inline-alert error" role="alert">
              <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow"><span dir="auto" style={{ overflowWrap: "anywhere" }}>{revokeAllError}</span></div>
            </div>
          )}
          <div className="import-actions">
            <button type="button" className="btn" onClick={() => { setConfirmAll(false); setRevokeAllError(""); }} disabled={revokeAllBusy} data-autofocus>
              {t("cancel")}
            </button>
            <button type="button" className="btn btn-danger" onClick={() => { void confirmRevokeAll(); }} disabled={revokeAllBusy}>
              {revokeAllBusy ? <Spinner /> : <Shield size={15} aria-hidden="true" />}
              {revokeAllBusy ? t("leaseRevoking") : t("leaseRevokeAll")}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

type CodeStatus = "active" | "expired" | "used" | "revoked";

function codeStatus(code: PairingCode): CodeStatus {
  if (code.revoked) return "revoked";
  if (code.used) return "used";
  if (code.expired || Number(code.expires_at) * 1000 <= Date.now()) return "expired";
  return "active";
}

function normalizeCode(raw: unknown): PairingCode | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = Number(item.id);
  if (!Number.isFinite(id)) return null;
  const userId = Number(item.user_id);
  const chatRaw = item.chat_id;
  const chatId = chatRaw === null || chatRaw === undefined || chatRaw === "" ? null : Number(chatRaw);
  return {
    id,
    platform: typeof item.platform === "string" ? item.platform : "telegram",
    user_id: Number.isFinite(userId) ? userId : 0,
    chat_id: chatId !== null && Number.isFinite(chatId) ? chatId : null,
    created_at: Number(item.created_at) || 0,
    expires_at: Number(item.expires_at) || 0,
    expired: Boolean(item.expired),
    used: Boolean(item.used),
    revoked: Boolean(item.revoked),
  };
}

function PairingTab({ notify }: { notify: Notify }) {
  const { t, lang } = useI18n();
  const uid = useId();
  const [codes, setCodes] = useState<PairingCode[]>([]);
  const [includeInactive, setIncludeInactive] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [userId, setUserId] = useState("");
  const [chatId, setChatId] = useState("");
  const [ttl, setTtl] = useState("600");
  const [formErrors, setFormErrors] = useState<Record<string, string>>({});
  const [issueBusy, setIssueBusy] = useState(false);
  const [issueError, setIssueError] = useState("");
  const [issued, setIssued] = useState<PairingIssued | null>(null);
  const [revokingId, setRevokingId] = useState<number | null>(null);
  const [actionError, setActionError] = useState("");
  const reqRef = useRef(0);
  const tRef = useRef(t);
  tRef.current = t;

  const load = useCallback(async (inactive: boolean) => {
    const requestId = ++reqRef.current;
    setLoading(true);
    setLoadError("");
    setIssued(null);
    try {
      if (typeof api.pairingCodes !== "function") throw new Error(tRef.current("errorOccurred"));
      const res = await api.pairingCodes(inactive);
      if (requestId !== reqRef.current) return;
      const list = Array.isArray(res?.codes)
        ? res.codes.map(normalizeCode).filter((code): code is PairingCode => code !== null)
        : [];
      setCodes(list);
    } catch (error) {
      if (requestId !== reqRef.current) return;
      setLoadError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === reqRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(includeInactive);
    return () => { reqRef.current += 1; };
  }, [includeInactive, load]);

  const submitIssue = async (event?: FormEvent) => {
    event?.preventDefault();
    if (issueBusy) return;
    const errors: Record<string, string> = {};
    const userTrim = userId.trim();
    const chatTrim = chatId.trim();
    const ttlValue = Number(ttl);
    const userValue = /^-?\d+$/.test(userTrim) ? Number(userTrim) : Number.NaN;
    const chatValue = chatTrim === "" ? null : (/^-?\d+$/.test(chatTrim) ? Number(chatTrim) : Number.NaN);
    if (!Number.isSafeInteger(userValue)) errors.userId = t("pairingUserIdInvalid");
    if (chatValue !== null && !Number.isSafeInteger(chatValue)) errors.chatId = t("pairingChatIdInvalid");
    if (!Number.isInteger(ttlValue) || ttlValue < 30 || ttlValue > 3600) errors.ttl = t("pairingTtlInvalid");
    if (Object.keys(errors).length > 0) {
      setFormErrors(errors);
      return;
    }
    setFormErrors({});
    setIssueError("");
    setActionError("");
    setIssueBusy(true);
    try {
      if (typeof api.issuePairing !== "function") throw new Error(t("errorOccurred"));
      const res = await api.issuePairing({
        user_id: userValue,
        ...(chatValue !== null ? { chat_id: chatValue } : {}),
        ttl_seconds: ttlValue,
      });
      if (!res || typeof res.code !== "string" || !res.code) throw new Error(t("errorOccurred"));
      setIssued(res);
      const created = normalizeCode({
        id: res.id,
        platform: res.platform,
        user_id: res.user_id,
        chat_id: res.chat_id,
        created_at: res.created_at,
        expires_at: res.expires_at,
        expired: false,
        used: false,
        revoked: false,
      });
      if (created && (includeInactive || codeStatus(created) === "active")) {
        setCodes((prev) => [created, ...prev.filter((code) => code.id !== created.id)]);
      }
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setIssueError(message);
      notify(message, true);
    } finally {
      setIssueBusy(false);
    }
  };

  const revokeCode = async (code: PairingCode) => {
    if (revokingId !== null) return;
    setRevokingId(code.id);
    setActionError("");
    try {
      if (typeof api.revokePairing !== "function") throw new Error(t("errorOccurred"));
      await api.revokePairing(code.id);
      if (!includeInactive) setCodes((prev) => prev.filter((item) => item.id !== code.id));
      else setCodes((prev) => prev.map((item) => item.id === code.id ? { ...item, revoked: true } : item));
      notify(t("pairingRevokedToast"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setActionError(message);
      notify(message, true);
    } finally {
      setRevokingId(null);
    }
  };

  const copyIssued = async () => {
    if (!issued) return;
    const ok = await copyText(issued.code);
    notify(ok ? t("codeCopied") : t("copyFailed"), !ok);
  };

  return (
    <div className="access-tab-body">
      <section className="card access-card" aria-labelledby={`${uid}-pair-create-title`}>
        <div className="access-section-head">
          <h2 id={`${uid}-pair-create-title`} className="access-section-title">
            <UserPlus size={18} aria-hidden="true" /> {t("pairingIssueTitle")}
          </h2>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => { void load(includeInactive); }}
            disabled={loading}
            aria-label={t("refresh")}
            title={t("refresh")}
          >
            {loading ? <Spinner /> : <RefreshCw size={14} aria-hidden="true" />} {t("refresh")}
          </button>
        </div>
        <p className="settings-field-hint">{t("pairingIssueHint")}</p>
        <form className="access-form" noValidate onSubmit={(event) => { void submitIssue(event); }}>
          <div className="access-form-grid access-form-grid-3">
            <div className="field">
              <label className="label" htmlFor={`${uid}-pair-user`}>{t("pairingUserIdLabel")}</label>
              <input
                id={`${uid}-pair-user`}
                className="input mono"
                dir="ltr"
                inputMode="numeric"
                value={userId}
                disabled={issueBusy}
                aria-invalid={Boolean(formErrors.userId)}
                aria-describedby={formErrors.userId ? `${uid}-pair-user-err` : `${uid}-pair-user-hint`}
                onChange={(event) => { setUserId(event.target.value); if (formErrors.userId) setFormErrors((p) => { const n = { ...p }; delete n.userId; return n; }); }}
              />
              {formErrors.userId ? <div id={`${uid}-pair-user-err`} className="field-error" role="alert">{formErrors.userId}</div> : <div id={`${uid}-pair-user-hint`} className="field-hint">{t("pairingUserIdHint")}</div>}
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-pair-chat`}>{t("pairingChatIdLabel")}</label>
              <input
                id={`${uid}-pair-chat`}
                className="input mono"
                dir="ltr"
                inputMode="numeric"
                value={chatId}
                disabled={issueBusy}
                aria-invalid={Boolean(formErrors.chatId)}
                aria-describedby={formErrors.chatId ? `${uid}-pair-chat-err` : `${uid}-pair-chat-hint`}
                onChange={(event) => { setChatId(event.target.value); if (formErrors.chatId) setFormErrors((p) => { const n = { ...p }; delete n.chatId; return n; }); }}
              />
              {formErrors.chatId ? <div id={`${uid}-pair-chat-err`} className="field-error" role="alert">{formErrors.chatId}</div> : <div id={`${uid}-pair-chat-hint`} className="field-hint">{t("pairingChatIdHint")}</div>}
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-pair-ttl`}>{t("pairingTtlLabel")}</label>
              <input
                id={`${uid}-pair-ttl`}
                className="input mono"
                type="number"
                min={30}
                max={3600}
                step={1}
                value={ttl}
                disabled={issueBusy}
                aria-invalid={Boolean(formErrors.ttl)}
                aria-describedby={formErrors.ttl ? `${uid}-pair-ttl-err` : `${uid}-pair-ttl-hint`}
                onChange={(event) => { setTtl(event.target.value); if (formErrors.ttl) setFormErrors((p) => { const n = { ...p }; delete n.ttl; return n; }); }}
              />
              {formErrors.ttl ? <div id={`${uid}-pair-ttl-err`} className="field-error" role="alert">{formErrors.ttl}</div> : <div id={`${uid}-pair-ttl-hint`} className="field-hint">{t("pairingTtlHint")}</div>}
            </div>
          </div>
          {issueError && (
            <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
              <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{t("pairingIssueErrorTitle")}</strong>
                <span dir="auto" style={{ overflowWrap: "anywhere" }}>{issueError}</span>
              </div>
            </div>
          )}
          <div className="access-form-actions">
            <button type="submit" className="btn btn-primary btn-sm" disabled={issueBusy}>
              {issueBusy ? <Spinner /> : <UserPlus size={14} aria-hidden="true" />}
              {issueBusy ? t("pairingIssuing") : t("pairingIssue")}
            </button>
          </div>
        </form>
      </section>

      {issued && (
        <section className="card access-card pairing-issued-card" aria-labelledby={`${uid}-pair-issued-title`} role="status" aria-live="polite">
          <div className="access-section-head">
            <h2 id={`${uid}-pair-issued-title`} className="access-section-title">
              <Lock size={18} aria-hidden="true" /> {t("pairingIssuedTitle")}
            </h2>
            <span className="badge badge-warn">{t("pairingStatusActive")}</span>
          </div>
          <p className="pairing-code" aria-label={t("pairingIssuedTitle")}>
            <bdi className="mono" dir="ltr">{issued.code}</bdi>
          </p>
          <div className="pairing-code-meta">
            <span>{t("pairingUserIdLabel")}: <bdi className="mono" dir="ltr">{issued.user_id}</bdi></span>
            {issued.chat_id !== null && issued.chat_id !== undefined && (
              <span>{t("pairingChatIdLabel")}: <bdi className="mono" dir="ltr">{issued.chat_id}</bdi></span>
            )}
            <span>{t("pairingExpiresAt")}: {formatTime(issued.expires_at, lang)}</span>
          </div>
          <p className="pairing-code-warning" role="note">
            <AlertTriangle size={15} aria-hidden="true" /> {t("pairingIssuedWarning")}
          </p>
          <div className="access-form-actions">
            <button type="button" className="btn btn-sm" onClick={() => { void copyIssued(); }}>
              <Copy size={14} aria-hidden="true" /> {t("copyCode")}
            </button>
            <button type="button" className="btn btn-sm" onClick={() => setIssued(null)}>
              {t("pairingHideCode")}
            </button>
          </div>
        </section>
      )}

      <div className="access-toolbar">
        <label className="access-check">
          <input
            type="checkbox"
            checked={includeInactive}
            onChange={(event) => setIncludeInactive(event.target.checked)}
          />
          <span>{t("pairingIncludeInactive")}</span>
        </label>
        <span className="access-muted">{t("pairingCodesLabel")}: <bdi className="mono" dir="ltr">{codes.length}</bdi></span>
      </div>

      {actionError && (
        <div className="inline-alert error" role="alert">
          <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span dir="auto" style={{ overflowWrap: "anywhere" }}>{actionError}</span></div>
        </div>
      )}

      {loading && codes.length === 0 ? (
        <SkeletonCards count={2} lines={2} />
      ) : loadError && codes.length === 0 ? (
        <ErrorState message={loadError} onRetry={() => { void load(includeInactive); }} />
      ) : (
        <>
          {loadError && <ErrorState message={loadError} onRetry={() => { void load(includeInactive); }} />}
          {codes.length === 0 ? (
            <div className="empty-state">
              <IconTile icon={Link2} size={18} />
              <strong>{t("pairingEmptyTitle")}</strong>
              <span>{t("pairingEmptyHint")}</span>
            </div>
          ) : (
            <div className="access-card-grid">
              {codes.map((code) => {
                const status = codeStatus(code);
                const statusLabel = status === "active" ? t("pairingStatusActive")
                  : status === "used" ? t("pairingStatusUsed")
                    : status === "revoked" ? t("pairingStatusRevoked") : t("pairingStatusExpired");
                const busy = revokingId === code.id;
                return (
                  <article key={code.id} className="card access-card">
                    <div className="access-card-head">
                      <div style={{ minWidth: 0, flex: 1 }}>
                        <h3 className="access-card-title">
                          {t("pairingCodesLabel")} <bdi className="mono" dir="ltr">#{code.id}</bdi>
                        </h3>
                        <div className="access-badges">
                          <span className="badge">{t("pairingPlatformLabel")}: <bdi dir="ltr">{code.platform}</bdi></span>
                          <span className="badge">{t("pairingUserIdLabel")}: <bdi className="mono" dir="ltr">{code.user_id}</bdi></span>
                          {code.chat_id !== null && (
                            <span className="badge">{t("pairingChatIdLabel")}: <bdi className="mono" dir="ltr">{code.chat_id}</bdi></span>
                          )}
                        </div>
                      </div>
                      <span className={`badge ${status === "active" ? "badge-ok" : status === "used" ? "badge-accent" : status === "revoked" ? "badge-danger" : "badge-warn"}`} role="status">
                        {status === "active" ? <CheckCircle2 size={12} aria-hidden="true" /> : status === "used" ? <CheckCircle2 size={12} aria-hidden="true" /> : status === "revoked" ? <XCircle size={12} aria-hidden="true" /> : <Clock size={12} aria-hidden="true" />}
                        {statusLabel}
                      </span>
                    </div>
                    <div className="access-lease-meta">
                      {code.created_at > 0 && <span><Clock size={14} aria-hidden="true" /> {t("pairingCreatedAt")}: {formatTime(code.created_at, lang)}</span>}
                      {code.expires_at > 0 && <span><Clock size={14} aria-hidden="true" /> {t("pairingExpiresAt")}: {formatTime(code.expires_at, lang)}</span>}
                    </div>
                    {status === "active" && (
                      <div className="access-card-actions">
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={() => { void revokeCode(code); }}
                          disabled={busy || revokingId !== null}
                          aria-busy={busy}
                        >
                          {busy ? <Spinner /> : <XCircle size={14} aria-hidden="true" />}
                          {busy ? t("pairingRevoking") : t("pairingRevoke")}
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
}

export default function AccessPanel({ notify }: { notify: Notify }) {
  const { t } = useI18n();
  const [tab, setTab] = useState<AccessTab>("profiles");

  const onTabsKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    const ids = TABS.map((item) => item.id);
    const index = ids.indexOf(tab);
    if (index < 0) return;
    event.preventDefault();
    const rtl = typeof document !== "undefined" && document.documentElement.dir === "rtl";
    let next = index;
    if (event.key === "Home") next = 0;
    else if (event.key === "End") next = ids.length - 1;
    else if (event.key === "ArrowDown") next = (index + 1) % ids.length;
    else if (event.key === "ArrowUp") next = (index - 1 + ids.length) % ids.length;
    else if (event.key === "ArrowRight") next = rtl ? (index - 1 + ids.length) % ids.length : (index + 1) % ids.length;
    else if (event.key === "ArrowLeft") next = rtl ? (index + 1) % ids.length : (index - 1 + ids.length) % ids.length;
    setTab(ids[next]);
    window.document.getElementById(`access-tab-${ids[next]}`)?.focus();
  };

  return (
    <div className="panel-scroll">
      <div className="panel-inner access-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <div className="learning-head-title">
              <IconTile icon={ShieldCheck} size={18} />
              <h1 className="panel-title" style={{ margin: 0 }}>{t("access")}</h1>
            </div>
            <p className="panel-sub" style={{ marginTop: "0.35rem" }}>{t("accessSub")}</p>
          </div>
        </div>

        <div className="skill-tabs memory-tabs" role="tablist" aria-label={t("accessTabsLabel")} onKeyDown={onTabsKeyDown}>
          {TABS.map((item) => {
            const selected = tab === item.id;
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                id={`access-tab-${item.id}`}
                type="button"
                role="tab"
                aria-selected={selected}
                aria-controls={`access-panel-${item.id}`}
                tabIndex={selected ? 0 : -1}
                className={`skill-tab ${selected ? "active" : ""}`}
                onClick={() => setTab(item.id)}
              >
                <Icon size={15} aria-hidden="true" /> {t(item.labelKey)}
              </button>
            );
          })}
        </div>

        <div
          id={`access-panel-${tab}`}
          role="tabpanel"
          aria-labelledby={`access-tab-${tab}`}
          className="access-tabpanel"
        >
          {tab === "profiles" && <ProfilesTab notify={notify} />}
          {tab === "leases" && <LeasesTab notify={notify} />}
          {tab === "pairing" && <PairingTab notify={notify} />}
        </div>
      </div>
    </div>
  );
}
