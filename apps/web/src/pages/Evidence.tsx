import { useEffect, useState } from "react";

/**
 * Evidence Library (SPEC §6 "Show evidence", §11.3 item 8; P0-18). Lists every parameter record
 * with its value, unit, status and source, and opens the exact place in the source it came
 * from. Status is shown as text plus colour, never colour alone.
 *
 * In demo mode the records are the draft bundles: all unverified. Verification actions need
 * the database and a login, which the demo does not have.
 */

type Status = "unverified" | "verified" | "disputed" | "deprecated";

interface Source {
  kind: string;
  identifier: string;
  title: string;
  year: number | null;
  url: string | null;
  pmid?: string | null;
  access_note?: string | null;
}

export interface EvidenceRecord {
  id: string;
  store: "draft" | "database";
  name: string;
  entity_type: string;
  entity_ref: string;
  value_kind: string;
  value: string | null;
  unit: string;
  dimension: string;
  ci_low: string | null;
  ci_high: string | null;
  ci_level: string | null;
  population: Record<string, unknown>;
  status: Status;
  dosing_critical: boolean;
  source: Source;
  source_locator: string;
  check_basis: string | null;
  secondary: string[];
  note: string | null;
  extraction_method: string;
  extracted_by: string;
  version: number;
  bundle: string | null;
  quality_grade: string | null;
}

interface RecordList {
  items: EvidenceRecord[];
  total: number;
  store: "draft" | "database";
  notice: string;
  can_verify: boolean;
}

type State =
  | { kind: "loading" }
  | { kind: "unavailable"; reason: string }
  | { kind: "ready"; data: RecordList };

const TYPES = ["equation_coefficient", "threshold", "enzyme", "plausibility_range", "drug", "tissue", "organ"];
const typeLabel = (t: string) => t.replace(/_/g, " ");
const unitLabel = (u: string) =>
  u === "dimensionless" ? "(no unit)" : u.replace(/\*\*2\b/g, "²").replace(/\*\*3\b/g, "³").replace(/\s*\*\s*/g, "·");

const CHECK_LABEL: Record<string, string> = {
  primary_text: "read in the primary source",
  secondary_sources: "primary text not accessible; checked against secondary sources (listed below)",
};

export function StatusChip({ status }: { status: Status }) {
  const styles: Record<Status, string> = {
    unverified: "border-caution text-caution dark:border-caution-dark dark:text-caution-dark",
    verified: "border-neutral-600 text-neutral-900 dark:border-neutral-300 dark:text-neutral-100",
    disputed: "border-danger text-danger dark:border-danger-dark dark:text-danger-dark",
    deprecated: "border-neutral-500 text-neutral-700 line-through dark:text-neutral-300",
  };
  const text: Record<Status, string> = {
    unverified: "Unverified",
    verified: "✓ Verified",
    disputed: "⚠ Disputed",
    deprecated: "Deprecated",
  };
  return (
    <span className={`inline-block whitespace-nowrap rounded border-2 px-1.5 text-xs font-semibold ${styles[status]}`}>
      {text[status]}
    </span>
  );
}

function sourceLink(s: Source): string | null {
  if (s.kind === "doi") return `https://doi.org/${s.identifier}`;
  if (s.kind === "pmid") return `https://pubmed.ncbi.nlm.nih.gov/${s.identifier}/`;
  return s.url;
}

function useRecords(q: string, status: string, type: string): State {
  const [state, setState] = useState<State>({ kind: "loading" });
  useEffect(() => {
    const ctl = new AbortController();
    const params = new URLSearchParams({ limit: "500" });
    if (q.trim()) params.set("q", q.trim());
    if (status) params.set("status", status);
    if (type) params.set("entity_type", type);
    const t = setTimeout(() => {
      fetch(`/api/v1/evidence/records?${params.toString()}`, { signal: ctl.signal })
        .then(async (r) => {
          if (r.status === 404) throw new Error("the demo server is not running (start it with: uv run vp-api-demo)");
          if (r.status === 401) throw new Error("log in to see the knowledge base");
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          setState({ kind: "ready", data: (await r.json()) as RecordList });
        })
        .catch((e: unknown) => {
          if (ctl.signal.aborted) return;
          setState({ kind: "unavailable", reason: e instanceof Error ? e.message : String(e) });
        });
    }, 200);
    return () => {
      clearTimeout(t);
      ctl.abort();
    };
  }, [q, status, type]);
  return state;
}

export function Evidence() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const state = useRecords(q, status, type);
  const items = state.kind === "ready" ? state.data.items : [];
  const current = items.find((r) => r.id === selected) ?? null;

  return (
    <section aria-labelledby="page-title" className="space-y-4">
      <div className="max-w-3xl space-y-2">
        <h1 id="page-title" className="text-2xl font-semibold">
          Evidence Library
        </h1>
        <p>Every number the engine uses must come from a sourced record shown here, with the exact place in the source.</p>
      </div>

      {state.kind === "ready" && (
        <p
          data-testid="evidence-notice"
          className={`max-w-3xl rounded border-2 p-3 text-sm ${
            state.data.store === "draft" ? "vp-hatched border-caution dark:border-caution-dark" : "border-neutral-400"
          }`}
        >
          <strong>{state.data.store === "draft" ? "Drafts only. " : "Knowledge base. "}</strong>
          {state.data.notice}
          {!state.data.can_verify && " Verifying records needs the database and a login (Docker setup), so it is not available here."}
        </p>
      )}

      <div role="search" className="flex flex-wrap items-end gap-3">
        <label className="block">
          <span className="block text-sm">Search</span>
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="name, entity or source"
            className="mt-1 w-64 rounded border border-neutral-500 bg-white px-2 py-1 dark:bg-neutral-900"
          />
        </label>
        <label className="block">
          <span className="block text-sm">Status</span>
          <select
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            className="mt-1 rounded border border-neutral-500 bg-white px-2 py-1 dark:bg-neutral-900"
          >
            <option value="">Any</option>
            <option value="unverified">Unverified</option>
            <option value="verified">Verified</option>
            <option value="disputed">Disputed</option>
            <option value="deprecated">Deprecated</option>
          </select>
        </label>
        <label className="block">
          <span className="block text-sm">Type</span>
          <select
            value={type}
            onChange={(e) => setType(e.target.value)}
            className="mt-1 rounded border border-neutral-500 bg-white px-2 py-1 dark:bg-neutral-900"
          >
            <option value="">Any</option>
            {TYPES.map((t) => (
              <option key={t} value={t}>
                {typeLabel(t)}
              </option>
            ))}
          </select>
        </label>
        <p role="status" className="text-sm text-neutral-700 dark:text-neutral-300" data-testid="evidence-count">
          {state.kind === "loading" && "Loading records..."}
          {state.kind === "ready" && `${state.data.total} record${state.data.total === 1 ? "" : "s"}`}
        </p>
      </div>

      {state.kind === "unavailable" && (
        <p role="alert" className="max-w-3xl rounded border border-danger p-3 text-danger dark:border-danger-dark dark:text-danger-dark">
          Evidence service not available ({state.reason}).
        </p>
      )}

      {state.kind === "ready" && (
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,28rem)]">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm" data-testid="evidence-table">
              <caption className="sr-only">Evidence records; choose one to see its source</caption>
              <thead className="border-b border-neutral-400">
                <tr>
                  <th scope="col" className="py-1 pr-3">Parameter</th>
                  <th scope="col" className="py-1 pr-3">Value</th>
                  <th scope="col" className="py-1 pr-3">Status</th>
                  <th scope="col" className="hidden py-1 pr-3 2xl:table-cell">Source</th>
                </tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr
                    key={r.id}
                    className={`border-b border-neutral-200 dark:border-neutral-800 ${
                      r.id === selected ? "bg-neutral-100 dark:bg-neutral-800" : ""
                    }`}
                  >
                    <td className="py-1 pr-3 align-top">
                      <button
                        type="button"
                        onClick={() => setSelected(r.id)}
                        aria-pressed={r.id === selected}
                        className="text-left font-mono text-xs underline decoration-neutral-400 underline-offset-2"
                      >
                        {r.entity_ref}.{r.name}
                      </button>
                      <span className="block text-xs text-neutral-700 dark:text-neutral-300">
                        {typeLabel(r.entity_type)}
                        {r.dosing_critical && " · dosing-critical"}
                        <span className="2xl:hidden">{r.source.year ? ` · source ${r.source.year}` : ""}</span>
                      </span>
                    </td>
                    <td className="py-1 pr-3 align-top font-mono text-xs whitespace-nowrap">
                      {r.value ?? r.value_kind} <span className="text-neutral-700 dark:text-neutral-300">{unitLabel(r.unit)}</span>
                    </td>
                    <td className="py-1 pr-3 align-top">
                      <StatusChip status={r.status} />
                    </td>
                    <td className="hidden py-1 pr-3 align-top text-xs 2xl:table-cell">
                      <span className="line-clamp-2 max-w-xs" title={r.source.title}>
                        {r.source.year ? `${r.source.year} · ` : ""}
                        {r.source.title}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {items.length === 0 && <p className="mt-2 text-sm">No records match.</p>}
          </div>
          <div className="xl:sticky xl:top-4 xl:self-start">
            {current ? (
              <Detail r={current} />
            ) : (
              <p className="text-sm text-neutral-700 dark:text-neutral-300">Choose a record to see where it comes from.</p>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

function Detail({ r }: { r: EvidenceRecord }) {
  const link = sourceLink(r.source);
  const pop = Object.entries(r.population);
  return (
    <aside aria-labelledby="ev-detail-title" data-testid="evidence-detail" className="space-y-3 rounded border border-neutral-300 p-4 dark:border-neutral-700">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h2 id="ev-detail-title" className="font-mono text-sm font-semibold break-all">
          {r.entity_ref}.{r.name}
        </h2>
        <StatusChip status={r.status} />
      </div>
      <p className="text-lg">
        <span className="font-mono">{r.value ?? r.value_kind}</span> <span className="text-sm">{unitLabel(r.unit)}</span>
      </p>
      {r.ci_low !== null && r.ci_high !== null && (
        <p className="text-sm">
          {r.ci_level ?? "?"} interval: {r.ci_low} to {r.ci_high}
        </p>
      )}
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
        <dt className="font-semibold">Type</dt>
        <dd>
          {typeLabel(r.entity_type)}
          {r.dosing_critical ? " (dosing-critical: needs a second person to verify)" : ""}
        </dd>
        {pop.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="font-semibold">{k === "scope" ? "Applies to" : k}</dt>
            <dd>{String(v)}</dd>
          </div>
        ))}
        <dt className="font-semibold">Extracted</dt>
        <dd>
          {r.extraction_method === "assisted" ? "AI-assisted draft" : "by hand"} ({r.extracted_by})
        </dd>
        {r.check_basis && (
          <>
            <dt className="font-semibold">Checked</dt>
            <dd>{CHECK_LABEL[r.check_basis] ?? r.check_basis}</dd>
          </>
        )}
        <dt className="font-semibold">Version</dt>
        <dd>
          {r.version}
          {r.bundle ? ` · bundle ${r.bundle}` : ""}
        </dd>
      </dl>
      <div className="space-y-1 rounded bg-neutral-100 p-3 text-sm dark:bg-neutral-900" data-testid="evidence-source">
        <p className="font-semibold">Show evidence</p>
        <p>
          {r.source.title}
          {r.source.year ? ` (${r.source.year})` : ""}.{" "}
          {link ? (
            <a href={link} target="_blank" rel="noreferrer noopener" className="underline">
              {r.source.kind.toUpperCase()} {r.source.identifier}
            </a>
          ) : (
            `${r.source.kind} ${r.source.identifier}`
          )}
          {r.source.pmid ? ` · PMID ${r.source.pmid}` : ""}
        </p>
        <p>
          <span className="font-semibold">Where: </span>
          {r.source_locator}
        </p>
        {r.source.access_note && <p className="text-xs text-neutral-700 dark:text-neutral-300">Text access: {r.source.access_note}</p>}
      </div>
      {r.note && <p className="text-sm">Note: {r.note}</p>}
      {r.secondary.length > 0 && <p className="text-xs">Also checked against: {r.secondary.join(", ")}</p>}
    </aside>
  );
}
