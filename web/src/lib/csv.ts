/** One CSV cell: quoted when it holds a comma, quote or line break (RFC 4180). */
function cell(v: string | number | null | undefined): string {
  if (v === null || v === undefined) return "";
  const raw = String(v);
  const s = typeof v === "string" && /^(?:\s*[=+@-]|[\t\r\n])/.test(raw) ? "'" + raw : raw;
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** Rows to CSV text, header first. */
export function toCsv(header: string[], rows: (string | number | null | undefined)[][]): string {
  return [header, ...rows].map((r) => r.map(cell).join(",")).join("\r\n") + "\r\n";
}

/** Save text as a file through a temporary link. No-op where the browser has no object URLs (tests). */
export function downloadText(filename: string, text: string, type = "text/csv;charset=utf-8") {
  if (typeof URL.createObjectURL !== "function") return;
  const url = URL.createObjectURL(new Blob(["﻿", text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}
