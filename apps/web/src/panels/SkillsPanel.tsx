import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle, Ban, BookOpen, FileText, Github, HardDrive, Package, Plus, RefreshCw,
  ShieldAlert, Tag, Trash2, Wrench, type LucideIcon,
} from "lucide-react";
import { api } from "../api";
import { useI18n, type Key } from "../i18n";
import type { RevokedSkill, SkillFull, SkillSummary } from "../types";
import { ErrorState, Modal, SkeletonCards, Spinner } from "../components/ui";
import { Markdown } from "../components/Brand";

type Notify = (msg: string, isError?: boolean) => void;

const EMPTY_FORM = { name: "", description: "", instructions: "", version: "0.1.0", tools: "", dependencies: "" };

function toMessages(value: unknown): string[] {
  if (Array.isArray(value)) return value.map((item) => String(item)).filter((item) => item.trim());
  if (typeof value === "string" && value.trim()) return [value];
  return [];
}

function uniqueMessages(items: string[]): string[] {
  return Array.from(new Set(items.map((item) => item.trim()).filter(Boolean)));
}

function normalizedPath(path: string | undefined): string {
  return (path || "").replace(/\\/g, "/");
}

function isBuiltinSkill(skill: SkillSummary): boolean {
  return (skill.source || "").trim().toLowerCase() === "builtin" || normalizedPath(skill.path).includes("builtin_skills");
}

function categoryOf(skill: SkillSummary | SkillFull): string {
  if (typeof skill.category === "string" && skill.category.trim()) return skill.category.trim();
  if ("metadata" in skill && skill.metadata && typeof skill.metadata === "object") {
    const category = (skill.metadata as Record<string, unknown>).category;
    if (typeof category === "string" && category.trim()) return category.trim();
  }
  return "";
}

function sourceInfo(skill: SkillSummary): { labelKey: Key; badgeClass: string; icon: LucideIcon; raw: string; trusted: boolean } {
  const raw = (skill.source || "").trim();
  const lower = raw.toLowerCase();
  const builtin = isBuiltinSkill(skill);
  const github = lower === "github"
    || lower.startsWith("github:")
    || lower.startsWith("https://github.com/")
    || lower.startsWith("http://github.com/")
    || lower.startsWith("git@github.com:");
  const trusted = skill.source_trusted ?? (builtin || github || lower === "" || lower === "local");
  if (!trusted) {
    return { labelKey: "skillSourceUntrusted", badgeClass: "badge-danger", icon: ShieldAlert, raw, trusted: false };
  }
  if (builtin) {
    return { labelKey: "skillSourceBuiltin", badgeClass: "badge-accent", icon: Package, raw, trusted: true };
  }
  if (github) {
    return { labelKey: "skillSourceGithub", badgeClass: "", icon: Github, raw, trusted: true };
  }
  return { labelKey: "skillSourceLocal", badgeClass: "", icon: HardDrive, raw, trusted: true };
}

function SourceBadge({ skill }: { skill: SkillSummary }) {
  const { t } = useI18n();
  const info = sourceInfo(skill);
  const Icon = info.icon;
  return (
    <span
      className={`badge ${info.badgeClass}`.trim()}
      title={info.trusted ? t("skillTrustedHint") : t("skillUntrustedHint")}
    >
      <Icon size={12} aria-hidden="true" /> {t(info.labelKey)}
    </span>
  );
}

export default function SkillsPanel({ notify }: { notify: Notify }) {
  const { t } = useI18n();
  const [skills, setSkills] = useState<SkillSummary[]>([]);
  const [errors, setErrors] = useState<Record<string, string[]>>({});
  const [revoked, setRevoked] = useState<RevokedSkill[]>([]);
  const [revocationErrors, setRevocationErrors] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [detailOpen, setDetailOpen] = useState(false);
  const [detailName, setDetailName] = useState("");
  const [detail, setDetail] = useState<SkillFull | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const detailRequest = useRef(0);
  const [showForm, setShowForm] = useState(false);
  const [tools, setTools] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.skills();
      const loadedSkills = Array.isArray(data.skills) ? data.skills : [];
      const loadedRevoked = (Array.isArray(data.revoked) ? data.revoked : []).filter((entry) => entry && entry.name);
      const rawErrors = data.errors && typeof data.errors === "object"
        ? (data.errors as Record<string, unknown>)
        : {};
      const normalizedErrors: Record<string, string[]> = {};
      for (const [name, value] of Object.entries(rawErrors)) {
        const messages = toMessages(value);
        if (messages.length > 0) normalizedErrors[name] = messages;
      }
      const listMessages = uniqueMessages([
        ...toMessages(data.revocation_errors),
        ...(normalizedErrors.revoked_skills || []),
      ]);
      delete normalizedErrors.revoked_skills;
      setSkills(loadedSkills);
      setErrors(normalizedErrors);
      setRevoked(loadedRevoked);
      setRevocationErrors(listMessages);
      setLoadError("");
    } catch (e) {
      setLoadError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    api.tools().then((d) => setTools(d.tools.map((x) => x.name))).catch(() => undefined);
  }, [load]);

  useEffect(() => () => { detailRequest.current += 1; }, []);

  const openDetail = useCallback((name: string) => {
    const requestId = ++detailRequest.current;
    setDetailOpen(true);
    setDetailName(name);
    setDetail(null);
    setDetailError("");
    setDetailLoading(true);
    api.skill(name)
      .then((data) => {
        if (requestId !== detailRequest.current) return;
        setDetail(data.skill);
      })
      .catch((e) => {
        if (requestId !== detailRequest.current) return;
        setDetailError((e as Error).message);
      })
      .finally(() => {
        if (requestId !== detailRequest.current) return;
        setDetailLoading(false);
      });
  }, []);

  const closeDetail = useCallback(() => {
    detailRequest.current += 1;
    setDetailOpen(false);
    setDetailLoading(false);
    setDetailError("");
  }, []);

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

  const revokedNames = useMemo(() => new Set(revoked.map((entry) => entry.name)), [revoked]);
  const skillErrors = useMemo(
    () => Object.entries(errors).filter(([name, messages]) => !revokedNames.has(name) && messages.length > 0),
    [errors, revokedNames],
  );
  const hasAnyContent = skills.length > 0 || revoked.length > 0 || skillErrors.length > 0 || revocationErrors.length > 0;
  const detailCategory = detail ? categoryOf(detail) : "";
  const detailSource = detail ? sourceInfo(detail) : null;
  const detailRawSource = (detail?.source || "").trim();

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
          <div className="card fade-in" role="form" aria-label={t("createSkill")} style={{ marginBottom: "1.2rem", display: "grid", gap: "0.8rem" }}>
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
              <input id="sk-desc" className="input" dir="auto" required aria-required="true" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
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

        {loading && !hasAnyContent ? (
          <SkeletonCards count={3} lines={2} />
        ) : (
          <>
            {loadError && (
              <div className="skill-load-error">
                <ErrorState message={loadError} onRetry={load} />
              </div>
            )}

            {!hasAnyContent && !loadError && (
              <div className="empty-state">
                <BookOpen size={28} aria-hidden="true" />
                <strong>{t("skillsEmpty")}</strong>
                <button type="button" className="btn btn-primary btn-sm" onClick={() => setShowForm(true)}>
                  <Plus size={14} aria-hidden="true" /> {t("createSkill")}
                </button>
              </div>
            )}

            {revocationErrors.length > 0 && (
              <div className="inline-alert warn skill-revocation-warning" role="alert">
                <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <strong>{t("skillRevocationErrorsTitle")}</strong>
                  <ul className="skill-error-list">
                    {revocationErrors.map((message, index) => (
                      <li key={`${index}-${message}`} dir="auto">{message}</li>
                    ))}
                  </ul>
                  <p className="skill-note">{t("skillRevocationErrorsHint")}</p>
                </div>
              </div>
            )}

            {revoked.length > 0 && (
              <section className="skill-section" aria-labelledby="skills-revoked-heading">
                <div className="skill-section-head">
                  <h2 id="skills-revoked-heading" className="skill-section-title">
                    <Ban size={17} aria-hidden="true" /> {t("skillRevokedSection")}
                    <span className="badge badge-danger">{revoked.length}</span>
                  </h2>
                  <p className="skill-section-hint">{t("skillRevokedHint")}</p>
                </div>
                <div className="skill-grid">
                  {revoked.map((entry, index) => {
                    const versions = Array.isArray(entry.versions) ? entry.versions : [];
                    return (
                      <article key={`${entry.name}-${index}`} className="card skill-card skill-card-revoked">
                        <div className="skill-card-head">
                          <Ban size={17} color="var(--danger)" aria-hidden="true" />
                          <h3 className="skill-card-title mono">{entry.name}</h3>
                          <span className="badge badge-danger">{t("skillRevokedBadge")}</span>
                        </div>
                        <div className="skill-reason">
                          <span className="skill-reason-label">{t("skillRevocationReason")}</span>
                          <p className="skill-reason-text" dir="auto">{entry.reason?.trim() ? entry.reason : "—"}</p>
                        </div>
                        {(entry.revoked_at || versions.length > 0) && (
                          <dl className="skill-facts skill-facts-compact">
                            {entry.revoked_at && (
                              <div className="skill-fact">
                                <dt>{t("skillRevokedAt")}</dt>
                                <dd><bdi className="mono" dir="ltr">{entry.revoked_at}</bdi></dd>
                              </div>
                            )}
                            {versions.length > 0 && (
                              <div className="skill-fact">
                                <dt>{t("skillRevokedVersions")}</dt>
                                <dd>
                                  {versions.map((version) => (
                                    <span key={version} className="badge mono">{version}</span>
                                  ))}
                                </dd>
                              </div>
                            )}
                          </dl>
                        )}
                      </article>
                    );
                  })}
                </div>
              </section>
            )}

            {skillErrors.length > 0 && (
              <section className="skill-section" aria-labelledby="skills-errors-heading">
                <div className="skill-section-head">
                  <h2 id="skills-errors-heading" className="skill-section-title">
                    <AlertTriangle size={17} aria-hidden="true" /> {t("skillErrorsSection")}
                    <span className="badge badge-danger">{skillErrors.length}</span>
                  </h2>
                  <p className="skill-section-hint">{t("skillErrorsHint")}</p>
                </div>
                <div className="skill-grid">
                  {skillErrors.map(([name, messages], index) => (
                    <article key={`${name}-${index}`} className="card skill-card skill-card-error">
                      <div className="skill-card-head">
                        <AlertTriangle size={17} color="var(--danger)" aria-hidden="true" />
                        <h3 className="skill-card-title mono" title={name}>{name}</h3>
                        <span className="badge badge-danger">{t("skillErrorBadge")}</span>
                      </div>
                      <div className="skill-reason skill-reason-error">
                        <span className="skill-reason-label">{t("skillErrorReason")}</span>
                        <ul className="skill-error-list">
                          {messages.map((message, messageIndex) => (
                            <li key={messageIndex} dir="auto">{message}</li>
                          ))}
                        </ul>
                      </div>
                    </article>
                  ))}
                </div>
              </section>
            )}

            {skills.length > 0 && (
              <section className="skill-section" aria-labelledby="skills-loaded-heading">
                <div className="skill-section-head">
                  <h2 id="skills-loaded-heading" className="skill-section-title">
                    <BookOpen size={17} aria-hidden="true" /> {t("skillLoadedSection")}
                    <span className="badge">{skills.length}</span>
                  </h2>
                </div>
                <div className="skill-grid">
                  {skills.map((s) => {
                    const category = categoryOf(s);
                    const source = sourceInfo(s);
                    return (
                      <article key={s.name} className="card skill-card">
                        <div className="skill-card-head">
                          <FileText size={17} color="var(--accent)" aria-hidden="true" />
                          <h3 className="skill-card-title mono">{s.name}</h3>
                          <span className="badge mono">v{s.version}</span>
                        </div>
                        <div className="skill-chip-row">
                          <SourceBadge skill={s} />
                          {!source.trusted && source.raw && (
                            <span className="badge mono skill-source-raw" title={source.raw}>{source.raw}</span>
                          )}
                          {category && (
                            <span className="badge">
                              <Tag size={11} aria-hidden="true" /><span dir="auto">{category}</span>
                            </span>
                          )}
                        </div>
                        <p className="skill-card-desc" dir="auto">{s.description}</p>
                        {s.tools.length > 0 && (
                          <div className="skill-chip-row" aria-label={t("tools")}>
                            {s.tools.map((tool) => (
                              <span key={tool} className="badge mono">
                                <Wrench size={11} aria-hidden="true" />{tool}
                              </span>
                            ))}
                          </div>
                        )}
                        <div className="skill-actions">
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => openDetail(s.name)}
                            aria-label={`${t("showDetails")}: ${s.name}`}
                          >
                            {t("showDetails")}
                          </button>
                          {!isBuiltinSkill(s) && (
                            <button
                              type="button"
                              className="btn btn-sm btn-danger btn-icon"
                              onClick={() => remove(s.name)}
                              aria-label={`${t("delete")}: ${s.name}`}
                              title={t("delete")}
                            >
                              <Trash2 size={13} aria-hidden="true" />
                            </button>
                          )}
                        </div>
                      </article>
                    );
                  })}
                </div>
              </section>
            )}
          </>
        )}
      </div>

      <Modal
        open={detailOpen}
        title={(
          <span className="skill-modal-title">
            <span>{t("skillDetailsTitle")}:</span>
            <span className="mono">{detailName}</span>
            {detail && <span className="badge mono">v{detail.version}</span>}
          </span>
        )}
        onClose={closeDetail}
        maxWidth={720}
      >
        {detailLoading ? (
          <div className="skill-detail-loading" role="status" aria-live="polite">
            <Spinner />
            <span>{t("skillDetailLoading")}</span>
          </div>
        ) : detailError ? (
          <ErrorState message={detailError} onRetry={() => openDetail(detailName)} />
        ) : detail ? (
          <div className="skill-detail">
            <p className="skill-detail-desc" dir="auto">{detail.description}</p>
            <div className="skill-chip-row">
              <SourceBadge skill={detail} />
              <span className="badge mono">v{detail.version}</span>
              {detailCategory && (
                <span className="badge">
                  <Tag size={11} aria-hidden="true" /><span dir="auto">{detailCategory}</span>
                </span>
              )}
            </div>
            {detailSource && !detailSource.trusted && (
              <div className="inline-alert warn" role="note">
                <ShieldAlert size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <strong>{t("skillSourceUntrusted")}</strong>
                  <span className="skill-note">{t("skillUntrustedHint")}</span>
                </div>
              </div>
            )}
            {(detail.author || detail.license || detailRawSource || detail.path) && (
              <dl className="skill-facts">
                {detail.author && (
                  <div className="skill-fact">
                    <dt>{t("skillAuthor")}</dt>
                    <dd dir="auto">{detail.author}</dd>
                  </div>
                )}
                {detail.license && (
                  <div className="skill-fact">
                    <dt>{t("skillLicense")}</dt>
                    <dd><bdi className="mono" dir="ltr">{detail.license}</bdi></dd>
                  </div>
                )}
                {detailRawSource && (
                  <div className="skill-fact">
                    <dt>{t("skillSourceLabel")}</dt>
                    <dd><bdi className="mono" dir="ltr">{detailRawSource}</bdi></dd>
                  </div>
                )}
                {detail.path && (
                  <div className="skill-fact">
                    <dt>{t("skillPathLabel")}</dt>
                    <dd><bdi className="mono" dir="ltr">{detail.path}</bdi></dd>
                  </div>
                )}
              </dl>
            )}
            {detail.tools.length > 0 && (
              <div>
                <span className="label">{t("tools")}</span>
                <div className="skill-chip-row">
                  {detail.tools.map((tool) => (
                    <span key={tool} className="badge mono">
                      <Wrench size={11} aria-hidden="true" />{tool}
                    </span>
                  ))}
                </div>
              </div>
            )}
            {detail.dependencies.length > 0 && (
              <div>
                <span className="label">{t("dependencies")}</span>
                <div className="skill-chip-row">
                  {detail.dependencies.map((dep) => <span key={dep} className="badge mono">{dep}</span>)}
                </div>
              </div>
            )}
            <div>
              <h3 className="skill-detail-heading">{t("instructions")}</h3>
              {detail.instructions.trim() ? (
                <div className="skill-instructions">
                  <Markdown content={detail.instructions} />
                </div>
              ) : (
                <div className="empty-state skill-instructions-empty">
                  <FileText size={24} aria-hidden="true" />
                  <strong>{t("skillNoInstructions")}</strong>
                </div>
              )}
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
