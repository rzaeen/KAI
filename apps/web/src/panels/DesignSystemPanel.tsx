import { useEffect, useId, useRef, useState, type CSSProperties } from "react";
import {
  Activity, AlertTriangle, BookOpen, Bot, Brain, CalendarClock, Check, CheckCircle2, Clock, Code2, Cpu,
  Download, Eye, FileText, FolderOpen, History, Info, KeyRound, Languages, LayoutTemplate, Link2, ListChecks,
  Loader2, MessageSquare, Monitor, Moon, Palette, Paperclip, Pencil, Pin, Plus, RefreshCw, Save, Search,
  Send, Server, Settings as SettingsIcon, ShieldAlert, ShieldCheck, SlidersHorizontal, Sparkles, Square, Sun,
  Tag, Terminal, Trash2, Upload, Workflow, Wrench, X, XCircle, type LucideIcon,
} from "lucide-react";
import { useI18n, type Key } from "../i18n";
import IconTile from "../components/IconTile";

interface Props {
  theme: "dark" | "light";
  accent?: string;
}

const COLOR_TOKENS: { key: string; cssVar: string; labelKey: Key }[] = [
  { key: "bg", cssVar: "--kai-color-bg", labelKey: "designColorBg" },
  { key: "surface", cssVar: "--kai-color-surface", labelKey: "designColorSurface" },
  { key: "text", cssVar: "--kai-color-text", labelKey: "designColorText" },
  { key: "muted", cssVar: "--kai-color-text-secondary", labelKey: "designColorMuted" },
  { key: "accent", cssVar: "--kai-color-accent", labelKey: "designColorAccent" },
  { key: "border", cssVar: "--kai-color-border", labelKey: "designColorBorder" },
];

const TYPE_TOKENS = [
  "--kai-text-xs", "--kai-text-sm", "--kai-text-md", "--kai-text-lg",
  "--kai-text-xl", "--kai-text-2xl", "--kai-text-3xl", "--kai-text-4xl",
];

const RADIUS_TOKENS = [
  "--kai-radius-xs", "--kai-radius-sm", "--kai-radius-md", "--kai-radius-lg",
  "--kai-radius-composer", "--kai-radius-xl", "--kai-radius-pill",
];

const BORDER_TOKENS: { cssVar: string; style: CSSProperties }[] = [
  { cssVar: "--kai-border-width", style: { borderWidth: "var(--kai-border-width)" } },
  { cssVar: "--kai-border-width-strong", style: { borderWidth: "var(--kai-border-width-strong)" } },
];

const ICON_GROUPS: { labelKey: Key; icons: { Icon: LucideIcon; name: string }[] }[] = [
  {
    labelKey: "designIconCatNav",
    icons: [
      { Icon: MessageSquare, name: "MessageSquare" },
      { Icon: History, name: "History" },
      { Icon: Workflow, name: "Workflow" },
      { Icon: CalendarClock, name: "CalendarClock" },
      { Icon: BookOpen, name: "BookOpen" },
      { Icon: Bot, name: "Bot" },
      { Icon: Link2, name: "Link2" },
      { Icon: Brain, name: "Brain" },
      { Icon: Cpu, name: "Cpu" },
      { Icon: Wrench, name: "Wrench" },
      { Icon: SettingsIcon, name: "Settings" },
    ],
  },
  {
    labelKey: "designIconCatAction",
    icons: [
      { Icon: Plus, name: "Plus" },
      { Icon: Search, name: "Search" },
      { Icon: RefreshCw, name: "RefreshCw" },
      { Icon: Save, name: "Save" },
      { Icon: Pencil, name: "Pencil" },
      { Icon: Trash2, name: "Trash2" },
      { Icon: Pin, name: "Pin" },
      { Icon: Send, name: "Send" },
      { Icon: Square, name: "Square" },
      { Icon: Upload, name: "Upload" },
      { Icon: Download, name: "Download" },
      { Icon: Check, name: "Check" },
      { Icon: X, name: "X" },
    ],
  },
  {
    labelKey: "designIconCatStatus",
    icons: [
      { Icon: AlertTriangle, name: "AlertTriangle" },
      { Icon: CheckCircle2, name: "CheckCircle2" },
      { Icon: XCircle, name: "XCircle" },
      { Icon: Info, name: "Info" },
      { Icon: ShieldCheck, name: "ShieldCheck" },
      { Icon: ShieldAlert, name: "ShieldAlert" },
      { Icon: Loader2, name: "Loader2" },
      { Icon: Clock, name: "Clock" },
    ],
  },
  {
    labelKey: "designIconCatContent",
    icons: [
      { Icon: FileText, name: "FileText" },
      { Icon: FolderOpen, name: "FolderOpen" },
      { Icon: Code2, name: "Code2" },
      { Icon: Paperclip, name: "Paperclip" },
      { Icon: ListChecks, name: "ListChecks" },
      { Icon: Tag, name: "Tag" },
      { Icon: KeyRound, name: "KeyRound" },
      { Icon: Terminal, name: "Terminal" },
      { Icon: Server, name: "Server" },
    ],
  },
  {
    labelKey: "designIconCatAppearance",
    icons: [
      { Icon: Palette, name: "Palette" },
      { Icon: Sun, name: "Sun" },
      { Icon: Moon, name: "Moon" },
      { Icon: Languages, name: "Languages" },
      { Icon: Monitor, name: "Monitor" },
      { Icon: SlidersHorizontal, name: "SlidersHorizontal" },
      { Icon: Sparkles, name: "Sparkles" },
      { Icon: LayoutTemplate, name: "LayoutTemplate" },
    ],
  },
];

const RULE_KEYS: { icon: LucideIcon; labelKey: Key }[] = [
  { icon: Sparkles, labelKey: "designRuleEmoji" },
  { icon: Info, labelKey: "designRuleStatus" },
  { icon: ShieldCheck, labelKey: "designRuleAria" },
  { icon: Monitor, labelKey: "designRuleContrast" },
  { icon: Activity, labelKey: "designRuleMotion" },
  { icon: Languages, labelKey: "designRuleRtl" },
  { icon: Palette, labelKey: "designRuleTokens" },
];

/** صفحة مرجعية أصلية لنظام تصميم KAI، تُبنى من نفس المتغيرات والمكونات المستخدمة في التطبيق. */
export default function DesignSystemPanel({ theme, accent = "cyan" }: Props) {
  const { t } = useI18n();
  const uid = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const [resolved, setResolved] = useState<Record<string, string>>({});

  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    const next: Record<string, string> = {};
    for (const sampleTheme of ["dark", "light"] as const) {
      for (const token of COLOR_TOKENS) {
        const el = root.querySelector<HTMLElement>(`[data-ds-swatch="${sampleTheme}-${token.key}"]`);
        if (el) next[`${sampleTheme}:${token.cssVar}`] = getComputedStyle(el).getPropertyValue(token.cssVar).trim();
      }
    }
    setResolved(next);
  }, [theme, accent]);

  const sectionHead = (icon: LucideIcon, titleKey: Key, hintKey: Key, id: string) => (
    <div className="design-section-head">
      <IconTile icon={icon} size={18} />
      <div>
        <h2 id={id}>{t(titleKey)}</h2>
        <p>{t(hintKey)}</p>
      </div>
    </div>
  );

  return (
    <div className="panel-scroll">
      <div className="panel-inner design-inner" ref={rootRef}>
        <div className="panel-head">
          <div className="panel-titles">
            <div style={{ display: "flex", alignItems: "center", gap: "0.6rem" }}>
              <IconTile icon={Palette} size={18} />
              <h1 className="panel-title" style={{ margin: 0 }}>{t("design")}</h1>
            </div>
            <p className="panel-sub" style={{ marginTop: "0.35rem" }}>{t("designSub")}</p>
          </div>
        </div>

        <section className="card design-section" aria-labelledby={`${uid}-colors`}>
          {sectionHead(Palette, "designColorsTitle", "designColorsHint", `${uid}-colors`)}
          <div className="design-color-grid">
            {(["dark", "light"] as const).map((sampleTheme) => {
              const isCurrent = theme === sampleTheme;
              const ThemeIcon = sampleTheme === "dark" ? Moon : Sun;
              return (
                <div
                  key={sampleTheme}
                  className="design-theme-card"
                  data-theme={sampleTheme}
                  data-accent={accent}
                  data-current={isCurrent ? "true" : "false"}
                >
                  <div className="design-theme-card-head">
                    <ThemeIcon size={17} aria-hidden="true" />
                    <strong>{sampleTheme === "dark" ? t("designThemeDark") : t("designThemeLight")}</strong>
                    {isCurrent && <span className="badge badge-accent">{t("designCurrent")}</span>}
                  </div>
                  <div className="design-swatch-list">
                    {COLOR_TOKENS.map((token) => {
                      const valueKey = `${sampleTheme}:${token.cssVar}`;
                      return (
                        <div key={token.key} className="design-swatch-row">
                          <span
                            className="design-swatch"
                            data-ds-swatch={`${sampleTheme}-${token.key}`}
                            style={{ background: `var(${token.cssVar})` }}
                            aria-hidden="true"
                          />
                          <div className="design-swatch-meta">
                            <span className="design-swatch-label">{t(token.labelKey)}</span>
                            <code dir="ltr">{token.cssVar}</code>
                          </div>
                          <code className="design-swatch-value" dir="ltr">{resolved[valueKey] || "—"}</code>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        <section className="card design-section" aria-labelledby={`${uid}-type`}>
          {sectionHead(FileText, "designTypographyTitle", "designTypographyHint", `${uid}-type`)}
          <div className="design-type-list">
            {TYPE_TOKENS.map((token) => (
              <div key={token} className="design-type-row">
                <code dir="ltr">{token}</code>
                <span className="design-type-sample" style={{ fontSize: `var(${token})` }} dir="auto">
                  KAI · كاي — {t("designFieldSample")}
                </span>
              </div>
            ))}
          </div>
        </section>

        <section className="card design-section" aria-labelledby={`${uid}-shape`}>
          {sectionHead(LayoutTemplate, "designBordersTitle", "designBordersHint", `${uid}-shape`)}
          <div className="design-shape-grid">
            {BORDER_TOKENS.map((token) => (
              <div key={token.cssVar} className="design-shape-item">
                <span className="design-shape-box" style={{ ...token.style, borderStyle: "solid", borderColor: "var(--kai-color-border-strong)" }} aria-hidden="true" />
                <code dir="ltr">{token.cssVar}</code>
              </div>
            ))}
            {RADIUS_TOKENS.map((token) => (
              <div key={token} className="design-shape-item">
                <span
                  className="design-shape-box"
                  style={{ borderRadius: `var(${token})`, borderStyle: "solid", borderColor: "var(--kai-color-border-accent)", background: "var(--accent-soft)" }}
                  aria-hidden="true"
                />
                <code dir="ltr">{token}</code>
              </div>
            ))}
          </div>
        </section>

        <section className="card design-section" aria-labelledby={`${uid}-buttons`}>
          {sectionHead(Wrench, "designButtonsTitle", "designButtonsHint", `${uid}-buttons`)}
          <div className="design-button-grid">
            <div className="design-sample">
              <span className="btn btn-primary ds-sample-btn"><Check size={16} aria-hidden="true" /> {t("designBtnPrimary")}</span>
              <code>btn btn-primary</code>
            </div>
            <div className="design-sample">
              <span className="btn ds-sample-btn"><FileText size={16} aria-hidden="true" /> {t("designBtnSecondary")}</span>
              <code>btn</code>
            </div>
            <div className="design-sample">
              <span className="btn btn-ghost ds-sample-btn"><Eye size={16} aria-hidden="true" /> {t("designBtnGhost")}</span>
              <code>btn btn-ghost</code>
            </div>
            <div className="design-sample">
              <span className="btn btn-danger ds-sample-btn"><Trash2 size={16} aria-hidden="true" /> {t("designBtnDanger")}</span>
              <code>btn btn-danger</code>
            </div>
            <div className="design-sample">
              <button type="button" className="btn" disabled>
                <Square size={16} aria-hidden="true" /> {t("designBtnDisabled")}
              </button>
              <code>disabled</code>
            </div>
          </div>
        </section>

        <section className="card design-section" aria-labelledby={`${uid}-fields`}>
          {sectionHead(Tag, "designFieldsTitle", "designFieldsHint", `${uid}-fields`)}
          <div className="design-field-grid">
            <div className="field">
              <label className="label" htmlFor={`${uid}-sample-input`}>{t("designPreview")}</label>
              <input id={`${uid}-sample-input`} className="input" readOnly value={t("designFieldSample")} aria-label={t("designFieldSample")} />
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-sample-select`}>{t("designPreview")}</label>
              <select id={`${uid}-sample-select`} className="select" defaultValue="fact" aria-label={t("designPreview")}>
                <option value="fact">{t("fact")}</option>
                <option value="preference">{t("preference")}</option>
              </select>
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-sample-disabled`}>{t("designFieldDisabled")}</label>
              <input id={`${uid}-sample-disabled`} className="input" disabled value="" placeholder={t("designFieldPlaceholder")} aria-label={t("designFieldDisabled")} />
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-sample-error`}>{t("designFieldError")}</label>
              <input
                id={`${uid}-sample-error`}
                className="input"
                readOnly
                value={t("designFieldSample")}
                aria-invalid="true"
                aria-describedby={`${uid}-sample-error-text`}
                aria-label={t("designFieldError")}
              />
              <div id={`${uid}-sample-error-text`} className="field-error" role="alert">{t("designFieldError")}</div>
            </div>
          </div>
          <div className="design-badge-row">
            <span className="badge badge-ok"><CheckCircle2 size={16} aria-hidden="true" /> {t("designBadgeSuccess")}</span>
            <span className="badge badge-warn"><AlertTriangle size={16} aria-hidden="true" /> {t("designBadgeWarn")}</span>
            <span className="badge badge-danger"><XCircle size={16} aria-hidden="true" /> {t("designBadgeDanger")}</span>
            <span className="badge badge-accent"><Sparkles size={16} aria-hidden="true" /> {t("designBadgeAccent")}</span>
            <span className="badge"><Info size={16} aria-hidden="true" /> {t("designBadgeNeutral")}</span>
          </div>
        </section>

        <section className="card design-section" aria-labelledby={`${uid}-icons`}>
          {sectionHead(Sparkles, "designIconsTitle", "designIconsHint", `${uid}-icons`)}
          <div className="design-icon-groups">
            {ICON_GROUPS.map((group) => (
              <div key={group.labelKey} className="design-icon-group">
                <h3>{t(group.labelKey)}</h3>
                <div className="design-icon-grid">
                  {group.icons.map(({ Icon, name }) => (
                    <div key={`${group.labelKey}-${name}`} className="design-icon-item">
                      <IconTile icon={Icon} size={16} tone="neutral" />
                      <code dir="ltr">{name}</code>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="card design-section" aria-labelledby={`${uid}-rules`}>
          {sectionHead(ShieldCheck, "designRulesTitle", "designRulesHint", `${uid}-rules`)}
          <ul className="design-rules-list">
            {RULE_KEYS.map(({ icon: Icon, labelKey }) => (
              <li key={labelKey}>
                <IconTile icon={Icon} size={16} tone="neutral" />
                <span>{t(labelKey)}</span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
