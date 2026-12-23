import {
  CircleHelp,
  CircleMinus,
  Info,
  OctagonAlert,
  TriangleAlert,
} from "lucide-react";
import { useId, useState, type ReactNode } from "react";

import { ConfidenceBadge, type Grade } from "./ConfidenceBadge";

export type PairSeverity =
  | "critical"
  | "warning"
  | "info"
  | "none-found"
  | "not-assessed";

export interface PairCell {
  a: string;
  b: string;
  severity: PairSeverity;
  /** Plain-language mechanism, e.g. "CYP3A4 inhibition (reversible)". */
  mechanism?: string;
  /** Size of the effect with its range, e.g. "AUC ratio 4.2 (3.4 to 4.4)". */
  magnitude?: string;
  grade?: Grade;
  evidence?: ReactNode;
}

const META: Record<
  PairSeverity,
  { word: string; icon: ReactNode; cls: string }
> = {
  critical: {
    word: "Serious",
    icon: <OctagonAlert aria-hidden="true" size={16} strokeWidth={1.5} />,
    cls: "vp-cell-critical",
  },
  warning: {
    word: "Caution",
    icon: <TriangleAlert aria-hidden="true" size={16} strokeWidth={1.5} />,
    cls: "vp-cell-warning",
  },
  info: {
    word: "Minor",
    icon: <Info aria-hidden="true" size={16} strokeWidth={1.5} />,
    cls: "vp-cell-info",
  },
  "none-found": {
    word: "None found",
    icon: <CircleMinus aria-hidden="true" size={16} strokeWidth={1.5} />,
    cls: "vp-cell-none",
  },
  // Not the same as "none found": nobody has checked this pair, so it is hatched.
  "not-assessed": {
    word: "Not assessed",
    icon: <CircleHelp aria-hidden="true" size={16} strokeWidth={1.5} />,
    cls: "vp-cell-unknown vp-hatched",
  },
};

const key = (a: string, b: string) => [a, b].sort().join("\u0000");

/**
 * Drug by drug grid (brief §4): each cell shows the severity as an icon, a word and a shade,
 * never colour alone, and opens the mechanism, size and evidence below the grid. A pair with
 * no entry is "Not assessed", which is shown differently from "None found".
 */
export function InteractionMatrix({
  title,
  drugs,
  cells,
}: {
  title: string;
  drugs: string[];
  cells: PairCell[];
}) {
  const byPair = new Map(cells.map((c) => [key(c.a, c.b), c]));
  const [sel, setSel] = useState<PairCell | null>(null);
  const titleId = useId();
  const detailId = useId();
  const cell = (a: string, b: string): PairCell =>
    byPair.get(key(a, b)) ?? { a, b, severity: "not-assessed" };
  return (
    <section
      aria-labelledby={titleId}
      className="space-y-3"
      data-testid="ui-interaction-matrix"
    >
      <h3 id={titleId} className="font-semibold">
        {title}
      </h3>
      <div
        className="overflow-x-auto"
        role="region"
        aria-labelledby={titleId}
        tabIndex={0}
      >
        <table className="border-separate border-spacing-1 text-sm">
          <thead>
            <tr>
              <td />
              {drugs.map((d) => (
                <th
                  key={d}
                  scope="col"
                  className="px-2 pb-1 text-left align-bottom font-semibold"
                >
                  {d}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {drugs.map((row, i) => (
              <tr key={row}>
                <th scope="row" className="pr-3 text-left font-semibold">
                  {row}
                </th>
                {drugs.map((col, j) => {
                  if (i === j)
                    return (
                      <td key={col} className="vp-cell vp-cell-self">
                        <span className="sr-only">Same medicine</span>
                      </td>
                    );
                  const c = cell(row, col);
                  const m = META[c.severity];
                  const selected =
                    sel !== null && key(sel.a, sel.b) === key(row, col);
                  return (
                    <td key={col} className="p-0">
                      <button
                        type="button"
                        className={`vp-cell ${m.cls}`}
                        aria-pressed={selected}
                        aria-controls={detailId}
                        aria-label={`${row} with ${col}: ${m.word}${c.mechanism ? `, ${c.mechanism}` : ""}`}
                        onClick={() => setSel(selected ? null : c)}
                        data-testid={`pair-${row}-${col}`}
                      >
                        {m.icon}
                        {m.word}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div id={detailId} aria-live="polite" data-testid="pair-detail">
        {sel ? (
          <div className="vp-panel space-y-1 p-4">
            <p className="flex flex-wrap items-center gap-2 font-semibold">
              {META[sel.severity].icon}
              {sel.a} with {sel.b}: {META[sel.severity].word}
              {sel.grade && <ConfidenceBadge grade={sel.grade} />}
            </p>
            <p>
              {sel.mechanism ??
                (sel.severity === "not-assessed"
                  ? "This pair has not been checked. No result is not the same as no interaction."
                  : "No mechanism recorded.")}
            </p>
            {sel.magnitude && <p className="tabular-nums">{sel.magnitude}</p>}
            {sel.evidence && <div className="text-sm">{sel.evidence}</div>}
          </div>
        ) : (
          <p className="text-sm text-ink-2">
            Select a cell to see the mechanism, size and evidence.
          </p>
        )}
      </div>
    </section>
  );
}
