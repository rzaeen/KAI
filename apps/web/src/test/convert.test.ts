import { describe, expect, it } from "vitest";
import { toUIMessages } from "../lib/convert";
import type { StoredMessage } from "../types";

describe("toUIMessages", () => {
  it("converts stored messages with tool calls and results into chat turns", () => {
    const stored: StoredMessage[] = [
      { role: "user", content: "اقرأ الملف" },
      { role: "assistant", content: "", tool_calls: [{ id: "c1", name: "file_manager", arguments: { action: "read", path: "a.txt" } }] },
      { role: "tool", content: "hello", tool_call_id: "c1", name: "file_manager" },
      { role: "assistant", content: "المحتوى hello" },
    ];
    const out = toUIMessages(stored);
    expect(out).toHaveLength(3);
    expect(out[0]).toMatchObject({ role: "user", content: "اقرأ الملف" });
    expect(out[1].role).toBe("assistant");
    expect(out[1].toolCalls?.[0].name).toBe("file_manager");
    expect(out[1].toolResults?.[0]).toMatchObject({ id: "c1", ok: true, output: "hello" });
    expect(out[2]).toMatchObject({ role: "assistant", content: "المحتوى hello" });
  });

  it("parses tool_calls stored as a JSON string and flags ERROR tool rows", () => {
    const stored: StoredMessage[] = [
      { role: "user", content: "x" },
      { role: "assistant", content: "", tool_calls: JSON.stringify([{ id: "t1", name: "terminal", arguments: {} }]) },
      { role: "tool", content: "ERROR: denied", tool_call_id: "t1", name: "terminal" },
    ];
    const out = toUIMessages(stored);
    expect(out[1].toolCalls?.[0].id).toBe("t1");
    expect(out[1].toolResults?.[0].ok).toBe(false);
  });

  it("drops empty assistant placeholders without content or tools", () => {
    const out = toUIMessages([{ role: "user", content: "hi" }, { role: "assistant", content: "" }]);
    expect(out).toHaveLength(1);
  });
});
