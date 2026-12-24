import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import ConnectionsPanel from "../panels/ConnectionsPanel";
import MediaPanel from "../panels/MediaPanel";
import { api } from "../api";
import type {
  ChannelStatus, MediaConfigResponse, MediaFileInfo, MediaOperationResult,
} from "../types";

vi.mock("../api", () => ({
  api: {
    connections: vi.fn(),
    updateConnection: vi.fn(),
    testConnection: vi.fn(),
    allowConnection: vi.fn(),
    disconnectConnection: vi.fn(),
    channels: vi.fn(),
    updateChannel: vi.fn(),
    testChannel: vi.fn(),
    sendChannelMessage: vi.fn(),
    mediaConfig: vi.fn(),
    saveMediaConfig: vi.fn(),
    mediaFiles: vi.fn(),
    generateMediaImage: vi.fn(),
    mediaTts: vi.fn(),
    mediaStt: vi.fn(),
  },
}));

const notify = vi.fn();

const discord: ChannelStatus = {
  id: "discord", name: "Discord", description: "بوت Discord عبر REST API.", available: true,
  configured: true, configured_enabled: true, enabled: true, running: true, token_set: true, last4: "1234",
  secrets: { bot_token: { set: true, last4: "1234" }, public_key: { set: false, last4: "" } },
  application_id: "123456789012345678", api_base: "https://discord.com/api/v10",
  allowed_channels: ["123456789012345678"], allowed_users: [], bot_profile_id: "",
  poll_interval: 30, rate_limit: 20, rate_window: 60,
  errors: [], pending_requests: [{ user_id: "99", chat_id: "123" }], last_error: null,
  bot_token: "should-never-render-raw-token",
};
const slack: ChannelStatus = {
  id: "slack", name: "Slack", description: "Slack Web API.", available: true,
  configured: false, configured_enabled: false, enabled: false, running: false, token_set: false, last4: "",
  secrets: { bot_token: { set: false, last4: "" }, signing_secret: { set: true, last4: "wxyz" } },
  api_base: "https://slack.com/api", allowed_channels: [], allowed_users: [], bot_profile_id: "",
  poll_interval: 30, rate_limit: 20, rate_window: 60, errors: [], pending_requests: [], last_error: null,
};
const email: ChannelStatus = {
  id: "email", name: "Email", description: "بريد IMAP/SMTP.", available: true,
  configured: false, configured_enabled: false, enabled: false, running: false,
  secrets: { imap_password: { set: false, last4: "" }, smtp_password: { set: false, last4: "" } },
  imap_host: "", imap_port: 993, imap_username: "", imap_password: "", imap_ssl: true,
  smtp_host: "", smtp_port: 587, smtp_username: "", smtp_password: "", smtp_tls: "starttls",
  from_address: "", folder: "INBOX", allowed_senders: [], subject_prefix: "[KAI]",
  bot_profile_id: "", poll_interval: 30, rate_limit: 20, rate_window: 60,
  errors: [], pending_requests: [], last_error: null,
};

const channelsSeed = [
  { id: "telegram", name: "Telegram", description: "telegram", available: true, configured: false, enabled: false, running: false },
  discord, slack, email,
  { id: "sms", name: "SMS", description: "soon", available: false, configured: false, enabled: false, running: false },
];

function channelCard(name: string): HTMLElement {
  return screen.getByRole("heading", { level: 2, name }).closest("section") as HTMLElement;
}

function renderConnections() {
  return render(
    <I18nProvider initialLang="ar">
      <ConnectionsPanel notify={notify} />
    </I18nProvider>,
  );
}

const mediaSeed: MediaConfigResponse = {
  media: {
    image: {
      base_url: "https://api.example.com/v1", model: "gpt-image-1", mime: "image/png", size: "1024x1024",
      timeout: 120, api_key_set: true, api_key_last4: "abcd", configured: true,
    },
    tts: {
      base_url: "", model: "tts-1", mime: "audio/mpeg", voice: "alloy", timeout: 60,
      api_key_set: false, api_key_last4: "", configured: false,
    },
    stt: {
      base_url: "", model: "whisper-1", mime: "", language: "", timeout: 60,
      api_key_set: false, api_key_last4: "", configured: false,
    },
  },
};

const mediaFilesSeed: MediaFileInfo[] = [
  { name: "image-1.png", relative_path: "media/image-1.png", size: 2048, modified_at: 1700000000, mime: "image/png" },
];

function mediaSection(title: string): HTMLElement {
  return screen.getByRole("heading", { level: 2, name: title }).closest("section") as HTMLElement;
}

function renderMedia() {
  return render(
    <I18nProvider initialLang="ar">
      <MediaPanel notify={notify} />
    </I18nProvider>,
  );
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  for (const fn of [
    api.connections, api.channels, api.updateChannel, api.testChannel, api.sendChannelMessage,
    api.mediaConfig, api.saveMediaConfig, api.mediaFiles, api.generateMediaImage, api.mediaTts, api.mediaStt,
  ]) vi.mocked(fn).mockReset();
  vi.mocked(api.connections).mockResolvedValue({ connections: [] });
  vi.mocked(api.channels).mockResolvedValue({ channels: channelsSeed });
  vi.mocked(api.mediaConfig).mockResolvedValue(mediaSeed);
  vi.mocked(api.mediaFiles).mockResolvedValue({ files: mediaFilesSeed });
});

afterEach(() => {
  document.documentElement.dir = "rtl";
  vi.restoreAllMocks();
});

describe("Unified channel cards", () => {
  it("renders extra channel cards with last4-only secrets, connection test and send flows", async () => {
    vi.mocked(api.testChannel).mockResolvedValueOnce({ ok: true, id: "discord", message: "connected", latency_ms: 12, error: null, details: {} });
    vi.mocked(api.sendChannelMessage).mockResolvedValueOnce({ ok: true, message_id: "msg-1" });
    renderConnections();

    const discordTitle = await screen.findByRole("heading", { level: 2, name: "Discord" });
    expect(discordTitle).toBeInTheDocument();
    expect(await screen.findByRole("heading", { level: 2, name: "Slack" })).toBeInTheDocument();
    const discordCard = channelCard("Discord");
    expect(within(discordCard).getByText("مُهيأ")).toBeInTheDocument();
    expect(within(discordCard).getByText("يعمل")).toBeInTheDocument();
    expect(within(discordCard).getByText(/••••1234/)).toBeInTheDocument();
    expect(within(discordCard).getByText("غير مضبوط")).toBeInTheDocument();
    expect(within(discordCard).getByText(/طلبات معلّقة/)).toBeInTheDocument();
    expect(discordCard.textContent).not.toContain("should-never-render-raw-token");
    expect(screen.getByRole("heading", { level: 2, name: "Email" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 2, name: "SMS" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 2, name: "Telegram" })).not.toBeInTheDocument();

    fireEvent.click(within(discordCard).getByRole("button", { name: "اختبار الاتصال" }));
    await waitFor(() => expect(api.testChannel).toHaveBeenCalledWith("discord"));
    expect(await within(discordCard).findByText("connected (12 ms)")).toBeInTheDocument();
    expect(within(discordCard).getByText("الاتصال ناجح")).toBeInTheDocument();

    vi.mocked(api.testChannel).mockRejectedValueOnce(new Error("network down"));
    const slackCard = channelCard("Slack");
    fireEvent.click(within(slackCard).getByRole("button", { name: "اختبار الاتصال" }));
    expect(await within(slackCard).findByText("network down")).toBeInTheDocument();
    expect(within(slackCard).getByText("فشل الاتصال")).toBeInTheDocument();

    fireEvent.click(within(discordCard).getByRole("button", { name: "إرسال رسالة" }));
    fireEvent.click(within(discordCard).getByRole("button", { name: "إرسال" }));
    expect(within(discordCard).getByText("أدخل المستلم.")).toBeInTheDocument();
    expect(within(discordCard).getByText("أدخل نص الرسالة.")).toBeInTheDocument();
    expect(api.sendChannelMessage).not.toHaveBeenCalled();
    fireEvent.change(within(discordCard).getByLabelText("إلى"), { target: { value: "123456789012345678" } });
    fireEvent.change(within(discordCard).getByLabelText("نص الرسالة"), { target: { value: "مرحبا" } });
    fireEvent.click(within(discordCard).getByRole("button", { name: "إرسال" }));
    await waitFor(() => expect(api.sendChannelMessage).toHaveBeenCalledWith("discord", "123456789012345678", "مرحبا"));
    expect(await within(discordCard).findByText(/أُرسلت الرسالة/)).toBeInTheDocument();
    expect(within(discordCard).getByText(/msg-1/)).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("أُرسلت الرسالة.");

    vi.mocked(api.sendChannelMessage).mockRejectedValueOnce(new Error("HTTP 502: provider error"));
    fireEvent.change(within(discordCard).getByLabelText("نص الرسالة"), { target: { value: "اختبار فشل" } });
    fireEvent.click(within(discordCard).getByRole("button", { name: "إرسال" }));
    expect(await within(discordCard).findByText("HTTP 502: provider error")).toBeInTheDocument();
  });

  it("edits channel config locally, keeps blank secrets by omitting them, and saves real payload without leaking values", async () => {
    const updatedDiscord: ChannelStatus = {
      ...discord, allowed_channels: ["123456789012345678", "999"], poll_interval: 45,
      secrets: { bot_token: { set: true, last4: "9999" }, public_key: { set: false, last4: "" } },
    };
    vi.mocked(api.updateChannel).mockResolvedValue({ channel: updatedDiscord });
    renderConnections();
    await screen.findByRole("heading", { level: 2, name: "Discord" });
    let card = channelCard("Discord");
    fireEvent.click(within(card).getByRole("button", { name: "إعداد القناة" }));
    let dialog = screen.getByRole("dialog", { name: "إعداد القناة: Discord" });

    const tokenInput = within(dialog).getByLabelText("توكن بوت Discord") as HTMLInputElement;
    expect(tokenInput).toHaveAttribute("type", "password");
    expect(tokenInput.value).toBe("");
    expect(tokenInput).toHaveAttribute("placeholder", "اتركه فارغاً للإبقاء على المحفوظ");
    expect(within(dialog).getAllByText(/محفوظ ••••1234/).length).toBeGreaterThan(0);
    expect(dialog.textContent).not.toContain("should-never-render-raw-token");
    fireEvent.click(within(dialog).getAllByRole("button", { name: "إظهار المفتاح" })[0]);
    expect((within(dialog).getByLabelText("توكن بوت Discord") as HTMLInputElement).type).toBe("text");
    fireEvent.click(within(dialog).getAllByRole("button", { name: "إخفاء المفتاح" })[0]);

    fireEvent.change(within(dialog).getByLabelText("عنوان API (base_url)"), { target: { value: "ftp://bad" } });
    fireEvent.change(within(dialog).getByLabelText(/القنوات المسموحة/), { target: { value: "abc" } });
    fireEvent.change(within(dialog).getByLabelText("فترة الاستطلاع (ثانية)"), { target: { value: "0" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الإعداد" }));
    expect(within(dialog).getByText("أدخل عنوان https صحيحاً.")).toBeInTheDocument();
    expect(within(dialog).getByText("قائمة غير صالحة: تحقق من العناصر المفصولة بفواصل.")).toBeInTheDocument();
    expect(within(dialog).getByText("أدخل رقماً ضمن الحدود.")).toBeInTheDocument();
    expect(api.updateChannel).not.toHaveBeenCalled();

    fireEvent.change(within(dialog).getByLabelText("عنوان API (base_url)"), { target: { value: "https://discord.com/api/v10/" } });
    fireEvent.change(within(dialog).getByLabelText(/القنوات المسموحة/), { target: { value: "123456789012345678, 999" } });
    fireEvent.change(within(dialog).getByLabelText("فترة الاستطلاع (ثانية)"), { target: { value: "45" } });
    fireEvent.change(within(dialog).getByLabelText("توكن بوت Discord"), { target: { value: "new-secret-token-9999" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الإعداد" }));
    await waitFor(() => expect(api.updateChannel).toHaveBeenCalledTimes(1));
    const [channelId, payload] = vi.mocked(api.updateChannel).mock.calls[0];
    expect(channelId).toBe("discord");
    expect(payload).toEqual(expect.objectContaining({
      bot_token: "new-secret-token-9999",
      api_base: "https://discord.com/api/v10",
      allowed_channels: ["123456789012345678", "999"],
      poll_interval: 45,
      rate_limit: 20,
      rate_window: 60,
      enabled: true,
      application_id: "123456789012345678",
    }));
    expect("public_key" in payload).toBe(false);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    card = channelCard("Discord");
    expect(await within(card).findByText(/••••9999/)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("new-secret-token-9999");
    expect(JSON.stringify(localStorage)).not.toContain("new-secret-token-9999");
    expect(notify).toHaveBeenCalledWith("تم حفظ إعداد القناة.");

    // Re-open and save with blank secrets: they must be omitted to keep stored values.
    vi.mocked(api.updateChannel).mockResolvedValueOnce({ channel: updatedDiscord });
    fireEvent.click(within(card).getByRole("button", { name: "إعداد القناة" }));
    dialog = screen.getByRole("dialog", { name: "إعداد القناة: Discord" });
    fireEvent.change(within(dialog).getByLabelText("فترة الاستطلاع (ثانية)"), { target: { value: "50" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الإعداد" }));
    await waitFor(() => expect(api.updateChannel).toHaveBeenCalledTimes(2));
    const secondPayload = vi.mocked(api.updateChannel).mock.calls[1][1];
    expect(secondPayload.poll_interval).toBe(50);
    expect("bot_token" in secondPayload).toBe(false);
    expect("public_key" in secondPayload).toBe(false);

    // Raw server errors remain visible in the dialog.
    vi.mocked(api.updateChannel).mockRejectedValueOnce(new Error("config patch must be an object"));
    fireEvent.click(within(channelCard("Discord")).getByRole("button", { name: "إعداد القناة" }));
    dialog = screen.getByRole("dialog", { name: "إعداد القناة: Discord" });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الإعداد" }));
    expect(await within(dialog).findByText("config patch must be an object")).toBeInTheDocument();
    expect(within(dialog).getByText("تعذّر حفظ إعداد القناة")).toBeInTheDocument();
  });

  it("shows channel loading errors with retry and an empty state", async () => {
    vi.mocked(api.channels).mockRejectedValueOnce(new Error("channels layer offline"));
    renderConnections();
    expect(await screen.findByText("channels layer offline")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /إعادة المحاولة/ }));
    expect(await screen.findByRole("heading", { level: 2, name: "Discord" })).toBeInTheDocument();
    expect(api.channels).toHaveBeenCalledTimes(2);
  });

  it("renders English channel labels", async () => {
    render(
      <I18nProvider initialLang="en">
        <ConnectionsPanel notify={notify} />
      </I18nProvider>,
    );
    expect(await screen.findByRole("heading", { level: 2, name: "Discord" })).toBeInTheDocument();
    const card = channelCard("Discord");
    expect(within(card).getByText("Configured")).toBeInTheDocument();
    expect(within(card).getByText("Test connection")).toBeInTheDocument();
  });
});

describe("MediaPanel", () => {
  it("shows provider status and last4 only, validates config locally and saves real capability payloads", async () => {
    const updatedTts: MediaConfigResponse = {
      media: {
        ...mediaSeed.media,
        tts: {
          base_url: "https://api.example.com/v1", model: "tts-1", mime: "audio/mpeg", voice: "nova",
          timeout: 30, api_key_set: true, api_key_last4: "9999", configured: true,
        },
      },
    };
    vi.mocked(api.saveMediaConfig).mockResolvedValueOnce(updatedTts);
    renderMedia();

    const imageTitle = await screen.findByRole("heading", { level: 2, name: "توليد الصور" });
    expect(imageTitle).toBeInTheDocument();
    const imageCard = mediaSection("توليد الصور");
    const ttsCard = mediaSection("تحويل النص إلى كلام");
    expect(within(imageCard).getByText("مُهيأ")).toBeInTheDocument();
    expect(within(imageCard).getByText(/••••abcd/)).toBeInTheDocument();
    expect(within(ttsCard).getByText("غير مُهيأ")).toBeInTheDocument();
    expect(within(ttsCard).getByText("المفتاح غير مضبوط")).toBeInTheDocument();
    expect(within(imageCard).getByText(/المفاتيح سرية|المفتاح سري/)).toBeInTheDocument();
    const imageKey = within(imageCard).getByLabelText("مفتاح API") as HTMLInputElement;
    expect(imageKey.type).toBe("password");
    expect(imageKey.value).toBe("");
    expect(imageKey.placeholder).toBe("اتركه فارغاً للإبقاء على المفتاح المحفوظ");

    fireEvent.change(within(ttsCard).getByLabelText("عنوان الخدمة (base_url)"), { target: { value: "ftp://bad" } });
    fireEvent.change(within(ttsCard).getByLabelText("النموذج"), { target: { value: "" } });
    fireEvent.change(within(ttsCard).getByLabelText("المهلة (ثانية)"), { target: { value: "0" } });
    fireEvent.click(within(ttsCard).getByRole("button", { name: /حفظ إعداد الوسائط/ }));
    expect(within(ttsCard).getByText("عنوان الخدمة يجب أن يبدأ بـ http:// أو https://.")).toBeInTheDocument();
    expect(within(ttsCard).getByText("النموذج مطلوب.")).toBeInTheDocument();
    expect(within(ttsCard).getByText("المهلة يجب أن تكون رقماً بين 1 و600.")).toBeInTheDocument();
    expect(api.saveMediaConfig).not.toHaveBeenCalled();

    fireEvent.change(within(ttsCard).getByLabelText("عنوان الخدمة (base_url)"), { target: { value: "https://api.example.com/v1" } });
    fireEvent.change(within(ttsCard).getByLabelText("النموذج"), { target: { value: "tts-1" } });
    fireEvent.change(within(ttsCard).getByLabelText("المهلة (ثانية)"), { target: { value: "30" } });
    fireEvent.change(within(ttsCard).getByLabelText("الصوت"), { target: { value: "nova" } });
    fireEvent.change(within(ttsCard).getByLabelText("مفتاح API"), { target: { value: "sk-tts-secret-9999" } });
    fireEvent.click(within(ttsCard).getByRole("button", { name: /حفظ إعداد الوسائط/ }));
    await waitFor(() => expect(api.saveMediaConfig).toHaveBeenCalledTimes(1));
    expect(api.saveMediaConfig).toHaveBeenCalledWith({
      tts: {
        base_url: "https://api.example.com/v1", model: "tts-1", mime: "audio/mpeg", timeout: 30,
        voice: "nova", api_key: "sk-tts-secret-9999",
      },
    });
    await waitFor(() => expect(within(ttsCard).getByText("مُهيأ")).toBeInTheDocument());
    expect(within(ttsCard).getByText(/••••9999/)).toBeInTheDocument();
    expect((within(ttsCard).getByLabelText("مفتاح API") as HTMLInputElement).value).toBe("");
    expect(document.body.textContent).not.toContain("sk-tts-secret-9999");
    expect(JSON.stringify(localStorage)).not.toContain("sk-tts-secret-9999");
    expect(notify).toHaveBeenCalledWith("تم حفظ إعداد الوسائط.");

    // Saving image without typing a key must omit api_key.
    vi.mocked(api.saveMediaConfig).mockResolvedValueOnce(mediaSeed);
    fireEvent.change(within(imageCard).getByLabelText("المهلة (ثانية)"), { target: { value: "90" } });
    fireEvent.click(within(imageCard).getByRole("button", { name: /حفظ إعداد الوسائط/ }));
    await waitFor(() => expect(api.saveMediaConfig).toHaveBeenCalledTimes(2));
    const call = vi.mocked(api.saveMediaConfig).mock.calls[1][0];
    expect(call).toEqual({
      image: {
        base_url: "https://api.example.com/v1", model: "gpt-image-1", mime: "image/png", timeout: 90, size: "1024x1024",
      },
    });
    expect("api_key" in (call.image as Record<string, unknown>)).toBe(false);

    vi.mocked(api.saveMediaConfig).mockRejectedValueOnce(new Error("invalid media provider configuration"));
    fireEvent.change(within(ttsCard).getByLabelText("النموذج"), { target: { value: "tts-2" } });
    fireEvent.click(within(ttsCard).getByRole("button", { name: /حفظ إعداد الوسائط/ }));
    expect(await within(ttsCard).findByText("invalid media provider configuration")).toBeInTheDocument();
    expect(within(ttsCard).getByText("تعذّر حفظ إعداد الوسائط")).toBeInTheDocument();
  });

  it("runs real image, TTS and STT operations with validation, files listing and raw errors", async () => {
    vi.mocked(api.generateMediaImage).mockResolvedValueOnce({
      ok: true, name: "image-1.png", relative_path: "media/image-1.png", mime: "image/png", bytes: 2048,
      path: "E:\\data\\media\\image-1.png", metadata: {},
    } satisfies MediaOperationResult);
    vi.mocked(api.mediaTts).mockResolvedValueOnce({
      ok: true, name: "tts-1.mp3", relative_path: "media/tts-1.mp3", mime: "audio/mpeg", bytes: 4096, metadata: {},
    } satisfies MediaOperationResult);
    vi.mocked(api.mediaStt).mockResolvedValueOnce({
      ok: true, output: "مرحبا بالعالم", metadata: { text: "مرحبا بالعالم" },
    } satisfies MediaOperationResult);
    renderMedia();

    expect(await screen.findByText("image-1.png")).toBeInTheDocument();
    expect(screen.getByText("media/image-1.png")).toBeInTheDocument();
    expect(screen.getAllByText("2.0 KB").length).toBeGreaterThan(0);
    const imageTitle = screen.getByRole("heading", { level: 3, name: /توليد صورة/ });
    const imageCard = imageTitle.closest("section") as HTMLElement;

    fireEvent.click(within(imageCard).getByRole("button", { name: /توليد الصورة/ }));
    expect(within(imageCard).getByText("وصف الصورة مطلوب.")).toBeInTheDocument();
    expect(api.generateMediaImage).not.toHaveBeenCalled();
    fireEvent.change(within(imageCard).getByLabelText("وصف الصورة"), { target: { value: "قط أزرق" } });
    fireEvent.change(within(imageCard).getByLabelText("المقاس (اختياري)"), { target: { value: "big" } });
    fireEvent.click(within(imageCard).getByRole("button", { name: /توليد الصورة/ }));
    expect(within(imageCard).getByText("مقاس الصورة يجب أن يكون بصيغة 1024x1024.")).toBeInTheDocument();
    fireEvent.change(within(imageCard).getByLabelText("المقاس (اختياري)"), { target: { value: "1024x1024" } });
    fireEvent.click(within(imageCard).getByRole("button", { name: /توليد الصورة/ }));
    await waitFor(() => expect(api.generateMediaImage).toHaveBeenCalledWith({ prompt: "قط أزرق", size: "1024x1024" }));
    expect(await within(imageCard).findByText("تم توليد الصورة")).toBeInTheDocument();
    expect(within(imageCard).getByText("image-1.png")).toBeInTheDocument();

    const ttsTitle = screen.getByRole("heading", { level: 3, name: /تحويل النص إلى كلام/ });
    const ttsCard = ttsTitle.closest("section") as HTMLElement;
    fireEvent.click(within(ttsCard).getByRole("button", { name: /توليد الصوت/ }));
    expect(within(ttsCard).getByText("النص مطلوب.")).toBeInTheDocument();
    fireEvent.change(within(ttsCard).getByLabelText("النص"), { target: { value: "مرحبا" } });
    fireEvent.change(within(ttsCard).getByLabelText("الصوت (اختياري)"), { target: { value: "nova" } });
    fireEvent.change(within(ttsCard).getByLabelText("الصيغة (اختياري)"), { target: { value: "mp3" } });
    fireEvent.click(within(ttsCard).getByRole("button", { name: /توليد الصوت/ }));
    await waitFor(() => expect(api.mediaTts).toHaveBeenCalledWith({ text: "مرحبا", voice: "nova", format: "mp3" }));
    expect(await within(ttsCard).findByText("تم توليد الصوت")).toBeInTheDocument();

    const sttTitle = screen.getByRole("heading", { level: 3, name: /تحويل الكلام إلى نص/ });
    const sttCard = sttTitle.closest("section") as HTMLElement;
    fireEvent.click(within(sttCard).getByRole("button", { name: /تحويل إلى نص/ }));
    expect(within(sttCard).getByText("مسار الملف مطلوب.")).toBeInTheDocument();
    fireEvent.change(within(sttCard).getByLabelText("مسار الملف الصوتي"), { target: { value: "uploads/note.mp3" } });
    fireEvent.change(within(sttCard).getByLabelText("اللغة (اختياري)"), { target: { value: "ar" } });
    fireEvent.click(within(sttCard).getByRole("button", { name: /تحويل إلى نص/ }));
    await waitFor(() => expect(api.mediaStt).toHaveBeenCalledWith({ path: "uploads/note.mp3", language: "ar" }));
    expect(await within(sttCard).findByText("مرحبا بالعالم")).toBeInTheDocument();
    expect(within(sttCard).getByText("النص المستخرج")).toBeInTheDocument();

    vi.mocked(api.mediaTts).mockRejectedValueOnce(new Error("tts provider timed out"));
    fireEvent.click(within(ttsCard).getByRole("button", { name: /توليد الصوت/ }));
    expect(await within(ttsCard).findByText("tts provider timed out")).toBeInTheDocument();
    expect(within(ttsCard).getByText("فشل تنفيذ عملية الوسائط")).toBeInTheDocument();
    expect(vi.mocked(api.mediaFiles).mock.calls.length).toBeGreaterThanOrEqual(3);
  });

  it("shows real load errors, retry, empty files state and English labels", async () => {
    vi.mocked(api.mediaConfig).mockRejectedValueOnce(new Error("media config unavailable"));
    vi.mocked(api.mediaFiles).mockResolvedValue({ files: [] });
    renderMedia();
    expect(await screen.findByText("media config unavailable")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /إعادة المحاولة/ }));
    expect(await screen.findByRole("heading", { level: 2, name: "توليد الصور" })).toBeInTheDocument();
    expect(await screen.findByText("لا توجد ملفات وسائط بعد.")).toBeInTheDocument();
    expect(api.mediaConfig).toHaveBeenCalledTimes(2);
  });

  it("renders English labels", async () => {
    render(
      <I18nProvider initialLang="en">
        <MediaPanel notify={notify} />
      </I18nProvider>,
    );
    expect(await screen.findByRole("heading", { level: 1, name: "Media" })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { level: 2, name: "Image generation" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Text to speech" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: /Generate image/ })).toBeInTheDocument();
  });
});
