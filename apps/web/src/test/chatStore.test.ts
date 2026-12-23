import { beforeEach, describe, expect, it } from "vitest";
import {
  NEW_SCOPE, clearDraft, loadChatStore, newQueuedPrompt, removeSessionData, saveDraft, saveQueue,
  scopeKey, setPinnedSession,
} from "../lib/chatStore";
import { toUIMessages } from "../lib/convert";

describe("chatStore", () => {
  beforeEach(() => { localStorage.clear(); });

  it("keeps an independent draft for every conversation and the new-chat scope", () => {
    saveDraft(scopeKey(null), "مسودة محادثة جديدة");
    saveDraft(scopeKey("s1"), "مسودة المحادثة الأولى");
    saveDraft(scopeKey("s2"), "مسودة الثانية");
    const data = loadChatStore();
    expect(data.drafts[NEW_SCOPE]).toBe("مسودة محادثة جديدة");
    expect(data.drafts[scopeKey("s1")]).toBe("مسودة المحادثة الأولى");
    expect(data.drafts[scopeKey("s2")]).toBe("مسودة الثانية");
    clearDraft(scopeKey("s1"));
    expect(loadChatStore().drafts[scopeKey("s1")]).toBeUndefined();
    expect(loadChatStore().drafts[scopeKey("s2")]).toBe("مسودة الثانية");
  });

  it("stores pins and queued prompts per conversation, including the automatic flag", () => {
    setPinnedSession("s1", true);
    setPinnedSession("s2", true);
    expect(setPinnedSession("s1", false)).toEqual(["s2"]);
    expect(loadChatStore().pins).toEqual(["s2"]);

    const manual = newQueuedPrompt("متابعة لاحقاً");
    const auto = newQueuedPrompt("نتيجة مهمة خلفية", true);
    saveQueue(scopeKey("s1"), [manual, auto]);
    const stored = loadChatStore();
    expect(stored.queues[scopeKey("s1")]).toHaveLength(2);
    expect(stored.queues[scopeKey("s1")][0].automatic).toBeUndefined();
    expect(stored.queues[scopeKey("s1")][1].automatic).toBe(true);
    expect(stored.queues[scopeKey("s2")]).toBeUndefined();
  });

  it("clears only the explicitly deleted conversation and preserves the rest", () => {
    saveDraft(scopeKey("s1"), "d1");
    saveDraft(scopeKey("s2"), "d2");
    saveDraft(NEW_SCOPE, "draft");
    saveQueue(scopeKey("s1"), [newQueuedPrompt("q1")]);
    saveQueue(scopeKey("s2"), [newQueuedPrompt("q2")]);
    setPinnedSession("s1", true);
    setPinnedSession("s2", true);

    const cleaned = removeSessionData("s1");
    expect(cleaned.drafts[scopeKey("s1")]).toBeUndefined();
    expect(cleaned.queues[scopeKey("s1")]).toBeUndefined();
    expect(cleaned.pins).toEqual(["s2"]);
    expect(cleaned.drafts[scopeKey("s2")]).toBe("d2");
    expect(cleaned.drafts[NEW_SCOPE]).toBe("draft");
    expect(cleaned.queues[scopeKey("s2")]).toHaveLength(1);
  });

  it("ignores corrupt storage without throwing", () => {
    localStorage.setItem("kai_chat_store_v1", "{not-json");
    expect(loadChatStore()).toEqual({ drafts: {}, pins: [], queues: {} });
    localStorage.setItem("kai_chat_store_v1", JSON.stringify({
      drafts: { a: 1, b: "ok" }, pins: ["x", "x", 4], queues: { s: [{ id: 1 }, { id: "q", text: "  " }, { id: "q2", text: "hi", automatic: true }] },
    }));
    const data = loadChatStore();
    expect(data.drafts).toEqual({ b: "ok" });
    expect(data.pins).toEqual(["x"]);
    expect(data.queues.s).toEqual([{ id: "q2", text: "hi", createdAt: expect.any(Number), automatic: true }]);
  });
});

describe("automatic message source", () => {
  it("marks gateway/scheduler-added user messages and leaves user messages unchanged", () => {
    const out = toUIMessages([
      { role: "user", content: "من المستخدم" },
      { role: "user", content: "من البوابة", source: "gateway" },
      { role: "user", content: "من المجدول", source: "scheduler" },
      { role: "user", content: "علم تلقائي", automatic: true },
    ]);
    expect(out[0].automatic).toBeUndefined();
    expect(out[1].automatic).toBe(true);
    expect(out[2].automatic).toBe(true);
    expect(out[3].automatic).toBe(true);
  });
});
