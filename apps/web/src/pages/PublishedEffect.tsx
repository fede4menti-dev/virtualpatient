import { useEffect, useRef, useState, type FormEvent } from "react";
import { BandChart } from "../components/BandChart";
import { INTERRUPTED, useInterruptedRun, useKept } from "../shell/keptState";
import { useRanges } from "../shell/useRanges";
import { runDeadline, runTimeoutMessage, runTimeoutMs } from "../sim/runLimit";
import {
  loadPublishedPdCatalogue,
  runPublishedPd,
  type Catalogue,
  type CatalogueEntry,
  type PublishedPdRequest,
  type PublishedPdResponse,
} from "../sim/publishedPdApi";
import { ASSUMPTIONS } from "../ui/assumptions";
import { Num, type RangeHint } from "../ui/Field";
import { TableScroller } from "../ui/TableScroller";
import { FieldIssues, issuesSentence, useFieldIssues } from "../ui/fieldIssues";
import {
  formatCount,
  formatNumber,
  formatUnit,
  unitsInText,
} from "../ui/format";
import { routeName } from "../ui/routeNames";
import { inputStamp, StaleBanner } from "../ui/StaleResult";

/**
 * Published effect models: a drug's effect on numbers nobody on this screen typed in.
 *
 * The Effect (expert) tab next door runs on the reader's own parameters, which is why every
 * answer there is grade D. Here there is no parameter to type: a model is chosen, a patient
 * is described, and every number comes from one paper with the table it is printed in. A
 * patient outside that paper's population is refused rather than extrapolated, and the
 * drugs that are NOT here are listed with the reason each was left out, so a reader who
 * expects one can see why it is missing instead of wondering.
 */

type Field =
  | "dose"
  | "interval"
  | "doses"
  | "horizon"
  | "age"
  | "weight"
  | "samples"
  | "seed";

type Values = Record<Field, string>;

const EMPTY: Values = {
  dose: "",
  interval: "",
  doses: "",
  horizon: "",
  age: "",
  weight: "",
  samples: "",
  seed: "",
};

/** The study's own intravenous arm, so "fill in the example" reproduces a published run. */
const EXAMPLE: Values = {
  dose: "75",
  interval: "28",
  doses: "3",
  horizon: "140",
  age: "42",
  weight: "75",
  samples: "1000",
  seed: "11",
};

type Run =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "error"; message: string }
  | { kind: "done"; data: PublishedPdResponse };

const DAYS_IN_HOURS = 24;

export function PublishedEffect() {
  // The fields report what they are refusing to the form around them, so the run can be held
  // back and the boxes named rather than the button doing nothing (F-191).
  return (
    <FieldIssues>
      <PublishedEffectForm />
    </FieldIssues>
  );
}

function PublishedEffectForm() {
  const [v, setV] = useKept<Values>("publishedpd.values", EMPTY);
  const [modelId, setModelId] = useKept<string>("publishedpd.model", "");
  const [route, setRoute] = useKept<string>("publishedpd.route", "");
  const [run, setRun] = useKept<Run>("publishedpd.run", { kind: "idle" });
  const [ranWith, setRanWith] = useKept<string | null>(
    "publishedpd.ranWith",
    null,
  );
  const [catalogue, setCatalogue] = useState<Catalogue | string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const issues = useFieldIssues();
  const ranges = useRanges();
  // A run left in flight when the reader switched tabs: no controller came back with it,
  // so it is reported as interrupted rather than left spinning (F-197).
  useInterruptedRun(
    setRun,
    abort,
    (): Run => ({ kind: "error", message: INTERRUPTED }),
  );

  useEffect(() => {
    const ctl = new AbortController();
    void loadPublishedPdCatalogue(ctl.signal).then((r) => {
      if (ctl.signal.aborted) return;
      setCatalogue(r.ok ? r.data : r.message);
      const first = r.ok ? r.data.models[0] : undefined;
      if (first !== undefined) {
        setModelId((m) => (m === "" ? first.model_id : m));
        setRoute((x) => (x === "" ? (first.routes[0] ?? "") : x));
      }
    });
    return () => ctl.abort();
  }, [setModelId, setRoute]);

  useEffect(() => () => abort.current?.abort(), []);

  const models =
    typeof catalogue === "object" && catalogue !== null ? catalogue.models : [];
  const chosen: CatalogueEntry | undefined = models.find(
    (m) => m.model_id === modelId,
  );
  const set = (f: Field) => (e: { target: { value: string } }) =>
    setV((old) => ({ ...old, [f]: e.target.value }));
  const stamp = inputStamp([...Object.values(v), modelId, route]);

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const refused = issuesSentence(issues, "The run");
    if (refused !== null) {
      setRun({ kind: "error", message: refused });
      return;
    }
    const req = toPublishedPdRequest({ modelId, route, v });
    if (typeof req === "string") {
      setRun({ kind: "error", message: req });
      return;
    }
    abort.current?.abort();
    const ctl = new AbortController();
    abort.current = ctl;
    setRun({ kind: "running" });
    setRanWith(stamp);
    const deadline = runDeadline(ctl);
    void runPublishedPd(req, ctl.signal).then((out) => {
      deadline.clear();
      if (deadline.timedOut()) {
        setRun({ kind: "error", message: runTimeoutMessage(runTimeoutMs()) });
        return;
      }
      if (ctl.signal.aborted) return;
      abort.current = null;
      setRun(
        out.ok
          ? { kind: "done", data: out.data }
          : { kind: "error", message: out.message },
      );
    });
  }

  const shown = run.kind === "done" ? run.data : null;

  return (
    <div className="space-y-6">
      <div
        role="note"
        data-testid="published-warning"
        className="vp-notice vp-tone-info"
        data-urgency="Read this"
      >
        <p>
          Every number here comes from one published study, with the table it is
          printed in beside it. Nothing on this screen is typed in except the
          patient and the schedule. That makes these results better founded than
          the Effect (expert) tab, and still not validated: no prediction from
          any of these models has been checked against a measurement in this
          app.
        </p>
      </div>

      {typeof catalogue === "string" && (
        <div
          role="alert"
          className="vp-notice vp-tone-caution"
          data-urgency="Cannot run"
        >
          {catalogue}
        </div>
      )}

      <form onSubmit={onSubmit} className="space-y-6" noValidate={false}>
        <fieldset className="vp-panel space-y-4">
          <legend className="vp-field-label">Which model</legend>
          <label className="vp-field">
            <span className="vp-field-label">Published model</span>
            <select
              className="vp-input"
              value={modelId}
              onChange={(e) => {
                const id = e.target.value;
                setModelId(id);
                setRoute(
                  models.find((m) => m.model_id === id)?.routes[0] ?? "",
                );
              }}
            >
              {models.length === 0 && <option value="">Loading…</option>}
              {models.map((m) => (
                <option key={m.model_id} value={m.model_id}>
                  {m.name}
                </option>
              ))}
            </select>
          </label>
          {chosen && (
            <>
              <p className="vp-field-help" data-testid="model-note">
                {unitsInText(chosen.model_note)}
              </p>
              <p className="vp-field-help" data-testid="population-note">
                <span className="font-semibold">Fitted to:</span>{" "}
                {unitsInText(chosen.population_note)}
              </p>
              <fieldset className="space-y-2">
                <legend className="vp-field-label">How it is given</legend>
                {chosen.routes.map((r) => (
                  <label key={r} className="flex items-center gap-2 text-sm">
                    <input
                      type="radio"
                      name="published-route"
                      value={r}
                      checked={route === r}
                      onChange={() => setRoute(r)}
                    />
                    {routeName(r)}
                  </label>
                ))}
              </fieldset>
              {Object.keys(chosen.blocked_routes).length > 0 && (
                <details className="vp-fold">
                  <summary>
                    Why the other ways of giving it are not offered
                  </summary>
                  <ul className="list-disc space-y-2 pl-6 text-sm">
                    {Object.entries(chosen.blocked_routes).map(([r, why]) => (
                      <li key={r}>
                        <span className="font-semibold">{routeName(r)}:</span>{" "}
                        {unitsInText(why)}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </>
          )}
        </fieldset>

        <fieldset className="vp-panel space-y-4">
          <legend className="vp-field-label">The patient</legend>
          <Num
            label="Age"
            unit="years"
            value={v.age}
            onChange={set("age")}
            name="age"
            hints={ageHints(chosen)}
          />
          <Num
            label="Weight"
            unit="kg"
            value={v.weight}
            onChange={set("weight")}
            name="weight"
            hints={ranges.weight}
            required={false}
            help="Only used to check the patient is inside the study's population: this model has no weight term."
          />
        </fieldset>

        <fieldset className="vp-panel space-y-4">
          <legend className="vp-field-label">What is given</legend>
          <Num
            label="Dose"
            unit={chosen?.dose_unit ?? "mg"}
            value={v.dose}
            onChange={set("dose")}
            name="dose"
            hints={ranges.dose}
          />
          <Num
            label="Every"
            unit="days"
            value={v.interval}
            onChange={set("interval")}
            name="interval"
            hints={inDays(ranges.dose_interval)}
          />
          <Num
            label="Number of doses"
            value={v.doses}
            onChange={set("doses")}
            name="doses"
            hints={ranges.number_of_doses}
            integer
            min="1"
            max="200"
          />
          <Num
            label="Follow for"
            unit="days"
            value={v.horizon}
            onChange={set("horizon")}
            name="horizon"
            hints={inDays(ranges.horizon)}
            help="Must reach the end of the last dosing interval."
          />
        </fieldset>

        <fieldset className="vp-panel space-y-4">
          <legend className="vp-field-label">How the run is done</legend>
          <Num
            label="Simulated patients"
            value={v.samples}
            onChange={set("samples")}
            name="samples"
            hints={ranges.samples}
            integer
            min="50"
            max="2000"
            help="At least 1,000 for a result to quote (SPEC section 9)."
          />
          <Num
            label="Random seed"
            value={v.seed}
            onChange={set("seed")}
            name="seed"
            hints={ranges.seed}
            integer
            help="The same seed gives the same answer, so a result can be reproduced."
          />
        </fieldset>

        {issues.length > 0 && (
          <p className="text-sm text-ink-2" data-testid="published-blocked">
            {issuesSentence(issues, "The run")}
          </p>
        )}

        <div className="flex flex-wrap gap-3">
          <button
            type="submit"
            disabled={run.kind === "running"}
            className="vp-btn vp-btn-primary"
          >
            {run.kind === "running" ? "Running…" : "Run"}
          </button>
          <button
            type="button"
            className="vp-btn"
            onClick={() => setV(EXAMPLE)}
          >
            Fill in the study&apos;s own arm
          </button>
          <button
            type="button"
            className="vp-btn"
            onClick={() => {
              abort.current?.abort();
              abort.current = null;
              setV(EMPTY);
              setRun({ kind: "idle" });
              setRanWith(null);
            }}
          >
            Clear
          </button>
        </div>
      </form>

      {run.kind === "error" && (
        <div
          role="alert"
          className="vp-notice vp-tone-caution"
          data-urgency="Cannot run"
        >
          {unitsInText(run.message)}
        </div>
      )}

      {shown && (
        <section className="space-y-6" data-testid="published-pd-result">
          <StaleBanner ranWith={ranWith} now={stamp} />
          <h2 className="text-lg font-semibold">{shown.name}</h2>
          <p className="text-sm" data-testid="explanation">
            {unitsInText(shown.explanation)}
          </p>
          <BandChart
            title={`${shown.response_label} over time`}
            times={shown.times.map((t) => t / DAYS_IN_HOURS)}
            timeUnit="days"
            p05={shown.response.p05}
            p50={shown.response.p50}
            p95={shown.response.p95}
            unit={shown.response.unit}
            quantity={shown.response_label}
          />
          <BandChart
            title="Drug level in the blood over time"
            times={shown.times.map((t) => t / DAYS_IN_HOURS)}
            timeUnit="days"
            p05={shown.concentration.p05}
            p50={shown.concentration.p50}
            p95={shown.concentration.p95}
            unit={shown.concentration.unit}
          />
          <div
            role="note"
            data-testid="spread-note"
            className="vp-notice vp-tone-info"
            data-urgency="Read this"
          >
            {unitsInText(shown.spread_note)}
          </div>
          <details className="vp-fold" data-testid="parameters">
            <summary>
              Every number this used, and where it is printed (
              {formatCount(shown.parameters.length)})
            </summary>
            <TableScroller label="where each number is printed and whether it is checked">
              <table className="vp-table">
                <thead>
                  <tr>
                    <th scope="col">Parameter</th>
                    <th scope="col">Value</th>
                    <th scope="col">Where it is printed</th>
                    <th scope="col">Checked by a second person</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.parameters.map((p) => (
                    <tr key={p.key}>
                      <td className="pr-3 font-mono text-xs">{p.key}</td>
                      <td className="vp-metric-value pr-3">
                        {/* formatUnit, not unitsInText: this is a bare unit, not prose, so
                            pint's "yr" reached the screen where the app's rule says "years"
                            (F-229). unitsInText stays on the locator below, which is prose. */}
                        {formatNumber(p.value)} {formatUnit(p.unit)}
                      </td>
                      <td className="text-sm">
                        {unitsInText(p.source_locator)}
                      </td>
                      <td className="text-sm">
                        {p.verified ? "yes" : "not yet"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroller>
            <p className="pt-2 text-sm text-ink-2">
              Source: {shown.parameters[0]?.source ?? "not recorded"}
            </p>
          </details>
          <section className="space-y-2">
            <h3 className="font-semibold">
              Why this result is graded {shown.grade}, and not higher
            </h3>
            <ul className="list-disc space-y-1 pl-6 text-sm">
              {shown.grade_reasons.map((r) => (
                <li key={r.code} title={r.code}>
                  {unitsInText(r.message)}
                </li>
              ))}
            </ul>
          </section>
          <section className="space-y-2">
            <h3 className="font-semibold">Assumptions behind this result</h3>
            <ul className="list-disc space-y-1 pl-6 text-sm">
              {shown.assumptions.map((code) => (
                <li key={code}>
                  <span className="font-semibold">{code}:</span>{" "}
                  {unitsInText(ASSUMPTIONS[code] ?? "not recorded")}
                </li>
              ))}
            </ul>
          </section>
          <p className="text-sm text-ink-2">
            {formatCount(shown.samples)} simulated patients, seed{" "}
            {formatNumber(shown.seed)}. {shown.disclaimer}
          </p>
        </section>
      )}

      {typeof catalogue === "object" &&
        catalogue !== null &&
        catalogue.blocked.length > 0 && (
          <details className="vp-fold" data-testid="blocked-drugs">
            <summary>
              Drugs that are not here, and why (
              {formatCount(catalogue.blocked.length)})
            </summary>
            <ul className="list-disc space-y-3 pl-6 text-sm">
              {catalogue.blocked.map((b) => (
                <li key={b.drug}>
                  <span className="font-semibold">{b.drug}:</span>{" "}
                  {unitsInText(b.why)}
                </li>
              ))}
            </ul>
          </details>
        )}
    </div>
  );
}

const HOURS_IN_DAY = 24;

/**
 * The server's hour-based limit, said in days, because this screen asks for days.
 *
 * The limit itself is the server's and is not changed: only the unit it is read in. The
 * conversion is here and visible rather than inside the field, so a reader comparing the
 * hint with the server's own list can see where the number came from. A screen that quietly
 * showed an hour range beside a box asking for days would be worse than a silent box.
 */
function inDays(hints: readonly RangeHint[] | undefined): RangeHint[] {
  return (hints ?? [])
    .filter((h) => h.unit === "h")
    .map((h) => ({
      ...h,
      unit: "days",
      low:
        h.low === undefined ? undefined : inwards(h.low / HOURS_IN_DAY, "up"),
      high:
        h.high === undefined
          ? undefined
          : inwards(h.high / HOURS_IN_DAY, "down"),
    }));
}

const BOUND_FIGURES = 4; // literal-ok: how many significant figures a converted bound keeps

/**
 * A converted bound, rounded INWARDS so the stated range never promises more than the server
 * allows.
 *
 * The server's floor of 1 hour is 1/24 of a day, which in binary is 0.041666666666666664, and
 * the field prints a sourced bound exactly, on purpose, so that a published band is never
 * quietly rounded. A converted bound is not a published one: it is this screen's own
 * arithmetic, and printing seventeen digits of it claimed a precision the conversion does not
 * have (F-229). Rounding the floor up and the ceiling down keeps the printed range inside the
 * accepted one, so a value the box says it will take is a value the server takes.
 */
function inwards(value: number, towards: "up" | "down"): number {
  if (value === 0) return 0;
  const scale = Math.pow(
    10,
    BOUND_FIGURES - 1 - Math.floor(Math.log10(Math.abs(value))),
  );
  const shifted = value * scale;
  return (towards === "up" ? Math.ceil(shifted) : Math.floor(shifted)) / scale;
}

/**
 * The age range the chosen model was fitted to, as a validity hint under the box.
 *
 * Read out of the model's own population note, which the server builds from the study's
 * table, rather than written here: a number typed into this file would be a second copy of
 * a published range, and the two could drift apart.
 */
function ageHints(model: CatalogueEntry | undefined): RangeHint[] {
  if (!model) return [];
  const m = /(\d+)\s*to\s*(\d+)\s*years old/.exec(model.population_note);
  if (!m) return [];
  return [
    {
      kind: "validity",
      label: "Patients this model was fitted to",
      low: Number(m[1]),
      high: Number(m[2]),
      unit: "years",
      source: model.source,
    },
  ];
}

/** Everything the form holds, turned into a request or one sentence saying what is missing. */
export function toPublishedPdRequest(form: {
  modelId: string;
  route: string;
  v: Values;
}): PublishedPdRequest | string {
  const { modelId, route, v } = form;
  if (modelId.trim() === "") return "Choose a published model.";
  if (route.trim() === "") return "Say how the drug is given.";
  const want: [Field, string][] = [
    ["dose", "Dose"],
    ["interval", "Every"],
    ["doses", "Number of doses"],
    ["horizon", "Follow for"],
    ["age", "Age"],
    ["samples", "Simulated patients"],
    ["seed", "Random seed"],
  ];
  const got: Partial<Record<Field, number>> = {};
  for (const [f, name] of want) {
    const x = Number(v[f]);
    if (v[f].trim() === "" || !Number.isFinite(x)) return `${name} is missing.`;
    if (f !== "seed" && x < 0) return `${name} cannot be negative.`;
    got[f] = x;
  }
  const g = got as Record<Field, number>;
  const q = (value: number, unit: string) => ({ value, unit });
  const req: PublishedPdRequest = {
    model_id: modelId,
    route,
    dose: q(g.dose, "mg"),
    interval: q(g.interval, "day"),
    number_of_doses: g.doses,
    horizon: q(g.horizon, "day"),
    age: q(g.age, "year"),
    samples: g.samples,
    seed: g.seed,
  };
  const w = Number(v.weight);
  if (v.weight.trim() !== "") {
    if (!Number.isFinite(w) || w <= 0)
      return "Weight must be a number above zero.";
    req.weight = q(w, "kg");
  }
  return req;
}
