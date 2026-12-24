import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import PreviewsPanel from "../panels/PreviewsPanel";
import { api, getToken } from "../api";
import type { SessionPreviewsResponse } from "../types";

vi.mock("../api", () => ({
  api: {
    sessionPreviews: vi.fn(),
    mediaFileBlob: vi.fn(),
  },
  getToken: vi.fn(() => ""),
}));

const previewsSeed: SessionPreviewsResponse = {
  previews: [
    {
      id: "p1", url: "/api/media/files/shot-one.png", title: "صفحة المثال الأولى",
      kind: "screenshot", created_at: 1700000000,
    },
    {
      id: "p2", url: "/api/media/files/shot-two.png", title: "نتيجة الاختبار",
      kind: "screenshot", created_at: "2026-12-24T10:30:00Z",
    },
  ],
};

function renderPanel(sessionId: string | null = "s1", refreshKey = 0, initialLang: "ar" | "en" = "ar") {
  const view = render(
    <I18nProvider initialLang={initialLang}>
      <PreviewsPanel sessionId={sessionId} refreshKey={refreshKey} />
    </I18nProvider>,
  );
  return {
    ...view,
    rerenderPanel: (nextSessionId: string | null, nextRefreshKey = refreshKey) => view.rerender(
      <I18nProvider initialLang={initialLang}>
        <PreviewsPanel sessionId={nextSessionId} refreshKey={nextRefreshKey} />
      </I18nProvider>,
    ),
  };
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(getToken).mockReturnValue("");
  vi.mocked(api.sessionPreviews).mockReset();
  vi.mocked(api.mediaFileBlob).mockReset();
  vi.mocked(api.sessionPreviews).mockResolvedValue(previewsSeed);
});

afterEach(() => {
  localStorage.clear();
  document.documentElement.dir = "rtl";
  document.documentElement.lang = "ar";
  vi.restoreAllMocks();
});

describe("PreviewsPanel", () => {
  it("does not request previews without a session and shows a clear no-session state", () => {
    const { rerenderPanel } = renderPanel(null);
    expect(screen.getByRole("heading", { level: 1, name: "المعاينة" })).toBeInTheDocument();
    expect(screen.getByText("لا توجد جلسة نشطة")).toBeInTheDocument();
    expect(screen.getByText("ابدأ محادثة أو افتح جلسة من السجل لعرض المعاينات.")).toBeInTheDocument();
    expect(api.sessionPreviews).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "تحديث" })).toBeDisabled();

    rerenderPanel("s/1");
    expect(api.sessionPreviews).toHaveBeenCalledTimes(1);
    expect(api.sessionPreviews).toHaveBeenCalledWith("s/1");

    rerenderPanel(null);
    expect(api.sessionPreviews).toHaveBeenCalledTimes(1);
    expect(screen.getByText("لا توجد جلسة نشطة")).toBeInTheDocument();
  });

  it("loads the session previews, renders safe image thumbnails with titles/times and refreshes on demand or turn end", async () => {
    let resolveLoad!: (value: SessionPreviewsResponse) => void;
    vi.mocked(api.sessionPreviews).mockReturnValueOnce(new Promise((resolve) => { resolveLoad = resolve; }));
    const { rerenderPanel } = renderPanel("s1");
    expect(screen.getByText("جارٍ تحميل المعاينات…")).toBeInTheDocument();
    expect(document.querySelector(".spinner")).not.toBeNull();
    resolveLoad(previewsSeed);

    expect(await screen.findByText("صفحة المثال الأولى")).toBeInTheDocument();
    expect(screen.getByText("نتيجة الاختبار")).toBeInTheDocument();
    expect(screen.getAllByText("لقطة شاشة")).toHaveLength(2);
    const thumb = screen.getByRole("img", { name: "صفحة المثال الأولى" }) as HTMLImageElement;
    expect(thumb.getAttribute("src")).toBe("/api/media/files/shot-one.png");
    expect(thumb.getAttribute("loading")).toBe("lazy");
    expect(screen.getByRole("list", { name: "قائمة المعاينات" })).toBeInTheDocument();
    expect(document.querySelector("iframe")).toBeNull();
    expect(api.mediaFileBlob).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "تحديث" }));
    await waitFor(() => expect(api.sessionPreviews).toHaveBeenCalledTimes(2));
    rerenderPanel("s1", 1);
    await waitFor(() => expect(api.sessionPreviews).toHaveBeenCalledTimes(3));
    expect(api.sessionPreviews).toHaveBeenLastCalledWith("s1");
  });

  it("opens a preview in a safe image viewer modal, closes it, and never creates an iframe", async () => {
    renderPanel("s1");
    await screen.findByText("صفحة المثال الأولى");
    fireEvent.click(screen.getByRole("button", { name: "فتح المعاينة: صفحة المثال الأولى" }));
    const dialog = screen.getByRole("dialog", { name: "صفحة المثال الأولى" });
    const img = within(dialog).getByRole("img", { name: "صفحة المثال الأولى" }) as HTMLImageElement;
    expect(img.getAttribute("src")).toBe("/api/media/files/shot-one.png");
    expect(img.getAttribute("referrerpolicy")).toBe("no-referrer");
    expect(within(dialog).getByText("لقطة شاشة")).toBeInTheDocument();
    expect(within(dialog).getByText(/وقت الالتقاط/)).toBeInTheDocument();
    expect(document.querySelector("iframe")).toBeNull();
    expect(dialog.querySelector("iframe")).toBeNull();

    fireEvent.click(within(dialog).getByRole("button", { name: "إغلاق المعاينة" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getByText("صفحة المثال الأولى")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "فتح المعاينة: نتيجة الاختبار" }));
    const secondDialog = screen.getByRole("dialog", { name: "نتيجة الاختبار" });
    expect(within(secondDialog).getByRole("img", { name: "نتيجة الاختبار" })).toBeInTheDocument();
    fireEvent.click(within(secondDialog).getByRole("button", { name: "إغلاق" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("shows an empty state when the session has no previews", async () => {
    vi.mocked(api.sessionPreviews).mockResolvedValue({ previews: [] });
    renderPanel("empty");
    expect(await screen.findByText("لا توجد معاينات لهذه الجلسة")).toBeInTheDocument();
    expect(screen.getByText("ستظهر هنا اللقطات التي يلتقطها المتصفح أو الكمبيوتر أثناء الجلسة.")).toBeInTheDocument();
    expect(api.sessionPreviews).toHaveBeenCalledWith("empty");
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
  });

  it("shows raw server errors with retry and recovers", async () => {
    vi.mocked(api.sessionPreviews).mockRejectedValueOnce(new Error("previews store unavailable"));
    renderPanel("s1");
    expect(await screen.findByText("previews store unavailable")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("previews store unavailable");

    vi.mocked(api.sessionPreviews).mockResolvedValueOnce(previewsSeed);
    fireEvent.click(screen.getByRole("button", { name: /إعادة المحاولة/ }));
    expect(await screen.findByText("صفحة المثال الأولى")).toBeInTheDocument();
    expect(api.sessionPreviews).toHaveBeenCalledTimes(2);
  });

  it("blocks external or unsafe preview URLs without loading them or using an iframe", async () => {
    vi.mocked(api.sessionPreviews).mockResolvedValue({
      previews: [
        { id: "evil", url: "https://evil.example/shot.png", title: "خارجي", kind: "screenshot", created_at: 1700000000 },
        { id: "js", url: "javascript:alert(1)", title: "سكريبت", kind: "screenshot", created_at: 1700000000 },
        { id: "trav", url: "/api/media/files/../secret.png", title: "اختراق مسار", kind: "screenshot", created_at: 1700000000 },
        { id: "ok", url: "/api/media/files/safe.png", title: "آمن", kind: "screenshot", created_at: 1700000000 },
      ],
    });
    renderPanel("s1");
    await screen.findByText("آمن");
    expect(screen.getAllByText("رابط المعاينة غير آمن")).toHaveLength(3);
    expect(screen.getAllByText(/لا تُعرض إلا ملفات الوسائط الآمنة/).length).toBeGreaterThanOrEqual(1);
    expect(document.querySelector("iframe")).toBeNull();
    expect(document.querySelector('img[src*="evil.example"]')).toBeNull();
    expect(document.querySelector('img[src^="javascript:"]')).toBeNull();
    expect(document.querySelector('img[src*="secret.png"]')).toBeNull();
    expect(screen.getByRole("img", { name: "آمن" }).getAttribute("src")).toBe("/api/media/files/safe.png");
    expect(screen.queryByRole("button", { name: "فتح المعاينة: خارجي" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "فتح المعاينة: سكريبت" })).not.toBeInTheDocument();
  });

  it("accepts an optional filename when the preview URL is empty or a page URL and builds a safe media path", async () => {
    vi.mocked(api.sessionPreviews).mockResolvedValue({
      previews: [
        { id: "f1", url: "", filename: "browser-1.png", title: "من ملف", kind: "screenshot", created_at: 1700000000 },
        { id: "f2", url: "https://example.test/page?token=x", filename: "screen-2.png", title: "من لقطة كمبيوتر", kind: "screenshot", created_at: 1700000000 },
        { id: "f3", url: "", title: "بلا مسار", kind: "screenshot", created_at: 1700000000 },
      ],
    });
    renderPanel("s1");
    expect(await screen.findByText("من ملف")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "من ملف" }).getAttribute("src")).toBe("/api/media/files/browser-1.png");
    expect(screen.getByRole("img", { name: "من لقطة كمبيوتر" }).getAttribute("src")).toBe("/api/media/files/screen-2.png");
    expect(screen.queryByRole("img", { name: "بلا مسار" })).not.toBeInTheDocument();
    expect(screen.getByText("بلا مسار")).toBeInTheDocument();
    expect(screen.getAllByText("رابط المعاينة غير آمن")).toHaveLength(1);
    expect(document.querySelector("iframe")).toBeNull();
  });

  it("fetches protected media with the saved bearer token as a blob and revokes the object URL", async () => {
    vi.mocked(getToken).mockReturnValue("secret-token");
    vi.mocked(api.mediaFileBlob).mockResolvedValue(new Blob(["png"], { type: "image/png" }));
    const createObjectURL = vi.fn(() => "blob:kai-preview-1");
    const revokeObjectURL = vi.fn();
    const originalCreate = URL.createObjectURL;
    const originalRevoke = URL.revokeObjectURL;
    Object.defineProperty(URL, "createObjectURL", { configurable: true, writable: true, value: createObjectURL });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, writable: true, value: revokeObjectURL });
    try {
      const view = renderPanel("s1");
      const img = await screen.findByRole("img", { name: "صفحة المثال الأولى" }) as HTMLImageElement;
      expect(api.mediaFileBlob).toHaveBeenCalledWith("/api/media/files/shot-one.png", expect.any(AbortSignal));
      expect(createObjectURL).toHaveBeenCalled();
      expect(img.getAttribute("src")).toBe("blob:kai-preview-1");
      view.unmount();
      expect(revokeObjectURL).toHaveBeenCalledWith("blob:kai-preview-1");
    } finally {
      Object.defineProperty(URL, "createObjectURL", { configurable: true, writable: true, value: originalCreate });
      Object.defineProperty(URL, "revokeObjectURL", { configurable: true, writable: true, value: originalRevoke });
    }
  });

  it("renders English labels and time formatting", async () => {
    renderPanel("s1", 0, "en");
    expect(await screen.findByRole("heading", { level: 1, name: "Previews" })).toBeInTheDocument();
    expect(await screen.findAllByText("Screenshot")).toHaveLength(2);
    expect(screen.getByRole("button", { name: "Open preview: صفحة المثال الأولى" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Refresh" })).toBeInTheDocument();
  });
});
