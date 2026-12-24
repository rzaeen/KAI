import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import AccessPanel from "../panels/AccessPanel";
import { api } from "../api";
import type {
  ApprovalLease, PairingCode, PairingIssued, Settings, SubagentProfile,
} from "../types";

vi.mock("../api", () => ({
  api: {
    settings: vi.fn(),
    updateSettings: vi.fn(),
    approvalLeases: vi.fn(),
    createApprovalLease: vi.fn(),
    revokeApprovalLease: vi.fn(),
    revokeAllApprovalLeases: vi.fn(),
    pairingCodes: vi.fn(),
    issuePairing: vi.fn(),
    revokePairing: vi.fn(),
  },
}));

const notify = vi.fn();

const baseSettings: Settings = {
  language: "ar", theme: "dark", accent: "cyan", font_scale: "medium", sidebar_density: "comfortable", reduce_motion: false,
  auto_approve: [], allowed_roots: [],
  max_steps: 12, max_seconds: 180, max_tool_calls: 24, max_tokens: 60000, temperature: 0.7,
  max_output_tokens: 2048, max_context_tokens: 24000,
  subagent_profiles: {
    fast: { provider: "ollama", model: "qwen:7b", max_steps: 4, temperature: 0.2 },
    writer: { model: "gpt-x" },
  },
};

const nowSec = () => Date.now() / 1000;
const activeLease: ApprovalLease = {
  id: 1, tool: "terminal", session_id: "*", level: "execute", reason: "تشغيل الاختبارات",
  created_at: nowSec() - 30, expires_at: nowSec() + 300, revoked_at: null, active: true,
};
const revokedLease: ApprovalLease = {
  id: 2, tool: "file_manager", session_id: "s1", level: "write", reason: "قديمة",
  created_at: nowSec() - 400, expires_at: nowSec() + 100, revoked_at: nowSec() - 10, active: false,
};
const expiredLease: ApprovalLease = {
  id: 3, tool: "*", session_id: "*", level: "write", reason: "",
  created_at: nowSec() - 1000, expires_at: nowSec() - 20, revoked_at: null, active: false,
};
const allLeases = [activeLease, revokedLease, expiredLease];

const activeCode: PairingCode = {
  id: 1, platform: "telegram", user_id: 12345, chat_id: null,
  created_at: nowSec() - 10, expires_at: nowSec() + 590, expired: false, used: false, revoked: false,
};
const usedCode: PairingCode = {
  id: 2, platform: "telegram", user_id: 555, chat_id: -1001,
  created_at: nowSec() - 200, expires_at: nowSec() + 400, expired: false, used: true, revoked: false,
};
const expiredCode: PairingCode = {
  id: 3, platform: "telegram", user_id: 777, chat_id: null,
  created_at: nowSec() - 900, expires_at: nowSec() - 10, expired: true, used: false, revoked: false,
};
const revokedCode: PairingCode = {
  id: 4, platform: "telegram", user_id: 888, chat_id: null,
  created_at: nowSec() - 100, expires_at: nowSec() + 300, expired: false, used: false, revoked: true,
};
const allCodes = [activeCode, usedCode, expiredCode, revokedCode];

function renderPanel(initialLang: "ar" | "en" = "ar") {
  return render(
    <I18nProvider initialLang={initialLang}>
      <AccessPanel notify={notify} />
    </I18nProvider>,
  );
}

function profileCard(name: string): HTMLElement {
  return screen.getByRole("heading", { level: 3, name }).closest("article") as HTMLElement;
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => { resolve = res; });
  return { promise, resolve };
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  for (const fn of [
    api.settings, api.updateSettings, api.approvalLeases, api.createApprovalLease,
    api.revokeApprovalLease, api.revokeAllApprovalLeases, api.pairingCodes, api.issuePairing, api.revokePairing,
  ]) vi.mocked(fn).mockReset();

  vi.mocked(api.settings).mockResolvedValue({ settings: baseSettings, workspace: "", data_dir: "" });
  vi.mocked(api.updateSettings).mockImplementation(async (patch) => {
    const next = { ...baseSettings, ...patch } as Settings;
    baseSettings.subagent_profiles = next.subagent_profiles;
    return { settings: next };
  });
  vi.mocked(api.approvalLeases).mockImplementation(async (includeInactive = false) => ({
    leases: includeInactive ? allLeases : allLeases.filter((lease) => !lease.revoked_at && lease.expires_at > nowSec()),
  }));
  vi.mocked(api.createApprovalLease).mockResolvedValue({ lease: activeLease, ...activeLease } as never);
  vi.mocked(api.revokeApprovalLease).mockResolvedValue({ revoked: true, lease: { ...activeLease, revoked_at: nowSec(), active: false } });
  vi.mocked(api.revokeAllApprovalLeases).mockResolvedValue({ revoked: 1 });
  vi.mocked(api.pairingCodes).mockImplementation(async (includeInactive = false) => ({
    codes: includeInactive ? allCodes : [activeCode],
  }));
  vi.mocked(api.issuePairing).mockResolvedValue({
    id: 9, platform: "telegram", user_id: 12345, chat_id: null, code: "ABCD2345",
    created_at: nowSec(), expires_at: nowSec() + 600, ttl_seconds: 600,
  } as PairingIssued);
  vi.mocked(api.revokePairing).mockResolvedValue({ revoked: true });
});

afterEach(() => {
  baseSettings.subagent_profiles = {
    fast: { provider: "ollama", model: "qwen:7b", max_steps: 4, temperature: 0.2 },
    writer: { model: "gpt-x" },
  };
  document.documentElement.dir = "rtl";
  vi.restoreAllMocks();
});

function openTab(name: RegExp) {
  fireEvent.click(screen.getByRole("tab", { name }));
}

describe("AccessPanel subagent profiles", () => {
  it("lists profiles, validates add/edit/delete and persists through PUT /api/settings", async () => {
    renderPanel();
    expect(await screen.findByRole("heading", { level: 1, name: "الوصول والوكلاء" })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { level: 3, name: "fast" })).toBeInTheDocument();
    const fastCard = profileCard("fast");
    expect(within(fastCard).getByText(/المزود/)).toHaveTextContent("ollama");
    expect(within(fastCard).getByText(/النموذج/)).toHaveTextContent("qwen:7b");
    expect(within(fastCard).getByText(/أقصى خطوات: 4/)).toBeInTheDocument();
    expect(profileCard("writer")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /إضافة ملف وكيل/ }));
    let dialog = screen.getByRole("dialog", { name: "إضافة ملف وكيل" });
    fireEvent.change(within(dialog).getByLabelText("اسم الملف"), { target: { value: "bad name!" } });
    fireEvent.change(within(dialog).getByLabelText("أقصى خطوات"), { target: { value: "99" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الملف" }));
    expect(within(dialog).getByText("اسم الملف غير صالح.")).toBeInTheDocument();
    expect(within(dialog).getByText(/قيمة غير صالحة/)).toBeInTheDocument();
    expect(api.updateSettings).not.toHaveBeenCalled();

    fireEvent.change(within(dialog).getByLabelText("اسم الملف"), { target: { value: "fast" } });
    fireEvent.change(within(dialog).getByLabelText("أقصى خطوات"), { target: { value: "4" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الملف" }));
    expect(within(dialog).getByText("يوجد ملف بهذا الاسم.")).toBeInTheDocument();

    fireEvent.change(within(dialog).getByLabelText("اسم الملف"), { target: { value: "research" } });
    fireEvent.change(within(dialog).getByLabelText("المزود (اختياري)"), { target: { value: "openai" } });
    fireEvent.change(within(dialog).getByLabelText("النموذج (اختياري)"), { target: { value: "gpt-4o" } });
    fireEvent.change(within(dialog).getByLabelText("أقصى خطوات"), { target: { value: "4" } });
    fireEvent.change(within(dialog).getByLabelText("أقصى ثوانٍ"), { target: { value: "30" } });
    fireEvent.change(within(dialog).getByLabelText("أقصى استدعاءات أدوات"), { target: { value: "6" } });
    fireEvent.change(within(dialog).getByLabelText("أقصى رموز"), { target: { value: "5000" } });
    fireEvent.change(within(dialog).getByLabelText("درجة الإبداع"), { target: { value: "0.3" } });
    fireEvent.change(within(dialog).getByLabelText("أقصى رموز إخراج"), { target: { value: "1000" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الملف" }));
    await waitFor(() => expect(api.updateSettings).toHaveBeenCalledWith({
      subagent_profiles: expect.objectContaining({
        research: {
          provider: "openai", model: "gpt-4o", max_steps: 4, max_seconds: 30,
          max_tool_calls: 6, max_tokens: 5000, temperature: 0.3, max_output_tokens: 1000,
        },
      }),
    }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByRole("heading", { level: 3, name: "research" })).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("تم حفظ ملف الوكيل.");

    fireEvent.click(within(profileCard("fast")).getByRole("button", { name: "تعديل: fast" }));
    dialog = screen.getByRole("dialog", { name: "تعديل الملف: fast" });
    expect(within(dialog).getByLabelText("اسم الملف")).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("النموذج (اختياري)"), { target: { value: "qwen2.5:7b" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الملف" }));
    await waitFor(() => expect(api.updateSettings).toHaveBeenLastCalledWith({
      subagent_profiles: expect.objectContaining({
        fast: { provider: "ollama", model: "qwen2.5:7b", max_steps: 4, temperature: 0.2 },
      }),
    }));
    await waitFor(() => expect(within(profileCard("fast")).getByText(/qwen2.5:7b/)).toBeInTheDocument());

    fireEvent.click(within(profileCard("writer")).getByRole("button", { name: "حذف: writer" }));
    dialog = screen.getByRole("dialog", { name: "حذف ملف الوكيل؟" });
    expect(within(dialog).getByText("writer")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "حذف الملف" }));
    await waitFor(() => expect(api.updateSettings).toHaveBeenLastCalledWith({
      subagent_profiles: expect.not.objectContaining({ writer: expect.anything() }),
    }));
    await waitFor(() => expect(screen.queryByRole("heading", { level: 3, name: "writer" })).not.toBeInTheDocument());
    expect(notify).toHaveBeenCalledWith("تم حذف ملف الوكيل.");
  });

  it("keeps raw server errors in the profile dialog and recovers when retried", async () => {
    vi.mocked(api.updateSettings).mockRejectedValueOnce(new Error("profiles rejected by server"));
    renderPanel();
    await screen.findByRole("heading", { level: 3, name: "fast" });
    fireEvent.click(screen.getByRole("button", { name: /إضافة ملف وكيل/ }));
    const dialog = screen.getByRole("dialog", { name: "إضافة ملف وكيل" });
    fireEvent.change(within(dialog).getByLabelText("اسم الملف"), { target: { value: "research" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الملف" }));
    expect(await within(dialog).findByText("profiles rejected by server")).toBeInTheDocument();
    expect(dialog).toBeInTheDocument();
    expect(within(dialog).getByText("تعذّر حفظ إعدادات الوكلاء")).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: "حفظ الملف" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByRole("heading", { level: 3, name: "research" })).toBeInTheDocument();
  });

  it("supports accessible tabs with keyboard navigation", async () => {
    renderPanel();
    await screen.findByRole("heading", { level: 3, name: "fast" });
    const tablist = screen.getByRole("tablist", { name: "أقسام الوصول" });
    expect(within(tablist).getByRole("tab", { name: /الوكلاء الفرعيون/ })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(tablist, { key: "ArrowLeft" });
    const leasesTab = within(tablist).getByRole("tab", { name: /الحيازات/ });
    expect(leasesTab).toHaveAttribute("aria-selected", "true");
    expect(leasesTab).toHaveFocus();
    await waitFor(() => expect(api.approvalLeases).toHaveBeenCalledWith(false));
    fireEvent.keyDown(tablist, { key: "ArrowDown" });
    expect(within(tablist).getByRole("tab", { name: /الاقتران/ })).toHaveAttribute("aria-selected", "true");
  });
});

describe("AccessPanel approval leases", () => {
  it("creates leases with validation, revokes immediately, shows inactive leases and revokes all after confirmation", async () => {
    renderPanel();
    await screen.findByRole("heading", { level: 3, name: "fast" });
    openTab(/الحيازات/);
    const activeCard = await waitFor(() => screen.getByRole("heading", { level: 3, name: /الحيازة #1/ }).closest("article") as HTMLElement);
    expect(within(activeCard).getByText("نشطة")).toBeInTheDocument();
    expect(within(activeCard).getByText(/terminal/)).toBeInTheDocument();
    expect(within(activeCard).getByText("تنفيذ")).toBeInTheDocument();
    expect(screen.getByText("العمليات الخطرة لا تشملها الحيازات أبداً.")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("المدة (ثانية)"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "إنشاء الحيازة" }));
    expect(screen.getByText("المدة يجب أن تكون رقماً بين 1 و86400.")).toBeInTheDocument();
    expect(api.createApprovalLease).not.toHaveBeenCalled();

    const created: ApprovalLease = {
      id: 9, tool: "file_manager", session_id: "sess-1", level: "execute", reason: "اختبار",
      created_at: nowSec(), expires_at: nowSec() + 120, revoked_at: null, active: true,
    };
    vi.mocked(api.createApprovalLease).mockResolvedValueOnce({ lease: created, ...created } as never);
    fireEvent.change(screen.getByLabelText("الأداة (أو * للكل)"), { target: { value: "file_manager" } });
    fireEvent.change(screen.getByLabelText("جلسة (أو * للكل)"), { target: { value: "sess-1" } });
    fireEvent.change(screen.getByLabelText("المستوى"), { target: { value: "execute" } });
    fireEvent.change(screen.getByLabelText("المدة (ثانية)"), { target: { value: "120" } });
    fireEvent.change(screen.getByLabelText("السبب (اختياري)"), { target: { value: "اختبار" } });
    fireEvent.click(screen.getByRole("button", { name: "إنشاء الحيازة" }));
    await waitFor(() => expect(api.createApprovalLease).toHaveBeenCalledWith({
      tool: "file_manager", session_id: "sess-1", level: "execute", ttl_seconds: 120, reason: "اختبار",
    }));
    expect(await screen.findByRole("heading", { level: 3, name: /الحيازة #9/ })).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("أُنشئت الحيازة المؤقتة.");

    const card9 = screen.getByRole("heading", { level: 3, name: /الحيازة #9/ }).closest("article") as HTMLElement;
    fireEvent.click(within(card9).getByRole("button", { name: "سحب فوري" }));
    await waitFor(() => expect(api.revokeApprovalLease).toHaveBeenCalledWith(9));
    await waitFor(() => expect(screen.queryByRole("heading", { level: 3, name: /الحيازة #9/ })).not.toBeInTheDocument());
    expect(notify).toHaveBeenCalledWith("سُحبت الحيازة.");

    fireEvent.click(screen.getByLabelText("إظهار غير النشطة"));
    await waitFor(() => expect(api.approvalLeases).toHaveBeenLastCalledWith(true));
    expect(await screen.findByRole("heading", { level: 3, name: /الحيازة #2/ })).toBeInTheDocument();
    expect(screen.getByText("مسحوبة")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: /الحيازة #3/ })).toBeInTheDocument();
    expect(screen.getByText("منتهية")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /سحب جميع الحيازات/ }));
    const dialog = screen.getByRole("dialog", { name: "سحب جميع الحيازات النشطة؟" });
    expect(within(dialog).getByText(/سيُلغى كل تفويض مؤقت نشط فوراً/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "سحب جميع الحيازات" }));
    await waitFor(() => expect(api.revokeAllApprovalLeases).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(notify).toHaveBeenCalledWith("تم سحب الحيازات.");
  });

  it("shows raw lease errors inline and keeps the lease active on failure", async () => {
    vi.mocked(api.createApprovalLease).mockRejectedValueOnce(new Error("lease limit reached"));
    vi.mocked(api.revokeApprovalLease).mockRejectedValueOnce(new Error("lease not found"));
    renderPanel();
    await screen.findByRole("heading", { level: 3, name: "fast" });
    openTab(/الحيازات/);
    const activeCard = await waitFor(() => screen.getByRole("heading", { level: 3, name: /الحيازة #1/ }).closest("article") as HTMLElement);

    fireEvent.click(screen.getByRole("button", { name: "إنشاء الحيازة" }));
    expect(await screen.findByText("lease limit reached")).toBeInTheDocument();
    expect(notify).toHaveBeenCalledWith("lease limit reached", true);

    fireEvent.click(within(activeCard).getByRole("button", { name: "سحب فوري" }));
    expect(await screen.findByText("lease not found")).toBeInTheDocument();
    expect(within(activeCard).getByText("نشطة")).toBeInTheDocument();
  });
});

describe("AccessPanel pairing", () => {
  it("validates issue input, shows the one-time code without storing it, hides it, lists statuses and revokes", async () => {
    renderPanel();
    await screen.findByRole("heading", { level: 3, name: "fast" });
    openTab(/الاقتران/);
    const activeCard = await waitFor(() => screen.getByRole("heading", { level: 3, name: /أكواد الاقتران #1/ }).closest("article") as HTMLElement);
    expect(within(activeCard).getByText("نشط")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("معرّف المستخدم"), { target: { value: "abc" } });
    fireEvent.change(screen.getByLabelText("مدة الصلاحية (ثانية)"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "إصدار الرمز" }));
    expect(screen.getByText("أدخل معرّف مستخدم صحيحاً.")).toBeInTheDocument();
    expect(screen.getByText("المدة يجب أن تكون رقماً صحيحاً بين 30 و3600.")).toBeInTheDocument();
    expect(api.issuePairing).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("معرّف المستخدم"), { target: { value: "12345" } });
    fireEvent.change(screen.getByLabelText("مدة الصلاحية (ثانية)"), { target: { value: "600" } });
    fireEvent.click(screen.getByRole("button", { name: "إصدار الرمز" }));
    await waitFor(() => expect(api.issuePairing).toHaveBeenCalledWith({ user_id: 12345, ttl_seconds: 600 }));
    expect(await screen.findByText("ABCD2345")).toBeInTheDocument();
    expect(screen.getByText(/لن يُعرض مرة أخرى/)).toBeInTheDocument();
    expect(notify.mock.calls.some((call) => String(call[0]).includes("ABCD2345"))).toBe(false);
    expect(JSON.stringify(localStorage)).not.toContain("ABCD2345");

    fireEvent.click(screen.getByRole("button", { name: "إخفاء الرمز" }));
    expect(screen.queryByText("ABCD2345")).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("معرّف المحادثة (اختياري)"), { target: { value: "-1001" } });
    fireEvent.click(screen.getByRole("button", { name: "إصدار الرمز" }));
    await waitFor(() => expect(api.issuePairing).toHaveBeenLastCalledWith({ user_id: 12345, chat_id: -1001, ttl_seconds: 600 }));

    fireEvent.click(screen.getByLabelText("إظهار غير النشطة"));
    await waitFor(() => expect(api.pairingCodes).toHaveBeenLastCalledWith(true));
    expect(await screen.findByRole("heading", { level: 3, name: /أكواد الاقتران #2/ })).toBeInTheDocument();
    expect(screen.getByText("مستخدم")).toBeInTheDocument();
    expect(screen.getByText("منتهي")).toBeInTheDocument();
    expect(screen.getByText("ملغى")).toBeInTheDocument();

    const activeAfterToggle = screen.getByRole("heading", { level: 3, name: /أكواد الاقتران #1/ }).closest("article") as HTMLElement;
    fireEvent.click(within(activeAfterToggle).getByRole("button", { name: "إلغاء الرمز" }));
    await waitFor(() => expect(api.revokePairing).toHaveBeenCalledWith(1));
    await waitFor(() => expect(within(activeAfterToggle).getByText("ملغى")).toBeInTheDocument());
    expect(notify).toHaveBeenCalledWith("أُلغي رمز الاقتران.");
  });

  it("shows raw pairing issue errors and keeps the code hidden after refresh", async () => {
    vi.mocked(api.issuePairing).mockRejectedValueOnce(new Error("pairing is not available"));
    renderPanel();
    await screen.findByRole("heading", { level: 3, name: "fast" });
    openTab(/الاقتران/);
    await screen.findByRole("heading", { level: 3, name: /أكواد الاقتران #1/ });
    fireEvent.change(screen.getByLabelText("معرّف المستخدم"), { target: { value: "42" } });
    fireEvent.click(screen.getByRole("button", { name: "إصدار الرمز" }));
    expect(await screen.findByText("pairing is not available")).toBeInTheDocument();
    expect(screen.getByText("تعذّر إصدار رمز الاقتران")).toBeInTheDocument();

    vi.mocked(api.issuePairing).mockResolvedValueOnce({
      id: 9, platform: "telegram", user_id: 42, chat_id: null, code: "WXYZ6789",
      created_at: nowSec(), expires_at: nowSec() + 600, ttl_seconds: 600,
    });
    fireEvent.click(screen.getByRole("button", { name: "إصدار الرمز" }));
    expect(await screen.findByText("WXYZ6789")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /تحديث/ }));
    await waitFor(() => expect(screen.queryByText("WXYZ6789")).not.toBeInTheDocument());
  });

  it("renders English labels", async () => {
    renderPanel("en");
    expect(await screen.findByRole("heading", { level: 1, name: "Access & agents" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Subagent profiles/ })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Approval leases/ })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Pairing/ })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { level: 3, name: "fast" })).toBeInTheDocument();
  });
});
