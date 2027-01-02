import {
  Ban,
  CircleDashed,
  Droplet,
  FlaskConical,
  TriangleAlert,
} from "lucide-react";
import { Link } from "react-router";

import { useModels, type ModelLoad, type ModelRow } from "../sim/models";
import {
  useValidation,
  type ValidationGroup,
  type ValidationResult,
} from "../sim/validationApi";
import { EmptyState } from "../ui/EmptyState";
import { TableScroller } from "../ui/TableScroller";
import { FoldErrorAxes, type FoldPoint } from "../components/FoldErrorAxes";
import { Formula, Frac, Var } from "../ui/Formula";
import {
  formatCount,
  formatNumber,
  formatUnit,
  unitsInText,
} from "../ui/format";
import { routeName } from "../ui/routeNames";
import { Loading, Skeleton } from "../ui/Skeleton";

/**
 * Validation dashboard (SPEC §10, §11.3 item 9; brief §8.8). Shows the acceptance rules, every
 * drug model with its validation status, which routes are simulated or blocked, and the
 * predicted-against-observed comparison.
 *
 * The comparison is real: midazolam arms from published studies, served by
 * /api/v1/demo/validation, which goes through the same vp_validation.runner.compare as the
 * test that gates CI. The page therefore cannot show a figure the build is not held to. How
 * many arms, on which routes, and how they came out is NOT written here: it is read off the
 * response, because this comment said "three intravenous arms" for weeks after a second route
 * and three more arms were added, and the page's own prose was written from it
 * (docs/FAULT_LIST.md F-230, F-243).
 *
 * It is still not a validated drug. A handful of arms of one drug is a set too small for
 * Q10's 90% within 2-fold to mean what it means at scale, so the grade cap stays at D and
 * this page says so above everything else. What the page must never
 * do is show a drug as validated with nothing behind it, and it must equally never claim
 * nothing has been compared once something has.
 */

/**
 * Acceptance rules, copied from packages/validation/src/vp_validation/acceptance.py (Q10).
 * tools/tests/test_web_acceptance_sync.py fails if the two drift apart.
 */
export const ACCEPTANCE = {
  twoFold: 2,
  fractionWithinTwoFold: 0.9,
  gmfeRegressionTolerance: 0.1,
  reportedBands: [1.25, 1.5, 2],
} as const;

/**
 * The one prediction in this app that has been put beside a published measurement.
 *
 * It is not a validation set: one comparison, of an effect rather than a blood level, read
 * off a separate analysis in the same paper. It is on this page because leaving it off
 * would make the page say nothing had been compared, which stopped being true
 * (apps/api/tests/test_published_pd_validation.py, docs/VALIDATION.md section 2.4).
 * tools/tests/test_web_layer2_sync.py fails if these numbers drift from the test's.
 */
export const ONE_COMPARISON = {
  model: "Mepolizumab, blood eosinophil count",
  what: "proportion of the starting count still there at week 12, 75 mg into a vein every 4 weeks",
  predicted: 0.204,
  observed: 0.14,
  fold: 1.46,
  criterion: 2,
  source: "Pouliquen et al. 2015, its own week-12 dose-response analysis",
} as const;

type Load = ModelLoad;

const pct = (f: number) => `${formatNumber(f * 100)}%`;

function Rules() {
  const a = ACCEPTANCE;
  return (
    <section
      aria-labelledby="rules-title"
      className="space-y-2"
      data-testid="validation-rules"
    >
      <h2 id="rules-title" className="text-xl font-semibold">
        How a drug model passes
      </h2>
      <ul className="max-w-prose list-disc space-y-1 pl-6">
        <li>
          Each prediction is compared with a published observation of the same
          thing (exposure AUC, peak level Cmax) in the same kind of patient:
          <Formula label="fold error equals predicted divided by observed">
            <Var>fold error</Var> ={" "}
            <Frac over={<Var>predicted</Var>} under={<Var>observed</Var>} />
          </Formula>
        </li>
        <li>
          A model passes when at least {pct(a.fractionWithinTwoFold)} of its
          predictions are within {formatNumber(a.twoFold)}-fold of observed
          (between half and double).
        </li>
        <li>
          Overall accuracy is the geometric mean fold error (GMFE). 1 is
          perfect; 2 means off by a factor of 2 on average:
          {/* Written as a logarithm rather than with a stacked exponent: nesting a fraction
              inside a superscript drove the glyphs under the 12 px legibility floor, and this
              form is the same equation (F-094). */}
          <Formula label="log base ten of GMFE equals one over n times the sum of the absolute values of log base ten of each fold error">
            log<sub className="vp-math-small">10</sub>(<Var>GMFE</Var>) ={" "}
            <Frac over="1" under={<Var>n</Var>} /> &sum; |log
            <sub className="vp-math-small">10</sub>(<Var>fold error</Var>)|
          </Formula>
        </li>
        <li>
          {a.reportedBands
            .filter((b) => b !== a.twoFold)
            .map((b) => `${formatNumber(b)}-fold`)
            .join(" and ")}{" "}
          are reported too, but do not decide a pass.
        </li>
        <li>
          The automatic checks fail if any drug's GMFE gets more than{" "}
          {pct(a.gmfeRegressionTolerance)} worse than its stored baseline.
        </li>
        <li>
          A model counts as validated only for the populations, routes and dose
          ranges it was tested in. Anything else is shown as extrapolated.
        </li>
      </ul>
    </section>
  );
}

function Status({ compared = false }: { compared?: boolean }) {
  // Both states say "not validated", because neither drug is. The difference is whether any
  // measurement has been put beside the model at all, which a reader comparing two rows
  // needs to see without reading the GMFE column to work it out.
  return (
    <span
      className="inline-flex items-center gap-1 whitespace-nowrap"
      data-testid="validation-status"
      data-compared={compared}
    >
      <CircleDashed aria-hidden="true" className="size-4 shrink-0" />
      {compared ? "Not validated, partly compared" : "Not validated"}
    </span>
  );
}

function DrugTable({
  drugs,
  validation,
}: {
  drugs: ModelRow[];
  validation: ValidationResult | null;
}) {
  return (
    <section aria-labelledby="drugs-title" className="space-y-2">
      <h2 id="drugs-title" className="text-xl font-semibold">
        Drug models
      </h2>
      {/* A header row with nothing under it read as a table that had failed to load
          (docs/FAULT_LIST.md F-144). */}
      {drugs.length === 0 && (
        <EmptyState
          title="No drug model to report on"
          body="This server has no drug model loaded, so there is nothing to measure against observed data. The drug library comes from the evidence knowledge base."
        />
      )}
      {drugs.length > 0 && (
        <TableScroller label="the GMFE and whether each drug is within 2-fold">
          <table className="w-full text-sm" data-testid="validation-drugs">
            <thead>
              <tr className="border-b border-line-strong text-left">
                <th scope="col" className="py-2 pr-4 pl-2">
                  Drug
                </th>
                <th scope="col" className="py-2 pr-4">
                  Model
                </th>
                <th scope="col" className="py-2 pr-4">
                  Status
                </th>
                <th scope="col" className="py-2 pr-4">
                  Studies compared
                </th>
                <th scope="col" className="py-2 pr-4">
                  GMFE
                </th>
                <th scope="col" className="py-2 pr-2 whitespace-nowrap">
                  Within {formatNumber(ACCEPTANCE.twoFold)}-fold
                </th>
              </tr>
            </thead>
            <tbody>
              {drugs.map((d) => (
                <tr
                  key={d.id}
                  className="border-b border-line"
                  data-drug={d.id}
                >
                  <th
                    scope="row"
                    className="py-2 pr-4 pl-2 text-left font-semibold"
                  >
                    {d.name}
                  </th>
                  <td className="py-2 pr-4 text-ink-2">{d.engine}</td>
                  <td className="py-2 pr-4">
                    <Status compared={validation?.drug === d.id} />
                  </td>
                  {validation && validation.drug === d.id ? (
                    <>
                      <td className="py-2 pr-4 tabular-nums">
                        {/* Not "into a vein": half these arms are oral, and this cell said
                            otherwise for as long as the oral arms have existed (F-230). */}
                        {armsByRoute(validation)}
                      </td>
                      <td className="py-2 pr-4 tabular-nums">
                        {formatNumber(validation.gmfe)}
                      </td>
                      <td className="py-2 pr-2 tabular-nums">
                        {formatCount(
                          validation.arms.filter((a) => a.within_two_fold)
                            .length,
                        )}{" "}
                        of {formatCount(validation.arms.length)}
                      </td>
                    </>
                  ) : (
                    <>
                      <td className="py-2 pr-4">None yet</td>
                      <td className="py-2 pr-4 text-ink-2">Not available</td>
                      <td className="py-2 pr-2 text-ink-2">Not available</td>
                    </>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroller>
      )}
    </section>
  );
}

/** Drug x route: simulated (not validated) or blocked with the reason, icon plus words. */
function Coverage({ drugs }: { drugs: ModelRow[] }) {
  const routes = [
    ...new Set(
      drugs.flatMap((d) => [...d.routes, ...Object.keys(d.blocked_routes)]),
    ),
  ];
  // Why a route is blocked is a sentence or two, and inside a cell it made one row five lines
  // tall with the drug's name stranded at the top (F-094). The cell carries a marker and the
  // reason is read under the table.
  const notes: { mark: number; drug: string; route: string; why: string }[] =
    [];
  const noteFor = (drug: string, route: string, why: string) => {
    const seen = notes.find((n) => n.why === why && n.route === route);
    if (seen) return seen.mark;
    const mark = notes.length + 1;
    notes.push({ mark, drug, route, why });
    return mark;
  };
  return (
    <section aria-labelledby="coverage-title" className="space-y-2">
      <h2 id="coverage-title" className="text-xl font-semibold">
        Coverage by route
      </h2>
      <p className="max-w-prose text-ink-2">
        No population has been tested yet for any route, so every simulated cell
        is untested. Populations (age bands, kidney and liver impairment,
        pregnancy) will get their own columns once studies are compared.
      </p>
      {/* Same as the drug table: nothing under the header read as a loading failure
          (docs/FAULT_LIST.md F-144). */}
      {drugs.length === 0 && (
        <EmptyState
          title="No route to cover"
          body="Coverage is drug by route, and this server has no drug model loaded."
        />
      )}
      {drugs.length > 0 && (
        <TableScroller label="every route">
          <table className="w-full text-sm" data-testid="validation-coverage">
            <thead>
              <tr className="border-b border-line-strong text-left">
                <th scope="col" className="py-2 pr-4 pl-2">
                  Drug
                </th>
                {routes.map((r) => (
                  <th key={r} scope="col" className="py-2 pr-4">
                    {routeName(r)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {drugs.map((d) => (
                <tr key={d.id} className="border-b border-line align-top">
                  <th
                    scope="row"
                    className="py-2 pr-4 pl-2 text-left font-semibold"
                  >
                    {d.name}
                  </th>
                  {routes.map((r) => {
                    const blocked = d.blocked_routes[r];
                    const simulated = d.routes.includes(r);
                    return (
                      <td
                        key={r}
                        className="max-w-[18rem] min-w-[12rem] py-2 pr-4"
                        data-route={r}
                        data-coverage={
                          blocked ? "blocked" : simulated ? "untested" : "none"
                        }
                      >
                        {blocked ? (
                          <span className="inline-flex items-center gap-1 font-semibold">
                            <Ban
                              aria-hidden="true"
                              className="size-4 shrink-0"
                            />
                            Blocked
                            {/* The visible marker leads the accessible name, so the two agree
                              (WCAG 2.5.3 label in name). */}
                            {/* A footnote marker is small text in a dense table, and its
                              target was 17x20. vp-hit gives it 24px of height, and the
                              horizontal padding gives it 24px of width (F-204). */}
                            <a
                              href={`#coverage-note-${noteFor(d.name, r, blocked)}`}
                              className="vp-hit justify-center px-1 font-normal text-accent"
                            >
                              [{noteFor(d.name, r, blocked)}]
                              <span className="sr-only">
                                {" "}
                                why {d.name} is blocked for this route
                              </span>
                            </a>
                          </span>
                        ) : simulated ? (
                          <span className="inline-flex items-center gap-1">
                            <FlaskConical
                              aria-hidden="true"
                              className="size-4 shrink-0"
                            />
                            Simulated, not validated
                          </span>
                        ) : (
                          <span className="text-ink-2">No model</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroller>
      )}
      {notes.length > 0 && (
        <ol
          className="max-w-prose space-y-1 text-sm text-ink-2"
          data-testid="coverage-notes"
        >
          {notes.map((n) => (
            <li key={n.mark} id={`coverage-note-${n.mark}`}>
              [{n.mark}] {n.drug}, {routeName(n.route)}: {n.why}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

/** The real comparison: one row and one point per study arm, with what it is not. */
const GROUP_NAMES: Readonly<Record<string, string>> = {
  intravenous: "Intravenous",
  oral: "Oral",
};

/** How the server names a route group, in the words the rest of the app uses. */
function groupName(group: string): string {
  return GROUP_NAMES[group] ?? group;
}

/** "3 into a vein, 3 by mouth", from the groups the server reports. */
function armsByRoute(result: ValidationResult): string {
  return result.groups
    .map(
      (g) =>
        `${formatCount(g.arms.length)} ${groupName(g.route_group).toLowerCase()}`,
    )
    .join(", ");
}

/**
 * What has actually been compared, in a sentence, derived rather than written down.
 *
 * Every clause of the sentence this replaced had gone stale as arms were added: it named one
 * route when there are two, three arms when there are six, and said "every arm came out within
 * 2-fold" when one oral arm is 2.05-fold and the set as a whole fails the acceptance rule
 * (F-230). A caution notice that overstates how well the model did is the worst place in the
 * app for a number to be wrong, so nothing here is hard-coded.
 */
function comparisonSoFar(result: ValidationResult | null): string {
  if (result === null)
    return "Nothing has been compared with a measured level yet.";
  const within = result.arms.filter((a) => a.within_two_fold).length;
  const total = result.arms.length;
  const how =
    within === total
      ? `all ${formatCount(total)} came out within 2-fold`
      : `${formatCount(within)} of ${formatCount(total)} came out within 2-fold`;
  const rule = result.accepted
    ? "which meets the acceptance rule"
    : "which does not meet the acceptance rule";
  return (
    `Observed exposure has been compared with the model for ${result.drug} ` +
    `(${armsByRoute(result)}), and ${how}, ${rule}.`
  );
}

/** One route group: its verdict, its figures, its plot and its arms. */
function RouteGroup({ group }: { group: ValidationGroup }) {
  const points: FoldPoint[] = group.arms.map((a) => ({
    id: a.arm_id,
    label: a.study,
    observed: a.observed,
    predicted: a.predicted,
    outside: !a.within_two_fold,
  }));
  const unit = formatUnit(group.arms[0]?.unit ?? "");
  const title = `pvo-group-${group.route_group}`;
  return (
    <section
      aria-labelledby={title}
      className="space-y-4"
      data-testid={`pvo-group-${group.route_group}`}
      data-accepted={group.accepted}
    >
      <h3
        id={title}
        className="flex items-baseline gap-3 text-lg font-semibold"
      >
        {groupName(group.route_group)}
        <span
          className={
            group.accepted
              ? "vp-hit rounded-sm bg-accent-soft px-2 text-xs font-semibold text-ink"
              : "vp-hit vp-tone-danger rounded-sm px-2 text-xs font-semibold"
          }
          data-testid={`pvo-badge-${group.route_group}`}
        >
          {group.accepted ? "Meets the rule" : "Does not meet the rule"}
        </span>
      </h3>

      {!group.accepted && (
        <p
          className="vp-notice vp-tone-danger max-w-prose text-sm"
          data-testid={`pvo-verdict-${group.route_group}`}
        >
          <TriangleAlert
            aria-hidden="true"
            className="mr-2 inline size-4 shrink-0"
          />
          {group.verdict}
        </p>
      )}
      {group.accepted && (
        <p
          className="max-w-prose text-sm text-ink-2"
          data-testid={`pvo-verdict-${group.route_group}`}
        >
          {group.verdict}
        </p>
      )}

      <dl
        className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
        data-testid={`pvo-metrics-${group.route_group}`}
      >
        <Metric
          term="Within 2-fold"
          value={`${group.arms.filter((a) => a.within_two_fold).length} of ${formatCount(group.arms.length)}`}
          note={`${pct(group.fraction_within_two_fold)}, against the ${pct(ACCEPTANCE.fractionWithinTwoFold)} required`}
        />
        <Metric
          term="GMFE"
          value={formatNumber(group.gmfe)}
          note={`stored baseline ${formatNumber(group.baseline_gmfe)}; the build fails if it gets ${pct(ACCEPTANCE.gmfeRegressionTolerance)} worse`}
        />
        <Metric
          term="Direction of the error"
          value={
            group.bias === "low"
              ? "All low"
              : group.bias === "high"
                ? "All high"
                : "Mixed"
          }
          note={
            group.bias === "low"
              ? "every prediction under its measurement, which GMFE on its own hides"
              : group.bias === "high"
                ? "every prediction over its measurement"
                : "scattered either side"
          }
        />
      </dl>

      <div className="grid items-start gap-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
        <FoldErrorAxes
          points={points}
          unit={unit}
          testId={`pvo-axes-${group.route_group}`}
        />
        <TableScroller
          label={`each ${groupName(group.route_group).toLowerCase()} study arm, measured against predicted`}
        >
          <table
            className="vp-table w-full text-sm"
            data-testid={`pvo-table-${group.route_group}`}
          >
            <thead>
              <tr className="border-b border-line-strong text-left">
                <th scope="col" className="py-2 pr-4 pl-2">
                  Study
                </th>
                <th scope="col" className="py-2 pr-4">
                  Dose
                </th>
                <th scope="col" className="py-2 pr-4">
                  People
                </th>
                <th scope="col" className="py-2 pr-4">
                  Measured in
                </th>
                <th scope="col" className="py-2 pr-4 text-right">
                  Observed
                </th>
                <th scope="col" className="py-2 pr-4 text-right">
                  Predicted
                </th>
                <th scope="col" className="py-2 pr-2 text-right">
                  Fold error
                </th>
              </tr>
            </thead>
            <tbody>
              {group.arms.map((a) => (
                <tr
                  key={a.arm_id}
                  className="border-b border-line"
                  data-arm={a.arm_id}
                >
                  <th
                    scope="row"
                    className="py-2 pr-4 pl-2 text-left font-semibold"
                  >
                    {a.study}
                  </th>
                  <td className="py-2 pr-4 tabular-nums">
                    {formatNumber(a.dose_mg)} mg
                  </td>
                  <td className="py-2 pr-4 tabular-nums">
                    {formatCount(a.n_subjects)}
                  </td>
                  <td className="py-2 pr-4">
                    {a.matrix === "whole_blood" ? (
                      <span className="inline-flex items-center gap-1">
                        <Droplet
                          aria-hidden="true"
                          className="size-4 shrink-0"
                        />
                        Whole blood
                      </span>
                    ) : (
                      "Plasma"
                    )}
                  </td>
                  <td className="py-2 pr-4 text-right tabular-nums">
                    {formatNumber(a.observed)}
                  </td>
                  <td className="py-2 pr-4 text-right tabular-nums">
                    {formatNumber(a.predicted)}
                  </td>
                  <td className="py-2 pr-2 text-right tabular-nums">
                    {formatNumber(a.fold)}
                    {!a.within_two_fold && " (outside)"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroller>
      </div>
    </section>
  );
}

function Compared({ result }: { result: ValidationResult }) {
  const unit = formatUnit(result.arms[0]?.unit ?? "");
  const failing = result.groups.filter((g) => !g.accepted);
  return (
    <div className="space-y-8" data-testid="pvo-compared">
      <p className="max-w-prose text-sm text-ink-2" data-testid="pvo-per-route">
        <strong>Each route is judged on its own.</strong> Accuracy is per drug,
        per population and per route, so a route that does well cannot speak for
        one that does not. Of the {formatCount(result.groups.length)} routes
        compared here,{" "}
        {failing.length === 0
          ? "all meet the acceptance rule."
          : `${formatCount(failing.length)} does not: ${failing
              .map((g) => groupName(g.route_group).toLowerCase())
              .join(", ")}.`}
      </p>

      {result.groups.map((g) => (
        <RouteGroup key={g.route_group} group={g} />
      ))}

      <dl className="grid gap-4 sm:grid-cols-2" data-testid="pvo-metrics">
        <Metric
          term="Across every route"
          value={`${result.arms.filter((a) => a.within_two_fold).length} of ${formatCount(result.arms.length)}`}
          note={`${pct(result.fraction_within_two_fold)} within 2-fold, GMFE ${formatNumber(result.gmfe)}. A blended figure, kept only so the total is visible; acceptance is decided per route above`}
        />
        <Metric
          term="Spread between studies"
          value={`${formatNumber(result.between_study_spread)}-fold`}
          note="how much the intravenous measurements disagree with each other before the model is involved"
        />
      </dl>

      <p className="max-w-prose text-sm text-ink-2">
        Exposure is {result.measure}, in {unit}. For a linear model this is
        exactly the bioavailable dose divided by clearance, so these test the
        model directly rather than through a numerical integration:
        <Formula label="AUC equals F times dose divided by clearance">
          <Var>AUC</Var> ={" "}
          <Frac
            over={
              <>
                <Var>F</Var> · <Var>dose</Var>
              </>
            }
            under={<Var>CL</Var>}
          />
        </Formula>
        <Var>F</Var> is 1 for a dose into a vein. For one swallowed it is the
        fraction absorbed times the share surviving the gut wall times the share
        surviving the liver, each taken from a measurement rather than fitted to
        the arms below.{" "}
        {/* Prose the server wrote, with the app's spelling for the units inside it: it says
            "creatinine 70 umol/L", which is the wire's ASCII, not what a reader should see
            beside a form labelled µmol/L (F-156, F-230). */}
        {unitsInText(result.reference_body)}
      </p>

      {result.arms.some((a) => a.converted) && (
        <p className="max-w-prose text-sm text-ink-2" data-testid="pvo-matrix">
          <strong>One study did not measure plasma.</strong> Midazolam sits at a
          different concentration in whole blood than in plasma, so for that arm
          the prediction was converted into whole blood before being compared.
          Comparing the two as they stand would have been wrong by exactly that
          ratio, and would have flattered the model.
        </p>
      )}

      <details className="vp-fold" data-testid="pvo-caveats">
        <summary>
          What this comparison is not ({formatCount(result.caveats.length)}{" "}
          points)
        </summary>
        <ul className="max-w-prose list-disc space-y-2 pl-6 pt-2 text-sm">
          {result.caveats.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      </details>

      <details className="vp-fold" data-testid="pvo-excluded">
        <summary>
          What was left out, and why ({formatCount(result.excluded.length)}{" "}
          groups)
        </summary>
        <ul className="max-w-prose list-disc space-y-2 pl-6 pt-2 text-sm">
          {result.excluded.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      </details>
    </div>
  );
}

/** One headline figure with the sentence that stops it being read on its own. */
function Metric({
  term,
  value,
  note,
}: {
  term: string;
  value: string;
  note: string;
}) {
  return (
    <div className="space-y-1">
      <dt className="text-sm text-ink-2">{term}</dt>
      <dd className="space-y-1">
        <span className="vp-metric-value block">{value}</span>
        <span className="block text-sm text-ink-2">{note}</span>
      </dd>
    </div>
  );
}

export function ValidationPage() {
  const load: Load = useModels();
  const validation = useValidation();

  return (
    <section aria-labelledby="page-title" className="space-y-6">
      <div className="space-y-2">
        <h1 id="page-title" className="text-2xl font-semibold tracking-tight">
          Validation
        </h1>
        <p className="max-w-prose text-ink-2">
          How closely the models' predictions match what was measured in real
          patients, and where they have been tested.
        </p>
      </div>

      <p
        role="status"
        className="vp-notice vp-tone-caution max-w-prose"
        data-urgency="Caution"
        data-testid="validation-none"
      >
        <strong>No drug model is validated yet.</strong>{" "}
        {comparisonSoFar(
          validation.kind === "ready" ? validation.result : null,
        )}{" "}
        One drug is not a validated model, so every result in the app is still
        capped at grade D.
      </p>

      <section
        aria-labelledby="one-comparison-title"
        className="space-y-2"
        data-testid="one-comparison"
      >
        <h2 id="one-comparison-title" className="text-xl font-semibold">
          The one comparison there is
        </h2>
        <p className="max-w-prose">
          One prediction has been put beside a published measurement:{" "}
          {ONE_COMPARISON.model}, {ONE_COMPARISON.what}. The model gives{" "}
          {formatNumber(ONE_COMPARISON.predicted)} and the paper reports{" "}
          {formatNumber(ONE_COMPARISON.observed)}, a fold error of{" "}
          {formatNumber(ONE_COMPARISON.fold)}, inside the{" "}
          {formatNumber(ONE_COMPARISON.criterion)}-fold criterion set out below.
          The observation comes from {ONE_COMPARISON.source}, not from the
          time-course model that was fitted, so the two are related but not the
          same analysis.
        </p>
        <p className="max-w-prose text-ink-2">
          One comparison of one effect in one study is not a validation set. No
          geometric mean fold error is reported from it, no drug is marked
          validated by it, and nothing here is a measured blood level. It is
          recorded so this page does not claim that nothing has been checked.
        </p>
      </section>

      <Rules />

      {load.kind === "loading" && (
        <Loading label="Loading drug models">
          <div className="space-y-2">
            <Skeleton className="h-6 w-48" />
            <Skeleton className="h-24 w-full" />
          </div>
        </Loading>
      )}
      {load.kind === "error" && (
        <p
          role="alert"
          className="vp-notice vp-tone-danger"
          data-urgency="Action needed"
        >
          Could not load the drug models: {load.message}
        </p>
      )}
      {load.kind === "ready" && (
        <>
          <DrugTable
            drugs={load.drugs}
            validation={validation.kind === "ready" ? validation.result : null}
          />
          <Coverage drugs={load.drugs} />
        </>
      )}

      <section aria-labelledby="pvo-title" className="space-y-2">
        <h2 id="pvo-title" className="text-xl font-semibold">
          Predicted against observed
        </h2>
        {validation.kind === "loading" && (
          <Loading label="Loading the comparison">
            <div className="space-y-2">
              <Skeleton className="h-6 w-48" />
              <Skeleton className="h-64 w-full" />
            </div>
          </Loading>
        )}
        {validation.kind === "error" && (
          <p
            role="alert"
            className="vp-notice vp-tone-danger"
            data-urgency="Action needed"
          >
            Could not load the comparison: {validation.message}. Nothing on this
            page should be read as a validation result until it loads.
          </p>
        )}
        {validation.kind === "none" && (
          <div className="grid items-start gap-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
            <FoldErrorAxes />
            <EmptyState
              title="This server has no observed data loaded"
              body={
                <>
                  Each point would be one published study: the model's
                  prediction against what was measured, on log axes with the
                  2-fold lines drawn. This build has no observed-data bundle, so
                  there is nothing to plot. The Doctor screen does compare
                  predicted clearance with one published study of healthy
                  adults; that is a cross-check of one number, not a validation.
                </>
              }
              action={
                <Link to="/simulate" className="vp-btn">
                  Open the Doctor screen
                </Link>
              }
            />
          </div>
        )}
        {validation.kind === "ready" && <Compared result={validation.result} />}
      </section>
    </section>
  );
}
