import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import PlansPanel from "../panels/PlansPanel";
import { api } from "../api";
import type { PlanDetail, PlanSummary } from "../types";

vi.mock("../api", () => ({
  api: {
    plans: vi.fn(),
    plan: vi.fn(),
    createPlan: vi.fn(),
    runPlan: vi.fn(),
    stopPlan: vi.fn(),
  },
}));

const notify = vi.fn();

const planRunning: PlanSummary = {
  id: "p-running",
  goal: "تشغيل الاختبارات ومراجعة النتائج",
  status: "running",
  nodes_total: 4,
  nodes_done: 1,
  nodes_failed: 1,
  max_parallel: 2,
  created_at: 1700000000,
  updated_at: 1700000100,
  error: null,
};

const planDone: PlanSummary = {
  id: "p-done",
  goal: "تلخيص التقرير النهائي",
  status: "verified",
  nodes_total: 2,
  nodes_done: 2,
  nodes_failed: 0,
  max_parallel: 1,
  created_at: 1700000200,
  updated_at: 1700000300,
  error: null,
};

const detailRunning: PlanDetail = {
  ...planRunning,
  nodes: [
    {
      node_id: "n1", title: "جمع البيانات", prompt: "اجمع بيانات المشروع من الملفات.",
      depends_on: [], verify: false, status: "done", output: "تم جمع 3 ملفات", error: null,
      evidence_status: "verified", started_at: 1700000001, finished_at: 1700000005,
    },
    {
      node_id: "n2", title: "تحليل النتائج", prompt: "حلّل النتائج المستخرجة.",
      depends_on: ["n1"], verify: true, status: "running", output: "", error: null,
      evidence_status: null, started_at: 1700000006, finished_at: null,
    },
    {
      node_id: "n3", title: "مراجعة الحواف", prompt: "راجع الحالات الحدية.",
      depends_on: ["n1"], verify: true, status: "failed", output: "", error: "فشل التحليل بسبب ملف تالف",
      evidence_status: "reported_done", started_at: 1700000007, finished_at: 1700000010,
    },
    {
      node_id: "n4", title: "كتابة التقرير", prompt: "اكتب التقرير النهائي.",
      depends_on: ["n2", "n3"], verify: true, status: "pending", output: "", error: null,
      evidence_status: null, started_at: null, finished_at: null,
    },
  ],
};

const detailDone: PlanDetail = {
  ...planDone,
  status: "completed",
  nodes_total: 2,
  nodes_done: 2,
  nodes_failed: 0,
  nodes: [
    {
      node_id: "a", title: "قراءة التقرير", prompt: "اقرأ التقرير.", depends_on: [], verify: false,
      status: "done", output: "تم", error: null, evidence_status: "verified",
    },
    {
      node_id: "b", title: "كتابة الملخص", prompt: "اكتب الملخص.", depends_on: ["a"], verify: true,
      status: "done", output: "الملخص جاهز", error: null, evidence_status: "verified",
    },
  ],
};

const planQueued: PlanSummary = {
  id: "p-queued", goal: "خطة في الانتظار", status: "queued", nodes_total: 1, nodes_done: 0,
  nodes_failed: 0, max_parallel: 2, created_at: 1700000000, updated_at: 1700000100, error: null,
};

const detailQueued: PlanDetail = {
  ...planQueued,
  nodes: [{
    node_id: "one", title: "العقدة الوحيدة", prompt: "نفّذ المهمة", depends_on: [], verify: false,
    status: "pending", output: "", error: null, evidence_status: null,
  }],
};

function renderPanel(initialLang: "ar" | "en" = "ar") {
  return render(
    <I18nProvider initialLang={initialLang}>
      <PlansPanel notify={notify} />
    </I18nProvider>,
  );
}

function detailCard(): HTMLElement {
  const card = document.querySelector(".plan-detail-card");
  if (!card) throw new Error("plan detail card not found");
  return card as HTMLElement;
}

function nodeCard(title: string): HTMLElement {
  const card = screen.getByText(title).closest(".plan-node-card");
  if (!card) throw new Error(`node card not found: ${title}`);
  return card as HTMLElement;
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
  for (const fn of [api.plans, api.plan, api.createPlan, api.runPlan, api.stopPlan]) {
    vi.mocked(fn).mockReset();
  }
  vi.mocked(api.plans).mockResolvedValue({ plans: [] });
  vi.mocked(api.plan).mockResolvedValue({ plan: detailDone });
  vi.mocked(api.createPlan).mockResolvedValue({ plan: detailDone });
  vi.mocked(api.runPlan).mockResolvedValue({ plan: planRunning });
  vi.mocked(api.stopPlan).mockResolvedValue({ plan: { ...planRunning, status: "stopped" } });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("PlansPanel list and details", () => {
  it("loads plans, auto-selects the first one and shows grouped nodes, dependencies, evidence and collapsible output", async () => {
    vi.mocked(api.plans).mockResolvedValue({ plans: [planRunning, planDone] });
    vi.mocked(api.plan).mockImplementation(async (id: string | number) => ({ plan: String(id) === "p-running" ? detailRunning : detailDone }));
    renderPanel();

    const runningButton = await screen.findByRole("button", { name: /تشغيل الاختبارات ومراجعة النتائج/ });
    await waitFor(() => expect(runningButton).toHaveAttribute("aria-pressed", "true"));
    const doneButton = screen.getByRole("button", { name: /تلخيص التقرير النهائي/ });
    await waitFor(() => expect(doneButton).toHaveAttribute("aria-pressed", "false"));
    expect(within(doneButton).getByText("مُتحققة بالأدلة")).toBeInTheDocument();
    expect(within(runningButton).getByText(/1\/4/)).toBeInTheDocument();
    expect(within(runningButton).getByText(/عقد فاشلة: 1/)).toBeInTheDocument();

    await waitFor(() => expect(api.plan).toHaveBeenCalledWith("p-running"));
    const detail = detailCard();
    expect(within(detail).getByRole("heading", { level: 2, name: "تشغيل الاختبارات ومراجعة النتائج" })).toBeInTheDocument();
    const detailBadges = detail.querySelector(".plan-detail-badges") as HTMLElement;
    expect(within(detailBadges).getByText("قيد التشغيل")).toBeInTheDocument();
    expect(within(detailBadges).getByText("1/4")).toBeInTheDocument();
    expect(within(detail).getByRole("img", { name: "التقدم: 1/4" })).toBeInTheDocument();

    expect(within(detail).getByRole("heading", { level: 3, name: /المجموعة 1/ })).toBeInTheDocument();
    expect(within(detail).getByRole("heading", { level: 3, name: /المجموعة 2/ })).toBeInTheDocument();
    expect(within(detail).getByRole("heading", { level: 3, name: /المجموعة 3/ })).toBeInTheDocument();

    const n1 = nodeCard("جمع البيانات");
    expect(within(n1).getByText("منجزة")).toBeInTheDocument();
    expect(within(n1).getByText("مُتحقق")).toBeInTheDocument();
    expect(within(n1).getByRole("button", { name: "عرض المخرجات" })).toHaveAttribute("aria-expanded", "false");
    expect(within(n1).queryByText("تم جمع 3 ملفات")).not.toBeInTheDocument();
    fireEvent.click(within(n1).getByRole("button", { name: "عرض المخرجات" }));
    expect(within(n1).getByText("تم جمع 3 ملفات")).toBeInTheDocument();
    fireEvent.click(within(n1).getByRole("button", { name: "إخفاء المخرجات" }));
    expect(within(n1).queryByText("تم جمع 3 ملفات")).not.toBeInTheDocument();

    const n2 = nodeCard("تحليل النتائج");
    expect(within(n2).getByText("قيد التشغيل")).toBeInTheDocument();
    expect(within(n2).getByText("تحقق مطلوب")).toBeInTheDocument();
    expect(within(n2).getByText("n1")).toBeInTheDocument();

    const n3 = nodeCard("مراجعة الحواف");
    expect(within(n3).getByText("فاشلة")).toBeInTheDocument();
    expect(within(n3).getByText("تم معلن")).toBeInTheDocument();
    expect(within(n3).getByText("فشل التحليل بسبب ملف تالف")).toBeInTheDocument();

    const n4 = nodeCard("كتابة التقرير");
    expect(within(n4).getByText("في الانتظار")).toBeInTheDocument();
    expect(within(n4).getByText("n2")).toBeInTheDocument();
    expect(within(n4).getByText("n3")).toBeInTheDocument();

    fireEvent.click(doneButton);
    await waitFor(() => expect(api.plan).toHaveBeenLastCalledWith("p-done"));
    expect(within(detailCard()).getByRole("heading", { level: 2, name: "تلخيص التقرير النهائي" })).toBeInTheDocument();
  });

  it("filters plans by search and status, clears filters, and opens the manual refresh", async () => {
    vi.mocked(api.plans).mockResolvedValue({ plans: [planRunning, planDone] });
    vi.mocked(api.plan).mockImplementation(async (id: string | number) => ({ plan: String(id) === "p-running" ? detailRunning : detailDone }));
    renderPanel();
    await screen.findByRole("button", { name: /تشغيل الاختبارات/ });
    await waitFor(() => expect(detailCard()).toBeInTheDocument());

    const search = screen.getByLabelText("ابحث في الخطط…");
    fireEvent.change(search, { target: { value: "تلخيص" } });
    expect(screen.queryByRole("button", { name: /تشغيل الاختبارات/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /تلخيص التقرير النهائي/ })).toBeInTheDocument();
    fireEvent.change(search, { target: { value: "" } });

    fireEvent.change(screen.getByLabelText("تصفية الحالة"), { target: { value: "verified" } });
    expect(screen.getByRole("button", { name: /تلخيص التقرير النهائي/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /تشغيل الاختبارات/ })).not.toBeInTheDocument();

    fireEvent.change(search, { target: { value: "لا يوجد" } });
    expect(screen.getByText("لا توجد خطط مطابقة")).toBeInTheDocument();
    expect(api.plans).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "مسح الفلاتر" }));
    expect(screen.getByRole("button", { name: /تشغيل الاختبارات/ })).toBeInTheDocument();

    vi.mocked(api.plans).mockResolvedValue({ plans: [{ ...planRunning, status: "completed", nodes_done: 4, nodes_failed: 0 }, planDone] });
    vi.mocked(api.plan).mockResolvedValue({ plan: { ...detailRunning, status: "completed", nodes_done: 4, nodes_failed: 0 } });
    fireEvent.click(screen.getByRole("button", { name: "تحديث" }));
    await waitFor(() => expect(api.plans).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(api.plan).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(within(detailCard()).getByText("مكتملة")).toBeInTheDocument());
  });

  it("shows loading skeleton, empty state and a real list error with retry", async () => {
    const pending = deferred<{ plans: PlanSummary[] }>();
    vi.mocked(api.plans).mockReturnValueOnce(pending.promise);
    const first = renderPanel();
    expect(document.querySelectorAll(".skeleton-card").length).toBeGreaterThan(0);
    pending.resolve({ plans: [] });
    expect(await screen.findByText("لا توجد خطط بعد")).toBeInTheDocument();
    expect(screen.getByText("اختر خطة من القائمة لعرض تفاصيلها.")).toBeInTheDocument();
    first.unmount();
    vi.mocked(api.plans).mockClear();

    vi.mocked(api.plans)
      .mockRejectedValueOnce(new Error("plans offline"))
      .mockResolvedValueOnce({ plans: [planDone] });
    vi.mocked(api.plan).mockResolvedValue({ plan: detailDone });
    renderPanel();
    expect(await screen.findByText("plans offline")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "إعادة المحاولة" }));
    expect(await screen.findByRole("button", { name: /تلخيص التقرير النهائي/ })).toBeInTheDocument();
    expect(api.plans).toHaveBeenCalledTimes(2);
  });
});

describe("PlansPanel create form", () => {
  it("validates locally: required fields, bounds, duplicate ids, missing references and cycles", async () => {
    renderPanel();
    await screen.findByText("لا توجد خطط بعد");

    fireEvent.click(screen.getByRole("button", { name: "إضافة عقدة" }));
    expect(screen.getAllByText(/^العقدة \d+/)).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "حذف العقدة 2" }));
    expect(screen.getAllByText(/^العقدة \d+/)).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "إنشاء" }));
    expect(await screen.findByText("هدف الخطة مطلوب.")).toBeInTheDocument();
    expect(screen.getByText(/معرّف العقدة مطلوب \(العقدة 1\)/)).toBeInTheDocument();
    expect(screen.getByText(/عنوان العقدة مطلوب \(العقدة 1\)/)).toBeInTheDocument();
    expect(screen.getByText(/أمر العقدة مطلوب \(العقدة 1\)/)).toBeInTheDocument();
    expect(api.createPlan).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("هدف الخطة"), { target: { value: "هدف صالح" } });
    fireEvent.change(screen.getByLabelText("أقصى تنفيذ متوازٍ"), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("معرّف العقدة 1"), { target: { value: "bad id" } });
    fireEvent.change(screen.getByLabelText("عنوان العقدة 1"), { target: { value: "أولاً" } });
    fireEvent.change(screen.getByLabelText("أمر العقدة 1"), { target: { value: "نفّذ أولاً" } });
    fireEvent.change(screen.getByLabelText("الاعتماديات (مفصولة بفواصل) 1"), { target: { value: "missing" } });
    fireEvent.click(screen.getByRole("button", { name: "إنشاء" }));
    expect(screen.getAllByText(/معرّف العقدة يجب أن يكون/).length).toBeGreaterThanOrEqual(1);
    fireEvent.change(screen.getByLabelText("معرّف العقدة 1"), { target: { value: "n1" } });
    fireEvent.click(screen.getByRole("button", { name: "إضافة عقدة" }));
    fireEvent.change(screen.getByLabelText("معرّف العقدة 2"), { target: { value: "n1" } });
    fireEvent.change(screen.getByLabelText("عنوان العقدة 2"), { target: { value: "ثانياً" } });
    fireEvent.change(screen.getByLabelText("أمر العقدة 2"), { target: { value: "نفّذ ثانياً" } });
    fireEvent.click(screen.getByRole("button", { name: "إنشاء" }));

    expect(screen.getByText(/أقصى تنفيذ متوازٍ يجب أن يكون/)).toBeInTheDocument();
    expect(screen.getAllByText(/معرّف العقدة مكرر: n1/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/اعتمادية غير موجودة: missing/).length).toBeGreaterThanOrEqual(1);
    expect(api.createPlan).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("أقصى تنفيذ متوازٍ"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("معرّف العقدة 2"), { target: { value: "n2" } });
    fireEvent.change(screen.getByLabelText("الاعتماديات (مفصولة بفواصل) 1"), { target: { value: "n2" } });
    fireEvent.change(screen.getByLabelText("الاعتماديات (مفصولة بفواصل) 2"), { target: { value: "n1" } });
    fireEvent.click(screen.getByRole("button", { name: "إنشاء" }));
    expect(screen.getByText(/الاعتماديات تحتوي على دورة/)).toBeInTheDocument();
    expect(api.createPlan).not.toHaveBeenCalled();
  });

  it("supports adding/removing nodes and creates a valid plan with the exact payload", async () => {
    const createdSummary: PlanSummary = {
      id: "p-new", goal: "هدف جديد", status: "queued", nodes_total: 2, nodes_done: 0,
      nodes_failed: 0, max_parallel: 3, created_at: 1700000000, updated_at: 1700000000, error: null,
    };
    const createdDetail: PlanDetail = {
      ...createdSummary,
      nodes: [
        { node_id: "n1", title: "أول", prompt: "نفّذ أول", depends_on: [], verify: false, status: "pending", output: "", error: null, evidence_status: null },
        { node_id: "n2", title: "ثانٍ", prompt: "نفّذ ثانياً", depends_on: ["n1"], verify: true, status: "pending", output: "", error: null, evidence_status: null },
      ],
    };
    vi.mocked(api.createPlan).mockResolvedValue({ plan: createdDetail });
    vi.mocked(api.plan).mockResolvedValue({ plan: createdDetail });
    renderPanel();
    await screen.findByText("لا توجد خطط بعد");

    fireEvent.change(screen.getByLabelText("هدف الخطة"), { target: { value: "هدف جديد" } });
    fireEvent.change(screen.getByLabelText("أقصى تنفيذ متوازٍ"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("معرّف العقدة 1"), { target: { value: "n1" } });
    fireEvent.change(screen.getByLabelText("عنوان العقدة 1"), { target: { value: "أول" } });
    fireEvent.change(screen.getByLabelText("أمر العقدة 1"), { target: { value: "نفّذ أول" } });
    fireEvent.click(screen.getByRole("button", { name: "إضافة عقدة" }));
    fireEvent.change(screen.getByLabelText("معرّف العقدة 2"), { target: { value: "n2" } });
    fireEvent.change(screen.getByLabelText("عنوان العقدة 2"), { target: { value: "ثانٍ" } });
    fireEvent.change(screen.getByLabelText("أمر العقدة 2"), { target: { value: "نفّذ ثانياً" } });
    fireEvent.change(screen.getByLabelText("الاعتماديات (مفصولة بفواصل) 2"), { target: { value: "n1" } });
    fireEvent.click(screen.getByLabelText("التحقق بالدليل 2"));
    fireEvent.click(screen.getByRole("button", { name: "إنشاء" }));

    await waitFor(() => expect(api.createPlan).toHaveBeenCalledWith({
      goal: "هدف جديد",
      max_parallel: 3,
      nodes: [
        { id: "n1", title: "أول", prompt: "نفّذ أول", depends_on: [], verify: false },
        { id: "n2", title: "ثانٍ", prompt: "نفّذ ثانياً", depends_on: ["n1"], verify: true },
      ],
    }));
    expect(notify).toHaveBeenCalledWith("أُنشئت الخطة");
    expect((screen.getByLabelText("هدف الخطة") as HTMLTextAreaElement).value).toBe("");
    expect(screen.getAllByText(/^العقدة \d+/)).toHaveLength(1);
    expect(await screen.findByRole("button", { name: /هدف جديد/ })).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(api.plan).toHaveBeenCalledWith("p-new"));
    expect(within(detailCard()).getByRole("heading", { level: 2, name: "هدف جديد" })).toBeInTheDocument();
  });

  it("shows the raw server validation error without dropping form inputs", async () => {
    vi.mocked(api.createPlan).mockRejectedValue(new Error("nodes[0].id is invalid"));
    renderPanel();
    await screen.findByText("لا توجد خطط بعد");
    fireEvent.change(screen.getByLabelText("هدف الخطة"), { target: { value: "هدف يبقى" } });
    fireEvent.change(screen.getByLabelText("معرّف العقدة 1"), { target: { value: "n1" } });
    fireEvent.change(screen.getByLabelText("عنوان العقدة 1"), { target: { value: "عنوان" } });
    fireEvent.change(screen.getByLabelText("أمر العقدة 1"), { target: { value: "أمر" } });
    fireEvent.click(screen.getByRole("button", { name: "إنشاء" }));

    expect(await screen.findByText("nodes[0].id is invalid")).toBeInTheDocument();
    expect(screen.getByText("تعذّر إنشاء الخطة")).toBeInTheDocument();
    expect((screen.getByLabelText("هدف الخطة") as HTMLTextAreaElement).value).toBe("هدف يبقى");
    expect((screen.getByLabelText("معرّف العقدة 1") as HTMLInputElement).value).toBe("n1");
    expect(screen.getByRole("button", { name: "إنشاء" })).toBeEnabled();
  });

  it("creates and runs a plan, and surfaces a real run failure after creation", async () => {
    const created: PlanDetail = {
      ...planQueued, id: "p-run", goal: "أنشئ وشغّل", nodes_total: 1,
      nodes: [{ node_id: "n1", title: "عقدة", prompt: "نفّذ", depends_on: [], verify: false, status: "pending", output: "", error: null, evidence_status: null }],
    };
    vi.mocked(api.createPlan).mockResolvedValue({ plan: created });
    vi.mocked(api.runPlan).mockResolvedValue({ plan: { ...planQueued, id: "p-run", goal: "أنشئ وشغّل", status: "running" } });
    vi.mocked(api.plan).mockResolvedValue({ plan: { ...created, status: "running" } });
    renderPanel();
    await screen.findByText("لا توجد خطط بعد");
    fireEvent.change(screen.getByLabelText("هدف الخطة"), { target: { value: "أنشئ وشغّل" } });
    fireEvent.change(screen.getByLabelText("معرّف العقدة 1"), { target: { value: "n1" } });
    fireEvent.change(screen.getByLabelText("عنوان العقدة 1"), { target: { value: "عقدة" } });
    fireEvent.change(screen.getByLabelText("أمر العقدة 1"), { target: { value: "نفّذ" } });
    fireEvent.click(screen.getByRole("button", { name: "إنشاء وتشغيل" }));
    await waitFor(() => expect(api.createPlan).toHaveBeenCalledTimes(1));
    expect(api.runPlan).toHaveBeenCalledWith("p-run");
    expect(notify).toHaveBeenCalledWith("أُنشئت الخطة وبدأ تشغيلها");
    expect(await screen.findByRole("button", { name: /أنشئ وشغّل/ })).toBeInTheDocument();

    vi.mocked(api.createPlan).mockResolvedValue({ plan: { ...created, id: "p-run-2", goal: "تشغيل فاشل" } });
    vi.mocked(api.runPlan).mockRejectedValueOnce(new Error("run denied by server"));
    fireEvent.change(screen.getByLabelText("هدف الخطة"), { target: { value: "تشغيل فاشل" } });
    fireEvent.change(screen.getByLabelText("معرّف العقدة 1"), { target: { value: "n1" } });
    fireEvent.change(screen.getByLabelText("عنوان العقدة 1"), { target: { value: "عقدة" } });
    fireEvent.change(screen.getByLabelText("أمر العقدة 1"), { target: { value: "نفّذ" } });
    fireEvent.click(screen.getByRole("button", { name: "إنشاء وتشغيل" }));
    expect(await screen.findByText("run denied by server")).toBeInTheDocument();
    expect(screen.getByText("تعذّر تشغيل الخطة")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("run denied by server", true);
    expect(screen.getByRole("button", { name: /تشغيل فاشل/ })).toBeInTheDocument();
  });
});

describe("PlansPanel actions and polling", () => {
  it("runs/stops with loading, surfaces failures and allows retrying", async () => {
    vi.mocked(api.plans).mockResolvedValue({ plans: [planQueued] });
    vi.mocked(api.plan).mockResolvedValue({ plan: detailQueued });
    vi.mocked(api.runPlan)
      .mockRejectedValueOnce(new Error("run failed temporarily"))
      .mockResolvedValueOnce({ plan: { ...planQueued, status: "running" } });
    vi.mocked(api.stopPlan)
      .mockRejectedValueOnce(new Error("stop failed temporarily"))
      .mockResolvedValueOnce({ plan: { ...planQueued, status: "stopped" } });
    renderPanel();

    await screen.findByRole("button", { name: /خطة في الانتظار/ });
    await waitFor(() => expect(detailCard()).toBeInTheDocument());
    expect(within(detailCard()).getByRole("button", { name: "تشغيل" })).toBeEnabled();
    expect(within(detailCard()).queryByRole("button", { name: "إيقاف" })).not.toBeInTheDocument();

    fireEvent.click(within(detailCard()).getByRole("button", { name: "تشغيل" }));
    expect(await within(detailCard()).findByText("run failed temporarily")).toBeInTheDocument();
    expect(within(detailCard()).getByText("تعذّر تنفيذ الإجراء")).toBeInTheDocument();
    expect(within(detailCard()).getByRole("button", { name: "تشغيل" })).toBeEnabled();
    expect(api.runPlan).toHaveBeenCalledTimes(1);

    fireEvent.click(within(detailCard()).getByRole("button", { name: "تشغيل" }));
    await waitFor(() => expect(api.runPlan).toHaveBeenCalledTimes(2));
    expect(notify).toHaveBeenCalledWith("بدأ تشغيل الخطة");
    await waitFor(() => expect(within(detailCard()).getByText("قيد التشغيل")).toBeInTheDocument());
    expect(within(detailCard()).getByRole("button", { name: "إيقاف" })).toBeEnabled();
    expect(within(detailCard()).queryByRole("button", { name: "تشغيل" })).not.toBeInTheDocument();

    fireEvent.click(within(detailCard()).getByRole("button", { name: "إيقاف" }));
    expect(await within(detailCard()).findByText("stop failed temporarily")).toBeInTheDocument();
    expect(within(detailCard()).getByRole("button", { name: "إيقاف" })).toBeEnabled();
    fireEvent.click(within(detailCard()).getByRole("button", { name: "إيقاف" }));
    await waitFor(() => expect(api.stopPlan).toHaveBeenCalledTimes(2));
    expect(notify).toHaveBeenCalledWith("أُوقفت الخطة");
    await waitFor(() => expect(within(detailCard()).getByText("متوقفة")).toBeInTheDocument());
    expect(within(detailCard()).getByRole("button", { name: "تشغيل" })).toBeEnabled();
  });

  it("polls every 2 seconds while running/queued and stops when the plan completes", async () => {
    vi.mocked(api.plans).mockResolvedValue({ plans: [planRunning] });
    vi.mocked(api.plan).mockResolvedValue({ plan: detailRunning });
    const setIntervalSpy = vi.spyOn(window, "setInterval");
    const clearIntervalSpy = vi.spyOn(window, "clearInterval");
    renderPanel();

    await screen.findByRole("button", { name: /تشغيل الاختبارات/ });
    await waitFor(() => expect(detailCard()).toBeInTheDocument());
    const pollCall = setIntervalSpy.mock.calls.find((call) => call[1] === 2000);
    expect(pollCall).toBeTruthy();
    const handler = pollCall?.[0] as unknown as () => void;
    const timerId = setIntervalSpy.mock.results.find((result, index) => setIntervalSpy.mock.calls[index]?.[1] === 2000)?.value;
    expect(clearIntervalSpy).not.toHaveBeenCalledWith(timerId);

    const completedDetail: PlanDetail = {
      ...detailRunning,
      status: "completed",
      nodes_done: 4,
      nodes_failed: 0,
      nodes: detailRunning.nodes.map((node) => ({ ...node, status: "done", error: null })),
    };
    vi.mocked(api.plans).mockResolvedValue({
      plans: [{ ...planRunning, status: "completed", nodes_done: 4, nodes_failed: 0 }],
    });
    vi.mocked(api.plan).mockResolvedValue({ plan: completedDetail });
    await act(async () => {
      handler();
      await Promise.resolve();
      await Promise.resolve();
    });

    await waitFor(() => expect(within(detailCard()).getByText("مكتملة")).toBeInTheDocument());
    await waitFor(() => expect(clearIntervalSpy).toHaveBeenCalledWith(timerId));
    expect(api.plans).toHaveBeenCalledTimes(2);
    expect(api.plan).toHaveBeenCalledTimes(2);
  });

  it("cleans up the polling interval on unmount and polls queued plans too", async () => {
    vi.mocked(api.plans).mockResolvedValue({ plans: [planQueued] });
    vi.mocked(api.plan).mockResolvedValue({ plan: detailQueued });
    const setIntervalSpy = vi.spyOn(window, "setInterval");
    const clearIntervalSpy = vi.spyOn(window, "clearInterval");
    const view = renderPanel();

    await screen.findByRole("button", { name: /خطة في الانتظار/ });
    await waitFor(() => expect(detailCard()).toBeInTheDocument());
    const pollCall = setIntervalSpy.mock.calls.find((call) => call[1] === 2000);
    expect(pollCall).toBeTruthy();
    const timerId = setIntervalSpy.mock.results.find((result, index) => setIntervalSpy.mock.calls[index]?.[1] === 2000)?.value;
    view.unmount();
    expect(clearIntervalSpy).toHaveBeenCalledWith(timerId);
  });
});
