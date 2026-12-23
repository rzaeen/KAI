import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { CornerDownLeft, Search, type LucideIcon } from "lucide-react";
import { useI18n } from "../i18n";
import { Modal } from "./ui";
import IconTile from "./IconTile";

export interface CommandAction {
  id: string;
  label: string;
  description?: string;
  group: string;
  /** كلمات بحث إضافية بالعربية والإنجليزية. */
  keywords?: string;
  icon: LucideIcon;
  /** يرجع false إذا تعذّر تنفيذ الأمر (مثل الانشغال) لإبقاء اللوحة مفتوحة. */
  onRun: () => boolean | void;
}

interface Props {
  open: boolean;
  onClose: () => void;
  actions: CommandAction[];
}

export default function CommandPalette({ open, onClose, actions }: Props) {
  const { t } = useI18n();
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const listRef = useRef<HTMLUListElement>(null);
  const baseId = useId();
  const listboxId = `${baseId}-listbox`;
  const optionId = (id: string) => `${baseId}-option-${id}`;

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActiveIndex(0);
  }, [open]);

  const filtered = useMemo(() => {
    const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (terms.length === 0) return actions;
    return actions.filter((action) => {
      const haystack = [
        action.label,
        action.description || "",
        action.group,
        action.keywords || "",
      ].join(" ").toLowerCase();
      return terms.every((term) => haystack.includes(term));
    });
  }, [actions, query]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  useEffect(() => {
    if (filtered.length === 0) {
      if (activeIndex !== 0) setActiveIndex(0);
      return;
    }
    if (activeIndex >= filtered.length) setActiveIndex(filtered.length - 1);
  }, [activeIndex, filtered.length]);

  useEffect(() => {
    if (!open) return;
    const item = filtered[activeIndex];
    if (!item) return;
    const el = document.getElementById(`${baseId}-option-${item.id}`);
    if (el && typeof el.scrollIntoView === "function") {
      try { el.scrollIntoView({ block: "nearest" }); } catch { /* ignore */ }
    }
  }, [baseId, open, activeIndex, filtered]);

  const grouped = useMemo(() => {
    const map = new Map<string, { action: CommandAction; index: number }[]>();
    filtered.forEach((action, index) => {
      const list = map.get(action.group) || [];
      list.push({ action, index });
      map.set(action.group, list);
    });
    return Array.from(map.entries()).map(([group, items]) => ({ group, items }));
  }, [filtered]);

  if (!open) return null;

  const run = (action: CommandAction | undefined) => {
    if (!action) return;
    const accepted = action.onRun();
    if (accepted !== false) onClose();
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (filtered.length > 0) setActiveIndex((index) => (index + 1) % filtered.length);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      if (filtered.length > 0) setActiveIndex((index) => (index - 1 + filtered.length) % filtered.length);
    } else if (event.key === "Home") {
      event.preventDefault();
      setActiveIndex(0);
    } else if (event.key === "End") {
      event.preventDefault();
      setActiveIndex(Math.max(0, filtered.length - 1));
    } else if (event.key === "Enter") {
      event.preventDefault();
      run(filtered[activeIndex]);
    }
  };

  const activeAction = filtered[activeIndex];

  return (
    <Modal open title={t("commandPaletteTitle")} onClose={onClose} maxWidth={620}>
      <div className="command-palette">
        <div className="command-search">
          <Search size={18} aria-hidden="true" className="command-search-icon" />
          <input
            className="input command-input"
            type="text"
            role="combobox"
            aria-label={t("commandPaletteSearch")}
            aria-expanded="true"
            aria-controls={listboxId}
            aria-autocomplete="list"
            aria-activedescendant={activeAction ? optionId(activeAction.id) : undefined}
            placeholder={t("commandPaletteSearch")}
            value={query}
            dir="auto"
            autoComplete="off"
            spellCheck={false}
            data-autofocus
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={onKeyDown}
          />
        </div>

        {filtered.length === 0 ? (
          <div className="empty-state command-empty" role="status">
            <Search size={24} aria-hidden="true" />
            <strong>{t("commandPaletteEmpty")}</strong>
          </div>
        ) : (
          <ul ref={listRef} id={listboxId} role="listbox" aria-label={t("commandPaletteTitle")} className="command-list">
            {grouped.map(({ group, items }) => (
              <li key={group} role="presentation" className="command-group">
                <div className="command-group-label" role="presentation">{group}</div>
                <ul role="presentation" className="command-group-list">
                  {items.map(({ action, index }) => {
                    const selected = index === activeIndex;
                    const Icon = action.icon;
                    const position = index;
                    return (
                      <li
                        key={action.id}
                        id={optionId(action.id)}
                        role="option"
                        aria-selected={selected}
                        className={`command-option ${selected ? "selected" : ""}`}
                        onMouseEnter={() => setActiveIndex(index)}
                        onMouseDown={(event) => event.preventDefault()}
                        onClick={() => run(action)}
                        data-index={position}
                      >
                        <IconTile icon={Icon} size={16} tone={selected ? "accent" : "neutral"} />
                        <span className="command-option-text">
                          <span className="command-option-label">{action.label}</span>
                          {action.description && (
                            <span className="command-option-desc">{action.description}</span>
                          )}
                        </span>
                        {selected && <CornerDownLeft size={16} aria-hidden="true" className="command-option-enter" />}
                      </li>
                    );
                  })}
                </ul>
              </li>
            ))}
          </ul>
        )}

        <div className="command-footer" aria-hidden="true">
          <span><kbd dir="ltr">↑</kbd><kbd dir="ltr">↓</kbd> {t("commandPaletteNavigate")}</span>
          <span><kbd dir="ltr">Enter</kbd> {t("commandPaletteRun")}</span>
          <span><kbd dir="ltr">Esc</kbd> {t("commandPaletteClose")}</span>
        </div>
      </div>
    </Modal>
  );
}
