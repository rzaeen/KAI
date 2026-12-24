import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import LearningPanel from "../panels/LearningPanel";
import { api } from "../api";
import type { Instinct } from "../types";

vi.mock("../api", () => ({
  api: {
    learningStatus: vi.fn(),
    learningDrafts: vi.fn(),
    skillDrafts: vi.fn(),
    memoryReviews: vi.fn(),
    admitMemoryReview: vi.fn(),
    refuseMemoryReview: vi.fn(),
    approveSkillDraft: vi.fn(),
    refuseSkillDraft: vi.fn(),
    instincts: vi.fn(),
    createInstinct: vi.fn(),
    updateInstinct: vi.fn(),
    reviewInstinct: vi.fn(),
    deleteInstinct: vi.fn(),
    extractInstincts: vi.fn(),
  },
}));

const notify = vi.fn();

const instinctSeed: Instinct = {
  id: 1, text: "اقرأ الملف قبل تعديله", tags: ["سلامة", "كود"], scope: "global",
  status: "pending", confidence: 0.8, evidence: ["إيصال #3"], created_at: 1700000000, updated_at: 1700000000,
};
const instinctTwo: Instinct = {
  id: 2, text: "اسأل قبل حذف أي ملف", tags: [], scope: "project",
  status: "active", confidence: 0.65, evidence: [], created_at: 1700000100, updated_at: 1700000100,
};

function renderPanel(lang: "ar" | "en" = "ar") {
  return render(
    <I18nProvider initialLang={lang}>
      <LearningPanel notify={notify} />
    </I18nProvider>,
  );
}

function section() {
  return screen.getByRole("region", { name: /الحدوس/ });
}

function cardFor(text: string): HTMLElement {
  return screen.getByText(text).closest("article") as HTMLElement;
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  const fns = Object.values(api).filter((value): value is ReturnType<typeof vi.fn> => typeof value === "function" && "mock" in value);
  for (const fn of fns) (fn as ReturnType<typeof vi.fn>).mockReset();
  vi.mocked(api.learningStatus).mockResolvedValue({
    learning_loop_enabled: true, memory_nudges: false, session_summaries: true,
    pending_memory_reviews: 0, pending_skill_drafts: 0,
  });
  vi.mocked(api.learningDrafts).mockResolvedValue({ drafts: [] });
  vi.mocked(api.memoryReviews).mockResolvedValue({ reviews: [] });
  vi.mocked(api.instincts).mockResolvedValue({ instincts: [instinctSeed, instinctTwo] });
  vi.mocked(api.createInstinct).mockResolvedValue({
    instinct: { ...instinctSeed, id: 9, text: "حدس جديد", tags: ["مهم"], confidence: 0.7 },
  });
  vi.mocked(api.updateInstinct).mockResolvedValue({
    instinct: { ...instinctSeed, text: "نص محدّث", tags: ["سلامة"], confidence: 0.9 },
  });
  vi.mocked(api.reviewInstinct).mockImplementation(async (id, decision) => ({
    instinct: { ...(id === 1 ? instinctSeed : instinctTwo), status: decision },
  }));
  vi.mocked(api.deleteInstinct).mockResolvedValue({ deleted: true, id: 1 });
  vi.mocked(api.extractInstincts).mockResolvedValue({
    ok: true, created: [{ ...instinctSeed, id: 11, text: "حدس مستخرج" }], skipped: 1, source: "successful_tasks", count: 1,
  });
});

afterEach(() => {
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
  vi.restoreAllMocks();
});

describe("LearningPanel instincts section", () => {
  it("lists instincts, filter buttons and calls the status filter", async () => {
    renderPanel();
    const all = await screen.findByRole("region", { name: /الحدوس/ });
    expect(await within(all).findByText("اقرأ الملف قبل تعديله")).toBeInTheDocument();
    expect(within(all).getByText("اسأل قبل حذف أي ملف")).toBeInTheDocument();
    expect(within(all).getByText("معلّق")).toBeInTheDocument();
    expect(within(all).getByText("نشط")).toBeInTheDocument();
    expect(within(all).getByText("80%")).toBeInTheDocument();
    expect(within(all).getByText("سلامة")).toBeInTheDocument();
    expect(within(all).getByText("إيصال #3")).toBeInTheDocument();
    expect(api.instincts).toHaveBeenCalledWith(undefined);
    const filterGroup = within(all).getByRole("group", { name: "تصفية الحدوس" });
    fireEvent.click(within(filterGroup).getByRole("button", { name: "نشطة" }));
    await waitFor(() => expect(api.instincts).toHaveBeenLastCalledWith("active"));
  });

  it("validates and creates, edits, then deletes an instinct with confirmation and raw errors", async () => {
    renderPanel();
    const region = await screen.findByRole("region", { name: /الحدوس/ });
    await within(region).findByText("اقرأ الملف قبل تعديله");
    fireEvent.click(within(region).getByRole("button", { name: /حدس جديد/ }));
    let dialog = screen.getByRole("dialog", { name: "حدس جديد" });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الحدس" }));
    expect(within(dialog).getByText("اكتب نص الحدس.")).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText("نص الحدس"), { target: { value: "حدس جديد" } });
    fireEvent.change(within(dialog).getByLabelText("الوسوم (مفصولة بفواصل)"), { target: { value: "مهم, كود" } });
    fireEvent.change(within(dialog).getByLabelText("الثقة"), { target: { value: "2" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الحدس" }));
    expect(within(dialog).getByText("أدخل ثقة بين 0 و1.")).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText("الثقة"), { target: { value: "0.7" } });
    vi.mocked(api.createInstinct).mockRejectedValueOnce(new Error("refusing to store a secret in an instinct"));
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الحدس" }));
    expect(await within(dialog).findByText(/refusing to store a secret/)).toBeInTheDocument();
    vi.mocked(api.instincts).mockResolvedValueOnce({ instincts: [instinctSeed, instinctTwo, { ...instinctSeed, id: 9, text: "حدس جديد" }] });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الحدس" }));
    await waitFor(() => expect(api.createInstinct).toHaveBeenLastCalledWith({
      text: "حدس جديد", tags: ["مهم", "كود"], scope: "global", confidence: 0.7,
    }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await within(region).findByText("حدس جديد", { selector: ".instinct-text" })).toBeInTheDocument();

    fireEvent.click(within(cardFor("اقرأ الملف قبل تعديله")).getByRole("button", { name: /تعديل:/ }));
    dialog = screen.getByRole("dialog", { name: "تعديل الحدس" });
    fireEvent.change(within(dialog).getByLabelText("نص الحدس"), { target: { value: "نص محدّث" } });
    fireEvent.change(within(dialog).getByLabelText("الثقة"), { target: { value: "0.9" } });
    vi.mocked(api.instincts).mockResolvedValue({
      instincts: [
        { ...instinctSeed, text: "نص محدّث", tags: ["سلامة"], confidence: 0.9 },
        instinctTwo,
        { ...instinctSeed, id: 9, text: "حدس جديد" },
      ],
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الحدس" }));
    await waitFor(() => expect(api.updateInstinct).toHaveBeenCalledWith(1, expect.objectContaining({ text: "نص محدّث", tags: ["سلامة", "كود"], confidence: 0.9 })));
    expect(await within(region).findByText("نص محدّث")).toBeInTheDocument();

    fireEvent.click(within(cardFor("نص محدّث")).getByRole("button", { name: /حذف الحدس:/ }));
    const delDialog = screen.getByRole("dialog", { name: "حذف الحدس؟" });
    vi.mocked(api.deleteInstinct).mockRejectedValueOnce(new Error("instinct delete failed"));
    fireEvent.click(within(delDialog).getByRole("button", { name: "حذف الحدس" }));
    expect(await within(delDialog).findByText("instinct delete failed")).toBeInTheDocument();
    fireEvent.click(within(delDialog).getByRole("button", { name: "حذف الحدس" }));
    await waitFor(() => expect(api.deleteInstinct).toHaveBeenLastCalledWith(1));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(within(region).queryByText("نص محدّث")).not.toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("حُذف الحدس.");
  });

  it("reviews an instinct as active, rejected, or back to pending and shows raw errors", async () => {
    renderPanel();
    const region = await screen.findByRole("region", { name: /الحدوس/ });
    await within(region).findByText("اقرأ الملف قبل تعديله");
    const card = cardFor("اقرأ الملف قبل تعديله");
    vi.mocked(api.reviewInstinct).mockRejectedValueOnce(new Error("review locked"));
    fireEvent.click(within(card).getByRole("button", { name: "اعتماد" }));
    expect(await within(region).findByText("review locked")).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "اعتماد" }));
    await waitFor(() => expect(api.reviewInstinct).toHaveBeenLastCalledWith(1, "active"));
    expect(await within(card).findByText("نشط")).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "رفض" }));
    await waitFor(() => expect(api.reviewInstinct).toHaveBeenLastCalledWith(1, "rejected"));
    expect(await within(card).findByText("مرفوض")).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "إعادة للمعلّق" }));
    await waitFor(() => expect(api.reviewInstinct).toHaveBeenLastCalledWith(1, "pending"));
    expect(await within(card).findByText("معلّق")).toBeInTheDocument();
  });

  it("extracts pending proposals with visible count or an honest empty/error state", async () => {
    renderPanel();
    const region = await screen.findByRole("region", { name: /الحدوس/ });
    await within(region).findByText("اقرأ الملف قبل تعديله");
    vi.mocked(api.instincts).mockResolvedValueOnce({ instincts: [instinctSeed, instinctTwo, { ...instinctSeed, id: 11, text: "حدس مستخرج" }] });
    fireEvent.click(within(region).getByRole("button", { name: /استخراج من المهام الناجحة/ }));
    await waitFor(() => expect(api.extractInstincts).toHaveBeenCalledTimes(1));
    expect(await within(region).findByText(/مقترحات مستخرجة/)).toBeInTheDocument();
    expect(within(region).getByText(/متخطّى/)).toBeInTheDocument();
    expect(within(region).getByText(/الاستخراج ينشئ مقترحات معلّقة فقط/)).toBeInTheDocument();

    vi.mocked(api.extractInstincts).mockResolvedValueOnce({ ok: true, created: [], skipped: 0, count: 0 });
    fireEvent.click(within(region).getByRole("button", { name: /استخراج من المهام الناجحة/ }));
    expect(await within(region).findByText("لم تُستخرج حدوس جديدة (لا توجد مهام ناجحة كافية أو لا تغييرات).")).toBeInTheDocument();

    vi.mocked(api.extractInstincts).mockRejectedValueOnce(new Error("no model configured (ValueError)"));
    fireEvent.click(within(region).getByRole("button", { name: /استخراج من المهام الناجحة/ }));
    expect(await within(region).findByText("no model configured (ValueError)")).toBeInTheDocument();
  });

  it("shows empty, error and retry states", async () => {
    vi.mocked(api.instincts).mockRejectedValueOnce(new Error("instincts store offline")).mockResolvedValueOnce({ instincts: [] });
    renderPanel();
    const region = await screen.findByRole("region", { name: /الحدوس/ });
    expect(await within(region).findByText("instincts store offline")).toBeInTheDocument();
    fireEvent.click(within(region).getByRole("button", { name: "إعادة المحاولة" }));
    expect(await within(region).findByText("لا توجد حدوس في هذا التصنيف.")).toBeInTheDocument();
  });

  it("renders English labels inside LearningPanel", async () => {
    renderPanel("en");
    const region = await screen.findByRole("region", { name: /Instincts/ });
    expect(await within(region).findByText("اقرأ الملف قبل تعديله")).toBeInTheDocument();
    expect(within(region).getByRole("button", { name: "New instinct" })).toBeInTheDocument();
    expect(within(region).getAllByText("Pending").length).toBeGreaterThan(0);
  });
});
