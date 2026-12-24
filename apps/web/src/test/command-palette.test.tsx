import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { BookOpen, MessageSquarePlus, Sun } from "lucide-react";
import { I18nProvider } from "../i18n";
import CommandPalette, { type CommandAction } from "../components/CommandPalette";
import App from "../App";
import { api } from "../api";
import { applyAppearance } from "../lib/appearance";
import type { BotInfo, BotsResponse, ModelsResponse, Settings, SystemInfo } from "../types";

vi.mock("../api", () => ({
  api: {
    health: vi.fn(),
    system: vi.fn(),
    sessions: vi.fn(),
    settings: vi.fn(),
    models: vi.fn(),
    bots: vi.fn(),
    skills: vi.fn(),
    createSession: vi.fn(),
    updateSettings: vi.fn(),
    importSources: vi.fn(),
    importPreview: vi.fn(),
    importApply: vi.fn(),
    insights: vi.fn(),
    plugins: vi.fn(),
    enablePlugin: vi.fn(),
    disablePlugin: vi.fn(),
    learningStatus: vi.fn(),
    skillDrafts: vi.fn(),
    approveSkillDraft: vi.fn(),
    refuseSkillDraft: vi.fn(),
    memoryReviews: vi.fn(),
    admitMemoryReview: vi.fn(),
    refuseMemoryReview: vi.fn(),
    providersStatus: vi.fn(),
    addProviderKey: vi.fn(),
    removeProviderKey: vi.fn(),
  },
  wsUrl: (path: string) => `ws://test${path}`,
}));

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

const defaultBot: BotInfo = {
  id: "default", slug: "default", name: "KAI", title: "", description: "", avatar: "", persona: "",
  provider: null, model: null, skill_names: [], disabled_skills: [], allowed_tools: null,
  workspace_subdir: null, language: "ar", approval_policy: "inherit", channels: [],
  is_default: true, created_at: 1, updated_at: 1,
};

class FakeWebSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSING = 2;
  static readonly CLOSED = 3;
  readyState = FakeWebSocket.CONNECTING;
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  constructor(public url: string) { /* no network */ }
  send() { /* ignore */ }
  close() {
    if (this.readyState === FakeWebSocket.CLOSED) return;
    this.readyState = FakeWebSocket.CLOSED;
    this.onclose?.();
  }
}

function renderPalette(open: boolean, actions: CommandAction[], onClose = vi.fn()) {
  const view = render(
    <I18nProvider initialLang="ar">
      <CommandPalette open={open} onClose={onClose} actions={actions} />
    </I18nProvider>,
  );
  return { ...view, onClose };
}

function makeActions(overrides: Partial<Record<"newChat" | "skills" | "theme", () => boolean | void>> = {}) {
  const onNew = vi.fn(overrides.newChat || (() => true));
  const onSkills = vi.fn(overrides.skills || (() => true));
  const onTheme = vi.fn(overrides.theme || (() => true));
  const actions: CommandAction[] = [
    {
      id: "new-chat", group: "إجراءات عامة", icon: MessageSquarePlus,
      label: "محادثة جديدة", description: "بدء محادثة فارغة", keywords: "new chat محادثة",
      onRun: onNew,
    },
    {
      id: "open-skills", group: "اللوحات", icon: BookOpen,
      label: "فتح المهارات", keywords: "skills skills-panel المهارات",
      onRun: onSkills,
    },
    {
      id: "toggle-theme", group: "المظهر واللغة", icon: Sun,
      label: "التبديل إلى الوضع الفاتح", description: "تبديل السمة", keywords: "theme light dark",
      onRun: onTheme,
    },
  ];
  return { actions, onNew, onSkills, onTheme };
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(api.health).mockResolvedValue({ status: "ok", version: "0.1.0" });
  vi.mocked(api.system).mockResolvedValue({ kai_version: "0.1.0" } as SystemInfo);
  vi.mocked(api.sessions).mockResolvedValue({ sessions: [] });
  vi.mocked(api.settings).mockResolvedValue({ settings: baseSettings, workspace: "", data_dir: "" });
  vi.mocked(api.models).mockResolvedValue({
    models: [], errors: [], active: { provider: "", model: "" }, providers: [],
  } as ModelsResponse);
  vi.mocked(api.bots).mockResolvedValue({ bots: [defaultBot], templates: [], default_bot_id: "default" } as BotsResponse);
  vi.mocked(api.updateSettings).mockImplementation(async (patch) => ({
    settings: { ...baseSettings, ...patch } as Settings,
  }));
  vi.mocked(api.insights).mockResolvedValue({
    days: 7,
    totals: { runs: 0, tokens: 0, prompt_tokens: 0, completion_tokens: 0, known_cost_usd: 0, unknown_cost_runs: 0 },
    by_day: [], by_model: [], by_tool: [],
  });
  vi.mocked(api.plugins).mockResolvedValue({ plugins: [] });
  vi.mocked(api.importSources).mockResolvedValue({ sources: [] });
  vi.mocked(api.importPreview).mockResolvedValue({ source: "openclaw", items: {}, warnings: [] });
  vi.mocked(api.importApply).mockResolvedValue({ imported: {}, skipped: [], warnings: [] });
  vi.mocked(api.learningStatus).mockResolvedValue({
    learning_loop_enabled: false, memory_nudges: false, session_summaries: false,
    pending_memory_reviews: 0, pending_skill_drafts: 0,
  });
  vi.mocked(api.skillDrafts).mockResolvedValue({ drafts: [] });
  vi.mocked(api.memoryReviews).mockResolvedValue({ reviews: [] });
  vi.mocked(api.providersStatus).mockResolvedValue({ providers: [] });
  applyAppearance(baseSettings);
  vi.stubGlobal("WebSocket", FakeWebSocket);
});

afterEach(() => {
  vi.unstubAllGlobals();
  act(() => {
    applyAppearance({ theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable", reduce_motion: false });
  });
  vi.restoreAllMocks();
});

describe("CommandPalette component", () => {
  it("renders an accessible combobox/listbox, focuses search and supports arrow/Home/End navigation", () => {
    const { actions, onSkills } = makeActions();
    const { onClose, rerender } = renderPalette(true, actions);
    void rerender;

    const dialog = screen.getByRole("dialog", { name: "لوحة الأوامر" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    const input = within(dialog).getByRole("combobox", { name: "ابحث عن إجراء…" });
    expect(input).toHaveFocus();
    expect(input).toHaveAttribute("aria-expanded", "true");
    const listboxId = input.getAttribute("aria-controls");
    expect(listboxId).toBeTruthy();
    const listbox = document.getElementById(listboxId as string);
    expect(listbox).toHaveAttribute("role", "listbox");
    expect(within(dialog).getAllByRole("option")).toHaveLength(3);

    const options = within(dialog).getAllByRole("option");
    expect(options[0]).toHaveAttribute("aria-selected", "true");
    expect(input.getAttribute("aria-activedescendant")).toBe(options[0].id);

    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(within(dialog).getAllByRole("option")[1]).toHaveAttribute("aria-selected", "true");
    expect(input.getAttribute("aria-activedescendant")).toBe(within(dialog).getAllByRole("option")[1].id);

    fireEvent.keyDown(input, { key: "End" });
    expect(within(dialog).getAllByRole("option")[2]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(input, { key: "Home" });
    expect(within(dialog).getAllByRole("option")[0]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(input, { key: "ArrowUp" });
    expect(within(dialog).getAllByRole("option")[2]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(input, { key: "Home" });
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(within(dialog).getAllByRole("option")[1]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onSkills).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("searches in Arabic and English keywords, runs clicked options and shows an empty state", () => {
    const { actions, onNew, onTheme, onSkills } = makeActions();
    const { onClose } = renderPalette(true, actions);
    const dialog = screen.getByRole("dialog", { name: "لوحة الأوامر" });
    const input = within(dialog).getByRole("combobox");

    fireEvent.change(input, { target: { value: "skills" } });
    expect(within(dialog).getAllByRole("option")).toHaveLength(1);
    fireEvent.click(within(dialog).getByRole("option", { name: /فتح المهارات/ }));
    expect(onSkills).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(1);

    fireEvent.change(input, { target: { value: "الوضع الفاتح" } });
    expect(within(dialog).getAllByRole("option")).toHaveLength(1);
    fireEvent.click(within(dialog).getByRole("option", { name: /التبديل إلى الوضع الفاتح/ }));
    expect(onTheme).toHaveBeenCalledTimes(1);

    fireEvent.change(input, { target: { value: "new chat" } });
    expect(within(dialog).getAllByRole("option")).toHaveLength(1);
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onNew).toHaveBeenCalledTimes(1);

    fireEvent.change(input, { target: { value: "لا يوجد شيء" } });
    expect(within(dialog).queryAllByRole("option")).toHaveLength(0);
    expect(within(dialog).getByText("لا توجد أوامر مطابقة")).toBeInTheDocument();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onClose).toHaveBeenCalledTimes(3);
  });

  it("keeps the palette open when an action returns false and closes on Escape", () => {
    const { actions } = makeActions({ newChat: () => false });
    const { onClose } = renderPalette(true, actions);
    const dialog = screen.getByRole("dialog", { name: "لوحة الأوامر" });
    fireEvent.click(within(dialog).getByRole("option", { name: /محادثة جديدة/ }));
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("renders nothing while closed", () => {
    const { actions } = makeActions();
    renderPalette(false, actions);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("App command palette integration", () => {
  async function renderApp() {
    render(
      <I18nProvider initialLang="ar">
        <App />
      </I18nProvider>,
    );
    await screen.findByText("مرحباً، أنا كاي");
  }

  it("opens with Ctrl/Cmd+K, lists real actions, searches and navigates to the shortcuts section", async () => {
    await renderApp();

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const dialog = await screen.findByRole("dialog", { name: "لوحة الأوامر" });
    const input = within(dialog).getByRole("combobox", { name: "ابحث عن إجراء…" });
    expect(input).toHaveFocus();

    const options = within(dialog).getAllByRole("option");
    expect(options.length).toBe(26);
    for (const name of [
      /محادثة جديدة/, /فتح سجل المحادثات/, /فتح الغرف/, /فتح المعاينة/, /الطرفية/, /القياس/, /فتح التحليلات/, /فتح المهام/, /فتح الخطط/, /فتح المهارات/, /فتح البوتات/,
      /فتح الربط/, /فتح الذاكرة/, /فتح التعلم/, /فتح الوصول والوكلاء/, /فتح النماذج/, /فتح الأدوات/, /فتح الوسائط/, /فتح الإضافات/,
      /فتح الإعدادات/, /فتح نظام التصميم/,
      /اختصارات لوحة المفاتيح/, /تبديل اللغة/, /تبديل الوضع الداكن\/الفاتح/, /معالج الاستيراد/, /استيراد محادثة/,
    ]) {
      expect(within(dialog).getByRole("option", { name })).toBeInTheDocument();
    }

    fireEvent.change(input, { target: { value: "shortcuts" } });
    expect(within(dialog).getAllByRole("option")).toHaveLength(1);
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByRole("heading", { level: 2, name: "اختصارات لوحة المفاتيح" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /الاختصارات/ })).toHaveAttribute("aria-selected", "true");
  });

  it("opens with Cmd+K, executes the theme command and supports Ctrl+, for settings and Escape to close", async () => {
    await renderApp();

    fireEvent.keyDown(window, { key: "k", metaKey: true });
    let dialog = await screen.findByRole("dialog", { name: "لوحة الأوامر" });
    let input = within(dialog).getByRole("combobox");
    fireEvent.change(input, { target: { value: "الوضع الفاتح" } });
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() => expect(api.updateSettings).toHaveBeenCalledWith({ theme: "light" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("light"));

    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    expect(await screen.findByRole("heading", { level: 2, name: "اللغة" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /عام/ })).toHaveAttribute("aria-selected", "true");

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    dialog = await screen.findByRole("dialog", { name: "لوحة الأوامر" });
    input = within(dialog).getByRole("combobox");
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
  it("renders settings as a framed overlay with a close button and returns to the previous view", async () => {
    await renderApp();
    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    const frame = await screen.findByRole("region", { name: "الإعدادات" });
    expect(frame).toHaveClass("settings-frame");
    expect(within(frame).getByRole("button", { name: "إغلاق" })).toBeInTheDocument();
    expect(within(frame).getByRole("tab", { name: /عام/ })).toBeInTheDocument();

    fireEvent.click(within(frame).getByRole("button", { name: "إغلاق" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "الإعدادات" })).not.toBeInTheDocument());
    expect(screen.getByText("مرحباً، أنا كاي")).toBeInTheDocument();
  });

  it("opens the Design System from the command palette and from Settings About", async () => {
    await renderApp();
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    let dialog = await screen.findByRole("dialog", { name: "لوحة الأوامر" });
    let input = within(dialog).getByRole("combobox");
    fireEvent.change(input, { target: { value: "نظام التصميم" } });
    expect(within(dialog).getAllByRole("option")).toHaveLength(1);
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByRole("heading", { level: 1, name: "نظام التصميم" })).toBeInTheDocument();
    expect(screen.getAllByText("--kai-color-bg").length).toBeGreaterThanOrEqual(2);

    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    const frame = await screen.findByRole("region", { name: "الإعدادات" });
    fireEvent.click(within(frame).getByRole("tab", { name: /حول/ }));
    fireEvent.click(within(frame).getByRole("button", { name: /فتح نظام التصميم/ }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "الإعدادات" })).not.toBeInTheDocument());
    expect(screen.getByRole("heading", { level: 1, name: "نظام التصميم" })).toBeInTheDocument();
    dialog = screen.queryByRole("dialog", { name: "لوحة الأوامر" }) as HTMLElement;
    void dialog; void input;
  });

  it("opens Insights, Plugins and the Import wizard from the palette, Sidebar and Settings Data", async () => {
    await renderApp();

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    let dialog = await screen.findByRole("dialog", { name: "لوحة الأوامر" });
    let input = within(dialog).getByRole("combobox");
    fireEvent.change(input, { target: { value: "التحليلات" } });
    expect(within(dialog).getAllByRole("option")).toHaveLength(1);
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByRole("heading", { level: 1, name: "التحليلات" })).toBeInTheDocument();
    expect(api.insights).toHaveBeenCalledWith(7);

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    dialog = await screen.findByRole("dialog", { name: "لوحة الأوامر" });
    input = within(dialog).getByRole("combobox");
    fireEvent.change(input, { target: { value: "الإضافات" } });
    expect(within(dialog).getAllByRole("option")).toHaveLength(1);
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByRole("heading", { level: 1, name: "الإضافات" })).toBeInTheDocument();
    expect(api.plugins).toHaveBeenCalled();

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    dialog = await screen.findByRole("dialog", { name: "لوحة الأوامر" });
    input = within(dialog).getByRole("combobox");
    fireEvent.change(input, { target: { value: "معالج الاستيراد" } });
    expect(within(dialog).getAllByRole("option")).toHaveLength(1);
    fireEvent.keyDown(input, { key: "Enter" });
    const wizard = await screen.findByRole("dialog", { name: "معالج الاستيراد" });
    expect(wizard).toBeInTheDocument();
    await waitFor(() => expect(api.importSources).toHaveBeenCalled());
    fireEvent.click(within(wizard).getByRole("button", { name: "إغلاق" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "معالج الاستيراد" })).not.toBeInTheDocument());

    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    const frame = await screen.findByRole("region", { name: "الإعدادات" });
    fireEvent.click(within(frame).getByRole("tab", { name: /البيانات/ }));
    const openImport = within(frame).getByRole("button", { name: /فتح معالج الاستيراد/ });
    expect(openImport).toBeEnabled();
    fireEvent.click(openImport);
    expect(await screen.findByRole("dialog", { name: "معالج الاستيراد" })).toBeInTheDocument();
  });

  it("opens Learning and Access & agents from the palette", async () => {
    await renderApp();
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    let dialog = await screen.findByRole("dialog", { name: "لوحة الأوامر" });
    let input = within(dialog).getByRole("combobox");
    fireEvent.change(input, { target: { value: "التعلم" } });
    expect(within(dialog).getAllByRole("option")).toHaveLength(1);
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByRole("heading", { level: 1, name: "التعلم" })).toBeInTheDocument();
    expect(api.learningStatus).toHaveBeenCalled();
    expect(api.skillDrafts).toHaveBeenCalled();
    expect(api.memoryReviews).toHaveBeenCalledWith("deferred");

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    dialog = await screen.findByRole("dialog", { name: "لوحة الأوامر" });
    input = within(dialog).getByRole("combobox");
    fireEvent.change(input, { target: { value: "الوصول والوكلاء" } });
    expect(within(dialog).getAllByRole("option")).toHaveLength(1);
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByRole("heading", { level: 1, name: "الوصول والوكلاء" })).toBeInTheDocument();
    expect(await screen.findByRole("tab", { name: /الوكلاء الفرعيون/ })).toBeInTheDocument();
  });

});
