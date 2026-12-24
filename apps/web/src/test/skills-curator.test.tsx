import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import SkillsPanel from "../panels/SkillsPanel";
import { api } from "../api";
import type { SkillFull, SkillImprovementResponse, SkillSummary, SkillVersion } from "../types";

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
    improveSkill: vi.fn(),
    approveSkillDraft: vi.fn(),
    refuseSkillDraft: vi.fn(),
    skillVersions: vi.fn(),
    rollbackSkill: vi.fn(),
  },
}));

const notify = vi.fn();

const base: SkillSummary = {
  name: "file-management", version: "1.0.0", description: "Built in skill.", tools: [], dependencies: [],
  author: "KAI", license: "Apache-2.0", path: "C:/KAI/packages/kai-skills/builtin_skills/file-management",
  source: "builtin", source_trusted: true, enabled: true, disabled: false, revoked: false,
};
const userSkill: SkillSummary = {
  ...base, name: "local-notes", version: "1.0.0", description: "User notes skill.", path: "/data/skills/local-notes",
  source: "local", source_trusted: true,
};
const improvedFull: SkillFull = {
  ...userSkill, version: "1.0.1", description: "Improved notes skill.", instructions: "Better steps",
  content: "", metadata: {}, files: [],
};

const improvement: SkillImprovementResponse = {
  ok: true,
  skill: "local-notes",
  base_version: "1.0.0",
  evidence_count: 3,
  diff: "--- current\n+++ proposed\n@@ -1 +1 @@\n-old step\n+better step",
  draft: {
    id: 41, name: "local-notes", base_skill: "local-notes", kind: "improvement",
    description: "Improved notes skill.", instructions: "Better steps", status: "pending",
    tags: "curator,evidence", reason: "curator", reviewer: "",
    diff: "--- current\n+++ proposed\n@@ -1 +1 @@\n-old step\n+better step", base_version: "1.0.0", evidence_count: 3, skill: "local-notes",
  },
};

const versionsSeed: SkillVersion[] = [
  { id: 9, skill_name: "local-notes", version: "1.0.0", description: "Old notes", instructions: "Old steps", source_draft_id: 41, created_at: 1700000000 },
  { id: 8, skill_name: "local-notes", version: "0.9.0", description: "Older notes", instructions: "Older steps", source_draft_id: null, created_at: 1699990000 },
];

function renderPanel() {
  return render(
    <I18nProvider initialLang="ar">
      <SkillsPanel notify={notify} />
    </I18nProvider>,
  );
}

function cardFor(name: string): HTMLElement {
  const heading = screen.getByRole("heading", { level: 3, name });
  return heading.closest("article") as HTMLElement;
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  const fns = Object.values(api).filter((value): value is ReturnType<typeof vi.fn> => typeof value === "function" && "mock" in value);
  for (const fn of fns) (fn as ReturnType<typeof vi.fn>).mockReset();
  vi.mocked(api.skills).mockResolvedValue({ skills: [base, userSkill], errors: {}, revoked: [], revocation_errors: [] });
  vi.mocked(api.skillCatalog).mockResolvedValue({ skills: [], disabled: [], errors: {}, revocation_errors: [] });
  vi.mocked(api.tools).mockResolvedValue({ tools: [] });
  vi.mocked(api.skillFiles).mockResolvedValue({ name: "local-notes", files: [], references_count: 0, enabled: true, disabled: false });
  vi.mocked(api.improveSkill).mockResolvedValue(improvement);
  vi.mocked(api.approveSkillDraft).mockResolvedValue({
    draft: { ...improvement.draft, status: "approved" },
    activation: { ok: true, skill: improvedFull as unknown as Record<string, unknown> },
  });
  vi.mocked(api.skillVersions).mockResolvedValue({ versions: versionsSeed });
  vi.mocked(api.rollbackSkill).mockResolvedValue({
    ok: true, skill: improvedFull, restored_version_id: 9, replaced_version_id: 10,
  });
});

afterEach(() => {
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
  vi.restoreAllMocks();
});

describe("SkillsPanel curator improvement and versions", () => {
  it("shows improve only for user skills, loads draft diff/evidence, validates reason and approves improvement", async () => {
    renderPanel();
    await screen.findByText("local-notes");
    expect(screen.queryByRole("button", { name: /حسّن المهارة: file-management/ })).not.toBeInTheDocument();
    fireEvent.click(within(cardFor("local-notes")).getByRole("button", { name: /حسّن المهارة: local-notes/ }));
    await waitFor(() => expect(api.improveSkill).toHaveBeenCalledWith("local-notes"));
    const dialog = await screen.findByRole("dialog", { name: /تحسين المهارة/ });
    expect(await within(dialog).findByText(/better step/)).toBeInTheDocument();
    expect(within(dialog).getByText(/الإصدار الأساس: v1\.0\.0/)).toBeInTheDocument();
    expect(within(dialog).getByText(/عدد الأدلة: 3/)).toBeInTheDocument();
    expect(within(dialog).getByText("Improved notes skill.")).toBeInTheDocument();
    expect(within(dialog).getByText("Better steps")).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: /اعتماد التحسين/ }));
    expect(within(dialog).getByText("اكتب سبباً واضحاً للاعتماد.")).toBeInTheDocument();
    expect(api.approveSkillDraft).not.toHaveBeenCalled();
    fireEvent.change(within(dialog).getByLabelText("سبب الاعتماد"), { target: { value: "أفضل بناءً على الأدلة" } });
    fireEvent.click(within(dialog).getByRole("button", { name: /اعتماد التحسين/ }));
    await waitFor(() => expect(api.approveSkillDraft).toHaveBeenCalledWith(41, "أفضل بناءً على الأدلة"));
    expect(await within(dialog).findByText(/اعتُمد التحسين/)).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("اعتُمد التحسين.");
  });

  it("shows improvement errors with retry and activation failure from approval", async () => {
    vi.mocked(api.improveSkill).mockRejectedValueOnce(new Error("built-in skills cannot be modified; create a user copy first"));
    renderPanel();
    await screen.findByText("local-notes");
    fireEvent.click(within(cardFor("local-notes")).getByRole("button", { name: /حسّن المهارة: local-notes/ }));
    const dialog = await screen.findByRole("dialog", { name: /تحسين المهارة/ });
    expect(await within(dialog).findByText(/built-in skills cannot be modified/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: /إعادة المحاولة/ }));
    expect(await within(dialog).findByText(/better step/)).toBeInTheDocument();

    vi.mocked(api.approveSkillDraft).mockResolvedValueOnce({
      draft: { ...improvement.draft, status: "approved" },
      activation: { ok: false, error: "proposal contains a secret" },
    });
    fireEvent.change(within(dialog).getByLabelText("سبب الاعتماد"), { target: { value: "سبب" } });
    fireEvent.click(within(dialog).getByRole("button", { name: /اعتماد التحسين/ }));
    expect(await within(dialog).findByText("proposal contains a secret")).toBeInTheDocument();
    expect(within(dialog).getByText("تعذّر تطبيق التحسين")).toBeInTheDocument();
  });

  it("lists versions and rolls back only after explicit confirmation with raw error handling", async () => {
    renderPanel();
    await screen.findByText("local-notes");
    fireEvent.click(within(cardFor("local-notes")).getByRole("button", { name: /الإصدارات: local-notes/ }));
    await waitFor(() => expect(api.skillVersions).toHaveBeenCalledWith("local-notes"));
    const dialog = await screen.findByRole("dialog", { name: /إصدارات المهارة/ });
    expect(await within(dialog).findByText("v1.0.0")).toBeInTheDocument();
    expect(within(dialog).getByText("v0.9.0")).toBeInTheDocument();
    expect(within(dialog).getByText("Old notes")).toBeInTheDocument();
    expect(within(dialog).getByText(/مسودة المصدر: #41/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: /استرجاع آخر نسخة/ }));
    const confirm = await screen.findByRole("dialog", { name: "استرجاع نسخة المهارة؟" });
    vi.mocked(api.rollbackSkill).mockRejectedValueOnce(new Error("no saved version found for this skill"));
    fireEvent.click(within(confirm).getByRole("button", { name: /تأكيد الاسترجاع/ }));
    expect(await within(confirm).findByText("no saved version found for this skill")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("no saved version found for this skill", true);
    fireEvent.click(within(confirm).getByRole("button", { name: /تأكيد الاسترجاع/ }));
    await waitFor(() => expect(api.rollbackSkill).toHaveBeenLastCalledWith("local-notes"));
    expect(notify).toHaveBeenCalledWith("استُعيدت نسخة المهارة.");
  });

  it("shows builtin versions without a rollback action, and handles empty/error versions", async () => {
    renderPanel();
    await screen.findByText("file-management");
    fireEvent.click(within(cardFor("file-management")).getByRole("button", { name: /الإصدارات: file-management/ }));
    const dialog = await screen.findByRole("dialog", { name: /إصدارات المهارة/ });
    expect(await within(dialog).findByText("v1.0.0")).toBeInTheDocument();
    expect(within(dialog).queryByRole("button", { name: /استرجاع آخر نسخة/ })).not.toBeInTheDocument();
    fireEvent.click(within(dialog).getAllByRole("button", { name: "إغلاق" }).at(-1) as HTMLElement);

    vi.mocked(api.skillVersions).mockRejectedValueOnce(new Error("versions unavailable")).mockResolvedValueOnce({ versions: [] });
    fireEvent.click(within(cardFor("local-notes")).getByRole("button", { name: /الإصدارات: local-notes/ }));
    const second = await screen.findByRole("dialog", { name: /إصدارات المهارة: local-notes/ });
    expect(await within(second).findByText("versions unavailable")).toBeInTheDocument();
    fireEvent.click(within(second).getByRole("button", { name: /إعادة المحاولة/ }));
    expect(await within(second).findByText("لا توجد نسخ محفوظة لهذه المهارة.")).toBeInTheDocument();
  });
});
