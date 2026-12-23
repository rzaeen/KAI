import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import ChatView, { type LiveState } from "../components/ChatView";
import App from "../App";
import { api } from "../api";
import { applyAppearance } from "../lib/appearance";
import type {
  BotInfo, BotsResponse, ModelsResponse, SessionInfo, Settings, StoredMessage, SystemInfo, UIMessage,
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
    getSession: vi.fn(),
    createSession: vi.fn(),
    importSession: vi.fn(),
    exportSession: vi.fn(),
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
  memory_recall_tokens: 600,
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
const chatMessages: UIMessage[] = [
  { id: "u1", role: "user", content: "مرحباً" },
  { id: "a1", role: "assistant", content: "أهلاً بك" },
];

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

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

function renderChat(overrides: Partial<React.ComponentProps<typeof ChatView>> = {}) {
  const defaults: React.ComponentProps<typeof ChatView> = {
    messages: chatMessages,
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
    sessionId: "s1",
    ...overrides,
  };
  return render(
    <I18nProvider initialLang="ar">
      <ChatView {...defaults} />
    </I18nProvider>,
  );
}

async function blobText(blob: Blob): Promise<string> {
  if (typeof blob.text === "function") return blob.text();
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(reader.error ?? new Error("read failed"));
    reader.readAsText(blob);
  });
}

const originalCreateObjectURL = Object.getOwnPropertyDescriptor(URL, "createObjectURL");
const originalRevokeObjectURL = Object.getOwnPropertyDescriptor(URL, "revokeObjectURL");

let createdBlobs: Blob[] = [];
let revokedUrls: string[] = [];
let clickedAnchors: HTMLAnchorElement[] = [];
let createUrlMock: ReturnType<typeof vi.fn>;
let revokeUrlMock: ReturnType<typeof vi.fn>;

let sessionsState: SessionInfo[] = [];

const importedSession: SessionInfo = {
  id: "imp-1", title: "محادثة مستوردة", created_at: 100, updated_at: 200, message_count: 2, bot_id: "default",
};

const exportedPayload = {
  schema: "kai.session.v1",
  session: { id: "old", title: "محادثة" },
  messages: [{ role: "user", content: "سؤال" }],
};

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  sessionsState = [];
  createdBlobs = [];
  revokedUrls = [];
  clickedAnchors = [];
  vi.stubGlobal("WebSocket", FakeWebSocket);
  applyAppearance({ theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable", reduce_motion: false });

  createUrlMock = vi.fn((blob: Blob) => {
    createdBlobs.push(blob);
    return "blob:kai-export";
  });
  revokeUrlMock = vi.fn((url: string) => { revokedUrls.push(url); });
  Object.defineProperty(URL, "createObjectURL", { value: createUrlMock, configurable: true, writable: true });
  Object.defineProperty(URL, "revokeObjectURL", { value: revokeUrlMock, configurable: true, writable: true });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    clickedAnchors.push(this);
  });

  vi.mocked(api.health).mockResolvedValue({ status: "ok", version: "0.1.0" });
  vi.mocked(api.system).mockResolvedValue({ kai_version: "0.1.0" } as SystemInfo);
  vi.mocked(api.settings).mockResolvedValue({ settings: baseSettings, workspace: "", data_dir: "" });
  vi.mocked(api.models).mockResolvedValue({
    models: [], errors: [], active: { provider: "", model: "" }, providers: [],
  } as ModelsResponse);
  vi.mocked(api.bots).mockResolvedValue(botsResponse);
  vi.mocked(api.sessions).mockImplementation(async () => ({ sessions: sessionsState }));
  vi.mocked(api.getSession).mockResolvedValue({
    session: importedSession,
    messages: [
      { role: "user", content: "سؤال مستورد" },
      { role: "assistant", content: "رد مستورد" },
    ] as StoredMessage[],
  });
  vi.mocked(api.importSession).mockResolvedValue({ session: importedSession, imported_messages: 5 });
  vi.mocked(api.exportSession).mockResolvedValue({
    text: "# محادثة كاي\n\nمرحباً",
    filename: "kai-s1.md",
    contentType: "text/markdown",
  });
  vi.mocked(api.updateSettings).mockImplementation(async (patch) => ({
    settings: { ...baseSettings, ...patch } as Settings,
  }));
});

afterEach(() => {
  vi.unstubAllGlobals();
  if (originalCreateObjectURL) Object.defineProperty(URL, "createObjectURL", originalCreateObjectURL);
  else delete (URL as unknown as { createObjectURL?: unknown }).createObjectURL;
  if (originalRevokeObjectURL) Object.defineProperty(URL, "revokeObjectURL", originalRevokeObjectURL);
  else delete (URL as unknown as { revokeObjectURL?: unknown }).revokeObjectURL;
  vi.restoreAllMocks();
});

describe("ChatView conversation export", () => {
  it("downloads Markdown and JSON through a temporary Blob URL, cleans it up and shows real feedback", async () => {
    vi.mocked(api.exportSession)
      .mockResolvedValueOnce({ text: "# محادثة كاي\n\nمرحباً", filename: "kai-s1.md", contentType: "text/markdown" })
      .mockResolvedValueOnce({ text: '{"schema":"kai.session.v1"}', contentType: "application/json" });

    renderChat();
    const mdButton = screen.getByRole("button", { name: "تصدير Markdown" });
    const jsonButton = screen.getByRole("button", { name: "تصدير JSON" });
    expect(mdButton).toBeEnabled();
    expect(jsonButton).toBeEnabled();
    expect(mdButton).toHaveAttribute("title", "تصدير Markdown");
    expect(jsonButton).toHaveAttribute("title", "تصدير JSON");

    fireEvent.click(mdButton);
    expect(await screen.findByText("تم تصدير المحادثة بصيغة Markdown.")).toBeInTheDocument();
    expect(api.exportSession).toHaveBeenCalledWith("s1", "markdown");
    expect(createUrlMock).toHaveBeenCalledTimes(1);
    expect(createdBlobs[0].type).toBe("text/markdown");
    expect(await blobText(createdBlobs[0])).toBe("# محادثة كاي\n\nمرحباً");
    expect(clickedAnchors).toHaveLength(1);
    expect(clickedAnchors[0].download).toBe("kai-s1.md");
    expect(clickedAnchors[0].getAttribute("href")).toBe("blob:kai-export");
    expect(document.body.contains(clickedAnchors[0])).toBe(false);
    expect(revokeUrlMock).toHaveBeenCalledWith("blob:kai-export");

    fireEvent.click(jsonButton);
    expect(await screen.findByText("تم تصدير المحادثة بصيغة JSON.")).toBeInTheDocument();
    expect(api.exportSession).toHaveBeenLastCalledWith("s1", "json");
    expect(createUrlMock).toHaveBeenCalledTimes(2);
    expect(createdBlobs[1].type).toBe("application/json");
    expect(await blobText(createdBlobs[1])).toBe('{"schema":"kai.session.v1"}');
    expect(clickedAnchors).toHaveLength(2);
    expect(clickedAnchors[1].download).toBe("kai-s1.json");
    expect(revokeUrlMock).toHaveBeenCalledTimes(2);
  });

  it("shows loading, disables both actions while downloading and surfaces raw export errors", async () => {
    const pending = deferred<{ text: string; filename?: string; contentType?: string }>();
    vi.mocked(api.exportSession)
      .mockReturnValueOnce(pending.promise)
      .mockRejectedValueOnce(new Error("404 session not found"));

    renderChat();
    const mdButton = screen.getByRole("button", { name: "تصدير Markdown" });
    fireEvent.click(mdButton);
    expect(api.exportSession).toHaveBeenCalledTimes(1);
    expect(screen.getByText("جارٍ تصدير Markdown…")).toBeInTheDocument();
    expect(mdButton).toBeDisabled();
    expect(mdButton).toHaveAttribute("aria-busy", "true");
    expect(screen.getByRole("button", { name: "تصدير JSON" })).toBeDisabled();
    fireEvent.click(mdButton);
    expect(api.exportSession).toHaveBeenCalledTimes(1);

    pending.resolve({ text: "# ok", filename: "kai-s1.md", contentType: "text/markdown" });
    expect(await screen.findByText("تم تصدير المحادثة بصيغة Markdown.")).toBeInTheDocument();
    expect(mdButton).toBeEnabled();
    expect(screen.getByRole("button", { name: "تصدير JSON" })).toBeEnabled();

    fireEvent.click(mdButton);
    expect(await screen.findByText(/404 session not found/)).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("تعذّر تصدير المحادثة");
    expect(createUrlMock).toHaveBeenCalledTimes(1);
    expect(mdButton).toBeEnabled();
  });

  it("hides export actions with no session/messages and disables them with clear hints when incomplete", () => {
    const empty = renderChat({ messages: [], sessionId: null });
    expect(document.querySelector(".chat-export-bar")).toBeNull();
    expect(screen.queryByRole("button", { name: "تصدير Markdown" })).not.toBeInTheDocument();
    empty.unmount();

    const noMessages = renderChat({ messages: [], sessionId: "s1" });
    const mdNoMessages = screen.getByRole("button", { name: "تصدير Markdown" });
    expect(mdNoMessages).toBeDisabled();
    expect(mdNoMessages).toHaveAttribute("title", "لا توجد رسائل لتصديرها.");
    expect(screen.getByText("لا توجد رسائل لتصديرها.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "تصدير JSON" })).toBeDisabled();
    noMessages.unmount();

    const noSession = renderChat({ messages: chatMessages, sessionId: null });
    const mdNoSession = screen.getByRole("button", { name: "تصدير Markdown" });
    expect(mdNoSession).toBeDisabled();
    expect(mdNoSession).toHaveAttribute("title", "أرسل رسالة أولاً لإنشاء الجلسة.");
    expect(screen.getByText("أرسل رسالة أولاً لإنشاء الجلسة.")).toBeInTheDocument();
    noSession.unmount();
  });

  it("renders English export labels and titles", () => {
    render(
      <I18nProvider initialLang="en">
        <ChatView
          messages={chatMessages}
          live={baseLive}
          connected
          running={false}
          approvals={[]}
          agentMode
          statusText="Ready"
          onSend={vi.fn(() => true)}
          onStop={vi.fn()}
          onRetry={vi.fn()}
          onApproval={vi.fn()}
          onAttach={vi.fn(async () => "")}
          onToggleAgent={vi.fn()}
          onSuggestion={vi.fn()}
          sessionId="s1"
        />
      </I18nProvider>,
    );
    expect(screen.getByRole("button", { name: "Export Markdown" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Export JSON" })).toBeEnabled();
    expect(screen.getByRole("group", { name: "Export conversation" })).toBeInTheDocument();
  });
});

describe("History import conversation", () => {
  async function bootHistory() {
    render(
      <I18nProvider initialLang="ar">
        <App />
      </I18nProvider>,
    );
    await screen.findByText("مرحباً، أنا كاي");
    fireEvent.click(screen.getByRole("button", { name: /سجل المحادثات/ }));
    await screen.findByRole("heading", { level: 1, name: "سجل المحادثات" });
  }

  function importInput(): HTMLInputElement {
    const input = document.querySelector('input[type="file"][accept*=".json"]');
    if (!input) throw new Error("import file input not found");
    return input as HTMLInputElement;
  }

  it("imports a JSON file, updates the session list, opens the imported session and reports the message count", async () => {
    vi.mocked(api.importSession).mockImplementation(async () => {
      sessionsState = [importedSession];
      return { session: importedSession, imported_messages: 5 };
    });
    await bootHistory();

    const button = screen.getByRole("button", { name: "استيراد محادثة" });
    expect(button).toBeEnabled();
    expect(button).toHaveAttribute("title", "استيراد محادثة");
    const input = importInput();
    expect(input).toHaveAttribute("accept", ".json,application/json");
    expect(input).toHaveAttribute("hidden");

    const file = new File([JSON.stringify(exportedPayload)], "session.json", { type: "application/json" });
    fireEvent.change(input, { target: { files: [file] } });

    await waitFor(() => expect(api.importSession).toHaveBeenCalledWith(exportedPayload));
    await waitFor(() => expect(api.getSession).toHaveBeenCalledWith("imp-1"));
    expect(await screen.findByText("رد مستورد")).toBeInTheDocument();
    expect(screen.getAllByText("محادثة مستوردة").length).toBeGreaterThanOrEqual(1);
    expect(await screen.findByText(/تم استيراد المحادثة بنجاح \(5 رسالة\)/)).toBeInTheDocument();
    expect(api.sessions).toHaveBeenCalledTimes(2);
    expect(importInput().value).toBe("");
  });

  it("shows the raw server import error, keeps the file and error, and retries without reselecting", async () => {
    vi.mocked(api.importSession)
      .mockRejectedValueOnce(new Error("400 invalid schema: messages missing"))
      .mockImplementationOnce(async () => {
        sessionsState = [importedSession];
        return { session: importedSession, imported_messages: 2 };
      });
    await bootHistory();
    const input = importInput();
    const file = new File([JSON.stringify(exportedPayload)], "session.json", { type: "application/json" });
    fireEvent.change(input, { target: { files: [file] } });

    const historyAlert = await waitFor(() => {
      const node = document.querySelector(".panel-scroll .inline-alert.error");
      expect(node).not.toBeNull();
      return node as HTMLElement;
    });
    expect(within(historyAlert).getByText("400 invalid schema: messages missing")).toBeInTheDocument();
    expect(within(historyAlert).getByText("فشل الاستيراد")).toBeInTheDocument();
    expect(historyAlert).toHaveTextContent("400 invalid schema: messages missing");
    expect(api.importSession).toHaveBeenCalledTimes(1);
    expect(api.getSession).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "استيراد محادثة" })).toBeEnabled();
    expect(importInput().files?.length).toBe(1);

    fireEvent.click(screen.getByRole("button", { name: "إعادة المحاولة" }));
    await waitFor(() => expect(api.importSession).toHaveBeenCalledTimes(2));
    expect(vi.mocked(api.importSession).mock.calls[1][0]).toEqual(exportedPayload);
    expect(await screen.findByText("رد مستورد")).toBeInTheDocument();
    expect(await screen.findByText(/تم استيراد المحادثة بنجاح \(2 رسالة\)/)).toBeInTheDocument();
    expect(screen.queryByText("400 invalid schema: messages missing")).not.toBeInTheDocument();
  });

  it("shows loading and ignores additional file changes while an import is in flight", async () => {
    const pending = deferred<{ session: SessionInfo; imported_messages: number }>();
    vi.mocked(api.importSession).mockReturnValue(pending.promise);
    await bootHistory();
    const input = importInput();
    const file1 = new File([JSON.stringify(exportedPayload)], "one.json", { type: "application/json" });
    const file2 = new File([JSON.stringify({ schema: "kai.session.v1", messages: [] })], "two.json", { type: "application/json" });
    fireEvent.change(input, { target: { files: [file1] } });

    await waitFor(() => expect(api.importSession).toHaveBeenCalledTimes(1));
    expect(screen.getByRole("button", { name: "استيراد محادثة" })).toBeDisabled();
    expect(screen.getByText("جارٍ الاستيراد…")).toBeInTheDocument();
    expect(input).toBeDisabled();

    fireEvent.change(input, { target: { files: [file2] } });
    expect(api.importSession).toHaveBeenCalledTimes(1);

    sessionsState = [importedSession];
    pending.resolve({ session: importedSession, imported_messages: 1 });
    expect(await screen.findByText("رد مستورد")).toBeInTheDocument();
    expect(await screen.findByText(/تم استيراد المحادثة بنجاح \(1 رسالة\)/)).toBeInTheDocument();
    expect(api.importSession).toHaveBeenCalledTimes(1);
    expect(vi.mocked(api.importSession).mock.calls[0][0]).toEqual(exportedPayload);
  });
});
