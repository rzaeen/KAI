import type { Key } from "../i18n";
import type { RouteTaskClass, RoutingChains } from "../types";

export const ROUTING_TASKS: readonly RouteTaskClass[] = ["chat", "research", "code", "tools-heavy", "summarize"];
export const MAX_ROUTING_CHAIN_ENTRIES = 16;

/** provider:model — نفس قواعد الخادم: provider بسيط، وmodel يسمح بنقطتين مثل ollama:qwen2.5:7b. */
export const CHAIN_TOKEN_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}:[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}$/;

const ROUTE_CLASS_KEYS: Record<RouteTaskClass, Key> = {
  chat: "routeClassChat",
  research: "routeClassResearch",
  code: "routeClassCode",
  "tools-heavy": "routeClassToolsHeavy",
  summarize: "routeClassSummarize",
};

const ROUTE_CLASS_DESC_KEYS: Record<RouteTaskClass, Key> = {
  chat: "routingClassChatDesc",
  research: "routingClassResearchDesc",
  code: "routingClassCodeDesc",
  "tools-heavy": "routingClassToolsHeavyDesc",
  summarize: "routingClassSummarizeDesc",
};

export function isRouteTaskClass(value: unknown): value is RouteTaskClass {
  return typeof value === "string" && (ROUTING_TASKS as readonly string[]).includes(value);
}

export function emptyRoutingChains(): RoutingChains {
  return { chat: [], research: [], code: [], "tools-heavy": [], summarize: [] };
}

export function normalizeRoutingEnabled(value: unknown): boolean {
  return value === true;
}

export function normalizeRoutingChains(value: unknown): RoutingChains {
  const out = emptyRoutingChains();
  if (!value || typeof value !== "object") return out;
  const record = value as Record<string, unknown>;
  for (const task of ROUTING_TASKS) {
    const raw = record[task];
    if (!Array.isArray(raw)) continue;
    const seen = new Set<string>();
    for (const item of raw) {
      if (typeof item !== "string") continue;
      const trimmed = item.trim();
      if (trimmed && !seen.has(trimmed)) {
        seen.add(trimmed);
        out[task].push(trimmed);
      }
    }
  }
  return out;
}

/** يفصل النص بفواصل إنجليزية/عربية/أسطر ويعيد النماذج الصالحة والرموز غير الصالحة. */
export function parseRoutingChainInput(text: string): { models: string[]; invalid: string[]; tooMany: boolean } {
  const tokens = String(text || "").split(/[,،\n]+/).map((token) => token.trim()).filter(Boolean);
  const models: string[] = [];
  const invalid: string[] = [];
  const seen = new Set<string>();
  for (const token of tokens) {
    if (!CHAIN_TOKEN_RE.test(token)) {
      invalid.push(token);
      continue;
    }
    if (!seen.has(token)) {
      seen.add(token);
      models.push(token);
    }
  }
  return { models, invalid, tooMany: models.length > MAX_ROUTING_CHAIN_ENTRIES };
}

export function routingChainsToText(chains: unknown): Record<RouteTaskClass, string> {
  const normalized = normalizeRoutingChains(chains);
  return {
    chat: normalized.chat.join(", "),
    research: normalized.research.join(", "),
    code: normalized.code.join(", "),
    "tools-heavy": normalized["tools-heavy"].join(", "),
    summarize: normalized.summarize.join(", "),
  };
}

export function emptyRoutingText(): Record<RouteTaskClass, string> {
  return { chat: "", research: "", code: "", "tools-heavy": "", summarize: "" };
}

export function parseAllRoutingChains(texts: Record<RouteTaskClass, string>): RoutingChains {
  const out = emptyRoutingChains();
  for (const task of ROUTING_TASKS) out[task] = parseRoutingChainInput(texts[task] || "").models;
  return out;
}

export function routeClassLabel(task: string, t: (key: Key) => string): string {
  if (isRouteTaskClass(task)) return t(ROUTE_CLASS_KEYS[task]);
  return task || "—";
}

export function routeClassDescriptionKey(task: RouteTaskClass): Key {
  return ROUTE_CLASS_DESC_KEYS[task];
}
