import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  AlertTriangle, CheckCircle2, PowerOff, Puzzle, RefreshCw,
} from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { PluginInfo, PluginMutationResponse } from "../types";
import { ErrorState, SkeletonCards, Spinner } from "../components/ui";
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
                      disabled={busyId !== null || invalid}
                      onClick={() => { void togglePlugin(plugin); }}
                      title={invalid ? t("pluginInvalid") : `${plugin.enabled ? t("pluginDisable") : t("pluginEnable")}: ${plugin.name}`}
                    />
                  </div>
                </section>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
