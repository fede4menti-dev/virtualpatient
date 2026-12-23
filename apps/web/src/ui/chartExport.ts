/**
 * Chart downloads (brief §7.1): PNG, SVG and CSV. The on-screen SVG takes its colours from CSS
 * classes, so the exported copy has the computed paint written onto each element; it then
 * looks the same outside the app (a report, a slide) in whichever theme was on screen.
 */

const PAINT = [
  "fill",
  "fill-opacity",
  "stroke",
  "stroke-width",
  "stroke-dasharray",
  "stroke-opacity",
  "opacity",
  "font-family",
  "font-size",
  "font-weight",
  "font-variant-numeric",
] as const;

/** A standalone copy of ``svg`` with its computed paint inlined and a background behind it. */
export function standaloneSvg(svg: SVGSVGElement): string {
  const copy = svg.cloneNode(true) as SVGSVGElement;
  const src = [svg, ...svg.querySelectorAll("*")];
  const dst = [copy, ...copy.querySelectorAll("*")];
  src.forEach((el, i) => {
    const cs = getComputedStyle(el);
    const out = dst[i] as SVGElement;
    for (const p of PAINT) {
      const v = cs.getPropertyValue(p);
      if (v) out.style.setProperty(p, v);
    }
    out.removeAttribute("class");
  });
  copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  const bg = getComputedStyle(svg.closest(".viz-root") ?? document.body)
    .getPropertyValue("--viz-surface")
    .trim();
  const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
  rect.setAttribute("width", "100%");
  rect.setAttribute("height", "100%");
  rect.style.setProperty("fill", bg || "white");
  copy.insertBefore(rect, copy.firstChild);
  // Interactive-only parts (the transparent hit area) do not belong in a picture.
  copy.querySelectorAll("[data-export='skip']").forEach((n) => n.remove());
  return new XMLSerializer().serializeToString(copy);
}

export function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

export function fileStem(title: string): string {
  return (
    title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "") || "chart"
  );
}

export function downloadSvg(svg: SVGSVGElement, title: string) {
  saveBlob(
    new Blob([standaloneSvg(svg)], { type: "image/svg+xml" }),
    `${fileStem(title)}.svg`,
  );
}

/** PNG at twice the on-screen size, so it stays sharp in a printed report. */
export function downloadPng(svg: SVGSVGElement, title: string, scale = 2) {
  const w = svg.width.baseVal.value;
  const h = svg.height.baseVal.value;
  const img = new Image();
  img.onload = () => {
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(w * scale);
    canvas.height = Math.round(h * scale);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.scale(scale, scale);
    ctx.drawImage(img, 0, 0, w, h);
    canvas.toBlob(
      (b) => b && saveBlob(b, `${fileStem(title)}.png`),
      "image/png",
    );
  };
  img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(standaloneSvg(svg))}`;
}

/** CSV with a header row; values are written in full precision, not display rounding. */
export function toCsv(header: string[], rows: (string | number)[][]): string {
  const esc = (v: string | number) => {
    const s = String(v);
    return /[",\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
  };
  return [header, ...rows].map((r) => r.map(esc).join(",")).join("\n") + "\n";
}

export function downloadCsv(
  header: string[],
  rows: (string | number)[][],
  title: string,
) {
  saveBlob(
    new Blob([toCsv(header, rows)], { type: "text/csv" }),
    `${fileStem(title)}.csv`,
  );
}
