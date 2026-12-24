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
