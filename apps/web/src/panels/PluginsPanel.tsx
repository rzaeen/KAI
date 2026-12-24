import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  AlertTriangle, CheckCircle2, FolderInput, Plus, PowerOff, Puzzle, RefreshCw, Trash2,
} from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { PluginInfo, PluginMutationResponse } from "../types";
import { ErrorState, Modal, SkeletonCards, Spinner } from "../components/ui";
import IconTile from "../components/IconTile";

type Notify = (msg: string, isError?: boolean) => void;

function normalizePlugin(raw: unknown): PluginInfo | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = typeof item.id === "string" ? item.id.trim() : "";
  if (!id) return null;
  const errors = Array.isArray(item.errors)
    ? item.errors.filter((error): error is string => typeof error === "string" && error.trim().length > 0)
    : undefined;
  const lastError = typeof item.last_error === "string" && item.last_error
    ? item.last_error
    : errors && errors.length > 0 ? errors.join("; ") : null;
  return {
    id,
    name: typeof item.name === "string" && item.name.trim() ? item.name : id,
    version: typeof item.version === "string" ? item.version : item.version !== undefined && item.version !== null ? String(item.version) : "",
    description: typeof item.description === "string" ? item.description : "",
    enabled: Boolean(item.enabled),
    last_error: lastError,
    valid: typeof item.valid === "boolean" ? item.valid : undefined,
    errors,
  };
}

function mergePluginResponse(
  response: PluginMutationResponse | PluginInfo | undefined,
  current: PluginInfo,
  nextEnabled: boolean,
): PluginInfo {
  if (response && typeof response === "object") {
    const raw = response as Record<string, unknown>;
    let candidate: unknown = raw.plugin;
    if (!candidate && Array.isArray(raw.plugins)) {
      candidate = raw.plugins.find((item) => item && typeof item === "object" && (item as { id?: unknown }).id === current.id);
    }
    if (!candidate && ("id" in raw || "enabled" in raw || "name" in raw || "last_error" in raw)) {
      candidate = raw;
    }
    const normalized = candidate && typeof candidate === "object"
      ? normalizePlugin({
        ...current,
        ...(candidate as Record<string, unknown>),
        id: current.id,
      })
      : null;
    if (normalized) {
      return {
        ...normalized,
        enabled: typeof raw.enabled === "boolean" && !raw.plugin && !raw.plugins ? raw.enabled : normalized.enabled,
      };
    }
    if (typeof raw.enabled === "boolean") return { ...current, enabled: raw.enabled };
  }
  return { ...current, enabled: nextEnabled };
}

export default function PluginsPanel({ notify }: { notify?: Notify }) {
  const { t } = useI18n();
  const uid = useId();
  const [plugins, setPlugins] = useState<PluginInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionErrors, setActionErrors] = useState<Record<string, string>>({});
  const [installOpen, setInstallOpen] = useState(false);
  const [installPath, setInstallPath] = useState("");
  const [installMode, setInstallMode] = useState<"path" | "file">("path");
  const [installFile, setInstallFile] = useState<File | null>(null);
  const [installOverwrite, setInstallOverwrite] = useState(false);
  const [installBusy, setInstallBusy] = useState(false);
  const [installError, setInstallError] = useState("");
  const [installFieldError, setInstallFieldError] = useState("");
  const [uninstallTarget, setUninstallTarget] = useState<PluginInfo | null>(null);
  const [uninstallBusy, setUninstallBusy] = useState(false);
  const [uninstallError, setUninstallError] = useState("");
  const reqRef = useRef(0);
  const busyLockRef = useRef<string | null>(null);
  const tRef = useRef(t);
  tRef.current = t;

  const load = useCallback(async (showSkeleton = true) => {
    const requestId = ++reqRef.current;
    if (showSkeleton) setLoading(true);
    setLoadError("");
    try {
      if (typeof api.plugins !== "function") throw new Error(tRef.current("errorOccurred"));
      const res = await api.plugins();
      if (requestId !== reqRef.current) return;
      const list = Array.isArray(res?.plugins)
        ? res.plugins.map(normalizePlugin).filter((plugin): plugin is PluginInfo => plugin !== null)
        : [];
      setPlugins(list);
    } catch (error) {
      if (requestId !== reqRef.current) return;
      setLoadError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === reqRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => () => { reqRef.current += 1; }, []);

  const togglePlugin = async (plugin: PluginInfo) => {
    if (busyLockRef.current !== null) return;
    const nextEnabled = !plugin.enabled;
    busyLockRef.current = plugin.id;
    setBusyId(plugin.id);
    setActionErrors((prev) => {
      if (!(plugin.id in prev)) return prev;
      const next = { ...prev };
      delete next[plugin.id];
      return next;
    });
    try {
      const mutate = nextEnabled ? api.enablePlugin : api.disablePlugin;
      if (typeof mutate !== "function") throw new Error(tRef.current("errorOccurred"));
      const response = await mutate(plugin.id);
      setPlugins((prev) => prev.map((item) => item.id === plugin.id
        ? mergePluginResponse(response, item, nextEnabled)
        : item));
      notify?.(nextEnabled ? tRef.current("pluginEnabledToast") : tRef.current("pluginDisabledToast"));
    } catch (error) {
      const message = (error as Error).message || tRef.current("errorOccurred");
      setActionErrors((prev) => ({ ...prev, [plugin.id]: message }));
      notify?.(message, true);
    } finally {
      busyLockRef.current = null;
      setBusyId(null);
    }
  };

  const openInstall = () => {
    setInstallOpen(true);
    setInstallPath("");
    setInstallMode("path");
    setInstallFile(null);
    setInstallOverwrite(false);
    setInstallError("");
    setInstallFieldError("");
  };

  const closeInstall = () => {
    if (installBusy) return;
    setInstallOpen(false);
    setInstallPath("");
    setInstallMode("path");
    setInstallFile(null);
    setInstallOverwrite(false);
    setInstallError("");
    setInstallFieldError("");
  };

  const submitInstall = async () => {
    if (installBusy) return;
    const path = installPath.trim();
    if (installMode === "path") {
      if (!path) {
        setInstallFieldError(t("pluginInstallPathRequired"));
        return;
      }
      if (/^(https?|ftp):\/\//i.test(path) || path.startsWith("//")) {
        setInstallFieldError(t("pluginInstallPathRemote"));
        return;
      }
    } else {
      if (!installFile) {
        setInstallFieldError(t("pluginInstallFileRequired"));
        return;
      }
      if (!installFile.name.toLowerCase().endsWith(".zip")) {
        setInstallFieldError(t("pluginInstallFileInvalid"));
        return;
      }
      if (installFile.size > 20 * 1024 * 1024) {
        setInstallFieldError(t("pluginInstallFileTooLarge"));
        return;
      }
    }
    setInstallFieldError("");
    setInstallError("");
    setInstallBusy(true);
    try {
      if (typeof api.installPlugin !== "function") throw new Error(t("errorOccurred"));
      let sourcePath = path;
      if (installMode === "file" && installFile) {
        if (typeof api.upload !== "function") throw new Error(t("errorOccurred"));
        const uploaded = await api.upload(installFile);
        if (!uploaded?.path) throw new Error(t("errorOccurred"));
        sourcePath = uploaded.path;
      }
      const res = await api.installPlugin(sourcePath, installOverwrite);
      const installed = normalizePlugin(res?.plugin);
      if (installed) {
        setPlugins((prev) => [installed, ...prev.filter((item) => item.id !== installed.id)]);
      } else {
        await load(false);
      }
      setInstallOpen(false);
      setInstallPath("");
      setInstallMode("path");
      setInstallFile(null);
      setInstallOverwrite(false);
      notify?.(t("pluginInstalledToast"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setInstallError(message);
      notify?.(message, true);
    } finally {
      setInstallBusy(false);
    }
  };

  const openUninstall = (plugin: PluginInfo) => {
    setUninstallError("");
    setUninstallTarget(plugin);
  };

  const closeUninstall = () => {
    if (uninstallBusy) return;
    setUninstallTarget(null);
    setUninstallError("");
  };

  const confirmUninstall = async () => {
    if (!uninstallTarget || uninstallBusy) return;
    setUninstallBusy(true);
    setUninstallError("");
    try {
      if (typeof api.uninstallPlugin !== "function") throw new Error(t("errorOccurred"));
      await api.uninstallPlugin(uninstallTarget.id);
      setPlugins((prev) => prev.filter((item) => item.id !== uninstallTarget.id));
      setUninstallTarget(null);
      notify?.(t("pluginUninstalledToast"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setUninstallError(message);
      notify?.(message, true);
    } finally {
      setUninstallBusy(false);
    }
  };

  const hasPlugins = plugins.length > 0;

  return (
    <div className="panel-scroll">
      <div className="panel-inner plugins-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <h1 className="panel-title">{t("plugins")}</h1>
            <p className="panel-sub">{t("pluginsSub")}</p>
          </div>
          <div className="panel-actions">
            <button type="button" className="btn btn-primary" onClick={openInstall}>
              <Plus size={16} aria-hidden="true" /> {t("pluginInstall")}
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => { void load(); }}
              disabled={loading}
              aria-label={t("refresh")}
              title={t("refresh")}
            >
              {loading ? <Spinner /> : <RefreshCw size={15} aria-hidden="true" />}
              {t("refresh")}
            </button>
          </div>
        </div>

        {loading && !hasPlugins ? (
          <div role="status" aria-live="polite">
            <p className="plugins-loading-text"><Spinner /> {t("pluginsLoading")}</p>
            <SkeletonCards count={2} lines={2} />
          </div>
        ) : loadError ? (
          <ErrorState message={loadError} onRetry={() => { void load(); }} />
        ) : !hasPlugins ? (
          <div className="empty-state">
            <Puzzle size={28} aria-hidden="true" />
            <strong>{t("pluginsEmptyTitle")}</strong>
            <span>{t("pluginsEmptyHint")}</span>
          </div>
        ) : (
          <div className="plugins-grid">
            {plugins.map((plugin) => {
              const headingId = `${uid}-plugin-${plugin.id}`;
              const busy = busyId === plugin.id;
              const actionError = actionErrors[plugin.id] || "";
              const invalid = plugin.valid === false;
              return (
                <section key={plugin.id} className="card plugin-card" aria-labelledby={headingId}>
                  <div className="plugin-head">
                    <IconTile icon={Puzzle} size={18} />
                    <div className="plugin-title-wrap">
                      <h2 id={headingId} className="plugin-title" dir="auto">{plugin.name}</h2>
                      <div className="plugin-meta">
                        <span className="plugin-id mono" dir="ltr">{plugin.id}</span>
                        {plugin.version && <span className="badge mono" dir="ltr">v{plugin.version}</span>}
                      </div>
                    </div>
                    <span className={`badge plugin-status ${plugin.enabled ? "badge-ok" : ""}`.trim()} role="status">
                      {plugin.enabled
                        ? <CheckCircle2 size={12} aria-hidden="true" />
                        : <PowerOff size={12} aria-hidden="true" />}
                      {plugin.enabled ? t("pluginEnabled") : t("pluginDisabled")}
                    </span>
                  </div>

                  <p className="plugin-desc" dir="auto">{plugin.description || t("pluginNoDescription")}</p>

                  {plugin.last_error && (
                    <div className="inline-alert error plugin-error" role="alert">
                      <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                      <div className="grow">
                        <strong>{t("pluginLastError")}</strong>
                        <span className="plugin-error-text" dir="auto">{plugin.last_error}</span>
                      </div>
                    </div>
                  )}

                  {actionError && (
                    <div className="inline-alert error plugin-error" role="alert">
                      <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                      <div className="grow">
                        <strong>{t("pluginActionError")}</strong>
                        <span className="plugin-error-text" dir="auto">{actionError}</span>
                      </div>
                    </div>
                  )}

                  <div className="plugin-toggle-row">
                    <div className="plugin-toggle-text">
                      <span id={`${headingId}-toggle-label`} className="plugin-toggle-label">{t("pluginToggleLabel")}</span>
                      <span className="plugin-toggle-hint">{t("pluginToggleHint")}</span>
                    </div>
                    {busy && (
                      <span className="plugin-toggle-state" role="status" aria-live="polite">
                        <Spinner /> {t("pluginToggling")}
                      </span>
                    )}
                    <button
                      type="button"
                      role="switch"
                      aria-checked={plugin.enabled}
                      aria-label={`${plugin.enabled ? t("pluginDisable") : t("pluginEnable")}: ${plugin.name}`}
                      aria-busy={busy}
                      className={`switch ${plugin.enabled ? "on" : ""}`.trim()}
                      disabled={busyId !== null || uninstallBusy || installBusy || invalid}
                      onClick={() => { void togglePlugin(plugin); }}
                      title={invalid ? t("pluginInvalid") : `${plugin.enabled ? t("pluginDisable") : t("pluginEnable")}: ${plugin.name}`}
                    />
                    <button
                      type="button"
                      className="btn btn-sm btn-danger btn-icon plugin-uninstall-btn"
                      onClick={() => openUninstall(plugin)}
                      disabled={busyId !== null || uninstallBusy || installBusy}
                      aria-label={`${t("pluginUninstall")}: ${plugin.name}`}
                      title={t("pluginUninstall")}
                    >
                      <Trash2 size={14} aria-hidden="true" />
                    </button>
                  </div>
                </section>
              );
            })}
          </div>
        )}
      </div>

      <Modal
        open={installOpen}
        title={t("pluginInstallTitle")}
        onClose={closeInstall}
        maxWidth={520}
      >
        <div className="plugin-install-form">
          <p className="settings-field-hint" role="note">
            <FolderInput size={15} aria-hidden="true" /> {t("pluginInstallHint")}
          </p>
          <div className="plugin-install-mode" role="group" aria-label={t("pluginInstallTitle")}>
            <button
              type="button"
              className={`insights-range-btn ${installMode === "path" ? "active" : ""}`.trim()}
              aria-pressed={installMode === "path"}
              onClick={() => { setInstallMode("path"); setInstallFieldError(""); setInstallError(""); }}
              disabled={installBusy}
            >
              {t("pluginInstallModePath")}
            </button>
            <button
              type="button"
              className={`insights-range-btn ${installMode === "file" ? "active" : ""}`.trim()}
              aria-pressed={installMode === "file"}
              onClick={() => { setInstallMode("file"); setInstallFieldError(""); setInstallError(""); }}
              disabled={installBusy}
            >
              {t("pluginInstallModeFile")}
            </button>
          </div>
          {installMode === "path" ? (
            <div className="field">
              <label className="label" htmlFor={`${uid}-plugin-install-path`}>{t("pluginInstallPathLabel")}</label>
              <input
                id={`${uid}-plugin-install-path`}
                className="input mono"
                dir="ltr"
                autoComplete="off"
                spellCheck={false}
                data-autofocus
                value={installPath}
                disabled={installBusy}
                placeholder={t("pluginInstallPathPlaceholder")}
                aria-invalid={Boolean(installFieldError || installError)}
                onChange={(event) => {
                  setInstallPath(event.target.value);
                  if (installFieldError) setInstallFieldError("");
                  if (installError) setInstallError("");
                }}
              />
              {installFieldError && <div className="field-error" role="alert">{installFieldError}</div>}
            </div>
          ) : (
            <div className="field">
              <label className="label" htmlFor={`${uid}-plugin-install-file`}>{t("pluginInstallFileLabel")}</label>
              <input
                id={`${uid}-plugin-install-file`}
                className="input"
                type="file"
                accept=".zip,application/zip"
                disabled={installBusy}
                aria-invalid={Boolean(installFieldError || installError)}
                onChange={(event) => {
                  setInstallFile(event.target.files?.[0] ?? null);
                  if (installFieldError) setInstallFieldError("");
                  if (installError) setInstallError("");
                }}
              />
              <div className="field-hint">{t("pluginInstallFileHint")}</div>
              {installFieldError && <div className="field-error" role="alert">{installFieldError}</div>}
            </div>
          )}
          <label className="access-check" htmlFor={`${uid}-plugin-overwrite`}>
            <input
              id={`${uid}-plugin-overwrite`}
              type="checkbox"
              checked={installOverwrite}
              disabled={installBusy}
              onChange={(event) => setInstallOverwrite(event.target.checked)}
            />
            <span>{t("pluginInstallOverwrite")}</span>
          </label>
          {installError && (
            <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
              <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{t("pluginInstallErrorTitle")}</strong>
                <span dir="auto" style={{ overflowWrap: "anywhere" }}>{installError}</span>
              </div>
            </div>
          )}
          <div className="import-actions">
            <button type="button" className="btn" onClick={closeInstall} disabled={installBusy}>{t("cancel")}</button>
            <button type="button" className="btn btn-primary" onClick={() => { void submitInstall(); }} disabled={installBusy}>
              {installBusy ? <Spinner /> : <Plus size={15} aria-hidden="true" />}
              {installBusy ? t("pluginInstalling") : t("pluginInstallSubmit")}
            </button>
          </div>
        </div>
      </Modal>

      <Modal
        open={uninstallTarget !== null}
        title={t("pluginUninstallTitle")}
        onClose={closeUninstall}
        maxWidth={440}
      >
        {uninstallTarget && (
          <div className="plugin-install-form">
            <div className="inline-alert warn" role="alert">
              <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong dir="auto">{uninstallTarget.name}</strong>
                <span>{t("pluginUninstallConfirm")}</span>
              </div>
            </div>
            {uninstallError && (
              <div className="inline-alert error" role="alert">
                <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <strong>{t("pluginUninstallErrorTitle")}</strong>
                  <span dir="auto" style={{ overflowWrap: "anywhere" }}>{uninstallError}</span>
                </div>
              </div>
            )}
            <div className="import-actions">
              <button type="button" className="btn" onClick={closeUninstall} disabled={uninstallBusy} data-autofocus>
                {t("cancel")}
              </button>
              <button type="button" className="btn btn-danger" onClick={() => { void confirmUninstall(); }} disabled={uninstallBusy}>
                {uninstallBusy ? <Spinner /> : <Trash2 size={15} aria-hidden="true" />}
                {uninstallBusy ? t("pluginUninstalling") : t("pluginUninstall")}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
