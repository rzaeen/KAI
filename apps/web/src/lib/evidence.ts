import type { Key } from "../i18n";
import type { EvidenceEntry, EvidenceState, EvidenceStatus } from "../types";

export const EVIDENCE_STATUSES: readonly EvidenceStatus[] = ["answered", "reported_done", "verified"];

const STATUS_LABEL_KEYS: Record<EvidenceStatus, Key> = {
  verified: "evidenceStatusVerified",
  reported_done: "evidenceStatusReportedDone",
  answered: "evidenceStatusAnswered",
};

const STATUS_HINT_KEYS: Record<EvidenceStatus, Key> = {
  verified: "evidenceStatusVerifiedHint",
  reported_done: "evidenceStatusReportedDoneHint",
  answered: "evidenceStatusAnsweredHint",
};

const KIND_KEYS: Record<string, Key> = {
  tool_result: "evidenceKindToolResult",
  command_exit: "evidenceKindCommandExit",
  test_summary: "evidenceKindTestSummary",
  user_accepted: "evidenceKindUserAccepted",
};

export function normalizeEvidenceStatus(value: unknown): EvidenceStatus | null {
  return typeof value === "string" && (EVIDENCE_STATUSES as readonly string[]).includes(value)
    ? value as EvidenceStatus
    : null;
}

/** يحوّل سجلات الدليل القادمة من الخادم دون اختلاق قيم. */
export function normalizeEvidenceEntries(value: unknown): EvidenceEntry[] {
  if (!Array.isArray(value)) return [];
  const entries: EvidenceEntry[] = [];
  for (const item of value) {
    if (!item || typeof item !== "object") continue;
    const record = item as Record<string, unknown>;
    entries.push({
      kind: typeof record.kind === "string" && record.kind ? record.kind : "",
      source: typeof record.source === "string"
        ? record.source
        : (record.source === null || record.source === undefined ? "" : String(record.source)),
      ok: record.ok === true,
      detail: typeof record.detail === "string"
        ? record.detail
        : (record.detail === null || record.detail === undefined ? "" : String(record.detail)),
      ts: typeof record.ts === "number" || typeof record.ts === "string" ? record.ts : "",
    });
  }
  return entries;
}

export function parseEvidenceState(statusValue: unknown, entriesValue: unknown): EvidenceState | null {
  const status = normalizeEvidenceStatus(statusValue);
  if (!status) return null;
  return { status, entries: normalizeEvidenceEntries(entriesValue) };
}

export function parseEvidenceEvent(payload: Record<string, unknown>): EvidenceState | null {
  return parseEvidenceState(payload.status, payload.entries);
}

export function evidenceStatusLabelKey(status: EvidenceStatus): Key {
  return STATUS_LABEL_KEYS[status];
}

export function evidenceStatusHintKey(status: EvidenceStatus): Key {
  return STATUS_HINT_KEYS[status];
}

export function evidenceKindLabel(kind: string, t: (key: Key) => string): string {
  const key = KIND_KEYS[kind];
  return key ? t(key) : (kind || "—");
}

export function formatEvidenceTimestamp(value: unknown, lang: "ar" | "en"): string {
  if (value === null || value === undefined || value === "") return "";
  let date: Date;
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return "";
    date = new Date(value < 1e12 ? value * 1000 : value);
  } else {
    const trimmed = String(value).trim();
    if (!trimmed) return "";
    if (/^\d+(\.\d+)?$/.test(trimmed)) {
      const numeric = Number(trimmed);
      if (!Number.isFinite(numeric)) return "";
      date = new Date(numeric < 1e12 ? numeric * 1000 : numeric);
    } else {
      date = new Date(trimmed);
    }
  }
  if (Number.isNaN(date.getTime())) return "";
  try {
    return new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : "en", { timeStyle: "short" }).format(date);
  } catch {
    return date.toLocaleTimeString();
  }
}
