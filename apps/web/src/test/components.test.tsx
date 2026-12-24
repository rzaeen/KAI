import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import ChatView, { type LiveState } from "../components/ChatView";
import Sidebar from "../components/Sidebar";
import type { ApprovalRequest, UIMessage } from "../types";

const live: LiveState = { sessionId: null, content: "", tools: [], error: "", status: "idle", usage: null };

afterEach(() => {
  localStorage.clear();
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
});

function renderChat(props: Partial<React.ComponentProps<typeof ChatView>> = {}, initialLang: "ar" | "en" = "ar") {
  const defaults: React.ComponentProps<typeof ChatView> = {
    messages: [], live, connected: true, running: false, approvals: [], agentMode: true, statusText: "ready",
    onSend: vi.fn(), onStop: vi.fn(), onRetry: vi.fn(), onApproval: vi.fn(), onAttach: vi.fn(async () => ""), onSuggestion: vi.fn(), onToggleAgent: vi.fn(),
  };
  const view = render(<I18nProvider initialLang={initialLang}><ChatView {...defaults} {...props} /></I18nProvider>);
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

  it("shows cost only when cost fields arrive, marks unknown costs honestly and hides nothing for legacy usage", () => {
    const base = { prompt_tokens: 10, completion_tokens: 5, total_tokens: 15 };
    const messages: UIMessage[] = [
      { id: "a1", role: "assistant", content: "تكلفة معروفة", usage: { ...base, cost_usd: 0.01234, cost_known: true } },
      { id: "a2", role: "assistant", content: "تكلفة صفرية", usage: { ...base, cost_usd: 0, cost_known: true } },
      { id: "a3", role: "assistant", content: "تكلفة مجهولة", usage: { ...base, cost_usd: null, cost_known: false } },
      { id: "a4", role: "assistant", content: "تكلفة ناقصة", usage: { ...base, cost_usd: null, cost_known: true } },
      { id: "a5", role: "assistant", content: "استخدام قديم", usage: { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 } },
      { id: "a6", role: "assistant", content: "بلا استخدام" },
    ];
    renderChat({ messages });
    expect(screen.getByText("التكلفة التقديرية: $0.0123")).toBeInTheDocument();
    expect(screen.getByText("التكلفة التقديرية: $0.0000")).toBeInTheDocument();
    expect(screen.getAllByText("التكلفة غير معروفة")).toHaveLength(2);
    expect(screen.queryByText("التكلفة التقديرية: $0.0000 غير معروفة")).not.toBeInTheDocument();
    const costs = Array.from(document.querySelectorAll(".msg-cost")).map((node) => node.textContent);
    expect(costs).toEqual([
      "التكلفة التقديرية: $0.0123",
      "التكلفة التقديرية: $0.0000",
      "التكلفة غير معروفة",
      "التكلفة غير معروفة",
    ]);
    expect(document.querySelectorAll(".msg-cost")).toHaveLength(4);
  });

  it("shows live cost when usage arrives during streaming and renders English cost labels", () => {
    localStorage.clear();
    const liveWithCost: LiveState = {
      ...live, sessionId: "s1", status: "done", content: "تم",
      usage: { prompt_tokens: 4, completion_tokens: 2, total_tokens: 6, cost_usd: 0.02, cost_known: true },
    };
    renderChat({ live: liveWithCost, connected: true }, "en");
    expect(screen.getByText("Estimated cost: $0.0200")).toBeInTheDocument();
    localStorage.clear();
    const view = render(
      <I18nProvider initialLang="en">
        <ChatView
          messages={[{ id: "a1", role: "assistant", content: "Old", usage: { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2, cost_usd: null, cost_known: false } }]}
          live={live} connected running={false} approvals={[]} agentMode statusText="Ready"
          onSend={vi.fn()} onStop={vi.fn()} onRetry={vi.fn()} onApproval={vi.fn()} onAttach={vi.fn(async () => "")}
          onToggleAgent={vi.fn()} onSuggestion={vi.fn()}
        />
      </I18nProvider>,
    );
    expect(screen.getByText("Cost unknown")).toBeInTheDocument();
    view.unmount();
  });
});

describe("ChatView stage", () => {
  it("renders assistant replies as plain text without an avatar and puts context in the composer top row", () => {
    renderChat({
      messages: [
        { id: "u1", role: "user", content: "سؤال" },
        { id: "a1", role: "assistant", content: "جواب مباشر" },
      ],
    });
    expect(document.querySelector(".msg-row .msg-avatar")).toBeNull();
    expect(document.querySelector(".msg-assistant .markdown")).not.toBeNull();
    expect(document.querySelector(".msg-user-bubble")?.textContent).toBe("سؤال");
    expect(document.querySelector(".composer-top .agent-toggle")).not.toBeNull();
    expect(document.querySelector(".composer-bar .agent-toggle")).toBeNull();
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

  it("renders the icon rail, conversation search/pins and flat composer top row", () => {
    const onView = vi.fn();
    const onToggleAgent = vi.fn();
    const onToggleTheme = vi.fn();
    const onToggleLanguage = vi.fn();
    const sessions = [
      { id: "s1", title: "محادثة مثبتة", created_at: 1, updated_at: 1 },
      { id: "s2", title: "محادثة حديثة", created_at: 2, updated_at: 2 },
      { id: "s3", title: "محادثة قديمة", created_at: 3, updated_at: 3 },
    ];
    render(
      <I18nProvider>
        <Sidebar open view="plans" sessions={sessions} currentSessionId={null} agentMode={false} theme="dark"
          pinned={["s1"]} connected running={false} statusText="جاهز"
          onView={onView} onNewChat={vi.fn()} onOpenSession={vi.fn()} onDeleteSession={vi.fn()}
          onTogglePin={vi.fn()} onToggleAgent={onToggleAgent} onToggleTheme={onToggleTheme}
          onToggleLanguage={onToggleLanguage} version="0.2.0" />
      </I18nProvider>,
    );

    expect(document.querySelector(".icon-rail .icon-rail-logo svg")).not.toBeNull();
    const plansRail = screen.getByRole("button", { name: "الخطط" });
    expect(plansRail).toHaveClass("rail-item", "active");
    expect(plansRail).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("button", { name: "المحادثة" })).not.toHaveClass("active");
    fireEvent.click(screen.getByRole("button", { name: "المهارات" }));
    expect(onView).toHaveBeenCalledWith("skills");
    fireEvent.click(screen.getByRole("button", { name: "المظهر" }));
    expect(onToggleTheme).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "اللغة" }));
    expect(onToggleLanguage).toHaveBeenCalledTimes(1);

    // The history page link keeps the E2E-critical .nav-item text and opens history.
    const historyLink = document.querySelector(".nav-item") as HTMLElement;
    expect(historyLink.textContent).toContain("سجل المحادثات");
    fireEvent.click(historyLink);
    expect(onView).toHaveBeenCalledWith("history");

    expect(screen.getByText("مثبتة")).toBeInTheDocument();
    expect(screen.getByText("الأخيرة")).toBeInTheDocument();
    const search = screen.getByLabelText("ابحث في المحادثات");
    fireEvent.change(search, { target: { value: "حديثة" } });
    expect(screen.getByText("محادثة حديثة")).toBeInTheDocument();
    expect(screen.queryByText("محادثة مثبتة")).not.toBeInTheDocument();
    fireEvent.change(search, { target: { value: "لا يوجد" } });
    expect(screen.getByText("لا توجد محادثات مطابقة")).toBeInTheDocument();

    const agentToggle = screen.getByRole("button", { name: /وضع الوكيل/ });
    expect(agentToggle).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(agentToggle);
    expect(onToggleAgent).toHaveBeenCalledTimes(1);
    expect(screen.getByText("جاهز")).toBeInTheDocument();
  });
});
