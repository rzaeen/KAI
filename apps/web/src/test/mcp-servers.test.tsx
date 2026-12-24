import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import ToolsPanel from "../panels/ToolsPanel";
import { api } from "../api";
import type { McpServer, ToolInfo } from "../types";

vi.mock("../api", () => ({
  api: {
    tools: vi.fn(),
    mcpServers: vi.fn(),
    saveMcpServer: vi.fn(),
    deleteMcpServer: vi.fn(),
    testMcpServer: vi.fn(),
    reloadMcp: vi.fn(),
  },
}));

const notify = vi.fn();

const toolsSeed: ToolInfo[] = [
  { name: "read_file", description: "Read a file from the workspace", permission: "read", timeout: 30, parameters: { type: "object", properties: { path: { type: "string" } } } },
  { name: "mcp__files__search_files", description: "Search files via MCP", permission: "read", timeout: 45, parameters: { type: "object" } },
];

const filesServer: McpServer = {
  id: "files", name: "خادم الملفات", command: "npx",
  args: ["-y", "@modelcontextprotocol/server-filesystem", "/work dir"],
  enabled: true, connected: true, tools_count: 2,
  tools: ["read_text_file", "search_files"], env_keys: ["API_KEY", "ROOT_DIR"],
  last_error: null, timeout: 30,
};

const weatherServer: McpServer = {
  id: "weather", name: "خادم الطقس", command: "uvx", args: ["mcp-weather"],
  enabled: false, connected: false, tools_count: 0, tools: [], env_keys: [],
  last_error: null, timeout: 20,
};

const brokenServer: McpServer = {
  id: "broken", name: "خادم معطوب", command: "missing-binary", args: [],
  enabled: true, connected: false, tools_count: 1, tools: ["fetch"],
  env_keys: ["TOKEN"], last_error: "spawn missing-binary ENOENT", timeout: 15,
};

const localServer: McpServer = {
  id: "local", name: "خادم محلي", command: "node", args: ["server.js"],
  enabled: true, connected: false, tools_count: 0, tools: [], env_keys: [],
  last_error: null, timeout: 10,
};

const httpServer: McpServer = {
  id: "remote", name: "خادم HTTP", transport: "http", command: null, args: [],
  url: "https://mcp.example.com/mcp", header_keys: ["Authorization", "X-Api-Key"], env_keys: [],
  enabled: true, connected: true, tools_count: 1, tools: ["fetch"],
  last_error: null, timeout: 20,
};

const serversSeed = [filesServer, weatherServer, brokenServer, localServer];

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

function renderPanel() {
  return render(
    <I18nProvider initialLang="ar">
      <ToolsPanel notify={notify} />
    </I18nProvider>,
  );
}

function serverCard(name: string): HTMLElement {
  const card = Array.from(document.querySelectorAll<HTMLElement>(".mcp-server-card"))
    .find((item) => item.getAttribute("aria-label") === name);
  if (!card) throw new Error(`server card not found: ${name}`);
  return card;
}

function mockLoad(servers: McpServer[] = serversSeed, tools: ToolInfo[] = toolsSeed) {
  vi.mocked(api.mcpServers).mockResolvedValue({ servers });
  vi.mocked(api.tools).mockResolvedValue({ tools });
}

async function waitForServers(names: string[]) {
  for (const name of names) {
    await screen.findByText(name);
  }
}

describe("ToolsPanel MCP servers", () => {
  beforeEach(() => {
    vi.mocked(api.tools).mockReset();
    vi.mocked(api.mcpServers).mockReset();
    vi.mocked(api.saveMcpServer).mockReset();
    vi.mocked(api.deleteMcpServer).mockReset();
    vi.mocked(api.testMcpServer).mockReset();
    vi.mocked(api.reloadMcp).mockReset();
    notify.mockReset();
  });

  it("loads servers with real status icons/text, tools, env key badges and last error while keeping the registered tools list", async () => {
    mockLoad();
    renderPanel();
    await waitForServers(["خادم الملفات", "خادم الطقس", "خادم معطوب", "خادم محلي"]);

    const files = serverCard("خادم الملفات");
    expect(within(files).getByText("متصل")).toBeInTheDocument();
    expect(within(files).getByText("متصل").closest(".badge")?.querySelector("svg")).not.toBeNull();
    expect(within(files).getByText("خادم الملفات").closest("article")).toHaveAttribute("aria-label", "خادم الملفات");
    expect(files.querySelector(".mcp-command code")?.textContent).toBe("npx -y @modelcontextprotocol/server-filesystem /work dir");
    expect(within(files).getByText("API_KEY")).toBeInTheDocument();
    expect(within(files).getByText("ROOT_DIR")).toBeInTheDocument();
    expect(within(files).getByText(/2 · الأدوات/)).toBeInTheDocument();

    const weather = serverCard("خادم الطقس");
    expect(within(weather).getByText("معطّل")).toBeInTheDocument();
    expect(within(weather).getByText("معطّل").closest(".badge")?.querySelector("svg")).not.toBeNull();
    expect(within(weather).getByText("لا توجد مفاتيح env محفوظة")).toBeInTheDocument();

    const broken = serverCard("خادم معطوب");
    expect(within(broken).getByText("خطأ")).toBeInTheDocument();
    expect(within(broken).getByText("خطأ").closest(".badge")?.querySelector("svg")).not.toBeNull();
    expect(within(broken).getByText("آخر خطأ")).toBeInTheDocument();
    expect(within(broken).getByText("spawn missing-binary ENOENT")).toBeInTheDocument();
    expect(within(broken).getByText("TOKEN")).toBeInTheDocument();

    const local = serverCard("خادم محلي");
    expect(within(local).getByText("غير متصل")).toBeInTheDocument();
    expect(within(local).getByText("غير متصل").closest(".badge")?.querySelector("svg")).not.toBeNull();

    const toggleButton = within(files).getByRole("button", { name: "عرض الأدوات (2)" });
    expect(toggleButton).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggleButton);
    expect(toggleButton).toHaveAttribute("aria-expanded", "true");
    expect(within(files).getByText("read_text_file")).toBeInTheDocument();
    expect(within(files).getByText("search_files")).toBeInTheDocument();
    fireEvent.click(within(files).getByRole("button", { name: "إخفاء الأدوات" }));
    expect(within(files).queryByText("read_text_file")).not.toBeInTheDocument();

    // Registered tools list remains intact below the MCP section.
    expect(screen.getByText("الأدوات المسجلة")).toBeInTheDocument();
    expect(screen.getByText("read_file")).toBeInTheDocument();
    expect(screen.getByText("mcp__files__search_files")).toBeInTheDocument();
    expect(screen.getByText("Read a file from the workspace")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "المعاملات" })).toHaveLength(2);
  });

  it("never renders saved env values even if an API object carries extra env data", async () => {
    const leaky = { ...filesServer, env: { API_KEY: "super-secret-value", ROOT_DIR: "/private/root" } } as unknown as McpServer;
    mockLoad([leaky]);
    renderPanel();
    await screen.findByText("خادم الملفات");
    expect(screen.queryByText(/super-secret-value/)).not.toBeInTheDocument();
    expect(screen.queryByText(/private\/root/)).not.toBeInTheDocument();
    expect(screen.getByText("API_KEY")).toBeInTheDocument();
    expect(screen.getByText("ROOT_DIR")).toBeInTheDocument();
  });

  it("shows loading skeletons and a real servers error with retry while tools still load", async () => {
    const serversDeferred = deferred<{ servers: McpServer[] }>();
    vi.mocked(api.mcpServers).mockReturnValueOnce(serversDeferred.promise);
    vi.mocked(api.tools).mockResolvedValue({ tools: toolsSeed });
    const { container } = renderPanel();

    expect(container.querySelectorAll(".mcp-section .skeleton-card").length).toBeGreaterThan(0);
    expect(await screen.findByText("read_file")).toBeInTheDocument();
    serversDeferred.resolve({ servers: [filesServer] });
    await screen.findByText("خادم الملفات");

    // Now force an error on reload via retry path.
    vi.mocked(api.mcpServers).mockRejectedValueOnce(new Error("mcp endpoint unavailable"));
    fireEvent.click(screen.getByRole("button", { name: "تحديث" }));
    expect(await screen.findByText("mcp endpoint unavailable")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByText("read_file")).toBeInTheDocument();

    vi.mocked(api.mcpServers).mockResolvedValueOnce({ servers: [filesServer, weatherServer] });
    fireEvent.click(screen.getByRole("button", { name: "إعادة المحاولة" }));
    await screen.findByText("خادم الطقس");
    expect(screen.queryByText("mcp endpoint unavailable")).not.toBeInTheDocument();
  });

  it("shows the empty MCP state with an add CTA and keeps the tools list", async () => {
    mockLoad([], toolsSeed);
    renderPanel();
    expect(await screen.findByText("لا توجد خوادم MCP")).toBeInTheDocument();
    expect(screen.getByText("أضف خادماً لتشغيل أدواته داخل KAI.")).toBeInTheDocument();
    expect(screen.getByText("read_file")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "إضافة أول خادم" }));
    expect(screen.getByRole("dialog", { name: "إضافة خادم MCP" })).toBeInTheDocument();
  });

  it("validates create fields locally, parses args/env, submits the exact payload and refreshes tools", async () => {
    mockLoad([], toolsSeed);
    vi.mocked(api.saveMcpServer).mockResolvedValue({
      server: {
        id: "files-local", name: "خادم محلي", command: "npx",
        args: ["-y", "@modelcontextprotocol/server-filesystem", "/work dir"],
        enabled: true, connected: false, tools_count: 0, tools: [],
        env_keys: ["API_KEY", "HOST"], last_error: null, timeout: 45,
      },
    });
    renderPanel();
    await screen.findByText("لا توجد خوادم MCP");
    fireEvent.click(screen.getByRole("button", { name: "إضافة خادم" }));
    const dialog = screen.getByRole("dialog", { name: "إضافة خادم MCP" });
    const d = within(dialog);

    expect(d.getByRole("button", { name: "اختبار الاتصال" })).toBeDisabled();
    expect(d.getByText("احفظ الخادم أولاً لتتمكن من اختبار الاتصال.")).toBeInTheDocument();

    fireEvent.click(d.getByRole("button", { name: "حفظ" }));
    expect(d.getByText("معرّف الخادم مطلوب.")).toBeInTheDocument();
    expect(d.getByText("الأمر مطلوب.")).toBeInTheDocument();
    expect(api.saveMcpServer).not.toHaveBeenCalled();

    fireEvent.change(d.getByLabelText("المعرّف (id)"), { target: { value: "bad id!" } });
    fireEvent.change(d.getByLabelText("الأمر (command)"), { target: { value: "npx" } });
    fireEvent.change(d.getByLabelText("الوسائط (args)"), { target: { value: '-y "unclosed' } });
    fireEvent.change(d.getByLabelText("متغيرات البيئة (env)"), { target: { value: "NOT_VALID\n1BAD=value\nFOO=1\nFOO=2" } });
    fireEvent.change(d.getByLabelText("المهلة"), { target: { value: "0" } });
    fireEvent.click(d.getByRole("button", { name: "حفظ" }));

    expect(d.getByText(/معرّف الخادم غير صالح/)).toBeInTheDocument();
    expect(d.getByText("علامة اقتباس غير مغلقة في الوسائط.")).toBeInTheDocument();
    expect(d.getByText("السطر 1: يجب أن تكون الصيغة KEY=VALUE.")).toBeInTheDocument();
    expect(d.getByText(/السطر 2: اسم المفتاح غير صالح/)).toBeInTheDocument();
    expect(d.getByText("السطر 4: مفتاح مكرر. FOO")).toBeInTheDocument();
    expect(d.getByText("المهلة يجب أن تكون رقماً صحيحاً بين 1 و120.")).toBeInTheDocument();
    expect(api.saveMcpServer).not.toHaveBeenCalled();
    expect(d.getByLabelText("المعرّف (id)")).toHaveAttribute("aria-invalid", "true");
    expect(d.getByLabelText("المهلة")).toHaveAttribute("aria-invalid", "true");

    fireEvent.change(d.getByLabelText("المعرّف (id)"), { target: { value: "files-local" } });
    fireEvent.change(d.getByLabelText("الاسم"), { target: { value: "خادم محلي" } });
    fireEvent.change(d.getByLabelText("الوسائط (args)"), { target: { value: '-y "@modelcontextprotocol/server-filesystem" "/work dir"' } });
    fireEvent.change(d.getByLabelText("متغيرات البيئة (env)"), { target: { value: "API_KEY=super-secret-value\nHOST=https://x.test?a=b" } });
    fireEvent.change(d.getByLabelText("المهلة"), { target: { value: "45" } });
    fireEvent.click(d.getByRole("button", { name: "حفظ" }));

    await waitFor(() => {
      expect(api.saveMcpServer).toHaveBeenCalledWith("files-local", {
        name: "خادم محلي",
        transport: "stdio",
        command: "npx",
        args: ["-y", "@modelcontextprotocol/server-filesystem", "/work dir"],
        env: { API_KEY: "super-secret-value", HOST: "https://x.test?a=b" },
        enabled: true,
        timeout: 45,
      });
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByText("خادم محلي")).toBeInTheDocument();
    expect(screen.getByText("API_KEY")).toBeInTheDocument();
    expect(screen.getByText("HOST")).toBeInTheDocument();
    expect(screen.queryByText(/super-secret-value/)).not.toBeInTheDocument();
    expect(vi.mocked(api.tools).mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(notify).toHaveBeenCalledWith("تمت إضافة خادم MCP.");
  });

  it("round-trips Windows-style backslash arguments and space/line separated args without mangling paths", async () => {
    const windowsArgs = ["C:\\Program Files\\demo server.py", "--flag", "C:\\data\\input.txt", "tail\\"];
    const winServer: McpServer = {
      ...localServer, id: "win", name: "خادم ويندوز", args: windowsArgs,
    };
    mockLoad([winServer], toolsSeed);
    vi.mocked(api.saveMcpServer).mockResolvedValue({ server: { ...winServer, timeout: 40 } });
    renderPanel();
    await screen.findByText("خادم ويندوز");
    fireEvent.click(within(serverCard("خادم ويندوز")).getByRole("button", { name: "تعديل: خادم ويندوز" }));
    const dialog = screen.getByRole("dialog", { name: "تعديل خادم MCP" });
    const d = within(dialog);
    const argsInput = d.getByLabelText("الوسائط (args)") as HTMLTextAreaElement;
    expect(argsInput.value.split("\n")).toEqual([
      '"C:\\Program Files\\demo server.py"',
      "--flag",
      "C:\\data\\input.txt",
      "tail\\",
    ]);
    fireEvent.change(d.getByLabelText("المهلة"), { target: { value: "40" } });
    fireEvent.click(d.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(api.saveMcpServer).toHaveBeenCalledWith("win", {
      name: "خادم ويندوز",
      transport: "stdio",
      command: "node",
      args: windowsArgs,
      enabled: true,
      timeout: 40,
    }));
  });

  it("shows real server save errors, keeps inputs and prevents duplicate submits", async () => {
    mockLoad([], toolsSeed);
    const pending = deferred<{ server: McpServer }>();
    vi.mocked(api.saveMcpServer).mockReturnValueOnce(pending.promise);
    renderPanel();
    await screen.findByText("لا توجد خوادم MCP");
    fireEvent.click(screen.getByRole("button", { name: "إضافة خادم" }));
    const dialog = screen.getByRole("dialog", { name: "إضافة خادم MCP" });
    const d = within(dialog);
    fireEvent.change(d.getByLabelText("المعرّف (id)"), { target: { value: "dup-server" } });
    fireEvent.change(d.getByLabelText("الأمر (command)"), { target: { value: "node" } });
    const form = dialog.querySelector("form") as HTMLFormElement;
    fireEvent.submit(form);
    fireEvent.submit(form);
    await waitFor(() => expect(api.saveMcpServer).toHaveBeenCalledTimes(1));
    expect(d.getByRole("button", { name: "جارٍ الحفظ…" })).toBeDisabled();

    pending.reject(new Error("server id already exists"));
    expect(await d.findByText("server id already exists")).toBeInTheDocument();
    expect(d.getByText("تعذّر حفظ الخادم")).toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "إضافة خادم MCP" })).toBeInTheDocument();
    expect((d.getByLabelText("المعرّف (id)") as HTMLInputElement).value).toBe("dup-server");
    expect((d.getByLabelText("الأمر (command)") as HTMLInputElement).value).toBe("node");
  });

  it("edits without env by omitting env, keeps saved keys only, disables id and refreshes tools", async () => {
    const leaky = { ...filesServer, env: { API_KEY: "super-secret-value" } } as unknown as McpServer;
    mockLoad([leaky], toolsSeed);
    vi.mocked(api.saveMcpServer).mockResolvedValue({
      server: { ...filesServer, name: "خادم محدّث", timeout: 60 },
    });
    renderPanel();
    await screen.findByText("خادم الملفات");
    fireEvent.click(within(serverCard("خادم الملفات")).getByRole("button", { name: "تعديل: خادم الملفات" }));
    const dialog = screen.getByRole("dialog", { name: "تعديل خادم MCP" });
    const d = within(dialog);

    const idInput = d.getByLabelText("المعرّف (id)") as HTMLInputElement;
    expect(idInput).toBeDisabled();
    expect(idInput.value).toBe("files");
    const envInput = d.getByLabelText("متغيرات البيئة (env)") as HTMLTextAreaElement;
    expect(envInput.value).toBe("");
    expect(envInput).toHaveAttribute("placeholder", "اتركه فارغاً للإبقاء على المفاتيح المحفوظة");
    expect(d.getByText("المفاتيح محفوظة")).toBeInTheDocument();
    expect(d.getByText("API_KEY")).toBeInTheDocument();
    expect(d.getByText("ROOT_DIR")).toBeInTheDocument();
    expect(screen.queryByText(/super-secret-value/)).not.toBeInTheDocument();
    expect((d.getByLabelText("الوسائط (args)") as HTMLTextAreaElement).value).toContain('"/work dir"');

    fireEvent.change(d.getByLabelText("الاسم"), { target: { value: "خادم محدّث" } });
    fireEvent.change(d.getByLabelText("المهلة"), { target: { value: "60" } });
    fireEvent.click(d.getByRole("button", { name: "حفظ" }));

    await waitFor(() => expect(api.saveMcpServer).toHaveBeenCalledWith("files", {
      name: "خادم محدّث",
      transport: "stdio",
      command: "npx",
      args: ["-y", "@modelcontextprotocol/server-filesystem", "/work dir"],
      enabled: true,
      timeout: 60,
    }));
    const payload = vi.mocked(api.saveMcpServer).mock.calls[0][1];
    expect("env" in payload).toBe(false);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByText("خادم محدّث")).toBeInTheDocument();
    expect(vi.mocked(api.tools).mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(notify).toHaveBeenCalledWith("تم حفظ خادم MCP.");

    // Editing with new env lines sends a replacement env map.
    vi.mocked(api.saveMcpServer).mockResolvedValueOnce({ server: { ...filesServer, name: "خادم محدّث", env_keys: ["NEW_KEY"] } });
    fireEvent.click(within(serverCard("خادم محدّث")).getByRole("button", { name: "تعديل: خادم محدّث" }));
    const dialog2 = screen.getByRole("dialog", { name: "تعديل خادم MCP" });
    const d2 = within(dialog2);
    fireEvent.change(d2.getByLabelText("متغيرات البيئة (env)"), { target: { value: "NEW_KEY=new-value" } });
    fireEvent.click(d2.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(api.saveMcpServer).toHaveBeenLastCalledWith("files", expect.objectContaining({ env: { NEW_KEY: "new-value" } })));
  });

  it("tests connection from the edit modal (success and failure) with loading and real feedback", async () => {
    mockLoad([filesServer], toolsSeed);
    vi.mocked(api.testMcpServer).mockResolvedValueOnce({ ok: true, tools: ["search_files", "read_text_file"], error: null });
    renderPanel();
    await screen.findByText("خادم الملفات");
    fireEvent.click(within(serverCard("خادم الملفات")).getByRole("button", { name: "تعديل: خادم الملفات" }));
    const dialog = screen.getByRole("dialog", { name: "تعديل خادم MCP" });
    const d = within(dialog);
    expect(d.getByText(/اختبار الاتصال يختبر الإعداد المحفوظ/)).toBeInTheDocument();

    const toolsCallsBefore = vi.mocked(api.tools).mock.calls.length;
    fireEvent.click(d.getByRole("button", { name: "اختبار الاتصال" }));
    expect(await d.findByText("نجح الاتصال")).toBeInTheDocument();
    expect(d.getByText(/search_files, read_text_file/)).toBeInTheDocument();
    expect(api.testMcpServer).toHaveBeenCalledWith("files");
    await waitFor(() => expect(vi.mocked(api.tools).mock.calls.length).toBeGreaterThan(toolsCallsBefore));

    vi.mocked(api.testMcpServer).mockResolvedValueOnce({ ok: false, tools: [], error: "handshake timeout" });
    fireEvent.click(d.getByRole("button", { name: "اختبار الاتصال" }));
    expect(await d.findByText("فشل اختبار الاتصال")).toBeInTheDocument();
    expect(d.getByText("handshake timeout")).toBeInTheDocument();
    expect(d.queryByText("نجح الاتصال")).not.toBeInTheDocument();

    vi.mocked(api.testMcpServer).mockRejectedValueOnce(new Error("network down"));
    fireEvent.click(d.getByRole("button", { name: "اختبار الاتصال" }));
    expect(await d.findByText("network down")).toBeInTheDocument();
  });

  it("tests a server from its card, shows discovered tools or real errors and refreshes tools on success", async () => {
    mockLoad(serversSeed, toolsSeed);
    vi.mocked(api.testMcpServer).mockResolvedValueOnce({ ok: true, tools: ["search_files", "read_text_file"], error: null });
    renderPanel();
    await waitForServers(["خادم الملفات", "خادم معطوب"]);

    const toolsCallsBefore = vi.mocked(api.tools).mock.calls.length;
    fireEvent.click(within(serverCard("خادم الملفات")).getByRole("button", { name: "اختبار الاتصال: خادم الملفات" }));
    const result = await within(serverCard("خادم الملفات")).findByText("نجح الاتصال");
    expect(result.closest(".mcp-test-result")).toHaveTextContent("search_files, read_text_file");
    expect(api.testMcpServer).toHaveBeenCalledWith("files");
    await waitFor(() => expect(vi.mocked(api.tools).mock.calls.length).toBeGreaterThan(toolsCallsBefore));
    await waitFor(() => expect(vi.mocked(api.mcpServers).mock.calls.length).toBeGreaterThanOrEqual(2));

    vi.mocked(api.testMcpServer).mockResolvedValueOnce({ ok: false, tools: [], error: "MCP initialize failed" });
    fireEvent.click(within(serverCard("خادم معطوب")).getByRole("button", { name: "اختبار الاتصال: خادم معطوب" }));
    const failed = await within(serverCard("خادم معطوب")).findByText("فشل اختبار الاتصال");
    expect(failed.closest(".mcp-test-result")).toHaveTextContent("MCP initialize failed");

    vi.mocked(api.testMcpServer).mockRejectedValueOnce(new Error("socket closed"));
    fireEvent.click(within(serverCard("خادم معطوب")).getByRole("button", { name: "اختبار الاتصال: خادم معطوب" }));
    expect(await within(serverCard("خادم معطوب")).findByText("socket closed")).toBeInTheDocument();
  });

  it("toggles enable/disable from the card without sending env and refreshes tools", async () => {
    mockLoad([filesServer], toolsSeed);
    vi.mocked(api.saveMcpServer).mockResolvedValueOnce({ server: { ...filesServer, enabled: false, connected: false } });
    renderPanel();
    await screen.findByText("خادم الملفات");
    const card = serverCard("خادم الملفات");
    const toggle = within(card).getByRole("switch", { name: "تفعيل الخادم: خادم الملفات" });
    expect(toggle).toHaveAttribute("aria-checked", "true");

    const toolsCallsBefore = vi.mocked(api.tools).mock.calls.length;
    fireEvent.click(toggle);
    await waitFor(() => expect(api.saveMcpServer).toHaveBeenCalledWith("files", {
      name: "خادم الملفات",
      transport: "stdio",
      command: "npx",
      args: ["-y", "@modelcontextprotocol/server-filesystem", "/work dir"],
      enabled: false,
      timeout: 30,
    }));
    expect("env" in vi.mocked(api.saveMcpServer).mock.calls[0][1]).toBe(false);
    expect(await within(serverCard("خادم الملفات")).findByText("معطّل")).toBeInTheDocument();
    expect(within(serverCard("خادم الملفات")).getByRole("switch", { name: "تفعيل الخادم: خادم الملفات" })).toHaveAttribute("aria-checked", "false");
    await waitFor(() => expect(vi.mocked(api.tools).mock.calls.length).toBeGreaterThan(toolsCallsBefore));
    expect(notify).toHaveBeenCalledWith("تم تعطيل الخادم.");

    vi.mocked(api.saveMcpServer).mockResolvedValueOnce({ server: { ...filesServer, enabled: true, connected: true } });
    fireEvent.click(within(serverCard("خادم الملفات")).getByRole("switch", { name: "تفعيل الخادم: خادم الملفات" }));
    await waitFor(() => expect(within(serverCard("خادم الملفات")).getByRole("switch", { name: "تفعيل الخادم: خادم الملفات" })).toHaveAttribute("aria-checked", "true"));
    expect(notify).toHaveBeenCalledWith("تم تفعيل الخادم.");
  });

  it("reloads MCP servers and tools with real success and failure feedback", async () => {
    mockLoad([filesServer], toolsSeed);
    vi.mocked(api.reloadMcp).mockResolvedValueOnce({
      servers: [{ ...filesServer, connected: false, last_error: "reload failed: config changed" }, weatherServer],
    });
    renderPanel();
    await screen.findByText("خادم الملفات");
    const toolsCallsBefore = vi.mocked(api.tools).mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "إعادة الاتصال / التحميل" }));
    expect(await screen.findByText("reload failed: config changed")).toBeInTheDocument();
    expect(screen.getByText("خادم الطقس")).toBeInTheDocument();
    expect(api.reloadMcp).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(vi.mocked(api.tools).mock.calls.length).toBeGreaterThan(toolsCallsBefore));
    expect(notify).toHaveBeenCalledWith("تمت إعادة تحميل خوادم MCP.");

    vi.mocked(api.reloadMcp).mockRejectedValueOnce(new Error("reload endpoint unavailable"));
    fireEvent.click(screen.getByRole("button", { name: "إعادة الاتصال / التحميل" }));
    expect(await screen.findByText("reload endpoint unavailable")).toBeInTheDocument();
    expect(screen.getByText("خادم الطقس")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("reload endpoint unavailable", true);
  });

  it("deletes a server only after confirm, explains tool removal, keeps modal on failure and refreshes tools", async () => {
    mockLoad([filesServer], toolsSeed);
    vi.mocked(api.deleteMcpServer).mockRejectedValueOnce(new Error("cannot delete active server"));
    vi.mocked(api.deleteMcpServer).mockResolvedValueOnce({ deleted: true });
    renderPanel();
    await screen.findByText("خادم الملفات");
    const card = serverCard("خادم الملفات");

    fireEvent.click(within(card).getByRole("button", { name: "حذف: خادم الملفات" }));
    let dialog = screen.getByRole("dialog", { name: "حذف خادم MCP؟" });
    expect(within(dialog).getByText(/أدوات هذا الخادم ستُزال من KAI/)).toBeInTheDocument();
    expect(within(dialog).getByText("(files)")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "إلغاء" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(api.deleteMcpServer).not.toHaveBeenCalled();

    fireEvent.click(within(serverCard("خادم الملفات")).getByRole("button", { name: "حذف: خادم الملفات" }));
    dialog = screen.getByRole("dialog", { name: "حذف خادم MCP؟" });
    fireEvent.click(within(dialog).getByRole("button", { name: "حذف الخادم" }));
    expect(await within(dialog).findByText("cannot delete active server")).toBeInTheDocument();
    expect(within(dialog).getByText("تعذّر حذف الخادم")).toBeInTheDocument();
    expect(serverCard("خادم الملفات")).toBeInTheDocument();

    const toolsCallsBefore = vi.mocked(api.tools).mock.calls.length;
    fireEvent.click(within(dialog).getByRole("button", { name: "حذف الخادم" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.queryByText("خادم الملفات")).not.toBeInTheDocument();
    await waitFor(() => expect(vi.mocked(api.tools).mock.calls.length).toBeGreaterThan(toolsCallsBefore));
    expect(notify).toHaveBeenCalledWith("تم حذف خادم MCP.");
  });
  it("shows the HTTP transport badge, URL, header keys only and never leaks header values", async () => {
    const leakyHttp = {
      ...httpServer,
      headers: { Authorization: "Bearer top-secret-header-value", "X-Api-Key": "another-secret-value" },
    } as unknown as McpServer;
    mockLoad([filesServer, leakyHttp], toolsSeed);
    renderPanel();
    await waitForServers(["خادم الملفات", "خادم HTTP"]);

    const httpCard = serverCard("خادم HTTP");
    const badge = httpCard.querySelector(".mcp-transport-badge");
    expect(badge).toHaveTextContent("HTTP");
    expect(badge?.querySelector("svg")).not.toBeNull();
    expect(httpCard.querySelector(".mcp-url code")?.textContent).toBe("https://mcp.example.com/mcp");
    expect(within(httpCard).getByText("Authorization")).toBeInTheDocument();
    expect(within(httpCard).getByText("X-Api-Key")).toBeInTheDocument();
    expect(within(httpCard).getByText(/الأسماء فقط/)).toBeInTheDocument();
    expect(within(httpCard).queryByText(/مفاتيح env المحفوظة/)).not.toBeInTheDocument();
    expect(within(httpCard).queryByText(/top-secret-header-value/)).not.toBeInTheDocument();
    expect(within(httpCard).queryByText(/another-secret-value/)).not.toBeInTheDocument();
    expect(screen.queryByText(/top-secret-header-value/)).not.toBeInTheDocument();
    expect(screen.queryByText(/another-secret-value/)).not.toBeInTheDocument();

    const stdioCard = serverCard("خادم الملفات");
    expect(stdioCard.querySelector(".mcp-transport-badge")).toHaveTextContent("stdio");
    expect(stdioCard.querySelector(".mcp-command code")?.textContent).toContain("npx");
    expect(stdioCard.querySelector(".mcp-url")).toBeNull();
    expect(within(stdioCard).getByText("API_KEY")).toBeInTheDocument();
    expect(within(stdioCard).queryByText(/مفاتيح الترويسات المحفوظة/)).not.toBeInTheDocument();

    // Toggling HTTP preserves headers (by omitting them) and sends URL without stdio fields.
    vi.mocked(api.saveMcpServer).mockResolvedValueOnce({ server: { ...httpServer, enabled: false, connected: false } });
    fireEvent.click(within(httpCard).getByRole("switch", { name: "تفعيل الخادم: خادم HTTP" }));
    await waitFor(() => expect(api.saveMcpServer).toHaveBeenCalledWith("remote", {
      name: "خادم HTTP",
      transport: "http",
      url: "https://mcp.example.com/mcp",
      enabled: false,
      timeout: 20,
    }));
    const togglePayload = vi.mocked(api.saveMcpServer).mock.calls[0][1];
    expect("headers" in togglePayload).toBe(false);
    expect("command" in togglePayload).toBe(false);
    expect("args" in togglePayload).toBe(false);
    expect("env" in togglePayload).toBe(false);
  });

  it("switches transports and clears the irrelevant fields locally", async () => {
    mockLoad([], toolsSeed);
    renderPanel();
    await screen.findByText("لا توجد خوادم MCP");
    fireEvent.click(screen.getByRole("button", { name: "إضافة خادم" }));
    const dialog = screen.getByRole("dialog", { name: "إضافة خادم MCP" });
    const d = within(dialog);

    fireEvent.change(d.getByLabelText("الأمر (command)"), { target: { value: "node" } });
    fireEvent.change(d.getByLabelText("الوسائط (args)"), { target: { value: "server.js" } });
    fireEvent.change(d.getByLabelText("متغيرات البيئة (env)"), { target: { value: "API_KEY=value" } });
    fireEvent.change(d.getByLabelText("نوع النقل"), { target: { value: "http" } });
    expect(d.queryByLabelText("الأمر (command)")).not.toBeInTheDocument();
    expect(d.queryByLabelText("الوسائط (args)")).not.toBeInTheDocument();
    expect(d.queryByLabelText("متغيرات البيئة (env)")).not.toBeInTheDocument();
    expect(d.getByLabelText("عنوان URL")).toBeInTheDocument();
    expect(d.getByLabelText("ترويسات HTTP (headers)")).toBeInTheDocument();

    fireEvent.change(d.getByLabelText("عنوان URL"), { target: { value: "https://clear.example.test/mcp" } });
    fireEvent.change(d.getByLabelText("ترويسات HTTP (headers)"), { target: { value: "X-Key=val" } });
    fireEvent.change(d.getByLabelText("نوع النقل"), { target: { value: "stdio" } });
    expect(d.queryByLabelText("عنوان URL")).not.toBeInTheDocument();
    expect(d.queryByLabelText("ترويسات HTTP (headers)")).not.toBeInTheDocument();
    expect((d.getByLabelText("الأمر (command)") as HTMLInputElement).value).toBe("");
    expect((d.getByLabelText("الوسائط (args)") as HTMLTextAreaElement).value).toBe("");
    expect((d.getByLabelText("متغيرات البيئة (env)") as HTMLTextAreaElement).value).toBe("");

    fireEvent.change(d.getByLabelText("نوع النقل"), { target: { value: "http" } });
    expect((d.getByLabelText("عنوان URL") as HTMLInputElement).value).toBe("");
    expect((d.getByLabelText("ترويسات HTTP (headers)") as HTMLTextAreaElement).value).toBe("");
  });

  it("validates HTTP fields locally, sends URL and headers without stdio fields, and keeps header values secret", async () => {
    mockLoad([], toolsSeed);
    const longValue = "a".repeat(4097);
    vi.mocked(api.saveMcpServer).mockResolvedValue({
      server: {
        ...httpServer, id: "remote-http", name: "خادم بعيد", url: "https://mcp.example.com/mcp",
        header_keys: ["Authorization", "X-Trace"], timeout: 25, connected: false, tools_count: 0, tools: [],
      },
    });
    renderPanel();
    await screen.findByText("لا توجد خوادم MCP");
    fireEvent.click(screen.getByRole("button", { name: "إضافة خادم" }));
    const dialog = screen.getByRole("dialog", { name: "إضافة خادم MCP" });
    const d = within(dialog);
    fireEvent.change(d.getByLabelText("نوع النقل"), { target: { value: "http" } });

    fireEvent.click(d.getByRole("button", { name: "حفظ" }));
    expect(d.getByText("معرّف الخادم مطلوب.")).toBeInTheDocument();
    expect(d.getByText("رابط الخادم مطلوب.")).toBeInTheDocument();
    expect(d.queryByText("الأمر مطلوب.")).not.toBeInTheDocument();
    expect(api.saveMcpServer).not.toHaveBeenCalled();

    fireEvent.change(d.getByLabelText("المعرّف (id)"), { target: { value: "remote-http" } });
    fireEvent.change(d.getByLabelText("الاسم"), { target: { value: "خادم بعيد" } });
    fireEvent.change(d.getByLabelText("عنوان URL"), { target: { value: "ftp://example.test/mcp" } });
    fireEvent.change(d.getByLabelText("ترويسات HTTP (headers)"), {
      target: { value: `BADLINE\nBad Header=value\nX-Dup=1\nx-dup=2\nX-Long=${longValue}` },
    });
    fireEvent.change(d.getByLabelText("المهلة"), { target: { value: "0" } });
    fireEvent.click(d.getByRole("button", { name: "حفظ" }));
    expect(d.getByText("يجب أن يبدأ الرابط بـ http:// أو https://.")).toBeInTheDocument();
    expect(d.getByText("السطر 1: يجب أن تكون الصيغة KEY=VALUE.")).toBeInTheDocument();
    expect(d.getByText(/السطر 2: اسم الترويسة غير صالح/)).toBeInTheDocument();
    expect(d.getByText("السطر 4: ترويسة مكررة. x-dup")).toBeInTheDocument();
    expect(d.getByText(/السطر 5: قيمة الترويسة طويلة جداً/)).toBeInTheDocument();
    expect(d.getByText("المهلة يجب أن تكون رقماً صحيحاً بين 1 و120.")).toBeInTheDocument();
    expect(api.saveMcpServer).not.toHaveBeenCalled();
    // Values are never echoed inside validation error text.
    const errorItems = Array.from(dialog.querySelectorAll(".plan-error-list li")).map((li) => li.textContent || "");
    expect(errorItems.some((text) => text.includes(longValue))).toBe(false);

    fireEvent.change(d.getByLabelText("عنوان URL"), { target: { value: "https://user:url-secret@example.test/mcp" } });
    fireEvent.click(d.getByRole("button", { name: "حفظ" }));
    expect(d.getByText("لا تضع اسم مستخدم أو كلمة مرور في الرابط؛ استخدم الترويسات.")).toBeInTheDocument();
    expect(Array.from(dialog.querySelectorAll(".plan-error-list li")).some((li) => (li.textContent || "").includes("url-secret"))).toBe(false);

    fireEvent.change(d.getByLabelText("عنوان URL"), { target: { value: "https://mcp.example.com/mcp" } });
    fireEvent.change(d.getByLabelText("ترويسات HTTP (headers)"), {
      target: { value: "Authorization=Bearer super-secret-header\nX-Trace=abc=def" },
    });
    fireEvent.change(d.getByLabelText("المهلة"), { target: { value: "25" } });
    fireEvent.click(d.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(api.saveMcpServer).toHaveBeenCalledWith("remote-http", {
      name: "خادم بعيد",
      transport: "http",
      url: "https://mcp.example.com/mcp",
      headers: { Authorization: "Bearer super-secret-header", "X-Trace": "abc=def" },
      enabled: true,
      timeout: 25,
    }));
    const payload = vi.mocked(api.saveMcpServer).mock.calls[0][1];
    expect("command" in payload).toBe(false);
    expect("args" in payload).toBe(false);
    expect("env" in payload).toBe(false);
    expect(await within(serverCard("خادم بعيد")).findByText("Authorization")).toBeInTheDocument();
    expect(within(serverCard("خادم بعيد")).getByText("X-Trace")).toBeInTheDocument();
    expect(screen.queryByText(/super-secret-header/)).not.toBeInTheDocument();
    expect(screen.queryByText(/abc=def/)).not.toBeInTheDocument();
  });

  it("edits an HTTP server without headers by omitting headers, keeps saved key badges only, and sends replacements when typed", async () => {
    const leakyHttp = {
      ...httpServer,
      headers: { Authorization: "Bearer old-secret-value", "X-Api-Key": "old-key-value" },
    } as unknown as McpServer;
    mockLoad([leakyHttp], toolsSeed);
    vi.mocked(api.saveMcpServer).mockResolvedValue({
      server: {
        ...httpServer, name: "خادم HTTP محدّث", url: "https://mcp2.example.com/mcp", timeout: 45,
      },
    });
    renderPanel();
    await screen.findByText("خادم HTTP");
    fireEvent.click(within(serverCard("خادم HTTP")).getByRole("button", { name: "تعديل: خادم HTTP" }));
    const dialog = screen.getByRole("dialog", { name: "تعديل خادم MCP" });
    const d = within(dialog);

    expect((d.getByLabelText("نوع النقل") as HTMLSelectElement).value).toBe("http");
    expect(d.queryByLabelText("الأمر (command)")).not.toBeInTheDocument();
    expect(d.queryByLabelText("متغيرات البيئة (env)")).not.toBeInTheDocument();
    expect((d.getByLabelText("عنوان URL") as HTMLInputElement).value).toBe("https://mcp.example.com/mcp");
    const headersInput = d.getByLabelText("ترويسات HTTP (headers)") as HTMLTextAreaElement;
    expect(headersInput.value).toBe("");
    expect(headersInput).toHaveAttribute("placeholder", "اتركه فارغاً للإبقاء على الترويسات المحفوظة");
    expect(d.getByText("المفاتيح محفوظة")).toBeInTheDocument();
    expect(d.getByText("Authorization")).toBeInTheDocument();
    expect(d.getByText("X-Api-Key")).toBeInTheDocument();
    expect(screen.queryByText(/old-secret-value/)).not.toBeInTheDocument();
    expect(screen.queryByText(/old-key-value/)).not.toBeInTheDocument();

    fireEvent.change(d.getByLabelText("الاسم"), { target: { value: "خادم HTTP محدّث" } });
    fireEvent.change(d.getByLabelText("عنوان URL"), { target: { value: "https://mcp2.example.com/mcp" } });
    fireEvent.change(d.getByLabelText("المهلة"), { target: { value: "45" } });
    fireEvent.click(d.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(api.saveMcpServer).toHaveBeenCalledWith("remote", {
      name: "خادم HTTP محدّث",
      transport: "http",
      url: "https://mcp2.example.com/mcp",
      enabled: true,
      timeout: 45,
    }));
    const payload = vi.mocked(api.saveMcpServer).mock.calls[0][1];
    expect("headers" in payload).toBe(false);
    expect("command" in payload).toBe(false);
    expect("args" in payload).toBe(false);
    expect("env" in payload).toBe(false);

    vi.mocked(api.saveMcpServer).mockResolvedValueOnce({
      server: { ...httpServer, name: "خادم HTTP محدّث", header_keys: ["X-New-Header"] },
    });
    fireEvent.click(within(serverCard("خادم HTTP محدّث")).getByRole("button", { name: "تعديل: خادم HTTP محدّث" }));
    const dialog2 = screen.getByRole("dialog", { name: "تعديل خادم MCP" });
    const d2 = within(dialog2);
    fireEvent.change(d2.getByLabelText("ترويسات HTTP (headers)"), {
      target: { value: "X-New-Header=new-secret-value" },
    });
    fireEvent.click(d2.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(api.saveMcpServer).toHaveBeenLastCalledWith("remote", expect.objectContaining({
      transport: "http",
      headers: { "X-New-Header": "new-secret-value" },
    })));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.queryByText(/new-secret-value/)).not.toBeInTheDocument();
    expect(await screen.findByText("X-New-Header")).toBeInTheDocument();
  });

});
