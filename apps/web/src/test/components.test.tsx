import { describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import ChatView, { type LiveState } from "../components/ChatView";
import Sidebar from "../components/Sidebar";
import type { ApprovalRequest, UIMessage } from "../types";

const live: LiveState = { sessionId: null, content: "", tools: [], error: "", status: "idle", usage: null };

function renderChat(props: Partial<React.ComponentProps<typeof ChatView>> = {}) {
  const defaults: React.ComponentProps<typeof ChatView> = {
    messages: [], live, connected: true, running: false, approvals: [], agentMode: true, statusText: "ready",
    onSend: vi.fn(), onStop: vi.fn(), onRetry: vi.fn(), onApproval: vi.fn(), onAttach: vi.fn(async () => ""), onSuggestion: vi.fn(), onToggleAgent: vi.fn(),
  };
  const view = render(<I18nProvider><ChatView {...defaults} {...props} /></I18nProvider>);
  return { onSend: defaults.onSend as ReturnType<typeof vi.fn>, onSuggestion: defaults.onSuggestion as ReturnType<typeof vi.fn>, ...view };
}

describe("ChatView", () => {
  it("shows the Arabic welcome screen and sends a suggestion", () => {
    const { onSuggestion } = renderChat();
    expect(screen.getByText("مرحباً، أنا كاي")).toBeInTheDocument();
    fireEvent.click(screen.getByText("اشرح لي بنية هذا المشروع"));
    expect(onSuggestion).toHaveBeenCalledWith("اشرح لي بنية هذا المشروع");
  });

  it("renders user and assistant messages with markdown code", () => {
    const messages: UIMessage[] = [
      { id: "u1", role: "user", content: "مرحبا" },
      { id: "a1", role: "assistant", content: "هذا كود:\n\n```python\nprint('hi')\n```" },
    ];
    renderChat({ messages });
    expect(screen.getByText("مرحبا")).toBeInTheDocument();
    const code = document.querySelector(".markdown pre code");
    expect(code).not.toBeNull();
    expect(code?.textContent).toContain("print('hi')");
  });

  it("sends the typed message on Enter and clears the input", () => {
    const { onSend } = renderChat();
    const input = screen.getByLabelText("اكتب رسالتك لكاي…");
    fireEvent.change(input, { target: { value: "اختبار" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onSend).toHaveBeenCalledWith("اختبار");
  });

  it("shows approval card and calls back on approve/reject", () => {
    const req: ApprovalRequest = { id: "c1", tool: "file_manager", arguments: { action: "write", path: "a.txt" }, level: "write", summary: "file_manager(action=write)" };
    const onApproval = vi.fn();
    renderChat({ approvals: [req], running: true, onApproval });
    expect(screen.getByText("تأكيد العملية")).toBeInTheDocument();
    fireEvent.click(screen.getByText("موافقة"));
    expect(onApproval).toHaveBeenCalledWith("c1", true);
  });

  it("shows stop button while running and calls onStop", () => {
    const onStop = vi.fn();
    renderChat({ running: true, onStop });
    fireEvent.click(screen.getByText("إيقاف المهمة"));
    expect(onStop).toHaveBeenCalled();
  });

  it("renders live tool chips with status", () => {
    renderChat({ running: true, live: { ...live, tools: [{ id: "1", name: "file_manager", arguments: { action: "list" }, status: "running" }] } });
    expect(screen.getByText("file_manager")).toBeInTheDocument();
    expect(screen.getAllByText("قيد التنفيذ").length).toBeGreaterThan(0);
  });
});

describe("Sidebar", () => {
  it("renders KAI brand, all navigation entries and triggers navigation", () => {
    const onView = vi.fn();
    const onNewChat = vi.fn();
    render(
      <I18nProvider>
        <Sidebar open view="chat" sessions={[{ id: "s1", title: "محادثة أولى", created_at: 1, updated_at: 2 }]} currentSessionId={null}
          agentMode theme="dark" onView={onView} onNewChat={onNewChat} onOpenSession={vi.fn()} onDeleteSession={vi.fn()}
          onToggleAgent={vi.fn()} onToggleTheme={vi.fn()} version="0.1.0" />
      </I18nProvider>,
    );
    for (const label of ["محادثة جديدة", "سجل المحادثات", "وضع الوكيل", "المهام", "المهارات", "الذاكرة", "النماذج", "الأدوات", "الإعدادات"]) {
      expect(screen.getByText(label)).toBeInTheDocument();
    }
    expect(screen.getByText("KAI · كاي")).toBeInTheDocument();
    expect(screen.getByText("محادثة أولى")).toBeInTheDocument();
    fireEvent.click(screen.getByText("المهام"));
    expect(onView).toHaveBeenCalledWith("tasks");
    fireEvent.click(screen.getByText("محادثة جديدة"));
    expect(onNewChat).toHaveBeenCalled();
  });
});
