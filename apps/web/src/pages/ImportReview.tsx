import { useState, type ChangeEvent } from "react";
import {
  buildPatient,
  importDocument,
  type Candidate,
  type DecisionIn,
  type ImportRequest,
  type ImportResponse,
  type ReviewedPatient,
} from "../sim/ingestApi";

/**
 * Document Import Review (SPEC §5, §11.3 item 3): upload, then accept, edit or reject every
 * field. Conflicts sit at the top. "Use reviewed values" stays disabled until every critical
 * field has a decision and each conflict keeps at most one value; the server checks again.
 */

const LABEL: Record<string, string> = {
  sex: "Sex",
  birth_date: "Date of birth",
  creatinine: "Serum creatinine",
  weight: "Weight",
  height: "Height",
  allergy: "Allergy",
  medication: "Medication",
  condition: "Condition",
};

type Choice = { action: "accept" | "edit" | "reject"; value: string; unit: string; reason: string };

const today = () => new Date().toISOString().slice(0, 10);

export function ImportReview({ onBuilt }: { onBuilt: (p: ReviewedPatient) => void }) {
  const [file, setFile] = useState<{ name: string; kind: "fhir" | "csv"; content: string } | null>(null);
  const [refDate, setRefDate] = useState(today());
  const [stale, setStale] = useState("");
  const [result, setResult] = useState<{ req: ImportRequest; data: ImportResponse } | null>(null);
  const [choices, setChoices] = useState<Record<string, Choice>>({});
  const [message, setMessage] = useState<string | null>(null);

  const load = (name: string, content: string) => {
    setFile({ name, kind: name.toLowerCase().endsWith(".csv") ? "csv" : "fhir", content });
    setResult(null);
    setChoices({});
    setMessage(null);
  };

  const onFile = (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (f) void f.text().then((t) => load(f.name, t));
  };

  const onImport = async () => {
    if (!file) return setMessage("Choose a file first.");
    if (stale === "") return setMessage("Enter how old a value can be before it is flagged.");
    const req: ImportRequest = {
      filename: file.name,
      kind: file.kind,
      content: file.content,
      reference_date: refDate,
      stale_after_days: Number(stale),
    };
    const out = await importDocument(req);
    if (!out.ok) return setMessage(out.message);
    setResult({ req, data: out.data });
    setChoices({});
    setMessage(null);
  };

  const set = (c: Candidate, patch: Partial<Choice>) =>
    setChoices((o) => ({ ...o, [c.id]: { ...(o[c.id] ?? { action: "accept", value: c.value, unit: c.unit ?? "", reason: "" }), ...patch } }));

  const open: string[] = [];
  if (result) {
    for (const c of result.data.candidates) if (c.critical && !choices[c.id]) open.push(`${LABEL[c.name]} (${c.id}) not reviewed`);
    for (const x of result.data.conflicts) {
      const kept = x.candidate_ids.filter((id) => choices[id] && choices[id]!.action !== "reject");
      if (kept.length > 1 || x.candidate_ids.some((id) => !choices[id])) open.push(`conflict on ${LABEL[x.name]}: keep one value`);
    }
  }

  const onBuild = async () => {
    if (!result) return;
    const ds: DecisionIn[] = Object.entries(choices).map(([id, c]) => ({
      candidate_id: id,
      action: c.action,
      ...(c.action === "edit" ? { value: c.value, unit: c.unit || undefined } : {}),
      reason: c.reason,
    }));
    const out = await buildPatient(result.req, ds);
    if (!out.ok) return setMessage(out.message);
    setMessage(null);
    onBuilt(out.data);
  };

  return (
    <details className="rounded border border-neutral-400 p-3 dark:border-neutral-600" data-testid="import">
      <summary className="cursor-pointer font-semibold">Import from a patient file (optional): FHIR R4 JSON or CSV labs</summary>
      <div className="mt-2 space-y-3">
        <p className="text-sm">
          Nothing from the file is used until you review it. Demo only: use made-up files, never real patient data.
          CSV columns: loinc, value, unit, date.
        </p>
        <div className="flex flex-wrap items-end gap-3">
          <label className="block text-sm">
            File
            <input type="file" accept=".json,.csv,application/json,text/csv" onChange={onFile} className="mt-1 block" />
          </label>
          <button
            type="button"
            className="rounded border border-neutral-500 px-3 py-1"
            onClick={() =>
              void fetch("/examples/made-up-patient.fhir.json")
                .then((r) => r.text())
                .then((t) => load("made-up-patient.fhir.json", t))
            }
          >
            Load made-up example file
          </button>
          <label className="block text-sm">
            Assessment date
            <input type="date" required value={refDate} onChange={(e) => setRefDate(e.target.value)} className="mt-1 block rounded border border-neutral-500 bg-white px-2 py-1 dark:bg-neutral-900" />
          </label>
          <label className="block text-sm">
            Flag values older than (days)
            <input type="number" min="0" step="1" value={stale} onChange={(e) => setStale(e.target.value)} className="mt-1 block w-32 rounded border border-neutral-500 bg-white px-2 py-1 dark:bg-neutral-900" />
          </label>
          <button type="button" className="rounded bg-neutral-800 px-3 py-1 text-white dark:bg-neutral-200 dark:text-neutral-900" onClick={() => void onImport()}>
            Read file
          </button>
        </div>
        {file && <p className="text-sm">Loaded: {file.name}</p>}
        {message && (
          <p role="alert" className="rounded border border-danger p-2 text-danger dark:border-danger-dark dark:text-danger-dark">
            {message}
          </p>
        )}
        {result && (
          <div className="space-y-3" data-testid="import-review">
            {result.data.conflicts.length > 0 && (
              <div className="rounded border-2 border-caution p-2 dark:border-caution-dark" data-testid="import-conflicts">
                <p className="font-semibold">Conflicts: keep one value for each</p>
                <ul className="text-sm">
                  {result.data.conflicts.map((x) => (
                    <li key={x.name}>
                      {LABEL[x.name]}: {x.message} ({x.candidate_ids.join(", ")})
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <table className="w-full text-sm">
              <caption className="text-left font-semibold">Fields found in {result.data.document}</caption>
              <thead>
                <tr>
                  <th scope="col" className="text-left">Field</th>
                  <th scope="col" className="text-left">Value</th>
                  <th scope="col" className="text-left">Where</th>
                  <th scope="col" className="text-left">Checks</th>
                  <th scope="col" className="text-left">Decision</th>
                </tr>
              </thead>
              <tbody>
                {result.data.candidates.map((c) => {
                  const ch = choices[c.id];
                  return (
                    <tr key={c.id} className="border-t border-neutral-300 align-top dark:border-neutral-700" data-testid={`cand-${c.id}`}>
                      <th scope="row" className="pr-2 text-left font-normal">
                        {LABEL[c.name] ?? c.name}
                        {c.critical && <span className="block text-xs font-semibold">needed</span>}
                        <span className="block text-xs">{c.id}</span>
                      </th>
                      <td className="pr-2">
                        {c.value} {c.unit}
                        {c.observed_on && <span className="block text-xs">dated {c.observed_on}</span>}
                      </td>
                      <td className="pr-2">
                        <details>
                          <summary className="cursor-pointer">{c.locator}</summary>
                          <code className="block break-all text-xs">{c.excerpt}</code>
                          <span className="text-xs">
                            {c.extraction}, confidence {c.confidence}
                            {c.code ? `, code ${c.code}` : ""}
                          </span>
                        </details>
                      </td>
                      <td className="pr-2">
                        <ul>
                          {c.issues.map((i) => (
                            <li key={i.code} className={i.severity === "blocking" ? "font-semibold text-danger dark:text-danger-dark" : ""}>
                              {i.severity}: {i.message}
                            </li>
                          ))}
                        </ul>
                      </td>
                      <td>
                        <div role="radiogroup" aria-label={`Decision for ${c.id}`} className="flex flex-col">
                          {(["accept", "edit", "reject"] as const).map((a) => (
                            <label key={a} className="flex min-h-6 items-center gap-1">
                              <input type="radio" className="h-4 w-4" name={`d-${c.id}`} checked={ch?.action === a} onChange={() => set(c, { action: a })} />
                              {a === "accept" ? "Accept" : a === "edit" ? "Edit" : "Reject"}
                            </label>
                          ))}
                        </div>
                        {ch?.action === "edit" && (
                          <div className="mt-1 space-y-1">
                            <input aria-label={`New value for ${c.id}`} value={ch.value} onChange={(e) => set(c, { value: e.target.value })} className="w-28 rounded border border-neutral-500 bg-white px-1 dark:bg-neutral-900" />
                            {c.unit !== null && (
                              <input aria-label={`New unit for ${c.id}`} value={ch.unit} onChange={(e) => set(c, { unit: e.target.value })} className="w-28 rounded border border-neutral-500 bg-white px-1 dark:bg-neutral-900" />
                            )}
                            <input aria-label={`Reason for ${c.id}`} placeholder="reason" value={ch.reason} onChange={(e) => set(c, { reason: e.target.value })} className="w-28 rounded border border-neutral-500 bg-white px-1 dark:bg-neutral-900" />
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {result.data.unread.length > 0 && (
              <details className="text-sm">
                <summary className="cursor-pointer">Not used from this file ({result.data.unread.length})</summary>
                <ul>
                  {result.data.unread.map((u) => (
                    <li key={u}>{u}</li>
                  ))}
                </ul>
              </details>
            )}
            {open.length > 0 && (
              <ul className="text-sm" data-testid="import-open">
                {open.map((o) => (
                  <li key={o}>Still open: {o}</li>
                ))}
              </ul>
            )}
            <button
              type="button"
              disabled={open.length > 0}
              className="rounded bg-neutral-800 px-3 py-1 text-white disabled:opacity-50 dark:bg-neutral-200 dark:text-neutral-900"
              onClick={() => void onBuild()}
            >
              Use reviewed values
            </button>
          </div>
        )}
      </div>
    </details>
  );
}
