import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import PlansPanel from "../panels/PlansPanel";
import { api } from "../api";
import type { GoalDetail, GoalSummary } from "../types";

vi.mock("../api", () => ({
  api: {
    plans: vi.fn(),
    plan: vi.fn(),
    createPlan: vi.fn(),
    runPlan: vi.fn(),
    stopPlan: vi.fn(),
    goals: vi.fn(),
    goal: vi.fn(),
    createGoal: vi.fn(),
    startGoal: vi.fn(),
    pauseGoal: vi.fn(),
    resumeGoal: vi.fn(),
    stopGoal: vi.fn(),
  },
}));

const notify = vi.fn();

const goalRunning: GoalSummary = {
  id: 1,
  goal: "إنجاز التقرير النهائي",
  done_criteria: "نجاح الاختبارات وحفظ التقرير",
  status: "running",
  max_rounds: 3,
  current_round: 1,
  used_seconds: 45,
  used_tokens: 1200,
  max_seconds: 300,
  max_tokens: 50000,
  created_at: 1700000000,
  updated_at: 1700000100,
  error: "",
};

const goalCompleted: GoalSummary = {
  id: 2,
  goal: "أرشفة الملفات القديمة",
  done_criteria: "نقل كل الملفات وفحص الفهرس",
  status: "completed",
  max_rounds: 5,
  current_round: 2,
  used_seconds: 90,
  used_tokens: 3000,
  max_seconds: 600,
  max_tokens: 50000,
  created_at: 1700000010,
  updated_at: 1700000200,
  error: "",
};

const goalUnverified: GoalSummary = {
  id: 3,
  goal: "هدف غير متحقق",
  done_criteria: "تقديم دليل تحقق",
  status: "completed_unverified",
  max_rounds: 2,
  current_round: 2,
  used_seconds: 120,
  used_tokens: 4000,
  max_seconds: 300,
  max_tokens: 50000,
  created_at: 1700000020,
  updated_at: 1700000300,
  error: "max_rounds reached (2) without verified evidence",
};

const goalPaused: GoalSummary = {
  id: 4,
  goal: "مراجعة الأداء",
  done_criteria: "تقرير أداء مكتمل",
  status: "paused",
  max_rounds: 4,
  current_round: 1,
  used_seconds: 20,
  used_tokens: 500,
  max_seconds: 300,
  max_tokens: 50000,
  created_at: 1700000030,
  updated_at: 1700000400,
  error: "",
};

const goalQueued: GoalSummary = {
  id: 5,
  goal: "هدف في الانتظار",
  done_criteria: "إنجاز واضح",
  status: "queued",
  max_rounds: 3,
  current_round: 0,
  used_seconds: 0,
  used_tokens: 0,
  max_seconds: 300,
  max_tokens: 50000,
  created_at: 1700000040,
  updated_at: 1700000400,
  error: "",
};

const goalFailed: GoalSummary = {
  id: 6,
  goal: "هدف فاشل",
  done_criteria: "معيار",
  status: "failed",
  max_rounds: 2,
  current_round: 1,
  used_seconds: 10,
  used_tokens: 200,
  max_seconds: 300,
  max_tokens: 50000,
  created_at: 1700000050,
  updated_at: 1700000500,
  error: "runner crashed",
};

const detailRunning: GoalDetail = {
  ...goalRunning,
  approach_history: ["direct"],
  rounds: [
    {
      round_no: 1,
      approach: "direct",
      prompt: "برومبت الجولة الأولى",
      output: "محاولة أولى لم تنجح",
      evidence_status: "reported_done",
      ok: false,
      failure_signature: "evidence:reported_done",
      tokens: 1200,
      seconds: 45,
      started_at: 1700000010,
      finished_at: 1700000050,
    },
  ],
};

const detailCompleted: GoalDetail = {
  ...goalCompleted,
  approach_history: ["direct", "verify-first"],
  rounds: [
    {
      round_no: 1,
      approach: "direct",
      prompt: "برومبت الجولة الأولى",
      output: "فشل الاختبار الأول",
      evidence_status: "answered",
      ok: false,
      failure_signature: "error: test failed",
      tokens: 800,
      seconds: 20,
      started_at: 1700000010,
      finished_at: 1700000030,
    },
    {
      round_no: 2,
      approach: "verify-first",
      prompt: "برومبت الجولة الثانية",
      output: "نجحت الاختبارات وحُفظ التقرير",
      evidence_status: "verified",
      ok: true,
      failure_signature: "",
      tokens: 1500,
      seconds: 30,
      started_at: 1700000040,
      finished_at: 1700000070,
    },
  ],
};

const detailUnverified: GoalDetail = {
  ...goalUnverified,
  approach_history: ["direct", "stepwise"],
  rounds: [
    {
      round_no: 1,
      approach: "direct",
      prompt: "برومبت",
      output: "نتيجة أولى",
      evidence_status: "answered",
      ok: false,
      failure_signature: "evidence:answered",
      tokens: 2000,
      seconds: 60,
    },
    {
      round_no: 2,
      approach: "stepwise",
      prompt: "برومبت",
      output: "نتيجة ثانية",
      evidence_status: "",
      ok: false,
      failure_signature: "evidence:missing",
      tokens: 2000,
      seconds: 60,
    },
  ],
};

const detailPaused: GoalDetail = {
  ...goalPaused,
  approach_history: [],
  rounds: [],
};

const detailQueued: GoalDetail = {
  ...goalQueued,
  approach_history: [],
  rounds: [],
};

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

function renderPanel() {
  return render(
    <I18nProvider initialLang="ar">
      <PlansPanel notify={notify} />
    </I18nProvider>,
  );
}

function openGoals() {
  fireEvent.click(screen.getByRole("tab", { name: "الأهداف الدائمة" }));
}

function goalsPanel(): HTMLElement {
  return screen.getByRole("tabpanel", { name: "الأهداف الدائمة" });
}

function goalListCard(goalText: string): HTMLElement {
  const cards = Array.from(goalsPanel().querySelectorAll<HTMLElement>(".goal-list-card"));
  const card = cards.find((item) => item.textContent?.includes(goalText));
  if (!card) throw new Error(`goal card not found: ${goalText}`);
  return card;
}

function detailCard(): HTMLElement {
  const card = goalsPanel().querySelector<HTMLElement>(".goal-detail-card");
  if (!card) throw new Error("goal detail card not found");
  return card;
}

function roundCard(roundNo: number): HTMLElement {
  const card = detailCard().querySelector<HTMLElement>(`.goal-round-card[aria-label="الجولة ${roundNo}"]`);
  if (!card) throw new Error(`round card not found: ${roundNo}`);
  return card;
}

function intervalIds(spy: { mock: { calls: unknown[][]; results: Array<{ value?: unknown }> } }): unknown[] {
  return spy.mock.calls
    .map((call, index) => (call[1] === 2000 ? spy.mock.results[index]?.value : null))
    .filter((value) => value !== null && value !== undefined);
}

async function fillGoalForm(goal: string, criteria: string, opts?: { rounds?: string; seconds?: string; tokens?: string }) {
  const panel = goalsPanel();
  fireEvent.change(within(panel).getByLabelText("الهدف"), { target: { value: goal } });
  fireEvent.change(within(panel).getByLabelText("معيار الإنجاز"), { target: { value: criteria } });
  if (opts?.rounds !== undefined) {
    fireEvent.change(within(panel).getByLabelText("أقصى عدد جولات"), { target: { value: opts.rounds } });
  }
  if (opts?.seconds !== undefined) {
    fireEvent.change(within(panel).getByLabelText("أقصى وقت (ثانية)"), { target: { value: opts.seconds } });
  }
  if (opts?.tokens !== undefined) {
    fireEvent.change(within(panel).getByLabelText("أقصى توكنات"), { target: { value: opts.tokens } });
  }
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.plans).mockReset();
  vi.mocked(api.plan).mockReset();
  vi.mocked(api.createPlan).mockReset();
  vi.mocked(api.runPlan).mockReset();
  vi.mocked(api.stopPlan).mockReset();
  vi.mocked(api.goals).mockReset();
  vi.mocked(api.goal).mockReset();
  vi.mocked(api.createGoal).mockReset();
  vi.mocked(api.startGoal).mockReset();
  vi.mocked(api.pauseGoal).mockReset();
  vi.mocked(api.resumeGoal).mockReset();
  vi.mocked(api.stopGoal).mockReset();
  notify.mockReset();
  vi.mocked(api.plans).mockResolvedValue({ plans: [] });
  vi.mocked(api.goals).mockResolvedValue({ goals: [] });
  vi.mocked(api.goal).mockResolvedValue({ goal: detailQueued });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("PlansPanel persistent goals tab", () => {
  it("adds accessible Plans/Persistent goals tabs, supports keyboard switching and keeps the DAG plans panel intact", async () => {
    renderPanel();
    await screen.findByText("لا توجد خطط بعد");
    expect(screen.getByRole("tablist", { name: "أقسام الخطط" })).toBeInTheDocument();
    const plansTab = screen.getByRole("tab", { name: "الخطط" });
    const goalsTab = screen.getByRole("tab", { name: "الأهداف الدائمة" });
    expect(plansTab).toHaveAttribute("aria-selected", "true");
    expect(goalsTab).toHaveAttribute("aria-selected", "false");
    const plansPanelEl = document.getElementById(plansTab.getAttribute("aria-controls") || "");
    const goalsPanelEl = document.getElementById(goalsTab.getAttribute("aria-controls") || "");
    expect(plansPanelEl).toHaveAttribute("role", "tabpanel");
    expect(goalsPanelEl).toHaveAttribute("role", "tabpanel");
    expect(plansPanelEl).not.toHaveAttribute("hidden");
    expect(goalsPanelEl).toHaveAttribute("hidden");
    expect(api.goals).not.toHaveBeenCalled();

    plansTab.focus();
    fireEvent.keyDown(plansTab, { key: "ArrowLeft" });
    expect(goalsTab).toHaveAttribute("aria-selected", "true");
    expect(plansTab).toHaveAttribute("aria-selected", "false");
    expect(document.activeElement).toBe(goalsTab);
    expect(api.goals).toHaveBeenCalledTimes(1);
    expect(await within(goalsPanel()).findByText("لا توجد أهداف دائمة بعد")).toBeInTheDocument();
    expect(screen.getByRole("tabpanel", { name: "الأهداف الدائمة" })).toBeVisible();
    expect(plansPanelEl).toHaveAttribute("hidden");

    // Existing plans content is still present, hidden, and its form remains functional when switching back.
    fireEvent.click(plansTab);
    expect(plansTab).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tabpanel", { name: "الخطط" })).toBeVisible();
    expect(screen.getByLabelText("هدف الخطة")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "إنشاء وتشغيل" })).toBeInTheDocument();
  });

  it("shows loading, empty and real error states with retry for goals", async () => {
    const pending = deferred<{ goals: GoalSummary[] }>();
    vi.mocked(api.goals).mockReturnValueOnce(pending.promise);
    renderPanel();
    openGoals();
    await waitFor(() => expect(goalsPanel().querySelectorAll(".skeleton-card").length).toBeGreaterThan(0));
    pending.resolve({ goals: [] });
    expect(await within(goalsPanel()).findByText("لا توجد أهداف دائمة بعد")).toBeInTheDocument();
    expect(within(goalsPanel()).getByText("أنشئ هدفاً من النموذج أعلاه لبدء جولات العمل عليه.")).toBeInTheDocument();
    expect(within(goalsPanel()).getByText("اختر هدفاً لعرض تفاصيله.")).toBeInTheDocument();
  });

  it("shows a goals list error with retry and keeps it isolated from the plans list", async () => {
    vi.mocked(api.goals).mockRejectedValueOnce(new Error("goals endpoint unavailable"));
    renderPanel();
    openGoals();
    expect(await within(goalsPanel()).findByText("goals endpoint unavailable")).toBeInTheDocument();
    expect(within(goalsPanel()).getByRole("alert")).toBeInTheDocument();

    vi.mocked(api.goals).mockResolvedValueOnce({ goals: [goalRunning] });
    vi.mocked(api.goal).mockResolvedValueOnce({ goal: detailRunning });
    fireEvent.click(within(goalsPanel()).getByRole("button", { name: "إعادة المحاولة" }));
    expect(await within(goalsPanel()).findByText("إنجاز التقرير النهائي")).toBeInTheDocument();
    expect(within(goalsPanel()).queryByText("goals endpoint unavailable")).not.toBeInTheDocument();
  });

  it("renders list statuses with icons+text, round/budget counters, search and status filters", async () => {
    vi.mocked(api.goals).mockResolvedValue({
      goals: [goalRunning, goalCompleted, goalUnverified, goalPaused, goalFailed, goalQueued],
    });
    vi.mocked(api.goal).mockImplementation(async (id: string | number) => {
      const key = String(id);
      const map: Record<string, GoalDetail> = {
        "1": detailRunning,
        "2": detailCompleted,
        "3": detailUnverified,
        "4": detailPaused,
        "5": detailQueued,
      };
      return { goal: map[key] || detailQueued };
    });
    renderPanel();
    openGoals();
    await within(goalsPanel()).findByText("هدف فاشل");

    const runningCard = goalListCard("إنجاز التقرير النهائي");
    expect(within(runningCard).getByText("قيد التشغيل")).toBeInTheDocument();
    expect(within(runningCard).getByText("قيد التشغيل").closest(".badge")?.querySelector("svg")).not.toBeNull();
    expect(runningCard).toHaveTextContent("1/3");
    expect(runningCard).toHaveTextContent("45/300s");
    expect(runningCard).toHaveTextContent("1200/50000");

    const completedCard = goalListCard("أرشفة الملفات القديمة");
    expect(within(completedCard).getByText("مكتمل")).toBeInTheDocument();
    expect(within(completedCard).getByText("مكتمل").closest(".badge")).toHaveClass("badge-ok");

    const unverifiedCard = goalListCard("هدف غير متحقق");
    const unverifiedBadge = within(unverifiedCard).getByText("مكتمل غير مُتحقق");
    expect(unverifiedBadge.closest(".badge")).toHaveClass("badge-warn");
    expect(unverifiedBadge.closest(".badge")).toHaveClass("goal-status-unverified");
    expect(unverifiedBadge.closest(".badge")).not.toHaveClass("badge-ok");
    expect(unverifiedBadge.closest(".badge")?.querySelector("svg")).not.toBeNull();

    expect(within(goalListCard("مراجعة الأداء")).getByText("متوقف مؤقتاً")).toBeInTheDocument();
    expect(within(goalListCard("هدف فاشل")).getByText("فشل")).toBeInTheDocument();
    expect(within(goalListCard("هدف في الانتظار")).getByText("في الانتظار")).toBeInTheDocument();
    expect(within(goalListCard("هدف فاشل")).getByText("runner crashed")).toBeInTheDocument();

    // Search for unverified goal and verify its detail is clearly not shown as confirmed success.
    const panel = goalsPanel();
    fireEvent.change(within(panel).getByLabelText("ابحث في الأهداف…"), { target: { value: "غير متحقق" } });
    expect(panel.querySelectorAll(".goal-list-card")).toHaveLength(1);
    expect(goalListCard("هدف غير متحقق")).toBeInTheDocument();
    fireEvent.click(goalListCard("هدف غير متحقق"));
    await waitFor(() => expect(detailCard()).toBeInTheDocument());
    expect(within(detailCard()).getByText("مكتمل غير مُتحقق").closest(".badge")).toHaveClass("badge-warn");
    const notice = within(detailCard()).getByRole("note");
    expect(notice).toHaveTextContent("أُعلن اكتمال الهدف دون دليل تحقق؛ لا يُعد هذا نجاحاً مؤكداً.");
    expect(within(detailCard()).getByText("max_rounds reached (2) without verified evidence")).toBeInTheDocument();
    expect(within(detailCard()).queryByText("مكتمل")).not.toBeInTheDocument();

    // Clear search, filter by paused, then exercise the no-match + clear filters path.
    fireEvent.change(within(panel).getByLabelText("ابحث في الأهداف…"), { target: { value: "" } });
    fireEvent.change(within(panel).getByLabelText("تصفية بالحالة"), { target: { value: "paused" } });
    expect(panel.querySelectorAll(".goal-list-card")).toHaveLength(1);
    expect(goalListCard("مراجعة الأداء")).toBeInTheDocument();

    fireEvent.change(within(panel).getByLabelText("ابحث في الأهداف…"), { target: { value: "لا يوجد تطابق" } });
    expect(within(panel).getByText("لا توجد أهداف مطابقة")).toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: "مسح التصفية" }));
    expect(panel.querySelectorAll(".goal-list-card")).toHaveLength(6);
  });

  it("shows goal details with done criteria, meters, rounds, evidence/failure signatures, collapsible output and approach history", async () => {
    vi.mocked(api.goals).mockResolvedValue({ goals: [goalCompleted] });
    vi.mocked(api.goal).mockResolvedValue({ goal: detailCompleted });
    renderPanel();
    openGoals();
    await within(goalsPanel()).findByText("أرشفة الملفات القديمة");
    await waitFor(() => expect(detailCard()).toBeInTheDocument());
    const detail = detailCard();

    expect(within(detail).getByRole("heading", { level: 2, name: "أرشفة الملفات القديمة" })).toBeInTheDocument();
    expect(within(detail).getByText("معيار الإنجاز")).toBeInTheDocument();
    expect(within(detail).getByText("نقل كل الملفات وفحص الفهرس")).toBeInTheDocument();
    expect(within(detail).getByText("مكتمل").closest(".badge")).toHaveClass("badge-ok");

    expect(within(detail).getByRole("img", { name: "تقدم الجولات: 2/5" })).toBeInTheDocument();
    expect(within(detail).getByRole("img", { name: "استهلاك الوقت: 90/600s" })).toBeInTheDocument();
    expect(within(detail).getByRole("img", { name: "استهلاك التوكنات: 3000/50000" })).toBeInTheDocument();
    expect(within(detail).getByText("2/5")).toBeInTheDocument();
    expect(within(detail).getByText("90/600s")).toBeInTheDocument();
    expect(within(detail).getByText("3000/50000")).toBeInTheDocument();

    expect(detail.querySelectorAll(".goal-round-card")).toHaveLength(2);
    const first = roundCard(1);
    expect(within(first).getByText("الجولة 1")).toBeInTheDocument();
    expect(within(first).getByText("فشلت الجولة")).toBeInTheDocument();
    expect(within(first).getByText("إجابة")).toBeInTheDocument();
    expect(within(first).getByText("direct")).toBeInTheDocument();
    expect(within(first).getByText("error: test failed")).toBeInTheDocument();
    expect(within(first).getByText("800")).toBeInTheDocument();
    expect(within(first).getByText("20")).toBeInTheDocument();
    const outputButton = within(first).getByRole("button", { name: "عرض المخرجات" });
    expect(outputButton).toHaveAttribute("aria-expanded", "false");
    expect(within(first).queryByText("فشل الاختبار الأول")).not.toBeInTheDocument();
    fireEvent.click(outputButton);
    expect(outputButton).toHaveAttribute("aria-expanded", "true");
    expect(within(first).getByText("فشل الاختبار الأول")).toBeInTheDocument();
    fireEvent.click(within(first).getByRole("button", { name: "إخفاء المخرجات" }));
    expect(within(first).queryByText("فشل الاختبار الأول")).not.toBeInTheDocument();

    const second = roundCard(2);
    expect(within(second).getByText("نجحت الجولة")).toBeInTheDocument();
    expect(within(second).getByText("مُتحقق")).toBeInTheDocument();
    expect(within(second).getByText("verify-first")).toBeInTheDocument();
    expect(within(second).queryByText("error: test failed")).not.toBeInTheDocument();
    fireEvent.click(within(second).getByRole("button", { name: "عرض المخرجات" }));
    expect(within(second).getByText("نجحت الاختبارات وحُفظ التقرير")).toBeInTheDocument();

    expect(within(detail).getByRole("heading", { level: 3, name: /سجل تغيّر الأسلوب/ })).toBeInTheDocument();
    const historyItems = detail.querySelectorAll(".goal-approach-item");
    expect(historyItems).toHaveLength(2);
    expect(historyItems[0]).toHaveTextContent("direct");
    expect(historyItems[1]).toHaveTextContent("verify-first");
  });

  it("validates goal creation locally, keeps inputs on real server errors and sends the exact payload", async () => {
    vi.mocked(api.goals).mockResolvedValue({ goals: [] });
    renderPanel();
    openGoals();
    await within(goalsPanel()).findByText("لا توجد أهداف دائمة بعد");
    const panel = goalsPanel();
    expect((within(panel).getByLabelText("أقصى وقت (ثانية)") as HTMLInputElement).value).toBe("300");

    fireEvent.click(within(panel).getByRole("button", { name: "إنشاء" }));
    expect(within(panel).getByText("الهدف مطلوب.")).toBeInTheDocument();
    expect(within(panel).getByText("معيار الإنجاز مطلوب.")).toBeInTheDocument();
    expect(api.createGoal).not.toHaveBeenCalled();

    await fillGoalForm("هدف تجريبي", "معيار الإنجاز", { rounds: "11", seconds: "29", tokens: "999999" });
    fireEvent.click(within(panel).getByRole("button", { name: "إنشاء" }));
    expect(within(panel).getByText("أقصى عدد جولات يجب أن يكون رقماً صحيحاً بين 1 و10.")).toBeInTheDocument();
    expect(within(panel).getByText("أقصى وقت يجب أن يكون رقماً بين 30 و3600 ثانية.")).toBeInTheDocument();
    expect(within(panel).getByText("أقصى توكنات يجب أن يكون رقماً صحيحاً بين 1000 و500000.")).toBeInTheDocument();
    expect(api.createGoal).not.toHaveBeenCalled();

    vi.mocked(api.createGoal).mockRejectedValueOnce(new Error("policy rejected goal"));
    await fillGoalForm("هدف جديد", "معيار جديد", { rounds: "4", seconds: "300", tokens: "50000" });
    fireEvent.click(within(panel).getByRole("button", { name: "إنشاء" }));
    expect(await within(panel).findByText("policy rejected goal")).toBeInTheDocument();
    expect(within(panel).getByText("تعذّر إنشاء الهدف")).toBeInTheDocument();
    expect((within(panel).getByLabelText("الهدف") as HTMLTextAreaElement).value).toBe("هدف جديد");
    expect((within(panel).getByLabelText("معيار الإنجاز") as HTMLTextAreaElement).value).toBe("معيار جديد");

    const created: GoalDetail = {
      ...goalQueued, id: 10, goal: "هدف جديد", done_criteria: "معيار جديد",
      max_rounds: 4, max_seconds: 300, max_tokens: 50000, rounds: [], approach_history: [],
    };
    vi.mocked(api.createGoal).mockResolvedValueOnce({ goal: created });
    vi.mocked(api.goal).mockResolvedValueOnce({ goal: created });
    fireEvent.click(within(panel).getByRole("button", { name: "إنشاء" }));
    await waitFor(() => expect(api.createGoal).toHaveBeenCalledTimes(2));
    expect(vi.mocked(api.createGoal).mock.calls[1][0]).toEqual({
      goal: "هدف جديد",
      done_criteria: "معيار جديد",
      max_rounds: 4,
      max_seconds: 300,
      max_tokens: 50000,
    });
    await waitFor(() => expect(goalListCard("هدف جديد")).toBeInTheDocument());
    expect(notify).toHaveBeenCalledWith("أُنشئ الهدف الدائم.");
    expect((within(panel).getByLabelText("الهدف") as HTMLTextAreaElement).value).toBe("");
  });

  it("prevents duplicate goal creation while saving", async () => {
    const pending = deferred<{ goal: GoalDetail }>();
    vi.mocked(api.createGoal).mockReturnValueOnce(pending.promise);
    vi.mocked(api.goal).mockResolvedValue({ goal: detailQueued });
    renderPanel();
    openGoals();
    await within(goalsPanel()).findByText("لا توجد أهداف دائمة بعد");
    const panel = goalsPanel();
    await fillGoalForm("هدف مكرر", "معيار");
    const form = panel.querySelector(".goal-create-card form") as HTMLFormElement;
    fireEvent.submit(form);
    fireEvent.submit(form);
    await waitFor(() => expect(api.createGoal).toHaveBeenCalledTimes(1));
    expect(within(panel).getByRole("button", { name: /جارٍ إنشاء الهدف/ })).toBeDisabled();
    pending.resolve({ goal: { ...goalQueued, id: 15, goal: "هدف مكرر", done_criteria: "معيار", rounds: [] } });
    await waitFor(() => expect(within(panel).getByRole("button", { name: "إنشاء" })).toBeEnabled());
  });

  it("creates and starts a goal, and surfaces a real start failure after creation", async () => {
    vi.mocked(api.goals).mockResolvedValue({ goals: [] });
    const created = { ...goalQueued, id: 11, goal: "أنشئ وابدأ", done_criteria: "بدء فوري", max_rounds: 3, max_seconds: 300, max_tokens: 50000, rounds: [] };
    vi.mocked(api.createGoal).mockResolvedValueOnce({ goal: created });
    vi.mocked(api.startGoal).mockResolvedValueOnce({ goal: { ...created, status: "running" } });
    vi.mocked(api.goal).mockResolvedValue({ goal: { ...detailQueued, id: 11, goal: "أنشئ وابدأ", done_criteria: "بدء فوري", status: "running" } });
    renderPanel();
    openGoals();
    await within(goalsPanel()).findByText("لا توجد أهداف دائمة بعد");
    const panel = goalsPanel();
    await fillGoalForm("أنشئ وابدأ", "بدء فوري");
    fireEvent.click(within(panel).getByRole("button", { name: "إنشاء وبدء" }));
    await waitFor(() => expect(api.startGoal).toHaveBeenCalledWith(11));
    expect(api.createGoal).toHaveBeenCalledWith({
      goal: "أنشئ وابدأ", done_criteria: "بدء فوري", max_rounds: 3, max_seconds: 300, max_tokens: 50000,
    });
    expect(notify).toHaveBeenCalledWith("أُنشئ الهدف وبدأ تشغيله.");
    await waitFor(() => expect(within(detailCard()).getByText("قيد التشغيل")).toBeInTheDocument());

    vi.mocked(api.createGoal).mockResolvedValueOnce({ goal: { ...goalQueued, id: 12, goal: "بدء فاشل", done_criteria: "معيار", rounds: [] } });
    vi.mocked(api.startGoal).mockRejectedValueOnce(new Error("start rejected by server"));
    await fillGoalForm("بدء فاشل", "معيار");
    fireEvent.click(within(panel).getByRole("button", { name: "إنشاء وبدء" }));
    expect(await within(panel).findByText("start rejected by server")).toBeInTheDocument();
    expect(within(panel).getByText("تعذّر بدء الهدف")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("start rejected by server", true);
    expect(goalListCard("بدء فاشل")).toBeInTheDocument();
  });

  it("starts, pauses, resumes and stops according to status with loading, errors and real updates", async () => {
    vi.mocked(api.goals).mockResolvedValue({ goals: [goalQueued] });
    vi.mocked(api.goal).mockResolvedValue({ goal: detailQueued });
    vi.mocked(api.startGoal).mockResolvedValueOnce({ goal: { ...goalQueued, status: "running" } });
    renderPanel();
    openGoals();
    await within(goalsPanel()).findByText("هدف في الانتظار");
    await waitFor(() => expect(detailCard()).toBeInTheDocument());

    expect(within(detailCard()).getByRole("button", { name: "بدء" })).toBeEnabled();
    expect(within(detailCard()).getByRole("button", { name: "إيقاف نهائي" })).toBeEnabled();
    expect(within(detailCard()).queryByRole("button", { name: "إيقاف مؤقت" })).not.toBeInTheDocument();
    fireEvent.click(within(detailCard()).getByRole("button", { name: "بدء" }));
    await waitFor(() => expect(api.startGoal).toHaveBeenCalledWith(5));
    await waitFor(() => expect(within(detailCard()).getByText("قيد التشغيل")).toBeInTheDocument());
    expect(within(detailCard()).getByRole("button", { name: "إيقاف مؤقت" })).toBeEnabled();
    expect(within(detailCard()).queryByRole("button", { name: "بدء" })).not.toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("بدأ تشغيل الهدف.");

    const pausePending = deferred<{ goal: GoalDetail }>();
    vi.mocked(api.pauseGoal).mockReturnValueOnce(pausePending.promise);
    fireEvent.click(within(detailCard()).getByRole("button", { name: "إيقاف مؤقت" }));
    expect(within(detailCard()).getByText("جارٍ الإيقاف المؤقت…")).toBeInTheDocument();
    const pauseButton = within(detailCard()).getByRole("button", { name: "إيقاف مؤقت" });
    expect(pauseButton).toBeDisabled();
    expect(pauseButton).toHaveAttribute("aria-busy", "true");
    fireEvent.click(pauseButton);
    await act(async () => {
      await Promise.resolve();
    });
    expect(api.pauseGoal).toHaveBeenCalledTimes(1);
    pausePending.resolve({ goal: { ...detailQueued, id: 5, status: "paused" } });
    await waitFor(() => expect(within(detailCard()).getByText("متوقف مؤقتاً")).toBeInTheDocument());
    expect(within(detailCard()).getByRole("button", { name: "استئناف" })).toBeEnabled();
    expect(within(detailCard()).queryByRole("button", { name: "إيقاف مؤقت" })).not.toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("أُوقف الهدف مؤقتاً.");

    vi.mocked(api.resumeGoal).mockResolvedValueOnce({ goal: { ...detailQueued, id: 5, status: "running" } });
    fireEvent.click(within(detailCard()).getByRole("button", { name: "استئناف" }));
    await waitFor(() => expect(api.resumeGoal).toHaveBeenCalledWith(5));
    await waitFor(() => expect(within(detailCard()).getByText("قيد التشغيل")).toBeInTheDocument());
    expect(within(detailCard()).getByRole("button", { name: "إيقاف مؤقت" })).toBeEnabled();
    expect(notify).toHaveBeenCalledWith("استُؤنف تشغيل الهدف.");

    vi.mocked(api.stopGoal).mockRejectedValueOnce(new Error("stop failed temporarily"));
    fireEvent.click(within(detailCard()).getByRole("button", { name: "إيقاف نهائي" }));
    expect(await within(detailCard()).findByText("stop failed temporarily")).toBeInTheDocument();
    expect(within(detailCard()).getByText("تعذّر تنفيذ الإجراء")).toBeInTheDocument();
    expect(within(detailCard()).getByRole("button", { name: "إيقاف نهائي" })).toBeEnabled();

    vi.mocked(api.stopGoal).mockResolvedValueOnce({ goal: { ...detailQueued, id: 5, status: "stopped" } });
    fireEvent.click(within(detailCard()).getByRole("button", { name: "إيقاف نهائي" }));
    await waitFor(() => expect(api.stopGoal).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(within(detailCard()).getByText("متوقف نهائياً")).toBeInTheDocument());
    expect(within(detailCard()).queryByRole("button", { name: "إيقاف نهائي" })).not.toBeInTheDocument();
    expect(within(detailCard()).queryByRole("button", { name: "بدء" })).not.toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("أُوقف الهدف نهائياً.");
  });

  it("polls every 2 seconds while running, updates details without scrolling and stops after completion", async () => {
    let goalsResponse: GoalSummary[] = [goalRunning];
    let detailResponse: GoalDetail = detailRunning;
    vi.mocked(api.goals).mockImplementation(async () => ({ goals: goalsResponse }));
    vi.mocked(api.goal).mockImplementation(async () => ({ goal: detailResponse }));
    const setIntervalSpy = vi.spyOn(window, "setInterval");
    const clearIntervalSpy = vi.spyOn(window, "clearInterval");
    const scrollToSpy = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const scrollIntoViewSpy = vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(() => {});
    renderPanel();
    openGoals();
    await within(goalsPanel()).findByText("إنجاز التقرير النهائي");
    await waitFor(() => expect(detailCard()).toBeInTheDocument());

    const ids = intervalIds(setIntervalSpy);
    expect(ids).toHaveLength(1);
    const timerId = ids[0];
    const pollCall = setIntervalSpy.mock.calls.find((call) => call[1] === 2000);
    expect(pollCall).toBeTruthy();
    const handler = pollCall?.[0] as unknown as () => void;
    expect(clearIntervalSpy).not.toHaveBeenCalledWith(timerId);

    goalsResponse = [{ ...goalRunning, status: "completed", current_round: 3, used_seconds: 120, used_tokens: 5000, error: "" }];
    detailResponse = {
      ...detailRunning,
      status: "completed",
      current_round: 3,
      used_seconds: 120,
      used_tokens: 5000,
      error: "",
      rounds: [
        ...(detailRunning.rounds || []),
        {
          round_no: 2, approach: "verify-first", prompt: "برومبت", output: "نتيجة محققة",
          evidence_status: "verified", ok: true, failure_signature: "", tokens: 3800, seconds: 75,
        },
      ],
      approach_history: ["direct", "verify-first"],
    };
    await act(async () => {
      handler();
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });
    await waitFor(() => expect(within(detailCard()).getByText("مكتمل")).toBeInTheDocument());
    expect(within(detailCard()).getByText("3/3")).toBeInTheDocument();
    expect(within(detailCard()).getByText("120/300s")).toBeInTheDocument();
    expect(within(detailCard()).getByText("5000/50000")).toBeInTheDocument();
    expect(detailCard().querySelectorAll(".goal-round-card")).toHaveLength(2);
    await waitFor(() => expect(clearIntervalSpy).toHaveBeenCalledWith(timerId));
    expect(api.goals).toHaveBeenCalledTimes(2);
    expect(api.goal).toHaveBeenCalledTimes(2);
    expect(scrollToSpy).not.toHaveBeenCalled();
    expect(scrollIntoViewSpy).not.toHaveBeenCalled();
  });

  it("polls paused goals and cleans up timers on tab change and unmount", async () => {
    vi.mocked(api.goals).mockResolvedValue({ goals: [goalPaused] });
    vi.mocked(api.goal).mockResolvedValue({ goal: detailPaused });
    const setIntervalSpy = vi.spyOn(window, "setInterval");
    const clearIntervalSpy = vi.spyOn(window, "clearInterval");
    const view = renderPanel();
    openGoals();
    await waitFor(() => expect(goalListCard("مراجعة الأداء")).toBeInTheDocument());
    await waitFor(() => expect(detailCard()).toBeInTheDocument());
    expect(intervalIds(setIntervalSpy)).toHaveLength(1);
    const firstTimer = intervalIds(setIntervalSpy)[0];

    fireEvent.click(screen.getByRole("tab", { name: "الخطط" }));
    expect(clearIntervalSpy).toHaveBeenCalledWith(firstTimer);
    const goalsPanelEl = document.getElementById(
      screen.getByRole("tab", { name: "الأهداف الدائمة" }).getAttribute("aria-controls") || "",
    );
    expect(goalsPanelEl).toHaveAttribute("hidden");

    fireEvent.click(screen.getByRole("tab", { name: "الأهداف الدائمة" }));
    await waitFor(() => expect(goalListCard("مراجعة الأداء")).toBeInTheDocument());
    await waitFor(() => expect(intervalIds(setIntervalSpy)).toHaveLength(2));
    const secondTimer = intervalIds(setIntervalSpy)[1];
    view.unmount();
    expect(clearIntervalSpy).toHaveBeenCalledWith(secondTimer);
  });
});
