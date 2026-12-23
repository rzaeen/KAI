import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import ConnectionsPanel from "../panels/ConnectionsPanel";
import Sidebar from "../components/Sidebar";
import { api } from "../api";
import type { ConnectionInfo } from "../types";

vi.mock("../api", () => ({
  api: {
    connections: vi.fn(),
    updateConnection: vi.fn(),
    testConnection: vi.fn(),
    allowConnection: vi.fn(),
    disconnectConnection: vi.fn(),
  },
}));

const notify = vi.fn();

const telegram: ConnectionInfo = {
  id: "telegram",
  name: "Telegram",
  description: "شغّل KAI عبر بوت تلغرام خاص بك",
  available: true,
  configured: true,
  token_set: true,
  enabled: true,
  running: true,
  bot_username: "kai_bot",
  bot_name: "KAI Bot",
  allowed_users: [111],
  allowed_chats: [-1001],
  allowlist_empty: false,
  pending_requests: [],
  last_error: null,
};

const upcoming: ConnectionInfo[] = [
  { id: "discord", name: "Discord", description: "قناة Discord", available: false, configured: false, enabled: false, running: false },
  { id: "whatsapp", name: "WhatsApp", description: "قناة WhatsApp", available: false, configured: false, enabled: false, running: false },
];

const baseConnections = [telegram, ...upcoming];

function renderPanel(initialLang: "ar" | "en" = "ar") {
  return render(
    <I18nProvider initialLang={initialLang}>
      <ConnectionsPanel notify={notify} />
    </I18nProvider>,
  );
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(api.connections).mockReset();
  vi.mocked(api.updateConnection).mockReset();
  vi.mocked(api.testConnection).mockReset();
  vi.mocked(api.allowConnection).mockReset();
  vi.mocked(api.disconnectConnection).mockReset();
  vi.mocked(api.connections).mockResolvedValue({ connections: baseConnections });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ConnectionsPanel", () => {
  it("renders Telegram status, bot link, masked token and coming-soon cards without fake buttons", async () => {
    vi.mocked(api.testConnection).mockResolvedValue({ ok: true, bot_username: "kai_bot", bot_name: "KAI Bot", bot_id: 1 });
    renderPanel();

    const tg = await screen.findByRole("region", { name: /Telegram/ });
    expect(within(tg).getByText("يعمل")).toBeInTheDocument();
    expect(within(tg).getByText("KAI Bot")).toBeInTheDocument();
    const link = within(tg).getByRole("link", { name: /@kai_bot/ });
    expect(link).toHaveAttribute("href", "https://t.me/kai_bot");
    expect(link).toHaveAttribute("target", "_blank");

    const tokenInput = within(tg).getByLabelText("توكن البوت") as HTMLInputElement;
    expect(tokenInput).toHaveAttribute("type", "password");
    expect(tokenInput).toHaveAttribute("autocomplete", "off");
    expect(tokenInput.value).toBe("");
    expect(within(tg).getByText("التوكن محفوظ بأمان")).toBeInTheDocument();
    expect((within(tg).getByLabelText("معرّفات المستخدمين المسموحين") as HTMLInputElement).value).toBe("111");
    expect((within(tg).getByLabelText("معرّفات المحادثات المسموحة (اختياري)") as HTMLInputElement).value).toBe("-1001");
    expect(within(tg).getByRole("switch", { name: "تشغيل البوت مع KAI" })).toHaveAttribute("aria-checked", "true");

    // Saved token is tested without echoing it in the field.
    fireEvent.click(within(tg).getByRole("button", { name: "اختبار الاتصال" }));
    await waitFor(() => expect(api.testConnection).toHaveBeenCalledWith("telegram", undefined));

    const soonRegion = screen.getByRole("region", { name: /قنوات أخرى/ });
    expect(within(soonRegion).getAllByText("قريباً")).toHaveLength(2);
    expect(within(soonRegion).getByText("Discord")).toBeInTheDocument();
    expect(within(soonRegion).getByText("WhatsApp")).toBeInTheDocument();
    expect(within(soonRegion).getByText(/ستُضاف Discord وWhatsApp/)).toBeInTheDocument();
    expect(within(soonRegion).queryAllByRole("button")).toHaveLength(0);
  });

  it("shows needs-token and empty-allowlist warnings when not configured", async () => {
    vi.mocked(api.connections).mockResolvedValue({
      connections: [{
        ...telegram,
        configured: false,
        token_set: false,
        enabled: false,
        running: false,
        bot_username: null,
        bot_name: null,
        allowed_users: [],
        allowed_chats: [],
        allowlist_empty: true,
      }, ...upcoming],
    });
    renderPanel();

    const tg = await screen.findByRole("region", { name: /Telegram/ });
    expect(within(tg).getByText("يحتاج توكن")).toBeInTheDocument();
    expect(within(tg).getByText("قائمة السماح فارغة")).toBeInTheDocument();
    expect(within(tg).getByText("أضف توكن BotFather ثم اضغط حفظ لتشغيل البوت.")).toBeInTheDocument();
    expect(within(tg).queryByRole("link")).not.toBeInTheDocument();
    expect(within(tg).getByRole("button", { name: "اختبار الاتصال" })).toBeDisabled();
    expect(within(tg).getByRole("button", { name: "قطع الاتصال" })).toBeDisabled();
    expect(within(tg).getByRole("switch", { name: "تشغيل البوت مع KAI" })).toHaveAttribute("aria-checked", "false");
  });

  it("shows error and stopped statuses", async () => {
    vi.mocked(api.connections).mockResolvedValue({
      connections: [{ ...telegram, running: false, last_error: "401 Unauthorized" }],
    });
    const first = renderPanel();
    let tg = await screen.findByRole("region", { name: /Telegram/ });
    expect(within(tg).getByText("خطأ")).toBeInTheDocument();
    expect(within(tg).getByText("401 Unauthorized")).toBeInTheDocument();
    first.unmount();

    vi.mocked(api.connections).mockResolvedValue({
      connections: [{ ...telegram, enabled: false, running: false, last_error: null }],
    });
    renderPanel();
    tg = await screen.findByRole("region", { name: /Telegram/ });
    expect(within(tg).getByText("متوقف")).toBeInTheDocument();
  });

  it("saves a new token and numeric allowlists, clears the token input, and omits a blank token later", async () => {
    const secret = "123456789:ABCdefGHIjklMNOpqrsTUVwxyz";
    const updated = { ...telegram, allowed_users: [111, 222], allowed_chats: [-1001, -1002] };
    vi.mocked(api.updateConnection).mockResolvedValue({ connection: updated });
    renderPanel();

    const tg = await screen.findByRole("region", { name: /Telegram/ });
    const tokenInput = within(tg).getByLabelText("توكن البوت") as HTMLInputElement;
    fireEvent.change(tokenInput, { target: { value: secret } });
    fireEvent.change(within(tg).getByLabelText("معرّفات المستخدمين المسموحين"), { target: { value: "111, 222" } });
    fireEvent.change(within(tg).getByLabelText("معرّفات المحادثات المسموحة (اختياري)"), { target: { value: "-1001, -1002" } });

    const saveButton = within(tg).getByRole("button", { name: "حفظ" });
    expect(saveButton).toBeEnabled();
    fireEvent.click(saveButton);

    await waitFor(() => expect(api.updateConnection).toHaveBeenCalledWith("telegram", {
      token: secret,
      allowed_users: [111, 222],
      allowed_chats: [-1001, -1002],
    }));
    await waitFor(() => expect(notify).toHaveBeenCalledWith("تم حفظ الإعدادات والتوكن بأمان"));
    expect(tokenInput.value).toBe("");
    expect(within(tg).getByText("التوكن محفوظ بأمان")).toBeInTheDocument();
    expect(tokenInput).toHaveAttribute("placeholder", "•••••••••••••••• (محفوظ)");
    expect(within(tg).getByText(/التوكن محفوظ ويعمل الآن/)).toBeInTheDocument();
    expect(notify.mock.calls.some((call) => String(call[0]).includes("ABCdef"))).toBe(false);

    vi.mocked(api.updateConnection).mockResolvedValue({
      connection: { ...updated, allowed_users: [111, 222, 333] },
    });
    fireEvent.change(within(tg).getByLabelText("معرّفات المستخدمين المسموحين"), { target: { value: "111, 222, 333" } });
    fireEvent.click(within(tg).getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(api.updateConnection).toHaveBeenLastCalledWith("telegram", {
      allowed_users: [111, 222, 333],
      allowed_chats: [-1001, -1002],
    }));
    await waitFor(() => expect(notify).toHaveBeenLastCalledWith("تم حفظ إعدادات الربط"));
  });

  it("rejects invalid token and numeric allowlist input before calling the API", async () => {
    renderPanel();
    const tg = await screen.findByRole("region", { name: /Telegram/ });

    fireEvent.change(within(tg).getByLabelText("توكن البوت"), { target: { value: "bad token!" } });
    expect(within(tg).getByText("صيغة التوكن غير صحيحة؛ استخدم التوكن من BotFather.")).toBeInTheDocument();
    expect(within(tg).getByRole("button", { name: "حفظ" })).toBeDisabled();
    expect(within(tg).getByRole("button", { name: "اختبار الاتصال" })).toBeDisabled();

    fireEvent.change(within(tg).getByLabelText("توكن البوت"), { target: { value: "" } });
    fireEvent.change(within(tg).getByLabelText("معرّفات المستخدمين المسموحين"), { target: { value: "abc, 12" } });
    expect(within(tg).getByText("معرّفات المستخدمين يجب أن تكون أرقاماً موجبة مفصولة بفواصل.")).toBeInTheDocument();
    expect(within(tg).getByRole("button", { name: "حفظ" })).toBeDisabled();

    fireEvent.change(within(tg).getByLabelText("معرّفات المستخدمين المسموحين"), { target: { value: "111" } });
    fireEvent.change(within(tg).getByLabelText("معرّفات المحادثات المسموحة (اختياري)"), { target: { value: "xyz" } });
    expect(within(tg).getByText("معرّفات المحادثات يجب أن تكون أرقاماً صحيحة مفصولة بفواصل.")).toBeInTheDocument();
    expect(within(tg).getByRole("button", { name: "حفظ" })).toBeDisabled();
    expect(api.updateConnection).not.toHaveBeenCalled();
  });

  it("tests a typed token without saving and displays success and failure results", async () => {
    const token = "123456:ABCdefGHIjklMNOpqrs";
    vi.mocked(api.testConnection)
      .mockResolvedValueOnce({ ok: true, bot_username: "my_kai_bot", bot_name: "My KAI", bot_id: 42 })
      .mockResolvedValueOnce({ ok: false, error: "Unauthorized" });
    renderPanel();

    const tg = await screen.findByRole("region", { name: /Telegram/ });
    fireEvent.change(within(tg).getByLabelText("توكن البوت"), { target: { value: token } });
    fireEvent.click(within(tg).getByRole("button", { name: "اختبار الاتصال" }));

    await waitFor(() => expect(api.testConnection).toHaveBeenCalledWith("telegram", token));
    expect(await within(tg).findByText("الاتصال ناجح")).toBeInTheDocument();
    expect(within(tg).getByText("My KAI")).toBeInTheDocument();
    expect(within(tg).getByText("@my_kai_bot")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("الاتصال ناجح");
    expect(api.updateConnection).not.toHaveBeenCalled();

    fireEvent.click(within(tg).getByRole("button", { name: "اختبار الاتصال" }));
    expect(await within(tg).findByText("Unauthorized")).toBeInTheDocument();
    expect(within(tg).getByText("تعذّر الاتصال")).toBeInTheDocument();
  });

  it("toggles the bot switch and updates the status", async () => {
    vi.mocked(api.updateConnection).mockResolvedValue({ connection: { ...telegram, enabled: false, running: false } });
    renderPanel();
    const tg = await screen.findByRole("region", { name: /Telegram/ });
    const toggle = within(tg).getByRole("switch", { name: "تشغيل البوت مع KAI" });

    fireEvent.click(toggle);
    await waitFor(() => expect(api.updateConnection).toHaveBeenCalledWith("telegram", { enabled: false }));
    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "false"));
    expect(within(tg).getByText("متوقف")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("تم إيقاف البوت");
  });

  it("lists pending requests and allows a user, updating the allowlist and removing the request", async () => {
    const pendingRequest = { user_id: 222, chat_id: 222, username: "sara", first_name: "Sara", last_name: "A", seen_at: 1700000000 };
    vi.mocked(api.connections).mockResolvedValue({
      connections: [{ ...telegram, pending_requests: [pendingRequest] }, ...upcoming],
    });
    vi.mocked(api.allowConnection).mockResolvedValue({
      connection: { ...telegram, allowed_users: [111, 222], pending_requests: [] },
    });
    renderPanel();

    const tg = await screen.findByRole("region", { name: /Telegram/ });
    const pendingRegion = within(tg).getByRole("region", { name: /طلبات تحتاج سماحاً/ });
    expect(within(pendingRegion).getByText("Sara A")).toBeInTheDocument();
    expect(within(pendingRegion).getByText("@sara")).toBeInTheDocument();
    expect(within(pendingRegion).getAllByText("222").length).toBeGreaterThanOrEqual(2);

    fireEvent.click(within(pendingRegion).getByRole("button", { name: /سماح: Sara A \(222\)/ }));
    await waitFor(() => expect(api.allowConnection).toHaveBeenCalledWith("telegram", { user_id: 222 }));
    await waitFor(() => expect(notify).toHaveBeenCalledWith("تمت إضافة المستخدم إلى قائمة السماح"));
    expect((within(tg).getByLabelText("معرّفات المستخدمين المسموحين") as HTMLInputElement).value).toBe("111, 222");
    expect(within(tg).queryByText("Sara A")).not.toBeInTheDocument();
    expect(within(tg).getByText("لا توجد طلبات معلّقة حالياً.")).toBeInTheDocument();
  });

  it("asks for confirmation before disconnecting and clears the local form after success", async () => {
    vi.mocked(api.disconnectConnection).mockResolvedValue({
      connection: {
        ...telegram,
        configured: false,
        token_set: false,
        enabled: false,
        running: false,
        bot_username: null,
        bot_name: null,
        allowed_users: [],
        allowed_chats: [],
        allowlist_empty: true,
        pending_requests: [],
        last_error: null,
      },
    });
    renderPanel();
    const tg = await screen.findByRole("region", { name: /Telegram/ });

    fireEvent.click(within(tg).getByRole("button", { name: "قطع الاتصال" }));
    let dialog = await screen.findByRole("dialog", { name: "قطع اتصال تلغرام؟" });
    fireEvent.click(within(dialog).getByRole("button", { name: "إلغاء" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(api.disconnectConnection).not.toHaveBeenCalled();

    fireEvent.click(within(tg).getByRole("button", { name: "قطع الاتصال" }));
    dialog = await screen.findByRole("dialog", { name: "قطع اتصال تلغرام؟" });
    fireEvent.click(within(dialog).getByRole("button", { name: "قطع الاتصال" }));

    await waitFor(() => expect(api.disconnectConnection).toHaveBeenCalledWith("telegram"));
    await waitFor(() => expect(notify).toHaveBeenCalledWith("تم قطع الاتصال"));
    expect(await within(tg).findByText("يحتاج توكن")).toBeInTheDocument();
    expect((within(tg).getByLabelText("معرّفات المستخدمين المسموحين") as HTMLInputElement).value).toBe("");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("polls every 10 seconds while enabled and picks up new pending requests", async () => {
    const pollHandlers: Array<() => void> = [];
    const realSetInterval = window.setInterval.bind(window);
    const intervalSpy = vi.spyOn(window, "setInterval").mockImplementation(((handler: TimerHandler, timeout?: number, ...args: unknown[]) => {
      if (timeout === 10_000 && typeof handler === "function") {
        pollHandlers.push(handler as () => void);
        return 999 as unknown as number;
      }
      return realSetInterval(handler, timeout, ...args);
    }) as typeof window.setInterval);
    const pendingRequest = { user_id: 333, chat_id: 333, username: "omar", first_name: "Omar" };
    vi.mocked(api.connections)
      .mockResolvedValueOnce({ connections: baseConnections })
      .mockResolvedValueOnce({ connections: [{ ...telegram, pending_requests: [pendingRequest] }, ...upcoming] });

    renderPanel();
    expect(await screen.findByRole("region", { name: /Telegram/ })).toBeInTheDocument();
    await waitFor(() => expect(intervalSpy).toHaveBeenCalledWith(expect.any(Function), 10_000));
    await waitFor(() => expect(pollHandlers.length).toBeGreaterThan(0));

    await act(async () => {
      pollHandlers[0]();
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(await screen.findByText("Omar")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: /Telegram/ })).getByText("@omar")).toBeInTheDocument();
  });

  it("shows load error with retry and an empty state", async () => {
    vi.mocked(api.connections)
      .mockRejectedValueOnce(new Error("gateway offline"))
      .mockResolvedValueOnce({ connections: baseConnections })
      .mockResolvedValueOnce({ connections: [] });

    const { unmount } = renderPanel();
    expect(await screen.findByText("gateway offline")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /إعادة المحاولة/ }));
    expect(await screen.findByRole("region", { name: /Telegram/ })).toBeInTheDocument();
    expect(api.connections).toHaveBeenCalledTimes(2);
    unmount();

    renderPanel();
    expect(await screen.findByText("لا توجد قنوات ربط بعد")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "تحديث" })).toBeInTheDocument();
  });

  it("adds Connections to the sidebar and renders English labels in LTR", async () => {
    const onView = vi.fn();
    const { unmount } = render(
      <I18nProvider>
        <Sidebar
          open view="chat" sessions={[]} currentSessionId={null} agentMode theme="dark"
          onView={onView} onNewChat={vi.fn()} onOpenSession={vi.fn()} onDeleteSession={vi.fn()}
          onToggleAgent={vi.fn()} onToggleTheme={vi.fn()} version="0.1.0"
        />
      </I18nProvider>,
    );
    fireEvent.click(screen.getByText("الربط"));
    expect(onView).toHaveBeenCalledWith("connections");
    unmount();

    localStorage.clear();
    renderPanel("en");
    expect(await screen.findByRole("heading", { level: 1, name: "Connections" })).toBeInTheDocument();
    expect(await screen.findByText("Running")).toBeInTheDocument();
    expect(await screen.findByText("Token stored securely")).toBeInTheDocument();
    expect(screen.getAllByText("Coming soon")).toHaveLength(2);
    expect(document.documentElement.dir).toBe("ltr");
  });
});
