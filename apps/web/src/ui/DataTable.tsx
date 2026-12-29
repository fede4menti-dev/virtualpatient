import { csvText } from "./csv";
import { useVirtualizer } from "@tanstack/react-virtual";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Download,
  Pin,
  PinOff,
} from "lucide-react";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
} from "react";

import { formatCount } from "./format";

export interface Column<T> {
  id: string;
  header: string;
  cell: (row: T) => ReactNode;
  /** Value to sort by; columns without it are not sortable. */
  sortValue?: (row: T) => string | number;
  /**
   * Sort key in parts, compared left to right, for a column where one number is not an order on
   * its own: a value column that mixes grams, mL/min and percent sorts by unit first, then by
   * number inside each unit (docs/FAULT_LIST.md F-049). Takes precedence over sortValue.
   */
  sortParts?: (row: T) => (string | number)[];
  /** Added to the "sorted by ..." sentence, e.g. "within each unit". */
  sortNote?: string;
  /** Text for the CSV export; defaults to the sort value. */
  csv?: (row: T) => string;
  width?: number;
  align?: "left" | "right";
}

type Sort = { id: string; dir: "asc" | "desc" } | null;

const MIN_COL = 64;
const RESIZE_STEP = 16;

/**
 * A dense table for long lists (brief §4): only the rows in view are drawn, the header stays put,
 * columns sort and resize (drag or arrow keys on the column edge), the first column can be
 * pinned, arrow keys move between rows and Enter opens one, and the rows download as CSV.
 */
export function DataTable<T>({
  caption,
  columns,
  rows,
  totalRows,
  rowKey,
  onOpen,
  selectedKey = null,
  height = 480,
  rowHeight = 36,
  csvFileName,
  initialSort = null,
}: {
  caption: string;
  columns: Column<T>[];
  rows: T[];
  /** How many rows exist in all, where `rows` holds only some of them. */
  totalRows?: number;
  rowKey: (row: T) => string;
  onOpen?: (row: T) => void;
  selectedKey?: string | null;
  height?: number;
  rowHeight?: number;
  csvFileName?: string;
  initialSort?: Sort;
}) {
  const [sort, setSort] = useState<Sort>(initialSort);
  const [widths, setWidths] = useState<Record<string, number>>(() =>
    Object.fromEntries(columns.map((c) => [c.id, c.width ?? 160])),
  );
  const [pinned, setPinned] = useState(true);
  const [active, setActive] = useState(0);
  const scroller = useRef<HTMLDivElement>(null);
  const rowRefs = useRef(new Map<number, HTMLTableRowElement>());
  const focusRow = useRef(false);

  const sorted = useMemo(() => {
    if (!sort) return rows;
    const col = columns.find((c) => c.id === sort.id);
    if (!col?.sortValue) return rows;
    const parts = col.sortParts ?? ((r: T) => [col.sortValue!(r)]);
    const out = [...rows].sort((a, b) => {
      const xs = parts(a);
      const ys = parts(b);
      for (let i = 0; i < Math.max(xs.length, ys.length); i++) {
        const x = xs[i];
        const y = ys[i];
        if (x === undefined || y === undefined) return x === undefined ? -1 : 1;
        // Numbers numerically, including the sign: localeCompare with numeric: true ignores a
        // leading minus, so -0.241, -0.302, -1.2 came out as an "ascending" sort.
        const d =
          typeof x === "number" && typeof y === "number"
            ? x - y
            : String(x).localeCompare(String(y), "en-GB", { numeric: true });
        if (d !== 0) return d;
      }
      return 0;
    });
    return sort.dir === "desc" ? out.reverse() : out;
  }, [rows, sort, columns]);

  const virtual = useVirtualizer({
    count: sorted.length,
    getScrollElement: () => scroller.current,
    estimateSize: () => rowHeight,
    overscan: 8,
  });
  const items = virtual.getVirtualItems();
  const padTop = items[0]?.start ?? 0;
  const padBottom =
    virtual.getTotalSize() - (items[items.length - 1]?.end ?? 0);

  useEffect(() => {
    if (!focusRow.current) return;
    rowRefs.current.get(active)?.focus({ preventScroll: true });
  }, [active, items]);

  const move = (to: number) => {
    const i = Math.max(0, Math.min(sorted.length - 1, to));
    focusRow.current = true;
    setActive(i);
    virtual.scrollToIndex(i, { align: "auto" });
  };
  const onKey = (e: KeyboardEvent<HTMLTableSectionElement>) => {
    const page = Math.max(1, Math.floor(height / rowHeight) - 1);
    const keys: Record<string, () => void> = {
      ArrowDown: () => move(active + 1),
      ArrowUp: () => move(active - 1),
      PageDown: () => move(active + page),
      PageUp: () => move(active - page),
      Home: () => move(0),
      End: () => move(sorted.length - 1),
      Enter: () => {
        const r = sorted[active];
        if (r && onOpen) onOpen(r);
      },
    };
    const k = keys[e.key];
    if (!k) return;
    e.preventDefault();
    k();
  };

  const cycleSort = (id: string) =>
    setSort((s) =>
      s?.id !== id
        ? { id, dir: "asc" }
        : s.dir === "asc"
          ? { id, dir: "desc" }
          : null,
    );

  const resize = (id: string, w: number) =>
    setWidths((ws) => ({ ...ws, [id]: Math.max(MIN_COL, Math.round(w)) }));
  const startDrag = (id: string) => (e: PointerEvent<HTMLSpanElement>) => {
    e.preventDefault();
    const x0 = e.clientX;
    const w0 = widths[id] ?? 160;
    const target = e.currentTarget;
    target.setPointerCapture(e.pointerId);
    const onMove = (ev: globalThis.PointerEvent) =>
      resize(id, w0 + ev.clientX - x0);
    const onUp = () => {
      target.removeEventListener("pointermove", onMove);
      target.removeEventListener("pointerup", onUp);
    };
    target.addEventListener("pointermove", onMove);
    target.addEventListener("pointerup", onUp);
  };

  const download = () => {
    const text = csvText(
      columns.map((c) => c.header),
      sorted.map((r) =>
        columns.map((c) => (c.csv ? c.csv(r) : String(c.sortValue?.(r) ?? ""))),
      ),
    );
    const url = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${csvFileName ?? caption.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const total = columns.reduce((w, c) => w + (widths[c.id] ?? 160), 0);
  const sticky = (i: number) =>
    pinned && i === 0 ? "sticky left-0 z-[1] border-r border-line" : "";

  return (
    <div className="space-y-2" data-testid="data-table">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <p className="text-ink-2" aria-live="polite">
          {/* When the caller holds only part of the list, the table says so rather than
              printing a bare count that contradicts the line above it
              (docs/FAULT_LIST.md F-147). */}
          {totalRows !== undefined && totalRows > sorted.length
            ? `${formatCount(sorted.length)} of ${formatCount(totalRows)} rows`
            : `${formatCount(sorted.length)} ${sorted.length === 1 ? "row" : "rows"}`}
          {sort &&
            `, sorted by ${columns.find((c) => c.id === sort.id)?.header ?? ""} (${sort.dir === "asc" ? "low to high" : "high to low"}${columns.find((c) => c.id === sort.id)?.sortNote ? `, ${columns.find((c) => c.id === sort.id)!.sortNote}` : ""})`}
        </p>
        <div className="flex gap-2">
          <button
            type="button"
            className="vp-btn vp-btn-sm"
            aria-pressed={pinned}
            onClick={() => setPinned((p) => !p)}
          >
            {pinned ? (
              <PinOff aria-hidden="true" size={14} strokeWidth={1.5} />
            ) : (
              <Pin aria-hidden="true" size={14} strokeWidth={1.5} />
            )}
            {pinned ? "Unpin first column" : "Pin first column"}
          </button>
          <button type="button" className="vp-btn vp-btn-sm" onClick={download}>
            <Download aria-hidden="true" size={14} strokeWidth={1.5} />
            Download CSV
          </button>
        </div>
      </div>
      <div
        ref={scroller}
        className="overflow-auto rounded-md border border-line bg-surface"
        style={{ height }}
        tabIndex={-1}
      >
        <table
          className="table-fixed border-separate border-spacing-0 text-sm"
          // table-fixed only takes effect with a width, and inside this scrolling box the table
          // was shrink-wrapping to its content: the colgroup widths below, and so every resize,
          // changed nothing on screen (F-047). minWidth 100% keeps narrow tables full width.
          style={{ width: total, minWidth: "100%" }}
          aria-rowcount={sorted.length + 1}
        >
          <caption className="sr-only">{caption}</caption>
          <colgroup>
            {columns.map((c) => (
              <col key={c.id} style={{ width: widths[c.id] }} />
            ))}
          </colgroup>
          <thead>
            <tr aria-rowindex={1}>
              {columns.map((c, i) => {
                const s = sort?.id === c.id ? sort.dir : null;
                const SortIcon =
                  s === "asc"
                    ? ArrowUp
                    : s === "desc"
                      ? ArrowDown
                      : ArrowUpDown;
                return (
                  <th
                    key={c.id}
                    scope="col"
                    aria-sort={
                      s === "asc"
                        ? "ascending"
                        : s === "desc"
                          ? "descending"
                          : c.sortValue
                            ? "none"
                            : undefined
                    }
                    className={`relative top-0 z-[2] border-b border-line bg-surface-2 px-3 font-semibold whitespace-nowrap ${c.sortValue ? "py-0" : "py-2"} ${c.align === "right" ? "text-right" : "text-left"} sticky ${sticky(i)} ${pinned && i === 0 ? "z-[3]" : ""}`}
                  >
                    {c.sortValue ? (
                      <button
                        type="button"
                        // min-h-6: a sort control is 24px high at least (F-204). The header
                        // cell's own padding does not count: the button is the target.
                        // The cell's own vertical padding moves onto the button, so the
                        // target is the full height of the header rather than the 20px of
                        // its text (F-204). The cell is exactly as tall as it was, and the
                        // button is left to its text width: `w-full` made the button's
                        // width depend on the cell's, and a fixed table hands out its spare
                        // width differently between Chromium builds, so the columns moved
                        // in CI while every local run, frozen install included, passed.
                        className={`inline-flex items-center py-2 gap-1 ${c.align === "right" ? "flex-row-reverse" : ""}`}
                        onClick={() => cycleSort(c.id)}
                      >
                        {c.header}
                        <SortIcon
                          aria-hidden="true"
                          size={14}
                          strokeWidth={1.5}
                          className={s ? "" : "text-ink-2"}
                        />
                      </button>
                    ) : (
                      c.header
                    )}
                    <span
                      role="separator"
                      aria-orientation="vertical"
                      aria-label={`Resize ${c.header}`}
                      aria-valuenow={widths[c.id]}
                      aria-valuemin={MIN_COL}
                      tabIndex={0}
                      onPointerDown={startDrag(c.id)}
                      onKeyDown={(e) => {
                        if (e.key === "ArrowRight")
                          resize(c.id, (widths[c.id] ?? 160) + RESIZE_STEP);
                        else if (e.key === "ArrowLeft")
                          resize(c.id, (widths[c.id] ?? 160) - RESIZE_STEP);
                        else return;
                        e.preventDefault();
                      }}
                      className="absolute top-0 right-0 bottom-0 w-2 cursor-col-resize hover:bg-line"
                    />
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody onKeyDown={onKey}>
            {padTop > 0 && (
              <tr aria-hidden="true">
                <td style={{ height: padTop }} colSpan={columns.length} />
              </tr>
            )}
            {items.map((v) => {
              const r = sorted[v.index]!;
              const key = rowKey(r);
              const selected = key === selectedKey;
              return (
                <tr
                  key={key}
                  ref={(el) => {
                    if (el) rowRefs.current.set(v.index, el);
                    else rowRefs.current.delete(v.index);
                  }}
                  aria-rowindex={v.index + 2}
                  aria-selected={selected || undefined}
                  tabIndex={v.index === active ? 0 : -1}
                  onFocus={() => setActive(v.index)}
                  onClick={() => {
                    setActive(v.index);
                    onOpen?.(r);
                  }}
                  className={`group ${onOpen ? "cursor-pointer" : ""}`}
                  style={{ height: rowHeight }}
                  data-testid="data-row"
                >
                  {columns.map((c, i) => (
                    <td
                      key={c.id}
                      className={`truncate border-b border-line px-3 ${c.align === "right" ? "text-right" : "text-left"} ${selected ? "bg-accent-soft" : "bg-surface group-hover:bg-surface-2"} ${sticky(i)}`}
                    >
                      {c.cell(r)}
                    </td>
                  ))}
                </tr>
              );
            })}
            {padBottom > 0 && (
              <tr aria-hidden="true">
                <td style={{ height: padBottom }} colSpan={columns.length} />
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
