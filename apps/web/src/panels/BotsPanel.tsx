import { useCallback, useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle, Ban, Bot, BookOpen, Check, Clock, Code2, Cpu, FileText, FolderOpen, LayoutTemplate,
  LifeBuoy, Link2, Mail, MessageSquare, Pencil, Plus, RefreshCw, RotateCcw, Star, Trash2,
  type LucideIcon,
} from "lucide-react";
import { api } from "../api";
import { useI18n, type Lang } from "../i18n";
import type {
  BotConversation, BotCreatePayload, BotInfo, BotResponse, BotsResponse, BotTemplate, RevokedSkill,
  SkillSummary,
} from "../types";
import { dedupeSkills, dedupeSkillsByName, mergeRevokedWarnings, revokedTargetLabel, revokedWarningKey } from "../lib/skills";
import { ErrorState, Modal, SkeletonCards, Spinner } from "../components/ui";
import IconTile from "../components/IconTile";

type Notify = (msg: string, isError?: boolean) => void;
type BotFormMode = "create" | "edit";

const MAX_PERSONA = 8000;

function emptyForm(lang: Lang): BotFormState {
  return {
    name: "", slug: "", title: "", description: "", avatar: "", persona: "",
    provider: "", model: "", skill_names: [], workspace_subdir: "",
    language: lang === "en" ? "en" : "ar", approval_policy: "inherit",
  };
}

function channelsOf(channels: BotInfo["channels"]): string[] {
  const raw: unknown = channels;
  const found: string[] = [];
  const add = (value: unknown) => {
    if (typeof value !== "string") return;
    const trimmed = value.trim();
    if (trimmed && !found.includes(trimmed)) found.push(trimmed);
  };
  if (Array.isArray(raw)) {
    for (const item of raw) {
      if (item && typeof item === "object") {
        const record = item as Record<string, unknown>;
        add(record.id ?? record.channel ?? record.name ?? record.type);
      } else {
        add(item);
      }
    }
  } else if (raw && typeof raw === "object") {
    for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
      if (value !== false && value !== null && value !== undefined) add(key);
    }
  } else {
    add(raw);
  }
  return found;
}

function parseBotDate(value: number | string | null | undefined): Date | null {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return null;
    return new Date(value < 1e12 ? value * 1000 : value);
  }
  const trimmed = String(value).trim();
  if (!trimmed) return null;
  if (/^\d+(\.\d+)?$/.test(trimmed)) {
    const numeric = Number(trimmed);
    if (!Number.isFinite(numeric)) return null;
    return new Date(numeric < 1e12 ? numeric * 1000 : numeric);
  }
  const date = new Date(trimmed);
  return Number.isNaN(date.getTime()) ? null : date;
}

function formatBotDate(value: number | string | null | undefined, lang: Lang): string {
  const date = parseBotDate(value);
  if (!date) return "—";
  try {
    return new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : "en", {
      dateStyle: "medium", timeStyle: "short",
    }).format(date);
  } catch {
    return date.toLocaleString();
  }
}

function avatarText(bot: BotInfo): string {
  const raw = (bot.avatar || "").trim();
  if (raw) return raw;
  const first = Array.from((bot.name || "").trim())[0];
  return first || "?";
}

function templateIcon(template: BotTemplate): LucideIcon {
  const key = `${template.icon || ""} ${template.id}`.toLowerCase();
  if (key.includes("mail") || key.includes("envelope")) return Mail;
  if (key.includes("code") || key.includes("review")) return Code2;
  if (key.includes("research") || key.includes("source")) return BookOpen;
  if (key.includes("file")) return FolderOpen;
  if (key.includes("report") || key.includes("editor")) return FileText;
  if (key.includes("support") || key.includes("help")) return LifeBuoy;
  return Bot;
}

interface BotFormState {
  name: string;
  slug: string;
  title: string;
  description: string;
  avatar: string;
  persona: string;
  provider: string;
  model: string;
  skill_names: string[];
  workspace_subdir: string;
  language: Lang;
  approval_policy: "inherit" | "always_ask";
}

function BotCard({
  bot, isDefault, onEdit, onConversations, onApply, onDelete,
}: {
  bot: BotInfo;
  isDefault: boolean;
  onEdit: (bot: BotInfo) => void;
  onConversations: (bot: BotInfo) => void;
  onApply: (bot: BotInfo) => void;
  onDelete: (bot: BotInfo) => void;
}) {
  const { t, lang } = useI18n();
  const headingId = useId();
  const noteId = useId();
  const channels = channelsOf(bot.channels);
  const skillCount = Array.isArray(bot.skill_names) ? bot.skill_names.length : 0;
  const modelLabel = [bot.provider, bot.model].map((part) => (part || "").trim()).filter(Boolean).join("/")
    || t("botsGeneralModel");

  return (
    <article className="card bot-card" aria-labelledby={headingId}>
      <div className="bot-card-head">
        <div className="bot-avatar" aria-hidden="true" title={bot.avatar || undefined}>
          {avatarText(bot)}
        </div>
        <div className="bot-card-head-main">
          <div className="bot-card-title-row">
            <h2 id={headingId} className="bot-card-name" dir="auto">{bot.name || bot.slug || bot.id}</h2>
            {isDefault && (
              <span className="badge badge-accent">
                <Star size={16} aria-hidden="true" /> {t("botsDefaultBadge")}
              </span>
            )}
          </div>
          <div className="bot-slug mono" dir="ltr">@{bot.slug || bot.id}</div>
          {bot.title && <div className="bot-card-role" dir="auto">{bot.title}</div>}
        </div>
      </div>

      {bot.description && <p className="bot-card-desc" dir="auto">{bot.description}</p>}

      <dl className="bot-meta">
        <div className="bot-meta-row">
          <dt><Cpu size={16} aria-hidden="true" /> {t("model")}</dt>
          <dd><bdi className="mono" dir="ltr">{modelLabel}</bdi></dd>
        </div>
        <div className="bot-meta-row">
          <dt><BookOpen size={16} aria-hidden="true" /> {t("botsSkillsLabel")}</dt>
          <dd>{skillCount}</dd>
        </div>
        <div className="bot-meta-row">
          <dt><Link2 size={16} aria-hidden="true" /> {t("botsChannelsLabel")}</dt>
          <dd>
            {channels.length > 0 ? (
              <span className="bot-channels">
                {channels.map((channel) => (
                  <span key={channel} className="badge" dir="ltr">{channel}</span>
                ))}
              </span>
            ) : (
              <span>{t("botsNoChannels")}</span>
            )}
          </dd>
        </div>
        <div className="bot-meta-row">
          <dt><Clock size={16} aria-hidden="true" /> {t("botsUpdatedLabel")}</dt>
          <dd>{formatBotDate(bot.updated_at, lang)}</dd>
        </div>
      </dl>

      <div className="bot-card-actions">
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => onEdit(bot)}
          aria-label={`${t("edit")}: ${bot.name || bot.id}`}
        >
          <Pencil size={16} aria-hidden="true" /> {t("edit")}
        </button>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => onConversations(bot)}
          aria-label={`${t("botsConversations")}: ${bot.name || bot.id}`}
        >
          <MessageSquare size={16} aria-hidden="true" /> {t("botsConversations")}
        </button>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => onApply(bot)}
          aria-label={`${t("botsApplyTemplate")}: ${bot.name || bot.id}`}
        >
          <LayoutTemplate size={16} aria-hidden="true" /> {t("botsApplyTemplate")}
        </button>
        <button
          type="button"
          className="btn btn-sm btn-danger"
          onClick={() => onDelete(bot)}
          disabled={isDefault}
          aria-label={`${t("delete")}: ${bot.name || bot.id}`}
          aria-describedby={isDefault ? noteId : undefined}
          title={isDefault ? t("botsDeleteDefaultDisabled") : undefined}
        >
          <Trash2 size={16} aria-hidden="true" /> {t("delete")}
        </button>
      </div>
      {isDefault && <p id={noteId} className="bot-default-note">{t("botsDefaultNoDelete")}</p>}
    </article>
  );
}

function TemplatePicker({
  templates, value, onChange, includeEmpty, disabled = false, label,
}: {
  templates: BotTemplate[];
  value: string | null;
  onChange: (id: string | null) => void;
  includeEmpty: boolean;
  disabled?: boolean;
  label: string;
}) {
  const { t } = useI18n();
  const radioName = useId();
  return (
    <fieldset className="bot-skills-box" disabled={disabled}>
      <legend className="label">{label}</legend>
      <div className="bot-templates">
        {includeEmpty && (
          <label className={`bot-template-card ${value === null ? "selected" : ""}`}>
            <input
              type="radio"
              name={radioName}
              value=""
              checked={value === null}
              onChange={() => onChange(null)}
            />
            <span>
              <span className="bot-template-title">
                <Bot size={16} aria-hidden="true" /> {t("botsEmptyBot")}
              </span>
              <span className="bot-template-desc">{t("botsEmptyBotDesc")}</span>
            </span>
          </label>
        )}
        {templates.map((template) => {
          const Icon = templateIcon(template);
          const selected = value === template.id;
          return (
            <label key={template.id} className={`bot-template-card ${selected ? "selected" : ""}`}>
              <input
                type="radio"
                name={radioName}
                value={template.id}
                checked={selected}
                onChange={() => onChange(template.id)}
              />
              <span>
                <span className="bot-template-title">
                  <Icon size={16} aria-hidden="true" /> <span dir="auto">{template.name}</span>
                </span>
                {template.title && template.title !== template.name && (
                  <span className="bot-template-desc" dir="auto">{template.title}</span>
                )}
                {template.description && (
                  <span className="bot-template-desc" dir="auto">{template.description}</span>
                )}
                {(template.skill_names || []).length > 0 && (
                  <span className="bot-template-skills">
                    {template.skill_names.map((name) => (
                      <span key={name} className="badge mono">{name}</span>
                    ))}
                  </span>
                )}
              </span>
            </label>
          );
        })}
      </div>
      {templates.length === 0 && <p className="field-hint">{t("botsApplyNoTemplates")}</p>}
    </fieldset>
  );
}

function BotFormDialog({
  mode, bot, templates, skills, revokedSkills, skillsLoading, skillsLoaded, skillsError,
  onRetrySkills, onClose, onSaved,
}: {
  mode: BotFormMode;
  bot?: BotInfo | null;
  templates: BotTemplate[];
  skills: SkillSummary[];
  revokedSkills: RevokedSkill[];
  skillsLoading: boolean;
  skillsLoaded: boolean;
  skillsError: string;
  onRetrySkills: () => void;
  onClose: () => void;
  onSaved: (bot: BotInfo, mode: BotFormMode) => void;
}) {
  const { t, lang } = useI18n();
  const uid = useId();
  const editing = mode === "edit" ? (bot || null) : null;
  const [form, setForm] = useState<BotFormState>(() => (editing ? {
    name: editing.name || "",
    slug: editing.slug || "",
    title: editing.title || "",
    description: editing.description || "",
    avatar: editing.avatar || "",
    persona: editing.persona || "",
    provider: editing.provider || "",
    model: editing.model || "",
    skill_names: Array.isArray(editing.skill_names) ? [...editing.skill_names] : [],
    workspace_subdir: editing.workspace_subdir || "",
    language: editing.language === "en" ? "en" : "ar",
    approval_policy: editing.approval_policy === "always_ask" ? "always_ask" : "inherit",
  } : emptyForm(lang)));
  const [templateId, setTemplateId] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState("");
  const [errorStatus, setErrorStatus] = useState(0);

  const availableSet = useMemo(() => new Set(skills.map((skill) => skill.name)), [skills]);
  const selectedAvailable = useMemo(
    () => form.skill_names.filter((name) => availableSet.has(name)),
    [form.skill_names, availableSet],
  );
  const activeTemplate = useMemo(
    () => (mode === "create" && templateId ? templates.find((template) => template.id === templateId) || null : null),
    [mode, templateId, templates],
  );
  const templateMissing = useMemo(() => {
    if (!activeTemplate || !skillsLoaded) return [];
    return (activeTemplate.skill_names || []).filter((name) => !availableSet.has(name));
  }, [activeTemplate, skillsLoaded, availableSet]);
  const editingUnavailable = useMemo(() => {
    if (!editing || !skillsLoaded) return [];
    return (editing.skill_names || []).filter((name) => !availableSet.has(name));
  }, [editing, skillsLoaded, availableSet]);

  const skillsPending = skillsLoading || (!skillsLoaded && !skillsError);
  const selectedCount = skillsLoaded ? selectedAvailable.length : form.skill_names.length;
  const nameRequiredError = formError === t("botsNameRequired");

  const requestClose = () => {
    if (!submitting) onClose();
  };

  const chooseTemplate = (id: string | null) => {
    setTemplateId(id);
    setFormError("");
    setErrorStatus(0);
    if (!id) {
      setForm(emptyForm(lang));
      return;
    }
    const template = templates.find((item) => item.id === id);
    if (!template) return;
    setForm((prev) => ({
      ...prev,
      name: template.name || "",
      title: template.title || "",
      description: template.description || "",
      persona: template.persona || "",
      language: template.language === "en" ? "en" : "ar",
      skill_names: Array.isArray(template.skill_names) ? [...template.skill_names] : [],
    }));
  };

  const toggleSkill = (name: string, checked: boolean) => {
    setForm((prev) => {
      const base = prev.skill_names.filter((item) => availableSet.has(item));
      const next = checked
        ? (base.includes(name) ? base : [...base, name])
        : base.filter((item) => item !== name);
      return { ...prev, skill_names: next };
    });
  };

  const skillsForPayload = (): string[] => {
    if (skillsLoaded) return selectedAvailable;
    if (mode === "edit" && editing) return Array.isArray(editing.skill_names) ? [...editing.skill_names] : [];
    return [...form.skill_names];
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (submitting) return;
    const name = form.name.trim();
    if (!name) {
      setFormError(t("botsNameRequired"));
      setErrorStatus(0);
      return;
    }
    if (form.persona.length > MAX_PERSONA) {
      setFormError(t("botsPersonaTooLong"));
      setErrorStatus(0);
      return;
    }
    if (mode === "edit" && !editing) return;

    setSubmitting(true);
    setFormError("");
    setErrorStatus(0);

    const provider = form.provider.trim();
    const model = form.model.trim();
    const payload: BotCreatePayload = {
      name,
      title: form.title.trim(),
      description: form.description.trim(),
      avatar: form.avatar.trim(),
      persona: form.persona,
      provider: provider || null,
      model: model || null,
      skill_names: skillsForPayload(),
      workspace_subdir: form.workspace_subdir.trim(),
      language: form.language,
      approval_policy: form.approval_policy,
    };

    try {
      let res: BotResponse;
      if (mode === "edit" && editing) {
        res = await api.updateBot(editing.id, payload);
        setSubmitting(false);
        onSaved(res.bot, "edit");
      } else {
        const createPayload: BotCreatePayload = { ...payload };
        const slug = form.slug.trim();
        if (slug) createPayload.slug = slug;
        if (templateId) createPayload.template_id = templateId;
        res = await api.createBot(createPayload);
        setSubmitting(false);
        onSaved(res.bot, "create");
      }
    } catch (e) {
      const err = e as Error & { status?: number };
      setFormError(err.message || t("errorOccurred"));
      setErrorStatus(typeof err.status === "number" ? err.status : 0);
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open
      title={editing ? `${t("botsEditTitle")}: ${editing.name}` : t("botsCreateTitle")}
      onClose={requestClose}
      maxWidth={700}
    >
      <form className="bot-form-grid" onSubmit={submit} noValidate>
        {mode === "create" && (
          <div className="field">
            <TemplatePicker
              templates={templates}
              value={templateId}
              onChange={chooseTemplate}
              includeEmpty
              disabled={submitting}
              label={t("botsTemplatePick")}
            />
            <div className="field-hint">{t("botsTemplateHint")}</div>
          </div>
        )}

        <div className="field-row-2">
          <div className="field">
            <label className="label" htmlFor={`${uid}-name`}>
              {t("name")} <span style={{ color: "var(--danger)" }} aria-hidden="true">*</span>
            </label>
            <input
              id={`${uid}-name`}
              className="input"
              dir="auto"
              value={form.name}
              required
              aria-required="true"
              aria-invalid={nameRequiredError || undefined}
              disabled={submitting}
              onChange={(event) => {
                setForm({ ...form, name: event.target.value });
                if (formError) { setFormError(""); setErrorStatus(0); }
              }}
            />
            {nameRequiredError && <div className="field-error" role="alert">{t("botsNameRequired")}</div>}
          </div>
          <div className="field">
            <label className="label" htmlFor={`${uid}-slug`}>
              {t("botsSlugLabel")}
              {mode === "create" && <span style={{ fontWeight: 400 }}> ({t("optional")})</span>}
            </label>
            <input
              id={`${uid}-slug`}
              className="input mono"
              dir="ltr"
              value={form.slug}
              readOnly={mode === "edit"}
              aria-readonly={mode === "edit" ? "true" : undefined}
              aria-invalid={errorStatus === 409 || undefined}
              aria-describedby={`${uid}-slug-hint`}
              disabled={submitting}
              autoComplete="off"
              spellCheck={false}
              onChange={(event) => {
                if (mode === "edit") return;
                setForm({ ...form, slug: event.target.value });
                if (errorStatus === 409) { setFormError(""); setErrorStatus(0); }
              }}
            />
            <div id={`${uid}-slug-hint`} className="field-hint">
              {mode === "edit" ? t("botsSlugHintEdit") : t("botsSlugHintCreate")}
            </div>
          </div>
        </div>

        <div className="field-row-2">
          <div className="field">
            <label className="label" htmlFor={`${uid}-title`}>{t("botsTitleLabel")}</label>
            <input
              id={`${uid}-title`}
              className="input"
              dir="auto"
              value={form.title}
              disabled={submitting}
              onChange={(event) => setForm({ ...form, title: event.target.value })}
            />
          </div>
          <div className="field">
            <label className="label" htmlFor={`${uid}-avatar`}>{t("botsAvatarLabel")}</label>
            <input
              id={`${uid}-avatar`}
              className="input"
              dir="auto"
              value={form.avatar}
              aria-describedby={`${uid}-avatar-hint`}
              placeholder="AB"
              disabled={submitting}
              onChange={(event) => setForm({ ...form, avatar: event.target.value })}
            />
            <div id={`${uid}-avatar-hint`} className="field-hint">{t("botsAvatarHint")}</div>
          </div>
        </div>

        <div className="field">
          <label className="label" htmlFor={`${uid}-desc`}>{t("description")}</label>
          <textarea
            id={`${uid}-desc`}
            className="textarea"
            style={{ minHeight: 70 }}
            dir="auto"
            value={form.description}
            disabled={submitting}
            onChange={(event) => setForm({ ...form, description: event.target.value })}
          />
        </div>

        <div className="field">
          <label className="label" htmlFor={`${uid}-persona`}>{t("botsPersonaLabel")}</label>
          <textarea
            id={`${uid}-persona`}
            className="textarea"
            style={{ minHeight: 120 }}
            dir="auto"
            maxLength={MAX_PERSONA}
            value={form.persona}
            aria-describedby={`${uid}-persona-hint`}
            disabled={submitting}
            onChange={(event) => setForm({ ...form, persona: event.target.value.slice(0, MAX_PERSONA) })}
          />
          <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", flexWrap: "wrap" }}>
            <div id={`${uid}-persona-hint`} className="field-hint">{t("botsPersonaHint")}</div>
            <div className="bot-char-count" aria-live="polite">{form.persona.length} / {MAX_PERSONA}</div>
          </div>
        </div>

        <div className="field">
          <div className="field-row-2">
            <div className="field">
              <label className="label" htmlFor={`${uid}-provider`}>
                {t("provider")} <span style={{ fontWeight: 400 }}>({t("optional")})</span>
              </label>
              <input
                id={`${uid}-provider`}
                className="input mono"
                dir="ltr"
                autoComplete="off"
                spellCheck={false}
                value={form.provider}
                placeholder={t("botsProviderPlaceholder")}
                disabled={submitting}
                onChange={(event) => setForm({ ...form, provider: event.target.value })}
              />
            </div>
            <div className="field">
              <label className="label" htmlFor={`${uid}-model`}>
                {t("model")} <span style={{ fontWeight: 400 }}>({t("optional")})</span>
              </label>
              <input
                id={`${uid}-model`}
                className="input mono"
                dir="ltr"
                autoComplete="off"
                spellCheck={false}
                value={form.model}
                placeholder={t("botsModelPlaceholder")}
                disabled={submitting}
                onChange={(event) => setForm({ ...form, model: event.target.value })}
              />
            </div>
          </div>
          <div className="field-hint">{t("botsModelHint")}</div>
        </div>

        <div className="field-row-2">
          <div className="field">
            <label className="label" htmlFor={`${uid}-language`}>{t("language")}</label>
            <select
              id={`${uid}-language`}
              className="select"
              value={form.language}
              disabled={submitting}
              onChange={(event) => setForm({ ...form, language: event.target.value === "en" ? "en" : "ar" })}
            >
              <option value="ar">{t("botsLangAr")}</option>
              <option value="en">{t("botsLangEn")}</option>
            </select>
          </div>
          <div className="field">
            <label className="label" htmlFor={`${uid}-approval`}>{t("botsApprovalLabel")}</label>
            <select
              id={`${uid}-approval`}
              className="select"
              value={form.approval_policy}
              aria-describedby={`${uid}-approval-hint`}
              disabled={submitting}
              onChange={(event) => setForm({
                ...form,
                approval_policy: event.target.value === "always_ask" ? "always_ask" : "inherit",
              })}
            >
              <option value="inherit">{t("botsApprovalInherit")}</option>
              <option value="always_ask">{t("botsApprovalAlwaysAsk")}</option>
            </select>
            <div id={`${uid}-approval-hint`} className="field-hint">{t("botsApprovalHint")}</div>
          </div>
        </div>

        <div className="field">
          <label className="label" htmlFor={`${uid}-workspace`}>{t("botsWorkspaceLabel")}</label>
          <input
            id={`${uid}-workspace`}
            className="input mono"
            dir="ltr"
            autoComplete="off"
            spellCheck={false}
            value={form.workspace_subdir}
            placeholder={t("botsWorkspacePlaceholder")}
            aria-describedby={`${uid}-workspace-hint`}
            disabled={submitting}
            onChange={(event) => setForm({ ...form, workspace_subdir: event.target.value })}
          />
          <div id={`${uid}-workspace-hint`} className="field-hint">{t("botsWorkspaceHint")}</div>
        </div>

        <fieldset className="bot-skills-box" aria-describedby={`${uid}-skills-hint`}>
          <legend className="label">
            {t("botsSkillsPickerLabel")} <span className="badge">{selectedCount}</span>
          </legend>
          <div id={`${uid}-skills-hint`} className="field-hint" style={{ marginBottom: "0.35rem" }}>
            {t("botsSkillsPickerHint")}
          </div>
          {skillsPending && (
            <div className="bot-conv-loading" role="status" aria-live="polite">
              <Spinner /> {t("botsSkillsLoading")}
            </div>
          )}
          {skillsError && (
            <div className="inline-alert error" role="alert" style={{ alignItems: "center", marginBottom: "0.5rem" }}>
              <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0 }} />
              <div className="grow">
                <strong>{t("botsSkillsLoadError")}</strong>
                <span dir="auto" style={{ overflowWrap: "anywhere" }}>{skillsError}</span>
              </div>
              <button type="button" className="btn btn-sm" onClick={onRetrySkills} disabled={skillsLoading}>
                {skillsLoading ? <Spinner /> : <RotateCcw size={16} aria-hidden="true" />} {t("retry")}
              </button>
            </div>
          )}
          {skillsLoaded && skills.length === 0 && (
            <p className="field-hint" style={{ margin: 0 }}>{t("botsSkillsNone")}</p>
          )}
          {skillsLoaded && skills.length > 0 && (
            <div className="bot-skills-list">
              {skills.map((skill) => (
                <label key={skill.name} className="bot-skill-option">
                  <input
                    type="checkbox"
                    checked={form.skill_names.includes(skill.name)}
                    disabled={submitting}
                    onChange={(event) => toggleSkill(skill.name, event.target.checked)}
                  />
                  <span className="bot-skill-text">
                    <span className="bot-skill-name mono">{skill.name}</span>
                    {skill.description && <span className="bot-skill-desc" dir="auto">{skill.description}</span>}
                  </span>
                </label>
              ))}
            </div>
          )}
          {skillsLoaded && revokedSkills.length > 0 && (
            <div className="inline-alert warn bot-revoked-skills" role="status">
              <Ban size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <strong>{t("botsRevokedSkillsNotice")}</strong>
                <p className="skill-note">{t("botsRevokedSkillsHint")}</p>
                <ul className="skill-error-list bot-revoked-list">
                  {revokedSkills.map((entry) => (
                    <li key={revokedWarningKey(entry)} dir="auto">
                      <span className="mono" dir="ltr">{revokedTargetLabel(entry)}</span>
                      {" — "}
                      <span>{entry.reason?.trim() ? entry.reason : "—"}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}
          {skillsLoaded && templateMissing.length > 0 && (
            <div className="inline-alert warn" role="status" style={{ marginTop: "0.5rem", alignItems: "flex-start" }}>
              <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <span>{t("botsTemplateSkillsMissing")}</span>{" "}
                <span className="mono" dir="ltr">{templateMissing.join(", ")}</span>
              </div>
            </div>
          )}
          {skillsLoaded && editingUnavailable.length > 0 && (
            <div className="inline-alert warn" role="status" style={{ marginTop: "0.5rem", alignItems: "flex-start" }}>
              <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="grow">
                <span>{t("botsUnavailableSkillsExisting")}</span>{" "}
                <span className="mono" dir="ltr">{editingUnavailable.join(", ")}</span>
              </div>
            </div>
          )}
        </fieldset>

        {formError && !nameRequiredError && (
          <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
            <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <div className="grow">
              <strong>{t("botsFormErrorTitle")}</strong>
              <span dir="auto" style={{ overflowWrap: "anywhere" }}>{formError}</span>
            </div>
          </div>
        )}

        <div className="bot-form-actions">
          <button type="button" className="btn" onClick={requestClose} disabled={submitting}>{t("cancel")}</button>
          <button type="submit" className="btn btn-primary" disabled={submitting}>
            {submitting ? <Spinner /> : mode === "edit" ? <Check size={16} aria-hidden="true" /> : <Plus size={16} aria-hidden="true" />}
            {submitting
              ? (mode === "edit" ? t("saving") : t("creating"))
              : (mode === "edit" ? t("botsSaveAction") : t("botsCreateAction"))}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function ApplyTemplateDialog({
  bot, templates, onClose, onApplied,
}: {
  bot: BotInfo;
  templates: BotTemplate[];
  onClose: () => void;
  onApplied: (bot: BotInfo) => void;
}) {
  const { t } = useI18n();
  const [templateId, setTemplateId] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const requestClose = () => { if (!busy) onClose(); };

  const apply = async () => {
    if (!templateId || busy) return;
    setBusy(true);
    setError("");
    try {
      const res = await api.applyBotTemplate(bot.id, templateId);
      setBusy(false);
      onApplied(res.bot);
    } catch (e) {
      setError((e as Error).message || t("errorOccurred"));
      setBusy(false);
    }
  };

  return (
    <Modal open title={`${t("botsApplyTitle")}: ${bot.name}`} onClose={requestClose} maxWidth={600}>
      <div className="bot-form-grid">
        <div className="inline-alert warn" role="note" style={{ alignItems: "flex-start" }}>
          <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div className="grow"><span>{t("botsApplyWarning")}</span></div>
        </div>
        <TemplatePicker
          templates={templates}
          value={templateId || null}
          onChange={(id) => { setTemplateId(id || ""); if (error) setError(""); }}
          includeEmpty={false}
          disabled={busy}
          label={t("botsApplyPick")}
        />
        {error && (
          <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
            <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <div className="grow">
              <strong>{t("botsApplyErrorTitle")}</strong>
              <span dir="auto" style={{ overflowWrap: "anywhere" }}>{error}</span>
            </div>
          </div>
        )}
        <div className="bot-form-actions">
          <button type="button" className="btn" onClick={requestClose} disabled={busy}>{t("cancel")}</button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => { void apply(); }}
            disabled={busy || !templateId || templates.length === 0}
          >
            {busy ? <Spinner /> : <LayoutTemplate size={16} aria-hidden="true" />}
            {busy ? t("botsApplying") : t("botsApplyConfirm")}
          </button>
        </div>
      </div>
    </Modal>
  );
}

function DeleteBotDialog({
  bot, onClose, onDeleted,
}: {
  bot: BotInfo;
  onClose: () => void;
  onDeleted: (id: string) => void;
}) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const requestClose = () => { if (!busy) onClose(); };

  const remove = async () => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await api.deleteBot(bot.id);
      setBusy(false);
      onDeleted(bot.id);
    } catch (e) {
      setError((e as Error).message || t("errorOccurred"));
      setBusy(false);
    }
  };

  return (
    <Modal open title={t("botsDeleteTitle")} onClose={requestClose} maxWidth={460}>
      <div className="bot-form-grid">
        <p className="bot-dialog-note">{t("botsDeleteConfirm")}</p>
        <div className="bot-confirm-details">
          <div><strong>{t("name")}:</strong> <span dir="auto">{bot.name}</span></div>
          <div><strong>{t("botsSlugLabel")}:</strong> <bdi className="mono" dir="ltr">@{bot.slug}</bdi></div>
        </div>
        {error && (
          <div className="inline-alert error" role="alert" style={{ alignItems: "flex-start" }}>
            <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <div className="grow">
              <strong>{t("botsDeleteErrorTitle")}</strong>
              <span dir="auto" style={{ overflowWrap: "anywhere" }}>{error}</span>
            </div>
          </div>
        )}
        <div className="bot-form-actions">
          <button type="button" className="btn" onClick={requestClose} disabled={busy}>{t("cancel")}</button>
          <button type="button" className="btn btn-danger" onClick={() => { void remove(); }} disabled={busy}>
            {busy ? <Spinner /> : <Trash2 size={16} aria-hidden="true" />}
            {busy ? t("botsDeleting") : t("botsDeleteConfirmAction")}
          </button>
        </div>
      </div>
    </Modal>
  );
}

function ConversationsDialog({ bot, onClose }: { bot: BotInfo; onClose: () => void }) {
  const { t, lang } = useI18n();
  const [conversations, setConversations] = useState<BotConversation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const requestRef = useRef(0);

  const load = useCallback(() => {
    const requestId = ++requestRef.current;
    setLoading(true);
    setError("");
    api.botConversations(bot.id)
      .then((res) => {
        if (requestId !== requestRef.current) return;
        setConversations(Array.isArray(res.conversations) ? res.conversations : []);
      })
      .catch((e) => {
        if (requestId !== requestRef.current) return;
        setError((e as Error).message || t("errorOccurred"));
      })
      .finally(() => {
        if (requestId === requestRef.current) setLoading(false);
      });
  }, [bot.id, t]);

  useEffect(() => {
    load();
    return () => { requestRef.current += 1; };
  }, [load]);

  return (
    <Modal open title={`${t("botsConversationsTitle")}: ${bot.name}`} onClose={onClose} maxWidth={620}>
      {loading ? (
        <div className="bot-conv-loading" role="status" aria-live="polite" aria-busy="true">
          <Spinner /> {t("botsConvLoading")}
        </div>
      ) : error ? (
        <ErrorState message={error} onRetry={load} />
      ) : conversations.length === 0 ? (
        <div className="empty-state">
          <IconTile icon={MessageSquare} size={16} />
          <strong>{t("botsConvEmpty")}</strong>
        </div>
      ) : (
        <ul className="bot-conv-list">
          {conversations.map((conversation, index) => {
            const sessionId = conversation.session_id || conversation.id || "";
            const channel = (conversation.channel || "").trim();
            const chatId = conversation.chat_id;
            const hasChatId = chatId !== undefined && chatId !== null && chatId !== "";
            return (
              <li key={`${sessionId || "conversation"}-${index}`} className="bot-conv-item">
                <div className="bot-conv-title" dir="auto">
                  {conversation.title || sessionId || "—"}
                </div>
                <div className="bot-conv-meta">
                  <span className="badge">
                    <Link2 size={16} aria-hidden="true" /> {channel || "—"}
                  </span>
                  {hasChatId && (
                    <span>
                      <span className="sr-only">{t("botsConvChatId")}: </span>
                      <bdi className="mono" dir="ltr">{String(chatId)}</bdi>
                    </span>
                  )}
                  <span>
                    <Clock size={16} aria-hidden="true" />{" "}
                    <span className="sr-only">{t("botsConvUpdated")}: </span>
                    {formatBotDate(conversation.updated_at, lang)}
                  </span>
                </div>
                {sessionId && (
                  <div className="bot-conv-id mono" dir="ltr">
                    {t("botsConvSession")}: {sessionId}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Modal>
  );
}

interface BotsPanelProps {
  notify: Notify;
  openCreateSignal?: number;
  onCreateSignalHandled?: () => void;
  onBotsChanged?: (data: BotsResponse) => void;
}

type FormDialogState =
  | { key: number; mode: "create" }
  | { key: number; mode: "edit"; bot: BotInfo };

export default function BotsPanel({
  notify, openCreateSignal = 0, onCreateSignalHandled, onBotsChanged,
}: BotsPanelProps) {
  const { t } = useI18n();
  const tRef = useRef(t);
  tRef.current = t;
  const onBotsChangedRef = useRef(onBotsChanged);
  onBotsChangedRef.current = onBotsChanged;
  const onCreateSignalHandledRef = useRef(onCreateSignalHandled);
  onCreateSignalHandledRef.current = onCreateSignalHandled;

  const [data, setData] = useState<BotsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [skills, setSkills] = useState<SkillSummary[]>([]);
  const [revokedSkills, setRevokedSkills] = useState<RevokedSkill[]>([]);
  const [skillsLoading, setSkillsLoading] = useState(true);
  const [skillsLoaded, setSkillsLoaded] = useState(false);
  const [skillsError, setSkillsError] = useState("");
  const [formDialog, setFormDialog] = useState<FormDialogState | null>(null);
  const [applyBot, setApplyBot] = useState<BotInfo | null>(null);
  const [deleteBot, setDeleteBot] = useState<BotInfo | null>(null);
  const [convBot, setConvBot] = useState<BotInfo | null>(null);
  const dialogKeyRef = useRef(0);
  const dataRef = useRef<BotsResponse | null>(null);
  dataRef.current = data;

  const loadBots = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.bots();
      const normalized: BotsResponse = {
        bots: Array.isArray(res.bots) ? res.bots : [],
        templates: Array.isArray(res.templates) ? res.templates : [],
        default_bot_id: res.default_bot_id || "",
      };
      setData(normalized);
      setLoadError("");
      onBotsChangedRef.current?.(normalized);
    } catch (e) {
      setLoadError((e as Error).message || tRef.current("errorOccurred"));
    } finally {
      setLoading(false);
    }
  }, []);

  const loadSkills = useCallback(async () => {
    setSkillsLoading(true);
    try {
      const res = await api.skills();
      const rawSkills = Array.isArray(res.skills) ? res.skills : [];
      const revokedWarnings = mergeRevokedWarnings(Array.isArray(res.revoked) ? res.revoked : [], rawSkills);
      const revokedNames = new Set(revokedWarnings.map((entry) => entry.name).filter(Boolean));
      const available = dedupeSkillsByName(dedupeSkills(rawSkills).filter((skill) => (
        !revokedNames.has(skill.name)
        && skill.revoked !== true
        && skill.enabled !== false
        && skill.disabled !== true
        && skill.source_trusted !== false
      )));
      setSkills(available);
      setRevokedSkills(revokedWarnings);
      setSkillsError("");
      setSkillsLoaded(true);
    } catch (e) {
      setSkillsError((e as Error).message || tRef.current("errorOccurred"));
    } finally {
      setSkillsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadBots();
    void loadSkills();
  }, [loadBots, loadSkills]);

  const ensureSkills = useCallback(() => {
    if (!skillsLoaded && !skillsLoading) void loadSkills();
  }, [skillsLoaded, skillsLoading, loadSkills]);

  const openCreate = useCallback(() => {
    setFormDialog({ key: ++dialogKeyRef.current, mode: "create" });
    ensureSkills();
  }, [ensureSkills]);

  const openCreateRef = useRef(openCreate);
  openCreateRef.current = openCreate;

  useEffect(() => {
    if (!openCreateSignal) return;
    openCreateRef.current();
    onCreateSignalHandledRef.current?.();
  }, [openCreateSignal]);

  const openEdit = useCallback((bot: BotInfo) => {
    setFormDialog({ key: ++dialogKeyRef.current, mode: "edit", bot });
    ensureSkills();
  }, [ensureSkills]);

  const applyNextData = useCallback((next: BotsResponse) => {
    setData(next);
    onBotsChangedRef.current?.(next);
  }, []);

  const handleSaved = useCallback((bot: BotInfo, mode: BotFormMode) => {
    const current = dataRef.current || { bots: [], templates: [], default_bot_id: "" };
    const bots = mode === "create"
      ? [...current.bots.filter((item) => item.id !== bot.id), bot]
      : current.bots.map((item) => (item.id === bot.id ? bot : item));
    const next: BotsResponse = {
      ...current,
      bots,
      default_bot_id: current.default_bot_id || (bot.is_default ? bot.id : ""),
    };
    applyNextData(next);
    setFormDialog(null);
    notify(mode === "create" ? t("botsCreated") : t("botsUpdated"));
  }, [applyNextData, notify, t]);

  const handleApplied = useCallback((updated: BotInfo) => {
    const current = dataRef.current;
    if (current) {
      applyNextData({
        ...current,
        bots: current.bots.map((item) => (item.id === updated.id ? updated : item)),
      });
    }
    setApplyBot(null);
    notify(t("botsApplied"));
  }, [applyNextData, notify, t]);

  const handleDeleted = useCallback((id: string) => {
    const current = dataRef.current;
    if (current) {
      applyNextData({ ...current, bots: current.bots.filter((item) => item.id !== id) });
    }
    setDeleteBot(null);
    notify(t("botsDeleted"));
  }, [applyNextData, notify, t]);

  const bots = data?.bots || [];
  const templates = data?.templates || [];
  const defaultBotId = data?.default_bot_id || bots.find((bot) => bot.is_default)?.id || "";
  const isDefaultBot = (bot: BotInfo) => bot.is_default || (defaultBotId ? bot.id === defaultBotId : false);

  const requestDelete = (bot: BotInfo) => {
    if (isDefaultBot(bot)) return;
    setDeleteBot(bot);
  };

  const refreshAll = () => {
    void loadBots();
    void loadSkills();
  };

  return (
    <div className="panel-scroll">
      <div className="panel-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <div style={{ display: "flex", alignItems: "center", gap: "0.6rem" }}>
              <IconTile icon={Bot} size={18} />
              <h1 className="panel-title" style={{ margin: 0 }}>{t("bots")}</h1>
            </div>
            <p className="panel-sub" style={{ marginTop: "0.35rem" }}>{t("botsSub")}</p>
          </div>
          <div className="panel-actions">
            <button
              type="button"
              className="btn"
              onClick={refreshAll}
              disabled={loading}
              aria-label={t("refresh")}
            >
              <RefreshCw size={16} className={loading ? "spin" : ""} aria-hidden="true" /> {t("refresh")}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={openCreate}
              disabled={loading && !data}
            >
              <Plus size={16} aria-hidden="true" /> {t("botsNew")}
            </button>
          </div>
        </div>

        {loading && !data ? (
          <SkeletonCards count={3} lines={3} />
        ) : loadError && !data ? (
          <ErrorState message={loadError} onRetry={() => { void loadBots(); }} />
        ) : (
          <>
            {loadError && (
              <div className="bot-load-error">
                <ErrorState message={loadError} onRetry={() => { void loadBots(); }} />
              </div>
            )}

            {bots.length === 0 ? (
              <div className="empty-state">
                <IconTile icon={Bot} size={18} />
                <strong>{t("botsEmpty")}</strong>
                <span>{t("botsEmptyHint")}</span>
                <button type="button" className="btn btn-primary btn-sm" onClick={openCreate}>
                  <Plus size={16} aria-hidden="true" /> {t("botsNew")}
                </button>
              </div>
            ) : (
              <div className="bots-grid">
                {bots.map((bot) => (
                  <BotCard
                    key={bot.id}
                    bot={bot}
                    isDefault={isDefaultBot(bot)}
                    onEdit={openEdit}
                    onConversations={setConvBot}
                    onApply={setApplyBot}
                    onDelete={requestDelete}
                  />
                ))}
              </div>
            )}
          </>
        )}

        {formDialog && (
          <BotFormDialog
            key={`${formDialog.mode}-${formDialog.key}`}
            mode={formDialog.mode}
            bot={formDialog.mode === "edit" ? formDialog.bot : null}
            templates={templates}
            skills={skills}
            revokedSkills={revokedSkills}
            skillsLoading={skillsLoading}
            skillsLoaded={skillsLoaded}
            skillsError={skillsError}
            onRetrySkills={() => { void loadSkills(); }}
            onClose={() => setFormDialog(null)}
            onSaved={handleSaved}
          />
        )}
        {applyBot && (
          <ApplyTemplateDialog
            bot={applyBot}
            templates={templates}
            onClose={() => setApplyBot(null)}
            onApplied={handleApplied}
          />
        )}
        {deleteBot && (
          <DeleteBotDialog
            bot={deleteBot}
            onClose={() => setDeleteBot(null)}
            onDeleted={handleDeleted}
          />
        )}
        {convBot && (
          <ConversationsDialog bot={convBot} onClose={() => setConvBot(null)} />
        )}
      </div>
    </div>
  );
}
