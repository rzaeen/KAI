import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, RotateCcw, X } from "lucide-react";
import { useI18n } from "../i18n";

/** مؤشر تحميل مع نص مخفي لقارئ الشاشة عند الحاجة. */
export function Spinner({ label }: { label?: string }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
      <span className="spinner" aria-hidden="true" />
      {label && <span className="sr-only">{label}</span>}
    </span>
  );
}

/** هياكل تحميل بهيكل البطاقات لمنع القفز البصري. */
export function SkeletonCards({ count = 3, lines = 3 }: { count?: number; lines?: number }) {
  const { t } = useI18n();
  return (
    <div role="status" aria-live="polite" aria-busy="true" style={{ display: "grid", gap: "0.7rem" }}>
      <span className="sr-only">{t("loading")}</span>
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="skeleton-card" aria-hidden="true">
          <div className="skeleton skeleton-line" style={{ width: "38%", height: 14 }} />
          {Array.from({ length: lines }).map((__, j) => (
            <div key={j} className="skeleton skeleton-line" style={{ width: j === lines - 1 ? "55%" : "92%" }} />
          ))}
        </div>
      ))}
    </div>
  );
}

/** حالة خطأ تحميل مع إعادة المحاولة. */
export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const { t } = useI18n();
  return (
    <div className="inline-alert error" role="alert">
      <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
      <div className="grow">
        <strong>{t("loadFailed")}</strong>
        <span style={{ color: "var(--text-muted)" }}>{message}</span>
      </div>
      {onRetry && (
        <button type="button" className="btn btn-sm" onClick={onRetry}>
          <RotateCcw size={13} aria-hidden="true" /> {t("retry")}
        </button>
      )}
    </div>
  );
}

/** حوار وصولي: حصر التركيز، Esc للإغلاق، إعادة التركيز للعنصر المُطلق، aria-modal. */
export function Modal({
  open, title, onClose, children, maxWidth = 540,
}: {
  open: boolean;
  title: ReactNode;
  onClose: () => void;
  children: ReactNode;
  maxWidth?: number;
}) {
  const { t } = useI18n();
  const titleId = useId();
  const panelRef = useRef<HTMLDivElement>(null);
  const restoreRef = useRef<Element | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;
    restoreRef.current = document.activeElement;
    const panel = panelRef.current;
    const focusables = () => {
      if (!panel) return [] as HTMLElement[];
      return Array.from(panel.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
      )).filter((el) => el.getClientRects().length > 0 || el === document.activeElement);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.stopPropagation(); onCloseRef.current(); return; }
      if (e.key === "Tab") {
        const items = focusables();
        if (items.length === 0) { e.preventDefault(); panel?.focus(); return; }
        const first = items[0];
        const last = items[items.length - 1];
        if (e.shiftKey && (document.activeElement === first || document.activeElement === panel)) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", onKey, true);
    const target = panel?.querySelector<HTMLElement>("[data-autofocus], input:not([disabled]), textarea:not([disabled]), select:not([disabled])")
      || panel?.querySelector<HTMLElement>("button:not([disabled])") || panel;
    target?.focus();
    return () => {
      document.removeEventListener("keydown", onKey, true);
      const prev = restoreRef.current as HTMLElement | null;
      if (prev && typeof prev.focus === "function" && document.contains(prev)) prev.focus();
    };
  }, [open]);

  if (!open) return null;
  return createPortal(
    <div className="overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div
        ref={panelRef}
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        style={{ maxWidth }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.7rem" }}>
          <strong id={titleId} style={{ fontSize: "1.05rem", flex: 1 }}>{title}</strong>
          <button type="button" className="btn btn-ghost btn-icon" onClick={onClose} aria-label={t("close")} title={t("close")}>
            <X size={18} aria-hidden="true" />
          </button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}
