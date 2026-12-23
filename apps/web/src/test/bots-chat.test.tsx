import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import App from "../App";
import { api } from "../api";
import type { BotInfo, BotsResponse, ModelsResponse, SessionInfo, Settings, SystemInfo } from "../types";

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
  },
  wsUrl: (path: string) => `ws://test${path}`,
}));

const defaultBot: BotInfo = {
  id: "bot-default",
  slug: "kai",
  name: "كاي",
  title: "المساعد العام",
  description: "",
  avatar: "🤖",
  persona: "",
  provider: null,
  model: null,
  skill_names: [],
  disabled_skills: [],
  allowed_tools: [],
  workspace_subdir: "",
  language: "ar",
  approval_policy: "inherit",
  channels: [],
  is_default: true,
  created_at: 1,
  updated_at: 2,
};

const mailBot: BotInfo = {
  ...defaultBot,
  id: "bot-mail",
  slug: "mail-assistant",
  name: "مساعد البريد",
  is_default: false,
};

const sessions: SessionInfo[] = [
  { id: "s-default", title: "محادثة افتراضية", created_at: 1, updated_at: 2, bot_id: "bot-default" },
  { id: "s-mail", title: "محادثة البريد", created_at: 3, updated_at: 4, bot_id: "bot-mail" },
];

const botsResponse: BotsResponse = {
  bots: [defaultBot, mailBot],
  templates: [],
  default_bot_id: defaultBot.id,
};

class FakeWebSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSING = 2;
  static readonly CLOSED = 3;
  static instances: FakeWebSocket[] = [];
  readyState = FakeWebSocket.CONNECTING;
  url: string;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeWebSocket.instances.push(this);
  }

  send(data: string) {
    this.sent.push(data);
  }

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

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  FakeWebSocket.instances = [];
  vi.stubGlobal("WebSocket", FakeWebSocket);

  vi.mocked(api.health).mockResolvedValue({ status: "ok", version: "0.1.0" });
  vi.mocked(api.system).mockResolvedValue({ kai_version: "0.1.0" } as SystemInfo);
  vi.mocked(api.settings).mockResolvedValue({
    settings: { language: "ar", theme: "dark" } as Settings,
    workspace: "",
    data_dir: "",
  });
  vi.mocked(api.models).mockResolvedValue({
    models: [], errors: [], active: { provider: "", model: "" }, providers: [],
  } as ModelsResponse);
  vi.mocked(api.bots).mockResolvedValue(botsResponse);
  vi.mocked(api.sessions).mockImplementation(async (botId?: string) => {
    if (!botId) return { sessions };
    return { sessions: sessions.filter((session) => session.bot_id === botId) };
  });
  vi.mocked(api.createSession).mockImplementation(async (title?: string, botId?: string) => ({
    session: { id: "s-new", title: title || "", created_at: 10, updated_at: 10, bot_id: botId },
  }));
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function bootToChat() {
  render(
    <I18nProvider initialLang="ar">
      <App />
    </I18nProvider>,
  );
  const select = await screen.findByLabelText("البوت النشط") as HTMLSelectElement;
  await waitFor(() => expect(FakeWebSocket.instances.length).toBe(1));
  act(() => { FakeWebSocket.instances[0].open(); });
  const input = await screen.findByLabelText("اكتب رسالتك لكاي…") as HTMLTextAreaElement;
  await waitFor(() => expect(input).toBeEnabled());
  return { select, input };
}

describe("App bot switching and session routing", () => {
  it("sends bot_id to createSession and the chat websocket after selecting a non-default bot and filters sessions", async () => {
    const { select, input } = await bootToChat();

    expect(screen.getByText("محادثة افتراضية")).toBeInTheDocument();
    expect(screen.getByText("محادثة البريد")).toBeInTheDocument();

    fireEvent.change(select, { target: { value: "bot-mail" } });
    await waitFor(() => expect(api.sessions).toHaveBeenCalledWith("bot-mail"));
    await waitFor(() => expect(screen.queryByText("محادثة افتراضية")).not.toBeInTheDocument());
    expect(screen.getByText("محادثة البريد")).toBeInTheDocument();

    // Selecting the default bot again restores the legacy behavior: no filter and all sessions.
    fireEvent.change(screen.getByLabelText("البوت النشط"), { target: { value: "" } });
    await waitFor(() => expect(api.sessions).toHaveBeenLastCalledWith(undefined));
    expect(await screen.findByText("محادثة افتراضية")).toBeInTheDocument();
    expect(screen.getByText("محادثة البريد")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("البوت النشط"), { target: { value: "bot-mail" } });
    await waitFor(() => expect(screen.queryByText("محادثة افتراضية")).not.toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("اكتب رسالتك لكاي…"), { target: { value: "مرحبا" } });
    fireEvent.keyDown(screen.getByLabelText("اكتب رسالتك لكاي…"), { key: "Enter" });

    await waitFor(() => expect(api.createSession).toHaveBeenCalledWith("مرحبا", "bot-mail"));
    await waitFor(() => expect(FakeWebSocket.instances[0].sent).toHaveLength(1));
    const message = JSON.parse(FakeWebSocket.instances[0].sent[0]) as Record<string, unknown>;
    expect(message).toMatchObject({
      type: "user_message",
      session_id: "s-new",
      text: "مرحبا",
      bot_id: "bot-mail",
    });
  });

  it("keeps the legacy payload without bot_id while using the default bot", async () => {
    const { input } = await bootToChat();

    fireEvent.change(input, { target: { value: "رسالة افتراضية" } });
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() => expect(api.createSession).toHaveBeenCalledWith("رسالة افتراضية", undefined));
    await waitFor(() => expect(FakeWebSocket.instances[0].sent).toHaveLength(1));
    const message = JSON.parse(FakeWebSocket.instances[0].sent[0]) as Record<string, unknown>;
    expect(message.type).toBe("user_message");
    expect(message).not.toHaveProperty("bot_id");
    expect(api.sessions).toHaveBeenCalledWith(undefined);
  });

  it("opens the bots create dialog when choosing new bot from the top bar switcher", async () => {
    render(
      <I18nProvider initialLang="ar">
        <App />
      </I18nProvider>,
    );
    await screen.findByLabelText("البوت النشط");
    vi.mocked(api.skills).mockResolvedValue({ skills: [], errors: {} });
    fireEvent.click(screen.getByRole("button", { name: "بوت جديد" }));
    expect(await screen.findByRole("dialog", { name: "إنشاء بوت جديد" })).toBeInTheDocument();
    await waitFor(() => expect(api.skills).toHaveBeenCalledTimes(1));
  });
});
