import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import PluginsPanel from "../panels/PluginsPanel";
import { api } from "../api";
import type { PluginInfo } from "../types";

vi.mock("../api", () => ({
  api: {
    plugins: vi.fn(),
    enablePlugin: vi.fn(),
    disablePlugin: vi.fn(),
    installPlugin: vi.fn(),
    uninstallPlugin: vi.fn(),
    upload: vi.fn(),
  },
}));

const notify = vi.fn();

const alpha: PluginInfo = {
  id: "alpha", name: "Alpha Plugin", version: "1.2.3", description: "Adds alpha tools.",
  enabled: true, last_error: null,
};
const beta: PluginInfo = {
  id: "beta", name: "Beta Plugin", version: "0.4.0", description: "",
  enabled: false, last_error: "module failed to load",
};

function renderPanel(initialLang: "ar" | "en" = "ar") {
  return render(
    <I18nProvider initialLang={initialLang}>
      <PluginsPanel notify={notify} />
    </I18nProvider>,
  );
}

function pluginCard(name: string): HTMLElement {
  return screen.getByRole("heading", { name }).closest("section") as HTMLElement;
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(api.plugins).mockReset();
  vi.mocked(api.enablePlugin).mockReset();
  vi.mocked(api.disablePlugin).mockReset();
  vi.mocked(api.installPlugin).mockReset();
  vi.mocked(api.uninstallPlugin).mockReset();
  vi.mocked(api.upload).mockReset();
  vi.mocked(api.plugins).mockResolvedValue({ plugins: [alpha, beta] });
});

afterEach(() => {
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
  vi.restoreAllMocks();
});

describe("PluginsPanel", () => {
  it("renders plugin state, version, description and persisted last_error with local install only", async () => {
    renderPanel();
    const dialog = await screen.findByRole("heading", { level: 1, name: "الإضافات" });
    expect(dialog).toBeInTheDocument();
    const alphaCard = await waitFor(() => pluginCard("Alpha Plugin"));
    const betaCard = pluginCard("Beta Plugin");

    expect(within(alphaCard).getByText("v1.2.3")).toBeInTheDocument();
    expect(within(alphaCard).getByText("Adds alpha tools.")).toBeInTheDocument();
    expect(within(alphaCard).getByText("مفعّل")).toBeInTheDocument();
    expect(within(alphaCard).getByRole("switch", { name: /تعطيل: Alpha Plugin/ })).toHaveAttribute("aria-checked", "true");
    expect(within(betaCard).getByText("معطّل")).toBeInTheDocument();
    expect(within(betaCard).getByText("لا يوجد وصف.")).toBeInTheDocument();
    expect(within(betaCard).getByText("module failed to load")).toBeInTheDocument();
    expect(within(betaCard).getByText("آخر خطأ")).toBeInTheDocument();
    expect(within(betaCard).getByRole("switch", { name: /تفعيل: Beta Plugin/ })).toHaveAttribute("aria-checked", "false");
    expect(screen.getByRole("button", { name: "تثبيت إضافة" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /تثبيت من الإنترنت/ })).not.toBeInTheDocument();
    expect(within(betaCard).getByRole("button", { name: "إزالة الإضافة: Beta Plugin" })).toBeInTheDocument();
  });

  it("enables a disabled plugin with a real spinner, updates state and keeps the server last_error when returned", async () => {
    let resolveEnable!: (value: { plugin: PluginInfo }) => void;
    vi.mocked(api.enablePlugin).mockReturnValue(new Promise((resolve) => { resolveEnable = resolve; }));
    renderPanel();
    const betaCard = await waitFor(() => pluginCard("Beta Plugin"));
    const toggle = within(betaCard).getByRole("switch", { name: /تفعيل: Beta Plugin/ });

    fireEvent.click(toggle);
    await waitFor(() => expect(api.enablePlugin).toHaveBeenCalledWith("beta"));
    expect(within(betaCard).getByText("جارٍ التبديل…")).toBeInTheDocument();
    expect(betaCard.querySelector(".spinner")).not.toBeNull();
    expect(toggle).toBeDisabled();
    expect(api.disablePlugin).not.toHaveBeenCalled();

    resolveEnable({
      plugin: { ...beta, enabled: true, last_error: "module failed to load" },
    });
    await waitFor(() => expect(within(betaCard).getByRole("switch", { name: /تعطيل: Beta Plugin/ })).toHaveAttribute("aria-checked", "true"));
    expect(within(betaCard).getByText("مفعّل")).toBeInTheDocument();
    expect(within(betaCard).getByText("module failed to load")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("تم تفعيل الإضافة");
  });

  it("disables an enabled plugin, shows raw toggle errors inline and keeps the old state and saved error", async () => {
    vi.mocked(api.disablePlugin).mockResolvedValueOnce({
      plugin: { ...alpha, enabled: false, last_error: "cleanup failed" },
    });
    renderPanel();
    const alphaCard = await waitFor(() => pluginCard("Alpha Plugin"));
    fireEvent.click(within(alphaCard).getByRole("switch", { name: /تعطيل: Alpha Plugin/ }));
    await waitFor(() => expect(api.disablePlugin).toHaveBeenCalledWith("alpha"));
    await waitFor(() => expect(within(alphaCard).getByRole("switch", { name: /تفعيل: Alpha Plugin/ })).toHaveAttribute("aria-checked", "false"));
    expect(within(alphaCard).getByText("cleanup failed")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("تم تعطيل الإضافة");

    vi.mocked(api.enablePlugin).mockRejectedValueOnce(new Error("toggle exploded"));
    fireEvent.click(within(alphaCard).getByRole("switch", { name: /تفعيل: Alpha Plugin/ }));
    expect(await within(alphaCard).findByText("toggle exploded")).toBeInTheDocument();
    expect(within(alphaCard).getByText("تعذّر تبديل حالة الإضافة")).toBeInTheDocument();
    expect(within(alphaCard).getByRole("switch", { name: /تفعيل: Alpha Plugin/ })).toHaveAttribute("aria-checked", "false");
    expect(within(alphaCard).getByText("cleanup failed")).toBeInTheDocument();
  });

  it("supports the live backend shape with valid/errors, joins manifest errors and disables invalid plugins", async () => {
    const invalid = {
      id: "broken", name: "Broken Plugin", version: "", description: "", enabled: false,
      valid: false, errors: ["manifest.json is missing"],
    } as unknown as PluginInfo;
    const healthy = {
      id: "good", name: "Good Plugin", version: "1.0.0", description: "Healthy.", enabled: false,
      valid: true, errors: [],
    } as unknown as PluginInfo;
    vi.mocked(api.plugins).mockResolvedValue({ plugins: [invalid, healthy] });
    vi.mocked(api.enablePlugin).mockResolvedValue({
      ok: true, plugin: { ...healthy, enabled: true, errors: [] },
    } as unknown as ReturnType<typeof api.enablePlugin> extends Promise<infer T> ? T : never);
    renderPanel();
    const brokenCard = await waitFor(() => pluginCard("Broken Plugin"));
    expect(within(brokenCard).getByText("manifest.json is missing")).toBeInTheDocument();
    expect(within(brokenCard).getByRole("switch", { name: /تفعيل: Broken Plugin/ })).toBeDisabled();
    const goodCard = pluginCard("Good Plugin");
    expect(within(goodCard).queryByText("آخر خطأ")).not.toBeInTheDocument();
    fireEvent.click(within(goodCard).getByRole("switch", { name: /تفعيل: Good Plugin/ }));
    await waitFor(() => expect(api.enablePlugin).toHaveBeenCalledWith("good"));
    await waitFor(() => expect(within(goodCard).getByRole("switch", { name: /تعطيل: Good Plugin/ })).toHaveAttribute("aria-checked", "true"));
  });

  it("handles loading, raw load error with retry and empty list states", async () => {
    let resolveLoad!: (value: { plugins: PluginInfo[] }) => void;
    vi.mocked(api.plugins).mockReturnValue(new Promise((resolve) => { resolveLoad = resolve; }));
    renderPanel();
    expect(screen.getByText("جارٍ تحميل الإضافات…")).toBeInTheDocument();
    expect(document.querySelector(".spinner")).not.toBeNull();
    resolveLoad({ plugins: [] });
    expect(await screen.findByText("لا توجد إضافات")).toBeInTheDocument();
    expect(screen.getByText("لم يُعثر على إضافات مثبتة.")).toBeInTheDocument();
    expect(screen.queryByText("جارٍ تحميل الإضافات…")).not.toBeInTheDocument();
  });

  it("shows raw load errors and recovers through retry", async () => {
    vi.mocked(api.plugins).mockRejectedValueOnce(new Error("plugins manifest missing"));
    renderPanel();
    expect(await screen.findByText("plugins manifest missing")).toBeInTheDocument();
    vi.mocked(api.plugins).mockResolvedValueOnce({ plugins: [alpha] });
    fireEvent.click(screen.getByRole("button", { name: /إعادة/ }));
    expect(await screen.findByRole("heading", { name: "Alpha Plugin" })).toBeInTheDocument();
    expect(api.plugins).toHaveBeenCalledTimes(2);
  });

  it("renders English labels", async () => {
    renderPanel("en");
    expect(await screen.findByRole("heading", { level: 1, name: "Plugins" })).toBeInTheDocument();
    const alphaCard = await waitFor(() => pluginCard("Alpha Plugin"));
    expect(within(alphaCard).getByText("Enabled")).toBeInTheDocument();
    expect(within(alphaCard).getByRole("switch", { name: /Disable: Alpha Plugin/ })).toBeInTheDocument();
  });
  it("installs a plugin only from a local folder/ZIP path, rejects remote URLs and shows raw errors", async () => {
    const gamma: PluginInfo = {
      id: "gamma", name: "Gamma Plugin", version: "1.0.0", description: "Local install.", enabled: false, last_error: null,
    };
    vi.mocked(api.installPlugin).mockResolvedValue({ ok: true, plugin: gamma });
    renderPanel();
    await screen.findByRole("heading", { name: "Alpha Plugin" });

    fireEvent.click(screen.getByRole("button", { name: "تثبيت إضافة" }));
    let dialog = screen.getByRole("dialog", { name: "تثبيت إضافة من مسار محلي" });
    expect(within(dialog).getByText(/لا يُنزَّل أي شيء من الإنترنت/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "تثبيت" }));
    expect(within(dialog).getByText("أدخل مساراً محلياً.")).toBeInTheDocument();
    expect(api.installPlugin).not.toHaveBeenCalled();

    fireEvent.change(within(dialog).getByLabelText("مسار المجلد أو ZIP"), { target: { value: "https://example.com/plugin.zip" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "تثبيت" }));
    expect(within(dialog).getByText("لا يُقبل رابط إنترنت؛ يجب أن يكون مساراً محلياً.")).toBeInTheDocument();
    expect(api.installPlugin).not.toHaveBeenCalled();

    fireEvent.change(within(dialog).getByLabelText("مسار المجلد أو ZIP"), { target: { value: "C:\\plugins\\gamma" } });
    fireEvent.click(within(dialog).getByLabelText("استبدال إضافة موجودة بنفس المعرّف"));
    fireEvent.click(within(dialog).getByRole("button", { name: "تثبيت" }));
    await waitFor(() => expect(api.installPlugin).toHaveBeenCalledWith("C:\\plugins\\gamma", true));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByRole("heading", { name: "Gamma Plugin" })).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("تم تثبيت الإضافة.");

    vi.mocked(api.installPlugin).mockRejectedValueOnce(new Error("invalid plugin manifest: name is required"));
    fireEvent.click(screen.getByRole("button", { name: "تثبيت إضافة" }));
    dialog = screen.getByRole("dialog", { name: "تثبيت إضافة من مسار محلي" });
    fireEvent.change(within(dialog).getByLabelText("مسار المجلد أو ZIP"), { target: { value: "/tmp/bad-plugin" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "تثبيت" }));
    expect(await within(dialog).findByText("invalid plugin manifest: name is required")).toBeInTheDocument();
    expect(within(dialog).getByText("تعذّر تثبيت الإضافة")).toBeInTheDocument();
    expect(dialog).toBeInTheDocument();
  });

  it("installs from an uploaded ZIP file by uploading it first and rejecting non-ZIP or empty selection", async () => {
    const zipped: PluginInfo = {
      id: "zipped", name: "Zipped Plugin", version: "2.0.0", description: "From zip.", enabled: false, last_error: null,
    };
    const file = new File([new Uint8Array([80, 75, 3, 4])], "zipped.zip", { type: "application/zip" });
    vi.mocked(api.upload).mockResolvedValue({ name: "zipped.zip", path: "E:\\ws\\uploads\\zipped.zip", relative_path: "uploads/zipped.zip", size: 4 });
    vi.mocked(api.installPlugin).mockResolvedValue({ ok: true, plugin: zipped });
    renderPanel();
    await screen.findByRole("heading", { name: "Alpha Plugin" });
    fireEvent.click(screen.getByRole("button", { name: "تثبيت إضافة" }));
    const dialog = screen.getByRole("dialog", { name: "تثبيت إضافة من مسار محلي" });
    fireEvent.click(within(dialog).getByRole("button", { name: "رفع ملف ZIP" }));
    expect(within(dialog).queryByLabelText("مسار المجلد أو ZIP")).not.toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "تثبيت" }));
    expect(within(dialog).getByText("اختر ملف ZIP أولاً.")).toBeInTheDocument();
    expect(api.upload).not.toHaveBeenCalled();

    const badFile = new File(["hello"], "notes.txt", { type: "text/plain" });
    fireEvent.change(within(dialog).getByLabelText("ملف الإضافة (ZIP)"), { target: { files: [badFile] } });
    fireEvent.click(within(dialog).getByRole("button", { name: "تثبيت" }));
    expect(within(dialog).getByText("اختر ملف ZIP صالحاً (الامتداد .zip).")).toBeInTheDocument();
    expect(api.upload).not.toHaveBeenCalled();

    fireEvent.change(within(dialog).getByLabelText("ملف الإضافة (ZIP)"), { target: { files: [file] } });
    expect(within(dialog).getByText(/uploads/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "تثبيت" }));
    await waitFor(() => expect(api.upload).toHaveBeenCalledWith(file));
    await waitFor(() => expect(api.installPlugin).toHaveBeenCalledWith("E:\\ws\\uploads\\zipped.zip", false));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByRole("heading", { name: "Zipped Plugin" })).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("تم تثبيت الإضافة.");
  });

  it("uninstalls a plugin only after an in-UI confirmation and keeps raw errors in the dialog", async () => {
    vi.mocked(api.uninstallPlugin).mockRejectedValueOnce(new Error("plugin is in use"));
    renderPanel();
    const alphaCard = await waitFor(() => pluginCard("Alpha Plugin"));
    fireEvent.click(within(alphaCard).getByRole("button", { name: "إزالة الإضافة: Alpha Plugin" }));
    let dialog = screen.getByRole("dialog", { name: "إزالة الإضافة؟" });
    expect(within(dialog).getByText(/ستُزال ملفات الإضافة من مجلد الإضافات نهائياً/)).toBeInTheDocument();
    expect(within(dialog).getByText("Alpha Plugin")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "إزالة الإضافة" }));
    expect(await within(dialog).findByText("plugin is in use")).toBeInTheDocument();
    expect(within(dialog).getByText("تعذّر إزالة الإضافة")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Alpha Plugin" })).toBeInTheDocument();

    vi.mocked(api.uninstallPlugin).mockResolvedValueOnce({ ok: true, deleted: true, id: "alpha" });
    fireEvent.click(within(dialog).getByRole("button", { name: "إزالة الإضافة" }));
    await waitFor(() => expect(api.uninstallPlugin).toHaveBeenCalledWith("alpha"));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.queryByRole("heading", { name: "Alpha Plugin" })).not.toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("أُزيلت الإضافة.");
  });

});
