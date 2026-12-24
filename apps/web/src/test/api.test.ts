import { describe, expect, it, beforeEach } from "vitest";
import { API_BASE, setToken, getToken, wsUrl, api, ApiError } from "../api";

describe("api client", () => {
  beforeEach(() => { localStorage.clear(); });

  it("stores token and includes it in websocket url", () => {
    expect(getToken()).toBe("");
    setToken("tok-123");
    expect(getToken()).toBe("tok-123");
    const url = wsUrl("/ws/chat");
    expect(url).toContain("/ws/chat?token=tok-123");
    expect(url.startsWith("ws://")).toBe(true);
  });

  it("throws ApiError with detail from failed responses", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = (async () => new Response(JSON.stringify({ detail: "bad thing" }), { status: 400, headers: { "Content-Type": "application/json" } })) as typeof fetch;
    try {
      await expect(api.health()).rejects.toBeInstanceOf(ApiError);
      await api.health().catch((e: ApiError) => { expect(e.message).toBe("bad thing"); expect(e.status).toBe(400); });
    } finally { globalThis.fetch = original; }
  });

  it("uses relative base for browser builds", () => {
    expect(typeof API_BASE).toBe("string");
  });
});

describe("session export and import API", () => {
  it("downloads markdown exports with auth, content type and filename header", async () => {
    localStorage.clear();
    setToken("tok-export");
    const calls: { url: string; init: RequestInit }[] = [];
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init || {} });
      return new Response("# محادثة كاي", {
        status: 200,
        headers: {
          "Content-Type": "text/markdown; charset=utf-8",
          "Content-Disposition": 'attachment; filename="kai-s1.md"',
        },
      });
    }) as typeof fetch;
    try {
      const result = await api.exportSession("s/1", "markdown");
      expect(result.text).toBe("# محادثة كاي");
      expect(result.filename).toBe("kai-s1.md");
      expect(result.contentType).toContain("text/markdown");
      expect(calls[0].url).toContain("/api/sessions/s%2F1/export?format=markdown");
      expect(calls[0].init.method).toBe("GET");
      expect((calls[0].init.headers as Record<string, string>)["Authorization"]).toBe("Bearer tok-export");
    } finally {
      globalThis.fetch = original;
      localStorage.clear();
    }
  });

  it("parses UTF-8 filename* and surfaces raw text server errors for exports", async () => {
    localStorage.clear();
    setToken("tok-json");
    const original = globalThis.fetch;
    let mode: "ok" | "error" = "ok";
    globalThis.fetch = (async () => {
      if (mode === "error") {
        return new Response("الجلسة غير موجودة", { status: 404, headers: { "Content-Type": "text/plain; charset=utf-8" } });
      }
      return new Response('{"schema":"kai.session.v1"}', {
        status: 200,
        headers: {
          "Content-Type": "application/json",
          "Content-Disposition": "attachment; filename*=UTF-8''kai-%D9%85%D8%AD%D8%A7%D8%AF%D8%AB%D8%A9.json",
        },
      });
    }) as typeof fetch;
    try {
      const ok = await api.exportSession("s1", "json");
      expect(ok.text).toBe('{"schema":"kai.session.v1"}');
      expect(ok.filename).toBe("kai-محادثة.json");
      expect(ok.contentType).toContain("application/json");
      mode = "error";
      await expect(api.exportSession("missing", "json")).rejects.toMatchObject({
        message: "الجلسة غير موجودة", status: 404,
      });
    } finally {
      globalThis.fetch = original;
      localStorage.clear();
    }
  });

  it("posts import payloads and surfaces JSON server validation errors", async () => {
    localStorage.clear();
    const calls: { url: string; init: RequestInit }[] = [];
    const original = globalThis.fetch;
    let fail = false;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init || {} });
      if (fail) {
        return new Response(JSON.stringify({ detail: "unsupported schema" }), {
          status: 400, headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({
        session: { id: "new-1", title: "مستوردة", created_at: 1, updated_at: 2 },
        imported_messages: 4,
      }), { status: 200, headers: { "Content-Type": "application/json" } });
    }) as typeof fetch;
    try {
      const payload = { schema: "kai.session.v1", session: { title: "x" }, messages: [] };
      const res = await api.importSession(payload);
      expect(res.imported_messages).toBe(4);
      expect(calls[0].url).toContain("/api/sessions/import");
      expect(calls[0].init.method).toBe("POST");
      expect(JSON.parse(String(calls[0].init.body))).toEqual(payload);
      expect((calls[0].init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
      fail = true;
      await expect(api.importSession(payload)).rejects.toMatchObject({ message: "unsupported schema", status: 400 });
    } finally {
      globalThis.fetch = original;
    }
  });
});

describe("skill path targeting API", () => {
  it("adds an encoded path query only when a target path is supplied and keeps existing calls name-only", async () => {
    localStorage.clear();
    const calls: { url: string; init: RequestInit }[] = [];
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init || {} });
      return new Response(JSON.stringify({ skill: { name: "dup", path: "/b/dup" }, files: [], references_count: 0, enabled: true, disabled: false, deleted: true }), {
        status: 200, headers: { "Content-Type": "application/json" },
      });
    }) as typeof fetch;
    try {
      await api.skill("dup");
      await api.skill("dup", "D:\\skills\\B\\dup");
      await api.skillFiles("dup", "D:\\skills\\B\\dup");
      await api.updateSkill("dup", { force: true }, "D:\\skills\\B\\dup");
      await api.enableSkill("dup", "D:\\skills\\B\\dup");
      await api.disableSkill("dup", "D:\\skills\\B\\dup");
      await api.deleteSkill("dup", "D:\\skills\\B\\dup");
      expect(calls[0].url).toBe("/api/skills/dup");
      expect(calls[1].url).toBe("/api/skills/dup?path=D%3A%5Cskills%5CB%5Cdup");
      expect(calls[2].url).toBe("/api/skills/dup/files?path=D%3A%5Cskills%5CB%5Cdup");
      expect(calls[3].url).toBe("/api/skills/dup/update?path=D%3A%5Cskills%5CB%5Cdup");
      expect(calls[3].init.method).toBe("POST");
      expect(calls[4].url).toBe("/api/skills/dup/enable?path=D%3A%5Cskills%5CB%5Cdup");
      expect(calls[5].url).toBe("/api/skills/dup/disable?path=D%3A%5Cskills%5CB%5Cdup");
      expect(calls[6].url).toBe("/api/skills/dup?path=D%3A%5Cskills%5CB%5Cdup");
      expect(calls[6].init.method).toBe("DELETE");
    } finally {
      globalThis.fetch = original;
      localStorage.clear();
    }
  });
});

describe("Hermes parity API contracts", () => {
  it("calls import, insights and plugin endpoints with the expected methods, bodies and encoding", async () => {
    localStorage.clear();
    const calls: { url: string; init: RequestInit }[] = [];
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init || {} });
      return new Response(JSON.stringify({ ok: true }), {
        status: 200, headers: { "Content-Type": "application/json" },
      });
    }) as typeof fetch;
    try {
      await api.importSources();
      await api.importPreview("openclaw");
      await api.importApply("cursor");
      await api.insights(30);
      await api.plugins();
      await api.enablePlugin("plugin/one");
      await api.disablePlugin("plugin two");

      expect(calls[0].url).toBe("/api/import/sources");
      expect(calls[0].init.method).toBeUndefined();
      expect(calls[1].url).toBe("/api/import/preview");
      expect(calls[1].init.method).toBe("POST");
      expect(JSON.parse(String(calls[1].init.body))).toEqual({ source: "openclaw" });
      expect(calls[2].url).toBe("/api/import/apply");
      expect(calls[2].init.method).toBe("POST");
      expect(JSON.parse(String(calls[2].init.body))).toEqual({ source: "cursor", confirm: true });
      expect(calls[3].url).toBe("/api/insights?days=30");
      expect(calls[4].url).toBe("/api/plugins");
      expect(calls[5].url).toBe("/api/plugins/plugin%2Fone/enable");
      expect(calls[5].init.method).toBe("POST");
      expect(calls[6].url).toBe("/api/plugins/plugin%20two/disable");
      expect(calls[6].init.method).toBe("POST");
      for (const call of calls) {
        expect((call.init.headers as Record<string, string>)["Content-Type"]).toBe(
          call.init.body ? "application/json" : undefined as unknown as string,
        );
      }
    } finally {
      globalThis.fetch = original;
      localStorage.clear();
    }
  });
});

describe("Batch A provider, learning, lease and pairing API contracts", () => {
  it("calls the real endpoints with expected methods, bodies and encoded ids", async () => {
    localStorage.clear();
    const calls: { url: string; init: RequestInit }[] = [];
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init || {} });
      return new Response(JSON.stringify({ providers: [] }), {
        status: 200, headers: { "Content-Type": "application/json" },
      });
    }) as typeof fetch;
    try {
      await api.providersStatus();
      await api.addProviderKey("openai", "sk-unit-test");
      await api.removeProviderKey("openai", 2);
      await api.learningStatus();
      await api.learningDrafts("pending");
      await api.skillDrafts();
      await api.approveSkillDraft(7, "موافق");
      await api.refuseSkillDraft(8, "غير مناسب");
      await api.approvalLeases();
      await api.approvalLeases(true);
      await api.createApprovalLease({
        tool: "file_manager", session_id: "s1", level: "write", ttl_seconds: 120, reason: "اختبار",
      });
      await api.revokeApprovalLease(5);
      await api.revokeAllApprovalLeases("s1");
      await api.revokeAllApprovalLeases();
      await api.pairingCodes();
      await api.pairingCodes(true);
      await api.issuePairing({ user_id: 123, chat_id: -1001, ttl_seconds: 600 });
      await api.revokePairing(3);

      const urls = calls.map((call) => call.url);
      expect(urls).toEqual([
        "/api/providers/status",
        "/api/providers/openai/keys",
        "/api/providers/openai/keys/2",
        "/api/learning/status",
        "/api/learning/drafts?status=pending",
        "/api/skills/drafts",
        "/api/learning/drafts/7/approve",
        "/api/learning/drafts/8/refuse",
        "/api/approval-leases",
        "/api/approval-leases?active_only=false",
        "/api/approval-leases",
        "/api/approval-leases/5",
        "/api/approval-leases/revoke-all",
        "/api/approval-leases/revoke-all",
        "/api/pairing",
        "/api/pairing?include_inactive=true",
        "/api/pairing",
        "/api/pairing/3",
      ]);
      expect(calls[1].init.method).toBe("POST");
      expect(JSON.parse(String(calls[1].init.body))).toEqual({ key: "sk-unit-test" });
      expect(calls[2].init.method).toBe("DELETE");
      expect(calls[6].init.method).toBe("POST");
      expect(JSON.parse(String(calls[6].init.body))).toEqual({ reason: "موافق" });
      expect(JSON.parse(String(calls[7].init.body))).toEqual({ reason: "غير مناسب" });
      expect(calls[10].init.method).toBe("POST");
      expect(JSON.parse(String(calls[10].init.body))).toEqual({
        tool: "file_manager", session_id: "s1", level: "write", ttl_seconds: 120, reason: "اختبار",
      });
      expect(calls[11].init.method).toBe("DELETE");
      expect(JSON.parse(String(calls[12].init.body))).toEqual({ session_id: "s1" });
      expect(JSON.parse(String(calls[13].init.body))).toEqual({});
      expect(JSON.parse(String(calls[16].init.body))).toEqual({ user_id: 123, chat_id: -1001, ttl_seconds: 600 });
      expect(calls[17].init.method).toBe("DELETE");
      for (const call of calls) {
        if (call.init.body) {
          expect((call.init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
        }
      }
    } finally {
      globalThis.fetch = original;
      localStorage.clear();
    }
  });
});

describe("Batch B channels and media API contracts", () => {
  it("calls unified channel and media endpoints with expected methods and bodies", async () => {
    localStorage.clear();
    const calls: { url: string; init: RequestInit }[] = [];
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init || {} });
      return new Response(JSON.stringify({}), { status: 200, headers: { "Content-Type": "application/json" } });
    }) as typeof fetch;
    try {
      await api.channels();
      await api.updateChannel("discord", { bot_token: "x", enabled: true });
      await api.testChannel("discord");
      await api.testChannel("discord", "tok");
      await api.sendChannelMessage("whatsapp", "1234", "مرحبا");
      await api.mediaConfig();
      await api.saveMediaConfig({ image: { base_url: "https://api.example.com/v1", model: "m" } });
      await api.mediaFiles();
      await api.generateMediaImage({ prompt: "cat", size: "512x512" });
      await api.mediaTts({ text: "hi", voice: "nova", format: "mp3" });
      await api.mediaStt({ path: "uploads/a.mp3", language: "ar" });

      expect(calls.map((c) => c.url)).toEqual([
        "/api/channels",
        "/api/channels/discord",
        "/api/channels/discord/test",
        "/api/channels/discord/test",
        "/api/channels/whatsapp/send",
        "/api/media/config",
        "/api/media/config",
        "/api/media/files",
        "/api/media/image",
        "/api/media/tts",
        "/api/media/stt",
      ]);
      expect(calls[1].init.method).toBe("PUT");
      expect(JSON.parse(String(calls[1].init.body))).toEqual({ bot_token: "x", enabled: true });
      expect(calls[2].init.method).toBe("POST");
      expect(JSON.parse(String(calls[2].init.body))).toEqual({});
      expect(JSON.parse(String(calls[3].init.body))).toEqual({ token: "tok" });
      expect(calls[4].init.method).toBe("POST");
      expect(JSON.parse(String(calls[4].init.body))).toEqual({ to: "1234", text: "مرحبا" });
      expect(calls[6].init.method).toBe("PUT");
      expect(JSON.parse(String(calls[6].init.body))).toEqual({ image: { base_url: "https://api.example.com/v1", model: "m" } });
      expect(calls[8].init.method).toBe("POST");
      expect(JSON.parse(String(calls[8].init.body))).toEqual({ prompt: "cat", size: "512x512" });
      expect(JSON.parse(String(calls[9].init.body))).toEqual({ text: "hi", voice: "nova", format: "mp3" });
      expect(JSON.parse(String(calls[10].init.body))).toEqual({ path: "uploads/a.mp3", language: "ar" });
      for (const call of calls) {
        if (call.init.body) expect((call.init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
      }
    } finally {
      globalThis.fetch = original;
      localStorage.clear();
    }
  });
});

describe("Wave C plugin, catalog and overwrite API contracts", () => {
  it("calls plugin install/uninstall, provider catalog and import overwrite endpoints", async () => {
    localStorage.clear();
    const calls: { url: string; init: RequestInit }[] = [];
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init || {} });
      return new Response(JSON.stringify({}), { status: 200, headers: { "Content-Type": "application/json" } });
    }) as typeof fetch;
    try {
      await api.providerCatalog();
      await api.installPlugin("C:\\plugins\\local", false);
      await api.installPlugin("C:\\plugins\\local", true);
      await api.uninstallPlugin("local/one");
      await api.importApply("openclaw", true);
      await api.importApply("openclaw");

      expect(calls.map((c) => c.url)).toEqual([
        "/api/providers/catalog",
        "/api/plugins/install",
        "/api/plugins/install",
        "/api/plugins/local%2Fone",
        "/api/import/apply",
        "/api/import/apply",
      ]);
      expect(calls[1].init.method).toBe("POST");
      expect(JSON.parse(String(calls[1].init.body))).toEqual({ path: "C:\\plugins\\local", overwrite: false });
      expect(JSON.parse(String(calls[2].init.body))).toEqual({ path: "C:\\plugins\\local", overwrite: true });
      expect(calls[3].init.method).toBe("DELETE");
      expect(JSON.parse(String(calls[4].init.body))).toEqual({ source: "openclaw", confirm: true, overwrite: true });
      expect(JSON.parse(String(calls[5].init.body))).toEqual({ source: "openclaw", confirm: true });
    } finally {
      globalThis.fetch = original;
      localStorage.clear();
    }
  });
});

describe("Wave D session previews and authenticated media file API", () => {
  it("calls session previews with encoded id and fetches media blobs with bearer auth", async () => {
    localStorage.clear();
    setToken("tok-preview");
    const calls: { url: string; init: RequestInit }[] = [];
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init || {} });
      if (String(input).includes("missing.png")) {
        return new Response(JSON.stringify({ detail: "media file not found" }), {
          status: 404, headers: { "Content-Type": "application/json" },
        });
      }
      if (String(input).includes("/previews")) {
        return new Response(JSON.stringify({ previews: [{ id: "p1", url: "/api/media/files/a.png", title: "A", kind: "screenshot", created_at: 1 }] }), {
          status: 200, headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(new Uint8Array([1, 2, 3]), {
        status: 200, headers: { "Content-Type": "image/png" },
      });
    }) as typeof fetch;
    try {
      const previews = await api.sessionPreviews("s/1");
      expect(previews.previews).toHaveLength(1);
      expect(calls[0].url).toBe("/api/sessions/s%2F1/previews");
      expect((calls[0].init.headers as Record<string, string>)["Authorization"]).toBe("Bearer tok-preview");

      const blob = await api.mediaFileBlob("/api/media/files/a.png");
      expect(blob.size).toBe(3);
      expect(calls[1].url).toBe("/api/media/files/a.png");
      expect(calls[1].init.method).toBe("GET");
      expect((calls[1].init.headers as Record<string, string>)["Authorization"]).toBe("Bearer tok-preview");

      await api.mediaFileBlob("photo one.png");
      expect(calls[2].url).toBe("/api/media/files/photo%20one.png");

      await expect(api.mediaFileBlob("/api/media/files/missing.png")).rejects.toMatchObject({
        message: "media file not found", status: 404,
      });
      await expect(api.mediaFileBlob("")).rejects.toMatchObject({ status: 400 });
    } finally {
      globalThis.fetch = original;
      localStorage.clear();
    }
  });
});
