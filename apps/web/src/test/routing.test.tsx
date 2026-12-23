import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import SettingsPanel from "../panels/SettingsPanel";
import App from "../App";
import { api } from "../api";
import { applyAppearance } from "../lib/appearance";
import type {
  BotInfo, BotsResponse, ModelEntry, ModelsResponse, RoutePreviewResponse, Settings, SystemInfo,
} from "../types";

vi.mock("../api", () => ({
  api: {
    updateSettings: vi.fn(),
    models: vi.fn(),
    routePreview: vi.fn(),
    health: vi.fn(),
    system: vi.fn(),
    sessions: vi.fn(),
    settings: vi.fn(),
    bots: vi.fn(),
    skills: vi.fn(),
    createSession: vi.fn(),
  },
  wsUrl: (path: string) => `ws://test${path}`,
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
  routing_enabled: false,
  routing_chains: { chat: [], research: [], code: [], "tools-heavy": [], summarize: [] },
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

const modelEntries: ModelEntry[] = [
  { provider: "ollama", id: "qwen2.5:7b", label: "Qwen 2.5 7B", size: "", family: "", local: true, key: "ollama:qwen2.5:7b" },
  { provider: "openai", id: "gpt-4o-mini", label: "GPT-4o mini", size: "", family: "", local: false, key: "openai:gpt-4o-mini" },
];

const system = {
  os: "Windows", os_release: "11", python: "3.12.4", cpu_count: 8,
  ram: { percent: 42 }, disk: { free_gb: 120 }, tools: 5, skills: 3,
  memory_stats: { sessions: 4, memories: 6 }, kai_version: "0.1.0",
} as unknown as SystemInfo;

const defaultBot: BotInfo = {
  id: "default", slug: "default", name: "KAI", title: "", description: "", avatar: "", persona: "",
  provider: null, model: null, skill_names: [], disabled_skills: [], allowed_tools: null,
  workspace_subdir: null, language: "ar", approval_policy: "inherit", channels: [],
  is_default: true, created_at: 1, updated_at: 1,
};

const botsResponse: BotsResponse = { bots: [defaultBot], templates: [], default_bot_id: "default" };

class FakeWebSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSING = 2;
  static readonly CLOSED = 3;
  static instances: FakeWebSocket[] = [];
  readyState = FakeWebSocket.CONNECTING;
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  sent: string[] = [];
  constructor(public url: string) { FakeWebSocket.instances.push(this); }
  send(data: string) { this.sent.push(data); }
  close() {
    if (this.readyState === FakeWebSocket.CLOSED) return;
    this.readyState = FakeWebSocket.CLOSED;
    this.onclose?.();
  }
  open() {
    this.readyState = FakeWebSocket.OPEN;
    this.onopen?.();
  }
  emit(payload: Record<string, unknown>) {
    this.onmessage?.({ data: JSON.stringify(payload) });
  }
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

function renderPanel(props: Partial<React.ComponentProps<typeof SettingsPanel>> = {}, initialLang: "ar" | "en" = "ar") {
  return render(
    <I18nProvider initialLang={initialLang}>
      <SettingsPanel
        settings={baseSettings}
        system={system}
        workspace="E:\\KAI\\workspace"
        dataDir="E:\\KAI\\data"
        onSaved={onSaved}
        notify={notify}
        {...props}
      />
    </I18nProvider>,
  );
}

const chainInput = (name: RegExp) => {
  const combos = screen.queryAllByRole("combobox", { name });
  if (combos.length > 0) return combos[0] as HTMLInputElement;
  return screen.getByRole("textbox", { name }) as HTMLInputElement;
};

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  FakeWebSocket.instances = [];
  vi.stubGlobal("WebSocket", FakeWebSocket);
  applyAppearance({ theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable", reduce_motion: false });

  vi.mocked(api.models).mockResolvedValue({
    models: modelEntries,
    errors: [],
    active: { provider: "ollama", model: "qwen2.5:7b" },
    providers: [],
  } as ModelsResponse);
  vi.mocked(api.updateSettings).mockImplementation(async (patch) => ({
    settings: { ...baseSettings, ...patch } as Settings,
  }));
  vi.mocked(api.routePreview).mockResolvedValue({
    task_class: "chat", reason: "default", model: "qwen2.5:7b", provider: "ollama",
    chain: ["ollama:qwen2.5:7b"], enabled: true,
  });
  vi.mocked(api.health).mockResolvedValue({ status: "ok", version: "0.1.0" });
  vi.mocked(api.system).mockResolvedValue({ kai_version: "0.1.0" } as SystemInfo);
  vi.mocked(api.sessions).mockResolvedValue({ sessions: [] });
  vi.mocked(api.settings).mockResolvedValue({ settings: baseSettings, workspace: "", data_dir: "" });
  vi.mocked(api.bots).mockResolvedValue(botsResponse);
  vi.mocked(api.createSession).mockResolvedValue({
    session: { id: "s-new", title: "محادثة", created_at: 1, updated_at: 2, bot_id: "default" },
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  applyAppearance({ theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable", reduce_motion: false });
  document.documentElement.dir = "rtl";
  vi.restoreAllMocks();
});

describe("SettingsPanel routing", () => {
  it("loads routing fields, model suggestions and is reachable from settings search", async () => {
    renderPanel();
    expect(document.documentElement.dir).toBe("rtl");
    const search = screen.getByRole("searchbox", { name: "ابحث في أقسام الإعدادات…" });
    fireEvent.change(search, { target: { value: "توجيه" } });
    expect(screen.getAllByRole("tab")).toHaveLength(1);
    expect(screen.getByRole("tab", { name: /التوجيه/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("heading", { level: 2, name: "التوجيه" })).toBeInTheDocument();

    const toggle = screen.getByRole("switch", { name: "تفعيل توجيه النماذج" });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    expect(screen.getByText(/توجيه حتمي حسب نوع المهمة/)).toBeInTheDocument();

    const chat = chainInput(/محادثة/);
    expect(chat).toHaveAttribute("dir", "ltr");
    expect(chainInput(/بحث/)).toBeInTheDocument();
    expect(chainInput(/برمجة/)).toBeInTheDocument();
    expect(chainInput(/أدوات كثيفة/)).toBeInTheDocument();
    expect(chainInput(/تلخيص/)).toBeInTheDocument();
    expect(screen.getByText("الأسئلة العامة والمحادثات اليومية.")).toBeInTheDocument();
    expect(screen.getByText("المهام التي تحتاج استدعاءات أدوات متعددة.")).toBeInTheDocument();

    await waitFor(() => expect(api.models).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("تظهر النماذج المتاحة كاقتراحات عند الكتابة.")).toBeInTheDocument();
    const options = Array.from(document.querySelectorAll("datalist option")).map((node) => (node as HTMLOptionElement).value);
    expect(options).toContain("ollama:qwen2.5:7b");
    expect(options).toContain("openai:gpt-4o-mini");
    expect(chat.getAttribute("list")).toBeTruthy();
  });

  it("saves routing_enabled and the five provider:model chains with the normal Save button", async () => {
    renderPanel({ group: "routing" });
    await screen.findByText("تظهر النماذج المتاحة كاقتراحات عند الكتابة.");

    fireEvent.click(screen.getByRole("switch", { name: "تفعيل توجيه النماذج" }));
    expect(screen.getByRole("switch", { name: "تفعيل توجيه النماذج" })).toHaveAttribute("aria-checked", "true");
    fireEvent.change(chainInput(/محادثة/), { target: { value: "ollama:qwen2.5:7b, openai:gpt-4o-mini" } });
    fireEvent.change(chainInput(/بحث/), { target: { value: "ollama:qwen2.5:7b" } });
    fireEvent.change(chainInput(/برمجة/), { target: { value: "ollama:qwen-coder" } });
    fireEvent.change(chainInput(/أدوات كثيفة/), { target: { value: "openai:gpt-4o" } });

    expect(screen.getByText("تغييرات غير محفوظة")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "حفظ" }));

    await waitFor(() => expect(api.updateSettings).toHaveBeenCalledTimes(1));
    expect(api.updateSettings).toHaveBeenCalledWith(expect.objectContaining({
      routing_enabled: true,
      routing_chains: {
        chat: ["ollama:qwen2.5:7b", "openai:gpt-4o-mini"],
        research: ["ollama:qwen2.5:7b"],
        code: ["ollama:qwen-coder"],
        "tools-heavy": ["openai:gpt-4o"],
        summarize: [],
      },
    }));
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
    expect(notify).toHaveBeenCalledWith("تم الحفظ");
  });

  it("validates provider:model format before saving and accepts Arabic commas and model colons", async () => {
    renderPanel({ group: "routing" });
    const chat = chainInput(/محادثة/);
    fireEvent.change(chat, { target: { value: "ollama:qwen2.5:7b، bad-token" } });

    expect(chat).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText(/bad-token/)).toBeInTheDocument();
    expect(screen.getByText(/صيغة غير صحيحة/)).toBeInTheDocument();
    expect(screen.getByText("صحّح أخطاء التوجيه قبل الحفظ.")).toBeInTheDocument();
    const saveButton = screen.getByRole("button", { name: "حفظ" });
    expect(saveButton).toBeDisabled();
    fireEvent.click(saveButton);
    expect(api.updateSettings).not.toHaveBeenCalled();

    fireEvent.change(chat, { target: { value: "ollama:qwen2.5:7b، openai:gpt-4o-mini" } });
    expect(chat).toHaveAttribute("aria-invalid", "false");
    expect(saveButton).toBeEnabled();
    fireEvent.click(saveButton);
    await waitFor(() => expect(api.updateSettings).toHaveBeenCalledWith(expect.objectContaining({
      routing_chains: expect.objectContaining({
        chat: ["ollama:qwen2.5:7b", "openai:gpt-4o-mini"],
      }),
    })));
  });

  it("rolls back routing fields on save failure and Discard changes restores saved values", async () => {
    vi.mocked(api.updateSettings).mockRejectedValue(new Error("routing save failed"));
    renderPanel({ group: "routing" });

    fireEvent.click(screen.getByRole("switch", { name: "تفعيل توجيه النماذج" }));
    fireEvent.change(chainInput(/محادثة/), { target: { value: "ollama:qwen2.5:7b" } });
    fireEvent.click(screen.getByRole("button", { name: "حفظ" }));

    await waitFor(() => expect(notify).toHaveBeenCalledWith("routing save failed", true));
    expect(await screen.findByText("routing save failed")).toBeInTheDocument();
    expect(onSaved).not.toHaveBeenCalled();
    expect(screen.getByRole("switch", { name: "تفعيل توجيه النماذج" })).toHaveAttribute("aria-checked", "false");
    expect(chainInput(/محادثة/).value).toBe("");
    expect(screen.getByRole("button", { name: "تراجع عن التغييرات" })).toBeDisabled();

    fireEvent.change(chainInput(/محادثة/), { target: { value: "ollama:qwen2.5:7b" } });
    expect(screen.getByRole("button", { name: "تراجع عن التغييرات" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "تراجع عن التغييرات" }));
    expect(chainInput(/محادثة/).value).toBe("");
  });

  it("previews routing through /api/route/preview with loading and real server result", async () => {
    const pending = deferred<RoutePreviewResponse>();
    vi.mocked(api.routePreview).mockReturnValue(pending.promise);
    renderPanel({ group: "routing" });

    const input = screen.getByLabelText("نص للتجربة") as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: "اكتب اختباراً لواجهة React" } });
    fireEvent.click(screen.getByRole("button", { name: "معاينة" }));

    await waitFor(() => expect(api.routePreview).toHaveBeenCalledWith("اكتب اختباراً لواجهة React"));
    expect(screen.getAllByText("جارٍ المعاينة…").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: /جارٍ المعاينة/ })).toBeDisabled();

    pending.resolve({
      task_class: "code", reason: "code keywords matched", model: "qwen-coder",
      provider: "ollama", chain: ["ollama:qwen-coder", "openai:gpt-4o"], enabled: true,
    });

    const result = await waitFor(() => {
      const node = document.querySelector(".routing-preview-result");
      expect(node).not.toBeNull();
      return node as HTMLElement;
    });
    expect(within(result).getByText("qwen-coder")).toBeInTheDocument();
    expect(within(result).getByText("برمجة")).toBeInTheDocument();
    expect(within(result).getByText("code keywords matched")).toBeInTheDocument();
    expect(within(result).getByText("ollama:qwen-coder")).toBeInTheDocument();
    expect(within(result).getByText("openai:gpt-4o")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "معاينة" })).toBeEnabled();
  });

  it("shows disabled-routing notice from the server preview response", async () => {
    vi.mocked(api.routePreview).mockResolvedValue({
      task_class: "summarize", reason: "summary request", model: null,
      provider: null, chain: [], enabled: false,
    });
    renderPanel({ group: "routing" });
    fireEvent.change(screen.getByLabelText("نص للتجربة"), { target: { value: "لخص هذا المستند" } });
    fireEvent.click(screen.getByRole("button", { name: "معاينة" }));
    expect(await screen.findByText("التوجيه معطّل حالياً على الخادم.")).toBeInTheDocument();
    expect(screen.getByText("لا يوجد نموذج محدد")).toBeInTheDocument();
    expect(screen.getByText("summary request")).toBeInTheDocument();
  });

  it("shows raw preview errors and recovers on retry", async () => {
    vi.mocked(api.routePreview)
      .mockRejectedValueOnce(new Error("preview service offline"))
      .mockResolvedValueOnce({
        task_class: "research", reason: "research keywords", model: "qwen2.5:7b",
        provider: "ollama", chain: ["ollama:qwen2.5:7b"], enabled: true,
      });
    renderPanel({ group: "routing" });
    fireEvent.change(screen.getByLabelText("نص للتجربة"), { target: { value: "ابحث عن مصادر" } });
    fireEvent.click(screen.getByRole("button", { name: "معاينة" }));

    expect(await screen.findByText("preview service offline")).toBeInTheDocument();
    expect(screen.getByText("تعذّرت المعاينة")).toBeInTheDocument();
    const alert = screen.getByRole("alert");
    fireEvent.click(within(alert).getByRole("button", { name: "إعادة المحاولة" }));

    const result = await waitFor(() => {
      const node = document.querySelector(".routing-preview-result");
      expect(node).not.toBeNull();
      return node as HTMLElement;
    });
    expect(within(result).getByText("qwen2.5:7b")).toBeInTheDocument();
    expect(within(result).getByText("بحث")).toBeInTheDocument();
    expect(api.routePreview).toHaveBeenCalledTimes(2);
  });
});

describe("App route_changed notice", () => {
  async function bootChat() {
    render(
      <I18nProvider initialLang="ar">
        <App />
      </I18nProvider>,
    );
    await screen.findByText("مرحباً، أنا كاي");
    await waitFor(() => expect(FakeWebSocket.instances.length).toBe(1));
    return FakeWebSocket.instances[0];
  }

  it("shows route_changed as an aria-live line, replaces it on a new route and clears it on new chat", async () => {
    const ws = await bootChat();

    act(() => {
      ws.emit({
        type: "route_changed", task_class: "code", provider: "ollama", model: "qwen-coder",
        reason: "code keywords matched", previous_model: "qwen2.5:7b",
      });
    });

    const notice = await waitFor(() => {
      const node = document.querySelector(".route-notice");
      expect(node).not.toBeNull();
      return node as HTMLElement;
    });
    expect(notice).toHaveAttribute("role", "status");
    expect(notice).toHaveAttribute("aria-live", "polite");
    expect(notice).toHaveAttribute("title", "code keywords matched");
    expect(notice.textContent).toMatch(/تم توجيه هذه المهمة إلى\s*qwen-coder\s*\(فئة: برمجة\)/);
    // لا يغيّر تدفق الرسائل: شاشة الترحيب تبقى كما هي.
    expect(screen.getByText("مرحباً، أنا كاي")).toBeInTheDocument();

    act(() => {
      ws.emit({
        type: "route_changed", task_class: "research", provider: "openai", model: "gpt-4o-mini",
        reason: "research keywords", previous_model: "qwen-coder",
      });
    });
    await waitFor(() => expect(document.querySelector(".route-notice")?.textContent).toMatch(/gpt-4o-mini/));
    expect(document.querySelector(".route-notice")?.textContent).toMatch(/\(فئة: بحث\)/);
    expect(document.querySelector(".route-notice")?.textContent).not.toContain("qwen-coder");

    fireEvent.click(screen.getByRole("button", { name: "محادثة جديدة" }));
    await waitFor(() => expect(document.querySelector(".route-notice")).toBeNull());

    act(() => {
      ws.emit({ type: "route_changed", task_class: "tools-heavy", provider: "ollama", model: "tool-model" });
    });
    expect(await waitFor(() => document.querySelector(".route-notice")?.textContent)).toMatch(/tool-model/);
    expect(document.querySelector(".route-notice")?.textContent).toMatch(/\(فئة: أدوات كثيفة\)/);
  });
});
