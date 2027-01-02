import { X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { useSearchParams } from "react-router";

import { Highlight } from "../components/Highlight";

import { apiFetch, currentSession, loginAvailable } from "../auth/oidc";
import { DataTable, type Column } from "../ui/DataTable";
import { EmptyState } from "../ui/EmptyState";
import { formatCount, formatUnit } from "../ui/format";
import { serverMessage } from "../sim/demoApi";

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
  verifiers: number;
  verifiers_needed: number;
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
  /** The request failed, but records from an earlier one are still worth reading. */
  | { kind: "stale"; reason: string; data: RecordList }
  | { kind: "ready"; data: RecordList };

const typeLabel = (t: string) => t.replace(/_/g, " ");
/** The longest search the records endpoint accepts (vp_api.evidence._query). */
const SEARCH_MAX = 200;
const unitLabel = (u: string) =>
  u === "dimensionless"
    ? "(no unit)"
    : // One spelling of the micro prefix across the product: this column printed the wire's
      // "umol/L" beside screens that write "µmol/L" for the same quantity (F-092).
      //
      // The exponent and multiplication rules this used to chain on afterwards now live in
      // formatUnit, where every screen gets them. Keeping a second copy here was how the
      // negative exponent came to be handled on one screen and nowhere else (F-232).
      formatUnit(u);

const CHECK_LABEL: Record<string, string> = {
  primary_text: "read in the primary source",
  secondary_sources:
    "primary text not accessible; checked against secondary sources (listed below)",
};

export function StatusChip({ status }: { status: Status }) {
  const styles: Record<Status, string> = {
    unverified: "border-warning text-warning",
    verified: "border-accent text-ink",
    disputed: "border-critical text-critical",
    deprecated: "border-line-strong text-ink-2 line-through",
  };
  const text: Record<Status, string> = {
    unverified: "Unverified",
    verified: "✓ Verified",
    disputed: "⚠ Disputed",
    deprecated: "Deprecated",
  };
  return (
    <span
      className={`inline-block whitespace-nowrap rounded-sm border-2 px-2 text-xs font-semibold ${styles[status]}`}
    >
      {text[status]}
    </span>
  );
}

function sourceLink(s: Source): string | null {
  if (s.kind === "doi") return `https://doi.org/${s.identifier}`;
  if (s.kind === "pmid")
    return `https://pubmed.ncbi.nlm.nih.gov/${s.identifier}/`;
  return s.url;
}

/** Most records the page loads for one set of server filters (pages of 500, the API's limit). */
const MAX_LOAD = 2000;
const PAGE = 500;

async function fetchPage(
  params: URLSearchParams,
  signal: AbortSignal,
): Promise<RecordList> {
  const r = await apiFetch(`/api/v1/evidence/records?${params.toString()}`, {
    signal,
  });
  if (r.status === 404)
    throw new Error(
      "the demo server is not running (start it with: uv run vp-api-demo)",
    );
  if (r.status === 401) throw new Error("log in to see the knowledge base");
  if (!r.ok) throw new Error(await serverMessage(r));
  return (await r.json()) as RecordList;
}

/**
 * Records for the server filters (search, status, type: these are applied by the API). Pages
 * through the matches, up to MAX_LOAD, so the list is complete whenever ``items.length ===
 * total``. A page with fewer rows than asked for ends the list.
 */
function useRecords(
  q: string,
  status: string,
  type: string,
  reload: number,
): State {
  const [state, setState] = useState<State>({ kind: "loading" });
  useEffect(() => {
    if (loginAvailable() && !currentSession()) {
      setState({
        kind: "unavailable",
        reason: "log in to see the knowledge base",
      });
      return;
    }
    const ctl = new AbortController();
    const base = new URLSearchParams({ limit: String(PAGE) });
    if (q.trim()) base.set("q", q.trim());
    if (status) base.set("status", status);
    if (type) base.set("entity_type", type);
    const t = setTimeout(() => {
      void (async () => {
        try {
          const first = await fetchPage(base, ctl.signal);
          const items = [...first.items];
          let last = first.items.length;
          while (
            last === PAGE &&
            items.length < Math.min(first.total, MAX_LOAD)
          ) {
            const params = new URLSearchParams(base);
            params.set("offset", String(items.length));
            const next = await fetchPage(params, ctl.signal);
            items.push(...next.items);
            last = next.items.length;
          }
          setState({ kind: "ready", data: { ...first, items } });
        } catch (e: unknown) {
          if (ctl.signal.aborted) return;
          // The browser's own "Failed to fetch" named nothing a reader could act on
          // (docs/FAULT_LIST.md F-175); a thrown Error from the fetch helpers above is
          // already a sentence, so only the unrecognised case is replaced.
          const reason =
            e instanceof TypeError || !(e instanceof Error)
              ? "The evidence service is not responding. Check that it is running, then try again."
              : e.message;
          // Keep what is already on screen rather than emptying the page under a red alert.
          setState((prev) =>
            prev.kind === "ready" || prev.kind === "stale"
              ? { kind: "stale", reason, data: prev.data }
              : { kind: "unavailable", reason },
          );
        }
      })();
    }, 200);
    return () => {
      clearTimeout(t);
      ctl.abort();
    };
  }, [q, status, type, reload]);
  return state;
}

interface TypeCount {
  entity_type: string;
  count: number;
}

/** Type filter options, counted by the server over every record, not over the loaded page. */
function useRecordTypes(): TypeCount[] {
  const [types, setTypes] = useState<TypeCount[]>([]);
  useEffect(() => {
    const ctl = new AbortController();
    void (async () => {
      try {
        const r = await apiFetch("/api/v1/evidence/record-types", {
          signal: ctl.signal,
        });
        if (!r.ok) return;
        const body = (await r.json()) as { types?: TypeCount[] };
        // A reply the screen cannot read leaves the filter empty rather than throwing.
        if (Array.isArray(body.types)) setTypes(body.types);
      } catch {
        // The records call reports the outage; this filter simply stays empty.
      }
    })();
    return () => ctl.abort();
  }, []);
  return types;
}

/**
 * Every source kind the server can serve, in the reader's words.
 *
 * It had four entries, one of which ("label") is not a kind the server has, so a record from
 * a regulator's product information, a published dataset or a book showed the raw wire id:
 * "fda_label", "uk_smpc", "dataset". The list is the one in
 * packages/evidence/src/vp_evidence/drafts.py, word for word, and
 * tools/tests/test_web_source_kinds_sync.py fails if the two drift apart (F-232).
 *
 * The two entries that were already here keep their exact wording: the fault was the seven
 * that were missing, and renaming the other two only moved a passing test.
 *
 * The three regulators are named separately rather than lumped into "regulatory label",
 * because which regulator approved a product information is the point of recording it: a UK
 * reader is being told whether the value comes from their own regulator or another's (Q2).
 */
const SOURCE_KIND: Record<string, string> = {
  doi: "DOI (journal article)",
  pmid: "PubMed record",
  uk_smpc: "UK summary of product characteristics",
  ema_epar: "European public assessment report",
  fda_label: "FDA product label",
  guideline: "Guideline",
  dataset: "Published dataset",
  book: "Book",
  test_fixture: "Test fixture, not a real source",
};
const kindLabel = (k: string) => SOURCE_KIND[k] ?? k;

/** Table columns; the search term is highlighted in the name and source. */
const columns = (q: string): Column<EvidenceRecord>[] => [
  {
    id: "param",
    header: "Parameter",
    width: 230,
    sortValue: (r) => `${r.entity_ref}.${r.name}`,
    // No button in here: the row itself opens the record, and a focusable button in every one
    // of hundreds of rows meant 535 Tab presses to cross the table (F-048).
    cell: (r) => (
      <span
        className="block max-w-full truncate font-mono text-xs"
        title={`${r.entity_ref}.${r.name}`}
      >
        <Highlight text={`${r.entity_ref}.${r.name}`} query={q} />
      </span>
    ),
  },
  {
    id: "status",
    header: "Status",
    width: 110,
    sortValue: (r) => r.status,
    cell: (r) => <StatusChip status={r.status} />,
  },
  {
    id: "value",
    header: "Value",
    width: 160,
    sortValue: (r) => r.value ?? r.value_kind,
    sortParts: (r) => [
      unitLabel(r.unit),
      Number.isFinite(Number(r.value))
        ? Number(r.value)
        : Number.POSITIVE_INFINITY,
      r.value ?? r.value_kind,
    ],
    sortNote: "grouped by unit",
    csv: (r) => `${r.value ?? r.value_kind} ${unitLabel(r.unit)}`,
    cell: (r) => (
      <span className="font-mono text-xs tabular-nums">
        {r.value ?? r.value_kind}{" "}
        <span className="text-ink-2">{unitLabel(r.unit)}</span>
      </span>
    ),
  },
  {
    id: "critical",
    header: "Dosing-critical",
    width: 110,
    sortValue: (r) => (r.dosing_critical ? 1 : 0),
    csv: (r) => (r.dosing_critical ? "yes" : "no"),
    cell: (r) => (r.dosing_critical ? "Yes" : "No"),
  },
  {
    id: "type",
    header: "Type",
    width: 140,
    sortValue: (r) => typeLabel(r.entity_type),
    cell: (r) => typeLabel(r.entity_type),
  },
  {
    id: "source",
    header: "Source",
    width: 250,
    sortValue: (r) => `${r.source.year ?? ""} ${r.source.title}`,
    cell: (r) => (
      <span title={r.source.title}>
        {r.source.year ? `${r.source.year}: ` : ""}
        <Highlight text={r.source.title} query={q} />
      </span>
    ),
  },
  {
    id: "kind",
    header: "Kind of source",
    width: 140,
    sortValue: (r) => kindLabel(r.source.kind),
    cell: (r) => kindLabel(r.source.kind),
  },
];

/**
 * Each filter and the open record live in the address, so a view can be bookmarked, sent to
 * a colleague and undone with Back: they were local state, and Back left the page entirely
 * (docs/FAULT_LIST.md F-140).
 *
 * The parameter is dropped when it is empty, so a plain /evidence stays plain.
 */
function useQueryState(
  key: string,
): [string, (v: string) => void, (v: string) => void] {
  const [params, setParams] = useSearchParams();
  const url = params.get(key) ?? "";
  // react-router writes the address in a transition, so React paints at least one frame with
  // the control still showing its old value: a tick box flicked back to unticked under the
  // reader's cursor, and the record drawer was focused before it existed. The control shows
  // the reader's own choice from the moment they make it, and goes back to following the
  // address as soon as the address has caught up, so Back and a pasted link still win.
  const [wish, setWish] = useState<string | null>(null);
  useEffect(() => {
    setWish(null);
  }, [url]);
  const write = (v: string, replace: boolean) => {
    setWish(v);
    const next = new URLSearchParams(window.location.search);
    if (v === "") next.delete(key);
    else next.set(key, v);
    setParams(next, { replace });
  };
  return [
    wish ?? url,
    (v) => write(v, false),
    // Typing must not fill the history with one entry per keystroke.
    (v) => write(v, true),
  ];
}

export function Evidence() {
  const [q, , setQNow] = useQueryState("q");
  const [status, setStatus] = useQueryState("status");
  const [type, setType] = useQueryState("type");
  const [kind, setKind] = useQueryState("kind");
  const [criticalParam, setCriticalParam] = useQueryState("critical");
  const criticalOnly = criticalParam === "1";
  const setCriticalOnly = (on: boolean) => setCriticalParam(on ? "1" : "");
  const [selected, setSelectedParam] = useQueryState("record");
  const setSelected = (id: string | null) => setSelectedParam(id ?? "");
  const setQ = setQNow;
  const [reload, setReload] = useState(0);
  const state = useRecords(q, status, type, reload);
  const shown =
    state.kind === "ready" || state.kind === "stale" ? state.data : null;
  const loaded = shown?.items ?? [];
  const complete = state.kind === "ready" && loaded.length === state.data.total;
  // Filters applied in the page only ever narrow a complete list, so a partial list is never
  // presented as "all matches".
  const items = complete
    ? loaded.filter(
        (r) =>
          (!kind || r.source.kind === kind) &&
          (!criticalOnly || r.dosing_critical),
      )
    : loaded;
  const kinds = [...new Set(loaded.map((r) => r.source.kind))].sort();
  const types = useRecordTypes();
  const count = (pred: (r: EvidenceRecord) => boolean) =>
    loaded.filter(pred).length;
  const current = loaded.find((r) => r.id === selected) ?? null;
  // Whether the open record is one of the rows the reader can actually see: the drawer kept
  // showing a record the page filters had excluded, with nothing to say so
  // (docs/FAULT_LIST.md F-141). It stays open, because closing it would throw away what the
  // reader was reading, and says where it stands.
  const currentFiltered =
    current !== null && !items.some((r) => r.id === current.id);
  const detailHeading = useRef<HTMLHeadingElement>(null);
  // Escape closes the open record from anywhere on the page: it was bound to the drawer, so
  // it worked only once focus was already inside it (docs/FAULT_LIST.md F-142).
  useEffect(() => {
    if (selected === "") return;
    const on = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      if (document.querySelector('[role="dialog"][data-state="open"]')) return;
      setSelectedParam("");
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
    // setSelectedParam is rebuilt on every render, so it is deliberately not a dependency.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected]);
  const open = (r: EvidenceRecord) => {
    setSelected(r.id);
    // Focus the drawer's heading so keyboard and screen-reader users land on the record.
    requestAnimationFrame(() => detailHeading.current?.focus());
  };
  const cols = useMemo(() => columns(q), [q]);

  return (
    <section aria-labelledby="page-title" className="space-y-4">
      <div className="max-w-3xl space-y-2">
        <h1 id="page-title" className="text-2xl font-semibold tracking-tight">
          Evidence library
        </h1>
        <p>
          Every number the engine uses must come from a sourced record shown
          here, with the exact place in the source.
        </p>
        <p className="text-sm text-ink-2" data-testid="verbatim-note">
          Values are printed exactly as the source states them, trailing zeros
          and all, so each one can be checked against its citation. The results
          screens and the printed report format the numbers they work out (6
          percent, not 6.00 percent); this page does not touch the source.
        </p>
      </div>

      {shown && (
        <p
          data-testid="evidence-notice"
          className={`max-w-3xl rounded-md border-2 p-4 text-sm ${
            shown.store === "draft"
              ? "vp-hatched border-warning"
              : "border-line-strong"
          }`}
        >
          <strong>
            {shown.store === "draft" ? "Drafts only. " : "Knowledge base. "}
          </strong>
          {shown.notice}
          {!shown.can_verify &&
            " Verifying records needs the database and a login (Docker setup), so it is not available here."}
        </p>
      )}

      <div
        role="search"
        aria-label="Filter evidence records"
        className="space-y-3"
      >
        <div className="flex flex-wrap items-end gap-3">
          <label className="block">
            <span className="block text-sm">Search</span>
            <input
              type="search"
              value={q}
              // The server takes 200 characters. Without this a longer search came back 422 and
              // the page told the reader the service was down (F-050).
              maxLength={SEARCH_MAX}
              onChange={(e) => setQ(e.target.value.slice(0, SEARCH_MAX))}
              placeholder="name, entity or source"
              className="mt-1 w-64 vp-input"
              aria-describedby={
                q.length >= SEARCH_MAX ? "search-cap" : undefined
              }
            />
            {q.length >= SEARCH_MAX && (
              <span id="search-cap" className="mt-1 block text-xs text-ink-2">
                {formatCount(SEARCH_MAX)} characters is as long as a search can
                be.
              </span>
            )}
          </label>
          <label className="block">
            <span className="block text-sm">Status</span>
            <select
              value={status}
              onChange={(e) => setStatus(e.target.value)}
              className="mt-1 w-44 vp-input"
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
              className="mt-1 w-44 vp-input"
            >
              <option value="">Any</option>
              {types.map((t) => (
                <option key={t.entity_type} value={t.entity_type}>
                  {typeLabel(t.entity_type)} ({formatCount(t.count)})
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="block text-sm">Kind of source</span>
            <select
              value={kind}
              onChange={(e) => setKind(e.target.value)}
              className="mt-1 w-44 vp-input"
              disabled={!complete}
              data-testid="facet-kind"
            >
              <option value="">Any</option>
              {kinds.map((k) => (
                <option key={k} value={k}>
                  {kindLabel(k)} (
                  {formatCount(count((r) => r.source.kind === k))})
                </option>
              ))}
            </select>
          </label>
          <label className="flex min-h-target items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={criticalOnly}
              onChange={(e) => setCriticalOnly(e.target.checked)}
              disabled={!complete}
              data-testid="facet-critical"
            />
            Dosing-critical only
            {complete && ` (${formatCount(count((r) => r.dosing_critical))})`}
          </label>
        </div>
        {state.kind === "ready" && !complete && (
          <p className="text-sm text-ink-2" data-testid="facet-note">
            Source type and dosing-critical filters work on a complete list
            only: search or filter above to narrow it.
          </p>
        )}
        <p
          role="status"
          className="text-sm text-ink-2"
          data-testid="evidence-count"
        >
          {state.kind === "loading" && "Loading records..."}
          {shown &&
            (!complete
              ? `Showing the first ${loaded.length} of ${shown.total} records: search or filter to narrow the list`
              : items.length === loaded.length
                ? `${loaded.length} record${loaded.length === 1 ? "" : "s"}`
                : `${items.length} of ${loaded.length} records`)}
        </p>
      </div>

      {state.kind === "unavailable" && (
        <p
          role="alert"
          className="vp-notice vp-tone-danger"
          data-urgency="Action needed"
        >
          The evidence library could not be loaded. {state.reason}
        </p>
      )}

      {state.kind === "stale" && (
        <p
          role="alert"
          className="vp-notice vp-tone-caution"
          data-urgency="Check"
          data-testid="evidence-stale"
        >
          That search did not reach the service. {state.reason} The records
          below are the ones from before it, so they may not match what is in
          the boxes above.
        </p>
      )}

      {/* The record panel takes its column only while a record is open, so the table has the
          whole width to lay its seven columns out in and needs no sideways scrolling until one
          is open (docs/FAULT_LIST.md F-047, F-048). */}
      {shown && (
        <div
          className={`grid gap-6 ${current ? "xl:grid-cols-[minmax(0,1fr)_minmax(0,28rem)]" : ""}`}
        >
          <div data-testid="evidence-table" className="min-w-0">
            {items.length === 0 ? (
              <EmptyState
                title="No records match"
                body="Clear the search or a filter to see more records."
              />
            ) : (
              <DataTable
                caption="Evidence records; open one to see its source"
                columns={cols}
                rows={items}
                totalRows={shown.total}
                rowKey={(r) => r.id}
                onOpen={open}
                selectedKey={selected}
                height={560}
                csvFileName="evidence-records"
              />
            )}
          </div>
          <div className="vp-sticky-panel xl:self-start">
            {current ? (
              <Detail
                r={current}
                filteredOut={currentFiltered}
                canVerify={shown.can_verify}
                onChanged={() => setReload((n) => n + 1)}
                onClose={() => setSelected(null)}
                headingRef={detailHeading}
              />
            ) : (
              <p className="text-sm text-ink-2">
                Open a record (click it, or move with the arrow keys and press
                Enter) to see where it comes from.
              </p>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

function Progress({ r }: { r: EvidenceRecord }) {
  if (r.status !== "unverified") return null;
  return (
    <span className="text-xs" data-testid="verify-progress">
      {r.verifiers} of {r.verifiers_needed}{" "}
      {r.verifiers_needed === 1 ? "check" : "people"}
    </span>
  );
}

function Detail({
  r,
  canVerify,
  onChanged,
  onClose,
  headingRef,
  filteredOut = false,
}: {
  r: EvidenceRecord;
  canVerify: boolean;
  onChanged: () => void;
  onClose: () => void;
  headingRef: RefObject<HTMLHeadingElement | null>;
  /** Whether the current filters exclude this record, so the reader is told (F-141). */
  filteredOut?: boolean;
}) {
  const link = sourceLink(r.source);
  const pop = Object.entries(r.population);
  return (
    <aside
      aria-labelledby="ev-detail-title"
      data-testid="evidence-detail"
      className="space-y-3 vp-panel p-4"
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.preventDefault();
          onClose();
        }
      }}
    >
      <div className="flex items-start justify-between gap-2">
        <h2
          id="ev-detail-title"
          ref={headingRef}
          tabIndex={-1}
          className="font-mono text-sm font-semibold break-all"
        >
          {r.entity_ref}.{r.name}
        </h2>
        <button
          type="button"
          className="vp-btn vp-btn-ghost vp-btn-sm"
          onClick={onClose}
          aria-label="Close record details"
        >
          <X aria-hidden="true" size={16} strokeWidth={1.5} />
        </button>
      </div>
      {filteredOut && (
        <p
          role="status"
          className="vp-notice vp-tone-caution text-sm"
          data-testid="detail-filtered-out"
        >
          This record is not in the list beside it: the filters you have set
          exclude it. It stays open until you close it.
        </p>
      )}
      <p className="flex items-center gap-2">
        <StatusChip status={r.status} />
        <Progress r={r} />
      </p>
      <p className="text-lg">
        <span className="font-mono">{r.value ?? r.value_kind}</span>{" "}
        <span className="text-sm">{unitLabel(r.unit)}</span>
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
          {r.dosing_critical
            ? r.verifiers_needed === 2
              ? " (dosing-critical and drafted by AI: needs two different people to verify)"
              : " (dosing-critical: needs a second person to verify)"
            : ""}
        </dd>
        {pop.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="font-semibold">
              {k === "scope" ? "Applies to" : k}
            </dt>
            <dd>{String(v)}</dd>
          </div>
        ))}
        <dt className="font-semibold">Extracted</dt>
        <dd>
          {r.extraction_method === "assisted" ? "AI-assisted draft" : "by hand"}{" "}
          ({r.extracted_by})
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
      <div
        className="space-y-1 rounded-md bg-canvas p-3 text-sm"
        data-testid="evidence-source"
      >
        <p className="font-semibold">Show evidence</p>
        <p>
          {r.source.title}
          {r.source.year ? ` (${r.source.year})` : ""}.{" "}
          {link ? (
            <a
              href={link}
              target="_blank"
              rel="noreferrer noopener"
              className="underline"
            >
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
        {r.source.access_note && (
          <p className="text-xs text-ink-2">
            Text access: {r.source.access_note}
          </p>
        )}
      </div>
      {r.note && <p className="text-sm">Note: {r.note}</p>}
      {r.secondary.length > 0 && (
        <p className="text-xs">
          Also checked against: {r.secondary.join(", ")}
        </p>
      )}
      {canVerify && r.store === "database" && (
        <Actions r={r} onChanged={onChanged} />
      )}
    </aside>
  );
}

type Action = "verify" | "dispute" | "resolve" | "deprecate";

/** Verification workflow (SPEC §6). The database enforces the rules; its message is shown as is. */
function Actions({
  r,
  onChanged,
}: {
  r: EvidenceRecord;
  onChanged: () => void;
}) {
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{
    kind: "ok" | "error";
    text: string;
  } | null>(null);

  useEffect(() => {
    setComment("");
    setMessage(null);
  }, [r.id]);

  if (r.status === "deprecated")
    return <p className="text-sm">Deprecated: no further actions.</p>;
  const actions: Action[] =
    r.status === "disputed"
      ? ["resolve", "deprecate"]
      : ["verify", "dispute", "deprecate"];
  const label: Record<Action, string> = {
    verify: "Verify: matches the source",
    dispute: "Dispute",
    resolve: "Resolve dispute",
    deprecate: "Deprecate",
  };

  const run = async (action: Action) => {
    if (action !== "verify" && comment.trim() === "") {
      setMessage({
        kind: "error",
        text: "Write a comment first: say what you checked or what is wrong.",
      });
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const resp = await apiFetch(
        `/api/v1/evidence/records/${encodeURIComponent(r.id)}/actions`,
        {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ action, comment: comment.trim() || null }),
        },
      );
      const body = (await resp.json().catch(() => ({}))) as {
        detail?: unknown;
        status?: string;
        verifiers?: number;
        verifiers_needed?: number;
      };
      if (!resp.ok) {
        const detail =
          typeof body.detail === "string" ? body.detail : `HTTP ${resp.status}`;
        setMessage({ kind: "error", text: `Not recorded: ${detail}` });
        return;
      }
      const waiting =
        body.status === "unverified" &&
        body.verifiers !== undefined &&
        body.verifiers_needed !== undefined
          ? ` ${body.verifiers} of ${body.verifiers_needed} people have verified it; it still needs someone else.`
          : "";
      setMessage({
        kind: "ok",
        text: `Recorded. Status is now ${body.status ?? "updated"}.${waiting}`,
      });
      setComment("");
      onChanged();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="space-y-2 border-t border-line pt-3 "
      data-testid="evidence-actions"
    >
      <p className="text-sm font-semibold">Verification</p>
      <p className="text-xs">
        Open the source, find the place given under "Where", and check the
        value, unit and population. Your name is recorded with the action.
      </p>
      <label className="block text-sm">
        Comment{" "}
        <span className="text-xs">
          (needed to dispute, resolve or deprecate)
        </span>
        <textarea
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          rows={2}
          className="mt-1 w-full vp-input"
        />
      </label>
      <div className="flex flex-wrap gap-2">
        {actions.map((a) => (
          <button
            key={a}
            type="button"
            disabled={busy}
            onClick={() => void run(a)}
            className="vp-btn vp-btn-sm"
          >
            {label[a]}
          </button>
        ))}
      </div>
      {message && (
        <p
          role={message.kind === "error" ? "alert" : "status"}
          className={
            message.kind === "error" ? "text-sm text-critical" : "text-sm"
          }
        >
          {message.text}
        </p>
      )}
    </div>
  );
}
