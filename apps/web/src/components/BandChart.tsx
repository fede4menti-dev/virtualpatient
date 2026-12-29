import { Download } from "lucide-react";
import {
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from "react";

import { useChartWidth } from "../hooks/useChartWidth";
import { downloadCsv, downloadPng, downloadSvg } from "../ui/chartExport";
import { useChartSync } from "../ui/chartSync";
import { formatNumber, formatUnit } from "../ui/format";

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
  /**
   * Log axis set by the page (charts that must share one scale): the chart then has no log
   * switch of its own, and the page shows one switch for all of them.
   */
  log?: boolean;
  /** Measured values (for example a patient's drug levels), drawn as points on the curve. */
  points?: { t: number; c: number }[];
  /** Force the top of the concentration axis, so two charts can share one scale. */
  yTopAtLeast?: number;
  /**
   * Let the axis go below zero when the data does. A concentration never does, so the
   * default floor is zero and every concentration chart keeps the honest baseline a reader
   * expects. An EFFECT can be negative (a fall in blood pressure written as a negative
   * number), and a chart anchored at zero would clip the whole curve off the bottom and
   * show a blank panel (docs/FAULT_LIST.md F-196). Pass true only where below zero is a
   * real value and not a measurement error; the floor is then the lowest value drawn,
   * rounded outwards, and the axis labels say where it starts.
   */
  allowNegative?: boolean;
  /**
   * Extend the time axis to at least this time, so two charts can share one time axis. Past
   * the last simulated time the chart shows no readout rather than repeating its last value.
   */
  xMaxAtLeast?: number;
  /**
   * A curve with no spread on record (pass the same array as p05, p50 and p95): no band is
   * drawn, the line is named ``name`` and ``note`` says why there is no band.
   */
  single?: { name: string; note: string };
  /** Y-axis quantity name (default "Concentration"). */
  quantity?: string;
  /** Optional outer band, 2.5th to 97.5th percentile, drawn lighter behind the 90% band. */
  p025?: number[];
  p975?: number[];
  /**
   * Labelled threshold lines (brief §7.1): a toxic level or a minimum effective level. Each
   * line carries its name and value as text, so it never relies on colour.
   */
  thresholds?: { label: string; value: number; kind: "toxic" | "minimum" }[];
  /** Dose events, marked on the time axis. */
  doses?: { t: number; label: string }[];
}

/** Below this container width the chart uses its compact layout (phones). */
const NARROW = 560;
const MIN_WIDTH = 300;

type Frame = {
  W: number;
  H: number;
  M: { top: number; right: number; bottom: number; left: number };
  PW: number;
  PH: number;
};

/** Plot frame for a container width: the SVG is drawn at real pixel size. */
function frame(width: number): Frame {
  const narrow = width < NARROW;
  const M = narrow
    ? { top: 16, right: 88, bottom: 44, left: 56 }
    : { top: 16, right: 132, bottom: 44, left: 64 };
  const H = narrow ? 300 : 360;
  return {
    W: width,
    H,
    M,
    PW: width - M.left - M.right,
    PH: H - M.top - M.bottom,
  };
}
const TABLE_ROWS = 25;
/** Log axis spans at most this many decades below its top; lower values fall off the plot. */
const MAX_DECADES = 5;

export function BandChart(props: BandChartProps) {
  const { times, p05, p50, p95 } = props;
  // ISMP display form ("mcg/L", never "µg/L"), whatever form the caller passes.
  const unit = formatUnit(props.unit);
  const points = props.points ?? [];
  const target =
    props.targetLower != null && props.targetUpper != null
      ? { lower: props.targetLower, upper: props.targetUpper }
      : null;
  const targetUpper = target?.upper ?? 0;
  const titleId = useId();
  const clipId = useId();
  const [ownHover, setOwnHover] = useState<number | null>(null);
  const sync = useChartSync();
  const svgRef = useRef<SVGSVGElement>(null);
  const thresholds = props.thresholds ?? [];
  const doses = props.doses ?? [];
  const outer =
    props.p025 && props.p975 ? { lo: props.p025, hi: props.p975 } : null;
  const [ownLog, setLog] = useState(props.initialLog ?? false);
  const log = props.log ?? ownLog;
  const [box, width] = useChartWidth<HTMLDivElement>(720, MIN_WIDTH);
  const F = useMemo(() => frame(width), [width]);
  const { W, H, M, PW, PH } = F;
  const narrow = width < NARROW;

  const geom = useMemo(() => {
    const tMax = Math.max(times[times.length - 1] ?? 1, props.xMaxAtLeast ?? 0);
    const x = (t: number) => M.left + (t / tMax) * PW;
    const top = Math.max(
      ...(outer ? outer.hi : p95),
      targetUpper,
      ...points.map((p) => p.c),
      ...thresholds.map((th) => th.value),
      props.yTopAtLeast ?? 0,
    );
    const positive = [...p05, ...p50, ...points.map((p) => p.c)].filter(
      (c) => c > 0,
    );
    const logTop = 10 ** Math.ceil(Math.log10(top > 0 ? top : 1));
    const logBottom = Math.max(
      10 **
        Math.floor(
          Math.log10(positive.length ? Math.min(...positive) : logTop / 10),
        ),
      logTop / 10 ** MAX_DECADES,
    );
    // The floor: zero for a concentration, and for an effect the lowest value drawn, so a
    // curve that goes below zero is on the chart instead of under it.
    const low = props.allowNegative
      ? Math.min(...(outer ? outer.lo : p05), ...points.map((p) => p.c), 0)
      : 0;
    const yBottom = low < 0 ? -niceMax(-low) : 0;
    const yTop = log ? logTop : niceMax(top);
    const yRange = yTop - yBottom || 1;
    const span = Math.log10(logTop) - Math.log10(logBottom);
    // On the log axis, zero and values below the bottom map below the plot and are clipped off.
    const y = log
      ? (c: number) =>
          c > 0
            ? M.top + PH - ((Math.log10(c) - Math.log10(logBottom)) / span) * PH
            : M.top + 2 * PH
      : (c: number) => M.top + PH - ((c - yBottom) / yRange) * PH;
    const line = p50
      .map(
        (c, i) =>
          `${i ? "L" : "M"}${x(times[i]!).toFixed(1)},${y(c).toFixed(1)}`,
      )
      .join("");
    const area = (hi: number[], lo: number[]) =>
      hi
        .map(
          (c, i) =>
            `${i ? "L" : "M"}${x(times[i]!).toFixed(1)},${y(c).toFixed(1)}`,
        )
        .join("") +
      lo
        .map((c, i) => [x(times[i]!), y(c)] as const)
        .reverse()
        .map(([a, b]) => `L${a.toFixed(1)},${b.toFixed(1)}`)
        .join("") +
      "Z";
    // How much of the median curve a linear axis squashes onto the baseline. After a bolus the
    // first minutes can take the whole height, leaving the rest of the course under one pixel,
    // and the chart then looks blank rather than wrong (docs/FAULT_LIST.md F-099).
    const flattened =
      !log && p50.length > 0
        ? p50.filter((c) => ((c - yBottom) / yRange) * PH < 1).length /
          p50.length
        : 0;
    return {
      x,
      y,
      tMax,
      flattened,
      yTicks: log ? decades(logBottom, logTop) : ticks(yTop, yBottom),
      logBottom,
      xTicks: endTick(
        ticks(niceMax(tMax)).filter((t) => t <= tMax),
        tMax,
      ),
      line,
      band: area(p95, p05),
      outerBand: outer ? area(outer.hi, outer.lo) : null,
    };
  }, [
    times,
    p05,
    p50,
    p95,
    targetUpper,
    log,
    points,
    props.yTopAtLeast,
    props.allowNegative,
    props.xMaxAtLeast,
    M,
    PW,
    PH,
    outer,
    thresholds,
  ]);

  const last = times.length - 1;
  const nearestTime = (t: number) => {
    let best = 0;
    for (let i = 1; i < times.length; i++)
      if (Math.abs(times[i]! - t) < Math.abs(times[best]! - t)) best = i;
    return best;
  };
  const dataEnd = times[last] ?? 0;
  const timeAt = (px: number) => ((px - M.left) / PW) * geom.tMax;
  // Inside a ChartSyncProvider the crosshair is shared by time; otherwise each chart keeps its own.
  const hover = sync
    ? sync.time === null || sync.time > dataEnd
      ? null
      : nearestTime(sync.time)
    : ownHover;
  const setHover = (
    next: number | null | ((h: number | null) => number | null),
  ) => {
    const value = typeof next === "function" ? next(hover) : next;
    if (sync) sync.setTime(value === null ? null : times[value]!);
    else setOwnHover(value);
  };
  const onMove = (e: PointerEvent<SVGRectElement>) => {
    const svg = e.currentTarget.ownerSVGElement!;
    const box = svg.getBoundingClientRect();
    const sx = ((e.clientX - box.left) / box.width) * W;
    const right = M.left + PW;
    // Past a plot edge the crosshair stays on the edge (no overshoot, brief §3.4).
    const t = timeAt(Math.min(right, Math.max(M.left, sx)));
    // Beyond this chart's own data (a shared, longer time axis): no readout here, but the time
    // still reaches the other charts.
    if (t > dataEnd) {
      if (sync) sync.setTime(t);
      else setOwnHover(null);
    } else setHover(nearestTime(t));
  };
  const onKey = (e: KeyboardEvent<SVGSVGElement>) => {
    const step = e.shiftKey ? 10 : 1;
    if (e.key === "ArrowRight")
      setHover((h) => Math.min(last, (h ?? -1) + step));
    else if (e.key === "ArrowLeft")
      setHover((h) => Math.max(0, (h ?? 1) - step));
    else if (e.key === "Escape") setHover(null);
    else return;
    e.preventDefault();
  };

  const fmt = (v: number) => formatSig(v);
  const h = hover;
  const inPlot = (y: number) => y >= M.top && y <= M.top + PH;
  let lastVisible = last;
  while (lastVisible > 0 && !inPlot(geom.y(p50[lastVisible]!))) lastVisible--;
  // Inline only when the label has room to its left: with an absurd horizon every real
  // point sits against the y axis, and the label landed on top of a tick (F-067).
  const INLINE_MIN_X = 56;
  const medianInline =
    lastVisible < last &&
    inPlot(geom.y(p50[lastVisible]!)) &&
    geom.x(times[lastVisible]!) - M.left > INLINE_MIN_X;
  /** How much of the chosen window the curve actually occupies, as a fraction. */
  const drawnShare =
    times[last]! > times[0]!
      ? (times[lastVisible]! - times[0]!) / (times[last]! - times[0]!)
      : 1;
  const tipLeft = h === null ? 0 : (geom.x(times[h]!) / W) * 100;

  const csv = () => {
    const header = [`Time (${props.timeUnit})`];
    if (props.single) header.push(`${props.single.name} (${unit})`);
    else {
      if (outer) header.push(`2.5th (${unit})`);
      header.push(`5th (${unit})`, `Median (${unit})`, `95th (${unit})`);
      if (outer) header.push(`97.5th (${unit})`);
    }
    const rows = times.map((t, i) =>
      props.single
        ? [t, p50[i]!]
        : [
            t,
            ...(outer ? [outer.lo[i]!] : []),
            p05[i]!,
            p50[i]!,
            p95[i]!,
            ...(outer ? [outer.hi[i]!] : []),
          ],
    );
    downloadCsv(header, rows, props.title);
  };

  return (
    <figure className="viz-root space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <figcaption id={titleId} className="font-semibold">
          {props.title}
        </figcaption>
        {/* Controls are for the screen; a printed chart shows the scale it was left on. */}
        <div className="flex flex-wrap items-center gap-2 text-sm print:hidden">
          {props.log === undefined && (
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={log}
                onChange={(e) => setLog(e.target.checked)}
                data-testid="log-toggle"
              />
              Log scale
            </label>
          )}
          {/* Named, bordered and on the button height: a download glyph beside three bare
              12 px words was both hard to see and a small target (F-090). */}
          <span
            className="flex items-center gap-2"
            role="group"
            aria-label={`Download ${props.title}`}
          >
            <span className="flex items-center gap-1 text-ink-2">
              <Download aria-hidden="true" size={14} strokeWidth={1.5} />
              Download
            </span>
            <button
              type="button"
              className="vp-btn vp-btn-sm"
              onClick={() =>
                svgRef.current && downloadPng(svgRef.current, props.title)
              }
            >
              PNG
            </button>
            <button
              type="button"
              className="vp-btn vp-btn-sm"
              onClick={() =>
                svgRef.current && downloadSvg(svgRef.current, props.title)
              }
            >
              SVG
            </button>
            <button
              type="button"
              className="vp-btn vp-btn-sm"
              onClick={csv}
              data-testid="chart-csv"
            >
              CSV
            </button>
          </span>
        </div>
      </div>
      {/* A linear axis that has pressed most of the course onto the baseline says so, and
          says what to do about it: an empty-looking plot with no word of explanation is worse
          than either scale (F-099). */}
      {geom.flattened > 0.5 && (
        <p
          role="status"
          className="vp-notice vp-tone-caution text-sm"
          data-testid="flattened-note"
        >
          On this linear scale the highest part of the curve takes the whole
          height, so {formatNumber(Math.round(geom.flattened * 100))}% of the
          course sits under one pixel at the bottom.{" "}
          {props.log === undefined ? (
            <button
              type="button"
              className="vp-btn vp-btn-sm"
              onClick={() => setLog(true)}
              data-testid="flattened-to-log"
            >
              Switch to the log scale
            </button>
          ) : (
            "Tick the log scale above, or read the numbers in the table."
          )}
        </p>
      )}
      {/* A legend for both marks. The band's meaning used to live only in a sentence below
          the chart, and the one series was named by a label floating outside the plot at the
          right edge (F-090). */}
      <ul
        className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-ink-2"
        aria-label={`Marks on ${props.title}`}
      >
        <li className="flex items-center gap-2">
          <svg width="18" height="8" aria-hidden="true" className="viz-root">
            <line x1="0" y1="4" x2="18" y2="4" className="viz-line" />
          </svg>
          {props.single?.name ?? "Median"}
        </li>
        {!props.single && (
          <li className="flex items-center gap-2">
            <svg width="18" height="8" aria-hidden="true" className="viz-root">
              <rect x="0" y="0" width="18" height="8" className="viz-band" />
            </svg>
            5th to 95th percentile
          </li>
        )}
        {outer && (
          <li className="flex items-center gap-2">
            <svg width="18" height="8" aria-hidden="true" className="viz-root">
              <rect
                x="0"
                y="0"
                width="18"
                height="8"
                className="viz-band-outer"
              />
            </svg>
            2.5th to 97.5th percentile
          </li>
        )}
      </ul>
      <div className="relative" ref={box}>
        <svg
          ref={svgRef}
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
              <line
                x1={M.left}
                x2={M.left + PW}
                y1={geom.y(v)}
                y2={geom.y(v)}
                className="viz-grid"
              />
              <text
                x={M.left - 8}
                y={geom.y(v)}
                dy="0.32em"
                textAnchor="end"
                className="viz-tick"
              >
                {tickLabel(v)}
              </text>
            </g>
          ))}
          {geom.xTicks.map((t) => (
            <text
              key={`x${t}`}
              x={geom.x(t)}
              y={M.top + PH + 18}
              textAnchor="middle"
              className="viz-tick"
              data-axis="x"
            >
              {tickLabel(t)}
            </text>
          ))}
          <text
            x={M.left + PW / 2}
            y={H - 6}
            textAnchor="middle"
            className="viz-axis-label"
          >
            Time ({props.timeUnit})
          </text>
          <text
            transform={`translate(14 ${M.top + PH / 2}) rotate(-90)`}
            textAnchor="middle"
            className="viz-axis-label"
          >
            {props.quantity ?? "Concentration"} ({unit})
          </text>

          {target && (
            <>
              <rect
                x={M.left}
                width={PW}
                y={geom.y(target.upper)}
                height={
                  Math.min(geom.y(target.lower), M.top + PH) -
                  geom.y(target.upper)
                }
                className="viz-window"
                data-testid="target-window"
              />
              <line
                x1={M.left}
                x2={M.left + PW}
                y1={geom.y(target.upper)}
                y2={geom.y(target.upper)}
                className="viz-window-edge"
              />
              {geom.y(target.lower) <= M.top + PH && (
                <line
                  x1={M.left}
                  x2={M.left + PW}
                  y1={geom.y(target.lower)}
                  y2={geom.y(target.lower)}
                  className="viz-window-edge"
                />
              )}
            </>
          )}

          <clipPath id={clipId}>
            <rect x={M.left} y={M.top} width={PW} height={PH} />
          </clipPath>
          <g>
            <g clipPath={`url(#${clipId})`}>
              {!props.single && geom.outerBand && (
                <path
                  d={geom.outerBand}
                  className="viz-band-outer"
                  data-testid="outer-band"
                />
              )}
              {!props.single && (
                <path
                  d={geom.band}
                  className="viz-band"
                  data-testid="band-area"
                />
              )}
              <path
                d={geom.line}
                className="viz-line"
                data-testid="median-line"
              />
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
                    Measured {fmt(p.c)} {unit} at {fmt(p.t)} {props.timeUnit}
                  </title>
                </circle>
              ))}
            </g>
          </g>
          <line
            x1={M.left}
            x2={M.left}
            y1={M.top}
            y2={M.top + PH}
            className="viz-axis"
          />
          <line
            x1={M.left}
            x2={M.left + PW}
            y1={M.top + PH}
            y2={M.top + PH}
            className="viz-axis"
          />
          {thresholds
            .filter((th) => inPlot(geom.y(th.value)))
            .map((th) => (
              <line
                key={`th-${th.label}`}
                x1={M.left}
                x2={M.left + PW}
                y1={geom.y(th.value)}
                y2={geom.y(th.value)}
                className={
                  th.kind === "toxic"
                    ? "viz-threshold-toxic"
                    : "viz-threshold-min"
                }
                data-testid={`threshold-${th.kind}`}
              />
            ))}
          {doses
            .filter((d) => d.t >= 0 && d.t <= geom.tMax)
            .map((d, i) => {
              const cx = geom.x(d.t);
              const by = M.top + PH;
              return (
                <path
                  key={`dose-${i}-${d.t}`}
                  d={`M${cx.toFixed(1)},${by - 1}l-5,8h10z`}
                  className="viz-dose"
                  data-testid="dose-marker"
                >
                  <title>
                    {d.label} at {fmt(d.t)} {props.timeUnit}
                  </title>
                </path>
              );
            })}

          {spreadLabels(F, [
            ...(target
              ? [
                  {
                    key: "upper",
                    y: geom.y(target.upper),
                    text: `${narrow ? "Upper" : "Target upper"} ${fmt(target.upper)}`,
                    strong: false,
                  },
                  {
                    key: "lower",
                    y: geom.y(target.lower),
                    text: `${narrow ? "Lower" : "Target lower"} ${fmt(target.lower)}`,
                    strong: false,
                  },
                ]
              : []),
            ...(medianInline
              ? []
              : [
                  {
                    key: "median",
                    y: geom.y(p50[last]!),
                    text: props.single?.name ?? "Median",
                    strong: true,
                  },
                ]),
            ...(points.length
              ? [
                  {
                    key: "measured",
                    y: geom.y(points[points.length - 1]!.c),
                    text: "● Measured",
                    strong: false,
                  },
                ]
              : []),
            ...thresholds
              .filter((th) => inPlot(geom.y(th.value)))
              .map((th) => ({
                key: `th-${th.label}`,
                y: geom.y(th.value),
                text: `${th.label} ${fmt(th.value)}`,
                strong: th.kind === "toxic",
              })),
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

          {/* Kept for one series only: with a legend above, a second name inside the plot is
              noise, but a single-series chart reads better with the line named at its end. */}
          {medianInline && props.single && (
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
            <g pointerEvents="none">
              <line
                x1={geom.x(times[h]!)}
                x2={geom.x(times[h]!)}
                y1={M.top}
                y2={M.top + PH}
                className="viz-crosshair"
              />
              <circle
                cx={geom.x(times[h]!)}
                cy={geom.y(p50[h]!)}
                r={4}
                className="viz-dot"
              />
            </g>
          )}
          <rect
            data-export="skip"
            x={0}
            y={M.top}
            width={W}
            height={PH}
            fill="transparent"
            onPointerMove={onMove}
            onPointerLeave={() => {
              setHover(null);
            }}
          />
        </svg>
        {h !== null && (
          <div
            role="status"
            data-testid="chart-tooltip"
            className="pointer-events-none absolute rounded-md border border-line bg-surface top-2 px-3 py-2 text-sm"
            style={{
              left: `${tipLeft}%`,
              transform: tipLeft > 60 ? "translateX(-105%)" : "translateX(5%)",
            }}
          >
            <div className="font-semibold">
              {fmt(times[h]!)} {props.timeUnit}
            </div>
            {props.single ? (
              <div>
                {props.single.name}: {fmt(p50[h]!)} {unit}
              </div>
            ) : (
              <>
                <div>
                  95th: {fmt(p95[h]!)} {unit}
                </div>
                <div>
                  Median: {fmt(p50[h]!)} {unit}
                </div>
                <div>
                  5th: {fmt(p05[h]!)} {unit}
                </div>
              </>
            )}
          </div>
        )}
      </div>
      <p className="text-sm text-ink-2">
        {props.single
          ? props.single.note
          : "Shaded band: 90% of simulated patients fall inside (5th to 95th percentile)."}
        {outer && !props.single && " Lighter band: 95% (2.5th to 97.5th)."}
        {thresholds.length > 0 &&
          ` Lines: ${thresholds.map((th) => `${th.label.toLowerCase()} ${fmt(th.value)} ${unit}`).join(", ")}.`}
        {doses.length > 0 && " Triangles on the time axis: doses."}
        {target && " Grey: target window."}
        {points.length > 0 && " Dots: the patient's measured levels."}
        {log &&
          ` Log scale: values below ${fmt(geom.logBottom)} ${unit}, including zero, fall below the axis and are not drawn; the table shows them.`}
      </p>
      <details className="vp-fold">
        <summary className="text-sm">Show the numbers as a table</summary>
        <table className="mt-2 text-sm" data-testid="band-table">
          <thead>
            <tr>
              <th scope="col" className="pr-4 text-left">
                Time ({props.timeUnit})
              </th>
              {props.single ? (
                <th scope="col" className="text-right">
                  {props.single.name} ({unit})
                </th>
              ) : (
                <>
                  <th scope="col" className="pr-4 text-right">
                    5th ({unit})
                  </th>
                  <th scope="col" className="pr-4 text-right">
                    Median ({unit})
                  </th>
                  <th scope="col" className="text-right">
                    95th ({unit})
                  </th>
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
      {drawnShare < 0.05 && (
        <p
          role="note"
          className="vp-notice vp-tone-caution text-sm"
          data-urgency="Caution"
          data-testid="chart-window-too-wide"
        >
          The curve finishes in the first {formatNumber(drawnShare * 100, 2)}%
          of this window, so almost all of the chart is empty. Shorten
          &ldquo;simulate up to&rdquo; to see it.
        </p>
      )}
    </figure>
  );
}

const LABEL_GAP = 16;

/** Right-edge labels sorted by height and pushed apart so none overlap, kept inside the plot. */
function spreadLabels<T extends { y: number }>(
  { M, PH }: Frame,
  labels: T[],
): T[] {
  const out = [...labels].sort((a, b) => a.y - b.y).map((l) => ({ ...l }));
  for (let i = 1; i < out.length; i++)
    out[i]!.y = Math.max(out[i]!.y, out[i - 1]!.y + LABEL_GAP);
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
  for (let k = 0; k < TABLE_ROWS; k++)
    out.add(Math.round((k * (n - 1)) / (TABLE_ROWS - 1)));
  return [...out];
}

/** Smallest 1/2/5 x 10^k at or above v, so the axis ends on a round number. */
/**
 * The axis ends on a labelled tick at the horizon that was simulated.
 *
 * Round ticks stop at the last round number below it, so a 36 h run was labelled 0, 10, 20,
 * 30 and the curve and its band ran on past the last tick with nothing to read them against
 * (docs/FAULT_LIST.md F-090). A round tick within a twelfth of the end is dropped, so the
 * two labels cannot sit on top of each other.
 */
function endTick(ts: number[], tMax: number): number[] {
  if (!(tMax > 0) || ts.at(-1) === tMax) return ts;
  const near = tMax / 12;
  return [...ts.filter((t) => t === 0 || tMax - t > near), tMax];
}

function niceMax(v: number): number {
  if (!(v > 0)) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  for (const m of [1, 2, 5, 10]) if (m * p >= v) return m * p;
  return 10 * p;
}

/** Every power of ten from bottom to top inclusive. */
function decades(bottom: number, top: number): number[] {
  const out: number[] = [];
  for (
    let k = Math.round(Math.log10(bottom));
    k <= Math.round(Math.log10(top));
    k++
  )
    out.push(10 ** k);
  return out;
}

function ticks(top: number, bottom = 0): number[] {
  const step = (top - bottom) / 5;
  return Array.from(
    { length: 6 },
    (_, i) => +(bottom + i * step).toPrecision(12),
  );
}

/** Axis ticks: whole numbers with thousands separators (10,000 not 1.00e+4), small ones as
 * plain decimals (0.001). */
function tickLabel(v: number): string {
  if (Number.isInteger(v) && Math.abs(v) >= 1) return v.toLocaleString("en-GB");
  return (+v.toPrecision(3)).toString();
}

function formatSig(v: number): string {
  return formatNumber(v);
}
