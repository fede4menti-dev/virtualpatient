import { useId, useState } from "react";

import { useChartWidth } from "../hooks/useChartWidth";

/**
 * "What drives the spread" panel (SPEC §11.3 item 5, sensitivity panel). One horizontal bar per
 * uncertain parameter: the bar is the Sobol total index (share of the output variance that
 * parameter is involved in), the whisker its 95% bootstrap interval. One series, so no legend;
 * each bar is labelled directly. Hover or focus a bar for both indices; the table repeats them.
 */
export interface SensitivityItem {
  parameter: string;
  first_order: number;
  first_order_ci: [number, number];
  total: number;
  total_ci: [number, number];
}

export interface SensitivityChartProps {
  title: string;
  metric: string;
  method: string;
  rowsPerMatrix: number;
  evaluations: number;
  items: SensitivityItem[];
}

/** Below this width the parameter name sits above its bar (phones). */
const NARROW = 560;
const BAR = 16;

/** Whole percent from 10% up, one decimal below, so a 1% driver never reads as 0%. */
const pct = (v: number) => {
  const p = v * 100;
  const text = Math.abs(p) >= 10 ? Math.round(p).toFixed(0) : p.toFixed(1);
  // No trailing zero (5%, never 5.0%) and no negative zero.
  return `${Number(text) === 0 ? "0" : String(Number(text))}%`;
};
const range = ([lo, hi]: [number, number]) => `${pct(lo)} to ${pct(hi)}`;

export function SensitivityChart(props: SensitivityChartProps) {
  const { items } = props;
  const titleId = useId();
  const [active, setActive] = useState<number | null>(null);
  const [box, W] = useChartWidth<HTMLDivElement>(720, 300);
  const narrow = W < NARROW;
  const ROW = narrow ? 58 : 40;
  const M = narrow
    ? { top: 8, right: 56, bottom: 36, left: 12 }
    : { top: 8, right: 184, bottom: 36, left: 176 };
  const PW = W - M.left - M.right;
  const H = M.top + items.length * ROW + M.bottom;
  const lo = Math.min(0, ...items.map((i) => i.total_ci[0]));
  const hi = Math.max(1, ...items.map((i) => i.total_ci[1]));
  const x = (v: number) => M.left + ((v - lo) / (hi - lo)) * PW;
  const ticks = [0, 0.25, 0.5, 0.75, 1].filter((t) => t >= lo && t <= hi);
  const top = items[0];

  const bar = (v: number, yc: number) => {
    // Square at the zero baseline, 4px rounded-sm at the data end (either direction).
    const x0 = x(0);
    const x1 = x(v);
    const r = Math.min(4, Math.abs(x1 - x0));
    const y0 = yc - BAR / 2;
    const y1 = yc + BAR / 2;
    if (x1 >= x0) {
      return `M${x0},${y0}H${x1 - r}Q${x1},${y0} ${x1},${y0 + r}V${y1 - r}Q${x1},${y1} ${x1 - r},${y1}H${x0}Z`;
    }
    return `M${x0},${y0}H${x1 + r}Q${x1},${y0} ${x1},${y0 + r}V${y1 - r}Q${x1},${y1} ${x1 + r},${y1}H${x0}Z`;
  };

  return (
    <figure className="viz-root space-y-2" data-testid="sensitivity">
      <figcaption id={titleId} className="font-semibold">
        {props.title}
      </figcaption>
      {top && (
        <p className="text-sm" data-testid="sensitivity-summary">
          The spread in {props.metric.split(" (")[0]} comes mainly from{" "}
          <strong>{top.parameter}</strong> (total index {pct(top.total)}, 95%
          interval {range(top.total_ci)}).
        </p>
      )}
      <div className="relative" ref={box}>
        <svg
          viewBox={`0 0 ${W} ${H}`}
          width={W}
          height={H}
          role="list"
          aria-labelledby={titleId}
          className="block max-w-full"
        >
          {ticks.map((t) => (
            <g key={t} aria-hidden="true">
              <line
                className="viz-grid"
                x1={x(t)}
                x2={x(t)}
                y1={M.top}
                y2={H - M.bottom}
              />
              <text
                className="viz-tick"
                x={x(t)}
                y={H - M.bottom + 18}
                textAnchor="middle"
              >
                {pct(t)}
              </text>
            </g>
          ))}
          <line
            aria-hidden="true"
            className="viz-axis"
            x1={x(0)}
            x2={x(0)}
            y1={M.top}
            y2={H - M.bottom}
          />
          <text
            aria-hidden="true"
            className="viz-axis-label"
            x={M.left + PW / 2}
            y={H - 4}
            textAnchor="middle"
          >
            Share of the output variance (Sobol total index)
          </text>
          {items.map((it, i) => {
            // Narrow: name on its own line, bar below it.
            const yc = M.top + i * ROW + ROW / 2 + (narrow ? 9 : 0);
            const [a, b] = it.total_ci;
            return (
              <g
                key={it.parameter}
                tabIndex={0}
                role="listitem"
                aria-label={`${it.parameter} ${pct(it.total)} (${range(it.total_ci)}): total index with 95% interval; first-order index ${pct(it.first_order)} (${range(it.first_order_ci)})`}
                data-testid="sensitivity-bar"
                onPointerEnter={() => setActive(i)}
                onPointerLeave={() => setActive(null)}
                onFocus={() => setActive(i)}
                onBlur={() => setActive(null)}
                className="viz-row outline-none"
              >
                <rect
                  x={0}
                  y={M.top + i * ROW}
                  width={W}
                  height={ROW}
                  fill="transparent"
                  stroke="none"
                />
                <text
                  className="viz-label-strong viz-tick"
                  x={narrow ? M.left : M.left - 12}
                  y={narrow ? yc - 15 : yc + 4}
                  textAnchor={narrow ? "start" : "end"}
                >
                  {it.parameter}
                </text>
                <path className="viz-bar" d={bar(it.total, yc)} />
                <line
                  className="viz-whisker"
                  x1={x(a)}
                  x2={x(b)}
                  y1={yc}
                  y2={yc}
                />
                <line
                  className="viz-whisker"
                  x1={x(a)}
                  x2={x(a)}
                  y1={yc - 6}
                  y2={yc + 6}
                />
                <line
                  className="viz-whisker"
                  x1={x(b)}
                  x2={x(b)}
                  y1={yc - 6}
                  y2={yc + 6}
                />
                <text
                  className="viz-label"
                  x={x(Math.max(b, it.total)) + 10}
                  y={yc + 4}
                >
                  {narrow
                    ? pct(it.total)
                    : `${pct(it.total)} (${range(it.total_ci)})`}
                </text>
              </g>
            );
          })}
        </svg>
        {active !== null && items[active] && (
          <div
            role="status"
            data-testid="sensitivity-tooltip"
            className="pointer-events-none absolute rounded-md border border-line bg-surface right-0 top-0 max-w-xs p-3 text-sm"
          >
            <p className="font-semibold">{items[active].parameter}</p>
            <p>
              Total: {pct(items[active].total)} (95% interval{" "}
              {range(items[active].total_ci)})
            </p>
            <p>
              First-order (alone): {pct(items[active].first_order)} (95%
              interval {range(items[active].first_order_ci)})
            </p>
          </div>
        )}
      </div>
      <p className="text-xs text-ink-2">
        Output: {props.metric}. {props.method}; {props.rowsPerMatrix} rows per
        matrix, {props.evaluations} extra simulations. Small values below 0% or
        above 100% are sampling noise; the interval shows how much.
      </p>
      <details className="vp-fold text-sm">
        <summary>Show as a table</summary>
        <table className="mt-2 border-collapse text-left">
          <thead>
            <tr>
              <th className="border-b px-2 py-1">Parameter</th>
              <th className="border-b px-2 py-1">Total index (95% interval)</th>
              <th className="border-b px-2 py-1">
                First-order index (95% interval)
              </th>
            </tr>
          </thead>
          <tbody>
            {items.map((it) => (
              <tr key={it.parameter}>
                <td className="px-2 py-1">{it.parameter}</td>
                <td className="px-2 py-1">
                  {pct(it.total)} ({range(it.total_ci)})
                </td>
                <td className="px-2 py-1">
                  {pct(it.first_order)} ({range(it.first_order_ci)})
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
