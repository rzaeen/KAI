import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import ChatView, { type LiveState } from "../components/ChatView";
import PwaInstallControl, { OfflineBadge } from "../components/PwaInstallControl";
import { isStandaloneMode, useOnlineStatus, type BeforeInstallPromptEvent } from "../lib/pwa";

const live: LiveState = { sessionId: null, content: "", tools: [], error: "", status: "idle", usage: null };

function renderChat(props: Partial<React.ComponentProps<typeof ChatView>> = {}) {
  const onSend = vi.fn();
  render(
    <I18nProvider initialLang="ar">
      <ChatView
        messages={[]} live={live} connected running={false} approvals={[]} agentMode statusText="جاهز"
        onSend={onSend} onStop={vi.fn()} onRetry={vi.fn()} onApproval={vi.fn()} onAttach={vi.fn(async () => "")}
        onSuggestion={vi.fn()} onToggleAgent={vi.fn()}
        {...props}
      />
    </I18nProvider>,
  );
  return { onSend };
}

function OnlineProbe() {
  const online = useOnlineStatus();
  return <span data-testid="online">{online ? "online" : "offline"}</span>;
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
});

afterEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
});

describe("PWA offline state", () => {
  it("tracks online/offline window events and renders the offline badge", () => {
    render(
      <I18nProvider>
        <OnlineProbe />
        <OfflineBadge />
      </I18nProvider>,
    );
    expect(screen.getByTestId("online")).toHaveTextContent("online");
    expect(screen.getByText("غير متصل")).toBeInTheDocument();

    act(() => { window.dispatchEvent(new Event("offline")); });
    expect(screen.getByTestId("online")).toHaveTextContent("offline");
    act(() => { window.dispatchEvent(new Event("online")); });
    expect(screen.getByTestId("online")).toHaveTextContent("online");
  });

  it("disables sending and suggestions while offline with a clear message and preserves the draft", () => {
    const { onSend } = renderChat({ offline: true });
    const input = screen.getByLabelText("اكتب رسالتك لكاي…") as HTMLTextAreaElement;
    expect(input).not.toBeDisabled();
    fireEvent.change(input, { target: { value: "رسالة أثناء الانقطاع" } });
    expect(input.value).toBe("رسالة أثناء الانقطاع");
    expect(screen.getByText("لا يوجد اتصال بالإنترنت؛ الإرسال معطّل حتى يعود الاتصال.")).toBeInTheDocument();
    const send = screen.getByRole("button", { name: "إرسال" });
    expect(send).toBeDisabled();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onSend).not.toHaveBeenCalled();
    for (const suggestion of document.querySelectorAll(".suggestion")) {
      expect(suggestion).toBeDisabled();
    }
  });

  it("keeps sending enabled when online", () => {
    const { onSend } = renderChat({ offline: false });
    const input = screen.getByLabelText("اكتب رسالتك لكاي…");
    fireEvent.change(input, { target: { value: "مرحبا" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onSend).toHaveBeenCalledWith("مرحبا");
  });
});

describe("PWA install control", () => {
  it("shows concise Android/desktop instructions and the honest store note when no prompt is available", () => {
    render(<I18nProvider><PwaInstallControl /></I18nProvider>);
    const button = screen.getByRole("button", { name: "تثبيت التطبيق" });
    fireEvent.click(button);
    const dialog = screen.getByRole("dialog", { name: "تثبيت KAI كتطبيق" });
    expect(dialog).toHaveTextContent("ليس نشراً في App Store أو Google Play");
    expect(dialog).toHaveTextContent("نشر المتاجر يتطلب حسابات مطورين");
    expect(dialog).toHaveTextContent("أندرويد (Chrome أو Edge)");
    expect(dialog).toHaveTextContent("الحاسوب (Chrome أو Edge)");
    expect(dialog).toHaveTextContent("إضافة إلى الشاشة الرئيسية");
    fireEvent.click(screen.getByRole("button", { name: "حسناً" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("stores beforeinstallprompt, calls prompt on click and hides the control after acceptance", async () => {
    render(<I18nProvider><PwaInstallControl /></I18nProvider>);
    const prompt = vi.fn(async () => undefined);
    const event = new Event("beforeinstallprompt", { cancelable: true }) as BeforeInstallPromptEvent;
    Object.assign(event, {
      prompt,
      userChoice: Promise.resolve({ outcome: "accepted", platform: "web" }),
    });
    act(() => { window.dispatchEvent(event); });
    expect(event.defaultPrevented).toBe(true);

    const button = screen.getByRole("button", { name: "تثبيت التطبيق" });
    fireEvent.click(button);
    await waitFor(() => expect(prompt).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.queryByRole("button", { name: "تثبيت التطبيق" })).not.toBeInTheDocument());
  });

  it("keeps the button after dismissal and hides it on appinstalled", async () => {
    render(<I18nProvider><PwaInstallControl /></I18nProvider>);
    const event = new Event("beforeinstallprompt", { cancelable: true }) as BeforeInstallPromptEvent;
    Object.assign(event, {
      prompt: vi.fn(async () => undefined),
      userChoice: Promise.resolve({ outcome: "dismissed", platform: "web" }),
    });
    act(() => { window.dispatchEvent(event); });
    fireEvent.click(screen.getByRole("button", { name: "تثبيت التطبيق" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "تثبيت التطبيق" })).toBeEnabled());
    act(() => { window.dispatchEvent(new Event("appinstalled")); });
    expect(screen.queryByRole("button", { name: "تثبيت التطبيق" })).not.toBeInTheDocument();
  });

  it("detects standalone display mode safely", () => {
    expect(typeof isStandaloneMode()).toBe("boolean");
    const original = window.matchMedia;
    Object.defineProperty(window, "matchMedia", {
      configurable: true,
      writable: true,
      value: vi.fn(() => ({ matches: true, media: "(display-mode: standalone)" })),
    });
    expect(isStandaloneMode()).toBe(true);
    Object.defineProperty(window, "matchMedia", { configurable: true, writable: true, value: original });
  });
});
