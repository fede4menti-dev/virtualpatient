import { Ban, CircleDashed, FlaskConical } from "lucide-react";
import { Link } from "react-router";

import { useModels, type ModelLoad, type ModelRow } from "../sim/models";
import { EmptyState } from "../ui/EmptyState";
import { TableScroller } from "../ui/TableScroller";
import { FoldErrorAxes } from "../components/FoldErrorAxes";
import { Formula, Frac, Var } from "../ui/Formula";
import { formatNumber } from "../ui/format";
import { routeName } from "../ui/routeNames";
import { Loading, Skeleton } from "../ui/Skeleton";

/**
 * Validation dashboard (SPEC §10, §11.3 item 9; brief §8.8). Shows the acceptance rules, every
 * drug model with its validation status, which routes are simulated or blocked, and the
 * predicted-against-observed comparison. No study data have been digitised yet and the server
 * has no validation results endpoint (UB-13), so the page says that plainly instead of showing
 * a chart: no drug is ever shown as validated without results behind it.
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

function Status() {
  return (
    <span
      className="inline-flex items-center gap-1 whitespace-nowrap"
      data-testid="validation-status"
    >
      <CircleDashed aria-hidden="true" className="size-4 shrink-0" />
      Not validated
    </span>
  );
}

function DrugTable({ drugs }: { drugs: ModelRow[] }) {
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
                    <Status />
                  </td>
                  <td className="py-2 pr-4">None yet</td>
                  <td className="py-2 pr-4 text-ink-2">Not available</td>
                  <td className="py-2 pr-2 text-ink-2">Not available</td>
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

export function ValidationPage() {
  const load: Load = useModels();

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
        <strong>No drug model is validated yet.</strong> No observed blood
        levels have been compared with the models, so every result in the app is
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
          <DrugTable drugs={load.drugs} />
          <Coverage drugs={load.drugs} />
        </>
      )}

      <section aria-labelledby="pvo-title" className="space-y-2">
        <h2 id="pvo-title" className="text-xl font-semibold">
          Predicted against observed
        </h2>
        <div className="grid items-start gap-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
          <FoldErrorAxes />
          <EmptyState
            title="No observed data to compare with yet"
            body={
              <>
                Each point will be one published study: the model's prediction
                against what was measured, on log axes with the 2-fold lines
                drawn. Study data must first be digitised from the papers, with
                the exact table or figure recorded. The Doctor screen does
                compare predicted clearance with one published study of healthy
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
      </section>
    </section>
  );
}
