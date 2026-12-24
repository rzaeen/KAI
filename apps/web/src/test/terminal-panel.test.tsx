import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import TerminalPanel from "../panels/TerminalPanel";
import { api } from "../api";
import type { TerminalTreeResponse } from "../types";

vi.mock("../api", () => ({
  api: {
    terminalTree: vi.fn(),
    createTerminal: vi.fn(),
    deleteTerminal: vi.fn(),
    terminalOutput: vi.fn(),
    terminalInput: vi.fn(),
    terminalStreamUrl: vi.fn((id: string) => `ws://localhost/api/terminals/${id}/stream?token=test`),
  },
}));

class FakeWebSocket {
  static OPEN = 1;
  static CLOSED = 3;
  static instances: FakeWebSocket[] = [];
  url: string;
  readyState = 0;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  send = vi.fn();
  close = vi.fn(() => { this.readyState = FakeWebSocket.CLOSED; });
  constructor(url: string) {
    this.url = url;
    FakeWebSocket.instances.push(this);
  }
  open() {
    this.readyState = FakeWebSocket.OPEN;
    this.onopen?.();
  }
  message(payload: unknown) {
    this.onmessage?.({ data: JSON.stringify(payload) });
  }
  disconnect() {
    this.readyState = FakeWebSocket.CLOSED;
    this.onclose?.();
  }
}

const notify = vi.fn();
const tree: TerminalTreeResponse = {
  devices: [
    {
      id: "local", name: "هذا الجهاز", kind: "local",
      folders: [
        { path: "/workspace", sessions: [{ id: "t1", title: "بناء الواجهة", state: "running", created_at: 100 }] },
        { path: "/workspace/logs", sessions: [] },
      ],
    },
    {
      id: "ssh:prod", name: "prod", kind: "ssh",
      folders: [{ path: "~", sessions: [] }],
    },
  ],
};

const status = {
  id: "t1", device: "local", kind: "local", folder: "/workspace", title: "بناء الواجهة",
  state: "running", mode: "pipes", command: "/bin/bash", created_at: 100, last_activity_at: 105,
  cols: 100, rows: 30,
};

let onTreeChanged: ReturnType<typeof vi.fn>;
let onClose: ReturnType<typeof vi.fn>;

function renderPanel(open = true) {
  render(
    <I18nProvider initialLang="ar">
      <TerminalPanel open={open} tree={tree} onTreeChanged={onTreeChanged} onClose={onClose} notify={notify} />
    </I18nProvider>,
  );
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  FakeWebSocket.instances = [];
  vi.stubGlobal("WebSocket", FakeWebSocket);
  onTreeChanged = vi.fn();
  onClose = vi.fn();
  vi.mocked(api.terminalTree).mockReset().mockResolvedValue(tree);
  vi.mocked(api.createTerminal).mockReset().mockResolvedValue({ terminal: status });
  vi.mocked(api.deleteTerminal).mockReset().mockResolvedValue({ deleted: true, id: "t1" });
  vi.mocked(api.terminalOutput).mockReset().mockResolvedValue({ terminal: status, output: "ready\n" });
  vi.mocked(api.terminalInput).mockReset().mockResolvedValue({ ok: true, id: "t1", state: "running" });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
});

describe("TerminalPanel", () => {
  it("shows the device-folder-session tree, loads output and streams via WebSocket", async () => {
    renderPanel(true);
    const treeEl = await screen.findByRole("tree", { name: "شجرة الأجهزة والمجلدات والجلسات" });
    expect(within(treeEl).getByText("هذا الجهاز")).toBeInTheDocument();
    expect(within(treeEl).getByText("/workspace")).toBeInTheDocument();
    expect(within(treeEl).getByText("prod")).toBeInTheDocument();
    expect(await screen.findByText("بناء الواجهة")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^بناء الواجهة/ }));
    await waitFor(() => expect(api.terminalOutput).toHaveBeenCalledWith("t1"));
    expect(await screen.findByLabelText("إخراج الجلسة")).toHaveTextContent("ready");
    expect(FakeWebSocket.instances).toHaveLength(1);
    expect(FakeWebSocket.instances[0].url).toBe("ws://localhost/api/terminals/t1/stream?token=test");
    act(() => { FakeWebSocket.instances[0].open(); });
    expect(FakeWebSocket.instances[0].send).toHaveBeenCalledWith(JSON.stringify({ type: "resize", cols: 100, rows: 30 }));
  });

  it("opens the socket, renders snapshot/output frames, and sends input", async () => {
    renderPanel(true);
    await screen.findByRole("tree");
    fireEvent.click(screen.getByRole("button", { name: /^بناء الواجهة/ }));
    await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1));
    const ws = FakeWebSocket.instances[0];
    act(() => { ws.open(); });
    act(() => { ws.message({ type: "snapshot", output: "hello\n", terminal: status }); });
    expect(await screen.findByLabelText("إخراج الجلسة")).toHaveTextContent("hello");
    expect(screen.getByRole("status")).toHaveTextContent("متصل بالطرفية");
    act(() => { ws.message({ type: "output", data: "world\n" }); });
    expect(screen.getByLabelText("إخراج الجلسة")).toHaveTextContent("hello world");

    const inputEl = screen.getByLabelText("إدخال الطرفية");
    fireEvent.click(screen.getByRole("button", { name: /إرسال/ }));
    expect(screen.getByText("اكتب نصاً للإرسال.")).toBeInTheDocument();
    fireEvent.change(inputEl, { target: { value: "ls -la" } });
    fireEvent.submit(inputEl.closest("form") as HTMLFormElement);
    expect(ws.send).toHaveBeenCalledWith(JSON.stringify({ type: "input", data: "ls -la\n" }));
    expect(inputEl).toHaveValue("");
  });

  it("falls back to REST input when the socket is closed, shows raw errors, and reconnects", async () => {
    renderPanel(true);
    await screen.findByRole("tree");
    fireEvent.click(screen.getByRole("button", { name: /^بناء الواجهة/ }));
    await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1));
    const ws = FakeWebSocket.instances[0];
    act(() => { ws.open(); });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("متصل بالطرفية"));
    ws.readyState = FakeWebSocket.CLOSED;
    vi.mocked(api.terminalInput).mockRejectedValueOnce(new Error("input pipe closed"));
    fireEvent.change(screen.getByLabelText("إدخال الطرفية"), { target: { value: "pwd" } });
    fireEvent.submit(screen.getByLabelText("إدخال الطرفية").closest("form") as HTMLFormElement);
    expect(await screen.findByText("input pipe closed")).toBeInTheDocument();
    expect(screen.getByLabelText("إدخال الطرفية")).toHaveValue("pwd");

    act(() => { ws.message({ type: "error", error: "resize unsupported" }); });
    expect(await screen.findByText("resize unsupported")).toBeInTheDocument();

    vi.useFakeTimers();
    act(() => { ws.disconnect(); });
    expect(screen.getByRole("status")).toHaveTextContent("إعادة اتصال الطرفية…");
    act(() => { vi.advanceTimersByTime(1600); });
    expect(FakeWebSocket.instances).toHaveLength(2);
  });

  it("creates a terminal session with validation and shows raw server errors", async () => {
    renderPanel(true);
    await screen.findByRole("tree");
    fireEvent.click(screen.getByRole("button", { name: "جلسة طرفية جديدة" }));
    const dialog = screen.getByRole("dialog", { name: "جلسة طرفية جديدة" });
    fireEvent.change(within(dialog).getByLabelText("الأمر (اختياري)"), { target: { value: "bash; rm -rf" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "فتح جلسة" }));
    expect(within(dialog).getByText("أمر غير صالح: استخدم اسماً بسيطاً بدون رموز.")).toBeInTheDocument();
    expect(api.createTerminal).not.toHaveBeenCalled();

    fireEvent.change(within(dialog).getByLabelText("الأمر (اختياري)"), { target: { value: "bash" } });
    vi.mocked(api.createTerminal).mockRejectedValueOnce(new Error("too many active terminal sessions (max 8)"));
    fireEvent.click(within(dialog).getByRole("button", { name: "فتح جلسة" }));
    expect(await within(dialog).findByText("too many active terminal sessions (max 8)")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("الأمر (اختياري)")).toHaveValue("bash");

    fireEvent.change(within(dialog).getByLabelText("المجلد"), { target: { value: "/workspace/logs" } });
    fireEvent.change(within(dialog).getByLabelText("عنوان الجلسة (اختياري)"), { target: { value: "جلسة تجارب" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "فتح جلسة" }));
    await waitFor(() => expect(api.createTerminal).toHaveBeenLastCalledWith({
      device: "local", folder: "/workspace/logs", command: "bash", title: "جلسة تجارب",
    }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(onTreeChanged).toHaveBeenCalled();
    expect(api.terminalOutput).toHaveBeenCalledWith("t1");
  });

  it("closes a terminal session and surfaces delete errors", async () => {
    renderPanel(true);
    await screen.findByRole("tree");
    fireEvent.click(screen.getByRole("button", { name: /^بناء الواجهة/ }));
    await screen.findByLabelText("إخراج الجلسة");
    vi.mocked(api.deleteTerminal).mockRejectedValueOnce(new Error("session already closed"));
    fireEvent.click(screen.getByRole("button", { name: "إغلاق الجلسة: بناء الواجهة" }));
    expect(await screen.findByText("session already closed")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("session already closed", true);

    vi.mocked(api.deleteTerminal).mockResolvedValueOnce({ deleted: true, id: "t1" });
    fireEvent.click(screen.getByRole("button", { name: "إغلاق الجلسة: بناء الواجهة" }));
    await waitFor(() => expect(api.deleteTerminal).toHaveBeenLastCalledWith("t1"));
    expect(await screen.findByText("اختر جلسة طرفية لعرض الإخراج.")).toBeInTheDocument();
  });

  it("handles tree errors with raw message and retry, and closes the panel", async () => {
    vi.mocked(api.terminalTree).mockRejectedValueOnce(new Error("terminal tree unavailable"));
    renderPanel(true);
    expect(await screen.findByText("terminal tree unavailable")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /إعادة المحاولة/ }));
    await waitFor(() => expect(api.terminalTree).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByRole("button", { name: "إغلاق" }));
    expect(onClose).toHaveBeenCalled();
  });

  it("renders nothing when closed", () => {
    renderPanel(false);
    expect(screen.queryByRole("region", { name: "الطرفية" })).not.toBeInTheDocument();
    expect(api.terminalTree).not.toHaveBeenCalled();
  });
});
