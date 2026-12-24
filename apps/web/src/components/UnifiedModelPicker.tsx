import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, Cpu, Sparkles } from "lucide-react";
import { useI18n } from "../i18n";
import type { ModelEntry } from "../types";

interface Props {
  models: ModelEntry[];
  activeKey: string;
  onChange: (key: string) => void;
  agentMode: boolean;
  onToggleAgent: () => void;
  disabled?: boolean;
}

export default function UnifiedModelPicker({
  models, activeKey, onChange, agentMode, onToggleAgent, disabled = false,
}: Props) {
  const { t } = useI18n();
  const uid = useId();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const active = models.find((model) => `${model.provider}:${model.id}` === activeKey);
  const activeLabel = active ? active.id : (activeKey || t("noModels"));
  const grouped = useMemo(() => {
    const map: Record<string, ModelEntry[]> = {};
    for (const model of models) {
      (map[model.provider] ||= []).push(model);
    }
    return map;
  }, [models]);

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  useEffect(() => {
    if (disabled && open) setOpen(false);
  }, [disabled, open]);

  return (
    <div className="unified-model-picker" ref={rootRef}>
      <button
        type="button"
        className="unified-model-pill"
        onClick={() => setOpen((value) => !value)}
        disabled={disabled}
        aria-haspopup="true"
        aria-expanded={open}
        aria-label={`${t("unifiedModelLabel")}: ${activeLabel}`}
        title={t("unifiedModelPillTitle")}
      >
        <Cpu size={15} aria-hidden="true" />
        <span className="unified-model-text" dir="ltr">{activeLabel}</span>
        <span className="unified-model-mode" aria-hidden="true">
          <Sparkles size={12} /> {agentMode ? t("unifiedThinkingAgent") : t("unifiedThinkingDirect")}
        </span>
        <ChevronDown size={14} aria-hidden="true" />
      </button>
      {open && (
        <div
          id={`${uid}-unified-model-menu`}
          className="unified-model-menu"
          role="dialog"
          aria-label={t("unifiedModelLabel")}
        >
          <div className="unified-model-menu-head">
            <strong>{t("unifiedModelLabel")}</strong>
            <span className="badge badge-accent">{t("unifiedModelActive")}</span>
          </div>
          <label className="label" htmlFor={`${uid}-model-select`}>{t("selectModel")}</label>
          <select
            id={`${uid}-model-select`}
            className="select"
            dir="ltr"
            value={activeKey}
            disabled={models.length === 0}
            onChange={(event) => {
              const next = event.target.value;
              if (next) onChange(next);
              setOpen(false);
            }}
          >
            {!activeKey && <option value="">{models.length ? t("selectModel") : t("noModels")}</option>}
            {Object.entries(grouped).map(([provider, entries]) => (
              <optgroup key={provider} label={provider}>
                {entries.map((model) => (
                  <option key={`${model.provider}:${model.id}`} value={`${model.provider}:${model.id}`}>
                    {model.id}{model.local ? " · local" : ""}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
          {activeKey && (
            <div className="unified-model-current">
              <Check size={13} aria-hidden="true" />
              <bdi className="mono" dir="ltr">{activeKey}</bdi>
            </div>
          )}
          <div className="setting-toggle-row unified-thinking-row">
            <div className="setting-toggle-text">
              <div id={`${uid}-thinking-label`} className="setting-toggle-label">{t("unifiedThinking")}: {t("unifiedThinkingAgent")}</div>
              <div id={`${uid}-thinking-hint`} className="setting-toggle-hint">
                {agentMode ? t("agentOn") : t("unifiedThinkingDirect")}
              </div>
            </div>
            <span className={`badge ${agentMode ? "badge-accent" : ""}`}>
              {agentMode ? t("agentOn") : t("unifiedThinkingDirect")}
            </span>
            <button
              type="button"
              role="switch"
              aria-checked={agentMode}
              aria-labelledby={`${uid}-thinking-label`}
              aria-describedby={`${uid}-thinking-hint`}
              className={`switch ${agentMode ? "on" : ""}`.trim()}
              onClick={onToggleAgent}
            />
          </div>
        </div>
      )}
    </div>
  );
}
