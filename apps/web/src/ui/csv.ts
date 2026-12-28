/**
 * One CSV writer for the whole app, with the two things a spreadsheet needs.
 *
 * A cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage return is read by Excel,
 * Numbers and LibreOffice as a formula, not as text. A patient reference typed as
 * `=cmd|' /C calc'!A0` therefore ran as a command when the exported file was opened
 * (docs/FAULT_LIST.md F-075). Every such cell is written with a leading apostrophe, which
 * those programs strip on display, so the reader still sees the value they typed.
 *
 * The byte-order mark is there for the same reason: without it Excel reads the file as the
 * machine's local code page and "ünïcode café" comes out mangled.
 */

/** Characters a spreadsheet treats as the start of a formula. */
const FORMULA_START = /^[=+\-@\t\r]/;

export function csvCell(value: string | number): string {
  const s = String(value);
  const safe = FORMULA_START.test(s) ? `'${s}` : s;
  return /[",\n\r]/.test(safe) ? `"${safe.replaceAll('"', '""')}"` : safe;
}

/** The UTF-8 byte-order mark, so Excel reads the file as UTF-8. */
export const CSV_BOM = "\uFEFF";

export function csvText(
  header: readonly (string | number)[],
  rows: readonly (readonly (string | number)[])[],
): string {
  const lines = [header, ...rows].map((r) => r.map(csvCell).join(","));
  return CSV_BOM + lines.join("\r\n") + "\r\n";
}
