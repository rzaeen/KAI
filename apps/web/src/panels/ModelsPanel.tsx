import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Cpu, ExternalLink, Eye, EyeOff, Globe, KeyRound, Pencil, Plus, RefreshCw, Trash2, Wifi } from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { ModelsResponse, ProviderCatalogEntry, ProviderInfo } from "../types";
import { ErrorState, Modal, SkeletonCards, Spinner } from "../components/ui";

type Notify = (msg: string, isError?: boolean) => void;

interface ProviderForm {
  id: string; kind: string; label: string; base_url: string; api_key: string; models: string;
}

const EMPTY_FORM: ProviderForm = { id: "", kind: "custom", label: "", base_url: "", api_key: "", models: "" };

export default function ModelsPanel({ notify, onChanged }: { notify: Notify; onChanged: () => void }) {
  const { t } = useI18n();
  const [data, setData] = useState<ModelsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [tests, setTests] = useState<Record<string, { ok: boolean; message: string; testing?: boolean }>>({});
  const [form, setForm] = useState<ProviderForm | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const [activeBusy, setActiveBusy] = useState<string | null>(null);
  const [catalog, setCatalog] = useState<ProviderCatalogEntry[]>([]);
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [catalogError, setCatalogError] = useState("");
  const catalogReqRef = useRef(0);
  const hasCatalogApi = typeof api.providerCatalog === "function";

  const loadCatalog = useCallback(async () => {
    if (typeof api.providerCatalog !== "function") return;
    const requestId = ++catalogReqRef.current;
    setCatalogLoading(true);
    setCatalogError("");
    try {
      const res = await api.providerCatalog();
      if (requestId !== catalogReqRef.current) return;
      setCatalog(Array.isArray(res?.providers) ? res.providers : []);
    } catch (e) {
      if (requestId !== catalogReqRef.current) return;
      setCatalogError((e as Error).message || t("errorOccurred"));
    } finally {
      if (requestId === catalogReqRef.current) setCatalogLoading(false);
    }
  }, [t]);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      setData(await api.models());
      setLoadError("");
    } catch (e) {
      const msg = (e as Error).message;
      if (!silent) setLoadError(msg);
      else notify(msg, true);
    } finally {
      if (!silent) setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    void load();
    void loadCatalog();
    return () => { catalogReqRef.current += 1; };
  }, [load, loadCatalog]);

  const useModel = async (provider: string, model: string) => {
    const key = `${provider}:${model}`;
    if (activeBusy) return;
    setActiveBusy(key);
    try { await api.setActiveModel(provider, model); notify(t("activeModelSet")); await load(true); onChanged(); }
    catch (e) { notify((e as Error).message, true); }
    finally { setActiveBusy(null); }
  };

  const test = async (id: string) => {
    setTests((prev) => ({ ...prev, [id]: { ok: false, message: "", testing: true } }));
    try {
      const res = await api.testProvider(id);
      setTests((prev) => ({ ...prev, [id]: { ok: res.ok, message: res.latency_ms != null ? `${res.message} (${res.latency_ms} ms)` : res.message } }));
    } catch (e) {
      setTests((prev) => ({ ...prev, [id]: { ok: false, message: (e as Error).message } }));
    }
  };

  const openNew = () => { setForm({ ...EMPTY_FORM }); setEditingId(null); setShowKey(false); };
  const openEdit = (p: ProviderInfo) => {
    setForm({ id: p.id, kind: p.kind, label: p.label, base_url: p.base_url, api_key: "", models: p.models.join(", ") });
    setEditingId(p.id);
    setShowKey(false);
  };

  const openPreset = (preset: ProviderCatalogEntry) => {
    const existing = data?.providers.find((p) => p.id === preset.id);
    if (existing) {
      openEdit(existing);
      return;
    }
    setForm({
      id: preset.id,
      kind: preset.kind || "custom",
      label: preset.label || preset.id,
      base_url: preset.base_url || "",
      api_key: "",
      models: (preset.default_models || []).join(", "),
    });
    setEditingId(null);
    setShowKey(false);
  };

  const applyCatalogPreset = (presetId: string) => {
    if (!presetId) return;
    const preset = catalog.find((item) => item.id === presetId);
    if (!preset || !form) return;
    setForm({
      ...form,
      id: preset.id,
      kind: preset.kind || "custom",
      label: preset.label || preset.id,
      base_url: preset.base_url || "",
      models: form.models || (preset.default_models || []).join(", "),
    });
  };

  const save = async () => {
    if (!form || !form.id.trim() || !form.base_url.trim() || saving) return;
    setSaving(true);
    try {
      await api.saveProvider({
        id: form.id.trim().toLowerCase(), kind: form.kind, label: form.label.trim() || form.id.trim(),
        base_url: form.base_url.trim(), ...(form.api_key.trim() ? { api_key: form.api_key.trim() } : {}),
        models: form.models.split(",").map((x) => x.trim()).filter(Boolean),
      });
      notify(t("providerSaved"));
      setForm(null); setEditingId(null);
      await load(true);
      void loadCatalog();
      onChanged();
    } catch (e) { notify((e as Error).message, true); } finally { setSaving(false); }
  };

  const removeProvider = async (id: string) => {
    if (!window.confirm(t("deleteProviderConfirm"))) return;
    try {
      await api.deleteProvider(id);
      await load(true);
      void loadCatalog();
      onChanged();
    } catch (e) { notify((e as Error).message, true); }
  };

  const active = data?.active;
  const activeKey = active ? `${active.provider}:${active.model}` : "";
  const kindLabel = (k: string) => k === "ollama" ? t("providerOllama") : k === "openai" ? t("providerOpenai") : k === "openrouter" ? t("providerOpenrouter") : k === "anthropic" ? t("providerAnthropic") : t("providerCustom");
  const errorsByProvider = new Map((data?.errors || []).map((e) => [e.provider, e.error]));
  const allModels = data?.models || [];
  const grouped = allModels.reduce<Record<string, typeof allModels>>((acc, m) => {
    (acc[m.provider] ||= []).push(m);
    return acc;
  }, {});

  return (
    <div className="panel-scroll">
      <div className="panel-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <h1 className="panel-title">{t("models")}</h1>
            <p className="panel-sub">{active?.model ? <>{t("active")}: <bdi dir="ltr" className="mono">{active.provider}:{active.model}</bdi></> : t("noModels")}</p>
          </div>
          <div className="panel-actions">
            <button type="button" className="btn" disabled={loading} onClick={() => load()}>
              <RefreshCw size={15} className={loading ? "spin" : ""} aria-hidden="true" /> {t("refreshModels")}
            </button>
            <button type="button" className="btn btn-primary" onClick={openNew}><Plus size={16} aria-hidden="true" /> {t("addProvider")}</button>
          </div>
        </div>

        {loading && !data ? (
          <SkeletonCards count={3} lines={2} />
        ) : loadError && !data ? (
          <ErrorState message={loadError} onRetry={() => load()} />
        ) : (
          <>
            {allModels.length === 0 && (
              <div className="empty-state" style={{ marginBottom: "1.2rem" }}>
                <Cpu size={28} aria-hidden="true" />
                <strong>{t("noModels")}</strong>
                <div style={{ fontSize: "0.8rem" }}>{t("noModelsHint")}</div>
              </div>
            )}

            {Object.entries(grouped).map(([provider, models]) => (
              <div key={provider} style={{ marginBottom: "1.4rem" }}>
                <h2 style={{ fontSize: "0.92rem", fontWeight: 700, color: "var(--text-muted)", margin: "0 0 0.5rem", display: "flex", alignItems: "center", gap: "0.4rem" }}>
                  {provider === "ollama" ? <Cpu size={15} aria-hidden="true" /> : <Globe size={15} aria-hidden="true" />} {provider}
                </h2>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(250px, 1fr))", gap: "0.55rem" }}>
                  {models.map((m) => {
                    const key = `${m.provider}:${m.id}`;
                    const isActive = key === activeKey;
                    const isBusy = activeBusy === key;
                    return (
                      <button
                        key={key}
                        type="button"
                        onClick={() => useModel(m.provider, m.id)}
                        disabled={Boolean(activeBusy)}
                        className="card card-interactive"
                        aria-pressed={isActive}
                        style={{
                          textAlign: "start", padding: "0.7rem 0.85rem", display: "flex", alignItems: "center", gap: "0.55rem",
                          borderColor: isActive ? "var(--accent)" : undefined, background: isActive ? "var(--accent-soft)" : undefined,
                          cursor: "pointer", color: "var(--text)", width: "100%",
                        }}
                        title={`${m.id} · ${t("selectModel")}`}
                      >
                        <div style={{ flex: 1, minWidth: 0 }}>
                          <div className="mono" style={{ fontSize: "0.82rem", fontWeight: 600, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{m.id}</div>
                          <div style={{ display: "flex", gap: "0.3rem", marginTop: "0.25rem", flexWrap: "wrap" }}>
                            <span className={`badge ${m.local ? "badge-ok" : "badge-accent"}`}>{m.local ? t("localModel") : t("cloudModel")}</span>
                            {m.size && <span className="badge mono">{m.size}</span>}
                          </div>
                        </div>
                        {isBusy ? <Spinner /> : isActive && <Check size={17} color="var(--accent)" aria-hidden="true" />}
                        {isActive && <span className="sr-only">{t("active")}</span>}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}

            <h2 className="section-title" style={{ marginTop: "1.5rem" }}>{t("provider")}</h2>
            {(data?.providers || []).length === 0 ? (
              <div className="empty-state" style={{ marginBottom: "1rem" }}>{t("noProviders")}</div>
            ) : (
              <div style={{ display: "grid", gap: "0.7rem" }}>
                {(data?.providers || []).map((p) => (
                  <div key={p.id} className="card" style={{ display: "flex", flexDirection: "column", gap: "0.45rem" }}>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                      <strong>{p.label}</strong>
                      <span className="badge">{kindLabel(p.kind)}</span>
                      {p.has_key ? <span className="badge badge-ok"><KeyRound size={11} aria-hidden="true" /> {p.key_hint}</span> : p.requires_key ? <span className="badge badge-warn"><KeyRound size={11} aria-hidden="true" /> {t("apiKey")}</span> : <span className="badge badge-ok">{t("localModel")}</span>}
                      <div style={{ flex: 1 }} />
                      <button type="button" className="btn btn-sm" onClick={() => test(p.id)} disabled={tests[p.id]?.testing}>
                        {tests[p.id]?.testing ? <Spinner /> : <Wifi size={13} aria-hidden="true" />}
                        {tests[p.id]?.testing ? t("testing") : t("testConnection")}
                      </button>
                      <button type="button" className="btn btn-sm btn-icon" onClick={() => openEdit(p)} aria-label={`${t("edit")}: ${p.label}`} title={t("edit")}>
                        <Pencil size={13} aria-hidden="true" />
                      </button>
                      {!["ollama", "openai", "openrouter", "anthropic"].includes(p.id) && (
                        <button type="button" className="btn btn-sm btn-danger btn-icon" onClick={() => removeProvider(p.id)} aria-label={`${t("delete")}: ${p.label}`} title={t("delete")}>
                          <Trash2 size={13} aria-hidden="true" />
                        </button>
                      )}
                    </div>
                    <div className="mono" style={{ fontSize: "0.76rem", color: "var(--text-faint)" }}>{p.base_url || "—"}</div>
                    {tests[p.id] && !tests[p.id].testing && (
                      <div role="status" aria-live="polite" style={{ fontSize: "0.8rem", color: tests[p.id].ok ? "var(--ok)" : "var(--danger)" }}>
                        {tests[p.id].ok ? `${t("providerTestOk")}: ` : `${t("providerTestFail")}: `}{tests[p.id].message}
                      </div>
                    )}
                    {errorsByProvider.get(p.id) && <div className="inline-alert warn" role="status" style={{ padding: "0.45rem 0.65rem", fontSize: "0.8rem" }}>{errorsByProvider.get(p.id)}</div>}
                  </div>
                ))}
              </div>
            )}
            {hasCatalogApi && (
              <section className="provider-catalog-section" aria-labelledby="provider-catalog-title">
                <div className="provider-catalog-head">
                  <div>
                    <h2 id="provider-catalog-title" className="section-title" style={{ margin: 0 }}>{t("providerCatalogTitle")}</h2>
                    <p className="settings-field-hint">{t("providerCatalogHint")}</p>
                  </div>
                  <button type="button" className="btn btn-sm" onClick={() => { void loadCatalog(); }} disabled={catalogLoading} aria-label={t("refresh")} title={t("refresh")}>
                    {catalogLoading ? <Spinner /> : <RefreshCw size={13} aria-hidden="true" />} {t("refresh")}
                  </button>
                </div>
                {catalogLoading && catalog.length === 0 ? (
                  <div className="plugins-loading-text" role="status"><Spinner /> {t("providerCatalogLoading")}</div>
                ) : catalogError && catalog.length === 0 ? (
                  <ErrorState message={catalogError} onRetry={() => { void loadCatalog(); }} />
                ) : catalog.length === 0 ? (
                  <div className="empty-state">{t("providerCatalogEmpty")}</div>
                ) : (
                  <>
                    {catalogError && <div style={{ marginBottom: "0.7rem" }}><ErrorState message={catalogError} onRetry={() => { void loadCatalog(); }} /></div>}
                    <div className="provider-catalog-grid">
                      {catalog.map((preset) => {
                        const exists = (data?.providers || []).some((p) => p.id === preset.id);
                        return (
                          <article key={preset.id} className="card provider-catalog-card" aria-labelledby={`catalog-${preset.id}-title`}>
                            <div className="provider-catalog-card-head">
                              <h3 id={`catalog-${preset.id}-title`} className="provider-catalog-name">{preset.label}</h3>
                              <span className="badge mono" dir="ltr">{preset.id}</span>
                              {preset.configured ? (
                                <span className="badge badge-ok"><Check size={11} aria-hidden="true" /> {t("providerCatalogConfigured")}</span>
                              ) : preset.requires_key ? (
                                <span className="badge badge-warn" title={t("apiKey")}><KeyRound size={11} aria-hidden="true" /> {t("providerCatalogNeedsKey")}</span>
                              ) : (
                                <span className="badge badge-ok">{t("providerCatalogLocal")}</span>
                              )}
                            </div>
                            <div className="provider-catalog-url mono" dir="ltr">
                              {preset.base_url || t("providerCatalogBaseUrlMissing")}
                            </div>
                            {preset.notes && <p className="provider-catalog-notes" dir="auto">{preset.notes}</p>}
                            <div className="provider-catalog-actions">
                              {preset.docs_url && (
                                <a className="btn btn-sm btn-ghost" href={preset.docs_url} target="_blank" rel="noopener noreferrer">
                                  <ExternalLink size={13} aria-hidden="true" /> {t("providerCatalogDocs")}
                                </a>
                              )}
                              <div style={{ flex: 1 }} />
                              <button
                                type="button"
                                className="btn btn-sm"
                                onClick={() => openPreset(preset)}
                                disabled={!preset.configurable}
                                aria-label={`${t("providerCatalogConfigure")}: ${preset.label}`}
                              >
                                {exists ? <Pencil size={13} aria-hidden="true" /> : <Plus size={13} aria-hidden="true" />}
                                {exists ? t("edit") : t("providerCatalogConfigure")}
                              </button>
                            </div>
                          </article>
                        );
                      })}
                    </div>
                  </>
                )}
              </section>
            )}
            <p style={{ fontSize: "0.78rem", color: "var(--text-faint)", marginTop: "0.9rem" }}>{t("storeKeyNote")}</p>
          </>
        )}
      </div>

      <Modal
        open={form !== null}
        title={editingId ? `${t("edit")}: ${editingId}` : t("addProvider")}
        onClose={() => { if (!saving) { setForm(null); setEditingId(null); } }}
        maxWidth={560}
      >
        {form && (
          <div style={{ display: "grid", gap: "0.75rem" }}>
            {!editingId && catalog.length > 0 && (
              <div className="field">
                <label className="label" htmlFor="pv-catalog">{t("providerCatalogSelectLabel")}</label>
                <select
                  id="pv-catalog"
                  className="select"
                  value=""
                  onChange={(e) => applyCatalogPreset(e.target.value)}
                >
                  <option value="">{t("providerCatalogSelectPlaceholder")}</option>
                  {catalog.map((preset) => (
                    <option key={preset.id} value={preset.id}>{preset.label}</option>
                  ))}
                </select>
              </div>
            )}
            <div className="field-row-2" style={{ gap: "0.7rem" }}>
              <div className="field">
                <label className="label" htmlFor="pv-id">{t("providerId")}</label>
                <input id="pv-id" className="input mono" dir="ltr" disabled={editingId !== null} value={form.id} onChange={(e) => setForm({ ...form, id: e.target.value.toLowerCase().replace(/\s+/g, "-") })} />
              </div>
              <div className="field">
                <label className="label" htmlFor="pv-kind">{t("providerKind")}</label>
                <select id="pv-kind" className="select" value={form.kind} onChange={(e) => {
                  const kinds: Record<string, string> = { openai: "https://api.openai.com/v1", openrouter: "https://openrouter.ai/api/v1", anthropic: "https://api.anthropic.com", ollama: "http://127.0.0.1:11434", custom: "" };
                  setForm({ ...form, kind: e.target.value, base_url: form.base_url || kinds[e.target.value] || "" });
                }}>
                  <option value="custom">{t("providerCustom")}</option>
                  <option value="openai">{t("providerOpenai")}</option>
                  <option value="openrouter">{t("providerOpenrouter")}</option>
                  <option value="anthropic">{t("providerAnthropic")}</option>
                  <option value="ollama">{t("providerOllama")}</option>
                </select>
              </div>
            </div>
            <div className="field">
              <label className="label" htmlFor="pv-label">{t("providerLabel")}</label>
              <input id="pv-label" className="input" value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} />
            </div>
            <div className="field">
              <label className="label" htmlFor="pv-url">{t("baseUrl")} <span style={{ color: "var(--danger)" }}>*</span></label>
              <input id="pv-url" className="input mono" dir="ltr" placeholder="https://api.example.com/v1" required aria-required="true" value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} />
            </div>
            <div className="field">
              <label className="label" htmlFor="pv-key">{t("apiKey")}</label>
              <div className="input-wrap">
                <input
                  id="pv-key"
                  className="input mono"
                  dir="ltr"
                  type={showKey ? "text" : "password"}
                  autoComplete="off"
                  placeholder={editingId ? t("apiKeyHint") : "sk-…"}
                  value={form.api_key}
                  onChange={(e) => setForm({ ...form, api_key: e.target.value })}
                />
                <button
                  type="button"
                  className="btn btn-ghost btn-icon btn-sm input-affix"
                  onClick={() => setShowKey((v) => !v)}
                  aria-label={showKey ? t("hideKey") : t("showKey")}
                  title={showKey ? t("hideKey") : t("showKey")}
                  aria-pressed={showKey}
                >
                  {showKey ? <EyeOff size={15} aria-hidden="true" /> : <Eye size={15} aria-hidden="true" />}
                </button>
              </div>
              {editingId && <div className="field-hint">{t("apiKeyHint")}</div>}
            </div>
            <div className="field">
              <label className="label" htmlFor="pv-models">{t("modelsList")}</label>
              <input id="pv-models" className="input mono" dir="ltr" placeholder="gpt-4o-mini, llama3.1" value={form.models} onChange={(e) => setForm({ ...form, models: e.target.value })} />
            </div>
            <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
              <button type="button" className="btn btn-primary" disabled={saving || !form.id.trim() || !form.base_url.trim()} onClick={save}>
                {saving ? <Spinner /> : null} {saving ? t("saving") : t("save")}
              </button>
              <button type="button" className="btn" onClick={() => { setForm(null); setEditingId(null); }} disabled={saving}>{t("cancel")}</button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
