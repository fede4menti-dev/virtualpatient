import { useId, useMemo, useState, type KeyboardEvent, type PointerEvent } from "react";

import { useChartWidth } from "../hooks/useChartWidth";

/**
 * Concentration-time chart with a 5th-95th percentile band, the median line and the target
 * window (SPEC §11.3 item 5). One series, so no legend: the median and band are named
 * directly on the chart. Hover or arrow keys move a crosshair that reads out all three
 * percentiles; the same numbers are available as a table below the chart.
 */
export interface BandChartProps {
  title: string;
  times: number[];
  timeUnit: string;
  p05: number[];
  p50: number[];
  p95: number[];
  unit: string;
  /** Optional target window; omit both to draw no window. */
  targetLower?: number | null;
  targetUpper?: number | null;
  /** Start on a log10 concentration axis (the reader can switch). */
  initialLog?: boolean;
  /** Measured values (for example a patient's drug levels), drawn as points on the curve. */
  points?: { t: number; c: number }[];
  /** Force the top of the concentration axis, so two charts can share one scale. */
  yTopAtLeast?: number;
  /**
   * A curve with no spread on record (pass the same array as p05, p50 and p95): no band is
   * drawn, the line is named ``name`` and ``note`` says why there is no band.
   */
  single?: { name: string; note: string };
  /** Y-axis quantity name (default "Concentration"). */
  quantity?: string;
}

/** Below this container width the chart uses its compact layout (phones). */
const NARROW = 560;
const MIN_WIDTH = 300;

type Frame = { W: number; H: number; M: { top: number; right: number; bottom: number; left: number }; PW: number; PH: number };

/** Plot frame for a container width: the SVG is drawn at real pixel size. */
function frame(width: number): Frame {
  const narrow = width < NARROW;
  const M = narrow ? { top: 16, right: 88, bottom: 44, left: 56 } : { top: 16, right: 132, bottom: 44, left: 64 };
  const H = narrow ? 300 : 360;
  return { W: width, H, M, PW: width - M.left - M.right, PH: H - M.top - M.bottom };
}
const TABLE_ROWS = 25;
/** Log axis spans at most this many decades below its top; lower values fall off the plot. */
const MAX_DECADES = 5;
/** U4 rubber band: how far (viewBox units) the crosshair can be pulled past a plot edge. */
const PULL = 14;

export function BandChart(props: BandChartProps) {
  const { times, p05, p50, p95 } = props;
  const points = props.points ?? [];
  const target =
    props.targetLower != null && props.targetUpper != null
      ? { lower: props.targetLower, upper: props.targetUpper }
      : null;
  const targetUpper = target?.upper ?? 0;
  const titleId = useId();
  const clipId = useId();
  const [hover, setHover] = useState<number | null>(null);
  const [pull, setPull] = useState(0);
  const [log, setLog] = useState(props.initialLog ?? false);
  const [box, width] = useChartWidth<HTMLDivElement>(720, MIN_WIDTH);
  const F = useMemo(() => frame(width), [width]);
  const { W, H, M, PW, PH } = F;
  const narrow = width < NARROW;

  const geom = useMemo(() => {
    const tMax = times[times.length - 1] ?? 1;
    const x = (t: number) => M.left + (t / tMax) * PW;
    const top = Math.max(...p95, targetUpper, ...points.map((p) => p.c), props.yTopAtLeast ?? 0);
    const positive = [...p05, ...p50, ...points.map((p) => p.c)].filter((c) => c > 0);
    const logTop = 10 ** Math.ceil(Math.log10(top > 0 ? top : 1));
    const logBottom = Math.max(
      10 ** Math.floor(Math.log10(positive.length ? Math.min(...positive) : logTop / 10)),
      logTop / 10 ** MAX_DECADES,
    );
    const yTop = log ? logTop : niceMax(top);
    const span = Math.log10(logTop) - Math.log10(logBottom);
    // On the log axis, zero and values below the bottom map below the plot and are clipped off.
    const y = log
      ? (c: number) => (c > 0 ? M.top + PH - ((Math.log10(c) - Math.log10(logBottom)) / span) * PH : M.top + 2 * PH)
      : (c: number) => M.top + PH - (c / yTop) * PH;
    const line = p50.map((c, i) => `${i ? "L" : "M"}${x(times[i]!).toFixed(1)},${y(c).toFixed(1)}`).join("");
    const upper = p95.map((c, i) => `${i ? "L" : "M"}${x(times[i]!).toFixed(1)},${y(c).toFixed(1)}`).join("");
    const lower = p05
      .map((c, i) => [x(times[i]!), y(c)] as const)
      .reverse()
      .map(([a, b]) => `L${a.toFixed(1)},${b.toFixed(1)}`)
      .join("");
    return {
      x,
      y,
      tMax,
      yTicks: log ? decades(logBottom, logTop) : ticks(yTop),
      logBottom,
      xTicks: ticks(niceMax(tMax)).filter((t) => t <= tMax),
      line,
      band: `${upper}${lower}Z`,
    };
  }, [times, p05, p50, p95, targetUpper, log, points, props.yTopAtLeast, M, PW, PH]);

  const last = times.length - 1;
  const nearest = (px: number) => {
    const t = ((px - M.left) / PW) * geom.tMax;
    let best = 0;
    for (let i = 1; i < times.length; i++) if (Math.abs(times[i]! - t) < Math.abs(times[best]! - t)) best = i;
    return best;
  };
  const onMove = (e: PointerEvent<SVGRectElement>) => {
    const svg = e.currentTarget.ownerSVGElement!;
    const box = svg.getBoundingClientRect();
    const sx = ((e.clientX - box.left) / box.width) * W;
    const right = M.left + PW;
    // Past an edge the crosshair stretches with a damped pull, then springs back (U4).
    const past = sx > right ? sx - right : sx < M.left ? sx - M.left : 0;
    setPull(Math.sign(past) * PULL * (1 - Math.exp(-Math.abs(past) / PULL)));
    setHover(nearest(Math.min(right, Math.max(M.left, sx))));
  };
  const onKey = (e: KeyboardEvent<SVGSVGElement>) => {
    const step = e.shiftKey ? 10 : 1;
    setPull(0);
    if (e.key === "ArrowRight") setHover((h) => Math.min(last, (h ?? -1) + step));
    else if (e.key === "ArrowLeft") setHover((h) => Math.max(0, (h ?? 1) - step));
    else if (e.key === "Escape") setHover(null);
    else return;
    e.preventDefault();
  };

  const fmt = (v: number) => formatSig(v);
  const h = hover;
  const inPlot = (y: number) => y >= M.top && y <= M.top + PH;
  let lastVisible = last;
  while (lastVisible > 0 && !inPlot(geom.y(p50[lastVisible]!))) lastVisible--;
  const medianInline = lastVisible < last && inPlot(geom.y(p50[lastVisible]!));
  const tipLeft = h === null ? 0 : (geom.x(times[h]!) / W) * 100;

  return (
    <figure className="viz-root space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <figcaption id={titleId} className="font-semibold">
          {props.title}
        </figcaption>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={log} onChange={(e) => setLog(e.target.checked)} data-testid="log-toggle" />
          Log scale
        </label>
      </div>
      <div className="relative" ref={box}>
        <svg
          viewBox={`0 0 ${W} ${H}`}
          width={W}
          height={H}
          className="block max-w-full"
          role="img"
          aria-labelledby={titleId}
          aria-describedby={`${titleId}-desc`}
          tabIndex={0}
          onKeyDown={onKey}
          onBlur={() => setHover(null)}
          data-testid="band-chart"
        >
          <desc id={`${titleId}-desc`}>
            {props.single
              ? `${props.single.name} over time. ${props.single.note}`
              : "Median and 5th to 95th percentile of simulated concentration over time, with the target window shaded."}{" "}
            Use the left and right arrow keys to read values.
          </desc>
          {geom.yTicks.map((v) => (
            <g key={`y${v}`}>
              <line x1={M.left} x2={M.left + PW} y1={geom.y(v)} y2={geom.y(v)} className="viz-grid" />
              <text x={M.left - 8} y={geom.y(v)} dy="0.32em" textAnchor="end" className="viz-tick">
                {tickLabel(v)}
              </text>
            </g>
          ))}
          {geom.xTicks.map((t) => (
            <text key={`x${t}`} x={geom.x(t)} y={M.top + PH + 18} textAnchor="middle" className="viz-tick">
              {tickLabel(t)}
            </text>
          ))}
          <text x={M.left + PW / 2} y={H - 6} textAnchor="middle" className="viz-axis-label">
            Time ({props.timeUnit})
          </text>
          <text
            transform={`translate(14 ${M.top + PH / 2}) rotate(-90)`}
            textAnchor="middle"
            className="viz-axis-label"
          >
            {props.quantity ?? "Concentration"} ({props.unit})
          </text>

          {target && (
            <>
              <rect
                x={M.left}
                width={PW}
                y={geom.y(target.upper)}
                height={Math.min(geom.y(target.lower), M.top + PH) - geom.y(target.upper)}
                className="viz-window"
                data-testid="target-window"
              />
              <line x1={M.left} x2={M.left + PW} y1={geom.y(target.upper)} y2={geom.y(target.upper)} className="viz-window-edge" />
              {geom.y(target.lower) <= M.top + PH && (
                <line x1={M.left} x2={M.left + PW} y1={geom.y(target.lower)} y2={geom.y(target.lower)} className="viz-window-edge" />
              )}
            </>
          )}

          <clipPath id={clipId}>
            <rect x={M.left} y={M.top} width={PW} height={PH} />
          </clipPath>
          <g className="vp-sweep">
          <g clipPath={`url(#${clipId})`}>
            {!props.single && <path d={geom.band} className="viz-band" data-testid="band-area" />}
            <path d={geom.line} className="viz-line" data-testid="median-line" />
            {points.map((p) => (
              <circle
                key={`pt${p.t}`}
                cx={geom.x(p.t)}
                cy={geom.y(p.c)}
                r={5}
                className="viz-point"
                data-testid="measured-point"
              >
                <title>
                  Measured {fmt(p.c)} {props.unit} at {fmt(p.t)} {props.timeUnit}
                </title>
              </circle>
            ))}
          </g>
          </g>
          <line x1={M.left} x2={M.left} y1={M.top} y2={M.top + PH} className="viz-axis" />
          <line x1={M.left} x2={M.left + PW} y1={M.top + PH} y2={M.top + PH} className="viz-axis" />

          {spreadLabels(F, [
            ...(target
              ? [
                  { key: "upper", y: geom.y(target.upper), text: `${narrow ? "Upper" : "Target upper"} ${fmt(target.upper)}`, strong: false },
                  { key: "lower", y: geom.y(target.lower), text: `${narrow ? "Lower" : "Target lower"} ${fmt(target.lower)}`, strong: false },
                ]
              : []),
            ...(medianInline
              ? []
              : [{ key: "median", y: geom.y(p50[last]!), text: props.single?.name ?? "Median", strong: true }]),
            ...(points.length
              ? [{ key: "measured", y: geom.y(points[points.length - 1]!.c), text: "● Measured", strong: false }]
              : []),
          ]).map((l) => (
            <text
              key={l.key}
              x={M.left + PW + 8}
              y={l.y}
              dy="0.32em"
              className={l.strong ? "viz-label viz-label-strong" : "viz-label"}
            >
              {l.text}
            </text>
          ))}

          {medianInline && (
            <text
              x={geom.x(times[lastVisible]!) - 6}
              y={geom.y(p50[lastVisible]!) - 10}
              textAnchor="end"
              className="viz-label viz-label-strong"
            >
              {props.single?.name ?? "Median"}
            </text>
          )}

          {h !== null && (
            <g pointerEvents="none" className="viz-pull" style={{ transform: `translateX(${pull.toFixed(2)}px)` }}>
              <line x1={geom.x(times[h]!)} x2={geom.x(times[h]!)} y1={M.top} y2={M.top + PH} className="viz-crosshair" />
              <circle cx={geom.x(times[h]!)} cy={geom.y(p50[h]!)} r={4} className="viz-dot" />
            </g>
          )}
          <rect
            x={0}
            y={M.top}
            width={W}
            height={PH}
            fill="transparent"
            onPointerMove={onMove}
            onPointerLeave={() => {
              setHover(null);
              setPull(0);
            }}
          />
        </svg>
        {h !== null && (
          <div
            role="status"
            data-testid="chart-tooltip"
            className="pointer-events-none absolute rounded-md border border-[var(--vp-line)] bg-[var(--vp-surface)] shadow-[var(--vp-shadow)] top-2 px-2.5 py-1.5 text-sm"
            style={{ left: `${tipLeft}%`, transform: tipLeft > 60 ? "translateX(-105%)" : "translateX(5%)" }}
          >
            <div className="font-semibold">
              {fmt(times[h]!)} {props.timeUnit}
            </div>
            {props.single ? (
              <div>
                {props.single.name}: {fmt(p50[h]!)} {props.unit}
              </div>
            ) : (
              <>
                <div>95th: {fmt(p95[h]!)} {props.unit}</div>
                <div>Median: {fmt(p50[h]!)} {props.unit}</div>
                <div>5th: {fmt(p05[h]!)} {props.unit}</div>
              </>
            )}
          </div>
        )}
      </div>
      <p className="text-sm text-[var(--vp-ink-2)]">
        {props.single ? props.single.note : "Shaded band: 90% of simulated patients fall inside (5th to 95th percentile)."}
        {target && " Grey: target window."}
        {points.length > 0 && " Dots: the patient's measured levels."}
        {log &&
          ` Log scale: values below ${fmt(geom.logBottom)} ${props.unit}, including zero, fall below the axis and are not drawn; the table shows them.`}
      </p>
      <details className="vp-fold">
        <summary className="text-sm">Show the numbers as a table</summary>
        <table className="mt-2 text-sm" data-testid="band-table">
          <thead>
            <tr>
              <th scope="col" className="pr-4 text-left">Time ({props.timeUnit})</th>
              {props.single ? (
                <th scope="col" className="text-right">
                  {props.single.name} ({props.unit})
                </th>
              ) : (
                <>
                  <th scope="col" className="pr-4 text-right">5th ({props.unit})</th>
                  <th scope="col" className="pr-4 text-right">Median ({props.unit})</th>
                  <th scope="col" className="text-right">95th ({props.unit})</th>
                </>
              )}
            </tr>
          </thead>
          <tbody>
            {tableRows(times.length).map((i) => (
              <tr key={i}>
                <td className="pr-4">{fmt(times[i]!)}</td>
                {props.single ? (
                  <td className="text-right">{fmt(p50[i]!)}</td>
                ) : (
                  <>
                    <td className="pr-4 text-right">{fmt(p05[i]!)}</td>
                    <td className="pr-4 text-right">{fmt(p50[i]!)}</td>
                    <td className="text-right">{fmt(p95[i]!)}</td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

const LABEL_GAP = 16;

/** Right-edge labels sorted by height and pushed apart so none overlap, kept inside the plot. */
function spreadLabels<T extends { y: number }>({ M, PH }: Frame, labels: T[]): T[] {
  const out = [...labels].sort((a, b) => a.y - b.y).map((l) => ({ ...l }));
  for (let i = 1; i < out.length; i++) out[i]!.y = Math.max(out[i]!.y, out[i - 1]!.y + LABEL_GAP);
  const bottom = M.top + PH + LABEL_GAP / 2;
  for (let i = out.length - 1; i >= 0; i--) {
    const limit = i === out.length - 1 ? bottom : out[i + 1]!.y - LABEL_GAP;
    out[i]!.y = Math.min(out[i]!.y, limit);
  }
  return out;
}

/** Evenly spaced row indices, always including the first and last time point. */
function tableRows(n: number): number[] {
  if (n <= TABLE_ROWS) return Array.from({ length: n }, (_, i) => i);
  const out = new Set<number>();
  for (let k = 0; k < TABLE_ROWS; k++) out.add(Math.round((k * (n - 1)) / (TABLE_ROWS - 1)));
  return [...out];
}

/** Smallest 1/2/5 x 10^k at or above v, so the axis ends on a round number. */
function niceMax(v: number): number {
  if (!(v > 0)) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  for (const m of [1, 2, 5, 10]) if (m * p >= v) return m * p;
  return 10 * p;
}

/** Every power of ten from bottom to top inclusive. */
function decades(bottom: number, top: number): number[] {
  const out: number[] = [];
  for (let k = Math.round(Math.log10(bottom)); k <= Math.round(Math.log10(top)); k++) out.push(10 ** k);
  return out;
}

function ticks(top: number): number[] {
  const step = top / 5;
  return Array.from({ length: 6 }, (_, i) => +(i * step).toPrecision(12));
}

/** Axis ticks: whole numbers with thousands separators (10,000 not 1.00e+4), small ones as
 * plain decimals (0.001). */
function tickLabel(v: number): string {
  if (Number.isInteger(v) && Math.abs(v) >= 1) return v.toLocaleString("en-GB");
  return (+v.toPrecision(3)).toString();
}

function formatSig(v: number): string {
  if (v === 0) return "0";
  const a = Math.abs(v);
  if (a >= 1000 || a < 0.01) return v.toPrecision(3);
  return (+v.toPrecision(3)).toString();
}
