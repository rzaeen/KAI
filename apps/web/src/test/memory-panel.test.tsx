import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import MemoryPanel from "../panels/MemoryPanel";
import { api } from "../api";
import type { MemoryItem, MemoryReview, MemorySummaryResponse, RecallPreviewResponse, Settings } from "../types";

vi.mock("../api", () => ({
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
  },
}));

const notify = vi.fn();

const baseSettings: Settings = {
  language: "ar",
  theme: "dark",
  accent: "cyan",
  font_scale: "medium",
  sidebar_density: "comfortable",
  reduce_motion: false,
  routing_enabled: false,
  routing_chains: { chat: [], research: [], code: [], "tools-heavy": [], summarize: [] },
  memory_recall_tokens: 600,
  auto_approve: [],
  allowed_roots: [],
  max_steps: 12,
  max_seconds: 180,
  max_tool_calls: 24,
  max_tokens: 60000,
  temperature: 0.7,
  max_output_tokens: 2048,
  max_context_tokens: 24000,
};

const memoriesSeed: MemoryItem[] = [
  {
    id: 1, content: "يفضل المستخدم الردود المختصرة", kind: "preference", tags: "تفضيل",
    scope: "global", reason: "أضافها المستخدم يدوياً", use_count: 3, last_used_at: 1700000000,
    created_at: 1700000000, updated_at: 1700000000,
  },
  {
    id: 2, content: "اسم المشروع KAI", kind: "fact", tags: "مشروع",
    scope: "project", reason: "مستخلص من الملفات", use_count: 0, last_used_at: null,
    created_at: 1700000100, updated_at: 1700000100,
  },
  {
    id: 3, content: "هدف الجلسة الحالية", kind: "summary", tags: "",
    scope: "session", reason: "سياق الجلسة", use_count: 1,
    created_at: 1700000200, updated_at: 1700000200,
  },
];

const deferred1: MemoryReview = {
  id: 10, candidate: "المستخدم يفضل الوضع الداكن", kind: "preference", tags: "واجهة", scope: "project",
  decision: "deferred", reason: "اقترحها الوكيل بعد ملاحظة متكررة", created_at: 1700000000, decided_at: null,
};
const deferred2: MemoryReview = {
  id: 11, candidate: "المستخدم يعمل على مشروع KAI", kind: "fact", tags: "مشروع", scope: "global",
  decision: "deferred", reason: "مذكورة في المحادثة", created_at: 1700000050, decided_at: null,
};
const admittedReview: MemoryReview = {
  id: 12, candidate: "يفضل المستخدم الردود المختصرة", kind: "preference", tags: "تفضيل", scope: "global",
  decision: "admitted", reason: "معلومة مؤكدة", created_at: 1699990000, decided_at: 1699995000,
};
const refusedReview: MemoryReview = {
  id: 13, candidate: "معلومة مكررة", kind: "fact", tags: "", scope: "session",
  decision: "refused", reason: "مكررة مع ذكرى موجودة", created_at: 1699980000, decided_at: 1699985000,
};

const allReviews: MemoryReview[] = [deferred1, deferred2, admittedReview, refusedReview];

const recallResult: RecallPreviewResponse = {
  items: [
    { id: 1, content: "يفضل المستخدم الردود المختصرة", kind: "preference", scope: "global", tags: "تفضيل", score: 0.91 },
  ],
  used_tokens: 120,
  budget: 600,
  discarded: [
    { id: 2, content: "اسم المشروع KAI", kind: "fact", scope: "project", reason: "scope_mismatch" },
    { id: 3, content: "هدف الجلسة الحالية", kind: "summary", scope: "session", reason: "no_match" },
    { id: 4, content: "ذكرى طويلة جداً", kind: "fact", scope: "global", reason: "token_budget" },
    { id: 5, content: "نسخة مكررة", kind: "preference", scope: "global", reason: "duplicate" },
  ],
};

function renderPanel(initialLang: "ar" | "en" = "ar") {
  return render(
    <I18nProvider initialLang={initialLang}>
      <MemoryPanel notify={notify} />
    </I18nProvider>,
  );
}

function cardFor(text: string): HTMLElement {
  const node = screen.getByText(text);
  const card = node.closest(".memory-card");
  if (!card) throw new Error(`memory card not found for: ${text}`);
  return card as HTMLElement;
}

const summarySeed: MemorySummaryResponse = {
  total_active: 7,
  pending_reviews: 2,
  refused_reviews: 1,
  by_kind: { fact: 4, preference: 2, summary: 1 },
  by_scope: { global: 4, project: 2, session: 1 },
  most_used: [
    { id: 1, content: "يفضل المستخدم الردود المختصرة", kind: "preference", scope: "global", use_count: 5 },
    { id: 2, content: "اسم المشروع KAI", kind: "fact", scope: "project", use_count: 2 },
  ],
  recently_used: [
    { id: 1, content: "يفضل المستخدم الردود المختصرة", kind: "preference", scope: "global", last_used_at: 1700000000 },
    { id: 3, content: "هدف الجلسة الحالية", kind: "summary", scope: "session", last_used_at: null },
  ],
  unused_count: 3,
};

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  const mocks = [
    api.memories, api.searchMemories, api.addMemory, api.updateMemory, api.deleteMemory,
    api.memorySummary, api.memoryReviews, api.proposeMemory, api.admitMemoryReview, api.refuseMemoryReview,
    api.recallPreview, api.settings, api.updateSettings,
  ];
  for (const fn of mocks) vi.mocked(fn).mockReset();

  vi.mocked(api.memories).mockImplementation(async (kind?: string, scope?: string) => ({
    memories: memoriesSeed.filter((memory) => (!kind || memory.kind === kind) && (!scope || memory.scope === scope)),
  }));
  vi.mocked(api.memoryReviews).mockImplementation(async (decision?: string) => ({
    reviews: allReviews.filter((review) => !decision || review.decision === decision),
  }));
  vi.mocked(api.memorySummary).mockResolvedValue(summarySeed);
  vi.mocked(api.searchMemories).mockResolvedValue({ results: [memoriesSeed[0]] });
  vi.mocked(api.addMemory).mockResolvedValue({ memory: { ...memoriesSeed[1], id: 99, content: "ذكرى جديدة" } });
  vi.mocked(api.updateMemory).mockResolvedValue({ memory: { ...memoriesSeed[0], content: "يفضل المستخدم الردود المختصرة" } });
  vi.mocked(api.deleteMemory).mockResolvedValue({ deleted: true });
  vi.mocked(api.proposeMemory).mockResolvedValue({ review: { ...deferred1, id: 14, candidate: "اقتراح جديد" } });
  vi.mocked(api.admitMemoryReview).mockResolvedValue({
    review: { ...deferred1, decision: "admitted" },
    memory: {
      id: 100, content: deferred1.candidate, kind: "preference", tags: "واجهة", scope: "project",
      reason: "اقترحها الوكيل بعد ملاحظة متكررة", use_count: 0, created_at: 1700000000, updated_at: 1700000000,
    },
  });
  vi.mocked(api.refuseMemoryReview).mockResolvedValue({ review: { ...deferred1, decision: "refused" } });
  vi.mocked(api.recallPreview).mockResolvedValue(recallResult);
  vi.mocked(api.settings).mockResolvedValue({ settings: baseSettings, workspace: "", data_dir: "" });
  vi.mocked(api.updateSettings).mockImplementation(async (patch) => ({
    settings: { ...baseSettings, ...patch } as Settings,
  }));
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("MemoryPanel tabs, scopes and existing functions", () => {
  it("renders accessible tabs with review counter, scope badges, reasons and use counts", async () => {
    renderPanel();
    expect(await screen.findByText("يفضل المستخدم الردود المختصرة")).toBeInTheDocument();
    expect(screen.getByRole("tablist", { name: "أقسام الذاكرة" })).toBeInTheDocument();
    const tabs = screen.getAllByRole("tab");
    expect(tabs).toHaveLength(4);
    expect(tabs[0]).toHaveTextContent("الفعّالة");
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(tabs[1]).toHaveTextContent("الملخص");
    expect(tabs[2]).toHaveTextContent("قائمة المراجعة");
    expect(within(tabs[2]).getByText("2")).toBeInTheDocument();
    expect(tabs[3]).toHaveTextContent("المرفوضة");

    const globalCard = cardFor("يفضل المستخدم الردود المختصرة");
    expect(within(globalCard).getByText("عام")).toBeInTheDocument();
    expect(within(globalCard).getByText("أضافها المستخدم يدوياً")).toBeInTheDocument();
    expect(within(globalCard).getByText(/مرات الاستخدام: 3/)).toBeInTheDocument();

    const projectCard = cardFor("اسم المشروع KAI");
    expect(projectCard.querySelector(".memory-scope")?.textContent).toContain("مشروع");
    expect(within(projectCard).getByText("مستخلص من الملفات")).toBeInTheDocument();
    expect(within(projectCard).getByText(/مرات الاستخدام: 0/)).toBeInTheDocument();

    const sessionCard = cardFor("هدف الجلسة الحالية");
    expect(within(sessionCard).getByText("جلسة")).toBeInTheDocument();
    expect(within(sessionCard).getByText("سياق الجلسة")).toBeInTheDocument();
  });

  it("keeps edit, delete, search, kind filter and scope filter working", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderPanel();
    await screen.findByText("يفضل المستخدم الردود المختصرة");

    const globalCard = cardFor("يفضل المستخدم الردود المختصرة");
    fireEvent.click(within(globalCard).getByRole("button", { name: "تعديل" }));
    const editBox = within(globalCard).getByLabelText("تعديل") as HTMLTextAreaElement;
    fireEvent.change(editBox, { target: { value: "محتوى معدل" } });
    fireEvent.click(within(globalCard).getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(api.updateMemory).toHaveBeenCalledWith(1, { content: "محتوى معدل" }));
    expect(notify).toHaveBeenCalledWith("تم الحفظ");

    fireEvent.click(screen.getByRole("button", { name: /حذف الذكرى: يفضل المستخدم/ }));
    await waitFor(() => expect(api.deleteMemory).toHaveBeenCalledWith(1));

    const search = screen.getByLabelText("ابحث في الذاكرة");
    fireEvent.change(search, { target: { value: "مختصرة" } });
    fireEvent.click(screen.getByRole("button", { name: "بحث" }));
    await waitFor(() => expect(api.searchMemories).toHaveBeenCalledWith("مختصرة"));
    expect(await screen.findByText(/نتائج البحث: 1/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "إلغاء" }));

    fireEvent.change(screen.getByLabelText("تصفية النوع"), { target: { value: "preference" } });
    await waitFor(() => expect(api.memories).toHaveBeenCalledWith("preference", undefined));
    fireEvent.change(screen.getByLabelText("تصفية النطاق"), { target: { value: "project" } });
    await waitFor(() => expect(api.memories).toHaveBeenLastCalledWith("preference", "project"));
    expect(await screen.findByText("لا توجد ذكريات محفوظة")).toBeInTheDocument();
  });

  it("adds a memory with scope and default reason when reason is left blank, and proposes with a custom reason", async () => {
    renderPanel();
    await screen.findByText("يفضل المستخدم الردود المختصرة");
    const contentInput = screen.getByLabelText("مثال: المستخدم يفضل الردود المختصرة بالعربية") as HTMLTextAreaElement;
    fireEvent.change(contentInput, { target: { value: "ذكرى جديدة" } });
    fireEvent.change(screen.getByLabelText("نطاق الذكرى"), { target: { value: "project" } });
    fireEvent.change(screen.getByLabelText("tags"), { target: { value: "وسم" } });
    fireEvent.click(screen.getByRole("button", { name: "إضافة ذكرى" }));

    await waitFor(() => expect(api.addMemory).toHaveBeenCalledWith(
      "ذكرى جديدة", "fact", "وسم", "project", "أضافها المستخدم يدوياً",
    ));
    expect(notify).toHaveBeenCalledWith("أُضيفت الذكرى");
    expect(contentInput.value).toBe("");

    fireEvent.change(contentInput, { target: { value: "اقتراح جديد" } });
    fireEvent.change(screen.getByLabelText("نطاق الذكرى"), { target: { value: "session" } });
    fireEvent.change(screen.getByLabelText("سبب الحفظ"), { target: { value: "سبب مخصص" } });
    fireEvent.click(screen.getByRole("button", { name: "اقتراح للمراجعة" }));

    await waitFor(() => expect(api.proposeMemory).toHaveBeenCalledWith({
      content: "اقتراح جديد", kind: "fact", tags: "", scope: "session", reason: "سبب مخصص",
    }));
    expect(notify).toHaveBeenCalledWith("أُرسل الاقتراح إلى قائمة المراجعة");
    const reviewTab = screen.getByRole("tab", { name: /قائمة المراجعة/ });
    expect(await within(reviewTab).findByText("3")).toBeInTheDocument();
  });
});

describe("MemoryPanel review queue", () => {
  it("opens the admit dialog, requires a non-empty reason and updates both queues after success", async () => {
    renderPanel();
    await screen.findByText("يفضل المستخدم الردود المختصرة");
    fireEvent.click(screen.getByRole("tab", { name: /قائمة المراجعة/ }));

    const card = await waitFor(() => cardFor(deferred1.candidate));
    expect(within(card).getByText("تفضيل")).toBeInTheDocument();
    expect(within(card).getByText("مشروع")).toBeInTheDocument();
    expect(within(card).getByText("اقترحها الوكيل بعد ملاحظة متكررة")).toBeInTheDocument();

    fireEvent.click(within(card).getByRole("button", { name: "قبول" }));
    const dialog = await screen.findByRole("dialog", { name: "قبول الاقتراح في الذاكرة" });
    const reason = within(dialog).getByLabelText("سبب القرار (مطلوب)") as HTMLTextAreaElement;
    const confirm = within(dialog).getByRole("button", { name: "قبول الذكرى" });
    expect(confirm).toBeDisabled();
    expect(within(dialog).getByText("السبب مطلوب.")).toBeInTheDocument();
    fireEvent.change(reason, { target: { value: "   " } });
    expect(confirm).toBeDisabled();
    fireEvent.change(reason, { target: { value: "موافقة بعد التحقق" } });
    expect(confirm).toBeEnabled();

    fireEvent.click(confirm);
    await waitFor(() => expect(api.admitMemoryReview).toHaveBeenCalledWith(10, "موافقة بعد التحقق"));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(notify).toHaveBeenCalledWith("قُبل الاقتراح وأُضيف إلى الذاكرة");
    expect(screen.queryByText(deferred1.candidate)).not.toBeInTheDocument();
    expect(within(screen.getByRole("tab", { name: /قائمة المراجعة/ })).getByText("1")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "الفعّالة" }));
    expect(await screen.findByText(deferred1.candidate)).toBeInTheDocument();
  });

  it("shows raw failure and keeps the reason when refusing fails, then removes after retry succeeds", async () => {
    vi.mocked(api.refuseMemoryReview)
      .mockRejectedValueOnce(new Error("409 review already decided"))
      .mockResolvedValueOnce({ review: { ...deferred2, decision: "refused" } });
    renderPanel();
    await screen.findByText("يفضل المستخدم الردود المختصرة");
    fireEvent.click(screen.getByRole("tab", { name: /قائمة المراجعة/ }));

    const card = await waitFor(() => cardFor(deferred2.candidate));
    fireEvent.click(within(card).getByRole("button", { name: "رفض" }));
    let dialog = await screen.findByRole("dialog", { name: "رفض الاقتراح" });
    const reason = within(dialog).getByLabelText("سبب القرار (مطلوب)") as HTMLTextAreaElement;
    expect(within(dialog).getByRole("button", { name: "تأكيد الرفض" })).toBeDisabled();
    fireEvent.change(reason, { target: { value: "غير مؤكدة" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "تأكيد الرفض" }));

    expect(await within(dialog).findByText("409 review already decided")).toBeInTheDocument();
    expect(within(dialog).getByText("تعذّر تنفيذ القرار")).toBeInTheDocument();
    expect((within(dialog).getByLabelText("سبب القرار (مطلوب)") as HTMLTextAreaElement).value).toBe("غير مؤكدة");
    expect(notify).toHaveBeenCalledWith("409 review already decided", true);
    expect(api.refuseMemoryReview).toHaveBeenCalledTimes(1);

    fireEvent.click(within(dialog).getByRole("button", { name: "تأكيد الرفض" }));
    await waitFor(() => expect(api.refuseMemoryReview).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(notify).toHaveBeenCalledWith("رُفض الاقتراح");
    expect(screen.queryByText(deferred2.candidate)).not.toBeInTheDocument();
    expect(screen.getByText(deferred1.candidate)).toBeInTheDocument();
    expect(document.querySelector("[role='dialog']")).toBeNull();
    expect(within(screen.getByRole("tab", { name: /قائمة المراجعة/ })).getByText("1")).toBeInTheDocument();
  });

  it("shows a loading skeleton for pending reviews and then renders the loaded cards", async () => {
    const pending = deferred<{ reviews: MemoryReview[] }>();
    vi.mocked(api.memoryReviews).mockReturnValue(pending.promise);
    renderPanel();
    await screen.findByText("يفضل المستخدم الردود المختصرة");
    fireEvent.click(screen.getByRole("tab", { name: /قائمة المراجعة/ }));
    await waitFor(() => expect(document.querySelectorAll(".skeleton-card").length).toBeGreaterThan(0));

    pending.resolve({ reviews: [deferred1] });
    expect(await screen.findByText(deferred1.candidate)).toBeInTheDocument();
  });

  it("shows a real review error and recovers on retry, then handles the empty state", async () => {
    vi.mocked(api.memoryReviews)
      .mockRejectedValueOnce(new Error("reviews offline"))
      .mockResolvedValueOnce({ reviews: [] });
    renderPanel();
    await screen.findByText("يفضل المستخدم الردود المختصرة");
    fireEvent.click(screen.getByRole("tab", { name: /قائمة المراجعة/ }));

    expect(await screen.findByText("reviews offline")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "إعادة المحاولة" }));
    expect(await screen.findByText("لا توجد اقتراحات معلّقة للمراجعة.")).toBeInTheDocument();
    expect(api.memoryReviews).toHaveBeenCalledTimes(2);
  });

  it("loads refused and admitted decisions read-only with a real decision filter", async () => {
    renderPanel();
    await screen.findByText("يفضل المستخدم الردود المختصرة");
    fireEvent.click(screen.getByRole("tab", { name: "المرفوضة" }));

    expect(await screen.findByText(admittedReview.candidate)).toBeInTheDocument();
    expect(screen.getByText(refusedReview.candidate)).toBeInTheDocument();
    expect(await screen.findByText("مقبول")).toBeInTheDocument();
    expect(screen.getByText("مرفوض")).toBeInTheDocument();
    expect(screen.getByText("معلومة مؤكدة")).toBeInTheDocument();
    expect(screen.getByText("مكررة مع ذكرى موجودة")).toBeInTheDocument();
    expect(document.querySelectorAll(".memory-history-card button")).toHaveLength(0);
    expect(api.memoryReviews).toHaveBeenCalledWith("refused");
    expect(api.memoryReviews).toHaveBeenCalledWith("admitted");

    fireEvent.change(screen.getByLabelText("تصفية القرار"), { target: { value: "refused" } });
    await waitFor(() => expect(api.memoryReviews).toHaveBeenLastCalledWith("refused"));
    expect(await screen.findByText(refusedReview.candidate)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(admittedReview.candidate)).not.toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("تصفية القرار"), { target: { value: "admitted" } });
    await waitFor(() => expect(api.memoryReviews).toHaveBeenLastCalledWith("admitted"));
    expect(await screen.findByText(admittedReview.candidate)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(refusedReview.candidate)).not.toBeInTheDocument());
  });
});

describe("MemoryPanel recall explanation and token budget", () => {
  it("validates, saves and rolls back memory_recall_tokens with real errors", async () => {
    renderPanel();
    await screen.findByText("يفضل المستخدم الردود المختصرة");
    const budget = await screen.findByLabelText("ميزانية توكنات الاسترجاع") as HTMLInputElement;
    await waitFor(() => expect(budget.value).toBe("600"));
    expect(api.settings).toHaveBeenCalledTimes(1);

    fireEvent.change(budget, { target: { value: "50" } });
    expect(budget).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText("أدخل رقماً صحيحاً بين 100 و4000.")).toBeInTheDocument();
    const saveButton = screen.getByRole("button", { name: "حفظ الميزانية" });
    expect(saveButton).toBeDisabled();

    fireEvent.change(budget, { target: { value: "250" } });
    expect(budget).toHaveAttribute("aria-invalid", "false");
    expect(saveButton).toBeEnabled();
    fireEvent.click(saveButton);
    await waitFor(() => expect(api.updateSettings).toHaveBeenCalledWith({ memory_recall_tokens: 250 }));
    expect(notify).toHaveBeenCalledWith("تم حفظ ميزانية التوكنات");
    expect(budget.value).toBe("250");

    fireEvent.change(budget, { target: { value: "300" } });
    vi.mocked(api.updateSettings).mockRejectedValueOnce(new Error("settings write failed"));
    fireEvent.click(screen.getByRole("button", { name: "حفظ الميزانية" }));
    expect(await screen.findByText("settings write failed")).toBeInTheDocument();
    expect(screen.getByText("تعذّر حفظ ميزانية التوكنات")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith(expect.stringContaining("تعذّر حفظ ميزانية التوكنات"), true);
    expect(budget.value).toBe("250");
  });

  it("previews recall with loading, used tokens and all four exclusion reasons", async () => {
    const pending = deferred<RecallPreviewResponse>();
    vi.mocked(api.recallPreview).mockReturnValue(pending.promise);
    renderPanel();
    await screen.findByText("يفضل المستخدم الردود المختصرة");
    expect(screen.getByText(/أدخل استعلاماً لشرح الذكريات/)).toBeInTheDocument();

    const query = screen.getByLabelText("استعلام الاسترجاع") as HTMLInputElement;
    fireEvent.change(query, { target: { value: "كيف يفضل المستخدم الردود؟" } });
    fireEvent.click(screen.getByRole("button", { name: "معاينة الاسترجاع" }));
    await waitFor(() => expect(api.recallPreview).toHaveBeenCalledWith("كيف يفضل المستخدم الردود؟"));
    expect(screen.getAllByText("جارٍ تحليل الاسترجاع…").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: /جارٍ تحليل الاسترجاع/ })).toBeDisabled();

    pending.resolve(recallResult);
    const result = await waitFor(() => {
      const node = document.querySelector(".memory-recall-result");
      expect(node).not.toBeNull();
      return node as HTMLElement;
    });
    expect(within(result).getByText(/120 \/ 600/)).toBeInTheDocument();
    expect(within(result).getByText("العناصر المستخدمة")).toBeInTheDocument();
    expect(within(result).getByText("العناصر المستبعدة")).toBeInTheDocument();
    expect(within(result).getByText("يفضل المستخدم الردود المختصرة")).toBeInTheDocument();
    expect(within(result).getByText("0.91")).toBeInTheDocument();
    expect(within(result).getAllByText("تفضيل").length).toBeGreaterThanOrEqual(1);
    expect(within(result).getByText("خارج النطاق")).toBeInTheDocument();
    expect(within(result).getByText("لا تطابق")).toBeInTheDocument();
    expect(within(result).getByText("تجاوز ميزانية التوكنات")).toBeInTheDocument();
    expect(within(result).getByText("مكرر")).toBeInTheDocument();
    expect(within(result).getByText("نسخة مكررة")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "معاينة الاسترجاع" })).toBeEnabled();
  });

  it("shows a real recall error and retries into the empty state", async () => {
    vi.mocked(api.recallPreview)
      .mockRejectedValueOnce(new Error("recall failed"))
      .mockResolvedValueOnce({ items: [], used_tokens: 0, budget: 600, discarded: [] });
    renderPanel();
    await screen.findByText("يفضل المستخدم الردود المختصرة");
    fireEvent.change(screen.getByLabelText("استعلام الاسترجاع"), { target: { value: "استعلام" } });
    fireEvent.click(screen.getByRole("button", { name: "معاينة الاسترجاع" }));

    expect(await screen.findByText("recall failed")).toBeInTheDocument();
    expect(screen.getByText("تعذّرت معاينة الاسترجاع")).toBeInTheDocument();
    const alert = screen.getByRole("alert");
    fireEvent.click(within(alert).getByRole("button", { name: "إعادة المحاولة" }));

    expect(await screen.findByText("لم تُستخدم أي ذكرى لهذا الاستعلام.")).toBeInTheDocument();
    expect(screen.getByText("لم تُستبعد أي ذكرى.")).toBeInTheDocument();
    expect(api.recallPreview).toHaveBeenCalledTimes(2);
  });

describe("MemoryPanel summary tab", () => {
  it("loads server summary with loading state, counts, distributions, most/recently used and unused count", async () => {
    const pending = deferred<MemorySummaryResponse>();
    vi.mocked(api.memorySummary).mockReturnValueOnce(pending.promise);
    renderPanel();
    await screen.findByText("يفضل المستخدم الردود المختصرة");
    fireEvent.click(screen.getByRole("tab", { name: "الملخص" }));

    expect(screen.getByText("جارٍ تحميل ملخص الذاكرة…")).toBeInTheDocument();
    expect(document.querySelector(".memory-summary .skeleton-card")).not.toBeNull();
    pending.resolve(summarySeed);
    await waitFor(() => expect(document.querySelector(".memory-summary-stats")).not.toBeNull());
    const summary = document.querySelector(".memory-summary") as HTMLElement;

    const stat = (label: string) => within(summary).getByText(label).closest(".memory-summary-stat") as HTMLElement;
    expect(within(stat("الذكريات النشطة")).getByText("7")).toBeInTheDocument();
    expect(within(stat("مراجعات معلّقة")).getByText("2")).toBeInTheDocument();
    expect(within(stat("مراجعات مرفوضة")).getByText("1")).toBeInTheDocument();
    expect(within(stat("غير مستخدمة")).getByText("3")).toBeInTheDocument();

    expect(within(summary).getByRole("heading", { name: "حسب النوع" })).toBeInTheDocument();
    expect(within(summary).getByRole("img", { name: "حقيقة: 4" })).toBeInTheDocument();
    expect(within(summary).getByRole("img", { name: "تفضيل: 2" })).toBeInTheDocument();
    expect(within(summary).getByRole("img", { name: "ملخص: 1" })).toBeInTheDocument();
    expect(within(summary).getByRole("heading", { name: "حسب النطاق" })).toBeInTheDocument();
    expect(within(summary).getByRole("img", { name: "عام: 4" })).toBeInTheDocument();
    expect(within(summary).getByRole("img", { name: "مشروع: 2" })).toBeInTheDocument();
    expect(within(summary).getByRole("img", { name: "جلسة: 1" })).toBeInTheDocument();

    expect(within(summary).getByText("الأكثر استخداماً")).toBeInTheDocument();
    expect(within(summary).getAllByText("يفضل المستخدم الردود المختصرة").length).toBeGreaterThanOrEqual(2);
    expect(within(summary).getByText((_, element) => (
      element?.tagName === "SPAN"
      && element.classList.contains("badge")
      && (element.textContent || "").includes("مرات الاستخدام: 5")
    ))).toBeInTheDocument();
    expect(within(summary).getByText("آخر استخدام")).toBeInTheDocument();
    expect(within(summary).getByText("هدف الجلسة الحالية")).toBeInTheDocument();
    expect(api.memorySummary).toHaveBeenCalledTimes(1);

    fireEvent.click(within(summary).getByRole("button", { name: "تحديث" }));
    await waitFor(() => expect(api.memorySummary).toHaveBeenCalledTimes(2));
  });

  it("shows the real empty summary state when every server count is zero", async () => {
    vi.mocked(api.memorySummary).mockResolvedValue({
      total_active: 0, pending_reviews: 0, refused_reviews: 0,
      by_kind: {}, by_scope: { global: 0, project: 0, session: 0 }, most_used: [], recently_used: [], unused_count: 0,
    });
    renderPanel();
    await screen.findByText("يفضل المستخدم الردود المختصرة");
    fireEvent.click(screen.getByRole("tab", { name: "الملخص" }));
    expect(await screen.findByText("لا توجد بيانات ملخصة بعد")).toBeInTheDocument();
    expect(screen.getByText("أضف ذكرى أو راجعها ليظهر الملخص.")).toBeInTheDocument();
    expect(document.querySelector(".memory-summary-stats")).toBeNull();
  });

  it("shows a real summary error with retry and recovers with server data", async () => {
    vi.mocked(api.memorySummary)
      .mockRejectedValueOnce(new Error("summary endpoint unavailable"))
      .mockResolvedValueOnce(summarySeed);
    renderPanel();
    await screen.findByText("يفضل المستخدم الردود المختصرة");
    fireEvent.click(screen.getByRole("tab", { name: "الملخص" }));

    expect(await screen.findByText("summary endpoint unavailable")).toBeInTheDocument();
    const alert = screen.getByRole("alert");
    fireEvent.click(within(alert).getByRole("button", { name: "إعادة المحاولة" }));
    await waitFor(() => expect(document.querySelector(".memory-summary-stats")).not.toBeNull());
    expect(within(document.querySelector(".memory-summary") as HTMLElement).getByText("الذكريات النشطة")).toBeInTheDocument();
    expect(api.memorySummary).toHaveBeenCalledTimes(2);
  });
});

});
