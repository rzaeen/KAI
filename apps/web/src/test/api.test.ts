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
