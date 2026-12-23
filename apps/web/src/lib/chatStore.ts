/**
 * تخزين محلي لمسودات المحادثات، والمحادثات المثبتة، والرسائل المصطفة (queued prompts).
 * البيانات غير حساسة (لا مفاتيح أو أسرار) وتُفصل لكل محادثة عبر مفتاح نطاق.
 * لا تُحذف بيانات محادثة عند تحديث القائمة أو انقطاع الاتصال؛ الحذف فقط عند حذف المحادثة صراحة.
 */

export const NEW_SCOPE = "new";

export interface QueuedPrompt {
  id: string;
  text: string;
  /** أُضيف تلقائياً من Gateway/النظام وليس من كلمات المستخدم. */
  automatic?: boolean;
  createdAt: number;
}

export interface ChatStoreData {
  drafts: Record<string, string>;
  pins: string[];
  queues: Record<string, QueuedPrompt[]>;
}

const STORAGE_KEY = "kai_chat_store_v1";
const EMPTY: ChatStoreData = { drafts: {}, pins: [], queues: {} };

export function scopeKey(sessionId: string | null | undefined): string {
  return sessionId ? `s:${sessionId}` : NEW_SCOPE;
}

function sanitizeQueue(value: unknown): QueuedPrompt[] {
  if (!Array.isArray(value)) return [];
  const out: QueuedPrompt[] = [];
  for (const raw of value) {
    if (!raw || typeof raw !== "object") continue;
    const r = raw as Record<string, unknown>;
    if (typeof r.id !== "string" || typeof r.text !== "string" || !r.text.trim()) continue;
    out.push({
      id: r.id,
      text: r.text,
      createdAt: typeof r.createdAt === "number" ? r.createdAt : Date.now(),
      ...(r.automatic === true ? { automatic: true } : {}),
    });
  }
  return out;
}

function sanitize(raw: unknown): ChatStoreData {
  if (!raw || typeof raw !== "object") return { drafts: {}, pins: [], queues: {} };
  const r = raw as Record<string, unknown>;
  const drafts: Record<string, string> = {};
  if (r.drafts && typeof r.drafts === "object") {
    for (const [scope, text] of Object.entries(r.drafts as Record<string, unknown>)) {
      if (typeof text === "string" && text.length > 0) drafts[scope] = text;
    }
  }
  const pins = Array.isArray(r.pins) ? Array.from(new Set(r.pins.filter((x): x is string => typeof x === "string" && x.length > 0))) : [];
  const queues: Record<string, QueuedPrompt[]> = {};
  if (r.queues && typeof r.queues === "object") {
    for (const [scope, items] of Object.entries(r.queues as Record<string, unknown>)) {
      const clean = sanitizeQueue(items);
      if (clean.length > 0) queues[scope] = clean;
    }
  }
  return { drafts, pins, queues };
}

export function loadChatStore(): ChatStoreData {
  try {
    if (typeof localStorage === "undefined") return { ...EMPTY };
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { drafts: {}, pins: [], queues: {} };
    return sanitize(JSON.parse(raw));
  } catch {
    return { drafts: {}, pins: [], queues: {} };
  }
}

function save(data: ChatStoreData): void {
  try {
    if (typeof localStorage === "undefined") return;
    localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
  } catch { /* التخزين غير متاح: نكتفي بحالة الذاكرة */ }
}

export function saveDraft(scope: string, text: string): void {
  const data = loadChatStore();
  if (text.trim().length === 0) delete data.drafts[scope];
  else data.drafts[scope] = text;
  save(data);
}

export function clearDraft(scope: string): void {
  saveDraft(scope, "");
}

export function setPinnedSession(sessionId: string, pinned: boolean): string[] {
  const data = loadChatStore();
  const set = new Set(data.pins);
  if (pinned) set.add(sessionId); else set.delete(sessionId);
  data.pins = Array.from(set);
  save(data);
  return data.pins;
}

export function saveQueue(scope: string, items: QueuedPrompt[]): void {
  const data = loadChatStore();
  if (items.length === 0) delete data.queues[scope];
  else data.queues[scope] = sanitizeQueue(items);
  save(data);
}

/** يُستدعى فقط عند حذف المحادثة صراحة من الخادم: يزيل مسودتها وطابورها وتثبيتها. */
export function removeSessionData(sessionId: string): ChatStoreData {
  const data = loadChatStore();
  delete data.drafts[scopeKey(sessionId)];
  delete data.queues[scopeKey(sessionId)];
  data.pins = data.pins.filter((id) => id !== sessionId);
  save(data);
  return data;
}

export function newQueuedPrompt(text: string, automatic = false): QueuedPrompt {
  const value = text.trim();
  return {
    id: `q-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    text: value,
    createdAt: Date.now(),
    ...(automatic ? { automatic: true } : {}),
  };
}
