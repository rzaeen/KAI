import { useCallback, useEffect, useState } from "react";
import { BookOpen, FileText, Plus, RefreshCw, Trash2, Wrench } from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { SkillFull, SkillSummary } from "../types";
import { ErrorState, Modal, SkeletonCards, Spinner } from "../components/ui";

type Notify = (msg: string, isError?: boolean) => void;

const EMPTY_FORM = { name: "", description: "", instructions: "", version: "0.1.0", tools: "", dependencies: "" };

export default function SkillsPanel({ notify }: { notify: Notify }) {
  const { t } = useI18n();
  const [skills, setSkills] = useState<SkillSummary[]>([]);
  const [errors, setErrors] = useState<Record<string, string[]>>({});
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [detail, setDetail] = useState<SkillFull | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [tools, setTools] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.skills();
      setSkills(data.skills);
      setErrors(data.errors || {});
      setLoadError("");
    } catch (e) { setLoadError((e as Error).message); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => {
    load();
    api.tools().then((d) => setTools(d.tools.map((x) => x.name))).catch(() => undefined);
  }, [load]);

  const openDetail = async (name: string) => {
    try { const d = await api.skill(name); setDetail(d.skill); } catch (e) { notify((e as Error).message, true); }
  };

  const canCreate = Boolean(form.name.trim() && form.description.trim() && form.instructions.trim());

  const create = async () => {
    if (!canCreate || busy) return;
    setBusy(true);
    try {
      await api.createSkill({
        name: form.name.trim(), description: form.description.trim(), instructions: form.instructions.trim(),
        version: form.version.trim() || "0.1.0",
        tools: form.tools.split(",").map((x) => x.trim()).filter(Boolean),
        dependencies: form.dependencies.split(",").map((x) => x.trim()).filter(Boolean),
      });
      notify(t("saved"));
      setForm(EMPTY_FORM);
      setShowForm(false);
      await load();
    } catch (e) { notify((e as Error).message, true); } finally { setBusy(false); }
  };

  const toggleTool = (name: string) => {
    const list = form.tools.split(",").map((x) => x.trim()).filter(Boolean);
    const next = list.includes(name) ? list.filter((x) => x !== name) : [...list, name];
    setForm({ ...form, tools: next.join(", ") });
  };

  const remove = async (name: string) => {
    if (!window.confirm(`${t("deleteSkillConfirm")} ${name}`)) return;
    try { await api.deleteSkill(name); await load(); notify(t("saved")); } catch (e) { notify((e as Error).message, true); }
  };

  const selectedTools = form.tools.split(",").map((x) => x.trim()).filter(Boolean);

  return (
    <div className="panel-scroll">
      <div className="panel-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <h1 className="panel-title">{t("skills")}</h1>
            <p className="panel-sub">{t("createSkillHint")}</p>
          </div>
          <div className="panel-actions">
            <button type="button" className="btn" onClick={load} disabled={loading} aria-label={t("refresh")}>
              <RefreshCw size={15} className={loading ? "spin" : ""} aria-hidden="true" /> {t("refresh")}
            </button>
            <button type="button" className="btn btn-primary" onClick={() => setShowForm((v) => !v)} aria-expanded={showForm}>
              <Plus size={16} aria-hidden="true" /> {t("createSkill")}
            </button>
          </div>
        </div>

        {showForm && (
          <div className="card fade-in" style={{ marginBottom: "1.2rem", display: "grid", gap: "0.8rem" }}>
            <div className="field-row-2" style={{ gridTemplateColumns: "2fr 1fr" }}>
              <div className="field">
                <label className="label" htmlFor="sk-name">{t("name")} <span style={{ color: "var(--danger)" }}>*</span></label>
                <input id="sk-name" className="input mono" dir="ltr" placeholder="my-skill" required aria-required="true" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value.toLowerCase().replace(/\s+/g, "-") })} />
                <div className="field-hint">{t("required")}</div>
              </div>
              <div className="field">
                <label className="label" htmlFor="sk-ver">{t("version")}</label>
                <input id="sk-ver" className="input mono" dir="ltr" value={form.version} onChange={(e) => setForm({ ...form, version: e.target.value })} />
              </div>
            </div>
            <div className="field">
              <label className="label" htmlFor="sk-desc">{t("description")} <span style={{ color: "var(--danger)" }}>*</span></label>
              <input id="sk-desc" className="input" required aria-required="true" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
            </div>
            <div className="field">
              <label className="label" htmlFor="sk-inst">{t("instructions")} <span style={{ color: "var(--danger)" }}>*</span></label>
              <textarea id="sk-inst" className="textarea" style={{ minHeight: 150 }} dir="auto" required aria-required="true" value={form.instructions} onChange={(e) => setForm({ ...form, instructions: e.target.value })} />
            </div>
            {tools.length > 0 && (
              <div className="field">
                <span className="label">{t("tools")} ({t("optional")})</span>
                <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem" }}>
                  {tools.map((tool) => (
                    <button
                      key={tool}
                      type="button"
                      className={`badge ${selectedTools.includes(tool) ? "badge-accent" : ""}`}
                      aria-pressed={selectedTools.includes(tool)}
                      style={{ cursor: "pointer", padding: "0.3rem 0.65rem", minHeight: 28 }}
                      onClick={() => toggleTool(tool)}
                    >
                      {tool}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div className="field">
              <label className="label" htmlFor="sk-deps">{t("dependencies")} ({t("optional")})</label>
              <input id="sk-deps" className="input mono" dir="ltr" placeholder="git, requests" value={form.dependencies} onChange={(e) => setForm({ ...form, dependencies: e.target.value })} />
            </div>
            <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
              <button type="button" className="btn btn-primary" disabled={busy || !canCreate} onClick={create}>
                {busy ? <Spinner /> : <BookOpen size={15} aria-hidden="true" />}
                {busy ? t("creating") : t("createSkill")}
              </button>
              <button type="button" className="btn" onClick={() => setShowForm(false)} disabled={busy}>{t("cancel")}</button>
              {!canCreate && <span className="field-hint" style={{ alignSelf: "center" }}>{t("required")}</span>}
            </div>
          </div>
        )}

        {Object.keys(errors).length > 0 && (
          <div className="inline-alert error" role="alert" style={{ marginBottom: "1rem", display: "grid", gap: "0.25rem" }}>
            <div className="grow">
              {Object.entries(errors).map(([name, errs]) => (
                <div key={name}><strong className="code-ltr">{name}</strong>: {errs.join("; ")}</div>
              ))}
            </div>
          </div>
        )}

        {loading && skills.length === 0 ? (
          <SkeletonCards count={3} lines={2} />
        ) : loadError && skills.length === 0 ? (
          <ErrorState message={loadError} onRetry={load} />
        ) : skills.length === 0 ? (
          <div className="empty-state">
            <BookOpen size={28} aria-hidden="true" />
            <strong>{t("skillsEmpty")}</strong>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => setShowForm(true)}>
              <Plus size={14} aria-hidden="true" /> {t("createSkill")}
            </button>
          </div>
        ) : (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))", gap: "0.8rem" }}>
            {skills.map((s) => {
              const builtin = s.path.replace(/\\/g, "/").includes("builtin_skills");
              return (
                <div key={s.name} className="card card-interactive" style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: "0.45rem", flexWrap: "wrap" }}>
                    <FileText size={17} color="var(--accent)" aria-hidden="true" />
                    <strong className="mono" style={{ fontSize: "0.93rem" }}>{s.name}</strong>
                    <span className="badge mono">v{s.version}</span>
                    {builtin && <span className="badge badge-accent">{t("builtin")}</span>}
                  </div>
                  <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--text-muted)" }}>{s.description}</p>
                  {s.tools.length > 0 && (
                    <div style={{ display: "flex", flexWrap: "wrap", gap: "0.3rem" }}>
                      {s.tools.map((tool) => <span key={tool} className="badge mono"><Wrench size={11} aria-hidden="true" />{tool}</span>)}
                    </div>
                  )}
                  <div style={{ display: "flex", gap: "0.4rem", marginTop: "auto" }}>
                    <button type="button" className="btn btn-sm" onClick={() => openDetail(s.name)}>{t("showDetails")}</button>
                    {!builtin && (
                      <button type="button" className="btn btn-sm btn-danger btn-icon" onClick={() => remove(s.name)} aria-label={`${t("delete")}: ${s.name}`} title={t("delete")}>
                        <Trash2 size={13} aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <Modal
        open={detail !== null}
        title={detail ? <span className="mono">{detail.name} <span className="badge mono">v{detail.version}</span></span> : ""}
        onClose={() => setDetail(null)}
        maxWidth={640}
      >
        {detail && (
          <>
            <p style={{ color: "var(--text-muted)", fontSize: "0.86rem", marginTop: 0 }}>{detail.description}</p>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem", marginBottom: "0.7rem" }}>
              {detail.tools.map((tool) => <span key={tool} className="badge mono"><Wrench size={11} aria-hidden="true" />{tool}</span>)}
              {detail.dependencies.map((dep) => <span key={dep} className="badge mono">{dep}</span>)}
            </div>
            <pre className="pre-block" dir="auto" style={{ maxHeight: "55vh", fontSize: "0.84rem", lineHeight: 1.7 }}>{detail.instructions}</pre>
          </>
        )}
      </Modal>
    </div>
  );
}
