import { beforeEach, describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import DesignSystemPanel from "../panels/DesignSystemPanel";

function renderPanel(lang: "ar" | "en" = "ar", theme: "dark" | "light" = "dark", accent = "cyan") {
  return render(
    <I18nProvider initialLang={lang}>
      <DesignSystemPanel theme={theme} accent={accent} />
    </I18nProvider>,
  );
}

beforeEach(() => {
  localStorage.clear();
});

describe("DesignSystemPanel", () => {
  it("shows current dark and light color tokens with CSS variable names and active theme marker", () => {
    renderPanel("ar", "dark", "azure");
    expect(screen.getByRole("heading", { level: 1, name: "نظام التصميم" })).toBeInTheDocument();
    expect(screen.getByText("الألوان")).toBeInTheDocument();
    expect(screen.getByText("الوضع الداكن")).toBeInTheDocument();
    expect(screen.getByText("الوضع الفاتح")).toBeInTheDocument();
    const darkCard = screen.getByText("الوضع الداكن").closest(".design-theme-card") as HTMLElement;
    const lightCard = screen.getByText("الوضع الفاتح").closest(".design-theme-card") as HTMLElement;
    expect(darkCard).toHaveAttribute("data-theme", "dark");
    expect(darkCard).toHaveAttribute("data-accent", "azure");
    expect(darkCard).toHaveAttribute("data-current", "true");
    expect(within(darkCard).getByText("الحالي")).toBeInTheDocument();
    expect(lightCard).toHaveAttribute("data-theme", "light");
    expect(lightCard).toHaveAttribute("data-current", "false");
    for (const token of [
      "--kai-color-bg", "--kai-color-surface", "--kai-color-text", "--kai-color-secondary",
    ]) { void token; }
    for (const token of [
      "--kai-color-bg", "--kai-color-surface", "--kai-color-text", "--kai-color-text-secondary",
      "--kai-color-accent", "--kai-color-border",
    ]) {
      expect(within(darkCard).getAllByText(token).length).toBeGreaterThanOrEqual(1);
      expect(within(lightCard).getAllByText(token).length).toBeGreaterThanOrEqual(1);
    }
    const swatch = darkCard.querySelector('[data-ds-swatch="dark-bg"]') as HTMLElement;
    expect(swatch.style.background).toContain("--kai-color-bg");
  });

  it("renders typography, borders/radii, button samples, fields, badges, Lucide icons and usage rules", () => {
    renderPanel("ar");
    for (const token of ["--kai-text-xs", "--kai-text-lg", "--kai-text-4xl"]) {
      expect(screen.getByText(token)).toBeInTheDocument();
    }
    for (const token of ["--kai-border-width", "--kai-border-width-strong", "--kai-radius-xs", "--kai-radius-lg", "--kai-radius-pill"]) {
      expect(screen.getByText(token)).toBeInTheDocument();
    }
    expect(screen.getByText("أساسي")).toBeInTheDocument();
    expect(screen.getByText("ثانوي")).toBeInTheDocument();
    expect(screen.getByText("شفاف")).toBeInTheDocument();
    expect(screen.getByText("خطر")).toBeInTheDocument();
    const disabledSample = screen.getByRole("button", { name: /معطّل/ });
    expect(disabledSample).toBeDisabled();

    expect((screen.getByLabelText("نص تجريبي") as HTMLInputElement).readOnly).toBe(true);
    expect(screen.getAllByText("رسالة خطأ توضيحية").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByLabelText("حقل معطّل")).toBeDisabled();

    expect(screen.getByText("نجاح")).toBeInTheDocument();
    expect(screen.getByText("تحذير")).toBeInTheDocument();
    expect(screen.getByText("خطأ")).toBeInTheDocument();
    expect(screen.getByText("أكسنت")).toBeInTheDocument();
    expect(screen.getByText("محايد")).toBeInTheDocument();

    expect(screen.getByRole("heading", { name: "أيقونات Lucide" })).toBeInTheDocument();
    for (const name of ["MessageSquare", "Settings", "CheckCircle2", "FolderOpen", "Palette"]) {
      expect(screen.getByText(name)).toBeInTheDocument();
    }
    expect(screen.getByRole("heading", { name: "التنقل" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "الحالة" })).toBeInTheDocument();

    expect(screen.getByRole("heading", { name: "قواعد الاستخدام" })).toBeInTheDocument();
    expect(screen.getByText(/بلا إيموجي/)).toBeInTheDocument();
    expect(screen.getByText(/role=dialog/)).toBeInTheDocument();
    expect(screen.getByText(/WCAG AA/)).toBeInTheDocument();
  });

  it("renders the English LTR design system labels", () => {
    renderPanel("en", "light");
    expect(screen.getByRole("heading", { level: 1, name: "Design System" })).toBeInTheDocument();
    expect(screen.getByText("Colors")).toBeInTheDocument();
    expect(screen.getByText("Dark mode")).toBeInTheDocument();
    expect(screen.getByText("Light mode")).toBeInTheDocument();
    expect(screen.getByText("Current")).toBeInTheDocument();
    expect(screen.getByText("Primary")).toBeInTheDocument();
    expect(screen.getByText("Disabled")).toBeInTheDocument();
    expect(screen.getByText(/No emoji/)).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("ltr");
  });
});
