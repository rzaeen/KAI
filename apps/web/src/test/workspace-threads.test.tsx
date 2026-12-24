import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import Sidebar from "../components/Sidebar";
import UnifiedModelPicker from "../components/UnifiedModelPicker";
import DetailsPanel from "../components/DetailsPanel";
import ChatView, { type LiveState } from "../components/ChatView";
import { api } from "../api";
import type { BotInfo, BotThread, ModelEntry, SessionPreview } from "../types";

vi.mock("../api", () => ({
  api: {
    sessionPreviews: vi.fn(),
  },
}));

const notify = vi.fn();

const bots: BotInfo[] = [
  {
    id: "default", slug: "default", name: "KAI", title: "", description: "", avatar: "", persona: "",
    provider: null, model: null, skill_names: [], disabled_skills: [], allowed_tools: null,
    workspace_subdir: null, language: "ar", approval_policy: "inherit", channels: [],
    is_default: true, created_at: 1, updated_at: 1,
  },
  {
    id: "bot-writer", slug: "writer", name: "Writer", title: "", description: "", avatar: "", persona: "",
    provider: null, model: null, skill_names: [], disabled_skills: [], allowed_tools: null,
    workspace_subdir: null, language: "ar", approval_policy: "inherit", channels: [],
    is_default: false, created_at: 2, updated_at: 2,
  },
];

const threads: BotThread[] = [
  { id: 1, bot_id: "default", title: "موضوع يعمل", session_id: "thread-1", state: "running", archived: false, last_activity_at: 10, created_at: 9, updated_at: 10 },
  { id: 2, bot_id: "default", title: "موضوع يحتاجني", session_id: "thread-2", state: "needs", archived: false, last_activity_at: 11, created_at: 9, updated_at: 11 },
  { id: 3, bot_id: "bot-writer", title: "موضوع منجز", session_id: "thread-3", state: "done", archived: false, last_activity_at: 12, created_at: 9, updated_at: 12 },
  { id: 4, bot_id: "bot-writer", title: "موضوع فاشل", session_id: "thread-4", state: "failed", archived: false, last_activity_at: 13, created_at: 9, updated_at: 13 },
  { id: 5, bot_id: "bot-writer", title: "موضوع مؤرشف", session_id: "thread-5", state: "archived", archived: true, last_activity_at: 14, created_at: 9, updated_at: 14 },
];

const previews: SessionPreview[] = [
  { id: 1, url: "/api/media/files/shot.png", title: "لقطة الاختبار", kind: "screenshot", created_at: 1700000000 },
];

const models: ModelEntry[] = [
  { provider: "openai", id: "gpt-4o", label: "GPT-4o", size: "", family: "", local: false, key: "openai:gpt-4o" },
  { provider: "ollama", id: "qwen3", label: "Qwen3", size: "", family: "", local: true, key: "ollama:qwen3" },
];

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
  vi.mocked(api.sessionPreviews).mockReset();
  vi.mocked(api.sessionPreviews).mockResolvedValue({ previews });
});

afterEach(() => {
  localStorage.clear();
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
  vi.restoreAllMocks();
});

describe("Workspace sidebar threads", () => {
  it("renders bots with threads under each bot, live state text+icons, and archive/restore actions", () => {
    const onOpenThread = vi.fn();
    const onArchiveThread = vi.fn();
    const onRestoreThread = vi.fn();
    const onCreateThread = vi.fn();
    render(
      <I18nProvider>
        <Sidebar
          open view="chat" sessions={[]} currentSessionId={null} agentMode theme="dark"
          onView={vi.fn()} onNewChat={vi.fn()} onOpenSession={vi.fn()} onDeleteSession={vi.fn()}
          onToggleAgent={vi.fn()} onToggleTheme={vi.fn()} version="1.0.0"
          workspace={{
            bots, threadsByBot: { default: threads.slice(0, 2), "bot-writer": threads.slice(2) },
            activeThreadId: 1, onOpenThread, onCreateThread, onArchiveThread, onRestoreThread,
          }}
        />
      </I18nProvider>,
    );
    expect(screen.getByText("Writer")).toBeInTheDocument();
    for (const label of ["يعمل", "يحتاجك", "تم", "فشل", "مؤرشف"]) {
      expect(screen.getAllByText(label).length).toBeGreaterThan(0);
    }
    const runningRow = screen.getByTitle("موضوع يعمل");
    expect(runningRow).toHaveAttribute("aria-current", "true");
    expect(runningRow.querySelector("svg")).not.toBeNull();
    fireEvent.click(runningRow);
    expect(onOpenThread).toHaveBeenCalledWith(threads[0]);
    fireEvent.click(screen.getByRole("button", { name: "أرشفة الموضوع: موضوع يحتاجني" }));
    expect(onArchiveThread).toHaveBeenCalledWith(threads[1]);
    fireEvent.click(screen.getByRole("button", { name: "استعادة الموضوع: موضوع مؤرشف" }));
    expect(onRestoreThread).toHaveBeenCalledWith(threads[4]);
    fireEvent.click(screen.getByRole("button", { name: "موضوع جديد: Writer" }));
    expect(onCreateThread).toHaveBeenCalledWith("bot-writer");
    expect(screen.getByRole("button", { name: "الغرف" })).toBeInTheDocument();
  });

  it("renders rooms and terminal toggle sections when provided", () => {
    const onOpenRoom = vi.fn();
    const onCreateRoom = vi.fn();
    const onToggleTerminal = vi.fn();
    render(
      <I18nProvider>
        <Sidebar
          open view="rooms" sessions={[]} currentSessionId={null} agentMode theme="dark"
          onView={vi.fn()} onNewChat={vi.fn()} onOpenSession={vi.fn()} onDeleteSession={vi.fn()}
          onToggleAgent={vi.fn()} onToggleTheme={vi.fn()} version="1.0.0"
          workspace={{
            bots: [], threadsByBot: {}, activeThreadId: null, onOpenThread: vi.fn(), onCreateThread: vi.fn(),
            onArchiveThread: vi.fn(), onRestoreThread: vi.fn(),
            rooms: [{ id: 3, title: "غرفة التنسيق", revision: 1, members: ["default"], created_at: 1, updated_at: 1 }],
            activeRoomId: 3, onOpenRoom, onCreateRoom,
            terminalOpen: false, onToggleTerminal,
            terminalTree: { devices: [{ id: "local", name: "local", kind: "local", folders: [{ path: "C:/ws", sessions: [{ id: "t1", title: "shell", state: "running", created_at: 1 }] }] }] },
          }}
        />
      </I18nProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: /غرفة التنسيق/ }));
    expect(onOpenRoom).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "إنشاء غرفة" }));
    expect(onCreateRoom).toHaveBeenCalled();
    const toggles = screen.getAllByRole("button", { name: "فتح/إغلاق الطرفية" });
    expect(toggles.length).toBeGreaterThanOrEqual(2);
    fireEvent.click(toggles[0]);
    expect(onToggleTerminal).toHaveBeenCalled();
  });
});

describe("UnifiedModelPicker", () => {
  it("opens a unified model/thinking popover and changes model and agent mode through callbacks", () => {
    const onChange = vi.fn();
    const onToggleAgent = vi.fn();
    render(
      <I18nProvider>
        <UnifiedModelPicker models={models} activeKey="openai:gpt-4o" onChange={onChange} agentMode onToggleAgent={onToggleAgent} />
      </I18nProvider>,
    );
    const pill = screen.getByRole("button", { name: /النموذج والتفكير: gpt-4o/ });
    expect(screen.queryByRole("dialog", { name: "النموذج والتفكير" })).not.toBeInTheDocument();
    fireEvent.click(pill);
    const menu = screen.getByRole("dialog", { name: "النموذج والتفكير" });
    const select = within(menu).getByLabelText("اختر النموذج");
    fireEvent.change(select, { target: { value: "ollama:qwen3" } });
    expect(onChange).toHaveBeenCalledWith("ollama:qwen3");
    expect(screen.queryByRole("dialog", { name: "النموذج والتفكير" })).not.toBeInTheDocument();
    fireEvent.click(pill);
    fireEvent.click(screen.getByRole("switch", { name: /التفكير/ }));
    expect(onToggleAgent).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "النموذج والتفكير" })).not.toBeInTheDocument();
  });
});

describe("DetailsPanel", () => {
  it("shows thread/session/model/tools/evidence/receipts/previews and closes", async () => {
    const onClose = vi.fn();
    const onOpenPreviews = vi.fn();
    render(
      <I18nProvider>
        <DetailsPanel
          open onClose={onClose} thread={threads[0]} session={{ id: "s1", title: "جلسة الموضوع", created_at: 1, updated_at: 2, message_count: 4 }}
          sessionId="s1" modelLabel="gpt-4o" toolsUsed={["terminal", "file_manager", "terminal"]}
          evidence={{ status: "verified", entries: [{ kind: "test_summary", source: "pytest", ok: true, detail: "4 passed", ts: 1 }] }}
          usage={{ prompt_tokens: 10, completion_tokens: 5, total_tokens: 15 }}
          receipts={[{ id: 7, attempt: 2, status: "succeeded", error: "", created_at: 1700000000 }]}
          onOpenPreviews={onOpenPreviews}
        />
      </I18nProvider>,
    );
    const panel = screen.getByRole("complementary", { name: "تفاصيل الجلسة" });
    expect(within(panel).getByText("موضوع يعمل")).toBeInTheDocument();
    expect(within(panel).getByText("جلسة الموضوع")).toBeInTheDocument();
    expect(within(panel).getByText("gpt-4o")).toBeInTheDocument();
    expect(within(panel).getByText("terminal")).toBeInTheDocument();
    expect(within(panel).getAllByText("terminal")).toHaveLength(1);
    expect(within(panel).getByText("مُتحقق")).toBeInTheDocument();
    expect(within(panel).getByText("#2")).toBeInTheDocument();
    expect(await within(panel).findByText("لقطة الاختبار")).toBeInTheDocument();
    expect(api.sessionPreviews).toHaveBeenCalledWith("s1");
    fireEvent.click(within(panel).getByRole("button", { name: "فتح لوحة المعاينة" }));
    expect(onOpenPreviews).toHaveBeenCalled();
    fireEvent.click(within(panel).getByRole("button", { name: "إغلاق التفاصيل" }));
    expect(onClose).toHaveBeenCalled();
  });

  it("never requests previews without a session and shows real empty/error states", async () => {
    vi.mocked(api.sessionPreviews).mockRejectedValueOnce(new Error("previews unavailable"));
    const view = render(
      <I18nProvider>
        <DetailsPanel open onClose={vi.fn()} thread={null} session={null} sessionId={null} modelLabel="" toolsUsed={[]} evidence={null} usage={null} receipts={[]} />
      </I18nProvider>,
    );
    const panel = screen.getByRole("complementary", { name: "تفاصيل الجلسة" });
    expect(within(panel).getByText("محادثة عادية بلا موضوع")).toBeInTheDocument();
    expect(within(panel).getByText("لا توجد جلسة نشطة")).toBeInTheDocument();
    expect(within(panel).getByText("لم تُستخدم أدوات في هذه الجلسة بعد.")).toBeInTheDocument();
    expect(api.sessionPreviews).not.toHaveBeenCalled();
    view.unmount();

    render(
      <I18nProvider>
        <DetailsPanel open onClose={vi.fn()} thread={null} session={null} sessionId="s2" modelLabel="" toolsUsed={[]} evidence={null} usage={null} receipts={[]} />
      </I18nProvider>,
    );
    expect(await screen.findByText("previews unavailable")).toBeInTheDocument();
  });
});

describe("ChatView activity timeline and read-only thread state", () => {
  const live: LiveState = { sessionId: null, content: "", tools: [], error: "", status: "idle", usage: null };
  it("shows activity timeline, receipts, approvals and archived read-only note", () => {
    const onSend = vi.fn();
    render(
      <I18nProvider>
        <ChatView
          messages={[{ id: "a1", role: "assistant", content: "النتيجة النهائية", toolCalls: [{ id: "t1", name: "terminal", arguments: {} }], toolResults: [{ id: "t1", name: "terminal", ok: true, output: "ok" }] }]}
          live={live} connected running={false} approvals={[{ id: "ap1", tool: "file_manager", arguments: {}, level: "write", summary: "write" }]}
          agentMode statusText="جاهز" onSend={onSend} onStop={vi.fn()} onRetry={vi.fn()} onApproval={vi.fn()}
          onAttach={vi.fn(async () => "")} onSuggestion={vi.fn()} onToggleAgent={vi.fn()}
          sessionId="s1" onToggleDetails={vi.fn()} detailsOpen={false} readOnly
          receipts={[{ id: 1, attempt: 1, status: "failed", error: "provider timeout" }]}
        />
      </I18nProvider>,
    );
    expect(screen.getByRole("region", { name: "خط النشاط" })).toBeInTheDocument();
    expect(screen.getByText("استدعاء أداة")).toBeInTheDocument();
    expect(screen.getByText("بانتظار الموافقة")).toBeInTheDocument();
    expect(screen.getByText("provider timeout")).toBeInTheDocument();
    expect(screen.getByText("النتيجة النهائية")).toBeInTheDocument();
    expect(screen.getByText("هذا الموضوع مؤرشف؛ استعده قبل الإرسال.")).toBeInTheDocument();
    expect(screen.getByLabelText("اكتب رسالتك لكاي…")).toBeDisabled();
    expect(screen.getByRole("button", { name: "إرسال" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "فتح التفاصيل" })).toBeInTheDocument();
  });
});
