import { describe, expect, it } from "vitest";
import { render, screen, act } from "@testing-library/react";
import { ar, en, I18nProvider, useI18n } from "../i18n";

function Probe() {
  const { t, lang, setLang, dir } = useI18n();
  return (
    <div>
      <span data-testid="lang">{lang}</span>
      <span data-testid="dir">{dir}</span>
      <span data-testid="newchat">{t("newChat")}</span>
      <button onClick={() => setLang("en")}>switch</button>
    </div>
  );
}

describe("i18n", () => {
  it("has identical keys in Arabic and English dictionaries", () => {
    expect(Object.keys(en).sort()).toEqual(Object.keys(ar).sort());
    for (const v of Object.values(ar)) expect(v.length).toBeGreaterThan(0);
    for (const v of Object.values(en)) expect(v.length).toBeGreaterThan(0);
  });

  it("defaults to Arabic RTL and switches to English LTR at runtime", () => {
    localStorage.clear();
    render(<I18nProvider><Probe /></I18nProvider>);
    expect(screen.getByTestId("lang").textContent).toBe("ar");
    expect(screen.getByTestId("dir").textContent).toBe("rtl");
    expect(screen.getByTestId("newchat").textContent).toBe("محادثة جديدة");
    expect(document.documentElement.dir).toBe("rtl");
    act(() => { screen.getByText("switch").click(); });
    expect(screen.getByTestId("lang").textContent).toBe("en");
    expect(screen.getByTestId("dir").textContent).toBe("ltr");
    expect(screen.getByTestId("newchat").textContent).toBe("New Chat");
    expect(document.documentElement.dir).toBe("ltr");
    expect(document.documentElement.lang).toBe("en");
  });
});
