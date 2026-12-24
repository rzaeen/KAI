import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import MemoryPanel from "../panels/MemoryPanel";
import { api } from "../api";
import type { MemoryBlock, MemoryConflict, MemoryItem, MemoryReview, MemorySummaryResponse, Settings } from "../types";

vi.mock("../api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(message: string, status: number) { super(message); this.status = status; }
  },
  api: {
    memories: vi.fn(),
    searchMemories: vi.fn(),
    addMemory: vi.fn(),
    updateMemory: vi.fn(),
    deleteMemory: vi.fn(),
    memorySummary: vi.fn(),
    memoryReviews: vi.fn(),
    proposeMemory: vi.fn(),
    admitMemoryReview: vi.fn(),
    refuseMemoryReview: vi.fn(),
    recallPreview: vi.fn(),
    settings: vi.fn(),
    updateSettings: vi.fn(),
    memoryEmbeddingsStatus: vi.fn(),
    memoryEmbeddingsBackfill: vi.fn(),
    memoryConflicts: vi.fn(),
    resolveMemoryConflict: vi.fn(),
    memoryReflect: vi.fn(),
    memoryBlocks: vi.fn(),
    createMemoryBlock: vi.fn(),
    updateMemoryBlock: vi.fn(),
    deleteMemoryBlock: vi.fn(),
    memoryGraph: vi.fn(),
    memoryGraphAddEntity: vi.fn(),
    memoryGraphDeleteEntity: vi.fn(),
    memoryGraphAddRelation: vi.fn(),
    memoryGraphDeleteRelation: vi.fn(),
  },
}));

const notify = vi.fn();

const settingsSeed: Settings = {
  language: "ar", theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable",
  reduce_motion: false, auto_approve: [], allowed_roots: [], max_steps: 12, max_seconds: 180,
  max_tool_calls: 24, max_tokens: 60000, temperature: 0.7, max_output_tokens: 2048, max_context_tokens: 24000,
  memory_recall_tokens: 600, memory_reflect_enabled: false, memory_graph_enabled: false, memory_blocks_enabled: false,
};

const memOld: MemoryItem = {
  id: 1, content: "يفضل المستخدم الردود المختصرة", kind: "preference", tags: "تفضيل", scope: "global",
  reason: "manual", use_count: 1, created_at: 100, updated_at: 100,
};
const memNew: MemoryItem = {
  id: 2, content: "يفضل المستخدم الردود المختصرة جداً", kind: "preference", tags: "تفضيل", scope: "global",
  reason: "manual", use_count: 0, created_at: 110, updated_at: 110,
};
const review: MemoryReview = {
  id: 33, candidate: "ملاحظة مقترحة من التأمل", kind: "insight", tags: "reflect", scope: "global",
  decision: "deferred", reason: "reflect · دليل", created_at: 120,
};

const conflictSeed: MemoryConflict = {
  id: 7, kind: "supersede", old_memory_id: 1, new_memory_id: 2, similarity: 0.92,
  method: "embedding", status: "pending", resolution: null, reason: "تشابه دلالي",
  evidence: { old_memory_id: 1, new_memory_id: 2, similarity: 0.92 }, review_id: 5,
};

const blockSeed: MemoryBlock = {
  id: 4, kind: "project", title: "مشروع KAI", content: "واجهة عربية أولاً", created_at: 100, updated_at: 100,
};

const summarySeed: MemorySummaryResponse = {
  total_active: 2, pending_reviews: 0, refused_reviews: 0, by_kind: { preference: 2 },
  by_scope: { global: 2 }, most_used: [], recently_used: [], unused_count: 1,
};

function renderPanel() {
  return render(
    <I18nProvider initialLang="ar">
      <MemoryPanel notify={notify} />
    </I18nProvider>,
  );
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  const fns = Object.values(api).filter((value): value is ReturnType<typeof vi.fn> => typeof value === "function" && "mock" in value);
  for (const fn of fns) (fn as ReturnType<typeof vi.fn>).mockReset();
  vi.mocked(api.memories).mockResolvedValue({ memories: [memOld, memNew] });
  vi.mocked(api.memoryReviews).mockResolvedValue({ reviews: [] });
  vi.mocked(api.memorySummary).mockResolvedValue(summarySeed);
  vi.mocked(api.recallPreview).mockResolvedValue({ items: [], used_tokens: 0, budget: 600, discarded: [] });
  vi.mocked(api.settings).mockResolvedValue({ settings: settingsSeed } as never);
  vi.mocked(api.updateSettings).mockResolvedValue({ settings: settingsSeed } as never);
  vi.mocked(api.searchMemories).mockResolvedValue({ results: [] });
  vi.mocked(api.memoryEmbeddingsStatus).mockResolvedValue({
    model: "nomic-embed-text", hybrid_search: true, vector_weight: 0.55,
    total_memories: 5, embedded: 2, missing: 3, available: false,
  });
  vi.mocked(api.memoryEmbeddingsBackfill).mockResolvedValue({
    model: "nomic-embed-text", total: 3, embedded: 2, skipped: 1, failed: 0, available: false,
  });
  vi.mocked(api.memoryConflicts).mockResolvedValue({ conflicts: [conflictSeed] });
  vi.mocked(api.resolveMemoryConflict).mockResolvedValue({
    conflict: { ...conflictSeed, status: "resolved", resolution: "merge" }, action: "merge", memory: memNew,
    old_memory: memOld, lineage: [],
  });
  vi.mocked(api.memoryReflect).mockResolvedValue({
    ok: true, source: "reflect", days: 7, created: [review], skipped: 0, count: 1, model: "e2e-model",
  });
  vi.mocked(api.memoryBlocks).mockResolvedValue({ blocks: [blockSeed] });
  vi.mocked(api.createMemoryBlock).mockResolvedValue({
    block: { ...blockSeed, id: 5, title: "كتلة جديدة", content: "محتوى كتلة جديدة" },
  });
  vi.mocked(api.updateMemoryBlock).mockResolvedValue({
    block: { ...blockSeed, title: "عنوان محدّث", content: "محتوى محدّث" },
  });
  vi.mocked(api.deleteMemoryBlock).mockResolvedValue({ deleted: true, id: 4 });
  vi.mocked(api.memoryGraph).mockResolvedValue({
    query: "", valid_at: 100,
    entities: [{ id: 11, name: "KAI", kind: "project" }, { id: 12, name: "React", kind: "thing" }],
    relations: [{ id: 21, source_entity_id: 11, target_entity_id: 12, source: "KAI", target: "React", relation_type: "uses", source_memory_id: null, valid_from: 100, valid_to: null }],
  });
  vi.mocked(api.memoryGraphAddEntity).mockResolvedValue({ entity: { id: 13, name: "Ollama", kind: "tool" } });
  vi.mocked(api.memoryGraphDeleteEntity).mockResolvedValue({ deleted: true });
  vi.mocked(api.memoryGraphAddRelation).mockResolvedValue({
    relation: { id: 22, source_entity_id: 11, target_entity_id: 13, source: "KAI", target: "Ollama", relation_type: "embeds_with", source_memory_id: null, valid_from: 100, valid_to: null },
  });
  vi.mocked(api.memoryGraphDeleteRelation).mockResolvedValue({ deleted: true });
});

afterEach(() => {
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
  vi.restoreAllMocks();
});

describe("MemoryPanel smart memory sections", () => {
  it("loads embedding status and runs backfill with visible result", async () => {
    renderPanel();
    expect(await screen.findByRole("heading", { level: 3, name: /حالة التضمين/ })).toBeInTheDocument();
    await waitFor(() => expect(api.memoryEmbeddingsStatus).toHaveBeenCalledTimes(1));
    expect(screen.getByText("nomic-embed-text")).toBeInTheDocument();
    expect(screen.getByText("Ollama غير متاح — البحث يعمل بالكلمات فقط")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /فهرسة الناقص/ }));
    await waitFor(() => expect(api.memoryEmbeddingsBackfill).toHaveBeenCalledWith({ limit: 50 }));
    expect(await screen.findByText("نتيجة الفهرسة")).toBeInTheDocument();
    expect(screen.getByText("متخطّى")).toBeInTheDocument();
    await waitFor(() => expect(api.memoryEmbeddingsStatus).toHaveBeenCalledTimes(2));
  });

  it("shows raw embedding errors and disabled embeddings notice", async () => {
    vi.mocked(api.memoryEmbeddingsStatus).mockResolvedValueOnce({
      model: "", hybrid_search: false, vector_weight: 0.55, total_memories: 2, embedded: 0, missing: 0, available: false,
    });
    renderPanel();
    expect(await screen.findByText("التضمين معطّل في الإعدادات")).toBeInTheDocument();
    vi.mocked(api.memoryEmbeddingsBackfill).mockRejectedValueOnce(new Error("ollama unreachable"));
    fireEvent.click(screen.getByRole("button", { name: /فهرسة الناقص/ }));
    expect(await screen.findByText("ollama unreachable")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("ollama unreachable");
  });

  it("runs reflect and shows proposals or the backend disabled message", async () => {
    vi.mocked(api.memoryReflect).mockRejectedValueOnce(new Error("memory_reflect_enabled is false; enable it in settings to reflect"));
    renderPanel();
    const button = await screen.findByRole("button", { name: /تأمل واقترح ذكريات/ });
    fireEvent.click(button);
    expect(await screen.findByText(/memory_reflect_enabled is false/)).toBeInTheDocument();
    fireEvent.click(button);
    expect(await screen.findByText("ملاحظة مقترحة من التأمل")).toBeInTheDocument();
    expect(screen.getByText("مقترحات جديدة")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith(expect.stringContaining("مقترحات جديدة"));
  });

  it("renders pending conflicts with old/new content and resolves via confirmed merge modal", async () => {
    renderPanel();
    expect(await screen.findByRole("heading", { level: 3, name: /التعارضات المعلّقة/ })).toBeInTheDocument();
    const conflictsSection = screen.getByRole("region", { name: /التعارضات المعلّقة/ });
    expect(await within(conflictsSection).findByText("يفضل المستخدم الردود المختصرة")).toBeInTheDocument();
    expect(within(conflictsSection).getByText("يفضل المستخدم الردود المختصرة جداً")).toBeInTheDocument();
    expect(within(conflictsSection).getByText(/92\.0%/)).toBeInTheDocument();
    expect(within(conflictsSection).getByText("تشابه دلالي")).toBeInTheDocument();
    fireEvent.click(within(conflictsSection).getByRole("button", { name: "حل التعارض" }));
    const dialog = screen.getByRole("dialog", { name: "حل تعارض الذاكرة" });
    fireEvent.click(within(dialog).getByRole("radio", { name: /دمج النصين/ }));
    const merged = within(dialog).getByLabelText("النص المدمج");
    fireEvent.change(merged, { target: { value: "   " } });
    fireEvent.click(within(dialog).getByRole("button", { name: "تأكيد الحل" }));
    expect(within(dialog).getByText("أدخل نصاً مدمجاً.")).toBeInTheDocument();
    expect(api.resolveMemoryConflict).not.toHaveBeenCalled();
    fireEvent.change(merged, { target: { value: "نص مدمج نهائي" } });
    vi.mocked(api.memoryConflicts).mockResolvedValueOnce({ conflicts: [] });
    fireEvent.click(within(dialog).getByRole("button", { name: "تأكيد الحل" }));
    await waitFor(() => expect(api.resolveMemoryConflict).toHaveBeenCalledWith(7, {
      action: "merge", confirm: true, merged_content: "نص مدمج نهائي",
    }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(notify).toHaveBeenCalledWith("حُلّ التعارض.");
    expect(await screen.findByText("لا توجد تعارضات في هذا التصنيف.")).toBeInTheDocument();
  });

  it("sends keep_old without merged content and surfaces 409 errors in the resolve dialog", async () => {
    renderPanel();
    const conflictsSection = await screen.findByRole("region", { name: /التعارضات المعلّقة/ });
    await within(conflictsSection).findByText("تشابه دلالي");
    fireEvent.click(within(conflictsSection).getByRole("button", { name: "حل التعارض" }));
    const dialog = screen.getByRole("dialog", { name: "حل تعارض الذاكرة" });
    vi.mocked(api.resolveMemoryConflict).mockRejectedValueOnce(new Error("conflict already resolved"));
    fireEvent.click(within(dialog).getByRole("button", { name: "تأكيد الحل" }));
    expect(await within(dialog).findByText("conflict already resolved")).toBeInTheDocument();
    expect(api.resolveMemoryConflict).toHaveBeenLastCalledWith(7, { action: "keep_old", confirm: true });
  });

  it("creates, edits and deletes memory blocks with validation and confirmation", async () => {
    renderPanel();
    expect(await screen.findByText("مشروع KAI")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /كتلة جديدة/ }));
    let dialog = screen.getByRole("dialog", { name: "كتلة جديدة" });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الكتلة" }));
    expect(within(dialog).getByText("اكتب محتوى الكتلة.")).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText("العنوان"), { target: { value: "كتلة جديدة" } });
    fireEvent.change(within(dialog).getByLabelText("المحتوى"), { target: { value: "محتوى كتلة جديدة" } });
    vi.mocked(api.createMemoryBlock).mockRejectedValueOnce(new Error("refusing to store a secret in a memory block"));
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الكتلة" }));
    expect(await within(dialog).findByText(/refusing to store a secret/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الكتلة" }));
    await waitFor(() => expect(api.createMemoryBlock).toHaveBeenLastCalledWith({
      kind: "project", title: "كتلة جديدة", content: "محتوى كتلة جديدة",
    }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByText("كتلة جديدة")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "تعديل كتلة: مشروع KAI" }));
    dialog = screen.getByRole("dialog", { name: "تعديل كتلة" });
    fireEvent.change(within(dialog).getByLabelText("العنوان"), { target: { value: "عنوان محدّث" } });
    fireEvent.change(within(dialog).getByLabelText("المحتوى"), { target: { value: "محتوى محدّث" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الكتلة" }));
    await waitFor(() => expect(api.updateMemoryBlock).toHaveBeenCalledWith(4, {
      kind: "project", title: "عنوان محدّث", content: "محتوى محدّث",
    }));

    fireEvent.click(await screen.findByRole("button", { name: "حذف الكتلة: مشروع KAI" }));
    const delDialog = screen.getByRole("dialog", { name: "حذف كتلة الذاكرة؟" });
    vi.mocked(api.deleteMemoryBlock).mockRejectedValueOnce(new Error("block delete failed"));
    fireEvent.click(within(delDialog).getByRole("button", { name: "حذف الكتلة" }));
    expect(await within(delDialog).findByText("block delete failed")).toBeInTheDocument();
    fireEvent.click(within(delDialog).getByRole("button", { name: "حذف الكتلة" }));
    await waitFor(() => expect(api.deleteMemoryBlock).toHaveBeenLastCalledWith(4));
    expect(notify).toHaveBeenCalledWith("حُذفت الكتلة.");
  });

  it("shows graph entities/relations, filters by query and adds/deletes entities and relations", async () => {
    renderPanel();
    expect(await screen.findByRole("heading", { level: 3, name: /الرسم المعرفي/ })).toBeInTheDocument();
    const graphSection = screen.getByRole("region", { name: /الرسم المعرفي/ });
    expect((await within(graphSection).findAllByText("React")).length).toBeGreaterThan(0);
    expect(within(graphSection).getByText("uses")).toBeInTheDocument();
    expect(within(graphSection).getByText(/memory_graph_enabled غير مفعّل/)).toBeInTheDocument();
    fireEvent.change(within(graphSection).getByLabelText("ابحث في الرسم المعرفي"), { target: { value: "KAI" } });
    fireEvent.click(within(graphSection).getByRole("button", { name: /بحث/ }));
    await waitFor(() => expect(api.memoryGraph).toHaveBeenLastCalledWith("KAI"));

    fireEvent.change(screen.getByLabelText("اسم الكيان"), { target: { value: "Ollama" } });
    fireEvent.change(screen.getByLabelText("نوع الكيان"), { target: { value: "tool" } });
    fireEvent.click(screen.getByRole("button", { name: "إضافة كيان" }));
    await waitFor(() => expect(api.memoryGraphAddEntity).toHaveBeenCalledWith({ name: "Ollama", kind: "tool" }));

    fireEvent.change(screen.getByLabelText("الكيان المصدر"), { target: { value: "KAI" } });
    fireEvent.change(screen.getByLabelText("نوع العلاقة"), { target: { value: "embeds_with" } });
    fireEvent.change(screen.getByLabelText("الكيان الهدف"), { target: { value: "Ollama" } });
    vi.mocked(api.memoryGraphAddRelation).mockRejectedValueOnce(new Error("relation rejected"));
    fireEvent.click(screen.getByRole("button", { name: "إضافة علاقة" }));
    expect(await screen.findByText("relation rejected")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "إضافة علاقة" }));
    await waitFor(() => expect(api.memoryGraphAddRelation).toHaveBeenLastCalledWith({
      source: "KAI", target: "Ollama", relation_type: "embeds_with",
    }));

    fireEvent.click(screen.getByRole("button", { name: "حذف العلاقة: KAI uses React" }));
    let dialog = screen.getByRole("dialog", { name: "حذف علاقة؟" });
    fireEvent.click(within(dialog).getByRole("button", { name: "حذف العلاقة" }));
    await waitFor(() => expect(api.memoryGraphDeleteRelation).toHaveBeenCalledWith(21));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "حذف الكيان: KAI" }));
    dialog = screen.getByRole("dialog", { name: "حذف كيان؟" });
    fireEvent.click(within(dialog).getByRole("button", { name: "حذف الكيان" }));
    await waitFor(() => expect(api.memoryGraphDeleteEntity).toHaveBeenCalledWith(11));
  });

  it("renders hybrid search match badges and scores with scope parameter", async () => {
    vi.mocked(api.searchMemories).mockResolvedValue({
      results: [{
        ...memOld, score: 0.811, match_type: "hybrid",
        scores: { vector: 0.9, keyword: 0.7, combined: 0.811, vector_weight: 0.55 },
      }],
    });
    renderPanel();
    await screen.findAllByText("يفضل المستخدم الردود المختصرة");
    fireEvent.change(screen.getByRole("combobox", { name: "تصفية النطاق" }), { target: { value: "global" } });
    fireEvent.change(screen.getByLabelText("ابحث في الذاكرة"), { target: { value: "مختصرة" } });
    const toolbar = screen.getByLabelText("ابحث في الذاكرة").closest(".memory-toolbar") as HTMLElement;
    fireEvent.click(within(toolbar).getByRole("button", { name: "بحث" }));
    await waitFor(() => expect(api.searchMemories).toHaveBeenCalledWith("مختصرة", "global"));
    expect(await screen.findByText("هجين")).toBeInTheDocument();
    expect(screen.getByText("0.811")).toBeInTheDocument();
    expect(screen.getByLabelText("درجات المطابقة")).toHaveTextContent("0.900");
  });
});
