import { useCallback, useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import {
  AlertCircle, AlertTriangle, Archive, ArrowDown, Bot, Check, CheckCircle2, ChevronDown, ChevronUp, Copy, CornerDownRight,
  FileText, FolderTree, GitBranch, GraduationCap, Images, Info, Loader2, PanelRight, Paperclip, Play, RotateCcw, Send,
  ShieldAlert, ShieldCheck, Sparkles, Square, Trash2, WifiOff, Wrench, X, XCircle, Code2,
} from "lucide-react";
import { useI18n } from "../i18n";
import type {
  ApprovalRequest, EvidenceState, LiveTool, RouteChangedNotice, SessionExportFormat, TurnReceipt, UIMessage, UsageInfo,
} from "../types";
import { routeClassLabel } from "../lib/routing";
import {
  evidenceKindLabel, evidenceStatusHintKey, evidenceStatusLabelKey, formatEvidenceTimestamp,
} from "../lib/evidence";
import { downloadSessionExport } from "../lib/sessionExport";
import type { QueuedPrompt } from "../lib/chatStore";
import { Markdown } from "./Brand";
import { copyText } from "../lib/clipboard";

export interface LiveState {
  sessionId: string | null;
  content: string;
  tools: LiveTool[];
  error: string;
  status: "idle" | "thinking" | "tool" | "done" | "error";
  usage: UsageInfo | null;
}

interface Props {
  messages: UIMessage[];
  live: LiveState;
  connected: boolean;
  /** عند انقطاع الشبكة: يبقى الإدخال محفوظاً لكن يُعطَّل الإرسال برسالة واضحة. */
  offline?: boolean;
  running: boolean;
  approvals: ApprovalRequest[];
  agentMode: boolean;
  statusText: string;
  loading?: boolean;
  onSend: (text: string) => boolean | void;
  onStop: () => void;
  onRetry: () => void;
  onApproval: (id: string, approved: boolean) => void;
  onAttach: (file: File) => Promise<string | void>;
  onToggleAgent: () => void;
  onSuggestion: (text: string) => void;
  /** مسودة محفوظة لهذه المحادثة تُستعاد عند العودة إليها. */
  draft?: string;
  /** معرّف نطاق المسودة/الطابور (s:<sessionId> أو new). */
  scopeKey?: string;
  onDraftChange?: (text: string) => void;
  /** رسائل مصطفة محفوظة لكل محادثة. */
  queue?: QueuedPrompt[];
  queuePaused?: boolean;
  onEnqueue?: (text: string) => void;
  onRemoveQueued?: (id: string) => void;
  onSendQueued?: (id: string) => void;
  onResumeQueue?: () => void;
  /** آخر حدث route_changed من الخادم لهذه المحادثة. */
  routeNotice?: RouteChangedNotice | null;
  /** حالة الدليل للتشغيل الحالي من أحداث evidence/done. */
  evidence?: EvidenceState | null;
  /** معرّف الجلسة الحالية لتصديرها (null/undefined في محادثة جديدة بلا جلسة). */
  sessionId?: string | null;
  /** صف أدوات الإدخال العلوي: البوت/النموذج/وضع الوكيل (يوفّره App). */
  composerTop?: ReactNode;
  /** فتح لوحة معاينات الجلسة النشطة. */
  onOpenPreviews?: () => void;
  /** فتح/إغلاق لوحة تفاصيل الجلسة. */
  onToggleDetails?: () => void;
  detailsOpen?: boolean;
  /** موضوع مؤرشف: يبقى العرض للقراءة فقط ويُعطَّل الإرسال. */
  readOnly?: boolean;
  /** إيصالات المحاولات الحقيقية للجلسة/الموضوع. */
  receipts?: TurnReceipt[];
}

/** نص التكلفة عند وصول حقول التكلفة فقط؛ لا يخترع صفراً ولا يعرض شيئاً للرسائل القديمة. */
function costText(usage: UsageInfo | null | undefined, t: (key: "costEstimated" | "costUnknown") => string): string | null {
  if (!usage) return null;
  const hasCostFields = Object.prototype.hasOwnProperty.call(usage, "cost_known")
    || Object.prototype.hasOwnProperty.call(usage, "cost_usd");
  if (!hasCostFields) return null;
  if (usage.cost_known === true && typeof usage.cost_usd === "number" && Number.isFinite(usage.cost_usd)) {
    return `${t("costEstimated")}: $${usage.cost_usd.toFixed(4)}`;
  }
  return t("costUnknown");
}

function ToolChip({ name, args, status, output, error }: {
  name: string; args?: Record<string, unknown>; status: "running" | "ok" | "error" | "denied"; output?: string; error?: string;
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const badge =
    status === "running" ? "badge-accent" : status === "ok" ? "badge-ok" : status === "denied" ? "badge-warn" : "badge-danger";
  const statusLabel = status === "running" ? t("running") : status === "ok" ? t("completed") : status === "denied" ? t("rejected") : t("failedStatus");
  const hasDetails = Boolean((args && Object.keys(args).length > 0) || output || error);
  return (
    <div className={`tool-chip status-${status}`}>
      <Wrench size={14} color="var(--accent)" aria-hidden="true" />
      <span className="name">{name}</span>
      <span className={`badge ${badge}`}>
        {status === "running" && <span className="spinner" style={{ width: 10, height: 10, borderWidth: 1.5 }} aria-hidden="true" />}
        {statusLabel}
      </span>
      {hasDetails && (
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          style={{ marginInlineStart: "auto" }}
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          {open ? t("hideDetails") : t("showDetails")}
        </button>
      )}
      {open && (
        <>
          {args && Object.keys(args).length > 0 && <pre>{JSON.stringify(args, null, 2)}</pre>}
          {output && <pre>{output.length > 4000 ? output.slice(0, 4000) + "…" : output}</pre>}
          {error && <pre style={{ color: "var(--danger)" }}>{error}</pre>}
        </>
      )}
    </div>
  );
}

function ApprovalCard({ req, onApproval }: { req: ApprovalRequest; onApproval: (id: string, ok: boolean) => void }) {
  const { t } = useI18n();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.focus({ preventScroll: false });
  }, []);
  return (
    <div className="approval-card fade-in" role="alertdialog" aria-label={t("approvalNeeded")} ref={ref} tabIndex={-1}>
      <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", fontWeight: 700, flexWrap: "wrap" }}>
        <ShieldAlert size={18} color="var(--warn)" aria-hidden="true" />
        {t("approvalModalTitle")}
        <span className="badge badge-warn">{req.level}</span>
      </div>
      <div style={{ fontSize: "0.85rem", color: "var(--text-muted)", margin: "0.35rem 0" }}>{t("approvalHint")}</div>
      <div style={{ fontSize: "0.84rem", marginBottom: "0.55rem" }}>
        <span className="code-ltr" style={{ color: "var(--accent)", fontWeight: 700 }}>{req.tool}</span>
        {req.summary && req.summary !== req.tool && (
          <div style={{ color: "var(--text-muted)", fontSize: "0.78rem", marginTop: "0.2rem" }}>{req.summary}</div>
        )}
        <pre style={{ direction: "ltr", textAlign: "left", background: "var(--bg-input)", border: "1px solid var(--border)", borderRadius: "0.5rem", padding: "0.5rem 0.65rem", fontSize: "0.76rem", overflowX: "auto", margin: "0.4rem 0 0.6rem" }}>
          {JSON.stringify(req.arguments, null, 2)}
        </pre>
      </div>
      <div style={{ display: "flex", gap: "0.5rem" }}>
        <button type="button" className="btn btn-primary btn-sm" onClick={() => onApproval(req.id, true)}>
          <Check size={15} aria-hidden="true" /> {t("approve")}
        </button>
        <button type="button" className="btn btn-danger btn-sm" onClick={() => onApproval(req.id, false)}>
          <X size={15} aria-hidden="true" /> {t("reject")}
        </button>
      </div>
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const { t } = useI18n();
  const [state, setState] = useState<"idle" | "ok" | "err">("idle");
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  return (
    <button
      type="button"
      className="btn btn-ghost btn-sm"
      title={t("copy")}
      onClick={async () => {
        const ok = await copyText(text);
        setState(ok ? "ok" : "err");
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => setState("idle"), 1400);
      }}
    >
      {state === "ok" ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
      <span aria-live="polite">{state === "ok" ? t("copied") : state === "err" ? t("copyFailed") : t("copy")}</span>
    </button>
  );
}

function EvidenceBlock({ evidence }: { evidence: EvidenceState }) {
  const { t, lang } = useI18n();
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const entries = evidence.entries || [];
  const label = t(evidenceStatusLabelKey(evidence.status));
  const hint = t(evidenceStatusHintKey(evidence.status));
  const StatusIcon = evidence.status === "verified"
    ? ShieldCheck
    : evidence.status === "reported_done"
      ? AlertTriangle
      : Info;

  return (
    <div className="evidence-block">
      <button
        type="button"
        className="evidence-toggle"
        aria-expanded={open}
        aria-controls={panelId}
        title={hint}
        onClick={() => setOpen((value) => !value)}
      >
        <span
          className={`evidence-badge evidence-${evidence.status}`}
          role="status"
          aria-live="polite"
          title={hint}
        >
          <StatusIcon size={16} aria-hidden="true" />
          <span className="evidence-badge-label">{label}</span>
          <span className="evidence-count">{t("evidenceCountLabel")}: {entries.length}</span>
        </span>
        {evidence.status === "reported_done" && (
          <span className="evidence-hint">{t("evidenceNotVerifiedHint")}</span>
        )}
        <span className="evidence-chevron" aria-hidden="true">
          {open ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
          <span className="sr-only">{open ? t("evidenceHide") : t("evidenceShow")}</span>
        </span>
      </button>

      {open && (
        <div id={panelId} className="evidence-panel" role="region" aria-label={t("evidenceListLabel")}>
          {entries.length === 0 ? (
            <p className="evidence-empty">{t("evidenceEmpty")}</p>
          ) : (
            <ul className="evidence-list" aria-label={t("evidenceListLabel")}>
              {entries.map((entry, index) => {
                const time = formatEvidenceTimestamp(entry.ts, lang);
                return (
                  <li key={`${index}-${entry.source}-${String(entry.ts)}`} className="evidence-item">
                    <span className={`badge ${entry.ok ? "badge-ok" : "badge-danger"} evidence-result`}>
                      {entry.ok ? <CheckCircle2 size={16} aria-hidden="true" /> : <XCircle size={16} aria-hidden="true" />}
                      {entry.ok ? t("evidenceOk") : t("evidenceFailed")}
                    </span>
                    <div className="evidence-item-body">
                      <div className="evidence-item-head">
                        <span className="evidence-kind">{evidenceKindLabel(entry.kind, t)}</span>
                        <bdi className="mono evidence-source" dir="ltr">{entry.source || "—"}</bdi>
                        {time && <time className="evidence-time">{time}</time>}
                      </div>
                      <p className="evidence-detail" dir="auto">{entry.detail || "—"}</p>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

function LoadingMessages() {
  const { t } = useI18n();
  return (
    <div className="chat-inner" role="status" aria-live="polite" aria-busy="true">
      <span className="sr-only">{t("loading")}</span>
      <div className="msg-row user" aria-hidden="true" style={{ justifyContent: "flex-end" }}>
        <div className="skeleton" style={{ width: "34%", height: 42, borderRadius: "1rem" }} />
      </div>
      {[0, 1].map((i) => (
        <div key={i} className="msg-row" aria-hidden="true">
          <div className="skeleton" style={{ width: 36, height: 36, borderRadius: "50%", flexShrink: 0 }} />
          <div style={{ flex: 1, display: "grid", gap: "0.5rem" }}>
            <div className="skeleton skeleton-line" style={{ width: "82%" }} />
            <div className="skeleton skeleton-line" style={{ width: i === 0 ? "64%" : "48%" }} />
          </div>
        </div>
      ))}
    </div>
  );
}

export default function ChatView(props: Props) {
  const { t } = useI18n();
  const { messages, live, running, approvals, agentMode } = props;
  const offline = Boolean(props.offline);
  const readOnly = Boolean(props.readOnly);
  const [text, setText] = useState(() => props.draft ?? "");
  const [attaching, setAttaching] = useState(false);
  const [exporting, setExporting] = useState<SessionExportFormat | null>(null);
  const [exportFeedback, setExportFeedback] = useState<{ ok: boolean; message: string } | null>(null);
  const exportRequestRef = useRef(0);
  const [atBottom, setAtBottom] = useState(true);
  const taRef = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const atBottomRef = useRef(true);
  const textRef = useRef(text);
  textRef.current = text;
  const scope = props.scopeKey ?? "";
  const queue = props.queue ?? [];
  /** Enter ضُغط قبل معرفة حالة الانشغال: نحفظه لهذه المحادثة وبهذه الكلمات حتى تتضح الحالة. */
  const heldEnterRef = useRef<{ scope: string; text: string } | null>(null);

  const updateText = useCallback((value: string) => {
    setText(value);
    textRef.current = value;
    props.onDraftChange?.(value);
  }, [props.onDraftChange]);

  // تبديل المحادثة: استعادة مسودتها وإسقاط أي Enter معلق من المحادثة السابقة
  useEffect(() => {
    heldEnterRef.current = null;
    setText(props.draft ?? "");
    textRef.current = props.draft ?? "";
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.scopeKey]);

  // إعادة ضبط حالة التصدير عند تغيّر الجلسة أو نطاق المحادثة
  useEffect(() => {
    exportRequestRef.current += 1;
    setExporting(null);
    setExportFeedback(null);
  }, [props.sessionId, props.scopeKey]);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = "smooth") => {
    atBottomRef.current = true;
    setAtBottom(true);
    const el = scrollRef.current;
    if (el && typeof el.scrollTo === "function") {
      try { el.scrollTo({ top: el.scrollHeight, behavior }); } catch { endRef.current?.scrollIntoView({ block: "end" }); }
    } else {
      endRef.current?.scrollIntoView({ block: "end" });
    }
  }, []);

  const onScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    atBottomRef.current = near;
    setAtBottom(near);
  }, []);

  useEffect(() => {
    if (atBottomRef.current) scrollToBottom(messages.length <= 1 ? "auto" : "smooth");
  }, [messages, live.content, live.tools.length, live.status, approvals.length, scrollToBottom]);

  useEffect(() => {
    const ta = taRef.current;
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = Math.min(ta.scrollHeight, 190) + "px";
  }, [text]);

  const showLive = running || Boolean(live.content) || live.tools.length > 0 || Boolean(live.error);
  const suggestions = useMemo(() => [
    { icon: <FolderTree size={18} aria-hidden="true" />, label: t("suggestion1") },
    { icon: <Code2 size={18} aria-hidden="true" />, label: t("suggestion2") },
    { icon: <GraduationCap size={18} aria-hidden="true" />, label: t("suggestion3") },
  ], [t]);

  const submit = () => {
    const value = text.trim();
    if (!value) return;
    if (offline || readOnly) return;
    // حالة الانشغال معروفة: لا نُسقط الكلمات، بل نصطفّها للدور التالي
    if (running) {
      if (props.connected && props.onEnqueue) {
        props.onEnqueue(value);
        updateText("");
        scrollToBottom();
      }
      return;
    }
    // حالة الانشغال/الاتصال غير معروفة بعد: احتفظ بـ Enter مؤقتاً بدل الإرسال أو الفقدان
    if (props.loading || !props.connected) {
      heldEnterRef.current = { scope, text: value };
      return;
    }
    const accepted = props.onSend(value);
    if (accepted !== false) {
      updateText("");
      scrollToBottom();
    }
  };

  // يُنفَّذ Enter المعلق بعد أن تصبح حالة الانشغال/الاتصال معروفة، أو يُسقط إن تغيرت الكلمات/المحادثة
  useEffect(() => {
    const held = heldEnterRef.current;
    if (!held) return;
    if (offline || readOnly) { heldEnterRef.current = null; return; }
    const stillMeant = held.scope === scope && held.text === textRef.current.trim();
    if (!stillMeant) {
      heldEnterRef.current = null;
      return;
    }
    if (props.loading || !props.connected) return; // ما زالت الحالة غير معروفة: ننتظر
    heldEnterRef.current = null;
    if (running) {
      if (props.onEnqueue) {
        props.onEnqueue(held.text);
        updateText("");
      }
      return;
    }
    const accepted = props.onSend(held.text);
    if (accepted !== false) updateText("");
  });

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    // احترام تكوين IME للنص العربي: لا نرسل أثناء التكوين
    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
    if (e.key === "Escape" && running) {
      e.preventDefault();
      heldEnterRef.current = null;
      props.onStop();
      return;
    }
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };

  const pickFile = async (file: File | undefined) => {
    if (!file || attaching) return;
    setAttaching(true);
    try {
      const snippet = await props.onAttach(file);
      if (snippet) updateText((textRef.current ? textRef.current + "\n" : "") + snippet);
      taRef.current?.focus();
    } finally {
      setAttaching(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const lastAssistantId = useMemo(() => {
    for (let index = messages.length - 1; index >= 0; index -= 1) {
      if (messages[index].role === "assistant") return messages[index].id;
    }
    return null;
  }, [messages]);

  const hasSession = Boolean(props.sessionId);
  const canExport = hasSession && messages.length > 0;
  const exportHint = !hasSession
    ? t("exportNoSessionHint")
    : messages.length === 0
      ? t("exportNoMessagesHint")
      : "";
  const showExportBar = hasSession || messages.length > 0;

  const exportConversation = async (format: SessionExportFormat) => {
    if (!canExport || exporting !== null || !props.sessionId) return;
    const requestId = ++exportRequestRef.current;
    setExporting(format);
    setExportFeedback(null);
    try {
      await downloadSessionExport(props.sessionId, format);
      if (requestId !== exportRequestRef.current) return;
      setExportFeedback({
        ok: true,
        message: format === "json" ? t("exportSuccessJson") : t("exportSuccessMarkdown"),
      });
    } catch (error) {
      if (requestId !== exportRequestRef.current) return;
      setExportFeedback({
        ok: false,
        message: `${t("exportFailed")}: ${(error as Error).message || t("errorOccurred")}`,
      });
    } finally {
      if (requestId === exportRequestRef.current) setExporting(null);
    }
  };

  return (
    <div className="chat-area">
      {showExportBar && (
        <div className="chat-export-bar">
          <div className="chat-export-actions" role="group" aria-label={t("exportActionsLabel")}>
            {props.onToggleDetails && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={props.onToggleDetails}
                aria-label={props.detailsOpen ? t("detailsClose") : t("detailsOpen")}
                aria-pressed={Boolean(props.detailsOpen)}
                title={t("detailsPanel")}
              >
                <PanelRight size={16} aria-hidden="true" /> {t("detailsPanel")}
              </button>
            )}
            {props.onOpenPreviews && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={props.onOpenPreviews}
                aria-label={t("previews")}
                title={t("previews")}
              >
                <Images size={16} aria-hidden="true" /> {t("previews")}
              </button>
            )}
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => { void exportConversation("markdown"); }}
              disabled={!canExport || exporting !== null}
              aria-busy={exporting === "markdown"}
              aria-label={t("exportMarkdown")}
              title={canExport ? t("exportMarkdown") : exportHint}
            >
              {exporting === "markdown"
                ? <Loader2 size={16} className="spin" aria-hidden="true" />
                : <FileText size={16} aria-hidden="true" />}
              {exporting === "markdown" ? t("exportingMarkdown") : t("exportMarkdown")}
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => { void exportConversation("json"); }}
              disabled={!canExport || exporting !== null}
              aria-busy={exporting === "json"}
              aria-label={t("exportJson")}
              title={canExport ? t("exportJson") : exportHint}
            >
              {exporting === "json"
                ? <Loader2 size={16} className="spin" aria-hidden="true" />
                : <Code2 size={16} aria-hidden="true" />}
              {exporting === "json" ? t("exportingJson") : t("exportJson")}
            </button>
          </div>
          {exportFeedback && (
            <span
              className={`chat-export-feedback ${exportFeedback.ok ? "ok" : "error"}`}
              role={exportFeedback.ok ? "status" : "alert"}
              aria-live="polite"
            >
              {exportFeedback.message}
            </span>
          )}
          {!exportFeedback && exportHint && <span className="chat-export-hint">{exportHint}</span>}
        </div>
      )}

      <div className="chat-scroll" ref={scrollRef} onScroll={onScroll}>
        {props.loading ? (
          <LoadingMessages />
        ) : messages.length === 0 && !showLive ? (
          <div className="welcome">
            <div className="welcome-avatar"><img src="/brand/kai-avatar.png" alt="KAI" /></div>
            <h1 className="welcome-title">{t("welcomeTitle")}</h1>
            <p className="welcome-sub">{t("welcomeSubtitle")}</p>
            <div className="suggestion-grid">
              {suggestions.map((s) => (
                <button key={s.label} type="button" className="suggestion" disabled={!props.connected || offline || readOnly || running} onClick={() => props.onSuggestion(s.label)}>
                  {s.icon}
                  <span>{s.label}</span>
                </button>
              ))}
            </div>
            <div className="welcome-foot">
              <Sparkles size={13} aria-hidden="true" /> {t("welcomeFooter")}
            </div>
          </div>
        ) : (
          <div className="chat-inner" role="log" aria-label={t("sessionTitle")} aria-live="off">
            {(props.receipts || []).length > 0 && (
              <section className="activity-receipts" aria-label={t("detailsReceipts")}>
                <div className="activity-section-label"><FileText size={13} aria-hidden="true" /> {t("detailsReceipts")}</div>
                <ul>
                  {(props.receipts || []).slice(-5).map((receipt) => (
                    <li key={`${receipt.id}-${receipt.attempt ?? "x"}`} className={`activity-receipt status-${String(receipt.status || "unknown").toLowerCase()}`}>
                      <span className="badge mono" dir="ltr">{t("activityReceiptAttempt")} #{receipt.attempt ?? receipt.id}</span>
                      <span className="badge">{receipt.status || "—"}</span>
                      {receipt.error && <span className="activity-receipt-error" dir="auto">{receipt.error}</span>}
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {messages.map((m) => (
              <div key={m.id} className={`msg-row ${m.role === "user" ? "user" : ""}`}>
                {m.role === "user" ? (
                  <div className="msg-user-col">
                    <div className="msg-user-bubble" dir="auto">{m.content}</div>
                    {m.automatic && (
                      <span className="badge badge-warn" title={t("automaticMessage")}>
                        <Bot size={11} aria-hidden="true" /> {t("automaticMessage")}
                      </span>
                    )}
                  </div>
                ) : (
                  <>
                    <div className="msg-assistant">
                      {(m.toolCalls?.length ?? 0) > 0 && (
                        <div className="activity-timeline" role="region" aria-label={t("activityTimeline")}>
                          <div className="activity-line">
                            <Wrench size={13} aria-hidden="true" /> {t("activityToolCall")}
                          </div>
                          <div className="activity-items">
                            {m.toolCalls!.map((tc) => {
                              const res = m.toolResults?.find((r) => r.id === tc.id);
                              return (
                                <ToolChip
                                  key={tc.id}
                                  name={tc.name}
                                  args={tc.arguments}
                                  status={res ? (res.ok ? "ok" : "error") : "ok"}
                                  output={res?.output}
                                  error={res?.error}
                                />
                              );
                            })}
                          </div>
                        </div>
                      )}
                      {m.content && <Markdown content={m.content} />}
                      {m.content && (() => {
                        const cost = costText(m.usage, t);
                        return (
                          <div className="msg-meta">
                            <div className="msg-actions">
                              <CopyButton text={m.content} />
                            </div>
                            {m.usage && (m.usage.total_tokens > 0 || cost) && (
                              <span className="msg-usage">
                                {m.usage.total_tokens > 0 && (
                                  <span style={{ fontSize: "0.72rem", color: "var(--text-faint)" }}>
                                    {m.usage.total_tokens} {t("tokens")}
                                  </span>
                                )}
                                {cost && <span className="msg-cost">{cost}</span>}
                              </span>
                            )}
                          </div>
                        );
                      })()}
                      {m.id === lastAssistantId && !showLive && props.evidence && (
                        <EvidenceBlock evidence={props.evidence} />
                      )}
                    </div>
                  </>
                )}
              </div>
            ))}

            {showLive && (
              <div className="msg-row">
                <div className="msg-assistant">
                  {(running || live.tools.length > 0 || live.content) && (
                    <div className="activity-progress-label" role="status">
                      <Sparkles size={13} aria-hidden="true" /> {t("activityProgress")}
                    </div>
                  )}
                  {live.tools.length > 0 && (
                    <div className="activity-timeline live-activity" role="region" aria-label={t("activityTimeline")}>
                      <div className="activity-line"><Wrench size={13} aria-hidden="true" /> {t("activityToolCall")}</div>
                      <div className="activity-items">
                        {live.tools.map((tool) => (
                          <ToolChip key={tool.id} name={tool.name} args={tool.arguments} status={tool.status} output={tool.output} error={tool.error} />
                        ))}
                      </div>
                    </div>
                  )}
                  {live.content && <Markdown content={live.content} />}
                  {running && live.content && (
                    <div style={{ display: "flex", alignItems: "center", gap: "0.45rem", color: "var(--text-faint)", fontSize: "0.76rem", marginTop: "0.3rem" }} aria-live="polite">
                      <span className="status-dot busy" aria-hidden="true" /> {t("writing")}
                    </div>
                  )}
                  {!live.content && running && live.tools.length === 0 && (
                    <div style={{ display: "flex", alignItems: "center", gap: "0.55rem", color: "var(--text-muted)", fontSize: "0.9rem" }} aria-live="polite">
                      <span className="status-dot busy" aria-hidden="true" /> {t("thinking")}
                    </div>
                  )}
                  {(() => {
                    const cost = costText(live.usage, t);
                    const tokens = live.usage && live.usage.total_tokens > 0 ? live.usage.total_tokens : null;
                    if (!cost && !tokens) return null;
                    return (
                      <div className="msg-meta live-meta" role="status" aria-live="polite">
                        <span className="msg-usage">
                          {tokens !== null && (
                            <span style={{ fontSize: "0.72rem", color: "var(--text-faint)" }}>
                              {tokens} {t("tokens")}
                            </span>
                          )}
                          {cost && <span className="msg-cost">{cost}</span>}
                        </span>
                      </div>
                    );
                  })()}
                  {live.error && (
                    <div className="msg-failed-action fade-in" role="alert">
                      <AlertCircle size={17} color="var(--danger)" aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ fontWeight: 700 }}>{t("errorOccurred")}</div>
                        <div style={{ color: "var(--text-muted)", overflowWrap: "anywhere" }}>{live.error}</div>
                      </div>
                      <button type="button" className="btn btn-sm" onClick={props.onRetry} disabled={!props.connected || offline || readOnly || running}>
                        <RotateCcw size={13} aria-hidden="true" /> {t("retry")}
                      </button>
                    </div>
                  )}
                  {props.evidence && <EvidenceBlock evidence={props.evidence} />}
                </div>
              </div>
            )}

            {approvals.length > 0 && (
              <section className="activity-approvals" aria-label={t("activityApproval")}>
                <div className="activity-line"><ShieldAlert size={13} aria-hidden="true" /> {t("activityApproval")}</div>
                {approvals.map((req) => (
                  <ApprovalCard key={req.id} req={req} onApproval={props.onApproval} />
                ))}
              </section>
            )}
            <div ref={endRef} />
          </div>
        )}
      </div>

      {!atBottom && !props.loading && (
        <button type="button" className="scroll-bottom-btn" onClick={() => scrollToBottom()}>
          <ArrowDown size={13} aria-hidden="true" /> {t("scrollToLatest")}
        </button>
      )}

      <div className="composer-wrap">
        {props.routeNotice && (
          <div
            className="route-notice"
            role="status"
            aria-live="polite"
            title={props.routeNotice.reason || undefined}
          >
            <GitBranch size={16} aria-hidden="true" />
            <span className="route-notice-text">
              {t("routeNoticePrefix")}{" "}
              <bdi className="mono route-notice-model" dir="ltr">
                {props.routeNotice.model || props.routeNotice.provider || "—"}
              </bdi>{" "}
              <span>({t("routeNoticeClass")} {routeClassLabel(props.routeNotice.task_class, t)})</span>
            </span>
          </div>
        )}
        {queue.length > 0 && (
          <div className="queue-panel" role="region" aria-label={t("queueTitle")}>
            <div className="queue-head">
              <span className="queue-title">
                <CornerDownRight size={14} aria-hidden="true" /> {t("queueTitle")} ({queue.length}
                {queue.some((q) => q.automatic) ? ` · ${queue.filter((q) => q.automatic).length} ${t("queuedAutomatic")}` : ""})
              </span>
              {props.queuePaused ? (
                <button type="button" className="btn btn-sm" onClick={props.onResumeQueue}>
                  <Play size={12} aria-hidden="true" /> {t("resumeQueue")}
                </button>
              ) : (
                <span className="queue-hint">{t("queuedHint")}</span>
              )}
            </div>
            {props.queuePaused && <div className="queue-note" role="status">{t("queuePausedNote")}</div>}
            <ul className="queue-list">
              {queue.map((item) => (
                <li key={item.id} className={`queue-item ${item.automatic ? "automatic" : ""}`}>
                  {item.automatic
                    ? <Bot size={14} aria-hidden="true" />
                    : <CornerDownRight size={14} aria-hidden="true" />}
                  <div className="queue-item-body">
                    <span className="queue-text" dir="auto" title={item.text}>{item.text}</span>
                    {item.automatic && <span className="queue-auto">{t("queueAutomaticNote")}</span>}
                  </div>
                  {!running && props.connected && !offline && !readOnly && props.onSendQueued && (
                    <button type="button" className="btn btn-ghost btn-icon btn-xs" onClick={() => props.onSendQueued?.(item.id)} aria-label={t("sendQueuedNow")} title={t("sendQueuedNow")}>
                      <Send size={13} aria-hidden="true" />
                    </button>
                  )}
                  <button type="button" className="btn btn-ghost btn-icon btn-xs" onClick={() => props.onRemoveQueued?.(item.id)} aria-label={t("removeFromQueue")} title={t("removeFromQueue")}>
                    <Trash2 size={13} aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        <div className="composer">
          <div className="composer-top">
            {props.composerTop ?? (
              <button
                type="button"
                className={`agent-toggle ${agentMode ? "on" : ""}`.trim()}
                onClick={() => props.onToggleAgent()}
                aria-pressed={agentMode}
                title={agentMode ? t("agentOn") : t("agentOff")}
              >
                <Sparkles size={14} aria-hidden="true" /> {agentMode ? t("agentMode") : t("agentOff")}
              </button>
            )}
          </div>
          <textarea
            ref={taRef}
            dir="auto"
            rows={1}
            value={text}
            onChange={(e) => updateText(e.target.value)}
            onKeyDown={onKeyDown}
            placeholder={t("inputPlaceholder")}
            aria-label={t("inputPlaceholder")}
            disabled={!props.connected || readOnly}
            readOnly={readOnly}
          />
          <div className="composer-bar">
            <input
              ref={fileRef}
              type="file"
              hidden
              onChange={(e) => pickFile(e.target.files?.[0])}
            />
            <button
              type="button"
              className="btn btn-ghost btn-icon composer-attach"
              title={t("attachHint")}
              aria-label={t("attach")}
              aria-busy={attaching}
              disabled={attaching || !props.connected || offline || readOnly}
              onClick={() => fileRef.current?.click()}
            >
              {attaching ? <Loader2 size={17} className="spin" aria-hidden="true" /> : <Paperclip size={17} aria-hidden="true" />}
            </button>
            <span className="composer-hint-inline">{t("attachHint")}</span>
            <div style={{ flex: 1 }} />
            {running ? (
              <button type="button" className="btn btn-danger btn-sm" onClick={() => { heldEnterRef.current = null; props.onStop(); }}>
                <Square size={14} aria-hidden="true" /> {t("stop")}
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-primary btn-sm composer-send"
                onClick={submit}
                disabled={!text.trim() || !props.connected || offline || readOnly}
                title={readOnly ? t("threadArchivedHint") : offline ? t("pwaOfflineSendBlocked") : undefined}
              >
                <Send size={15} aria-hidden="true" /> {t("send")}
              </button>
            )}
          </div>
        </div>
        {readOnly ? (
          <p className="composer-hint archived-composer-hint" role="status">
            <Archive size={13} aria-hidden="true" /> {t("threadArchivedHint")}
          </p>
        ) : offline ? (
          <p className="composer-hint offline-composer-hint" role="status">
            <WifiOff size={13} aria-hidden="true" /> {t("pwaOfflineSendBlocked")}
          </p>
        ) : !props.connected && (
          <p className="composer-hint" role="status">{t("reconnecting")}</p>
        )}
      </div>
    </div>
  );
}
