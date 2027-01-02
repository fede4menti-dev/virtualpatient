import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";

import { runDeadline, runTimeoutMessage, runTimeoutMs } from "../sim/runLimit";
import { BandChart } from "../components/BandChart";
import { BodyMap } from "../components/BodyMap";
import { isPair, useScenarios } from "../state/scenarios";
import { CompareView } from "./Compare";
import { SaveRun } from "../components/SaveRun";
import { ImportReview } from "./ImportReview";
import type { ReviewedPatient } from "../sim/ingestApi";
import {
  downloadReport,
  listDrugs,
  listRoutes,
  runClinician,
  showUnit,
  type ClinicianRequest,
  type ClinicianResponse,
  courseSpanHours,
  type DrugInfo,
  registryRouteName,
  type RouteListing,
  type Exclusion,
  type Metric,
  type TdmResult,
} from "../sim/clinicianApi";
import { Num } from "../ui/Field";
import { inputStamp, StaleBanner } from "../ui/StaleResult";
import { forSex } from "../sim/rangesApi";
import { useRanges } from "../shell/useRanges";
import { FieldIssues, issuesSentence, useFieldIssues } from "../ui/fieldIssues";
import { INTERRUPTED, useInterruptedRun, useKept } from "../shell/keptState";
import { Link, useLocation } from "react-router";
import { MAX_DOSES, type DoctorPrefill } from "./RegimenBuilder";
import {
  ContextPanelContent,
  useBannerPatient,
  useProvenance,
  useUnsavedWork,
} from "../shell/ShellContext";
import { ConfidenceBadge, type Grade } from "../ui/ConfidenceBadge";
import { routeName } from "../ui/routeNames";
import { SeverityAlert } from "../ui/SeverityAlert";
import { Tabs } from "../ui/Tabs";
import {
  formatCount,
  formatHours,
  formatNumber,
  formatQuantity,
  formatSpan,
  plusMinusInText,
} from "../ui/format";

/**
 * Doctor screen (SPEC §11.3 items 4 and 5, simplified). The clinician enters only what a
 * clinician knows: sex, age, serum creatinine, a short checklist and the regimen. Every drug
 * value comes from the sourced drug model; nothing is pre-filled or assumed silently. Results
 * lead with the answer (bands, never a bare number) and the working is one click away.
 */

const CHECKLIST: [Exclusion, string][] = [
  [
    "acutely_unwell",
    "Acutely unwell (for example intensive care, sepsis or acute kidney injury)",
  ],
  ["liver_disease", "Known liver disease (for example cirrhosis)"],
  [
    "interacting_medicine",
    "Taking a medicine or supplement that interacts with the drug (for example clarithromycin, itraconazole, ritonavir, rifampicin, carbamazepine, St John's wort; not a full list)",
  ],
  ["pregnant", "Pregnant"],
];

type Run =
  | { kind: "idle" }
  | {
      kind: "running";
      started: number;
      prev?: { data: ClinicianResponse; req: ClinicianRequest };
    }
  | {
      kind: "error";
      message: string;
      /** What was on screen when the run was refused: a typo never throws a finished run away. */
      prev?: { data: ClinicianResponse; req: ClinicianRequest };
    }
  | { kind: "done"; data: ClinicianResponse; req: ClinicianRequest };

/** ISMP form, 3 significant figures, never a trailing zero (brief §6.3). */
const fmt = (x: number) => formatNumber(x);
/** Plasma clearance is reported in litres per hour throughout the engine. */
const CLEARANCE_UNIT = "L/h";

/** This screen's infusion box is in minutes; the span is worked out in hours. */
const MINUTES_PER_HOUR = 60;

function DoctorForm() {
  const issues = useFieldIssues();
  const ranges = useRanges();
  // A regimen handed over from the Regimen Builder fills the regimen fields only; the patient
  // fields and the checklist are still for the clinician to answer.
  const prefill = (useLocation().state as { prefill?: DoctorPrefill } | null)
    ?.prefill;
  const [drugs, setDrugs] = useState<DrugInfo[] | string | null>(null);
  const [allRoutes, setAllRoutes] = useState<RouteListing[]>([]);
  // Kept across tab switches and navigation: see src/shell/keptState.ts. In memory only.
  const [sex, setSex] = useKept<"female" | "male" | null>("doctor.sex", null);
  const [age, setAge] = useKept("doctor.age", "");
  const [creat, setCreat] = useKept("doctor.creat", "");
  const [excl, setExcl] = useKept<Exclusion[]>("doctor.excl", []);
  const [none, setNone] = useKept("doctor.none", false);
  const [drug, setDrug] = useKept("doctor.drug", prefill?.drug ?? "");
  // useKept, like every other field on this screen. These two were plain useState, so
  // switching to another tab and back cleared the route and the infusion length while the
  // rest of the form survived: the screen then compared a filled form against the result it
  // had and branded a correct result "out of date" (F-233).
  const [route, setRoute] = useKept<ClinicianRequest["route"] | null>(
    "doctor.route",
    prefill?.route ?? null,
  );
  const [duration, setDuration] = useKept(
    "doctor.duration",
    prefill?.durationMinutes ?? "",
  );
  const [dose, setDose] = useKept("doctor.dose", prefill?.dose ?? "");
  const [doses, setDoses] = useKept("doctor.doses", prefill?.doses ?? "1");
  const [interval, setInterval] = useKept(
    "doctor.interval",
    prefill?.interval ?? "",
  );
  // The cap the server enforces, read from it rather than written down twice. No cap at all
  // until the server has said what it is: a fallback number would either invent a limit the
  // server does not have or, if it guessed low, refuse a level the server would accept. The
  // server's own refusal stays the backstop either way.
  const maxLevels = ranges.n_levels?.[0]?.high ?? Infinity;
  const [levels, setLevels] = useKept<{ t: string; c: string }[]>(
    "doctor.levels",
    [],
  );
  const [assayCv, setAssayCv] = useKept("doctor.assayCv", "");
  const [assaySd, setAssaySd] = useKept("doctor.assaySd", "");
  // The result survives leaving the screen, like the inputs: switching to the Simple model tab
  // and back used to throw away a finished run of 1,000 patients with no warning
  // (docs/FAULT_LIST.md F-112). In memory only, never on disk (SPEC §12).
  const [run, setRun] = useKept<Run>("doctor.run", { kind: "idle" });
  // The inputs the shown result was worked out from. Compared with the form on every render,
  // so an edited field marks the result stale instead of leaving it looking current.
  const [ranWith, setRanWith] = useKept<string | null>("doctor.ranWith", null);
  const stamp = inputStamp([
    sex,
    age,
    creat,
    drug,
    route,
    duration,
    dose,
    doses,
    interval,
    none,
    excl.join(","),
    levels.map((l) => `${l.t}@${l.c}`).join(";"),
    assayCv,
    assaySd,
  ]);
  const stale = ranWith !== null && ranWith !== stamp;
  // Typed work the shown result does not account for yet.
  const emptyStamp = inputStamp([
    null,
    "",
    "",
    "",
    null,
    "",
    "",
    "1",
    "",
    false,
    "",
    "",
    "",
    "",
  ]);
  // Anything typed at all, not just anything typed since the last run. Nothing on this screen
  // is kept at rest (SPEC §12), so a reload throws away the form AND the result it produced.
  // Comparing against the last run made the footer read "Nothing unsaved" at exactly the
  // moment there was a result worth losing (docs/FAULT_LIST.md F-239).
  useUnsavedWork(stamp !== emptyStamp);
  const shown =
    run.kind === "done"
      ? run
      : run.kind === "running" || run.kind === "error"
        ? run.prev
        : undefined;
  // The footer says which evidence and which code produced the result on screen (F-126).
  // A stale result still names what produced it; the staleness is said elsewhere.
  useProvenance(
    shown
      ? {
          kb: shown.data.snapshot.drug_bundle,
          commit: shown.data.snapshot.code_commit,
          solver: shown.data.snapshot.solver,
        }
      : null,
  );
  useBannerPatient(
    shown && !stale
      ? {
          id: "Unsaved patient",
          ageYears: shown.req.age.value,
          sex: shown.req.sex === "female" ? "F" : "M",
          weightKg: null,
          egfr: {
            value: shown.data.kidney.egfr_ml_min_173,
            unit: "mL/min/1.73m^2",
            method: shown.data.kidney.citation,
          },
          allergies: [],
        }
      : null,
  );
  const { a: scenarioA, keepA: setScenarioA, setLatest } = useScenarios();
  // The latest finished run is scenario B on the Compare page.
  const latestRun = run.kind === "done" ? run : null;
  useEffect(() => {
    if (latestRun) setLatest({ req: latestRun.req, data: latestRun.data });
  }, [latestRun, setLatest]);
  // The confirmation names the run it covers, and is dropped the moment the form stops
  // matching it: "Report saved as …" used to sit next to a form that no longer produced
  // that file (docs/FAULT_LIST.md F-133).
  const [report, setReport] = useState<{ stamp: string; text: string } | null>(
    null,
  );
  const [writing, setWriting] = useState(false);
  const [imported, setImported] = useState<ReviewedPatient | null>(null);
  const onBuilt = (p: ReviewedPatient) => {
    setImported(p);
    // Every field the file covers is replaced, and every field it does not is cleared. A
    // second file used to leave the first patient's values in the boxes while the panel
    // said those fields were not in the file.
    setSex(p.sex);
    setAge(p.age_years === null ? "" : String(p.age_years));
    setCreat(p.creatinine_umol_l === null ? "" : String(p.creatinine_umol_l));
  };
  const abort = useRef<AbortController | null>(null);
  // A run left in flight when the reader went elsewhere: no controller came back with it,
  // so it is reported as interrupted rather than left spinning (shared with the expert
  // tabs, F-197).
  useInterruptedRun(
    setRun,
    abort,
    (r): Run => ({
      kind: "error",
      message: INTERRUPTED,
      // Keep whatever finished result was on screen: an interrupted run is a reason to
      // say so, not a reason to throw away the last answer the reader had.
      prev: r.kind === "running" ? r.prev : undefined,
    }),
  );

  useEffect(() => {
    void listDrugs().then((o) => setDrugs(o.ok ? o.data : o.message));
    void listRoutes().then((o) => setAllRoutes(o.ok ? o.data : []));
  }, []);

  const chosen = Array.isArray(drugs)
    ? drugs.find((d) => d.id === drug)
    : undefined;
  const many = Number(doses) > 1;
  // The span the server will work out, and the longest it will simulate, both read from the
  // server rather than written down here. Each box bounds its own value, so 200 doses 24 h
  // apart passes every band and is 4,800 hours of simulation, refused only after the click
  // (docs/FAULT_LIST.md F-245).
  const window = ranges.observation_window?.[0]?.high;
  const longest = ranges.simulated_window?.[0]?.high;
  const span =
    window === undefined
      ? null
      : courseSpanHours(
          Number(doses),
          interval === "" ? null : Number(interval),
          duration === "" ? null : Number(duration) / MINUTES_PER_HOUR,
          window,
        );
  const tooLong =
    span !== null && longest !== undefined && span > longest ? span : null;

  const toggle = (e: Exclusion) => {
    setNone(false);
    setExcl((o) => (o.includes(e) ? o.filter((x) => x !== e) : [...o, e]));
  };

  /**
   * What is still missing, or the request.
   *
   * Every problem at once, not the first one: a tester fixed the route, pressed Simulate,
   * and was told to choose a route again, because the message on screen was the one from
   * the previous press and the next problem was the empty infusion time (F-039).
   */
  const build = (): ClinicianRequest | string[] => {
    const missing = [
      sex === null && "Choose the patient's sex.",
      (age === "" || creat === "") && "Enter age and serum creatinine.",
      excl.length === 0 &&
        !none &&
        'Answer the checklist: tick what applies, or tick "None of these apply".',
      !chosen && "Choose a medicine.",
      route === null && "Choose a route.",
      route === "iv_infusion" &&
        duration === "" &&
        "Enter how long each infusion runs.",
      (dose === "" || doses === "") &&
        "Enter the dose and the number of doses.",
      many && interval === "" && "Enter the time between doses.",
      tooLong !== null &&
        `This course covers ${formatHours(tooLong)} of simulation, and the longest this app ` +
          `simulates is ${formatHours(longest ?? 0)}. Shorten the course, or space the doses ` +
          "more closely.",
      levels.some((l) => l.t === "" || l.c === "") &&
        "Fill in or remove every measured level row.",
      levels.length > 0 &&
        (assayCv === "" || assaySd === "") &&
        "Enter your laboratory's assay error (CV and SD) to use measured levels.",
      // A number that is typed but not usable was not "missing", so pressing Simulate with
      // -5 in the dose box did nothing at all (docs/FAULT_LIST.md F-116).
      ...(
        [
          ["Age", age],
          ["Serum creatinine", creat],
          ["Dose", dose],
          ["Number of doses", doses],
          ["Infusion time", duration],
          ["Time between doses", interval],
        ] as const
      ).map(([what, text]) =>
        text.trim() !== "" && !(Number(text) > 0)
          ? `${what} must be a number greater than 0. "${text.trim()}" cannot be used.`
          : false,
      ),
    ].filter((x): x is string => typeof x === "string");
    if (missing.length > 0) return missing;
    if (sex === null || !chosen || route === null) return missing; // for the type checker
    return {
      sex,
      age: { value: Number(age), unit: "year" },
      creatinine: { value: Number(creat), unit: "umol/L" },
      exclusions: excl,
      confirmed_none: none,
      drug: chosen.id,
      route,
      ...(route === "iv_infusion"
        ? { infusion_duration: { value: Number(duration), unit: "min" } }
        : {}),
      dose: { value: Number(dose), unit: "mg" },
      number_of_doses: Number(doses),
      ...(many ? { interval: { value: Number(interval), unit: "h" } } : {}),
      ...(levels.length > 0
        ? {
            tdm: {
              levels: levels.map((l) => ({
                time_after_first_dose: { value: Number(l.t), unit: "h" },
                level: { value: Number(l.c), unit: "ug/L" },
              })),
              assay_error: {
                cv: { value: Number(assayCv), unit: "percent" },
                sd: { value: Number(assaySd), unit: "ug/L" },
              },
            },
          }
        : {}),
    };
  };

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const req = build();
    if (Array.isArray(req)) {
      // Take the reader to the first thing that is missing, instead of leaving them to find
      // it in a form of forty boxes (F-084). The form's own message lists them all.
      const form = e.currentTarget as HTMLFormElement;
      form.dataset.checked = "true";
      const first = form.querySelector<HTMLElement>(
        "input:invalid, select:invalid, textarea:invalid",
      );
      first?.focus();
      first?.scrollIntoView({ block: "center", behavior: "smooth" });
      setRun((r) => ({
        kind: "error",
        message: req.join(" "),
        prev:
          r.kind === "done"
            ? { data: r.data, req: r.req }
            : r.kind === "idle"
              ? undefined
              : r.prev,
      }));
      return;
    }
    abort.current?.abort();
    const ctl = new AbortController();
    abort.current = ctl;
    setRun((r) => ({
      kind: "running",
      started: performance.now(),
      prev: r.kind === "done" ? { data: r.data, req: r.req } : undefined,
    }));
    setRanWith(stamp);
    const deadline = runDeadline(ctl);
    const out = await runClinician(req, ctl.signal);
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
        ? { kind: "done", data: out.data, req }
        : {
            kind: "error",
            message: out.message,
            prev: r.kind === "running" ? r.prev : undefined,
          },
    );
  };

  return (
    <div className="space-y-4">
      <div
        role="note"
        data-testid="doctor-warning"
        className="vp-notice vp-tone-caution"
        data-urgency="Caution"
      >
        <strong>Research demo.</strong> Drug values come from published studies,
        but nobody has checked them yet, and the body is a reference adult, not
        this patient. Results are grade D and must not inform any treatment.
      </div>

      <ImportReview onBuilt={onBuilt} />
      {prefill && (
        <p
          role="status"
          className="vp-panel p-4 text-sm"
          data-testid="prefill-note"
        >
          The regimen below was filled in from the Regimen Builder. Check it,
          then enter the patient and answer the checklist.
          {prefill.durationMinutes !== "" && (
            <>
              {" "}
              The builder asks how long each infusion runs in hours; this screen
              asks in minutes, so it was converted to{" "}
              {formatNumber(Number(prefill.durationMinutes))} minutes.
            </>
          )}
        </p>
      )}
      {imported && (
        <div
          role="status"
          className="vp-panel p-4 text-sm"
          data-testid="import-applied"
        >
          <p className="font-semibold">
            Filled in from the reviewed file. Check each value below before
            simulating.
          </p>
          {imported.missing.length > 0 && (
            <p>
              Not in the file and now empty, enter by hand:{" "}
              {imported.missing.join(", ")}.
            </p>
          )}
          {imported.allergies.length > 0 && (
            <p>Allergies: {imported.allergies.join(", ")}.</p>
          )}
          {imported.medications.length > 0 && (
            <p>
              Medicines in the file (check the checklist below against these):{" "}
              {imported.medications.join(", ")}.
            </p>
          )}
          {imported.conditions.length > 0 && (
            <p>Conditions: {imported.conditions.join(", ")}.</p>
          )}
          {imported.weight_kg !== null && (
            <p>
              Weight {imported.weight_kg} kg
              {imported.height_cm !== null
                ? `, height ${imported.height_cm} cm`
                : ""}
              : not used yet (the body is not scaled to the patient, A-0023).
            </p>
          )}
          <p className="text-ink-2">{imported.audit_note}</p>
        </div>
      )}
      <form
        onSubmit={onSubmit}
        // The boxes keep required, min and max for assistive technology and the constraint
        // API; what is turned off is the browser's own grey bubble, which fired first and
        // hid this screen's message, the one that names every missing field (F-084).
        noValidate
        className="space-y-4"
        aria-label="Doctor screen inputs"
      >
        <div className="grid gap-4 md:grid-cols-3">
          <fieldset className="space-y-2">
            <legend className="font-semibold">Patient</legend>
            <div className="flex gap-4" role="radiogroup" aria-label="Sex">
              {(["female", "male"] as const).map((s) => (
                <label key={s} className="flex min-h-7 items-center gap-2">
                  <input
                    type="radio"
                    name="doc-sex"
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
              positive
              unit="years"
              value={age}
              hints={ranges.age}
              onChange={(e) => setAge(e.target.value)}
            />
            <Num
              label="Serum creatinine"
              positive
              unit="umol/L"
              value={creat}
              hints={forSex(ranges.serum_creatinine, sex)}
              onChange={(e) => setCreat(e.target.value)}
            />
          </fieldset>

          <fieldset className="space-y-2">
            <legend className="font-semibold">Medicine</legend>
            {drugs === null && <p className="text-sm">Loading medicines…</p>}
            {typeof drugs === "string" && (
              <p role="alert" className="text-sm text-critical">
                {drugs}
              </p>
            )}
            {/* A server with no drug model looked exactly like one that was about to work:
                the select held only "Choose…" and Simulate did nothing visible
                (docs/FAULT_LIST.md F-116). */}
            {Array.isArray(drugs) && drugs.length === 0 && (
              <p
                role="status"
                className="vp-notice vp-tone-caution text-sm"
                data-testid="no-drugs"
              >
                No medicine with a model is available on this server, so nothing
                can be simulated here. The drug library is loaded from the
                evidence knowledge base; a server started without it lists none.
              </p>
            )}
            {/* How much of a drug library there is, said in the form rather than left for
                the reader to work out from a picker with one entry in it
                (docs/FAULT_LIST.md F-132). */}
            {Array.isArray(drugs) && drugs.length > 0 && (
              <p
                role="status"
                className="text-sm text-ink-2"
                data-testid="drug-count"
              >
                {drugs.length === 1
                  ? `One medicine has a model so far: ${drugs[0]!.name}. Every run on this screen is a run of that model.`
                  : `${formatCount(drugs.length)} medicines have a model so far.`}
              </p>
            )}
            {Array.isArray(drugs) && drugs.length > 0 && (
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
                  className="w-full vp-input"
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
                {chosen.routes.map((r) => (
                  <label
                    key={r}
                    className="flex min-h-7 items-center gap-2"
                    data-testid={`route-${r}`}
                  >
                    <input
                      type="radio"
                      name="doc-route"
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
                    data-testid={`blocked-${r}`}
                  >
                    <span className="font-semibold">
                      {r === "oral" ? "Oral" : r}:
                    </span>{" "}
                    {why}
                  </p>
                ))}
                {allRoutes.some((x) => x.status === "not_modelled") && (
                  <details
                    className="vp-fold text-sm"
                    data-testid="unmodelled-routes"
                  >
                    <summary>
                      Other routes (
                      {
                        allRoutes.filter((x) => x.status === "not_modelled")
                          .length
                      }{" "}
                      not modelled yet)
                    </summary>
                    <p className="mt-1 text-ink-2">
                      No absorption model exists for these yet, so they are
                      blocked for every drug:{" "}
                      {allRoutes
                        .filter((x) => x.status === "not_modelled")
                        .map((x) => x.name)
                        .join(", ")}
                      .
                    </p>
                  </details>
                )}
              </div>
            )}
          </fieldset>

          <fieldset className="space-y-2">
            <legend className="font-semibold">Regimen</legend>
            <Num
              label="Dose"
              positive
              unit="mg"
              value={dose}
              hints={ranges.dose}
              onChange={(e) => setDose(e.target.value)}
            />
            {route === "iv_infusion" && (
              <Num
                label="Infusion duration (each dose)"
                unit="minutes"
                positive
                hints={ranges.infusion_minutes}
                value={duration}
                onChange={(e) => setDuration(e.target.value)}
              />
            )}
            <Num
              label="Number of doses"
              unit=""
              integer
              min="1"
              max={String(MAX_DOSES)}
              hints={ranges.number_of_doses}
              value={doses}
              onChange={(e) => setDoses(e.target.value)}
            />
            {many && (
              <Num
                label="Time between doses"
                unit="hours"
                hints={[
                  // Two bands, because two things bound the gap between doses: the gap
                  // itself, and the window the whole course has to fit inside. Both come
                  // from the server that enforces them, so the reader sees the course limit
                  // before filling in 200 doses and being refused (F-222).
                  ...(ranges.dose_interval ?? []),
                  ...(ranges.simulated_window ?? []),
                ]}
                value={interval}
                onChange={(e) => setInterval(e.target.value)}
              />
            )}
          </fieldset>
        </div>

        <fieldset className="space-y-1">
          <legend className="font-semibold">Does any of these apply?</legend>
          <p className="text-sm text-ink-2">
            The model only covers adults like the people it was built from.
            Anything ticked here stops the run and says why.
          </p>
          {CHECKLIST.map(([id, text]) => (
            <label key={id} className="flex min-h-7 items-center gap-2">
              <input
                type="checkbox"
                className="h-4 w-4"
                checked={excl.includes(id)}
                onChange={() => toggle(id)}
              />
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

        <fieldset className="space-y-2" data-testid="levels-fieldset">
          <legend className="font-semibold">
            Measured drug levels (optional)
          </legend>
          <p className="text-sm text-ink-2">
            If the patient's plasma level has been measured, the result is
            updated for this patient (Bayesian update). Enter when each sample
            was drawn, counted from the first dose.
          </p>
          {levels.map((l, i) => (
            <div
              key={i}
              className="flex flex-wrap items-end gap-3"
              data-testid="level-row"
            >
              <Num
                label={`Level ${i + 1}: time after first dose`}
                unit="hours"
                // Not ranges.horizon: that band bounds the simulation window and starts at
                // 1 hour, so it refused a level drawn half an hour after the dose as
                // physically impossible, which it plainly is not (F-228).
                hints={ranges.level_time_h}
                value={l.t}
                onChange={(e) =>
                  setLevels((o) =>
                    o.map((x, j) =>
                      j === i ? { ...x, t: e.target.value } : x,
                    ),
                  )
                }
              />
              <Num
                label={`Level ${i + 1}: plasma concentration`}
                unit="mcg/L"
                hints={ranges.concentration_mcg_l}
                value={l.c}
                onChange={(e) =>
                  setLevels((o) =>
                    o.map((x, j) =>
                      j === i ? { ...x, c: e.target.value } : x,
                    ),
                  )
                }
              />
              <button
                type="button"
                className="vp-btn vp-btn-sm"
                onClick={() => setLevels((o) => o.filter((_, j) => j !== i))}
              >
                Remove level {i + 1}
              </button>
            </div>
          ))}
          {/* Capped at what the server takes, from the server. The button had no cap, so the
              21st level was typed in full and then refused by Pydantic with a message naming
              an internal model (docs/FAULT_LIST.md F-239). */}
          <button
            type="button"
            className="vp-btn vp-btn-sm"
            disabled={levels.length >= maxLevels}
            onClick={() => setLevels((o) => [...o, { t: "", c: "" }])}
          >
            Add a measured level
          </button>
          {levels.length >= maxLevels && (
            <p
              role="status"
              className="vp-field-help"
              data-testid="levels-full"
            >
              {formatCount(maxLevels)} levels is as many as one run is updated
              with. Remove one to add another.
            </p>
          )}
          {levels.length > 0 && (
            <div className="flex flex-wrap gap-3">
              <Num
                label="Assay CV (from your lab)"
                unit="%"
                value={assayCv}
                onChange={(e) => setAssayCv(e.target.value)}
                hints={ranges.cv_percent}
              />
              <Num
                label="Assay SD at low levels (from your lab)"
                unit="mcg/L"
                value={assaySd}
                onChange={(e) => setAssaySd(e.target.value)}
                // The box asks for mcg/L and the value is sent as ug/L, which is the same
                // unit. The band must be the mcg/L one: the mg/L band printed a limit a
                // thousand times too small beneath a mcg/L label (F-228).
                hints={ranges.concentration_mcg_l}
              />
              <p className="w-full text-sm text-ink-2">
                No default is used: the assay error decides how much the
                measured levels count against the population model.
              </p>
            </div>
          )}
        </fieldset>

        {tooLong !== null && (
          <p
            className="vp-notice vp-tone-caution"
            data-urgency="Check"
            data-testid="course-too-long"
          >
            This course covers {formatHours(tooLong)} of simulation, and the
            longest this app simulates is {formatHours(longest ?? 0)}. Shorten
            the course, or space the doses more closely.
          </p>
        )}

        <div className="vp-actionbar">
          <button
            type="submit"
            disabled={
              run.kind === "running" || issues.length > 0 || tooLong !== null
            }
            className="vp-btn vp-btn-primary w-full md:w-auto"
          >
            {run.kind === "running" ? "Simulating…" : "Simulate"}
          </button>
          {run.kind === "running" && (
            <button
              type="button"
              className="vp-btn w-full md:w-auto"
              onClick={() => {
                abort.current?.abort();
                setRun((r) => ({
                  kind: "error",
                  message:
                    "Stopped before it finished, so there is no result for these inputs.",
                  prev: r.kind === "running" ? r.prev : undefined,
                }));
              }}
            >
              Stop
            </button>
          )}
          {run.kind === "running" && (
            <RunProgress
              started={run.started}
              what={
                levels.length > 0
                  ? "Simulating and updating with the measured levels"
                  : "Simulating 1,000 virtual patients"
              }
            />
          )}
        </div>
        {issues.length > 0 && (
          <p
            role="alert"
            className="vp-field-message vp-field-message-blocking"
            data-testid="doctor-blocked"
          >
            {issuesSentence(issues, "Simulate")}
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
      </form>

      <StaleBanner ranWith={ranWith} now={stamp} />
      {run.kind === "done" && (
        <DoctorResults
          key={run.data.snapshot.snapshot_id}
          stale={stale}
          data={run.data}
          req={run.req}
          actions={
            <div
              className="flex flex-wrap items-center gap-2"
              data-testid="doctor-actions"
            >
              <button
                type="button"
                className="vp-btn"
                disabled={writing}
                aria-busy={writing || undefined}
                onClick={() => {
                  // One at a time: double-clicking used to start a second and a third
                  // seventeen-second server run and save the same file three times (F-045).
                  if (writing) return;
                  const req = run.req;
                  setWriting(true);
                  setReport({ stamp, text: "Preparing the report…" });
                  void downloadReport(req).then((o) => {
                    setWriting(false);
                    if (!o.ok) return setReport({ stamp, text: o.message });
                    const url = URL.createObjectURL(o.data.blob);
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = o.data.name;
                    a.click();
                    URL.revokeObjectURL(url);
                    setReport({
                      stamp,
                      text: `Report saved as ${o.data.name}.`,
                    });
                  });
                }}
              >
                {writing ? "Preparing the report…" : "Download report (HTML)"}
              </button>
              <Link to="/reports" className="vp-btn">
                Print report
              </Link>
              <button
                type="button"
                className="vp-btn"
                onClick={() => setScenarioA({ req: run.req, data: run.data })}
              >
                Keep as scenario A for comparison
              </button>
              {report && report.stamp === stamp && (
                <p role="status" className="text-sm" data-testid="report-note">
                  {report.text}
                </p>
              )}
            </div>
          }
        />
      )}
      {latestRun && scenarioA && isPair(scenarioA, latestRun) && (
        <CompareView
          a={scenarioA}
          b={{ req: latestRun.req, data: latestRun.data }}
          onClear={() => setScenarioA(null)}
        />
      )}
      {scenarioA && !isPair(scenarioA, latestRun) && (
        <p className="text-sm" data-testid="scenario-a-kept">
          Scenario A kept. Change one thing above and press Simulate to compare.
        </p>
      )}
      {run.kind === "done" && (
        <SaveRun
          key={`save-${run.data.snapshot.snapshot_id}`}
          req={run.req}
          data={run.data}
        />
      )}
      {run.kind === "running" && run.prev && (
        <div
          className="vp-busy"
          aria-busy="true"
          data-testid="doctor-results-stale"
        >
          <p className="mb-2 text-sm font-semibold">
            Showing the previous result until the new one is ready.
          </p>
          <DoctorResults data={run.prev.data} still />
        </div>
      )}
      {run.kind === "error" && run.prev && (
        <div className="vp-stale" data-testid="doctor-results-kept">
          <p className="mb-2 text-sm font-semibold">
            The run above was refused, so this is still the last result that
            finished. It was worked out from the inputs as they were then, not
            as they are now.
          </p>
          <DoctorResults data={run.prev.data} still />
        </div>
      )}
    </div>
  );
}

function Headline({ m }: { m: Metric }) {
  return (
    <div className="vp-readout">
      <p className="text-sm font-semibold text-ink-2">{m.name}</p>
      <p className="mt-1">
        <span className="vp-readout-value">{fmt(m.p50)}</span>{" "}
        <span className="vp-readout-unit">{showUnit(m.unit)} median</span>
      </p>
      <RangeBar m={m} />
      <p className="text-sm text-ink-2">
        <span className="sr-only">
          90% of simulated patients: {formatSpan(m.p05, m.p95, m.unit)}
        </span>
        <span aria-hidden="true">
          90% of simulated patients{hasBar(m) ? ", on a log scale" : ""}
          {hasBar(m) ? "" : `: ${formatSpan(m.p05, m.p95, m.unit)}`}
        </span>
      </p>
    </div>
  );
}

/** Whether a metric's range can be drawn: a log scale needs a positive, non-zero span. */
function hasBar(m: Metric): boolean {
  return m.p05 > 0 && m.p95 > m.p05;
}

/**
 * The 5th to 95th percentile as a bar with the median marked, on a log scale so a skewed
 * range reads honestly.
 *
 * Its ends are printed. Unlabelled, with no scale and no caption, it read as a progress bar
 * in the most important tile on the screen (docs/FAULT_LIST.md F-089). The numbers are also
 * in the sentence under it, which is what a screen reader is given.
 */
function RangeBar({ m }: { m: Metric }) {
  if (!hasBar(m)) return null;
  const lo = Math.log(m.p05);
  const span = Math.log(m.p95) - lo;
  const mid =
    ((Math.log(Math.min(Math.max(m.p50, m.p05), m.p95)) - lo) / span) * 100;
  return (
    <div className="flex items-center gap-2" aria-hidden="true">
      <span className="shrink-0 text-xs tabular-nums text-ink-2">
        {fmt(m.p05)}
      </span>
      <div className="vp-range grow">
        <span className="vp-range-track" />
        <span className="vp-range-mid" style={{ left: `${mid}%` }} />
      </div>
      <span className="shrink-0 text-xs tabular-nums text-ink-2">
        {fmt(m.p95)}
      </span>
    </div>
  );
}

/** U9 Doherty threshold: the run shows movement within the first frame and counts seconds. */
/** Past this, a run is not "a few seconds" any more and the text stops saying so. */
const SLOW_RUN_S = 20;

/** The browser tests shorten it; nothing in the app writes it. */
function slowRunS(): number {
  const override = (window as unknown as { __vpSlowRunS?: unknown })
    .__vpSlowRunS;
  return typeof override === "number" && override > 0 ? override : SLOW_RUN_S;
}

function RunProgress({ started, what }: { started: number; what: string }) {
  const [now, setNow] = useState(started);
  useEffect(() => {
    const id = window.setInterval(() => setNow(performance.now()), 250);
    return () => window.clearInterval(id);
  }, []);
  const seconds = (now - started) / 1000;
  return (
    <div className="mt-2 space-y-1" data-testid="run-progress">
      <div className="vp-progress" aria-hidden="true">
        <span />
      </div>
      {/* The text used to promise "usually a few seconds" however long it had been running
          (docs/FAULT_LIST.md F-111). Past SLOW_RUN_S it says what is actually true. */}
      <p className="text-sm text-ink-2" role="status">
        {what}: {seconds.toFixed(0)} s so far
        {seconds < slowRunS()
          ? ", usually a few seconds."
          : ". This is longer than usual. Stop ends it; nothing is saved either way."}
      </p>
    </div>
  );
}

function TdmSection({
  tdm,
  data,
}: {
  tdm: TdmResult;
  data: ClinicianResponse;
}) {
  const b = tdm.clearance_before;
  const a = tdm.clearance_after;
  return (
    <section className="vp-panel space-y-3 p-4" data-testid="tdm-section">
      <h3 className="text-lg font-semibold">
        Updated with {tdm.n_levels} measured level
        {tdm.n_levels === 1 ? "" : "s"} (Bayesian update)
      </h3>
      <p data-testid="tdm-clearance">
        Plasma clearance before: {formatQuantity(b.p50, CLEARANCE_UNIT)} (90%
        range {formatSpan(b.p05, b.p95, CLEARANCE_UNIT)}). After: most likely{" "}
        {formatQuantity(a.most_likely ?? a.p50, CLEARANCE_UNIT)} (90% range{" "}
        {formatSpan(a.p05, a.p95, CLEARANCE_UNIT)}).
      </p>
      {tdm.warnings.length > 0 && (
        <ul className="space-y-1" data-testid="tdm-warnings">
          {tdm.warnings.map((w) => (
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
      <div className="grid gap-3 md:grid-cols-3" data-testid="tdm-headline">
        {tdm.headline_after.map((m) => (
          <Headline key={m.name} m={m} />
        ))}
      </div>
      <BandChart
        title={`${data.drug} plasma concentration, after using the measured levels (median and 5th to 95th percentile)`}
        times={data.times}
        timeUnit={data.times_unit}
        p05={tdm.plasma_after.p05}
        p50={tdm.plasma_after.p50}
        p95={tdm.plasma_after.p95}
        unit={showUnit(tdm.plasma_after.unit)}
        initialLog
        points={tdm.measured_times.map((t, i) => ({
          t,
          c: tdm.measured_levels[i]!,
        }))}
        yTopAtLeast={Math.max(...data.plasma.p95)}
      />
      <table className="text-sm" data-testid="tdm-levels">
        <caption className="text-left font-semibold">
          Measured levels and how well the updated model fits them
        </caption>
        <thead>
          <tr>
            <th scope="col" className="pr-4 text-left">
              Time after first dose (h)
            </th>
            <th scope="col" className="pr-4 text-right">
              Measured (mcg/L)
            </th>
            <th scope="col" className="text-right">
              Distance from the updated curve (assay SDs)
            </th>
          </tr>
        </thead>
        <tbody>
          {tdm.measured_times.map((t, i) => (
            <tr key={t}>
              <td className="pr-4">{fmt(t)}</td>
              <td className="pr-4 text-right">
                {fmt(tdm.measured_levels[i]!)}
              </td>
              <td className="text-right">
                {formatNumber(tdm.weighted_residuals[i]!, 2)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <details className="vp-fold">
        <summary className="text-sm">How the update works</summary>
        <div className="mt-2 space-y-1 text-sm">
          <p className="font-mono text-xs">{tdm.method}</p>
          <p>
            Full posterior: {tdm.proposals} proposals, effective sample size{" "}
            {tdm.effective_sample_size.toFixed(0)}. Only liver clearance is
            updated; everything else stays as in the model. Assumptions:{" "}
            {tdm.assumptions.join(", ")}.
          </p>
          <p>{tdm.citation}</p>
        </div>
      </details>
    </section>
  );
}

function doseMarks(req: ClinicianRequest | undefined, timeUnit: string) {
  if (!req || timeUnit !== "h") return undefined;
  const every =
    req.number_of_doses > 1 && req.interval?.unit === "h"
      ? req.interval.value
      : null;
  if (req.number_of_doses > 1 && every === null) return undefined;
  const what = `${req.dose.value} ${showUnit(req.dose.unit)}`;
  return Array.from({ length: req.number_of_doses }, (_, i) => ({
    t: i * (every ?? 0),
    label: `Dose ${i + 1}, ${what}`,
  }));
}

type ResultTab = "levels" | "check" | "working";

const ROUTE_IN_A_SENTENCE: Readonly<Record<string, string>> = {
  iv_bolus: "intravenous",
  iv_infusion: "intravenous infusion",
  oral: "oral",
};

function DoctorResults({
  data,
  req,
  still = false,
  stale = false,
  actions,
}: {
  data: ClinicianResponse;
  req?: ClinicianRequest;
  still?: boolean;
  /** The inputs have changed since these numbers were worked out. */
  stale?: boolean;
  actions?: ReactNode;
}) {
  const c = data.clearance_check;
  const k = data.kidney;
  const heading = useRef<HTMLHeadingElement>(null);
  const [tab, setTab] = useState<ResultTab>(data.tdm ? "levels" : "check");
  useEffect(() => {
    if (still || !heading.current) return;
    // New result: bring its header to the top (below the sticky header) and move focus there.
    heading.current.focus({ preventScroll: true });
    heading.current.closest("section")?.scrollIntoView({ block: "start" });
  }, [still]);
  const tid = (id: string) => (still ? undefined : id);
  const warnings = [...k.flags, ...(data.tdm?.warnings ?? [])];
  // The headline names the route the result is FOR. Calling an oral result "intravenous"
  // was a real fault on this screen: a reader who skims the heading and the numbers would
  // have taken an oral exposure for an intravenous one, which differ threefold here.
  // This table names the three routes a model covers today, in the words a clinician uses in
  // a sentence; the shared plain-words table covers the other twenty-one, in words a patient
  // would use. Both are wanted: "oral" belongs in a clinical heading and "by mouth" in a
  // column someone skims. What was wrong was the fallback: a route in neither put its raw id,
  // "iv_bolus", into a heading (docs/FAULT_LIST.md F-239).
  const route =
    ROUTE_IN_A_SENTENCE[data.route] ?? routeName(data.route).toLowerCase();
  const tabs = [
    ...(data.tdm
      ? [{ id: "levels", label: "Measured levels", testId: tid("tab-levels") }]
      : []),
    {
      id: "check",
      label: "Check against real patients",
      testId: tid("tab-check"),
    },
    {
      id: "working",
      label: "How it was worked out",
      testId: tid("tab-working"),
    },
  ];
  return (
    <div
      className={`${still ? "space-y-4" : "vp-arrive space-y-4"}${stale ? " vp-stale" : ""}`}
      data-testid={tid("doctor-results")}
      data-stale={stale ? "true" : undefined}
      aria-describedby={stale ? "vp-stale-note" : undefined}
    >
      <section
        className="vp-panel space-y-3 p-4"
        aria-labelledby={still ? undefined : "run-heading"}
        data-testid={tid("run-header")}
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h2
            ref={heading}
            id={still ? undefined : "run-heading"}
            tabIndex={-1}
            className="text-xl font-semibold"
          >
            {data.drug}, {route}:{" "}
            {data.tdm
              ? "what to expect in this patient, after the measured levels"
              : "what to expect in a patient like this"}
          </h2>
          {actions}
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
          <ConfidenceBadge
            grade={data.grade as Grade}
            reasons={data.grade_reasons.map((r) => r.message)}
          />
          <span className="sr-only" data-testid={tid("doctor-grade")}>
            Confidence grade {data.grade}
          </span>
          <span className="tabular-nums">
            {data.snapshot.samples.toLocaleString("en-GB")} simulated patients
          </span>
          <span data-testid={tid("doctor-snapshot")} className="text-ink-2">
            Reproducibility snapshot{" "}
            <span className="font-mono">
              {data.snapshot.snapshot_id.slice(0, 12)}
            </span>
            , seed {data.snapshot.seed}, code{" "}
            <span className="font-mono">
              {data.snapshot.code_commit.slice(0, 12)}
            </span>
          </span>
        </div>
        <ul
          className="list-disc space-y-1 pl-4 text-sm"
          aria-label={`Why grade ${data.grade}`}
          data-testid={tid("grade-reasons")}
        >
          {data.grade_reasons.map((r) => (
            <li key={r.code}>{r.message}</li>
          ))}
        </ul>
      </section>

      <div
        className="vp-panel vp-readout-grid grid gap-px overflow-hidden md:grid-cols-3"
        data-testid={tid("doctor-headline")}
      >
        {(data.tdm ? data.tdm.headline_after : data.headline).map((m) => (
          <Headline key={m.name} m={m} />
        ))}
      </div>
      {data.tdm && (
        // The cards above used to show the population numbers even when the patient's own
        // measured levels had moved them, under a heading that said "a patient like this".
        // Whichever set is on top, the other is named and kept, never dropped.
        <details className="text-sm" data-testid={tid("headline-before")}>
          <summary>
            Before the measured levels were used (a patient like this, not this
            patient)
          </summary>
          <div className="vp-panel vp-readout-grid mt-2 grid gap-px overflow-hidden md:grid-cols-3">
            {data.headline.map((m) => (
              <Headline key={m.name} m={m} />
            ))}
          </div>
        </details>
      )}
      <p className="text-sm text-ink-2">{data.peak_note}</p>

      <section
        aria-label="Alerts"
        className="space-y-2"
        data-testid={tid("doctor-alerts")}
      >
        {warnings.map((w) => (
          <SeverityAlert
            key={w}
            severity="warning"
            title="Check this result"
            reason={w}
            grade={data.grade as Grade}
          />
        ))}
        <SeverityAlert
          severity="info"
          title="No safety checks for this drug yet"
          reason="QT, organ toxicity and dose-limit checks are not built yet, so no safety alert does not mean the regimen is safe."
        />
      </section>

      <div className="space-y-4">
        <BandChart
          title={`${data.drug} plasma concentration${data.tdm ? ", before using the measured levels" : ""} (median and 5th to 95th percentile)`}
          times={data.times}
          timeUnit={data.times_unit}
          p05={data.plasma.p05}
          p50={data.plasma.p50}
          p95={data.plasma.p95}
          unit={showUnit(data.plasma.unit)}
          initialLog
          doses={doseMarks(req, data.times_unit)}
          points={
            data.tdm
              ? data.tdm.measured_times.map((t, i) => ({
                  t,
                  c: data.tdm!.measured_levels[i]!,
                }))
              : undefined
          }
          yTopAtLeast={
            data.tdm ? Math.max(...data.tdm.plasma_after.p95) : undefined
          }
        />
        {!still && <BodyMap data={data} />}
      </div>

      {!still && (
        <ContextPanelContent title="Why this result">
          <div className="space-y-3 text-sm" data-testid="why-panel">
            <p>
              Grade {data.grade} because of the {data.grade_reasons.length}{" "}
              reasons listed under the result heading.
            </p>
            <div>
              <p className="font-semibold">Kidney function</p>
              <p className="font-mono text-xs">{k.formula}</p>
              <p className="text-ink-2">{k.citation}</p>
            </div>
            <p>Modelling assumptions used: {data.assumptions.join(", ")}.</p>
            <button
              type="button"
              className="vp-btn"
              onClick={() => setTab("working")}
            >
              Show every value and its source
            </button>
          </div>
        </ContextPanelContent>
      )}

      <Tabs
        label="Result details"
        tabs={tabs}
        value={tab}
        onChange={(v) => setTab(v as ResultTab)}
      >
        {tab === "levels" && data.tdm && (
          <TdmSection tdm={data.tdm} data={data} />
        )}
        {tab === "check" && (
          <div
            className="vp-panel space-y-1 p-4"
            data-testid={tid("doctor-check")}
          >
            <p>
              Predicted plasma clearance for this patient:{" "}
              {formatQuantity(c.predicted_p50, CLEARANCE_UNIT)} (90% of
              simulated patients{" "}
              {formatSpan(c.predicted_p05, c.predicted_p95, CLEARANCE_UNIT)}).
            </p>
            <p>
              {/* Flat: the age string carries its own "(mean ± SD)", so the sentence used
                  to nest one bracket inside another (F-168). */}
              Measured in {c.observed_population.n} healthy volunteers,{" "}
              {plusMinusInText(c.observed_population.sex ?? "sex not given")},
              aged {plusMinusInText(c.observed_population.age ?? "not given")}.
              Clearance {c.observed_mean} ± {c.observed_sd} L/h, mean ± SD, as
              published.
            </p>
            <p className="text-sm text-ink-2">
              {c.note} Source: {c.observed_source}.
            </p>
          </div>
        )}
        {tab === "working" && (
          <div
            className="vp-panel space-y-3 p-4 text-sm"
            data-testid={tid("doctor-working")}
          >
            <p>{data.body_note}</p>
            <div>
              <p className="font-semibold">Kidney function</p>
              <p>
                eGFR {fmt(k.egfr_ml_min_173)} mL/min/1.73 m²; for the reference
                body (BSA {formatNumber(k.body_surface_area_m2)} m²) GFR ={" "}
                {fmt(k.gfr_ml_min)} mL/min.
              </p>
              <p className="font-mono text-xs">{k.formula}</p>
              <p>{k.citation}</p>
              {k.flags.map((f) => (
                <p key={f} className="text-warning">
                  {f}
                </p>
              ))}
              <p>{k.note}</p>
            </div>
            <p>{data.variability}</p>
            <p>{data.renal_note}</p>
            <div className="overflow-x-auto">
              <table className="min-w-full border-collapse text-left">
                <caption className="text-left font-semibold">
                  Drug values (all unverified drafts)
                </caption>
                <thead>
                  <tr className="border-b border-line">
                    <th scope="col" className="py-1 pr-3">
                      Record
                    </th>
                    <th scope="col" className="py-1 pr-3">
                      Value
                    </th>
                    <th scope="col" className="py-1 pr-3">
                      Where it comes from
                    </th>
                    <th scope="col" className="py-1 pr-3">
                      Checked by two people?
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {data.drug_values.map((v) => (
                    <tr key={v.key} className="border-b border-line align-top ">
                      <td className="py-1 pr-3 font-mono">{v.key}</td>
                      <td className="py-1 pr-3 tabular-nums">
                        {/* Through the shared formatter, like every other number on the
                            page: this cell printed the engine's own unit strings, so "m2"
                            and "ug/L" sat under "m²" and "mcg/L"
                            (docs/FAULT_LIST.md F-136). */}
                        {v.unit === "dimensionless"
                          ? formatNumber(v.value)
                          : formatQuantity(v.value, v.unit)}
                      </td>
                      <td className="py-1 pr-3">
                        {v.source}. {v.source_locator}
                        {v.note && (
                          <span className="block text-ink-2">{v.note}</span>
                        )}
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
                  Tissue:plasma partition used for each body tissue (body part:
                  source tissue, volume-weighted)
                </caption>
                <thead>
                  <tr className="border-b border-line">
                    <th scope="col" className="py-1 pr-3">
                      Tissue
                    </th>
                    <th scope="col" className="py-1 pr-3">
                      Kp
                    </th>
                    <th scope="col" className="py-1 pr-3">
                      From
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {data.kp_used.map((r) => (
                    <tr key={r.tissue} className="border-b border-line">
                      <td className="py-1 pr-3">{r.tissue}</td>
                      <td className="py-1 pr-3">{formatNumber(r.kp)}</td>
                      <td className="py-1 pr-3">
                        {r.from_source_tissues.join("; ")}
                      </td>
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
                    {d.name}: {fmt(d.value)}{" "}
                    {d.unit === "fraction" ? "" : d.unit}{" "}
                    <span className="font-mono text-xs">({d.formula})</span>
                  </li>
                ))}
              </ul>
            </div>
            <p>
              Modelling assumptions used (docs/MODEL_ASSUMPTIONS.md):{" "}
              {data.assumptions.join(", ")}.
            </p>
            <p>
              {data.samples} simulated patients, seed {data.seed}, solver{" "}
              {data.detail.solver}, worst numerical error{" "}
              {data.detail.worst_numerical_error.toExponential(1)} of the peak
              amount.
            </p>
          </div>
        )}
      </Tabs>
    </div>
  );
}

/**
 * The doctor screen, with the registry of refused boxes around it (F-043, F-191).
 *
 * A dose of one tonne and an infusion of nineteen centuries both ran to completion and were
 * drawn in the same typography as a real answer. The boxes refuse them in words, and the
 * Simulate button is held until they are fixed.
 */
export function DoctorSim() {
  return (
    <FieldIssues>
      <DoctorForm />
    </FieldIssues>
  );
}
