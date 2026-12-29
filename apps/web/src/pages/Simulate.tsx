import { useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";
import { useCrumb } from "../shell/ShellContext";
import { runDeadline, runTimeoutMessage, runTimeoutMs } from "../sim/runLimit";
import { INTERRUPTED, useInterruptedRun, useKept } from "../shell/keptState";
import { useRanges } from "../shell/useRanges";
import { alsoInMicrogramsPerLitre } from "../ui/format";
import { inputStamp, StaleBanner } from "../ui/StaleResult";
import { ErrorBoundary } from "../ui/ErrorBoundary";
import { Num } from "../ui/Field";

import { BandChart } from "../components/BandChart";
import { SensitivityChart } from "../components/SensitivityChart";
import { runDemo, type DemoRequest, type DemoResponse } from "../sim/demoApi";
import { InteractionSim } from "./Interaction";
import { DoctorSim } from "./Doctor";
import { PublishedModelSim } from "./PublishedModel";
import { EffectSim } from "./Effect";
import { PublishedEffect } from "./PublishedEffect";
import { WholeBodySim } from "./WholeBody";

/**
 * Demo Simulate page. Runs the real PK engine and Monte Carlo on numbers the user types in.
 *
 * It is not a drug model: there is no drug search, no patient and no evidence record behind any
 * number here, so every result is grade D (SPEC §9). The real Simulate screen replaces this in
 * Phase 1 once drug models come from verified evidence records.
 */

type Field =
  | "dose"
  | "interval"
  | "doses"
  | "clMedian"
  | "clCv"
  | "vMedian"
  | "vCv"
  | "kaMedian"
  | "kaCv"
  | "f"
  | "lower"
  | "upper"
  | "horizon"
  | "samples"
  | "seed";

type Values = Record<Field, string>;

const EMPTY: Values = {
  dose: "",
  interval: "",
  doses: "",
  clMedian: "",
  clCv: "",
  vMedian: "",
  vCv: "",
  kaMedian: "",
  kaCv: "",
  f: "",
  lower: "",
  upper: "",
  horizon: "",
  samples: "500",
  seed: "1",
};

/** Made-up numbers for trying the page. Not a real drug, not from any source. */
const EXAMPLE: Values = {
  dose: "100",
  interval: "12",
  doses: "6",
  clMedian: "2",
  clCv: "30",
  vMedian: "20",
  vCv: "20",
  kaMedian: "1",
  kaCv: "40",
  f: "80",
  lower: "2",
  upper: "12",
  horizon: "84",
  samples: "500",
  seed: "1",
};

type Run =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "error"; message: string }
  | { kind: "done"; data: DemoResponse; request: DemoRequest };

const TABS = [
  ["doctor", "Doctor screen"],
  ["published", "Published model"],
  ["interaction", "Interactions (expert)"],
  ["published-effect", "Published effect"],
  ["effect", "Effect (expert)"],
  ["whole", "Whole body (expert)"],
  ["simple", "Simple model"],
] as const;

type Mode = (typeof TABS)[number][0];

const isMode = (s: string | null): s is Mode => TABS.some(([id]) => id === s);

export function Simulate() {
  // The tab lives in the URL, so Back undoes a tab switch instead of leaving the app, and a
  // tab can be linked to or bookmarked (docs/FAULT_LIST.md F-129). The breadcrumb names it
  // too, which is what the shell's third level was built for.
  const [params, setParams] = useSearchParams();
  const asked = params.get("tab");
  const mode: Mode = isMode(asked) ? asked : "doctor";
  const setMode = (id: Mode) => {
    const next = new URLSearchParams(params);
    if (id === "doctor") next.delete("tab");
    else next.set("tab", id);
    setParams(next);
  };
  useCrumb(TABS.find(([id]) => id === mode)?.[1] ?? null);
  return (
    <section aria-labelledby="page-title" className="max-w-5xl space-y-4">
      <h1 id="page-title" className="text-2xl font-semibold tracking-tight">
        Simulate (demo)
      </h1>
      <div
        role="tablist"
        aria-label="Model"
        className="flex flex-wrap gap-x-1 border-b border-line"
      >
        {TABS.map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            id={`tab-${id}`}
            aria-selected={mode === id}
            aria-controls={`panel-${id}`}
            // A roving tabindex and arrow keys, which is what role="tablist" promises a
            // screen reader: all four tabs sat in the Tab order and the arrow keys did
            // nothing (docs/FAULT_LIST.md F-152).
            tabIndex={mode === id ? 0 : -1}
            onKeyDown={(e) => {
              const step =
                e.key === "ArrowRight" || e.key === "ArrowDown"
                  ? 1
                  : e.key === "ArrowLeft" || e.key === "ArrowUp"
                    ? -1
                    : e.key === "Home"
                      ? -TABS.length
                      : e.key === "End"
                        ? TABS.length
                        : 0;
              if (step === 0) return;
              e.preventDefault();
              const at = TABS.findIndex(([t]) => t === mode);
              const to = Math.min(TABS.length - 1, Math.max(0, at + step));
              const next = TABS[to]![0];
              setMode(next);
              // Selection follows focus, so focus must follow with it.
              requestAnimationFrame(() =>
                document.getElementById(`tab-${next}`)?.focus(),
              );
            }}
            onClick={() => setMode(id)}
            className={`-mb-px min-h-11 whitespace-nowrap border-b-2 px-3 py-2 ${mode === id ? "border-accent font-semibold" : "border-transparent text-ink-2 hover:text-ink"}`}
          >
            {label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`panel-${mode}`} aria-labelledby={`tab-${mode}`}>
        {mode === "doctor" ? (
          <DoctorSim />
        ) : mode === "published" ? (
          <PublishedModelSim />
        ) : mode === "interaction" ? (
          <InteractionSim />
        ) : mode === "published-effect" ? (
          <PublishedEffect />
        ) : mode === "effect" ? (
          <EffectSim />
        ) : mode === "simple" ? (
          <SimpleSim />
        ) : (
          <WholeBodySim />
        )}
      </div>
    </section>
  );
}

function SimpleSim() {
  // Kept across tab switches: see src/shell/keptState.ts.
  const [route, setRoute] = useKept<"iv_bolus" | "oral">(
    "simple.route",
    "iv_bolus",
  );
  const [v, setV] = useKept<Values>("simple.values", EMPTY);
  // What each box will take, from the server, so the limit is read before a run and not
  // after one (F-192). The same table the engine checks against, never a second copy.
  const ranges = useRanges();
  const [run, setRun] = useKept<Run>("simple.run", { kind: "idle" });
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
    route,
    ...Object.entries(v)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([k, x]) => `${k}=${x}`),
  ]);
  const stale = ranWith !== null && ranWith !== stamp;

  const set = (f: Field) => (e: { target: { value: string } }) =>
    setV((o) => ({ ...o, [f]: e.target.value }));

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const req = toRequest(route, v);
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
    const out = await runDemo(req, ctl.signal);
    deadline.clear();
    if (deadline.timedOut()) {
      setRun({ kind: "error", message: runTimeoutMessage(runTimeoutMs()) });
      return;
    }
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
        data-testid="demo-warning"
        className="vp-notice vp-tone-caution"
        data-urgency="Caution"
      >
        <strong>Demo with numbers you type in.</strong> No drug, no patient and
        no evidence record is behind these results, so every result is grade D
        and must not inform any treatment.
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
        aria-label="Demo simulation inputs"
      >
        <fieldset className="space-y-2">
          <legend className="font-semibold">Route</legend>
          <div className="flex gap-4">
            <label className="flex items-center gap-2">
              <input
                type="radio"
                name="route"
                checked={route === "iv_bolus"}
                onChange={() => setRoute("iv_bolus")}
              />
              IV bolus
            </label>
            <label className="flex items-center gap-2">
              <input
                type="radio"
                name="route"
                checked={route === "oral"}
                onChange={() => setRoute("oral")}
              />
              Oral (first-order absorption)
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
              Model parameters (median and spread)
            </legend>
            <Num
              label="Clearance, median"
              unit="L/h"
              value={v.clMedian}
              onChange={set("clMedian")}
              hints={ranges.clearance_l_h}
            />
            <Num
              label="Clearance, variability (CV)"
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
              label="Volume, variability (CV)"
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
                  label="Absorption rate, variability (CV)"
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
            <legend className="font-semibold">Target and run</legend>
            <Num
              label="Target lower"
              unit="mg/L"
              help={alsoInMicrogramsPerLitre(v.lower)}
              value={v.lower}
              onChange={set("lower")}
              hints={ranges.concentration_mg_l}
            />
            <Num
              label="Target upper"
              unit="mg/L"
              help={alsoInMicrogramsPerLitre(v.upper)}
              value={v.upper}
              onChange={set("upper")}
              hints={ranges.concentration_mg_l}
            />
            <Num
              label="Simulated patients"
              unit=""
              value={v.samples}
              onChange={set("samples")}
              step="1"
              hints={ranges.samples}
              help="The doctor screen always runs 1,000, as the specification asks. This expert screen starts lower so a run finishes sooner; raise it to 1,000 to match."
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
        </div>

        <div className="flex flex-wrap gap-3">
          <button
            type="submit"
            disabled={run.kind === "running"}
            className="vp-btn vp-btn-primary"
          >
            {run.kind === "running" ? "Running..." : "Run simulation"}
          </button>
          {run.kind === "running" && (
            <button
              type="button"
              className="vp-btn"
              data-testid="simple-stop"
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
            onClick={() => setV(EXAMPLE)}
            className="vp-btn"
          >
            Fill in made-up example
          </button>
          <button type="button" onClick={() => setV(EMPTY)} className="vp-btn">
            Clear
          </button>
        </div>
      </form>

      <div aria-live="polite">
        {run.kind === "running" && (
          <p>Running {v.samples} simulated patients...</p>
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
            what="this result"
            note="Everything you typed is still in the form above."
          >
            <Results data={run.data} req={run.request} stale={stale} />
          </ErrorBoundary>
        )}
      </div>
    </div>
  );
}

function Results({
  data,
  req,
  stale,
}: {
  data: DemoResponse;
  req: DemoRequest;
  stale: boolean;
}) {
  const c = data.concentration;
  return (
    <div
      className={`space-y-4${stale ? " vp-stale" : ""}`}
      data-testid="demo-results"
      data-stale={stale ? "true" : undefined}
    >
      <div className="flex flex-wrap items-start gap-4">
        <div data-testid="grade-badge" className="vp-grade">
          Confidence grade {data.grade}
        </div>
        <ul className="text-sm">
          {data.grade_reasons.map((r) => (
            <li key={r.code}>
              <span className="font-mono">{r.code}</span>: {r.message}
            </li>
          ))}
        </ul>
      </div>
      <div className="vp-panel p-4">
        <p className="text-lg">
          Probability of staying in the target window:{" "}
          <strong data-testid="probability">
            {data.probability_in_window}
          </strong>
        </p>
        <p className="text-sm text-ink-2">
          Measured as the {data.window_definition}.
        </p>
      </div>
      <BandChart
        title={`Simulated concentration, ${req.route === "oral" ? "oral" : "IV bolus"}, ${data.samples} simulated patients`}
        times={data.times}
        timeUnit={data.times_unit}
        p05={c.p05}
        p50={c.p50}
        p95={c.p95}
        unit={c.unit}
        targetLower={req.target_lower.value}
        targetUpper={req.target_upper.value}
      />
      {data.sensitivity ? (
        <SensitivityChart
          title="What drives the spread in exposure"
          metric={data.sensitivity.metric}
          method={data.sensitivity.method}
          rowsPerMatrix={data.sensitivity.rows_per_matrix}
          evaluations={data.sensitivity.evaluations}
          items={data.sensitivity.items}
        />
      ) : (
        <p className="text-sm" data-testid="sensitivity-note">
          {data.sensitivity_note ?? "No sensitivity analysis for this run."}
        </p>
      )}
      <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
        <dt>Band precision</dt>
        <dd>
          ±{data.band_precision.toPrecision(2)} {c.unit} (how much the 95th
          percentile would move with a different random seed)
        </dd>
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

/** Builds the request, or returns a message naming the first problem. Never fills in a value. */
export function toRequest(
  route: "iv_bolus" | "oral",
  v: Values,
): DemoRequest | string {
  const n = (f: Field, name: string): number | string => {
    const x = Number(v[f]);
    if (v[f].trim() === "" || !Number.isFinite(x)) return `${name} is missing.`;
    if (x < 0) return `${name} cannot be negative.`;
    return x;
  };
  const fields: [Field, string][] = [
    ["dose", "Dose"],
    ["interval", "Dosing interval"],
    ["doses", "Number of doses"],
    ["clMedian", "Clearance median"],
    ["clCv", "Clearance variability"],
    ["vMedian", "Volume median"],
    ["vCv", "Volume variability"],
    ["lower", "Target lower"],
    ["upper", "Target upper"],
    ["horizon", "Simulate up to"],
    ["samples", "Simulated patients"],
    ["seed", "Random seed"],
  ];
  if (route === "oral") {
    fields.push(
      ["kaMedian", "Absorption rate median"],
      ["kaCv", "Absorption rate variability"],
      ["f", "Bioavailability"],
    );
  }
  const got: Partial<Record<Field, number>> = {};
  for (const [f, name] of fields) {
    const x = n(f, name);
    if (typeof x === "string") return x;
    got[f] = x;
  }
  const g = got as Record<Field, number>;
  const q = (value: number, unit: string) => ({ value, unit });
  const pct = (x: number) => q(x / 100, "dimensionless");
  const req: DemoRequest = {
    route,
    dose: q(g.dose, "mg"),
    interval: q(g.interval, "h"),
    number_of_doses: g.doses,
    clearance: { median: q(g.clMedian, "L/h"), cv: pct(g.clCv) },
    volume: { median: q(g.vMedian, "L"), cv: pct(g.vCv) },
    target_lower: q(g.lower, "mg/L"),
    target_upper: q(g.upper, "mg/L"),
    horizon: q(g.horizon, "h"),
    samples: g.samples,
    seed: g.seed,
  };
  if (route === "oral") {
    req.absorption_rate = { median: q(g.kaMedian, "1/h"), cv: pct(g.kaCv) };
    req.bioavailability = pct(g.f);
  }
  return req;
}
