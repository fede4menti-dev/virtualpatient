import { useEffect, useRef, useState } from "react";
import type { Candidate, PageImage } from "../sim/ingestApi";

/**
 * The imported PDF's pages with a box around every value that was read (brief §8 item 3).
 * Clicking a box selects its row in the review table; selecting a row scrolls its box into
 * view inside this panel only (the window never jumps, so the keyboard review flow keeps its
 * place). Each box is a labelled button, and the same values are listed in the table, so the
 * page image is never the only way to reach them.
 */
const ZOOMS = [1, 1.5, 2] as const;

export function PdfPages({
  document,
  pages,
  candidates,
  label,
  selected,
  onSelect,
}: {
  document: string;
  pages: PageImage[];
  candidates: Candidate[];
  label: (c: Candidate) => string;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const boxes = useRef(new Map<string, HTMLButtonElement>());
  const panel = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState<(typeof ZOOMS)[number]>(1);

  useEffect(() => {
    const box = selected ? boxes.current.get(selected) : undefined;
    const p = panel.current;
    if (!box || !p) return;
    const b = box.getBoundingClientRect();
    const r = p.getBoundingClientRect();
    const pad = 48;
    if (b.top < r.top + pad || b.bottom > r.bottom - pad)
      p.scrollTop += b.top - r.top - r.height / 3;
    if (b.left < r.left || b.right > r.right)
      p.scrollLeft += b.left - r.left - pad;
  }, [selected, zoom]);

  return (
    <section
      className="vp-pdf-viewer space-y-2"
      aria-label={`Pages of ${document}`}
    >
      <div
        role="radiogroup"
        aria-label="Page zoom"
        className="flex flex-wrap items-center gap-2 text-sm"
      >
        <span className="text-ink-2">Zoom</span>
        {ZOOMS.map((z) => (
          <label key={z} className="flex min-h-target items-center gap-1">
            <input
              type="radio"
              name="pdf-zoom"
              className="h-4 w-4"
              checked={zoom === z}
              onChange={() => setZoom(z)}
            />
            {z === 1 ? "Fit width" : `${z * 100}%`}
          </label>
        ))}
      </div>
      <div
        ref={panel}
        className="vp-pdf-pages space-y-3"
        data-testid="pdf-pages"
        tabIndex={0}
        aria-label={`Page images of ${document} (scrolls)`}
        role="region"
      >
        {pages.map((p) => (
          <figure
            key={p.number}
            className="space-y-1"
            style={{ width: `${zoom * 100}%` }}
          >
            <div className="vp-pdf-page vp-light">
              <img
                src={p.image}
                alt={`Page ${p.number} of ${document}`}
                className="block w-full"
              />
              {candidates
                .filter((c) => c.box?.page === p.number)
                .map((c) => {
                  const b = c.box!;
                  const on = c.id === selected;
                  return (
                    <button
                      key={c.id}
                      type="button"
                      ref={(el) => {
                        if (el) boxes.current.set(c.id, el);
                        else boxes.current.delete(c.id);
                      }}
                      className="vp-pdf-box"
                      data-selected={on}
                      data-testid={`box-${c.id}`}
                      aria-pressed={on}
                      aria-label={`Show row: ${label(c)} ${c.value} ${c.unit ?? ""}, read on page ${p.number}`}
                      title={`${label(c)}: ${c.value} ${c.unit ?? ""}`}
                      style={{
                        left: `${(100 * b.x0) / p.width}%`,
                        top: `${(100 * b.top) / p.height}%`,
                        width: `${(100 * (b.x1 - b.x0)) / p.width}%`,
                        height: `${(100 * (b.bottom - b.top)) / p.height}%`,
                      }}
                      onClick={() => onSelect(c.id)}
                    >
                      <span className="vp-pdf-tag">{label(c)}</span>
                    </button>
                  );
                })}
            </div>
            <figcaption className="text-xs text-ink-2">
              Page {p.number} of {pages.length}
            </figcaption>
          </figure>
        ))}
      </div>
    </section>
  );
}
