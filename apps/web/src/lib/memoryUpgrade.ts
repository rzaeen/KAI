export const MEMORY_UPGRADE_DEFAULTS = {
  memory_embedding_model: "nomic-embed-text",
  memory_hybrid_search: true,
  memory_vector_weight: 0.55,
  memory_conflict_threshold: 0.86,
  memory_embedding_base_url: "",
  memory_reflect_enabled: false,
  memory_reflect_days: 7,
  memory_reflect_limit: 5,
  memory_graph_enabled: false,
  memory_blocks_enabled: false,
  instincts_enabled: false,
  instincts_max_tokens: 500,
} as const;

export type MemoryUpgradeSettings = {
  memory_embedding_model: string;
  memory_hybrid_search: boolean;
  memory_vector_weight: number;
  memory_conflict_threshold: number;
  memory_embedding_base_url: string;
  memory_reflect_enabled: boolean;
  memory_reflect_days: number;
  memory_reflect_limit: number;
  memory_graph_enabled: boolean;
  memory_blocks_enabled: boolean;
  instincts_enabled: boolean;
  instincts_max_tokens: number;
};

export const MEMORY_UPGRADE_KEYS: (keyof MemoryUpgradeSettings)[] = [
  "memory_embedding_model", "memory_hybrid_search", "memory_vector_weight", "memory_conflict_threshold",
  "memory_embedding_base_url", "memory_reflect_enabled", "memory_reflect_days", "memory_reflect_limit",
  "memory_graph_enabled", "memory_blocks_enabled", "instincts_enabled", "instincts_max_tokens",
];

export const MEMORY_UPGRADE_BOUNDS = {
  memory_vector_weight: { min: 0, max: 1 },
  memory_conflict_threshold: { min: 0.5, max: 0.99 },
  memory_reflect_days: { min: 1, max: 365, integer: true },
  memory_reflect_limit: { min: 1, max: 20, integer: true },
  instincts_max_tokens: { min: 50, max: 4000, integer: true },
} as const;

export function isValidVectorWeight(value: unknown): boolean {
  const num = Number(value);
  return Number.isFinite(num) && num >= 0 && num <= 1;
}

export function isValidConflictThreshold(value: unknown): boolean {
  const num = Number(value);
  return Number.isFinite(num) && num >= 0.5 && num <= 0.99;
}

export function isValidReflectDays(value: unknown): boolean {
  const num = Number(value);
  return Number.isInteger(num) && num >= 1 && num <= 365;
}

export function isValidReflectLimit(value: unknown): boolean {
  const num = Number(value);
  return Number.isInteger(num) && num >= 1 && num <= 20;
}

export function isValidInstinctsMaxTokens(value: unknown): boolean {
  const num = Number(value);
  return Number.isInteger(num) && num >= 50 && num <= 4000;
}

export function hasMemoryUpgradeSettings(settings: Record<string, unknown> | null | undefined): boolean {
  if (!settings || typeof settings !== "object") return false;
  return MEMORY_UPGRADE_KEYS.some((key) => Object.prototype.hasOwnProperty.call(settings, key));
}

export function normalizeMemoryUpgrade(value: unknown): MemoryUpgradeSettings {
  const src = value && typeof value === "object" ? value as Record<string, unknown> : {};
  const bool = (key: keyof MemoryUpgradeSettings, fallback: boolean) => (
    typeof src[key] === "boolean" ? src[key] as boolean : fallback
  );
  return {
    memory_embedding_model: typeof src.memory_embedding_model === "string" ? src.memory_embedding_model : MEMORY_UPGRADE_DEFAULTS.memory_embedding_model,
    memory_hybrid_search: bool("memory_hybrid_search", MEMORY_UPGRADE_DEFAULTS.memory_hybrid_search),
    memory_vector_weight: isValidVectorWeight(src.memory_vector_weight) ? Number(src.memory_vector_weight) : MEMORY_UPGRADE_DEFAULTS.memory_vector_weight,
    memory_conflict_threshold: isValidConflictThreshold(src.memory_conflict_threshold) ? Number(src.memory_conflict_threshold) : MEMORY_UPGRADE_DEFAULTS.memory_conflict_threshold,
    memory_embedding_base_url: typeof src.memory_embedding_base_url === "string" ? src.memory_embedding_base_url : MEMORY_UPGRADE_DEFAULTS.memory_embedding_base_url,
    memory_reflect_enabled: bool("memory_reflect_enabled", MEMORY_UPGRADE_DEFAULTS.memory_reflect_enabled),
    memory_reflect_days: isValidReflectDays(src.memory_reflect_days) ? Number(src.memory_reflect_days) : MEMORY_UPGRADE_DEFAULTS.memory_reflect_days,
    memory_reflect_limit: isValidReflectLimit(src.memory_reflect_limit) ? Number(src.memory_reflect_limit) : MEMORY_UPGRADE_DEFAULTS.memory_reflect_limit,
    memory_graph_enabled: bool("memory_graph_enabled", MEMORY_UPGRADE_DEFAULTS.memory_graph_enabled),
    memory_blocks_enabled: bool("memory_blocks_enabled", MEMORY_UPGRADE_DEFAULTS.memory_blocks_enabled),
    instincts_enabled: bool("instincts_enabled", MEMORY_UPGRADE_DEFAULTS.instincts_enabled),
    instincts_max_tokens: isValidInstinctsMaxTokens(src.instincts_max_tokens) ? Number(src.instincts_max_tokens) : MEMORY_UPGRADE_DEFAULTS.instincts_max_tokens,
  };
}
