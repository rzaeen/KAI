import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import InsightsPanel from "../panels/InsightsPanel";
import { api } from "../api";
import type { InsightsResponse } from "../types";

vi.mock("../api", () => ({
  api: {
    insights: vi.fn(),
  },
}));

const baseResponse: InsightsResponse = {
  days: 7,
  totals: {
    runs: 10, tokens: 2000, prompt_tokens: 1200, completion_tokens: 800,
    known_cost_usd: 0.01234, unknown_cost_runs: 2,
  },
  by_day: [
    { date: "2026-12-20", runs: 4, tokens: 800, cost_usd: 0.005 },
    { date: "2026-12-21", runs: 6, tokens: 1200, cost_usd: 0.00734 },
  ],
  by_model: [
    { model: "openai:gpt-x", runs: 6, tokens: 1200, cost_usd: 0.01 },
    { model: "ollama:local", runs: 4, tokens: 800, cost_usd: null },
  ],
  by_tool: [
    { tool: "terminal", calls: 3 },
  ],
};

function renderPanel(initialLang: "ar" | "en" = "ar") {
  return render(
    <I18nProvider initialLang={initialLang}>
      <InsightsPanel />
    </I18nProvider>,
  );
}

function statText(label: string): string {
  const article = Array.from(document.querySelectorAll(".insights-stat"))
    .find((node) => node.querySelector(".insights-stat-label")?.textContent === label);
  return article?.textContent || "";
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(api.insights).mockReset();
});

afterEach(() => {
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
  vi.restoreAllMocks();
});

describe("InsightsPanel", () => {
  it("loads 7 days by default and renders totals, estimated cost notes, unknown runs, chart and model/tool tables", async () => {
    let resolveInsights!: (value: InsightsResponse) => void;
    vi.mocked(api.insights).mockReturnValue(new Promise((resolve) => { resolveInsights = resolve; }));
    renderPanel();

    expect(screen.getByRole("heading", { level: 1, name: "التحليلات" })).toBeInTheDocument();
    expect(screen.getByText("جارٍ تحميل التحليلات…")).toBeInTheDocument();
    expect(api.insights).toHaveBeenCalledWith(7);

    resolveInsights(baseResponse);

    expect(await screen.findByText("$0.0123")).toBeInTheDocument();
    expect(statText("التشغيلات")).toContain("10");
    expect(statText("الرموز")).toContain("2,000");
    expect(statText("الرموز")).toContain("الإدخال: 1,200");
    expect(statText("الرموز")).toContain("الإخراج: 800");
    expect(statText("التكلفة التقديرية")).toContain("$0.0123");
    expect(screen.getByText("التكلفة تقديرية")).toBeInTheDocument();
    expect(screen.getByText(/تشغيلات بلا سعر معروف: /)).toHaveTextContent("تشغيلات بلا سعر معروف: 2");
    expect(statText("تشغيلات بلا سعر معروف")).toContain("2");

    const chart = screen.getByRole("img", { name: /مخطط النشاط اليومي/ });
    expect(chart.querySelectorAll(".insights-chart-bar").length).toBeGreaterThan(0);
    expect(chart.querySelectorAll("title").length).toBeGreaterThan(0);

    const modelsTable = screen.getByRole("table", { name: "حسب النموذج" });
    const openaiRow = within(modelsTable).getByText("openai:gpt-x").closest("tr") as HTMLElement;
    expect(within(openaiRow).getByText("6")).toBeInTheDocument();
    expect(within(openaiRow).getByText("1,200")).toBeInTheDocument();
    expect(within(openaiRow).getByText("$0.0100")).toBeInTheDocument();
    const localRow = within(modelsTable).getByText("ollama:local").closest("tr") as HTMLElement;
    expect(within(localRow).getByText("—")).toBeInTheDocument();

    const toolsTable = screen.getByRole("table", { name: "حسب الأداة" });
    const toolRow = within(toolsTable).getByText("terminal").closest("tr") as HTMLElement;
    expect(within(toolRow).getByText("3")).toBeInTheDocument();
  });

  it("switches between 7/30/90 days with real requests and pressed states", async () => {
    vi.mocked(api.insights).mockImplementation(async (days = 7) => ({
      ...baseResponse,
      days: days === 30 ? 30 : days === 90 ? 90 : 7,
      totals: { ...baseResponse.totals, runs: days === 30 ? 4 : days === 90 ? 9 : 10 },
    }));
    renderPanel();
    await screen.findByText("$0.0123");
    const group = screen.getByRole("group", { name: "الفترة الزمنية" });
    const btn7 = within(group).getByRole("button", { name: "7 أيام" });
    const btn30 = within(group).getByRole("button", { name: "30 يوماً" });
    const btn90 = within(group).getByRole("button", { name: "90 يوماً" });
    expect(btn7).toHaveAttribute("aria-pressed", "true");

    fireEvent.click(btn30);
    await waitFor(() => expect(api.insights).toHaveBeenCalledWith(30));
    await waitFor(() => expect(btn30).toHaveAttribute("aria-pressed", "true"));
    expect(statText("التشغيلات")).toContain("4");

    fireEvent.click(btn90);
    await waitFor(() => expect(api.insights).toHaveBeenCalledWith(90));
    await waitFor(() => expect(btn90).toHaveAttribute("aria-pressed", "true"));
    expect(statText("التشغيلات")).toContain("9");
    expect(btn7).toHaveAttribute("aria-pressed", "false");
  });

  it("shows a real empty state for a period without usage while keeping the range controls", async () => {
    vi.mocked(api.insights).mockResolvedValue({
      days: 7,
      totals: {
        runs: 0, tokens: 0, prompt_tokens: 0, completion_tokens: 0, known_cost_usd: 0, unknown_cost_runs: 0,
      },
      by_day: [],
      by_model: [],
      by_tool: [],
    });
    renderPanel();
    expect(await screen.findByText("لا توجد بيانات استخدام لهذه الفترة")).toBeInTheDocument();
    expect(screen.getByText("ابدأ محادثة أو شغّل مهمة ثم أعد التحميل لعرض التحليلات.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.getByRole("group", { name: "الفترة الزمنية" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "7 أيام" })).toHaveAttribute("aria-pressed", "true");
  });

  it("shows raw server errors with retry and reloads real data", async () => {
    vi.mocked(api.insights).mockRejectedValueOnce(new Error("insights db unavailable"));
    renderPanel();
    expect(await screen.findByText("insights db unavailable")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("insights db unavailable");

    vi.mocked(api.insights).mockResolvedValueOnce(baseResponse);
    fireEvent.click(screen.getByRole("button", { name: /إعادة/ }));
    expect(await screen.findByText("$0.0123")).toBeInTheDocument();
    expect(api.insights).toHaveBeenCalledTimes(2);
  });

  it("never shows a misleading zero cost when all runs lack known pricing", async () => {
    vi.mocked(api.insights).mockResolvedValue({
      days: 7,
      totals: {
        runs: 2, tokens: 100, prompt_tokens: 50, completion_tokens: 50, known_cost_usd: 0, unknown_cost_runs: 2,
      },
      by_day: [{ date: "2026-12-21", runs: 2, tokens: 100, cost_usd: null }],
      by_model: [{ model: "custom:local", runs: 2, tokens: 100, cost_usd: null }],
      by_tool: [],
    });
    renderPanel();
    expect(await screen.findByText("التكلفة غير معروفة")).toBeInTheDocument();
    expect(statText("التكلفة التقديرية")).toContain("التكلفة غير معروفة");
    expect(screen.queryByText("$0.0000")).not.toBeInTheDocument();
    expect(screen.getByText("التكلفة تقديرية")).toBeInTheDocument();
    expect(screen.getByText(/تشغيلات بلا سعر معروف: /)).toHaveTextContent("تشغيلات بلا سعر معروف: 2");
    expect(screen.getByText("لا توجد بيانات أدوات.")).toBeInTheDocument();
  });

  it("renders English labels and formats numbers with Latin digits", async () => {
    vi.mocked(api.insights).mockResolvedValue(baseResponse);
    renderPanel("en");
    expect(await screen.findByRole("heading", { level: 1, name: "Insights" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "30 days" })).toBeInTheDocument();
    expect(screen.getAllByText("Estimated cost").length).toBeGreaterThan(0);
    expect(screen.getByText("Cost is estimated")).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "By model" })).toBeInTheDocument();
  });
});
