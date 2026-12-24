import type { Key } from "../i18n";
import type { ChannelSecretInfo, ChannelStatus } from "../types";

export type ChannelFieldKind = "text" | "url" | "url_https" | "list" | "bool" | "int" | "float" | "choice";

export interface ChannelFieldSpec {
  key: string;
  kind: ChannelFieldKind;
  labelKey: Key;
  default: string | number | boolean;
  pattern?: RegExp;
  listPattern?: RegExp;
  min?: number;
  max?: number;
  options?: { value: string; labelKey: Key }[];
}

export interface ChannelSecretSpec {
  key: string;
  labelKey: Key;
  optional?: boolean;
  minLength?: number;
}

export interface ChannelSpec {
  id: string;
  defaultName: string;
  description: string;
  allowField: string;
  allowListPattern: RegExp;
  secretFields: ChannelSecretSpec[];
  fields: ChannelFieldSpec[];
}

const BOT_PROFILE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
const DISCORD_ID = /^[0-9]{1,30}$/;
const SLACK_ID = /^[A-Za-z0-9_-]{1,64}$/;
const PHONE = /^\+?[0-9][0-9 _-]{4,24}$/;
const EMAIL = /^[^@\s]{1,120}@[^@\s]{1,200}$/;
const ENTITY = /^[A-Za-z0-9_.-]{1,160}$/;
const HOST = /^[A-Za-z0-9.-]{1,200}$/;
const SERVICE = /^[a-z0-9_]{1,64}\.[a-z0-9_]{1,64}$/;
const SIGNAL_PATH = /^[^\r\n\x00]{1,240}$/;
const FOLDER = /^[A-Za-z0-9_.\[\]/-]{1,80}$/;

const COMMON_TAIL: ChannelFieldSpec[] = [
  { key: "poll_interval", kind: "float", labelKey: "chFieldPollInterval", default: 30, min: 1, max: 3600 },
  { key: "rate_limit", kind: "int", labelKey: "chFieldRateLimit", default: 20, min: 1, max: 1000 },
  { key: "rate_window", kind: "float", labelKey: "chFieldRateWindow", default: 60, min: 1, max: 3600 },
];

function withCommon(fields: ChannelFieldSpec[], tail: ChannelFieldSpec[] = []): ChannelFieldSpec[] {
  return [
    ...fields,
    { key: "enabled", kind: "bool", labelKey: "chFieldEnabled", default: false },
    { key: "bot_profile_id", kind: "text", labelKey: "chFieldBotProfile", default: "", pattern: BOT_PROFILE },
    ...tail,
    ...COMMON_TAIL,
  ];
}

export const CHANNEL_SPECS: Record<string, ChannelSpec> = {
  discord: {
    id: "discord", defaultName: "Discord", description: "", allowField: "allowed_channels", allowListPattern: DISCORD_ID,
    secretFields: [
      { key: "bot_token", labelKey: "chFieldDiscordBotToken" },
      { key: "public_key", labelKey: "chFieldDiscordPublicKey", optional: true },
    ],
    fields: withCommon([
      { key: "application_id", kind: "text", labelKey: "chFieldApplicationId", default: "", pattern: /^[0-9]{5,30}$/ },
      { key: "api_base", kind: "url_https", labelKey: "chFieldApiBase", default: "https://discord.com/api/v10" },
      { key: "allowed_channels", kind: "list", labelKey: "chFieldAllowedChannels", default: "", listPattern: DISCORD_ID },
      { key: "allowed_users", kind: "list", labelKey: "chFieldAllowedUsers", default: "", listPattern: DISCORD_ID },
    ]),
  },
  slack: {
    id: "slack", defaultName: "Slack", description: "", allowField: "allowed_channels", allowListPattern: SLACK_ID,
    secretFields: [
      { key: "bot_token", labelKey: "chFieldSlackBotToken" },
      { key: "signing_secret", labelKey: "chFieldSigningSecret" },
    ],
    fields: withCommon([
      { key: "api_base", kind: "url_https", labelKey: "chFieldApiBase", default: "https://slack.com/api" },
      { key: "allowed_channels", kind: "list", labelKey: "chFieldAllowedChannels", default: "", listPattern: SLACK_ID },
      { key: "allowed_users", kind: "list", labelKey: "chFieldAllowedUsers", default: "", listPattern: SLACK_ID },
    ]),
  },
  whatsapp: {
    id: "whatsapp", defaultName: "WhatsApp", description: "", allowField: "allowed_numbers", allowListPattern: PHONE,
    secretFields: [
      { key: "access_token", labelKey: "chFieldWhatsappAccessToken" },
      { key: "verify_token", labelKey: "chFieldVerifyToken" },
      { key: "app_secret", labelKey: "chFieldAppSecret", optional: true },
    ],
    fields: withCommon([
      { key: "phone_number_id", kind: "text", labelKey: "chFieldPhoneNumberId", default: "", pattern: /^[0-9]{3,30}$/ },
      { key: "api_base", kind: "url_https", labelKey: "chFieldApiBase", default: "https://graph.facebook.com/v18.0" },
      { key: "allowed_numbers", kind: "list", labelKey: "chFieldAllowedNumbers", default: "", listPattern: PHONE },
    ]),
  },
  signal: {
    id: "signal", defaultName: "Signal", description: "", allowField: "allowed_numbers", allowListPattern: PHONE,
    secretFields: [{ key: "account_number", labelKey: "chFieldAccountNumber" }],
    fields: withCommon([
      { key: "signal_cli_path", kind: "text", labelKey: "chFieldSignalCliPath", default: "signal-cli", pattern: SIGNAL_PATH },
      { key: "allowed_numbers", kind: "list", labelKey: "chFieldAllowedNumbers", default: "", listPattern: PHONE },
    ], [{ key: "rpc_timeout", kind: "float", labelKey: "chFieldRpcTimeout", default: 10, min: 0.5, max: 120 }]),
  },
  email: {
    id: "email", defaultName: "Email", description: "", allowField: "allowed_senders", allowListPattern: EMAIL,
    secretFields: [
      { key: "imap_password", labelKey: "chFieldImapPassword" },
      { key: "smtp_password", labelKey: "chFieldSmtpPassword" },
    ],
    fields: withCommon([
      { key: "imap_host", kind: "text", labelKey: "chFieldImapHost", default: "", pattern: HOST },
      { key: "imap_port", kind: "int", labelKey: "chFieldImapPort", default: 993, min: 1, max: 65535 },
      { key: "imap_username", kind: "text", labelKey: "chFieldImapUsername", default: "" },
      { key: "imap_ssl", kind: "bool", labelKey: "chFieldImapSsl", default: true },
      { key: "smtp_host", kind: "text", labelKey: "chFieldSmtpHost", default: "", pattern: HOST },
      { key: "smtp_port", kind: "int", labelKey: "chFieldSmtpPort", default: 587, min: 1, max: 65535 },
      { key: "smtp_username", kind: "text", labelKey: "chFieldSmtpUsername", default: "" },
      { key: "smtp_tls", kind: "choice", labelKey: "chFieldSmtpTls", default: "starttls", options: [
        { value: "starttls", labelKey: "chTlsStarttls" },
        { value: "ssl", labelKey: "chTlsSsl" },
        { value: "none", labelKey: "chTlsNone" },
      ] },
      { key: "from_address", kind: "text", labelKey: "chFieldFromAddress", default: "", pattern: EMAIL },
      { key: "folder", kind: "text", labelKey: "chFieldFolder", default: "INBOX", pattern: FOLDER },
      { key: "allowed_senders", kind: "list", labelKey: "chFieldAllowedSenders", default: "", listPattern: EMAIL },
      { key: "subject_prefix", kind: "text", labelKey: "chFieldSubjectPrefix", default: "[KAI]", pattern: /^[^\r\n]{0,60}$/ },
    ]),
  },
  homeassistant: {
    id: "homeassistant", defaultName: "Home Assistant", description: "", allowField: "allowed_entities", allowListPattern: ENTITY,
    secretFields: [
      { key: "token", labelKey: "chFieldHaToken" },
      { key: "webhook_secret", labelKey: "chFieldWebhookSecret", optional: true, minLength: 8 },
    ],
    fields: withCommon([
      { key: "base_url", kind: "url", labelKey: "chFieldHaBaseUrl", default: "" },
      { key: "notify_service", kind: "text", labelKey: "chFieldNotifyService", default: "notify.persistent_notification", pattern: SERVICE },
      { key: "reply_service", kind: "text", labelKey: "chFieldReplyService", default: "", pattern: SERVICE },
      { key: "allowed_entities", kind: "list", labelKey: "chFieldAllowedEntities", default: "", listPattern: ENTITY },
    ]),
  },
};

export function channelSpec(id: string): ChannelSpec | null {
  return CHANNEL_SPECS[id] || null;
}

export function channelSecrets(spec: ChannelSpec, status: ChannelStatus): Record<string, ChannelSecretInfo> {
  const out: Record<string, ChannelSecretInfo> = {};
  const raw = status.secrets && typeof status.secrets === "object" ? status.secrets : null;
  for (let i = 0; i < spec.secretFields.length; i += 1) {
    const field = spec.secretFields[i];
    const entry = raw ? raw[field.key] : undefined;
    let info: ChannelSecretInfo = { set: false, last4: "" };
    if (entry && typeof entry === "object") {
      info = {
        set: Boolean((entry as ChannelSecretInfo).set),
        last4: typeof (entry as ChannelSecretInfo).last4 === "string" ? (entry as ChannelSecretInfo).last4 : "",
      };
    } else if (!raw && i === 0 && typeof status.token_set === "boolean") {
      info = { set: status.token_set, last4: typeof status.last4 === "string" ? status.last4 : "" };
    }
    out[field.key] = info;
  }
  return out;
}

export function maskSecretLast4(last4: string): string {
  if (!last4) return "••••";
  if (last4.startsWith("•")) return last4;
  return `••••${last4}`;
}

export type ChannelFormValues = Record<string, string | boolean>;

export function initialChannelValues(spec: ChannelSpec, status: ChannelStatus): ChannelFormValues {
  const out: ChannelFormValues = {};
  for (const field of spec.fields) {
    let raw: unknown = status[field.key];
    if (field.key === "enabled" && typeof status.configured_enabled === "boolean") raw = status.configured_enabled;
    if (raw === undefined || raw === null) raw = field.default;
    if (field.kind === "bool") out[field.key] = Boolean(raw);
    else if (field.kind === "list") out[field.key] = Array.isArray(raw) ? raw.map(String).join(", ") : String(raw);
    else out[field.key] = String(raw);
  }
  return out;
}

export function parseListInput(value: unknown): string[] {
  const raw = Array.isArray(value) ? value.join(",") : String(value ?? "");
  const seen = new Set<string>();
  const out: string[] = [];
  for (const token of raw.split(/[\n,،]+/).map((item) => item.trim()).filter(Boolean)) {
    if (!seen.has(token)) {
      seen.add(token);
      out.push(token);
    }
  }
  return out;
}

export function buildChannelPayload(
  spec: ChannelSpec,
  values: ChannelFormValues,
  secrets: Record<string, string>,
  t: (key: Key) => string,
): { payload: Record<string, unknown>; errors: Record<string, string> } {
  const payload: Record<string, unknown> = {};
  const errors: Record<string, string> = {};
  for (const field of spec.fields) {
    const raw = values[field.key];
    if (field.kind === "bool") {
      payload[field.key] = Boolean(raw);
      continue;
    }
    if (field.kind === "list") {
      const items = parseListInput(raw);
      if (items.length > 200) errors[field.key] = t("chInvalidList");
      else if (items.some((item) => item.length > 200 || (field.listPattern && !field.listPattern.test(item)))) {
        errors[field.key] = t("chInvalidList");
      } else {
        payload[field.key] = items;
      }
      continue;
    }
    if (field.kind === "choice") {
      const value = String(raw ?? "").trim();
      const option = field.options?.find((item) => item.value === value.toLowerCase());
      if (!option) errors[field.key] = t("chFieldInvalidChoice");
      else payload[field.key] = option.value;
      continue;
    }
    if (field.kind === "int" || field.kind === "float") {
      const text = String(raw ?? "").trim();
      const num = Number(text);
      const bad = !text || !Number.isFinite(num)
        || (field.min !== undefined && num < field.min)
        || (field.max !== undefined && num > field.max)
        || (field.kind === "int" && !Number.isInteger(num));
      if (bad) errors[field.key] = t(field.kind === "int" ? "chFieldInvalidInt" : "chFieldInvalidNumber");
      else payload[field.key] = num;
      continue;
    }
    const text = String(raw ?? "").trim();
    if (field.kind === "url" || field.kind === "url_https") {
      const max = field.max ?? 500;
      if (text.length > max || /[\u0000-\u001f]/.test(text)) {
        errors[field.key] = t(field.kind === "url_https" ? "chInvalidUrlHttps" : "chInvalidUrl");
      } else if (text) {
        const normalized = text.replace(/\/+$/, "");
        const ok = field.kind === "url_https" ? /^https:\/\/[^\s]+$/.test(normalized) : /^https?:\/\/[^\s]+$/.test(normalized);
        if (!ok) errors[field.key] = t(field.kind === "url_https" ? "chInvalidUrlHttps" : "chInvalidUrl");
        else payload[field.key] = normalized;
      } else {
        payload[field.key] = "";
      }
      continue;
    }
    if (text.length > 256 || /[\u0000-\u001f]/.test(text)) {
      errors[field.key] = t("chFieldInvalidPattern");
    } else if (field.pattern && text && !field.pattern.test(text)) {
      errors[field.key] = t("chFieldInvalidPattern");
    } else {
      payload[field.key] = text;
    }
  }
  for (const secret of spec.secretFields) {
    const raw = String(secrets[secret.key] ?? "").trim();
    if (!raw) continue;
    if (raw.length > 4096 || /[\u0000-\u001f]/.test(raw)) {
      errors[`secret:${secret.key}`] = t("chSecretTooLong");
    } else if (secret.minLength && raw.length < secret.minLength) {
      errors[`secret:${secret.key}`] = t("chSecretTooShort");
    } else {
      payload[secret.key] = raw;
    }
  }
  return { payload, errors };
}
