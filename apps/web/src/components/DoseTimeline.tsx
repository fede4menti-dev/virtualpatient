import { Maximize2, ZoomIn, ZoomOut } from "lucide-react";
import { useState, type KeyboardEvent, type PointerEvent } from "react";

import { formatNumber } from "../ui/format";
import { useChartWidth } from "../hooks/useChartWidth";

/**
 * Dose timeline (SPEC §11.3 item 4): every dose of every medicine on one clock, one row per
 * medicine. A bolus is a tick with a dot, a dose by mouth a dot, an infusion a bar as long as
 * it runs. The victim drug's marks use the chart series colour and the other medicines a
 * neutral ink; each row is named in text, so colour never carries identity alone. Each row is
 * an image whose name lists its dose times, and the fold below lists them as a table.
 */

export interface TimelineLine {
  /**
   * This row's own identity, unique in the list.
   *
   * Rows were keyed by role and name, so two lines for the same medicine collided and React
   * dropped one of them (docs/FAULT_LIST.md F-105).
   */
  key: string | number;
  name: string;
  role: "victim" | "other";
  dose: string;
  route: string;
  /** Facts the row is still waiting for, each written out on its own line. */
  waiting?: readonly string[];
  times: number[];
  infusion_hours: number | null;
}

const LANE_H = 32;
const AXIS_H = 34;
const DOT_R = 4.5;
const MIN_BAR = 3;
const MIN_WIDTH = 160;
/** Dragging or arrow keys move a dose on this grid (hours). */
const SNAP = 0.25;
const KEY_STEP = 0.5;
const ZOOM = 2;

/** Round tick step (1, 2 or 5 × a power of ten) giving about five ticks over ``span``. */
function tickStep(span: number): number {
  const rough = span / 5;
  const p = 10 ** Math.floor(Math.log10(rough));
  for (const m of [1, 2, 5, 10]) if (m * p >= rough) return m * p;
  return 10 * p;
}

function hours(t: number): string {
  return `${+t.toPrecision(4)} h`;
}

/** "at 0, 12 and 24 h", short for long lists. */
function when(times: number[]): string {
  const t = times.map((x) => `${+x.toPrecision(4)}`);
  if (t.length === 1) return `at ${t[0]} h`;
  if (t.length <= 6) return `at ${t.slice(0, -1).join(", ")} and ${t.at(-1)} h`;
  return `${t.length} doses from ${t[0]} to ${t.at(-1)} h`;
}

export function DoseTimeline({
  title,
  lines,
  end,
  testId = "dose-timeline",
  onEditDose,
  onMoveDose,
}: {
  title: string;
  lines: TimelineLine[];
  /** Right edge of the clock in hours; defaults to just past the last dose. */
  end?: number;
  testId?: string;
  /** Click (or Enter on) a dose to edit it. Makes each dose a focusable control. */
  onEditDose?: (line: number, dose: number) => void;
  /** Drag a dose, or use the arrow keys on it, to move it in time (snaps to 15 min). */
  onMoveDose?: (line: number, dose: number, t: number) => void;
}) {
  const [ref, width] = useChartWidth<HTMLDivElement>(520, MIN_WIDTH);
  // reduce, not Math.max(0, ...array): a thousand doses spread as a thousand arguments
  // overflowed the call stack and took the whole app down with it.
  const last = lines.reduce(
    (acc, l) =>
      l.times.reduce((a, t) => Math.max(a, t + (l.infusion_hours ?? 0)), acc),
    0,
  );
  const full = Math.max(end ?? last * 1.05, last, 1);
  // Nothing to draw a clock against: every dose sits at hour zero, so there is no span. An
  // axis of 0 to 1 h with twelve-minute ticks stood for nothing, and the zoom buttons were
  // live on it (F-091).
  const noClock = last <= 0;
  // But a single dose at hour zero IS a schedule, and needs no interval: telling its author
  // to "enter how many doses and how far apart" asked them to finish something they had
  // finished (docs/FAULT_LIST.md F-239). The axis is still right to stay away; only the
  // sentence was wrong.
  const oneInstant =
    noClock &&
    lines.length > 0 &&
    lines.every((l) => l.times.length > 0 && (l.waiting?.length ?? 0) === 0);
  const [view, setView] = useState<{ from: number; to: number } | null>(null);
  const from = view?.from ?? 0;
  const to = view?.to ?? full;
  const span = to - from;
  const pad = DOT_R + 2;
  const x = (t: number) => pad + ((t - from) / span) * (width - 2 * pad);
  const tAt = (px: number) => from + ((px - pad) / (width - 2 * pad)) * span;
  const step = tickStep(span);
  const first = Math.ceil(from / step - 1e-9) * step;
  const ticks = Array.from(
    { length: Math.floor((to - first) / step + 1e-9) + 1 },
    (_, i) => +(first + i * step).toPrecision(12),
  );
  const visible = (t: number, len = 0) => t + len >= from && t <= to;
  const editable = Boolean(onEditDose || onMoveDose);
  const zoom = (factor: number) => {
    const mid = (from + to) / 2;
    const half = Math.min(full, span * factor) / 2;
    const lo = Math.max(0, Math.min(mid - half, full - 2 * half));
    const next = { from: lo, to: lo + 2 * half };
    setView(next.from <= 0 && next.to >= full ? null : next);
  };
  // Panning, so an empty window is never a dead end: there was no drag, no scrollbar and no
  // arrow keys, so the only way out was to zoom all the way back out
  // (docs/FAULT_LIST.md F-154).
  const pan = (by: number) => {
    const width = to - from;
    const lo = Math.max(0, Math.min(from + by * width, full - width));
    setView(
      lo <= 0 && lo + width >= full ? null : { from: lo, to: lo + width },
    );
  };
  const everyTime = lines.flatMap((l) => l.times);
  const nearest = () => {
    const mid = (from + to) / 2;
    const target = everyTime.reduce(
      (best, t) => (Math.abs(t - mid) < Math.abs(best - mid) ? t : best),
      everyTime[0] ?? 0,
    );
    const width = to - from;
    const lo = Math.max(0, Math.min(target - width / 2, full - width));
    setView(
      lo <= 0 && lo + width >= full ? null : { from: lo, to: lo + width },
    );
  };
  const snap = (t: number) => Math.max(0, Math.round(t / SNAP) * SNAP);
  const drag = (li: number, di: number) => (e: PointerEvent<SVGElement>) => {
    if (!onMoveDose) return;
    const svg = e.currentTarget.ownerSVGElement!;
    const box = svg.getBoundingClientRect();
    const target = e.currentTarget;
    target.setPointerCapture(e.pointerId);
    let moved = false;
    const onMove = (ev: globalThis.PointerEvent) => {
      moved = true;
      onMoveDose(
        li,
        di,
        snap(tAt(((ev.clientX - box.left) / box.width) * width)),
      );
    };
    const onUp = () => {
      target.removeEventListener("pointermove", onMove);
      target.removeEventListener("pointerup", onUp);
      if (!moved) onEditDose?.(li, di);
    };
    target.addEventListener("pointermove", onMove);
    target.addEventListener("pointerup", onUp);
  };
  const keys =
    (li: number, di: number, t: number) => (e: KeyboardEvent<SVGElement>) => {
      if ((e.key === "Enter" || e.key === " ") && onEditDose)
        onEditDose(li, di);
      else if (e.key === "ArrowRight" && onMoveDose)
        onMoveDose(li, di, snap(t + KEY_STEP));
      else if (e.key === "ArrowLeft" && onMoveDose)
        onMoveDose(li, di, snap(t - KEY_STEP));
      else return;
      e.preventDefault();
    };

  return (
    <figure className="vp-panel space-y-2 p-4" data-testid={testId}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <figcaption className="font-semibold">{title}</figcaption>
        <div
          className="flex items-center gap-1 text-sm"
          role="group"
          aria-label="Zoom the timeline"
          hidden={noClock}
        >
          {view && (
            <span
              className="mr-2 text-ink-2 tabular-nums"
              data-testid="timeline-window"
            >
              {+from.toPrecision(4)} to {+to.toPrecision(4)} h
            </span>
          )}
          <button
            type="button"
            className="vp-btn vp-btn-ghost vp-btn-sm"
            onClick={() => zoom(1 / ZOOM)}
            disabled={span <= 1}
          >
            <ZoomIn aria-hidden="true" size={14} strokeWidth={1.5} />
            Zoom in
          </button>
          <button
            type="button"
            className="vp-btn vp-btn-ghost vp-btn-sm"
            onClick={() => zoom(ZOOM)}
            disabled={!view}
          >
            <ZoomOut aria-hidden="true" size={14} strokeWidth={1.5} />
            Zoom out
          </button>
          {/* One press back to the whole course. Zooming in centred on the middle of the
              window, so a window could hold no dose at all and only repeated zooming out got
              back (docs/FAULT_LIST.md F-106). */}
          <button
            type="button"
            className="vp-btn vp-btn-ghost vp-btn-sm"
            onClick={() => setView(null)}
            disabled={!view}
            data-testid="timeline-fit"
          >
            <Maximize2 aria-hidden="true" size={14} strokeWidth={1.5} />
            Whole course
          </button>
          <button
            type="button"
            className="vp-btn vp-btn-ghost vp-btn-sm"
            onClick={() => pan(-0.5)}
            disabled={!view || from <= 0}
            data-testid="timeline-earlier"
          >
            Earlier
          </button>
          <button
            type="button"
            className="vp-btn vp-btn-ghost vp-btn-sm"
            onClick={() => pan(0.5)}
            disabled={!view || to >= full}
            data-testid="timeline-later"
          >
            Later
          </button>
        </div>
      </div>
      {view && !lines.some((l) => l.times.some((t) => visible(t))) && (
        <p
          role="status"
          className="vp-notice vp-tone-caution text-sm"
          data-testid="timeline-empty-window"
        >
          No dose falls between {formatNumber(from)} and {formatNumber(to)} h.
          The course itself is unchanged.{" "}
          {everyTime.length > 0 && (
            <button
              type="button"
              className="vp-btn vp-btn-ghost vp-btn-sm"
              onClick={nearest}
              data-testid="timeline-nearest"
            >
              Go to the nearest dose
            </button>
          )}
        </p>
      )}
      <div className="viz-root space-y-1">
        {lines.map((l, lineIndex) => {
          const victim = l.role === "victim";
          const mark = victim ? "var(--viz-series)" : "var(--viz-text-2)";
          return (
            <div
              key={l.key}
              className="grid items-center gap-x-3 md:grid-cols-[12rem_minmax(0,1fr)]"
              data-testid="timeline-row"
            >
              <p className="min-w-0 break-words leading-tight">
                {/* Two lines at most in the lane label, with the whole name in the title:
                    a long one used to push the plot into a sliver
                    (docs/FAULT_LIST.md F-169). */}
                <span
                  className="line-clamp-2 font-semibold"
                  title={l.name.length > 40 ? l.name : undefined}
                >
                  {l.name}
                </span>
                <span className="block text-sm text-ink-2">
                  {victim ? "Victim drug, " : ""}
                  {l.dose} {l.route}
                </span>
                {/* One line each: wrapped together they fused into "dose not entered route
                    not chosen", read as one garbled phrase (F-091). */}
                {l.waiting?.map((w) => (
                  <span key={w} className="block text-sm text-warning">
                    {w}
                  </span>
                ))}
              </p>
              <svg
                width={width}
                height={LANE_H}
                viewBox={`0 0 ${width} ${LANE_H}`}
                role={editable ? "group" : "img"}
                aria-label={`${l.name}: ${l.dose} ${l.route}, ${when(l.times)}${
                  l.infusion_hours
                    ? `, each over ${hours(l.infusion_hours)}`
                    : ""
                }`}
                className={`block max-w-full ${view ? "overflow-hidden" : "overflow-visible"}`}
              >
                <line
                  x1={pad}
                  x2={width - pad}
                  y1={LANE_H / 2}
                  y2={LANE_H / 2}
                  className="viz-grid"
                />
                {l.times.map((t, i) => {
                  if (!visible(t, l.infusion_hours ?? 0)) return null;
                  const label = `${l.name} ${l.dose} ${l.route} at ${hours(t)}`;
                  const control = editable
                    ? {
                        role: "button",
                        tabIndex: 0,
                        "aria-label": `${label}${l.infusion_hours ? `, over ${hours(l.infusion_hours)}` : ""}.${onEditDose ? " Enter to edit." : ""}${onMoveDose ? " Left and right arrows move the whole course." : ""}`,
                        onPointerDown: drag(lineIndex, i),
                        onKeyDown: keys(lineIndex, i, t),
                        className: "vp-dose-control",
                        "data-testid": "dose-control",
                      }
                    : {};
                  if (l.infusion_hours) {
                    const w = Math.max(MIN_BAR, x(t + l.infusion_hours) - x(t));
                    return (
                      <rect
                        key={i}
                        x={x(t)}
                        y={LANE_H / 2 - 5}
                        width={w}
                        height={10}
                        rx={2}
                        fill={mark}
                        {...control}
                      >
                        {!editable && (
                          <title>{`${label}, over ${hours(l.infusion_hours)}`}</title>
                        )}
                      </rect>
                    );
                  }
                  return (
                    <g key={i} {...control}>
                      {!editable && <title>{label}</title>}
                      {l.route.startsWith("IV") && (
                        <line
                          x1={x(t)}
                          x2={x(t)}
                          y1={6}
                          y2={LANE_H - 6}
                          stroke={mark}
                          strokeWidth={2}
                        />
                      )}
                      <circle
                        cx={x(t)}
                        cy={LANE_H / 2}
                        r={DOT_R}
                        fill={mark}
                        stroke="var(--viz-surface)"
                        strokeWidth={2}
                      />
                    </g>
                  );
                })}
              </svg>
            </div>
          );
        })}
        <div className="grid gap-x-3 md:grid-cols-[12rem_minmax(0,1fr)]">
          <span aria-hidden="true" />
          <div ref={ref} className="min-w-0">
            {noClock && (
              <p className="text-sm text-ink-2" data-testid="timeline-no-clock">
                {oneInstant
                  ? "Every dose here is at hour 0, so there is no span to draw a clock against. A single dose needs no interval: this is a complete schedule."
                  : "No schedule yet, so there is no clock to draw. Enter how many doses and how far apart, and the timeline appears here."}
              </p>
            )}
            <svg
              width={width}
              height={AXIS_H}
              viewBox={`0 0 ${width} ${AXIS_H}`}
              aria-hidden="true"
              className={`block max-w-full ${noClock ? "hidden" : ""}`}
            >
              <line
                x1={pad}
                x2={width - pad}
                y1={1}
                y2={1}
                className="viz-axis"
              />
              {ticks.map((t, i) => (
                <g key={t}>
                  <line
                    x1={x(t)}
                    x2={x(t)}
                    y1={1}
                    y2={6}
                    className="viz-axis"
                  />
                  <text
                    x={x(t)}
                    y={21}
                    textAnchor={
                      i === 0 ? "start" : x(t) > width - 24 ? "end" : "middle"
                    }
                    className="viz-tick"
                  >
                    {t.toLocaleString("en-GB")}
                  </text>
                </g>
              ))}
            </svg>
            {!noClock && (
              <p className="text-sm text-ink-2">
                Hours on the regimen clock (0 h is the first dose of any
                medicine)
              </p>
            )}
          </div>
        </div>
      </div>
      <details className="vp-fold">
        <summary className="text-sm font-semibold">
          Show the doses as a table
        </summary>
        <table className="mt-2 w-full text-sm" data-testid="timeline-table">
          <thead>
            <tr className="text-left">
              <th scope="col" className="py-1 pr-3">
                Medicine
              </th>
              <th scope="col" className="py-1 pr-3">
                Each dose
              </th>
              <th scope="col" className="py-1">
                Given at (h)
              </th>
            </tr>
          </thead>
          <tbody>
            {lines.map((l) => (
              <tr key={l.key} className="border-t border-line align-top">
                <th scope="row" className="py-1 pr-3 text-left font-semibold">
                  {l.name}
                </th>
                <td className="py-1 pr-3">
                  {l.dose} {l.route}
                  {l.infusion_hours ? ` over ${hours(l.infusion_hours)}` : ""}
                </td>
                <td className="py-1 tabular-nums">
                  {l.times.map((t) => +t.toPrecision(4)).join(", ")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
