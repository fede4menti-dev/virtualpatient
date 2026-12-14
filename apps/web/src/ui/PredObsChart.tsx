import { useId, useState } from "react";

import { useChartWidth } from "../hooks/useChartWidth";
import { formatNumber, formatUnit } from "./format";

/**
 * Predicted against observed (brief §8.8, SPEC §10). Both axes on a log scale with the same
 * range, so a point's distance from the line of identity is its fold error. The dashed lines
 * mark the 2-fold acceptance band (predicted = 2 x observed and observed / 2); an optional
 * inner pair marks a tighter band. One series, so no legend; hover or focus a point for its
 * values, and the table below repeats every point.
 */
export interface PredObsPoint {
  /** What was compared, e.g. "AUC, 2 mg IV, healthy adults (Study X)". */
  label: string;
  predicted: number;
  observed: number;
}

export interface PredObsChartProps {
  title: string;
  /** Unit of both predicted and observed. */
  unit: string;
  points: PredObsPoint[];
  /** Acceptance band, e.g. 2 for 2-fold. */
  fold: number;
  /** Optional tighter band drawn lighter, e.g. 1.25. */
  innerFold?: number;
}

const M = { top: 12, right: 16, bottom: 44, left: 64 };

/** Decade ticks inside [lo, hi]; adds 2x and 5x steps when that leaves fewer than three. */
function logTicks(lo: number, hi: number): number[] {
  const at = (steps: number[]) => {
    const out: number[] = [];
    for (
      let e = Math.floor(Math.log10(lo));
      e <= Math.ceil(Math.log10(hi));
      e++
    ) {
      for (const m of steps) {
        const v = m * 10 ** e;
        if (v >= lo && v <= hi) out.push(v);
      }
    }
    return out;
  };
  const decades = at([1]);
  return decades.length >= 3 ? decades : at([1, 2, 5]);
}

export function foldError(p: PredObsPoint): number {
  return p.predicted / p.observed;
}

export function PredObsChart(props: PredObsChartProps) {
  const { points, fold, innerFold } = props;
  const titleId = useId();
  const [active, setActive] = useState<number | null>(null);
  const [box, W0] = useChartWidth<HTMLDivElement>(480, 280);
  const W = Math.min(W0, 560);
  const unit = formatUnit(props.unit);
  const values = points
    .flatMap((p) => [p.predicted, p.observed])
    .filter((v) => v > 0);
  // Same range on both axes, padded by the acceptance band so the dashed lines show.
  const lo = Math.min(...values) / fold;
  const hi = Math.max(...values) * fold;
  const P = W - M.left - M.right;
  const H = M.top + P + M.bottom;
  const s = (v: number) =>
    (Math.log10(v) - Math.log10(lo)) / (Math.log10(hi) - Math.log10(lo));
  const x = (v: number) => M.left + s(v) * P;
  const y = (v: number) => M.top + (1 - s(v)) * P;
  const ticks = logTicks(lo, hi);
  const within = points.filter((p) => {
    const f = foldError(p);
    return f >= 1 / fold && f <= fold;
  }).length;

  // A band line predicted = k x observed, clipped to the plot square.
  const band = (k: number) => {
    const a = Math.max(lo, lo / k);
    const b = Math.min(hi, hi / k);
    return { x1: x(a), y1: y(a * k), x2: x(b), y2: y(b * k) };
  };

  const shown = active === null ? null : points[active];

  return (
    <figure className="viz-root space-y-2" data-testid="pred-obs">
      <figcaption id={titleId} className="font-semibold">
        {props.title}
      </figcaption>
      <p className="text-sm" data-testid="pred-obs-summary">
        {within} of {points.length} within {formatNumber(fold)}-fold of
        observed.
      </p>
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
                y2={M.top + P}
              />
              <line
                className="viz-grid"
                x1={M.left}
                x2={M.left + P}
                y1={y(t)}
                y2={y(t)}
              />
              <text
                className="viz-tick"
                x={x(t)}
                y={M.top + P + 18}
                textAnchor="middle"
              >
                {formatNumber(t)}
              </text>
              <text
                className="viz-tick"
                x={M.left - 8}
                y={y(t) + 4}
                textAnchor="end"
              >
                {formatNumber(t)}
              </text>
            </g>
          ))}
          <g aria-hidden="true">
            <line
              className="viz-axis"
              {...band(1)}
              data-testid="pred-obs-identity"
            />
            <line
              className="viz-ref"
              strokeDasharray="6 4"
              {...band(fold)}
              data-testid="pred-obs-band"
            />
            <line
              className="viz-ref"
              strokeDasharray="6 4"
              {...band(1 / fold)}
              data-testid="pred-obs-band"
            />
            {innerFold && (
              <>
                <line
                  className="viz-ref-light"
                  strokeDasharray="1 4"
                  {...band(innerFold)}
                />
                <line
                  className="viz-ref-light"
                  strokeDasharray="1 4"
                  {...band(1 / innerFold)}
                />
              </>
            )}
            <text
              className="viz-axis-label"
              x={M.left + P / 2}
              y={H - 6}
              textAnchor="middle"
            >
              Observed ({unit})
            </text>
            <text
              className="viz-axis-label"
              transform={`translate(14 ${M.top + P / 2}) rotate(-90)`}
              textAnchor="middle"
            >
              Predicted ({unit})
            </text>
          </g>
          {points.map((p, i) => {
            const f = foldError(p);
            return (
              <g
                key={p.label}
                role="listitem"
                tabIndex={0}
                aria-label={`${p.label}: predicted ${formatNumber(p.predicted)} ${unit}, observed ${formatNumber(p.observed)} ${unit}, fold error ${formatNumber(f)}`}
                data-testid="pred-obs-point"
                className="viz-row outline-none"
                onPointerEnter={() => setActive(i)}
                onPointerLeave={() => setActive(null)}
                onFocus={() => setActive(i)}
                onBlur={() => setActive(null)}
              >
                {/* Hit target bigger than the mark. */}
                <circle
                  cx={x(p.observed)}
                  cy={y(p.predicted)}
                  r={12}
                  fill="transparent"
                  stroke="none"
                />
                <circle
                  className="viz-dot"
                  cx={x(p.observed)}
                  cy={y(p.predicted)}
                  r={i === active ? 6 : 5}
                />
              </g>
            );
          })}
        </svg>
        {shown && (
          <div
            role="status"
            className="pointer-events-none absolute top-2 right-2 max-w-xs rounded-md border border-line bg-surface p-2 text-sm shadow-popover"
            data-testid="pred-obs-tooltip"
          >
            <p className="font-semibold">{shown.label}</p>
            <p className="tabular-nums">
              Predicted {formatNumber(shown.predicted)} {unit} · observed{" "}
              {formatNumber(shown.observed)} {unit}
            </p>
            <p className="tabular-nums">
              Fold error {formatNumber(foldError(shown))}
            </p>
          </div>
        )}
      </div>
      <p className="text-sm text-ink-2">
        Solid line: predicted equals observed. Dashed lines:{" "}
        {formatNumber(fold)}-fold either side.
        {innerFold ? ` Dotted lines: ${formatNumber(innerFold)}-fold.` : ""}
      </p>
      <details>
        <summary className="cursor-pointer text-sm">
          Table of the points
        </summary>
        <table className="mt-2 text-sm" data-testid="pred-obs-table">
          <thead>
            <tr className="text-left">
              <th className="py-1 pr-4">Comparison</th>
              <th className="py-1 pr-4">Predicted ({unit})</th>
              <th className="py-1 pr-4">Observed ({unit})</th>
              <th className="py-1">Fold error</th>
            </tr>
          </thead>
          <tbody className="tabular-nums">
            {points.map((p) => (
              <tr key={p.label} className="border-t border-line">
                <td className="py-1 pr-4">{p.label}</td>
                <td className="py-1 pr-4">{formatNumber(p.predicted)}</td>
                <td className="py-1 pr-4">{formatNumber(p.observed)}</td>
                <td className="py-1">{formatNumber(foldError(p))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
