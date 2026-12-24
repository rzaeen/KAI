import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import RoomsPanel from "../panels/RoomsPanel";
import { api } from "../api";
import type { BotInfo, RoomDetail, RoomSummary } from "../types";

vi.mock("../api", () => ({
  api: {
    rooms: vi.fn(),
    createRoom: vi.fn(),
    room: vi.fn(),
    updateRoom: vi.fn(),
    addRoomMember: vi.fn(),
    removeRoomMember: vi.fn(),
    sendRoomMessage: vi.fn(),
    addRoomMemory: vi.fn(),
    deleteRoomMemory: vi.fn(),
  },
  ApiError: class ApiError extends Error {
    status: number;
    constructor(message: string, status: number) { super(message); this.status = status; }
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
  {
    id: "bot-research", slug: "research", name: "Researcher", title: "", description: "", avatar: "", persona: "",
    provider: null, model: null, skill_names: [], disabled_skills: [], allowed_tools: null,
    workspace_subdir: null, language: "en", approval_policy: "inherit", channels: [],
    is_default: false, created_at: 3, updated_at: 3,
  },
];

const roomSummary: RoomSummary = {
  id: 1, title: "غرفة التنسيق", revision: 3, members: ["default", "bot-writer"],
  member_details: [
    { bot_id: "default", role: "member", joined_at: 1 },
    { bot_id: "bot-writer", role: "member", joined_at: 2 },
  ],
  created_at: 10, updated_at: 20, memory_count: 1, message_count: 1, last_message_at: 20,
};
const roomDetail: RoomDetail = {
  ...roomSummary,
  memory: [{ id: 5, room_id: 1, content: "قرار مشترك: الاختبار أولاً", kind: "fact", tags: "قرار", created_by: "user", created_at: 15 }],
  messages: [{ id: 9, room_id: 1, sender_type: "user", sender_id: "user", content: "مرحبا بالفريق", mentions: [], created_at: 12 }],
};

function renderPanel(overrides: Partial<React.ComponentProps<typeof RoomsPanel>> = {}) {
  const onActiveRoomChange = vi.fn();
  const onRoomsChanged = vi.fn();
  const view = render(
    <I18nProvider initialLang="ar">
      <RoomsPanel bots={bots} activeRoomId={1} onActiveRoomChange={onActiveRoomChange} onRoomsChanged={onRoomsChanged} notify={notify} {...overrides} />
    </I18nProvider>,
  );
  return { ...view, onActiveRoomChange, onRoomsChanged };
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  for (const fn of [
    api.rooms, api.createRoom, api.room, api.updateRoom, api.addRoomMember, api.removeRoomMember,
    api.sendRoomMessage, api.addRoomMemory, api.deleteRoomMemory,
  ]) vi.mocked(fn).mockReset();
  vi.mocked(api.rooms).mockResolvedValue({ rooms: [roomSummary] });
  vi.mocked(api.room).mockResolvedValue({ room: roomDetail });
  vi.mocked(api.createRoom).mockResolvedValue({ room: { ...roomSummary, id: 9, title: "غرفة جديدة" } });
  vi.mocked(api.updateRoom).mockResolvedValue({ room: { ...roomSummary, title: "عنوان محدّث", revision: 4 } });
  vi.mocked(api.addRoomMember).mockResolvedValue({ room: { ...roomSummary, members: [...roomSummary.members, "bot-new"], revision: 4 } });
  vi.mocked(api.removeRoomMember).mockResolvedValue({ room: { ...roomSummary, members: ["default"], revision: 4 } });
  vi.mocked(api.sendRoomMessage).mockResolvedValue({
    message: { id: 10, room_id: 1, sender_type: "user", sender_id: "user", content: "@writer مرحبا", mentions: ["bot-writer"], created_at: 30 },
    replies: [{ id: 11, room_id: 1, sender_type: "bot", sender_id: "bot-writer", content: "رد الكاتب", mentions: [], created_at: 31 }],
    mentioned: ["bot-writer"], unmatched_mentions: ["unknown-bot"],
    room: { ...roomSummary, revision: 4 },
  });
  vi.mocked(api.addRoomMemory).mockResolvedValue({ memory: { id: 6, room_id: 1, content: "ذكرى جديدة", kind: "fact", tags: "مهم", created_by: "user", created_at: 32 } });
  vi.mocked(api.deleteRoomMemory).mockResolvedValue({ deleted: true, id: 5 });
});

afterEach(() => {
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
  vi.restoreAllMocks();
});

function openCreateModal() {
  fireEvent.click(screen.getByRole("button", { name: /إنشاء غرفة/ }));
  return screen.getByRole("dialog", { name: "غرفة جديدة" });
}

describe("RoomsPanel", () => {
  it("lists rooms, loads room messages and shared memory, and selects rooms", async () => {
    const { onActiveRoomChange } = renderPanel({ activeRoomId: 1 });
    expect(await screen.findByRole("heading", { level: 2, name: "غرفة التنسيق" })).toBeInTheDocument();
    expect(api.room).toHaveBeenCalledWith(1);
    expect(screen.getByText("مرحبا بالفريق")).toBeInTheDocument();
    expect(screen.getByText("قرار مشترك: الاختبار أولاً")).toBeInTheDocument();
    expect(screen.getByText(/revision 3/)).toBeInTheDocument();
    expect(screen.getByText("KAI")).toBeInTheDocument();
    expect(screen.getByText("Writer")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /غرفة التنسيق.*r3/ }));
    expect(onActiveRoomChange).toHaveBeenCalledWith(1);
  });

  it("creates a room with title/member validation, selected bots and raw server errors", async () => {
    const { onActiveRoomChange } = renderPanel({ activeRoomId: null });
    await screen.findByText("غرفة التنسيق");
    let dialog = openCreateModal();
    fireEvent.click(within(dialog).getByRole("button", { name: "إنشاء" }));
    expect(within(dialog).getByText("اسم الغرفة مطلوب.")).toBeInTheDocument();
    expect(api.createRoom).not.toHaveBeenCalled();

    fireEvent.change(within(dialog).getByLabelText("اسم الغرفة"), { target: { value: "غرفة جديدة" } });
    fireEvent.click(within(dialog).getByLabelText(/Researcher/));
    vi.mocked(api.createRoom).mockRejectedValueOnce(new Error("title conflict on server"));
    fireEvent.click(within(dialog).getByRole("button", { name: "إنشاء" }));
    expect(await within(dialog).findByText("title conflict on server")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("اسم الغرفة")).toHaveValue("غرفة جديدة");

    fireEvent.click(within(dialog).getByRole("button", { name: "إنشاء" }));
    await waitFor(() => expect(api.createRoom).toHaveBeenLastCalledWith({ title: "غرفة جديدة", member_ids: ["bot-research"] }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "غرفة جديدة" })).not.toBeInTheDocument());
    expect(onActiveRoomChange).toHaveBeenCalledWith(9);
    expect(notify).toHaveBeenCalledWith("أُنشئت الغرفة.");
  });

  it("sends @mentions to bots, shows replies/unmatched mentions, and requires message input", async () => {
    renderPanel({ activeRoomId: 1 });
    await screen.findByRole("heading", { level: 2, name: "غرفة التنسيق" });
    const composer = screen.getByLabelText("اكتب رسالة… أشر إلى بوت بـ @slug");
    fireEvent.click(screen.getByRole("button", { name: "إرسال للغرفة" }));
    expect(screen.getByText("اكتب نص الرسالة.")).toBeInTheDocument();
    expect(api.sendRoomMessage).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "@writer" }));
    expect(composer).toHaveValue("@writer ");
    fireEvent.change(composer, { target: { value: "@writer مرحبا" } });
    fireEvent.click(screen.getByRole("button", { name: "إرسال للغرفة" }));
    await waitFor(() => expect(api.sendRoomMessage).toHaveBeenCalledWith(1, {
      text: "@writer مرحبا", sender_type: "user", sender_id: "user",
    }));
    expect(await screen.findByText("رد الكاتب")).toBeInTheDocument();
    expect(screen.getByText(/إشارات غير مطابقة لأعضاء:/)).toHaveTextContent("@unknown-bot");
    expect(composer).toHaveValue("");
  });

  it("adds and deletes shared memory with explicit confirmation and shows raw errors", async () => {
    renderPanel({ activeRoomId: 1 });
    await screen.findByRole("heading", { level: 2, name: "غرفة التنسيق" });
    fireEvent.click(screen.getByRole("button", { name: /إضافة للذاكرة/ }));
    expect(screen.getByText("اكتب محتوى الذاكرة.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("محتوى الذاكرة المشتركة"), { target: { value: "ذكرى جديدة" } });
    fireEvent.change(screen.getByLabelText("الوسوم"), { target: { value: "مهم" } });
    fireEvent.click(screen.getByRole("button", { name: /إضافة للذاكرة/ }));
    await waitFor(() => expect(api.addRoomMemory).toHaveBeenCalledWith(1, {
      content: "ذكرى جديدة", kind: "fact", tags: "مهم", created_by: "user", confirm: true,
    }));
    expect(await screen.findByText("ذكرى جديدة")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("أُضيفت إلى ذاكرة الغرفة.");

    fireEvent.click(screen.getAllByRole("button", { name: /حذف الذكرى/ })[0]);
    let dialog = screen.getByRole("dialog", { name: "حذف ذكرى الغرفة؟" });
    vi.mocked(api.deleteRoomMemory).mockRejectedValueOnce(new Error("room memory not found"));
    fireEvent.click(within(dialog).getByRole("button", { name: "حذف الذكرى" }));
    expect(await within(dialog).findByText("room memory not found")).toBeInTheDocument();
    vi.mocked(api.deleteRoomMemory).mockResolvedValueOnce({ deleted: true, id: 5 });
    fireEvent.click(within(dialog).getByRole("button", { name: "حذف الذكرى" }));
    await waitFor(() => expect(api.deleteRoomMemory).toHaveBeenLastCalledWith(1, 6));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(notify).toHaveBeenCalledWith("حُذفت ذكرى الغرفة.");
  });

  it("fences member and rename updates with revision and handles 409 conflicts by reloading", async () => {
    renderPanel({ activeRoomId: 1 });
    await screen.findByRole("heading", { level: 2, name: "غرفة التنسيق" });
    const addSelect = screen.getByLabelText("بوت للإضافة");
    fireEvent.change(addSelect, { target: { value: "bot-research" } });
    vi.mocked(api.addRoomMember).mockRejectedValueOnce(new Error("room revision conflict"));
    fireEvent.click(screen.getByRole("button", { name: "إضافة" }));
    expect(await screen.findByText(/تعارض revision/)).toBeInTheDocument();
    expect(screen.getByText(/room revision conflict/)).toBeInTheDocument();
    await waitFor(() => expect(vi.mocked(api.room).mock.calls.length).toBeGreaterThanOrEqual(2));

    vi.mocked(api.addRoomMember).mockResolvedValueOnce({ room: { ...roomSummary, members: ["default", "bot-writer", "bot-research"], revision: 4 } });
    fireEvent.change(screen.getByLabelText("بوت للإضافة"), { target: { value: "bot-research" } });
    fireEvent.click(screen.getByRole("button", { name: "إضافة" }));
    await waitFor(() => expect(api.addRoomMember).toHaveBeenLastCalledWith(1, { bot_id: "bot-research", revision: 3 }));

    fireEvent.click(screen.getByRole("button", { name: "إزالة العضو: Writer" }));
    await waitFor(() => expect(api.removeRoomMember).toHaveBeenCalledWith(1, "bot-writer", 4));

    fireEvent.click(screen.getByRole("button", { name: /تعديل: غرفة التنسيق/ }));
    const dialog = screen.getByRole("dialog", { name: /تعديل: غرفة التنسيق/ });
    fireEvent.change(within(dialog).getByLabelText("اسم الغرفة"), { target: { value: "عنوان محدّث" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(api.updateRoom).toHaveBeenCalledWith(1, { title: "عنوان محدّث", revision: 4 }));
  });

  it("shows empty, loading and raw error states with retry", async () => {
    vi.mocked(api.rooms).mockRejectedValueOnce(new Error("rooms backend down"));
    const { unmount } = renderPanel({ activeRoomId: null });
    expect(await screen.findByText("rooms backend down")).toBeInTheDocument();
    vi.mocked(api.rooms).mockResolvedValueOnce({ rooms: [] });
    fireEvent.click(screen.getByRole("button", { name: /إعادة المحاولة/ }));
    expect(await screen.findByText("لا توجد غرف بعد")).toBeInTheDocument();
    expect(screen.getByText("أنشئ غرفة وأضف بوتات لتنسيق العمل معاً.")).toBeInTheDocument();
    unmount();

    vi.mocked(api.room).mockRejectedValueOnce(new Error("room detail missing"));
    renderPanel({ activeRoomId: 1 });
    expect(await screen.findByText("room detail missing")).toBeInTheDocument();
  });

  it("renders English labels", async () => {
    render(
      <I18nProvider initialLang="en">
        <RoomsPanel bots={bots} activeRoomId={1} onActiveRoomChange={vi.fn()} notify={notify} />
      </I18nProvider>,
    );
    expect(await screen.findByRole("heading", { level: 1, name: "Rooms" })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { level: 2, name: "غرفة التنسيق" })).toBeInTheDocument();
    expect(screen.getByText("Shared memory")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send to room" })).toBeInTheDocument();
  });
});
