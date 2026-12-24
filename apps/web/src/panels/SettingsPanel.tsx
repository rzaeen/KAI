import { useCallback, useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import {
  Activity, AlertTriangle, AlignJustify, Brain, ArrowDown, ArrowUp, Check, Cpu, Database, Eye, FolderInput, GitBranch, HardDrive,
  Info, KeyRound, Keyboard, Languages, List, MessageSquarePlus, Monitor, Moon, Palette, PanelLeftClose, Plus,
  RotateCcw, Save, Search, Settings as SettingsIcon, Shield, SlidersHorizontal, Sparkles, Sun, Trash2, X, type LucideIcon,
} from "lucide-react";
import { api } from "../api";
import { useI18n, type Lang } from "../i18n";
import type {
  AppearanceSettings, BackupPreviewResponse, CommandShortcut, InsightsResponse, ModelEntry, ProviderInfo,
  RoutePreviewResponse, RouteTaskClass, Settings, SystemInfo,
} from "../types";
import {
  ACCENT_NAMES, FONT_SCALES, SIDEBAR_DENSITIES, THEME_PREFERENCES, applyAppearance, normalizeAppearance,
} from "../lib/appearance";
import {
  ROUTING_TASKS, normalizeRoutingChains, normalizeRoutingEnabled, parseAllRoutingChains,
  parseRoutingChainInput, routeClassDescriptionKey, routeClassLabel, routingChainsToText,
} from "../lib/routing";
import {
  CONTEXT_DEFAULTS, CONTEXT_KEEP_MAX, CONTEXT_KEEP_MIN, CONTEXT_RATIO_MAX, CONTEXT_RATIO_MIN,
  MAX_MODEL_FALLBACK, isValidContextRatio, isValidKeepRecent, normalizeContextSettings,
  normalizeModelFallback, parseModelRef,
} from "../lib/featureSettings";
import {
  hasMemoryUpgradeSettings, isValidConflictThreshold, isValidInstinctsMaxTokens, isValidReflectDays,
  isValidReflectLimit, isValidVectorWeight, normalizeMemoryUpgrade,
} from "../lib/memoryUpgrade";
import { Spinner } from "../components/ui";
import IconTile from "../components/IconTile";
import { KaiMark } from "../components/Brand";
import ProviderKeysSection from "./ProviderKeysSection";

type Notify = (msg: string, isError?: boolean) => void;

export type SettingsGroup = "general" | "appearance" | "routing" | "providers" | "agent" | "security" | "data" | "shortcuts" | "about";

interface Props {
  settings: Settings | null;
  system: SystemInfo | null;
  workspace: string;
  dataDir: string;
  onSaved: (s: Settings) => void;
  notify: Notify;
  group?: SettingsGroup;
  onGroupChange?: (group: SettingsGroup) => void;
  models?: ModelEntry[];
  providers?: ProviderInfo[];
  onOpenDesign?: () => void;
  onOpenImport?: () => void;
}

type NumKey = "max_steps" | "max_seconds" | "max_tool_calls" | "max_tokens" | "max_output_tokens" | "max_context_tokens" | "temperature";

const NUM_RULES: Record<NumKey, { min: number; max: number; integer: boolean }> = {
  max_steps: { min: 1, max: 200, integer: true },
  max_seconds: { min: 5, max: 7200, integer: true },
  max_tool_calls: { min: 1, max: 500, integer: true },
  max_tokens: { min: 100, max: 2000000, integer: true },
  max_output_tokens: { min: 64, max: 200000, integer: true },
  max_context_tokens: { min: 1000, max: 2000000, integer: true },
  temperature: { min: 0, max: 2, integer: false },
};

function snapshot(s: Settings): string {
  const appearance = normalizeAppearance(s);
  const routingChains = normalizeRoutingChains(s.routing_chains);
  const context = normalizeContextSettings(s as Record<string, unknown>);
  return JSON.stringify([
    s.language,
    appearance.theme, appearance.accent, appearance.font_scale, appearance.sidebar_density, appearance.reduce_motion,
    normalizeRoutingEnabled(s.routing_enabled),
    ROUTING_TASKS.map((task) => [task, routingChains[task]]),
    [...(s.auto_approve || [])].sort(),
    Number(s.max_steps), Number(s.max_seconds), Number(s.max_tool_calls), Number(s.max_tokens),
    Number(s.temperature), Number(s.max_output_tokens), Number(s.max_context_tokens),
    context.context_compression, context.context_compression_ratio, context.context_keep_recent,
    normalizeModelFallback(s.model_fallback),
    normalizeMemoryUpgrade(s),
  ]);
}

interface GroupDef {
  id: SettingsGroup;
  label: string;
  icon: LucideIcon;
  keywords: string;
}

export default function SettingsPanel({
  settings, system, workspace, dataDir, onSaved, notify, group: groupProp, onGroupChange, models, providers = [], onOpenDesign, onOpenImport,
}: Props) {
  const { t, lang, setLang } = useI18n();
  const [draft, setDraft] = useState<Settings | null>(settings);
  const [busy, setBusy] = useState(false);
  const [touched, setTouched] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [search, setSearch] = useState("");
  const [internalGroup, setInternalGroup] = useState<SettingsGroup>(groupProp || "general");
  const [routingText, setRoutingText] = useState<Record<RouteTaskClass, string>>(
    () => routingChainsToText(settings?.routing_chains),
  );
  const [availableModels, setAvailableModels] = useState<ModelEntry[]>(() => models || []);
  const [modelsLoading, setModelsLoading] = useState(false);
  const [modelsLoaded, setModelsLoaded] = useState(Boolean(models && models.length > 0));
  const [modelsError, setModelsError] = useState("");
  const [previewText, setPreviewText] = useState("");
  const [previewBusy, setPreviewBusy] = useState(false);
  const [previewResult, setPreviewResult] = useState<RoutePreviewResponse | null>(null);
  const [previewError, setPreviewError] = useState("");
  const [fallbackInput, setFallbackInput] = useState("");
  const [fallbackError, setFallbackError] = useState("");
  const [usageDays, setUsageDays] = useState<7 | 30 | 90>(7);
  const [usageData, setUsageData] = useState<InsightsResponse | null>(null);
  const [usageLoading, setUsageLoading] = useState(false);
  const [usageError, setUsageError] = useState("");
  const [backupData, setBackupData] = useState<BackupPreviewResponse | null>(null);
  const [backupLoading, setBackupLoading] = useState(false);
  const [backupError, setBackupError] = useState("");
  const [serverShortcuts, setServerShortcuts] = useState<CommandShortcut[]>([]);
  const [shortcutsLoading, setShortcutsLoading] = useState(false);
  const [shortcutsError, setShortcutsError] = useState("");
  const [shortcutsLoaded, setShortcutsLoaded] = useState(false);
  const usageReqRef = useRef(0);
  const backupReqRef = useRef(0);
  const shortcutsReqRef = useRef(0);
  const settingsRef = useRef(settings);
  settingsRef.current = settings;
  const tRef = useRef(t);
  tRef.current = t;
  const modelsFetchRef = useRef(false);
  const previewRequestRef = useRef(0);
  const uid = useId();

  const groups = useMemo<GroupDef[]>(() => [
    {
      id: "general", label: t("settingsGroupGeneral"), icon: SettingsIcon,
      keywords: "general عام language لغة health صحة system نظام cpu memory disk",
    },
    {
      id: "appearance", label: t("settingsGroupAppearance"), icon: Palette,
      keywords: "appearance مظهر theme ثيم سمة dark light system accent لون أكسنت font خط حجم density كثافة motion حركة",
    },
    {
      id: "routing", label: t("settingsGroupRouting"), icon: GitBranch,
      keywords: "routing توجيه chains سلاسل models نماذج chat research code tools-heavy summarize معاينة preview",
    },
    {
      id: "providers", label: t("settingsGroupProviders"), icon: KeyRound,
      keywords: "models providers connections keys api مفاتيح مزودين نماذج اتصالات احتياط fallback key rotation",
    },
    {
      id: "agent", label: t("settingsGroupAgent"), icon: Sparkles,
      keywords: "agent وكيل behaviour سلوك steps خطوات seconds ثواني tool calls أدوات tokens رموز temperature إبداع context سياق compression ضغط ratio نسبة memory ذاكرة embedding تضمين hybrid هجين graph رسم blocks كتل instincts حدوس",
    },
    {
      id: "security", label: t("settingsGroupSecurity"), icon: Shield,
      keywords: "security أمان auto approve موافقة تلقائية write كتابة execute تنفيذ dangerous خطرة",
    },
    {
      id: "data", label: t("settingsGroupData"), icon: Database,
      keywords: "data بيانات workspace مساحة عمل data dir مجلد python locations موقع import استيراد openclaw claude codex cursor معالج",
    },
    {
      id: "shortcuts", label: t("settingsGroupShortcuts"), icon: Keyboard,
      keywords: "shortcuts اختصارات keyboard لوحة مفاتيح keys Ctrl Cmd N K B Esc",
    },
    {
      id: "about", label: t("settingsGroupAbout"), icon: Info,
      keywords: "about حول version إصدار license ترخيص Apache KAI كاي",
    },
  ], [t]);

  const activeGroup: SettingsGroup = groupProp ?? internalGroup;
  const setActiveGroup = useCallback((next: SettingsGroup) => {
    if (groupProp === undefined) setInternalGroup(next);
    onGroupChange?.(next);
  }, [groupProp, onGroupChange]);

  const visibleGroups = useMemo(() => {
    const q = search.trim().toLowerCase();
    const terms = q.split(/\s+/).filter(Boolean);
    if (terms.length === 0) return groups;
    return groups.filter((group) => {
      const haystack = `${group.label} ${group.keywords}`.toLowerCase();
      return terms.every((term) => haystack.includes(term));
    });
  }, [groups, search]);

  useEffect(() => {
    if (!search.trim() || visibleGroups.length === 0) return;
    if (!visibleGroups.some((group) => group.id === activeGroup)) {
      setActiveGroup(visibleGroups[0].id);
    }
  }, [activeGroup, search, setActiveGroup, visibleGroups]);

  useEffect(() => {
    setDraft(settings);
    setTouched(false);
    setSaveError("");
    setRoutingText(routingChainsToText(settings?.routing_chains));
    setPreviewResult(null);
    setPreviewError("");
    setFallbackInput("");
    setFallbackError("");
    if (settings) applyAppearance(settings);
  }, [settings]);

  // Preview changes are discarded when leaving the panel without saving.
  useEffect(() => () => {
    previewRequestRef.current += 1;
    const saved = settingsRef.current;
    applyAppearance(saved);
    if (saved && (saved.language === "ar" || saved.language === "en")) setLang(saved.language);
  }, [setLang]);

  useEffect(() => {
    if (models && models.length > 0) {
      setAvailableModels(models);
      setModelsLoaded(true);
    }
  }, [models]);

  const loadRoutingModels = useCallback(async () => {
    if (typeof api.models !== "function") {
      setModelsLoaded(true);
      return;
    }
    setModelsLoading(true);
    setModelsError("");
    try {
      const res = await api.models();
      setAvailableModels(Array.isArray(res?.models) ? res.models : []);
      setModelsLoaded(true);
    } catch (error) {
      setModelsError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      setModelsLoading(false);
    }
  }, []);

  useEffect(() => {
    if ((activeGroup !== "routing" && activeGroup !== "providers") || modelsLoaded || modelsFetchRef.current) return;
    if (models && models.length > 0) {
      setAvailableModels(models);
      setModelsLoaded(true);
      return;
    }
    modelsFetchRef.current = true;
    void loadRoutingModels().finally(() => { modelsFetchRef.current = false; });
  }, [activeGroup, loadRoutingModels, models, modelsLoaded]);

  const loadUsage = useCallback(async (days: 7 | 30 | 90) => {
    if (typeof api.usageSummary !== "function") return;
    const requestId = ++usageReqRef.current;
    setUsageLoading(true);
    setUsageError("");
    try {
      const res = await api.usageSummary(days);
      if (requestId !== usageReqRef.current) return;
      setUsageData(res);
    } catch (error) {
      if (requestId !== usageReqRef.current) return;
      setUsageData(null);
      setUsageError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === usageReqRef.current) setUsageLoading(false);
    }
  }, []);

  const loadBackup = useCallback(async () => {
    if (typeof api.backupPreview !== "function") return;
    const requestId = ++backupReqRef.current;
    setBackupLoading(true);
    setBackupError("");
    try {
      const res = await api.backupPreview();
      if (requestId !== backupReqRef.current) return;
      setBackupData(res);
    } catch (error) {
      if (requestId !== backupReqRef.current) return;
      setBackupError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === backupReqRef.current) setBackupLoading(false);
    }
  }, []);

  const loadServerShortcuts = useCallback(async () => {
    if (typeof api.commandShortcuts !== "function") return;
    const requestId = ++shortcutsReqRef.current;
    setShortcutsLoading(true);
    setShortcutsError("");
    try {
      const res = await api.commandShortcuts();
      if (requestId !== shortcutsReqRef.current) return;
      setServerShortcuts(Array.isArray(res?.shortcuts) ? res.shortcuts : []);
      setShortcutsLoaded(true);
    } catch (error) {
      if (requestId !== shortcutsReqRef.current) return;
      setShortcutsError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === shortcutsReqRef.current) setShortcutsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeGroup !== "data" || typeof api.usageSummary !== "function") return;
    void loadUsage(usageDays);
  }, [activeGroup, loadUsage, usageDays]);

  useEffect(() => {
    if (activeGroup !== "data" || backupData || backupLoading || typeof api.backupPreview !== "function") return;
    void loadBackup();
  }, [activeGroup, backupData, backupLoading, loadBackup]);

  useEffect(() => {
    if (activeGroup !== "shortcuts" || shortcutsLoaded || typeof api.commandShortcuts !== "function") return;
    void loadServerShortcuts();
  }, [activeGroup, loadServerShortcuts, shortcutsLoaded]);

  useEffect(() => () => {
    usageReqRef.current += 1;
    backupReqRef.current += 1;
    shortcutsReqRef.current += 1;
  }, []);

  const formatNumber = (value: number) => new Intl.NumberFormat(lang === "ar" ? "ar-u-nu-latn" : "en-US").format(Number.isFinite(value) ? value : 0);
  const formatUsd = (value: number) => `$${new Intl.NumberFormat(lang === "ar" ? "ar-u-nu-latn" : "en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4 }).format(Number.isFinite(value) ? value : 0)}`;
  const formatBytes = (value: number) => {
    const n = Number.isFinite(value) ? Math.max(0, value) : 0;
    if (n < 1024) return `${formatNumber(n)} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  };
  const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad|iPod/i.test(`${navigator.platform || ""} ${navigator.userAgent || ""}`);
  const shortcutKeyText = (item: CommandShortcut) => (isMac && item.keys_mac ? item.keys_mac : item.keys);
  const shortcutScopeLabel = (scope?: string) => {
    if (!scope) return t("shortcutScopeOther");
    const key = scope.toLowerCase();
    if (key === "global") return t("shortcutScopeGlobal");
    if (key === "editor" || key === "composer") return t("shortcutScopeComposer");
    if (key === "turn" || key === "run") return t("shortcutScopeRun");
    return scope;
  };
  const usageTotals = usageData?.totals;
  const usageAllUnknown = Boolean(usageTotals && usageTotals.runs > 0 && usageTotals.unknown_cost_runs >= usageTotals.runs);
  const usageCostUnclear = Boolean(usageTotals && (usageAllUnknown || (usageTotals.known_cost_usd === 0 && usageTotals.unknown_cost_runs > 0)));

  const errors = useMemo(() => {
    if (!draft) return {} as Partial<Record<NumKey, string>>;
    const out: Partial<Record<NumKey, string>> = {};
    for (const key of Object.keys(NUM_RULES) as NumKey[]) {
      const rule = NUM_RULES[key];
      const value = Number(draft[key]);
      if (!Number.isFinite(value) || value < rule.min || value > rule.max || (rule.integer && !Number.isInteger(value))) {
        out[key] = t("invalidNumber");
      }
    }
    return out;
  }, [draft, t]);

  const appearance = useMemo<AppearanceSettings>(() => normalizeAppearance(draft), [draft]);
  const contextSettings = useMemo(() => normalizeContextSettings(draft as Record<string, unknown> | null), [draft]);
  const contextRatioValue = draft?.context_compression_ratio ?? contextSettings.context_compression_ratio;
  const contextKeepValue = draft?.context_keep_recent ?? contextSettings.context_keep_recent;
  const contextRatioInvalid = !isValidContextRatio(contextRatioValue);
  const contextKeepInvalid = !isValidKeepRecent(contextKeepValue);
  const fallbackRefs = useMemo(() => normalizeModelFallback(draft?.model_fallback), [draft]);
  const upgradeExposed = useMemo(() => hasMemoryUpgradeSettings(settings as Record<string, unknown> | null), [settings]);
  const upgrade = useMemo(() => normalizeMemoryUpgrade(draft), [draft]);
  const upgradeRaw = (key: "memory_vector_weight" | "memory_conflict_threshold" | "memory_reflect_days" | "memory_reflect_limit" | "instincts_max_tokens") => {
    const value = draft ? draft[key] : undefined;
    return value === undefined || value === null ? upgrade[key] : value;
  };
  const upgradeErrors = useMemo(() => ({
    memory_vector_weight: !isValidVectorWeight(upgradeRaw("memory_vector_weight")),
    memory_conflict_threshold: !isValidConflictThreshold(upgradeRaw("memory_conflict_threshold")),
    memory_reflect_days: !isValidReflectDays(upgradeRaw("memory_reflect_days")),
    memory_reflect_limit: !isValidReflectLimit(upgradeRaw("memory_reflect_limit")),
    instincts_max_tokens: !isValidInstinctsMaxTokens(upgradeRaw("instincts_max_tokens")),
  }), [draft, upgrade]);
  const routingParsed = useMemo(() => {
    const out = {} as Record<RouteTaskClass, { models: string[]; invalid: string[]; tooMany: boolean }>;
    for (const task of ROUTING_TASKS) out[task] = parseRoutingChainInput(routingText[task] || "");
    return out;
  }, [routingText]);
  const routingHasErrors = useMemo(
    () => ROUTING_TASKS.some((task) => routingParsed[task].invalid.length > 0 || routingParsed[task].tooMany),
    [routingParsed],
  );
  const savedRoutingText = useMemo(() => routingChainsToText(settings?.routing_chains), [settings]);
  const routingTextDirty = useMemo(
    () => ROUTING_TASKS.some((task) => (routingText[task] || "").trim() !== savedRoutingText[task].trim()),
    [routingText, savedRoutingText],
  );
  const modelSuggestions = useMemo(() => {
    const seen = new Set<string>();
    const out: { value: string; label: string }[] = [];
    for (const model of availableModels) {
      const value = `${model.provider}:${model.id}`;
      if (seen.has(value)) continue;
      seen.add(value);
      out.push({ value, label: model.label || model.id });
    }
    return out;
  }, [availableModels]);
  const dirty = Boolean(draft && settings && (snapshot(draft) !== snapshot(settings) || routingTextDirty));
  const upgradeHasErrors = upgradeExposed && Object.values(upgradeErrors).some(Boolean);
  const hasErrors = Object.keys(errors).length > 0 || routingHasErrors || contextRatioInvalid || contextKeepInvalid || upgradeHasErrors;

  if (!draft) {
    return (
      <div className="panel-scroll">
        <div className="panel-inner">
          <h1 className="panel-title">{t("settings")}</h1>
          <div className="empty-state">{t("connecting")}</div>
        </div>
      </div>
    );
  }

  const markTouched = () => {
    setTouched(true);
    if (saveError) setSaveError("");
  };

  const updateAppearance = (patch: Partial<AppearanceSettings>) => {
    const current = normalizeAppearance(draft);
    const next: Settings = { ...draft, ...current, ...patch };
    setDraft(next);
    markTouched();
    applyAppearance(next);
  };

  const updateLanguage = (language: Lang) => {
    setDraft({ ...draft, language });
    setLang(language);
    markTouched();
  };

  const toggleAuto = (level: string) => {
    const current = draft.auto_approve || [];
    setDraft({
      ...draft,
      auto_approve: current.includes(level) ? current.filter((item) => item !== level) : [...current, level],
    });
    markTouched();
  };

  const updateRoutingEnabled = () => {
    const next = !normalizeRoutingEnabled(draft.routing_enabled);
    setDraft({ ...draft, routing_enabled: next });
    markTouched();
  };

  const updateRoutingText = (task: RouteTaskClass, value: string) => {
    setRoutingText((prev) => ({ ...prev, [task]: value }));
    const parsed = parseRoutingChainInput(value);
    setDraft((prev) => (prev ? {
      ...prev,
      routing_chains: { ...normalizeRoutingChains(prev.routing_chains), [task]: parsed.models },
    } : prev));
    markTouched();
  };

  const updateContext = (patch: Partial<{ context_compression: boolean; context_compression_ratio: number; context_keep_recent: number }>) => {
    setDraft((prev) => (prev ? { ...prev, ...patch } : prev));
    markTouched();
  };

  const updateUpgrade = (patch: Record<string, unknown>) => {
    setDraft((prev) => (prev ? { ...prev, ...patch } : prev));
    markTouched();
  };

  const addFallbackRef = () => {
    const raw = fallbackInput.trim();
    if (!raw) {
      setFallbackError(t("providerModelFallbackInvalid"));
      return;
    }
    const ref = parseModelRef(raw);
    if (!ref) {
      setFallbackError(t("providerModelFallbackInvalid"));
      return;
    }
    if (fallbackRefs.includes(ref)) {
      setFallbackError(t("providerModelFallbackDuplicate"));
      return;
    }
    if (fallbackRefs.length >= MAX_MODEL_FALLBACK) {
      setFallbackError(t("providerModelFallbackLimit"));
      return;
    }
    setDraft({ ...draft, model_fallback: [...fallbackRefs, ref] });
    setFallbackInput("");
    setFallbackError("");
    markTouched();
  };

  const removeFallbackRef = (index: number) => {
    setDraft({ ...draft, model_fallback: fallbackRefs.filter((_, idx) => idx !== index) });
    setFallbackError("");
    markTouched();
  };

  const moveFallbackRef = (index: number, direction: -1 | 1) => {
    const target = index + direction;
    if (target < 0 || target >= fallbackRefs.length) return;
    const next = [...fallbackRefs];
    [next[index], next[target]] = [next[target], next[index]];
    setDraft({ ...draft, model_fallback: next });
    setFallbackError("");
    markTouched();
  };

  const runPreview = async () => {
    const text = previewText.trim();
    if (!text || previewBusy) return;
    const requestId = ++previewRequestRef.current;
    setPreviewBusy(true);
    setPreviewError("");
    setPreviewResult(null);
    try {
      if (typeof api.routePreview !== "function") throw new Error(t("errorOccurred"));
      const res = await api.routePreview(text);
      if (requestId !== previewRequestRef.current) return;
      setPreviewResult(res);
    } catch (error) {
      if (requestId !== previewRequestRef.current) return;
      setPreviewError((error as Error).message || t("errorOccurred"));
    } finally {
      if (requestId === previewRequestRef.current) setPreviewBusy(false);
    }
  };

  const revert = () => {
    if (!settings || busy) return;
    setDraft(settings);
    setRoutingText(routingChainsToText(settings.routing_chains));
    setTouched(false);
    setSaveError("");
    setPreviewResult(null);
    setPreviewError("");
    setFallbackInput("");
    setFallbackError("");
    applyAppearance(settings);
    if (settings.language === "ar" || settings.language === "en") setLang(settings.language);
  };

  const save = async () => {
    if (busy || hasErrors) return;
    setBusy(true);
    setSaveError("");
    const previousSaved = settings;
    const normalized = normalizeAppearance(draft);
    const sentRoutingEnabled = normalizeRoutingEnabled(draft.routing_enabled);
    const sentRoutingChains = parseAllRoutingChains(routingText);
    try {
      const res = await api.updateSettings({
        language: draft.language,
        theme: normalized.theme,
        accent: normalized.accent,
        font_scale: normalized.font_scale,
        sidebar_density: normalized.sidebar_density,
        reduce_motion: normalized.reduce_motion,
        routing_enabled: sentRoutingEnabled,
        routing_chains: sentRoutingChains,
        auto_approve: draft.auto_approve,
        max_steps: Number(draft.max_steps),
        max_seconds: Number(draft.max_seconds),
        max_tool_calls: Number(draft.max_tool_calls),
        max_tokens: Number(draft.max_tokens),
        temperature: Number(draft.temperature),
        max_output_tokens: Number(draft.max_output_tokens),
        max_context_tokens: Number(draft.max_context_tokens),
        context_compression: Boolean(draft.context_compression ?? contextSettings.context_compression),
        context_compression_ratio: Number(draft.context_compression_ratio ?? contextSettings.context_compression_ratio),
        context_keep_recent: Number(draft.context_keep_recent ?? contextSettings.context_keep_recent),
        model_fallback: fallbackRefs,
        ...(upgradeExposed ? {
          memory_embedding_model: String(draft.memory_embedding_model ?? upgrade.memory_embedding_model).trim(),
          memory_hybrid_search: Boolean(draft.memory_hybrid_search ?? upgrade.memory_hybrid_search),
          memory_vector_weight: Number(upgradeRaw("memory_vector_weight")),
          memory_conflict_threshold: Number(upgradeRaw("memory_conflict_threshold")),
          memory_embedding_base_url: String(draft.memory_embedding_base_url ?? upgrade.memory_embedding_base_url).trim(),
          memory_reflect_enabled: Boolean(draft.memory_reflect_enabled ?? upgrade.memory_reflect_enabled),
          memory_reflect_days: Number(upgradeRaw("memory_reflect_days")),
          memory_reflect_limit: Number(upgradeRaw("memory_reflect_limit")),
          memory_graph_enabled: Boolean(draft.memory_graph_enabled ?? upgrade.memory_graph_enabled),
          memory_blocks_enabled: Boolean(draft.memory_blocks_enabled ?? upgrade.memory_blocks_enabled),
          instincts_enabled: Boolean(draft.instincts_enabled ?? upgrade.instincts_enabled),
          instincts_max_tokens: Number(upgradeRaw("instincts_max_tokens")),
        } : {}),
      });
      const merged: Settings = { ...draft, ...(res?.settings || {}) };
      const mergedAppearance = normalizeAppearance(merged);
      merged.theme = mergedAppearance.theme;
      merged.accent = mergedAppearance.accent;
      merged.font_scale = mergedAppearance.font_scale;
      merged.sidebar_density = mergedAppearance.sidebar_density;
      merged.reduce_motion = mergedAppearance.reduce_motion;
      merged.routing_enabled = normalizeRoutingEnabled(merged.routing_enabled ?? sentRoutingEnabled);
      merged.routing_chains = normalizeRoutingChains(merged.routing_chains ?? sentRoutingChains);
      const mergedContext = normalizeContextSettings(merged as Record<string, unknown>);
      merged.context_compression = mergedContext.context_compression;
      merged.context_compression_ratio = mergedContext.context_compression_ratio;
      merged.context_keep_recent = mergedContext.context_keep_recent;
      merged.model_fallback = Array.isArray(merged.model_fallback) ? normalizeModelFallback(merged.model_fallback) : fallbackRefs;
      if (upgradeExposed) Object.assign(merged, normalizeMemoryUpgrade(merged));
      if (merged.language !== "ar" && merged.language !== "en") merged.language = draft.language;
      setDraft(merged);
      setFallbackInput("");
      setFallbackError("");
      setRoutingText(routingChainsToText(merged.routing_chains));
      setTouched(false);
      setPreviewResult(null);
      setPreviewError("");
      onSaved(merged);
      applyAppearance(merged);
      setLang(merged.language);
      notify(t("saved"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setSaveError(message);
      if (previousSaved) {
        setDraft(previousSaved);
        setRoutingText(routingChainsToText(previousSaved.routing_chains));
        setTouched(false);
        applyAppearance(previousSaved);
        if (previousSaved.language === "ar" || previousSaved.language === "en") setLang(previousSaved.language);
      }
      notify(message, true);
    } finally {
      setBusy(false);
    }
  };

  const onTabsKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    const ids = visibleGroups.map((group) => group.id);
    const index = ids.indexOf(activeGroup);
    if (index < 0 || ids.length === 0) return;
    event.preventDefault();
    const rtl = typeof document !== "undefined" && document.documentElement.dir === "rtl";
    let next = index;
    if (event.key === "Home") next = 0;
    else if (event.key === "End") next = ids.length - 1;
    else if (event.key === "ArrowDown") next = (index + 1) % ids.length;
    else if (event.key === "ArrowUp") next = (index - 1 + ids.length) % ids.length;
    else if (event.key === "ArrowRight") next = rtl ? (index - 1 + ids.length) % ids.length : (index + 1) % ids.length;
    else if (event.key === "ArrowLeft") next = rtl ? (index + 1) % ids.length : (index - 1 + ids.length) % ids.length;
    const nextId = ids[next];
    setActiveGroup(nextId);
    window.document.getElementById(`settings-tab-${nextId}`)?.focus();
  };

  const num = (key: NumKey, labelKey: Parameters<typeof t>[0], step = 1) => {
    const rule = NUM_RULES[key];
    const invalid = Boolean(errors[key]);
    const id = `st-${key}`;
    return (
      <div className="field" key={key}>
        <label className="label" htmlFor={id}>{t(labelKey)}</label>
        <input
          id={id}
          className="input mono"
          type="number"
          step={step}
          min={rule.min}
          max={rule.max}
          value={String(draft[key] ?? "")}
          aria-invalid={invalid}
          aria-describedby={invalid ? `${id}-err` : undefined}
          onChange={(event) => { setDraft({ ...draft, [key]: Number(event.target.value) }); markTouched(); }}
        />
        {invalid && <div id={`${id}-err`} className="field-error" role="alert">{errors[key]}</div>}
      </div>
    );
  };

  const autoWrite = (draft.auto_approve || []).includes("write");
  const autoExecute = (draft.auto_approve || []).includes("execute");
  const routingEnabled = normalizeRoutingEnabled(draft.routing_enabled);

  const themeLabels: Record<string, string> = {
    dark: t("dark"), light: t("light"), system: t("themeSystem"),
  };
  const themeIcons: Record<string, LucideIcon> = { dark: Moon, light: Sun, system: Monitor };
  const accentLabels: Record<string, string> = {
    cyan: t("accentCyan"), azure: t("accentAzure"), emerald: t("accentEmerald"), amber: t("accentAmber"),
  };
  const fontLabels: Record<string, string> = {
    small: t("fontSmall"), medium: t("fontMedium"), large: t("fontLarge"),
  };
  const densityLabels: Record<string, string> = {
    comfortable: t("densityComfortable"), compact: t("densityCompact"),
  };
  const densityIcons: Record<string, LucideIcon> = { comfortable: AlignJustify, compact: List };

  const shortcuts: { id: string; icon: LucideIcon; title: string; desc: string; keys: string[] }[] = [
    { id: "new-chat", icon: MessageSquarePlus, title: t("shortcutNewChatTitle"), desc: t("shortcutNewChatDesc"), keys: ["Ctrl/Cmd", "N"] },
    { id: "command-palette", icon: Search, title: t("shortcutCommandPaletteTitle"), desc: t("shortcutCommandPaletteDesc"), keys: ["Ctrl/Cmd", "K"] },
    { id: "settings", icon: SettingsIcon, title: t("shortcutSettingsTitle"), desc: t("shortcutSettingsDesc"), keys: ["Ctrl/Cmd", ","] },
    { id: "sidebar", icon: PanelLeftClose, title: t("shortcutSidebarTitle"), desc: t("shortcutSidebarDesc"), keys: ["Ctrl/Cmd", "B"] },
    { id: "stop-close", icon: X, title: t("shortcutStopCloseTitle"), desc: t("shortcutStopCloseDesc"), keys: ["Esc"] },
  ];

  const tabId = (id: SettingsGroup) => `settings-tab-${id}`;
  const panelId = (id: SettingsGroup) => `settings-panel-${id}`;

  const sectionHead = (icon: LucideIcon, title: string, sub: string, id?: string) => (
    <div className="settings-section-head">
      <IconTile icon={icon} size={18} />
      <div className="settings-section-head-text">
        <h2 id={id}>{title}</h2>
        <p className="settings-section-sub">{sub}</p>
      </div>
    </div>
  );

  return (
    <div className="panel-scroll">
      <div className="panel-inner settings-inner">
        <div className="settings-layout">
          <aside className="settings-nav">
            <div className="panel-head settings-nav-head">
              <div className="panel-titles">
                <h1 className="panel-title settings-title">{t("settings")}</h1>
                <p className="panel-sub settings-sub">{t("settingsSub")}</p>
              </div>
            </div>
            <div className="settings-nav-search">
              <Search size={16} aria-hidden="true" className="settings-search-icon" />
              <input
                className="input"
                type="search"
                value={search}
                dir="auto"
                autoComplete="off"
                aria-label={t("settingsSearchPlaceholder")}
                placeholder={t("settingsSearchPlaceholder")}
                onChange={(event) => setSearch(event.target.value)}
              />
            </div>
            <div
              className="settings-tabs"
              role="tablist"
              aria-label={t("settingsNavLabel")}
              onKeyDown={onTabsKeyDown}
            >
              {visibleGroups.map((group) => {
                const selected = activeGroup === group.id;
                return (
                  <button
                    key={group.id}
                    id={tabId(group.id)}
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    aria-controls={panelId(group.id)}
                    tabIndex={selected ? 0 : -1}
                    className="settings-tab"
                    onClick={() => setActiveGroup(group.id)}
                  >
                    <IconTile icon={group.icon} size={16} />
                    <span className="settings-tab-label">{group.label}</span>
                  </button>
                );
              })}
            </div>
          </aside>

          <div className="settings-content" data-group={activeGroup}>
            {search.trim() && visibleGroups.length === 0 ? (
              <div className="card settings-card">
                <div className="empty-state" role="status">
                  <Search size={24} aria-hidden="true" />
                  <strong>{t("settingsSearchEmpty")}</strong>
                </div>
              </div>
            ) : (
              <div
                className="settings-panel"
                id={panelId(activeGroup)}
                role="tabpanel"
                aria-labelledby={tabId(activeGroup)}
                tabIndex={-1}
              >
                {activeGroup === "general" && (
                  <>
                    <section className="card settings-card" aria-labelledby={`${uid}-language-title`}>
                      {sectionHead(Languages, t("language"), t("settingsLanguageHint"), `${uid}-language-title`)}
                      <div className="field" style={{ maxWidth: 320 }}>
                        <label className="label" htmlFor="st-lang">{t("language")}</label>
                        <select
                          id="st-lang"
                          className="select"
                          value={draft.language}
                          onChange={(event) => updateLanguage(event.target.value as Lang)}
                        >
                          <option value="ar">العربية (ar)</option>
                          <option value="en">English (en)</option>
                        </select>
                      </div>
                    </section>

                    <section className="card settings-card" aria-labelledby="set-health">
                      {sectionHead(Activity, t("systemHealth"), t("settingsGeneralSub"), "set-health")}
                      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))", gap: "0.6rem" }}>
                        <div className="stat-tile"><div className="label-t">{t("cpu")}</div><div className="value">{system?.cpu_count ?? "—"}</div></div>
                        <div className="stat-tile"><div className="label-t">{t("memoryUsage")}</div><div className="value">{system?.ram ? `${system.ram.percent}%` : "—"}</div></div>
                        <div className="stat-tile"><div className="label-t">{t("disk")}</div><div className="value">{system?.disk ? <span dir="ltr" style={{ display: "inline-block" }}>{system.disk.free_gb} GB</span> : "—"}</div></div>
                        <div className="stat-tile"><div className="label-t">{t("toolsRegistered")}</div><div className="value">{system?.tools ?? "—"}</div></div>
                        <div className="stat-tile"><div className="label-t">{t("skillsRegistered")}</div><div className="value">{system?.skills ?? "—"}</div></div>
                        <div className="stat-tile"><div className="label-t">{t("sessionsCount")}</div><div className="value">{system?.memory_stats?.sessions ?? "—"}</div></div>
                        <div className="stat-tile"><div className="label-t">{t("memoriesCount")}</div><div className="value">{system?.memory_stats?.memories ?? "—"}</div></div>
                        <div className="stat-tile"><div className="label-t">{t("os")}</div><div className="value" style={{ fontSize: "0.9rem" }}>{system ? `${system.os} ${system.os_release}` : "—"}</div></div>
                      </div>
                    </section>
                  </>
                )}

                {activeGroup === "appearance" && (
                  <section className="card settings-card" aria-labelledby={`${uid}-appearance-title`}>
                    {sectionHead(Palette, t("settingsGroupAppearance"), t("settingsAppearanceSub"), `${uid}-appearance-title`)}

                    <div className="settings-block">
                      <p className="settings-field-label">{t("appearanceTheme")}</p>
                      <p className="settings-field-hint">{t("appearanceThemeHint")}</p>
                      <div className="theme-mode" role="radiogroup" aria-label={t("appearanceTheme")}>
                        <div className="theme-mode-pills">
                          {THEME_PREFERENCES.map((value) => {
                            const checked = appearance.theme === value;
                            const Icon = themeIcons[value];
                            return (
                              <label
                                key={value}
                                className="theme-pill"
                                data-checked={checked ? "true" : "false"}
                                data-theme-option={value}
                              >
                                <input
                                  type="radio"
                                  name="settings-theme"
                                  value={value}
                                  checked={checked}
                                  aria-label={themeLabels[value]}
                                  onChange={() => updateAppearance({ theme: value })}
                                />
                                <Icon size={15} aria-hidden="true" />
                                <span>{themeLabels[value]}</span>
                              </label>
                            );
                          })}
                        </div>
                        <div className="theme-preview-deck" aria-hidden="true">
                          {THEME_PREFERENCES.map((value) => (
                            <div
                              key={value}
                              className={`theme-preview-tile ${appearance.theme === value ? "selected" : ""}`.trim()}
                              data-preview={value}
                            >
                              <div className="theme-preview" data-preview={value}>
                                <div className="theme-preview-bar" />
                                <div className="theme-preview-body">
                                  <span className="theme-preview-dot" />
                                  <span className="theme-preview-lines">
                                    <span className="theme-preview-line" style={{ width: "76%" }} />
                                    <span className="theme-preview-line" style={{ width: "54%" }} />
                                  </span>
                                </div>
                              </div>
                              <span className="theme-preview-caption">{themeLabels[value]}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    </div>

                    <div className="settings-block">
                      <p className="settings-field-label" id={`${uid}-accent-label`}>{t("appearanceAccent")}</p>
                      <p className="settings-field-hint" id={`${uid}-accent-hint`}>{t("appearanceAccentHint")}</p>
                      <div className="choice-grid choice-grid-accent" role="radiogroup" aria-labelledby={`${uid}-accent-label`} aria-describedby={`${uid}-accent-hint`}>
                        {ACCENT_NAMES.map((value) => {
                          const checked = appearance.accent === value;
                          return (
                            <label
                              key={value}
                              className="choice-card accent-card"
                              data-checked={checked ? "true" : "false"}
                              data-accent-option={value}
                            >
                              <input
                                type="radio"
                                name="settings-accent"
                                value={value}
                                checked={checked}
                                aria-label={accentLabels[value]}
                                onChange={() => updateAppearance({ accent: value })}
                              />
                              <span className="accent-swatch" aria-hidden="true"><span className="accent-swatch-dot" /></span>
                              <span className="choice-card-body">
                                <span className="choice-card-title">{accentLabels[value]}</span>
                              </span>
                              <span className="choice-check" aria-hidden="true">
                                {checked && <Check size={12} strokeWidth={2.6} />}
                              </span>
                            </label>
                          );
                        })}
                      </div>
                    </div>

                    <div className="settings-block">
                      <p className="settings-field-label" id={`${uid}-font-label`}>{t("appearanceFontScale")}</p>
                      <p className="settings-field-hint" id={`${uid}-font-hint`}>{t("appearanceFontScaleHint")}</p>
                      <div className="choice-grid choice-grid-3" role="radiogroup" aria-labelledby={`${uid}-font-label`} aria-describedby={`${uid}-font-hint`}>
                        {FONT_SCALES.map((value) => {
                          const checked = appearance.font_scale === value;
                          return (
                            <label key={value} className="choice-card" data-checked={checked ? "true" : "false"} data-font-option={value}>
                              <input
                                type="radio"
                                name="settings-font-scale"
                                value={value}
                                checked={checked}
                                aria-label={fontLabels[value]}
                                onChange={() => updateAppearance({ font_scale: value })}
                              />
                              <span className={`font-sample font-sample-${value}`} aria-hidden="true">Aa</span>
                              <span className="choice-card-body">
                                <span className="choice-card-title">{fontLabels[value]}</span>
                              </span>
                              <span className="choice-check" aria-hidden="true">
                                {checked && <Check size={12} strokeWidth={2.6} />}
                              </span>
                            </label>
                          );
                        })}
                      </div>
                    </div>

                    <div className="settings-block">
                      <p className="settings-field-label" id={`${uid}-density-label`}>{t("appearanceDensity")}</p>
                      <p className="settings-field-hint" id={`${uid}-density-hint`}>{t("appearanceDensityHint")}</p>
                      <div className="choice-grid choice-grid-2" role="radiogroup" aria-labelledby={`${uid}-density-label`} aria-describedby={`${uid}-density-hint`}>
                        {SIDEBAR_DENSITIES.map((value) => {
                          const checked = appearance.sidebar_density === value;
                          const Icon = densityIcons[value];
                          return (
                            <label key={value} className="choice-card" data-checked={checked ? "true" : "false"} data-density-option={value}>
                              <input
                                type="radio"
                                name="settings-sidebar-density"
                                value={value}
                                checked={checked}
                                aria-label={densityLabels[value]}
                                onChange={() => updateAppearance({ sidebar_density: value })}
                              />
                              <Icon size={16} aria-hidden="true" className="choice-card-icon" />
                              <span className="choice-card-body">
                                <span className="choice-card-title">{densityLabels[value]}</span>
                              </span>
                              <span className="choice-check" aria-hidden="true">
                                {checked && <Check size={12} strokeWidth={2.6} />}
                              </span>
                            </label>
                          );
                        })}
                      </div>
                    </div>

                    <div className="settings-block">
                      <div className="setting-toggle-row">
                        <div className="setting-toggle-text">
                          <div id={`${uid}-motion-label`} className="setting-toggle-label">{t("appearanceReduceMotion")}</div>
                          <div id={`${uid}-motion-hint`} className="setting-toggle-hint">{t("appearanceReduceMotionHint")}</div>
                        </div>
                        <span className={`badge ${appearance.reduce_motion ? "badge-accent" : ""}`}>
                          {appearance.reduce_motion ? t("stateOn") : t("stateOff")}
                        </span>
                        <button
                          type="button"
                          role="switch"
                          aria-checked={appearance.reduce_motion}
                          aria-labelledby={`${uid}-motion-label`}
                          aria-describedby={`${uid}-motion-hint`}
                          className={`switch ${appearance.reduce_motion ? "on" : ""}`}
                          onClick={() => updateAppearance({ reduce_motion: !appearance.reduce_motion })}
                        />
                      </div>
                    </div>

                    <p className="settings-field-hint" role="note" style={{ marginTop: "0.75rem", display: "flex", alignItems: "flex-start", gap: "0.4rem" }}>
                      <Info size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                      <span>{t("appearanceInstantHint")}</span>
                    </p>
                  </section>
                )}

                {activeGroup === "routing" && (
                  <>
                    <section className="card settings-card" aria-labelledby={`${uid}-routing-title`}>
                      {sectionHead(GitBranch, t("settingsGroupRouting"), t("settingsRoutingSub"), `${uid}-routing-title`)}
                      <div className="setting-toggle-row" style={{ marginBottom: "0.9rem" }}>
                        <div className="setting-toggle-text">
                          <div id={`${uid}-routing-enabled-label`} className="setting-toggle-label">{t("routingEnabledLabel")}</div>
                          <div id={`${uid}-routing-enabled-hint`} className="setting-toggle-hint">{t("routingEnabledHint")}</div>
                        </div>
                        <span className={`badge ${routingEnabled ? "badge-accent" : ""}`}>
                          {routingEnabled ? t("stateOn") : t("stateOff")}
                        </span>
                        <button
                          type="button"
                          role="switch"
                          aria-checked={routingEnabled}
                          aria-labelledby={`${uid}-routing-enabled-label`}
                          aria-describedby={`${uid}-routing-enabled-hint`}
                          className={`switch ${routingEnabled ? "on" : ""}`}
                          onClick={updateRoutingEnabled}
                        />
                      </div>

                      <div className="settings-block" style={{ borderTop: "1px solid var(--border-subtle)", paddingTop: "0.9rem", marginTop: 0 }}>
                        <p className="settings-field-label">{t("routingChainsTitle")}</p>
                        <p className="settings-field-hint">{t("routingChainsHint")}</p>

                        {modelsLoading && (
                          <div className="routing-models-note" role="status" aria-live="polite">
                            <Spinner /> {t("routingModelsLoading")}
                          </div>
                        )}
                        {modelsError && !modelsLoading && (
                          <div className="inline-alert warn" role="status" style={{ alignItems: "center" }}>
                            <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0 }} />
                            <div className="grow">
                              <strong>{t("routingModelsError")}</strong>
                              <span dir="auto" style={{ overflowWrap: "anywhere" }}>{modelsError}</span>
                            </div>
                            <button type="button" className="btn btn-sm" onClick={() => { void loadRoutingModels(); }}>
                              <RotateCcw size={16} aria-hidden="true" /> {t("retry")}
                            </button>
                          </div>
                        )}
                        {!modelsLoading && !modelsError && modelSuggestions.length > 0 && (
                          <p className="settings-field-hint" style={{ display: "flex", alignItems: "center", gap: "0.35rem", flexWrap: "wrap" }}>
                            <Info size={16} aria-hidden="true" />
                            <span>{t("routingModelsAvailable")}</span>
                            <span className="badge">{modelSuggestions.length}</span>
                          </p>
                        )}
                        {!modelsLoading && !modelsError && modelsLoaded && modelSuggestions.length === 0 && (
                          <p className="settings-field-hint">{t("routingModelsNone")}</p>
                        )}
                        {modelSuggestions.length > 0 && (
                          <datalist id={`${uid}-model-options`}>
                            {modelSuggestions.map((suggestion) => (
                              <option key={suggestion.value} value={suggestion.value}>{suggestion.label}</option>
                            ))}
                          </datalist>
                        )}

                        <div className="routing-chains-grid">
                          {ROUTING_TASKS.map((task) => {
                            const id = `${uid}-routing-${task}`;
                            const errId = `${id}-err`;
                            const hintId = `${id}-hint`;
                            const parsed = routingParsed[task];
                            const invalid = parsed.invalid.length > 0;
                            const invalidField = invalid || parsed.tooMany;
                            return (
                              <div className="field" key={task}>
                                <label className="label" htmlFor={id}>
                                  {routeClassLabel(task, t)} <span className="badge mono">{task}</span>
                                </label>
                                <input
                                  id={id}
                                  className="input mono"
                                  dir="ltr"
                                  type="text"
                                  value={routingText[task]}
                                  placeholder={t("routingChainPlaceholder")}
                                  list={modelSuggestions.length > 0 ? `${uid}-model-options` : undefined}
                                  aria-invalid={invalidField}
                                  aria-describedby={`${hintId}${invalid ? ` ${errId}` : ""}${parsed.tooMany ? ` ${id}-max` : ""}`}
                                  autoComplete="off"
                                  spellCheck={false}
                                  onChange={(event) => updateRoutingText(task, event.target.value)}
                                />
                                <div id={hintId} className="field-hint">{t(routeClassDescriptionKey(task))}</div>
                                {invalid && (
                                  <div id={errId} className="field-error" role="alert">
                                    {t("routingChainInvalid")}: <bdi className="mono" dir="ltr">{parsed.invalid.join(", ")}</bdi>
                                  </div>
                                )}
                                {parsed.tooMany && (
                                  <div id={`${id}-max`} className="field-error" role="alert">{t("routingChainTooMany")}</div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    </section>

                    <section className="card settings-card" aria-labelledby={`${uid}-preview-title`}>
                      {sectionHead(Eye, t("routingPreviewTitle"), t("routingPreviewHint"), `${uid}-preview-title`)}
                      <form className="routing-preview-form" onSubmit={(event) => { event.preventDefault(); void runPreview(); }}>
                        <div className="field">
                          <label className="label" htmlFor={`${uid}-preview-text`}>{t("routingPreviewInputLabel")}</label>
                          <textarea
                            id={`${uid}-preview-text`}
                            className="textarea"
                            style={{ minHeight: 74 }}
                            dir="auto"
                            value={previewText}
                            placeholder={t("routingPreviewPlaceholder")}
                            aria-describedby={`${uid}-preview-note`}
                            onChange={(event) => {
                              setPreviewText(event.target.value);
                              setPreviewResult(null);
                              if (previewError) setPreviewError("");
                            }}
                          />
                          <div id={`${uid}-preview-note`} className="field-hint">{t("routingPreviewSavedNote")}</div>
                        </div>
                        <button type="submit" className="btn btn-primary" disabled={previewBusy || !previewText.trim()}>
                          {previewBusy ? <Spinner /> : <Eye size={16} aria-hidden="true" />}
                          {previewBusy ? t("routingPreviewRunning") : t("routingPreviewRun")}
                        </button>
                      </form>

                      {previewBusy && (
                        <div className="routing-preview-loading" role="status" aria-live="polite">
                          <Spinner /> {t("routingPreviewRunning")}
                        </div>
                      )}

                      {previewError && (
                        <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
                          <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                          <div className="grow">
                            <strong>{t("routingPreviewFailedTitle")}</strong>
                            <span dir="auto" style={{ overflowWrap: "anywhere" }}>{previewError}</span>
                          </div>
                          <button type="button" className="btn btn-sm" onClick={() => { void runPreview(); }} disabled={previewBusy || !previewText.trim()}>
                            <RotateCcw size={16} aria-hidden="true" /> {t("retry")}
                          </button>
                        </div>
                      )}

                      {previewResult && (
                        <div className="routing-preview-result" role="status" aria-live="polite">
                          {!previewResult.enabled && (
                            <div className="inline-alert warn" role="note" style={{ alignItems: "flex-start" }}>
                              <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                              <div className="grow"><span>{t("routingPreviewDisabled")}</span></div>
                            </div>
                          )}
                          <dl className="routing-preview-facts">
                            <div className="routing-preview-fact">
                              <dt>{t("routingPreviewClass")}</dt>
                              <dd>
                                <span className="badge badge-accent">{routeClassLabel(previewResult.task_class, t)}</span>
                                {previewResult.task_class && <bdi className="mono" dir="ltr">{previewResult.task_class}</bdi>}
                              </dd>
                            </div>
                            <div className="routing-preview-fact">
                              <dt>{t("routingPreviewModel")}</dt>
                              <dd>
                                {previewResult.model
                                  ? <bdi className="mono" dir="ltr">{previewResult.model}</bdi>
                                  : <span>{t("routingPreviewNoModel")}</span>}
                              </dd>
                            </div>
                            {previewResult.provider && (
                              <div className="routing-preview-fact">
                                <dt>{t("routingPreviewProvider")}</dt>
                                <dd><bdi className="mono" dir="ltr">{previewResult.provider}</bdi></dd>
                              </div>
                            )}
                            <div className="routing-preview-fact">
                              <dt>{t("routingPreviewReason")}</dt>
                              <dd dir="auto">{previewResult.reason || "—"}</dd>
                            </div>
                            {Array.isArray(previewResult.chain) && previewResult.chain.length > 0 && (
                              <div className="routing-preview-fact">
                                <dt>{t("routingPreviewChain")}</dt>
                                <dd>
                                  {previewResult.chain.map((item) => (
                                    <span key={item} className="badge mono" dir="ltr">{item}</span>
                                  ))}
                                </dd>
                              </div>
                            )}
                          </dl>
                        </div>
                      )}
                    </section>
                  </>
                )}

                {activeGroup === "providers" && (
                  <>
                    <section className="card settings-card" aria-labelledby={`${uid}-providers-keys-title`}>
                      {sectionHead(KeyRound, t("providersKeysTitle"), t("providersKeysHint"), `${uid}-providers-keys-title`)}
                      <ProviderKeysSection providers={providers} notify={notify} />
                    </section>

                    <section className="card settings-card" aria-labelledby={`${uid}-fallback-title`}>
                      {sectionHead(GitBranch, t("providerModelFallbackTitle"), t("providerModelFallbackHint"), `${uid}-fallback-title`)}
                      <form className="provider-fallback-add" onSubmit={(event) => { event.preventDefault(); addFallbackRef(); }}>
                        <div className="field">
                          <label className="label" htmlFor={`${uid}-fallback-input`}>{t("providerModelFallbackPlaceholder")}</label>
                          <input
                            id={`${uid}-fallback-input`}
                            className="input mono"
                            dir="ltr"
                            type="text"
                            autoComplete="off"
                            spellCheck={false}
                            placeholder={t("providerModelFallbackPlaceholder")}
                            list={modelSuggestions.length > 0 ? `${uid}-model-options` : undefined}
                            value={fallbackInput}
                            aria-invalid={Boolean(fallbackError)}
                            aria-describedby={fallbackError ? `${uid}-fallback-error` : `${uid}-fallback-hint`}
                            onChange={(event) => {
                              setFallbackInput(event.target.value);
                              if (fallbackError) setFallbackError("");
                            }}
                          />
                          {fallbackError ? (
                            <div id={`${uid}-fallback-error`} className="field-error" role="alert">{fallbackError}</div>
                          ) : (
                            <div id={`${uid}-fallback-hint`} className="field-hint">
                              {t("providerModelFallbackHint")} ({fallbackRefs.length}/{MAX_MODEL_FALLBACK})
                            </div>
                          )}
                        </div>
                        <button type="submit" className="btn" disabled={busy}>
                          <Plus size={15} aria-hidden="true" /> {t("providerModelFallbackAdd")}
                        </button>
                      </form>

                      <div className="provider-fallback-list-head">
                        <h3 className="settings-field-label">{t("providerModelFallbackTitle")}</h3>
                        <span className="badge mono" dir="ltr">{fallbackRefs.length}/{MAX_MODEL_FALLBACK}</span>
                      </div>
                      {fallbackRefs.length === 0 ? (
                        <p className="import-empty-note">{t("providerModelFallbackEmpty")}</p>
                      ) : (
                        <ol className="provider-fallback-list">
                          {fallbackRefs.map((ref, index) => (
                            <li key={ref} className="provider-fallback-item">
                              <span className="provider-fallback-index mono" aria-hidden="true">{index + 1}</span>
                              <bdi className="mono provider-fallback-ref" dir="ltr">{ref}</bdi>
                              <div className="provider-fallback-actions">
                                <button
                                  type="button"
                                  className="btn btn-sm btn-icon"
                                  onClick={() => moveFallbackRef(index, -1)}
                                  disabled={index === 0 || busy}
                                  aria-label={`${t("providerModelFallbackMoveUp")}: ${ref}`}
                                  title={t("providerModelFallbackMoveUp")}
                                >
                                  <ArrowUp size={14} aria-hidden="true" />
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-sm btn-icon"
                                  onClick={() => moveFallbackRef(index, 1)}
                                  disabled={index === fallbackRefs.length - 1 || busy}
                                  aria-label={`${t("providerModelFallbackMoveDown")}: ${ref}`}
                                  title={t("providerModelFallbackMoveDown")}
                                >
                                  <ArrowDown size={14} aria-hidden="true" />
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-sm btn-danger btn-icon"
                                  onClick={() => removeFallbackRef(index)}
                                  disabled={busy}
                                  aria-label={`${t("providerModelFallbackRemove")}: ${ref}`}
                                  title={t("providerModelFallbackRemove")}
                                >
                                  <Trash2 size={14} aria-hidden="true" />
                                </button>
                              </div>
                            </li>
                          ))}
                        </ol>
                      )}
                      <p className="settings-field-hint" role="note">{t("providerModelFallbackSavedHint")}</p>
                    </section>
                  </>
                )}

                {activeGroup === "agent" && (
                  <>
                    <section className="card settings-card" aria-labelledby={`${uid}-agent-title`}>
                      {sectionHead(SlidersHorizontal, t("agentBehaviour"), t("settingsAgentSub"), `${uid}-agent-title`)}
                      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(190px, 1fr))", gap: "0.8rem" }}>
                        {num("max_steps", "maxSteps", 1)}
                        {num("max_seconds", "maxSeconds", 5)}
                        {num("max_tool_calls", "maxToolCalls", 1)}
                        {num("max_tokens", "maxTokens", 1000)}
                        {num("max_output_tokens", "maxOutputTokens", 128)}
                        {num("max_context_tokens", "maxContextTokens", 1000)}
                        {num("temperature", "temperature", 0.1)}
                      </div>
                    </section>
                    <section className="card settings-card" aria-labelledby={`${uid}-compression-title`}>
                      {sectionHead(AlignJustify, t("compressionTitle"), t("compressionHint"), `${uid}-compression-title`)}
                      <div className="setting-toggle-row" style={{ marginBottom: "0.85rem" }}>
                        <div className="setting-toggle-text">
                          <div id={`${uid}-compression-label`} className="setting-toggle-label">{t("compressionEnabledLabel")}</div>
                          <div id={`${uid}-compression-hint`} className="setting-toggle-hint">{t("compressionHint")}</div>
                        </div>
                        <span className={`badge ${contextSettings.context_compression ? "badge-accent" : ""}`}>
                          {contextSettings.context_compression ? t("stateOn") : t("stateOff")}
                        </span>
                        <button
                          type="button"
                          role="switch"
                          aria-checked={contextSettings.context_compression}
                          aria-labelledby={`${uid}-compression-label`}
                          aria-describedby={`${uid}-compression-hint`}
                          className={`switch ${contextSettings.context_compression ? "on" : ""}`}
                          onClick={() => updateContext({ context_compression: !contextSettings.context_compression })}
                        />
                      </div>
                      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(190px, 1fr))", gap: "0.8rem" }}>
                        <div className="field">
                          <label className="label" htmlFor="st-context-ratio">{t("compressionRatioLabel")}</label>
                          <input
                            id="st-context-ratio"
                            className="input mono"
                            type="number"
                            step={0.05}
                            min={CONTEXT_RATIO_MIN}
                            max={CONTEXT_RATIO_MAX}
                            value={String(contextRatioValue)}
                            aria-invalid={contextRatioInvalid}
                            aria-describedby={contextRatioInvalid ? "st-context-ratio-err" : "st-context-ratio-hint"}
                            onChange={(event) => updateContext({ context_compression_ratio: Number(event.target.value) })}
                          />
                          {contextRatioInvalid ? (
                            <div id="st-context-ratio-err" className="field-error" role="alert">{t("compressionRatioInvalid")}</div>
                          ) : (
                            <div id="st-context-ratio-hint" className="field-hint">{t("compressionRatioHint")}</div>
                          )}
                        </div>
                        <div className="field">
                          <label className="label" htmlFor="st-context-keep">{t("compressionKeepRecentLabel")}</label>
                          <input
                            id="st-context-keep"
                            className="input mono"
                            type="number"
                            step={1}
                            min={CONTEXT_KEEP_MIN}
                            max={CONTEXT_KEEP_MAX}
                            value={String(contextKeepValue)}
                            aria-invalid={contextKeepInvalid}
                            aria-describedby={contextKeepInvalid ? "st-context-keep-err" : "st-context-keep-hint"}
                            onChange={(event) => updateContext({ context_keep_recent: Number(event.target.value) })}
                          />
                          {contextKeepInvalid ? (
                            <div id="st-context-keep-err" className="field-error" role="alert">{t("compressionKeepRecentInvalid")}</div>
                          ) : (
                            <div id="st-context-keep-hint" className="field-hint">{t("compressionKeepRecentHint")}</div>
                          )}
                        </div>
                      </div>
                    </section>
                    <section className="card settings-card" aria-labelledby={`${uid}-memory-upgrade-title`}>
                      {sectionHead(Brain, t("settingsMemoryUpgradeTitle"), t("settingsMemoryUpgradeSub"), `${uid}-memory-upgrade-title`)}
                      {!upgradeExposed ? (
                        <p className="inline-alert warn" role="note">
                          <Info size={15} aria-hidden="true" />
                          <span>{t("settingsWaveENotExposed")}</span>
                        </p>
                      ) : (
                        <>
                          <div className="settings-wave-grid">
                            <div className="field">
                              <label className="label" htmlFor="st-mem-embedding-model">{t("memoryEmbeddingModelLabel")}</label>
                              <input
                                id="st-mem-embedding-model"
                                className="input mono"
                                dir="ltr"
                                autoComplete="off"
                                value={String(draft.memory_embedding_model ?? upgrade.memory_embedding_model)}
                                aria-describedby="st-mem-embedding-model-hint"
                                onChange={(event) => updateUpgrade({ memory_embedding_model: event.target.value })}
                              />
                              <div id="st-mem-embedding-model-hint" className="field-hint">{t("memoryEmbeddingModelHint")}</div>
                            </div>
                            <div className="field">
                              <label className="label" htmlFor="st-mem-embedding-base">{t("memoryEmbeddingBaseUrlLabel")}</label>
                              <input
                                id="st-mem-embedding-base"
                                className="input mono"
                                dir="ltr"
                                autoComplete="off"
                                value={String(draft.memory_embedding_base_url ?? upgrade.memory_embedding_base_url)}
                                aria-describedby="st-mem-embedding-base-hint"
                                onChange={(event) => updateUpgrade({ memory_embedding_base_url: event.target.value })}
                              />
                              <div id="st-mem-embedding-base-hint" className="field-hint">{t("memoryEmbeddingBaseUrlHint")}</div>
                            </div>
                            <div className="field">
                              <label className="label" htmlFor="st-mem-vector-weight">{t("memoryVectorWeightLabel")}</label>
                              <input
                                id="st-mem-vector-weight"
                                className="input mono"
                                type="number"
                                min={0}
                                max={1}
                                step={0.05}
                                dir="ltr"
                                value={String(upgradeRaw("memory_vector_weight"))}
                                aria-invalid={upgradeErrors.memory_vector_weight}
                                onChange={(event) => updateUpgrade({ memory_vector_weight: Number(event.target.value) })}
                              />
                              {upgradeErrors.memory_vector_weight && <div className="field-error" role="alert">{t("memoryVectorWeightInvalid")}</div>}
                            </div>
                            <div className="field">
                              <label className="label" htmlFor="st-mem-conflict-threshold">{t("memoryConflictThresholdLabel")}</label>
                              <input
                                id="st-mem-conflict-threshold"
                                className="input mono"
                                type="number"
                                min={0.5}
                                max={0.99}
                                step={0.01}
                                dir="ltr"
                                value={String(upgradeRaw("memory_conflict_threshold"))}
                                aria-invalid={upgradeErrors.memory_conflict_threshold}
                                onChange={(event) => updateUpgrade({ memory_conflict_threshold: Number(event.target.value) })}
                              />
                              {upgradeErrors.memory_conflict_threshold && <div className="field-error" role="alert">{t("memoryConflictThresholdInvalid")}</div>}
                            </div>
                            <div className="field">
                              <label className="label" htmlFor="st-mem-reflect-days">{t("memoryReflectDaysLabel")}</label>
                              <input
                                id="st-mem-reflect-days"
                                className="input mono"
                                type="number"
                                min={1}
                                max={365}
                                step={1}
                                dir="ltr"
                                value={String(upgradeRaw("memory_reflect_days"))}
                                aria-invalid={upgradeErrors.memory_reflect_days}
                                onChange={(event) => updateUpgrade({ memory_reflect_days: Number(event.target.value) })}
                              />
                              {upgradeErrors.memory_reflect_days && <div className="field-error" role="alert">{t("memoryReflectDaysInvalid")}</div>}
                            </div>
                            <div className="field">
                              <label className="label" htmlFor="st-mem-reflect-limit">{t("memoryReflectLimitLabel")}</label>
                              <input
                                id="st-mem-reflect-limit"
                                className="input mono"
                                type="number"
                                min={1}
                                max={20}
                                step={1}
                                dir="ltr"
                                value={String(upgradeRaw("memory_reflect_limit"))}
                                aria-invalid={upgradeErrors.memory_reflect_limit}
                                onChange={(event) => updateUpgrade({ memory_reflect_limit: Number(event.target.value) })}
                              />
                              {upgradeErrors.memory_reflect_limit && <div className="field-error" role="alert">{t("memoryReflectLimitInvalid")}</div>}
                            </div>
                            <div className="field">
                              <label className="label" htmlFor="st-instincts-max-tokens">{t("instinctsMaxTokensLabel")}</label>
                              <input
                                id="st-instincts-max-tokens"
                                className="input mono"
                                type="number"
                                min={50}
                                max={4000}
                                step={1}
                                dir="ltr"
                                value={String(upgradeRaw("instincts_max_tokens"))}
                                aria-invalid={upgradeErrors.instincts_max_tokens}
                                onChange={(event) => updateUpgrade({ instincts_max_tokens: Number(event.target.value) })}
                              />
                              {upgradeErrors.instincts_max_tokens && <div className="field-error" role="alert">{t("instinctsMaxTokensInvalid")}</div>}
                            </div>
                          </div>
                          <div className="settings-wave-toggles">
                            {([
                              ["memory_hybrid_search", "memoryHybridSearchLabel", "memoryHybridSearchHint"],
                              ["memory_reflect_enabled", "memoryReflectEnabledLabel", "memoryReflectHint"],
                              ["memory_graph_enabled", "memoryGraphEnabledLabel", "memoryGraphHint"],
                              ["memory_blocks_enabled", "memoryBlocksEnabledLabel", "memoryBlocksHint"],
                              ["instincts_enabled", "instinctsEnabledLabel", "instinctsSub"],
                            ] as const).map(([key, labelKey, hintKey]) => {
                              const value = Boolean(draft[key] ?? upgrade[key]);
                              return (
                                <div key={key} className="setting-toggle-row">
                                  <div className="setting-toggle-text">
                                    <div id={`st-${key}-label`} className="setting-toggle-label">{t(labelKey)}</div>
                                    <div className="setting-toggle-hint">{t(hintKey)}</div>
                                  </div>
                                  <span className={`badge ${value ? "badge-accent" : ""}`}>{value ? t("stateOn") : t("stateOff")}</span>
                                  <button
                                    type="button"
                                    role="switch"
                                    aria-checked={value}
                                    aria-labelledby={`st-${key}-label`}
                                    className={`switch ${value ? "on" : ""}`}
                                    onClick={() => updateUpgrade({ [key]: !value })}
                                  />
                                </div>
                              );
                            })}
                          </div>
                        </>
                      )}
                    </section>
                  </>
                )}

                {activeGroup === "security" && (
                  <section className="card settings-card" aria-labelledby={`${uid}-security-title`}>
                    {sectionHead(Shield, t("security"), t("settingsSecuritySub"), `${uid}-security-title`)}
                    <div className="setting-toggle-row" style={{ marginBottom: "0.55rem" }}>
                      <div className="setting-toggle-text">
                        <div id="auto-write-label" className="setting-toggle-label">{t("autoApprove")}: {t("writeOps")}</div>
                        <div className="setting-toggle-hint">{t("agentMode")}</div>
                      </div>
                      <span className={`badge ${autoWrite ? "badge-accent" : ""}`}>{autoWrite ? t("stateOn") : t("stateOff")}</span>
                      <button
                        type="button"
                        role="switch"
                        aria-checked={autoWrite}
                        aria-labelledby="auto-write-label"
                        className={`switch ${autoWrite ? "on" : ""}`}
                        onClick={() => toggleAuto("write")}
                      />
                    </div>
                    <div className="setting-toggle-row">
                      <div className="setting-toggle-text">
                        <div id="auto-exec-label" className="setting-toggle-label">{t("autoApprove")}: {t("executeOps")}</div>
                        <div className="setting-toggle-hint">{t("dangerousNever")}</div>
                      </div>
                      <span className={`badge ${autoExecute ? "badge-accent" : ""}`}>{autoExecute ? t("stateOn") : t("stateOff")}</span>
                      <button
                        type="button"
                        role="switch"
                        aria-checked={autoExecute}
                        aria-labelledby="auto-exec-label"
                        className={`switch ${autoExecute ? "on" : ""}`}
                        onClick={() => toggleAuto("execute")}
                      />
                    </div>
                    <p style={{ fontSize: "0.78rem", color: "var(--warn)", margin: "0.65rem 0 0", display: "flex", alignItems: "flex-start", gap: "0.35rem" }} role="note">
                      <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 1 }} />
                      <span>{t("dangerousNever")}</span>
                    </p>
                  </section>
                )}

                {activeGroup === "data" && (
                  <>
                    <section className="card settings-card" aria-labelledby={`${uid}-data-title`}>
                      {sectionHead(Database, t("dataLocation"), t("settingsDataSub"), `${uid}-data-title`)}
                      <div style={{ display: "grid", gap: "0.55rem", fontSize: "0.84rem" }}>
                        <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
                          <HardDrive size={16} color="var(--text-muted)" aria-hidden="true" />
                          <span style={{ color: "var(--text-muted)" }}>{t("workspace")}:</span>
                          <span className="mono">{workspace || "—"}</span>
                        </div>
                        <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
                          <Database size={16} color="var(--text-muted)" aria-hidden="true" />
                          <span style={{ color: "var(--text-muted)" }}>{t("dataDir")}:</span>
                          <span className="mono">{dataDir || "—"}</span>
                        </div>
                        <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
                          <Cpu size={16} color="var(--text-muted)" aria-hidden="true" />
                          <span style={{ color: "var(--text-muted)" }}>{t("python")}:</span>
                          <span className="mono">{system?.python || "—"}</span>
                        </div>
                      </div>
                    </section>
                    <section className="card settings-card" aria-labelledby={`${uid}-import-title`}>
                      {sectionHead(FolderInput, t("importWizardTitle"), t("settingsImportSub"), `${uid}-import-title`)}
                      <div className="settings-import-block">
                        <button
                          type="button"
                          className="btn"
                          onClick={() => onOpenImport?.()}
                          disabled={!onOpenImport}
                        >
                          <FolderInput size={16} aria-hidden="true" /> {t("importWizardStart")}
                        </button>
                      </div>
                    </section>
                    {typeof api.usageSummary === "function" && (
                      <section className="card settings-card" aria-labelledby={`${uid}-usage-title`}>
                        {sectionHead(Activity, t("settingsGroupUsage"), t("usageSummarySub"), `${uid}-usage-title`)}
                        <div className="usage-range" role="group" aria-label={t("settingsUsageTitle")}>
                          {([7, 30, 90] as const).map((days) => (
                            <button
                              key={days}
                              type="button"
                              className={`btn btn-sm ${usageDays === days ? "btn-primary" : ""}`.trim()}
                              aria-pressed={usageDays === days}
                              onClick={() => setUsageDays(days)}
                              disabled={usageLoading && usageDays === days}
                            >
                              {t(`usageRange${days}` as "usageRange7" | "usageRange30" | "usageRange90")}
                            </button>
                          ))}
                          <button type="button" className="btn btn-sm" onClick={() => { void loadUsage(usageDays); }} disabled={usageLoading} aria-label={t("refresh")} title={t("refresh")}>
                            {usageLoading ? <Spinner /> : <RotateCcw size={14} aria-hidden="true" />}
                          </button>
                        </div>
                        {usageLoading && !usageData && <div className="empty-state" role="status"><Spinner /> {t("loading")}</div>}
                        {usageError && (
                          <div className="inline-alert error" role="alert">
                            <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                            <div className="grow"><span dir="auto">{usageError}</span></div>
                            <button type="button" className="btn btn-sm" onClick={() => { void loadUsage(usageDays); }}>{t("retry")}</button>
                          </div>
                        )}
                        {usageData && usageTotals && !usageError && (
                          <>
                            {usageTotals.runs === 0 ? (
                              <p className="details-empty">{t("usageEmpty")}</p>
                            ) : (
                              <>
                                <div className="usage-grid">
                                  <div className="usage-stat"><span>{t("usageRuns")}</span><strong className="mono">{formatNumber(usageTotals.runs)}</strong></div>
                                  <div className="usage-stat"><span>{t("usageTokens")}</span><strong className="mono">{formatNumber(usageTotals.tokens)}</strong></div>
                                  <div className="usage-stat"><span>{t("usagePromptTokens")}</span><strong className="mono">{formatNumber(usageTotals.prompt_tokens)}</strong></div>
                                  <div className="usage-stat"><span>{t("usageCompletionTokens")}</span><strong className="mono">{formatNumber(usageTotals.completion_tokens)}</strong></div>
                                  <div className="usage-stat">
                                    <span>{t("usageKnownCost")}</span>
                                    <strong className="mono">{usageCostUnclear ? t("usageCostUnknown") : formatUsd(usageTotals.known_cost_usd)}</strong>
                                  </div>
                                  <div className="usage-stat"><span>{t("usageUnknownRuns")}</span><strong className="mono">{formatNumber(usageTotals.unknown_cost_runs)}</strong></div>
                                </div>
                                <p className="field-hint">{t("usageEstimatedNote")}</p>
                                {usageTotals.unknown_cost_runs > 0 && (
                                  <p className="inline-alert warn" role="note">{`${t("usageUnknownRuns")}: ${formatNumber(usageTotals.unknown_cost_runs)}`}</p>
                                )}
                                {Array.isArray(usageData.by_model) && usageData.by_model.length > 0 && (
                                  <div className="settings-table-wrap">
                                    <h3 className="settings-subhead">{t("usageByModel")}</h3>
                                    <table className="settings-table">
                                      <thead><tr><th>{t("usageModel")}</th><th>{t("usageRuns")}</th><th>{t("usageTokens")}</th><th>{t("usageKnownCost")}</th></tr></thead>
                                      <tbody>
                                        {usageData.by_model.map((row) => (
                                          <tr key={row.model}>
                                            <td className="mono" dir="ltr">{row.model}</td>
                                            <td>{formatNumber(row.runs)}</td>
                                            <td>{formatNumber(row.tokens)}</td>
                                            <td dir="ltr">{row.cost_usd === null || row.cost_usd === undefined ? "—" : formatUsd(row.cost_usd)}</td>
                                          </tr>
                                        ))}
                                      </tbody>
                                    </table>
                                  </div>
                                )}
                                {Array.isArray(usageData.by_tool) && usageData.by_tool.length > 0 && (
                                  <div className="settings-table-wrap">
                                    <h3 className="settings-subhead">{t("usageByTool")}</h3>
                                    <table className="settings-table">
                                      <thead><tr><th>{t("usageTool")}</th><th>{t("usageCalls")}</th></tr></thead>
                                      <tbody>
                                        {usageData.by_tool.map((row) => (
                                          <tr key={row.tool}><td className="mono" dir="ltr">{row.tool}</td><td>{formatNumber(row.calls)}</td></tr>
                                        ))}
                                      </tbody>
                                    </table>
                                  </div>
                                )}
                              </>
                            )}
                          </>
                        )}
                      </section>
                    )}
                    {typeof api.backupPreview === "function" && (
                      <section className="card settings-card" aria-labelledby={`${uid}-backup-title`}>
                        {sectionHead(HardDrive, t("settingsGroupBackup"), t("backupPreviewSub"), `${uid}-backup-title`)}
                        <div className="panel-actions" style={{ justifyContent: "flex-start" }}>
                          <button type="button" className="btn btn-sm" onClick={() => { void loadBackup(); }} disabled={backupLoading}>
                            {backupLoading ? <Spinner /> : <RotateCcw size={14} aria-hidden="true" />} {t("backupRefresh")}
                          </button>
                        </div>
                        {backupLoading && !backupData && <div className="empty-state" role="status"><Spinner /> {t("backupLoading")}</div>}
                        <p className="field-hint">{t("backupNoteReadOnly")}</p>
                        {backupError && (
                          <div className="inline-alert error" role="alert">
                            <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                            <div className="grow"><span dir="auto">{backupError}</span></div>
                            <button type="button" className="btn btn-sm" onClick={() => { void loadBackup(); }}>{t("retry")}</button>
                          </div>
                        )}
                        {backupData && !backupError && (
                          <>
                            <div className="backup-meta">
                              <div><span>{t("backupDataDir")}:</span> <span className="mono" dir="ltr">{backupData.data_dir}</span></div>
                              <div><span>{t("backupTotalSize")}:</span> <strong className="mono" dir="ltr">{formatBytes(backupData.total_bytes)}</strong></div>
                            </div>
                            <div className="settings-table-wrap">
                              <h3 className="settings-subhead">{t("backupIncluded")}</h3>
                              <table className="settings-table">
                                <thead><tr><th>{t("backupItemName")}</th><th>{t("backupItemKind")}</th><th>{t("backupItemSize")}</th><th>{t("backupItemStatus")}</th></tr></thead>
                                <tbody>
                                  {(backupData.included || []).map((item) => (
                                    <tr key={item.name}>
                                      <td className="mono" dir="ltr">{item.name}</td>
                                      <td>{item.kind}{item.sanitized ? ` · ${t("backupSanitized")}` : ""}</td>
                                      <td dir="ltr">{item.exists ? formatBytes(item.size) : "—"}</td>
                                      <td>{item.exists ? t("backupExists") : item.will_be_created ? t("backupWillCreate") : t("backupMissing")}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                            {Array.isArray(backupData.excluded) && backupData.excluded.length > 0 && (
                              <details className="backup-details">
                                <summary>{`${t("backupExcluded")} (${backupData.excluded.length})`}</summary>
                                <ul>{backupData.excluded.map((item) => <li key={item} dir="auto">{item}</li>)}</ul>
                              </details>
                            )}
                            {Array.isArray(backupData.warnings) && backupData.warnings.length > 0 && (
                              <div className="inline-alert warn" role="note">
                                <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                                <div className="grow">
                                  <strong>{t("backupWarnings")}</strong>
                                  <ul className="backup-warning-list">
                                    {backupData.warnings.map((warning) => <li key={warning} dir="auto">{warning}</li>)}
                                  </ul>
                                </div>
                              </div>
                            )}
                          </>
                        )}
                      </section>
                    )}
                  </>
                )}

                {activeGroup === "shortcuts" && (
                  <section className="card settings-card" aria-labelledby={`${uid}-shortcuts-title`}>
                    {sectionHead(Keyboard, t("shortcutsTitle"), t("shortcutsHint"), `${uid}-shortcuts-title`)}
                    <ul className="shortcut-list">
                      {shortcuts.map((shortcut) => {
                        const Icon = shortcut.icon;
                        return (
                          <li key={shortcut.id} className="shortcut-row">
                            <IconTile icon={Icon} size={16} tone="neutral" />
                            <div className="shortcut-row-text">
                              <span className="shortcut-title">{shortcut.title}</span>
                              <span className="shortcut-desc">{shortcut.desc}</span>
                            </div>
                            <span className="shortcut-keys" dir="ltr" aria-label={shortcut.keys.join("+")}>
                              {shortcut.keys.map((key, index) => (
                                <span key={key} style={{ display: "inline-flex", alignItems: "center", gap: "0.3rem" }}>
                                  {index > 0 && <span className="shortcut-plus" aria-hidden="true">+</span>}
                                  <kbd className="kbd-key">{key}</kbd>
                                </span>
                              ))}
                            </span>
                          </li>
                        );
                      })}
                    </ul>
                  </section>
                )}

                {activeGroup === "shortcuts" && typeof api.commandShortcuts === "function" && (
                  <section className="card settings-card" aria-labelledby={`${uid}-server-shortcuts-title`}>
                    {sectionHead(Keyboard, t("settingsServerShortcutsTitle"), t("settingsServerShortcutsSub"), `${uid}-server-shortcuts-title`)}
                    <div className="panel-actions" style={{ justifyContent: "flex-start", marginBottom: "0.5rem" }}>
                      <button type="button" className="btn btn-sm" onClick={() => { void loadServerShortcuts(); }} disabled={shortcutsLoading}>
                        {shortcutsLoading ? <Spinner /> : <RotateCcw size={14} aria-hidden="true" />} {t("refresh")}
                      </button>
                    </div>
                    {shortcutsLoading && !shortcutsLoaded && <div className="empty-state" role="status"><Spinner /> {t("loading")}</div>}
                    {shortcutsError && (
                      <div className="inline-alert error" role="alert">
                        <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                        <div className="grow"><span dir="auto">{shortcutsError}</span></div>
                        <button type="button" className="btn btn-sm" onClick={() => { void loadServerShortcuts(); }}>{t("retry")}</button>
                      </div>
                    )}
                    {shortcutsLoaded && !shortcutsError && (
                      serverShortcuts.length === 0 ? (
                        <p className="details-empty">{t("serverShortcutsEmpty")}</p>
                      ) : (
                        <ul className="shortcut-list">
                          {serverShortcuts.map((item) => (
                            <li key={item.id} className="shortcut-row">
                              <IconTile icon={Keyboard} size={16} tone="neutral" />
                              <div className="shortcut-row-text">
                                <span className="shortcut-title" dir="auto">{item.description}</span>
                                <span className="shortcut-desc">{shortcutScopeLabel(item.scope)}</span>
                              </div>
                              <span className="shortcut-keys" dir="ltr" aria-label={shortcutKeyText(item)}>
                                <kbd className="kbd-key">{shortcutKeyText(item)}</kbd>
                              </span>
                            </li>
                          ))}
                        </ul>
                      )
                    )}
                  </section>
                )}

                {activeGroup === "about" && (
                  <section className="card settings-card about-card" aria-labelledby={`${uid}-about-title`}>
                    {sectionHead(Info, t("about"), t("settingsAboutSub"), `${uid}-about-title`)}
                    <div className="about-brand">
                      <KaiMark size={46} />
                      <div style={{ minWidth: 0 }}>
                        <p className="about-name">KAI · {t("appName")}</p>
                        <p className="about-desc">{t("tagline")}</p>
                        <div className="about-meta">
                          <span className="badge mono">v{system?.kai_version || "0.1.0"}</span>
                          <span className="badge">Apache-2.0</span>
                          <span className="badge badge-accent">{t("brandTag")}</span>
                        </div>
                        <div className="about-actions">
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={onOpenDesign}
                            disabled={!onOpenDesign}
                          >
                            <Palette size={16} aria-hidden="true" /> {t("designOpen")}
                          </button>
                        </div>
                      </div>
                    </div>
                  </section>
                )}
              </div>
            )}

            {saveError && (
              <div className="inline-alert error settings-inline-error" role="alert" style={{ alignItems: "flex-start" }}>
                <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <strong>{t("settingsSaveFailedTitle")}</strong>
                  <span dir="auto" style={{ overflowWrap: "anywhere" }}>{saveError}</span>
                </div>
              </div>
            )}

            <div className="settings-actions">
              <button type="button" className="btn btn-primary" disabled={busy || hasErrors} onClick={() => { void save(); }}>
                {busy ? <Spinner /> : <Save size={16} aria-hidden="true" />} {busy ? t("saving") : t("save")}
              </button>
              <button type="button" className="btn" disabled={busy || !dirty} onClick={revert}>
                <RotateCcw size={16} aria-hidden="true" /> {t("revertChanges")}
              </button>
              {dirty && !hasErrors && <span className="badge badge-warn" role="status">{t("unsavedChanges")}</span>}
              {touched && hasErrors && (
                <span className="field-error" role="alert">
                  {routingHasErrors ? t("routingFixErrors") : (contextRatioInvalid || contextKeepInvalid) ? t("settingsFixErrors") : t("invalidNumber")}
                </span>
              )}
              <span className="settings-actions-meta">
                <Info size={16} aria-hidden="true" /> KAI {t("versionLabel")} {system?.kai_version || "0.1.0"} — Apache-2.0
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
