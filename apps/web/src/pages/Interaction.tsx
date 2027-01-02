import { useEffect, useRef, useState, type FormEvent } from "react";
import { INTERRUPTED, useInterruptedRun, useKept } from "../shell/keptState";
import { useRanges } from "../shell/useRanges";
import { forSex } from "../sim/rangesApi";
import { FieldIssues, issuesSentence, useFieldIssues } from "../ui/fieldIssues";

import { BandChart } from "../components/BandChart";
import { DoseTimeline, type TimelineLine } from "../components/DoseTimeline";
import {
  listDrugs,
  listRoutes,
  registryRouteName,
  type ClinicianRequest,
  type DrugInfo,
  type RouteListing,
} from "../sim/clinicianApi";
import {
  MAX_ENZYMES,
  MAX_OTHER,
  runInteraction,
  type EffectInput,
  type InteractionRequest,
  type InteractionResponse,
  type OtherMedicineInput,
  type Ratio,
} from "../sim/interactionApi";
import { ErrorBoundary } from "../ui/ErrorBoundary";
import { Num } from "../ui/Field";
import { formatNumber, formatQuantity, ismpText } from "../ui/format";
import { inputStamp, StaleBanner } from "../ui/StaleResult";

/**
 * Interactions (expert) screen, SPEC §8.3 and §11.3 items 4 and 5. The victim is a doctor-screen
 * patient on a sourced drug model; up to four other medicines act on up to four enzymes, and
 * every value for them is typed, because no checked model of any interacting medicine is on
 * record yet. Nothing is pre-filled except by the explicit "made-up example" button, whose
 * numbers are labelled as invented.
 */

type Mech = "reversible" | "tdi" | "induction";

interface EffectForm {
  mechs: Mech[];
  ki: string;
  kinact: string;
  kiInact: string;
  emax: string;
  ec50: string;
}

interface EnzymeForm {
  id: number;
  name: string;
  kdeg: string;
  fm: string;
}

interface MedicineForm {
  id: number;
  name: string;
  start: string;
  dose: string;
  doses: string;
  interval: string;
  cl: string;
  v: string;
  ka: string;
  fu: string;
  /** Keyed by enzyme id: what this medicine does to that enzyme. */
  effects: Record<number, EffectForm>;
}

/** The number of doses the server accepts (vp_api.interaction). Shown as a range too. */
const MAX_DOSES = 200;

const VICTIM = {
  age: "",
  creat: "",
  dose: "",
  doses: "1",
  interval: "",
  start: "",
};
type Victim = typeof VICTIM;

const NO_EFFECT: EffectForm = {
  mechs: [],
  ki: "",
  kinact: "",
  kiInact: "",
  emax: "",
  ec50: "",
};

let nextId = 1;
const newId = () => nextId++;
const emptyEnzyme = (): EnzymeForm => ({
  id: newId(),
  name: "",
  kdeg: "",
  fm: "",
});
const emptyMedicine = (): MedicineForm => ({
  id: newId(),
  name: "",
  start: "",
  dose: "",
  doses: "",
  interval: "",
  cl: "",
  v: "",
  ka: "",
  fu: "",
  effects: {},
});

/** Invented numbers that exercise several medicines, enzymes and mechanisms. No real medicine. */
function example(): {
  victim: Victim;
  enzymes: EnzymeForm[];
  medicines: MedicineForm[];
} {
  const e1 = {
    id: newId(),
    name: "CYP3A (made-up constants)",
    kdeg: "0.03",
    fm: "70",
  };
  const e2 = {
    id: newId(),
    name: "CYP2C (made-up constants)",
    kdeg: "0.03",
    fm: "20",
  };
  return {
    victim: {
      age: "45",
      creat: "70",
      dose: "2",
      doses: "1",
      interval: "",
      start: "96",
    },
    enzymes: [e1, e2],
    medicines: [
      {
        id: newId(),
        name: "Made-up inhibitor",
        start: "0",
        dose: "200",
        doses: "10",
        interval: "12",
        cl: "10",
        v: "100",
        ka: "1",
        fu: "10",
        effects: {
          [e1.id]: {
            ...NO_EFFECT,
            mechs: ["reversible", "tdi"],
            ki: "0.01",
            kinact: "1",
            kiInact: "0.05",
          },
        },
      },
      {
        id: newId(),
        name: "Made-up second inhibitor",
        start: "24",
        dose: "100",
        doses: "6",
        interval: "12",
        cl: "5",
        v: "50",
        ka: "1",
        fu: "20",
        effects: {
          [e2.id]: { ...NO_EFFECT, mechs: ["reversible"], ki: "0.02" },
        },
      },
    ],
  };
}

type Run =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "error"; message: string }
  | { kind: "done"; data: InteractionResponse };

const fmt = (x: number) => formatNumber(x);
const q = (value: string, unit: string) => ({ value: Number(value), unit });
const blank = (s: string) => s.trim() === "";
const doseTimes = (start: number, n: number, tau: number) =>
  Array.from({ length: n }, (_, k) => start + k * tau);

function InteractionForm() {
  const issues = useFieldIssues();
  const [drugs, setDrugs] = useState<DrugInfo[] | string | null>(null);
  const [allRoutes, setAllRoutes] = useState<RouteListing[]>([]);
  const ranges = useRanges();
  // Kept across tab switches, like the rest of this form. These three were plain useState,
  // so leaving the tab and coming back emptied the drug, the route and the infusion length
  // while every other box survived, leaving a form that looked filled in and could not be
  // run (F-233).
  const [drug, setDrug] = useKept("interaction.drug", "");
  // The victim is simulated on a route like any other result. This screen used to send
  // iv_bolus whatever the drug offered, so an oral interaction could not be asked for at all
  // even once the server answered them (F-219).
  const [route, setRoute] = useKept<ClinicianRequest["route"] | null>(
    "interaction.route",
    null,
  );
  const [duration, setDuration] = useKept("interaction.duration", "");
  // Kept across tab switches: see src/shell/keptState.ts.
  const [sex, setSex] = useKept<"female" | "male" | null>(
    "interaction.sex",
    null,
  );
  const [victim, setVictim] = useKept<Victim>("interaction.victim", VICTIM);
  const [enzymes, setEnzymes] = useKept<EnzymeForm[]>("interaction.enzymes", [
    emptyEnzyme(),
  ]);
  const [medicines, setMedicines] = useKept<MedicineForm[]>(
    "interaction.medicines",
    [emptyMedicine()],
  );
  const [isExample, setIsExample] = useKept("interaction.isExample", false);
  const [run, setRun] = useKept<Run>("interaction.run", { kind: "idle" });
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
    drug,
    // Changing the route changes the answer, so a result from the old one is out of date
    // (the same reason every other field is stamped).
    route ?? "",
    duration,
    JSON.stringify(victim),
    JSON.stringify(enzymes),
    JSON.stringify(medicines),
  ]);
  const stale = ranWith !== null && ranWith !== stamp;

  useEffect(() => {
    void listDrugs().then((o) => setDrugs(o.ok ? o.data : o.message));
    void listRoutes().then((o) => setAllRoutes(o.ok ? o.data : []));
  }, []);

  const edited = () => setIsExample(false);
  const setV = (k: keyof Victim) => (e: { target: { value: string } }) => {
    edited();
    setVictim((o) => ({ ...o, [k]: e.target.value }));
  };
  const setEnzyme =
    (id: number, k: keyof Omit<EnzymeForm, "id">) =>
    (e: { target: { value: string } }) => {
      edited();
      setEnzymes((list) =>
        list.map((x) => (x.id === id ? { ...x, [k]: e.target.value } : x)),
      );
    };
  const setMedicine = (
    id: number,
    change: (m: MedicineForm) => MedicineForm,
  ) => {
    edited();
    setMedicines((list) => list.map((m) => (m.id === id ? change(m) : m)));
  };
  const removeEnzyme = (id: number) => {
    edited();
    setEnzymes((list) => list.filter((x) => x.id !== id));
    setMedicines((list) =>
      list.map((m) => {
        const { [id]: _gone, ...rest } = m.effects;
        return { ...m, effects: rest };
      }),
    );
  };

  const fillExample = () => {
    const ex = example();
    setVictim(ex.victim);
    setEnzymes(ex.enzymes);
    setMedicines(ex.medicines);
    setSex("female");
    if (Array.isArray(drugs) && drugs[0]) {
      setDrug(drugs[0].id);
      // An example that cannot be run is not an example: give it the drug's first route.
      setRoute(
        (drugs[0].routes[0] ?? null) as ClinicianRequest["route"] | null,
      );
    }
    setIsExample(true);
  };

  const build = (): InteractionRequest | string => {
    if (sex === null) return "Choose the patient's sex.";
    if (!drug) return "Choose the victim medicine.";
    if (route === null)
      return "Choose the route the victim medicine is given by.";
    if (route === "iv_infusion" && blank(duration))
      return "Enter how long each victim infusion runs.";
    const need: [keyof Victim, string][] = [
      ["age", "age"],
      ["creat", "serum creatinine"],
      ["dose", "victim dose"],
      ["doses", "number of victim doses"],
      ["start", "when the victim drug starts"],
    ];
    const missing = need.find(([k]) => blank(victim[k]));
    if (missing) return `Enter ${missing[1]}.`;
    if (Number(victim.doses) > 1 && blank(victim.interval))
      return "Enter the time between victim doses.";

    for (const [k, e] of enzymes.entries()) {
      const who = `Enzyme ${k + 1}`;
      if (blank(e.name)) return `${who}: enter its name.`;
      if (blank(e.kdeg)) return `${who}: enter kdeg.`;
      if (blank(e.fm)) return `${who}: enter fm.`;
    }

    const meds: OtherMedicineInput[] = [];
    for (const [i, m] of medicines.entries()) {
      const who = `Other medicine ${i + 1}`;
      const fields: [keyof MedicineForm, string][] = [
        ["name", "its name"],
        ["start", "its first dose time"],
        ["dose", "its dose"],
        ["doses", "its number of doses"],
        ["cl", "CL/F"],
        ["v", "V/F"],
        ["ka", "ka"],
        ["fu", "fu"],
      ];
      const gap = fields.find(([k]) => blank(m[k] as string));
      if (gap) return `${who}: enter ${gap[1]}.`;
      if (Number(m.doses) > 1 && blank(m.interval))
        return `${who}: enter the time between doses.`;
      const effects: EffectInput[] = [];
      for (const e of enzymes) {
        const f = m.effects[e.id];
        if (!f || f.mechs.length === 0) continue;
        const on = `${who}, on ${e.name.trim()}`;
        const x: EffectInput = { enzyme: e.name.trim() };
        if (f.mechs.includes("reversible")) {
          if (blank(f.ki)) return `${on}: enter Ki.`;
          x.ki = q(f.ki, "mg/L");
        }
        if (f.mechs.includes("tdi")) {
          if (blank(f.kinact) || blank(f.kiInact))
            return `${on}: enter kinact and KI.`;
          x.kinact = q(f.kinact, "1/h");
          x.ki_inact = q(f.kiInact, "mg/L");
        }
        if (f.mechs.includes("induction")) {
          if (blank(f.emax) || blank(f.ec50))
            return `${on}: enter Emax and EC50.`;
          x.emax = q(f.emax, "dimensionless");
          x.ec50 = q(f.ec50, "mg/L");
        }
        effects.push(x);
      }
      if (effects.length === 0)
        return `${who}: tick at least one mechanism on an enzyme.`;
      meds.push({
        name: m.name.trim(),
        start: q(m.start, "h"),
        dose: q(m.dose, "mg"),
        number_of_doses: Number(m.doses),
        ...(Number(m.doses) > 1 ? { interval: q(m.interval, "h") } : {}),
        clearance_over_f: q(m.cl, "L/h"),
        volume_over_f: q(m.v, "L"),
        absorption_rate: q(m.ka, "1/h"),
        fu: q(m.fu, "percent"),
        effects,
      });
    }
    const many = Number(victim.doses) > 1;
    return {
      victim: {
        sex,
        age: q(victim.age, "year"),
        creatinine: q(victim.creat, "umol/L"),
        // The interacting medicines are modelled on this screen, so the checklist item that
        // blocks them on the doctor screen is answered by the screen itself.
        exclusions: [],
        confirmed_none: true,
        drug,
        route,
        ...(route === "iv_infusion"
          ? { infusion_duration: q(duration, "min") }
          : {}),
        dose: q(victim.dose, "mg"),
        number_of_doses: Number(victim.doses),
        ...(many ? { interval: q(victim.interval, "h") } : {}),
      },
      victim_start: q(victim.start, "h"),
      medicines: meds,
      enzymes: enzymes.map((e) => ({
        name: e.name.trim(),
        kdeg: q(e.kdeg, "1/h"),
        fm: q(e.fm, "percent"),
      })),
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
    setRanWith(stamp);
    const out = await runInteraction(req, ctl.signal);
    if (ctl.signal.aborted) return;
    setRun(
      out.ok
        ? { kind: "done", data: out.data }
        : { kind: "error", message: out.message },
    );
  };

  const chosen = Array.isArray(drugs)
    ? drugs.find((d) => d.id === drug)
    : undefined;
  const plan = planned(drugs, drug, victim, medicines, route, allRoutes);
  const runs = medicines.length > 1 ? medicines.length + 2 : 2;

  return (
    <div className="space-y-4">
      <div
        role="note"
        data-testid="interaction-warning"
        className="vp-notice vp-tone-caution"
        data-urgency="Caution"
      >
        <strong>Expert test bench.</strong> No checked model of any interacting
        medicine is on record, so you type every value for them, including how
        much of the victim's clearance goes through each enzyme (fm). Results
        are grade D, not validated against any clinical interaction study, and
        must not inform any treatment.
      </div>

      <form
        // The app's own refusals say what is wrong and why, in the reader's units. The
        // browser's bubble says "Value must be less than or equal to 100" and hides the rest,
        // and this was the one form of the three without it turned off (F-237).
        noValidate
        onSubmit={onSubmit}
        onKeyDown={(e) => {
          // A stray Enter in any of forty boxes used to start an 80-second run
          // (docs/FAULT_LIST.md F-060). The Run button and Enter inside it still work.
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
        aria-label="Interaction inputs"
      >
        <button
          type="button"
          onClick={fillExample}
          className="vp-btn"
          data-testid="interaction-example"
        >
          Fill in made-up example
        </button>
        {isExample && (
          <p
            className="text-sm text-warning"
            data-testid="interaction-example-note"
          >
            Made-up numbers for invented medicines, to show how the engine
            behaves. They describe no real drug.
          </p>
        )}

        <div className="grid gap-4 md:grid-cols-2">
          <fieldset className="space-y-2">
            <legend className="font-semibold">
              Patient and victim medicine
            </legend>
            <div className="flex gap-4" role="radiogroup" aria-label="Sex">
              {(["female", "male"] as const).map((s) => (
                <label key={s} className="flex min-h-7 items-center gap-2">
                  <input
                    type="radio"
                    name="int-sex"
                    className="h-4 w-4"
                    checked={sex === s}
                    onChange={() => setSex(s)}
                  />
                  {s === "female" ? "Female" : "Male"}
                </label>
              ))}
            </div>
            <Num
              label="Age"
              unit="years"
              value={victim.age}
              onChange={setV("age")}
              hints={ranges.age}
            />
            <Num
              label="Serum creatinine"
              unit="µmol/L"
              value={victim.creat}
              onChange={setV("creat")}
              // forSex, not a `_female` field name: the server has never served one, so
              // asking for it gave a woman no range and no upper bound at all, and gave a man
              // the woman's reference range beside his own (F-227).
              hints={forSex(ranges.serum_creatinine, sex)}
            />
            {typeof drugs === "string" && (
              <p role="alert" className="text-sm text-critical">
                {drugs}
              </p>
            )}
            {Array.isArray(drugs) && (
              <label className="block">
                <span className="block text-sm">Victim drug</span>
                <select
                  value={drug}
                  onChange={(e) => {
                    setDrug(e.target.value);
                    // The new drug may not offer the route that was chosen, and a route it
                    // has no values for is refused by the server, so the reader picks again.
                    setRoute(null);
                  }}
                  className="mt-1 w-full vp-input"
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
            {chosen && (
              <div
                className="space-y-1"
                role="radiogroup"
                aria-label="Victim route"
              >
                <span className="block text-sm">Given by</span>
                {chosen.routes.map((r) => (
                  <label
                    key={r}
                    className="flex min-h-7 items-center gap-2"
                    data-testid={`int-route-${r}`}
                  >
                    <input
                      type="radio"
                      name="int-route"
                      className="h-4 w-4"
                      value={r}
                      checked={route === r}
                      onChange={() => setRoute(r as ClinicianRequest["route"])}
                    />
                    {registryRouteName(r, allRoutes)}
                  </label>
                ))}
                {Object.entries(chosen.blocked_routes).map(([r, why]) => (
                  <p
                    key={r}
                    className="text-sm text-ink-2"
                    data-testid={`int-blocked-${r}`}
                  >
                    {registryRouteName(r, allRoutes)}: {why}
                  </p>
                ))}
              </div>
            )}
            {route === "iv_infusion" && (
              <Num
                // Word for word the doctor screen's own field, including its range hint: the
                // same quantity under two names on two screens is the fault F-220 records.
                label="Infusion duration (each dose)"
                unit="minutes"
                positive
                hints={ranges.infusion_minutes}
                value={duration}
                onChange={(e) => {
                  setDuration(e.target.value);
                  edited();
                }}
              />
            )}
            <Num
              label="Dose"
              unit="mg"
              value={victim.dose}
              onChange={setV("dose")}
              hints={ranges.dose}
            />
            <Num
              label="Number of doses"
              unit=""
              step="1"
              integer
              min="1"
              max={String(MAX_DOSES)}
              value={victim.doses}
              onChange={setV("doses")}
              hints={ranges.number_of_doses}
            />
            {Number(victim.doses) > 1 && (
              <Num
                label="Time between doses"
                unit="h"
                value={victim.interval}
                onChange={setV("interval")}
                hints={ranges.dose_interval}
              />
            )}
            <Num
              label="First dose of the victim drug, on the regimen clock"
              unit="h"
              value={victim.start}
              onChange={setV("start")}
              hints={ranges.start_h}
            />
            <p className="text-sm text-ink-2">
              0 h is the first dose of any medicine in the regimen.
            </p>
          </fieldset>

          <fieldset className="space-y-3" data-testid="enzymes">
            <legend className="font-semibold">
              Enzymes (typed, not from records)
            </legend>
            {enzymes.map((e, k) => (
              <fieldset
                key={e.id}
                className="vp-panel space-y-2 p-3"
                data-testid="enzyme-row"
              >
                <legend className="px-1 text-sm font-semibold">
                  Enzyme {k + 1}
                </legend>
                <label className="block">
                  <span className="block text-sm">Name</span>
                  <input
                    value={e.name}
                    onChange={setEnzyme(e.id, "name")}
                    className="mt-1 w-full vp-input"
                  />
                </label>
                <Num
                  label="Enzyme turnover kdeg"
                  unit="1/h"
                  value={e.kdeg}
                  onChange={setEnzyme(e.id, "kdeg")}
                  hints={ranges.kdeg_per_h}
                />
                <Num
                  label="Share of the victim's liver clearance through it (fm)"
                  unit="%"
                  value={e.fm}
                  onChange={setEnzyme(e.id, "fm")}
                  hints={ranges.fm_percent}
                />
                {enzymes.length > 1 && (
                  <button
                    type="button"
                    className="vp-btn vp-btn-sm"
                    onClick={() => removeEnzyme(e.id)}
                  >
                    Remove enzyme {k + 1}
                  </button>
                )}
              </fieldset>
            ))}
            <button
              type="button"
              className="vp-btn vp-btn-sm"
              disabled={enzymes.length >= MAX_ENZYMES}
              onClick={() => {
                edited();
                setEnzymes((list) => [...list, emptyEnzyme()]);
              }}
            >
              Add an enzyme
            </button>
            {enzymes.length >= MAX_ENZYMES && (
              <p className="text-sm">Up to {MAX_ENZYMES} enzymes.</p>
            )}
          </fieldset>
        </div>

        <section aria-labelledby="others-title" className="space-y-3">
          <h3 id="others-title" className="font-semibold">
            Other medicines (typed, not from records)
          </h3>
          <div className="grid gap-4 lg:grid-cols-2">
            {medicines.map((m, i) => (
              <MedicineFields
                key={m.id}
                index={i}
                m={m}
                enzymes={enzymes}
                onChange={(change) => setMedicine(m.id, change)}
                onRemove={
                  medicines.length > 1
                    ? () => {
                        edited();
                        setMedicines((list) =>
                          list.filter((x) => x.id !== m.id),
                        );
                      }
                    : undefined
                }
              />
            ))}
          </div>
          <button
            type="button"
            className="vp-btn vp-btn-sm"
            disabled={medicines.length >= MAX_OTHER}
            onClick={() => {
              edited();
              setMedicines((list) => [...list, emptyMedicine()]);
            }}
          >
            Add another medicine
          </button>
          {medicines.length >= MAX_OTHER && (
            <p className="text-sm">
              Up to {MAX_OTHER} other medicines: each one adds a full set of
              simulated patients.
            </p>
          )}
        </section>

        {plan.length > 0 && (
          <DoseTimeline
            title="Planned doses"
            lines={plan}
            testId="planned-timeline"
          />
        )}

        {issues.length > 0 && (
          <p
            role="alert"
            className="vp-field-message vp-field-message-blocking"
            data-testid="interaction-blocked"
          >
            {issuesSentence(issues, "Run interaction")}
          </p>
        )}

        <div className="flex flex-wrap gap-2">
          <button
            type="submit"
            disabled={run.kind === "running" || issues.length > 0}
            className="vp-btn vp-btn-primary"
          >
            {run.kind === "running"
              ? `Simulating 1,000 patients ${runs} ways, about a minute…`
              : "Run interaction"}
          </button>
          {run.kind === "running" && (
            <button
              type="button"
              className="vp-btn"
              data-testid="interaction-stop"
              onClick={() => {
                abort.current?.abort();
                setRun({ kind: "idle" });
              }}
            >
              Stop this run
            </button>
          )}
          <button
            type="button"
            className="vp-btn"
            data-testid="interaction-clear"
            disabled={run.kind === "running"}
            onClick={() => {
              if (
                !confirm("Empty every box on this tab? Typed values are lost.")
              ) {
                return;
              }
              abort.current?.abort();
              setSex(null);
              setDrug("");
              // Clear left these two behind, so emptying the form could leave an infusion
              // length box with no route chosen for it to belong to (F-233).
              setRoute(null);
              setDuration("");
              setVictim(VICTIM);
              setEnzymes([emptyEnzyme()]);
              setMedicines([emptyMedicine()]);
              setIsExample(false);
              setRun({ kind: "idle" });
              setRanWith(null);
            }}
          >
            Clear
          </button>
        </div>
      </form>

      {/* A run here takes about a minute and nothing said so: no live region on the whole
          tab, so a screen reader announced neither the start nor the end, and the page did
          not move when the result arrived (docs/FAULT_LIST.md F-151). */}
      <p role="status" className="sr-only" data-testid="interaction-progress">
        {run.kind === "running"
          ? `Simulating 1,000 patients ${runs} ways. This takes about a minute.`
          : run.kind === "done"
            ? "The interaction result is ready, below the form."
            : ""}
      </p>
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
          what="this interaction result"
          note="Everything you typed is still in the form above."
        >
          <InteractionResults data={run.data} stale={stale} />
        </ErrorBoundary>
      )}
    </div>
  );
}

/** The doses typed so far, for the timeline. Rows appear once their schedule is complete. */
function planned(
  drugs: DrugInfo[] | string | null,
  drug: string,
  victim: Victim,
  medicines: MedicineForm[],
  route: ClinicianRequest["route"] | null,
  allRoutes: readonly RouteListing[],
): TimelineLine[] {
  const ok = (...xs: string[]) =>
    xs.every((x) => !blank(x) && Number.isFinite(Number(x)) && Number(x) >= 0);
  const out: TimelineLine[] = [];
  const name = Array.isArray(drugs)
    ? drugs.find((d) => d.id === drug)?.name
    : undefined;
  const vn = Number(victim.doses);
  if (
    name &&
    ok(victim.start, victim.doses, victim.dose) &&
    vn >= 1 &&
    (vn === 1 || ok(victim.interval))
  )
    out.push({
      key: "victim",
      name,
      role: "victim",
      // Through the shared formatter: the timeline printed "1e-7 mg" and "12500 mg",
      // neither of which follows this project's own number rules
      // (docs/FAULT_LIST.md F-150).
      dose: formatQuantity(Number(victim.dose), "mg"),
      // The registry's own name, as everywhere else (F-220). Before a route is chosen there
      // is nothing to name, and the line is not drawn at all.
      route: registryRouteName(route ?? "", allRoutes),
      times: doseTimes(
        Number(victim.start),
        vn,
        vn > 1 ? Number(victim.interval) : 0,
      ),
      infusion_hours: null,
    });
  for (const m of medicines) {
    const n = Number(m.doses);
    if (
      blank(m.name) ||
      !ok(m.start, m.doses, m.dose) ||
      n < 1 ||
      (n > 1 && !ok(m.interval))
    )
      continue;
    out.push({
      key: `other:${m.id}`,
      name: m.name.trim(),
      role: "other",
      dose: formatQuantity(Number(m.dose), "mg"),
      // Every other medicine is modelled as oral population pharmacokinetics.
      route: registryRouteName("oral", allRoutes),
      times: doseTimes(Number(m.start), n, n > 1 ? Number(m.interval) : 0),
      infusion_hours: null,
    });
  }
  return out;
}

function MedicineFields({
  index,
  m,
  enzymes,
  onChange,
  onRemove,
}: {
  index: number;
  m: MedicineForm;
  enzymes: EnzymeForm[];
  onChange: (change: (m: MedicineForm) => MedicineForm) => void;
  onRemove?: () => void;
}) {
  const ranges = useRanges();
  const set =
    (k: keyof Omit<MedicineForm, "id" | "effects">) =>
    (e: { target: { value: string } }) =>
      onChange((o) => ({ ...o, [k]: e.target.value }));
  const effect = (id: number) => m.effects[id] ?? NO_EFFECT;
  const setEffect = (id: number, change: (f: EffectForm) => EffectForm) =>
    onChange((o) => ({
      ...o,
      effects: { ...o.effects, [id]: change(o.effects[id] ?? NO_EFFECT) },
    }));
  const toggle = (id: number, mech: Mech) =>
    setEffect(id, (f) => ({
      ...f,
      mechs: f.mechs.includes(mech)
        ? f.mechs.filter((x) => x !== mech)
        : [...f.mechs, mech],
    }));
  const setConst =
    (id: number, k: Exclude<keyof EffectForm, "mechs">) =>
    (e: { target: { value: string } }) =>
      setEffect(id, (f) => ({ ...f, [k]: e.target.value }));
  const label = `Other medicine ${index + 1}`;

  return (
    <fieldset className="vp-panel space-y-3 p-4" data-testid="medicine-row">
      <legend className="px-1 font-semibold">{label}</legend>
      <div className="grid gap-2 sm:grid-cols-2">
        <label className="block sm:col-span-2">
          <span className="block text-sm">Name</span>
          <input
            value={m.name}
            onChange={set("name")}
            className="mt-1 w-full vp-input"
          />
        </label>
        <Num
          label="First dose, on the regimen clock"
          unit="h"
          value={m.start}
          onChange={set("start")}
          hints={ranges.start_h}
        />
        <Num
          label="Dose (by mouth)"
          unit="mg"
          value={m.dose}
          onChange={set("dose")}
          hints={ranges.dose}
        />
        <Num
          label="Number of doses"
          unit=""
          step="1"
          value={m.doses}
          onChange={set("doses")}
          hints={ranges.number_of_doses}
        />
        {Number(m.doses) > 1 && (
          <Num
            label="Time between doses"
            unit="h"
            value={m.interval}
            onChange={set("interval")}
            hints={ranges.dose_interval}
          />
        )}
        <Num
          label="Apparent clearance CL/F"
          unit="L/h"
          value={m.cl}
          onChange={set("cl")}
          hints={ranges.clearance_l_h}
        />
        <Num
          label="Apparent volume V/F"
          unit="L"
          value={m.v}
          onChange={set("v")}
          hints={ranges.volume_l}
        />
        <Num
          label="Absorption rate ka"
          unit="1/h"
          value={m.ka}
          onChange={set("ka")}
          hints={ranges.ka_per_h}
        />
        <Num
          label="Unbound fraction in plasma fu"
          unit="%"
          value={m.fu}
          onChange={set("fu")}
          hints={ranges.fu_percent}
        />
      </div>
      {enzymes.map((e, k) => {
        const f = effect(e.id);
        const on = e.name.trim() || `enzyme ${k + 1}`;
        return (
          <fieldset
            key={e.id}
            className="space-y-1 border-t border-line pt-2"
            data-testid="effect"
          >
            <legend className="text-sm font-semibold">Effect on {on}</legend>
            <div className="flex flex-wrap gap-x-4">
              {(
                [
                  ["reversible", "Reversible inhibition"],
                  ["tdi", "Time-dependent inactivation"],
                  ["induction", "Induction"],
                ] as const
              ).map(([mech, text]) => (
                <label key={mech} className="flex min-h-7 items-center gap-2">
                  <input
                    type="checkbox"
                    className="h-4 w-4"
                    checked={f.mechs.includes(mech)}
                    onChange={() => toggle(e.id, mech)}
                  />
                  {text}
                </label>
              ))}
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {f.mechs.includes("reversible") && (
                <Num
                  // mg/L on the label, mg/L on the wire, so the mg/L band. The umol/L band
                  // that used to be here printed a molar range under a mass unit (F-228).
                  label="Ki (unbound)"
                  unit="mg/L"
                  value={f.ki}
                  onChange={setConst(e.id, "ki")}
                  hints={ranges.concentration_mg_l}
                />
              )}
              {f.mechs.includes("tdi") && (
                <>
                  <Num
                    label="kinact"
                    unit="1/h"
                    value={f.kinact}
                    onChange={setConst(e.id, "kinact")}
                    hints={ranges.kinact_per_h}
                  />
                  <Num
                    label="KI (unbound)"
                    unit="mg/L"
                    value={f.kiInact}
                    onChange={setConst(e.id, "kiInact")}
                    hints={ranges.concentration_mg_l}
                  />
                </>
              )}
              {f.mechs.includes("induction") && (
                <>
                  <Num
                    label="Emax (fold above baseline)"
                    unit=""
                    value={f.emax}
                    onChange={setConst(e.id, "emax")}
                    hints={ranges.emax_fold}
                  />
                  <Num
                    label="EC50 (unbound)"
                    unit="mg/L"
                    value={f.ec50}
                    onChange={setConst(e.id, "ec50")}
                    hints={ranges.concentration_mg_l}
                  />
                </>
              )}
            </div>
          </fieldset>
        );
      })}
      {onRemove && (
        <button type="button" className="vp-btn vp-btn-sm" onClick={onRemove}>
          Remove {label.toLowerCase()}
        </button>
      )}
    </fieldset>
  );
}

const range = (r: Ratio) => `${fmt(r.p05)}× to ${fmt(r.p95)}×`;

function InteractionResults({
  data,
  stale,
}: {
  data: InteractionResponse;
  stale: boolean;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, []);
  const r = data.auc_ratio;
  const s = data.static_check;
  const top = Math.max(...data.with_interaction.p95, ...data.without.p95);
  const several = data.medicines.length > 1;
  const others = several
    ? "the other medicines"
    : (data.medicines[0]?.name ?? "the other medicine");
  return (
    <div
      className={`space-y-4${stale ? " vp-stale" : ""}`}
      data-testid="interaction-results"
      data-stale={stale ? "true" : undefined}
    >
      {/* The result takes focus when it arrives after a minute's wait, so the keyboard and a
          screen reader land on it instead of staying at the top of a form that looks
          unchanged (docs/FAULT_LIST.md F-151). */}
      <h2
        ref={heading}
        tabIndex={-1}
        className="text-xl font-semibold tracking-tight outline-none"
      >
        Interaction result
      </h2>
      <div className="flex flex-wrap items-start gap-4">
        <span data-testid="interaction-grade" className="vp-grade">
          Confidence grade {data.grade}
        </span>
        <ul className="text-sm">
          {data.grade_reasons.map((g) => (
            <li key={g.code}>{g.message}</li>
          ))}
        </ul>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <div className="vp-panel p-4" data-testid="auc-ratio">
          <p className="text-sm">
            {data.drug} exposure with{" "}
            {several ? "all the other medicines together" : others}, divided by
            without (AUC ratio)
          </p>
          <p className="text-2xl font-semibold">
            {fmt(r.p50)}× <span className="text-base font-normal">median</span>
          </p>
          <p>90% of simulated patients: {range(r)}</p>
          <p className="text-sm text-ink-2">
            {data.auc_window}. {data.samples} patients, seed {data.seed}.
          </p>
        </div>
        <div className="vp-panel p-4" data-testid="static-check">
          <p className="text-sm">
            Static cross-check (worst case, median patient)
          </p>
          <p className="text-2xl font-semibold">{fmt(s.ratio_at_peak)}×</p>
          <p>
            Enzyme activity left with every medicine at its peak unbound level:
          </p>
          <ul className="text-sm">
            {Object.entries(s.activity_at_peak).map(([name, a]) => (
              <li key={name}>
                {name}: {fmt(a * 100)}%
              </li>
            ))}
          </ul>
          {!s.same_direction && (
            <p className="text-warning" data-testid="mixed-direction">
              The typed mechanisms push in opposite directions, so the static
              value is not a bound on the dynamic one.
            </p>
          )}
          <p className="text-sm text-ink-2">{s.note}</p>
          <p className="font-mono text-sm">{s.formula}</p>
        </div>
      </div>

      <InteractionMatrix data={data} />

      {data.warnings.length > 0 && (
        <ul className="space-y-1" data-testid="interaction-warnings">
          {data.warnings.map((w) => (
            <li
              key={w}
              className="vp-notice vp-tone-caution"
              data-urgency="Check"
            >
              {w}
            </li>
          ))}
        </ul>
      )}

      <DoseTimeline
        title="Doses simulated"
        /* The server's schedule carries no identity of its own, and two medicines in it can
           share a name, so each row is keyed by its place in the answer (F-105). */
        lines={data.schedule.map((l, i) => ({ ...l, key: `${i}:${l.name}` }))}
        end={data.times.at(-1)}
      />

      <BandChart
        title={`${data.drug} plasma concentration without ${others} (median and 5th to 95th percentile)`}
        times={data.times}
        timeUnit={data.times_unit}
        p05={data.without.p05}
        p50={data.without.p50}
        p95={data.without.p95}
        unit="mcg/L"
        initialLog
        yTopAtLeast={top}
      />
      <BandChart
        title={`${data.drug} plasma concentration with ${several ? "all of them" : others} (same patients, same scale)`}
        times={data.times}
        timeUnit={data.times_unit}
        p05={data.with_interaction.p05}
        p50={data.with_interaction.p50}
        p95={data.with_interaction.p95}
        unit="mcg/L"
        initialLog
        yTopAtLeast={top}
      />

      <div className="grid gap-4 lg:grid-cols-2">
        {data.medicines.map((m) => (
          <BandChart
            key={m.name}
            title={`${m.name}: unbound plasma concentration`}
            times={data.times}
            timeUnit={data.times_unit}
            p05={m.unbound}
            p50={m.unbound}
            p95={m.unbound}
            unit="mcg/L"
            single={{ name: "Typed values", note: data.medicines_note }}
          />
        ))}
        {data.enzymes.map((e) => {
          const curve = e.activity.map((a) => a * 100);
          return (
            <BandChart
              key={e.name}
              title={`${e.name}: activity left (reversible inhibition × enzyme amount)`}
              times={data.times}
              timeUnit={data.times_unit}
              p05={curve}
              p50={curve}
              p95={curve}
              unit="% of normal"
              quantity="Activity"
              single={{
                name: "Activity",
                note: "One curve: it follows from the other medicines' typed values, which have no spread on record.",
              }}
            />
          );
        })}
      </div>

      <details
        className="vp-fold vp-panel px-4 py-1"
        data-testid="interaction-working"
      >
        <summary className="font-semibold">How this was worked out</summary>
        <div className="mt-3 space-y-2 text-sm">
          <p>{data.method}</p>
          <ul className="list-disc pl-4">
            {data.citations.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
          <p>
            Assumptions: {data.assumptions.join(", ")}{" "}
            (docs/MODEL_ASSUMPTIONS.md).
          </p>
        </div>
      </details>
    </div>
  );
}

/**
 * Drug × drug grid (SPEC §11.3 item 5): each cell is how much the column medicine changes the
 * row medicine's exposure. Only the victim's row is modelled; every other cell says so, rather
 * than being left blank, because a blank reads as "no interaction".
 */
function InteractionMatrix({ data }: { data: InteractionResponse }) {
  const names = [data.drug, ...data.medicines.map((m) => m.name)];
  const notModelled = <span className="text-ink-2">Not modelled</span>;
  return (
    <section
      aria-labelledby="matrix-title"
      className="vp-panel space-y-2 p-4"
      data-testid="interaction-matrix"
    >
      <h3 id="matrix-title" className="font-semibold">
        Interaction matrix
      </h3>
      <p className="text-sm">
        Each cell: how much the medicine in the column changes the exposure of
        the medicine in the row (AUC ratio, median and 90% of simulated
        patients).
      </p>
      <div
        className="overflow-x-auto"
        role="region"
        aria-labelledby="matrix-title"
        tabIndex={0}
      >
        <table className="w-full min-w-[36rem] text-sm">
          <thead>
            <tr className="text-left align-bottom">
              <th scope="col" className="py-1 pr-3">
                Exposure of ↓, changed by →
              </th>
              {names.map((n) => (
                <th key={n} scope="col" className="py-1 pr-3">
                  {n}
                </th>
              ))}
              {data.medicines.length > 1 && (
                <th scope="col" className="py-1">
                  All together
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {names.map((row, i) => (
              <tr key={row} className="border-t border-line align-top">
                <th scope="row" className="py-2 pr-3 text-left font-semibold">
                  {row}
                  {i === 0 && (
                    <span className="block font-normal text-ink-2">
                      victim drug
                    </span>
                  )}
                </th>
                {names.map((col, j) => {
                  if (i === j)
                    return (
                      <td key={col} className="py-2 pr-3 text-ink-2">
                        Same medicine
                      </td>
                    );
                  const m = i === 0 ? data.medicines[j - 1] : undefined;
                  if (!m)
                    return (
                      <td key={col} className="py-2 pr-3">
                        {notModelled}
                      </td>
                    );
                  return (
                    <td
                      key={col}
                      className="py-2 pr-3"
                      data-testid={`matrix-cell-${j}`}
                    >
                      <span className="font-semibold tabular-nums">
                        {fmt(m.alone.p50)}×
                      </span>
                      <span className="block tabular-nums">
                        {range(m.alone)}
                      </span>
                      <span className="block text-ink-2">
                        static {fmt(m.static_alone)}×
                      </span>
                      {m.effects.map((e) => (
                        <span key={e} className="block text-ink-2">
                          {ismpText(e)}
                        </span>
                      ))}
                    </td>
                  );
                })}
                {data.medicines.length > 1 && (
                  <td
                    className="py-2"
                    data-testid={i === 0 ? "matrix-together" : undefined}
                  >
                    {i === 0 ? (
                      <>
                        <span className="font-semibold tabular-nums">
                          {fmt(data.auc_ratio.p50)}×
                        </span>
                        <span className="block tabular-nums">
                          {range(data.auc_ratio)}
                        </span>
                      </>
                    ) : (
                      notModelled
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-sm text-ink-2">
        Not modelled: the other medicines' levels come from the values you
        typed, and nothing in this model changes them, including {data.drug}{" "}
        (A-0042).
      </p>
      {data.combination_note && (
        <p className="text-sm" data-testid="combination-note">
          {data.combination_note}
        </p>
      )}
    </section>
  );
}

/**
 * The form, with the registry of refused boxes around it (docs/FAULT_LIST.md F-191).
 *
 * The provider has to sit outside the component that reads the list, so the screen is this
 * wrapper and the form itself is InteractionForm.
 */
export function InteractionSim() {
  return (
    <FieldIssues>
      <InteractionForm />
    </FieldIssues>
  );
}
