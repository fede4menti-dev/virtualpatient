import { Ban, CircleDashed, FlaskConical } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { listDrugs, type DrugInfo } from "../sim/clinicianApi";
import { popPkDrugs } from "../sim/poppkApi";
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
 * One drug model the app can run, whichever engine runs it.
 *
 * The app has two: the whole-body physiology engine, whose drug values are typed in or read
 * from the knowledge base, and the published population models, whose parameters come from
 * one paper each. Both predict blood levels and neither is validated, so both belong in this
 * table: listing only one told the reader the app had one model when it had two
 * (docs/FAULT_LIST.md F-194).
 */
interface ModelRow extends DrugInfo {
  /** Where this model's numbers come from, in the reader's words. */
  engine: string;
}

type Load =
  | { kind: "loading" }
  | { kind: "ready"; drugs: ModelRow[] }
  | { kind: "error"; message: string };

const WHOLE_BODY = "Whole-body physiology and knowledge-base drug values";
const PUBLISHED = "Published population model";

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
                            <a
                              href={`#coverage-note-${noteFor(d.name, r, blocked)}`}
                              className="font-normal text-accent"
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
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  useEffect(() => {
    let live = true;
    // Both engines, asked at once. A server that serves neither is an error; a server that
    // serves one is not, because an older server has no published models to offer and the
    // page should still report on what it does have (F-194).
    void Promise.all([listDrugs(), popPkDrugs()]).then(([whole, published]) => {
      if (!live) return;
      const rows: ModelRow[] = [];
      if (whole.ok)
        rows.push(...whole.data.map((d) => ({ ...d, engine: WHOLE_BODY })));
      if (published.ok)
        rows.push(
          ...published.data.drugs.map((d) => ({
            id: d.drug_id,
            name: d.name,
            routes: d.routes,
            blocked_routes: d.blocked_routes,
            engine: PUBLISHED,
          })),
        );
      setLoad(
        whole.ok || published.ok
          ? { kind: "ready", drugs: rows }
          : { kind: "error", message: whole.message },
      );
    });
    return () => {
      live = false;
    };
  }, []);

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
