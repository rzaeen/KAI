import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import SkillsPanel from "../panels/SkillsPanel";
import { api } from "../api";
import type {
  SkillFull, SkillSummary, SkillsCatalogResponse, SkillsResponse,
} from "../types";

vi.mock("../api", () => ({
  api: {
    skills: vi.fn(),
    skillCatalog: vi.fn(),
    skill: vi.fn(),
    skillFiles: vi.fn(),
    installSkill: vi.fn(),
    updateSkill: vi.fn(),
    enableSkill: vi.fn(),
    disableSkill: vi.fn(),
    createSkill: vi.fn(),
    deleteSkill: vi.fn(),
    tools: vi.fn(),
  },
}));

const notify = vi.fn();

const baseSkill: SkillSummary = {
  name: "file-management",
  version: "1.0.0",
  description: "Safely organize files.",
  tools: ["file_manager"],
  dependencies: [],
  author: "KAI",
  license: "Apache-2.0",
  path: "C:/KAI/packages/kai-skills/kai_skills/builtin_skills/file-management",
  source: "builtin",
  source_trusted: true,
  enabled: true,
  disabled: false,
  revoked: false,
  revocation_reason: "",
  references_count: 0,
  files_count: 0,
};

function makeSkill(overrides: Partial<SkillSummary> = {}): SkillSummary {
  return { ...baseSkill, ...overrides };
}

function makeResponse(overrides: Partial<SkillsResponse> = {}): SkillsResponse {
  return { skills: [], errors: {}, revoked: [], revocation_errors: [], ...overrides };
}

function makeCatalog(overrides: Partial<SkillsCatalogResponse> = {}): SkillsCatalogResponse {
  return { skills: [], disabled: [], errors: {}, revocation_errors: [], ...overrides };
}

function makeFull(overrides: Partial<SkillFull> = {}): SkillFull {
  return {
    ...baseSkill,
    name: "local-detail",
    path: "/data/skills/local-detail",
    source: "local",
    source_trusted: true,
    instructions: "## Steps\n\n- Read the file first\n- Then edit it carefully",
    content: "---\nname: local-detail\n---\n\n# الخام",
    files: [],
    metadata: {},
    ...overrides,
  };
}

function renderPanel(initialLang: "ar" | "en" = "ar") {
  return render(
    <I18nProvider initialLang={initialLang}>
      <SkillsPanel notify={notify} />
    </I18nProvider>,
  );
}

function cardFor(name: string): HTMLElement {
  const heading = screen.getByRole("heading", { level: 3, name });
  const article = heading.closest("article");
  if (!article) throw new Error(`card not found: ${name}`);
  return article;
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(api.skills).mockReset();
  vi.mocked(api.skillCatalog).mockReset();
  vi.mocked(api.skill).mockReset();
  vi.mocked(api.skillFiles).mockReset();
  vi.mocked(api.installSkill).mockReset();
  vi.mocked(api.updateSkill).mockReset();
  vi.mocked(api.enableSkill).mockReset();
  vi.mocked(api.disableSkill).mockReset();
  vi.mocked(api.createSkill).mockReset();
  vi.mocked(api.deleteSkill).mockReset();
  vi.mocked(api.tools).mockReset();
  vi.mocked(api.skills).mockResolvedValue(makeResponse({ skills: [baseSkill] }));
  vi.mocked(api.skillCatalog).mockResolvedValue(makeCatalog());
  vi.mocked(api.skillFiles).mockResolvedValue({
    name: "local-detail", files: [], references_count: 0, enabled: true, disabled: false,
  });
  vi.mocked(api.tools).mockResolvedValue({ tools: [] });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("SkillsPanel", () => {
  it("shows source and trust badges, category and description for loaded skills", async () => {
    vi.mocked(api.skills).mockResolvedValue(makeResponse({
      skills: [
        baseSkill,
        makeSkill({
          name: "local-notes",
          path: "/data/skills/local-notes",
          source: "local",
          category: "ملاحظات",
          description: "تنظيم الملاحظات اليومية",
        }),
        makeSkill({
          name: "gh-skill",
          path: "/data/skills/gh-skill",
          source: "https://github.com/acme/skills",
          description: "From GitHub",
        }),
        makeSkill({
          name: "risky-skill",
          path: "/data/skills/risky-skill",
          source: "clawhub",
          source_trusted: false,
          description: "Imported copy",
        }),
      ],
    }));

    renderPanel();

    expect(await screen.findByText("file-management")).toBeInTheDocument();
    expect(screen.getByText("Safely organize files.")).toBeInTheDocument();
    expect(screen.getByText("مدمجة")).toBeInTheDocument();
    expect(screen.getByText("محلية")).toBeInTheDocument();
    expect(screen.getByText("GitHub")).toBeInTheDocument();
    expect(screen.getByText("غير موثوق")).toBeInTheDocument();
    expect(screen.getByText("ملاحظات")).toBeInTheDocument();
    expect(screen.getByText("clawhub")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /حذف.*file-management/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /حذف.*local-notes/ })).toBeInTheDocument();
  });

  it("shows revoked skills, validation errors and list problems with reasons and no fake actions", async () => {
    vi.mocked(api.skills).mockResolvedValue(makeResponse({
      skills: [makeSkill({ name: "safe-skill" })],
      revoked: [{
        name: "removed-skill",
        reason: "Contains unsafe shell commands",
        revoked_at: "2026-12-23",
        versions: ["1.0.0"],
      }],
      errors: {
        "removed-skill": ["skill 'removed-skill' is revoked: Contains unsafe shell commands"],
        "broken-skill": ["description is required (max 240 chars)", "unknown tools: bad_tool"],
        revoked_skills: ["revocation list 'x' entry #2: missing written 'reason'; skipped"],
        disabled_skills: ["disabled skills list 'y' entry #1: invalid skill name; skipped"],
        skills_lock: ["skills lock 'z' is unreadable"],
      },
      revocation_errors: ["revocation list 'x' entry #2: missing written 'reason'; skipped"],
      disabled_errors: ["disabled skills list 'y' entry #1: invalid skill name; skipped"],
      lock_errors: ["skills lock 'z' is unreadable"],
    }));

    renderPanel();

    expect(await screen.findByText("safe-skill")).toBeInTheDocument();

    const revokedRegion = screen.getByRole("region", { name: /المهارات المسحوبة/ });
    expect(within(revokedRegion).getByText("removed-skill")).toBeInTheDocument();
    expect(within(revokedRegion).getByText("Contains unsafe shell commands")).toBeInTheDocument();
    expect(within(revokedRegion).getByText("2026-12-23")).toBeInTheDocument();
    expect(within(revokedRegion).getByText("1.0.0")).toBeInTheDocument();
    expect(within(revokedRegion).queryAllByRole("button")).toHaveLength(0);

    const errorsRegion = screen.getByRole("region", { name: /مهارات مرفوضة أو فيها أخطاء/ });
    expect(within(errorsRegion).getByText("broken-skill")).toBeInTheDocument();
    expect(within(errorsRegion).getByText("description is required (max 240 chars)")).toBeInTheDocument();
    expect(within(errorsRegion).getByText("unknown tools: bad_tool")).toBeInTheDocument();
    expect(within(errorsRegion).queryAllByRole("button")).toHaveLength(0);
    expect(within(errorsRegion).queryByText(/is revoked/)).not.toBeInTheDocument();

    expect(screen.getAllByText("revocation list 'x' entry #2: missing written 'reason'; skipped")).toHaveLength(1);
    expect(screen.getByText("قائمة السحب غير سليمة")).toBeInTheDocument();
    expect(screen.getAllByText("disabled skills list 'y' entry #1: invalid skill name; skipped")).toHaveLength(1);
    expect(screen.getByText("قائمة المهارات المعطلة غير سليمة")).toBeInTheDocument();
    expect(screen.getByText("ملف قفل المهارات غير سليم")).toBeInTheDocument();
  });

  it("loads skill details with loading, metadata, files and raw SKILL.md content", async () => {
    vi.mocked(api.skills).mockResolvedValue(makeResponse({
      skills: [makeSkill({ name: "local-detail", path: "/data/skills/local-detail", source: "local" })],
    }));
    vi.mocked(api.skillFiles).mockResolvedValue({
      name: "local-detail",
      files: [{ path: "references/guide.md", kind: "references", size: 2048 }],
      references_count: 1,
      enabled: true,
      disabled: false,
    });
    let resolveDetail!: (value: { skill: SkillFull }) => void;
    const pending = new Promise<{ skill: SkillFull }>((resolve) => { resolveDetail = resolve; });
    vi.mocked(api.skill).mockReturnValue(pending);

    renderPanel();

    await screen.findByText("local-detail");
    fireEvent.click(screen.getByRole("button", { name: "عرض التفاصيل: local-detail" }));

    const dialog = await screen.findByRole("dialog", { name: /تفاصيل المهارة/ });
    expect(within(dialog).getByText("جارٍ تحميل تفاصيل المهارة…")).toBeInTheDocument();
    expect(api.skill).toHaveBeenCalledWith("local-detail");

    await act(async () => {
      resolveDetail({
        skill: makeFull({
          category: "تحليل",
          description: "وصف المهارة المحلية",
          tools: ["file_manager", "python_runner"],
          dependencies: ["requests"],
        }),
      });
    });

    expect(await within(dialog).findByText("وصف المهارة المحلية")).toBeInTheDocument();
    expect(within(dialog).getByText("تحليل")).toBeInTheDocument();
    expect(within(dialog).getByText("KAI")).toBeInTheDocument();
    expect(within(dialog).getByText("Apache-2.0")).toBeInTheDocument();
    expect(within(dialog).getByRole("heading", { name: "Steps" })).toBeInTheDocument();
    expect(within(dialog).getByText("Read the file first")).toBeInTheDocument();
    expect(within(dialog).getByText("python_runner")).toBeInTheDocument();
    expect(within(dialog).getByText("requests")).toBeInTheDocument();

    const fileButton = await within(dialog).findByRole("button", { name: /references\/guide\.md/ });
    expect(within(fileButton).getByText("مرجع")).toBeInTheDocument();
    expect(within(fileButton).getByText("2.0 KB")).toBeInTheDocument();
    fireEvent.click(fileButton);
    expect(within(dialog).getByText(/لا يعيد الخادم محتوى ملفات المراجع حالياً/)).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: "نص SKILL.md الخام" }));
    expect(within(dialog).getByText((_, element) => (
      element?.tagName === "PRE" && Boolean(element.textContent?.includes("# الخام"))
    ))).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "عرض المعاينة" })).toHaveAttribute("aria-pressed", "true");
  });

  it("shows a detail error with retry and then renders the loaded skill", async () => {
    vi.mocked(api.skills).mockResolvedValue(makeResponse({
      skills: [makeSkill({ name: "local-detail", path: "/data/skills/local-detail", source: "local" })],
    }));
    vi.mocked(api.skill)
      .mockRejectedValueOnce(new Error("skill not found"))
      .mockResolvedValueOnce({ skill: makeFull() });

    renderPanel();

    await screen.findByText("local-detail");
    fireEvent.click(screen.getByRole("button", { name: "عرض التفاصيل: local-detail" }));

    const dialog = await screen.findByRole("dialog", { name: /تفاصيل المهارة/ });
    expect(await within(dialog).findByText("skill not found")).toBeInTheDocument();
    expect(within(dialog).getByText("تعذّر تحميل البيانات")).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: /إعادة المحاولة/ }));

    expect(await within(dialog).findByText("Read the file first")).toBeInTheDocument();
    expect(api.skill).toHaveBeenCalledTimes(2);
  });

  it("shows files load error with retry", async () => {
    vi.mocked(api.skills).mockResolvedValue(makeResponse({
      skills: [makeSkill({ name: "local-detail", path: "/data/skills/local-detail", source: "local" })],
    }));
    vi.mocked(api.skill).mockResolvedValue({ skill: makeFull() });
    vi.mocked(api.skillFiles)
      .mockRejectedValueOnce(new Error("files unavailable"))
      .mockResolvedValueOnce({
        name: "local-detail",
        files: [{ path: "references/guide.md", kind: "references", size: 512 }],
        references_count: 1,
        enabled: true,
        disabled: false,
      });

    renderPanel();

    await screen.findByText("local-detail");
    fireEvent.click(screen.getByRole("button", { name: "عرض التفاصيل: local-detail" }));
    const dialog = await screen.findByRole("dialog", { name: /تفاصيل المهارة/ });
    expect(await within(dialog).findByText("files unavailable")).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: /إعادة المحاولة/ }));
    expect(await within(dialog).findByText("references/guide.md")).toBeInTheDocument();
    expect(api.skillFiles).toHaveBeenCalledTimes(2);
  });

  it("shows an empty state when a skill has no instruction text", async () => {
    vi.mocked(api.skills).mockResolvedValue(makeResponse({
      skills: [makeSkill({ name: "local-detail", path: "/data/skills/local-detail", source: "local" })],
    }));
    vi.mocked(api.skill).mockResolvedValue({ skill: makeFull({ instructions: "   " }) });

    renderPanel();

    await screen.findByText("local-detail");
    fireEvent.click(screen.getByRole("button", { name: "عرض التفاصيل: local-detail" }));

    expect(await screen.findByText("لا توجد تعليمات نصية لهذه المهارة.")).toBeInTheDocument();
  });

  it("shows the panel load error and recovers on retry", async () => {
    vi.mocked(api.skills)
      .mockRejectedValueOnce(new Error("engine offline"))
      .mockResolvedValueOnce(makeResponse({ skills: [baseSkill] }));

    renderPanel();

    expect(await screen.findByText("engine offline")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /إعادة المحاولة/ }));

    expect(await screen.findByText("file-management")).toBeInTheDocument();
    expect(api.skills).toHaveBeenCalledTimes(2);
  });

  it("keeps create and delete working", async () => {
    const localSkill = makeSkill({
      name: "local-notes",
      path: "/data/skills/local-notes",
      source: "local",
    });
    vi.mocked(api.skills).mockResolvedValue(makeResponse({ skills: [localSkill] }));
    vi.mocked(api.createSkill).mockResolvedValue({ skill: makeFull({ name: "new-skill" }) });
    vi.mocked(api.deleteSkill).mockResolvedValue({ deleted: true });
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);

    renderPanel();

    await screen.findByText("local-notes");
    fireEvent.click(screen.getByRole("button", { name: "إنشاء مهارة" }));

    const form = screen.getByRole("form", { name: "إنشاء مهارة" });
    fireEvent.change(within(form).getByLabelText(/الاسم/), { target: { value: "New Skill" } });
    fireEvent.change(within(form).getByLabelText(/الوصف/), { target: { value: "وصف جديد" } });
    fireEvent.change(within(form).getByLabelText(/التعليمات/), { target: { value: "تعليمات كافية لإنشاء المهارة الجديدة." } });
    fireEvent.click(within(form).getByRole("button", { name: "إنشاء مهارة" }));

    await waitFor(() => {
      expect(api.createSkill).toHaveBeenCalledWith({
        name: "new-skill",
        description: "وصف جديد",
        instructions: "تعليمات كافية لإنشاء المهارة الجديدة.",
        version: "0.1.0",
        tools: [],
        dependencies: [],
      });
    });
    expect(notify).toHaveBeenCalledWith("تم الحفظ");
    await waitFor(() => expect(api.skills).toHaveBeenCalledTimes(2));

    fireEvent.click(screen.getByRole("button", { name: "حذف: local-notes" }));
    await waitFor(() => expect(api.deleteSkill).toHaveBeenCalledWith("local-notes"));
    expect(confirmSpy).toHaveBeenCalled();
    await waitFor(() => expect(api.skills).toHaveBeenCalledTimes(3));
  });

  it("shows catalog badges, installs only non-installed skills, and filters by search, category and status", async () => {
    const daily = makeSkill({
      name: "daily-digest", description: "ملخص يومي", category: "productivity",
      builtin: true, installed: false, managed: false, tags: ["إنتاجية"],
    });
    const zipSkill = makeSkill({
      name: "zip-skill", path: "/data/skills/writing/zip-skill", source: "local",
      description: "مهارة مثبتة", category: "writing", builtin: false, installed: true, managed: true,
    });
    const offSkill = makeSkill({
      name: "off-skill", path: "/data/skills/writing/off-skill", source: "local",
      description: "مهارة معطلة", category: "writing", builtin: false, installed: true,
      managed: false, enabled: false, disabled: true,
    });
    const badSkill = makeSkill({
      name: "bad-skill", path: "/data/skills/research/bad-skill", source: "local",
      description: "مهارة مسحوبة", category: "research", builtin: false, installed: true,
      revoked: true, revocation_reason: "سبب السحب التجريبي", enabled: false,
    });
    const futureSkill = makeSkill({
      name: "future-skill", path: "/remote/future-skill", source: "github",
      description: "غير مثبتة", category: "development", builtin: false, installed: false,
      managed: false, enabled: false, disabled: false,
    });
    vi.mocked(api.skillCatalog).mockResolvedValue(makeCatalog({
      skills: [daily, zipSkill, offSkill, badSkill, futureSkill],
      disabled: ["off-skill"],
    }));

    renderPanel();

    await screen.findByText("file-management");
    fireEvent.click(screen.getByRole("tab", { name: /الكتالوج/ }));
    expect(await screen.findByRole("heading", { name: "daily-digest" })).toBeInTheDocument();

    const dailyCard = cardFor("daily-digest");
    expect(within(dailyCard).getByText("مدمجة")).toBeInTheDocument();
    expect(within(dailyCard).getByText("productivity")).toBeInTheDocument();
    expect(within(dailyCard).getByText("ملخص يومي")).toBeInTheDocument();
    expect(within(dailyCard).queryByRole("button", { name: "تثبيت" })).not.toBeInTheDocument();

    const zipCard = cardFor("zip-skill");
    expect(within(zipCard).getByText("مثبتة")).toBeInTheDocument();
    expect(within(zipCard).getByText("محلية")).toBeInTheDocument();

    const offCard = cardFor("off-skill");
    expect(within(offCard).getByText("معطلة")).toBeInTheDocument();
    expect(within(offCard).queryByRole("button", { name: "تثبيت" })).not.toBeInTheDocument();

    const badCard = cardFor("bad-skill");
    expect(within(badCard).getByText("مسحوبة")).toBeInTheDocument();
    expect(within(badCard).getByText("سبب السحب التجريبي")).toBeInTheDocument();
    expect(within(badCard).queryAllByRole("button")).toHaveLength(0);

    const futureCard = cardFor("future-skill");
    expect(within(futureCard).queryByText("معطلة")).not.toBeInTheDocument();
    expect(within(futureCard).getByRole("button", { name: "تثبيت" })).toBeInTheDocument();

    const search = screen.getByLabelText("ابحث بالاسم أو الوصف أو الفئة…");
    fireEvent.change(search, { target: { value: "future" } });
    expect(screen.getByRole("heading", { name: "future-skill" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "daily-digest" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "مسح الفلاتر" }));
    expect(await screen.findByRole("heading", { name: "daily-digest" })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("الفئة"), { target: { value: "writing" } });
    expect(screen.getByRole("heading", { name: "zip-skill" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "off-skill" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "daily-digest" })).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("الحالة"), { target: { value: "disabled" } });
    expect(screen.getByRole("heading", { name: "off-skill" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "zip-skill" })).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("الفئة"), { target: { value: "all" } });
    fireEvent.change(screen.getByLabelText("الحالة"), { target: { value: "revoked" } });
    expect(screen.getByRole("heading", { name: "bad-skill" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "off-skill" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "مسح الفلاتر" }));
    expect(await screen.findByRole("heading", { name: "daily-digest" })).toBeInTheDocument();
  });

  it("disables a skill with a loading state and updates its status", async () => {
    const localSkill = makeSkill({
      name: "local-notes", path: "/data/skills/local-notes", source: "local",
    });
    vi.mocked(api.skills).mockResolvedValue(makeResponse({ skills: [localSkill] }));
    let resolveDisable!: (value: Awaited<ReturnType<typeof api.disableSkill>>) => void;
    vi.mocked(api.disableSkill).mockReturnValue(new Promise((resolve) => {
      resolveDisable = resolve;
    }) as ReturnType<typeof api.disableSkill>);

    renderPanel();

    await screen.findByRole("heading", { name: "local-notes" });
    fireEvent.click(screen.getByRole("button", { name: "تعطيل: local-notes" }));
    expect(api.disableSkill).toHaveBeenCalledWith("local-notes");

    const card = cardFor("local-notes");
    expect(within(card).getByText("جارٍ التعطيل…")).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "جارٍ التعطيل…: local-notes" })).toBeDisabled();
    expect(within(card).getByText("معطلة")).toBeInTheDocument();

    await act(async () => {
      resolveDisable({
        name: "local-notes", enabled: false, disabled: true,
        skill: { ...localSkill, enabled: false, disabled: true },
      });
    });

    expect(await within(card).findByRole("button", { name: "تفعيل: local-notes" })).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("تم تعطيل المهارة");
  });

  it("reverts the optimistic toggle when enable fails", async () => {
    const localSkill = makeSkill({
      name: "local-notes", path: "/data/skills/local-notes", source: "local",
      enabled: false, disabled: true,
    });
    vi.mocked(api.skills).mockResolvedValue(makeResponse({ skills: [localSkill] }));
    let rejectEnable!: (reason?: unknown) => void;
    vi.mocked(api.enableSkill).mockReturnValue(new Promise((_, reject) => {
      rejectEnable = reject;
    }) as ReturnType<typeof api.enableSkill>);

    renderPanel();

    await screen.findByRole("heading", { name: "local-notes" });
    const card = cardFor("local-notes");
    expect(within(card).getByText("معطلة")).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "تفعيل: local-notes" }));
    expect(within(card).getByRole("button", { name: "جارٍ التفعيل…: local-notes" })).toBeDisabled();
    expect(within(card).queryByText("معطلة")).not.toBeInTheDocument();

    await act(async () => {
      rejectEnable(new Error("skill is revoked"));
    });

    expect(await within(card).findByRole("button", { name: "تفعيل: local-notes" })).toBeInTheDocument();
    expect(within(card).getByText("معطلة")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("skill is revoked", true);
  });

  it("updates a managed skill, asks explicitly before force, and shows the scan result", async () => {
    const ghSkill = makeSkill({
      name: "gh-skill", path: "/data/skills/writing/gh-skill", source: "github",
      description: "GitHub skill",
    });
    const updated = makeFull({ name: "gh-skill", version: "2.0.0", source: "github", path: "/data/skills/writing/gh-skill" });
    vi.mocked(api.skills).mockResolvedValue(makeResponse({ skills: [ghSkill] }));
    vi.mocked(api.skillCatalog).mockResolvedValue(makeCatalog({
      skills: [{ ...ghSkill, builtin: false, installed: true, managed: true }],
    }));
    const forceError = Object.assign(
      new Error("local changes were detected in 'gh-skill'; updating would replace your local copy. Run update again with force to approve replacing it."),
      { status: 409 },
    );
    const scanResult = {
      severity: "caution",
      findings: [{ rule: "external_url", severity: "caution", message: "references an external URL", path: "SKILL.md", line: 3 }],
      scanned_files: 2,
      scanned_bytes: 100,
      truncated: false,
    };
    vi.mocked(api.updateSkill)
      .mockRejectedValueOnce(forceError)
      .mockResolvedValueOnce({ skill: updated, scan: scanResult });

    renderPanel();

    await screen.findByRole("heading", { name: "gh-skill" });
    fireEvent.click(screen.getByRole("button", { name: "تحديث: gh-skill" }));
    const dialog = await screen.findByRole("dialog", { name: /تحديث المهارة/ });
    expect(await within(dialog).findByText(/local changes were detected/)).toBeInTheDocument();
    await waitFor(() => expect(api.updateSkill).toHaveBeenNthCalledWith(1, "gh-skill", {}));

    const forceCheckbox = within(dialog).getByLabelText("أوافق على استبدال التعديلات المحلية (force)");
    const retryButton = within(dialog).getByRole("button", { name: "تحديث واستبدال التعديلات" });
    expect(retryButton).toBeDisabled();
    fireEvent.click(forceCheckbox);
    expect(retryButton).toBeEnabled();
    fireEvent.click(retryButton);

    await waitFor(() => expect(api.updateSkill).toHaveBeenNthCalledWith(2, "gh-skill", { force: true }));
    expect(await within(dialog).findByText("تم تحديث المهارة")).toBeInTheDocument();
    expect(within(dialog).getByText("references an external URL")).toBeInTheDocument();
    expect(within(dialog).getByText("external_url")).toBeInTheDocument();
    expect(within(dialog).getAllByText("تحذير").length).toBeGreaterThanOrEqual(1);
    expect(vi.mocked(api.updateSkill).mock.calls.every(([, payload]) => !payload || !("allow_dangerous" in payload))).toBe(true);
    expect(notify).toHaveBeenCalledWith("تم تحديث المهارة");
  });

  it("requires explicit branch approval for GitHub and maps ZIP installs to source local without allow_branch", async () => {
    vi.mocked(api.installSkill)
      .mockResolvedValueOnce({
        skill: makeFull({ name: "gh-skill", source: "github" }),
        scan: {
          severity: "caution",
          findings: [{ rule: "external_url", severity: "caution", message: "references an external URL", path: "SKILL.md", line: 2 }],
          scanned_files: 3,
          scanned_bytes: 200,
          truncated: false,
        },
      })
      .mockResolvedValueOnce({
        skill: makeFull({ name: "zip-skill", source: "local" }),
        scan: { severity: "safe", findings: [], scanned_files: 2, scanned_bytes: 120, truncated: false },
      });

    renderPanel();
    await screen.findByText("file-management");
    fireEvent.click(screen.getByRole("button", { name: "تثبيت مهارة" }));
    const dialog = await screen.findByRole("dialog", { name: "تثبيت مهارة" });

    fireEvent.change(within(dialog).getByLabelText("مستودع GitHub"), { target: { value: "acme/skills" } });
    fireEvent.change(within(dialog).getByLabelText("commit أو الفرع/الوسم"), { target: { value: "main" } });
    expect(within(dialog).getByText(/هذا المرجع فرع أو وسم/)).toBeInTheDocument();
    const submit = within(dialog).getByRole("button", { name: "تثبيت" });
    expect(submit).toBeDisabled();

    const branchConfirm = within(dialog).getByLabelText("أوافق على تثبيت فرع/وسم (allow_branch)");
    fireEvent.click(branchConfirm);
    expect(submit).toBeEnabled();
    fireEvent.click(submit);

    await waitFor(() => expect(api.installSkill).toHaveBeenCalledWith({
      source: "github", identifier: "acme/skills", commit: "main", allow_branch: true,
    }));
    expect(await within(dialog).findByText("تم تثبيت المهارة بنجاح")).toBeInTheDocument();
    expect(within(dialog).getByText("references an external URL")).toBeInTheDocument();
    expect(within(dialog).getAllByText("تحذير").length).toBeGreaterThanOrEqual(1);
    expect(notify).toHaveBeenCalledWith("تم تثبيت المهارة");

    fireEvent.click(within(dialog).getByRole("button", { name: "تثبيت مهارة أخرى" }));
    fireEvent.click(within(dialog).getByRole("radio", { name: /ملف ZIP/ }));
    fireEvent.change(within(dialog).getByLabelText("مسار ملف ZIP"), { target: { value: "C:\\skills\\pkg.zip" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "تثبيت" }));

    await waitFor(() => expect(api.installSkill).toHaveBeenNthCalledWith(2, {
      source: "local", identifier: "C:\\skills\\pkg.zip",
    }));
    const firstPayload = vi.mocked(api.installSkill).mock.calls[0][0];
    expect(firstPayload).not.toHaveProperty("allow_dangerous");
  });

  it("shows the raw server error, never sends allow_dangerous early, and shows dangerous findings after explicit confirmation", async () => {
    const serverError = "skill package 'danger' was refused by the safety scanner (dangerous findings: remote_pipe_shell); no files were written";
    vi.mocked(api.installSkill)
      .mockRejectedValueOnce(new Error(serverError))
      .mockResolvedValueOnce({
        skill: makeFull({ name: "danger", source: "local" }),
        scan: {
          severity: "dangerous",
          findings: [{
            rule: "remote_pipe_shell", severity: "dangerous",
            message: "downloads a remote script and pipes it directly into a shell",
            path: "scripts/run.sh", line: 1,
          }],
          scanned_files: 2,
          scanned_bytes: 300,
          truncated: false,
        },
      });

    renderPanel();
    await screen.findByText("file-management");
    fireEvent.click(screen.getByRole("button", { name: "تثبيت مهارة" }));
    const dialog = await screen.findByRole("dialog", { name: "تثبيت مهارة" });

    fireEvent.click(within(dialog).getByRole("radio", { name: /مجلد محلي/ }));
    fireEvent.change(within(dialog).getByLabelText("مسار المجلد المحلي"), { target: { value: "C:\\skills\\danger" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "تثبيت" }));

    expect(await within(dialog).findByText(serverError)).toBeInTheDocument();
    await waitFor(() => expect(api.installSkill).toHaveBeenNthCalledWith(1, {
      source: "local", identifier: "C:\\skills\\danger",
    }));
    expect(vi.mocked(api.installSkill).mock.calls[0][0]).not.toHaveProperty("allow_dangerous");
    expect(within(dialog).getByText("تحذير: الحزمة مصنفة خطرة")).toBeInTheDocument();

    const dangerButton = within(dialog).getByRole("button", { name: "تثبيت رغم التحذير" });
    expect(dangerButton).toBeDisabled();
    expect(api.installSkill).toHaveBeenCalledTimes(1);

    fireEvent.click(within(dialog).getByLabelText(/أفهم المخاطر وأريد تثبيت هذه الحزمة/));
    expect(dangerButton).toBeEnabled();
    fireEvent.click(dangerButton);

    await waitFor(() => expect(api.installSkill).toHaveBeenNthCalledWith(2, {
      source: "local", identifier: "C:\\skills\\danger", allow_dangerous: true,
    }));
    expect(await within(dialog).findByText("تم تثبيت المهارة بنجاح")).toBeInTheDocument();
    expect(within(dialog).getByText("remote_pipe_shell")).toBeInTheDocument();
    expect(within(dialog).getByText("downloads a remote script and pipes it directly into a shell")).toBeInTheDocument();
    expect(within(dialog).getAllByText("خطر").length).toBeGreaterThanOrEqual(1);
    expect(notify).toHaveBeenCalledWith("تم تثبيت المهارة");
  });

  it("shows catalog load error with retry and an empty catalog state", async () => {
    const daily = makeSkill({
      name: "daily-digest", builtin: true, installed: false, managed: false, category: "productivity",
    });
    vi.mocked(api.skillCatalog)
      .mockRejectedValueOnce(new Error("catalog offline"))
      .mockResolvedValueOnce(makeCatalog({ skills: [daily] }));

    const first = renderPanel();
    await screen.findByText("file-management");
    fireEvent.click(screen.getByRole("tab", { name: /الكتالوج/ }));
    expect(await screen.findByText("catalog offline")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /إعادة المحاولة/ }));
    expect(await screen.findByRole("heading", { name: "daily-digest" })).toBeInTheDocument();
    first.unmount();

    vi.mocked(api.skillCatalog).mockResolvedValue(makeCatalog());
    renderPanel();
    await screen.findByText("file-management");
    fireEvent.click(screen.getByRole("tab", { name: /الكتالوج/ }));
    expect(await screen.findByText("الكتالوج فارغ")).toBeInTheDocument();
    const panel = screen.getByRole("tabpanel", { name: /الكتالوج/ });
    expect(within(panel).getByRole("button", { name: /تثبيت مهارة/ })).toBeInTheDocument();
  });

  it("renders English labels in LTR and does not duplicate the revoked refusal as a validation error", async () => {
    vi.mocked(api.skills).mockResolvedValue(makeResponse({
      skills: [
        makeSkill({ name: "safe-skill" }),
        makeSkill({
          name: "risky-skill", path: "/data/skills/risky-skill", source: "clawhub",
          source_trusted: false,
        }),
      ],
      revoked: [{ name: "old-skill", reason: "Deprecated for security reasons" }],
      errors: { "old-skill": ["skill 'old-skill' is revoked: Deprecated for security reasons"] },
    }));

    renderPanel("en");

    expect(await screen.findByRole("heading", { name: /Revoked skills/ })).toBeInTheDocument();
    expect(screen.getByText("Revoked")).toBeInTheDocument();
    expect(screen.getByText("Deprecated for security reasons")).toBeInTheDocument();
    expect(screen.getByText("Untrusted")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /Rejected or invalid skills/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/is revoked/)).not.toBeInTheDocument();
    expect(document.documentElement.dir).toBe("ltr");
  });
});
