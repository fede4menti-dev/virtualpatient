import { useEffect, useRef, useState, type FormEvent } from "react";

import { BandChart } from "../components/BandChart";
import {
  listDrugs,
  runClinician,
  showUnit,
  type ClinicianRequest,
  type ClinicianResponse,
  type DrugInfo,
  type Exclusion,
  type Metric,
} from "../sim/clinicianApi";
import { Num } from "./WholeBody";

/**
 * Doctor screen (SPEC §11.3 items 4 and 5, simplified). The clinician enters only what a
 * clinician knows: sex, age, serum creatinine, a short checklist and the regimen. Every drug
 * value comes from the sourced drug model; nothing is pre-filled or assumed silently. Results
 * lead with the answer (bands, never a bare number) and the working is one click away.
 */

const CHECKLIST: [Exclusion, string][] = [
  ["acutely_unwell", "Acutely unwell (for example intensive care, sepsis or acute kidney injury)"],
  ["liver_disease", "Known liver disease (for example cirrhosis)"],
  [
    "interacting_medicine",
    "Taking a medicine or supplement that interacts with the drug (for example clarithromycin, itraconazole, ritonavir, rifampicin, carbamazepine, St John's wort; not a full list)",
  ],
  ["pregnant", "Pregnant"],
];

type Run =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "error"; message: string }
  | { kind: "done"; data: ClinicianResponse };

const fmt = (x: number) => (Math.abs(x) >= 100 ? x.toFixed(0) : Math.abs(x) >= 1 ? x.toPrecision(3) : x.toPrecision(2));

export function DoctorSim() {
  const [drugs, setDrugs] = useState<DrugInfo[] | string | null>(null);
  const [sex, setSex] = useState<"female" | "male" | null>(null);
  const [age, setAge] = useState("");
  const [creat, setCreat] = useState("");
  const [excl, setExcl] = useState<Exclusion[]>([]);
  const [none, setNone] = useState(false);
  const [drug, setDrug] = useState("");
  const [route, setRoute] = useState<"iv_bolus" | null>(null);
  const [dose, setDose] = useState("");
  const [doses, setDoses] = useState("1");
  const [interval, setInterval] = useState("");
  const [run, setRun] = useState<Run>({ kind: "idle" });
  const abort = useRef<AbortController | null>(null);

  useEffect(() => {
    void listDrugs().then((o) => setDrugs(o.ok ? o.data : o.message));
  }, []);

  const chosen = Array.isArray(drugs) ? drugs.find((d) => d.id === drug) : undefined;
  const many = Number(doses) > 1;

  const toggle = (e: Exclusion) => {
    setNone(false);
    setExcl((o) => (o.includes(e) ? o.filter((x) => x !== e) : [...o, e]));
  };

  const build = (): ClinicianRequest | string => {
    if (sex === null) return "Choose the patient's sex.";
    if (age === "" || creat === "") return "Enter age and serum creatinine.";
    if (excl.length === 0 && !none) return 'Answer the checklist: tick what applies, or tick "None of these apply".';
    if (!chosen) return "Choose a medicine.";
    if (route === null) return "Choose a route.";
    if (dose === "" || doses === "") return "Enter the dose and the number of doses.";
    if (many && interval === "") return "Enter the time between doses.";
    return {
      sex,
      age: { value: Number(age), unit: "year" },
      creatinine: { value: Number(creat), unit: "umol/L" },
      exclusions: excl,
      confirmed_none: none,
      drug: chosen.id,
      route,
      dose: { value: Number(dose), unit: "mg" },
      number_of_doses: Number(doses),
      ...(many ? { interval: { value: Number(interval), unit: "h" } } : {}),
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
    const out = await runClinician(req, ctl.signal);
    if (ctl.signal.aborted) return;
    setRun(out.ok ? { kind: "done", data: out.data } : { kind: "error", message: out.message });
  };

  return (
    <div className="space-y-4">
      <div
        role="note"
        data-testid="doctor-warning"
        className="rounded border-2 border-caution p-3 text-caution dark:border-caution-dark dark:text-caution-dark"
      >
        <strong>Research demo.</strong> Drug values come from published studies, but nobody has checked them yet, and
        the body is a reference adult, not this patient. Results are grade D and must not inform any treatment.
      </div>

      <form onSubmit={onSubmit} className="space-y-4" aria-label="Doctor screen inputs">
        <div className="grid gap-4 md:grid-cols-3">
          <fieldset className="space-y-2">
            <legend className="font-semibold">Patient</legend>
            <div className="flex gap-4" role="radiogroup" aria-label="Sex">
              {(["female", "male"] as const).map((s) => (
                <label key={s} className="flex min-h-7 items-center gap-2">
                  <input type="radio" name="doc-sex" className="h-4 w-4" checked={sex === s} onChange={() => setSex(s)} />
                  {s === "female" ? "Female" : "Male"}
                </label>
              ))}
            </div>
            <Num label="Age (30 to 100)" unit="years" value={age} onChange={(e) => setAge(e.target.value)} />
            <Num label="Serum creatinine" unit="µmol/L" value={creat} onChange={(e) => setCreat(e.target.value)} />
          </fieldset>

          <fieldset className="space-y-2">
            <legend className="font-semibold">Medicine</legend>
            {drugs === null && <p className="text-sm">Loading medicines…</p>}
            {typeof drugs === "string" && (
              <p role="alert" className="text-sm text-danger dark:text-danger-dark">
                {drugs}
              </p>
            )}
            {Array.isArray(drugs) && (
              <div>
                <label htmlFor="doc-drug" className="block text-sm">
                  Drug
                </label>
                <select
                  id="doc-drug"
                  value={drug}
                  onChange={(e) => {
                    setDrug(e.target.value);
                    setRoute(null);
                  }}
                  required
                  className="w-full rounded border border-neutral-500 bg-transparent px-2 py-1"
                >
                  <option value="">Choose…</option>
                  {drugs.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </select>
              </div>
            )}
            {chosen && (
              <div className="space-y-1" role="radiogroup" aria-label="Route">
                <label className="flex min-h-7 items-center gap-2">
                  <input
                    type="radio"
                    name="doc-route"
                    className="h-4 w-4"
                    checked={route === "iv_bolus"}
                    disabled={!chosen.routes.includes("iv_bolus")}
                    onChange={() => setRoute("iv_bolus")}
                  />
                  Intravenous bolus
                </label>
                {Object.entries(chosen.blocked_routes).map(([r, why]) => (
                  <p key={r} className="text-sm text-neutral-700 dark:text-neutral-300" data-testid={`blocked-${r}`}>
                    <span className="font-semibold">{r === "oral" ? "Oral" : r}:</span> {why}
                  </p>
                ))}
              </div>
            )}
          </fieldset>

          <fieldset className="space-y-2">
            <legend className="font-semibold">Regimen</legend>
            <Num label="Dose" unit="mg" value={dose} onChange={(e) => setDose(e.target.value)} />
            <Num label="Number of doses" unit="" step="1" value={doses} onChange={(e) => setDoses(e.target.value)} />
            {many && (
              <Num label="Time between doses" unit="hours" value={interval} onChange={(e) => setInterval(e.target.value)} />
            )}
          </fieldset>
        </div>

        <fieldset className="space-y-1">
          <legend className="font-semibold">Does any of these apply?</legend>
          <p className="text-sm text-neutral-700 dark:text-neutral-300">
            The model only covers adults like the people it was built from. Anything ticked here stops the run and says
            why.
          </p>
          {CHECKLIST.map(([id, text]) => (
            <label key={id} className="flex min-h-7 items-center gap-2">
              <input type="checkbox" className="h-4 w-4" checked={excl.includes(id)} onChange={() => toggle(id)} />
              {text}
            </label>
          ))}
          <label className="flex min-h-7 items-center gap-2 font-semibold">
            <input
              type="checkbox"
              className="h-4 w-4"
              checked={none}
              onChange={(e) => {
                setNone(e.target.checked);
                if (e.target.checked) setExcl([]);
              }}
            />
            None of these apply
          </label>
        </fieldset>

        <button
          type="submit"
          disabled={run.kind === "running"}
          className="rounded bg-neutral-900 px-4 py-2 font-semibold text-white disabled:opacity-60 dark:bg-neutral-100 dark:text-neutral-900"
        >
          {run.kind === "running" ? "Simulating 1,000 virtual patients…" : "Simulate"}
        </button>
        {run.kind === "error" && (
          <p role="alert" className="rounded border border-danger p-3 text-danger dark:border-danger-dark dark:text-danger-dark">
            {run.message}
          </p>
        )}
      </form>

      {run.kind === "done" && <DoctorResults data={run.data} />}
    </div>
  );
}

function Headline({ m }: { m: Metric }) {
  return (
    <div className="rounded border border-neutral-300 p-3 dark:border-neutral-700">
      <p className="text-sm">{m.name}</p>
      <p className="text-xl font-semibold">
        {fmt(m.p50)} {showUnit(m.unit)}
      </p>
      <p className="text-sm text-neutral-700 dark:text-neutral-300">
        90% of simulated patients: {fmt(m.p05)} to {fmt(m.p95)}
      </p>
    </div>
  );
}

function DoctorResults({ data }: { data: ClinicianResponse }) {
  const c = data.clearance_check;
  const k = data.kidney;
  return (
    <div className="space-y-4" data-testid="doctor-results">
      <div className="flex flex-wrap items-start gap-4">
        <span
          data-testid="doctor-grade"
          className="rounded border-2 border-caution px-3 py-2 font-semibold text-caution dark:border-caution-dark dark:text-caution-dark"
        >
          Confidence grade {data.grade}
        </span>
        <ul className="text-sm">
          {data.grade_reasons.map((r) => (
            <li key={r.code}>{r.message}</li>
          ))}
        </ul>
      </div>

      <h2 className="text-lg font-semibold">
        {data.drug}, intravenous: what to expect in a patient like this
      </h2>
      <div className="grid gap-3 md:grid-cols-3" data-testid="doctor-headline">
        {data.headline.map((m) => (
          <Headline key={m.name} m={m} />
        ))}
      </div>
      <p className="text-sm text-neutral-700 dark:text-neutral-300">{data.peak_note}</p>

      <div className="rounded border border-neutral-300 p-3 dark:border-neutral-700" data-testid="doctor-check">
        <p className="font-semibold">Check against real patients</p>
        <p>
          Predicted plasma clearance for this patient: {fmt(c.predicted_p50)} L/h (90% of simulated patients{" "}
          {fmt(c.predicted_p05)} to {fmt(c.predicted_p95)}).
        </p>
        <p>
          Measured in {c.observed_population.n} healthy volunteers ({c.observed_population.sex},{" "}
          {c.observed_population.age}): {c.observed_mean} ± {c.observed_sd} L/h (mean ± SD, as published).
        </p>
        <p className="text-sm text-neutral-700 dark:text-neutral-300">
          {c.note} Source: {c.observed_source}.
        </p>
      </div>

      <BandChart
        title={`${data.drug} plasma concentration (median and 5th to 95th percentile)`}
        times={data.times}
        timeUnit={data.times_unit}
        p05={data.plasma.p05}
        p50={data.plasma.p50}
        p95={data.plasma.p95}
        unit={showUnit(data.plasma.unit)}
        initialLog
      />

      <details className="rounded border border-neutral-300 p-3 dark:border-neutral-700" data-testid="doctor-working">
        <summary className="cursor-pointer font-semibold">How this was worked out (every value and its source)</summary>
        <div className="mt-3 space-y-3 text-sm">
          <p>{data.body_note}</p>
          <div>
            <p className="font-semibold">Kidney function</p>
            <p>
              eGFR {fmt(k.egfr_ml_min_173)} mL/min/1.73 m²; for the reference body (BSA {k.body_surface_area_m2.toFixed(2)}{" "}
              m²) GFR = {fmt(k.gfr_ml_min)} mL/min.
            </p>
            <p className="font-mono text-xs">{k.formula}</p>
            <p>{k.citation}</p>
            {k.flags.map((f) => (
              <p key={f} className="text-caution dark:text-caution-dark">
                {f}
              </p>
            ))}
            <p>{k.note}</p>
          </div>
          <p>{data.variability}</p>
          <p>{data.renal_note}</p>
          <div className="overflow-x-auto">
            <table className="min-w-full border-collapse text-left">
              <caption className="text-left font-semibold">Drug values (all unverified drafts)</caption>
              <thead>
                <tr className="border-b border-neutral-300 dark:border-neutral-700">
                  <th scope="col" className="py-1 pr-3">Record</th>
                  <th scope="col" className="py-1 pr-3">Value</th>
                  <th scope="col" className="py-1 pr-3">Where it comes from</th>
                  <th scope="col" className="py-1 pr-3">Checked by two people?</th>
                </tr>
              </thead>
              <tbody>
                {data.drug_values.map((v) => (
                  <tr key={v.key} className="border-b border-neutral-200 align-top dark:border-neutral-800">
                    <td className="py-1 pr-3 font-mono">{v.key}</td>
                    <td className="py-1 pr-3">
                      {v.value} {v.unit === "dimensionless" ? "" : v.unit}
                    </td>
                    <td className="py-1 pr-3">
                      {v.source}. {v.source_locator}
                      {v.note && <span className="block text-neutral-700 dark:text-neutral-300">{v.note}</span>}
                    </td>
                    <td className="py-1 pr-3">{v.verified ? "Yes" : "No"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="overflow-x-auto">
            <table className="border-collapse text-left">
              <caption className="text-left font-semibold">
                Tissue:plasma partition used for each body tissue (body part: source tissue, volume-weighted)
              </caption>
              <thead>
                <tr className="border-b border-neutral-300 dark:border-neutral-700">
                  <th scope="col" className="py-1 pr-3">Tissue</th>
                  <th scope="col" className="py-1 pr-3">Kp</th>
                  <th scope="col" className="py-1 pr-3">From</th>
                </tr>
              </thead>
              <tbody>
                {data.kp_used.map((r) => (
                  <tr key={r.tissue} className="border-b border-neutral-200 dark:border-neutral-800">
                    <td className="py-1 pr-3">{r.tissue}</td>
                    <td className="py-1 pr-3">{r.kp.toFixed(3)}</td>
                    <td className="py-1 pr-3">{r.from_source_tissues.join("; ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div>
            <p className="font-semibold">Whole-body numbers</p>
            <ul>
              {data.detail.derived.map((d) => (
                <li key={d.name}>
                  {d.name}: {fmt(d.value)} {d.unit === "fraction" ? "" : d.unit}{" "}
                  <span className="font-mono text-xs">({d.formula})</span>
                </li>
              ))}
            </ul>
          </div>
          <p>Modelling assumptions used (docs/MODEL_ASSUMPTIONS.md): {data.assumptions.join(", ")}.</p>
          <p>
            {data.samples} simulated patients, seed {data.seed}, solver {data.detail.solver}, worst numerical error{" "}
            {data.detail.worst_numerical_error.toExponential(1)} of the peak amount.
          </p>
        </div>
      </details>
    </div>
  );
}
