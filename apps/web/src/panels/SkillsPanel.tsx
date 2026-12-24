import { useCallback, useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import {
  AlertTriangle, Ban, BookOpen, CheckCircle2, Download, FileText, FolderOpen, Github, HardDrive, History as HistoryIcon,
  Package, Plus, Power, PowerOff, RefreshCw, RotateCcw, Search, ShieldAlert, Sparkles, Tag, Trash2, Wrench, XCircle,
  type LucideIcon,
} from "lucide-react";
import { api } from "../api";
import { useI18n, type Key } from "../i18n";
import type {
  RevokedSkill, SkillDraftDecisionResponse, SkillFile, SkillFull, SkillImprovementResponse, SkillMutationResult,
  SkillRollbackResponse, SkillSummary, SkillVersion,
} from "../types";
import { ErrorState, Modal, SkeletonCards, Spinner } from "../components/ui";
import { Markdown } from "../components/Brand";
import { SkillInstallDialog, SkillUpdateDialog } from "../components/SkillActionDialogs";
import {
  ambiguousSkillNames, catalogRowKey, dedupeSkills, mergeRevokedWarnings, realSkillPath,
  revokedTargetLabel, revokedWarningKey, skillIdentity, targetForSkill, type SkillTarget,
} from "../lib/skills";

type Notify = (msg: string, isError?: boolean) => void;

const EMPTY_FORM = { name: "", description: "", instructions: "", version: "0.1.0", tools: "", dependencies: "" };

const SYSTEM_ERROR_TITLES: Record<string, Key> = {
  revoked_skills: "skillRevocationErrorsTitle",
  disabled_skills: "skillDisabledErrorsTitle",
  skills_lock: "skillLockErrorsTitle",
};

function toMessages(value: unknown): string[] {
  if (Array.isArray(value)) return value.map((item) => String(item)).filter((item) => item.trim());
  if (typeof value === "string" && value.trim()) return [value];
  return [];
}

function uniqueMessages(items: string[]): string[] {
  return Array.from(new Set(items.map((item) => item.trim()).filter(Boolean)));
}

function normalizeErrorMap(raw: unknown): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  if (!raw || typeof raw !== "object") return out;
  for (const [name, value] of Object.entries(raw as Record<string, unknown>)) {
    const messages = toMessages(value);
    if (messages.length > 0) out[name] = messages;
  }
  return out;
}

function normalizedPath(path: string | undefined): string {
  return (path || "").replace(/\\/g, "/");
}

function isBuiltinSkill(skill: SkillSummary): boolean {
  return skill.builtin === true
    || (skill.source || "").trim().toLowerCase() === "builtin"
    || normalizedPath(skill.path).includes("builtin_skills");
}

function isSkillEnabled(skill: SkillSummary | SkillFull): boolean {
  return skill.enabled ?? !skill.disabled;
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

function splitSkillErrors(errors: Record<string, string[]>, skipNames: Set<string>): {
  warnings: { key: Key; messages: string[] }[];
  skillErrors: [string, string[]][];
} {
  const warnings: { key: Key; messages: string[] }[] = [];
  for (const key of Object.keys(SYSTEM_ERROR_TITLES)) {
    const messages = uniqueMessages(errors[key] || []);
    if (messages.length > 0) warnings.push({ key: SYSTEM_ERROR_TITLES[key], messages });
  }
  const skillErrors = Object.entries(errors).filter(([name, messages]) => (
    !(name in SYSTEM_ERROR_TITLES) && !skipNames.has(name) && messages.length > 0
  ));
  return { warnings, skillErrors };
}

function catalogStatusKey(entry: SkillSummary): "revoked" | "disabled" | "builtin" | "installed" | "other" {
  if (entry.revoked) return "revoked";
  if (entry.disabled) return "disabled";
  if (entry.builtin) return "builtin";
  if (entry.installed) return "installed";
  return "other";
}

function formatBytes(size: number | undefined): string {
  const n = typeof size === "number" && Number.isFinite(size) ? Math.max(0, size) : 0;
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function formatVersionDate(value: unknown, lang: "ar" | "en"): string {
  const num = Number(value);
  if (!Number.isFinite(num) || num <= 0) return "";
  const ms = num < 1e12 ? num * 1000 : num;
  try {
    return new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : "en", { dateStyle: "medium", timeStyle: "short" }).format(new Date(ms));
  } catch {
    return new Date(ms).toLocaleString();
  }
}

function normalizeVersion(raw: unknown): SkillVersion | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = Number(item.id);
  if (!Number.isFinite(id)) return null;
  return {
    id,
    skill_name: typeof item.skill_name === "string" ? item.skill_name : "",
    version: typeof item.version === "string" ? item.version : "",
    description: typeof item.description === "string" ? item.description : "",
    instructions: typeof item.instructions === "string" ? item.instructions : "",
    source_draft_id: item.source_draft_id !== undefined && item.source_draft_id !== null ? Number(item.source_draft_id) : null,
    created_at: Number(item.created_at) || 0,
  };
}

function SystemWarnings({ warnings }: { warnings: { key: Key; messages: string[] }[] }) {
  const { t } = useI18n();
  if (warnings.length === 0) return null;
  return (
    <div className="skill-warnings">
      {warnings.map((warning) => (
        <div key={warning.key} className="inline-alert warn skill-revocation-warning" role="alert">
          <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow">
            <strong>{t(warning.key)}</strong>
            <ul className="skill-error-list">
              {warning.messages.map((message, index) => (
                <li key={`${index}-${message}`} dir="auto">{message}</li>
              ))}
            </ul>
            {warning.key === "skillRevocationErrorsTitle" && (
              <p className="skill-note">{t("skillRevocationErrorsHint")}</p>
            )}
            {warning.key !== "skillRevocationErrorsTitle" && (
              <p className="skill-note">{t("skillSystemErrorsHint")}</p>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

function ErrorCards({ entries }: { entries: [string, string[]][] }) {
  const { t } = useI18n();
  if (entries.length === 0) return null;
  return (
    <section className="skill-section" aria-labelledby="skills-errors-heading">
      <div className="skill-section-head">
        <h2 id="skills-errors-heading" className="skill-section-title">
          <AlertTriangle size={17} aria-hidden="true" /> {t("skillErrorsSection")}
          <span className="badge badge-danger">{entries.length}</span>
        </h2>
        <p className="skill-section-hint">{t("skillErrorsHint")}</p>
      </div>
      <div className="skill-grid">
        {entries.map(([name, messages], index) => (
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
  );
}

export default function SkillsPanel({ notify }: { notify: Notify }) {
  const { t, lang } = useI18n();
  const uid = useId();
  const [activeTab, setActiveTab] = useState<"installed" | "catalog">("installed");

  // بيانات تبويب «المثبتة»
  const [skills, setSkills] = useState<SkillSummary[]>([]);
  const [errors, setErrors] = useState<Record<string, string[]>>({});
  const [revoked, setRevoked] = useState<RevokedSkill[]>([]);
  const [installedLoading, setInstalledLoading] = useState(true);
  const [loadError, setLoadError] = useState("");

  // بيانات تبويب «الكتالوج»
  const [catalog, setCatalog] = useState<SkillSummary[]>([]);
  const [catalogErrors, setCatalogErrors] = useState<Record<string, string[]>>({});
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [catalogLoadError, setCatalogLoadError] = useState("");
  const [catalogQuery, setCatalogQuery] = useState("");
  const [catalogCategory, setCatalogCategory] = useState("all");
  const [catalogStatus, setCatalogStatus] = useState("all");

  // تفاصيل المهارة والملفات
  const [detailOpen, setDetailOpen] = useState(false);
  const [detailTarget, setDetailTarget] = useState<SkillTarget | null>(null);
  const [detail, setDetail] = useState<SkillFull | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [files, setFiles] = useState<SkillFile[] | null>(null);
  const [filesReferences, setFilesReferences] = useState(0);
  const [filesLoading, setFilesLoading] = useState(false);
  const [filesError, setFilesError] = useState("");
  const [selectedFile, setSelectedFile] = useState<string | null>(null);
  const [showRaw, setShowRaw] = useState(false);
  const detailRequest = useRef(0);
  const improveReqRef = useRef(0);
  const versionsReqRef = useRef(0);
  const [improveTarget, setImproveTarget] = useState<SkillTarget | null>(null);
  const [improveLoading, setImproveLoading] = useState(false);
  const [improveError, setImproveError] = useState("");
  const [improveResult, setImproveResult] = useState<SkillImprovementResponse | null>(null);
  const [improveReason, setImproveReason] = useState("");
  const [improveReasonError, setImproveReasonError] = useState("");
  const [improveApproving, setImproveApproving] = useState(false);
  const [improveActivationError, setImproveActivationError] = useState("");
  const [improveActivationNotice, setImproveActivationNotice] = useState("");
  const [versionsTarget, setVersionsTarget] = useState<SkillTarget | null>(null);
  const [versions, setVersions] = useState<SkillVersion[]>([]);
  const [versionsLoading, setVersionsLoading] = useState(false);
  const [versionsError, setVersionsError] = useState("");
  const [rollbackOpen, setRollbackOpen] = useState(false);
  const [rollbackBusy, setRollbackBusy] = useState(false);
  const [rollbackError, setRollbackError] = useState("");

  // الإنشاء والإجراءات
  const [showForm, setShowForm] = useState(false);
  const [tools, setTools] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const [busyToggle, setBusyToggle] = useState<string | null>(null);
  const [toggleAction, setToggleAction] = useState<"enable" | "disable" | null>(null);
  const [installOpen, setInstallOpen] = useState(false);
  const [updatingTarget, setUpdatingTarget] = useState<SkillTarget | null>(null);

  const loadInstalled = useCallback(async (silent = false) => {
    if (!silent) setInstalledLoading(true);
    try {
      const data = await api.skills();
      const rawSkills = Array.isArray(data.skills) ? data.skills : [];
      const loadedRevokedRaw = (Array.isArray(data.revoked) ? data.revoked : []).filter(Boolean);
      const loadedRevoked = mergeRevokedWarnings(loadedRevokedRaw, rawSkills);
      const revokedNameSet = new Set(loadedRevoked.map((entry) => entry.name).filter(Boolean));
      const loadedSkills = dedupeSkills(rawSkills).filter((skill) => (
        skill.revoked !== true && !revokedNameSet.has(skill.name)
      ));
      const rawErrors = normalizeErrorMap(data.errors);
      const revokedListErrors = uniqueMessages([
        ...toMessages(data.revocation_errors),
        ...(rawErrors.revoked_skills || []),
      ]);
      const disabledListErrors = uniqueMessages([
        ...toMessages(data.disabled_errors),
        ...(rawErrors.disabled_skills || []),
      ]);
      const lockListErrors = uniqueMessages([
        ...toMessages(data.lock_errors),
        ...(rawErrors.skills_lock || []),
      ]);
      const mergedErrors: Record<string, string[]> = { ...rawErrors };
      delete mergedErrors.revoked_skills;
      delete mergedErrors.disabled_skills;
      delete mergedErrors.skills_lock;
      if (revokedListErrors.length > 0) mergedErrors.revoked_skills = revokedListErrors;
      if (disabledListErrors.length > 0) mergedErrors.disabled_skills = disabledListErrors;
      if (lockListErrors.length > 0) mergedErrors.skills_lock = lockListErrors;
      setSkills(loadedSkills);
      setErrors(mergedErrors);
      setRevoked(loadedRevoked);
      if (!silent) setLoadError("");
    } catch (e) {
      if (!silent) setLoadError((e as Error).message);
    } finally {
      if (!silent) setInstalledLoading(false);
    }
  }, []);

  const loadCatalog = useCallback(async (silent = false) => {
    if (!silent) setCatalogLoading(true);
    try {
      const data = await api.skillCatalog();
      const rawItems = Array.isArray(data.skills) ? data.skills : [];
      const prepared = rawItems.map((entry) => {
        const reason = typeof entry.revocation_reason === "string" ? entry.revocation_reason.trim() : "";
        return reason ? { ...entry, revoked: true, revocation_reason: reason } : entry;
      });
      const deduped = dedupeSkills(prepared);
      const revokedReasons = new Map<string, string>();
      for (const entry of deduped) {
        if (entry.revoked !== true) continue;
        const reason = typeof entry.revocation_reason === "string" ? entry.revocation_reason.trim() : "";
        if (!revokedReasons.has(entry.name) || (!revokedReasons.get(entry.name) && reason)) {
          revokedReasons.set(entry.name, reason);
        }
      }
      // أي نسخة أخرى بنفس الاسم تُعتبر مسحوبة أيضاً (السحب بالاسم عالمي في KAI)
      // وتبقى تنبيهات السحب ظاهرة بلا إجراءات.
      const items = deduped.map((entry) => {
        if (entry.revoked === true) return entry;
        const reason = revokedReasons.get(entry.name);
        return reason !== undefined
          ? { ...entry, revoked: true, revocation_reason: reason, enabled: false }
          : entry;
      });
      const rawErrors = normalizeErrorMap(data.errors);
      const revokedListErrors = uniqueMessages([
        ...toMessages(data.revocation_errors),
        ...(rawErrors.revoked_skills || []),
      ]);
      const mergedErrors: Record<string, string[]> = { ...rawErrors };
      delete mergedErrors.revoked_skills;
      if (revokedListErrors.length > 0) mergedErrors.revoked_skills = revokedListErrors;
      setCatalog(items);
      setCatalogErrors(mergedErrors);
      if (!silent) setCatalogLoadError("");
    } catch (e) {
      if (!silent) setCatalogLoadError((e as Error).message);
    } finally {
      if (!silent) setCatalogLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadInstalled();
    void loadCatalog();
    api.tools().then((d) => setTools(d.tools.map((x) => x.name))).catch(() => undefined);
  }, [loadInstalled, loadCatalog]);

  useEffect(() => () => {
    detailRequest.current += 1;
    improveReqRef.current += 1;
    versionsReqRef.current += 1;
  }, []);

  const refreshAll = useCallback(async () => {
    await Promise.all([loadInstalled(), loadCatalog()]);
  }, [loadInstalled, loadCatalog]);

  const loadFiles = useCallback((name: string, requestId = detailRequest.current, path?: string) => {
    setFilesLoading(true);
    setFilesError("");
    setSelectedFile(null);
    try {
      (path ? api.skillFiles(name, path) : api.skillFiles(name))
        .then((data) => {
          if (requestId !== detailRequest.current) return;
          setFiles(Array.isArray(data.files) ? data.files : []);
          setFilesReferences(typeof data.references_count === "number" ? data.references_count : 0);
        })
        .catch((e) => {
          if (requestId !== detailRequest.current) return;
          setFilesError((e as Error).message);
        })
        .finally(() => {
          if (requestId !== detailRequest.current) return;
          setFilesLoading(false);
        });
    } catch (e) {
      if (requestId !== detailRequest.current) return;
      setFilesError((e as Error).message);
      setFilesLoading(false);
    }
  }, []);

  const openDetail = useCallback((target: SkillTarget) => {
    const requestId = ++detailRequest.current;
    setDetailOpen(true);
    setDetailTarget(target);
    setDetail(null);
    setDetailError("");
    setDetailLoading(true);
    setFiles(null);
    setFilesReferences(0);
    setFilesError("");
    setFilesLoading(true);
    setSelectedFile(null);
    setShowRaw(false);
    (target.path ? api.skill(target.name, target.path) : api.skill(target.name))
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
    loadFiles(target.name, requestId, target.path);
  }, [loadFiles]);

  const closeDetail = useCallback(() => {
    detailRequest.current += 1;
    setDetailOpen(false);
    setDetailLoading(false);
    setDetailError("");
    setFilesLoading(false);
    setFilesError("");
  }, []);

  const closeDetailForAction = useCallback(() => {
    if (!detailOpen) return;
    detailRequest.current += 1;
    setDetailOpen(false);
    setDetailLoading(false);
    setFilesLoading(false);
  }, [detailOpen]);

  const openImprove = useCallback(async (target: SkillTarget) => {
    if (busyToggle !== null) return;
    closeDetailForAction();
    const requestId = ++improveReqRef.current;
    setImproveTarget(target);
    setImproveLoading(true);
    setImproveError("");
    setImproveResult(null);
    setImproveReason("");
    setImproveReasonError("");
    setImproveApproving(false);
    setImproveActivationError("");
    setImproveActivationNotice("");
    try {
      if (typeof api.improveSkill !== "function") throw new Error(t("errorOccurred"));
      const res = await api.improveSkill(target.name);
      if (requestId !== improveReqRef.current) return;
      if (!res || !res.draft || !Number.isFinite(Number(res.draft.id))) {
        throw new Error(t("skillImproveDraftMissing"));
      }
      setImproveResult({
        ...res,
        draft: { ...res.draft, id: Number(res.draft.id), diff: res.diff ?? res.draft.diff ?? "" },
        diff: res.diff ?? res.draft.diff ?? "",
      });
    } catch (e) {
      if (requestId !== improveReqRef.current) return;
      setImproveError((e as Error).message || t("skillImproveFailed"));
    } finally {
      if (requestId === improveReqRef.current) setImproveLoading(false);
    }
  }, [busyToggle, closeDetailForAction, t]);

  const closeImprove = useCallback(() => {
    if (improveApproving) return;
    improveReqRef.current += 1;
    setImproveTarget(null);
    setImproveLoading(false);
    setImproveError("");
    setImproveResult(null);
    setImproveReason("");
    setImproveReasonError("");
    setImproveActivationError("");
    setImproveActivationNotice("");
  }, [improveApproving]);

  const approveImprovement = async () => {
    if (!improveResult || improveApproving) return;
    const reason = improveReason.trim();
    if (!reason) {
      setImproveReasonError(t("skillImproveReasonRequired"));
      return;
    }
    setImproveReasonError("");
    setImproveActivationError("");
    setImproveActivationNotice("");
    setImproveApproving(true);
    try {
      if (typeof api.approveSkillDraft !== "function") throw new Error(t("errorOccurred"));
      const res: SkillDraftDecisionResponse = await api.approveSkillDraft(improveResult.draft.id, reason);
      const activation = res?.activation;
      if (activation && activation.ok === false) {
        setImproveActivationError(activation.error || t("skillImproveActivationFailed"));
        notify(activation.error || t("skillImproveActivationFailed"), true);
      } else {
        const skill = activation?.skill && typeof activation.skill === "object" ? activation.skill as Record<string, unknown> : null;
        const name = typeof skill?.name === "string" ? skill.name : improveResult.skill;
        const version = typeof skill?.version === "string" ? skill.version : "";
        setImproveActivationNotice(version ? `${t("skillImproveApproved")} (${name} v${version})` : `${t("skillImproveApproved")} (${name})`);
        notify(t("skillImproveApproved"));
        if (skill && improveTarget) {
          const updated = skill as unknown as SkillSummary;
          setSkills((prev) => prev.map((item) => item.name === name ? { ...item, ...updated } : item));
          setCatalog((prev) => prev.map((item) => item.name === name ? { ...item, ...updated } : item));
        }
        await Promise.all([loadInstalled(true), loadCatalog(true)]);
      }
    } catch (e) {
      const message = (e as Error).message || t("skillImproveFailed");
      setImproveActivationError(message);
      notify(message, true);
    } finally {
      setImproveApproving(false);
    }
  };

  const openVersions = useCallback(async (target: SkillTarget) => {
    if (busyToggle !== null) return;
    closeDetailForAction();
    const requestId = ++versionsReqRef.current;
    setVersionsTarget(target);
    setVersionsLoading(true);
    setVersionsError("");
    setVersions([]);
    setRollbackOpen(false);
    setRollbackError("");
    try {
      if (typeof api.skillVersions !== "function") throw new Error(t("errorOccurred"));
      const res = await api.skillVersions(target.name);
      if (requestId !== versionsReqRef.current) return;
      setVersions(Array.isArray(res?.versions) ? res.versions.map(normalizeVersion).filter((v): v is SkillVersion => v !== null) : []);
    } catch (e) {
      if (requestId !== versionsReqRef.current) return;
      setVersionsError((e as Error).message || t("errorOccurred"));
    } finally {
      if (requestId === versionsReqRef.current) setVersionsLoading(false);
    }
  }, [busyToggle, closeDetailForAction, t]);

  const closeVersions = useCallback(() => {
    if (rollbackBusy) return;
    versionsReqRef.current += 1;
    setVersionsTarget(null);
    setVersionsLoading(false);
    setVersionsError("");
    setVersions([]);
    setRollbackOpen(false);
    setRollbackError("");
  }, [rollbackBusy]);

  const reloadVersions = useCallback(async (name: string) => {
    if (typeof api.skillVersions !== "function") return;
    try {
      const res = await api.skillVersions(name);
      setVersions(Array.isArray(res?.versions) ? res.versions.map(normalizeVersion).filter((v): v is SkillVersion => v !== null) : []);
    } catch (e) {
      setVersionsError((e as Error).message || t("errorOccurred"));
    }
  }, []);

  const confirmRollback = async () => {
    if (!versionsTarget || rollbackBusy) return;
    setRollbackBusy(true);
    setRollbackError("");
    try {
      if (typeof api.rollbackSkill !== "function") throw new Error(t("errorOccurred"));
      const res: SkillRollbackResponse = await api.rollbackSkill(versionsTarget.name);
      const restored = res?.skill;
      if (restored && restored.name) {
        setSkills((prev) => prev.map((item) => item.name === restored.name ? { ...item, ...restored } : item));
        setCatalog((prev) => prev.map((item) => item.name === restored.name ? { ...item, ...restored } : item));
      }
      notify(t("skillRollbackDone"));
      setRollbackOpen(false);
      await reloadVersions(versionsTarget.name);
      await Promise.all([loadInstalled(true), loadCatalog(true)]);
    } catch (e) {
      const message = (e as Error).message || t("skillRollbackFailed");
      setRollbackError(message);
      notify(message, true);
    } finally {
      setRollbackBusy(false);
    }
  };

  const startUpdate = useCallback((target: SkillTarget) => {
    if (busyToggle !== null || updatingTarget !== null) return;
    closeDetailForAction();
    setUpdatingTarget(target);
  }, [busyToggle, updatingTarget, closeDetailForAction]);

  const openInstall = useCallback(() => {
    closeDetailForAction();
    setInstallOpen(true);
  }, [closeDetailForAction]);

  const handleInstalled = useCallback(() => {
    void loadInstalled(true);
    void loadCatalog(true);
  }, [loadInstalled, loadCatalog]);

  const handleUpdated = useCallback((result: SkillMutationResult, target?: SkillTarget) => {
    const updated = result.skill;
    const updatedKey = updated ? skillIdentity(updated) : "";
    if (updated?.name) {
      const updatedPath = realSkillPath(updated);
      const matches = (item: SkillSummary) => {
        if (target && skillIdentity(item) === target.key) return true;
        if (updatedKey && skillIdentity(item) === updatedKey) return true;
        return !updatedPath && item.name === updated.name;
      };
      setSkills((prev) => prev.map((skill) => (
        matches(skill)
          ? { ...skill, ...updated, enabled: skill.enabled, disabled: skill.disabled }
          : skill
      )));
      setCatalog((prev) => prev.map((entry) => (
        matches(entry)
          ? { ...entry, ...updated, builtin: entry.builtin, installed: entry.installed, managed: entry.managed }
          : entry
      )));
      setDetail((prev) => {
        if (!prev) return prev;
        const matchTarget = target ? (detailTarget?.key === target.key || skillIdentity(prev) === target.key)
          : (skillIdentity(prev) === updatedKey || prev.name === updated.name);
        return matchTarget ? { ...prev, ...updated } : prev;
      });
    }
    void loadInstalled(true);
    void loadCatalog(true);
  }, [loadInstalled, loadCatalog, detailTarget]);

  const toggleSkill = async (skill: SkillSummary | SkillFull, target?: SkillTarget) => {
    if (skill.revoked === true || busyToggle !== null) return;
    const name = target?.name || skill.name;
    const targetKey = target?.key || skillIdentity(skill);
    const targetPath = target?.path;
    const currentlyEnabled = isSkillEnabled(skill);
    const nextEnabled = !currentlyEnabled;
    const previousSkills = skills;
    const previousCatalog = catalog;
    const previousDetail = detail && (detailTarget?.key === targetKey || skillIdentity(detail) === targetKey)
      ? detail : null;
    const matches = (item: SkillSummary) => skillIdentity(item) === targetKey;
    setBusyToggle(targetKey);
    setToggleAction(nextEnabled ? "enable" : "disable");
    setSkills((prev) => prev.map((item) => (
      matches(item) ? { ...item, enabled: nextEnabled, disabled: !nextEnabled } : item
    )));
    setCatalog((prev) => prev.map((item) => (
      matches(item) ? { ...item, enabled: nextEnabled, disabled: !nextEnabled } : item
    )));
    if (previousDetail) {
      setDetail((prev) => (prev ? { ...prev, enabled: nextEnabled, disabled: !nextEnabled } : prev));
    }
    try {
      const res = nextEnabled
        ? (targetPath ? await api.enableSkill(name, targetPath) : await api.enableSkill(name))
        : (targetPath ? await api.disableSkill(name, targetPath) : await api.disableSkill(name));
      setSkills((prev) => prev.map((item) => (
        matches(item)
          ? { ...item, ...(res.skill || {}), enabled: res.enabled, disabled: res.disabled }
          : item
      )));
      setCatalog((prev) => prev.map((item) => (
        matches(item) ? { ...item, enabled: res.enabled, disabled: res.disabled } : item
      )));
      if (previousDetail) {
        setDetail((prev) => (prev
          ? { ...prev, ...(res.skill || {}), enabled: res.enabled, disabled: res.disabled }
          : prev));
      }
      notify(nextEnabled ? t("skillEnabledToast") : t("skillDisabledToast"));
    } catch (e) {
      const message = (e as Error).message || t("errorOccurred");
      setSkills(previousSkills);
      setCatalog(previousCatalog);
      if (previousDetail) setDetail(previousDetail);
      notify(message, true);
    } finally {
      setBusyToggle(null);
      setToggleAction(null);
    }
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
      await Promise.all([loadInstalled(true), loadCatalog(true)]);
    } catch (e) { notify((e as Error).message, true); } finally { setBusy(false); }
  };

  const toggleTool = (name: string) => {
    const list = form.tools.split(",").map((x) => x.trim()).filter(Boolean);
    const next = list.includes(name) ? list.filter((x) => x !== name) : [...list, name];
    setForm({ ...form, tools: next.join(", ") });
  };

  const remove = async (target: SkillTarget) => {
    if (!window.confirm(`${t("deleteSkillConfirm")} ${target.name}`)) return;
    try {
      if (target.path) await api.deleteSkill(target.name, target.path);
      else await api.deleteSkill(target.name);
      if (detailTarget?.key === target.key) closeDetail();
      await Promise.all([loadInstalled(true), loadCatalog(true)]);
      notify(t("saved"));
    } catch (e) { notify((e as Error).message, true); }
  };

  const selectedTools = form.tools.split(",").map((x) => x.trim()).filter(Boolean);
  const improvingRow = improveTarget && improveLoading ? improveTarget.key : null;
  const versionsSummary = versionsTarget
    ? [...skills, ...catalog].find((item) => item.name === versionsTarget.name && (item.path === versionsTarget.path || !versionsTarget.path))
      || [...skills, ...catalog].find((item) => item.name === versionsTarget.name)
    : null;
  const versionsBuiltin = versionsSummary ? isBuiltinSkill(versionsSummary) : false;

  const revokedNames = useMemo(() => new Set(revoked.map((entry) => entry.name).filter(Boolean)), [revoked]);
  const ambiguousNames = useMemo(() => ambiguousSkillNames([...skills, ...catalog]), [skills, catalog]);
  const detailName = detailTarget?.name || "";
  const installedErrors = useMemo(() => splitSkillErrors(errors, revokedNames), [errors, revokedNames]);
  const catalogRevokedNames = useMemo(
    () => new Set(catalog.filter((entry) => entry.revoked).map((entry) => entry.name)),
    [catalog],
  );
  const catalogErrorParts = useMemo(
    () => splitSkillErrors(catalogErrors, catalogRevokedNames),
    [catalogErrors, catalogRevokedNames],
  );
  const managedNames = useMemo(
    () => new Set(catalog.filter((entry) => entry.managed).map((entry) => entry.name)),
    [catalog],
  );

  const hasInstalledContent = skills.length > 0
    || revoked.length > 0
    || installedErrors.skillErrors.length > 0
    || installedErrors.warnings.length > 0;

  const categories = useMemo(() => {
    const found = new Set<string>();
    for (const entry of catalog) {
      const category = categoryOf(entry);
      if (category) found.add(category);
    }
    return Array.from(found).sort((a, b) => a.localeCompare(b, "ar"));
  }, [catalog]);
  const hasUncategorized = useMemo(() => catalog.some((entry) => !categoryOf(entry)), [catalog]);

  const filteredCatalog = useMemo(() => {
    const query = catalogQuery.trim().toLowerCase();
    return catalog.filter((entry) => {
      const category = categoryOf(entry);
      if (catalogCategory === "__none" && category) return false;
      if (catalogCategory !== "all" && catalogCategory !== "__none" && category !== catalogCategory) return false;
      if (catalogStatus !== "all" && catalogStatusKey(entry) !== catalogStatus) return false;
      if (!query) return true;
      const haystack = [
        entry.name, entry.description, category,
        ...(entry.tags || []), ...(entry.tools || []),
      ].join(" ").toLowerCase();
      return haystack.includes(query);
    });
  }, [catalog, catalogQuery, catalogCategory, catalogStatus]);
  const catalogHasFilters = Boolean(catalogQuery.trim()) || catalogCategory !== "all" || catalogStatus !== "all";
  const clearCatalogFilters = () => {
    setCatalogQuery("");
    setCatalogCategory("all");
    setCatalogStatus("all");
  };

  const detailEnabled = detail ? isSkillEnabled(detail) : false;
  const detailCategory = detail ? categoryOf(detail) : "";
  const detailSource = detail ? sourceInfo(detail) : null;
  const detailRawSource = (detail?.source || "").trim();
  const detailBuiltin = detail ? isBuiltinSkill(detail) : false;
  const detailManaged = detail ? managedNames.has(detail.name) : false;
  const detailToggling = Boolean(detailTarget && busyToggle === detailTarget.key);
  const detailActionIsDisable = detailToggling ? toggleAction === "disable" : detailEnabled;
  const detailToggleLabel = detailToggling
    ? (toggleAction === "enable" ? t("skillEnabling") : t("skillDisabling"))
    : (detailEnabled ? t("skillToggleDisable") : t("skillToggleEnable"));
  const selectedFileObj = files?.find((file) => file.path === selectedFile) || null;

  const kindLabel = (kind: string): string => {
    switch (kind) {
      case "references": return t("skillFileKindReference");
      case "templates": return t("skillFileKindTemplate");
      case "assets": return t("skillFileKindAsset");
      case "scripts": return t("skillFileKindScript");
      default: return kind || t("skillFileKindUnknown");
    }
  };

  const onTabKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
    e.preventDefault();
    const next = e.key === "Home"
      ? "installed"
      : e.key === "End"
        ? "catalog"
        : (activeTab === "installed" ? "catalog" : "installed");
    setActiveTab(next);
    window.document.getElementById(`skills-tab-${next}`)?.focus();
  };

  const detailTitle = (
    <span className="skill-modal-title">
      <span>{t("skillDetailsTitle")}:</span>
      <span className="mono">{detailName}</span>
      {detail && <span className="badge mono">v{detail.version}</span>}
    </span>
  );

  return (
    <div className="panel-scroll">
      <div className="panel-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <h1 className="panel-title">{t("skills")}</h1>
            <p className="panel-sub">{t("createSkillHint")}</p>
          </div>
          <div className="panel-actions">
            <button
              type="button"
              className="btn"
              onClick={() => { void refreshAll(); }}
              disabled={installedLoading || catalogLoading}
              aria-label={t("refresh")}
            >
              <RefreshCw size={15} className={installedLoading || catalogLoading ? "spin" : ""} aria-hidden="true" /> {t("refresh")}
            </button>
            <button type="button" className="btn" onClick={openInstall}>
              <Download size={15} aria-hidden="true" /> {t("skillInstallOpen")}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => { setActiveTab("installed"); setShowForm((v) => !v); }}
              aria-expanded={showForm && activeTab === "installed"}
            >
              <Plus size={16} aria-hidden="true" /> {t("createSkill")}
            </button>
          </div>
        </div>

        <div className="skill-tabs" role="tablist" aria-label={t("skills")} onKeyDown={onTabKeyDown}>
          <button
            type="button"
            role="tab"
            id="skills-tab-installed"
            aria-selected={activeTab === "installed"}
            aria-controls="skills-panel-installed"
            tabIndex={activeTab === "installed" ? 0 : -1}
            className={`skill-tab ${activeTab === "installed" ? "active" : ""}`}
            onClick={() => setActiveTab("installed")}
          >
            {t("skillTabInstalled")} <span className="badge">{skills.length}</span>
          </button>
          <button
            type="button"
            role="tab"
            id="skills-tab-catalog"
            aria-selected={activeTab === "catalog"}
            aria-controls="skills-panel-catalog"
            tabIndex={activeTab === "catalog" ? 0 : -1}
            className={`skill-tab ${activeTab === "catalog" ? "active" : ""}`}
            onClick={() => setActiveTab("catalog")}
          >
            {t("skillTabCatalog")} <span className="badge">{catalog.length}</span>
          </button>
        </div>

        <div
          id="skills-panel-installed"
          role="tabpanel"
          aria-labelledby="skills-tab-installed"
          hidden={activeTab !== "installed"}
        >
          {activeTab === "installed" && (
            <>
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

              {installedLoading && !hasInstalledContent ? (
                <SkeletonCards count={3} lines={2} />
              ) : (
                <>
                  {loadError && (
                    <div className="skill-load-error">
                      <ErrorState message={loadError} onRetry={() => { void loadInstalled(); }} />
                    </div>
                  )}

                  {!hasInstalledContent && !loadError && (
                    <div className="empty-state">
                      <BookOpen size={28} aria-hidden="true" />
                      <strong>{t("skillsEmpty")}</strong>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={() => { setActiveTab("installed"); setShowForm(true); }}
                      >
                        <Plus size={14} aria-hidden="true" /> {t("createSkill")}
                      </button>
                    </div>
                  )}

                  <SystemWarnings warnings={installedErrors.warnings} />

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
                        {revoked.map((entry) => {
                          const versions = Array.isArray(entry.versions) ? entry.versions : [];
                          const targetLabel = revokedTargetLabel(entry);
                          const sources = [...(entry.repos || []), ...(entry.urls || [])];
                          return (
                            <article key={revokedWarningKey(entry)} className="card skill-card skill-card-revoked">
                              <div className="skill-card-head">
                                <Ban size={17} color="var(--danger)" aria-hidden="true" />
                                <h3 className="skill-card-title mono" dir="auto">
                                  {entry.name?.trim() ? entry.name : t("skillSourceRevocationTitle")}
                                </h3>
                                <span className="badge badge-danger">{t("skillRevokedBadge")}</span>
                              </div>
                              {!entry.name?.trim() && sources.length > 0 && (
                                <div className="skill-revoked-sources">
                                  <span className="skill-reason-label">{t("skillRevokedSourceLabel")}</span>
                                  <div className="skill-chip-row">
                                    {sources.map((source) => (
                                      <span key={source} className="badge mono" dir="ltr">{source}</span>
                                    ))}
                                  </div>
                                </div>
                              )}
                              {targetLabel && entry.name?.trim() && sources.length > 0 && (
                                <div className="skill-revoked-sources">
                                  <span className="skill-reason-label">{t("skillRevokedSourceLabel")}</span>
                                  <div className="skill-chip-row">
                                    {sources.map((source) => (
                                      <span key={source} className="badge mono" dir="ltr">{source}</span>
                                    ))}
                                  </div>
                                </div>
                              )}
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

                  <ErrorCards entries={installedErrors.skillErrors} />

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
                          const enabled = isSkillEnabled(s);
                          const builtin = isBuiltinSkill(s);
                          const managed = managedNames.has(s.name);
                          const target = targetForSkill(s, ambiguousNames);
                          const rowKey = target.key;
                          const realPath = realSkillPath(s);
                          const showPath = ambiguousNames.has(s.name) && Boolean(realPath);
                          const toggling = busyToggle === rowKey;
                          const actionIsDisable = toggling ? toggleAction === "disable" : enabled;
                          const pendingToggleLabel = toggleAction === "enable" ? t("skillEnabling") : t("skillDisabling");
                          const toggleLabel = toggling
                            ? pendingToggleLabel
                            : (enabled ? t("skillToggleDisable") : t("skillToggleEnable"));
                          return (
                            <article key={rowKey} className={`card skill-card ${!enabled ? "skill-card-disabled" : ""}`}>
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
                                {!enabled && (
                                  <span className="badge badge-warn">
                                    <PowerOff size={11} aria-hidden="true" /> {t("skillDisabledBadge")}
                                  </span>
                                )}
                              </div>
                              <p className="skill-card-desc" dir="auto">{s.description}</p>
                              {showPath && (
                                <div className="skill-path-note">
                                  <FolderOpen size={13} aria-hidden="true" />
                                  <span>{t("skillPathLabel")}: <bdi className="mono" dir="ltr">{realPath}</bdi></span>
                                </div>
                              )}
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
                                  onClick={() => { void toggleSkill(s, target); }}
                                  disabled={busyToggle !== null}
                                  aria-busy={toggling}
                                  aria-label={`${toggleLabel}: ${s.name}`}
                                >
                                  {toggling ? <Spinner /> : actionIsDisable
                                    ? <PowerOff size={13} aria-hidden="true" />
                                    : <Power size={13} aria-hidden="true" />}
                                  {toggleLabel}
                                </button>
                                {managed && (
                                  <button
                                    type="button"
                                    className="btn btn-sm"
                                    onClick={() => startUpdate(target)}
                                    disabled={busyToggle !== null || updatingTarget !== null}
                                    aria-label={`${t("skillUpdate")}: ${s.name}`}
                                  >
                                    {updatingTarget?.key === rowKey ? <Spinner /> : <RefreshCw size={13} aria-hidden="true" />}
                                    {updatingTarget?.key === rowKey ? t("skillUpdating") : t("skillUpdate")}
                                  </button>
                                )}
                                <button
                                  type="button"
                                  className="btn btn-sm"
                                  onClick={() => openDetail(target)}
                                  aria-label={`${t("showDetails")}: ${s.name}`}
                                >
                                  {t("showDetails")}
                                </button>
                                {!builtin && typeof api.improveSkill === "function" && (
                                  <button
                                    type="button"
                                    className="btn btn-sm"
                                    onClick={() => { void openImprove(target); }}
                                    disabled={busyToggle !== null || improvingRow === rowKey}
                                    aria-label={`${t("skillImprove")}: ${s.name}`}
                                    title={t("skillImprove")}
                                  >
                                    {improvingRow === rowKey ? <Spinner /> : <Sparkles size={13} aria-hidden="true" />}
                                    {t("skillImprove")}
                                  </button>
                                )}
                                {typeof api.skillVersions === "function" && (
                                  <button
                                    type="button"
                                    className="btn btn-sm"
                                    onClick={() => { void openVersions(target); }}
                                    disabled={busyToggle !== null}
                                    aria-label={`${t("skillVersions")}: ${s.name}`}
                                    title={t("skillVersions")}
                                  >
                                    <HistoryIcon size={13} aria-hidden="true" />
                                    {t("skillVersions")}
                                  </button>
                                )}
                                {!builtin && (
                                  <button
                                    type="button"
                                    className="btn btn-sm btn-danger btn-icon"
                                    onClick={() => { void remove(target); }}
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
            </>
          )}
        </div>

        <div
          id="skills-panel-catalog"
          role="tabpanel"
          aria-labelledby="skills-tab-catalog"
          hidden={activeTab !== "catalog"}
        >
          {activeTab === "catalog" && (
            <>
              {catalogLoading && catalog.length === 0 ? (
                <SkeletonCards count={3} lines={2} />
              ) : catalogLoadError && catalog.length === 0 ? (
                <div className="skill-load-error">
                  <ErrorState message={catalogLoadError} onRetry={() => { void loadCatalog(); }} />
                </div>
              ) : (
                <>
                  {catalogLoadError && (
                    <div className="skill-load-error">
                      <ErrorState message={catalogLoadError} onRetry={() => { void loadCatalog(); }} />
                    </div>
                  )}

                  {catalog.length === 0 && !catalogLoadError ? (
                    <div className="empty-state">
                      <Download size={28} aria-hidden="true" />
                      <strong>{t("skillCatalogEmpty")}</strong>
                      <button type="button" className="btn btn-primary btn-sm" onClick={openInstall}>
                        <Download size={14} aria-hidden="true" /> {t("skillInstallOpen")}
                      </button>
                    </div>
                  ) : (
                    <>
                      <div className="skill-catalog-toolbar">
                        <div className="skill-search-wrap">
                          <input
                            className="input"
                            style={{ paddingInlineStart: "2.1rem" }}
                            placeholder={t("skillCatalogSearch")}
                            aria-label={t("skillCatalogSearch")}
                            value={catalogQuery}
                            onChange={(e) => setCatalogQuery(e.target.value)}
                            dir="auto"
                          />
                          <Search size={15} aria-hidden="true" className="skill-search-icon" />
                        </div>
                        <select
                          className="select skill-filter-select"
                          aria-label={t("skillCategory")}
                          value={catalogCategory}
                          onChange={(e) => setCatalogCategory(e.target.value)}
                        >
                          <option value="all">{t("skillAllCategories")}</option>
                          {categories.map((category) => (
                            <option key={category} value={category} dir="auto">{category}</option>
                          ))}
                          {hasUncategorized && <option value="__none">{t("skillUncategorized")}</option>}
                        </select>
                        <select
                          className="select skill-filter-select"
                          aria-label={t("skillFilterStatus")}
                          value={catalogStatus}
                          onChange={(e) => setCatalogStatus(e.target.value)}
                        >
                          <option value="all">{t("skillAllStatuses")}</option>
                          <option value="builtin">{t("builtin")}</option>
                          <option value="installed">{t("skillInstalledBadge")}</option>
                          <option value="disabled">{t("skillDisabledBadge")}</option>
                          <option value="revoked">{t("skillRevokedBadge")}</option>
                        </select>
                        {catalogHasFilters && (
                          <button type="button" className="btn btn-sm" onClick={clearCatalogFilters}>
                            {t("skillClearFilters")}
                          </button>
                        )}
                        <span className="badge">{filteredCatalog.length} / {catalog.length}</span>
                      </div>

                      <SystemWarnings warnings={catalogErrorParts.warnings} />
                      <ErrorCards entries={catalogErrorParts.skillErrors} />

                      {filteredCatalog.length === 0 ? (
                        <div className="empty-state">
                          <Search size={26} aria-hidden="true" />
                          <strong>{t("noSearchResults")}</strong>
                          {catalogHasFilters && (
                            <button type="button" className="btn btn-sm" onClick={clearCatalogFilters}>
                              {t("skillClearFilters")}
                            </button>
                          )}
                        </div>
                      ) : (
                        <div className="skill-grid" style={{ marginTop: "0.9rem" }}>
                          {filteredCatalog.map((entry) => {
                            const category = categoryOf(entry);
                            const installed = Boolean(entry.installed && !entry.builtin);
                            const disabled = Boolean(entry.disabled) && !entry.revoked;
                            const canInstallHere = !entry.builtin && !entry.installed && !entry.revoked;
                            const target = targetForSkill(entry, ambiguousNames);
                            const realPath = realSkillPath(entry);
                            const showPath = !entry.revoked && ambiguousNames.has(entry.name) && Boolean(realPath);
                            return (
                              <article key={catalogRowKey(entry)} className={`card skill-card ${entry.revoked ? "skill-card-revoked" : ""} ${entry.disabled ? "skill-card-disabled" : ""}`}>
                                <div className="skill-card-head">
                                  <FileText size={17} color="var(--accent)" aria-hidden="true" />
                                  <h3 className="skill-card-title mono">{entry.name}</h3>
                                  <span className="badge mono">v{entry.version}</span>
                                </div>
                                <div className="skill-chip-row">
                                  <SourceBadge skill={entry} />
                                  {installed && (
                                    <span className="badge badge-ok">
                                      <Download size={11} aria-hidden="true" /> {t("skillInstalledBadge")}
                                    </span>
                                  )}
                                  {disabled && (
                                    <span className="badge badge-warn">
                                      <PowerOff size={11} aria-hidden="true" /> {t("skillDisabledBadge")}
                                    </span>
                                  )}
                                  {entry.revoked && (
                                    <span className="badge badge-danger">
                                      <Ban size={11} aria-hidden="true" /> {t("skillRevokedBadge")}
                                    </span>
                                  )}
                                  {category && (
                                    <span className="badge">
                                      <Tag size={11} aria-hidden="true" /><span dir="auto">{category}</span>
                                    </span>
                                  )}
                                </div>
                                <p className="skill-card-desc" dir="auto">{entry.description}</p>
                                {showPath && (
                                  <div className="skill-path-note">
                                    <FolderOpen size={13} aria-hidden="true" />
                                    <span>{t("skillPathLabel")}: <bdi className="mono" dir="ltr">{realPath}</bdi></span>
                                  </div>
                                )}
                                {entry.tags && entry.tags.length > 0 && (
                                  <div className="skill-chip-row">
                                    {entry.tags.slice(0, 4).map((tag) => (
                                      <span key={tag} className="badge" dir="auto">{tag}</span>
                                    ))}
                                    {entry.tags.length > 4 && <span className="badge mono">+{entry.tags.length - 4}</span>}
                                  </div>
                                )}
                                {entry.revoked && (
                                  <div className="skill-reason">
                                    <span className="skill-reason-label">{t("skillRevocationReason")}</span>
                                    <p className="skill-reason-text" dir="auto">{entry.revocation_reason?.trim() ? entry.revocation_reason : "—"}</p>
                                  </div>
                                )}
                                <div className="skill-actions">
                                  {!entry.revoked && (
                                    <button
                                      type="button"
                                      className="btn btn-sm"
                                      onClick={() => openDetail(target)}
                                      aria-label={`${t("showDetails")}: ${entry.name}`}
                                    >
                                      {t("showDetails")}
                                    </button>
                                  )}
                                  {canInstallHere && (
                                    <button type="button" className="btn btn-sm btn-primary" onClick={openInstall}>
                                      <Download size={13} aria-hidden="true" /> {t("skillInstallSubmit")}
                                    </button>
                                  )}
                                </div>
                              </article>
                            );
                          })}
                        </div>
                      )}
                    </>
                  )}
                </>
              )}
            </>
          )}
        </div>
      </div>

      <Modal
        open={detailOpen}
        title={detailTitle}
        onClose={closeDetail}
        maxWidth={720}
      >
        {detailLoading ? (
          <div className="skill-detail-loading" role="status" aria-live="polite">
            <Spinner />
            <span>{t("skillDetailLoading")}</span>
          </div>
        ) : detailError ? (
          <ErrorState message={detailError} onRetry={() => { if (detailTarget) openDetail(detailTarget); }} />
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
              {!detailEnabled && (
                <span className="badge badge-warn">
                  <PowerOff size={11} aria-hidden="true" /> {t("skillDisabledBadge")}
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

            <div className="skill-actions">
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => { if (detailTarget) void toggleSkill(detail, detailTarget); }}
                disabled={busyToggle !== null || !detailTarget}
                aria-busy={detailToggling}
                aria-label={`${detailToggleLabel}: ${detail.name}`}
              >
                {detailToggling ? <Spinner /> : detailActionIsDisable
                  ? <PowerOff size={13} aria-hidden="true" />
                  : <Power size={13} aria-hidden="true" />}
                {detailToggleLabel}
              </button>
              {detailManaged && (
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => { if (detailTarget) startUpdate(detailTarget); }}
                  disabled={busyToggle !== null || updatingTarget !== null || !detailTarget}
                  aria-label={`${t("skillUpdate")}: ${detail.name}`}
                >
                  <RefreshCw size={13} aria-hidden="true" /> {t("skillUpdate")}
                </button>
              )}
              {!detailBuiltin && typeof api.improveSkill === "function" && (
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => { if (detailTarget) void openImprove(detailTarget); }}
                  disabled={busyToggle !== null || !detailTarget}
                  aria-label={`${t("skillImprove")}: ${detail.name}`}
                >
                  <Sparkles size={13} aria-hidden="true" /> {t("skillImprove")}
                </button>
              )}
              {typeof api.skillVersions === "function" && (
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => { if (detailTarget) void openVersions(detailTarget); }}
                  disabled={busyToggle !== null || !detailTarget}
                  aria-label={`${t("skillVersions")}: ${detail.name}`}
                >
                  <HistoryIcon size={13} aria-hidden="true" /> {t("skillVersions")}
                </button>
              )}
              {!detailBuiltin && (
                <button
                  type="button"
                  className="btn btn-sm btn-danger"
                  onClick={() => { if (detailTarget) void remove(detailTarget); }}
                  disabled={busyToggle !== null || !detailTarget}
                  aria-label={`${t("delete")}: ${detail.name}`}
                >
                  <Trash2 size={13} aria-hidden="true" /> {t("delete")}
                </button>
              )}
            </div>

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
              <div className="skill-instructions-head">
                <h3 className="skill-detail-heading">{t("instructions")}</h3>
                <button
                  type="button"
                  className="btn btn-sm btn-ghost"
                  aria-pressed={showRaw}
                  onClick={() => setShowRaw((value) => !value)}
                >
                  {showRaw ? t("skillShowRendered") : t("skillRawContent")}
                </button>
              </div>
              {showRaw ? (
                detail.content?.trim() ? (
                  <pre className="skill-raw-content" dir="auto">{detail.content}</pre>
                ) : (
                  <div className="empty-state skill-instructions-empty">
                    <FileText size={24} aria-hidden="true" />
                    <strong>{t("skillNoRawContent")}</strong>
                  </div>
                )
              ) : detail.instructions.trim() ? (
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

            <section className="skill-files" aria-labelledby={`${uid}-files-heading`}>
              <div className="skill-instructions-head">
                <h3 id={`${uid}-files-heading`} className="skill-detail-heading">
                  <FolderOpen size={15} aria-hidden="true" style={{ verticalAlign: "-2px", marginInlineEnd: 5 }} />
                  {t("skillFilesTitle")}
                </h3>
                {files && (
                  <div className="skill-chip-row">
                    <span className="badge">{files.length} {t("skillFilesLabel")}</span>
                    {filesReferences > 0 && <span className="badge">{filesReferences} {t("skillReferencesLabel")}</span>}
                  </div>
                )}
              </div>

              {filesLoading ? (
                <div className="skill-detail-loading" role="status" aria-live="polite">
                  <Spinner />
                  <span>{t("skillFilesLoading")}</span>
                </div>
              ) : filesError ? (
                <ErrorState message={filesError} onRetry={() => loadFiles(detail.name)} />
              ) : !files || files.length === 0 ? (
                <div className="empty-state skill-instructions-empty">
                  <FolderOpen size={24} aria-hidden="true" />
                  <strong>{t("skillFilesEmpty")}</strong>
                </div>
              ) : (
                <div className="skill-files-body">
                  <ul className="skill-file-list">
                    {files.map((file) => (
                      <li key={file.path}>
                        <button
                          type="button"
                          className="skill-file-row"
                          aria-pressed={selectedFile === file.path}
                          onClick={() => setSelectedFile((prev) => (prev === file.path ? null : file.path))}
                        >
                          <FileText size={14} aria-hidden="true" />
                          <span className="mono skill-file-path" dir="ltr">{file.path}</span>
                          <span className="badge">{kindLabel(file.kind)}</span>
                          <span className="skill-file-size mono" dir="ltr">{formatBytes(file.size)}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                  {selectedFileObj && (
                    <div className="skill-file-viewer">
                      <div className="skill-file-viewer-head">
                        <strong className="mono" dir="ltr">{selectedFileObj.path}</strong>
                        <span className="badge">{kindLabel(selectedFileObj.kind)}</span>
                        <span className="skill-file-size mono" dir="ltr">{formatBytes(selectedFileObj.size)}</span>
                      </div>
                      {typeof selectedFileObj.content === "string" && selectedFileObj.content.trim() ? (
                        <pre className="skill-instructions" dir="auto" style={{ marginTop: "0.5rem" }}>{selectedFileObj.content}</pre>
                      ) : (
                        <p className="skill-note" style={{ marginTop: "0.5rem" }}>
                          {t("skillFileContentUnavailable")}{" "}
                          {detail.content?.trim() && !showRaw && (
                            <button type="button" className="btn btn-sm" onClick={() => setShowRaw(true)}>
                              {t("skillShowRawContent")}
                            </button>
                          )}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              )}
            </section>
          </div>
        ) : null}
      </Modal>

      {installOpen && (
        <SkillInstallDialog
          onClose={() => setInstallOpen(false)}
          onInstalled={handleInstalled}
          notify={notify}
        />
      )}

      {updatingTarget && (
        <SkillUpdateDialog
          name={updatingTarget.name}
          path={updatingTarget.path}
          onClose={() => setUpdatingTarget(null)}
          onUpdated={(result) => handleUpdated(result, updatingTarget)}
          notify={notify}
        />
      )}

      <Modal
        open={improveTarget !== null}
        title={`${t("skillImproveTitle")}: ${improveTarget?.name || ""}`}
        onClose={closeImprove}
        maxWidth={720}
      >
        <div className="skill-improve-box">
          {improveLoading && (
            <div className="skill-detail-loading" role="status" aria-live="polite">
              <Spinner /><span>{t("skillImproving")}</span>
            </div>
          )}
          {improveError && !improveLoading && (
            <>
              <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
                <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <strong>{t("skillImproveFailed")}</strong>
                  <span dir="auto" style={{ overflowWrap: "anywhere" }}>{improveError}</span>
                </div>
              </div>
              <div className="import-actions">
                <button type="button" className="btn" onClick={closeImprove}>{t("close")}</button>
                <button type="button" className="btn btn-primary" onClick={() => { if (improveTarget) void openImprove(improveTarget); }}>
                  <RefreshCw size={14} aria-hidden="true" /> {t("retry")}
                </button>
              </div>
            </>
          )}
          {improveResult && !improveLoading && (
            <>
              <p className="field-hint" role="note">{t("skillImproveHint")}</p>
              <div className="skill-chip-row">
                <span className="badge badge-accent">{t("learningDraftKindImprovement")}</span>
                {improveResult.base_version && <span className="badge mono" dir="ltr">{t("skillImproveBaseVersion")}: v{improveResult.base_version}</span>}
                {typeof improveResult.evidence_count === "number" && (
                  <span className="badge mono" dir="ltr">{t("skillImproveEvidence")}: {improveResult.evidence_count}</span>
                )}
                <span className="badge mono">{t("skillImproveDraft")}: #{improveResult.draft.id}</span>
              </div>
              {improveResult.draft.description && (
                <div className="field">
                  <span className="label">{t("skillImproveDescription")}</span>
                  <p dir="auto" className="skill-detail-desc">{improveResult.draft.description}</p>
                </div>
              )}
              <div className="field">
                <span className="label">{t("skillImproveDiff")}</span>
                <pre className="skill-diff" dir="ltr">{(improveResult.diff || improveResult.draft.diff || "").trim() || "—"}</pre>
              </div>
              <div className="field">
                <span className="label">{t("skillImproveInstructions")}</span>
                <pre className="learning-draft-instructions" dir="auto">{improveResult.draft.instructions || t("learningDraftInstructionsEmpty")}</pre>
              </div>
              {improveActivationNotice && (
                <div className="inline-alert ok" role="status" aria-live="polite">
                  <CheckCircle2 size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow"><span dir="auto">{improveActivationNotice}</span></div>
                </div>
              )}
              {improveActivationError && (
                <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
                  <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow">
                    <strong>{t("skillImproveActivationFailed")}</strong>
                    <span dir="auto" style={{ overflowWrap: "anywhere" }}>{improveActivationError}</span>
                  </div>
                </div>
              )}
              {!improveActivationNotice && (
                <>
                  <div className="field">
                    <label className="label" htmlFor={`${uid}-improve-reason`}>{t("skillImproveReasonLabel")}</label>
                    <textarea
                      id={`${uid}-improve-reason`}
                      className="textarea"
                      style={{ minHeight: 76 }}
                      dir="auto"
                      value={improveReason}
                      maxLength={500}
                      disabled={improveApproving}
                      aria-invalid={Boolean(improveReasonError)}
                      onChange={(event) => { setImproveReason(event.target.value); if (improveReasonError) setImproveReasonError(""); }}
                    />
                    {improveReasonError && <div className="field-error" role="alert">{improveReasonError}</div>}
                  </div>
                  <div className="import-actions">
                    <button type="button" className="btn" onClick={closeImprove} disabled={improveApproving}>{t("cancel")}</button>
                    <button type="button" className="btn btn-primary" onClick={() => { void approveImprovement(); }} disabled={improveApproving}>
                      {improveApproving ? <Spinner /> : <CheckCircle2 size={15} aria-hidden="true" />}
                      {improveApproving ? t("skillImproveApproving") : t("skillImproveApprove")}
                    </button>
                  </div>
                </>
              )}
              {improveActivationNotice && (
                <div className="import-actions">
                  <button type="button" className="btn btn-primary" onClick={closeImprove}>{t("close")}</button>
                </div>
              )}
            </>
          )}
        </div>
      </Modal>

      <Modal
        open={versionsTarget !== null}
        title={`${t("skillVersionsTitle")}: ${versionsTarget?.name || ""}`}
        onClose={closeVersions}
        maxWidth={680}
      >
        <div className="skill-improve-box">
          <p className="field-hint">{t("skillVersionsHint")}</p>
          {versionsLoading ? (
            <div className="skill-detail-loading" role="status" aria-live="polite">
              <Spinner /><span>{t("skillVersionsLoading")}</span>
            </div>
          ) : versionsError ? (
            <ErrorState message={versionsError} onRetry={() => { if (versionsTarget) void openVersions(versionsTarget); }} />
          ) : versions.length === 0 ? (
            <div className="empty-state learning-empty">
              <HistoryIcon size={24} aria-hidden="true" />
              <strong>{t("skillVersionsEmpty")}</strong>
            </div>
          ) : (
            <>
              <div className="skill-chip-row">
                <span className="badge">{versions.length} {t("skillVersionsCount")}</span>
                {!versionsBuiltin && typeof api.rollbackSkill === "function" && (
                  <button
                    type="button"
                    className="btn btn-sm btn-primary"
                    onClick={() => { setRollbackError(""); setRollbackOpen(true); }}
                    disabled={rollbackBusy}
                  >
                    <RotateCcw size={14} aria-hidden="true" /> {t("skillRollback")}
                  </button>
                )}
              </div>
              <ul className="skill-version-list">
                {versions.map((version, index) => (
                  <li key={version.id} className="skill-version-item">
                    <div className="skill-chip-row">
                      <span className="badge badge-accent mono" dir="ltr">v{version.version || "—"}</span>
                      {index === 0 && <span className="badge badge-ok">{t("skillRollbackLatest")}</span>}
                      {version.created_at ? (
                        <span className="memory-history-time"><HistoryIcon size={13} aria-hidden="true" /> {t("skillVersionSavedAt")}: {formatVersionDate(version.created_at, lang)}</span>
                      ) : null}
                      {version.source_draft_id ? (
                        <span className="badge mono" dir="ltr">{t("skillVersionDraftSource")}: #{version.source_draft_id}</span>
                      ) : null}
                    </div>
                    {version.description && <p className="field-hint" dir="auto">{version.description}</p>}
                    <details className="memory-evidence-details">
                      <summary>{t("skillVersionInstructions")}</summary>
                      <pre className="learning-draft-instructions" dir="auto">{version.instructions?.trim() ? version.instructions : t("skillVersionNoInstructions")}</pre>
                    </details>
                  </li>
                ))}
              </ul>
            </>
          )}
          <div className="import-actions">
            <button type="button" className="btn" onClick={closeVersions} disabled={rollbackBusy}>{t("close")}</button>
          </div>
        </div>
      </Modal>

      <Modal
        open={rollbackOpen}
        title={t("skillRollbackTitle")}
        onClose={() => { if (!rollbackBusy) setRollbackOpen(false); }}
        maxWidth={460}
      >
        <div className="access-form">
          <p>{t("skillRollbackConfirm")}</p>
          {versions[0] && (
            <div className="skill-version-item">
              <span className="badge badge-accent mono" dir="ltr">v{versions[0].version || "—"}</span>
              <p className="field-hint mono" dir="ltr">#{versions[0].id}</p>
            </div>
          )}
          {rollbackError && (
            <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
              <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{t("skillRollbackFailed")}</strong>
                <span dir="auto" style={{ overflowWrap: "anywhere" }}>{rollbackError}</span>
              </div>
            </div>
          )}
          <div className="import-actions">
            <button type="button" className="btn" onClick={() => setRollbackOpen(false)} disabled={rollbackBusy}>{t("cancel")}</button>
            <button type="button" className="btn btn-danger" onClick={() => { void confirmRollback(); }} disabled={rollbackBusy}>
              {rollbackBusy ? <Spinner /> : <RotateCcw size={15} aria-hidden="true" />} {t("skillRollbackSubmit")}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
