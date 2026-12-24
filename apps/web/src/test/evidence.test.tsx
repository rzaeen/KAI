import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import ChatView, { type LiveState } from "../components/ChatView";
import App from "../App";
import { api } from "../api";
import { applyAppearance } from "../lib/appearance";
import type {
  BotInfo, BotsResponse, EvidenceState, ModelsResponse, Settings, SystemInfo, UIMessage,
} from "../types";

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
    getSession: vi.fn(),
    updateSettings: vi.fn(),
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

const defaultBot: BotInfo = {
  id: "default", slug: "default", name: "KAI", title: "", description: "", avatar: "", persona: "",
  provider: null, model: null, skill_names: [], disabled_skills: [], allowed_tools: null,
  workspace_subdir: null, language: "ar", approval_policy: "inherit", channels: [],
  is_default: true, created_at: 1, updated_at: 1,
};

const botsResponse: BotsResponse = { bots: [defaultBot], templates: [], default_bot_id: "default" };

const baseLive: LiveState = { sessionId: null, content: "", tools: [], error: "", status: "idle", usage: null };

const messagesWithAssistant: UIMessage[] = [
  { id: "u1", role: "user", content: "راجع الملفات" },
  { id: "a1", role: "assistant", content: "تمت المراجعة." },
];

function renderChat(
  overrides: Partial<React.ComponentProps<typeof ChatView>> = {},
  initialLang: "ar" | "en" = "ar",
) {
  const defaults: React.ComponentProps<typeof ChatView> = {
    messages: messagesWithAssistant,
    live: baseLive,
    connected: true,
    running: false,
    approvals: [],
    agentMode: true,
    statusText: "جاهز",
    loading: false,
    onSend: vi.fn(() => true),
    onStop: vi.fn(),
    onRetry: vi.fn(),
    onApproval: vi.fn(),
    onAttach: vi.fn(async () => ""),
    onToggleAgent: vi.fn(),
    onSuggestion: vi.fn(),
    draft: "",
    scopeKey: "s:s1",
    onDraftChange: vi.fn(),
    queue: [],
    queuePaused: false,
    onEnqueue: vi.fn(),
    onRemoveQueued: vi.fn(),
    onSendQueued: vi.fn(),
    onResumeQueue: vi.fn(),
    ...overrides,
  };
  return render(
    <I18nProvider initialLang={initialLang}>
      <ChatView {...defaults} />
    </I18nProvider>,
  );
}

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

const verifiedEvidence: EvidenceState = {
  status: "verified",
  entries: [
    { kind: "test_summary", source: "pytest", ok: true, detail: "12 passed", ts: 1700000000 },
    { kind: "command_exit", source: "npm run build", ok: false, detail: "exit code 1", ts: 1700000060 },
  ],
};

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  FakeWebSocket.instances = [];
  vi.stubGlobal("WebSocket", FakeWebSocket);
  applyAppearance({ theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable", reduce_motion: false });

  vi.mocked(api.health).mockResolvedValue({ status: "ok", version: "0.1.0" });
  vi.mocked(api.system).mockResolvedValue({ kai_version: "0.1.0" } as SystemInfo);
  vi.mocked(api.sessions).mockResolvedValue({ sessions: [] });
  vi.mocked(api.settings).mockResolvedValue({ settings: baseSettings, workspace: "", data_dir: "" });
  vi.mocked(api.models).mockResolvedValue({
    models: [], errors: [], active: { provider: "", model: "" }, providers: [],
  } as ModelsResponse);
  vi.mocked(api.bots).mockResolvedValue(botsResponse);
  vi.mocked(api.createSession).mockResolvedValue({
    session: { id: "s-new", title: "أنجز المهمة", created_at: 1, updated_at: 2, bot_id: "default" },
  });
  vi.mocked(api.getSession).mockResolvedValue({
    session: { id: "s-new", title: "أنجز المهمة", created_at: 1, updated_at: 2, bot_id: "default" },
    messages: [
      { role: "user", content: "أنجز المهمة" },
      { role: "assistant", content: "تم الفحص" },
    ],
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  act(() => {
    applyAppearance({ theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable", reduce_motion: false });
  });
  vi.restoreAllMocks();
});

describe("ChatView evidence badge", () => {
  it("shows verified status with evidence count and toggles an accessible real evidence list", () => {
    const { container } = renderChat({ evidence: verifiedEvidence });

    const badge = screen.getByRole("status");
    expect(badge).toHaveAttribute("aria-live", "polite");
    expect(badge).toHaveTextContent("مُتحقق");
    expect(badge).toHaveTextContent("عدد الأدلة: 2");
    expect(badge).toHaveClass("evidence-verified");
    expect(badge).toHaveAttribute("title", "أثبتت الأدوات أو الاختبارات الإنجاز.");
    expect(container.querySelector(".evidence-badge svg")).not.toBeNull();

    const toggle = screen.getByRole("button", { name: /مُتحقق/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("region", { name: "قائمة الأدلة" })).not.toBeInTheDocument();
    expect(screen.getByText("تمت المراجعة.")).toBeInTheDocument();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    const region = screen.getByRole("region", { name: "قائمة الأدلة" });
    expect(screen.getByRole("list", { name: "قائمة الأدلة" })).toBeInTheDocument();
    expect(region.querySelectorAll(".evidence-item")).toHaveLength(2);
    expect(screen.getByText("ملخص اختبارات")).toBeInTheDocument();
    expect(screen.getByText("pytest")).toBeInTheDocument();
    expect(screen.getByText("12 passed")).toBeInTheDocument();
    expect(screen.getByText("نجاح")).toBeInTheDocument();
    expect(screen.getByText("نتيجة أمر")).toBeInTheDocument();
    expect(screen.getByText("npm run build")).toBeInTheDocument();
    expect(screen.getByText("exit code 1")).toBeInTheDocument();
    expect(screen.getByText("فشل")).toBeInTheDocument();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("region", { name: "قائمة الأدلة" })).not.toBeInTheDocument();
  });

  it("shows reported_done warning with an explicit unverified hint and empty evidence state", () => {
    renderChat({
      evidence: {
        status: "reported_done",
        entries: [],
      },
    });

    const badge = screen.getByRole("status");
    expect(badge).toHaveTextContent("تم معلن");
    expect(badge).toHaveTextContent("عدد الأدلة: 0");
    expect(badge).toHaveClass("evidence-reported_done");
    expect(badge).toHaveAttribute("title", "أُعلن الإنجاز دون إثباته بأداة تحقق.");
    expect(screen.getByText("لم يُثبَت الإنجاز بأداة تحقق.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /تم معلن/ }));
    expect(screen.getByRole("region", { name: "قائمة الأدلة" })).toBeInTheDocument();
    expect(screen.getByText("لا توجد أدلة مسجلة.")).toBeInTheDocument();
    expect(document.querySelectorAll(".evidence-item")).toHaveLength(0);
  });

  it("shows answered neutrally with its real entries and no completion claims", () => {
    renderChat({
      evidence: {
        status: "answered",
        entries: [
          { kind: "user_accepted", source: "user", ok: true, detail: "accepted answer", ts: 1700000100 },
        ],
      },
    });

    const badge = screen.getByRole("status");
    expect(badge).toHaveTextContent("إجابة");
    expect(badge).toHaveClass("evidence-answered");
    expect(screen.queryByText("مُتحقق")).not.toBeInTheDocument();
    expect(screen.queryByText("تم معلن")).not.toBeInTheDocument();
    expect(screen.queryByText("لم يُثبَت الإنجاز بأداة تحقق.")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /إجابة/ }));
    expect(screen.getByText("قبول المستخدم")).toBeInTheDocument();
    expect(screen.getByText("user")).toBeInTheDocument();
    expect(screen.getByText("accepted answer")).toBeInTheDocument();
    expect(screen.getByText("نجاح")).toBeInTheDocument();
  });

  it("does not render any evidence badge when the saved conversation has no evidence state", () => {
    renderChat();
    expect(document.querySelector(".evidence-block")).toBeNull();
    expect(screen.queryByText("مُتحقق")).not.toBeInTheDocument();
    expect(screen.queryByText("تم معلن")).not.toBeInTheDocument();
    expect(screen.queryByText("إجابة")).not.toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(screen.getByText("تمت المراجعة.")).toBeInTheDocument();
  });

  it("renders the English labels and list details", () => {
    renderChat({ evidence: verifiedEvidence }, "en");
    expect(screen.getByRole("status")).toHaveTextContent("Verified");
    expect(screen.getByRole("status")).toHaveTextContent("Evidence items: 2");
    fireEvent.click(screen.getByRole("button", { name: /Verified/ }));
    expect(screen.getByText("Test summary")).toBeInTheDocument();
    expect(screen.getByText("Success")).toBeInTheDocument();
    expect(screen.getByText("Failure")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Evidence list" })).toBeInTheDocument();
  });
});

describe("App evidence state lifecycle", () => {
  async function bootChat() {
    render(
      <I18nProvider initialLang="ar">
        <App />
      </I18nProvider>,
    );
    await screen.findByText("مرحباً، أنا كاي");
    await waitFor(() => expect(FakeWebSocket.instances.length).toBe(1));
    const ws = FakeWebSocket.instances[0];
    act(() => { ws.open(); });
    const input = await screen.findByLabelText("اكتب رسالتك لكاي…") as HTMLTextAreaElement;
    await waitFor(() => expect(input).toBeEnabled());
    return { ws, input };
  }

  it("shows evidence from the WebSocket and done event, then resets it when a new message starts", async () => {
    const { ws, input } = await bootChat();

    fireEvent.change(input, { target: { value: "أنجز المهمة" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(api.createSession).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(ws.sent).toHaveLength(1));

    act(() => {
      ws.emit({ type: "token", text: "تم الفحص" });
      ws.emit({
        type: "evidence",
        status: "verified",
        entries: [
          { kind: "test_summary", source: "pytest", ok: true, detail: "12 passed", ts: 1700000000 },
        ],
      });
    });
    expect(await screen.findByText("مُتحقق")).toBeInTheDocument();
    expect(screen.getByText("عدد الأدلة: 1")).toBeInTheDocument();

    act(() => {
      ws.emit({
        type: "done",
        session_id: "s-new",
        content: "تم الفحص",
        evidence_status: "verified",
        evidence: [
          { kind: "test_summary", source: "pytest", ok: true, detail: "12 passed", ts: 1700000000 },
        ],
      });
    });

    await waitFor(() => expect(screen.getByText("تم الفحص", { selector: "p" })).toBeInTheDocument());
    await waitFor(() => expect(document.querySelectorAll(".evidence-block")).toHaveLength(1));
    expect(screen.getByText("مُتحقق")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /مُتحقق/ }));
    expect(screen.getByText("pytest")).toBeInTheDocument();
    expect(screen.getByText("12 passed")).toBeInTheDocument();

    const composer = screen.getByLabelText("اكتب رسالتك لكاي…") as HTMLTextAreaElement;
    fireEvent.change(composer, { target: { value: "رسالة جديدة" } });
    fireEvent.keyDown(composer, { key: "Enter" });
    await waitFor(() => expect(document.querySelector(".evidence-block")).toBeNull());
    expect(screen.queryByText("مُتحقق")).not.toBeInTheDocument();
  });

  it("resets evidence when stopping the run and when starting a new chat", async () => {
    const { ws, input } = await bootChat();

    fireEvent.change(input, { target: { value: "مهمة طويلة" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(ws.sent).toHaveLength(1));

    act(() => {
      ws.emit({
        type: "evidence",
        status: "reported_done",
        entries: [],
      });
    });
    expect(await screen.findByText("تم معلن")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "إيقاف المهمة" }));
    await waitFor(() => expect(document.querySelector(".evidence-block")).toBeNull());
    expect(screen.queryByText("تم معلن")).not.toBeInTheDocument();

    act(() => {
      ws.emit({ type: "evidence", status: "answered", entries: [] });
    });
    expect(await screen.findByText("إجابة")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "محادثة جديدة" }));
    await waitFor(() => expect(document.querySelector(".evidence-block")).toBeNull());
    expect(screen.queryByText("إجابة")).not.toBeInTheDocument();
    expect(screen.getByText("مرحباً، أنا كاي")).toBeInTheDocument();
  });
  it("keeps top-level done cost fields when the reloaded session message has no usage", async () => {
    const { ws, input } = await bootChat();
    fireEvent.change(input, { target: { value: "أنجز المهمة" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(ws.sent).toHaveLength(1));

    act(() => {
      ws.emit({ type: "token", text: "تم الفحص" });
      ws.emit({
        type: "done",
        session_id: "s-new",
        content: "تم الفحص",
        usage: { prompt_tokens: 10, completion_tokens: 5, total_tokens: 15 },
        cost_usd: 0.0123,
        cost_known: true,
        evidence_status: "verified",
        evidence: [],
      });
    });

    expect(await screen.findByText("التكلفة التقديرية: $0.0123")).toBeInTheDocument();
    expect(screen.getByText("15 رمز")).toBeInTheDocument();
  });

});
