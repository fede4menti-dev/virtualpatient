import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";

import { routeName } from "../ui/routeNames";

import { BandChart } from "../components/BandChart";
import { useRanges } from "../shell/useRanges";
import { useKept } from "../shell/keptState";
import { forSex } from "../sim/rangesApi";
import { runDeadline, runTimeoutMessage, runTimeoutMs } from "../sim/runLimit";
import {
  popPkDrugs,
  runPopPk,
  type PopPkCatalogue,
  type PopPkDrug,
  type PopPkMetric,
  type PopPkRequest,
  type PopPkResponse,
  type PopPkTarget,
  type SourcedValue,
} from "../sim/poppkApi";
import { ASSUMPTIONS } from "../ui/assumptions";
import { Num } from "../ui/Field";
import type { RangeHint } from "../ui/Field";
import { FieldIssues, issuesSentence, useFieldIssues } from "../ui/fieldIssues";
import {
  formatCount,
  formatNumber,
  formatQuantity,
  formatSpan,
  unitsInText,
} from "../ui/format";
import { inputStamp, StaleBanner } from "../ui/StaleResult";

/**
 * A drug whose numbers come from a published population model, not from a box on this screen.
 *
 * Every other simulate tab asks the user to type pharmacokinetic parameters, which is why
 * they are all grade D with nothing behind them. Here the clinician types only a patient and
 * a regimen: the parameters, their covariate scaling, the between-patient variability, the
 * ranges of patients the model covers and the published exposure target all come from the
 * paper, through the Evidence KB, and each is shown with where it came from (A-0045).
 *
 * What the screen will not do: recommend a dose, answer for a patient outside the study's own
 * covariate ranges, or compare an exposure with a target measured over a different stretch of
 * time. Each refusal says why, in the words of the screen (REQ-105).
 */

type Field =
  | "age"
  | "weight"
  | "creat"
  | "dose"
  | "doses"
  | "interval"
  | "duration"
  | "samples"
  | "seed";

type Values = Record<Field, string>;

const EMPTY: Values = {
  age: "",
  weight: "",
  creat: "",
  dose: "",
  doses: "",
  interval: "",
  duration: "",
  samples: "1000",
  seed: "1",
};

/**
 * One patient to try the screen with. Made up, not a real patient, and not a dose to copy:
 * the numbers are the medians of the study population so the result is easy to check against
 * the paper (Wei et al. 2022, Table 1).
 */
const EXAMPLE: Values = {
  age: "52",
  weight: "70",
  creat: "65",
  dose: "1000",
  doses: "8",
  interval: "12",
  duration: "60",
  samples: "1000",
  seed: "1",
};

type Run =
  | { kind: "idle"; prev?: PopPkResponse }
  | { kind: "running"; prev?: PopPkResponse }
  | { kind: "error"; message: string; prev?: PopPkResponse }
  | { kind: "done"; data: PopPkResponse };

const MINUTES_PER_HOUR = 60;

/**
 * The ranges this screen shows, with any other model's validity range left out.
 *
 * The ranges endpoint serves the validity ranges of the whole-body model behind the doctor
 * screen. Two "This model covers" lines under one box, with different numbers, would be a
 * reader's trap, and only one of them is this screen's model. The reference range stays:
 * what a laboratory calls usual does not depend on which model is running.
 */
function withoutOtherModels(
  hints: readonly RangeHint[] | undefined,
): RangeHint[] {
  return (hints ?? []).filter((h) => h.kind !== "validity");
}

/** The model's own covariate ranges, as validity hints under the matching box. */
function validityHints(drug: PopPkDrug | null, covariate: string): RangeHint[] {
  if (drug === null) return [];
  return drug.covariate_ranges
    .filter((r) => r.covariate === covariate)
    .map((r) => ({
      kind: "validity" as const,
      label: "This model covers",
      low: r.low,
      high: r.high,
      unit: r.unit,
      source: r.source,
    }));
}

function Metric({ metric }: { metric: PopPkMetric }) {
  return (
    <div className="vp-panel space-y-1">
      <h4 className="text-sm font-semibold">{metric.label}</h4>
      <p className="vp-metric-value tabular-nums">
        {formatQuantity(metric.p50, metric.unit)}
      </p>
      <p className="text-sm text-ink-2">
        Middle 90 per cent of the simulated patients:{" "}
        {formatSpan(metric.p05, metric.p95, metric.unit)}
      </p>
      <p className="text-sm">{unitsInText(metric.explanation)}</p>
    </div>
  );
}

function TargetRow({ target }: { target: PopPkTarget }) {
  const share = target.inside_probability;
  return (
    <div className="vp-panel space-y-1">
      <h4 className="text-sm font-semibold">
        Published target: {target.label}
      </h4>
      <p className="tabular-nums">
        {target.low !== null && target.high !== null
          ? formatSpan(target.low, target.high, target.unit)
          : "no window published"}
      </p>
      <p className="text-sm text-ink-2">
        Whose target this is: {target.population}. It is shown beside the result
        and never applied: this app does not choose a dose.
      </p>
      {share === null ? (
        <p className="text-sm">
          Nothing is compared with it here, because the exposure above was not
          measured over the stretch of time this target describes.
        </p>
      ) : (
        <p className="text-sm" data-testid="target-share">
          {formatNumber(share * 100)} per cent of the simulated patients land
          inside this window (
          {formatSpan(
            (target.inside_probability_low ?? 0) * 100,
            (target.inside_probability_high ?? 0) * 100,
            "%",
          )}{" "}
          at 95 per cent confidence). That is a share of simulated patients, not
          a chance that this dose is right for the person in front of you.
        </p>
      )}
    </div>
  );
}

function ValueTable({ values }: { values: SourcedValue[] }) {
  return (
    <table className="vp-table w-full text-sm">
      <caption className="sr-only">
        Every parameter this model used, with where it came from
      </caption>
      <thead>
        <tr>
          <th scope="col">Parameter</th>
          <th scope="col">Value</th>
          <th scope="col">Where it came from</th>
        </tr>
      </thead>
      <tbody>
        {values.map((v) => (
          <tr key={v.key}>
            <th scope="row" className="font-normal">
              {/* The key as the knowledge base holds it, linked to the record itself: a
                  reader who wants to check a number should not have to copy the key into
                  another screen's search box by hand. */}
              <Link
                to={`/evidence?q=${encodeURIComponent(v.key)}`}
                className="font-mono text-xs underline decoration-line-strong underline-offset-4"
              >
                {v.key}
              </Link>
            </th>
            <td className="tabular-nums">{formatQuantity(v.value, v.unit)}</td>
            <td>
              {v.source}
              <span className="block text-ink-2">{v.source_locator}</span>
              {v.note ? (
                <span className="block">{unitsInText(v.note)}</span>
              ) : null}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function PublishedModelSim() {
  const ranges = useRanges();
  const [v, setV] = useKept<Values>("poppk-values", EMPTY);
  const [sex, setSex] = useKept<"female" | "male" | null>("poppk-sex", null);
  const [mannitol, setMannitol] = useKept<boolean | null>(
    "poppk-mannitol",
    null,
  );
  const [catalogue, setCatalogue] = useState<PopPkCatalogue | string | null>(
    null,
  );
  const [run, setRun] = useState<Run>({ kind: "idle" });
  const [ranWith, setRanWith] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => {
    const ctl = new AbortController();
    void popPkDrugs(ctl.signal).then((out) => {
      if (ctl.signal.aborted) return;
      setCatalogue(out.ok ? out.data : out.message);
    });
    return () => ctl.abort();
  }, []);
  useEffect(
    () => () => {
      abort.current?.abort();
    },
    [],
  );

  const drug =
    typeof catalogue === "object" && catalogue !== null
      ? (catalogue.drugs[0] ?? null)
      : null;
  const set = (f: Field) => (e: { target: { value: string } }) =>
    setV({ ...v, [f]: e.target.value });
  const num = (s: string) => Number(s.trim());
  const many = num(v.doses) > 1;
  const stamp = inputStamp([
    sex,
    mannitol === null ? "" : String(mannitol),
    v.age,
    v.weight,
    v.creat,
    v.dose,
    v.doses,
    many ? v.interval : "",
    v.duration,
    v.samples,
    v.seed,
  ]);

  const missing: string[] = [];
  if (sex === null) missing.push("sex");
  if (drug?.needs_mannitol_answer && mannitol === null)
    missing.push("whether mannitol is given with it");
  for (const [f, what] of [
    ["age", "age"],
    ["weight", "body weight"],
    ["creat", "serum creatinine"],
    ["dose", "the dose"],
    ["doses", "the number of doses"],
    ["duration", "the infusion time"],
  ] as const)
    if (v[f].trim() === "") missing.push(what);
  if (many && v.interval.trim() === "") missing.push("the time between doses");

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (drug === null || missing.length > 0) return;
    const req: PopPkRequest = {
      drug_id: drug.drug_id,
      sex: sex ?? "male",
      age: { value: num(v.age), unit: "years" },
      weight: { value: num(v.weight), unit: "kg" },
      creatinine: { value: num(v.creat), unit: "umol/L" },
      dose: { value: num(v.dose), unit: "mg" },
      number_of_doses: Math.round(num(v.doses)),
      infusion_duration: {
        value: num(v.duration) / MINUTES_PER_HOUR,
        unit: "h",
      },
      samples: Math.round(num(v.samples)),
      seed: Math.round(num(v.seed)),
    };
    if (many) req.interval = { value: num(v.interval), unit: "h" };
    if (drug.needs_mannitol_answer && mannitol !== null)
      req.mannitol_co_administered = mannitol;
    abort.current?.abort();
    const ctl = new AbortController();
    abort.current = ctl;
    setRun((r) => ({
      kind: "running",
      prev: r.kind === "done" ? r.data : r.prev,
    }));
    setRanWith(stamp);
    const deadline = runDeadline(ctl);
    const out = await runPopPk(req, ctl.signal);
    deadline.clear();
    if (deadline.timedOut()) {
      setRun((r) => ({
        kind: "error",
        message: runTimeoutMessage(runTimeoutMs()),
        prev: r.kind === "running" ? r.prev : undefined,
      }));
      return;
    }
    if (ctl.signal.aborted) return;
    setRun((r) =>
      out.ok
        ? { kind: "done", data: out.data }
        : {
            kind: "error",
            message: out.message,
            prev: r.kind === "running" ? r.prev : undefined,
          },
    );
  };

  const shown = run.kind === "done" ? run.data : run.prev;
  return (
    <FieldIssues>
      <PublishedModelForm
        catalogue={catalogue}
        drug={drug}
        ranges={ranges}
        sex={sex}
        setSex={setSex}
        mannitol={mannitol}
        setMannitol={setMannitol}
        v={v}
        setV={setV}
        set={set}
        many={many}
        missing={missing}
        submit={submit}
        run={run}
        ranWith={ranWith}
        stamp={stamp}
        shown={shown}
        example={() => {
          setV(EXAMPLE);
          setSex("male");
          setMannitol(false);
        }}
      />
    </FieldIssues>
  );
}

interface FormProps {
  catalogue: PopPkCatalogue | string | null;
  drug: PopPkDrug | null;
  ranges: ReturnType<typeof useRanges>;
  sex: "female" | "male" | null;
  setSex: (s: "female" | "male") => void;
  mannitol: boolean | null;
  setMannitol: (b: boolean) => void;
  v: Values;
  setV: (x: Values) => void;
  set: (f: Field) => (e: { target: { value: string } }) => void;
  many: boolean;
  missing: string[];
  submit: (e: FormEvent) => void;
  run: Run;
  ranWith: string | null;
  stamp: string;
  shown: PopPkResponse | undefined;
  example: () => void;
}

function PublishedModelForm(p: FormProps) {
  const issues = useFieldIssues();
  const { drug, v, ranges, shown } = p;
  const busy = p.run.kind === "running";
  return (
    <div className="space-y-4">
      <div
        role="note"
        className="vp-notice vp-tone-info"
        data-urgency="Read first"
        data-testid="poppk-note"
      >
        Decision support only, not a prescription, and not validated for
        clinical use. Every number on this screen comes from one published study
        and nobody has checked the extracted records against the paper yet, so
        every result is grade D.
      </div>

      {p.catalogue === null && (
        <p className="text-sm">Loading the published models…</p>
      )}
      {typeof p.catalogue === "string" && (
        <p role="alert" className="vp-notice vp-tone-critical">
          {p.catalogue}
        </p>
      )}
      {typeof p.catalogue === "object" &&
        p.catalogue !== null &&
        p.catalogue.drugs.length === 0 && (
          <p role="alert" className="vp-notice vp-tone-critical">
            This server has no published drug models loaded, so there is nothing
            to run here.
          </p>
        )}

      {drug !== null && (
        <section className="vp-panel space-y-2" data-testid="poppk-model">
          <h2 className="text-lg font-semibold">{drug.name}</h2>
          <p className="text-sm">{unitsInText(drug.model_note)}</p>
          <p className="text-sm">
            <span className="font-semibold">
              The patients this model was built from:
            </span>{" "}
            {unitsInText(drug.population_note)}
          </p>
          <details className="vp-fold text-sm">
            <summary>Routes this model will not answer for</summary>
            <dl className="mt-2 space-y-2 pl-6">
              {Object.entries(drug.blocked_routes).map(([route, why]) => (
                <div key={route}>
                  <dt className="font-semibold">{routeName(route)}</dt>
                  <dd>{unitsInText(why)}</dd>
                </div>
              ))}
            </dl>
          </details>
          {typeof p.catalogue === "object" && p.catalogue !== null && (
            <details className="vp-fold text-sm">
              <summary>
                Drugs that were read and left out, and why (
                {formatCount(Object.keys(p.catalogue.not_shipped).length)})
              </summary>
              <dl className="mt-2 space-y-2 pl-6">
                {Object.entries(p.catalogue.not_shipped).map(
                  ([family, why]) => (
                    <div key={family}>
                      <dt className="font-semibold">{family}</dt>
                      <dd>{unitsInText(why)}</dd>
                    </div>
                  ),
                )}
              </dl>
            </details>
          )}
        </section>
      )}

      <form onSubmit={p.submit} className="space-y-4" noValidate>
        <fieldset className="space-y-2">
          <legend className="font-semibold">Patient</legend>
          <div className="flex flex-wrap gap-4">
            <span className="vp-field-label">Sex</span>
            {(["female", "male"] as const).map((s) => (
              <label key={s} className="flex items-center gap-2 text-sm">
                <input
                  type="radio"
                  name="poppk-sex"
                  className="h-4 w-4"
                  checked={p.sex === s}
                  onChange={() => p.setSex(s)}
                />
                {s === "female" ? "Female" : "Male"}
              </label>
            ))}
          </div>
          <Num
            label="Age"
            positive
            unit="years"
            value={v.age}
            hints={[
              ...withoutOtherModels(ranges.age),
              ...validityHints(drug, "age"),
            ]}
            onChange={p.set("age")}
          />
          <Num
            label="Body weight"
            positive
            unit="kg"
            value={v.weight}
            hints={[
              ...withoutOtherModels(forSex(ranges.weight, p.sex ?? "male")),
              ...validityHints(drug, "weight"),
            ]}
            onChange={p.set("weight")}
          />
          <Num
            label="Serum creatinine"
            positive
            unit="umol/L"
            value={v.creat}
            help="The model works the kidney function out from this, the age and the sex, using the equation printed in the paper the model comes from."
            hints={withoutOtherModels(
              forSex(ranges.serum_creatinine, p.sex ?? "male"),
            )}
            onChange={p.set("creat")}
          />
          {drug?.needs_mannitol_answer && (
            <div className="space-y-1">
              <span className="vp-field-label">
                Is mannitol given with this drug?
              </span>
              <p className="vp-field-help">
                The model multiplies clearance by a published factor when it is.
                There is no default: the app will not assume an answer.
              </p>
              <div className="flex flex-wrap gap-4">
                {[
                  [true, "Yes"],
                  [false, "No"],
                ].map(([value, label]) => (
                  <label
                    key={String(value)}
                    className="flex items-center gap-2 text-sm"
                  >
                    <input
                      type="radio"
                      name="poppk-mannitol"
                      className="h-4 w-4"
                      checked={p.mannitol === value}
                      onChange={() => p.setMannitol(Boolean(value))}
                    />
                    {String(label)}
                  </label>
                ))}
              </div>
            </div>
          )}
          {validityHints(drug, "estimated_gfr").map((h) => (
            <p key={h.label} className="text-sm text-ink-2">
              The kidney function this model covers is{" "}
              {formatSpan(h.low ?? 0, h.high ?? 0, h.unit)}. A patient outside
              it is refused rather than guessed at.
            </p>
          ))}
        </fieldset>

        <fieldset className="space-y-2">
          <legend className="font-semibold">Regimen</legend>
          <p className="text-sm text-ink-2">
            {drug === null
              ? null
              : `This model covers ${drug.routes
                  .map((r) => routeName(r).toLowerCase())
                  .join(", ")} only.`}
          </p>
          <Num
            label="Dose"
            positive
            unit="mg"
            value={v.dose}
            hints={withoutOtherModels(ranges.dose)}
            onChange={p.set("dose")}
          />
          <Num
            label="Infusion time"
            positive
            unit="minutes"
            value={v.duration}
            hints={withoutOtherModels(ranges.infusion_minutes)}
            onChange={p.set("duration")}
          />
          <Num
            label="Number of doses"
            integer
            min="1"
            value={v.doses}
            hints={withoutOtherModels(ranges.number_of_doses)}
            onChange={p.set("doses")}
          />
          {p.many && (
            <Num
              label="Time between doses"
              positive
              unit="h"
              value={v.interval}
              hints={withoutOtherModels(ranges.dose_interval)}
              onChange={p.set("interval")}
            />
          )}
        </fieldset>

        <details className="vp-fold text-sm">
          <summary>Reproducibility</summary>
          <div className="mt-2 space-y-2 pl-6">
            <p>
              The same seed and the same inputs give the same numbers again.
            </p>
            <Num
              label="Simulated patients"
              integer
              min="50"
              max="2000"
              value={v.samples}
              help="How many patients are simulated from the published between-patient variability. The spec asks for at least 1,000."
              onChange={p.set("samples")}
              hints={ranges.samples}
            />
            <Num
              label="Random seed"
              integer
              value={v.seed}
              onChange={p.set("seed")}
              hints={ranges.seed}
            />
          </div>
        </details>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="submit"
            className="vp-btn vp-btn-primary"
            disabled={
              busy || drug === null || p.missing.length > 0 || issues.length > 0
            }
          >
            {busy ? "Running…" : "Run this patient"}
          </button>
          <button type="button" className="vp-btn" onClick={p.example}>
            Fill in an example
          </button>
          {p.missing.length > 0 && (
            <p className="text-sm text-ink-2" data-testid="poppk-missing">
              Still needed: {p.missing.join(", ")}.
            </p>
          )}
          {issues.length > 0 && (
            <p className="text-sm text-ink-2">
              {issuesSentence(issues, "Run this patient")}
            </p>
          )}
        </div>
      </form>

      {p.run.kind === "error" && (
        <p role="alert" className="vp-notice vp-tone-critical">
          {unitsInText(p.run.message)}
        </p>
      )}
      <StaleBanner ranWith={p.ranWith} now={p.stamp} />

      {shown !== undefined && (
        <section className="space-y-4" data-testid="poppk-results">
          <h3 className="text-lg font-semibold">
            Result for this patient, grade {shown.grade}
          </h3>
          <div className="grid gap-3 sm:grid-cols-2">
            {shown.metrics.map((m) => (
              <Metric key={m.metric_id} metric={m} />
            ))}
          </div>
          {shown.targets.map((t) => (
            <TargetRow key={t.target_id} target={t} />
          ))}
          <BandChart
            title="Plasma concentration over time"
            times={shown.times_h}
            timeUnit="h"
            p05={shown.band.p05}
            p50={shown.band.p50}
            p95={shown.band.p95}
            unit={shown.band.unit}
          />
          <section className="space-y-2">
            <h4 className="font-semibold">
              How this patient&rsquo;s parameters were worked out
            </h4>
            <div className="grid gap-3 sm:grid-cols-2">
              {shown.parameters.map((m) => (
                <Metric key={m.metric_id} metric={m} />
              ))}
            </div>
            {shown.derived.map((d) => (
              <div key={d.equation_id} className="vp-panel space-y-1 text-sm">
                <h5 className="font-semibold">
                  {d.quantity_name}: {formatQuantity(d.value, d.unit)}
                </h5>
                <p className="font-mono text-sm">{d.formula}</p>
                <p>{d.citation}</p>
                <p>{unitsInText(d.note)}</p>
              </div>
            ))}
          </section>
          <section className="space-y-2">
            <h4 className="font-semibold">
              Why this result is graded {shown.grade}, and not higher
            </h4>
            <ul className="list-disc space-y-1 pl-6 text-sm">
              {shown.grade_reasons.map((r) => (
                <li key={r.code} title={r.code}>
                  {unitsInText(r.message)}
                </li>
              ))}
            </ul>
          </section>
          <section className="space-y-2">
            <h4 className="font-semibold">Assumptions behind this result</h4>
            <ul className="list-disc space-y-1 pl-6 text-sm">
              {shown.assumptions.map((code) => (
                <li key={code}>
                  <span className="font-semibold">{code}:</span>{" "}
                  {unitsInText(ASSUMPTIONS[code] ?? "not recorded")}
                </li>
              ))}
            </ul>
          </section>
          <details className="vp-fold">
            <summary className="font-semibold">
              Every number this model used ({formatCount(shown.values.length)})
            </summary>
            <div className="mt-2 overflow-x-auto pl-6">
              <ValueTable values={shown.values} />
            </div>
          </details>
          <p className="text-sm text-ink-2">
            {formatCount(shown.samples)} simulated patients, seed{" "}
            {formatNumber(shown.seed)}. {shown.disclaimer}
          </p>
        </section>
      )}
    </div>
  );
}
