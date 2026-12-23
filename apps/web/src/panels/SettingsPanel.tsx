import { useEffect, useMemo, useState } from "react";
import { Activity, Cpu, Database, HardDrive, Info, Palette, Save, Shield, SlidersHorizontal } from "lucide-react";
import { api } from "../api";
import { useI18n, type Lang } from "../i18n";
import type { Settings, SystemInfo } from "../types";
import { Spinner } from "../components/ui";

type Notify = (msg: string, isError?: boolean) => void;

interface Props {
  settings: Settings | null;
  system: SystemInfo | null;
  workspace: string;
  dataDir: string;
  onSaved: (s: Settings) => void;
  notify: Notify;
}

type NumKey = "max_steps" | "max_seconds" | "max_tool_calls" | "max_tokens" | "max_output_tokens" | "max_context_tokens" | "temperature";

const NUM_RULES: Record<NumKey, { min: number; max: number; integer: boolean }> = {
  max_steps: { min: 1, max: 200, integer: true },
  max_seconds: { min: 5, max: 7200, integer: true },
  max_tool_calls: { min: 1, max: 500, integer: true },
  max_tokens: { min: 100, max: 2000000, integer: true },
  max_output_tokens: { min: 64, max: 200000, integer: true },
  max_context_tokens: { min: 1000, max: 2000000, integer: true },
  temperature: { min: 0, max: 2, integer: false },
};

function snapshot(s: Settings): string {
  return JSON.stringify([
    s.language, s.theme, [...(s.auto_approve || [])].sort(),
    Number(s.max_steps), Number(s.max_seconds), Number(s.max_tool_calls), Number(s.max_tokens),
    Number(s.temperature), Number(s.max_output_tokens), Number(s.max_context_tokens),
  ]);
}

export default function SettingsPanel({ settings, system, workspace, dataDir, onSaved, notify }: Props) {
  const { t, setLang } = useI18n();
  const [draft, setDraft] = useState<Settings | null>(settings);
  const [busy, setBusy] = useState(false);
  const [touched, setTouched] = useState(false);

  useEffect(() => { setDraft(settings); setTouched(false); }, [settings]);

  const errors = useMemo(() => {
    if (!draft) return {} as Partial<Record<NumKey, string>>;
    const out: Partial<Record<NumKey, string>> = {};
    for (const key of Object.keys(NUM_RULES) as NumKey[]) {
      const rule = NUM_RULES[key];
      const v = Number(draft[key]);
      if (!Number.isFinite(v) || v < rule.min || v > rule.max || (rule.integer && !Number.isInteger(v))) out[key] = t("invalidNumber");
    }
    return out;
  }, [draft, t]);

  const dirty = Boolean(draft && settings && snapshot(draft) !== snapshot(settings));
  const hasErrors = Object.keys(errors).length > 0;

  if (!draft) {
    return (
      <div className="panel-scroll">
        <div className="panel-inner">
          <h1 className="panel-title">{t("settings")}</h1>
          <div className="empty-state">{t("connecting")}</div>
        </div>
      </div>
    );
  }

  const save = async () => {
    if (busy || hasErrors) return;
    setBusy(true);
    try {
      const res = await api.updateSettings({
        language: draft.language, theme: draft.theme, auto_approve: draft.auto_approve,
        max_steps: Number(draft.max_steps), max_seconds: Number(draft.max_seconds),
        max_tool_calls: Number(draft.max_tool_calls), max_tokens: Number(draft.max_tokens),
        temperature: Number(draft.temperature), max_output_tokens: Number(draft.max_output_tokens),
        max_context_tokens: Number(draft.max_context_tokens),
      });
      onSaved(res.settings);
      setTouched(false);
      notify(t("saved"));
    } catch (e) { notify((e as Error).message, true); } finally { setBusy(false); }
  };

  const toggleAuto = (level: string) => {
    const cur = draft.auto_approve || [];
    setTouched(true);
    setDraft({ ...draft, auto_approve: cur.includes(level) ? cur.filter((x) => x !== level) : [...cur, level] });
  };

  const changeLang = (l: Lang) => { setDraft({ ...draft, language: l }); setLang(l); };

  const num = (key: NumKey, labelKey: Parameters<typeof t>[0], step = 1) => {
    const rule = NUM_RULES[key];
    const invalid = Boolean(errors[key]);
    const id = `st-${key}`;
    return (
      <div className="field">
        <label className="label" htmlFor={id}>{t(labelKey)}</label>
        <input
          id={id}
          className="input mono"
          type="number"
          step={step}
          min={rule.min}
          max={rule.max}
          value={String(draft[key] ?? "")}
          aria-invalid={invalid}
          aria-describedby={invalid ? `${id}-err` : undefined}
          onChange={(e) => { setTouched(true); setDraft({ ...draft, [key]: Number(e.target.value) }); }}
        />
        {invalid && <div id={`${id}-err`} className="field-error" role="alert">{errors[key]}</div>}
      </div>
    );
  };

  const autoWrite = (draft.auto_approve || []).includes("write");
  const autoExecute = (draft.auto_approve || []).includes("execute");

  return (
    <div className="panel-scroll">
      <div className="panel-inner">
        <h1 className="panel-title">{t("settings")}</h1>
        <p className="panel-sub">{t("settingsSub")}</p>

        <section className="card" style={{ marginBottom: "1rem" }} aria-labelledby="set-health">
          <h2 id="set-health" style={{ display: "flex", alignItems: "center", gap: "0.45rem", fontSize: "0.98rem", fontWeight: 700, margin: "0 0 0.7rem" }}>
            <Activity size={17} color="var(--accent)" aria-hidden="true" /> {t("systemHealth")}
          </h2>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))", gap: "0.6rem" }}>
            <div className="stat-tile"><div className="label-t">{t("cpu")}</div><div className="value">{system?.cpu_count ?? "—"}</div></div>
            <div className="stat-tile"><div className="label-t">{t("memoryUsage")}</div><div className="value">{system?.ram ? `${system.ram.percent}%` : "—"}</div></div>
            <div className="stat-tile"><div className="label-t">{t("disk")}</div><div className="value">{system?.disk ? <span dir="ltr" style={{ display: "inline-block" }}>{system.disk.free_gb} GB</span> : "—"}</div></div>
            <div className="stat-tile"><div className="label-t">{t("toolsRegistered")}</div><div className="value">{system?.tools ?? "—"}</div></div>
            <div className="stat-tile"><div className="label-t">{t("skillsRegistered")}</div><div className="value">{system?.skills ?? "—"}</div></div>
            <div className="stat-tile"><div className="label-t">{t("sessionsCount")}</div><div className="value">{system?.memory_stats?.sessions ?? "—"}</div></div>
            <div className="stat-tile"><div className="label-t">{t("memoriesCount")}</div><div className="value">{system?.memory_stats?.memories ?? "—"}</div></div>
            <div className="stat-tile"><div className="label-t">{t("os")}</div><div className="value" style={{ fontSize: "0.9rem" }}>{system ? `${system.os} ${system.os_release}` : "—"}</div></div>
          </div>
        </section>

        <section className="card" style={{ marginBottom: "1rem" }} aria-labelledby="set-appearance">
          <h2 id="set-appearance" style={{ display: "flex", alignItems: "center", gap: "0.45rem", fontSize: "0.98rem", fontWeight: 700, margin: "0 0 0.7rem" }}>
            <Palette size={17} color="var(--accent)" aria-hidden="true" /> {t("appearance")}
          </h2>
          <div className="field-row-2">
            <div className="field">
              <label className="label" htmlFor="st-lang">{t("language")}</label>
              <select id="st-lang" className="select" value={draft.language} onChange={(e) => { setTouched(true); changeLang(e.target.value as Lang); }}>
                <option value="ar">العربية</option>
                <option value="en">English</option>
              </select>
            </div>
            <div className="field">
              <label className="label" htmlFor="st-theme">{t("theme")}</label>
              <select id="st-theme" className="select" value={draft.theme} onChange={(e) => { setTouched(true); setDraft({ ...draft, theme: e.target.value as "dark" | "light" }); }}>
                <option value="dark">{t("dark")}</option>
                <option value="light">{t("light")}</option>
              </select>
            </div>
          </div>
        </section>

        <section className="card" style={{ marginBottom: "1rem" }} aria-labelledby="set-security">
          <h2 id="set-security" style={{ display: "flex", alignItems: "center", gap: "0.45rem", fontSize: "0.98rem", fontWeight: 700, margin: "0 0 0.4rem" }}>
            <Shield size={17} color="var(--accent)" aria-hidden="true" /> {t("security")}
          </h2>
          <div className="toggle-row">
            <div>
              <div id="auto-write-label" style={{ fontWeight: 600 }}>{t("autoApprove")}: {t("writeOps")}</div>
              <div className="desc">{t("agentMode")}</div>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={autoWrite}
              aria-labelledby="auto-write-label"
              className={`switch ${autoWrite ? "on" : ""}`}
              onClick={() => toggleAuto("write")}
            />
          </div>
          <div className="toggle-row">
            <div>
              <div id="auto-exec-label" style={{ fontWeight: 600 }}>{t("autoApprove")}: {t("executeOps")}</div>
              <div className="desc">{t("dangerousNever")}</div>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={autoExecute}
              aria-labelledby="auto-exec-label"
              className={`switch ${autoExecute ? "on" : ""}`}
              onClick={() => toggleAuto("execute")}
            />
          </div>
          <p style={{ fontSize: "0.78rem", color: "var(--warn)", margin: "0.3rem 0 0" }} role="note">{t("dangerousNever")}</p>
          {(autoWrite || autoExecute) && (
            <p style={{ fontSize: "0.78rem", color: "var(--text-muted)", margin: "0.3rem 0 0" }}>{t("save")} → {t("security")}</p>
          )}
        </section>

        <section className="card" style={{ marginBottom: "1rem" }} aria-labelledby="set-behaviour">
          <h2 id="set-behaviour" style={{ display: "flex", alignItems: "center", gap: "0.45rem", fontSize: "0.98rem", fontWeight: 700, margin: "0 0 0.7rem" }}>
            <SlidersHorizontal size={17} color="var(--accent)" aria-hidden="true" /> {t("agentBehaviour")}
          </h2>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(190px, 1fr))", gap: "0.8rem" }}>
            {num("max_steps", "maxSteps", 1)}
            {num("max_seconds", "maxSeconds", 5)}
            {num("max_tool_calls", "maxToolCalls", 1)}
            {num("max_tokens", "maxTokens", 1000)}
            {num("max_output_tokens", "maxOutputTokens", 128)}
            {num("max_context_tokens", "maxContextTokens", 1000)}
            {num("temperature", "temperature", 0.1)}
          </div>
        </section>

        <section className="card" style={{ marginBottom: "1rem" }} aria-labelledby="set-data">
          <h2 id="set-data" style={{ display: "flex", alignItems: "center", gap: "0.45rem", fontSize: "0.98rem", fontWeight: 700, margin: "0 0 0.7rem" }}>
            <Database size={17} color="var(--accent)" aria-hidden="true" /> {t("dataLocation")}
          </h2>
          <div style={{ display: "grid", gap: "0.45rem", fontSize: "0.84rem" }}>
            <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}><HardDrive size={14} color="var(--text-muted)" aria-hidden="true" /><span style={{ color: "var(--text-muted)" }}>{t("workspace")}:</span><span className="mono">{workspace || "—"}</span></div>
            <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}><Database size={14} color="var(--text-muted)" aria-hidden="true" /><span style={{ color: "var(--text-muted)" }}>{t("dataDir")}:</span><span className="mono">{dataDir || "—"}</span></div>
            <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}><Cpu size={14} color="var(--text-muted)" aria-hidden="true" /><span style={{ color: "var(--text-muted)" }}>{t("python")}:</span><span className="mono">{system?.python || "—"}</span></div>
          </div>
        </section>

        <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" }}>
          <button type="button" className="btn btn-primary" disabled={busy || hasErrors} onClick={save}>
            {busy ? <Spinner /> : <Save size={15} aria-hidden="true" />} {busy ? t("saving") : t("save")}
          </button>
          {dirty && !hasErrors && <span className="badge badge-warn" role="status">{t("unsavedChanges")}</span>}
          {touched && hasErrors && <span className="field-error" role="alert">{t("invalidNumber")}</span>}
          <span style={{ fontSize: "0.78rem", color: "var(--text-faint)", display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
            <Info size={13} aria-hidden="true" /> KAI {t("versionLabel")} {system?.kai_version || "0.1.0"} — Apache-2.0
          </span>
        </div>
      </div>
    </div>
  );
}
