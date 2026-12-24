import { useId, useMemo, useState, type FormEvent } from "react";
import {
  AlertTriangle, CheckCircle2, Eye, EyeOff, MessageSquare, Pencil, Send, ShieldCheck, Wifi, XCircle,
} from "lucide-react";
import { api } from "../api";
import { useI18n, type Key } from "../i18n";
import type { ChannelStatus } from "../types";
import {
  buildChannelPayload, channelSecrets, channelSpec, initialChannelValues, maskSecretLast4,
  type ChannelFieldSpec,
} from "../lib/channels";
import { Modal, Spinner } from "../components/ui";

type Notify = (msg: string, isError?: boolean) => void;

interface Props {
  channel: ChannelStatus;
  notify: Notify;
  onUpdated: (channel: ChannelStatus) => void;
}

export default function ChannelCard({ channel, notify, onUpdated }: Props) {
  const { t } = useI18n();
  const uid = useId();
  const spec = channelSpec(channel.id);
  const name = channel.name || spec?.defaultName || channel.id;
  const [editing, setEditing] = useState(false);
  const [values, setValues] = useState<Record<string, string | boolean>>({});
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const [showSecrets, setShowSecrets] = useState<Record<string, boolean>>({});
  const [formErrors, setFormErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);
  const [sendOpen, setSendOpen] = useState(false);
  const [to, setTo] = useState("");
  const [sendText, setSendText] = useState("");
  const [sendErrors, setSendErrors] = useState<Record<string, string>>({});
  const [sending, setSending] = useState(false);
  const [sendResult, setSendResult] = useState<{ ok: boolean; message: string } | null>(null);

  const savedSecrets = useMemo(
    () => spec ? channelSecrets(spec, channel) : {},
    [channel, spec],
  );

  if (!spec) return null;

  const errors = [
    ...(Array.isArray(channel.errors) ? channel.errors.filter((item): item is string => typeof item === "string" && item.trim().length > 0) : []),
    ...(typeof channel.last_error === "string" && channel.last_error.trim() ? [channel.last_error] : []),
  ].filter((item, index, all) => all.indexOf(item) === index);
  const configured = Boolean(channel.configured);
  const running = Boolean(channel.running);
  const allowRaw = channel[spec.allowField];
  const allowEmpty = !Array.isArray(allowRaw) || allowRaw.length === 0;
  const pendingCount = Array.isArray(channel.pending_requests) ? channel.pending_requests.length : 0;

  const openEdit = () => {
    setValues(initialChannelValues(spec, channel));
    setSecrets({});
    setShowSecrets({});
    setFormErrors({});
    setSaveError("");
    setEditing(true);
  };

  const closeEdit = () => {
    if (saving) return;
    setEditing(false);
    setSecrets({});
    setShowSecrets({});
    setFormErrors({});
    setSaveError("");
  };

  const submitEdit = async (event?: FormEvent) => {
    event?.preventDefault();
    if (saving) return;
    const { payload, errors: nextErrors } = buildChannelPayload(spec, values, secrets, t);
    if (Object.keys(nextErrors).length > 0) {
      setFormErrors(nextErrors);
      return;
    }
    setFormErrors({});
    setSaveError("");
    setSaving(true);
    try {
      if (typeof api.updateChannel !== "function") throw new Error(t("errorOccurred"));
      const res = await api.updateChannel(channel.id, payload);
      const updated = res?.channel;
      if (updated && typeof updated === "object") {
        onUpdated(updated);
      } else {
        const fallback: ChannelStatus = { ...channel, ...payload } as ChannelStatus;
        for (const secret of spec.secretFields) delete fallback[secret.key];
        onUpdated(fallback);
      }
      setEditing(false);
      setSecrets({});
      setShowSecrets({});
      notify(t("chConfigSavedToast"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setSaveError(message);
      notify(message, true);
    } finally {
      setSaving(false);
    }
  };

  const runTest = async () => {
    if (testing) return;
    setTesting(true);
    setTestResult(null);
    try {
      if (typeof api.testChannel !== "function") throw new Error(t("errorOccurred"));
      const res = await api.testChannel(channel.id);
      const ok = Boolean(res?.ok);
      const base = ok
        ? (res?.message || t("chTestOk"))
        : (res?.error || res?.message || t("chTestFail"));
      const message = res?.latency_ms !== null && res?.latency_ms !== undefined ? `${base} (${res.latency_ms} ms)` : base;
      setTestResult({ ok, message });
      notify(message, !ok);
    } catch (error) {
      const message = (error as Error).message || t("chTestFail");
      setTestResult({ ok: false, message });
      notify(message, true);
    } finally {
      setTesting(false);
    }
  };

  const submitSend = async (event?: FormEvent) => {
    event?.preventDefault();
    if (sending) return;
    const errors: Record<string, string> = {};
    const toValue = to.trim();
    const textValue = sendText.trim();
    if (!toValue) errors.to = t("chSendToRequired");
    if (!textValue) errors.text = t("chSendTextRequired");
    if (Object.keys(errors).length > 0) {
      setSendErrors(errors);
      return;
    }
    setSendErrors({});
    setSendResult(null);
    setSending(true);
    try {
      if (typeof api.sendChannelMessage !== "function") throw new Error(t("errorOccurred"));
      const res = await api.sendChannelMessage(channel.id, toValue, textValue);
      const message = res?.message_id ? `${t("chSendOk")} ${t("chMessageId")}: ${res.message_id}` : t("chSendOk");
      setSendResult({ ok: true, message });
      setSendText("");
      notify(t("chSendOk"));
    } catch (error) {
      const message = (error as Error).message || t("chSendFail");
      setSendResult({ ok: false, message });
      notify(message, true);
    } finally {
      setSending(false);
    }
  };

  const fieldLabel = (field: ChannelFieldSpec) => t(field.labelKey);
  const errorFor = (key: string) => formErrors[key] ? (
    <div className="field-error" role="alert">{formErrors[key]}</div>
  ) : null;

  const renderField = (field: ChannelFieldSpec) => {
    const id = `${uid}-ch-${field.key}`;
    const value = values[field.key];
    if (field.kind === "bool") {
      return (
        <label key={field.key} className="access-check ch-bool-field" htmlFor={id}>
          <input
            id={id}
            type="checkbox"
            checked={Boolean(value)}
            disabled={saving}
            onChange={(event) => setValues({ ...values, [field.key]: event.target.checked })}
          />
          <span>{fieldLabel(field)}</span>
        </label>
      );
    }
    if (field.kind === "choice") {
      return (
        <div className="field" key={field.key}>
          <label className="label" htmlFor={id}>{fieldLabel(field)}</label>
          <select
            id={id}
            className="select"
            value={String(value ?? "")}
            disabled={saving}
            aria-invalid={Boolean(formErrors[field.key])}
            onChange={(event) => { setValues({ ...values, [field.key]: event.target.value }); if (formErrors[field.key]) setFormErrors((p) => { const n = { ...p }; delete n[field.key]; return n; }); }}
          >
            {field.options?.map((option) => <option key={option.value} value={option.value}>{t(option.labelKey)}</option>)}
          </select>
          {errorFor(field.key)}
        </div>
      );
    }
    if (field.kind === "list") {
      return (
        <div className="field ch-field-wide" key={field.key}>
          <label className="label" htmlFor={id}>{fieldLabel(field)}</label>
          <textarea
            id={id}
            className="textarea mono"
            style={{ minHeight: 58 }}
            dir="ltr"
            value={String(value ?? "")}
            disabled={saving}
            aria-invalid={Boolean(formErrors[field.key])}
            onChange={(event) => { setValues({ ...values, [field.key]: event.target.value }); if (formErrors[field.key]) setFormErrors((p) => { const n = { ...p }; delete n[field.key]; return n; }); }}
          />
          {errorFor(field.key)}
        </div>
      );
    }
    const inputType = field.kind === "int" || field.kind === "float" ? "number" : "text";
    return (
      <div className="field" key={field.key}>
        <label className="label" htmlFor={id}>{fieldLabel(field)}</label>
        <input
          id={id}
          className="input mono"
          dir="ltr"
          type={inputType}
          step={field.kind === "int" ? 1 : field.kind === "float" ? "any" : undefined}
          min={field.min}
          max={field.max}
          value={String(value ?? "")}
          disabled={saving}
          aria-invalid={Boolean(formErrors[field.key])}
          onChange={(event) => { setValues({ ...values, [field.key]: event.target.value }); if (formErrors[field.key]) setFormErrors((p) => { const n = { ...p }; delete n[field.key]; return n; }); }}
        />
        {errorFor(field.key)}
      </div>
    );
  };

  return (
    <section className="card conn-card channel-card" aria-labelledby={`${uid}-channel-title`}>
      <div className="conn-card-head">
        <div className="conn-card-icon" aria-hidden="true"><ShieldCheck size={20} /></div>
        <div style={{ flex: 1, minWidth: 180 }}>
          <h2 id={`${uid}-channel-title`} className="conn-card-title" dir="auto">{name}</h2>
          <p className="conn-card-desc" dir="auto">{channel.description || spec.description || channel.id}</p>
        </div>
        <div className="conn-card-status channel-status-badges">
          <span className={`badge ${configured ? "badge-ok" : "badge-warn"}`} role="status">
            {configured ? <CheckCircle2 size={12} aria-hidden="true" /> : <AlertTriangle size={12} aria-hidden="true" />}
            {configured ? t("chConfigured") : t("chNotConfigured")}
          </span>
          {configured && (
            <span className={`badge ${running ? "badge-ok" : ""}`} role="status">
              {running ? <CheckCircle2 size={12} aria-hidden="true" /> : <XCircle size={12} aria-hidden="true" />}
              {running ? t("chRunning") : t("chStopped")}
            </span>
          )}
        </div>
      </div>

      {errors.length > 0 && (
        <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
          <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow">
            <strong>{t("chErrorsTitle")}</strong>
            {errors.map((error) => <span key={error} dir="auto" className="ch-error-text">{error}</span>)}
          </div>
        </div>
      )}

      {configured && allowEmpty && (
        <div className="inline-alert warn" role="note">
          <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span>{t("chAllowedEmptyWarning")}</span></div>
        </div>
      )}

      {pendingCount > 0 && (
        <p className="ch-pending-line" role="status">
          {t("chPendingRequests")}: <span className="badge">{pendingCount}</span>
        </p>
      )}

      <div className="ch-secrets">
        <div className="ch-secrets-head">
          <span className="settings-field-label">{t("chSecretsTitle")}</span>
          <span className="settings-field-hint">{t("chSecretWriteOnly")}</span>
        </div>
        <ul className="ch-secret-list">
          {spec.secretFields.map((secret) => {
            const info = savedSecrets[secret.key] || { set: false, last4: "" };
            return (
              <li key={secret.key}>
                <span className="ch-secret-label">{t(secret.labelKey)}</span>
                <span className={`badge ${info.set ? "badge-ok" : ""}`.trim()}>
                  {info.set ? <CheckCircle2 size={12} aria-hidden="true" /> : <AlertTriangle size={12} aria-hidden="true" />}
                  {info.set ? `${t("chSecretSaved")} ${maskSecretLast4(info.last4)}` : t("chSecretNotSet")}
                </span>
              </li>
            );
          })}
        </ul>
      </div>

      <div className="conn-actions channel-actions">
        <button type="button" className="btn" onClick={openEdit} disabled={saving || testing || sending}>
          <Pencil size={14} aria-hidden="true" /> {t("chEditConfig")}
        </button>
        <button type="button" className="btn" onClick={() => { void runTest(); }} disabled={testing || saving}>
          {testing ? <Spinner /> : <Wifi size={14} aria-hidden="true" />}
          {testing ? t("chTesting") : t("chTest")}
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => { setSendOpen((value) => !value); setSendErrors({}); setSendResult(null); }}
          aria-expanded={sendOpen}
          disabled={sending}
        >
          <MessageSquare size={14} aria-hidden="true" /> {t("chSend")}
        </button>
      </div>

      {testResult && (
        <div className={`inline-alert ${testResult.ok ? "ok" : "error"}`} role={testResult.ok ? "status" : "alert"} aria-live="polite">
          {testResult.ok
            ? <CheckCircle2 size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            : <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />}
          <div className="grow">
            <strong>{testResult.ok ? t("chTestOk") : t("chTestFail")}</strong>
            <span dir="auto" className="ch-error-text">{testResult.message}</span>
          </div>
        </div>
      )}

      {sendOpen && (
        <form className="ch-send-form" noValidate onSubmit={(event) => { void submitSend(event); }}>
          <div className="field">
            <label className="label" htmlFor={`${uid}-send-to`}>{t("chSendTo")}</label>
            <input
              id={`${uid}-send-to`}
              className="input mono"
              dir="ltr"
              value={to}
              disabled={sending}
              placeholder={t("chSendToPlaceholder")}
              aria-invalid={Boolean(sendErrors.to)}
              onChange={(event) => { setTo(event.target.value); if (sendErrors.to) setSendErrors((p) => { const n = { ...p }; delete n.to; return n; }); }}
            />
            {sendErrors.to && <div className="field-error" role="alert">{sendErrors.to}</div>}
          </div>
          <div className="field">
            <label className="label" htmlFor={`${uid}-send-text`}>{t("chSendText")}</label>
            <textarea
              id={`${uid}-send-text`}
              className="textarea"
              style={{ minHeight: 64 }}
              dir="auto"
              value={sendText}
              maxLength={10000}
              disabled={sending}
              placeholder={t("chSendTextPlaceholder")}
              aria-invalid={Boolean(sendErrors.text)}
              onChange={(event) => { setSendText(event.target.value); if (sendErrors.text) setSendErrors((p) => { const n = { ...p }; delete n.text; return n; }); }}
            />
            {sendErrors.text && <div className="field-error" role="alert">{sendErrors.text}</div>}
          </div>
          {sendResult && (
            <div className={`inline-alert ${sendResult.ok ? "ok" : "error"}`} role={sendResult.ok ? "status" : "alert"} aria-live="polite">
              {sendResult.ok
                ? <CheckCircle2 size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                : <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />}
              <div className="grow"><span dir="auto" className="ch-error-text">{sendResult.message}</span></div>
            </div>
          )}
          <div className="ch-send-actions">
            <button type="button" className="btn btn-sm" onClick={() => setSendOpen(false)} disabled={sending}>{t("cancel")}</button>
            <button type="submit" className="btn btn-primary btn-sm" disabled={sending}>
              {sending ? <Spinner /> : <Send size={14} aria-hidden="true" />}
              {sending ? t("chSending") : t("chSendButton")}
            </button>
          </div>
        </form>
      )}

      <Modal
        open={editing}
        title={`${t("chEditConfig")}: ${name}`}
        onClose={closeEdit}
        maxWidth={680}
      >
        <form className="ch-config-form" noValidate onSubmit={(event) => { void submitEdit(event); }}>
          <p className="settings-field-hint" role="note">{t("chSecretWriteOnly")}</p>
          <div className="ch-secret-edit-list">
            {spec.secretFields.map((secret) => {
              const info = savedSecrets[secret.key] || { set: false, last4: "" };
              const id = `${uid}-secret-${secret.key}`;
              const shown = Boolean(showSecrets[secret.key]);
              return (
                <div className="field" key={secret.key}>
                  <div className="ch-secret-edit-head">
                    <label className="label" htmlFor={id}>{t(secret.labelKey)}</label>
                    <span className={`badge ${info.set ? "badge-ok" : ""}`.trim()}>
                      {info.set ? `${t("chSecretSaved")} ${maskSecretLast4(info.last4)}` : t("chSecretNotSet")}
                    </span>
                  </div>
                  <div className="provider-key-input-row">
                    <input
                      id={id}
                      className="input mono"
                      dir="ltr"
                      type={shown ? "text" : "password"}
                      autoComplete="off"
                      spellCheck={false}
                      value={secrets[secret.key] ?? ""}
                      disabled={saving}
                      placeholder={info.set ? t("chLeaveBlankSecret") : (secret.optional ? t("chSecretNotSet") : t("chSecretWriteOnly"))}
                      aria-invalid={Boolean(formErrors[`secret:${secret.key}`])}
                      onChange={(event) => {
                        setSecrets({ ...secrets, [secret.key]: event.target.value });
                        const key = `secret:${secret.key}`;
                        if (formErrors[key]) setFormErrors((p) => { const n = { ...p }; delete n[key]; return n; });
                      }}
                    />
                    <button
                      type="button"
                      className="btn btn-sm btn-icon"
                      onClick={() => setShowSecrets({ ...showSecrets, [secret.key]: !shown })}
                      disabled={saving}
                      aria-label={shown ? t("providerKeyHide") : t("providerKeyShow")}
                      title={shown ? t("providerKeyHide") : t("providerKeyShow")}
                      aria-pressed={shown}
                    >
                      {shown ? <EyeOff size={15} aria-hidden="true" /> : <Eye size={15} aria-hidden="true" />}
                    </button>
                  </div>
                  {formErrors[`secret:${secret.key}`] && <div className="field-error" role="alert">{formErrors[`secret:${secret.key}`]}</div>}
                </div>
              );
            })}
          </div>

          <div className="ch-config-grid">
            {spec.fields.map((field) => renderField(field))}
          </div>

          {buildChannelPayload(spec, values, {}, t).payload[spec.allowField] !== undefined
            && Array.isArray(buildChannelPayload(spec, values, {}, t).payload[spec.allowField])
            && (buildChannelPayload(spec, values, {}, t).payload[spec.allowField] as unknown[]).length === 0 && (
              <p className="ch-allow-warning" role="note">
                <AlertTriangle size={15} aria-hidden="true" /> {t("chAllowedEmptyWarning")}
              </p>
            )}

          {saveError && (
            <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
              <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{t("chConfigSaveError")}</strong>
                <span dir="auto" style={{ overflowWrap: "anywhere" }}>{saveError}</span>
              </div>
            </div>
          )}
          <div className="import-actions">
            <button type="button" className="btn" onClick={closeEdit} disabled={saving}>{t("cancel")}</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? <Spinner /> : <ShieldCheck size={15} aria-hidden="true" />}
              {saving ? t("chSavingConfig") : t("chSaveConfig")}
            </button>
          </div>
        </form>
      </Modal>
    </section>
  );
}
