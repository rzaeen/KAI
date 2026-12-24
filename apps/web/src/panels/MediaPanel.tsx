import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle, AudioLines, CheckCircle2, Eye, EyeOff, FileImage, FolderOpen, Image as ImageIcon,
  Info, Mic, RefreshCw, Save, ShieldCheck, Sparkles, Volume2, type LucideIcon,
} from "lucide-react";
import { api } from "../api";
import { useI18n, type Key } from "../i18n";
import type { MediaCapabilityConfig, MediaConfigPayload, MediaConfigResponse, MediaFileInfo, MediaOperationResult } from "../types";
import { ErrorState, SkeletonCards, Spinner } from "../components/ui";
import IconTile from "../components/IconTile";

type Notify = (msg: string, isError?: boolean) => void;
type Cap = "image" | "tts" | "stt";

interface CapMeta {
  id: Cap;
  labelKey: Key;
  icon: LucideIcon;
  extraKey?: "size" | "voice" | "language";
  extraLabelKey?: Key;
  extraPlaceholder?: string;
  defaultExtra?: string;
}

const CAPS: CapMeta[] = [
  { id: "image", labelKey: "mediaCapImage", icon: ImageIcon, extraKey: "size", extraLabelKey: "mediaSize", extraPlaceholder: "1024x1024", defaultExtra: "1024x1024" },
  { id: "tts", labelKey: "mediaCapTts", icon: Volume2, extraKey: "voice", extraLabelKey: "mediaVoice", extraPlaceholder: "alloy", defaultExtra: "alloy" },
  { id: "stt", labelKey: "mediaCapStt", icon: Mic, extraKey: "language", extraLabelKey: "mediaLanguage", defaultExtra: "" },
];

const CAP_DEFAULTS: Record<Cap, MediaCapabilityConfig> = {
  image: { base_url: "", model: "gpt-image-1", mime: "image/png", timeout: 120, api_key_set: false, api_key_last4: "", configured: false, size: "1024x1024" },
  tts: { base_url: "", model: "tts-1", mime: "audio/mpeg", timeout: 60, api_key_set: false, api_key_last4: "", configured: false, voice: "alloy" },
  stt: { base_url: "", model: "whisper-1", mime: "", timeout: 60, api_key_set: false, api_key_last4: "", configured: false, language: "" },
};

interface CapForm {
  base_url: string;
  model: string;
  mime: string;
  timeout: string;
  api_key: string;
  extra: string;
}

function normalizeCap(raw: unknown, cap: Cap): MediaCapabilityConfig {
  const defaults = CAP_DEFAULTS[cap];
  const item = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  const timeout = Number(item.timeout);
  const value = {
    base_url: typeof item.base_url === "string" ? item.base_url : defaults.base_url,
    model: typeof item.model === "string" ? item.model : defaults.model,
    mime: typeof item.mime === "string" ? item.mime : defaults.mime,
    timeout: Number.isFinite(timeout) ? timeout : defaults.timeout,
    api_key_set: Boolean(item.api_key_set),
    api_key_last4: typeof item.api_key_last4 === "string" ? item.api_key_last4 : "",
    configured: Boolean(item.configured),
  } as MediaCapabilityConfig;
  if (cap === "image") value.size = typeof item.size === "string" ? item.size : defaults.size || "";
  if (cap === "tts") value.voice = typeof item.voice === "string" ? item.voice : defaults.voice || "";
  if (cap === "stt") value.language = typeof item.language === "string" ? item.language : defaults.language || "";
  return value;
}

function normalizeConfig(raw: MediaConfigResponse | undefined): Record<Cap, MediaCapabilityConfig> {
  const media = raw && typeof raw === "object" && raw.media && typeof raw.media === "object"
    ? raw.media as Record<string, unknown> : {};
  return {
    image: normalizeCap(media.image, "image"),
    tts: normalizeCap(media.tts, "tts"),
    stt: normalizeCap(media.stt, "stt"),
  };
}

function formFromConfig(meta: CapMeta, cfg: MediaCapabilityConfig): CapForm {
  const extra = meta.extraKey ? String((cfg[meta.extraKey] as string | undefined) ?? meta.defaultExtra ?? "") : "";
  return {
    base_url: cfg.base_url || "",
    model: cfg.model || "",
    mime: cfg.mime || "",
    timeout: String(cfg.timeout ?? ""),
    api_key: "",
    extra,
  };
}

function allForms(config: Record<Cap, MediaCapabilityConfig>): Record<Cap, CapForm> {
  const out = {} as Record<Cap, CapForm>;
  for (const meta of CAPS) out[meta.id] = formFromConfig(meta, config[meta.id]);
  return out;
}

function formatBytes(bytes: unknown): string {
  const num = Number(bytes);
  if (!Number.isFinite(num) || num < 0) return "—";
  if (num < 1024) return `${num} B`;
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
  return `${(num / (1024 * 1024)).toFixed(1)} MB`;
}

function formatTime(value: unknown, lang: "ar" | "en"): string {
  const num = Number(value);
  if (!Number.isFinite(num) || num <= 0) return "—";
  const ms = num < 1e12 ? num * 1000 : num;
  try {
    return new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : "en", { dateStyle: "short", timeStyle: "short" }).format(new Date(ms));
  } catch {
    return new Date(ms).toLocaleString();
  }
}

function maskLast4(value: string): string {
  if (!value) return "••••";
  if (value.startsWith("•")) return value;
  return `••••${value}`;
}

export default function MediaPanel({ notify }: { notify: Notify }) {
  const { t, lang } = useI18n();
  const uid = useId();
  const tRef = useRef(t);
  tRef.current = t;
  const configReqRef = useRef(0);
  const filesReqRef = useRef(0);
  const [config, setConfig] = useState<Record<Cap, MediaCapabilityConfig> | null>(null);
  const [forms, setForms] = useState<Record<Cap, CapForm>>(() => allForms({
    image: CAP_DEFAULTS.image, tts: CAP_DEFAULTS.tts, stt: CAP_DEFAULTS.stt,
  }));
  const [showKeys, setShowKeys] = useState<Record<Cap, boolean>>({ image: false, tts: false, stt: false });
  const [fieldErrors, setFieldErrors] = useState<Record<Cap, Record<string, string>>>({ image: {}, tts: {}, stt: {} });
  const [saveErrors, setSaveErrors] = useState<Record<Cap, string>>({ image: "", tts: "", stt: "" });
  const [savingCap, setSavingCap] = useState<Cap | null>(null);
  const [configLoading, setConfigLoading] = useState(true);
  const [configError, setConfigError] = useState("");
  const [files, setFiles] = useState<MediaFileInfo[]>([]);
  const [filesLoading, setFilesLoading] = useState(true);
  const [filesError, setFilesError] = useState("");

  const [imagePrompt, setImagePrompt] = useState("");
  const [imageSize, setImageSize] = useState("");
  const [imageFieldErrors, setImageFieldErrors] = useState<Record<string, string>>({});
  const [imageBusy, setImageBusy] = useState(false);
  const [imageError, setImageError] = useState("");
  const [imageResult, setImageResult] = useState<MediaOperationResult | null>(null);

  const [ttsText, setTtsText] = useState("");
  const [ttsVoice, setTtsVoice] = useState("");
  const [ttsFormat, setTtsFormat] = useState("");
  const [ttsFieldErrors, setTtsFieldErrors] = useState<Record<string, string>>({});
  const [ttsBusy, setTtsBusy] = useState(false);
  const [ttsError, setTtsError] = useState("");
  const [ttsResult, setTtsResult] = useState<MediaOperationResult | null>(null);

  const [sttPath, setSttPath] = useState("");
  const [sttLanguage, setSttLanguage] = useState("");
  const [sttFieldErrors, setSttFieldErrors] = useState<Record<string, string>>({});
  const [sttBusy, setSttBusy] = useState(false);
  const [sttError, setSttError] = useState("");
  const [sttResult, setSttResult] = useState<MediaOperationResult | null>(null);

  const loadConfig = useCallback(async () => {
    const requestId = ++configReqRef.current;
    setConfigLoading(true);
    setConfigError("");
    try {
      if (typeof api.mediaConfig !== "function") throw new Error(tRef.current("errorOccurred"));
      const res = await api.mediaConfig();
      if (requestId !== configReqRef.current) return;
      const next = normalizeConfig(res);
      setConfig(next);
      setForms(allForms(next));
    } catch (error) {
      if (requestId !== configReqRef.current) return;
      setConfigError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === configReqRef.current) setConfigLoading(false);
    }
  }, []);

  const loadFiles = useCallback(async (silent = false) => {
    const requestId = ++filesReqRef.current;
    if (!silent) setFilesLoading(true);
    setFilesError("");
    try {
      if (typeof api.mediaFiles !== "function") throw new Error(tRef.current("errorOccurred"));
      const res = await api.mediaFiles();
      if (requestId !== filesReqRef.current) return;
      setFiles(Array.isArray(res?.files) ? res.files : []);
    } catch (error) {
      if (requestId !== filesReqRef.current) return;
      setFilesError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === filesReqRef.current) setFilesLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadConfig();
    void loadFiles();
    return () => {
      configReqRef.current += 1;
      filesReqRef.current += 1;
    };
  }, [loadConfig, loadFiles]);

  const clearFieldError = (cap: Cap, key: string) => {
    setFieldErrors((prev) => {
      if (!prev[cap][key]) return prev;
      const nextCap = { ...prev[cap] };
      delete nextCap[key];
      return { ...prev, [cap]: nextCap };
    });
  };

  const clearSaveError = (cap: Cap) => {
    setSaveErrors((prev) => (prev[cap] ? { ...prev, [cap]: "" } : prev));
  };

  const updateForm = (cap: Cap, key: keyof CapForm, value: string) => {
    setForms((prev) => ({ ...prev, [cap]: { ...prev[cap], [key]: value } }));
    clearFieldError(cap, key);
    clearSaveError(cap);
  };

  const saveCap = async (meta: CapMeta, event?: FormEvent) => {
    event?.preventDefault();
    const cap = meta.id;
    if (savingCap) return;
    const form = forms[cap];
    const errors: Record<string, string> = {};
    const baseUrl = form.base_url.trim();
    const model = form.model.trim();
    const mime = form.mime.trim().toLowerCase();
    const timeoutNum = Number(form.timeout);
    const apiKey = form.api_key.trim();
    const extra = form.extra.trim();
    if (baseUrl.length > 500 || /[\u0000-\u001f]/.test(baseUrl) || (baseUrl && !/^https?:\/\/[^\s]+$/.test(baseUrl.replace(/\/+$/, "")))) {
      errors.base_url = t("mediaBaseUrlInvalid");
    }
    if (!model || model.length > 120 || /[\u0000-\u001f]/.test(model)) errors.model = t("mediaModelRequired");
    if (mime.length > 120 || /[\u0000-\u001f]/.test(mime) || (mime && !/^[a-z0-9.+-]{1,60}\/[a-z0-9.+-]{1,60}$/.test(mime))) {
      errors.mime = t("mediaMimeInvalid");
    }
    if (!Number.isFinite(timeoutNum) || timeoutNum < 1 || timeoutNum > 600) errors.timeout = t("mediaTimeoutInvalid");
    if (apiKey.length > 500 || /[\u0000-\u001f]/.test(apiKey)) errors.api_key = t("mediaApiKeyTooLong");
    if (meta.extraKey === "size" && extra && !/^\d{2,5}x\d{2,5}$/.test(extra)) errors.extra = t("mediaSizeInvalid");
    else if (extra.length > 120 || /[\u0000-\u001f]/.test(extra)) errors.extra = t("mediaFieldTooLong");
    if (Object.keys(errors).length > 0) {
      setFieldErrors((prev) => ({ ...prev, [cap]: errors }));
      return;
    }
    setFieldErrors((prev) => ({ ...prev, [cap]: {} }));
    clearSaveError(cap);
    setSavingCap(cap);
    const capPayload: Record<string, unknown> = {
      base_url: baseUrl.replace(/\/+$/, ""),
      model,
      mime,
      timeout: timeoutNum,
    };
    if (meta.extraKey && extra) capPayload[meta.extraKey] = extra;
    else if (meta.extraKey) capPayload[meta.extraKey] = "";
    if (apiKey) capPayload.api_key = apiKey;
    try {
      if (typeof api.saveMediaConfig !== "function") throw new Error(t("errorOccurred"));
      const payload: MediaConfigPayload = { [cap]: capPayload };
      const res = await api.saveMediaConfig(payload);
      const next = normalizeConfig(res);
      setConfig(next);
      setForms((prev) => ({ ...prev, [cap]: formFromConfig(meta, next[cap]) }));
      setShowKeys((prev) => ({ ...prev, [cap]: false }));
      notify(t("mediaSavedToast"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setSaveErrors((prev) => ({ ...prev, [cap]: message }));
      notify(message, true);
    } finally {
      setSavingCap(null);
    }
  };

  const submitImage = async (event?: FormEvent) => {
    event?.preventDefault();
    if (imageBusy) return;
    const errors: Record<string, string> = {};
    const prompt = imagePrompt.trim();
    const size = imageSize.trim();
    if (!prompt) errors.prompt = t("mediaImagePromptRequired");
    else if (prompt.length > 4000) errors.prompt = t("mediaFieldTooLong");
    if (size && !/^\d{2,5}x\d{2,5}$/.test(size)) errors.size = t("mediaSizeInvalid");
    if (Object.keys(errors).length > 0) {
      setImageFieldErrors(errors);
      return;
    }
    setImageFieldErrors({});
    setImageError("");
    setImageResult(null);
    setImageBusy(true);
    try {
      if (typeof api.generateMediaImage !== "function") throw new Error(t("errorOccurred"));
      const res = await api.generateMediaImage({ prompt, ...(size ? { size } : {}) });
      if (!res || res.ok === false) throw new Error(res?.error || t("mediaOperationError"));
      setImageResult(res);
      notify(t("mediaImageSuccess"));
      void loadFiles(true);
    } catch (error) {
      setImageError((error as Error).message || t("mediaOperationError"));
    } finally {
      setImageBusy(false);
    }
  };

  const submitTts = async (event?: FormEvent) => {
    event?.preventDefault();
    if (ttsBusy) return;
    const errors: Record<string, string> = {};
    const text = ttsText.trim();
    const voice = ttsVoice.trim();
    const format = ttsFormat.trim();
    if (!text) errors.text = t("mediaTtsTextRequired");
    else if (text.length > 5000) errors.text = t("mediaFieldTooLong");
    if (voice.length > 60) errors.voice = t("mediaFieldTooLong");
    if (format.length > 12) errors.format = t("mediaFieldTooLong");
    if (Object.keys(errors).length > 0) {
      setTtsFieldErrors(errors);
      return;
    }
    setTtsFieldErrors({});
    setTtsError("");
    setTtsResult(null);
    setTtsBusy(true);
    try {
      if (typeof api.mediaTts !== "function") throw new Error(t("errorOccurred"));
      const res = await api.mediaTts({
        text,
        ...(voice ? { voice } : {}),
        ...(format ? { format } : {}),
      });
      if (!res || res.ok === false) throw new Error(res?.error || t("mediaOperationError"));
      setTtsResult(res);
      notify(t("mediaTtsSuccess"));
      void loadFiles(true);
    } catch (error) {
      setTtsError((error as Error).message || t("mediaOperationError"));
    } finally {
      setTtsBusy(false);
    }
  };

  const submitStt = async (event?: FormEvent) => {
    event?.preventDefault();
    if (sttBusy) return;
    const errors: Record<string, string> = {};
    const path = sttPath.trim();
    const language = sttLanguage.trim();
    if (!path) errors.path = t("mediaSttPathRequired");
    if (language.length > 16) errors.language = t("mediaFieldTooLong");
    if (Object.keys(errors).length > 0) {
      setSttFieldErrors(errors);
      return;
    }
    setSttFieldErrors({});
    setSttError("");
    setSttResult(null);
    setSttBusy(true);
    try {
      if (typeof api.mediaStt !== "function") throw new Error(t("errorOccurred"));
      const res = await api.mediaStt({ path, ...(language ? { language } : {}) });
      if (!res || res.ok === false) throw new Error(res?.error || t("mediaOperationError"));
      setSttResult(res);
      notify(t("mediaSttSuccess"));
    } catch (error) {
      setSttError((error as Error).message || t("mediaOperationError"));
    } finally {
      setSttBusy(false);
    }
  };

  const renderResult = (result: MediaOperationResult, title: string) => {
    const metadata = result.metadata && typeof result.metadata === "object" ? result.metadata : {};
    return (
      <div className="inline-alert ok media-result" role="status" aria-live="polite">
        <CheckCircle2 size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
        <div className="grow">
          <strong>{title}</strong>
          {result.name && <span><bdi className="mono" dir="ltr">{result.name}</bdi></span>}
          {result.relative_path && <span>{t("mediaResultPath")}: <bdi className="mono" dir="ltr">{result.relative_path}</bdi></span>}
          {result.mime && <span>{t("mediaResultMime")}: <bdi className="mono" dir="ltr">{result.mime}</bdi></span>}
          {result.bytes !== undefined && <span>{t("mediaResultBytes")}: {formatBytes(result.bytes)}</span>}
          {typeof metadata.text === "string" && metadata.text && !result.output && (
            <span dir="auto">{metadata.text}</span>
          )}
        </div>
      </div>
    );
  };

  const sttTextValue = sttResult
    ? (typeof sttResult.text === "string" && sttResult.text.trim())
      ? sttResult.text
      : typeof sttResult.output === "string" && sttResult.output.trim()
        ? sttResult.output
        : sttResult.metadata && typeof sttResult.metadata.text === "string" ? sttResult.metadata.text : ""
    : "";

  return (
    <div className="panel-scroll">
      <div className="panel-inner media-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <div className="learning-head-title">
              <IconTile icon={ImageIcon} size={18} />
              <h1 className="panel-title" style={{ margin: 0 }}>{t("media")}</h1>
            </div>
            <p className="panel-sub" style={{ marginTop: "0.35rem" }}>{t("mediaSub")}</p>
          </div>
          <div className="panel-actions">
            <button
              type="button"
              className="btn"
              onClick={() => { void loadConfig(); void loadFiles(); }}
              disabled={configLoading || filesLoading}
              aria-label={t("refresh")}
              title={t("refresh")}
            >
              {configLoading || filesLoading ? <Spinner /> : <RefreshCw size={15} aria-hidden="true" />}
              {t("refresh")}
            </button>
          </div>
        </div>

        {configLoading && !config ? (
          <div role="status" aria-live="polite">
            <p className="plugins-loading-text"><Spinner /> {t("loading")}</p>
            <SkeletonCards count={3} lines={3} />
          </div>
        ) : configError && !config ? (
          <ErrorState message={configError} onRetry={() => { void loadConfig(); }} />
        ) : config ? (
          <>
            {configError && <div style={{ marginBottom: "0.9rem" }}><ErrorState message={configError} onRetry={() => { void loadConfig(); }} /></div>}
            <div className="media-config-grid">
              {CAPS.map((meta) => {
                const cfg = config[meta.id];
                const form = forms[meta.id];
                const Icon = meta.icon;
                const errors = fieldErrors[meta.id];
                const saving = savingCap === meta.id;
                const keyInputId = `${uid}-${meta.id}-key`;
                const fieldId = (name: string) => `${uid}-${meta.id}-${name}`;
                const showKey = showKeys[meta.id];
                return (
                  <section key={meta.id} className="card media-card" aria-labelledby={`${uid}-${meta.id}-title`}>
                    <div className="media-card-head">
                      <div className="media-title-wrap">
                        <IconTile icon={Icon} size={16} />
                        <h2 id={`${uid}-${meta.id}-title`} className="media-cap-title">{t(meta.labelKey)}</h2>
                      </div>
                      <span className={`badge ${cfg.configured ? "badge-ok" : "badge-warn"}`} role="status">
                        {cfg.configured ? <CheckCircle2 size={12} aria-hidden="true" /> : <AlertTriangle size={12} aria-hidden="true" />}
                        {cfg.configured ? t("mediaConfigured") : t("mediaNotConfigured")}
                      </span>
                    </div>
                    <p className="media-key-note" role="note">
                      <ShieldCheck size={14} aria-hidden="true" /> {t("mediaApiKeySecretNote")}
                    </p>
                    <form className="media-form" noValidate onSubmit={(event) => { void saveCap(meta, event); }}>
                      <div className="field">
                        <label className="label" htmlFor={fieldId("base_url")}>{t("mediaBaseUrl")}</label>
                        <input
                          id={fieldId("base_url")}
                          className="input mono"
                          dir="ltr"
                          value={form.base_url}
                          disabled={saving}
                          placeholder="https://api.openai.com/v1"
                          aria-invalid={Boolean(errors.base_url)}
                          onChange={(event) => updateForm(meta.id, "base_url", event.target.value)}
                        />
                        {errors.base_url && <div className="field-error" role="alert">{errors.base_url}</div>}
                      </div>
                      <div className="media-form-row">
                        <div className="field">
                          <label className="label" htmlFor={fieldId("model")}>{t("mediaModel")}</label>
                          <input
                            id={fieldId("model")}
                            className="input mono"
                            dir="ltr"
                            value={form.model}
                            disabled={saving}
                            aria-invalid={Boolean(errors.model)}
                            onChange={(event) => updateForm(meta.id, "model", event.target.value)}
                          />
                          {errors.model && <div className="field-error" role="alert">{errors.model}</div>}
                        </div>
                        <div className="field">
                          <label className="label" htmlFor={fieldId("timeout")}>{t("mediaTimeout")}</label>
                          <input
                            id={fieldId("timeout")}
                            className="input mono"
                            dir="ltr"
                            type="number"
                            min={1}
                            max={600}
                            step={1}
                            value={form.timeout}
                            disabled={saving}
                            aria-invalid={Boolean(errors.timeout)}
                            onChange={(event) => updateForm(meta.id, "timeout", event.target.value)}
                          />
                          {errors.timeout && <div className="field-error" role="alert">{errors.timeout}</div>}
                        </div>
                      </div>
                      <div className="media-form-row">
                        <div className="field">
                          <label className="label" htmlFor={fieldId("mime")}>{t("mediaMime")}</label>
                          <input
                            id={fieldId("mime")}
                            className="input mono"
                            dir="ltr"
                            value={form.mime}
                            disabled={saving}
                            aria-invalid={Boolean(errors.mime)}
                            onChange={(event) => updateForm(meta.id, "mime", event.target.value)}
                          />
                          {errors.mime && <div className="field-error" role="alert">{errors.mime}</div>}
                        </div>
                        {meta.extraKey && meta.extraLabelKey && (
                          <div className="field">
                            <label className="label" htmlFor={fieldId("extra")}>{t(meta.extraLabelKey)}</label>
                            <input
                              id={fieldId("extra")}
                              className="input mono"
                              dir="ltr"
                              value={form.extra}
                              disabled={saving}
                              placeholder={meta.extraPlaceholder}
                              aria-invalid={Boolean(errors.extra)}
                              onChange={(event) => updateForm(meta.id, "extra", event.target.value)}
                            />
                            {errors.extra && <div className="field-error" role="alert">{errors.extra}</div>}
                          </div>
                        )}
                      </div>
                      <div className="field">
                        <div className="ch-secret-edit-head">
                          <label className="label" htmlFor={keyInputId}>{t("mediaApiKey")}</label>
                          <span className={`badge ${cfg.api_key_set ? "badge-ok" : ""}`.trim()}>
                            {cfg.api_key_set
                              ? <>{t("mediaKeySet")} <bdi className="mono" dir="ltr">{maskLast4(cfg.api_key_last4)}</bdi></>
                              : t("mediaKeyNotSet")}
                          </span>
                        </div>
                        <div className="provider-key-input-row">
                          <input
                            id={keyInputId}
                            className="input mono"
                            dir="ltr"
                            type={showKey ? "text" : "password"}
                            autoComplete="off"
                            spellCheck={false}
                            value={form.api_key}
                            disabled={saving}
                            placeholder={cfg.api_key_set ? t("mediaApiKeyKeep") : t("mediaApiKey")}
                            aria-invalid={Boolean(errors.api_key)}
                            onChange={(event) => updateForm(meta.id, "api_key", event.target.value)}
                          />
                          <button
                            type="button"
                            className="btn btn-sm btn-icon"
                            onClick={() => setShowKeys((prev) => ({ ...prev, [meta.id]: !prev[meta.id] }))}
                            disabled={saving}
                            aria-label={showKey ? t("providerKeyHide") : t("providerKeyShow")}
                            title={showKey ? t("providerKeyHide") : t("providerKeyShow")}
                            aria-pressed={showKey}
                          >
                            {showKey ? <EyeOff size={15} aria-hidden="true" /> : <Eye size={15} aria-hidden="true" />}
                          </button>
                        </div>
                        {errors.api_key ? (
                          <div className="field-error" role="alert">{errors.api_key}</div>
                        ) : (
                          <div className="field-hint">{t("mediaApiKeyKeep")}</div>
                        )}
                      </div>
                      {saveErrors[meta.id] && (
                        <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
                          <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                          <div className="grow">
                            <strong>{t("mediaSaveErrorTitle")}</strong>
                            <span dir="auto" style={{ overflowWrap: "anywhere" }}>{saveErrors[meta.id]}</span>
                          </div>
                        </div>
                      )}
                      <div className="media-form-actions">
                        <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>
                          {saving ? <Spinner /> : <Save size={14} aria-hidden="true" />}
                          {saving ? t("mediaSaving") : t("mediaSave")}
                        </button>
                      </div>
                    </form>
                  </section>
                );
              })}
            </div>

            <section className="media-section" aria-labelledby={`${uid}-media-tools-title`}>
              <h2 id={`${uid}-media-tools-title`} className="access-section-title">
                <AudioLines size={18} aria-hidden="true" /> {t("mediaToolsTitle")}
              </h2>
              <p className="settings-field-hint" role="note">
                <Info size={15} aria-hidden="true" /> {t("mediaUnconfiguredHint")}
              </p>
              <div className="media-tools-grid">
                <section className="card media-tool-card" aria-labelledby={`${uid}-image-tool-title`}>
                  <h3 id={`${uid}-image-tool-title`} className="media-tool-title">
                    <FileImage size={17} aria-hidden="true" /> {t("mediaImageTitle")}
                  </h3>
                  <form className="media-form" noValidate onSubmit={(event) => { void submitImage(event); }}>
                    <div className="field">
                      <label className="label" htmlFor={`${uid}-img-prompt`}>{t("mediaImagePrompt")}</label>
                      <textarea
                        id={`${uid}-img-prompt`}
                        className="textarea"
                        style={{ minHeight: 68 }}
                        dir="auto"
                        value={imagePrompt}
                        maxLength={4000}
                        disabled={imageBusy}
                        placeholder={t("mediaImagePromptPlaceholder")}
                        aria-invalid={Boolean(imageFieldErrors.prompt)}
                        onChange={(event) => { setImagePrompt(event.target.value); if (imageFieldErrors.prompt) setImageFieldErrors((p) => { const n = { ...p }; delete n.prompt; return n; }); }}
                      />
                      {imageFieldErrors.prompt && <div className="field-error" role="alert">{imageFieldErrors.prompt}</div>}
                    </div>
                    <div className="field">
                      <label className="label" htmlFor={`${uid}-img-size`}>{t("mediaImageSize")}</label>
                      <input
                        id={`${uid}-img-size`}
                        className="input mono"
                        dir="ltr"
                        value={imageSize}
                        disabled={imageBusy}
                        placeholder="1024x1024"
                        aria-invalid={Boolean(imageFieldErrors.size)}
                        onChange={(event) => { setImageSize(event.target.value); if (imageFieldErrors.size) setImageFieldErrors((p) => { const n = { ...p }; delete n.size; return n; }); }}
                      />
                      {imageFieldErrors.size && <div className="field-error" role="alert">{imageFieldErrors.size}</div>}
                    </div>
                    {imageError && (
                      <div className="inline-alert error" role="alert">
                        <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                        <div className="grow">
                          <strong>{t("mediaOperationError")}</strong>
                          <span dir="auto" style={{ overflowWrap: "anywhere" }}>{imageError}</span>
                        </div>
                      </div>
                    )}
                    {imageResult && renderResult(imageResult, t("mediaImageSuccess"))}
                    <div className="media-form-actions">
                      <button type="submit" className="btn btn-primary btn-sm" disabled={imageBusy}>
                        {imageBusy ? <Spinner /> : <Sparkles size={14} aria-hidden="true" />}
                        {imageBusy ? t("mediaGeneratingImage") : t("mediaGenerateImage")}
                      </button>
                    </div>
                  </form>
                </section>

                <section className="card media-tool-card" aria-labelledby={`${uid}-tts-tool-title`}>
                  <h3 id={`${uid}-tts-tool-title`} className="media-tool-title">
                    <Volume2 size={17} aria-hidden="true" /> {t("mediaTtsTitle")}
                  </h3>
                  <form className="media-form" noValidate onSubmit={(event) => { void submitTts(event); }}>
                    <div className="field">
                      <label className="label" htmlFor={`${uid}-tts-text`}>{t("mediaTtsText")}</label>
                      <textarea
                        id={`${uid}-tts-text`}
                        className="textarea"
                        style={{ minHeight: 68 }}
                        dir="auto"
                        value={ttsText}
                        maxLength={5000}
                        disabled={ttsBusy}
                        placeholder={t("mediaTtsTextPlaceholder")}
                        aria-invalid={Boolean(ttsFieldErrors.text)}
                        onChange={(event) => { setTtsText(event.target.value); if (ttsFieldErrors.text) setTtsFieldErrors((p) => { const n = { ...p }; delete n.text; return n; }); }}
                      />
                      {ttsFieldErrors.text && <div className="field-error" role="alert">{ttsFieldErrors.text}</div>}
                    </div>
                    <div className="media-form-row">
                      <div className="field">
                        <label className="label" htmlFor={`${uid}-tts-voice`}>{t("mediaTtsVoice")}</label>
                        <input
                          id={`${uid}-tts-voice`}
                          className="input"
                          dir="ltr"
                          value={ttsVoice}
                          disabled={ttsBusy}
                          placeholder="alloy"
                          aria-invalid={Boolean(ttsFieldErrors.voice)}
                          onChange={(event) => setTtsVoice(event.target.value)}
                        />
                        {ttsFieldErrors.voice && <div className="field-error" role="alert">{ttsFieldErrors.voice}</div>}
                      </div>
                      <div className="field">
                        <label className="label" htmlFor={`${uid}-tts-format`}>{t("mediaTtsFormat")}</label>
                        <input
                          id={`${uid}-tts-format`}
                          className="input mono"
                          dir="ltr"
                          value={ttsFormat}
                          disabled={ttsBusy}
                          placeholder={t("mediaTtsFormatPlaceholder")}
                          aria-invalid={Boolean(ttsFieldErrors.format)}
                          onChange={(event) => setTtsFormat(event.target.value)}
                        />
                        {ttsFieldErrors.format && <div className="field-error" role="alert">{ttsFieldErrors.format}</div>}
                      </div>
                    </div>
                    {ttsError && (
                      <div className="inline-alert error" role="alert">
                        <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                        <div className="grow">
                          <strong>{t("mediaOperationError")}</strong>
                          <span dir="auto" style={{ overflowWrap: "anywhere" }}>{ttsError}</span>
                        </div>
                      </div>
                    )}
                    {ttsResult && renderResult(ttsResult, t("mediaTtsSuccess"))}
                    <div className="media-form-actions">
                      <button type="submit" className="btn btn-primary btn-sm" disabled={ttsBusy}>
                        {ttsBusy ? <Spinner /> : <Volume2 size={14} aria-hidden="true" />}
                        {ttsBusy ? t("mediaGeneratingTts") : t("mediaGenerateTts")}
                      </button>
                    </div>
                  </form>
                </section>

                <section className="card media-tool-card" aria-labelledby={`${uid}-stt-tool-title`}>
                  <h3 id={`${uid}-stt-tool-title`} className="media-tool-title">
                    <Mic size={17} aria-hidden="true" /> {t("mediaSttTitle")}
                  </h3>
                  <form className="media-form" noValidate onSubmit={(event) => { void submitStt(event); }}>
                    <div className="field">
                      <label className="label" htmlFor={`${uid}-stt-path`}>{t("mediaSttPath")}</label>
                      <input
                        id={`${uid}-stt-path`}
                        className="input mono"
                        dir="ltr"
                        value={sttPath}
                        disabled={sttBusy}
                        placeholder={t("mediaSttPathPlaceholder")}
                        aria-invalid={Boolean(sttFieldErrors.path)}
                        onChange={(event) => { setSttPath(event.target.value); if (sttFieldErrors.path) setSttFieldErrors((p) => { const n = { ...p }; delete n.path; return n; }); }}
                      />
                      {sttFieldErrors.path && <div className="field-error" role="alert">{sttFieldErrors.path}</div>}
                    </div>
                    <div className="field">
                      <label className="label" htmlFor={`${uid}-stt-lang`}>{t("mediaSttLanguage")}</label>
                      <input
                        id={`${uid}-stt-lang`}
                        className="input mono"
                        dir="ltr"
                        value={sttLanguage}
                        disabled={sttBusy}
                        placeholder="ar"
                        aria-invalid={Boolean(sttFieldErrors.language)}
                        onChange={(event) => setSttLanguage(event.target.value)}
                      />
                      {sttFieldErrors.language && <div className="field-error" role="alert">{sttFieldErrors.language}</div>}
                    </div>
                    {sttError && (
                      <div className="inline-alert error" role="alert">
                        <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                        <div className="grow">
                          <strong>{t("mediaOperationError")}</strong>
                          <span dir="auto" style={{ overflowWrap: "anywhere" }}>{sttError}</span>
                        </div>
                      </div>
                    )}
                    {sttResult && (
                      <div className="inline-alert ok media-result" role="status" aria-live="polite">
                        <CheckCircle2 size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                        <div className="grow">
                          <strong>{t("mediaSttSuccess")}</strong>
                          <span dir="auto">{sttTextValue || t("mediaNoSpeechText")}</span>
                        </div>
                      </div>
                    )}
                    <div className="media-form-actions">
                      <button type="submit" className="btn btn-primary btn-sm" disabled={sttBusy}>
                        {sttBusy ? <Spinner /> : <Mic size={14} aria-hidden="true" />}
                        {sttBusy ? t("mediaTranscribing") : t("mediaTranscribe")}
                      </button>
                    </div>
                  </form>
                </section>
              </div>
            </section>

            <section className="media-section" aria-labelledby={`${uid}-media-files-title`}>
              <div className="access-section-head">
                <h2 id={`${uid}-media-files-title`} className="access-section-title">
                  <FolderOpen size={18} aria-hidden="true" /> {t("mediaFilesTitle")}
                  <span className="badge">{files.length}</span>
                </h2>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => { void loadFiles(); }}
                  disabled={filesLoading}
                  aria-label={t("refresh")}
                  title={t("refresh")}
                >
                  {filesLoading ? <Spinner /> : <RefreshCw size={14} aria-hidden="true" />} {t("refresh")}
                </button>
              </div>
              {filesLoading && files.length === 0 ? (
                <SkeletonCards count={2} lines={2} />
              ) : filesError && files.length === 0 ? (
                <ErrorState message={filesError} onRetry={() => { void loadFiles(); }} />
              ) : (
                <>
                  {filesError && <div style={{ marginBottom: "0.75rem" }}><ErrorState message={filesError} onRetry={() => { void loadFiles(); }} /></div>}
                  {files.length === 0 ? (
                    <div className="empty-state">
                      <FolderOpen size={26} aria-hidden="true" />
                      <strong>{t("mediaFilesEmpty")}</strong>
                    </div>
                  ) : (
                    <div className="media-files-list">
                      {files.map((file) => (
                        <article key={file.relative_path || file.name} className="card media-file-card">
                          <div className="media-file-head">
                            <strong className="mono" dir="ltr">{file.name}</strong>
                            <span className="badge mono" dir="ltr">{file.mime || "—"}</span>
                            <span className="badge mono" dir="ltr">{formatBytes(file.size)}</span>
                          </div>
                          <div className="media-file-meta">
                            <span><bdi className="mono" dir="ltr">{file.relative_path}</bdi></span>
                            <span><RefreshCw size={12} aria-hidden="true" /> {t("mediaFileModified")}: {formatTime(file.modified_at, lang)}</span>
                          </div>
                        </article>
                      ))}
                    </div>
                  )}
                </>
              )}
            </section>
          </>
        ) : null}
      </div>
    </div>
  );
}
