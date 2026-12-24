import type { SubagentProfile } from "../types";

export const MAX_MODEL_FALLBACK = 5;
export const CONTEXT_RATIO_MIN = 0.3;
export const CONTEXT_RATIO_MAX = 0.8;
export const CONTEXT_KEEP_MIN = 2;
export const CONTEXT_KEEP_MAX = 20;
export const CONTEXT_DEFAULTS = {
  context_compression: true,
  context_compression_ratio: 0.5,
  context_keep_recent: 6,
} as const;

export const PROVIDER_ID_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;
export const SUBAGENT_PROFILE_NAME_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,40}$/;
export const MAX_SUBAGENT_PROFILES = 20;

export const SUBAGENT_BOUNDS = {
  max_steps: { min: 1, max: 24, integer: true },
  max_seconds: { min: 1, max: 3600, integer: false },
  max_tool_calls: { min: 1, max: 120, integer: true },
  max_tokens: { min: 100, max: 500000, integer: true },
  temperature: { min: 0, max: 2, integer: false },
  max_output_tokens: { min: 64, max: 32768, integer: true },
} as const;

export type SubagentLimitKey = keyof typeof SUBAGENT_BOUNDS;

/** Matches the server's parse_model_ref: provider first colon, model may contain more colons. */
export function parseModelRef(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const text = value.trim();
  const sep = text.indexOf(":");
  if (sep <= 0) return null;
  const provider = text.slice(0, sep).trim();
  const model = text.slice(sep + 1).trim();
  if (!PROVIDER_ID_RE.test(provider)) return null;
  if (!model || model.length > 200 || /[\u0000-\u001f\u007f]/.test(model)) return null;
  return `${provider}:${model}`;
}

export function normalizeModelFallback(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  const out: string[] = [];
  for (const item of value) {
    const ref = parseModelRef(item);
    if (ref && !out.includes(ref)) {
      out.push(ref);
      if (out.length >= MAX_MODEL_FALLBACK) break;
    }
  }
  return out;
}

export function normalizeContextSettings(value: Record<string, unknown> | null | undefined): {
  context_compression: boolean;
  context_compression_ratio: number;
  context_keep_recent: number;
} {
  const raw = value || {};
  const compression = typeof raw.context_compression === "boolean" ? raw.context_compression : CONTEXT_DEFAULTS.context_compression;
  const ratioNum = Number(raw.context_compression_ratio);
  const ratio = Number.isFinite(ratioNum) && ratioNum >= CONTEXT_RATIO_MIN && ratioNum <= CONTEXT_RATIO_MAX
    ? ratioNum : CONTEXT_DEFAULTS.context_compression_ratio;
  const keepNum = Number(raw.context_keep_recent);
  const keep = Number.isInteger(keepNum) && keepNum >= CONTEXT_KEEP_MIN && keepNum <= CONTEXT_KEEP_MAX
    ? keepNum : CONTEXT_DEFAULTS.context_keep_recent;
  return { context_compression: compression, context_compression_ratio: ratio, context_keep_recent: keep };
}

export function isValidContextRatio(value: unknown): boolean {
  const num = Number(value);
  return Number.isFinite(num) && num >= CONTEXT_RATIO_MIN && num <= CONTEXT_RATIO_MAX;
}

export function isValidKeepRecent(value: unknown): boolean {
  const num = Number(value);
  return Number.isInteger(num) && num >= CONTEXT_KEEP_MIN && num <= CONTEXT_KEEP_MAX;
}

export function normalizeSubagentProfiles(value: unknown): Record<string, SubagentProfile> {
  if (!value || typeof value !== "object" || Array.isArray(value)) return {};
  const out: Record<string, SubagentProfile> = {};
  for (const [rawName, rawCfg] of Object.entries(value as Record<string, unknown>)) {
    const name = String(rawName).trim();
    if (!SUBAGENT_PROFILE_NAME_RE.test(name) || Object.keys(out).length >= MAX_SUBAGENT_PROFILES) continue;
    if (!rawCfg || typeof rawCfg !== "object" || Array.isArray(rawCfg)) continue;
    const src = rawCfg as Record<string, unknown>;
    const cfg: SubagentProfile = {};
    if (typeof src.provider === "string" && src.provider.trim()) cfg.provider = src.provider.trim().slice(0, 200);
    if (typeof src.model === "string" && src.model.trim()) cfg.model = src.model.trim().slice(0, 200);
    for (const key of Object.keys(SUBAGENT_BOUNDS) as SubagentLimitKey[]) {
      const raw = src[key];
      if (raw === undefined || raw === null || raw === "") continue;
      const num = Number(raw);
      const bounds = SUBAGENT_BOUNDS[key];
      if (!Number.isFinite(num) || num < bounds.min || num > bounds.max) continue;
      if (bounds.integer && !Number.isInteger(num)) continue;
      if (key === "temperature" || key === "max_seconds") cfg[key] = num;
      else cfg[key] = num;
    }
    out[name] = cfg;
  }
  return out;
}

export function serializeSubagentProfile(cfg: SubagentProfile): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  if (cfg.provider) out.provider = cfg.provider;
  if (cfg.model) out.model = cfg.model;
  for (const key of Object.keys(SUBAGENT_BOUNDS) as SubagentLimitKey[]) {
    const value = cfg[key];
    if (value !== undefined && value !== null) out[key] = value;
  }
  return out;
}
