import { useCallback, useEffect, useId, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import {
  AlertTriangle, Ban, CheckCircle2, ChevronDown, ChevronUp, Clock, Info, Loader2, Play, Plus,
  RefreshCw, Search, ShieldCheck, Square, Target, Trash2, Workflow, XCircle, type LucideIcon,
} from "lucide-react";
import { api } from "../api";
import { useI18n, type Key, type Lang } from "../i18n";
import type {
  PlanCreatePayload, PlanDetail, PlanNode, PlanSummary,
} from "../types";
import { ErrorState, SkeletonCards, Spinner } from "../components/ui";
import IconTile from "../components/IconTile";
import GoalsTab from "./GoalsTab";
import {
  evidenceStatusHintKey, evidenceStatusLabelKey, normalizeEvidenceStatus,
} from "../lib/evidence";

type Notify = (msg: string, isError?: boolean) => void;

const PLAN_STATUS_ORDER = ["queued", "running", "completed", "verified", "reported_done", "failed", "stopped"] as const;
const MAX_PLAN_NODES = 20;
const MAX_PLAN_GOAL = 2000;
const MAX_NODE_ID = 64;
const MAX_NODE_TITLE = 200;
const MAX_NODE_PROMPT = 8000;
const NODE_ID_RE = /^[A-Za-z0-9._-]{1,64}$/;

interface PlanNodeDraft {
  key: number;
  id: string;
  title: string;
  prompt: string;
  dependsText: string;
  verify: boolean;
}

interface PlanFormState {
  goal: string;
  maxParallel: string;
  nodes: PlanNodeDraft[];
}

interface NodeFieldErrors {
  id: boolean;
  title: boolean;
  prompt: boolean;
  depends: boolean;
}

interface PlanValidation {
  ok: boolean;
  errors: string[];
  fieldErrors: {
    goal: boolean;
    maxParallel: boolean;
    nodes: Record<number, NodeFieldErrors>;
  };
}

function makeNodeDraft(key: number): PlanNodeDraft {
  return { key, id: "", title: "", prompt: "", dependsText: "", verify: false };
}

function planProgressOf(plan: PlanSummary): { total: number; done: number; failed: number } {
  const total = Number(plan.nodes_total ?? plan.node_count ?? 0);
  const done = Number(plan.nodes_done ?? plan.done_count ?? 0);
  const failed = Number(plan.nodes_failed ?? 0);
  return {
    total: Number.isFinite(total) ? total : 0,
    done: Number.isFinite(done) ? done : 0,
    failed: Number.isFinite(failed) ? failed : 0,
  };
}

function parsePlanDepends(text: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const part of String(text || "").split(/[,،\n]+/)) {
    const value = part.trim();
    if (value && !seen.has(value)) {
      seen.add(value);
      out.push(value);
    }
  }
  return out;
}

function buildPlanPayload(form: PlanFormState): PlanCreatePayload {
  return {
    goal: form.goal.trim(),
    max_parallel: Number(form.maxParallel),
    nodes: form.nodes.map((node) => ({
      id: node.id.trim(),
      title: node.title.trim(),
      prompt: node.prompt.trim(),
      depends_on: parsePlanDepends(node.dependsText),
      verify: node.verify,
    })),
  };
}

function validatePlanForm(form: PlanFormState, t: (key: Key) => string): PlanValidation {
  const errors: string[] = [];
  const fieldErrors: PlanValidation["fieldErrors"] = { goal: false, maxParallel: false, nodes: {} };
  const nodeErrors = (key: number): NodeFieldErrors => {
    if (!fieldErrors.nodes[key]) fieldErrors.nodes[key] = { id: false, title: false, prompt: false, depends: false };
    return fieldErrors.nodes[key];
  };

  if (!form.goal.trim()) {
    errors.push(t("planGoalRequired"));
    fieldErrors.goal = true;
  } else if (form.goal.trim().length > MAX_PLAN_GOAL) {
    errors.push(t("planGoalTooLong"));
    fieldErrors.goal = true;
  }
  const maxParallel = Number(form.maxParallel);
  if (!Number.isInteger(maxParallel) || maxParallel < 1 || maxParallel > 4) {
    errors.push(t("planMaxParallelInvalid"));
    fieldErrors.maxParallel = true;
  }
  if (form.nodes.length === 0) errors.push(t("planNodesRequired"));
  if (form.nodes.length > MAX_PLAN_NODES) errors.push(t("planNodesLimit"));

  const counts = new Map<string, number>();
  for (const node of form.nodes) {
    const id = node.id.trim();
    if (id) counts.set(id, (counts.get(id) || 0) + 1);
  }
  const knownIds = new Set(counts.keys());

  form.nodes.forEach((node, index) => {
    const label = `${t("planNodeLabel")} ${index + 1}`;
    const field = nodeErrors(node.key);
    const id = node.id.trim();
    if (!id) {
      errors.push(`${t("planNodeIdRequired")} (${label})`);
      field.id = true;
    } else if (!NODE_ID_RE.test(id) || id.length > MAX_NODE_ID) {
      errors.push(`${t("planNodeIdInvalid")} (${label})`);
      field.id = true;
    } else if ((counts.get(id) || 0) > 1) {
      errors.push(`${t("planNodeIdDuplicate")}: ${id} (${label})`);
      field.id = true;
    }
    if (!node.title.trim()) {
      errors.push(`${t("planNodeTitleRequired")} (${label})`);
      field.title = true;
    } else if (node.title.trim().length > MAX_NODE_TITLE) {
      errors.push(`${t("planNodeTitleTooLong")} (${label})`);
      field.title = true;
    }
    if (!node.prompt.trim()) {
      errors.push(`${t("planNodePromptRequired")} (${label})`);
      field.prompt = true;
    } else if (node.prompt.trim().length > MAX_NODE_PROMPT) {
      errors.push(`${t("planNodePromptTooLong")} (${label})`);
      field.prompt = true;
    }
    for (const dep of parsePlanDepends(node.dependsText)) {
      if (!knownIds.has(dep)) {
        errors.push(`${t("planDependencyMissing")}: ${dep} (${label})`);
        field.depends = true;
      }
    }
  });

  // فحص الدورات عبر DFS على الاعتماديات الصالحة (العقد ذات المعرفات الفريدة فقط)
  const adjacency = new Map<string, string[]>();
  for (const node of form.nodes) {
    const id = node.id.trim();
    if (!id || (counts.get(id) || 0) > 1 || adjacency.has(id)) continue;
    adjacency.set(id, parsePlanDepends(node.dependsText).filter((dep) => knownIds.has(dep)));
  }
  const visiting = new Map<string, 0 | 1 | 2>();
  let cycleFound = false;
  const visit = (id: string): boolean => {
    const state = visiting.get(id) || 0;
    if (state === 1) return true;
    if (state === 2) return false;
    visiting.set(id, 1);
    for (const dep of adjacency.get(id) || []) {
      if (adjacency.has(dep) && visit(dep)) return true;
    }
    visiting.set(id, 2);
    return false;
  };
  for (const id of adjacency.keys()) {
    if (visit(id)) { cycleFound = true; break; }
  }
  if (cycleFound) errors.push(t("planDependencyCycle"));

  return { ok: errors.length === 0, errors, fieldErrors };
}

function toPlanTimestamp(value: unknown): number {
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

function formatPlanDate(value: unknown, lang: Lang): string {
  const ms = toPlanTimestamp(value);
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

const PLAN_STATUS_META: Record<string, { labelKey: Key; badgeClass: string; icon: LucideIcon }> = {
  queued: { labelKey: "planStatusQueued", badgeClass: "", icon: Clock },
  running: { labelKey: "planStatusRunning", badgeClass: "badge-accent", icon: Loader2 },
  completed: { labelKey: "planStatusCompleted", badgeClass: "badge-ok", icon: CheckCircle2 },
  verified: { labelKey: "planStatusVerified", badgeClass: "badge-ok", icon: ShieldCheck },
  reported_done: { labelKey: "planStatusReportedDone", badgeClass: "badge-warn", icon: AlertTriangle },
  failed: { labelKey: "planStatusFailed", badgeClass: "badge-danger", icon: XCircle },
  stopped: { labelKey: "planStatusStopped", badgeClass: "", icon: Square },
};

const NODE_STATUS_META: Record<string, { labelKey: Key; badgeClass: string; icon: LucideIcon }> = {
  pending: { labelKey: "planNodeStatusPending", badgeClass: "", icon: Clock },
  running: { labelKey: "planNodeStatusRunning", badgeClass: "badge-accent", icon: Loader2 },
  done: { labelKey: "planNodeStatusDone", badgeClass: "badge-ok", icon: CheckCircle2 },
  failed: { labelKey: "planNodeStatusFailed", badgeClass: "badge-danger", icon: XCircle },
  skipped: { labelKey: "planNodeStatusSkipped", badgeClass: "", icon: Ban },
};

function PlanStatusBadge({ status }: { status: string }) {
  const { t } = useI18n();
  const meta = PLAN_STATUS_META[status];
  if (!meta) {
    return <span className="badge plan-status-badge"><Info size={16} aria-hidden="true" /> {status || "—"}</span>;
  }
  const Icon = meta.icon;
  return (
    <span className={`badge plan-status-badge ${meta.badgeClass}`.trim()}>
      <Icon size={16} aria-hidden="true" className={status === "running" ? "spin" : undefined} />
      {t(meta.labelKey)}
    </span>
  );
}

function PlanNodeStatusBadge({ status }: { status: string }) {
  const { t } = useI18n();
  const meta = NODE_STATUS_META[status];
  if (!meta) {
    return <span className="badge plan-node-status"><Info size={16} aria-hidden="true" /> {status || "—"}</span>;
  }
  const Icon = meta.icon;
  return (
    <span className={`badge plan-node-status ${meta.badgeClass}`.trim()}>
      <Icon size={16} aria-hidden="true" className={status === "running" ? "spin" : undefined} />
      {t(meta.labelKey)}
    </span>
  );
}

function NodeEvidenceBadge({ status }: { status?: string | null }) {
  const { t } = useI18n();
  const normalized = normalizeEvidenceStatus(status);
  if (!normalized) return null;
  const Icon = normalized === "verified" ? ShieldCheck : normalized === "reported_done" ? AlertTriangle : Info;
  const hint = t(evidenceStatusHintKey(normalized));
  return (
    <span className={`badge plan-evidence plan-evidence-${normalized}`} title={hint}>
      <Icon size={16} aria-hidden="true" />
      {t(evidenceStatusLabelKey(normalized))}
    </span>
  );
}

function groupNodesByLayer(nodes: PlanNode[]): { layer: number; nodes: PlanNode[] }[] {
  const byId = new Map<string, PlanNode>();
  for (const node of nodes) {
    if (node.node_id && !byId.has(node.node_id)) byId.set(node.node_id, node);
  }
  const memo = new Map<string, number>();
  const visiting = new Set<string>();
  const depth = (id: string): number => {
    if (memo.has(id)) return memo.get(id) as number;
    if (visiting.has(id)) return 0;
    visiting.add(id);
    let value = 0;
    const node = byId.get(id);
    for (const dep of node?.depends_on || []) {
      if (byId.has(dep)) value = Math.max(value, depth(dep) + 1);
    }
    visiting.delete(id);
    memo.set(id, value);
    return value;
  };
  const groups = new Map<number, PlanNode[]>();
  for (const node of nodes) {
    const layer = depth(node.node_id) + 1;
    const list = groups.get(layer) || [];
    list.push(node);
    groups.set(layer, list);
  }
  return Array.from(groups.entries())
    .sort((a, b) => a[0] - b[0])
    .map(([layer, list]) => ({ layer, nodes: list }));
}

function PlanNodeCard({ node }: { node: PlanNode }) {
  const { t } = useI18n();
  const [outputOpen, setOutputOpen] = useState(false);
  const outputId = useId();
  const deps = Array.isArray(node.depends_on) ? node.depends_on.filter(Boolean) : [];
  const output = typeof node.output === "string" ? node.output.trim() : "";
  const error = typeof node.error === "string" ? node.error.trim() : "";

  return (
    <article className={`card plan-node-card plan-node-${node.status}`}>
      <div className="plan-node-head">
        <span className="badge mono plan-node-id" dir="ltr">{node.node_id || "—"}</span>
        <h3 className="plan-node-title" dir="auto">{node.title || node.node_id || "—"}</h3>
        <PlanNodeStatusBadge status={node.status} />
        {node.verify && (
          <span className="badge plan-verify-badge">
            <ShieldCheck size={16} aria-hidden="true" /> {t("planVerifyBadge")}
          </span>
        )}
        <NodeEvidenceBadge status={node.evidence_status} />
      </div>

      {node.prompt?.trim() && <p className="plan-node-prompt" dir="auto">{node.prompt}</p>}

      {deps.length > 0 && (
        <div className="plan-node-deps">
          <span className="plan-node-meta-label">{t("planDependsOn")}:</span>
          {deps.map((dep) => <span key={dep} className="badge mono" dir="ltr">{dep}</span>)}
        </div>
      )}

      {error && (
        <div className="plan-node-error" role="alert">
          <span className="plan-node-error-title"><AlertTriangle size={16} aria-hidden="true" /> {t("planNodeError")}</span>
          <p dir="auto">{error}</p>
        </div>
      )}

      {output && (
        <div className="plan-node-output-wrap">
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
            <pre id={outputId} className="plan-node-output" dir="auto">{output}</pre>
          )}
        </div>
      )}
    </article>
  );
}

export default function PlansPanel({ notify }: { notify: Notify }) {
  const { t, lang } = useI18n();
  const tRef = useRef(t);
  tRef.current = t;
  const uid = useId();

  const [plans, setPlans] = useState<PlanSummary[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [selectedPlanId, setSelectedPlanId] = useState<string | number | null>(null);
  const [planDetail, setPlanDetail] = useState<PlanDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [actionBusy, setActionBusy] = useState<"run" | "stop" | null>(null);
  const [actionError, setActionError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [tab, setTab] = useState<"plans" | "goals">("plans");
  const [goalsRefreshNonce, setGoalsRefreshNonce] = useState(0);
  const [goalsRefreshing, setGoalsRefreshing] = useState(false);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const [form, setForm] = useState<PlanFormState>(() => ({
    goal: "", maxParallel: "2", nodes: [makeNodeDraft(1)],
  }));
  const nextNodeKeyRef = useRef(2);
  const [formAttempted, setFormAttempted] = useState(false);
  const [formError, setFormError] = useState<{ title: string; message: string } | null>(null);
  const [formBusy, setFormBusy] = useState<"create" | "create-run" | null>(null);
  const formBusyRef = useRef(false);

  const selectedPlanIdRef = useRef<string | number | null>(null);
  selectedPlanIdRef.current = selectedPlanId;
  const detailReqRef = useRef(0);
  const pollInFlightRef = useRef(false);

  const loadPlans = useCallback(async (silent = false) => {
    if (!silent) setListLoading(true);
    try {
      const data = await api.plans();
      const list = Array.isArray(data.plans) ? data.plans : [];
      setPlans(list);
      setListError("");
      const current = selectedPlanIdRef.current;
      if (current && !list.some((plan) => plan.id === current)) {
        selectedPlanIdRef.current = null;
        setSelectedPlanId(null);
        setPlanDetail(null);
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
      const res = await api.plan(id);
      if (requestId !== detailReqRef.current) return;
      setPlanDetail(res.plan as PlanDetail);
      setDetailError("");
    } catch (error) {
      if (requestId !== detailReqRef.current) return;
      if (!silent) setDetailError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === detailReqRef.current && !silent) setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPlans();
    return () => { detailReqRef.current += 1; };
  }, [loadPlans]);

  useEffect(() => {
    if (plans.length > 0 && !selectedPlanId) {
      const first = plans[0].id;
      selectedPlanIdRef.current = first;
      setSelectedPlanId(first);
    }
  }, [plans, selectedPlanId]);

  useEffect(() => {
    if (!selectedPlanId) {
      detailReqRef.current += 1;
      setPlanDetail(null);
      setDetailError("");
      setDetailLoading(false);
      setActionError("");
      return;
    }
    setActionError("");
    void loadDetail(selectedPlanId);
  }, [loadDetail, selectedPlanId]);

  const pollRefresh = useCallback(async () => {
    if (pollInFlightRef.current) return;
    pollInFlightRef.current = true;
    try {
      const data = await api.plans();
      const list = Array.isArray(data.plans) ? data.plans : [];
      setPlans(list);
      setListError("");
      const id = selectedPlanIdRef.current;
      if (id && list.some((plan) => plan.id === id)) {
        const res = await api.plan(id);
        if (selectedPlanIdRef.current === id) {
          setPlanDetail(res.plan as PlanDetail);
          setDetailError("");
        }
      }
    } catch {
      /* keep last known data during background polling */
    } finally {
      pollInFlightRef.current = false;
    }
  }, []);

  const hasActivePlan = plans.some((plan) => plan.status === "running" || plan.status === "queued")
    || planDetail?.status === "running" || planDetail?.status === "queued";

  useEffect(() => {
    if (tab !== "plans" || !hasActivePlan) return;
    const timer = window.setInterval(() => { void pollRefresh(); }, 2000);
    return () => window.clearInterval(timer);
  }, [tab, hasActivePlan, pollRefresh]);

  const validation = useMemo(() => validatePlanForm(form, t), [form, t]);
  const showErrors = formAttempted && !validation.ok;

  const updateNode = (key: number, patch: Partial<PlanNodeDraft>) => {
    setForm((prev) => ({
      ...prev,
      nodes: prev.nodes.map((node) => (node.key === key ? { ...node, ...patch } : node)),
    }));
  };

  const addNode = () => {
    if (form.nodes.length >= MAX_PLAN_NODES) return;
    const node = makeNodeDraft(nextNodeKeyRef.current++);
    setForm((prev) => ({ ...prev, nodes: [...prev.nodes, node] }));
  };

  const removeNode = (key: number) => {
    setForm((prev) => (prev.nodes.length <= 1 ? prev : { ...prev, nodes: prev.nodes.filter((node) => node.key !== key) }));
  };

  const submitPlan = async (runAfter: boolean) => {
    if (formBusyRef.current) return;
    setFormAttempted(true);
    const check = validatePlanForm(form, t);
    if (!check.ok) return;
    formBusyRef.current = true;
    setFormBusy(runAfter ? "create-run" : "create");
    setFormError(null);
    try {
      const payload = buildPlanPayload(form);
      const created = await api.createPlan(payload);
      let plan: PlanSummary & Partial<PlanDetail> = created.plan;
      let runError = "";
      if (runAfter && plan?.id) {
        try {
          const runRes = await api.runPlan(plan.id);
          if (runRes?.plan) plan = { ...plan, ...runRes.plan };
        } catch (error) {
          runError = (error as Error).message || t("errorOccurred");
        }
      }
      if (plan?.id) {
        setPlans((prev) => [plan as PlanSummary, ...prev.filter((item) => item.id !== plan.id)]);
        selectedPlanIdRef.current = plan.id;
        setSelectedPlanId(plan.id);
        setPlanDetail(Array.isArray(plan.nodes) ? plan as PlanDetail : null);
      }
      setForm({ goal: "", maxParallel: "2", nodes: [makeNodeDraft(nextNodeKeyRef.current++)] });
      setFormAttempted(false);
      if (runError) {
        setFormError({ title: t("planRunFailed"), message: runError });
        notify(runError, true);
      } else {
        notify(runAfter ? t("planCreatedAndStarted") : t("planCreated"));
      }
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setFormError({ title: t("planCreateFailed"), message });
      notify(message, true);
    } finally {
      formBusyRef.current = false;
      setFormBusy(null);
    }
  };

  const selectPlan = (id: string | number) => {
    if (id === selectedPlanIdRef.current) return;
    selectedPlanIdRef.current = id;
    setSelectedPlanId(id);
    setPlanDetail(null);
    setDetailLoading(true);
    setDetailError("");
    setActionError("");
  };

  const refreshAll = async () => {
    if (refreshing) return;
    setRefreshing(true);
    try {
      await loadPlans();
      const id = selectedPlanIdRef.current;
      if (id) await loadDetail(id);
    } finally {
      setRefreshing(false);
    }
  };

  const performPlanAction = async (action: "run" | "stop") => {
    if (!selectedPlanId || actionBusy) return;
    const id = selectedPlanId;
    setActionBusy(action);
    setActionError("");
    try {
      const res = action === "run" ? await api.runPlan(id) : await api.stopPlan(id);
      const updated = res?.plan;
      if (updated) {
        setPlans((prev) => prev.map((plan) => (plan.id === id ? { ...plan, ...updated } : plan)));
        if (selectedPlanIdRef.current === id) {
          setPlanDetail((prev) => {
            const base = prev && prev.id === id ? prev : null;
            if (Array.isArray((updated as PlanDetail).nodes)) return updated as PlanDetail;
            return base ? { ...base, ...updated } : (updated as PlanDetail);
          });
        }
      }
      notify(action === "run" ? t("planStarted") : t("planStopped"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setActionError(message);
      notify(message, true);
    } finally {
      setActionBusy(null);
    }
  };

  const filteredPlans = useMemo(() => {
    const query = search.trim().toLowerCase();
    return plans.filter((plan) => {
      if (statusFilter !== "all" && plan.status !== statusFilter) return false;
      if (!query) return true;
      return `${plan.goal} ${plan.id} ${plan.status}`.toLowerCase().includes(query);
    });
  }, [plans, search, statusFilter]);
  const hasFilters = Boolean(search.trim()) || statusFilter !== "all";
  const clearFilters = () => { setSearch(""); setStatusFilter("all"); };

  const detailNodes = Array.isArray(planDetail?.nodes) ? planDetail.nodes : [];
  const nodeGroups = useMemo(() => groupNodesByLayer(detailNodes), [detailNodes]);
  const computedDone = detailNodes.filter((node) => node.status === "done").length;
  const computedFailed = detailNodes.filter((node) => node.status === "failed").length;
  const detailTotal = Number(planDetail?.nodes_total ?? planDetail?.node_count ?? detailNodes.length ?? 0);
  const detailDone = Number(planDetail?.nodes_done ?? planDetail?.done_count ?? computedDone);
  const detailFailed = Number(planDetail?.nodes_failed ?? computedFailed);
  const detailPercent = detailTotal > 0 ? Math.min(100, Math.max(0, Math.round((detailDone / detailTotal) * 100))) : 0;
  const detailStatus = planDetail?.status || "";
  const canRun = detailStatus === "queued" || detailStatus === "stopped" || detailStatus === "failed";
  const canStop = detailStatus === "running";
  const headerRefreshing = tab === "plans" ? refreshing : goalsRefreshing;

  const handleHeaderRefresh = () => {
    if (tab === "plans") {
      void refreshAll();
    } else {
      setGoalsRefreshNonce((value) => value + 1);
    }
  };

  const handleTabKeyDown = (event: ReactKeyboardEvent<HTMLButtonElement>, current: "plans" | "goals") => {
    const order: Array<"plans" | "goals"> = ["plans", "goals"];
    const index = order.indexOf(current);
    let next = index;
    if (event.key === "ArrowRight") next = (index + (lang === "ar" ? -1 : 1) + order.length) % order.length;
    else if (event.key === "ArrowLeft") next = (index + (lang === "ar" ? 1 : -1) + order.length) % order.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = order.length - 1;
    else return;
    event.preventDefault();
    setTab(order[next]);
    tabRefs.current[next]?.focus();
  };

  return (
    <div className="panel-scroll">
      <div className="panel-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <div style={{ display: "flex", alignItems: "center", gap: "0.6rem" }}>
              <IconTile icon={Workflow} size={18} />
              <h1 className="panel-title" style={{ margin: 0 }}>{t("plans")}</h1>
            </div>
            <p className="panel-sub" style={{ marginTop: "0.35rem" }}>{tab === "goals" ? t("goalsSub") : t("plansSub")}</p>
          </div>
          <div className="panel-actions">
            <button
              type="button"
              className="btn"
              onClick={handleHeaderRefresh}
              disabled={headerRefreshing}
              aria-label={t("refresh")}
              title={t("refresh")}
            >
              <RefreshCw size={16} className={headerRefreshing ? "spin" : ""} aria-hidden="true" /> {t("refresh")}
            </button>
          </div>
        </div>

        <div className="plans-tabs" role="tablist" aria-label={t("plansTabsLabel")}>
          <button
            type="button"
            role="tab"
            id={`${uid}-tab-plans`}
            aria-selected={tab === "plans"}
            aria-controls={`${uid}-panel-plans`}
            tabIndex={tab === "plans" ? 0 : -1}
            ref={(node) => { tabRefs.current[0] = node; }}
            className={`plans-tab ${tab === "plans" ? "active" : ""}`.trim()}
            onClick={() => setTab("plans")}
            onKeyDown={(event) => handleTabKeyDown(event, "plans")}
          >
            <Workflow size={16} aria-hidden="true" /> {t("plansTabDag")}
          </button>
          <button
            type="button"
            role="tab"
            id={`${uid}-tab-goals`}
            aria-selected={tab === "goals"}
            aria-controls={`${uid}-panel-goals`}
            tabIndex={tab === "goals" ? 0 : -1}
            ref={(node) => { tabRefs.current[1] = node; }}
            className={`plans-tab ${tab === "goals" ? "active" : ""}`.trim()}
            onClick={() => setTab("goals")}
            onKeyDown={(event) => handleTabKeyDown(event, "goals")}
          >
            <Target size={16} aria-hidden="true" /> {t("goalsTab")}
          </button>
        </div>

        <div
          id={`${uid}-panel-plans`}
          role="tabpanel"
          aria-labelledby={`${uid}-tab-plans`}
          className="plans-tabpanel"
          hidden={tab !== "plans"}
        >
        <section className="card plan-create-card" aria-labelledby={`${uid}-create-title`}>
          <div className="settings-section-head">
            <IconTile icon={Plus} size={18} />
            <div className="settings-section-head-text">
              <h2 id={`${uid}-create-title`}>{t("planCreateTitle")}</h2>
            </div>
          </div>
          <form
            className="plan-create-form"
            noValidate
            onSubmit={(event) => { event.preventDefault(); void submitPlan(false); }}
          >
            <div className="plan-create-top">
              <div className="field">
                <label className="label" htmlFor={`${uid}-goal`}>
                  {t("planGoalLabel")} <span style={{ color: "var(--danger)" }} aria-hidden="true">*</span>
                </label>
                <textarea
                  id={`${uid}-goal`}
                  className="textarea"
                  style={{ minHeight: 72 }}
                  dir="auto"
                  value={form.goal}
                  placeholder={t("planGoalPlaceholder")}
                  aria-label={t("planGoalLabel")}
                  maxLength={MAX_PLAN_GOAL}
                  aria-required="true"
                  aria-invalid={showErrors && validation.fieldErrors.goal}
                  aria-describedby={showErrors && validation.fieldErrors.goal ? `${uid}-form-errors` : undefined}
                  disabled={formBusy !== null}
                  onChange={(event) => setForm((prev) => ({ ...prev, goal: event.target.value }))}
                />
              </div>
              <div className="field plan-max-parallel-field">
                <label className="label" htmlFor={`${uid}-parallel`}>{t("planMaxParallel")}</label>
                <input
                  id={`${uid}-parallel`}
                  className="input mono"
                  style={{ width: 96 }}
                  type="number"
                  min={1}
                  max={4}
                  step={1}
                  value={form.maxParallel}
                  aria-invalid={showErrors && validation.fieldErrors.maxParallel}
                  aria-describedby={`${uid}-parallel-hint${showErrors && validation.fieldErrors.maxParallel ? ` ${uid}-form-errors` : ""}`}
                  disabled={formBusy !== null}
                  onChange={(event) => setForm((prev) => ({ ...prev, maxParallel: event.target.value }))}
                />
                <div id={`${uid}-parallel-hint`} className="field-hint">{t("planMaxParallelHint")}</div>
              </div>
            </div>

            <fieldset className="plan-nodes-editor">
              <legend className="label">
                {t("planNodesLabel")} <span className="badge">{form.nodes.length}</span>
              </legend>
              <div className="plan-node-edit-list">
                {form.nodes.map((node, index) => {
                  const nodeFieldErrors = validation.fieldErrors.nodes[node.key];
                  const invalidField = (name: keyof NodeFieldErrors) => Boolean(showErrors && nodeFieldErrors?.[name]);
                  const fieldId = (name: string) => `${uid}-node-${node.key}-${name}`;
                  return (
                    <div key={node.key} className="plan-node-editor">
                      <div className="plan-node-editor-head">
                        <strong className="plan-node-editor-title">{t("planNodeLabel")} {index + 1}</strong>
                        <div style={{ flex: 1 }} />
                        <label className="plan-verify-check">
                          <input
                            type="checkbox"
                            checked={node.verify}
                            aria-label={`${t("planNodeVerify")} ${index + 1}`}
                            disabled={formBusy !== null}
                            onChange={(event) => updateNode(node.key, { verify: event.target.checked })}
                          />
                          <ShieldCheck size={16} aria-hidden="true" /> {t("planNodeVerify")}
                        </label>
                        <button
                          type="button"
                          className="btn btn-ghost btn-icon btn-xs"
                          onClick={() => removeNode(node.key)}
                          disabled={form.nodes.length <= 1 || formBusy !== null}
                          aria-label={`${t("planRemoveNode")} ${index + 1}`}
                          title={t("planRemoveNode")}
                        >
                          <Trash2 size={16} aria-hidden="true" />
                        </button>
                      </div>

                      <div className="plan-node-fields-grid">
                        <div className="field">
                          <label className="label" htmlFor={fieldId("id")}>{t("planNodeId")} <span style={{ color: "var(--danger)" }} aria-hidden="true">*</span></label>
                          <input
                            id={fieldId("id")}
                            className="input mono"
                            dir="ltr"
                            value={node.id}
                            placeholder={`n${index + 1}`}
                            maxLength={MAX_NODE_ID}
                            aria-required="true"
                            aria-label={`${t("planNodeId")} ${index + 1}`}
                            aria-invalid={invalidField("id")}
                            aria-describedby={invalidField("id") ? `${uid}-form-errors` : undefined}
                            autoComplete="off"
                            spellCheck={false}
                            disabled={formBusy !== null}
                            onChange={(event) => updateNode(node.key, { id: event.target.value })}
                          />
                        </div>
                        <div className="field">
                          <label className="label" htmlFor={fieldId("title")}>{t("planNodeTitle")} <span style={{ color: "var(--danger)" }} aria-hidden="true">*</span></label>
                          <input
                            id={fieldId("title")}
                            className="input"
                            dir="auto"
                            value={node.title}
                            maxLength={MAX_NODE_TITLE}
                            aria-required="true"
                            aria-label={`${t("planNodeTitle")} ${index + 1}`}
                            aria-invalid={invalidField("title")}
                            aria-describedby={invalidField("title") ? `${uid}-form-errors` : undefined}
                            disabled={formBusy !== null}
                            onChange={(event) => updateNode(node.key, { title: event.target.value })}
                          />
                        </div>
                      </div>

                      <div className="field">
                        <label className="label" htmlFor={fieldId("prompt")}>{t("planNodePrompt")} <span style={{ color: "var(--danger)" }} aria-hidden="true">*</span></label>
                        <textarea
                          id={fieldId("prompt")}
                          className="textarea"
                          style={{ minHeight: 62 }}
                          dir="auto"
                          value={node.prompt}
                          placeholder={t("planNodePromptPlaceholder")}
                          maxLength={MAX_NODE_PROMPT}
                          aria-required="true"
                          aria-label={`${t("planNodePrompt")} ${index + 1}`}
                          aria-invalid={invalidField("prompt")}
                          aria-describedby={invalidField("prompt") ? `${uid}-form-errors` : undefined}
                          disabled={formBusy !== null}
                          onChange={(event) => updateNode(node.key, { prompt: event.target.value })}
                        />
                      </div>

                      <div className="field">
                        <label className="label" htmlFor={fieldId("depends")}>{t("planNodeDepends")}</label>
                        <input
                          id={fieldId("depends")}
                          className="input mono"
                          dir="ltr"
                          value={node.dependsText}
                          placeholder={t("planNodeDependsPlaceholder")}
                          aria-label={`${t("planNodeDepends")} ${index + 1}`}
                          aria-invalid={invalidField("depends")}
                          aria-describedby={invalidField("depends") ? `${uid}-form-errors` : undefined}
                          autoComplete="off"
                          spellCheck={false}
                          disabled={formBusy !== null}
                          onChange={(event) => updateNode(node.key, { dependsText: event.target.value })}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
              <button
                type="button"
                className="btn btn-sm"
                onClick={addNode}
                disabled={form.nodes.length >= MAX_PLAN_NODES || formBusy !== null}
              >
                <Plus size={16} aria-hidden="true" /> {t("planAddNode")}
              </button>
            </fieldset>

            {showErrors && (
              <div id={`${uid}-form-errors`} className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
                <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <strong>{t("planFixErrors")}</strong>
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
                {formBusy === "create" ? t("planCreating") : t("planCreate")}
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => { void submitPlan(true); }}
                disabled={formBusy !== null}
              >
                {formBusy === "create-run" ? <Spinner /> : <Play size={16} aria-hidden="true" />}
                {formBusy === "create-run" ? t("planCreatingRunning") : t("planCreateRun")}
              </button>
            </div>
          </form>
        </section>

        <div className="plans-layout">
          <section className="plans-list-panel" aria-label={t("plansListLabel")}>
            <div className="plans-toolbar">
              <div className="plans-search-wrap">
                <Search size={16} aria-hidden="true" className="plans-search-icon" />
                <input
                  className="input"
                  style={{ paddingInlineStart: "2.1rem" }}
                  type="search"
                  dir="auto"
                  value={search}
                  placeholder={t("planSearchPlaceholder")}
                  aria-label={t("planSearchPlaceholder")}
                  onChange={(event) => setSearch(event.target.value)}
                />
              </div>
              <select
                className="select plans-filter-select"
                value={statusFilter}
                aria-label={t("planFilterStatus")}
                onChange={(event) => setStatusFilter(event.target.value)}
              >
                <option value="all">{t("planFilterAll")}</option>
                {PLAN_STATUS_ORDER.map((status) => (
                  <option key={status} value={status}>{t(PLAN_STATUS_META[status].labelKey)}</option>
                ))}
              </select>
            </div>

            {listLoading && plans.length === 0 ? (
              <SkeletonCards count={3} lines={2} />
            ) : listError && plans.length === 0 ? (
              <ErrorState message={listError} onRetry={() => { void loadPlans(); }} />
            ) : plans.length === 0 ? (
              <div className="empty-state">
                <IconTile icon={Workflow} size={18} />
                <strong>{t("planNoPlans")}</strong>
                <span>{t("planNoPlansHint")}</span>
              </div>
            ) : (
              <>
                {listError && (
                  <div style={{ marginBottom: "0.8rem" }}>
                    <ErrorState message={listError} onRetry={() => { void loadPlans(); }} />
                  </div>
                )}
                {filteredPlans.length === 0 ? (
                  <div className="empty-state">
                    <IconTile icon={Search} size={18} />
                    <strong>{t("planNoMatches")}</strong>
                    {hasFilters && (
                      <button type="button" className="btn btn-sm" onClick={clearFilters}>{t("planClearFilters")}</button>
                    )}
                  </div>
                ) : (
                  <ul className="plan-list">
                    {filteredPlans.map((plan) => {
                      const { total, done, failed } = planProgressOf(plan);
                      const selected = plan.id === selectedPlanId;
                      return (
                        <li key={plan.id}>
                          <button
                            type="button"
                            className={`plan-list-card ${selected ? "selected" : ""}`}
                            aria-pressed={selected}
                            onClick={() => selectPlan(plan.id)}
                          >
                            <div className="plan-list-card-head">
                              <strong className="plan-list-goal" dir="auto">{plan.goal || plan.id}</strong>
                              <PlanStatusBadge status={plan.status} />
                            </div>
                            <div className="plan-list-meta">
                              <span>{t("planProgress")}: <bdi className="mono" dir="ltr">{done}/{total}</bdi></span>
                              {failed > 0 && (
                                <span className="plan-list-failed">
                                  <XCircle size={16} aria-hidden="true" /> {t("planFailedNodesCount")}: {failed}
                                </span>
                              )}
                              <span>{t("planMaxParallelShort")}: {plan.max_parallel}</span>
                              <span>{t("planUpdatedAt")}: {formatPlanDate(plan.updated_at, lang)}</span>
                            </div>
                            {plan.error && <p className="plan-list-error" dir="auto">{plan.error}</p>}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </>
            )}
          </section>

          <section className="plan-detail-panel" aria-label={t("planDetailLabel")}>
            {!selectedPlanId ? (
              <div className="card empty-state plan-detail-empty">
                <IconTile icon={Workflow} size={18} />
                <strong>{t("planSelectPrompt")}</strong>
              </div>
            ) : detailLoading && !planDetail ? (
              <div className="card plan-detail-loading" role="status" aria-live="polite">
                <Spinner /> {t("planDetailLoading")}
              </div>
            ) : detailError && !planDetail ? (
              <ErrorState message={detailError} onRetry={() => { void loadDetail(selectedPlanId); }} />
            ) : planDetail ? (
              <div className="card plan-detail-card">
                <div className="plan-detail-head">
                  <div className="plan-detail-title-wrap">
                    <h2 className="plan-detail-goal" dir="auto">{planDetail.goal || planDetail.id}</h2>
                    <div className="plan-detail-badges">
                      <PlanStatusBadge status={planDetail.status} />
                      <span className="badge">
                        <Workflow size={16} aria-hidden="true" /> {t("planProgress")}:{" "}
                        <bdi className="mono" dir="ltr">{detailDone}/{detailTotal}</bdi>
                      </span>
                      {detailFailed > 0 && (
                        <span className="badge badge-danger">
                          <XCircle size={16} aria-hidden="true" /> {t("planFailedNodesCount")}: {detailFailed}
                        </span>
                      )}
                      <span className="badge">{t("planMaxParallelShort")}: {planDetail.max_parallel}</span>
                    </div>
                  </div>
                  <div className="plan-detail-actions">
                    {canRun && (
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={() => { void performPlanAction("run"); }}
                        disabled={actionBusy !== null}
                        aria-label={t("planRun")}
                        title={t("planRun")}
                      >
                        {actionBusy === "run" ? <Spinner /> : <Play size={16} aria-hidden="true" />}
                        {actionBusy === "run" ? t("planRunStarting") : t("planRun")}
                      </button>
                    )}
                    {canStop && (
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        onClick={() => { void performPlanAction("stop"); }}
                        disabled={actionBusy !== null}
                        aria-label={t("planStop")}
                        title={t("planStop")}
                      >
                        {actionBusy === "stop" ? <Spinner /> : <Square size={16} aria-hidden="true" />}
                        {actionBusy === "stop" ? t("planStopping") : t("planStop")}
                      </button>
                    )}
                  </div>
                </div>

                <div className="plan-detail-progress">
                  <div
                    className="plan-progress-meter"
                    role="img"
                    aria-label={`${t("planProgress")}: ${detailDone}/${detailTotal}`}
                  >
                    <span style={{ width: `${detailPercent}%` }} />
                  </div>
                  <span className="plan-detail-updated">
                    <Clock size={16} aria-hidden="true" /> {t("planUpdatedAt")}: {formatPlanDate(planDetail.updated_at, lang)}
                  </span>
                </div>

                {planDetail.error?.trim() && (
                  <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
                    <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                    <div className="grow">
                      <strong>{t("planPlanError")}</strong>
                      <span dir="auto" style={{ overflowWrap: "anywhere" }}>{planDetail.error}</span>
                    </div>
                  </div>
                )}

                {detailError && (
                  <div className="inline-alert error" role="alert" style={{ alignItems: "center" }}>
                    <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0 }} />
                    <div className="grow">
                      <span dir="auto" style={{ overflowWrap: "anywhere" }}>{detailError}</span>
                    </div>
                    <button type="button" className="btn btn-sm" onClick={() => { void loadDetail(planDetail.id); }}>
                      <RefreshCw size={16} aria-hidden="true" /> {t("retry")}
                    </button>
                  </div>
                )}

                {actionError && (
                  <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
                    <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                    <div className="grow">
                      <strong>{t("planActionErrorTitle")}</strong>
                      <span dir="auto" style={{ overflowWrap: "anywhere" }}>{actionError}</span>
                    </div>
                  </div>
                )}

                {detailNodes.length === 0 ? (
                  <div className="empty-state plan-nodes-empty">
                    <IconTile icon={Workflow} size={18} />
                    <strong>{t("planNoNodes")}</strong>
                  </div>
                ) : (
                  <div className="plan-node-groups">
                    {nodeGroups.map((group) => (
                      <section key={group.layer} className="plan-node-group" aria-labelledby={`${uid}-layer-${group.layer}`}>
                        <h3 id={`${uid}-layer-${group.layer}`} className="plan-node-group-title">
                          {t("planLayer")} {group.layer} <span className="badge">{group.nodes.length}</span>
                        </h3>
                        <div className="plan-node-list">
                          {group.nodes.map((node) => <PlanNodeCard key={node.node_id} node={node} />)}
                        </div>
                      </section>
                    ))}
                  </div>
                )}
              </div>
            ) : detailLoading ? (
              <div className="card plan-detail-loading" role="status" aria-live="polite">
                <Spinner /> {t("planDetailLoading")}
              </div>
            ) : (
              <div className="card empty-state plan-detail-empty">
                <IconTile icon={Workflow} size={18} />
                <strong>{t("planSelectPrompt")}</strong>
              </div>
            )}
          </section>
        </div>
        </div>

        <div
          id={`${uid}-panel-goals`}
          role="tabpanel"
          aria-labelledby={`${uid}-tab-goals`}
          className="plans-tabpanel"
          hidden={tab !== "goals"}
        >
          <GoalsTab
            notify={notify}
            active={tab === "goals"}
            refreshNonce={goalsRefreshNonce}
            onRefreshingChange={setGoalsRefreshing}
          />
        </div>
      </div>
    </div>
  );
}
