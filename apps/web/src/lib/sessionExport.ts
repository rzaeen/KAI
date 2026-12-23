import { api } from "../api";
import type { SessionExportFormat } from "../types";

export function sessionExportFilename(sessionId: string, format: SessionExportFormat): string {
  const safe = String(sessionId || "").replace(/[^A-Za-z0-9._-]/g, "_") || "session";
  return `kai-${safe}.${format === "json" ? "json" : "md"}`;
}

/** ينزّل ملف المحادثة فعلياً عبر Blob ورابط مؤقت ثم ينظّف الـURL. */
export async function downloadSessionExport(
  sessionId: string,
  format: SessionExportFormat,
): Promise<{ filename: string }> {
  const file = await api.exportSession(sessionId, format);
  const contentType = file.contentType || (format === "json" ? "application/json" : "text/markdown");
  const blob = new Blob([file.text], { type: contentType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  const filename = file.filename || sessionExportFilename(sessionId, format);
  link.href = url;
  link.download = filename;
  link.rel = "noopener";
  link.style.display = "none";
  document.body.appendChild(link);
  try {
    link.click();
  } finally {
    link.remove();
    if (typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(url);
  }
  return { filename };
}
