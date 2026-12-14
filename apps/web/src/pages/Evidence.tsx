import { X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type RefObject } from "react";

import { Highlight } from "../components/Highlight";

import { apiFetch, currentSession, loginAvailable } from "../auth/oidc";
import { DataTable, type Column } from "../ui/DataTable";
import { EmptyState } from "../ui/EmptyState";
import { formatCount } from "../ui/format";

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
  | { kind: "ready"; data: RecordList };

const TYPES = [
  "equation_coefficient",
  "threshold",
  "enzyme",
  "plausibility_range",
  "drug",
  "tissue",
  "organ",
];
const typeLabel = (t: string) => t.replace(/_/g, " ");
const unitLabel = (u: string) =>
  u === "dimensionless"
    ? "(no unit)"
    : u
        .replace(/\*\*2\b/g, "²")
        .replace(/\*\*3\b/g, "³")
        .replace(/\s*\*\s*/g, "·");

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
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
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
          setState({
            kind: "unavailable",
            reason: e instanceof Error ? e.message : String(e),
          });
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

const SOURCE_KIND: Record<string, string> = {
  doi: "DOI (journal article)",
  pmid: "PubMed record",
  label: "Regulatory label",
  guideline: "Guideline",
};
const kindLabel = (k: string) => SOURCE_KIND[k] ?? k;

/** Table columns; the search term is highlighted in the name and source. */
const columns = (
  q: string,
  open: (r: EvidenceRecord) => void,
): Column<EvidenceRecord>[] => [
  {
    id: "param",
    header: "Parameter",
    width: 260,
    sortValue: (r) => `${r.entity_ref}.${r.name}`,
    cell: (r) => (
      <button
        type="button"
        className="max-w-full truncate text-left font-mono text-xs underline decoration-line-strong underline-offset-2"
        title={`${r.entity_ref}.${r.name}`}
        onClick={(e) => {
          e.stopPropagation();
          open(r);
        }}
      >
        <Highlight text={`${r.entity_ref}.${r.name}`} query={q} />
      </button>
    ),
  },
  {
    id: "status",
    header: "Status",
    width: 130,
    sortValue: (r) => r.status,
    cell: (r) => <StatusChip status={r.status} />,
  },
  {
    id: "value",
    header: "Value",
    width: 170,
    sortValue: (r) => r.value ?? r.value_kind,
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
    width: 130,
    sortValue: (r) => (r.dosing_critical ? 1 : 0),
    csv: (r) => (r.dosing_critical ? "yes" : "no"),
    cell: (r) => (r.dosing_critical ? "Yes" : "No"),
  },
  {
    id: "type",
    header: "Type",
    width: 150,
    sortValue: (r) => typeLabel(r.entity_type),
    cell: (r) => typeLabel(r.entity_type),
  },
  {
    id: "source",
    header: "Source",
    width: 360,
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
    width: 170,
    sortValue: (r) => kindLabel(r.source.kind),
    cell: (r) => kindLabel(r.source.kind),
  },
];

export function Evidence() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const [kind, setKind] = useState("");
  const [criticalOnly, setCriticalOnly] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const state = useRecords(q, status, type, reload);
  const loaded = state.kind === "ready" ? state.data.items : [];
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
  const count = (pred: (r: EvidenceRecord) => boolean) =>
    loaded.filter(pred).length;
  const current = loaded.find((r) => r.id === selected) ?? null;
  const detailHeading = useRef<HTMLHeadingElement>(null);
  const open = (r: EvidenceRecord) => {
    setSelected(r.id);
    // Focus the drawer's heading so keyboard and screen-reader users land on the record.
    requestAnimationFrame(() => detailHeading.current?.focus());
  };
  const cols = useMemo(() => columns(q, open), [q]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <section aria-labelledby="page-title" className="space-y-4">
      <div className="max-w-3xl space-y-2">
        <h1 id="page-title" className="text-2xl font-semibold tracking-tight">
          Evidence Library
        </h1>
        <p>
          Every number the engine uses must come from a sourced record shown
          here, with the exact place in the source.
        </p>
      </div>

      {state.kind === "ready" && (
        <p
          data-testid="evidence-notice"
          className={`max-w-3xl rounded-md border-2 p-4 text-sm ${
            state.data.store === "draft"
              ? "vp-hatched border-warning"
              : "border-line-strong"
          }`}
        >
          <strong>
            {state.data.store === "draft"
              ? "Drafts only. "
              : "Knowledge base. "}
          </strong>
          {state.data.notice}
          {!state.data.can_verify &&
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
              onChange={(e) => setQ(e.target.value)}
              placeholder="name, entity or source"
              className="mt-1 w-64 vp-input"
            />
          </label>
          <label className="block">
            <span className="block text-sm">Status</span>
            <select
              value={status}
              onChange={(e) => setStatus(e.target.value)}
              className="mt-1 vp-input"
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
              className="mt-1 vp-input"
            >
              <option value="">Any</option>
              {TYPES.map((t) => (
                <option key={t} value={t}>
                  {typeLabel(t)}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="block text-sm">Kind of source</span>
            <select
              value={kind}
              onChange={(e) => setKind(e.target.value)}
              className="mt-1 vp-input"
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
          {state.kind === "ready" &&
            (!complete
              ? `Showing the first ${loaded.length} of ${state.data.total} records: search or filter to narrow the list`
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
          Evidence service not available ({state.reason}).
        </p>
      )}

      {state.kind === "ready" && (
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,28rem)]">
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
                canVerify={state.data.can_verify}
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
}: {
  r: EvidenceRecord;
  canVerify: boolean;
  onChanged: () => void;
  onClose: () => void;
  headingRef: RefObject<HTMLHeadingElement | null>;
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
