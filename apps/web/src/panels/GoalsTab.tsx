import { useCallback, useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle, CheckCircle2, ChevronDown, ChevronUp, Clock, Coins, History, Info, ListChecks,
  Loader2, PauseCircle, Play, Plus, RefreshCw, Search, ShieldCheck, Square, Target, Timer, XCircle,
  type LucideIcon,
} from "lucide-react";
import { api } from "../api";
import { useI18n, type Key, type Lang } from "../i18n";
import type { GoalCreatePayload, GoalDetail, GoalSummary } from "../types";
import { ErrorState, SkeletonCards, Spinner } from "../components/ui";
import IconTile from "../components/IconTile";
import { evidenceStatusHintKey, evidenceStatusLabelKey, normalizeEvidenceStatus } from "../lib/evidence";

type Notify = (msg: string, isError?: boolean) => void;
type GoalAction = "start" | "pause" | "resume" | "stop";

interface GoalsTabProps {
  notify: Notify;
  active: boolean;
  refreshNonce: number;
  onRefreshingChange?: (busy: boolean) => void;
}

interface GoalFormState {
  goal: string;
  criteria: string;
  maxRounds: string;
  maxSeconds: string;
  maxTokens: string;
}

interface GoalFieldErrors {
  goal: boolean;
  criteria: boolean;
  maxRounds: boolean;
  maxSeconds: boolean;
  maxTokens: boolean;
}

interface GoalValidation {
  ok: boolean;
  errors: string[];
  fieldErrors: GoalFieldErrors;
  payload: GoalCreatePayload | null;
}

const MAX_GOAL_TEXT = 2000;

interface NormalizedRound {
  key: string;
  roundNo: number | null;
  approach: string;
  prompt: string;
  output: string;
  evidenceStatus: string | null;
  ok: boolean | null;
  failureSignature: string;
  tokens: number | null;
  seconds: number | null;
}

interface ApproachEntry {
  key: string;
  approach: string;
  roundNo: number | null;
  reason: string;
  failureSignature: string;
}

const GOAL_STATUS_ORDER = [
  "queued", "running", "paused", "completed", "completed_unverified", "failed", "stopped",
] as const;
const ACTIVE_GOAL_STATUSES = new Set(["queued", "running", "paused"]);

const GOAL_STATUS_META: Record<string, { labelKey: Key; badgeClass: string; icon: LucideIcon }> = {
  queued: { labelKey: "goalStatusQueued", badgeClass: "", icon: Clock },
  running: { labelKey: "goalStatusRunning", badgeClass: "badge-accent", icon: Loader2 },
  paused: { labelKey: "goalStatusPaused", badgeClass: "badge-warn", icon: PauseCircle },
  completed: { labelKey: "goalStatusCompleted", badgeClass: "badge-ok", icon: CheckCircle2 },
  completed_unverified: { labelKey: "goalStatusCompletedUnverified", badgeClass: "badge-warn", icon: AlertTriangle },
  failed: { labelKey: "goalStatusFailed", badgeClass: "badge-danger", icon: XCircle },
  stopped: { labelKey: "goalStatusStopped", badgeClass: "", icon: Square },
};

const LIMITS = {
  rounds: { min: 1, max: 10 },
  seconds: { min: 30, max: 3600 },
  tokens: { min: 1000, max: 500000 },
} as const;

function emptyGoalForm(): GoalFormState {
  return { goal: "", criteria: "", maxRounds: "3", maxSeconds: "300", maxTokens: "50000" };
}

function parseIntStrict(raw: string): number | null {
  const text = raw.trim();
  if (!/^\d+$/.test(text)) return null;
  const value = Number(text);
  return Number.isSafeInteger(value) ? value : null;
}

function parseSecondsStrict(raw: string): number | null {
  const text = raw.trim();
  if (!/^(\d+)(\.\d+)?$/.test(text)) return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
}

function validateGoalForm(form: GoalFormState, t: (key: Key) => string): GoalValidation {
  const errors: string[] = [];
  const fieldErrors: GoalFieldErrors = {
    goal: false, criteria: false, maxRounds: false, maxSeconds: false, maxTokens: false,
  };
  const goal = form.goal.trim();
  const criteria = form.criteria.trim();
  if (!goal) {
    errors.push(t("goalFieldGoalRequired"));
    fieldErrors.goal = true;
  } else if (goal.length > MAX_GOAL_TEXT) {
    errors.push(t("goalFieldGoalTooLong"));
    fieldErrors.goal = true;
  }
  if (!criteria) {
    errors.push(t("goalFieldCriteriaRequired"));
    fieldErrors.criteria = true;
  } else if (criteria.length > MAX_GOAL_TEXT) {
    errors.push(t("goalFieldCriteriaTooLong"));
    fieldErrors.criteria = true;
  }
  const maxRounds = parseIntStrict(form.maxRounds);
  if (maxRounds === null || maxRounds < LIMITS.rounds.min || maxRounds > LIMITS.rounds.max) {
    errors.push(t("goalFieldMaxRoundsInvalid"));
    fieldErrors.maxRounds = true;
  }
  const maxSeconds = parseSecondsStrict(form.maxSeconds);
  if (maxSeconds === null || maxSeconds < LIMITS.seconds.min || maxSeconds > LIMITS.seconds.max) {
    errors.push(t("goalFieldMaxSecondsInvalid"));
    fieldErrors.maxSeconds = true;
  }
  const maxTokens = parseIntStrict(form.maxTokens);
  if (maxTokens === null || maxTokens < LIMITS.tokens.min || maxTokens > LIMITS.tokens.max) {
    errors.push(t("goalFieldMaxTokensInvalid"));
    fieldErrors.maxTokens = true;
  }
  const ok = errors.length === 0;
  return {
    ok,
    errors,
    fieldErrors,
    payload: ok && maxRounds !== null && maxSeconds !== null && maxTokens !== null
      ? { goal, done_criteria: criteria, max_rounds: maxRounds, max_seconds: maxSeconds, max_tokens: maxTokens }
      : null,
  };
}

function finiteOrNull(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string" && value.trim() !== "") {
    const numeric = Number(value);
    return Number.isFinite(numeric) ? numeric : null;
  }
  return null;
}

function displayMetric(value: unknown): string {
  const numeric = finiteOrNull(value);
  if (numeric === null) return "—";
  const rounded = Math.round(numeric * 10) / 10;
  return String(Object.is(rounded, -0) ? 0 : rounded);
}

function metricPercent(usedValue: unknown, maxValue: unknown): number {
  const used = finiteOrNull(usedValue) ?? 0;
  const max = finiteOrNull(maxValue) ?? 0;
  if (max <= 0) return 0;
  return Math.min(100, Math.max(0, Math.round((used / max) * 100)));
}

function toGoalTimestamp(value: unknown): number {
  if (value === null || value === undefined || value === "") return 0;
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return 0;
    return value < 1e12 ? value * 1000 : value;
  }
  const text = String(value).trim();
  if (/^\d+(\.\d+)?$/.test(text)) {
    const numeric = Number(text);
    if (!Number.isFinite(numeric)) return 0;
    return numeric < 1e12 ? numeric * 1000 : numeric;
  }
  const parsed = Date.parse(text);
  return Number.isFinite(parsed) ? parsed : 0;
}

function formatGoalDate(value: unknown, lang: Lang): string {
  const ms = toGoalTimestamp(value);
  if (!ms) return "—";
  const date = new Date(ms);
  try {
    return new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : "en", {
      dateStyle: "short", timeStyle: "short",
    }).format(date);
  } catch {
    return date.toLocaleString();
  }
}

function normalizeRounds(raw: unknown): NormalizedRound[] {
  if (!Array.isArray(raw)) return [];
  const rounds: NormalizedRound[] = [];
  raw.forEach((item, index) => {
    if (!item || typeof item !== "object") return;
    const record = item as Record<string, unknown>;
    const roundNo = finiteOrNull(record.round_no);
    const approach = typeof record.approach === "string" ? record.approach.trim() : "";
    const prompt = typeof record.prompt === "string" ? record.prompt : "";
    const output = typeof record.output === "string" ? record.output : "";
    const evidenceStatus = typeof record.evidence_status === "string" && record.evidence_status
      ? record.evidence_status : null;
    const ok = typeof record.ok === "boolean" ? record.ok : null;
    const failureSignature = typeof record.failure_signature === "string"
      ? record.failure_signature.trim()
      : (record.failure_signature === null || record.failure_signature === undefined ? "" : String(record.failure_signature));
    rounds.push({
      key: `${roundNo ?? "n"}-${index}`,
      roundNo,
      approach,
      prompt,
      output,
      evidenceStatus,
      ok,
      failureSignature,
      tokens: finiteOrNull(record.tokens),
      seconds: finiteOrNull(record.seconds),
    });
  });
  return rounds.sort((a, b) => (
    (a.roundNo ?? Number.MAX_SAFE_INTEGER) - (b.roundNo ?? Number.MAX_SAFE_INTEGER)
  ));
}

function normalizeApproachHistory(raw: unknown): ApproachEntry[] {
  let source: unknown[] = [];
  if (Array.isArray(raw)) {
    source = raw;
  } else if (typeof raw === "string") {
    const trimmed = raw.trim();
    if (trimmed.startsWith("[")) {
      try {
        const parsed: unknown = JSON.parse(trimmed);
        if (Array.isArray(parsed)) source = parsed;
      } catch {
        source = [trimmed];
      }
    }
    if (source.length === 0 && trimmed) source = [trimmed];
  } else if (raw && typeof raw === "object") {
    const record = raw as Record<string, unknown>;
    const hasApproachField = ["approach", "strategy", "name", "text", "description"]
      .some((key) => key in record);
    if (hasApproachField) {
      source = [record];
    } else {
      source = Object.entries(record).map(([key, value]) => (
        typeof value === "string" ? { round_no: key, approach: value } : value
      ));
    }
  }
  return source.map((item, index) => {
    if (typeof item === "string") {
      return { key: `a-${index}`, approach: item, roundNo: null, reason: "", failureSignature: "" };
    }
    if (!item || typeof item !== "object") {
      return { key: `a-${index}`, approach: String(item), roundNo: null, reason: "", failureSignature: "" };
    }
    const record = item as Record<string, unknown>;
    const approachValue = record.approach ?? record.strategy ?? record.name ?? record.text ?? record.description;
    let approach = typeof approachValue === "string" ? approachValue.trim() : "";
    if (!approach) {
      try {
        approach = JSON.stringify(record);
      } catch {
        approach = String(item);
      }
    }
    const roundNo = finiteOrNull(record.round_no ?? record.round ?? record.round_number);
    const signature = record.failure_signature ?? record.signature;
    const reason = record.reason ?? record.note ?? record.change;
    return {
      key: `a-${index}`,
      approach,
      roundNo: roundNo !== null && roundNo > 0 ? roundNo : null,
      reason: typeof reason === "string" ? reason.trim() : "",
      failureSignature: typeof signature === "string"
        ? signature.trim()
        : (signature === null || signature === undefined ? "" : String(signature)),
    };
  });
}

function mergeGoalDetail(previous: GoalDetail | null, updated: GoalSummary | GoalDetail, id: string | number): GoalDetail {
  const base = previous && String(previous.id) === String(id) ? previous : null;
  const updatedDetail = updated as Partial<GoalDetail>;
  const merged: GoalDetail = {
    ...(base ?? (updated as GoalDetail)),
    ...updated,
    id,
  };
  if (Array.isArray(updatedDetail.rounds)) {
    merged.rounds = updatedDetail.rounds;
  } else if (base?.rounds) {
    merged.rounds = base.rounds;
  }
  if (updatedDetail.approach_history !== undefined) {
    merged.approach_history = updatedDetail.approach_history;
  } else if (base && base.approach_history !== undefined) {
    merged.approach_history = base.approach_history;
  }
  return merged;
}

function GoalStatusBadge({ status }: { status: string }) {
  const { t } = useI18n();
  const meta = GOAL_STATUS_META[status];
  if (!meta) {
    return (
      <span className="badge goal-status-badge">
        <Info size={16} aria-hidden="true" /> {status || "—"}
      </span>
    );
  }
  const Icon = meta.icon;
  const unverified = status === "completed_unverified";
  return (
    <span
      className={`badge goal-status-badge ${meta.badgeClass} ${unverified ? "goal-status-unverified" : ""}`.trim()}
      title={unverified ? t("goalUnverifiedNotice") : undefined}
    >
      <Icon size={16} aria-hidden="true" className={status === "running" ? "spin" : undefined} />
      {t(meta.labelKey)}
    </span>
  );
}

function GoalEvidenceBadge({ status }: { status?: string | null }) {
  const { t } = useI18n();
  const normalized = normalizeEvidenceStatus(status);
  if (!normalized) return null;
  const Icon = normalized === "verified" ? ShieldCheck : normalized === "reported_done" ? AlertTriangle : Info;
  const hint = t(evidenceStatusHintKey(normalized));
  return (
    <span className={`badge goal-evidence plan-evidence-${normalized}`} title={hint}>
      <Icon size={16} aria-hidden="true" />
      {t(evidenceStatusLabelKey(normalized))}
    </span>
  );
}

function GoalRoundCard({ round }: { round: NormalizedRound }) {
  const { t } = useI18n();
  const [outputOpen, setOutputOpen] = useState(false);
  const outputId = useId();
  const output = round.output;
  const hasOutput = output.trim().length > 0;
  const roundLabel = `${t("goalRoundHeading")} ${round.roundNo ?? "—"}`;

  return (
    <article
      className={`card goal-round-card ${round.ok === true ? "goal-round-ok" : round.ok === false ? "goal-round-failed" : ""}`.trim()}
      aria-label={roundLabel}
    >
      <div className="goal-round-head">
        <span className="badge mono" dir="ltr">#{round.roundNo ?? "—"}</span>
        <h4 className="goal-round-title">{roundLabel}</h4>
        {round.ok === true && (
          <span className="badge badge-ok goal-round-result">
            <CheckCircle2 size={16} aria-hidden="true" /> {t("goalRoundOk")}
          </span>
        )}
        {round.ok === false && (
          <span className="badge badge-danger goal-round-result">
            <XCircle size={16} aria-hidden="true" /> {t("goalRoundFailed")}
          </span>
        )}
        <GoalEvidenceBadge status={round.evidenceStatus} />
      </div>

      <div className="goal-round-meta">
        {round.tokens !== null && (
          <span className="badge">
            <Coins size={16} aria-hidden="true" /> {t("goalRoundTokens")}:{" "}
            <bdi className="mono" dir="ltr">{displayMetric(round.tokens)}</bdi>
          </span>
        )}
        {round.seconds !== null && (
          <span className="badge">
            <Timer size={16} aria-hidden="true" /> {t("goalRoundSeconds")}:{" "}
            <bdi className="mono" dir="ltr">{displayMetric(round.seconds)}</bdi>
          </span>
        )}
      </div>

      <p className="goal-round-approach">
        <strong>{t("goalApproachLabel")}:</strong>{" "}
        <span dir="auto">{round.approach || "—"}</span>
      </p>

      {round.failureSignature && (
        <div className="goal-round-signature">
          <AlertTriangle size={16} aria-hidden="true" />
          <span>{t("goalFailureSignature")}:</span>
          <code dir="ltr">{round.failureSignature}</code>
        </div>
      )}

      {hasOutput && (
        <div className="goal-round-output-wrap">
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            aria-expanded={outputOpen}
            aria-controls={outputId}
            onClick={() => setOutputOpen((value) => !value)}
          >
            {outputOpen ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
            {outputOpen ? t("planHideOutput") : t("planShowOutput")}
          </button>
          {outputOpen && (
            <pre id={outputId} className="plan-node-output goal-round-output" dir="auto">{output}</pre>
          )}
        </div>
      )}
    </article>
  );
}

export default function GoalsTab({
  notify, active, refreshNonce, onRefreshingChange,
}: GoalsTabProps) {
  const { t, lang } = useI18n();
  const tRef = useRef(t);
  tRef.current = t;
  const uid = useId();

  const [goals, setGoals] = useState<GoalSummary[]>([]);
  const [listLoading, setListLoading] = useState(false);
  const [listError, setListError] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [selectedGoalId, setSelectedGoalId] = useState<string | number | null>(null);
  const [goalDetail, setGoalDetail] = useState<GoalDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [actionBusy, setActionBusy] = useState<GoalAction | null>(null);
  const [actionError, setActionError] = useState("");

  const [form, setForm] = useState<GoalFormState>(() => emptyGoalForm());
  const [formAttempted, setFormAttempted] = useState(false);
  const [formError, setFormError] = useState<{ title: string; message: string } | null>(null);
  const [formBusy, setFormBusy] = useState<"create" | "create-start" | null>(null);
  const formBusyRef = useRef(false);

  const selectedGoalIdRef = useRef<string | number | null>(null);
  selectedGoalIdRef.current = selectedGoalId;
  const detailReqRef = useRef(0);
  const pollInFlightRef = useRef(false);
  const actionBusyRef = useRef(false);
  const hasLoadedRef = useRef(false);
  const wasActiveRef = useRef(false);
  const refreshingLockRef = useRef(false);
  const lastRefreshNonceRef = useRef(refreshNonce);

  const loadGoals = useCallback(async (silent = false) => {
    if (!silent) setListLoading(true);
    try {
      const data = await api.goals();
      const list = Array.isArray(data.goals) ? data.goals : [];
      setGoals(list);
      setListError("");
      const current = selectedGoalIdRef.current;
      if (current !== null && !list.some((goal) => String(goal.id) === String(current))) {
        selectedGoalIdRef.current = null;
        setSelectedGoalId(null);
        setGoalDetail(null);
        setDetailError("");
      }
    } catch (error) {
      if (!silent) setListError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (!silent) setListLoading(false);
    }
  }, []);

  const loadDetail = useCallback(async (id: string | number, silent = false) => {
    const requestId = ++detailReqRef.current;
    if (!silent) setDetailLoading(true);
    try {
      const res = await api.goal(id);
      if (requestId !== detailReqRef.current) return;
      setGoalDetail(res.goal as GoalDetail);
      setDetailError("");
    } catch (error) {
      if (requestId !== detailReqRef.current) return;
      if (!silent) setDetailError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === detailReqRef.current && !silent) setDetailLoading(false);
    }
  }, []);

  const pollRefresh = useCallback(async () => {
    if (pollInFlightRef.current || actionBusyRef.current) return;
    pollInFlightRef.current = true;
    try {
      const data = await api.goals();
      const list = Array.isArray(data.goals) ? data.goals : [];
      setGoals(list);
      setListError("");
      const id = selectedGoalIdRef.current;
      if (id !== null && list.some((goal) => String(goal.id) === String(id))) {
        const res = await api.goal(id);
        if (selectedGoalIdRef.current !== null && String(selectedGoalIdRef.current) === String(id)) {
          setGoalDetail(res.goal as GoalDetail);
          setDetailError("");
        }
      } else if (id !== null) {
        selectedGoalIdRef.current = null;
        setSelectedGoalId(null);
        setGoalDetail(null);
        setDetailError("");
      }
    } catch {
      /* keep last known data during background polling */
    } finally {
      pollInFlightRef.current = false;
    }
  }, []);

  const manualRefresh = useCallback(async () => {
    if (refreshingLockRef.current) return;
    refreshingLockRef.current = true;
    onRefreshingChange?.(true);
    try {
      await loadGoals();
      const id = selectedGoalIdRef.current;
      if (id !== null) await loadDetail(id);
    } finally {
      refreshingLockRef.current = false;
      onRefreshingChange?.(false);
    }
  }, [loadGoals, loadDetail, onRefreshingChange]);

  useEffect(() => {
    if (!active) {
      wasActiveRef.current = false;
      return;
    }
    if (!hasLoadedRef.current) {
      hasLoadedRef.current = true;
      wasActiveRef.current = true;
      void loadGoals();
      return;
    }
    if (!wasActiveRef.current) {
      wasActiveRef.current = true;
      void pollRefresh();
    }
  }, [active, loadGoals, pollRefresh]);

  useEffect(() => {
    if (refreshNonce === lastRefreshNonceRef.current) return;
    lastRefreshNonceRef.current = refreshNonce;
    if (!active || !hasLoadedRef.current) return;
    void manualRefresh();
  }, [refreshNonce, active, manualRefresh]);

  useEffect(() => {
    if (!active) return;
    if (goals.length > 0 && selectedGoalId === null) {
      const first = goals[0].id;
      selectedGoalIdRef.current = first;
      setSelectedGoalId(first);
    }
  }, [active, goals, selectedGoalId]);

  useEffect(() => {
    if (selectedGoalId === null) {
      detailReqRef.current += 1;
      setGoalDetail(null);
      setDetailError("");
      setDetailLoading(false);
      setActionError("");
      return;
    }
    setActionError("");
    void loadDetail(selectedGoalId);
  }, [loadDetail, selectedGoalId]);

  useEffect(() => () => {
    detailReqRef.current += 1;
    onRefreshingChange?.(false);
  }, [onRefreshingChange]);

  const detailStatus = goalDetail && selectedGoalId !== null && String(goalDetail.id) === String(selectedGoalId)
    ? goalDetail.status
    : "";
  const hasActiveGoal = goals.some((goal) => ACTIVE_GOAL_STATUSES.has(goal.status))
    || ACTIVE_GOAL_STATUSES.has(detailStatus);

  useEffect(() => {
    if (!active || !hasActiveGoal) return;
    const timer = window.setInterval(() => { void pollRefresh(); }, 2000);
    return () => window.clearInterval(timer);
  }, [active, hasActiveGoal, pollRefresh]);

  const validation = useMemo(() => validateGoalForm(form, t), [form, t]);
  const showErrors = formAttempted && !validation.ok;

  const updateForm = <K extends keyof GoalFormState>(key: K, value: GoalFormState[K]) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    setFormError(null);
  };

  const submitGoal = async (startAfter: boolean) => {
    if (formBusyRef.current) return;
    setFormAttempted(true);
    const check = validateGoalForm(form, t);
    if (!check.ok || !check.payload) return;
    formBusyRef.current = true;
    setFormBusy(startAfter ? "create-start" : "create");
    setFormError(null);
    try {
      const created = await api.createGoal(check.payload);
      let goal: GoalDetail | GoalSummary = created.goal;
      let startError = "";
      if (startAfter && goal?.id !== undefined && goal.id !== null) {
        try {
          const started = await api.startGoal(goal.id);
          if (started?.goal) goal = { ...goal, ...started.goal } as GoalDetail;
        } catch (error) {
          startError = (error as Error).message || t("errorOccurred");
        }
      }
      if (goal?.id !== undefined && goal.id !== null) {
        setGoals((prev) => [goal as GoalSummary, ...prev.filter((item) => String(item.id) !== String(goal.id))]);
        selectedGoalIdRef.current = goal.id;
        setSelectedGoalId(goal.id);
        setGoalDetail(Array.isArray((goal as GoalDetail).rounds) ? goal as GoalDetail : null);
      }
      setForm(emptyGoalForm());
      setFormAttempted(false);
      if (startError) {
        setFormError({ title: t("goalStartFailed"), message: startError });
        notify(startError, true);
      } else {
        notify(startAfter ? t("goalCreatedStartedToast") : t("goalCreatedToast"));
      }
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setFormError({ title: t("goalCreateFailed"), message });
      notify(message, true);
    } finally {
      formBusyRef.current = false;
      setFormBusy(null);
    }
  };

  const selectGoal = (id: string | number) => {
    if (selectedGoalIdRef.current !== null && String(selectedGoalIdRef.current) === String(id)) return;
    selectedGoalIdRef.current = id;
    setSelectedGoalId(id);
    setGoalDetail(null);
    setDetailLoading(true);
    setDetailError("");
    setActionError("");
  };

  const performGoalAction = async (action: GoalAction) => {
    const id = selectedGoalId;
    if (id === null || actionBusyRef.current) return;
    actionBusyRef.current = true;
    setActionBusy(action);
    setActionError("");
    try {
      const res = action === "start"
        ? await api.startGoal(id)
        : action === "pause"
          ? await api.pauseGoal(id)
          : action === "resume"
            ? await api.resumeGoal(id)
            : await api.stopGoal(id);
      const updated = res?.goal;
      if (updated) {
        setGoals((prev) => prev.map((goal) => (
          String(goal.id) === String(id) ? { ...goal, ...updated } : goal
        )));
        if (selectedGoalIdRef.current !== null && String(selectedGoalIdRef.current) === String(id)) {
          setGoalDetail((prev) => mergeGoalDetail(prev, updated, id));
        }
      }
      const toastKey: Record<GoalAction, Key> = {
        start: "goalStartedToast",
        pause: "goalPausedToast",
        resume: "goalResumedToast",
        stop: "goalStoppedToast",
      };
      notify(t(toastKey[action]));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setActionError(message);
      notify(message, true);
    } finally {
      actionBusyRef.current = false;
      setActionBusy(null);
    }
  };

  const filteredGoals = useMemo(() => {
    const query = search.trim().toLowerCase();
    return goals.filter((goal) => {
      if (statusFilter !== "all" && goal.status !== statusFilter) return false;
      if (!query) return true;
      return `${goal.goal} ${goal.done_criteria} ${goal.id} ${goal.status}`.toLowerCase().includes(query);
    });
  }, [goals, search, statusFilter]);
  const hasFilters = Boolean(search.trim()) || statusFilter !== "all";
  const clearFilters = () => { setSearch(""); setStatusFilter("all"); };

  const detailSelected = goalDetail && selectedGoalId !== null
    && String(goalDetail.id) === String(selectedGoalId) ? goalDetail : null;
  const rounds = useMemo(() => normalizeRounds(detailSelected?.rounds), [detailSelected?.rounds]);
  const approachHistory = useMemo(
    () => normalizeApproachHistory(detailSelected?.approach_history),
    [detailSelected?.approach_history],
  );
  const canStart = detailStatus === "queued";
  const canPause = detailStatus === "running";
  const canResume = detailStatus === "paused";
  const canStop = ACTIVE_GOAL_STATUSES.has(detailStatus);

  return (
    <div className="goals-tab">
      <section className="card plan-create-card goal-create-card" aria-labelledby={`${uid}-goal-create-title`}>
        <div className="settings-section-head">
          <IconTile icon={Target} size={18} />
          <div className="settings-section-head-text">
            <h2 id={`${uid}-goal-create-title`}>{t("goalCreateTitle")}</h2>
          </div>
        </div>
        <form
          className="plan-create-form"
          noValidate
          onSubmit={(event: FormEvent) => { event.preventDefault(); void submitGoal(false); }}
        >
          <div className="field">
            <label className="label" htmlFor={`${uid}-goal-text`}>
              {t("goalFieldLabel")} <span style={{ color: "var(--danger)" }} aria-hidden="true">*</span>
            </label>
            <textarea
              id={`${uid}-goal-text`}
              className="textarea"
              style={{ minHeight: 72 }}
              dir="auto"
              value={form.goal}
              placeholder={t("goalFieldPlaceholder")}
              maxLength={MAX_GOAL_TEXT}
              aria-label={t("goalFieldLabel")}
              aria-required="true"
              aria-invalid={showErrors && validation.fieldErrors.goal}
              aria-describedby={showErrors && validation.fieldErrors.goal ? `${uid}-goal-errors` : undefined}
              disabled={formBusy !== null}
              onChange={(event) => updateForm("goal", event.target.value)}
            />
          </div>

          <div className="field">
            <label className="label" htmlFor={`${uid}-goal-criteria`}>
              {t("goalCriteriaLabel")} <span style={{ color: "var(--danger)" }} aria-hidden="true">*</span>
            </label>
            <textarea
              id={`${uid}-goal-criteria`}
              className="textarea"
              style={{ minHeight: 64 }}
              dir="auto"
              value={form.criteria}
              placeholder={t("goalCriteriaPlaceholder")}
              maxLength={MAX_GOAL_TEXT}
              aria-label={t("goalCriteriaLabel")}
              aria-required="true"
              aria-invalid={showErrors && validation.fieldErrors.criteria}
              aria-describedby={showErrors && validation.fieldErrors.criteria ? `${uid}-goal-errors` : undefined}
              disabled={formBusy !== null}
              onChange={(event) => updateForm("criteria", event.target.value)}
            />
          </div>

          <div className="goal-limits-grid">
            <div className="field">
              <label className="label" htmlFor={`${uid}-goal-rounds`}>{t("goalMaxRounds")}</label>
              <input
                id={`${uid}-goal-rounds`}
                className="input mono"
                type="number"
                min={LIMITS.rounds.min}
                max={LIMITS.rounds.max}
                step={1}
                value={form.maxRounds}
                aria-invalid={showErrors && validation.fieldErrors.maxRounds}
                aria-describedby={`${uid}-goal-rounds-hint${showErrors && validation.fieldErrors.maxRounds ? ` ${uid}-goal-errors` : ""}`}
                disabled={formBusy !== null}
                onChange={(event) => updateForm("maxRounds", event.target.value)}
              />
              <div id={`${uid}-goal-rounds-hint`} className="field-hint">{t("goalMaxRoundsHint")}</div>
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-goal-seconds`}>{t("goalMaxSeconds")}</label>
              <input
                id={`${uid}-goal-seconds`}
                className="input mono"
                type="number"
                min={LIMITS.seconds.min}
                max={LIMITS.seconds.max}
                step="any"
                value={form.maxSeconds}
                aria-invalid={showErrors && validation.fieldErrors.maxSeconds}
                aria-describedby={`${uid}-goal-seconds-hint${showErrors && validation.fieldErrors.maxSeconds ? ` ${uid}-goal-errors` : ""}`}
                disabled={formBusy !== null}
                onChange={(event) => updateForm("maxSeconds", event.target.value)}
              />
              <div id={`${uid}-goal-seconds-hint`} className="field-hint">{t("goalMaxSecondsHint")}</div>
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-goal-tokens`}>{t("goalMaxTokens")}</label>
              <input
                id={`${uid}-goal-tokens`}
                className="input mono"
                type="number"
                min={LIMITS.tokens.min}
                max={LIMITS.tokens.max}
                step={1}
                value={form.maxTokens}
                aria-invalid={showErrors && validation.fieldErrors.maxTokens}
                aria-describedby={`${uid}-goal-tokens-hint${showErrors && validation.fieldErrors.maxTokens ? ` ${uid}-goal-errors` : ""}`}
                disabled={formBusy !== null}
                onChange={(event) => updateForm("maxTokens", event.target.value)}
              />
              <div id={`${uid}-goal-tokens-hint`} className="field-hint">{t("goalMaxTokensHint")}</div>
            </div>
          </div>

          {showErrors && (
            <div id={`${uid}-goal-errors`} className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
              <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{t("goalFixErrors")}</strong>
                <ul className="plan-error-list">
                  {validation.errors.map((message, index) => <li key={`${index}-${message}`}>{message}</li>)}
                </ul>
              </div>
            </div>
          )}

          {formError && (
            <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
              <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{formError.title}</strong>
                <span dir="auto" style={{ overflowWrap: "anywhere" }}>{formError.message}</span>
              </div>
            </div>
          )}

          <div className="plan-form-actions">
            <button type="submit" className="btn btn-primary" disabled={formBusy !== null}>
              {formBusy === "create" ? <Spinner /> : <Plus size={16} aria-hidden="true" />}
              {formBusy === "create" ? t("goalCreating") : t("goalCreate")}
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => { void submitGoal(true); }}
              disabled={formBusy !== null}
            >
              {formBusy === "create-start" ? <Spinner /> : <Play size={16} aria-hidden="true" />}
              {formBusy === "create-start" ? t("goalCreatingStarting") : t("goalCreateStart")}
            </button>
          </div>
        </form>
      </section>

      <div className="plans-layout goals-layout">
        <section className="plans-list-panel" aria-label={t("goalsListLabel")}>
          <div className="plans-toolbar">
            <div className="plans-search-wrap">
              <Search size={16} aria-hidden="true" className="plans-search-icon" />
              <input
                className="input"
                style={{ paddingInlineStart: "2.1rem" }}
                type="search"
                dir="auto"
                value={search}
                placeholder={t("goalSearchPlaceholder")}
                aria-label={t("goalSearchPlaceholder")}
                onChange={(event) => setSearch(event.target.value)}
              />
            </div>
            <select
              className="select plans-filter-select"
              value={statusFilter}
              aria-label={t("goalFilterStatus")}
              onChange={(event) => setStatusFilter(event.target.value)}
            >
              <option value="all">{t("goalFilterAll")}</option>
              {GOAL_STATUS_ORDER.map((status) => (
                <option key={status} value={status}>{t(GOAL_STATUS_META[status].labelKey)}</option>
              ))}
            </select>
          </div>

          {listLoading && goals.length === 0 ? (
            <SkeletonCards count={3} lines={2} />
          ) : listError && goals.length === 0 ? (
            <ErrorState message={listError} onRetry={() => { void loadGoals(); }} />
          ) : goals.length === 0 ? (
            <div className="empty-state">
              <IconTile icon={Target} size={18} />
              <strong>{t("goalNoGoals")}</strong>
              <span>{t("goalNoGoalsHint")}</span>
            </div>
          ) : (
            <>
              {listError && (
                <div style={{ marginBottom: "0.8rem" }}>
                  <ErrorState message={listError} onRetry={() => { void loadGoals(); }} />
                </div>
              )}
              {filteredGoals.length === 0 ? (
                <div className="empty-state">
                  <IconTile icon={Search} size={18} />
                  <strong>{t("goalNoMatches")}</strong>
                  {hasFilters && (
                    <button type="button" className="btn btn-sm" onClick={clearFilters}>{t("goalClearFilters")}</button>
                  )}
                </div>
              ) : (
                <ul className="plan-list goal-list">
                  {filteredGoals.map((goal) => {
                    const selected = selectedGoalId !== null && String(goal.id) === String(selectedGoalId);
                    return (
                      <li key={String(goal.id)}>
                        <button
                          type="button"
                          className={`plan-list-card goal-list-card ${selected ? "selected" : ""}`}
                          aria-pressed={selected}
                          onClick={() => selectGoal(goal.id)}
                        >
                          <div className="plan-list-card-head">
                            <strong className="plan-list-goal" dir="auto">{goal.goal || String(goal.id)}</strong>
                            <GoalStatusBadge status={goal.status} />
                          </div>
                          <div className="plan-list-meta goal-list-meta">
                            <span>
                              <ListChecks size={16} aria-hidden="true" />
                              {t("goalRoundCounter")}:{" "}
                              <bdi className="mono" dir="ltr">
                                {displayMetric(goal.current_round)}/{displayMetric(goal.max_rounds)}
                              </bdi>
                            </span>
                            <span>
                              <Clock size={16} aria-hidden="true" />
                              {t("goalTime")}:{" "}
                              <bdi className="mono" dir="ltr">
                                {displayMetric(goal.used_seconds)}/{displayMetric(goal.max_seconds)}s
                              </bdi>
                            </span>
                            <span>
                              <Coins size={16} aria-hidden="true" />
                              {t("goalTokens")}:{" "}
                              <bdi className="mono" dir="ltr">
                                {displayMetric(goal.used_tokens)}/{displayMetric(goal.max_tokens)}
                              </bdi>
                            </span>
                            <span>
                              <Clock size={16} aria-hidden="true" />
                              {t("goalUpdatedAt")}: {formatGoalDate(goal.updated_at, lang)}
                            </span>
                          </div>
                          {goal.error && <p className="plan-list-error" dir="auto">{goal.error}</p>}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </>
          )}
        </section>

        <section className="plan-detail-panel goal-detail-panel" aria-label={t("goalDetailLabel")}>
          {selectedGoalId === null ? (
            <div className="card empty-state plan-detail-empty">
              <IconTile icon={Target} size={18} />
              <strong>{t("goalSelectPrompt")}</strong>
            </div>
          ) : detailLoading && !detailSelected ? (
            <div className="card plan-detail-loading" role="status" aria-live="polite">
              <Spinner /> {t("goalDetailLoading")}
            </div>
          ) : detailError && !detailSelected ? (
            <ErrorState message={detailError} onRetry={() => { void loadDetail(selectedGoalId); }} />
          ) : detailSelected ? (
            <div className="card plan-detail-card goal-detail-card">
              <div className="plan-detail-head">
                <div className="plan-detail-title-wrap">
                  <div className="goal-field-label">{t("goalGoalHeading")}</div>
                  <h2 className="plan-detail-goal" dir="auto">{detailSelected.goal || String(detailSelected.id)}</h2>
                  <div className="plan-detail-badges">
                    <GoalStatusBadge status={detailSelected.status} />
                    <span className="plan-detail-updated">
                      <Clock size={16} aria-hidden="true" /> {t("goalUpdatedAt")}: {formatGoalDate(detailSelected.updated_at, lang)}
                    </span>
                  </div>
                </div>
                <div className="plan-detail-actions">
                  {canStart && (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => { void performGoalAction("start"); }}
                      disabled={actionBusy !== null}
                      aria-busy={actionBusy === "start"}
                      aria-label={t("goalStart")}
                      title={t("goalStart")}
                    >
                      {actionBusy === "start" ? <Spinner /> : <Play size={16} aria-hidden="true" />}
                      {actionBusy === "start" ? t("goalStarting") : t("goalStart")}
                    </button>
                  )}
                  {canPause && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => { void performGoalAction("pause"); }}
                      disabled={actionBusy !== null}
                      aria-busy={actionBusy === "pause"}
                      aria-label={t("goalPause")}
                      title={t("goalPause")}
                    >
                      {actionBusy === "pause" ? <Spinner /> : <PauseCircle size={16} aria-hidden="true" />}
                      {actionBusy === "pause" ? t("goalPausing") : t("goalPause")}
                    </button>
                  )}
                  {canResume && (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => { void performGoalAction("resume"); }}
                      disabled={actionBusy !== null}
                      aria-busy={actionBusy === "resume"}
                      aria-label={t("goalResume")}
                      title={t("goalResume")}
                    >
                      {actionBusy === "resume" ? <Spinner /> : <Play size={16} aria-hidden="true" />}
                      {actionBusy === "resume" ? t("goalResuming") : t("goalResume")}
                    </button>
                  )}
                  {canStop && (
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      onClick={() => { void performGoalAction("stop"); }}
                      disabled={actionBusy !== null}
                      aria-busy={actionBusy === "stop"}
                      aria-label={t("goalStop")}
                      title={t("goalStop")}
                    >
                      {actionBusy === "stop" ? <Spinner /> : <Square size={16} aria-hidden="true" />}
                      {actionBusy === "stop" ? t("goalStopping") : t("goalStop")}
                    </button>
                  )}
                </div>
              </div>

              {detailSelected.status === "completed_unverified" && (
                <div className="inline-alert warn goal-unverified-notice" role="note">
                  <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow">
                    <span dir="auto">{t("goalUnverifiedNotice")}</span>
                  </div>
                </div>
              )}

              {detailSelected.error?.trim() && (
                <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
                  <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow">
                    <strong>{detailSelected.status === "failed" ? t("goalErrorTitle") : t("goalNoteTitle")}</strong>
                    <span dir="auto" style={{ overflowWrap: "anywhere" }}>{detailSelected.error}</span>
                  </div>
                </div>
              )}

              {detailError && (
                <div className="inline-alert error" role="alert" style={{ alignItems: "center" }}>
                  <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0 }} />
                  <div className="grow">
                    <span dir="auto" style={{ overflowWrap: "anywhere" }}>{detailError}</span>
                  </div>
                  <button type="button" className="btn btn-sm" onClick={() => { void loadDetail(detailSelected.id); }}>
                    <RefreshCw size={16} aria-hidden="true" /> {t("retry")}
                  </button>
                </div>
              )}

              {actionError && (
                <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
                  <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow">
                    <strong>{t("goalActionErrorTitle")}</strong>
                    <span dir="auto" style={{ overflowWrap: "anywhere" }}>{actionError}</span>
                  </div>
                </div>
              )}

              <div className="goal-criteria-box">
                <h3 className="goal-criteria-heading">
                  <ListChecks size={16} aria-hidden="true" /> {t("goalCriteriaHeading")}
                </h3>
                <p className="goal-criteria-text" dir="auto">{detailSelected.done_criteria || "—"}</p>
              </div>

              <div className="goal-meters">
                <div className="goal-meter-card">
                  <div className="goal-meter-head">
                    <span>{t("goalProgressRounds")}</span>
                    <bdi className="mono" dir="ltr">
                      {displayMetric(detailSelected.current_round)}/{displayMetric(detailSelected.max_rounds)}
                    </bdi>
                  </div>
                  <div
                    className="plan-progress-meter goal-meter-track goal-meter-rounds"
                    role="img"
                    aria-label={`${t("goalProgressRounds")}: ${displayMetric(detailSelected.current_round)}/${displayMetric(detailSelected.max_rounds)}`}
                  >
                    <span style={{ width: `${metricPercent(detailSelected.current_round, detailSelected.max_rounds)}%` }} />
                  </div>
                </div>
                <div className="goal-meter-card">
                  <div className="goal-meter-head">
                    <span>{t("goalTimeUsage")}</span>
                    <bdi className="mono" dir="ltr">
                      {displayMetric(detailSelected.used_seconds)}/{displayMetric(detailSelected.max_seconds)}s
                    </bdi>
                  </div>
                  <div
                    className="plan-progress-meter goal-meter-track goal-meter-time"
                    role="img"
                    aria-label={`${t("goalTimeUsage")}: ${displayMetric(detailSelected.used_seconds)}/${displayMetric(detailSelected.max_seconds)}s`}
                  >
                    <span style={{ width: `${metricPercent(detailSelected.used_seconds, detailSelected.max_seconds)}%` }} />
                  </div>
                </div>
                <div className="goal-meter-card">
                  <div className="goal-meter-head">
                    <span>{t("goalTokensUsage")}</span>
                    <bdi className="mono" dir="ltr">
                      {displayMetric(detailSelected.used_tokens)}/{displayMetric(detailSelected.max_tokens)}
                    </bdi>
                  </div>
                  <div
                    className="plan-progress-meter goal-meter-track goal-meter-tokens"
                    role="img"
                    aria-label={`${t("goalTokensUsage")}: ${displayMetric(detailSelected.used_tokens)}/${displayMetric(detailSelected.max_tokens)}`}
                  >
                    <span style={{ width: `${metricPercent(detailSelected.used_tokens, detailSelected.max_tokens)}%` }} />
                  </div>
                </div>
              </div>

              <section className="goal-subsection" aria-labelledby={`${uid}-goal-rounds-title`}>
                <h3 id={`${uid}-goal-rounds-title`} className="goal-subheading">
                  <ListChecks size={16} aria-hidden="true" />
                  {t("goalRoundsHeading")}
                  <span className="badge">{rounds.length}</span>
                </h3>
                {rounds.length === 0 ? (
                  <p className="goal-empty-note">{t("goalNoRounds")}</p>
                ) : (
                  <div className="goal-round-list">
                    {rounds.map((round) => <GoalRoundCard key={round.key} round={round} />)}
                  </div>
                )}
              </section>

              <section className="goal-subsection" aria-labelledby={`${uid}-goal-approach-title`}>
                <h3 id={`${uid}-goal-approach-title`} className="goal-subheading">
                  <History size={16} aria-hidden="true" />
                  {t("goalApproachHistoryHeading")}
                  <span className="badge">{approachHistory.length}</span>
                </h3>
                {approachHistory.length === 0 ? (
                  <p className="goal-empty-note">{t("goalApproachHistoryEmpty")}</p>
                ) : (
                  <ul className="goal-approach-list">
                    {approachHistory.map((entry) => (
                      <li key={entry.key} className="goal-approach-item">
                        {entry.roundNo !== null && (
                          <span className="badge mono" dir="ltr">#{entry.roundNo}</span>
                        )}
                        <p dir="auto">{entry.approach}</p>
                        {entry.reason && (
                          <p className="goal-approach-reason" dir="auto">
                            {t("goalApproachReason")}: {entry.reason}
                          </p>
                        )}
                        {entry.failureSignature && (
                          <code className="goal-approach-signature" dir="ltr">{entry.failureSignature}</code>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          ) : detailLoading ? (
            <div className="card plan-detail-loading" role="status" aria-live="polite">
              <Spinner /> {t("goalDetailLoading")}
            </div>
          ) : (
            <div className="card empty-state plan-detail-empty">
              <IconTile icon={Target} size={18} />
              <strong>{t("goalSelectPrompt")}</strong>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
