import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import ChatView, { type LiveState } from "../components/ChatView";
import Sidebar from "../components/Sidebar";
import type { QueuedPrompt } from "../lib/chatStore";
import type { UIMessage } from "../types";

const live: LiveState = { sessionId: "s1", content: "", tools: [], error: "", status: "idle", usage: null };

function baseProps(overrides: Partial<React.ComponentProps<typeof ChatView>> = {}): React.ComponentProps<typeof ChatView> {
  return {
    messages: [], live, connected: true, running: false, approvals: [], agentMode: true, statusText: "جاهز", loading: false,
    onSend: vi.fn(() => true), onStop: vi.fn(), onRetry: vi.fn(), onApproval: vi.fn(),
    onAttach: vi.fn(async () => ""), onToggleAgent: vi.fn(), onSuggestion: vi.fn(),
    draft: "", scopeKey: "s:s1", onDraftChange: vi.fn(),
    queue: [], queuePaused: false, onEnqueue: vi.fn(), onRemoveQueued: vi.fn(), onSendQueued: vi.fn(), onResumeQueue: vi.fn(),
    ...overrides,
  };
}

function renderChat(overrides: Partial<React.ComponentProps<typeof ChatView>> = {}) {
  const props = baseProps(overrides);
  const view = render(<I18nProvider><ChatView {...props} /></I18nProvider>);
  const rerender = (next: Partial<React.ComponentProps<typeof ChatView>>) => {
    const merged = { ...props, ...next };
    view.rerender(<I18nProvider><ChatView {...merged} /></I18nProvider>);
  };
  return { ...view, props, rerender };
}

const input = () => screen.getByLabelText("اكتب رسالتك لكاي…") as HTMLTextAreaElement;

describe("ChatView busy Enter and drafts", () => {
  it("queues the prompt instead of dropping it while the chat is running", () => {
    const onEnqueue = vi.fn();
    const onSend = vi.fn(() => true);
    renderChat({ running: true, onEnqueue, onSend });
    fireEvent.change(input(), { target: { value: "سؤال ثانٍ" } });
    fireEvent.keyDown(input(), { key: "Enter" });
    expect(onEnqueue).toHaveBeenCalledWith("سؤال ثانٍ");
    expect(onSend).not.toHaveBeenCalled();
    expect(input().value).toBe("");
  });

  it("holds Enter while the busy state is unknown and sends once it is known idle", () => {
    const onSend = vi.fn(() => true);
    const { rerender } = renderChat({ loading: true, onSend });
    fireEvent.change(input(), { target: { value: "رسالة معلقة" } });
    fireEvent.keyDown(input(), { key: "Enter" });
    expect(onSend).not.toHaveBeenCalled();
    expect(input().value).toBe("رسالة معلقة");
    rerender({ loading: false });
    expect(onSend).toHaveBeenCalledWith("رسالة معلقة");
    expect(input().value).toBe("");
  });

  it("queues a held Enter if the chat turned out busy once the state became known", () => {
    const onSend = vi.fn(() => true);
    const onEnqueue = vi.fn();
    const { rerender } = renderChat({ loading: true, onSend, onEnqueue });
    fireEvent.change(input(), { target: { value: "اصطفاف" } });
    fireEvent.keyDown(input(), { key: "Enter" });
    rerender({ loading: false, running: true });
    expect(onEnqueue).toHaveBeenCalledWith("اصطفاف");
    expect(onSend).not.toHaveBeenCalled();
    expect(input().value).toBe("");
  });

  it("drops a held Enter on Stop but keeps the text in the composer", () => {
    const onSend = vi.fn(() => true);
    const onStop = vi.fn();
    const { rerender } = renderChat({ loading: true, onSend, onStop });
    fireEvent.change(input(), { target: { value: "لا ترسلها" } });
    fireEvent.keyDown(input(), { key: "Enter" });
    rerender({ loading: true, running: true });
    fireEvent.click(screen.getByText("إيقاف المهمة"));
    expect(onStop).toHaveBeenCalled();
    rerender({ loading: false, running: false });
    expect(onSend).not.toHaveBeenCalled();
    expect(input().value).toBe("لا ترسلها");
  });

  it("drops a held Enter when the user edits the words", () => {
    const onSend = vi.fn(() => true);
    const { rerender } = renderChat({ loading: true, onSend });
    fireEvent.change(input(), { target: { value: "قديم" } });
    fireEvent.keyDown(input(), { key: "Enter" });
    fireEvent.change(input(), { target: { value: "جديد" } });
    rerender({ loading: false });
    expect(onSend).not.toHaveBeenCalled();
    expect(input().value).toBe("جديد");
  });

  it("keeps the draft if the submit is refused so no words are lost", () => {
    const onSend = vi.fn(() => false);
    renderChat({ onSend });
    fireEvent.change(input(), { target: { value: "احتفظ بها" } });
    fireEvent.keyDown(input(), { key: "Enter" });
    expect(onSend).toHaveBeenCalledWith("احتفظ بها");
    expect(input().value).toBe("احتفظ بها");
  });

  it("restores the saved draft when switching conversation scope and reports edits", () => {
    const onDraftChange = vi.fn();
    const { rerender } = renderChat({ scopeKey: "s:s1", draft: "مسودة الأولى", onDraftChange });
    expect(input().value).toBe("مسودة الأولى");
    rerender({ scopeKey: "s:s2", draft: "مسودة الثانية" });
    expect(input().value).toBe("مسودة الثانية");
    fireEvent.change(input(), { target: { value: "معدلة" } });
    expect(onDraftChange).toHaveBeenCalledWith("معدلة");
  });
});

describe("ChatView queue panel and automatic messages", () => {
  const queue: QueuedPrompt[] = [
    { id: "q1", text: "متابعة لاحقاً", createdAt: 1 },
    { id: "q2", text: "نتيجة مهمة خلفية", automatic: true, createdAt: 2 },
  ];

  it("renders queued prompts, marks automatic ones and wires all actions", () => {
    const onRemoveQueued = vi.fn();
    const onSendQueued = vi.fn();
    const onResumeQueue = vi.fn();
    renderChat({ queue, queuePaused: true, onRemoveQueued, onSendQueued, onResumeQueue });
    expect(screen.getByText(/قيد الانتظار/)).toBeInTheDocument();
    expect(screen.getByText("متابعة لاحقاً")).toBeInTheDocument();
    expect(screen.getByText("أُضيفت تلقائياً من النظام، ليست من كلماتك")).toBeInTheDocument();
    expect(screen.getByText("الطابور متوقف بعد إيقاف المهمة")).toBeInTheDocument();
    expect(screen.getByText(/1 تلقائي/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "استئناف الإرسال" }));
    expect(onResumeQueue).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getAllByLabelText("إرسال الآن")[0]);
    expect(onSendQueued).toHaveBeenCalledWith("q1");

    fireEvent.click(screen.getAllByLabelText("إزالة من الطابور")[1]);
    expect(onRemoveQueued).toHaveBeenCalledWith("q2");
  });

  it("shows the automatic badge only on gateway-added user messages", () => {
    const messages: UIMessage[] = [
      { id: "u1", role: "user", content: "رسالة عادية" },
      { id: "u2", role: "user", content: "رسالة من البوابة", automatic: true },
    ];
    renderChat({ messages });
    expect(screen.getAllByText("أُضيفت تلقائياً")).toHaveLength(1);
    expect(screen.getByText("رسالة عادية")).toBeInTheDocument();
  });
});

describe("Sidebar pins", () => {
  it("sorts pinned conversations first and toggles pin state", () => {
    const onTogglePin = vi.fn();
    const sessions = [
      { id: "s1", title: "الأولى", created_at: 1, updated_at: 1 },
      { id: "s2", title: "الثانية", created_at: 2, updated_at: 2 },
      { id: "s3", title: "الثالثة", created_at: 3, updated_at: 3 },
    ];
    render(
      <I18nProvider>
        <Sidebar open view="chat" sessions={sessions} currentSessionId={null} agentMode theme="dark" pinned={["s1"]}
          onView={vi.fn()} onNewChat={vi.fn()} onOpenSession={vi.fn()} onDeleteSession={vi.fn()}
          onToggleAgent={vi.fn()} onToggleTheme={vi.fn()} version="0.1.0" onTogglePin={onTogglePin} />
      </I18nProvider>,
    );
    const items = Array.from(document.querySelectorAll(".session-item")).map((el) => el.textContent);
    expect(items[0]).toContain("الأولى");
    fireEvent.click(screen.getByRole("button", { name: /إلغاء التثبيت: الأولى/ }));
    expect(onTogglePin).toHaveBeenCalledWith("s1");
    fireEvent.click(screen.getByRole("button", { name: /تثبيت المحادثة: الثانية/ }));
    expect(onTogglePin).toHaveBeenCalledWith("s2");
  });
});
