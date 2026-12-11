import { useEffect, useRef, useState, type FormEvent } from "react";

import { BandChart } from "../components/BandChart";
import { listDrugs, type DrugInfo } from "../sim/clinicianApi";
import { runInteraction, type InteractionRequest, type InteractionResponse } from "../sim/interactionApi";
import { Num } from "./WholeBody";

/**
 * Interactions (expert) screen, SPEC §8.3 and §11.3 item 5. The victim is a doctor-screen
 * patient on a sourced drug model; the other medicine and every interaction constant are typed,
 * because no checked perpetrator model is on record yet. Nothing is pre-filled except by the
 * explicit "made-up example" button, whose numbers are labelled as invented.
 */

type Mech = "reversible" | "tdi" | "induction";

const EMPTY = {
  age: "",
  creat: "",
  dose: "",
  doses: "1",
  interval: "",
  start: "",
  pName: "",
  pDose: "",
  pDoses: "",
  pInterval: "",
  cl: "",
  v: "",
  ka: "",
  fu: "",
  ki: "",
  kinact: "",
  kiInact: "",
  emax: "",
  ec50: "",
  enzyme: "",
  kdeg: "",
  fm: "",
};
type Values = typeof EMPTY;

/** Invented numbers that exercise every mechanism. Not any real medicine. */
const EXAMPLE: Values = {
  age: "45",
  creat: "70",
  dose: "2",
  doses: "1",
  interval: "",
  start: "96",
  pName: "Made-up inhibitor",
  pDose: "200",
  pDoses: "10",
  pInterval: "12",
  cl: "10",
  v: "100",
  ka: "1",
  fu: "10",
  ki: "0.01",
  kinact: "1",
  kiInact: "0.05",
  emax: "",
  ec50: "",
  enzyme: "CYP3A (made-up constants)",
  kdeg: "0.03",
  fm: "90",
};

type Run =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "error"; message: string }
  | { kind: "done"; data: InteractionResponse };

const fmt = (x: number) => (Math.abs(x) >= 100 ? x.toFixed(0) : Math.abs(x) >= 1 ? x.toPrecision(3) : x.toPrecision(2));
const q = (value: string, unit: string) => ({ value: Number(value), unit });

export function InteractionSim() {
  const [drugs, setDrugs] = useState<DrugInfo[] | string | null>(null);
  const [drug, setDrug] = useState("");
  const [sex, setSex] = useState<"female" | "male" | null>(null);
  const [mechs, setMechs] = useState<Mech[]>([]);
  const [v, setV] = useState<Values>(EMPTY);
  const [example, setExample] = useState(false);
  const [run, setRun] = useState<Run>({ kind: "idle" });
  const abort = useRef<AbortController | null>(null);

  useEffect(() => {
    void listDrugs().then((o) => setDrugs(o.ok ? o.data : o.message));
  }, []);

  const set = (k: keyof Values) => (e: { target: { value: string } }) => {
    setExample(false);
    setV((o) => ({ ...o, [k]: e.target.value }));
  };
  const toggle = (m: Mech) => setMechs((o) => (o.includes(m) ? o.filter((x) => x !== m) : [...o, m]));

  const fillExample = () => {
    setV(EXAMPLE);
    setSex("female");
    setMechs(["reversible", "tdi"]);
    if (Array.isArray(drugs) && drugs[0]) setDrug(drugs[0].id);
    setExample(true);
  };

  const build = (): InteractionRequest | string => {
    if (sex === null) return "Choose the patient's sex.";
    if (!drug) return "Choose the victim medicine.";
    const need: [keyof Values, string][] = [
      ["age", "age"],
      ["creat", "serum creatinine"],
      ["dose", "victim dose"],
      ["doses", "number of victim doses"],
      ["start", "when the victim drug starts"],
      ["pName", "the other medicine's name"],
      ["pDose", "the other medicine's dose"],
      ["pDoses", "the other medicine's number of doses"],
      ["cl", "CL/F"],
      ["v", "V/F"],
      ["ka", "ka"],
      ["fu", "fu"],
      ["enzyme", "enzyme name"],
      ["kdeg", "enzyme kdeg"],
      ["fm", "fm"],
    ];
    const missing = need.find(([k]) => v[k].trim() === "");
    if (missing) return `Enter ${missing[1]}.`;
    if (Number(v.doses) > 1 && v.interval === "") return "Enter the time between victim doses.";
    if (Number(v.pDoses) > 1 && v.pInterval === "") return "Enter the time between doses of the other medicine.";
    if (mechs.length === 0) return "Tick at least one mechanism.";
    const mech: Partial<InteractionRequest["perpetrator"]> = {};
    if (mechs.includes("reversible")) {
      if (v.ki === "") return "Enter Ki.";
      mech.ki = q(v.ki, "mg/L");
    }
    if (mechs.includes("tdi")) {
      if (v.kinact === "" || v.kiInact === "") return "Enter kinact and KI.";
      mech.kinact = q(v.kinact, "1/h");
      mech.ki_inact = q(v.kiInact, "mg/L");
    }
    if (mechs.includes("induction")) {
      if (v.emax === "" || v.ec50 === "") return "Enter Emax and EC50.";
      mech.emax = q(v.emax, "dimensionless");
      mech.ec50 = q(v.ec50, "mg/L");
    }
    const many = Number(v.doses) > 1;
    const pMany = Number(v.pDoses) > 1;
    return {
      victim: {
        sex,
        age: q(v.age, "year"),
        creatinine: q(v.creat, "umol/L"),
        // The interacting medicine is modelled on this screen, so the checklist item that
        // blocks it on the doctor screen is answered by the screen itself.
        exclusions: [],
        confirmed_none: true,
        drug,
        route: "iv_bolus",
        dose: q(v.dose, "mg"),
        number_of_doses: Number(v.doses),
        ...(many ? { interval: q(v.interval, "h") } : {}),
      },
      victim_start: q(v.start, "h"),
      perpetrator: {
        name: v.pName.trim(),
        dose: q(v.pDose, "mg"),
        number_of_doses: Number(v.pDoses),
        ...(pMany ? { interval: q(v.pInterval, "h") } : {}),
        clearance_over_f: q(v.cl, "L/h"),
        volume_over_f: q(v.v, "L"),
        absorption_rate: q(v.ka, "1/h"),
        fu: q(v.fu, "percent"),
        ...mech,
      },
      enzyme: { name: v.enzyme.trim(), kdeg: q(v.kdeg, "1/h"), fm: q(v.fm, "percent") },
    };
  };

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const req = build();
    if (typeof req === "string") {
      setRun({ kind: "error", message: req });
      return;
    }
    abort.current?.abort();
    const ctl = new AbortController();
    abort.current = ctl;
    setRun({ kind: "running" });
    const out = await runInteraction(req, ctl.signal);
    if (ctl.signal.aborted) return;
    setRun(out.ok ? { kind: "done", data: out.data } : { kind: "error", message: out.message });
  };

  return (
    <div className="space-y-4">
      <div
        role="note"
        data-testid="interaction-warning"
        className="rounded border-2 border-caution p-3 text-caution dark:border-caution-dark dark:text-caution-dark"
      >
        <strong>Expert test bench.</strong> No checked model of any interacting medicine is on record, so you type every
        value for it, including how much of the victim's clearance goes through the enzyme (fm). Results are grade D,
        not validated against any clinical interaction study, and must not inform any treatment.
      </div>

      <form onSubmit={onSubmit} className="space-y-4" aria-label="Interaction inputs">
        <button
          type="button"
          onClick={fillExample}
          className="rounded border border-neutral-500 px-3 py-1"
          data-testid="interaction-example"
        >
          Fill in made-up example
        </button>
        {example && (
          <p className="text-sm text-caution dark:text-caution-dark" data-testid="interaction-example-note">
            Made-up numbers for an invented medicine, to show how the engine behaves. They describe no real drug.
          </p>
        )}

        <div className="grid gap-4 md:grid-cols-3">
          <fieldset className="space-y-2">
            <legend className="font-semibold">Patient and victim medicine</legend>
            <div className="flex gap-4" role="radiogroup" aria-label="Sex">
              {(["female", "male"] as const).map((s) => (
                <label key={s} className="flex min-h-7 items-center gap-2">
                  <input type="radio" name="int-sex" className="h-4 w-4" checked={sex === s} onChange={() => setSex(s)} />
                  {s === "female" ? "Female" : "Male"}
                </label>
              ))}
            </div>
            <Num label="Age (30 to 100)" unit="years" value={v.age} onChange={set("age")} />
            <Num label="Serum creatinine" unit="µmol/L" value={v.creat} onChange={set("creat")} />
            {typeof drugs === "string" && (
              <p role="alert" className="text-sm text-danger dark:text-danger-dark">
                {drugs}
              </p>
            )}
            {Array.isArray(drugs) && (
              <label className="block">
                <span className="block text-sm">Victim drug (intravenous bolus)</span>
                <select
                  value={drug}
                  onChange={(e) => setDrug(e.target.value)}
                  className="mt-1 w-full rounded border border-neutral-500 bg-transparent px-2 py-1"
                  data-testid="int-drug"
                >
                  <option value="">Choose…</option>
                  {drugs.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <Num label="Dose" unit="mg" value={v.dose} onChange={set("dose")} />
            <Num label="Number of doses" unit="" step="1" value={v.doses} onChange={set("doses")} />
            {Number(v.doses) > 1 && <Num label="Time between doses" unit="h" value={v.interval} onChange={set("interval")} />}
            <Num
              label="First victim dose, after the other medicine's first dose"
              unit="h"
              value={v.start}
              onChange={set("start")}
            />
          </fieldset>

          <fieldset className="space-y-2">
            <legend className="font-semibold">Other medicine (typed, not from records)</legend>
            <label className="block">
              <span className="block text-sm">Name</span>
              <input
                value={v.pName}
                onChange={set("pName")}
                className="mt-1 w-full rounded border border-neutral-500 bg-white px-2 py-1 dark:bg-neutral-900"
              />
            </label>
            <Num label="Dose (by mouth)" unit="mg" value={v.pDose} onChange={set("pDose")} />
            <Num label="Number of doses" unit="" step="1" value={v.pDoses} onChange={set("pDoses")} />
            {Number(v.pDoses) > 1 && (
              <Num label="Time between doses" unit="h" value={v.pInterval} onChange={set("pInterval")} />
            )}
            <Num label="Apparent clearance CL/F" unit="L/h" value={v.cl} onChange={set("cl")} />
            <Num label="Apparent volume V/F" unit="L" value={v.v} onChange={set("v")} />
            <Num label="Absorption rate ka" unit="1/h" value={v.ka} onChange={set("ka")} />
            <Num label="Unbound fraction in plasma fu" unit="%" value={v.fu} onChange={set("fu")} />
          </fieldset>

          <fieldset className="space-y-2">
            <legend className="font-semibold">Enzyme and mechanisms (typed)</legend>
            <label className="block">
              <span className="block text-sm">Enzyme</span>
              <input
                value={v.enzyme}
                onChange={set("enzyme")}
                className="mt-1 w-full rounded border border-neutral-500 bg-white px-2 py-1 dark:bg-neutral-900"
              />
            </label>
            <Num label="Enzyme turnover kdeg" unit="1/h" value={v.kdeg} onChange={set("kdeg")} />
            <Num label="Share of the victim's liver clearance through it (fm)" unit="%" value={v.fm} onChange={set("fm")} />
            {(
              [
                ["reversible", "Reversible inhibition"],
                ["tdi", "Time-dependent inactivation"],
                ["induction", "Induction"],
              ] as const
            ).map(([m, label]) => (
              <label key={m} className="flex min-h-7 items-center gap-2">
                <input type="checkbox" className="h-4 w-4" checked={mechs.includes(m)} onChange={() => toggle(m)} />
                {label}
              </label>
            ))}
            {mechs.includes("reversible") && <Num label="Ki (unbound)" unit="mg/L" value={v.ki} onChange={set("ki")} />}
            {mechs.includes("tdi") && (
              <>
                <Num label="kinact" unit="1/h" value={v.kinact} onChange={set("kinact")} />
                <Num label="KI (unbound)" unit="mg/L" value={v.kiInact} onChange={set("kiInact")} />
              </>
            )}
            {mechs.includes("induction") && (
              <>
                <Num label="Emax (fold above baseline)" unit="" value={v.emax} onChange={set("emax")} />
                <Num label="EC50 (unbound)" unit="mg/L" value={v.ec50} onChange={set("ec50")} />
              </>
            )}
          </fieldset>
        </div>

        <button
          type="submit"
          disabled={run.kind === "running"}
          className="rounded bg-neutral-900 px-4 py-2 text-white disabled:opacity-60 dark:bg-neutral-100 dark:text-neutral-900"
        >
          {run.kind === "running" ? "Simulating 1,000 paired patients…" : "Run interaction"}
        </button>
      </form>

      {run.kind === "error" && (
        <p role="alert" className="rounded border border-danger p-3 text-danger dark:border-danger-dark dark:text-danger-dark">
          {run.message}
        </p>
      )}
      {run.kind === "done" && <InteractionResults data={run.data} />}
    </div>
  );
}

function InteractionResults({ data }: { data: InteractionResponse }) {
  const r = data.auc_ratio;
  const s = data.static_check;
  const top = Math.max(...data.with_interaction.p95, ...data.without.p95);
  const curve = data.enzyme_curve.activity.map((a) => a * 100);
  return (
    <div className="space-y-4" data-testid="interaction-results">
      <div className="flex flex-wrap items-start gap-4">
        <span
          data-testid="interaction-grade"
          className="rounded border-2 border-caution px-3 py-2 font-semibold text-caution dark:border-caution-dark dark:text-caution-dark"
        >
          Confidence grade {data.grade}
        </span>
        <ul className="text-sm">
          {data.grade_reasons.map((g) => (
            <li key={g.code}>{g.message}</li>
          ))}
        </ul>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <div className="rounded border border-neutral-300 p-3 dark:border-neutral-700" data-testid="auc-ratio">
          <p className="text-sm">
            {data.drug} exposure with {data.perpetrator}, divided by without (AUC ratio)
          </p>
          <p className="text-2xl font-semibold">
            {fmt(r.p50)}× <span className="text-base font-normal">median</span>
          </p>
          <p>
            90% of simulated patients: {fmt(r.p05)}× to {fmt(r.p95)}×
          </p>
          <p className="text-xs text-neutral-700 dark:text-neutral-300">
            {data.auc_window}. {data.samples} patients, seed {data.seed}.
          </p>
        </div>
        <div className="rounded border border-neutral-300 p-3 dark:border-neutral-700" data-testid="static-check">
          <p className="text-sm">Static cross-check (worst case, median patient)</p>
          <p className="text-2xl font-semibold">{fmt(s.ratio_at_peak)}×</p>
          <p>
            Enzyme activity left at the peak unbound level of {fmt(s.peak_unbound_ug_l)} µg/L:{" "}
            {fmt(s.activity_at_peak * 100)}%
          </p>
          {!s.same_direction && (
            <p className="text-caution dark:text-caution-dark" data-testid="mixed-direction">
              The typed mechanisms push in opposite directions, so the static value is not a bound on the dynamic one.
            </p>
          )}
          <p className="text-xs text-neutral-700 dark:text-neutral-300">{s.note}</p>
          <p className="font-mono text-xs">{s.formula}</p>
        </div>
      </div>

      {data.warnings.length > 0 && (
        <ul className="space-y-1 text-caution dark:text-caution-dark" data-testid="interaction-warnings">
          {data.warnings.map((w) => (
            <li key={w}>⚠ {w}</li>
          ))}
        </ul>
      )}

      <BandChart
        title={`${data.drug} plasma concentration without ${data.perpetrator} (median and 5th to 95th percentile)`}
        times={data.times}
        timeUnit={data.times_unit}
        p05={data.without.p05}
        p50={data.without.p50}
        p95={data.without.p95}
        unit="µg/L"
        initialLog
        yTopAtLeast={top}
      />
      <BandChart
        title={`${data.drug} plasma concentration with ${data.perpetrator} (same patients, same scale)`}
        times={data.times}
        timeUnit={data.times_unit}
        p05={data.with_interaction.p05}
        p50={data.with_interaction.p50}
        p95={data.with_interaction.p95}
        unit="µg/L"
        initialLog
        yTopAtLeast={top}
      />
      <BandChart
        title={`${data.perpetrator}: unbound plasma concentration`}
        times={data.times}
        timeUnit={data.times_unit}
        p05={data.perpetrator_unbound}
        p50={data.perpetrator_unbound}
        p95={data.perpetrator_unbound}
        unit="µg/L"
        single={{ name: "Typed values", note: data.perpetrator_note }}
      />
      <BandChart
        title={`${data.enzyme_curve.name}: activity left (reversible inhibition × enzyme amount)`}
        times={data.times}
        timeUnit={data.times_unit}
        p05={curve}
        p50={curve}
        p95={curve}
        unit="% of normal"
        quantity="Activity"
        single={{
          name: "Activity",
          note: "One curve: it follows from the other medicine's typed values, which have no spread on record.",
        }}
      />

      <details className="rounded border border-neutral-300 p-3 dark:border-neutral-700" data-testid="interaction-working">
        <summary className="cursor-pointer font-semibold">How this was worked out</summary>
        <div className="mt-3 space-y-2 text-sm">
          <p>{data.method}</p>
          <ul className="list-disc pl-5">
            {data.citations.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
          <p>Assumptions: {data.assumptions.join(", ")} (docs/MODEL_ASSUMPTIONS.md).</p>
        </div>
      </details>
    </div>
  );
}
