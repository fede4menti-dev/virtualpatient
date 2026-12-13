import { useChartWidth } from "../hooks/useChartWidth";

/**
 * Dose timeline (SPEC §11.3 item 4): every dose of every medicine on one clock, one row per
 * medicine. A bolus is a tick with a dot, a dose by mouth a dot, an infusion a bar as long as
 * it runs. The victim drug's marks use the chart series colour and the other medicines a
 * neutral ink; each row is named in text, so colour never carries identity alone. Each row is
 * an image whose name lists its dose times, and the fold below lists them as a table.
 */

export interface TimelineLine {
  name: string;
  role: "victim" | "other";
  dose: string;
  route: string;
  times: number[];
  infusion_hours: number | null;
}

const LANE_H = 32;
const AXIS_H = 34;
const DOT_R = 4.5;
const MIN_BAR = 3;
const MIN_WIDTH = 160;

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
}: {
  title: string;
  lines: TimelineLine[];
  /** Right edge of the clock in hours; defaults to just past the last dose. */
  end?: number;
  testId?: string;
}) {
  const [ref, width] = useChartWidth<HTMLDivElement>(520, MIN_WIDTH);
  const last = Math.max(0, ...lines.flatMap((l) => l.times.map((t) => t + (l.infusion_hours ?? 0))));
  const span = Math.max(end ?? last * 1.05, last, 1);
  const pad = DOT_R + 2;
  const x = (t: number) => pad + (t / span) * (width - 2 * pad);
  const step = tickStep(span);
  const ticks = Array.from({ length: Math.floor(span / step + 1e-9) + 1 }, (_, i) => +(i * step).toPrecision(12));

  return (
    <figure className="vp-panel space-y-2 p-4" data-testid={testId}>
      <figcaption className="font-semibold">{title}</figcaption>
      <div className="viz-root space-y-1">
        {lines.map((l) => {
          const victim = l.role === "victim";
          const mark = victim ? "var(--viz-series)" : "var(--viz-text-2)";
          return (
            <div
              key={`${l.role}-${l.name}`}
              className="grid items-center gap-x-3 md:grid-cols-[12rem_minmax(0,1fr)]"
              data-testid="timeline-row"
            >
              <p className="min-w-0 break-words leading-tight">
                <span className="font-semibold">{l.name}</span>
                <span className="block text-sm text-[var(--vp-ink-2)]">
                  {victim ? "Victim drug, " : ""}
                  {l.dose} {l.route}
                </span>
              </p>
              <svg
                width={width}
                height={LANE_H}
                viewBox={`0 0 ${width} ${LANE_H}`}
                role="img"
                aria-label={`${l.name}: ${l.dose} ${l.route}, ${when(l.times)}${
                  l.infusion_hours ? `, each over ${hours(l.infusion_hours)}` : ""
                }`}
                className="block max-w-full overflow-visible"
              >
                <line x1={pad} x2={width - pad} y1={LANE_H / 2} y2={LANE_H / 2} className="viz-grid" />
                {l.times.map((t, i) => {
                  const label = `${l.name} ${l.dose} ${l.route} at ${hours(t)}`;
                  if (l.infusion_hours) {
                    const w = Math.max(MIN_BAR, x(t + l.infusion_hours) - x(t));
                    return (
                      <rect key={i} x={x(t)} y={LANE_H / 2 - 5} width={w} height={10} rx={2} fill={mark}>
                        <title>{`${label}, over ${hours(l.infusion_hours)}`}</title>
                      </rect>
                    );
                  }
                  return (
                    <g key={i}>
                      <title>{label}</title>
                      {l.route.startsWith("IV") && (
                        <line x1={x(t)} x2={x(t)} y1={6} y2={LANE_H - 6} stroke={mark} strokeWidth={2} />
                      )}
                      <circle cx={x(t)} cy={LANE_H / 2} r={DOT_R} fill={mark} stroke="var(--viz-surface)" strokeWidth={2} />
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
            <svg width={width} height={AXIS_H} viewBox={`0 0 ${width} ${AXIS_H}`} aria-hidden="true" className="block max-w-full">
              <line x1={pad} x2={width - pad} y1={1} y2={1} className="viz-axis" />
              {ticks.map((t, i) => (
                <g key={t}>
                  <line x1={x(t)} x2={x(t)} y1={1} y2={6} className="viz-axis" />
                  <text
                    x={x(t)}
                    y={21}
                    textAnchor={i === 0 ? "start" : x(t) > width - 24 ? "end" : "middle"}
                    className="viz-tick"
                  >
                    {t.toLocaleString("en-GB")}
                  </text>
                </g>
              ))}
            </svg>
            <p className="text-sm text-[var(--vp-ink-2)]">Hours on the regimen clock (0 h is the first dose of any medicine)</p>
          </div>
        </div>
      </div>
      <details className="vp-fold">
        <summary className="text-sm font-semibold">Show the doses as a table</summary>
        <table className="mt-2 w-full text-sm" data-testid="timeline-table">
          <thead>
            <tr className="text-left">
              <th scope="col" className="py-1 pr-3">Medicine</th>
              <th scope="col" className="py-1 pr-3">Each dose</th>
              <th scope="col" className="py-1">Given at (h)</th>
            </tr>
          </thead>
          <tbody>
            {lines.map((l) => (
              <tr key={`${l.role}-${l.name}`} className="border-t border-[var(--vp-line)] align-top">
                <th scope="row" className="py-1 pr-3 text-left font-semibold">
                  {l.name}
                </th>
                <td className="py-1 pr-3">
                  {l.dose} {l.route}
                  {l.infusion_hours ? ` over ${hours(l.infusion_hours)}` : ""}
                </td>
                <td className="py-1 tabular-nums">{l.times.map((t) => +t.toPrecision(4)).join(", ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
