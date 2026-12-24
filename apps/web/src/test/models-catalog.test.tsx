import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import ModelsPanel from "../panels/ModelsPanel";
import { api } from "../api";
import type { ModelsResponse, ProviderCatalogEntry } from "../types";

vi.mock("../api", () => ({
  api: {
    models: vi.fn(),
    providerCatalog: vi.fn(),
    saveProvider: vi.fn(),
    testProvider: vi.fn(),
    deleteProvider: vi.fn(),
    setActiveModel: vi.fn(),
  },
}));

const notify = vi.fn();
const onChanged = vi.fn();

const catalog: ProviderCatalogEntry[] = [
  {
    id: "openai", label: "OpenAI", kind: "openai", base_url: "https://api.openai.com/v1",
    default_models: [], docs_url: "https://platform.openai.com/docs/api-reference",
    requires_key: true, configurable: true, notes: "Official OpenAI API endpoint.",
    has_key: true, configured: true,
  },
  {
    id: "deepseek", label: "DeepSeek", kind: "openai", base_url: "https://api.deepseek.com/v1",
    default_models: ["deepseek-chat", "deepseek-reasoner"], docs_url: "https://api-docs.deepseek.com",
    requires_key: true, configurable: true, notes: "DeepSeek OpenAI-compatible endpoint.",
    has_key: false, configured: false,
  },
  {
    id: "nous-portal", label: "Nous Portal", kind: "openai", base_url: "",
    default_models: [], docs_url: "",
    requires_key: true, configurable: true, notes: "Endpoint is not assumed by KAI.",
    has_key: false, configured: false,
  },
];

const modelsResponse: ModelsResponse = {
  models: [{ provider: "openai", id: "gpt-4o-mini", label: "GPT", size: "", family: "", local: false, key: "openai:gpt-4o-mini" }],
  errors: [],
  active: { provider: "openai", model: "gpt-4o-mini" },
  providers: [
    {
      id: "openai", kind: "openai", label: "OpenAI", base_url: "https://api.openai.com/v1",
      has_key: true, key_hint: "••••1234", models: [], enabled: true, requires_key: true,
    },
  ],
};

function renderPanel() {
  return render(
    <I18nProvider initialLang="ar">
      <ModelsPanel notify={notify} onChanged={onChanged} />
    </I18nProvider>,
  );
}

function catalogCard(label: string): HTMLElement {
  return screen.getByRole("heading", { level: 3, name: label }).closest("article") as HTMLElement;
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(api.models).mockReset();
  vi.mocked(api.providerCatalog).mockReset();
  vi.mocked(api.saveProvider).mockReset();
  vi.mocked(api.testProvider).mockReset();
  vi.mocked(api.deleteProvider).mockReset();
  vi.mocked(api.setActiveModel).mockReset();
  vi.mocked(api.models).mockResolvedValue(modelsResponse);
  vi.mocked(api.providerCatalog).mockResolvedValue({ providers: catalog });
  vi.mocked(api.saveProvider).mockResolvedValue({ provider: {} });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ModelsPanel provider catalog", () => {
  it("loads the real catalog, shows documented presets and configures a preset with its defaults", async () => {
    renderPanel();
    expect(await screen.findByRole("heading", { level: 2, name: "فهرس المزودين" })).toBeInTheDocument();
    expect(api.providerCatalog).toHaveBeenCalledTimes(1);
    const deepseek = catalogCard("DeepSeek");
    expect(within(deepseek).getByText("https://api.deepseek.com/v1")).toBeInTheDocument();
    expect(within(deepseek).getByText("يحتاج مفتاح API")).toBeInTheDocument();
    expect(within(deepseek).getByText("DeepSeek OpenAI-compatible endpoint.")).toBeInTheDocument();
    const docs = within(deepseek).getByRole("link", { name: /الدليل/ });
    expect(docs).toHaveAttribute("href", "https://api-docs.deepseek.com");
    expect(docs).toHaveAttribute("target", "_blank");
    expect(docs).toHaveAttribute("rel", "noopener noreferrer");
    expect(within(catalogCard("OpenAI")).getByText("مُهيأ")).toBeInTheDocument();
    expect(within(catalogCard("Nous Portal")).getByText(/base_url غير محدد/)).toBeInTheDocument();

    fireEvent.click(within(deepseek).getByRole("button", { name: /تهيئة: DeepSeek/ }));
    const dialog = screen.getByRole("dialog", { name: "إضافة مزود" });
    expect((within(dialog).getByLabelText("المعرّف") as HTMLInputElement).value).toBe("deepseek");
    expect((within(dialog).getByLabelText("الاسم الظاهر") as HTMLInputElement).value).toBe("DeepSeek");
    expect((within(dialog).getByLabelText("النوع") as HTMLSelectElement).value).toBe("openai");
    expect((within(dialog).getByLabelText(/عنوان الخدمة/) as HTMLInputElement).value).toBe("https://api.deepseek.com/v1");
    expect((within(dialog).getByLabelText(/النماذج/) as HTMLInputElement).value).toBe("deepseek-chat, deepseek-reasoner");
    fireEvent.change(within(dialog).getByLabelText(/مفتاح API/), { target: { value: "sk-deepseek-secret-1234" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(api.saveProvider).toHaveBeenCalledWith({
      id: "deepseek", kind: "openai", label: "DeepSeek", base_url: "https://api.deepseek.com/v1",
      api_key: "sk-deepseek-secret-1234", models: ["deepseek-chat", "deepseek-reasoner"],
    }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(notify).toHaveBeenCalledWith("تم حفظ المزود");
    expect(onChanged).toHaveBeenCalled();
    expect(api.providerCatalog).toHaveBeenCalledTimes(2);
  });

  it("lets the add-provider form choose a preset instead of typing the id", async () => {
    renderPanel();
    await screen.findByRole("heading", { level: 2, name: "فهرس المزودين" });
    fireEvent.click(screen.getByRole("button", { name: "إضافة مزود" }));
    const dialog = screen.getByRole("dialog", { name: "إضافة مزود" });
    const select = within(dialog).getByLabelText("اختر من فهرس المزودين");
    fireEvent.change(select, { target: { value: "deepseek" } });
    expect((within(dialog).getByLabelText("المعرّف") as HTMLInputElement).value).toBe("deepseek");
    expect((within(dialog).getByLabelText("الاسم الظاهر") as HTMLInputElement).value).toBe("DeepSeek");
    expect((within(dialog).getByLabelText(/عنوان الخدمة/) as HTMLInputElement).value).toBe("https://api.deepseek.com/v1");
    expect(within(dialog).getByRole("button", { name: "حفظ" })).toBeEnabled();

    fireEvent.change(select, { target: { value: "nous-portal" } });
    expect((within(dialog).getByLabelText("المعرّف") as HTMLInputElement).value).toBe("nous-portal");
    expect((within(dialog).getByLabelText(/عنوان الخدمة/) as HTMLInputElement).value).toBe("");
    expect(within(dialog).getByRole("button", { name: "حفظ" })).toBeDisabled();
  });

  it("shows raw catalog errors with retry", async () => {
    vi.mocked(api.providerCatalog).mockRejectedValueOnce(new Error("catalog unavailable"));
    renderPanel();
    expect(await screen.findByText("catalog unavailable")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("catalog unavailable");
    fireEvent.click(screen.getByRole("button", { name: /إعادة المحاولة/ }));
    expect(await screen.findByRole("heading", { level: 3, name: "DeepSeek" })).toBeInTheDocument();
    expect(api.providerCatalog).toHaveBeenCalledTimes(2);
  });

  it("renders English catalog labels", async () => {
    render(
      <I18nProvider initialLang="en">
        <ModelsPanel notify={notify} onChanged={onChanged} />
      </I18nProvider>,
    );
    expect(await screen.findByRole("heading", { level: 2, name: "Provider catalog" })).toBeInTheDocument();
    expect(screen.getAllByText("Needs API key")).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: /Configure:/ }).length).toBeGreaterThan(0);
  });
});
