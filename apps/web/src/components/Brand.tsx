import { isValidElement, useMemo, useState, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
import { Check, Copy, Moon, Sun } from "lucide-react";
import { useI18n } from "../i18n";
import { copyText } from "../lib/clipboard";

/** Official KAI character avatar (assets/brand/kai-avatar.png). */
export function Avatar({ size = 36, className = "" }: { size?: number; className?: string }) {
  return (
    <span className={`msg-avatar ${className}`} style={{ width: size, height: size }} aria-hidden="true">
      <img src="/brand/kai-avatar-256.png" alt="" />
    </span>
  );
}

/** Geometric KAI mark: hexagon frame + cyan "K" cut. Vector, theme-aware. */
export function KaiMark({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="kaigrad" x1="4" y1="4" x2="60" y2="60" gradientUnits="userSpaceOnUse">
          <stop stopColor="#22d3ee" />
          <stop offset="1" stopColor="#3b82f6" />
        </linearGradient>
      </defs>
      <path d="M32 3 57 17.5v29L32 61 7 46.5v-29L32 3Z" stroke="url(#kaigrad)" strokeWidth="3.2" fill="rgba(34,211,238,0.06)" />
      <path d="M23 19v26M23 32l15-13M27.5 27.5 40 45" stroke="url(#kaigrad)" strokeWidth="4.6" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="46" cy="19" r="3" fill="#22d3ee" />
    </svg>
  );
}

function textOf(node: ReactNode): string {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textOf).join("");
  if (isValidElement(node)) return textOf((node.props as { children?: ReactNode }).children);
  return "";
}

/** كتلة كود مع زر نسخ حقيقي، تبقى LTR داخل الواجهة العربية. */
function CodePre({ children }: { children?: ReactNode }) {
  const { t } = useI18n();
  const [state, setState] = useState<"idle" | "ok" | "err">("idle");
  const text = useMemo(() => textOf(children), [children]);

  const copy = async () => {
    const ok = await copyText(text);
    setState(ok ? "ok" : "err");
    window.setTimeout(() => setState("idle"), 1600);
  };

  return (
    <div className="code-block">
      <button
        type="button"
        className="code-copy"
        onClick={copy}
        aria-label={t("copyCode")}
        title={state === "ok" ? t("codeCopied") : state === "err" ? t("copyFailed") : t("copyCode")}
      >
        {state === "ok" ? <Check size={12} aria-hidden="true" style={{ verticalAlign: "-2px", marginInlineEnd: 3 }} /> : <Copy size={12} aria-hidden="true" style={{ verticalAlign: "-2px", marginInlineEnd: 3 }} />}
        {state === "ok" ? t("codeCopied") : state === "err" ? t("copyFailed") : t("copyCode")}
      </button>
      <pre>{children}</pre>
    </div>
  );
}

export function Markdown({ content }: { content: string }) {
  return (
    <div className="markdown" dir="auto">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeHighlight, { detect: false, ignoreMissing: true }]]}
        components={{ pre: ({ children }) => <CodePre>{children}</CodePre> }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}

export function ThemeToggle({ theme, onToggle }: { theme: "dark" | "light"; onToggle: () => void }) {
  const { t } = useI18n();
  return (
    <button type="button" className="btn btn-ghost btn-icon" onClick={onToggle} aria-label={t("theme")} title={t("theme")}>
      {theme === "dark" ? <Sun size={17} aria-hidden="true" /> : <Moon size={17} aria-hidden="true" />}
    </button>
  );
}
