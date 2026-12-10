import { useId, useMemo, useState, type KeyboardEvent, type PointerEvent } from "react";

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
  targetLower: number;
  targetUpper: number;
}

const W = 720;
const H = 360;
const M = { top: 16, right: 132, bottom: 44, left: 64 };
const PW = W - M.left - M.right;
const PH = H - M.top - M.bottom;
const TABLE_ROWS = 25;

export function BandChart(props: BandChartProps) {
  const { times, p05, p50, p95, targetLower, targetUpper } = props;
  const titleId = useId();
  const [hover, setHover] = useState<number | null>(null);

  const geom = useMemo(() => {
    const tMax = times[times.length - 1] ?? 1;
    const yTop = niceMax(Math.max(...p95, targetUpper));
    const x = (t: number) => M.left + (t / tMax) * PW;
    const y = (c: number) => M.top + PH - (c / yTop) * PH;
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
      yTicks: ticks(yTop),
      xTicks: ticks(niceMax(tMax)).filter((t) => t <= tMax),
      line,
      band: `${upper}${lower}Z`,
    };
  }, [times, p05, p50, p95, targetUpper]);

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
    setHover(nearest(((e.clientX - box.left) / box.width) * W));
  };
  const onKey = (e: KeyboardEvent<SVGSVGElement>) => {
    const step = e.shiftKey ? 10 : 1;
    if (e.key === "ArrowRight") setHover((h) => Math.min(last, (h ?? -1) + step));
    else if (e.key === "ArrowLeft") setHover((h) => Math.max(0, (h ?? 1) - step));
    else if (e.key === "Escape") setHover(null);
    else return;
    e.preventDefault();
  };

  const fmt = (v: number) => formatSig(v);
  const h = hover;
  const tipLeft = h === null ? 0 : (geom.x(times[h]!) / W) * 100;

  return (
    <figure className="viz-root space-y-2">
      <figcaption id={titleId} className="font-semibold">
        {props.title}
      </figcaption>
      <div className="relative">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="w-full"
          role="img"
          aria-labelledby={titleId}
          aria-describedby={`${titleId}-desc`}
          tabIndex={0}
          onKeyDown={onKey}
          onBlur={() => setHover(null)}
          data-testid="band-chart"
        >
          <desc id={`${titleId}-desc`}>
            Median and 5th to 95th percentile of simulated concentration over time, with the target window shaded.
            Use the left and right arrow keys to read values.
          </desc>
          {geom.yTicks.map((v) => (
            <g key={`y${v}`}>
              <line x1={M.left} x2={M.left + PW} y1={geom.y(v)} y2={geom.y(v)} className="viz-grid" />
              <text x={M.left - 8} y={geom.y(v)} dy="0.32em" textAnchor="end" className="viz-tick">
                {fmt(v)}
              </text>
            </g>
          ))}
          {geom.xTicks.map((t) => (
            <text key={`x${t}`} x={geom.x(t)} y={M.top + PH + 18} textAnchor="middle" className="viz-tick">
              {fmt(t)}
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
            Concentration ({props.unit})
          </text>

          <rect
            x={M.left}
            width={PW}
            y={geom.y(targetUpper)}
            height={geom.y(targetLower) - geom.y(targetUpper)}
            className="viz-window"
            data-testid="target-window"
          />
          <line x1={M.left} x2={M.left + PW} y1={geom.y(targetUpper)} y2={geom.y(targetUpper)} className="viz-window-edge" />
          <line x1={M.left} x2={M.left + PW} y1={geom.y(targetLower)} y2={geom.y(targetLower)} className="viz-window-edge" />

          <path d={geom.band} className="viz-band" data-testid="band-area" />
          <path d={geom.line} className="viz-line" data-testid="median-line" />
          <line x1={M.left} x2={M.left} y1={M.top} y2={M.top + PH} className="viz-axis" />
          <line x1={M.left} x2={M.left + PW} y1={M.top + PH} y2={M.top + PH} className="viz-axis" />

          {spreadLabels([
            { key: "upper", y: geom.y(targetUpper), text: `Target upper ${fmt(targetUpper)}`, strong: false },
            { key: "lower", y: geom.y(targetLower), text: `Target lower ${fmt(targetLower)}`, strong: false },
            { key: "median", y: geom.y(p50[last]!), text: "Median", strong: true },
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

          {h !== null && (
            <g pointerEvents="none">
              <line x1={geom.x(times[h]!)} x2={geom.x(times[h]!)} y1={M.top} y2={M.top + PH} className="viz-crosshair" />
              <circle cx={geom.x(times[h]!)} cy={geom.y(p50[h]!)} r={4} className="viz-dot" />
            </g>
          )}
          <rect
            x={M.left}
            y={M.top}
            width={PW}
            height={PH}
            fill="transparent"
            onPointerMove={onMove}
            onPointerLeave={() => setHover(null)}
          />
        </svg>
        {h !== null && (
          <div
            role="status"
            data-testid="chart-tooltip"
            className="pointer-events-none absolute top-2 rounded border border-neutral-300 bg-white px-2 py-1 text-sm shadow-sm dark:border-neutral-700 dark:bg-neutral-900"
            style={{ left: `${tipLeft}%`, transform: tipLeft > 60 ? "translateX(-105%)" : "translateX(5%)" }}
          >
            <div className="font-semibold">
              {fmt(times[h]!)} {props.timeUnit}
            </div>
            <div>95th: {fmt(p95[h]!)} {props.unit}</div>
            <div>Median: {fmt(p50[h]!)} {props.unit}</div>
            <div>5th: {fmt(p05[h]!)} {props.unit}</div>
          </div>
        )}
      </div>
      <p className="text-sm text-neutral-700 dark:text-neutral-300">
        Shaded blue: 90% of simulated patients fall inside (5th to 95th percentile). Grey: target window.
      </p>
      <details>
        <summary className="cursor-pointer text-sm">Show the numbers as a table</summary>
        <table className="mt-2 text-sm" data-testid="band-table">
          <thead>
            <tr>
              <th scope="col" className="pr-4 text-left">Time ({props.timeUnit})</th>
              <th scope="col" className="pr-4 text-right">5th ({props.unit})</th>
              <th scope="col" className="pr-4 text-right">Median ({props.unit})</th>
              <th scope="col" className="text-right">95th ({props.unit})</th>
            </tr>
          </thead>
          <tbody>
            {tableRows(times.length).map((i) => (
              <tr key={i}>
                <td className="pr-4">{fmt(times[i]!)}</td>
                <td className="pr-4 text-right">{fmt(p05[i]!)}</td>
                <td className="pr-4 text-right">{fmt(p50[i]!)}</td>
                <td className="text-right">{fmt(p95[i]!)}</td>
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
function spreadLabels<T extends { y: number }>(labels: T[]): T[] {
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

function ticks(top: number): number[] {
  const step = top / 5;
  return Array.from({ length: 6 }, (_, i) => +(i * step).toPrecision(12));
}

function formatSig(v: number): string {
  if (v === 0) return "0";
  const a = Math.abs(v);
  if (a >= 1000 || a < 0.01) return v.toPrecision(3);
  return (+v.toPrecision(3)).toString();
}
