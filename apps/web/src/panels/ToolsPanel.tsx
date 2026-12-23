import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ShieldAlert, Wrench } from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { ToolInfo } from "../types";
import { ErrorState, SkeletonCards } from "../components/ui";

type Notify = (msg: string, isError?: boolean) => void;

export default function ToolsPanel({ notify }: { notify: Notify }) {
  const { t } = useI18n();
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const d = await api.tools();
      setTools(d.tools);
      setLoadError("");
    } catch (e) {
      const msg = (e as Error).message;
      setLoadError(msg);
      notify(msg, true);
    } finally { setLoading(false); }
  }, [notify]);

  useEffect(() => { load(); }, [load]);

  const badge = (p: string) => p === "read" ? "badge-ok" : p === "write" ? "badge-accent" : p === "execute" ? "badge-warn" : "badge-danger";
  const permLabel = (p: string) => p === "read" ? t("permRead") : p === "write" ? t("permWrite") : p === "execute" ? t("permExecute") : t("permDangerous");

  return (
    <div className="panel-scroll">
      <div className="panel-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <h1 className="panel-title">{t("tools")}</h1>
            <p className="panel-sub" style={{ display: "flex", alignItems: "flex-start", gap: "0.4rem" }}>
              <ShieldAlert size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 3, color: "var(--warn)" }} />
              <span>{t("toolsSecurityNote")}</span>
            </p>
          </div>
          <div className="panel-actions">
            <button type="button" className="btn" onClick={load} disabled={loading} aria-label={t("refresh")}>
              <RefreshCw size={15} className={loading ? "spin" : ""} aria-hidden="true" /> {t("refresh")}
            </button>
          </div>
        </div>

        {loading && tools.length === 0 ? (
          <SkeletonCards count={3} lines={2} />
        ) : loadError && tools.length === 0 ? (
          <ErrorState message={loadError} onRetry={load} />
        ) : tools.length === 0 ? (
          <div className="empty-state"><Wrench size={28} aria-hidden="true" /><strong>{t("toolsEmpty")}</strong></div>
        ) : (
          <div style={{ display: "grid", gap: "0.65rem" }}>
            {tools.map((tool) => (
              <div key={tool.name} className="card card-interactive">
                <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                  <Wrench size={16} color="var(--accent)" aria-hidden="true" />
                  <strong className="mono" style={{ fontSize: "0.92rem" }}>{tool.name}</strong>
                  <span className={`badge ${badge(tool.permission)}`}>{tool.permission} · {permLabel(tool.permission)}</span>
                  <span className="badge">{t("timeout")}: {tool.timeout}s</span>
                  <div style={{ flex: 1 }} />
                  <button
                    type="button"
                    className="btn btn-sm btn-ghost"
                    aria-expanded={open === tool.name}
                    onClick={() => setOpen(open === tool.name ? null : tool.name)}
                  >
                    {open === tool.name ? t("hideDetails") : t("parameters")}
                  </button>
                </div>
                <p style={{ margin: "0.45rem 0 0", fontSize: "0.86rem", color: "var(--text-muted)", overflowWrap: "anywhere" }}>{tool.description}</p>
                {open === tool.name && (
                  <pre className="pre-block fade-in">{JSON.stringify(tool.parameters, null, 2)}</pre>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
