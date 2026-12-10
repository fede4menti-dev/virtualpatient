import { useEffect, useState } from "react";
import { Cyp2d6Panel } from "../components/Cyp2d6Panel";

/**
 * Patient Builder preview (SPEC §11.3 item 2): body measurements and labs on the left, derived
 * physiology on the right, recalculated as you type. Nothing is stored. Every derived value
 * shows its grade, its domain verdict and a "how calculated" panel down to the evidence record.
 */

interface Quantity {
  value: number;
  unit: string;
}

interface RecordUsed {
  key: string;
  check: string;
  source_locator: string;
  citation_doi: string;
}

interface DerivedItem {
  key: string;
  label: string;
  status: "ok" | "blocked" | "missing";
  value: string | null;
  per: string | null;
  grade: string | null;
  grade_reasons: { code: string; message: string }[];
  domain: string | null;
  domain_reasons: string[];
  missing: string[];
  formula: string | null;
  citation: string | null;
  inputs: Record<string, string>;
  records: RecordUsed[];
}

interface DeriveResponse {
  items: DerivedItem[];
  bundle_id: string;
  bundle_hash: string;
  notice: string;
}

type Form = {
  sex: "" | "female" | "male";
  age: string;
  height: string;
  weight: string;
  creatinine: string;
  creatinineUnit: "umol/L" | "mg/dL";
  acuteCare: "" | "yes" | "no";
  qt: string;
  rr: string;
};

const EMPTY: Form = {
  sex: "",
  age: "",
  height: "",
  weight: "",
  creatinine: "",
  creatinineUnit: "umol/L",
  acuteCare: "",
  qt: "",
  rr: "",
};

/** Only fields the user filled in are sent. Nothing is defaulted or imputed. */
export function toDeriveRequest(f: Form): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  const num = (s: string) => (s.trim() === "" ? null : Number(s));
  const put = (k: string, s: string, unit: string) => {
    const v = num(s);
    if (v !== null && Number.isFinite(v) && v > 0) out[k] = { value: v, unit } satisfies Quantity;
  };
  if (f.sex) out.sex = f.sex;
  put("age", f.age, "year");
  put("height", f.height, "cm");
  put("weight", f.weight, "kg");
  put("creatinine", f.creatinine, f.creatinineUnit);
  if (f.acuteCare) out.acute_care = f.acuteCare === "yes";
  put("qt", f.qt, "ms");
  put("rr", f.rr, "ms");
  return out;
}

type Panel =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "ready"; data: DeriveResponse };

export function Patients() {
  const [f, setF] = useState<Form>(EMPTY);
  const [panel, setPanel] = useState<Panel>({ kind: "idle" });

  useEffect(() => {
    const ctl = new AbortController();
    const t = setTimeout(() => {
      setPanel((p) => (p.kind === "ready" ? p : { kind: "loading" }));
      fetch("/api/v1/demo/derive", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(toDeriveRequest(f)),
        signal: ctl.signal,
      })
        .then(async (r) => {
          if (r.status === 404) throw new Error("the demo server is not running (start it with: uv run vp-api-demo)");
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          setPanel({ kind: "ready", data: (await r.json()) as DeriveResponse });
        })
        .catch((e: unknown) => {
          if (ctl.signal.aborted) return;
          setPanel({ kind: "error", message: e instanceof Error ? e.message : String(e) });
        });
    }, 250);
    return () => {
      clearTimeout(t);
      ctl.abort();
    };
  }, [f]);

  const set = (k: keyof Form) => (e: { target: { value: string } }) => setF((o) => ({ ...o, [k]: e.target.value }));

  return (
    <section aria-labelledby="page-title" className="space-y-4">
      <h1 id="page-title" className="text-2xl font-semibold">
        Patient Builder (preview)
      </h1>
      <div
        role="note"
        className="rounded border-2 border-caution p-3 text-caution dark:border-caution-dark dark:text-caution-dark"
      >
        <strong>Nothing is saved.</strong> Do not enter names or identifiers. Values are typed in for a preview of the
        derived physiology; equation coefficients are unverified drafts, so every value is at best grade C.
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,22rem)_1fr]">
        <form className="space-y-4" aria-label="Patient measurements" onSubmit={(e) => e.preventDefault()}>
          <fieldset className="space-y-2">
            <legend className="font-semibold">Demographics and body</legend>
            <fieldset>
              <legend className="text-sm">Sex at birth</legend>
              <div className="flex gap-4">
                {(["female", "male"] as const).map((s) => (
                  <label key={s} className="flex items-center gap-2">
                    <input type="radio" name="sex" checked={f.sex === s} onChange={() => setF((o) => ({ ...o, sex: s }))} />
                    {s === "female" ? "Female" : "Male"}
                  </label>
                ))}
              </div>
            </fieldset>
            <Field label="Age" unit="years" value={f.age} onChange={set("age")} />
            <Field label="Height" unit="cm" value={f.height} onChange={set("height")} />
            <Field label="Weight" unit="kg" value={f.weight} onChange={set("weight")} />
          </fieldset>
          <fieldset className="space-y-2">
            <legend className="font-semibold">Kidney function</legend>
            <div className="flex items-end gap-2">
              <div className="flex-1">
                <Field label="Serum creatinine" unit={f.creatinineUnit === "umol/L" ? "µmol/L" : "mg/dL"} value={f.creatinine} onChange={set("creatinine")} />
              </div>
              <label className="block">
                <span className="block text-sm">Unit</span>
                <select
                  value={f.creatinineUnit}
                  onChange={(e) => setF((o) => ({ ...o, creatinineUnit: e.target.value as Form["creatinineUnit"] }))}
                  className="mt-1 rounded border border-neutral-500 bg-white px-2 py-1 dark:bg-neutral-900"
                >
                  <option value="umol/L">µmol/L</option>
                  <option value="mg/dL">mg/dL</option>
                </select>
              </label>
            </div>
            <fieldset>
              <legend className="text-sm">In acute care (creatinine may not be stable)?</legend>
              <div className="flex gap-4">
                {(["no", "yes"] as const).map((v) => (
                  <label key={v} className="flex items-center gap-2">
                    <input
                      type="radio"
                      name="acute"
                      checked={f.acuteCare === v}
                      onChange={() => setF((o) => ({ ...o, acuteCare: v }))}
                    />
                    {v === "yes" ? "Yes" : "No"}
                  </label>
                ))}
              </div>
            </fieldset>
          </fieldset>
          <fieldset className="space-y-2">
            <legend className="font-semibold">ECG</legend>
            <Field label="QT interval" unit="ms" value={f.qt} onChange={set("qt")} />
            <Field label="RR interval" unit="ms" value={f.rr} onChange={set("rr")} />
          </fieldset>
          <button type="button" onClick={() => setF(EMPTY)} className="rounded border border-neutral-500 px-4 py-2">
            Clear
          </button>
        </form>

        <div aria-labelledby="derived-title" role="region" className="space-y-3">
          <h2 id="derived-title" className="text-lg font-semibold">
            Derived physiology
          </h2>
          {panel.kind === "loading" && <p role="status">Calculating...</p>}
          {panel.kind === "error" && (
            <p role="alert" className="rounded border border-danger p-3 text-danger dark:border-danger-dark dark:text-danger-dark">
              Derived values unavailable: {panel.message}
            </p>
          )}
          {panel.kind === "ready" && (
            <>
              <ul className="space-y-3" data-testid="derived-list">
                {panel.data.items.map((it) => (
                  <DerivedCard key={it.key} item={it} />
                ))}
              </ul>
              <p className="text-sm text-neutral-700 dark:text-neutral-300">
                Evidence bundle {panel.data.bundle_id} #{panel.data.bundle_hash.slice(0, 8)}. {panel.data.notice}
              </p>
            </>
          )}
        </div>
      </div>
      <Cyp2d6Panel />
    </section>
  );
}

function DerivedCard({ item }: { item: DerivedItem }) {
  const extrapolated = item.domain === "extrapolated_not_validated";
  return (
    <li
      data-testid={`derived-${item.key}`}
      className={`rounded border p-3 ${
        item.status === "ok" ? "border-neutral-300 dark:border-neutral-700" : "vp-hatched border-neutral-400 dark:border-neutral-600"
      }`}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="font-semibold">{item.label}</span>
        {item.status === "ok" && item.grade && (
          <span className="rounded border border-caution px-2 text-sm font-semibold text-caution dark:border-caution-dark dark:text-caution-dark">
            Grade {item.grade}
          </span>
        )}
        {item.status === "ok" && !item.grade && <span className="text-sm">Exact (definition)</span>}
      </div>
      {item.status === "ok" && (
        <p className="text-xl" data-testid={`value-${item.key}`}>
          {item.value} {item.per && <span className="text-base">{item.per}</span>}
        </p>
      )}
      {item.status === "missing" && <p>Needs: {item.missing.join(", ")}. Nothing is filled in for you.</p>}
      {item.status === "blocked" && (
        <div role="alert" className="text-danger dark:text-danger-dark">
          <p className="font-semibold">Blocked: outside the equation's validated range. No value is shown.</p>
          <ul className="list-disc pl-5 text-sm">
            {item.domain_reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      )}
      {extrapolated && (
        <p className="text-sm text-caution dark:text-caution-dark">
          Extrapolated, not validated: {item.domain_reasons.join("; ")}
        </p>
      )}
      {item.status === "ok" && item.formula && (
        <details className="mt-1 text-sm">
          <summary className="cursor-pointer">How calculated</summary>
          <dl className="mt-1 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
            <dt>Formula</dt>
            <dd className="font-mono">{item.formula}</dd>
            <dt>Source</dt>
            <dd>{item.citation}</dd>
            <dt>Inputs</dt>
            <dd>
              {Object.entries(item.inputs)
                .map(([k, v]) => `${k} ${v}`)
                .join(", ")}
            </dd>
            {item.grade_reasons.length > 0 && (
              <>
                <dt>Grade</dt>
                <dd>{item.grade_reasons.map((r) => r.message).join("; ")}</dd>
              </>
            )}
          </dl>
          {item.records.length > 0 && (
            <table className="mt-2">
              <caption className="text-left font-semibold">Evidence records used</caption>
              <thead>
                <tr>
                  <th scope="col" className="pr-3 text-left">Record</th>
                  <th scope="col" className="pr-3 text-left">Checked</th>
                  <th scope="col" className="text-left">Where in the source</th>
                </tr>
              </thead>
              <tbody>
                {item.records.map((r) => (
                  <tr key={r.key}>
                    <td className="pr-3 font-mono">{r.key}</td>
                    <td className="pr-3">{r.check === "primary_text" ? "in primary text" : "via 2+ secondary sources"}</td>
                    <td>
                      {r.source_locator} (doi {r.citation_doi})
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </details>
      )}
    </li>
  );
}

function Field(props: { label: string; unit: string; value: string; onChange: (e: { target: { value: string } }) => void }) {
  return (
    <label className="block">
      <span className="block text-sm">
        {props.label} <span className="text-neutral-700 dark:text-neutral-300">({props.unit})</span>
      </span>
      <input
        type="number"
        inputMode="decimal"
        step="any"
        min="0"
        value={props.value}
        onChange={props.onChange}
        className={`mt-1 w-full rounded border border-neutral-500 px-2 py-1 dark:bg-neutral-900 ${
          props.value.trim() === "" ? "vp-hatched" : "bg-white"
        }`}
      />
    </label>
  );
}
