import type { StoredMessage, ToolCall, UIMessage } from "../types";

/** Convert stored session messages (with tool rows) into UI chat turns. */
export function toUIMessages(stored: StoredMessage[]): UIMessage[] {
  const out: UIMessage[] = [];
  let last: UIMessage | null = null;
  stored.forEach((m, i) => {
    if (m.role === "user") {
      last = null;
      const automatic = m.automatic === true || m.source === "gateway" || m.source === "scheduler" || m.source === "task" || m.source === "automation";
      out.push({ id: `u-${i}`, role: "user", content: m.content, ...(automatic ? { automatic: true } : {}) });
    } else if (m.role === "assistant") {
      let calls: ToolCall[] = [];
      if (Array.isArray(m.tool_calls)) calls = m.tool_calls as ToolCall[];
      else if (typeof m.tool_calls === "string" && m.tool_calls) {
        try { calls = JSON.parse(m.tool_calls); } catch { calls = []; }
      }
      last = { id: `a-${i}`, role: "assistant", content: m.content || "", toolCalls: calls };
      out.push(last);
    } else if (m.role === "tool") {
      if (!last) {
        last = { id: `a-${i}`, role: "assistant", content: "" };
        out.push(last);
      }
      last.toolResults = [
        ...(last.toolResults || []),
        { id: m.tool_call_id || `t-${i}`, name: m.name || "tool", ok: !(m.content || "").startsWith("ERROR:"), output: m.content },
      ];
    }
  });
  return out.filter((m) => !(m.role === "assistant" && !m.content && !(m.toolCalls?.length)));
}
