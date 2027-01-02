import { formatNumber } from "../ui/format";

/**
 * Predicted against observed on log axes, with the line of perfect agreement and the 2-fold
 * lines drawn, and one point per study arm.
 *
 * The validation page's own subject had no picture at all, only a dashed box, so the page did
 * not show what it is for (docs/FAULT_LIST.md F-094). With no points it is still drawn, with
 * no scale on the axes and a caption saying there is nothing on it: an empty plot is honest,
 * an absent one says nothing.
 *
 * Log axes because fold error is a ratio. On a linear plot the 2-fold band is a wedge that
 * looks generous at one end and mean at the other, which is exactly the misreading this page
 * must not invite; in log space it is a straight band of constant width.
 */
const W = 320;
const H = 320;
// Left and bottom room for the tick labels. A four-digit label needs more than the 34 this
// had: "1,000" came out as ",000" with its first glyph outside the viewBox.
const M = 46;
// Room to the LEFT of the box for the rotated y-axis title, so it is not drawn over the tick
// labels. The plot itself is untouched: the margins stay equal, so the box stays square and
// the 2-fold band stays a band of constant width. Widening the left margin instead would have
// made the plot oblong and the half-and-double lines wrong, which is a worse fault than the
// one being fixed. Before this the title sat at x=10 and "1,000", right-anchored at x=38,
// reached back over it, so the tick could not be read (F-230).
const TITLE_GUTTER = 20;
const TITLE_X = -TITLE_GUTTER / 2;

export interface FoldPoint {
  /** Unique per point. The label is not: two arms of one study plot as two points, and
   *  keying on the label made React drop one of them and log a duplicate-key error on every
   *  load of /validate (F-230). */
  readonly id: string;
  readonly label: string;
  readonly observed: number;
  readonly predicted: number;
  /** True when this point is outside the 2-fold band, which is drawn differently. */
  readonly outside: boolean;
}

/** Decades spanning the data, or three when there is none, so a 2-fold band is visible. */
function decades(points: readonly FoldPoint[]): { lo: number; count: number } {
  if (points.length === 0) return { lo: 0, count: 3 };
  const values = points.flatMap((p) => [p.observed, p.predicted]);
  const lo = Math.floor(Math.log10(Math.min(...values)));
  const hi = Math.ceil(Math.log10(Math.max(...values)));
  return { lo, count: Math.max(hi - lo, 2) };
}

export function FoldErrorAxes({
  points = [],
  unit,
  testId = "pvo-axes",
}: {
  readonly points?: readonly FoldPoint[];
  readonly unit?: string;
  /** Per-chart, so two charts on one page are separable. The page shows one per route
   *  group and both carried "pvo-axes", which a spec had already papered over with
   *  .first() rather than saying which chart it meant (F-230). */
  readonly testId?: string;
}) {
  const { lo, count } = decades(points);
  const span = W - 2 * M;
  /** A value's distance along an axis, in SVG units from the axis origin. */
  const at = (value: number) => ((Math.log10(value) - lo) / count) * span;
  const x = (value: number) => M + at(value);
  const y = (value: number) => H - M - at(value);
  // log10(2) of a decade: how far a 2-fold line sits from the identity line.
  const twoFold = (Math.log10(2) / count) * span;
  const ticks = Array.from({ length: count + 1 }, (_, d) => d);
  // Read off the points rather than written into the caption: a sentence that states a
  // finding has to stop saying it the moment the finding stops being true.
  const allBelow =
    points.length > 0 && points.every((p) => p.predicted < p.observed);
  const allAbove =
    points.length > 0 && points.every((p) => p.predicted > p.observed);
  const label = points.length
    ? `Predicted against observed exposure on log axes, ${points.length} study arms. ` +
      points
        .map(
          (p) =>
            `${p.label}: observed ${formatNumber(p.observed)}, predicted ${formatNumber(
              p.predicted,
            )}${p.outside ? ", outside 2-fold" : ""}`,
        )
        .join(". ") +
      ". The dotted line is perfect agreement and the dashed lines are half and double."
    : "Empty plot: predicted against observed on log axes, with the line of perfect agreement and the two-fold lines drawn. No study has been added yet, so there are no points.";
  return (
    <figure className="viz-root" data-testid={testId}>
      {/* Scales down with its column: a fixed 320 px box pushed the page sideways on a phone. */}
      <svg
        viewBox={`${-TITLE_GUTTER} 0 ${W + TITLE_GUTTER} ${H}`}
        role="img"
        aria-label={label}
        className="block h-auto w-full max-w-80"
      >
        <line x1={M} x2={M} y1={M} y2={H - M} className="viz-axis" />
        <line x1={M} x2={W - M} y1={H - M} y2={H - M} className="viz-axis" />
        {ticks.map((d) => {
          const px = M + (d / count) * span;
          const py = H - M - (d / count) * span;
          const value = 10 ** (lo + d);
          return (
            <g key={d}>
              <line
                x1={px}
                x2={px}
                y1={H - M}
                y2={H - M + 5}
                className="viz-axis"
              />
              <line x1={M - 5} x2={M} y1={py} y2={py} className="viz-axis" />
              {points.length > 0 && (
                <>
                  <text
                    x={px}
                    y={H - M + 16}
                    textAnchor="middle"
                    className="viz-tick"
                  >
                    {formatNumber(value)}
                  </text>
                  <text
                    x={M - 8}
                    y={py + 4}
                    textAnchor="end"
                    className="viz-tick"
                  >
                    {formatNumber(value)}
                  </text>
                </>
              )}
            </g>
          );
        })}
        {/* Perfect agreement, then half and double. */}
        <line
          x1={M}
          y1={H - M}
          x2={W - M}
          y2={M}
          className="viz-threshold-min"
        />
        <line
          x1={M}
          y1={H - M - twoFold}
          x2={W - M - twoFold}
          y2={M}
          className="viz-window-edge"
        />
        <line
          x1={M + twoFold}
          y1={H - M}
          x2={W - M}
          y2={M + twoFold}
          className="viz-window-edge"
        />
        {points.map((p) => (
          // A point outside the band gets a ring as well as a different fill, so it is not
          // colour alone that marks it (SPEC §11.2).
          <g key={p.id}>
            {p.outside && (
              <circle
                cx={x(p.observed)}
                cy={y(p.predicted)}
                r={7}
                className="viz-ref"
              />
            )}
            <circle
              cx={x(p.observed)}
              cy={y(p.predicted)}
              r={4}
              className="viz-point"
              data-arm={p.label}
            />
          </g>
        ))}
        <text x={W / 2} y={H - 4} textAnchor="middle" className="viz-tick">
          Observed{unit ? ` (${unit})` : ""}
        </text>
        <text
          x={TITLE_X}
          y={H / 2}
          textAnchor="middle"
          transform={`rotate(-90 ${TITLE_X} ${H / 2})`}
          className="viz-tick"
        >
          Predicted{unit ? ` (${unit})` : ""}
        </text>
      </svg>
      <figcaption className="text-sm text-ink-2">
        {points.length > 0 ? (
          <>
            One point per study arm. The dotted line is perfect agreement and
            the dashed lines are half and double, so a point between them is
            within 2-fold. Both axes are logarithmic, because a fold error is a
            ratio.
            {allBelow &&
              " Every point sits below the dotted line, so the model predicted less exposure than was measured in all of them."}
            {allAbove &&
              " Every point sits above the dotted line, so the model predicted more exposure than was measured in all of them."}
          </>
        ) : (
          <>
            The axes a comparison would be drawn on: the dotted line is perfect
            agreement and the dashed lines are half and double. No study has
            been digitised yet, so there is nothing plotted and no scale on the
            axes.
          </>
        )}
      </figcaption>
    </figure>
  );
}
