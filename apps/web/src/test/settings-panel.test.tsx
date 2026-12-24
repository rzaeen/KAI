import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
  language: "ar",
  theme: "dark",
  accent: "cyan",
  font_scale: "medium",
  sidebar_density: "comfortable",
  reduce_motion: false,
  auto_approve: [],
  allowed_roots: [],
  max_steps: 12,
  max_seconds: 180,
  max_tool_calls: 24,
  max_tokens: 60000,
  temperature: 0.7,
  max_output_tokens: 2048,
  max_context_tokens: 24000,
};

const system = {
  os: "Windows",
  os_release: "11",
  python: "3.12.4",
  cpu_count: 8,
  ram: { percent: 42 },
  disk: { free_gb: 120 },
  tools: 5,
  skills: 3,
  memory_stats: { sessions: 4, memories: 6 },
  kai_version: "0.1.0",
} as unknown as SystemInfo;

const defaultAppearance = {
  theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable", reduce_motion: false,
} as const;

const originalMatchMedia = window.matchMedia;

function setMatchMedia(value: unknown) {
  Object.defineProperty(window, "matchMedia", { value, configurable: true, writable: true });
}

function mockMatchMedia(initialDark: boolean) {
  let matches = initialDark;
  const listeners = new Set<(event: MediaQueryListEvent) => void>();
  const mql = {
    get matches() { return matches; },
    media: "(prefers-color-scheme: dark)",
    onchange: null,
    addEventListener: vi.fn((_type: string, listener: (event: MediaQueryListEvent) => void) => { listeners.add(listener); }),
    removeEventListener: vi.fn((_type: string, listener: (event: MediaQueryListEvent) => void) => { listeners.delete(listener); }),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  };
  const fn = vi.fn(() => mql as unknown as MediaQueryList);
  setMatchMedia(fn);
  return {
    fn,
    listeners,
    setDark(next: boolean) {
      matches = next;
      for (const listener of Array.from(listeners)) {
        listener({ matches: next, media: mql.media } as MediaQueryListEvent);
      }
    },
  };
}

function renderPanel(props: Partial<React.ComponentProps<typeof SettingsPanel>> = {}, initialLang: "ar" | "en" = "ar") {
  const view = render(
    <I18nProvider initialLang={initialLang}>
      <SettingsPanel
        settings={baseSettings}
        system={system}
        workspace={"E:\\KAI\\workspace"}
        dataDir={"E:\\KAI\\data"}
        onSaved={onSaved}
        notify={notify}
        {...props}
      />
    </I18nProvider>,
  );
  return view;
}

function openTab(name: RegExp | string) {
  fireEvent.click(screen.getByRole("tab", { name }));
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(api.updateSettings).mockReset();
  vi.mocked(api.updateSettings).mockImplementation(async (patch) => ({
    settings: { ...baseSettings, ...patch } as Settings,
  }));
  applyAppearance(defaultAppearance);
  document.documentElement.dir = "rtl";
  setMatchMedia(originalMatchMedia);
});

afterEach(() => {
  applyAppearance(defaultAppearance);
  if (originalMatchMedia === undefined) {
    setMatchMedia(undefined);
  } else {
    setMatchMedia(originalMatchMedia);
  }
  vi.restoreAllMocks();
});

describe("SettingsPanel groups and existing fields", () => {
  it("renders accessible grouped tabs, health stats and existing agent/security/data fields", () => {
    renderPanel();

    const tablist = screen.getByRole("tablist", { name: "أقسام الإعدادات" });
    expect(within(tablist).getAllByRole("tab")).toHaveLength(9);
    expect(within(tablist).getByRole("tab", { name: /عام/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("صحة النظام")).toBeInTheDocument();
    expect(screen.getByText("42%")).toBeInTheDocument();
    expect(screen.getByText("120 GB")).toBeInTheDocument();

    fireEvent.keyDown(tablist, { key: "ArrowDown" });
    const appearanceTab = within(tablist).getByRole("tab", { name: /المظهر/ });
    expect(appearanceTab).toHaveAttribute("aria-selected", "true");
    expect(appearanceTab).toHaveFocus();
    expect(screen.getByRole("heading", { level: 2, name: "المظهر" })).toBeInTheDocument();

    openTab(/الوكيل/);
    expect((screen.getByLabelText("أقصى عدد خطوات") as HTMLInputElement).value).toBe("12");
    expect((screen.getByLabelText("درجة الإبداع (temperature)") as HTMLInputElement).value).toBe("0.7");

    openTab(/الأمان/);
    expect(screen.getByRole("switch", { name: /موافقة تلقائية على: عمليات الكتابة/ })).toHaveAttribute("aria-checked", "false");
    expect(screen.getByRole("switch", { name: /موافقة تلقائية على: تشغيل الأوامر/ })).toHaveAttribute("aria-checked", "false");
    expect(screen.getAllByText(/العمليات الخطرة تطلب موافقة دائماً/).length).toBeGreaterThan(0);

    openTab(/البيانات/);
    expect(screen.getByText("E:\\KAI\\workspace")).toBeInTheDocument();
    expect(screen.getByText("E:\\KAI\\data")).toBeInTheDocument();
    expect(screen.getByText("3.12.4")).toBeInTheDocument();

    openTab(/حول/);
    expect(screen.getByText("KAI · كاي")).toBeInTheDocument();
    expect(screen.getByText("Apache-2.0")).toBeInTheDocument();
    expect(screen.getByText("v0.1.0")).toBeInTheDocument();
  });

  it("filters sections with settings search and shows an empty state", () => {
    renderPanel();
    const search = screen.getByRole("searchbox", { name: "ابحث في أقسام الإعدادات…" });
    fireEvent.change(search, { target: { value: "أكسنت" } });
    expect(screen.getAllByRole("tab")).toHaveLength(1);
    expect(screen.getByRole("heading", { level: 2, name: "المظهر" })).toBeInTheDocument();

    fireEvent.change(search, { target: { value: "zzz-nothing" } });
    expect(screen.queryAllByRole("tab")).toHaveLength(0);
    expect(screen.getByText("لا توجد أقسام مطابقة")).toBeInTheDocument();

    fireEvent.change(search, { target: { value: "" } });
    expect(screen.getAllByRole("tab")).toHaveLength(9);
  });

  it("keeps numeric validation and saves existing security and agent fields", async () => {
    renderPanel();
    openTab(/الوكيل/);
    const maxSteps = screen.getByLabelText("أقصى عدد خطوات") as HTMLInputElement;
    fireEvent.change(maxSteps, { target: { value: "0" } });
    expect(maxSteps).toHaveAttribute("aria-invalid", "true");
    expect(screen.getAllByText("أدخل قيمة صحيحة ضمن الحدود المسموحة").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "حفظ" })).toBeDisabled();

    fireEvent.change(maxSteps, { target: { value: "20" } });
    expect(maxSteps).toHaveAttribute("aria-invalid", "false");
    openTab(/الأمان/);
    fireEvent.click(screen.getByRole("switch", { name: /موافقة تلقائية على: عمليات الكتابة/ }));
    expect(screen.getByRole("switch", { name: /موافقة تلقائية على: عمليات الكتابة/ })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByText("مفعّل")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(api.updateSettings).toHaveBeenCalledTimes(1));
    expect(api.updateSettings).toHaveBeenCalledWith(expect.objectContaining({
      max_steps: 20,
      max_seconds: 180,
      max_tool_calls: 24,
      temperature: 0.7,
      auto_approve: ["write"],
    }));
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
    expect(notify).toHaveBeenCalledWith("تم الحفظ");
  });
});

describe("SettingsPanel appearance", () => {
  it("applies theme, accent, font scale, density and reduce motion instantly and saves them", async () => {
    renderPanel();
    openTab(/المظهر/);

    expect(screen.getByRole("radio", { name: "داكن" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "سماوي" })).toBeChecked();
    fireEvent.click(screen.getByRole("radio", { name: "فاتح" }));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(document.documentElement.dataset.themePreference).toBe("light");

    fireEvent.click(screen.getByRole("radio", { name: "أزرق" }));
    expect(document.documentElement.dataset.accent).toBe("azure");

    fireEvent.click(screen.getByRole("radio", { name: "كبير" }));
    expect(document.documentElement.dataset.fontScale).toBe("large");

    fireEvent.click(screen.getByRole("radio", { name: "مضغوط" }));
    expect(document.documentElement.dataset.sidebarDensity).toBe("compact");

    fireEvent.click(screen.getByRole("switch", { name: "تقليل الحركة" }));
    expect(document.documentElement.dataset.reduceMotion).toBe("true");
    expect(screen.getByText("مفعّل")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(api.updateSettings).toHaveBeenCalledTimes(1));
    expect(api.updateSettings).toHaveBeenCalledWith(expect.objectContaining({
      language: "ar",
      theme: "light",
      accent: "azure",
      font_scale: "large",
      sidebar_density: "compact",
      reduce_motion: true,
    }));
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
    expect(onSaved.mock.calls[0][0]).toMatchObject({
      theme: "light", accent: "azure", font_scale: "large", sidebar_density: "compact", reduce_motion: true,
    });
    expect(notify).toHaveBeenCalledWith("تم الحفظ");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(document.documentElement.dataset.accent).toBe("azure");
  });

  it("follows prefers-color-scheme in System mode and updates live when the OS preference changes", () => {
    const media = mockMatchMedia(false);
    renderPanel();
    openTab(/المظهر/);

    fireEvent.click(screen.getByRole("radio", { name: "النظام" }));
    expect(document.documentElement.dataset.themePreference).toBe("system");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(media.fn).toHaveBeenCalledWith("(prefers-color-scheme: dark)");
    expect(media.listeners.size).toBe(1);

    media.setDark(true);
    expect(document.documentElement.dataset.theme).toBe("dark");

    media.setDark(false);
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("restores saved appearance with Discard changes and when leaving without saving", () => {
    const view = renderPanel();
    openTab(/المظهر/);
    fireEvent.click(screen.getByRole("radio", { name: "فاتح" }));
    fireEvent.click(screen.getByRole("radio", { name: "زمردي" }));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(document.documentElement.dataset.accent).toBe("emerald");

    fireEvent.click(screen.getByRole("button", { name: "تراجع عن التغييرات" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.dataset.accent).toBe("cyan");
    expect(screen.getByRole("radio", { name: "داكن" })).toBeChecked();
    expect(api.updateSettings).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("radio", { name: "كهرماني" }));
    expect(document.documentElement.dataset.accent).toBe("amber");
    view.unmount();
    expect(document.documentElement.dataset.accent).toBe("cyan");
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("rolls back appearance and draft when saving fails and shows the raw server error", async () => {
    vi.mocked(api.updateSettings).mockRejectedValue(new Error("disk full while saving settings"));
    renderPanel();
    openTab(/المظهر/);
    fireEvent.click(screen.getByRole("radio", { name: "فاتح" }));
    fireEvent.click(screen.getByRole("radio", { name: "زمردي" }));
    fireEvent.click(screen.getByRole("radio", { name: "كبير" }));
    fireEvent.click(screen.getByRole("radio", { name: "مضغوط" }));
    fireEvent.click(screen.getByRole("switch", { name: "تقليل الحركة" }));
    expect(document.documentElement.dataset.theme).toBe("light");

    fireEvent.click(screen.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(notify).toHaveBeenCalledWith("disk full while saving settings", true));

    expect(onSaved).not.toHaveBeenCalled();
    expect(await screen.findByText("disk full while saving settings")).toBeInTheDocument();
    expect(screen.getByText("تعذّر حفظ الإعدادات")).toBeInTheDocument();
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.dataset.accent).toBe("cyan");
    expect(document.documentElement.dataset.fontScale).toBe("medium");
    expect(document.documentElement.dataset.sidebarDensity).toBe("comfortable");
    expect(document.documentElement.dataset.reduceMotion).toBe("false");
    expect(screen.getByRole("radio", { name: "داكن" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "سماوي" })).toBeChecked();
  });

  it("selects System in English with light preview cards and saves the system theme", async () => {
    const media = mockMatchMedia(true);
    renderPanel({}, "en");
    expect(document.documentElement.dir).toBe("ltr");
    fireEvent.click(screen.getByRole("tab", { name: /Appearance/ }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    fireEvent.click(screen.getByRole("radio", { name: "System" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.dataset.themePreference).toBe("system");
    media.setDark(false);
    expect(document.documentElement.dataset.theme).toBe("light");

    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.updateSettings).toHaveBeenCalledWith(expect.objectContaining({ theme: "system" })));
    expect(notify).toHaveBeenCalledWith("Saved");
  });
});

describe("SettingsPanel shortcuts", () => {
  it("lists all keyboard shortcuts with LTR key caps and preserves labels in Arabic", () => {
    renderPanel({ group: "shortcuts" });
    expect(document.documentElement.dir).toBe("rtl");
    expect(screen.getByRole("heading", { level: 2, name: "اختصارات لوحة المفاتيح" })).toBeInTheDocument();
    for (const title of ["محادثة جديدة", "لوحة الأوامر", "فتح الإعدادات", "طي أو توسيع الشريط الجانبي", "إيقاف أو إغلاق"]) {
      expect(screen.getByText(title)).toBeInTheDocument();
    }
    expect(screen.getAllByText("Ctrl/Cmd")).toHaveLength(4);
    for (const key of ["N", "K", ",", "B", "Esc"]) {
      expect(screen.getByText(key)).toBeInTheDocument();
    }
    const keysGroup = screen.getByLabelText("Ctrl/Cmd+N");
    expect(keysGroup).toHaveAttribute("dir", "ltr");
    expect(keysGroup).toHaveClass("shortcut-keys");
  });

  it("shows the shortcuts section in English LTR", () => {
    renderPanel({ group: "shortcuts" }, "en");
    expect(document.documentElement.dir).toBe("ltr");
    expect(screen.getByRole("heading", { level: 2, name: "Keyboard shortcuts" })).toBeInTheDocument();
    expect(screen.getByText("New chat")).toBeInTheDocument();
    expect(screen.getByText("Command palette")).toBeInTheDocument();
    expect(screen.getByLabelText("Ctrl/Cmd+K")).toHaveAttribute("dir", "ltr");
  });
  it("opens the design system from the About tab via a small button", () => {
    const onOpenDesign = vi.fn();
    renderPanel({ group: "about", onOpenDesign });
    const button = screen.getByRole("button", { name: /فتح نظام التصميم/ });
    expect(button).toBeEnabled();
    fireEvent.click(button);
    expect(onOpenDesign).toHaveBeenCalledTimes(1);
  });

});
