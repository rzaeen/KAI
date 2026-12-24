import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import BotsPanel from "../panels/BotsPanel";
import BotSwitcher from "../components/BotSwitcher";
import Sidebar from "../components/Sidebar";
import { api } from "../api";
import type {
  BotInfo, BotsResponse, BotTemplate, SkillSummary, SkillsResponse,
} from "../types";

vi.mock("../api", () => ({
  api: {
    bots: vi.fn(),
    botTemplates: vi.fn(),
    bot: vi.fn(),
    createBot: vi.fn(),
    updateBot: vi.fn(),
    deleteBot: vi.fn(),
    applyBotTemplate: vi.fn(),
    botConversations: vi.fn(),
    skills: vi.fn(),
  },
}));

const notify = vi.fn();

const defaultBot: BotInfo = {
  id: "bot-default",
  slug: "kai",
  name: "كاي",
  title: "المساعد العام",
  description: "البوت الافتراضي الذي يرث إعدادات KAI العامة.",
  avatar: "🤖",
  persona: "أنت كاي، مساعد عربي أولاً.",
  provider: null,
  model: null,
  skill_names: ["file-management"],
  disabled_skills: [],
  allowed_tools: [],
  workspace_subdir: "",
  language: "ar",
  approval_policy: "inherit",
  channels: ["web"],
  is_default: true,
  created_at: 1700000000,
  updated_at: 1700000500,
};

const mailBot: BotInfo = {
  id: "bot-mail",
  slug: "mail-assistant",
  name: "مساعد البريد",
  title: "فرز الوارد",
  description: "يرتب الرسائل ويقترح مسودات رد.",
  avatar: "📬",
  persona: "أنت مساعد بريد دقيق.",
  provider: "ollama",
  model: "qwen2.5:7b",
  skill_names: ["file-management"],
  disabled_skills: [],
  allowed_tools: [],
  workspace_subdir: "bots/mail",
  language: "ar",
  approval_policy: "always_ask",
  channels: ["telegram"],
  is_default: false,
  created_at: 1700000100,
  updated_at: 1700000200,
};

const templates: BotTemplate[] = [
  {
    id: "mail-assistant", name: "مساعد البريد", title: "فرز الرسائل",
    description: "قالب تجريبي للبريد", icon: "mail", persona: "أنت مساعد بريد تجريبي.",
    skill_names: ["file-management", "missing-mail"], language: "ar",
  },
  {
    id: "code-reviewer", name: "مراجع الكود", title: "مراجعة الكود",
    description: "يبحث عن الأخطاء", icon: "code", persona: "أنت مراجع كود.",
    skill_names: ["research"], language: "ar",
  },
  {
    id: "source-researcher", name: "باحث المصادر", title: "بحث موثق",
    description: "ملخصات بمصادر", icon: "book", persona: "أنت باحث مصادر.",
    skill_names: [], language: "ar",
  },
  {
    id: "file-manager", name: "مدير الملفات", title: "تنظيم الملفات",
    description: "يقترح خطة قبل النقل", icon: "folder", persona: "أنت مدير ملفات.",
    skill_names: [], language: "ar",
  },
  {
    id: "report-editor", name: "محرر التقارير", title: "تحرير التقارير",
    description: "يبني تقريراً موثقاً", icon: "file", persona: "أنت محرر تقارير.",
    skill_names: [], language: "ar",
  },
  {
    id: "support-agent", name: "مساعد الدعم", title: "دعم العملاء",
    description: "ردود من قاعدة معرفة", icon: "support", persona: "أنت مساعد دعم.",
    skill_names: ["research"], language: "ar",
  },
];

function skill(name: string, overrides: Partial<SkillSummary> = {}): SkillSummary {
  return {
    name,
    version: "1.0.0",
    description: `وصف ${name}`,
    tools: [],
    dependencies: [],
    author: "KAI",
    license: "Apache-2.0",
    path: `/data/skills/${name}`,
    enabled: true,
    disabled: false,
    revoked: false,
    ...overrides,
  };
}

const skillsResponse: SkillsResponse = {
  skills: [
    skill("file-management", { source: "builtin", source_trusted: true }),
    skill("research", { source: "builtin", source_trusted: true }),
    skill("disabled-skill", { enabled: false, disabled: true }),
    skill("revoked-skill", { enabled: false, revoked: true, revocation_reason: "سبب" }),
    skill("untrusted-skill", { source: "clawhub", source_trusted: false }),
  ],
  errors: {},
  revoked: [{ name: "revoked-skill", reason: "سبب" }],
  revocation_errors: [],
  disabled: ["disabled-skill"],
};

function baseBotsResponse(overrides: Partial<BotsResponse> = {}): BotsResponse {
  return {
    bots: [defaultBot, mailBot],
    templates,
    default_bot_id: defaultBot.id,
    ...overrides,
  };
}

function renderPanel(props: Partial<React.ComponentProps<typeof BotsPanel>> = {}, initialLang: "ar" | "en" = "ar") {
  return render(
    <I18nProvider initialLang={initialLang}>
      <BotsPanel notify={notify} {...props} />
    </I18nProvider>,
  );
}

function cardFor(name: string): HTMLElement {
  return screen.getByRole("article", { name });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

function resetApi() {
  const fns = [
    api.bots, api.botTemplates, api.bot, api.createBot, api.updateBot,
    api.deleteBot, api.applyBotTemplate, api.botConversations, api.skills,
  ];
  for (const fn of fns) vi.mocked(fn).mockReset();
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  resetApi();
  vi.mocked(api.bots).mockResolvedValue(baseBotsResponse());
  vi.mocked(api.skills).mockResolvedValue(skillsResponse);
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("BotsPanel", () => {
  it("loads bot cards, default badge, metadata, template options and available skills", async () => {
    renderPanel();

    const defaultCard = await screen.findByRole("article", { name: "كاي" });
    expect(within(defaultCard).getByText("البوت الافتراضي")).toBeInTheDocument();
    expect(within(defaultCard).getByText("@kai")).toBeInTheDocument();
    expect(within(defaultCard).getByText("النموذج العام")).toBeInTheDocument();
    expect(within(defaultCard).getByText("web")).toBeInTheDocument();
    const defaultDelete = within(defaultCard).getByRole("button", { name: "حذف: كاي" });
    expect(defaultDelete).toBeDisabled();
    expect(within(defaultCard).getByText("البوت الافتراضي لا يمكن حذفه.")).toBeInTheDocument();

    const mailCard = cardFor("مساعد البريد");
    expect(within(mailCard).getByText("@mail-assistant")).toBeInTheDocument();
    expect(within(mailCard).getByText("فرز الوارد")).toBeInTheDocument();
    expect(within(mailCard).getByText("ollama/qwen2.5:7b")).toBeInTheDocument();
    expect(within(mailCard).getByText("telegram")).toBeInTheDocument();
    const skillsRow = within(mailCard).getByText("المهارات").closest(".bot-meta-row");
    expect(skillsRow).not.toBeNull();
    expect(within(skillsRow as HTMLElement).getByText("1")).toBeInTheDocument();
    expect(within(mailCard).getByRole("button", { name: "حذف: مساعد البريد" })).toBeEnabled();

    fireEvent.click(screen.getByRole("button", { name: "بوت جديد" }));
    const dialog = await screen.findByRole("dialog", { name: "إنشاء بوت جديد" });
    expect(within(dialog).getAllByRole("radio")).toHaveLength(7);
    expect(within(dialog).getByRole("radio", { name: /بوت فارغ/ })).toBeChecked();
    expect(within(dialog).getByRole("radio", { name: /مساعد البريد/ })).toBeInTheDocument();
    expect(within(dialog).getByRole("radio", { name: /مراجع الكود/ })).toBeInTheDocument();
    expect(within(dialog).getByRole("checkbox", { name: /file-management/ })).toBeInTheDocument();
    expect(within(dialog).getByRole("checkbox", { name: /research/ })).toBeInTheDocument();
    expect(within(dialog).queryByRole("checkbox", { name: /disabled-skill/ })).not.toBeInTheDocument();
    expect(within(dialog).queryByRole("checkbox", { name: /revoked-skill/ })).not.toBeInTheDocument();
    expect(within(dialog).queryByRole("checkbox", { name: /untrusted-skill/ })).not.toBeInTheDocument();

    const persona = within(dialog).getByLabelText("الشخصية والتعليمات") as HTMLTextAreaElement;
    expect(persona).toHaveAttribute("maxLength", "8000");
    expect(within(dialog).getByText("0 / 8000")).toBeInTheDocument();
    fireEvent.change(persona, { target: { value: "ا".repeat(8100) } });
    expect(persona.value).toHaveLength(8000);
    expect(within(dialog).getByText("8000 / 8000")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "إغلاق" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("creates an empty bot with every field and omits blank slug and template_id", async () => {
    const onBotsChanged = vi.fn();
    renderPanel({ onBotsChanged });
    await screen.findByRole("article", { name: "مساعد البريد" });

    fireEvent.click(screen.getByRole("button", { name: "بوت جديد" }));
    const dialog = await screen.findByRole("dialog", { name: "إنشاء بوت جديد" });
    await within(dialog).findByRole("checkbox", { name: /research/ });

    fireEvent.change(within(dialog).getByLabelText(/^الاسم/), { target: { value: "بوت تجريبي" } });
    fireEvent.change(within(dialog).getByLabelText(/^العنوان/), { target: { value: "عنوان تجريبي" } });
    fireEvent.change(within(dialog).getByLabelText("الوصف"), { target: { value: "وصف تجريبي" } });
    fireEvent.change(within(dialog).getByLabelText("الصورة الرمزية النصية"), { target: { value: "🧪" } });
    fireEvent.change(within(dialog).getByLabelText("الشخصية والتعليمات"), { target: { value: "شخصية تجريبية" } });
    fireEvent.change(within(dialog).getByLabelText(/^المزود/), { target: { value: "ollama" } });
    fireEvent.change(within(dialog).getByLabelText(/^النموذج/), { target: { value: "qwen2.5:7b" } });
    fireEvent.change(within(dialog).getByLabelText("اللغة"), { target: { value: "en" } });
    fireEvent.change(within(dialog).getByLabelText("سياسة الموافقات"), { target: { value: "always_ask" } });
    fireEvent.change(within(dialog).getByLabelText("المجلد الفرعي لمساحة العمل"), { target: { value: "bots/demo" } });
    fireEvent.click(within(dialog).getByRole("checkbox", { name: /research/ }));

    const created: BotInfo = {
      ...mailBot,
      id: "bot-new",
      slug: "demo-bot",
      name: "بوت تجريبي",
      title: "عنوان تجريبي",
      description: "وصف تجريبي",
      avatar: "🧪",
      persona: "شخصية تجريبية",
      provider: "ollama",
      model: "qwen2.5:7b",
      skill_names: ["research"],
      workspace_subdir: "bots/demo",
      language: "en",
      approval_policy: "always_ask",
      channels: [],
      is_default: false,
    };
    vi.mocked(api.createBot).mockResolvedValue({ bot: created });

    fireEvent.click(within(dialog).getByRole("button", { name: "إنشاء البوت" }));

    await waitFor(() => expect(api.createBot).toHaveBeenCalledTimes(1));
    const payload = vi.mocked(api.createBot).mock.calls[0][0];
    expect(payload).toEqual({
      name: "بوت تجريبي",
      title: "عنوان تجريبي",
      description: "وصف تجريبي",
      avatar: "🧪",
      persona: "شخصية تجريبية",
      provider: "ollama",
      model: "qwen2.5:7b",
      skill_names: ["research"],
      workspace_subdir: "bots/demo",
      language: "en",
      approval_policy: "always_ask",
    });
    expect(payload).not.toHaveProperty("slug");
    expect(payload).not.toHaveProperty("template_id");

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getByRole("article", { name: "بوت تجريبي" })).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("أُنشئ البوت");
    expect(onBotsChanged).toHaveBeenLastCalledWith(expect.objectContaining({
      bots: expect.arrayContaining([expect.objectContaining({ id: "bot-new" })]),
    }));
  });

  it("prefills fields from a template, warns about missing skills and sends template_id", async () => {
    renderPanel();
    await screen.findByRole("article", { name: "مساعد البريد" });

    fireEvent.click(screen.getByRole("button", { name: "بوت جديد" }));
    const dialog = await screen.findByRole("dialog", { name: "إنشاء بوت جديد" });
    await within(dialog).findByRole("checkbox", { name: /file-management/ });

    fireEvent.click(within(dialog).getByRole("radio", { name: /مساعد البريد/ }));
    expect((within(dialog).getByLabelText(/^الاسم/) as HTMLInputElement).value).toBe("مساعد البريد");
    expect((within(dialog).getByLabelText(/^العنوان/) as HTMLInputElement).value).toBe("فرز الرسائل");
    expect((within(dialog).getByLabelText("الوصف") as HTMLTextAreaElement).value).toBe("قالب تجريبي للبريد");
    expect((within(dialog).getByLabelText("الشخصية والتعليمات") as HTMLTextAreaElement).value).toBe("أنت مساعد بريد تجريبي.");
    expect(within(dialog).getByRole("checkbox", { name: /file-management/ })).toBeChecked();
    const missingNotice = within(dialog).getByText("مهارات القالب التالية غير متاحة حالياً ولن تُضاف:");
    expect(missingNotice.parentElement?.textContent).toContain("missing-mail");

    fireEvent.change(within(dialog).getByLabelText(/^الاسم/), { target: { value: "بريد الفريق" } });
    vi.mocked(api.createBot).mockResolvedValue({
      bot: { ...mailBot, id: "bot-mail-team", slug: "mail-team", name: "بريد الفريق", persona: "أنت مساعد بريد تجريبي." },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "إنشاء البوت" }));

    await waitFor(() => expect(api.createBot).toHaveBeenCalledTimes(1));
    expect(api.createBot).toHaveBeenCalledWith(expect.objectContaining({
      name: "بريد الفريق",
      template_id: "mail-assistant",
      persona: "أنت مساعد بريد تجريبي.",
      skill_names: ["file-management"],
      language: "ar",
    }));
  });

  it("edits an existing bot with a read-only slug and sends a PATCH without slug", async () => {
    renderPanel();
    await screen.findByRole("article", { name: "مساعد البريد" });

    fireEvent.click(screen.getByRole("button", { name: "تعديل: مساعد البريد" }));
    const dialog = await screen.findByRole("dialog", { name: "تعديل البوت: مساعد البريد" });
    await within(dialog).findByRole("checkbox", { name: /research/ });

    const slugInput = within(dialog).getByLabelText(/المعرّف المختصر/) as HTMLInputElement;
    expect(slugInput.value).toBe("mail-assistant");
    expect(slugInput).toHaveAttribute("readonly");
    expect(within(dialog).getByText("لا يمكن تعديل المعرّف المختصر بعد الإنشاء.")).toBeInTheDocument();
    expect(within(dialog).queryByRole("radio")).not.toBeInTheDocument();

    fireEvent.change(within(dialog).getByLabelText(/^العنوان/), { target: { value: "عنوان محدث" } });
    fireEvent.change(within(dialog).getByLabelText(/^المزود/), { target: { value: "openai" } });
    fireEvent.change(within(dialog).getByLabelText(/^النموذج/), { target: { value: "gpt-4o-mini" } });
    fireEvent.change(within(dialog).getByLabelText("اللغة"), { target: { value: "en" } });
    fireEvent.change(within(dialog).getByLabelText("سياسة الموافقات"), { target: { value: "inherit" } });
    fireEvent.change(within(dialog).getByLabelText("المجلد الفرعي لمساحة العمل"), { target: { value: "bots/mail2" } });
    fireEvent.click(within(dialog).getByRole("checkbox", { name: /file-management/ }));
    fireEvent.click(within(dialog).getByRole("checkbox", { name: /research/ }));

    const updated: BotInfo = {
      ...mailBot,
      title: "عنوان محدث",
      provider: "openai",
      model: "gpt-4o-mini",
      language: "en",
      approval_policy: "inherit",
      workspace_subdir: "bots/mail2",
      skill_names: ["research"],
    };
    vi.mocked(api.updateBot).mockResolvedValue({ bot: updated });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ التعديلات" }));

    await waitFor(() => expect(api.updateBot).toHaveBeenCalledTimes(1));
    const [id, payload] = vi.mocked(api.updateBot).mock.calls[0];
    expect(id).toBe("bot-mail");
    expect(payload).toEqual(expect.objectContaining({
      name: "مساعد البريد",
      title: "عنوان محدث",
      provider: "openai",
      model: "gpt-4o-mini",
      language: "en",
      approval_policy: "inherit",
      workspace_subdir: "bots/mail2",
      skill_names: ["research"],
    }));
    expect(payload).not.toHaveProperty("slug");
    expect(payload).not.toHaveProperty("template_id");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(within(cardFor("مساعد البريد")).getByText("عنوان محدث")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("حُدّث البوت");
  });

  it("shows raw 409 slug error, marks the slug invalid and keeps every input", async () => {
    const conflict = Object.assign(new Error("slug already exists"), { status: 409 });
    vi.mocked(api.createBot).mockRejectedValue(conflict);
    renderPanel();
    await screen.findByRole("article", { name: "مساعد البريد" });

    fireEvent.click(screen.getByRole("button", { name: "بوت جديد" }));
    const dialog = await screen.findByRole("dialog", { name: "إنشاء بوت جديد" });
    await within(dialog).findByRole("checkbox", { name: /research/ });
    fireEvent.change(within(dialog).getByLabelText(/^الاسم/), { target: { value: "بوت مكرر" } });
    fireEvent.change(within(dialog).getByLabelText(/المعرّف المختصر/), { target: { value: "taken-slug" } });
    fireEvent.change(within(dialog).getByLabelText("الشخصية والتعليمات"), { target: { value: "شخصية يجب ألا تُفقد" } });
    fireEvent.click(within(dialog).getByRole("checkbox", { name: /research/ }));
    fireEvent.click(within(dialog).getByRole("button", { name: "إنشاء البوت" }));

    expect(await within(dialog).findByText("slug already exists")).toBeInTheDocument();
    expect(within(dialog).getByRole("alert")).toHaveTextContent("تعذّر حفظ البوت");
    expect((within(dialog).getByLabelText(/^الاسم/) as HTMLInputElement).value).toBe("بوت مكرر");
    const slugInput = within(dialog).getByLabelText(/المعرّف المختصر/) as HTMLInputElement;
    expect(slugInput.value).toBe("taken-slug");
    expect(slugInput).toHaveAttribute("aria-invalid", "true");
    expect((within(dialog).getByLabelText("الشخصية والتعليمات") as HTMLTextAreaElement).value).toBe("شخصية يجب ألا تُفقد");
    expect(within(dialog).getByRole("checkbox", { name: /research/ })).toBeChecked();
    expect(within(dialog).getByRole("button", { name: "إنشاء البوت" })).toBeEnabled();
    expect(api.createBot).toHaveBeenCalledTimes(1);
  });

  it("shows a raw 400 server error without dropping template-filled fields", async () => {
    const badModel = Object.assign(new Error("model not found for provider"), { status: 400 });
    vi.mocked(api.createBot).mockRejectedValue(badModel);
    renderPanel();
    await screen.findByRole("article", { name: "مساعد البريد" });

    fireEvent.click(screen.getByRole("button", { name: "بوت جديد" }));
    const dialog = await screen.findByRole("dialog", { name: "إنشاء بوت جديد" });
    await within(dialog).findByRole("checkbox", { name: /file-management/ });
    fireEvent.click(within(dialog).getByRole("radio", { name: /مساعد البريد/ }));
    fireEvent.change(within(dialog).getByLabelText(/^المزود/), { target: { value: "missing-provider" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "إنشاء البوت" }));

    expect(await within(dialog).findByText("model not found for provider")).toBeInTheDocument();
    expect((within(dialog).getByLabelText(/^الاسم/) as HTMLInputElement).value).toBe("مساعد البريد");
    expect((within(dialog).getByLabelText("الشخصية والتعليمات") as HTMLTextAreaElement).value).toBe("أنت مساعد بريد تجريبي.");
    expect((within(dialog).getByLabelText(/^المزود/) as HTMLInputElement).value).toBe("missing-provider");
    expect(within(dialog).getByRole("checkbox", { name: /file-management/ })).toBeChecked();
  });

  it("applies a template only after confirmation and updates the bot card", async () => {
    renderPanel();
    await screen.findByRole("article", { name: "مساعد البريد" });

    fireEvent.click(screen.getByRole("button", { name: "تطبيق قالب: مساعد البريد" }));
    let dialog = await screen.findByRole("dialog", { name: "تطبيق قالب: مساعد البريد" });
    expect(within(dialog).getByText(/سيستبدل القالب بيانات البوت الحالية/)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "تطبيق القالب" })).toBeDisabled();
    fireEvent.click(within(dialog).getByRole("button", { name: "إلغاء" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(api.applyBotTemplate).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "تطبيق قالب: مساعد البريد" }));
    dialog = await screen.findByRole("dialog", { name: "تطبيق قالب: مساعد البريد" });
    fireEvent.click(within(dialog).getByRole("radio", { name: /مراجع الكود/ }));
    const applied: BotInfo = { ...mailBot, name: "مراجع الكود", title: "مراجعة الكود", persona: "أنت مراجع كود." };
    vi.mocked(api.applyBotTemplate).mockResolvedValue({ bot: applied });
    fireEvent.click(within(dialog).getByRole("button", { name: "تطبيق القالب" }));

    await waitFor(() => expect(api.applyBotTemplate).toHaveBeenCalledWith("bot-mail", "code-reviewer"));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getByRole("article", { name: "مراجع الكود" })).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("طُبّق القالب");
  });

  it("deletes a non-default bot after confirmation while keeping the default protected", async () => {
    renderPanel();
    await screen.findByRole("article", { name: "مساعد البريد" });
    expect(within(cardFor("كاي")).getByRole("button", { name: "حذف: كاي" })).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "حذف: مساعد البريد" }));
    let dialog = await screen.findByRole("dialog", { name: "حذف البوت؟" });
    expect(within(dialog).getByText("مساعد البريد")).toBeInTheDocument();
    expect(within(dialog).getByText(/@mail-assistant/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "إلغاء" }));
    expect(api.deleteBot).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "حذف: مساعد البريد" }));
    dialog = await screen.findByRole("dialog", { name: "حذف البوت؟" });
    vi.mocked(api.deleteBot).mockResolvedValue({ deleted: true });
    fireEvent.click(within(dialog).getByRole("button", { name: "حذف البوت" }));

    await waitFor(() => expect(api.deleteBot).toHaveBeenCalledWith("bot-mail"));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.queryByRole("article", { name: "مساعد البريد" })).not.toBeInTheDocument();
    expect(screen.getByRole("article", { name: "كاي" })).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("حُذف البوت");
  });

  it("opens bot conversations with a loading state then renders the list", async () => {
    const pending = deferred<{ conversations: { session_id: string; bot_id: string; channel: string; chat_id: number; title: string; updated_at: number }[] }>();
    vi.mocked(api.botConversations).mockReturnValue(pending.promise);
    renderPanel();
    await screen.findByRole("article", { name: "مساعد البريد" });

    fireEvent.click(screen.getByRole("button", { name: "المحادثات: مساعد البريد" }));
    const dialog = await screen.findByRole("dialog", { name: "محادثات البوت: مساعد البريد" });
    expect(within(dialog).getByText("جارٍ تحميل المحادثات…")).toBeInTheDocument();

    pending.resolve({
      conversations: [{
        session_id: "s-mail-1", bot_id: "bot-mail", channel: "telegram", chat_id: 12345,
        title: "رسالة واردة", updated_at: 1700000500,
      }],
    });
    expect(await within(dialog).findByText("رسالة واردة")).toBeInTheDocument();
    expect(within(dialog).getByText("telegram")).toBeInTheDocument();
    expect(within(dialog).getByText("12345")).toBeInTheDocument();
    expect(within(dialog).getByText(/s-mail-1/)).toBeInTheDocument();
    const expectedDate = new Intl.DateTimeFormat("ar-u-nu-latn", { dateStyle: "medium", timeStyle: "short" })
      .format(new Date(1700000500 * 1000));
    expect(within(dialog).getByText(expectedDate)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "إغلاق" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("shows conversations error with retry and an empty state afterwards", async () => {
    vi.mocked(api.botConversations)
      .mockRejectedValueOnce(new Error("conversations offline"))
      .mockResolvedValueOnce({ conversations: [] });
    renderPanel();
    await screen.findByRole("article", { name: "مساعد البريد" });

    fireEvent.click(screen.getByRole("button", { name: "المحادثات: مساعد البريد" }));
    const dialog = await screen.findByRole("dialog", { name: "محادثات البوت: مساعد البريد" });
    expect(await within(dialog).findByText("conversations offline")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "إعادة المحاولة" }));
    expect(await within(dialog).findByText("لا توجد محادثات لهذا البوت بعد.")).toBeInTheDocument();
    expect(api.botConversations).toHaveBeenCalledTimes(2);
  });

  it("traps initial focus in the dialog, closes on Escape and restores focus to the trigger", async () => {
    renderPanel();
    await screen.findByRole("article", { name: "مساعد البريد" });

    const trigger = screen.getByRole("button", { name: "بوت جديد" });
    trigger.focus();
    fireEvent.click(trigger);
    const dialog = await screen.findByRole("dialog", { name: "إنشاء بوت جديد" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog.contains(document.activeElement)).toBe(true);

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("deduplicates picker skills, excludes revoked skills from selection and shows them only as full non-actionable warnings", async () => {
    const longReason = `سبب سحب طويل: ${"يجب عرض التحذير كاملاً ".repeat(50)}\n${"LONGWARN_".repeat(80)}END`;
    const rowOnlyReason = "سبب سحب من صف المهارة فقط";
    vi.mocked(api.skills).mockResolvedValue({
      skills: [
        skill("file-management", { source: "builtin", source_trusted: true, path: "/data/a/file-management" }),
        skill("file-management", { source: "builtin", source_trusted: true, path: "/data/a/file-management/" }),
        skill("file-management", { source: "builtin", source_trusted: true, path: "/data/b/file-management" }),
        skill("research", { source: "builtin", source_trusted: true }),
        skill("revoked-skill", { revoked: true, revocation_reason: longReason, enabled: false }),
        skill("row-only-revoked", { revoked: true, revocation_reason: rowOnlyReason, enabled: false }),
      ],
      errors: {},
      revoked: [
        { name: "revoked-skill", reason: longReason },
        { name: "", reason: "سبب حظر مصدر كامل", repos: ["evil/blocked-repo"] },
      ],
      revocation_errors: [],
      disabled: [],
    });
    renderPanel();
    await screen.findByRole("article", { name: "مساعد البريد" });
    fireEvent.click(screen.getByRole("button", { name: "بوت جديد" }));
    const dialog = await screen.findByRole("dialog", { name: "إنشاء بوت جديد" });

    expect(within(dialog).getAllByRole("checkbox", { name: /file-management/ })).toHaveLength(1);
    expect(within(dialog).getByRole("checkbox", { name: /research/ })).toBeInTheDocument();
    expect(within(dialog).queryByRole("checkbox", { name: /revoked/ })).not.toBeInTheDocument();

    const warning = within(dialog).getByText("مهارات مسحوبة غير متاحة للاختيار").closest(".inline-alert") as HTMLElement;
    expect(warning).not.toBeNull();
    expect(within(warning).queryByRole("checkbox")).not.toBeInTheDocument();
    expect(within(warning).queryAllByRole("button")).toHaveLength(0);
    const longEl = within(warning).getByText((_, element) => (
      element?.tagName === "SPAN" && element.textContent === longReason
    ));
    expect(longEl.textContent).toBe(longReason);
    expect(within(warning).getByText((_, element) => (
      element?.tagName === "SPAN" && element.textContent === rowOnlyReason
    )).textContent).toBe(rowOnlyReason);
    expect(within(warning).getByText("revoked-skill")).toBeInTheDocument();
    expect(within(warning).getByText("row-only-revoked")).toBeInTheDocument();
    expect(within(warning).getByText("evil/blocked-repo")).toBeInTheDocument();
    expect(within(warning).getByText("سبب حظر مصدر كامل")).toBeInTheDocument();
  });

  it("shows a skills load error inside the dialog and retries it", async () => {
    vi.mocked(api.skills)
      .mockRejectedValueOnce(new Error("skills offline"))
      .mockRejectedValueOnce(new Error("skills offline"))
      .mockResolvedValueOnce(skillsResponse);
    renderPanel();
    await screen.findByRole("article", { name: "مساعد البريد" });

    fireEvent.click(screen.getByRole("button", { name: "بوت جديد" }));
    const dialog = await screen.findByRole("dialog", { name: "إنشاء بوت جديد" });
    expect(await within(dialog).findByText("skills offline")).toBeInTheDocument();
    expect(within(dialog).getByText("تعذّر تحميل المهارات.")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "إعادة المحاولة" }));
    expect(await within(dialog).findByRole("checkbox", { name: /research/ })).toBeInTheDocument();
    expect(api.skills).toHaveBeenCalledTimes(3);
  });

  it("opens the create dialog when requested by the top bar signal", async () => {
    const onHandled = vi.fn();
    renderPanel({ openCreateSignal: 1, onCreateSignalHandled: onHandled });
    const dialog = await screen.findByRole("dialog", { name: "إنشاء بوت جديد" });
    expect(dialog).toBeInTheDocument();
    expect(onHandled).toHaveBeenCalledTimes(1);
  });

  it("renders an empty state and opens creation from it", async () => {
    vi.mocked(api.bots).mockResolvedValue(baseBotsResponse({ bots: [], default_bot_id: "" }));
    renderPanel();

    const empty = (await screen.findByText("لا توجد بوتات بعد")).closest(".empty-state") as HTMLElement;
    expect(empty).not.toBeNull();
    expect(within(empty).getByText("ابدأ ببوت فارغ أو اختر أحد القوالب المتاحة.")).toBeInTheDocument();
    fireEvent.click(within(empty).getByRole("button", { name: "بوت جديد" }));
    expect(await screen.findByRole("dialog", { name: "إنشاء بوت جديد" })).toBeInTheDocument();
  });

  it("shows a panel load error and recovers on retry", async () => {
    vi.mocked(api.bots)
      .mockRejectedValueOnce(new Error("engine offline"))
      .mockResolvedValueOnce(baseBotsResponse());
    renderPanel();

    expect(await screen.findByText("engine offline")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "إعادة المحاولة" }));
    expect(await screen.findByRole("article", { name: "كاي" })).toBeInTheDocument();
    expect(api.bots).toHaveBeenCalledTimes(2);
  });

  it("renders the full English LTR experience", async () => {
    vi.mocked(api.bots).mockResolvedValue(baseBotsResponse({
      bots: [{ ...defaultBot, name: "KAI", description: "Default local assistant" }, mailBot],
    }));
    renderPanel({}, "en");
    expect(await screen.findByRole("heading", { level: 1, name: "Bots" })).toBeInTheDocument();
    const defaultCard = await screen.findByRole("article", { name: "KAI" });
    expect(within(defaultCard).getByText("Default bot")).toBeInTheDocument();
    expect(within(defaultCard).getByText("Default model")).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("ltr");

    fireEvent.click(screen.getByRole("button", { name: "New bot" }));
    const dialog = await screen.findByRole("dialog", { name: "Create a new bot" });
    expect(within(dialog).getByRole("radio", { name: /Empty bot/ })).toBeChecked();
    expect(within(dialog).getByText("Choose a template or start with an empty bot")).toBeInTheDocument();
    await within(dialog).findByRole("checkbox", { name: /file-management/ });
    expect(within(dialog).getByRole("button", { name: "Close" })).toBeInTheDocument();
  });
});

describe("BotSwitcher", () => {
  it("lists default and other bots, emits selection and opens new bot", () => {
    const onSelect = vi.fn();
    const onNew = vi.fn();
    const view = render(
      <I18nProvider initialLang="ar">
        <BotSwitcher bots={[defaultBot, mailBot]} defaultBotId={defaultBot.id} selectedBotId={null} onSelect={onSelect} onNew={onNew} />
      </I18nProvider>,
    );
    const select = screen.getByLabelText("البوت النشط") as HTMLSelectElement;
    expect(select.value).toBe("");
    expect(screen.getByRole("option", { name: /كاي.*افتراضي/ })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /مساعد البريد.*@mail-assistant/ })).toBeInTheDocument();

    fireEvent.change(select, { target: { value: "bot-mail" } });
    expect(onSelect).toHaveBeenLastCalledWith("bot-mail");
    fireEvent.change(select, { target: { value: "" } });
    expect(onSelect).toHaveBeenLastCalledWith(null);
    fireEvent.click(screen.getByRole("button", { name: "بوت جديد" }));
    expect(onNew).toHaveBeenCalledTimes(1);

    view.rerender(
      <I18nProvider initialLang="ar">
        <BotSwitcher bots={[defaultBot, mailBot]} defaultBotId={defaultBot.id} selectedBotId="bot-mail" onSelect={onSelect} onNew={onNew} />
      </I18nProvider>,
    );
    expect((screen.getByLabelText("البوت النشط") as HTMLSelectElement).value).toBe("bot-mail");
  });

  it("renders nothing while no bots are loaded", () => {
    const { container } = render(
      <I18nProvider initialLang="ar">
        <BotSwitcher bots={[]} defaultBotId="" selectedBotId={null} onSelect={vi.fn()} onNew={vi.fn()} />
      </I18nProvider>,
    );
    expect(container.querySelector(".bot-switcher")).toBeNull();
  });
});

describe("Sidebar bots entry", () => {
  it("adds the bots navigation item and emits the bots view", () => {
    const onView = vi.fn();
    render(
      <I18nProvider initialLang="ar">
        <Sidebar
          open view="chat" sessions={[]} currentSessionId={null} agentMode theme="dark"
          onView={onView} onNewChat={vi.fn()} onOpenSession={vi.fn()} onDeleteSession={vi.fn()}
          onToggleAgent={vi.fn()} onToggleTheme={vi.fn()} version="0.1.0"
        />
      </I18nProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "البوتات" }));
    expect(onView).toHaveBeenCalledWith("bots");
  });
});
