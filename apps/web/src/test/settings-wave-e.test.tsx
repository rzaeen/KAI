import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import SettingsPanel from "../panels/SettingsPanel";
import { api } from "../api";
import { applyAppearance } from "../lib/appearance";
import type { Settings, SystemInfo } from "../types";

vi.mock("../api", () => ({
  api: {
    updateSettings: vi.fn(),
  },
}));

const notify = vi.fn();
const onSaved = vi.fn();

const baseSettings: Settings = {
  language: "ar", theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable",
  reduce_motion: false, auto_approve: [], allowed_roots: [], max_steps: 12, max_seconds: 180,
  max_tool_calls: 24, max_tokens: 60000, temperature: 0.7, max_output_tokens: 2048, max_context_tokens: 24000,
  memory_embedding_model: "nomic-embed-text", memory_hybrid_search: true, memory_vector_weight: 0.55,
  memory_conflict_threshold: 0.86, memory_embedding_base_url: "", memory_reflect_enabled: false,
  memory_reflect_days: 7, memory_reflect_limit: 5, memory_graph_enabled: false,
  memory_blocks_enabled: false, instincts_enabled: false, instincts_max_tokens: 500,
};

const system = {
  os: "Windows", os_release: "11", python: "3.12.4", cpu_count: 8, ram: { percent: 42 },
  disk: { free_gb: 120 }, tools: 5, skills: 3, memory_stats: { sessions: 4, memories: 6 }, kai_version: "0.1.0",
} as unknown as SystemInfo;

function renderPanel(settings: Settings = baseSettings, lang: "ar" | "en" = "ar") {
  return render(
    <I18nProvider initialLang={lang}>
      <SettingsPanel settings={settings} system={system} workspace="/ws" dataDir="/data" onSaved={onSaved} notify={notify} group="agent" />
    </I18nProvider>,
  );
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(api.updateSettings).mockReset();
  vi.mocked(api.updateSettings).mockImplementation(async (patch) => ({ settings: { ...baseSettings, ...patch } as Settings }));
  applyAppearance({ theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable", reduce_motion: false });
});

afterEach(() => {
  applyAppearance({ theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable", reduce_motion: false });
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
});

describe("SettingsPanel Wave E memory/intelligence settings", () => {
  it("renders exposed fields, validates bounds and saves every new key through the existing settings API", async () => {
    renderPanel();
    expect(screen.getByRole("heading", { level: 2, name: "الذاكرة الذكية والحدوس" })).toBeInTheDocument();
    expect((screen.getByLabelText("نموذج التضمين") as HTMLInputElement).value).toBe("nomic-embed-text");
    expect((screen.getByLabelText("وزن المتجهات (0..1)") as HTMLInputElement).value).toBe("0.55");

    const weight = screen.getByLabelText("وزن المتجهات (0..1)");
    fireEvent.change(weight, { target: { value: "1.5" } });
    expect(screen.getByText("أدخل رقماً بين 0 و1.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "حفظ" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("أيام التأمل (1..365)"), { target: { value: "0" } });
    expect(screen.getByText("أدخل عدداً صحيحاً بين 1 و365.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("سقف توكنات الحدوس (50..4000)"), { target: { value: "10" } });
    expect(screen.getByText("أدخل عدداً صحيحاً بين 50 و4000.")).toBeInTheDocument();

    fireEvent.change(weight, { target: { value: "0.7" } });
    fireEvent.change(screen.getByLabelText("حد التعارض (0.5..0.99)"), { target: { value: "0.9" } });
    fireEvent.change(screen.getByLabelText("أيام التأمل (1..365)"), { target: { value: "14" } });
    fireEvent.change(screen.getByLabelText("حد مقترحات التأمل (1..20)"), { target: { value: "8" } });
    fireEvent.change(screen.getByLabelText("سقف توكنات الحدوس (50..4000)"), { target: { value: "800" } });
    fireEvent.change(screen.getByLabelText("نموذج التضمين"), { target: { value: "mxbai-embed-large" } });
    fireEvent.change(screen.getByLabelText("عنوان Ollama (اختياري)"), { target: { value: "http://127.0.0.1:11435" } });
    fireEvent.click(screen.getByRole("switch", { name: "البحث الهجين" }));
    fireEvent.click(screen.getByRole("switch", { name: "تفعيل التأمل واقتراح الذكريات" }));
    fireEvent.click(screen.getByRole("switch", { name: "تفعيل الرسم المعرفي" }));
    fireEvent.click(screen.getByRole("switch", { name: "تفعيل كتل الذاكرة الأساسية" }));
    fireEvent.click(screen.getByRole("switch", { name: "تفعيل الحدوس في السياق" }));

    const save = screen.getByRole("button", { name: "حفظ" });
    expect(save).toBeEnabled();
    fireEvent.click(save);
    await waitFor(() => expect(api.updateSettings).toHaveBeenCalledTimes(1));
    expect(api.updateSettings).toHaveBeenCalledWith(expect.objectContaining({
      memory_embedding_model: "mxbai-embed-large",
      memory_embedding_base_url: "http://127.0.0.1:11435",
      memory_hybrid_search: false,
      memory_vector_weight: 0.7,
      memory_conflict_threshold: 0.9,
      memory_reflect_enabled: true,
      memory_reflect_days: 14,
      memory_reflect_limit: 8,
      memory_graph_enabled: true,
      memory_blocks_enabled: true,
      instincts_enabled: true,
      instincts_max_tokens: 800,
    }));
    expect(notify).toHaveBeenCalledWith("تم الحفظ");
  });

  it("shows only a status note and does not send new keys when the server does not expose them", async () => {
    const oldSettings: Settings = { ...baseSettings };
    delete oldSettings.memory_embedding_model;
    delete oldSettings.memory_hybrid_search;
    delete oldSettings.memory_vector_weight;
    delete oldSettings.memory_conflict_threshold;
    delete oldSettings.memory_embedding_base_url;
    delete oldSettings.memory_reflect_enabled;
    delete oldSettings.memory_reflect_days;
    delete oldSettings.memory_reflect_limit;
    delete oldSettings.memory_graph_enabled;
    delete oldSettings.memory_blocks_enabled;
    delete oldSettings.instincts_enabled;
    delete oldSettings.instincts_max_tokens;
    renderPanel(oldSettings);
    expect(screen.getByText("الخادم الحالي لا يعرض إعدادات الموجة E؛ التعديل غير متاح من هنا.")).toBeInTheDocument();
    expect(screen.queryByLabelText("نموذج التضمين")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("أقصى عدد خطوات"), { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(api.updateSettings).toHaveBeenCalledTimes(1));
    const payload = vi.mocked(api.updateSettings).mock.calls[0][0] as Record<string, unknown>;
    expect(payload).not.toHaveProperty("memory_embedding_model");
    expect(payload.max_steps).toBe(20);
  });

  it("renders English labels for the new settings", () => {
    renderPanel(baseSettings, "en");
    expect(screen.getByRole("heading", { level: 2, name: "Smart memory and instincts" })).toBeInTheDocument();
    expect(screen.getByLabelText("Vector weight (0..1)")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Hybrid search" })).toBeInTheDocument();
  });
});
