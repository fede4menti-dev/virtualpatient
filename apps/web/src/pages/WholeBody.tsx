import { useRef, useState, type FormEvent } from "react";
import { INTERRUPTED, useInterruptedRun, useKept } from "../shell/keptState";
import { useRanges } from "../shell/useRanges";
import { FieldIssues, issuesSentence, useFieldIssues } from "../ui/fieldIssues";

import { BandChart } from "../components/BandChart";
import {
  runPbpk,
  TISSUES,
  type PbpkRequest,
  type PbpkResponse,
  type Tissue,
} from "../sim/pbpkApi";
import { ErrorBoundary } from "../ui/ErrorBoundary";
import { Num } from "../ui/Field";
import { alsoInMicrogramsPerLitre, formatNumber } from "../ui/format";
import { inputStamp, StaleBanner } from "../ui/StaleResult";

/**
 * Whole-body PBPK demo. The body is the sourced reference adult (organ volumes and blood flows
 * from draft evidence records, nobody has checked them yet); every drug value is typed in by
 * the user. Grade D always (SPEC §9). Nothing here is filled in silently: empty fields are
 * refused, and the example button fills only made-up numbers, labelled as such.
 */

type Field =
  | "age"
  | "gfr"
  | "fu"
  | "bp"
  | "clint"
  | "clintCv"
  | "sec"
  | "reab"
  | "ka"
  | "kaCv"
  | "fa"
  | "fg"
  | "dose"
  | "interval"
  | "doses"
  | "horizon"
  | "lower"
  | "upper"
  | "samples"
  | "seed";

type Values = Record<Field, string> & { kp: Record<Tissue, string> };

const noKp = Object.fromEntries(TISSUES.map((t) => [t, ""])) as Record<
  Tissue,
  string
>;

const EMPTY: Values = {
  age: "",
  gfr: "",
  fu: "",
  bp: "",
  clint: "",
  clintCv: "",
  sec: "",
  reab: "",
  ka: "",
  kaCv: "",
  fa: "",
  fg: "",
  dose: "",
  interval: "",
  doses: "",
  horizon: "",
  lower: "",
  upper: "",
  samples: "300",
  seed: "1",
  kp: noKp,
};

/** Made-up numbers for trying the page. Not a real drug, not from any source. */
const EXAMPLE: Values = {
  age: "45",
  gfr: "100",
  fu: "30",
  bp: "0.8",
  clint: "40",
  clintCv: "30",
  sec: "0",
  reab: "0",
  ka: "1",
  kaCv: "40",
  fa: "90",
  fg: "70",
  dose: "100",
  interval: "12",
  doses: "4",
  horizon: "72",
  lower: "",
  upper: "",
  samples: "300",
  seed: "1",
  kp: {
    lung: "1.5",
    liver: "3",
    gut: "2.5",
    kidney: "3",
    brain: "0.8",
    heart: "2",
    muscle: "1.2",
    adipose: "6",
    skin: "1.5",
    bone: "1",
    gonads: "1",
  },
};

/** The request-size limits the server enforces (vp_api.demo, vp_api.pbpk_demo). The server
 *  serves them as ranges too, so the box shows them; these are for the browser's own check. */
const MAX_DOSES = 200;
const MIN_SAMPLES = 50;
const MAX_SAMPLES = 2000;
const MAX_HORIZON_H = 8760;

const LABEL: Record<Tissue, string> = {
  lung: "Lung",
  liver: "Liver",
  gut: "Gut (GI, pancreas, spleen)",
  kidney: "Kidney",
  brain: "Brain",
  heart: "Heart",
  muscle: "Muscle",
  adipose: "Adipose",
  skin: "Skin",
  bone: "Bone",
  gonads: "Gonads",
};

type Run =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "error"; message: string }
  | { kind: "done"; data: PbpkResponse; request: PbpkRequest };

function WholeBodyForm() {
  const issues = useFieldIssues();
  const ranges = useRanges();
  // Kept across tab switches: see src/shell/keptState.ts.
  const [sex, setSex] = useKept<"female" | "male">("whole.sex", "female");
  const [route, setRoute] = useKept<"iv_bolus" | "oral">(
    "whole.route",
    "iv_bolus",
  );
  const [v, setV] = useKept<Values>("whole.values", EMPTY);
  const [undoKp, setUndoKp] = useKept<Record<Tissue, string> | null>(
    "wholebody.undoKp",
    null,
  );
  const [allKp, setAllKp] = useKept("whole.allKp", "");
  const [run, setRun] = useKept<Run>("whole.run", { kind: "idle" });
  const abort = useRef<AbortController | null>(null);
  // A run left in flight when the reader switched tabs: no controller came back with
  // it, so it is reported as interrupted rather than left spinning (F-197).
  useInterruptedRun(
    setRun,
    abort,
    (): Run => ({ kind: "error", message: INTERRUPTED }),
  );
  // The inputs the shown result came from, so an edited field marks it out of date.
  const [ranWith, setRanWith] = useState<string | null>(null);
  const stamp = inputStamp([
    sex,
    route,
    allKp,
    ...Object.entries(v)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([k, x]) => `${k}=${typeof x === "string" ? x : JSON.stringify(x)}`),
  ]);
  const stale = ranWith !== null && ranWith !== stamp;

  const set = (f: Field) => (e: { target: { value: string } }) =>
    setV((o) => ({ ...o, [f]: e.target.value }));
  const setKp = (t: Tissue) => (e: { target: { value: string } }) =>
    setV((o) => ({ ...o, kp: { ...o.kp, [t]: e.target.value } }));

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const req = toPbpkRequest(sex, route, v);
    if (typeof req === "string") {
      setRun({ kind: "error", message: req });
      return;
    }
    abort.current?.abort();
    const ctl = new AbortController();
    abort.current = ctl;
    setRun({ kind: "running" });
    setRanWith(stamp);
    const out = await runPbpk(req, ctl.signal);
    if (ctl.signal.aborted) return;
    setRun(
      out.ok
        ? { kind: "done", data: out.data, request: req }
        : { kind: "error", message: out.message },
    );
  };

  return (
    <div className="space-y-4">
      <div
        role="note"
        data-testid="pbpk-warning"
        className="vp-notice vp-tone-caution"
        data-urgency="Caution"
      >
        <strong>Whole-body demo.</strong> The body is the reference adult for
        the sex and age you pick, built from published organ sizes and blood
        flows that nobody has checked yet. It is not scaled to any person. Every
        drug value is typed in by you. Results are grade D and must not inform
        any treatment.
      </div>

      <form
        onSubmit={onSubmit}
        onKeyDown={(e) => {
          // A stray Enter used to start a long run from any of the boxes
          // (docs/FAULT_LIST.md F-060). The Run button and Enter on it still work.
          const el = e.target as HTMLElement;
          if (
            e.key === "Enter" &&
            el.tagName === "INPUT" &&
            (el as HTMLInputElement).type !== "submit"
          ) {
            e.preventDefault();
          }
        }}
        className="space-y-4"
        aria-label="Whole-body simulation inputs"
      >
        <div className="grid gap-4 md:grid-cols-3">
          <fieldset className="space-y-2">
            <legend className="font-semibold">Reference body</legend>
            <div className="flex gap-4">
              <label className="flex items-center gap-2">
                <input
                  type="radio"
                  name="sex"
                  checked={sex === "female"}
                  onChange={() => setSex("female")}
                />
                Female
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="radio"
                  name="sex"
                  checked={sex === "male"}
                  onChange={() => setSex("male")}
                />
                Male
              </label>
            </div>
            <Num
              label="Age"
              positive
              unit="years"
              value={v.age}
              hints={ranges.age}
              onChange={set("age")}
            />
            <Num
              label="Glomerular filtration rate"
              unit="mL/min"
              help="Absolute, not normalised to 1.73 m². The doctor screen reports eGFR in mL/min/1.73 m², which is a different number for the same kidney."
              value={v.gfr}
              onChange={set("gfr")}
              hints={ranges.gfr_ml_min}
            />
          </fieldset>
          <fieldset className="space-y-2">
            <legend className="font-semibold">Drug</legend>
            <Num
              label="Fraction unbound in plasma"
              unit="%"
              value={v.fu}
              onChange={set("fu")}
              hints={ranges.fu_percent}
              positive
            />
            <Num
              label="Blood:plasma ratio"
              unit=""
              value={v.bp}
              onChange={set("bp")}
              hints={ranges.blood_plasma_ratio}
              positive
            />
            <Num
              label="Hepatic intrinsic clearance, median"
              unit="L/h"
              value={v.clint}
              onChange={set("clint")}
              hints={ranges.clearance_l_h}
              positive
            />
            <Num
              label="Hepatic intrinsic clearance, variability (CV)"
              unit="%"
              value={v.clintCv}
              onChange={set("clintCv")}
              hints={ranges.cv_percent}
            />
            <Num
              label="Renal secretion clearance"
              unit="L/h"
              value={v.sec}
              onChange={set("sec")}
              hints={ranges.clearance_l_h}
            />
            <Num
              label="Fraction reabsorbed in the kidney"
              unit="%"
              value={v.reab}
              onChange={set("reab")}
              hints={ranges.fraction_percent}
            />
          </fieldset>
          <fieldset className="space-y-2">
            <legend className="font-semibold">Route and regimen</legend>
            <div className="flex gap-4">
              <label className="flex items-center gap-2">
                <input
                  type="radio"
                  name="pbpk-route"
                  checked={route === "iv_bolus"}
                  onChange={() => setRoute("iv_bolus")}
                />
                IV bolus
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="radio"
                  name="pbpk-route"
                  checked={route === "oral"}
                  onChange={() => setRoute("oral")}
                />
                Oral
              </label>
            </div>
            {route === "oral" && (
              <>
                <Num
                  label="Absorption rate, median"
                  unit="1/h"
                  value={v.ka}
                  onChange={set("ka")}
                  hints={ranges.ka_per_h}
                />
                <Num
                  label="Absorption rate, variability (CV)"
                  unit="%"
                  value={v.kaCv}
                  onChange={set("kaCv")}
                  hints={ranges.cv_percent}
                />
                <Num
                  label="Fraction absorbed (Fa)"
                  unit="%"
                  value={v.fa}
                  onChange={set("fa")}
                  hints={ranges.fraction_percent}
                />
                <Num
                  label="Fraction escaping gut wall (Fg)"
                  unit="%"
                  value={v.fg}
                  onChange={set("fg")}
                  hints={ranges.fraction_percent}
                />
              </>
            )}
            <Num
              label="Dose"
              unit="mg"
              value={v.dose}
              onChange={set("dose")}
              hints={ranges.dose}
            />
            <Num
              label="Number of doses"
              unit=""
              value={v.doses}
              onChange={set("doses")}
              step="1"
              integer
              min="1"
              max={String(MAX_DOSES)}
              hints={ranges.number_of_doses}
            />
            {/* Only where it means something: a single dose has nothing between it and the
                next one, and the browser used to block the submit over an empty box the run
                did not need (docs/FAULT_LIST.md F-148). */}
            {Number(v.doses) !== 1 && (
              <Num
                label="Dosing interval"
                unit="h"
                value={v.interval}
                onChange={set("interval")}
                positive
                hints={ranges.dose_interval}
              />
            )}
            <Num
              label="Simulate up to"
              unit="h"
              value={v.horizon}
              onChange={set("horizon")}
              min="1"
              max={String(MAX_HORIZON_H)}
              hints={ranges.horizon}
            />
          </fieldset>
        </div>

        <fieldset className="space-y-2">
          <legend className="font-semibold">
            Tissue:plasma partition coefficients (Kp)
          </legend>
          <p className="text-sm text-ink-2">
            One value per tissue. Kp prediction from drug properties is not
            built yet, so these are yours to enter.
          </p>
          <div className="flex flex-wrap items-end gap-2">
            <Num
              label="Set every tissue to"
              unit=""
              value={allKp}
              onChange={(e) => setAllKp(e.target.value)}
              required={false}
              hints={ranges.kp_ratio}
              positive
            />
            {/* An empty box used to write "" into all eleven tissues, wiping them with no undo
                (docs/FAULT_LIST.md F-061). The button is now off until there is a number, and
                what it overwrote can be put back. */}
            <button
              type="button"
              disabled={!Number.isFinite(Number(allKp)) || allKp.trim() === ""}
              onClick={() => {
                setUndoKp(v.kp);
                setV((o) => ({
                  ...o,
                  kp: Object.fromEntries(
                    TISSUES.map((t) => [t, allKp]),
                  ) as Record<Tissue, string>,
                }));
              }}
              className="vp-btn"
            >
              Apply to all tissues
            </button>
            {undoKp && (
              <button
                type="button"
                className="vp-btn"
                data-testid="undo-kp"
                onClick={() => {
                  setV((o) => ({ ...o, kp: undoKp }));
                  setUndoKp(null);
                }}
              >
                Undo: put the eleven values back
              </button>
            )}
          </div>
          {/* items-end: "Gut (GI, pancreas, spleen)" is the only label that wraps, and without
              this its box sat 20 px below the rest of its row (docs/FAULT_LIST.md F-062). */}
          <div className="grid items-end gap-2 sm:grid-cols-3 lg:grid-cols-6">
            {TISSUES.map((t) => (
              <Num
                key={t}
                label={LABEL[t]}
                unit=""
                value={v.kp[t]}
                onChange={setKp(t)}
                hints={ranges.kp_ratio}
                positive
              />
            ))}
          </div>
        </fieldset>

        <fieldset className="grid gap-4 md:grid-cols-4">
          <legend className="font-semibold">Target (optional) and run</legend>
          <Num
            label="Target lower"
            unit="mg/L"
            help={alsoInMicrogramsPerLitre(v.lower)}
            value={v.lower}
            onChange={set("lower")}
            required={false}
            hints={ranges.concentration_mg_l}
          />
          <Num
            label="Target upper"
            unit="mg/L"
            help={alsoInMicrogramsPerLitre(v.upper)}
            value={v.upper}
            onChange={set("upper")}
            required={false}
            hints={ranges.concentration_mg_l}
          />
          <Num
            label="Simulated patients"
            unit=""
            value={v.samples}
            onChange={set("samples")}
            help="The doctor screen always runs 1,000, as the specification asks. This expert screen starts lower so a run finishes sooner; raise it to 1,000 to match."
            step="1"
            integer
            min={String(MIN_SAMPLES)}
            max={String(MAX_SAMPLES)}
            hints={ranges.samples}
          />
          {/* A reproducibility control, not a clinical input: it sat in the
              clinician-facing part of the form with no explanation
              (docs/FAULT_LIST.md F-161). */}
          <details className="vp-fold text-sm">
            <summary>Reproducibility</summary>
            <Num
              label="Random seed"
              unit=""
              value={v.seed}
              onChange={set("seed")}
              step="1"
              hints={ranges.seed}
            />
            <p className="text-ink-2">
              The same seed and the same inputs give the same numbers again.
            </p>
          </details>
        </fieldset>

        <div className="flex flex-wrap gap-3">
          <button
            type="submit"
            disabled={run.kind === "running" || issues.length > 0}
            className="vp-btn vp-btn-primary"
          >
            {run.kind === "running"
              ? "Running..."
              : "Run whole-body simulation"}
          </button>
          {run.kind === "running" && (
            <button
              type="button"
              className="vp-btn"
              data-testid="wholebody-stop"
              onClick={() => {
                abort.current?.abort();
                setRun({ kind: "idle" });
              }}
            >
              Stop this run
            </button>
          )}
          {issues.length > 0 && (
            <p
              role="alert"
              className="vp-field-message vp-field-message-blocking"
              data-testid="wholebody-blocked"
            >
              {issuesSentence(issues, "Run whole-body simulation")}
            </p>
          )}
          <button
            type="button"
            onClick={() => setV(EXAMPLE)}
            className="vp-btn"
          >
            Fill in made-up example
          </button>
          <button
            type="button"
            onClick={() => {
              setV(EMPTY);
              setAllKp("");
            }}
            className="vp-btn"
          >
            Clear
          </button>
        </div>
      </form>

      <div aria-live="polite">
        {run.kind === "running" && (
          <p>
            Running {v.samples} simulated patients through the whole body...
          </p>
        )}
        {run.kind === "error" && (
          <p
            role="alert"
            className="vp-notice vp-tone-danger"
            data-urgency="Action needed"
          >
            {run.message}
          </p>
        )}
        <StaleBanner ranWith={ranWith} now={stamp} />
        {run.kind === "done" && (
          <ErrorBoundary
            what="this whole-body result"
            note="Everything you typed is still in the form above."
          >
            <PbpkResults data={run.data} req={run.request} stale={stale} />
          </ErrorBoundary>
        )}
      </div>
    </div>
  );
}

function PbpkResults({
  data,
  req,
  stale,
}: {
  data: PbpkResponse;
  req: PbpkRequest;
  stale: boolean;
}) {
  const [tissue, setTissue] = useState<Tissue>("liver");
  const b = data.body;
  const peak = Math.max(...data.tissues.map((t) => t.median_cmax_mg_per_l));
  const shown = data.tissues.find((t) => t.name === tissue) ?? data.tissues[0]!;
  const [lo, hi] = b.interpolated_between;
  return (
    <div
      className={`space-y-4${stale ? " vp-stale" : ""}`}
      data-testid="pbpk-results"
      data-stale={stale ? "true" : undefined}
    >
      {/* The reasons sit in the same panel as the grade they explain, as sentences: they
          were four lines of bare monospace text each led by a SCREAMING_SNAKE code, which
          read as a fault dump (docs/FAULT_LIST.md F-153). The code stays in the title, for
          a bug report. */}
      <div className="vp-panel space-y-2 p-4">
        <div className="flex flex-wrap items-start gap-4">
          <div data-testid="pbpk-grade" className="vp-grade">
            Confidence grade {data.grade}
          </div>
          <p className="text-sm text-ink-2">
            Why this grade, and not a higher one:
          </p>
        </div>
        <ul className="list-disc space-y-1 pl-6 text-sm">
          {data.grade_reasons.map((r) => (
            <li key={r.code} title={r.code}>
              {r.message}
            </li>
          ))}
        </ul>
      </div>

      <div className="vp-panel p-4 text-sm" data-testid="pbpk-body">
        <p className="font-semibold">
          Reference {b.sex}, {fmt(b.age_years)} years: {fmt(b.body_weight_kg)}{" "}
          kg, {fmt(b.height_cm)} cm
        </p>
        <p>
          {lo === hi
            ? `Values from the ${lo}-year table.`
            : `Interpolated between the ${lo}- and ${hi}-year tables.`}{" "}
          Blood outside organs: arterial {fmt(b.arterial_volume_l)} L, venous{" "}
          {fmt(b.venous_volume_l)} L. {b.record_count} evidence records,{" "}
          {b.all_verified ? "all verified" : "none verified yet"}.
        </p>
        <p className="text-ink-2">Sources: {b.sources.join("; ")}</p>
      </div>

      {data.probability_in_window && (
        <div className="vp-panel p-4">
          <p className="text-lg">
            Probability of staying in the target window:{" "}
            <strong data-testid="pbpk-probability">
              {data.probability_in_window}
            </strong>
          </p>
          <p className="text-sm text-ink-2">
            Measured as the {data.window_definition}.
          </p>
        </div>
      )}

      <BandChart
        title={`Plasma concentration (venous), ${req.route === "oral" ? "oral" : "IV bolus"}, ${data.samples} simulated patients`}
        times={data.times}
        timeUnit={data.times_unit}
        p05={data.plasma.p05}
        p50={data.plasma.p50}
        p95={data.plasma.p95}
        unit={data.plasma.unit}
        targetLower={req.target_lower?.value ?? null}
        targetUpper={req.target_upper?.value ?? null}
        initialLog
      />

      <div>
        <h3 className="font-semibold">
          Whole-body numbers at the median clearance
        </h3>
        <table className="mt-1 text-sm" data-testid="pbpk-derived">
          <thead>
            <tr>
              <th scope="col" className="pr-4 text-left">
                Quantity
              </th>
              <th scope="col" className="pr-4 text-right">
                Value
              </th>
              <th scope="col" className="text-left">
                How calculated
              </th>
            </tr>
          </thead>
          <tbody>
            {data.derived.map((d) => (
              <tr key={d.name}>
                <th scope="row" className="pr-4 text-left font-normal">
                  {d.name}
                </th>
                <td className="pr-4 text-right tabular-nums">
                  {fmt(d.value)} {d.unit === "fraction" ? "" : d.unit}
                </td>
                <td className="font-mono text-xs">{d.formula}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div>
        <h3 className="font-semibold">Tissues</h3>
        <p className="text-sm text-ink-2">
          Peak is the highest point of the median curve in that tissue. Choose a
          tissue to see its curve below.
        </p>
        <div className="overflow-x-auto">
          <table className="mt-1 w-full text-sm" data-testid="pbpk-tissues">
            <thead>
              <tr>
                <th scope="col" className="pr-3 text-left">
                  Tissue
                </th>
                <th scope="col" className="pr-3 text-right">
                  Volume (L)
                </th>
                <th scope="col" className="pr-3 text-right">
                  Blood flow (L/h)
                </th>
                <th scope="col" className="pr-3 text-left">
                  Drains to
                </th>
                <th scope="col" className="pr-3 text-right">
                  Kp
                </th>
                <th scope="col" className="pr-3 text-right">
                  Peak, median (mg/L)
                </th>
                <th scope="col" className="pr-3 text-right">
                  Time of peak (h)
                </th>
                <th scope="col" className="w-40 text-left">
                  Peak, relative
                </th>
              </tr>
            </thead>
            <tbody>
              {data.tissues.map((t) => (
                <tr
                  key={t.name}
                  className={t.name === tissue ? "bg-accent-soft" : ""}
                >
                  <th scope="row" className="pr-3 text-left font-normal">
                    <label className="flex min-h-7 items-center gap-2 py-1">
                      <input
                        type="radio"
                        name="pbpk-tissue"
                        className="h-4 w-4"
                        checked={t.name === tissue}
                        onChange={() => setTissue(t.name)}
                      />
                      {LABEL[t.name]}
                    </label>
                  </th>
                  <td className="pr-3 text-right tabular-nums">
                    {fmt(t.volume_l)}
                  </td>
                  <td className="pr-3 text-right tabular-nums">
                    {t.blood_flow_l_per_h === null
                      ? "whole cardiac output"
                      : fmt(t.blood_flow_l_per_h)}
                  </td>
                  <td className="pr-3">
                    {t.drains_to === "liver"
                      ? "liver (portal vein)"
                      : "venous blood"}
                  </td>
                  <td className="pr-3 text-right tabular-nums">{fmt(t.kp)}</td>
                  <td className="pr-3 text-right tabular-nums">
                    {fmt(t.median_cmax_mg_per_l)}
                  </td>
                  <td className="pr-3 text-right tabular-nums">
                    {fmt(t.median_tmax_h)}
                  </td>
                  <td aria-hidden="true">
                    <div
                      className="h-2 rounded-r-sm bg-ink-2"
                      style={{
                        width: `${peak > 0 ? (100 * t.median_cmax_mg_per_l) / peak : 0}%`,
                      }}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <BandChart
        title={`${LABEL[shown.name]} tissue concentration, ${data.samples} simulated patients`}
        times={data.times}
        timeUnit={data.times_unit}
        p05={shown.curve.p05}
        p50={shown.curve.p50}
        p95={shown.curve.p95}
        unit={shown.curve.unit}
        key={shown.name}
      />

      <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
        <dt>Solver</dt>
        <dd>{data.solver}</dd>
        <dt>Worst numerical error</dt>
        <dd>
          {data.worst_numerical_error.toExponential(1)} (relative to peak drug
          in the body)
        </dd>
        <dt>Reproduce</dt>
        <dd>
          Seed {data.seed}, {data.samples} samples: the same inputs give the
          same result every time.
        </dd>
      </dl>
    </div>
  );
}

function fmt(x: number): string {
  return formatNumber(x);
}

/** Builds the request, or returns a message naming the first problem. Never fills in a value. */
export function toPbpkRequest(
  sex: "female" | "male",
  route: "iv_bolus" | "oral",
  v: Values,
): PbpkRequest | string {
  const num = (raw: string, name: string): number | string => {
    const x = Number(raw);
    if (raw.trim() === "" || !Number.isFinite(x)) return `${name} is missing.`;
    if (x < 0) return `${name} cannot be negative.`;
    return x;
  };
  const fields: [Field, string][] = [
    ["age", "Age"],
    ["gfr", "Glomerular filtration rate"],
    ["fu", "Fraction unbound"],
    ["bp", "Blood:plasma ratio"],
    ["clint", "Hepatic intrinsic clearance median"],
    ["clintCv", "Hepatic intrinsic clearance variability"],
    ["sec", "Renal secretion clearance"],
    ["reab", "Fraction reabsorbed"],
    ["dose", "Dose"],
    ["doses", "Number of doses"],
    ["horizon", "Simulate up to"],
    ["samples", "Simulated patients"],
    ["seed", "Random seed"],
  ];
  // A single dose has nothing between it and the next one, so the interval is neither asked
  // for nor required: the browser used to block the submit and focus an empty box the run
  // did not need (docs/FAULT_LIST.md F-148). The Interactions tab already worked this way.
  if (Number(v.doses) !== 1) fields.push(["interval", "Dosing interval"]);
  if (route === "oral") {
    fields.push(
      ["ka", "Absorption rate median"],
      ["kaCv", "Absorption rate variability"],
      ["fa", "Fraction absorbed"],
      ["fg", "Fraction escaping gut wall"],
    );
  }
  const g: Partial<Record<Field, number>> = {};
  for (const [f, name] of fields) {
    const x = num(v[f], name);
    if (typeof x === "string") return x;
    g[f] = x;
  }
  const kp: Partial<Record<Tissue, number>> = {};
  for (const t of TISSUES) {
    const x = num(v.kp[t], `Kp for ${LABEL[t].toLowerCase()}`);
    if (typeof x === "string") return x;
    kp[t] = x;
  }
  const hasLower = v.lower.trim() !== "";
  const hasUpper = v.upper.trim() !== "";
  if (hasLower !== hasUpper)
    return "Give both target limits, or leave both empty.";
  const n = g as Record<Field, number>;
  const q = (value: number, unit: string) => ({ value, unit });
  const pct = (x: number) => q(x / 100, "dimensionless");
  const req: PbpkRequest = {
    sex,
    age: q(n.age, "year"),
    gfr: q(n.gfr, "mL/min"),
    drug: {
      fu: pct(n.fu),
      blood_plasma_ratio: q(n.bp, "dimensionless"),
      kp: Object.fromEntries(
        TISSUES.map((t) => [t, q(kp[t]!, "dimensionless")]),
      ) as PbpkRequest["drug"]["kp"],
      hepatic_intrinsic_clearance: {
        median: q(n.clint, "L/h"),
        cv: pct(n.clintCv),
      },
      renal_secretion: q(n.sec, "L/h"),
      fraction_reabsorbed: pct(n.reab),
    },
    route,
    dose: q(n.dose, "mg"),
    // Left out for a single dose: the server no longer asks for it, and nothing invents one
    // (docs/FAULT_LIST.md F-148).
    ...(n.interval === undefined ? {} : { interval: q(n.interval, "h") }),
    number_of_doses: n.doses,
    horizon: q(n.horizon, "h"),
    samples: n.samples,
    seed: n.seed,
  };
  if (route === "oral") {
    req.oral = {
      absorption_rate: { median: q(n.ka, "1/h"), cv: pct(n.kaCv) },
      fa: pct(n.fa),
      fg: pct(n.fg),
    };
  }
  if (hasLower && hasUpper) {
    const lo = num(v.lower, "Target lower");
    const hi = num(v.upper, "Target upper");
    if (typeof lo === "string") return lo;
    if (typeof hi === "string") return hi;
    req.target_lower = q(lo, "mg/L");
    req.target_upper = q(hi, "mg/L");
  }
  return req;
}

/**
 * The form, with the registry of refused boxes around it (docs/FAULT_LIST.md F-191).
 *
 * The provider has to sit outside the component that reads the list, so the screen is this
 * wrapper and the form itself is WholeBodyForm.
 */
export function WholeBodySim() {
  return (
    <FieldIssues>
      <WholeBodyForm />
    </FieldIssues>
  );
}
