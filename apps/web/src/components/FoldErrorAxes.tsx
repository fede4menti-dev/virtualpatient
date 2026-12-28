/**
 * The empty predicted-against-observed plot: log axes with the identity and 2-fold lines
 * drawn, and no points.
 *
 * The validation page's own subject had no picture at all, only a dashed box, so the page did
 * not show what it is for (docs/FAULT_LIST.md F-094). Nothing here is data: the axes carry no
 * numbers, and the caption says so.
 */
const W = 320;
const H = 320;
const M = 28;
/** Three decades, so a 2-fold band is wide enough to see. */
const DECADES = 3;

function pos(decade: number): number {
  return M + (decade / DECADES) * (W - 2 * M);
}

export function FoldErrorAxes() {
  // log10(2) of a decade, the offset of a 2-fold line from the identity line.
  const twoFold = (Math.log10(2) / DECADES) * (W - 2 * M);
  return (
    <figure className="viz-root" data-testid="pvo-axes">
      {/* Scales down with its column: a fixed 320 px box pushed the page sideways on a phone. */}
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label="Empty plot: predicted against observed on log axes, with the line of perfect agreement and the two-fold lines drawn. No study has been added yet, so there are no points."
        className="block h-auto w-full max-w-80"
      >
        <line x1={M} x2={M} y1={M} y2={H - M} className="viz-axis" />
        <line x1={M} x2={W - M} y1={H - M} y2={H - M} className="viz-axis" />
        {[0, 1, 2, 3].map((d) => (
          <g key={d}>
            <line
              x1={pos(d)}
              x2={pos(d)}
              y1={H - M}
              y2={H - M + 5}
              className="viz-axis"
            />
            <line
              x1={M - 5}
              x2={M}
              y1={H - pos(d)}
              y2={H - pos(d)}
              className="viz-axis"
            />
          </g>
        ))}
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
        <text x={W / 2} y={H - 6} textAnchor="middle" className="viz-tick">
          Observed (log)
        </text>
        <text
          x={10}
          y={H / 2}
          textAnchor="middle"
          transform={`rotate(-90 10 ${H / 2})`}
          className="viz-tick"
        >
          Predicted (log)
        </text>
      </svg>
      <figcaption className="text-sm text-ink-2">
        The axes a comparison would be drawn on: the dotted line is perfect
        agreement and the dashed lines are half and double. No study has been
        digitised yet, so there is nothing plotted and no scale on the axes.
      </figcaption>
    </figure>
  );
}
