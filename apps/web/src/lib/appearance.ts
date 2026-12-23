import type {
  AccentName, AppearanceSettings, FontScale, ResolvedTheme, SidebarDensity, ThemePreference,
} from "../types";

export const THEME_PREFERENCES: readonly ThemePreference[] = ["dark", "light", "system"];
export const ACCENT_NAMES: readonly AccentName[] = ["cyan", "azure", "emerald", "amber"];
export const FONT_SCALES: readonly FontScale[] = ["small", "medium", "large"];
export const SIDEBAR_DENSITIES: readonly SidebarDensity[] = ["comfortable", "compact"];

export const DEFAULT_APPEARANCE: AppearanceSettings = {
  theme: "dark",
  accent: "cyan",
  font_scale: "medium",
  sidebar_density: "comfortable",
  reduce_motion: false,
};

export interface AppliedAppearance extends AppearanceSettings {
  resolvedTheme: ResolvedTheme;
}

type AppearanceInput = {
  theme?: unknown;
  accent?: unknown;
  font_scale?: unknown;
  sidebar_density?: unknown;
  reduce_motion?: unknown;
} | null | undefined;

type AppearanceListener = (state: AppliedAppearance) => void;

const listeners = new Set<AppearanceListener>();
let active: AppearanceSettings | null = null;
let activeMediaQuery: MediaQueryList | null = null;
let detachMedia: (() => void) | null = null;

function oneOf<T extends string>(allowed: readonly T[], value: unknown): value is T {
  return typeof value === "string" && (allowed as readonly string[]).includes(value);
}

export function normalizeTheme(value: unknown): ThemePreference {
  return value === "light" || value === "system" || value === "dark" ? value : "dark";
}

export function normalizeAccent(value: unknown): AccentName {
  return oneOf(ACCENT_NAMES, value) ? value : "cyan";
}

export function normalizeFontScale(value: unknown): FontScale {
  return oneOf(FONT_SCALES, value) ? value : "medium";
}

export function normalizeSidebarDensity(value: unknown): SidebarDensity {
  return oneOf(SIDEBAR_DENSITIES, value) ? value : "comfortable";
}

export function normalizeReduceMotion(value: unknown): boolean {
  return value === true;
}

export function normalizeAppearance(value: AppearanceInput): AppearanceSettings {
  return {
    theme: normalizeTheme(value?.theme),
    accent: normalizeAccent(value?.accent),
    font_scale: normalizeFontScale(value?.font_scale),
    sidebar_density: normalizeSidebarDensity(value?.sidebar_density),
    reduce_motion: normalizeReduceMotion(value?.reduce_motion),
  };
}

export function systemPrefersDark(): boolean {
  try {
    if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
      return window.matchMedia("(prefers-color-scheme: dark)").matches;
    }
  } catch { /* fall through */ }
  return true;
}

/** يحوّل تفضيل السمة (dark/light/system) إلى سمة مطبقة فعلية. */
export function resolveTheme(preference: unknown, prefersDark?: boolean): ResolvedTheme {
  const normalized = normalizeTheme(preference);
  if (normalized === "system") return (prefersDark ?? systemPrefersDark()) ? "dark" : "light";
  return normalized;
}

function notify(state: AppliedAppearance): void {
  for (const listener of Array.from(listeners)) {
    try { listener(state); } catch { /* listeners must not break applying appearance */ }
  }
}

function paint(normalized: AppearanceSettings): AppliedAppearance {
  const prefersDark = normalized.theme === "system" && activeMediaQuery
    ? activeMediaQuery.matches
    : undefined;
  const resolvedTheme = resolveTheme(normalized.theme, prefersDark);
  const state: AppliedAppearance = { ...normalized, resolvedTheme };
  if (typeof document !== "undefined") {
    const root = document.documentElement;
    root.dataset.theme = resolvedTheme;
    root.dataset.themePreference = normalized.theme;
    root.dataset.accent = normalized.accent;
    root.dataset.fontScale = normalized.font_scale;
    root.dataset.sidebarDensity = normalized.sidebar_density;
    root.dataset.reduceMotion = normalized.reduce_motion ? "true" : "false";
  }
  notify(state);
  return state;
}

function detachSystemListener(): void {
  if (detachMedia) {
    try { detachMedia(); } catch { /* ignore */ }
    detachMedia = null;
  }
  activeMediaQuery = null;
}

function attachSystemListener(): void {
  detachSystemListener();
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
  try {
    const query = window.matchMedia("(prefers-color-scheme: dark)");
    activeMediaQuery = query;
    const onChange = () => {
      if (active) paint(active);
    };
    if (typeof query.addEventListener === "function") {
      query.addEventListener("change", onChange);
      detachMedia = () => query.removeEventListener("change", onChange);
    } else if (typeof query.addListener === "function") {
      query.addListener(onChange);
      detachMedia = () => query.removeListener(onChange);
    }
  } catch {
    detachMedia = null;
    activeMediaQuery = null;
  }
}

/**
 * يطبّق الإعدادات البصرية فوراً عبر data-* على عنصر html، ويتابع تغيّر
 * تفضيل النظام عند اختيار System. يستدعي المستمعين فقط عند التغيير الفعلي.
 */
export function applyAppearance(value: AppearanceInput): AppliedAppearance {
  const normalized = normalizeAppearance(value);
  active = normalized;
  if (normalized.theme === "system") attachSystemListener();
  else detachSystemListener();
  return paint(normalized);
}

export function subscribeAppearance(listener: AppearanceListener): () => void {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}
