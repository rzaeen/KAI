/** Safe same-origin media-file path for preview images; blocks external URLs and traversal. */
export function safePreviewMediaPath(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  const value = raw.trim();
  if (!value || value.startsWith("//") || value.includes("\\")) return null;
  if (/[\u0000-\u001f\u007f]/.test(value)) return null;
  const baseOrigin = typeof location !== "undefined" ? location.origin : "http://localhost";
  let url: URL;
  try {
    url = new URL(value, baseOrigin);
  } catch {
    return null;
  }
  if (url.origin !== baseOrigin) return null;
  if (url.protocol !== "http:" && url.protocol !== "https:") return null;
  const prefix = "/api/media/files/";
  if (!url.pathname.startsWith(prefix)) return null;
  const encodedName = url.pathname.slice(prefix.length);
  if (!encodedName || encodedName.includes("/")) return null;
  let name: string;
  try {
    name = decodeURIComponent(encodedName);
  } catch {
    return null;
  }
  if (!name || name === "." || name === ".." || name.includes("/") || name.includes("\\")) return null;
  if (/[\u0000-\u001f\u007f]/.test(name)) return null;
  return url.pathname;
}

export function formatPreviewTime(value: unknown, lang: "ar" | "en"): string {
  if (value === null || value === undefined || value === "") return "";
  let date: Date;
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return "";
    const ms = value < 1e12 ? value * 1000 : value;
    date = new Date(ms);
  } else {
    const text = String(value).trim();
    if (!text) return "";
    if (/^\d+(\.\d+)?$/.test(text)) {
      const num = Number(text);
      if (!Number.isFinite(num)) return "";
      date = new Date(num < 1e12 ? num * 1000 : num);
    } else {
      date = new Date(text);
    }
  }
  if (Number.isNaN(date.getTime())) return typeof value === "string" ? value : "";
  try {
    return new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : "en", {
      dateStyle: "medium", timeStyle: "short",
    }).format(date);
  } catch {
    return date.toLocaleString();
  }
}
