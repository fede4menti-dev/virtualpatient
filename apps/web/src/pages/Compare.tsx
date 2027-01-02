import { ArrowDown, ArrowUp, Equal } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { BandChart } from "../components/BandChart";
import type { ClinicianRequest, Metric } from "../sim/clinicianApi";
import { isPair, useScenarios, type Scenario } from "../state/scenarios";
import { ConfidenceBadge, type Grade } from "../ui/ConfidenceBadge";
import { ChartSyncProvider } from "../ui/chartSync";
import { EmptyState } from "../ui/EmptyState";
import {
  formatCount,
  formatNumber,
  formatQuantity,
  formatRange,
} from "../ui/format";

export type { Scenario } from "../state/scenarios";

/**
 * What-if comparison (SPEC §11.3 item 6, brief §7.2): scenario A kept from an earlier run,
 * scenario B the latest run. Shows what changed, the results side by side with an overlap
 * verdict, and both charts on one scale, one time axis and one crosshair. It never says which
 * is better: the clinician decides.
 */

const LABELS: [keyof ClinicianRequest, string][] = [
  ["sex", "Sex"],
  ["age", "Age"],
  ["creatinine", "Serum creatinine"],
  ["drug", "Drug"],
  ["route", "Route"],
  ["infusion_duration", "Infusion duration"],
  ["dose", "Dose"],
  ["number_of_doses", "Number of doses"],
  ["interval", "Time between doses"],
  ["tdm", "Measured levels"],
];

function show(v: unknown): string {
  if (v === undefined || v === null) return "not given";
  if (typeof v === "object" && "value" in v && "unit" in v) {
    const q = v as { value: number; unit: string };
    return formatQuantity(q.value, q.unit);
  }
  if (typeof v === "object" && "levels" in v)
    return `${(v as { levels: unknown[] }).levels.length} level(s)`;
  return String(v);
}

/** The request fields that differ between A and B, as readable text. */
export function changes(
  a: ClinicianRequest,
  b: ClinicianRequest,
): { label: string; a: string; b: string }[] {
  return LABELS.flatMap(([k, label]) => {
    const x = show(a[k]);
    const y = show(b[k]);
    return JSON.stringify(a[k] ?? null) === JSON.stringify(b[k] ?? null)
      ? []
      : [{ label, a: x, b: y }];
  });
}

export type Overlap = "overlap" | "higher" | "lower";

/**
 * Where B's 5th to 95th percentile range sits against A's. This compares two ranges of
 * simulated patients; it is not the range of the difference for one patient, which needs
 * paired runs (docs/UI_BACKEND_REQUESTS.md UB-8).
 */
export function overlap(a: Metric, b: Metric): Overlap {
  if (b.p05 > a.p95) return "higher";
  if (b.p95 < a.p05) return "lower";
  return "overlap";
}

const OVERLAP_TEXT: Record<Overlap, string> = {
  overlap: "The two ranges of patients overlap.",
  higher: "The two ranges of patients do not overlap.",
  lower: "The two ranges of patients do not overlap.",
};

/**
 * How B's median compares with A's, as a ratio.
 *
 * The verdict column used to say only where the two 5th-to-95th ranges sat, so a doubled dose
 * that doubled every number read "Ranges overlap" with an equals sign: the one thing that had
 * changed was the one thing the column did not say (docs/FAULT_LIST.md F-098). Spread between
 * patients and the change in the middle are two different facts, and both are now printed.
 *
 * No threshold is applied: a ratio of 1.02 is reported as 1.02, not rounded away into "about
 * the same", because what counts as a meaningful change is the reader's judgement, not this
 * table's.
 */
export function medianChange(
  a: Metric,
  b: Metric,
): { text: string; direction: "up" | "down" | "same" } {
  if (b.p50 === a.p50) return { text: "Same median.", direction: "same" };
  if (a.p50 === 0) {
    // A ratio needs something to divide by: with a median of zero in A, only the difference
    // can be stated.
    return {
      text: `Median ${formatQuantity(b.p50 - a.p50, b.unit)} higher; A's median is 0.`,
      direction: b.p50 > a.p50 ? "up" : "down",
    };
  }
  const ratio = b.p50 / a.p50;
  return ratio > 1
    ? { text: `Median ${formatNumber(ratio)}× higher.`, direction: "up" }
    : { text: `Median ${formatNumber(1 / ratio)}× lower.`, direction: "down" };
}

const ARROW = { up: ArrowUp, down: ArrowDown, same: Equal } as const;

/**
 * What a scenario actually concluded: the numbers its own result screen leads with.
 *
 * A run with measured levels reports the Bayesian update, not the population prediction, and
 * this screen read only the population one. So two scenarios differing only in their measured
 * levels compared as "Same median" while the exposure the app would report for them differed
 * several-fold, which is the entire point of taking a level (docs/FAULT_LIST.md F-236).
 *
 * Whether the numbers were updated is returned too, and shown, because a population prediction
 * and an updated one are different kinds of answer and comparing them without saying so would
 * trade one silent fault for another.
 */
function reported(s: Scenario) {
  const t = s.data.tdm;
  return {
    headline: t ? t.headline_after : s.data.headline,
    plasma: t ? t.plasma_after : s.data.plasma,
    updated: t !== null,
    levels: t ? t.n_levels : 0,
  };
}

function ScenarioCard({ tag, s }: { tag: "A" | "B"; s: Scenario }) {
  return (
    <div
      className="space-y-1 border-l-2 border-line-strong pl-3"
      data-testid={`scenario-${tag}`}
    >
      <p className="font-semibold">
        Scenario {tag}
        {tag === "B" && (
          <span className="font-normal text-ink-2"> (latest run)</span>
        )}
      </p>
      <p className="text-sm">
        {s.data.drug}, {formatQuantity(s.req.dose.value, s.req.dose.unit)} ×{" "}
        {s.req.number_of_doses}
      </p>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <ConfidenceBadge
          grade={s.data.grade as Grade}
          reasons={s.data.grade_reasons.map((r) => r.message)}
          size="sm"
        />
        <span className="tabular-nums">
          {formatCount(s.data.snapshot.samples)} simulated patients
        </span>
        <span className="font-mono text-xs" title="Reproducibility snapshot">
          {s.data.snapshot.snapshot_id.slice(0, 12)}
        </span>
      </div>
    </div>
  );
}

export function CompareView({
  a,
  b,
  onClear,
}: {
  a: Scenario;
  b: Scenario;
  onClear: () => void;
}) {
  const diff = changes(a.req, b.req);
  const ra = reported(a);
  const rb = reported(b);
  const top = Math.max(...ra.plasma.p95, ...rb.plasma.p95);
  const tEnd = Math.max(a.data.times.at(-1) ?? 0, b.data.times.at(-1) ?? 0);
  const names = ra.headline.map((m) => m.name);
  // One log switch for both charts, so they never end up on different scales. Log first: after
  // an IV bolus the first minutes would otherwise flatten the rest of the curve.
  const [log, setLog] = useState(true);
  return (
    <section
      className="vp-panel space-y-4 p-4"
      data-testid="compare"
      aria-labelledby="compare-title"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="compare-title" className="text-xl font-semibold">
          What-if: scenario A against scenario B
        </h2>
        <button type="button" className="vp-btn" onClick={onClear}>
          Clear scenario A
        </button>
      </div>
      <p className="text-sm">
        Side by side for comparison only. The app does not pick between them:
        the clinician decides.
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        <ScenarioCard tag="A" s={a} />
        <ScenarioCard tag="B" s={b} />
      </div>
      {diff.length === 0 ? (
        <p data-testid="compare-same">Nothing differs between A and B.</p>
      ) : (
        <>
          <table className="text-sm" data-testid="compare-changes">
            <caption className="text-left font-semibold">What changed</caption>
            <thead>
              <tr>
                <th scope="col" className="pr-4 text-left">
                  Input
                </th>
                <th scope="col" className="pr-4 text-left">
                  A
                </th>
                <th scope="col" className="text-left">
                  B
                </th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {diff.map((d) => (
                <tr key={d.label} className="border-t border-line">
                  <th scope="row" className="pr-4 text-left font-normal">
                    {d.label}
                  </th>
                  <td className="pr-4">{d.a}</td>
                  <td className="font-semibold">{d.b}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {diff.length > 1 && (
            <p
              role="status"
              className="vp-notice vp-tone-caution"
              data-urgency="Caution"
              data-testid="compare-many"
            >
              A and B differ in {diff.length} inputs, so a change in the results
              cannot be put down to one of them. Change one thing at a time to
              see its effect.
            </p>
          )}
        </>
      )}
      <div className="overflow-x-auto">
        {/* Which kind of answer each column holds. A run with measured levels reports the
            Bayesian update, not the population prediction, and a reader comparing the two
            without being told would be comparing different kinds of thing (F-236). */}
        {(ra.updated || rb.updated) && (
          <p
            role="status"
            className="vp-notice vp-tone-caution"
            data-urgency="Caution"
            data-testid="compare-updated"
          >
            {ra.updated && rb.updated
              ? `Both columns are updated with the patient's measured levels (${formatCount(ra.levels)} in A, ${formatCount(rb.levels)} in B), not the population prediction.`
              : `Column ${ra.updated ? "A" : "B"} is updated with ${formatCount(ra.updated ? ra.levels : rb.levels)} measured level${(ra.updated ? ra.levels : rb.levels) === 1 ? "" : "s"}; column ${ra.updated ? "B" : "A"} is the population prediction, with no level to update it. They are different kinds of answer, so read the difference between them as what the levels say, not as what the inputs changed.`}
          </p>
        )}
        <table className="w-full text-sm" data-testid="compare-metrics">
          <caption className="text-left font-semibold">
            Results (median, 5th to 95th percentile)
          </caption>
          <thead>
            <tr>
              <th scope="col" className="pr-4 text-left">
                Quantity
              </th>
              <th scope="col" className="pr-4 text-left">
                A
              </th>
              <th scope="col" className="pr-4 text-left">
                B
              </th>
              <th scope="col" className="text-left">
                B against A
              </th>
            </tr>
          </thead>
          <tbody className="tabular-nums">
            {names.map((n, i) => {
              const ma = ra.headline[i]!;
              const mb = rb.headline.find((m) => m.name === n);
              const o = mb && mb.unit === ma.unit ? overlap(ma, mb) : null;
              const change =
                mb && mb.unit === ma.unit ? medianChange(ma, mb) : null;
              return (
                <tr
                  key={n}
                  className="border-t border-line"
                  data-overlap={o ?? "none"}
                >
                  <th scope="row" className="pr-4 text-left font-normal">
                    {n}
                  </th>
                  <td className="pr-4">
                    {formatRange(ma.p50, ma.p05, ma.p95, ma.unit)}
                  </td>
                  <td className="pr-4">
                    {mb
                      ? formatRange(mb.p50, mb.p05, mb.p95, mb.unit)
                      : "not available"}
                  </td>
                  <td>
                    {change && o ? (
                      <>
                        <span
                          className={`inline-flex items-center gap-1 ${change.direction === "same" ? "" : "font-semibold"}`}
                          data-testid="median-change"
                        >
                          {(() => {
                            const Icon = ARROW[change.direction];
                            return (
                              <Icon
                                aria-hidden="true"
                                size={16}
                                strokeWidth={1.5}
                              />
                            );
                          })()}
                          {change.text}
                        </span>
                        <span className="block text-sm text-ink-2">
                          {OVERLAP_TEXT[o]}
                        </span>
                      </>
                    ) : (
                      "Cannot compare"
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="text-sm text-ink-2" data-testid="compare-overlap-note">
        "B against A" compares the two ranges of simulated patients. It is not
        the range of the change for one patient, which needs both scenarios run
        on the same simulated patients; that is not available yet.
      </p>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={log}
          onChange={(e) => setLog(e.target.checked)}
          data-testid="compare-log"
        />
        Log scale (both charts)
      </label>
      <ChartSyncProvider>
        <div className="grid gap-4 lg:grid-cols-2">
          {(
            [
              ["A", a, ra],
              ["B", b, rb],
            ] as const
          ).map(([tag, s, r]) => (
            <BandChart
              key={tag}
              title={`Scenario ${tag}: ${s.data.drug} plasma concentration (median and 5th to 95th percentile)${
                r.updated
                  ? `, updated with ${formatCount(r.levels)} measured level${r.levels === 1 ? "" : "s"}`
                  : ""
              }`}
              times={s.data.times}
              timeUnit="h"
              p05={r.plasma.p05}
              p50={r.plasma.p50}
              p95={r.plasma.p95}
              unit="mcg/L"
              yTopAtLeast={top}
              xMaxAtLeast={tEnd}
              log={log}
            />
          ))}
        </div>
      </ChartSyncProvider>
      <p className="text-sm text-ink-2">
        Both charts share one concentration scale, one time axis and one
        crosshair.
      </p>
    </section>
  );
}

/** The Compare screen: the same comparison as on Simulate, or what is missing to make one. */
export function ComparePage() {
  const { a, latest, keepA } = useScenarios();
  const toSimulate = (
    <Link to="/simulate" className="vp-btn vp-btn-primary">
      Go to Simulate
    </Link>
  );
  return (
    <section aria-labelledby="page-title" className="space-y-4">
      <h1 id="page-title" className="text-2xl font-semibold tracking-tight">
        Compare
      </h1>
      <p className="max-w-prose text-ink-2">
        What-if scenarios side by side. Scenarios are kept in this browser tab
        only: reloading the page clears them.
      </p>
      {a && isPair(a, latest) ? (
        <CompareView a={a} b={latest} onClear={() => keepA(null)} />
      ) : a ? (
        <EmptyState
          title="Scenario A is kept; scenario B is missing"
          body="On Simulate, change one thing (dose, timing, kidney function) and press Simulate. The new run becomes scenario B."
          action={toSimulate}
        />
      ) : (
        <EmptyState
          title="No scenarios to compare yet"
          body={
            latest
              ? "Your latest run is ready. On Simulate, press “Keep as scenario A for comparison”, then change one thing and run again."
              : "Run a simulation on Simulate, keep it as scenario A, then change one thing and run again."
          }
          action={toSimulate}
        />
      )}
    </section>
  );
}
