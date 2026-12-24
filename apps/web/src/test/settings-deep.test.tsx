import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import SettingsPanel from "../panels/SettingsPanel";
import { api } from "../api";
import type { InsightsResponse, Settings, SystemInfo } from "../types";

vi.mock("../api", () => ({
  api: {
    updateSettings: vi.fn(),
    usageSummary: vi.fn(),
    backupPreview: vi.fn(),
    commandShortcuts: vi.fn(),
  },
}));

const notify = vi.fn();

const baseSettings: Settings = {
  language: "ar", theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable",
  reduce_motion: false, auto_approve: [], allowed_roots: [], max_steps: 12, max_seconds: 180,
  max_tool_calls: 24, max_tokens: 60000, temperature: 0.7, max_output_tokens: 2048, max_context_tokens: 24000,
};

const system = {
  os: "Windows", os_release: "11", python: "3.12.4", cpu_count: 8, ram: { percent: 42 },
  disk: { free_gb: 120 }, tools: 5, skills: 3, memory_stats: { sessions: 4, memories: 6 }, kai_version: "0.1.0",
} as unknown as SystemInfo;

const usage7: InsightsResponse = {
  days: 7,
  totals: { runs: 4, tokens: 12000, prompt_tokens: 8000, completion_tokens: 4000, known_cost_usd: 0.12, unknown_cost_runs: 1 },
  by_day: [{ date: "2026-01-01", runs: 4, tokens: 12000, cost_usd: 0.12 }],
  by_model: [{ model: "openai:gpt-x", runs: 4, tokens: 12000, cost_usd: 0.12 }],
  by_tool: [{ tool: "shell", calls: 3 }],
};

const backup = {
  schema: "kai.backup.preview.v1",
  data_dir: "/home/kai/data",
  included: [
    { name: "kai.db", kind: "database", exists: true, size: 2048, sanitized: false, will_be_created: false },
    { name: "settings.json", kind: "config", exists: false, size: 0, sanitized: true, will_be_created: true },
  ],
  excluded: ["telegram token", "provider keys"],
  warnings: ["Archive databases may contain sensitive conversations."],
  total_bytes: 2048,
};

function renderSettings(group: "data" | "shortcuts", lang: "ar" | "en" = "ar") {
  render(
    <I18nProvider initialLang={lang}>
      <SettingsPanel settings={baseSettings} system={system} workspace="/ws" dataDir="/home/kai/data" onSaved={vi.fn()} notify={notify} group={group} />
    </I18nProvider>,
  );
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(api.updateSettings).mockReset();
  vi.mocked(api.usageSummary).mockReset().mockResolvedValue(usage7);
  vi.mocked(api.backupPreview).mockReset().mockResolvedValue(backup);
  vi.mocked(api.commandShortcuts).mockReset().mockResolvedValue({
    shortcuts: [
      { id: "quick_switch", keys: "Ctrl+P", keys_mac: "Cmd+P", scope: "global", description: "التبديل السريع بين المواضيع" },
      { id: "toggle_terminal", keys: "Ctrl+`", keys_mac: "Cmd+`", scope: "global", description: "فتح الطرفية أو إغلاقها" },
    ],
  });
});

afterEach(() => {
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
});

describe("SettingsPanel deep sections", () => {
  it("loads real usage summary, switches period, and shows unknown-cost honesty and retry", async () => {
    renderSettings("data");
    expect(await screen.findByRole("heading", { level: 2, name: "الاستخدام" })).toBeInTheDocument();
    await waitFor(() => expect(api.usageSummary).toHaveBeenCalledWith(7));
    expect(await screen.findByText("openai:gpt-x")).toBeInTheDocument();
    expect(screen.getAllByText("$0.12").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/تشغيلات بلا سعر معروف/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("shell")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "30 يوماً" }));
    await waitFor(() => expect(api.usageSummary).toHaveBeenLastCalledWith(30));

    vi.mocked(api.usageSummary).mockRejectedValueOnce(new Error("usage store locked"));
    fireEvent.click(screen.getByRole("button", { name: "90 يوماً" }));
    expect(await screen.findByText("usage store locked")).toBeInTheDocument();
    vi.mocked(api.usageSummary).mockResolvedValueOnce({ ...usage7, days: 90, totals: { ...usage7.totals, runs: 2, unknown_cost_runs: 2, known_cost_usd: 0 } });
    fireEvent.click(screen.getByRole("button", { name: /إعادة المحاولة/ }));
    await waitFor(() => expect(api.usageSummary).toHaveBeenLastCalledWith(90));
    expect(await screen.findByText("التكلفة غير معروفة")).toBeInTheDocument();
  });

  it("renders a read-only backup preview with sizes, statuses, excluded items and warnings", async () => {
    renderSettings("data");
    expect(await screen.findByRole("heading", { level: 2, name: "النسخ الاحتياطي" })).toBeInTheDocument();
    await waitFor(() => expect(api.backupPreview).toHaveBeenCalledTimes(1));
    expect((await screen.findAllByText("/home/kai/data")).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("kai.db")).toBeInTheDocument();
    expect(screen.getAllByText("2.0 KB").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("موجود")).toBeInTheDocument();
    expect(screen.getByText("settings.json")).toBeInTheDocument();
    expect(screen.getByText("سيُنشأ")).toBeInTheDocument();
    expect(screen.getByText(/المستثنى \(2\)/)).toBeInTheDocument();
    expect(screen.getByText(/Archive databases may contain sensitive conversations/)).toBeInTheDocument();
    expect(screen.getByText(/هذه معاينة فقط ولا تنشئ أي ملف أو كتابة/)).toBeInTheDocument();

    vi.mocked(api.backupPreview).mockRejectedValueOnce(new Error("preview permission denied"));
    fireEvent.click(screen.getByRole("button", { name: "تحديث المعاينة" }));
    expect(await screen.findByText("preview permission denied")).toBeInTheDocument();
    expect(screen.queryByText("kai.db")).not.toBeInTheDocument();
  });

  it("shows backend shortcut registry entries with keys and scopes and reloads them", async () => {
    renderSettings("shortcuts");
    expect(await screen.findByRole("heading", { level: 2, name: "اختصارات التطبيق" })).toBeInTheDocument();
    await waitFor(() => expect(api.commandShortcuts).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("التبديل السريع بين المواضيع")).toBeInTheDocument();
    expect(screen.getByText("فتح الطرفية أو إغلاقها")).toBeInTheDocument();
    expect(screen.getByLabelText("Ctrl+P")).toBeInTheDocument();
    expect(screen.getAllByText("عام").length).toBeGreaterThanOrEqual(2);
    // static UI shortcut list is preserved
    expect(screen.getByRole("heading", { level: 2, name: "اختصارات لوحة المفاتيح" })).toBeInTheDocument();

    vi.mocked(api.commandShortcuts).mockRejectedValueOnce(new Error("shortcut registry unavailable"));
    fireEvent.click(screen.getByRole("button", { name: "تحديث" }));
    expect(await screen.findByText("shortcut registry unavailable")).toBeInTheDocument();
  });

  it("renders English labels for the new sections", async () => {
    renderSettings("data", "en");
    expect(await screen.findByRole("heading", { level: 2, name: "Usage" })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { level: 2, name: "Backup" })).toBeInTheDocument();
    expect(await screen.findByText("openai:gpt-x")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "30 days" })).toBeInTheDocument();
  });
});
