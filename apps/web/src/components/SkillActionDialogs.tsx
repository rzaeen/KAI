import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  AlertTriangle, CheckCircle2, Download, ShieldAlert, type LucideIcon,
} from "lucide-react";
import { api } from "../api";
import { useI18n, type Key } from "../i18n";
import type {
  SkillInstallPayload, SkillMutationResult, SkillScanResult, SkillUpdatePayload,
} from "../types";
import { Modal, Spinner } from "./ui";

type Notify = (msg: string, isError?: boolean) => void;
const SHA_REF_RE = /^[0-9a-fA-F]{7,64}$/;

const SCAN_META: Record<string, { key: Key; badgeClass: string; icon: LucideIcon }> = {
  safe: { key: "skillScanSafe", badgeClass: "badge-ok", icon: CheckCircle2 },
  caution: { key: "skillScanCaution", badgeClass: "badge-warn", icon: AlertTriangle },
  dangerous: { key: "skillScanDangerous", badgeClass: "badge-danger", icon: ShieldAlert },
  unknown: { key: "skillScanUnknown", badgeClass: "", icon: AlertTriangle },
};

function scanMeta(severity: string | undefined) {
  const normalized = String(severity || "").toLowerCase();
  return SCAN_META[normalized] || SCAN_META.unknown;
}

/** ملخص نتيجة الفحص الأمني مع إظهار كل الملاحظات كما وردت من الخادم. */
export function SkillScanSummary({ scan }: { scan: SkillScanResult | null | undefined }) {
  const { t } = useI18n();
  if (!scan) return <p className="skill-note">{t("skillScanMissing")}</p>;
  const meta = scanMeta(scan.severity);
  const Icon = meta.icon;
  const findings = Array.isArray(scan.findings) ? scan.findings : [];
  return (
    <section className="skill-scan" aria-label={t("skillScanTitle")}>
      <div className="skill-scan-head">
        <h3 className="skill-detail-heading">{t("skillScanTitle")}</h3>
        <span className={`badge ${meta.badgeClass}`.trim()}>
          <Icon size={12} aria-hidden="true" /> {t(meta.key)}
        </span>
        {typeof scan.scanned_files === "number" && (
          <span className="skill-note" style={{ margin: 0 }}>
            {t("skillScanScannedFiles")}: <bdi className="mono" dir="ltr">{scan.scanned_files}</bdi>
          </span>
        )}
      </div>
      {findings.length === 0 ? (
        <p className="skill-note">{t("skillScanNoFindings")}</p>
      ) : (
        <>
          <div className="label" style={{ marginBottom: "0.3rem" }}>{t("skillScanFindings")} ({findings.length})</div>
          <ul className="skill-finding-list">
            {findings.map((finding, index) => {
              const itemMeta = scanMeta(finding.severity);
              const ItemIcon = itemMeta.icon;
              return (
                <li key={`${finding.rule}-${finding.path || ""}-${finding.line || 0}-${index}`} className="skill-finding">
                  <span className={`badge ${itemMeta.badgeClass}`.trim()}>
                    <ItemIcon size={11} aria-hidden="true" /> {t(itemMeta.key)}
                  </span>
                  <div className="skill-finding-body">
                    <span className="mono skill-finding-rule" dir="ltr">{finding.rule}</span>
                    <span className="skill-finding-msg" dir="auto">{finding.message}</span>
                    {(finding.path || finding.line) && (
                      <span className="mono skill-finding-loc" dir="ltr">
                        {finding.path || ""}{finding.line ? `:${finding.line}` : ""}
                      </span>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </>
      )}
      {scan.truncated && <p className="skill-note">{t("skillScanTruncated")}</p>}
    </section>
  );
}

function splitGithubInput(rawRepo: string, rawRef: string): { repo: string; ref: string } {
  const text = rawRepo.trim();
  let repo = text;
  let ref = rawRef.trim();
  if (text && !/^https?:\/\//i.test(text) && !/^git@/i.test(text) && text.includes("@")) {
    const at = text.lastIndexOf("@");
    repo = text.slice(0, at).trim();
    if (!ref) ref = text.slice(at + 1).trim();
  }
  return { repo, ref };
}

/** حوار التثبيت الآمن: GitHub/مجلد/ZIP، فحص أمني، وتأكيد صريح قبل allow_dangerous. */
export function SkillInstallDialog({
  onClose, onInstalled, notify,
}: {
  onClose: () => void;
  onInstalled: (skill: SkillMutationResult["skill"]) => void;
  notify: Notify;
}) {
  const { t } = useI18n();
  const uid = useId();
  const [mode, setMode] = useState<"github" | "folder" | "zip">("github");
  const [repo, setRepo] = useState("");
  const [ref, setRef] = useState("");
  const [folder, setFolder] = useState("");
  const [zipPath, setZipPath] = useState("");
  const [allowBranch, setAllowBranch] = useState(false);
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<SkillMutationResult | null>(null);
  const [dangerousOffer, setDangerousOffer] = useState(false);
  const [dangerousOk, setDangerousOk] = useState(false);

  const github = splitGithubInput(repo, ref);
  const needsBranch = mode === "github" && github.ref.length > 0 && !SHA_REF_RE.test(github.ref);
  const repoMissing = mode === "github" && !github.repo;
  const refMissing = mode === "github" && Boolean(github.repo) && !github.ref;
  const localMissing = mode === "folder" ? !folder.trim() : mode === "zip" ? !zipPath.trim() : false;
  const fieldError = repoMissing ? t("skillGithubRepoRequired")
    : refMissing ? t("skillGithubRefRequired")
      : localMissing ? t("skillIdentifierRequired")
        : "";
  const canSubmit = !busy && !fieldError && (!needsBranch || allowBranch);
  const canDangerousSubmit = !busy && dangerousOk && (!needsBranch || allowBranch);

  const resetMessageState = () => {
    setError("");
    setDangerousOffer(false);
    setDangerousOk(false);
    setAllowBranch(false);
    setTouched(false);
  };

  const changeMode = (next: "github" | "folder" | "zip") => {
    setMode(next);
    resetMessageState();
  };

  const changeValue = (setter: (value: string) => void, value: string) => {
    setter(value);
    resetMessageState();
  };

  const buildPayload = (allowDangerous: boolean): SkillInstallPayload => {
    if (mode === "github") {
      const payload: SkillInstallPayload = { source: "github", identifier: github.repo, commit: github.ref };
      if (needsBranch && allowBranch) payload.allow_branch = true;
      if (allowDangerous) payload.allow_dangerous = true;
      return payload;
    }
    // الباكإند الحالي يستقبل مجلداً أو ملف .zip عبر source="local".
    const payload: SkillInstallPayload = {
      source: "local",
      identifier: mode === "folder" ? folder.trim() : zipPath.trim(),
    };
    if (allowDangerous) payload.allow_dangerous = true;
    return payload;
  };

  const install = async (allowDangerous: boolean) => {
    if (busy) return;
    if (allowDangerous ? !canDangerousSubmit : !canSubmit) return;
    setBusy(true);
    setError("");
    try {
      const res = await api.installSkill(buildPayload(allowDangerous));
      setResult(res);
      setDangerousOffer(false);
      setDangerousOk(false);
      onInstalled(res.skill);
      notify(t("skillInstalled"));
    } catch (e) {
      const message = (e as Error).message || t("errorOccurred");
      setError(message);
      setDangerousOffer(/scanner|dangerous/i.test(message) && /refus/i.test(message));
      setDangerousOk(false);
      notify(message, true);
    } finally {
      setBusy(false);
    }
  };

  const resetForAnother = () => {
    setResult(null);
    setMode("github");
    setRepo("");
    setRef("");
    setFolder("");
    setZipPath("");
    resetMessageState();
  };

  const repoId = `${uid}-repo`;
  const refId = `${uid}-ref`;
  const folderId = `${uid}-folder`;
  const zipId = `${uid}-zip`;

  return (
    <Modal open title={t("skillInstallTitle")} onClose={() => { if (!busy) onClose(); }} maxWidth={720}>
      {result ? (
        <div className="skill-dialog-body">
          <div className="inline-alert ok" role="status">
            <CheckCircle2 size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <div className="grow">
              <strong>{t("skillInstallSuccess")}</strong>
              <span className="skill-success-meta">
                <bdi className="mono" dir="ltr">{result.skill.name}</bdi>
                {result.skill.version && <span className="badge mono">v{result.skill.version}</span>}
                {result.skill.category && <span className="badge" dir="auto">{result.skill.category}</span>}
              </span>
            </div>
          </div>
          <SkillScanSummary scan={result.scan} />
          <div className="skill-dialog-actions">
            <button type="button" className="btn" onClick={resetForAnother}>{t("skillInstallAnother")}</button>
            <button type="button" className="btn btn-primary" onClick={onClose}>{t("close")}</button>
          </div>
        </div>
      ) : (
        <form
          className="skill-dialog-body"
          onSubmit={(e) => { e.preventDefault(); void install(false); }}
        >
          <fieldset className="skill-fieldset">
            <legend className="label">{t("skillInstallSource")}</legend>
            <div className="skill-source-options">
              {([
                ["github", t("skillSourceGithub"), t("skillGithubRepoHint")],
                ["folder", t("skillSourceFolder"), t("skillLocalFolderHint")],
                ["zip", t("skillSourceZip"), t("skillZipHint")],
              ] as const).map(([value, label, hint]) => (
                <label key={value} className={`skill-source-option ${mode === value ? "selected" : ""}`}>
                  <input
                    type="radio"
                    name={`${uid}-mode`}
                    value={value}
                    checked={mode === value}
                    disabled={busy}
                    onChange={() => changeMode(value)}
                  />
                  <span>
                    <strong>{label}</strong>
                    <span className="skill-source-hint" dir="auto">{hint}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          {mode === "github" && (
            <>
              <div className="field">
                <label className="label" htmlFor={repoId}>{t("skillGithubRepo")}</label>
                <input
                  id={repoId}
                  className="input conn-input-ltr"
                  dir="ltr"
                  autoComplete="off"
                  spellCheck={false}
                  placeholder={t("skillGithubRepoPlaceholder")}
                  value={repo}
                  disabled={busy}
                  aria-invalid={touched && repoMissing}
                  aria-describedby={touched && repoMissing ? `${repoId}-error` : `${repoId}-hint`}
                  onChange={(e) => changeValue(setRepo, e.target.value)}
                  onBlur={() => setTouched(true)}
                />
                {touched && repoMissing ? (
                  <div id={`${repoId}-error`} className="field-error" role="alert">{t("skillGithubRepoRequired")}</div>
                ) : (
                  <div id={`${repoId}-hint`} className="field-hint">{t("skillGithubRepoHint")}</div>
                )}
              </div>
              <div className="field">
                <label className="label" htmlFor={refId}>{t("skillGithubRef")}</label>
                <input
                  id={refId}
                  className="input conn-input-ltr"
                  dir="ltr"
                  autoComplete="off"
                  spellCheck={false}
                  placeholder={t("skillGithubRefPlaceholder")}
                  value={ref}
                  disabled={busy}
                  aria-invalid={touched && refMissing}
                  aria-describedby={touched && refMissing ? `${refId}-error` : `${refId}-hint`}
                  onChange={(e) => changeValue(setRef, e.target.value)}
                  onBlur={() => setTouched(true)}
                />
                {touched && refMissing ? (
                  <div id={`${refId}-error`} className="field-error" role="alert">{t("skillGithubRefRequired")}</div>
                ) : (
                  <div id={`${refId}-hint`} className="field-hint">{t("skillGithubRefHint")}</div>
                )}
              </div>
              {needsBranch && (
                <div className="inline-alert warn" role="status">
                  <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow">
                    <strong>{t("skillBranchWarning")}</strong>
                    <label className="skill-check">
                      <input
                        type="checkbox"
                        checked={allowBranch}
                        disabled={busy}
                        onChange={(e) => setAllowBranch(e.target.checked)}
                      />
                      <span>{t("skillBranchConfirm")}</span>
                    </label>
                  </div>
                </div>
              )}
            </>
          )}

          {mode === "folder" && (
            <div className="field">
              <label className="label" htmlFor={folderId}>{t("skillLocalFolderLabel")}</label>
              <input
                id={folderId}
                className="input conn-input-ltr"
                dir="ltr"
                autoComplete="off"
                spellCheck={false}
                placeholder={t("skillLocalFolderPlaceholder")}
                value={folder}
                disabled={busy}
                aria-invalid={touched && !folder.trim()}
                aria-describedby={touched && !folder.trim() ? `${folderId}-error` : `${folderId}-hint`}
                onChange={(e) => changeValue(setFolder, e.target.value)}
                onBlur={() => setTouched(true)}
              />
              {touched && !folder.trim() ? (
                <div id={`${folderId}-error`} className="field-error" role="alert">{t("skillIdentifierRequired")}</div>
              ) : (
                <div id={`${folderId}-hint`} className="field-hint">{t("skillLocalFolderHint")}</div>
              )}
            </div>
          )}

          {mode === "zip" && (
            <div className="field">
              <label className="label" htmlFor={zipId}>{t("skillZipLabel")}</label>
              <input
                id={zipId}
                className="input conn-input-ltr"
                dir="ltr"
                autoComplete="off"
                spellCheck={false}
                placeholder={t("skillZipPlaceholder")}
                value={zipPath}
                disabled={busy}
                aria-invalid={touched && !zipPath.trim()}
                aria-describedby={touched && !zipPath.trim() ? `${zipId}-error` : `${zipId}-hint`}
                onChange={(e) => changeValue(setZipPath, e.target.value)}
                onBlur={() => setTouched(true)}
              />
              {touched && !zipPath.trim() ? (
                <div id={`${zipId}-error`} className="field-error" role="alert">{t("skillIdentifierRequired")}</div>
              ) : (
                <div id={`${zipId}-hint`} className="field-hint">{t("skillZipHint")}</div>
              )}
            </div>
          )}

          {error && (
            <div className="inline-alert error" role="alert">
              <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{t("skillServerError")}</strong>
                <span className="conn-error-text" dir="auto">{error}</span>
              </div>
            </div>
          )}

          {error && dangerousOffer && (
            <div className="inline-alert warn skill-danger-box" role="alert">
              <ShieldAlert size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{t("skillDangerousWarningTitle")}</strong>
                <p className="skill-note">{t("skillDangerousWarning")}</p>
                <label className="skill-check">
                  <input
                    type="checkbox"
                    checked={dangerousOk}
                    disabled={busy}
                    onChange={(e) => setDangerousOk(e.target.checked)}
                  />
                  <span>{t("skillDangerousConfirm")}</span>
                </label>
              </div>
            </div>
          )}

          <div className="skill-dialog-actions">
            <button type="button" className="btn" onClick={onClose} disabled={busy}>{t("cancel")}</button>
            {dangerousOffer ? (
              <button
                type="button"
                className="btn btn-danger"
                onClick={() => void install(true)}
                disabled={!canDangerousSubmit}
              >
                {busy ? <Spinner /> : <ShieldAlert size={14} aria-hidden="true" />}
                {busy ? t("skillInstalling") : t("skillInstallAnyway")}
              </button>
            ) : (
              <button type="submit" className="btn btn-primary" disabled={!canSubmit}>
                {busy ? <Spinner /> : <Download size={14} aria-hidden="true" />}
                {busy ? t("skillInstalling") : t("skillInstallSubmit")}
              </button>
            )}
          </div>
        </form>
      )}
    </Modal>
  );
}

/** حوار تحديث مهارة مُدارة؛ لا يرسل force أو allow_dangerous إلا بعد تأكيد صريح. */
export function SkillUpdateDialog({
  name, path, onClose, onUpdated, notify,
}: {
  name: string;
  path?: string;
  onClose: () => void;
  onUpdated: (result: SkillMutationResult) => void;
  notify: Notify;
}) {
  const { t } = useI18n();
  const [phase, setPhase] = useState<"loading" | "done" | "error">("loading");
  const [error, setError] = useState("");
  const [result, setResult] = useState<SkillMutationResult | null>(null);
  const [needsForce, setNeedsForce] = useState(false);
  const [needsDangerous, setNeedsDangerous] = useState(false);
  const [forceOk, setForceOk] = useState(false);
  const [dangerousOk, setDangerousOk] = useState(false);
  const started = useRef(false);

  const run = useCallback(async (options: { force?: boolean; allowDangerous?: boolean } = {}) => {
    setPhase("loading");
    setError("");
    try {
      const payload: SkillUpdatePayload = {};
      if (options.force) payload.force = true;
      if (options.allowDangerous) payload.allow_dangerous = true;
      const res = path ? await api.updateSkill(name, payload, path) : await api.updateSkill(name, payload);
      setResult(res);
      setPhase("done");
      onUpdated(res);
      notify(t("skillUpdateSuccess"));
    } catch (e) {
      const message = (e as Error).message || t("errorOccurred");
      const status = (e as { status?: number }).status;
      setError(message);
      setPhase("error");
      setNeedsForce(Boolean((status === 409 || /force/i.test(message)) && /local changes|force/i.test(message)));
      setNeedsDangerous(Boolean(/scanner|dangerous/i.test(message) && /refus/i.test(message)));
      setForceOk(false);
      setDangerousOk(false);
      notify(message, true);
    }
  }, [name, path, notify, onUpdated, t]);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    void run();
  }, [run]);

  const canRetry = (!needsForce || forceOk) && (!needsDangerous || dangerousOk);
  const retry = () => {
    if (!canRetry) return;
    void run({ force: needsForce, allowDangerous: needsDangerous });
  };
  const actionLabel = needsForce && needsDangerous
    ? t("skillApplyConfirmations")
    : needsForce ? t("skillForceRetry") : t("skillUpdateAnyway");

  return (
    <Modal
      open
      title={`${t("skillUpdateTitle")}: ${name}`}
      onClose={() => { if (phase !== "loading") onClose(); }}
      maxWidth={640}
    >
      {phase === "loading" && (
        <div className="skill-detail-loading" role="status" aria-live="polite">
          <Spinner />
          <span>{t("skillUpdating")}</span>
        </div>
      )}

      {phase === "done" && result && (
        <div className="skill-dialog-body">
          <div className="inline-alert ok" role="status">
            <CheckCircle2 size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <div className="grow">
              <strong>{t("skillUpdateSuccess")}</strong>
              <span className="skill-success-meta">
                <bdi className="mono" dir="ltr">{result.skill?.name || name}</bdi>
                {result.skill?.version && <span className="badge mono">v{result.skill.version}</span>}
              </span>
            </div>
          </div>
          <SkillScanSummary scan={result.scan} />
          <div className="skill-dialog-actions">
            <button type="button" className="btn btn-primary" onClick={onClose}>{t("close")}</button>
          </div>
        </div>
      )}

      {phase === "error" && (
        <div className="skill-dialog-body">
          <div className="inline-alert error" role="alert">
            <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <div className="grow">
              <strong>{t("skillUpdateFailed")}</strong>
              <span className="conn-error-text" dir="auto">{error}</span>
            </div>
          </div>

          {needsForce && (
            <div className="inline-alert warn">
              <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{t("skillForceWarning")}</strong>
                <label className="skill-check">
                  <input
                    type="checkbox"
                    checked={forceOk}
                    onChange={(e) => setForceOk(e.target.checked)}
                  />
                  <span>{t("skillForceConfirm")}</span>
                </label>
              </div>
            </div>
          )}

          {needsDangerous && (
            <div className="inline-alert warn skill-danger-box" role="alert">
              <ShieldAlert size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{t("skillDangerousWarningTitle")}</strong>
                <p className="skill-note">{t("skillDangerousWarning")}</p>
                <label className="skill-check">
                  <input
                    type="checkbox"
                    checked={dangerousOk}
                    onChange={(e) => setDangerousOk(e.target.checked)}
                  />
                  <span>{t("skillDangerousConfirm")}</span>
                </label>
              </div>
            </div>
          )}

          <div className="skill-dialog-actions">
            <button type="button" className="btn" onClick={onClose}>{t("close")}</button>
            {(needsForce || needsDangerous) && (
              <button type="button" className="btn btn-primary" disabled={!canRetry} onClick={retry}>
                {actionLabel}
              </button>
            )}
          </div>
        </div>
      )}
    </Modal>
  );
}
