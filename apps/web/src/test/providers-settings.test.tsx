import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import SettingsPanel from "../panels/SettingsPanel";
import { api } from "../api";
import { applyAppearance } from "../lib/appearance";
import type { ProviderInfo, Settings, SystemInfo } from "../types";

vi.mock("../api", () => ({
  api: {
    updateSettings: vi.fn(),
    providersStatus: vi.fn(),
    addProviderKey: vi.fn(),
    removeProviderKey: vi.fn(),
    models: vi.fn(),
  },
}));

const notify = vi.fn();
const onSaved = vi.fn();

const baseSettings: Settings = {
  language: "ar", theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable", reduce_motion: false,
  auto_approve: [], allowed_roots: [],
  max_steps: 12, max_seconds: 180, max_tool_calls: 24, max_tokens: 60000, temperature: 0.7,
  max_output_tokens: 2048, max_context_tokens: 24000,
  context_compression: true, context_compression_ratio: 0.5, context_keep_recent: 6,
  model_fallback: [],
};

const providers: ProviderInfo[] = [{
  id: "openai", kind: "openai", label: "OpenAI", base_url: "https://api.openai.com/v1",
  has_key: true, key_hint: "••••cdef", models: [], enabled: true, requires_key: true,
  key_count: 2, last4: ["cdef", "1234"],
}];

const system = {
  os: "Windows", os_release: "11", python: "3.12.4", cpu_count: 8,
  ram: { percent: 42 }, disk: { free_gb: 120 }, tools: 5, skills: 3,
  memory_stats: { sessions: 4, memories: 6 }, kai_version: "0.1.0",
} as unknown as SystemInfo;

function renderPanel(props: Partial<React.ComponentProps<typeof SettingsPanel>> = {}) {
  return render(
    <I18nProvider initialLang="ar">
      <SettingsPanel
        settings={baseSettings} system={system} workspace={"E:\\KAI\\workspace"} dataDir={"E:\\KAI\\data"}
        onSaved={onSaved} notify={notify} models={[]} providers={providers}
        {...props}
      />
    </I18nProvider>,
  );
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(api.providersStatus).mockReset();
  vi.mocked(api.addProviderKey).mockReset();
  vi.mocked(api.removeProviderKey).mockReset();
  vi.mocked(api.models).mockReset();
  vi.mocked(api.updateSettings).mockReset();
  vi.mocked(api.providersStatus).mockResolvedValue({
    providers: [{ id: "openai", configured: true, key_count: 2, last4: ["cdef", "1234"] }],
  });
  vi.mocked(api.models).mockResolvedValue({ models: [], errors: [], active: { provider: "", model: "" }, providers });
  vi.mocked(api.updateSettings).mockImplementation(async (patch) => ({
    settings: { ...baseSettings, ...patch } as Settings,
  }));
  applyAppearance({ theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable", reduce_motion: false });
  document.documentElement.dir = "rtl";
});

afterEach(() => {
  applyAppearance({ theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable", reduce_motion: false });
  vi.restoreAllMocks();
});

function openProvidersTab() {
  fireEvent.click(screen.getByRole("tab", { name: /النماذج والاتصالات/ }));
}

describe("Settings provider keys and model fallback", () => {
  it("shows configured/key_count/last4 only, adds a key with a password input, never renders it, and deletes with in-UI confirmation", async () => {
    vi.mocked(api.addProviderKey).mockResolvedValue({
      provider: { id: "openai" },
      status: { providers: [{ id: "openai", configured: true, key_count: 3, last4: ["cdef", "1234", "9876"] }] },
    });
    vi.mocked(api.removeProviderKey).mockResolvedValue({
      provider: { id: "openai" },
      status: { providers: [{ id: "openai", configured: true, key_count: 2, last4: ["1234", "9876"] }] },
    });
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    renderPanel();
    openProvidersTab();

    expect(await screen.findByRole("heading", { name: "OpenAI" })).toBeInTheDocument();
    expect(api.providersStatus).toHaveBeenCalled();
    const card = screen.getByRole("heading", { name: "OpenAI" }).closest("section") as HTMLElement;
    expect(within(card).getByText("مُهيأ")).toBeInTheDocument();
    expect(within(card).getByText("••••cdef")).toBeInTheDocument();
    expect(within(card).getByText("••••1234")).toBeInTheDocument();
    expect(within(card).getByText(/عدد المفاتيح/)).toHaveTextContent("2");
    expect(screen.getByText(/المفاتيح سرية/)).toBeInTheDocument();

    fireEvent.click(within(card).getByRole("button", { name: "إضافة مفتاح: OpenAI" }));
    const keyInput = within(card).getByLabelText("مفتاح API الجديد") as HTMLInputElement;
    expect(keyInput).toHaveAttribute("type", "password");
    expect(keyInput).toHaveAttribute("autocomplete", "off");
    fireEvent.click(within(card).getByRole("button", { name: "إظهار المفتاح" }));
    expect(within(card).getByLabelText("مفتاح API الجديد")).toHaveAttribute("type", "text");
    fireEvent.click(within(card).getByRole("button", { name: "إخفاء المفتاح" }));
    expect(within(card).getByLabelText("مفتاح API الجديد")).toHaveAttribute("type", "password");

    fireEvent.click(within(card).getByRole("button", { name: "إضافة مفتاح" }));
    expect(within(card).getByText("أدخل مفتاحاً غير فارغ.")).toBeInTheDocument();
    expect(api.addProviderKey).not.toHaveBeenCalled();

    const secret = "sk-super-secret-value-9876";
    fireEvent.change(keyInput, { target: { value: secret } });
    fireEvent.click(within(card).getByRole("button", { name: "إضافة مفتاح" }));
    await waitFor(() => expect(api.addProviderKey).toHaveBeenCalledWith("openai", secret));
    await waitFor(() => expect(within(card).getByText("••••9876")).toBeInTheDocument());
    expect(within(card).getByText(/عدد المفاتيح/)).toHaveTextContent("3");
    expect(screen.queryByText(new RegExp(secret))).not.toBeInTheDocument();
    expect(within(card).queryByLabelText("مفتاح API الجديد")).not.toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("تم حفظ المفتاح دون عرضه.");
    expect(JSON.stringify(localStorage)).not.toContain(secret);

    fireEvent.click(within(card).getByRole("button", { name: "حذف المفتاح: OpenAI المفتاح 1" }));
    const dialog = screen.getByRole("dialog", { name: "حذف مفتاح المزود؟" });
    expect(confirmSpy).not.toHaveBeenCalled();
    expect(within(dialog).getByText(/سيُحذف هذا المفتاح من المزود نهائياً/)).toBeInTheDocument();
    expect(within(dialog).getByText(/••••cdef/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "حذف المفتاح" }));
    await waitFor(() => expect(api.removeProviderKey).toHaveBeenCalledWith("openai", 0));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(within(card).getByText(/عدد المفاتيح/)).toHaveTextContent("2");
    expect(within(card).queryByText("••••cdef")).not.toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("تم حذف المفتاح.");
  });

  it("shows raw add/remove errors without closing the delete confirmation or leaking keys", async () => {
    vi.mocked(api.addProviderKey).mockRejectedValueOnce(new Error("provider key rejected"));
    vi.mocked(api.removeProviderKey).mockRejectedValueOnce(new Error("cannot remove last key"));
    renderPanel();
    openProvidersTab();
    await screen.findByRole("heading", { name: "OpenAI" });
    const card = screen.getByRole("heading", { name: "OpenAI" }).closest("section") as HTMLElement;

    fireEvent.click(within(card).getByRole("button", { name: "إضافة مفتاح: OpenAI" }));
    fireEvent.change(within(card).getByLabelText("مفتاح API الجديد"), { target: { value: "sk-error-secret" } });
    fireEvent.click(within(card).getByRole("button", { name: "إضافة مفتاح" }));
    expect(await within(card).findByText("provider key rejected")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("provider key rejected", true);

    fireEvent.click(within(card).getByRole("button", { name: "إلغاء" }));
    fireEvent.click(within(card).getByRole("button", { name: "حذف المفتاح: OpenAI المفتاح 1" }));
    const dialog = screen.getByRole("dialog", { name: "حذف مفتاح المزود؟" });
    fireEvent.click(within(dialog).getByRole("button", { name: "حذف المفتاح" }));
    expect(await within(dialog).findByText("cannot remove last key")).toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "حذف مفتاح المزود؟" })).toBeInTheDocument();
    expect(within(dialog).getByText("تعذّر حذف المفتاح")).toBeInTheDocument();
  });

  it("validates and reorders up to 5 fallback refs, then saves them through PUT /api/settings", async () => {
    renderPanel();
    openProvidersTab();
    await screen.findByRole("heading", { name: "OpenAI" });
    const input = screen.getByLabelText("provider:model") as HTMLInputElement;
    const addButton = screen.getByRole("button", { name: /إضافة للاحتياط/ });

    fireEvent.change(input, { target: { value: "not-a-ref" } });
    fireEvent.click(addButton);
    expect(screen.getByText("صيغة المرجع يجب أن تكون provider:model صحيحة.")).toBeInTheDocument();

    const add = (value: string) => {
      fireEvent.change(input, { target: { value } });
      fireEvent.click(addButton);
    };
    add("openai:gpt-4o");
    add("openai:gpt-4o");
    expect(screen.getByText("هذا المرجع موجود مسبقاً.")).toBeInTheDocument();
    add("anthropic:claude");
    add("ollama:qwen2.5:7b");
    add("openai:mini");
    add("openai:o1");
    add("openai:extra");
    expect(screen.getByText("الحد الأقصى 5 نماذج احتياطية.")).toBeInTheDocument();

    const items = () => Array.from(document.querySelectorAll(".provider-fallback-item")).map((node) => node.textContent || "");
    expect(items()).toHaveLength(5);
    fireEvent.click(screen.getByRole("button", { name: "تحريك لأعلى: anthropic:claude" }));
    expect(items()[0]).toContain("anthropic:claude");
    expect(items()[1]).toContain("openai:gpt-4o");
    fireEvent.click(screen.getByRole("button", { name: "إزالة من الاحتياط: openai:mini" }));
    expect(items()).toHaveLength(4);
    expect(items().map((text) => text.replace(/^[0-9]+/, ""))).toEqual([
      "anthropic:claude", "openai:gpt-4o", "ollama:qwen2.5:7b", "openai:o1",
    ]);

    fireEvent.click(screen.getByRole("button", { name: /^حفظ$/ }));
    await waitFor(() => expect(api.updateSettings).toHaveBeenCalledTimes(1));
    expect(api.updateSettings).toHaveBeenCalledWith(expect.objectContaining({
      model_fallback: ["anthropic:claude", "openai:gpt-4o", "ollama:qwen2.5:7b", "openai:o1"],
    }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
  });
});

describe("Settings context compression", () => {
  it("validates ratio and keep_recent locally, toggles compression and saves real fields", async () => {
    renderPanel();
    fireEvent.click(screen.getByRole("tab", { name: /الوكيل/ }));

    const toggle = screen.getByRole("switch", { name: "تفعيل ضغط السياق" });
    expect(toggle).toHaveAttribute("aria-checked", "true");
    const ratio = screen.getByLabelText("نسبة الضغط") as HTMLInputElement;
    const keep = screen.getByLabelText("الرسائل الحديثة المحفوظة") as HTMLInputElement;
    expect(ratio.value).toBe("0.5");
    expect(keep.value).toBe("6");

    fireEvent.change(ratio, { target: { value: "0.2" } });
    expect(screen.getByText("نسبة الضغط يجب أن تكون بين 0.3 و0.8.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^حفظ$/ })).toBeDisabled();

    fireEvent.change(ratio, { target: { value: "0.65" } });
    fireEvent.change(keep, { target: { value: "25" } });
    expect(screen.getByText("عدد الرسائل الحديثة يجب أن يكون صحيحاً بين 2 و20.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^حفظ$/ })).toBeDisabled();

    fireEvent.change(keep, { target: { value: "8" } });
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-checked", "false");
    const save = screen.getByRole("button", { name: /^حفظ$/ });
    expect(save).toBeEnabled();
    fireEvent.click(save);

    await waitFor(() => expect(api.updateSettings).toHaveBeenCalledWith(expect.objectContaining({
      context_compression: false,
      context_compression_ratio: 0.65,
      context_keep_recent: 8,
    })));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(notify).toHaveBeenCalledWith("تم الحفظ");
  });

  it("keeps the raw server error visible and rolls back when saving compression fails", async () => {
    vi.mocked(api.updateSettings).mockRejectedValueOnce(new Error("settings write failed"));
    renderPanel();
    fireEvent.click(screen.getByRole("tab", { name: /الوكيل/ }));
    fireEvent.change(screen.getByLabelText("نسبة الضغط"), { target: { value: "0.7" } });
    fireEvent.click(screen.getByRole("button", { name: /^حفظ$/ }));

    expect(await screen.findByText("settings write failed")).toBeInTheDocument();
    expect(screen.getByText("تعذّر حفظ الإعدادات")).toBeInTheDocument();
    expect(onSaved).not.toHaveBeenCalled();
    expect((screen.getByLabelText("نسبة الضغط") as HTMLInputElement).value).toBe("0.5");
    expect(notify).toHaveBeenCalledWith("settings write failed", true);
  });
});
