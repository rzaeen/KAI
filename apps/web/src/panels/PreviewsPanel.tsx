import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { AlertTriangle, Clock, Images, RefreshCw } from "lucide-react";
import { api, getToken } from "../api";
import { useI18n } from "../i18n";
import type { SessionPreview, SessionPreviewsResponse } from "../types";
import { formatPreviewTime, safePreviewMediaPath } from "../lib/previews";
import { ErrorState, Modal, SkeletonCards, Spinner } from "../components/ui";
import IconTile from "../components/IconTile";

interface NormalizedPreview {
  key: string;
  id: string;
  rawUrl: string;
  safePath: string | null;
  title: string;
  kind: string;
  createdAt: unknown;
}

function normalizePreview(raw: unknown, index: number): NormalizedPreview | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Partial<SessionPreview> & Record<string, unknown>;
  const rawUrl = typeof item.url === "string" ? item.url.trim() : "";
  const filename = typeof item.filename === "string" ? item.filename.trim() : "";
  const id = item.id !== undefined && item.id !== null && String(item.id).trim()
    ? String(item.id)
    : `preview-${index}`;
  const mediaPath = safePreviewMediaPath(rawUrl)
    || (filename ? safePreviewMediaPath(`/api/media/files/${encodeURIComponent(filename)}`) : null);
  return {
    key: id,
    id,
    rawUrl,
    safePath: mediaPath,
    title: typeof item.title === "string" ? item.title.trim() : "",
    kind: typeof item.kind === "string" && item.kind.trim() ? item.kind.trim() : "screenshot",
    createdAt: item.created_at,
  };
}

function useAuthorizedPreviewSrc(path: string): {
  src: string | null;
  loading: boolean;
  error: string;
} {
  const { t } = useI18n();
  const token = getToken();
  const authed = Boolean(token);
  const [src, setSrc] = useState<string | null>(authed ? null : path);
  const [loading, setLoading] = useState(authed);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;
    const controller = new AbortController();
    setError("");
    if (!authed) {
      setSrc(path);
      setLoading(false);
      return () => { cancelled = true; };
    }
    setSrc(null);
    setLoading(true);
    if (typeof api.mediaFileBlob !== "function") {
      setError(t("previewImageError"));
      setLoading(false);
      return () => { cancelled = true; };
    }
    api.mediaFileBlob(path, controller.signal)
      .then((blob) => {
        if (cancelled) return;
        if (typeof URL !== "undefined" && typeof URL.createObjectURL === "function") {
          objectUrl = URL.createObjectURL(blob);
          setSrc(objectUrl);
        } else {
          setSrc(path);
        }
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (cancelled || controller.signal.aborted) return;
        setError((err as Error).message || t("previewImageError"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
      controller.abort();
      if (objectUrl && typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(objectUrl);
    };
  }, [authed, path, t]);

  return { src, loading, error };
}

function SecurePreviewImage({
  path, alt, variant,
}: {
  path: string;
  alt: string;
  variant: "thumb" | "viewer";
}) {
  const { t } = useI18n();
  const { src, loading, error } = useAuthorizedPreviewSrc(path);
  const [loadFailed, setLoadFailed] = useState(false);

  useEffect(() => { setLoadFailed(false); }, [path]);

  if (loading) {
    return (
      <div className={`preview-image-state preview-image-state-${variant}`} role="status" aria-live="polite">
        <Spinner /> {t("previewImageLoading")}
      </div>
    );
  }
  if (error || loadFailed || !src) {
    return (
      <div className={`preview-image-state preview-image-error preview-image-state-${variant}`} role="alert">
        <AlertTriangle size={18} aria-hidden="true" />
        <span dir="auto">{error || t("previewImageError")}</span>
      </div>
    );
  }
  return (
    <img
      className={`preview-image preview-image-${variant}`}
      src={src}
      alt={alt}
      loading={variant === "thumb" ? "lazy" : "eager"}
      referrerPolicy="no-referrer"
      onError={() => setLoadFailed(true)}
    />
  );
}

export default function PreviewsPanel({
  sessionId,
  refreshKey = 0,
}: {
  sessionId: string | null;
  refreshKey?: number;
}) {
  const { t, lang } = useI18n();
  const uid = useId();
  const tRef = useRef(t);
  tRef.current = t;
  const reqRef = useRef(0);
  const [previews, setPreviews] = useState<NormalizedPreview[]>([]);
  const [loading, setLoading] = useState(Boolean(sessionId));
  const [error, setError] = useState("");
  const [reloadTick, setReloadTick] = useState(0);
  const [selected, setSelected] = useState<NormalizedPreview | null>(null);

  const load = useCallback(async () => {
    if (!sessionId) {
      reqRef.current += 1;
      setPreviews([]);
      setError("");
      setLoading(false);
      return;
    }
    const requestId = ++reqRef.current;
    setLoading(true);
    setError("");
    try {
      if (typeof api.sessionPreviews !== "function") throw new Error(tRef.current("errorOccurred"));
      const res = await api.sessionPreviews(sessionId);
      if (requestId !== reqRef.current) return;
      const list = Array.isArray(res?.previews)
        ? res.previews.map(normalizePreview).filter((item): item is NormalizedPreview => item !== null)
        : [];
      setPreviews(list);
    } catch (e) {
      if (requestId !== reqRef.current) return;
      setError((e as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === reqRef.current) setLoading(false);
    }
  }, [sessionId]);

  useEffect(() => {
    void load();
    return () => { reqRef.current += 1; };
  }, [load, refreshKey, reloadTick]);

  useEffect(() => {
    setSelected(null);
  }, [sessionId]);

  const refresh = () => setReloadTick((value) => value + 1);
  const titleFor = (preview: NormalizedPreview) => preview.title || t("previewUntitled");
  const kindLabel = (kind: string) => (kind === "screenshot" ? t("previewKindScreenshot") : kind || "—");
  const timeFor = (preview: NormalizedPreview) => formatPreviewTime(preview.createdAt, lang);
  const viewerTitle = useMemo(() => (selected ? (selected.title || t("previewUntitled")) : t("previews")), [selected, t]);

  return (
    <div className="panel-scroll">
      <div className="panel-inner previews-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <div className="learning-head-title">
              <IconTile icon={Images} size={18} />
              <h1 className="panel-title" style={{ margin: 0 }}>{t("previews")}</h1>
            </div>
            <p className="panel-sub" style={{ marginTop: "0.35rem" }}>{t("previewsSub")}</p>
          </div>
          <div className="panel-actions">
            <button
              type="button"
              className="btn"
              onClick={refresh}
              disabled={loading || !sessionId}
              aria-label={t("refresh")}
              title={t("refresh")}
            >
              {loading ? <Spinner /> : <RefreshCw size={15} aria-hidden="true" />} {t("refresh")}
            </button>
          </div>
        </div>

        {!sessionId ? (
          <div className="empty-state previews-empty">
            <IconTile icon={Images} size={18} />
            <strong>{t("previewsNoSessionTitle")}</strong>
            <span>{t("previewsNoSessionHint")}</span>
          </div>
        ) : loading && previews.length === 0 ? (
          <div className="previews-loading">
            <p className="plugins-loading-text" role="status" aria-live="polite">
              <Spinner /> {t("previewsLoading")}
            </p>
            <SkeletonCards count={3} lines={2} />
          </div>
        ) : error && previews.length === 0 ? (
          <ErrorState message={error} onRetry={refresh} />
        ) : (
          <>
            {error && (
              <div style={{ marginBottom: "0.8rem" }}>
                <ErrorState message={error} onRetry={refresh} />
              </div>
            )}
            {previews.length === 0 ? (
              <div className="empty-state previews-empty">
                <IconTile icon={Images} size={18} />
                <strong>{t("previewsEmptyTitle")}</strong>
                <span>{t("previewsEmptyHint")}</span>
              </div>
            ) : (
              <div className="previews-grid" role="list" aria-label={t("previewsListLabel")}>
                {previews.map((preview) => {
                  const title = titleFor(preview);
                  const time = timeFor(preview);
                  if (!preview.safePath) {
                    return (
                      <article key={preview.key} className="card preview-card preview-card-blocked" role="listitem" aria-labelledby={`${uid}-title-${preview.id}`}>
                        <div className="preview-blocked" role="alert">
                          <AlertTriangle size={20} aria-hidden="true" />
                          <div>
                            <strong>{t("previewUnsafeTitle")}</strong>
                            <span>{t("previewUnsafeHint")}</span>
                          </div>
                        </div>
                        <div className="preview-card-meta">
                          <h2 id={`${uid}-title-${preview.id}`} className="preview-card-title" dir="auto">{title}</h2>
                          <div className="preview-card-tags">
                            <span className="badge">{kindLabel(preview.kind)}</span>
                            {time && <span className="preview-time"><Clock size={13} aria-hidden="true" /> {time}</span>}
                          </div>
                        </div>
                      </article>
                    );
                  }
                  return (
                    <article key={preview.key} className="card preview-card" role="listitem">
                      <button
                        type="button"
                        className="preview-open-btn"
                        onClick={() => setSelected(preview)}
                        aria-label={`${t("previewOpen")}: ${title}`}
                      >
                        <span className="preview-thumb-frame">
                          <SecurePreviewImage path={preview.safePath} alt={title} variant="thumb" />
                        </span>
                        <span className="preview-card-meta">
                          <span className="preview-card-title" dir="auto">{title}</span>
                          <span className="preview-card-tags">
                            <span className="badge">{kindLabel(preview.kind)}</span>
                            {time && <span className="preview-time"><Clock size={13} aria-hidden="true" /> {time}</span>}
                          </span>
                        </span>
                      </button>
                    </article>
                  );
                })}
              </div>
            )}
          </>
        )}
      </div>

      <Modal
        open={selected !== null}
        title={viewerTitle}
        onClose={() => setSelected(null)}
        maxWidth={900}
      >
        {selected && (
          <div className="preview-viewer">
            {selected.safePath ? (
              <div className="preview-viewer-image-wrap">
                <SecurePreviewImage path={selected.safePath} alt={titleFor(selected)} variant="viewer" />
              </div>
            ) : (
              <div className="inline-alert error" role="alert">
                <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <strong>{t("previewUnsafeTitle")}</strong>
                  <span>{t("previewUnsafeHint")}</span>
                </div>
              </div>
            )}
            <div className="preview-viewer-meta">
              <span className="badge">{kindLabel(selected.kind)}</span>
              {timeFor(selected) && (
                <span className="preview-time">
                  <Clock size={14} aria-hidden="true" /> {t("previewCapturedAt")}: {timeFor(selected)}
                </span>
              )}
            </div>
            <div className="import-actions">
              <button type="button" className="btn" onClick={() => setSelected(null)}>
                {t("previewClose")}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
