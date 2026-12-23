import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import SkillsPanel from "../panels/SkillsPanel";
import { api } from "../api";
import type { SkillFull, SkillSummary, SkillsResponse } from "../types";

vi.mock("../api", () => ({
  api: {
    skills: vi.fn(),
    skill: vi.fn(),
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
};

function makeResponse(overrides: Partial<SkillsResponse> = {}): SkillsResponse {
  return { skills: [], errors: {}, revoked: [], revocation_errors: [], ...overrides };
}

function makeFull(overrides: Partial<SkillFull> = {}): SkillFull {
  return {
    ...baseSkill,
    name: "local-detail",
    path: "/data/skills/local-detail",
    source: "local",
    source_trusted: true,
    instructions: "## Steps\n\n- Read the file first\n- Then edit it carefully",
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

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(api.skills).mockReset();
  vi.mocked(api.skill).mockReset();
  vi.mocked(api.createSkill).mockReset();
  vi.mocked(api.deleteSkill).mockReset();
  vi.mocked(api.tools).mockReset();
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
        {
          ...baseSkill,
          name: "local-notes",
          path: "/data/skills/local-notes",
          source: "local",
          source_trusted: true,
          category: "ملاحظات",
          description: "تنظيم الملاحظات اليومية",
        },
        {
          ...baseSkill,
          name: "gh-skill",
          path: "/data/skills/gh-skill",
          source: "https://github.com/acme/skills",
          source_trusted: true,
          description: "From GitHub",
        },
        {
          ...baseSkill,
          name: "risky-skill",
          path: "/data/skills/risky-skill",
          source: "clawhub",
          source_trusted: false,
          description: "Imported copy",
        },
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

  it("shows revoked skills, validation errors and revocation list problems with reasons and no fake actions", async () => {
    vi.mocked(api.skills).mockResolvedValue(makeResponse({
      skills: [{ ...baseSkill, name: "safe-skill" }],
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
      },
      revocation_errors: ["revocation list 'x' entry #2: missing written 'reason'; skipped"],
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
  });

  it("loads skill details with loading, metadata and rendered instructions", async () => {
    vi.mocked(api.skills).mockResolvedValue(makeResponse({
      skills: [{ ...baseSkill, name: "local-detail", path: "/data/skills/local-detail", source: "local", source_trusted: true }],
    }));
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
  });

  it("shows a detail error with retry and then renders the loaded skill", async () => {
    vi.mocked(api.skills).mockResolvedValue(makeResponse({
      skills: [{ ...baseSkill, name: "local-detail", path: "/data/skills/local-detail", source: "local", source_trusted: true }],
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

  it("shows an empty state when a skill has no instruction text", async () => {
    vi.mocked(api.skills).mockResolvedValue(makeResponse({
      skills: [{ ...baseSkill, name: "local-detail", path: "/data/skills/local-detail", source: "local", source_trusted: true }],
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
    const localSkill: SkillSummary = {
      ...baseSkill,
      name: "local-notes",
      path: "/data/skills/local-notes",
      source: "local",
      source_trusted: true,
    };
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

  it("renders English labels in LTR and does not duplicate the revoked refusal as a validation error", async () => {
    vi.mocked(api.skills).mockResolvedValue(makeResponse({
      skills: [
        { ...baseSkill, name: "safe-skill" },
        { ...baseSkill, name: "risky-skill", path: "/data/skills/risky-skill", source: "clawhub", source_trusted: false },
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
