import { useRef, useState, type FormEvent } from "react";
import { BandChart } from "../components/BandChart";
import { INTERRUPTED, useInterruptedRun, useKept } from "../shell/keptState";
import { useRanges } from "../shell/useRanges";
import { runDeadline, runTimeoutMessage, runTimeoutMs } from "../sim/runLimit";
import { runPd, type PdRequest, type PdResponse } from "../sim/pdApi";
import { ASSUMPTIONS } from "../ui/assumptions";
import { Num } from "../ui/Field";
import { formatCount, formatNumber, unitsInText } from "../ui/format";
import { inputStamp, StaleBanner } from "../ui/StaleResult";

/**
 * Effect screen (expert): what a concentration curve does, through a PD model typed in here.
 *
 * It is not a drug: no drug in the knowledge base has a sourced pharmacodynamic model, so
 * every number on this screen is the reader's own and every result is grade D. The screen
 * says that in the panel at the top and again under the result, and the server says it in
 * its grade reasons (SPEC rules 1 and 3).
 *
 * The maths is vp_pd's, checked against the closed forms it comes from (A-0034). What this
 * screen adds is the words around it, so a reader can see which model ran and on what.
 */

type Kind = "sigmoid_emax" | "indirect_response";
type Indirect = "I" | "II" | "III" | "IV";

type Field =
  | "dose"
  | "interval"
  | "doses"
  | "horizon"
  | "clMedian"
  | "clCv"
  | "vMedian"
  | "vCv"
  | "kaMedian"
  | "kaCv"
  | "f"
  | "effectUnit"
  | "e0"
  | "emax"
  | "ec50"
  | "hill"
  | "kin"
  | "kout"
  | "maxEffect"
  | "c50"
  | "ke0"
  | "samples"
  | "seed";

type Values = Record<Field, string>;

const EMPTY: Values = {
  dose: "",
  interval: "",
  doses: "",
  horizon: "",
  clMedian: "",
  clCv: "",
  vMedian: "",
  vCv: "",
  kaMedian: "",
  kaCv: "",
  f: "",
  effectUnit: "",
  e0: "",
  emax: "",
  ec50: "",
  hill: "1",
  kin: "",
  kout: "",
  maxEffect: "",
  c50: "",
  ke0: "",
  samples: "500",
  seed: "1",
};

/** Made-up numbers for trying the screen. Not a drug, not from any source. */
const EXAMPLE: Values = {
  dose: "100",
  interval: "12",
  doses: "4",
  horizon: "48",
  clMedian: "5",
  clCv: "30",
  vMedian: "50",
  vCv: "20",
  kaMedian: "1",
  kaCv: "40",
  f: "80",
  effectUnit: "mmHg",
  e0: "120",
  emax: "-40",
  ec50: "1",
  hill: "1",
  kin: "10",
  kout: "0.5",
  maxEffect: "0.8",
  c50: "1",
  ke0: "",
  samples: "500",
  seed: "1",
};

const INDIRECT_MEANING: Record<Indirect, string> = {
  I: "the drug slows the response's production (it falls below its baseline)",
  II: "the drug slows the response's loss (it rises above its baseline)",
  III: "the drug speeds the response's production (it rises above its baseline)",
  IV: "the drug speeds the response's loss (it falls below its baseline)",
};

type Run =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "error"; message: string }
  | { kind: "done"; data: PdResponse };

export function EffectSim() {
  const [route, setRoute] = useKept<"iv_bolus" | "oral">(
    "effect.route",
    "iv_bolus",
  );
  const [kind, setKind] = useKept<Kind>("effect.kind", "sigmoid_emax");
  const [indirect, setIndirect] = useKept<Indirect>("effect.indirect", "I");
  const [lag, setLag] = useKept<boolean>("effect.lag", false);
  const [v, setV] = useKept<Values>("effect.values", EMPTY);
  const ranges = useRanges();
  const [run, setRun] = useKept<Run>("effect.run", { kind: "idle" });
  const abort = useRef<AbortController | null>(null);
  // A run left in flight when the reader switched tabs: no controller came back with
  // it, so it is reported as interrupted rather than left spinning (F-197).
  useInterruptedRun(
    setRun,
    abort,
    (): Run => ({ kind: "error", message: INTERRUPTED }),
  );
  const [ranWith, setRanWith] = useState<string | null>(null);
  const stamp = inputStamp([
    route,
    kind,
    indirect,
    String(lag),
    ...Object.entries(v)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([k, x]) => `${k}=${x}`),
  ]);

  const set = (f: Field) => (e: { target: { value: string } }) =>
    setV((o) => ({ ...o, [f]: e.target.value }));

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const req = toPdRequest({ route, kind, indirect, lag, v });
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
    const out = await runPd(req, ctl.signal);
    deadline.clear();
    if (deadline.timedOut()) {
      setRun({ kind: "error", message: runTimeoutMessage(runTimeoutMs()) });
      return;
    }
    if (ctl.signal.aborted) return;
    setRun(
      out.ok
        ? { kind: "done", data: out.data }
        : { kind: "error", message: out.message },
    );
  };

  const shown = run.kind === "done" ? run.data : null;

  return (
    <div className="space-y-4">
      <div
        role="note"
        data-testid="effect-warning"
        className="vp-notice vp-tone-caution"
        data-urgency="Caution"
      >
        <strong>Every number here is yours, not a drug's.</strong> No medicine
        in this knowledge base has a sourced effect model, so this screen runs
        the effect model you describe and nothing else. Every result is grade D
        and must not inform any treatment.
      </div>

      <form
        onSubmit={onSubmit}
        onKeyDown={(e) => {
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
        aria-label="Effect model inputs"
      >
        <fieldset className="space-y-2">
          <legend className="font-semibold">Route</legend>
          <div className="flex flex-wrap gap-4">
            <label className="flex items-center gap-2">
              <input
                type="radio"
                name="effect-route"
                checked={route === "iv_bolus"}
                onChange={() => setRoute("iv_bolus")}
              />
              IV bolus
            </label>
            <label className="flex items-center gap-2">
              <input
                type="radio"
                name="effect-route"
                checked={route === "oral"}
                onChange={() => setRoute("oral")}
              />
              By mouth (first-order absorption)
            </label>
          </div>
        </fieldset>

        <div className="grid gap-4 md:grid-cols-3">
          <fieldset className="space-y-2">
            <legend className="font-semibold">Regimen</legend>
            <Num
              label="Dose"
              unit="mg"
              value={v.dose}
              onChange={set("dose")}
              hints={ranges.dose}
            />
            <Num
              label="Dosing interval"
              unit="h"
              value={v.interval}
              onChange={set("interval")}
              hints={ranges.dose_interval}
            />
            <Num
              label="Number of doses"
              unit=""
              value={v.doses}
              onChange={set("doses")}
              step="1"
              integer
              hints={ranges.number_of_doses}
            />
            <Num
              label="Simulate up to"
              unit="h"
              value={v.horizon}
              onChange={set("horizon")}
              hints={ranges.horizon}
            />
          </fieldset>
          <fieldset className="space-y-2">
            <legend className="font-semibold">
              How the body handles it (median and spread)
            </legend>
            <Num
              label="Clearance, median"
              unit="L/h"
              value={v.clMedian}
              onChange={set("clMedian")}
              hints={ranges.clearance_l_h}
            />
            <Num
              label="Clearance, spread"
              unit="%"
              value={v.clCv}
              onChange={set("clCv")}
              hints={ranges.cv_percent}
            />
            <Num
              label="Volume, median"
              unit="L"
              value={v.vMedian}
              onChange={set("vMedian")}
              hints={ranges.volume_l}
            />
            <Num
              label="Volume, spread"
              unit="%"
              value={v.vCv}
              onChange={set("vCv")}
              hints={ranges.cv_percent}
            />
            {route === "oral" && (
              <>
                <Num
                  label="Absorption rate, median"
                  unit="1/h"
                  value={v.kaMedian}
                  onChange={set("kaMedian")}
                  hints={ranges.ka_per_h}
                />
                <Num
                  label="Absorption rate, spread"
                  unit="%"
                  value={v.kaCv}
                  onChange={set("kaCv")}
                  hints={ranges.cv_percent}
                />
                <Num
                  label="Bioavailability"
                  unit="%"
                  value={v.f}
                  onChange={set("f")}
                  hints={ranges.bioavailability_percent}
                />
              </>
            )}
          </fieldset>
          <fieldset className="space-y-2">
            <legend className="font-semibold">The effect</legend>
            <label className="vp-field">
              <span className="vp-field-label">Which effect model</span>
              <select
                className="vp-input"
                value={kind}
                onChange={(e) => setKind(e.target.value as Kind)}
              >
                <option value="sigmoid_emax">
                  Direct effect (sigmoid Emax)
                </option>
                <option value="indirect_response">
                  Indirect response (turnover)
                </option>
              </select>
            </label>
            <label className="vp-field">
              <span className="vp-field-label">
                What the effect is measured in
              </span>
              <input
                className="vp-input"
                value={v.effectUnit}
                onChange={set("effectUnit")}
                placeholder="mmHg, ng/mL, points"
                maxLength={24}
              />
              <span className="vp-field-help">
                A label, not a conversion: the server never turns this into
                anything else, so the effect is reported in exactly the words
                you write here.
              </span>
            </label>
            {kind === "sigmoid_emax" ? (
              <>
                <Num
                  label="Effect with no drug (E0)"
                  unit={v.effectUnit}
                  value={v.e0}
                  onChange={set("e0")}
                  min="-1000000"
                  /* ranges-ok: in the unit the reader named, which no table can hold */
                  help="Where the effect sits before any dose."
                />
                <Num
                  label="Largest change the drug can make (Emax)"
                  unit={v.effectUnit}
                  value={v.emax}
                  onChange={set("emax")}
                  min="-1000000"
                  /* ranges-ok: in the unit the reader named, which no table can hold */
                  help="Negative for an effect that falls as the level rises, such as a blood pressure."
                />
                <Num
                  label="Concentration for half of it (EC50)"
                  unit="mg/L"
                  value={v.ec50}
                  onChange={set("ec50")}
                  hints={ranges.concentration_mg_l}
                />
                <Num
                  label="Steepness (Hill coefficient)"
                  unit=""
                  value={v.hill}
                  onChange={set("hill")}
                  hints={ranges.hill}
                  help="1 is the plain Emax curve. Above 1 is steeper, below 1 is flatter."
                />
              </>
            ) : (
              <>
                <label className="vp-field">
                  <span className="vp-field-label">Which of the four</span>
                  <select
                    className="vp-input"
                    value={indirect}
                    onChange={(e) => setIndirect(e.target.value as Indirect)}
                  >
                    <option value="I">I: slows production</option>
                    <option value="II">II: slows loss</option>
                    <option value="III">III: speeds production</option>
                    <option value="IV">IV: speeds loss</option>
                  </select>
                  <span className="vp-field-help">
                    {INDIRECT_MEANING[indirect]}.
                  </span>
                </label>
                <Num
                  label="Production rate (kin)"
                  unit={v.effectUnit ? `${v.effectUnit}/h` : "per hour"}
                  value={v.kin}
                  onChange={set("kin")}
                  /* ranges-ok: the reader's own unit per hour, which no table can hold */
                  help="The response is made at this rate and lost at kout, so with no drug it sits at kin / kout."
                />
                <Num
                  label="Loss rate (kout)"
                  unit="1/h"
                  value={v.kout}
                  onChange={set("kout")}
                  hints={ranges.ka_per_h}
                />
                <Num
                  label={
                    indirect === "I" || indirect === "II"
                      ? "Most the drug can block (Imax, 0 to 1)"
                      : "Most the drug can add (Smax)"
                  }
                  unit=""
                  value={v.maxEffect}
                  onChange={set("maxEffect")}
                  hints={ranges.emax_fold}
                />
                <Num
                  label={
                    indirect === "I" || indirect === "II"
                      ? "Concentration for half of it (IC50)"
                      : "Concentration for half of it (SC50)"
                  }
                  unit="mg/L"
                  value={v.c50}
                  onChange={set("c50")}
                  hints={ranges.concentration_mg_l}
                />
              </>
            )}
            <label className="flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-1"
                checked={lag}
                onChange={(e) => setLag(e.target.checked)}
              />
              <span>
                The effect lags behind the blood level (effect compartment)
              </span>
            </label>
            {lag && (
              <Num
                label="How fast the effect site fills (ke0)"
                unit="1/h"
                value={v.ke0}
                onChange={set("ke0")}
                hints={ranges.ka_per_h}
                help="A small ke0 means the effect peaks long after the blood level does."
              />
            )}
          </fieldset>
        </div>

        <div className="grid gap-4 md:grid-cols-3">
          <Num
            label="Simulated patients"
            unit=""
            value={v.samples}
            onChange={set("samples")}
            step="1"
            integer
            hints={ranges.samples}
          />
          <Num
            label="Random seed"
            unit=""
            value={v.seed}
            onChange={set("seed")}
            step="1"
            integer
            hints={ranges.seed}
          />
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="submit"
            className="vp-btn vp-btn-primary"
            disabled={run.kind === "running"}
          >
            {run.kind === "running" ? "Running..." : "Run"}
          </button>
          <button
            type="button"
            className="vp-btn"
            onClick={() => setV(EXAMPLE)}
          >
            Fill with example numbers
          </button>
          <button
            type="button"
            className="vp-btn"
            onClick={() => {
              abort.current?.abort();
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
          className="vp-notice vp-tone-critical"
          data-urgency="Cannot run"
        >
          {unitsInText(run.message)}
        </div>
      )}

      {shown && (
        <section className="space-y-4" aria-label="Effect result">
          <StaleBanner ranWith={ranWith} now={stamp} />
          <p className="text-sm">{unitsInText(shown.effect_explanation)}</p>
          <BandChart
            title={`Effect over time (${shown.effect.unit})`}
            times={shown.times}
            timeUnit="h"
            p05={shown.effect.p05}
            p50={shown.effect.p50}
            p95={shown.effect.p95}
            unit={shown.effect.unit}
            quantity="Effect"
            allowNegative
          />
          <BandChart
            title="Blood level over time"
            times={shown.times}
            timeUnit="h"
            p05={shown.concentration.p05}
            p50={shown.concentration.p50}
            p95={shown.concentration.p95}
            unit={shown.concentration.unit}
          />
          {shown.effect_site && (
            <BandChart
              title="Effect-site level over time"
              times={shown.times}
              timeUnit="h"
              p05={shown.effect_site.p05}
              p50={shown.effect_site.p50}
              p95={shown.effect_site.p95}
              unit={shown.effect_site.unit}
              quantity="Effect-site level"
            />
          )}
          <div
            role="note"
            data-testid="spread-note"
            className="vp-notice vp-tone-info"
            data-urgency="Read this"
          >
            {unitsInText(shown.spread_note)}
          </div>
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
          <p className="text-sm text-ink-2">
            {formatCount(shown.samples)} simulated patients, seed{" "}
            {formatNumber(shown.seed)}. {shown.disclaimer}
          </p>
        </section>
      )}
    </div>
  );
}

/** Everything the form holds, turned into a request or into one sentence saying what is missing. */
export function toPdRequest(form: {
  route: "iv_bolus" | "oral";
  kind: Kind;
  indirect: Indirect;
  lag: boolean;
  v: Values;
}): PdRequest | string {
  const { route, kind, indirect, lag, v } = form;
  const unit = v.effectUnit.trim();
  if (unit === "") return "Say what the effect is measured in.";
  const n = (f: Field, name: string, signed = false): number | string => {
    const x = Number(v[f]);
    if (v[f].trim() === "" || !Number.isFinite(x)) return `${name} is missing.`;
    if (!signed && x < 0) return `${name} cannot be negative.`;
    return x;
  };
  const fields: [Field, string, boolean][] = [
    ["dose", "Dose", false],
    ["interval", "Dosing interval", false],
    ["doses", "Number of doses", false],
    ["horizon", "Simulate up to", false],
    ["clMedian", "Clearance median", false],
    ["clCv", "Clearance spread", false],
    ["vMedian", "Volume median", false],
    ["vCv", "Volume spread", false],
    ["samples", "Simulated patients", false],
    ["seed", "Random seed", false],
  ];
  if (route === "oral") {
    fields.push(
      ["kaMedian", "Absorption rate median", false],
      ["kaCv", "Absorption rate spread", false],
      ["f", "Bioavailability", false],
    );
  }
  if (kind === "sigmoid_emax") {
    fields.push(
      ["e0", "Effect with no drug (E0)", true],
      ["emax", "Largest change the drug can make (Emax)", true],
      ["ec50", "EC50", false],
      ["hill", "Hill coefficient", false],
    );
  } else {
    fields.push(
      ["kin", "Production rate (kin)", false],
      ["kout", "Loss rate (kout)", false],
      [
        "maxEffect",
        indirect === "I" || indirect === "II" ? "Imax" : "Smax",
        false,
      ],
      ["c50", indirect === "I" || indirect === "II" ? "IC50" : "SC50", false],
    );
  }
  if (lag) fields.push(["ke0", "ke0", false]);
  const got: Partial<Record<Field, number>> = {};
  for (const [f, name, signed] of fields) {
    const x = n(f, name, signed);
    if (typeof x === "string") return x;
    got[f] = x;
  }
  const g = got as Record<Field, number>;
  const q = (value: number, u: string) => ({ value, unit: u });
  const pct = (x: number) => q(x / 100, "dimensionless");
  const effect: PdRequest["effect"] =
    kind === "sigmoid_emax"
      ? {
          kind: "sigmoid_emax",
          effect_unit: unit,
          e0: g.e0,
          emax: g.emax,
          ec50: q(g.ec50, "mg/L"),
          hill: q(g.hill, "dimensionless"),
        }
      : {
          kind: "indirect_response",
          indirect_kind: indirect,
          effect_unit: unit,
          kin: g.kin,
          kout: q(g.kout, "1/h"),
          max_effect: q(g.maxEffect, "dimensionless"),
          c50: q(g.c50, "mg/L"),
        };
  if (lag) effect.ke0 = q(g.ke0, "1/h");
  const req: PdRequest = {
    route,
    dose: q(g.dose, "mg"),
    interval: q(g.interval, "h"),
    number_of_doses: g.doses,
    clearance: { median: q(g.clMedian, "L/h"), cv: pct(g.clCv) },
    volume: { median: q(g.vMedian, "L"), cv: pct(g.vCv) },
    horizon: q(g.horizon, "h"),
    samples: g.samples,
    seed: g.seed,
    effect,
  };
  if (route === "oral") {
    req.absorption_rate = { median: q(g.kaMedian, "1/h"), cv: pct(g.kaCv) };
    req.bioavailability = pct(g.f);
  }
  return req;
}
