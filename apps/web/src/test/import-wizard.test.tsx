import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import ImportWizard from "../panels/ImportWizard";
import { api } from "../api";
import type { ImportApplyResponse, ImportPreviewResponse, ImportSourcesResponse } from "../types";

vi.mock("../api", () => ({
  api: {
    importSources: vi.fn(),
    importPreview: vi.fn(),
    importApply: vi.fn(),
  },
}));

const sourcesResponse: ImportSourcesResponse = {
  sources: [
    {
      id: "openclaw", name: "OpenClaw", available: true, path: "C:\\Users\\kai\\.openclaw",
      summary: { memories: 4, skills: 2, settings: 5, instructions: true },
    },
    {
      id: "claude", name: "Claude", available: true, path: "/home/kai/.claude",
      summary: { memories: 1, skills: 0, settings: 2, instructions: false },
    },
    { id: "codex", name: "Codex", available: false, path: null },
    { id: "cursor", name: "Cursor", available: false, path: "C:\\Users\\kai\\.cursor" },
  ],
};

const previewResponse: ImportPreviewResponse = {
  source: "openclaw",
  items: { memories: 4, skills: 2, settings: 5, instructions: true },
  warnings: ["سيتم تحديث الإعدادات الموجودة."],
};

function renderWizard(overrides: Partial<React.ComponentProps<typeof ImportWizard>> = {}) {
  const onClose = vi.fn();
  const notify = vi.fn();
  const onApplied = vi.fn();
  const view = render(
    <I18nProvider initialLang="ar">
      <ImportWizard open onClose={onClose} notify={notify} onApplied={onApplied} {...overrides} />
    </I18nProvider>,
  );
  return { ...view, onClose, notify, onApplied };
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(api.importSources).mockReset();
  vi.mocked(api.importPreview).mockReset();
  vi.mocked(api.importApply).mockReset();
});

afterEach(() => {
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
  vi.restoreAllMocks();
});

describe("ImportWizard", () => {
  it("loads sources with availability, paths and summaries, then previews the selected source only on request", async () => {
    let resolveSources!: (value: ImportSourcesResponse) => void;
    vi.mocked(api.importSources).mockReturnValue(new Promise((resolve) => { resolveSources = resolve; }));
    vi.mocked(api.importPreview).mockResolvedValue({
      ...previewResponse, source: "claude", items: { memories: 1, skills: 0, settings: 2, instructions: false },
      warnings: [],
    });
    renderWizard();

    const dialog = screen.getByRole("dialog", { name: "معالج الاستيراد" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(within(dialog).getByText("جارٍ البحث عن مصادر قابلة للاستيراد…")).toBeInTheDocument();

    await act(async () => { resolveSources(sourcesResponse); });
    const openclaw = await within(dialog).findByRole("radio", { name: /OpenClaw/ });
    expect(openclaw).toBeChecked();
    expect(within(dialog).getByText("C:\\Users\\kai\\.openclaw")).toBeInTheDocument();
    expect(within(dialog).getByText(/الذكريات: 4/)).toBeInTheDocument();
    expect(within(dialog).getByText(/التعليمات: نعم/)).toBeInTheDocument();
    expect(within(dialog).getByRole("radio", { name: /Codex/ })).toBeDisabled();
    expect(within(dialog).getByText("C:\\Users\\kai\\.cursor")).toBeInTheDocument();

    const claude = within(dialog).getByRole("radio", { name: /Claude/ });
    fireEvent.click(claude);
    expect(claude).toBeChecked();
    expect(api.importPreview).not.toHaveBeenCalled();
    expect(api.importApply).not.toHaveBeenCalled();

    fireEvent.click(within(dialog).getByRole("button", { name: "معاينة الاختيار" }));
    await waitFor(() => expect(api.importPreview).toHaveBeenCalledWith("claude"));
    expect(await within(dialog).findByText("معاينة الاستيراد")).toBeInTheDocument();
    expect(within(dialog).getByText("Claude")).toBeInTheDocument();
    expect(within(dialog).getByText("لا")).toBeInTheDocument();
    expect(within(dialog).getByText("لا توجد تحذيرات.")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: /متابعة إلى التأكيد/ })).toBeInTheDocument();
    expect(within(dialog).queryByRole("button", { name: "تأكيد الاستيراد" })).not.toBeInTheDocument();
    expect(api.importApply).not.toHaveBeenCalled();

    fireEvent.click(within(dialog).getByRole("button", { name: /العودة للمصادر/ }));
    expect(await within(dialog).findByRole("radio", { name: /OpenClaw/ })).toBeInTheDocument();
  });

  it("requires an explicit in-UI confirmation after preview, applies with confirm data, and never renders unknown imported fields", async () => {
    vi.mocked(api.importSources).mockResolvedValue(sourcesResponse);
    vi.mocked(api.importPreview).mockResolvedValue(previewResponse);
    let resolveApply!: (value: ImportApplyResponse) => void;
    vi.mocked(api.importApply).mockReturnValue(new Promise((resolve) => { resolveApply = resolve; }));
    const { notify, onApplied, onClose } = renderWizard();

    const dialog = screen.getByRole("dialog", { name: "معالج الاستيراد" });
    await within(dialog).findByRole("radio", { name: /OpenClaw/ });
    fireEvent.click(within(dialog).getByRole("button", { name: "معاينة الاختيار" }));
    expect(await within(dialog).findByText("سيتم تحديث الإعدادات الموجودة.")).toBeInTheDocument();
    expect(api.importApply).not.toHaveBeenCalled();

    fireEvent.click(within(dialog).getByRole("button", { name: /متابعة إلى التأكيد/ }));
    const warning = within(dialog).getByRole("alert");
    expect(warning).toHaveTextContent("سيعدّل هذا الاستيراد بيانات KAI");
    expect(api.importApply).not.toHaveBeenCalled();

    fireEvent.click(within(dialog).getByRole("button", { name: "تأكيد الاستيراد" }));
    await waitFor(() => expect(api.importApply).toHaveBeenCalledWith("openclaw"));
    const confirmButton = within(dialog).getByRole("button", { name: /جارٍ الاستيراد/ });
    expect(confirmButton).toBeDisabled();
    expect(confirmButton.querySelector(".spinner")).not.toBeNull();

    await act(async () => {
      resolveApply({
        imported: { memories: 4, skills: 2, settings: 5, instructions: true, secret_token: "SHOULD-NOT-RENDER" },
        skipped: ["عنصر قديم"],
        warnings: ["تحذير نهائي"],
      });
    });

    expect(await within(dialog).findByText("تم الاستيراد")).toBeInTheDocument();
    expect(within(dialog).getByText("تحذير نهائي")).toBeInTheDocument();
    expect(within(dialog).getByText("عنصر قديم")).toBeInTheDocument();
    expect(within(dialog).getAllByText("4").length).toBeGreaterThan(0);
    expect(within(dialog).queryByText(/SHOULD-NOT-RENDER/)).not.toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("تم الاستيراد بنجاح");
    expect(onApplied).toHaveBeenCalledWith(expect.objectContaining({
      imported: expect.objectContaining({ memories: 4 }),
    }));

    fireEvent.click(within(dialog).getByRole("button", { name: "إنهاء" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("shows raw source, preview and apply errors with real retry paths and keeps the wizard open", async () => {
    vi.mocked(api.importSources).mockRejectedValueOnce(new Error("sources offline"));
    renderWizard();
    const dialog = screen.getByRole("dialog", { name: "معالج الاستيراد" });

    expect(await within(dialog).findByText("sources offline")).toBeInTheDocument();
    expect(within(dialog).getByText("تعذّر تحميل مصادر الاستيراد")).toBeInTheDocument();
    vi.mocked(api.importSources).mockResolvedValueOnce({ sources: [] });
    fireEvent.click(within(dialog).getByRole("button", { name: /إعادة/ }));
    expect(await within(dialog).findByText("لم يُعثر على مصادر استيراد.")).toBeInTheDocument();
  });

  it("handles preview errors, apply errors and retries without losing the selected source or hiding raw details", async () => {
    vi.mocked(api.importSources).mockResolvedValue(sourcesResponse);
    vi.mocked(api.importPreview).mockRejectedValueOnce(new Error("preview exploded"));
    const { notify } = renderWizard();
    const dialog = screen.getByRole("dialog", { name: "معالج الاستيراد" });
    await within(dialog).findByRole("radio", { name: /OpenClaw/ });
    fireEvent.click(within(dialog).getByRole("button", { name: "معاينة الاختيار" }));
    expect(await within(dialog).findByText("preview exploded")).toBeInTheDocument();
    expect(api.importApply).not.toHaveBeenCalled();

    vi.mocked(api.importPreview).mockResolvedValueOnce(previewResponse);
    fireEvent.click(within(dialog).getByRole("button", { name: /إعادة المعاينة/ }));
    expect(await within(dialog).findByText("سيتم تحديث الإعدادات الموجودة.")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: /متابعة إلى التأكيد/ }));

    vi.mocked(api.importApply).mockRejectedValueOnce(new Error("apply denied by server"));
    fireEvent.click(within(dialog).getByRole("button", { name: "تأكيد الاستيراد" }));
    expect(await within(dialog).findByText("apply denied by server")).toBeInTheDocument();
    expect(within(dialog).getByText("فشل الاستيراد")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("apply denied by server", true);

    vi.mocked(api.importApply).mockResolvedValueOnce({
      imported: { memories: 1, skills: 0, settings: 0, instructions: false }, skipped: [], warnings: [],
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "تأكيد الاستيراد" }));
    expect(await within(dialog).findByText("لم يُتجاوز أي عنصر.")).toBeInTheDocument();
    expect(api.importApply).toHaveBeenCalledTimes(2);
  });

  it("also speaks the live backend shape with root paths, array previews and an integer imported total", async () => {
    vi.mocked(api.importSources).mockResolvedValue({
      sources: [
        { id: "openclaw", name: "OpenClaw", available: true, path: null, root: "C:\\KAI\\data\\imports\\openclaw", description: "بيانات OpenClaw المحلية." },
      ] as ImportSourcesResponse["sources"],
    });
    vi.mocked(api.importPreview).mockResolvedValue({
      source: "openclaw",
      memories: [{ content: "a", origin: "notes.md" }, { content: "b", origin: "notes.md" }],
      skills: [{ name: "s1", origin: "s1/SKILL.md" }],
      counts: { memories: 2, skills: 1, skipped: 4 },
      warnings: ["import file limit reached; remaining files were skipped"],
    } as unknown as ImportPreviewResponse);
    vi.mocked(api.importApply).mockResolvedValue({
      imported: 5, skipped: 2, warnings: ["memory skipped (ValueError)"],
    } as unknown as ImportApplyResponse);
    renderWizard();
    const dialog = screen.getByRole("dialog", { name: "معالج الاستيراد" });
    expect(await within(dialog).findByText("C:\\KAI\\data\\imports\\openclaw")).toBeInTheDocument();
    expect(within(dialog).getByText("بيانات OpenClaw المحلية.")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "معاينة الاختيار" }));
    expect(await within(dialog).findByText("import file limit reached; remaining files were skipped")).toBeInTheDocument();
    const countGrid = dialog.querySelector(".import-count-grid") as HTMLElement;
    expect(within(countGrid).getByText("2")).toBeInTheDocument();
    expect(within(countGrid).getByText("1")).toBeInTheDocument();
    expect(within(countGrid).getAllByText("—")).toHaveLength(2);
    fireEvent.click(within(dialog).getByRole("button", { name: /متابعة إلى التأكيد/ }));
    fireEvent.click(within(dialog).getByRole("button", { name: "تأكيد الاستيراد" }));
    expect(await within(dialog).findByText("إجمالي العناصر المستوردة")).toBeInTheDocument();
    expect(within(dialog).getByText("5")).toBeInTheDocument();
    expect(within(dialog).getByText("عدد العناصر المتجاوزة: 2")).toBeInTheDocument();
    expect(within(dialog).getByText("memory skipped (ValueError)")).toBeInTheDocument();
  });

  it("shows Wave C settings/instructions preview items and sends overwrite only when explicitly enabled", async () => {
    vi.mocked(api.importSources).mockResolvedValue(sourcesResponse);
    vi.mocked(api.importPreview).mockResolvedValue({
      source: "openclaw",
      memories: [{ content: "a", origin: "notes.md" }],
      skills: [],
      settings: { theme: "dark", accent: "cyan" },
      instructions: ["AGENTS.md"],
      counts: { memories: 1, skills: 0, settings: 2, instructions: 1, skipped: 0 },
      warnings: [],
    } as unknown as ImportPreviewResponse);
    vi.mocked(api.importApply).mockResolvedValue({ imported: 4, skipped: 0, warnings: [] } as unknown as ImportApplyResponse);
    renderWizard();
    const dialog = screen.getByRole("dialog", { name: "معالج الاستيراد" });
    await within(dialog).findByRole("radio", { name: /OpenClaw/ });
    fireEvent.click(within(dialog).getByRole("button", { name: "معاينة الاختيار" }));
    expect(await within(dialog).findByRole("button", { name: /متابعة إلى التأكيد/ })).toBeInTheDocument();
    const grid = dialog.querySelector(".import-count-grid") as HTMLElement;
    expect(within(grid).getByText("2")).toBeInTheDocument();
    expect(within(grid).getAllByText("1")).toHaveLength(2);
    expect(within(grid).getByText("0")).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: /متابعة إلى التأكيد/ }));
    const overwrite = within(dialog).getByLabelText("السماح باستبدال AGENTS.md الموجود");
    expect(overwrite).not.toBeChecked();
    expect(within(dialog).getByText(/AGENTS\.md\.bak/)).toBeInTheDocument();
    fireEvent.click(overwrite);
    expect(overwrite).toBeChecked();
    fireEvent.click(within(dialog).getByRole("button", { name: "تأكيد الاستيراد" }));
    await waitFor(() => expect(api.importApply).toHaveBeenCalledWith("openclaw", true));
    expect(await within(dialog).findByText("إجمالي العناصر المستوردة")).toBeInTheDocument();
  });

  it("renders English labels for the wizard", async () => {
    vi.mocked(api.importSources).mockResolvedValue(sourcesResponse);
    render(
      <I18nProvider initialLang="en">
        <ImportWizard open onClose={vi.fn()} notify={vi.fn()} />
      </I18nProvider>,
    );
    const dialog = screen.getByRole("dialog", { name: "Import wizard" });
    expect(await within(dialog).findByRole("radio", { name: /OpenClaw/ })).toBeChecked();
    expect(within(dialog).getByRole("button", { name: "Preview selection" })).toBeInTheDocument();
    expect(within(dialog).getByText("Choose source")).toBeInTheDocument();
  });
});
