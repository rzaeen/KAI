import type { RevokedSkill, SkillSummary } from "../types";

export interface SkillTarget {
  key: string;
  name: string;
  /** يُمرَّر للخادم فقط عند تشابه الاسم مع مهارة أخرى في مجلد حقيقي مختلف. */
  path?: string;
}

/** يوحّد شكل مسار المجلد الحقيقي لمقارنة الاختصارات/الجذور المختلفة. */
export function normalizeSkillPath(value: unknown): string {
  if (typeof value !== "string") return "";
  let path = value.trim();
  if (!path) return "";
  path = path.replace(/\\/g, "/").replace(/\/+/g, "/");
  while (path.length > 1 && path.endsWith("/")) path = path.slice(0, -1);
  return path.toLowerCase();
}

type SkillPathLike = Partial<SkillSummary> & {
  real_dir?: unknown;
  realpath?: unknown;
  resolved_path?: unknown;
};

/** المجلد الحقيقي للمهارة من الخادم إن توفّر، وإلا مسارها المعتاد. */
export function realSkillPath(skill: SkillPathLike): string {
  const candidates = [skill.real_path, skill.realpath, skill.real_dir, skill.resolved_path, skill.path];
  for (const candidate of candidates) {
    if (typeof candidate === "string" && candidate.trim()) return candidate.trim();
  }
  return "";
}

/** هوية الصف: الاسم + المجلد الحقيقي إن أمكن (يمنع تكرار نفس المهارة عبر جذور/اختصارات). */
export function skillIdentity(skill: Partial<SkillSummary>): string {
  const name = typeof skill.name === "string" ? skill.name.trim() : "";
  const path = normalizeSkillPath(realSkillPath(skill));
  return path ? `${name}::${path}` : name;
}

function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.map((item) => String(item).trim()).filter(Boolean);
}

function normalizeRevokedEntry(entry: RevokedSkill): RevokedSkill & { repos: string[]; urls: string[] } {
  return {
    ...entry,
    name: typeof entry.name === "string" ? entry.name.trim() : "",
    reason: typeof entry.reason === "string" ? entry.reason : "",
    repos: stringList(entry.repos),
    urls: stringList(entry.urls),
  };
}

export function revokedTargetLabel(entry: RevokedSkill): string {
  const normalized = normalizeRevokedEntry(entry);
  if (normalized.name) return normalized.name;
  return [...normalized.repos, ...normalized.urls].join(", ");
}

export function revokedWarningKey(entry: RevokedSkill): string {
  const normalized = normalizeRevokedEntry(entry);
  const revokedAt = typeof normalized.revoked_at === "string" ? normalized.revoked_at.trim() : "";
  const versions = Array.isArray(normalized.versions)
    ? normalized.versions.map(String).sort().join(",") : "";
  return [
    normalized.name, normalized.reason, revokedAt, versions,
    [...normalized.repos].sort().join(","), [...normalized.urls].sort().join(","),
  ].join("\u0000");
}

/** يزيل التكرار الحرفي فقط في تنبيهات السحب، فلا يخفي سبباً أو تحذيراً مختلفاً. */
export function dedupeRevokedWarnings(entries: RevokedSkill[]): RevokedSkill[] {
  const seen = new Set<string>();
  const out: RevokedSkill[] = [];
  for (const entry of entries) {
    if (!entry) continue;
    const normalized = normalizeRevokedEntry(entry);
    if (!normalized.name && normalized.repos.length === 0 && normalized.urls.length === 0) continue;
    const key = revokedWarningKey(normalized);
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(normalized);
  }
  return out;
}

/** يبني تنبيه سحب من صف مهارة يحمل علامة revoked من الخادم. */
export function revokedWarningFromSkill(skill: SkillSummary): RevokedSkill {
  return {
    name: skill.name,
    reason: typeof skill.revocation_reason === "string" ? skill.revocation_reason.trim() : "",
    revoked_at: typeof skill.revoked_at === "string" ? skill.revoked_at : "",
    versions: Array.isArray(skill.revoked_versions) ? skill.revoked_versions.map(String) : [],
  };
}

/**
 * يدمج تنبيهات السحب القادمة من الخادم مع الصفوف الموسومة revoked دون إسقاط
 * تنبيه مختلف السبب لنفس الاسم.
 */
export function mergeRevokedWarnings(entries: RevokedSkill[], skillRows: SkillSummary[]): RevokedSkill[] {
  const out = dedupeRevokedWarnings(Array.isArray(entries) ? entries : []);
  for (const row of skillRows) {
    if (!row || row.revoked !== true) continue;
    const warning = revokedWarningFromSkill(row);
    const sameName = out.filter((item) => item.name && item.name === warning.name);
    if (sameName.length === 0) {
      out.push(warning);
      continue;
    }
    const reason = warning.reason.trim();
    if (reason && !sameName.some((item) => (item.reason || "").trim() === reason)) {
      out.push(warning);
    }
  }
  return dedupeRevokedWarnings(out);
}

/**
 * إزالة تكرار الصفوف بحسب الاسم + المجلد الحقيقي. الصفوف المسحوبة تحتفظ
 * بتمييز سبب السحب حتى لا يختفي تنبيه خلف صف مكرر.
 */
export function dedupeSkills(skills: SkillSummary[]): SkillSummary[] {
  const seen = new Set<string>();
  const out: SkillSummary[] = [];
  for (const skill of skills) {
    if (!skill || typeof skill.name !== "string" || !skill.name.trim()) continue;
    const base = skillIdentity(skill);
    const key = skill.revoked === true
      ? `${base}::revoked::${typeof skill.revocation_reason === "string" ? skill.revocation_reason.trim() : ""}`
      : base;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(skill);
  }
  return out;
}

/** قائمة مختارة (مثل مهارات البوت): قيمة الاختيار هي الاسم، فنُبقي صفاً واحداً لكل اسم. */
export function dedupeSkillsByName(skills: SkillSummary[]): SkillSummary[] {
  const seen = new Set<string>();
  const out: SkillSummary[] = [];
  for (const skill of skills) {
    const name = typeof skill.name === "string" ? skill.name.trim() : "";
    if (!name || seen.has(name)) continue;
    seen.add(name);
    out.push(skill);
  }
  return out;
}

/** الأسماء التي لها أكثر من مجلد حقيقي مختلف بين الصفوف المتاحة. */
export function ambiguousSkillNames(skills: SkillSummary[]): Set<string> {
  const byName = new Map<string, Set<string>>();
  for (const skill of skills) {
    const name = typeof skill.name === "string" ? skill.name.trim() : "";
    if (!name) continue;
    const identities = byName.get(name) || new Set<string>();
    identities.add(skillIdentity(skill));
    byName.set(name, identities);
  }
  const ambiguous = new Set<string>();
  for (const [name, identities] of byName.entries()) {
    if (identities.size > 1) ambiguous.add(name);
  }
  return ambiguous;
}

export function targetForSkill(skill: SkillSummary, ambiguousNames: Set<string>): SkillTarget {
  const name = typeof skill.name === "string" ? skill.name.trim() : "";
  const realPath = realSkillPath(skill);
  return {
    key: skillIdentity(skill),
    name,
    path: realPath && ambiguousNames.has(name) ? realPath : undefined,
  };
}

export function catalogRowKey(skill: SkillSummary): string {
  const base = skillIdentity(skill);
  if (skill.revoked !== true) return base;
  const reason = typeof skill.revocation_reason === "string" ? skill.revocation_reason.trim() : "";
  return `${base}::revoked::${reason}`;
}
