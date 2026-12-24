import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  Archive, BookOpen, Clock, Cpu, FileText, Images, ShieldCheck, Wrench, X,
} from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type {
  BotThread, EvidenceState, SessionInfo, SessionPreview, TurnReceipt, UsageInfo,
} from "../types";
import { formatPreviewTime } from "../lib/previews";
import { evidenceStatusLabelKey } from "../lib/evidence";
import { isThreadArchived, normalizeThreadState, threadStateKey, threadStateTone } from "../lib/workspace";
import { Spinner } from "./ui";

interface Props {
  open: boolean;
  onClose: () => void;
  thread: BotThread | null;
  session: SessionInfo | null;
  sessionId: string | null;
  modelLabel: string;
  toolsUsed: string[];
  evidence: EvidenceState | null;
  usage: UsageInfo | null;
  receipts: TurnReceipt[];
  previewRefreshKey?: number;
  onOpenPreviews?: () => void;
}

export default function DetailsPanel({
  open, onClose, thread, session, sessionId, modelLabel, toolsUsed, evidence, usage, receipts,
  previewRefreshKey = 0, onOpenPreviews,
}: Props) {
  const { t, lang } = useI18n();
  const uid = useId();
  const tRef = useRef(t);
  tRef.current = t;
  const reqRef = useRef(0);
  const [previews, setPreviews] = useState<SessionPreview[]>([]);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState("");

  const loadPreviews = useCallback(async () => {
    if (!open || !sessionId) {
      reqRef.current += 1;
      setPreviews([]);
      setPreviewLoading(false);
      setPreviewError("");
      return;
    }
    const requestId = ++reqRef.current;
    setPreviewLoading(true);
    setPreviewError("");
    try {
      if (typeof api.sessionPreviews !== "function") throw new Error(tRef.current("errorOccurred"));
      const res = await api.sessionPreviews(sessionId);
      if (requestId !== reqRef.current) return;
      setPreviews(Array.isArray(res?.previews) ? res.previews : []);
    } catch (error) {
      if (requestId !== reqRef.current) return;
      setPreviewError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === reqRef.current) setPreviewLoading(false);
    }
  }, [open, sessionId]);

  useEffect(() => {
    void loadPreviews();
    return () => { reqRef.current += 1; };
  }, [loadPreviews, previewRefreshKey]);

  if (!open) return null;

  const state = thread ? normalizeThreadState(thread.state, isThreadArchived(thread)) : null;
  const threadTitle = thread?.title || t("threadUntitled");
  const modelText = modelLabel || "—";
  const toolList = Array.from(new Set(toolsUsed.filter(Boolean)));
  const receiptList = Array.isArray(receipts) ? receipts.slice(0, 10) : [];

  return (
    <aside className="details-panel" aria-label={t("detailsPanel")} id={`${uid}-details`}>
      <div className="details-head">
        <h2 className="details-title">{t("detailsPanel")}</h2>
        <button
          type="button"
          className="btn btn-ghost btn-icon btn-sm"
          onClick={onClose}
          aria-label={t("detailsClose")}
          title={t("detailsClose")}
        >
          <X size={16} aria-hidden="true" />
        </button>
      </div>
      <div className="details-scroll">
        <section className="details-section" aria-labelledby={`${uid}-topic`}>
          <h3 id={`${uid}-topic`} className="details-section-title">
            <BookOpen size={15} aria-hidden="true" /> {t("detailsTopic")}
          </h3>
          {thread ? (
            <>
              <p className="details-value" dir="auto">{threadTitle}</p>
              <div className="details-badges">
                {state && (
                  <span className={`badge ${threadStateTone(state)}`.trim()}>
                    {state === "archived" && <Archive size={12} aria-hidden="true" />}
                    {t(threadStateKey(state))}
                  </span>
                )}
                <span className="badge mono" dir="ltr">#{thread.id}</span>
              </div>
              {thread.session_id && (
                <p className="details-meta">{t("detailsSession")}: <bdi className="mono" dir="ltr">{thread.session_id}</bdi></p>
              )}
            </>
          ) : (
            <p className="details-empty">{t("detailsNoTopic")}</p>
          )}
        </section>

        <section className="details-section" aria-labelledby={`${uid}-session`}>
          <h3 id={`${uid}-session`} className="details-section-title">
            <FileText size={15} aria-hidden="true" /> {t("detailsSession")}
          </h3>
          {sessionId ? (
            <>
              <p className="details-value" dir="auto">{session?.title || thread?.title || sessionId}</p>
              <p className="details-meta mono" dir="ltr">{sessionId}</p>
              {typeof session?.message_count === "number" && (
                <p className="details-meta">{session.message_count} {t("sessionsCount")}</p>
              )}
            </>
          ) : (
            <p className="details-empty">{t("detailsNoSession")}</p>
          )}
        </section>

        <section className="details-section" aria-labelledby={`${uid}-model`}>
          <h3 id={`${uid}-model`} className="details-section-title">
            <Cpu size={15} aria-hidden="true" /> {t("detailsModel")}
          </h3>
          <p className="details-value mono" dir="ltr">{modelText}</p>
          {usage && (
            <p className="details-meta">
              {t("tokens")}: <bdi className="mono" dir="ltr">{usage.total_tokens}</bdi>
            </p>
          )}
        </section>

        <section className="details-section" aria-labelledby={`${uid}-tools`}>
          <h3 id={`${uid}-tools`} className="details-section-title">
            <Wrench size={15} aria-hidden="true" /> {t("detailsTools")}
          </h3>
          {toolList.length === 0 ? (
            <p className="details-empty">{t("detailsNoTools")}</p>
          ) : (
            <div className="details-badges">
              {toolList.map((tool) => <span key={tool} className="badge mono" dir="ltr">{tool}</span>)}
            </div>
          )}
        </section>

        <section className="details-section" aria-labelledby={`${uid}-evidence`}>
          <h3 id={`${uid}-evidence`} className="details-section-title">
            <ShieldCheck size={15} aria-hidden="true" /> {t("detailsEvidence")}
          </h3>
          {evidence ? (
            <div className="details-badges">
              <span className="badge badge-accent">{t(evidenceStatusLabelKey(evidence.status))}</span>
              <span className="badge">{evidence.entries.length}</span>
            </div>
          ) : (
            <p className="details-empty">{t("detailsNoEvidence")}</p>
          )}
        </section>

        <section className="details-section" aria-labelledby={`${uid}-receipts`}>
          <h3 id={`${uid}-receipts`} className="details-section-title">
            <Clock size={15} aria-hidden="true" /> {t("detailsReceipts")}
          </h3>
          {receiptList.length === 0 ? (
            <p className="details-empty">{t("detailsNoReceipts")}</p>
          ) : (
            <ul className="details-receipt-list">
              {receiptList.map((receipt) => (
                <li key={`${receipt.id}-${receipt.attempt ?? "x"}`} className="details-receipt">
                  <div className="details-badges">
                    <span className="badge mono" dir="ltr">#{receipt.attempt ?? receipt.id}</span>
                    <span className="badge">{receipt.status || "—"}</span>
                  </div>
                  {receipt.error && <p className="details-meta" dir="auto">{receipt.error}</p>}
                  {receipt.created_at && (
                    <p className="details-meta">{formatPreviewTime(receipt.created_at, lang)}</p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="details-section" aria-labelledby={`${uid}-previews`}>
          <h3 id={`${uid}-previews`} className="details-section-title">
            <Images size={15} aria-hidden="true" /> {t("detailsPreviews")}
            <span className="badge">{previews.length}</span>
          </h3>
          {previewLoading ? (
            <p className="details-meta" role="status"><Spinner /> {t("previewsLoading")}</p>
          ) : previewError ? (
            <p className="details-empty" role="alert" dir="auto">{previewError}</p>
          ) : previews.length === 0 ? (
            <p className="details-empty">{t("detailsNoPreviews")}</p>
          ) : (
            <ul className="details-preview-list">
              {previews.slice(0, 5).map((preview) => (
                <li key={String(preview.id)}>
                  <span dir="auto">{preview.title || t("previewUntitled")}</span>
                  {preview.created_at && <span className="details-meta">{formatPreviewTime(preview.created_at, lang)}</span>}
                </li>
              ))}
            </ul>
          )}
          {onOpenPreviews && (
            <button type="button" className="btn btn-sm details-open-previews" onClick={onOpenPreviews}>
              <Images size={14} aria-hidden="true" /> {t("detailsOpenPreviews")}
            </button>
          )}
        </section>
      </div>
    </aside>
  );
}
