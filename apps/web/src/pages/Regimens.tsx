import { useRef, useState, type FormEvent } from "react";

import { useRanges } from "../shell/useRanges";
import { HlaPanel } from "./HlaPanel";
import { RegimenBuilder } from "./RegimenBuilder";
import { Num } from "../ui/Field";
import { inputStamp, StaleBanner } from "../ui/StaleResult";
import { formatNumber } from "../ui/format";

/**
 * Interaction pre-check demo (SPEC §8.3, §11.3 item 4 "live pre-check panel"). Runs the
 * mechanistic static model on numbers typed in: no drug search, no evidence records, so every
 * answer is grade D. The real Regimen Builder replaces this once drug models come from
 * verified records; the static ratio then becomes the cross-check on the dynamic PBPK answer.
 */

type Key =
  | "fm"
  | "fg"
  | "iLiver"
  | "iGut"
  | "ki"
  | "kinact"
  | "kiTdi"
  | "kdegLiver"
  | "kdegGut"
  | "emax"
  | "ec50"
  | "d";
type Values = Record<Key, string>;
type Mech = { reversible: boolean; tdi: boolean; induction: boolean };

const EMPTY: Values = {
  fm: "",
  fg: "",
  iLiver: "",
  iGut: "",
  ki: "",
  kinact: "",
  kiTdi: "",
  kdegLiver: "",
  kdegGut: "",
  emax: "",
  ec50: "",
  d: "",
};

/** Made-up numbers for trying the page. Not a real drug pair, not from any source. */
const EXAMPLE: Values = {
  ...EMPTY,
  fm: "90",
  fg: "50",
  iLiver: "2",
  iGut: "10",
  ki: "1",
};

interface Factor {
  mechanism: "reversible" | "time_dependent" | "induction";
  site: "liver" | "gut";
  symbol: string;
  value: number;
  given: boolean;
}

interface DdiResponse {
  auc_ratio: number;
  summary: string;
  factors: Factor[];
  liver_product: number;
  gut_product: number;
  formula: string;
  citation: string;
  grade: string;
  grade_reasons: { code: string; message: string }[];
}

type Run =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "error"; message: string }
  | { kind: "done"; data: DdiResponse };

const MECH_LABEL: Record<Factor["mechanism"], string> = {
  reversible: "Reversible inhibition (A)",
  time_dependent: "Time-dependent inhibition (B)",
  induction: "Induction (C)",
};

/** What this form calls each value it sends, so a server complaint can name the box. */
const FIELD_LABEL: Record<string, string> = {
  fm: "fm",
  fg: "Fg",
  inhibitor_liver: "Unbound inhibitor at the liver",
  inhibitor_gut: "Unbound inhibitor in the gut wall",
  ki: "Ki",
  kinact: "kinact",
  kdeg_liver: "kdeg (liver)",
  kdeg_gut: "kdeg (gut)",
  emax: "Emax",
  ec50: "EC50",
  d: "d",
};

/**
 * A pydantic error list, turned back into the form's own words.
 *
 * Printing the list as JSON showed the reader field paths and internal wording for boxes it
 * had named differently (docs/FAULT_LIST.md F-101). Anything not recognised is left out rather
 * than guessed at, and the sentence then says only that the server refused the values.
 */
function namedFields(detail: readonly unknown[]): string | null {
  const names = new Set<string>();
  for (const item of detail) {
    const loc = (item as { loc?: unknown }).loc;
    if (!Array.isArray(loc)) continue;
    for (const part of loc)
      if (typeof part === "string" && FIELD_LABEL[part] !== undefined)
        names.add(FIELD_LABEL[part]);
  }
  const listed = [...names];
  return listed.length === 0
    ? null
    : `Check ${listed.length === 1 ? "this box" : "these boxes"}: ${listed.join(", ")}.`;
}

/** Builds the request or names the first problem. Never fills in a value. */
export function toDdiRequest(
  v: Values,
  m: Mech,
): Record<string, unknown> | string {
  if (!m.reversible && !m.tdi && !m.induction)
    return "Choose at least one mechanism.";
  const need: [Key, string][] = [
    ["fm", "fm"],
    ["fg", "Fg"],
    ["iLiver", "Unbound inhibitor at the liver"],
    ["iGut", "Unbound inhibitor in the gut wall"],
  ];
  if (m.reversible) need.push(["ki", "Ki"]);
  if (m.tdi)
    need.push(
      ["kinact", "kinact"],
      ["kiTdi", "KI"],
      ["kdegLiver", "kdeg (liver)"],
      ["kdegGut", "kdeg (gut)"],
    );
  if (m.induction) need.push(["emax", "Emax"], ["ec50", "EC50"], ["d", "d"]);
  // Two of these boxes are percentages, so their own arithmetic bounds them. Checked here, in
  // the form's own words, rather than left to a server message written for another vocabulary
  // (docs/FAULT_LIST.md F-101).
  const PERCENT: Partial<Record<Key, string>> = { fm: "fm", fg: "Fg" };
  const g: Partial<Record<Key, number>> = {};
  for (const [k, name] of need) {
    const x = Number(v[k]);
    if (v[k].trim() === "" || !Number.isFinite(x)) return `${name} is missing.`;
    if (x < 0) return `${name} cannot be negative.`;
    if (PERCENT[k] !== undefined && x > 100)
      return `${name} is a share of the whole, so it cannot be more than 100%.`;
    g[k] = x;
  }
  const n = g as Record<Key, number>;
  const q = (value: number, unit: string) => ({ value, unit });
  const frac = (pct: number) => q(pct / 100, "dimensionless");
  return {
    fm: frac(n.fm),
    fg: frac(n.fg),
    inhibitor_liver: q(n.iLiver, "umol/L"),
    inhibitor_gut: q(n.iGut, "umol/L"),
    ...(m.reversible ? { reversible: { ki: q(n.ki, "umol/L") } } : {}),
    ...(m.tdi
      ? {
          time_dependent: {
            kinact: q(n.kinact, "1/min"),
            ki: q(n.kiTdi, "umol/L"),
            kdeg_liver: q(n.kdegLiver, "1/min"),
            kdeg_gut: q(n.kdegGut, "1/min"),
          },
        }
      : {}),
    ...(m.induction
      ? {
          induction: {
            emax: q(n.emax, "dimensionless"),
            ec50: q(n.ec50, "umol/L"),
            d: q(n.d, "dimensionless"),
          },
        }
      : {}),
  };
}

export function Regimens() {
  const ranges = useRanges();
  const [v, setV] = useState<Values>(EMPTY);
  // The numbers the shown answer was worked out from, and a counter so that a slow first
  // reply cannot land after a fast second one and be shown for the newer inputs.
  const [ranWith, setRanWith] = useState<string | null>(null);
  const seq = useRef(0);
  const [m, setM] = useState<Mech>({
    reversible: false,
    tdi: false,
    induction: false,
  });
  const [run, setRun] = useState<Run>({ kind: "idle" });
  const set = (k: Key) => (e: { target: { value: string } }) =>
    setV((o) => ({ ...o, [k]: e.target.value }));
  const stamp = inputStamp([
    ...Object.entries(v)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([k, x]) => `${k}=${x}`),
    `reversible=${m.reversible}`,
    `tdi=${m.tdi}`,
    `induction=${m.induction}`,
  ]);
  const stale = ranWith !== null && ranWith !== stamp;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const body = toDdiRequest(v, m);
    if (typeof body === "string") {
      setRun({ kind: "error", message: body });
      return;
    }
    setRun({ kind: "running" });
    setRanWith(stamp);
    const mine = ++seq.current;
    try {
      const r = await fetch("/api/v1/demo/ddi/static", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body),
      });
      if (r.status === 404)
        throw new Error(
          "The demo server is not running. Start it with: uv run vp-api-demo",
        );
      if (!r.ok) {
        const detail = (
          (await r.json().catch(() => ({}))) as { detail?: unknown }
        ).detail;
        // A body with no usable reason once printed the literal word "undefined" next to a
        // raw status code (F-101). Say what happened in a sentence, and add the server's own
        // words only when there are some.
        const said =
          typeof detail === "string" && detail.trim() !== ""
            ? detail
            : Array.isArray(detail)
              ? namedFields(detail)
              : null;
        throw new Error(
          r.status >= 500
            ? `The calculation failed on the server. Nothing was changed here. ${said ?? "The server gave no reason."}`
            : `The server would not accept these values. ${said ?? "It gave no reason, so check the boxes above."}`,
        );
      }
      const data = (await r.json()) as DdiResponse;
      if (mine !== seq.current) return; // a newer press is in flight; this answer is old
      setRun({ kind: "done", data });
    } catch (err) {
      if (mine !== seq.current) return;
      setRun({
        kind: "error",
        message: err instanceof Error ? err.message : String(err),
      });
    }
  };

  const check = (k: keyof Mech, label: string) => (
    // vp-hit: the label is the target, and a target is never under 24px high (F-204).
    <label className="vp-hit flex items-center gap-2">
      <input
        type="checkbox"
        checked={m[k]}
        onChange={(e) => setM((o) => ({ ...o, [k]: e.target.checked }))}
      />
      {label}
    </label>
  );

  return (
    <section aria-labelledby="page-title" className="max-w-5xl space-y-6">
      <h1 id="page-title" className="text-2xl font-semibold tracking-tight">
        Regimen builder
      </h1>
      <RegimenBuilder />
      <details
        className="vp-fold vp-panel space-y-4 px-4 py-2"
        data-testid="static-calculator"
      >
        <summary className="font-semibold">
          Static interaction calculator (expert, numbers you type)
        </summary>
        <div className="space-y-4 pb-2">
          <div
            role="note"
            data-testid="ddi-warning"
            className="vp-notice vp-tone-caution"
            data-urgency="Caution"
          >
            <strong>Demo: numbers you type, not drug data.</strong> Every result
            is grade D. This is the static model that will cross-check the full
            simulation; it assumes the inhibitor level stays constant.
          </div>
          {/* noValidate: the boxes keep required, min and max, so a screen reader and the
              browser's own constraint API still know what is needed, but the browser's
              bubble ("Please fill out this field", no field named) does not pre-empt the
              page's own message, which names what is missing. */}
          <form
            noValidate
            onSubmit={submit}
            className="grid gap-4 md:grid-cols-2"
            aria-label="Interaction inputs"
          >
            <fieldset className="space-y-2">
              <legend className="font-semibold">Victim drug</legend>
              <Num
                label="fm: share of clearance through the affected enzyme"
                unit="%"
                value={v.fm}
                onChange={set("fm")}
                hints={ranges.fm_percent}
              />
              <Num
                label="Fg: fraction escaping gut-wall metabolism"
                unit="%"
                value={v.fg}
                onChange={set("fg")}
                hints={ranges.fm_percent}
              />
            </fieldset>
            <fieldset className="space-y-2">
              <legend className="font-semibold">
                Perpetrator, unbound concentration
              </legend>
              <Num
                label="At the liver enzyme"
                unit="µmol/L"
                value={v.iLiver}
                onChange={set("iLiver")}
                hints={ranges.concentration_umol_l}
              />
              <Num
                label="In the gut wall"
                unit="µmol/L"
                value={v.iGut}
                onChange={set("iGut")}
                hints={ranges.concentration_umol_l}
              />
            </fieldset>
            <fieldset className="space-y-2 md:col-span-2">
              <legend className="font-semibold">Mechanisms</legend>
              <div className="flex flex-wrap gap-6">
                {check("reversible", "Reversible inhibition")}
                {check("tdi", "Time-dependent inhibition")}
                {check("induction", "Induction")}
              </div>
              <div className="grid gap-4 md:grid-cols-3">
                {m.reversible && (
                  <Num
                    label="Ki"
                    unit="µmol/L"
                    value={v.ki}
                    onChange={set("ki")}
                    hints={ranges.concentration_umol_l}
                  />
                )}
                {m.tdi && (
                  <>
                    <Num
                      label="kinact"
                      unit="1/min"
                      value={v.kinact}
                      onChange={set("kinact")}
                      hints={ranges.kinact_per_min}
                    />
                    <Num
                      label="KI"
                      unit="µmol/L"
                      value={v.kiTdi}
                      onChange={set("kiTdi")}
                      hints={ranges.concentration_umol_l}
                    />
                    <Num
                      label="kdeg (liver)"
                      unit="1/min"
                      value={v.kdegLiver}
                      onChange={set("kdegLiver")}
                      hints={ranges.kdeg_per_min}
                    />
                    <Num
                      label="kdeg (gut)"
                      unit="1/min"
                      value={v.kdegGut}
                      onChange={set("kdegGut")}
                      hints={ranges.kdeg_per_min}
                    />
                  </>
                )}
                {m.induction && (
                  <>
                    <Num
                      label="Emax (fold above baseline)"
                      unit="none"
                      value={v.emax}
                      onChange={set("emax")}
                      hints={ranges.emax_fold}
                    />
                    <Num
                      label="EC50"
                      unit="µmol/L"
                      value={v.ec50}
                      onChange={set("ec50")}
                      hints={ranges.concentration_umol_l}
                    />
                    <Num
                      label="d (scaling factor)"
                      unit="none"
                      value={v.d}
                      onChange={set("d")}
                      hints={ranges.induction_scaling_d}
                    />
                  </>
                )}
              </div>
            </fieldset>
            <div className="flex flex-wrap gap-3 md:col-span-2">
              <button type="submit" className="vp-btn vp-btn-primary">
                Calculate
              </button>
              <button
                type="button"
                onClick={() => {
                  setV(EXAMPLE);
                  setM({ reversible: true, tdi: false, induction: false });
                }}
                className="vp-btn"
              >
                Fill in made-up example
              </button>
              <button
                type="button"
                onClick={() => {
                  setV(EMPTY);
                  setM({ reversible: false, tdi: false, induction: false });
                  setRun({ kind: "idle" });
                }}
                className="vp-btn"
              >
                Clear
              </button>
            </div>
          </form>
          <div aria-live="polite">
            {run.kind === "running" && <p role="status">Calculating...</p>}
            {run.kind === "error" && (
              <p
                role="alert"
                className="vp-notice vp-tone-danger"
                data-urgency="Action needed"
              >
                {run.message}
              </p>
            )}
            <StaleBanner ranWith={ranWith} now={stamp} what="This answer" />
            {run.kind === "done" && <DdiResult data={run.data} stale={stale} />}
          </div>
        </div>
      </details>
      <HlaPanel />
    </section>
  );
}

function DdiResult({ data, stale }: { data: DdiResponse; stale: boolean }) {
  const fmt = (x: number) => formatNumber(x);
  return (
    <div
      className={`space-y-3 vp-panel p-4${stale ? " vp-stale" : ""}`}
      data-testid="ddi-result"
      data-stale={stale ? "true" : undefined}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-lg">
          AUC ratio{" "}
          <strong data-testid="ddi-aucr">{fmt(data.auc_ratio)}</strong>
        </p>
        <span className="vp-grade">Confidence grade {data.grade}</span>
      </div>
      <p>{data.summary}</p>
      {/* The sentence, not the code: a SCREAMING_SNAKE_CASE identifier in front of every
          reason read as a fault code to the clinician who tested this
          (docs/FAULT_LIST.md F-131). The code stays in the title, and in the snapshot the
          "show working" view prints, which is where a bug report needs it. */}
      <ul className="text-sm">
        {data.grade_reasons.map((r) => (
          <li key={r.code} title={r.code}>
            {r.message}
          </li>
        ))}
      </ul>
      <table className="text-left text-sm" data-testid="ddi-factors">
        <caption className="text-left font-semibold">
          Enzyme factors (1 = no effect)
        </caption>
        <thead>
          <tr>
            <th className="pr-4">Mechanism</th>
            <th className="pr-4">Liver</th>
            <th>Gut wall</th>
          </tr>
        </thead>
        <tbody>
          {(["reversible", "time_dependent", "induction"] as const).map(
            (mech) => {
              const l = data.factors.find(
                (f) => f.mechanism === mech && f.site === "liver",
              )!;
              const g = data.factors.find(
                (f) => f.mechanism === mech && f.site === "gut",
              )!;
              return (
                <tr key={mech}>
                  <td className="pr-4">{MECH_LABEL[mech]}</td>
                  <td className="pr-4">
                    {l.given ? fmt(l.value) : "1 (not given)"}
                  </td>
                  <td>{g.given ? fmt(g.value) : "1 (not given)"}</td>
                </tr>
              );
            },
          )}
          <tr className="border-t border-line">
            <td className="pr-4 font-semibold">Combined A·B·C</td>
            <td className="pr-4">{fmt(data.liver_product)}</td>
            <td>{fmt(data.gut_product)}</td>
          </tr>
        </tbody>
      </table>
      <details className="vp-fold">
        <summary className="text-sm">How calculated</summary>
        <div className="mt-2 space-y-1 text-sm">
          <p className="font-mono">{data.formula}</p>
          <p>
            A = 1 / (1 + [I]u / Ki); B = kdeg / (kdeg + kinact·[I]u / (KI +
            [I]u)); C = 1 + d·Emax·[I]u / (EC50 + [I]u)
          </p>
          <p>Source: {data.citation}</p>
        </div>
      </details>
    </div>
  );
}
