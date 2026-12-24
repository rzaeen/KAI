import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import LearningPanel from "../panels/LearningPanel";
import { api } from "../api";
import type { LearningStatus, MemoryReview, SkillDraft } from "../types";

vi.mock("../api", () => ({
  api: {
    learningStatus: vi.fn(),
    skillDrafts: vi.fn(),
    memoryReviews: vi.fn(),
    admitMemoryReview: vi.fn(),
    refuseMemoryReview: vi.fn(),
    approveSkillDraft: vi.fn(),
    refuseSkillDraft: vi.fn(),
  },
}));

const notify = vi.fn();

const statusSeed: LearningStatus = {
  learning_loop_enabled: true, memory_nudges: false, session_summaries: true,
  pending_memory_reviews: 1, pending_skill_drafts: 2,
};

const reviewSeed: MemoryReview = {
  id: 31, candidate: "المستخدم يفضل الردود المختصرة", kind: "preference", tags: "أسلوب",
  scope: "global", decision: "deferred", reason: "تكررت في الجلسة", created_at: 1700000000, decided_at: null,
};

const draftNew: SkillDraft = {
  id: 7, name: "release-checklist", base_skill: "", kind: "new",
  description: "قائمة تحقق للإصدار", instructions: "١. شغّل الاختبارات\n٢. راجع التغييرات",
  tags: "إصدار", status: "pending", source_session_id: "sess-1", source_run_id: "run-9",
  reason: "تكرر سير العمل", reviewer: "", created_at: 1700000100, decided_at: null,
};
const draftImprove: SkillDraft = {
  id: 8, name: "writing", base_skill: "writing", kind: "improvement",
  description: "تحسين صياغة التقارير", instructions: "أضف ملخصاً في البداية",
  tags: "", status: "pending", reason: "طلب المستخدم", reviewer: "", created_at: 1700000200, decided_at: null,
};

function renderPanel(initialLang: "ar" | "en" = "ar") {
  return render(
    <I18nProvider initialLang={initialLang}>
      <LearningPanel notify={notify} />
    </I18nProvider>,
  );
}

function draftCard(name: string): HTMLElement {
  return screen.getByRole("heading", { level: 3, name }).closest("article") as HTMLElement;
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  for (const fn of [
    api.learningStatus, api.skillDrafts, api.memoryReviews, api.admitMemoryReview,
    api.refuseMemoryReview, api.approveSkillDraft, api.refuseSkillDraft,
  ]) vi.mocked(fn).mockReset();
  vi.mocked(api.learningStatus).mockResolvedValue(statusSeed);
  vi.mocked(api.skillDrafts).mockResolvedValue({ drafts: [draftNew, draftImprove] });
  vi.mocked(api.memoryReviews).mockResolvedValue({ reviews: [reviewSeed] });
  vi.mocked(api.admitMemoryReview).mockResolvedValue({
    review: { ...reviewSeed, decision: "admitted" },
    memory: {
      id: 99, content: reviewSeed.candidate, kind: "preference", tags: "أسلوب", scope: "global",
      reason: "موافقة", created_at: 1, updated_at: 1,
    },
  });
  vi.mocked(api.refuseMemoryReview).mockResolvedValue({ review: { ...reviewSeed, decision: "refused" } });
  vi.mocked(api.approveSkillDraft).mockImplementation(async (id, reason) => ({
    draft: { ...(id === 7 ? draftNew : draftImprove), status: "approved", reason, reviewer: "user", decided_at: 1700001000 },
    activation: id === 7 ? { ok: true, skill: { name: "release-checklist" } } : null,
  }));
  vi.mocked(api.refuseSkillDraft).mockImplementation(async (id, reason) => ({
    draft: { ...(id === 7 ? draftNew : draftImprove), status: "refused", reason, reviewer: "user", decided_at: 1700001000 },
    activation: null,
  }));
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("LearningPanel", () => {
  it("shows loading, real empty states and raw errors with retry", async () => {
    const statusD = deferred<LearningStatus>();
    const draftsD = deferred<{ drafts: SkillDraft[] }>();
    const reviewsD = deferred<{ reviews: MemoryReview[] }>();
    vi.mocked(api.learningStatus).mockReturnValueOnce(statusD.promise);
    vi.mocked(api.skillDrafts).mockReturnValueOnce(draftsD.promise);
    vi.mocked(api.memoryReviews).mockReturnValueOnce(reviewsD.promise);
    renderPanel();

    expect(screen.getByRole("heading", { level: 1, name: "التعلم" })).toBeInTheDocument();
    expect(screen.getByText("جارٍ تحميل بيانات التعلم…")).toBeInTheDocument();
    statusD.resolve({ ...statusSeed, pending_memory_reviews: 0, pending_skill_drafts: 0 });
    draftsD.resolve({ drafts: [] });
    reviewsD.resolve({ reviews: [] });
    expect(await screen.findByText("لا توجد مقترحات ذاكرة معلّقة.")).toBeInTheDocument();
    expect(screen.getByText("لا توجد مسودات مهارات.")).toBeInTheDocument();
    expect(screen.getByText("حلقة التعلم مفعّلة")).toBeInTheDocument();
    expect(screen.getByText(/تنبيهات الذاكرة: متوقف/)).toBeInTheDocument();
    expect(screen.getByText(/ملخصات الجلسات: مفعّل/)).toBeInTheDocument();
  });

  it("shows raw loading errors and recovers through retry", async () => {
    vi.mocked(api.learningStatus).mockRejectedValueOnce(new Error("learning store unavailable"));
    renderPanel();
    expect(await screen.findByText("learning store unavailable")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("learning store unavailable");
    fireEvent.click(screen.getByRole("button", { name: /إعادة المحاولة/ }));
    expect(await screen.findByText("release-checklist")).toBeInTheDocument();
    expect(api.learningStatus).toHaveBeenCalledTimes(2);
  });

  it("previews content, requires a written reason and admits a memory proposal through the real API", async () => {
    renderPanel();
    expect(await screen.findByText("المستخدم يفضل الردود المختصرة")).toBeInTheDocument();
    expect(screen.getByText("المستخدم يفضل الردود المختصرة")).toBeInTheDocument();
    expect(screen.getByText(/تكررت في الجلسة/)).toBeInTheDocument();
    expect(screen.getByText("قائمة تحقق للإصدار")).toBeInTheDocument();
    expect(screen.getByText(/١. شغّل الاختبارات/)).toBeInTheDocument();
    expect(screen.getByText("مهارة جديدة")).toBeInTheDocument();
    expect(screen.getByText("تحسين مهارة")).toBeInTheDocument();
    expect(screen.getByText(/الجلسة المصدر/)).toBeInTheDocument();
    expect(screen.getByText("sess-1")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "اعتماد الذكرى" }));
    const dialog = screen.getByRole("dialog", { name: "قبول الاقتراح في الذاكرة" });
    expect(within(dialog).getByText("المستخدم يفضل الردود المختصرة")).toBeInTheDocument();
    const confirm = within(dialog).getByRole("button", { name: "قبول الذكرى" });
    expect(confirm).toBeDisabled();
    const reason = within(dialog).getByLabelText("سبب القرار (مطلوب)");
    fireEvent.change(reason, { target: { value: "   " } });
    expect(within(dialog).getByText("السبب مطلوب.")).toBeInTheDocument();
    expect(confirm).toBeDisabled();
    fireEvent.change(reason, { target: { value: "ملاحظة متكررة ومفيدة" } });
    expect(confirm).toBeEnabled();
    fireEvent.click(confirm);

    await waitFor(() => expect(api.admitMemoryReview).toHaveBeenCalledWith(31, "ملاحظة متكررة ومفيدة"));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.queryByText("المستخدم يفضل الردود المختصرة")).not.toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("قُبل الاقتراح وأُضيف إلى الذاكرة");
    expect(screen.getByText("مقترحات ذاكرة معلّقة").closest(".learning-stat")?.textContent).toContain("0");
  });

  it("approves and refuses skill drafts with reasons and shows activation failures from the server", async () => {
    renderPanel();
    await screen.findByText("release-checklist");
    expect(api.memoryReviews).toHaveBeenCalledWith("deferred");

    const first = draftCard("release-checklist");
    fireEvent.click(within(first).getByRole("button", { name: "اعتماد المسودة" }));
    let dialog = screen.getByRole("dialog", { name: "اعتماد مسودة المهارة؟" });
    expect(within(dialog).getByText(/١. شغّل الاختبارات/)).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText("سبب القرار (مطلوب)"), { target: { value: "مفيدة ومختبرة" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "اعتماد المسودة" }));
    await waitFor(() => expect(api.approveSkillDraft).toHaveBeenCalledWith(7, "مفيدة ومختبرة"));
    await waitFor(() => expect(within(first).getByText("معتمدة")).toBeInTheDocument());
    expect(screen.getByText(/أُنشئت المهارة من المسودة/)).toBeInTheDocument();
    expect(within(first).queryByRole("button", { name: "اعتماد المسودة" })).not.toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("اعتُمدت المسودة.");

    const second = draftCard("writing");
    fireEvent.click(within(second).getByRole("button", { name: "رفض المسودة" }));
    dialog = screen.getByRole("dialog", { name: "رفض مسودة المهارة؟" });
    fireEvent.change(within(dialog).getByLabelText("سبب القرار (مطلوب)"), { target: { value: "غير مناسبة" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "رفض المسودة" }));
    await waitFor(() => expect(api.refuseSkillDraft).toHaveBeenCalledWith(8, "غير مناسبة"));
    await waitFor(() => expect(within(second).getByText("مرفوضة")).toBeInTheDocument());
    expect(notify).toHaveBeenCalledWith("رُفضت المسودة.");

    vi.mocked(api.skillDrafts).mockResolvedValueOnce({ drafts: [{ ...draftNew, id: 9, name: "duplicate-skill" }] });
    fireEvent.click(screen.getByRole("button", { name: /تحديث/ }));
    const third = await waitFor(() => draftCard("duplicate-skill"));
    vi.mocked(api.approveSkillDraft).mockResolvedValueOnce({
      draft: { ...draftNew, id: 9, name: "duplicate-skill", status: "approved", reason: "موافق" },
      activation: { ok: false, error: "a skill with this name already exists" },
    });
    fireEvent.click(within(third).getByRole("button", { name: "اعتماد المسودة" }));
    dialog = screen.getByRole("dialog", { name: "اعتماد مسودة المهارة؟" });
    fireEvent.change(within(dialog).getByLabelText("سبب القرار (مطلوب)"), { target: { value: "موافق" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "اعتماد المسودة" }));
    expect(await screen.findByText("a skill with this name already exists")).toBeInTheDocument();
    expect(screen.getByText("اعتُمدت المسودة لكن تعذّر إنشاء المهارة")).toBeInTheDocument();
    expect(within(third).getByText("معتمدة")).toBeInTheDocument();
  });

  it("keeps raw decision errors in the dialog and filters drafts by status", async () => {
    vi.mocked(api.approveSkillDraft).mockRejectedValueOnce(new Error("skill draft '7' is already approved"));
    renderPanel();
    await screen.findByText("release-checklist");
    const card = draftCard("release-checklist");
    fireEvent.click(within(card).getByRole("button", { name: "اعتماد المسودة" }));
    const dialog = screen.getByRole("dialog", { name: "اعتماد مسودة المهارة؟" });
    fireEvent.change(within(dialog).getByLabelText("سبب القرار (مطلوب)"), { target: { value: "سبب واضح" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "اعتماد المسودة" }));
    expect(await within(dialog).findByText("skill draft '7' is already approved")).toBeInTheDocument();
    expect(within(dialog).getByText("تعذّر تنفيذ القرار")).toBeInTheDocument();
    expect(within(card).getByText("معلّقة")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "إلغاء" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "معلّقة" }));
    expect(screen.getByText("release-checklist")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "معتمدة" }));
    expect(screen.queryByText("release-checklist")).not.toBeInTheDocument();
    expect(await screen.findByText("لا توجد مسودات مهارات.")).toBeInTheDocument();
    expect(api.skillDrafts).toHaveBeenCalledTimes(1);
  });

  it("renders English labels", async () => {
    renderPanel("en");
    expect(await screen.findByRole("heading", { level: 1, name: "Learning" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Approve draft" })).toHaveLength(2);
    expect(screen.getByRole("button", { name: "Admit memory" })).toBeInTheDocument();
  });
});
