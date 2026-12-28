import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { login } from "../auth/oidc";
import {
  type Availability,
  type PatientDetail,
  type PatientInputs,
  type PatientSummary,
  type Replay,
  getPatient,
  replayRun,
  savedPatients,
  shortDate,
} from "../sim/patientsApi";
import { ConfidenceBadge } from "../ui/ConfidenceBadge";
import { DataTable, type Column } from "../ui/DataTable";
import { EmptyState } from "../ui/EmptyState";
import { formatCount, formatNumber, tallMan } from "../ui/format";
import { routeName } from "../ui/routeNames";
import { Highlight } from "./Highlight";

/**
 * Saved patients (REQ-096): a local reference, versioned inputs and the runs made with them.
 * Shown only where the server has the patient database and the user is logged in; the demos
 * say plainly that nothing is stored.
 */

const COMPACT_ROWS = 5;

const STORED_UNITS: Record<string, string> = {
  "micromole / liter": "µmol/L",
  "umol/L": "µmol/L",
  "milligram / deciliter": "mg/dL",
  year: "y",
};
const unit = (u: string) => STORED_UNITS[u] ?? u;

export function inputsSummary(i: PatientInputs): string {
  const n = (v: number) =>
    Number.isInteger(v) ? formatCount(v) : formatNumber(v);
  return `${i.sex === "female" ? "Female" : "Male"}, ${n(i.age.value)} ${unit(i.age.unit)}, creatinine ${n(
    i.creatinine.value,
  )} ${unit(i.creatinine.unit)}`;
}

export function useSavedPatients(): [Availability | null, () => void] {
  const [state, setState] = useState<Availability | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    // Whatever happens, the loading state ends: a rejected promise used to leave it hanging
    // for ever with no message (F-109).
    void savedPatients()
      .catch(
        (e: unknown): Availability => ({
          state: "error",
          message: `Saved patients could not be loaded (${e instanceof Error ? e.message : String(e)}).`,
        }),
      )
      .then((a) => live && setState(a));
    return () => {
      live = false;
    };
  }, [tick]);
  return [state, () => setTick((t) => t + 1)];
}

/** Why there is no list: one sentence, and a login button where logging in would help. */
export function SavingUnavailable({
  a,
}: {
  a: Exclude<Availability, { state: "ready" }>;
}) {
  if (a.state === "login")
    return (
      <div className="flex flex-wrap items-center gap-3">
        <p>{a.message}</p>
        <button
          type="button"
          className="vp-btn"
          onClick={() => void login(window.location.pathname)}
        >
          Log in
        </button>
      </div>
    );
  if (a.state === "error")
    return (
      <p
        role="alert"
        className="vp-notice vp-tone-danger"
        data-urgency="Action needed"
      >
        Saved patients could not be loaded: {a.message}
      </p>
    );
  // "off" and "unreachable" are facts about this setup, not something to act on now: a quiet
  // line, so the page's own alerts (such as "the demo server is not running") stay the only ones.
  return (
    <p
      data-testid={
        a.state === "unreachable" ? "saving-unreachable" : "saving-off"
      }
      className="text-ink-2"
    >
      {a.message}
    </p>
  );
}

export function SavedPatients({ compact = false }: { compact?: boolean }) {
  const [a] = useSavedPatients();
  const [open, setOpen] = useState<string | null>(null);
  /** What the reader pressed to open the record, so closing can return focus to it (F-158). */

  return (
    <section
      aria-labelledby="saved-title"
      className="space-y-3"
      data-testid="saved-patients"
    >
      <h2 id="saved-title" className="text-xl font-semibold">
        {compact ? "Recent patients" : "Saved patients"}
      </h2>
      {a === null && <p role="status">Loading saved patients…</p>}
      {a !== null && a.state !== "ready" && <SavingUnavailable a={a} />}
      {a?.state === "ready" && a.patients.length === 0 && (
        <p>
          No saved patients yet. Run a simulation on the{" "}
          <Link
            to="/simulate"
            className="font-semibold underline underline-offset-4"
          >
            Doctor screen
          </Link>{" "}
          and choose Save this run.
        </p>
      )}
      {a?.state === "ready" && a.patients.length > 0 && compact && (
        <RecentList patients={a.patients} />
      )}
      {a?.state === "ready" && a.patients.length > 0 && !compact && (
        <PatientList patients={a.patients} open={open} onOpen={setOpen} />
      )}
      {!compact && <OpenFromLink onOpen={setOpen} />}
      {/* The list renders the record for a row it opened (PatientList). This branch is only
          for a ?open= link, and it must never fetch one while the screen is saying that
          nothing is stored here: that printed a full record under "saving patients is off"
          (docs/FAULT_LIST.md F-077). */}
      {!compact && open && a !== null && a.state !== "ready" && (
        <p
          role="alert"
          className="vp-notice vp-tone-caution"
          data-urgency="Action needed"
          data-testid="record-unavailable"
        >
          That patient cannot be opened here, because the saved-patient list is
          not available on this screen. Nothing stored was read.
        </p>
      )}
    </section>
  );
}

/** Home: the five newest, each a link to its record on the Patients page. */
function RecentList({ patients }: { patients: PatientSummary[] }) {
  return (
    <>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse">
          <caption className="sr-only">Saved patients, newest first</caption>
          <thead>
            <tr className="border-b border-line-strong text-left">
              <th scope="col" className="py-2 pr-4">
                Reference
              </th>
              <th scope="col" className="py-2 pr-4 text-right">
                Version
              </th>
              <th scope="col" className="py-2 pr-4 text-right">
                Runs
              </th>
              <th scope="col" className="hidden py-2 pr-4 sm:table-cell">
                Saved by
              </th>
              <th scope="col" className="py-2">
                Saved
              </th>
            </tr>
          </thead>
          <tbody>
            {patients.slice(0, COMPACT_ROWS).map((p) => (
              <tr key={p.patient_id} className="border-b border-line">
                <td className="py-2 pr-4">
                  <Link
                    to={`/patients?open=${p.patient_id}`}
                    className="font-semibold underline decoration-line-strong underline-offset-4"
                  >
                    {p.label}
                  </Link>
                </td>
                <td className="py-2 pr-4 text-right tabular-nums">
                  {formatCount(p.latest_version)}
                </td>
                <td className="py-2 pr-4 text-right tabular-nums">
                  {formatCount(p.runs)}
                </td>
                <td className="hidden py-2 pr-4 sm:table-cell">
                  {p.created_by}
                </td>
                <td className="py-2 text-ink-2">{shortDate(p.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {patients.length > COMPACT_ROWS && (
        <Link
          to="/patients"
          className="font-semibold underline underline-offset-4"
        >
          All saved patients
        </Link>
      )}
    </>
  );
}

const listColumns = (
  q: string,
  open: string | null,
  onOpen: (id: string) => void,
): Column<PatientSummary>[] => [
  {
    id: "label",
    header: "Reference",
    width: 240,
    sortValue: (p) => p.label.toLowerCase(),
    csv: (p) => p.label,
    cell: (p) => (
      <button
        type="button"
        aria-expanded={open === p.patient_id}
        className="max-w-full truncate text-left font-semibold underline decoration-line-strong underline-offset-4"
        title={p.label}
        onClick={(e) => {
          e.stopPropagation();
          onOpen(p.patient_id);
        }}
      >
        <Highlight text={p.label} query={q} />
      </button>
    ),
  },
  {
    id: "version",
    header: "Version",
    width: 90,
    align: "right",
    sortValue: (p) => p.latest_version,
    cell: (p) => formatCount(p.latest_version),
  },
  {
    id: "runs",
    header: "Runs",
    width: 80,
    align: "right",
    sortValue: (p) => p.runs,
    cell: (p) => formatCount(p.runs),
  },
  {
    id: "by",
    header: "Saved by",
    width: 160,
    sortValue: (p) => p.created_by,
    cell: (p) => <Highlight text={p.created_by} query={q} />,
  },
  {
    id: "saved",
    header: "Saved",
    width: 170,
    sortValue: (p) => p.created_at,
    csv: (p) => p.created_at,
    cell: (p) => (
      <span className="whitespace-nowrap text-ink-2">
        {shortDate(p.created_at)}
      </span>
    ),
  },
];

/** Patients page: search, a runs filter, a sortable table and the open record beside it. */
function PatientList({
  patients,
  open,
  onOpen,
}: {
  patients: PatientSummary[];
  open: string | null;
  onOpen: (id: string | null) => void;
}) {
  const [q, setQ] = useState("");
  const [withRuns, setWithRuns] = useState(false);
  const needle = q.trim().toLowerCase();
  const rows = patients.filter(
    (p) =>
      (!withRuns || p.runs > 0) &&
      (!needle ||
        p.label.toLowerCase().includes(needle) ||
        p.created_by.toLowerCase().includes(needle)),
  );
  const withRunsCount = patients.filter((p) => p.runs > 0).length;
  const cols = listColumns(needle, open, (id) => onOpen(id));
  /** What the reader pressed to open the record, so closing returns focus to it (F-158). */
  const opener = useRef<HTMLElement | null>(null);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-4">
        <label className="grid gap-1">
          <span className="text-sm font-semibold">Search saved patients</span>
          <input
            type="search"
            className="vp-input w-64"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Reference or who saved it"
          />
        </label>
        <label className="inline-flex min-h-target items-center gap-2">
          <input
            type="checkbox"
            checked={withRuns}
            onChange={(e) => setWithRuns(e.target.checked)}
          />
          Only patients with saved runs ({formatCount(withRunsCount)})
        </label>
      </div>
      <p
        className="text-sm text-ink-2"
        data-testid="patient-count"
        aria-live="polite"
      >
        {rows.length === patients.length
          ? `${formatCount(patients.length)} patient${patients.length === 1 ? "" : "s"}`
          : `${formatCount(rows.length)} of ${formatCount(patients.length)} patients`}
      </p>
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,28rem)]">
        <div className="min-w-0" data-testid="patient-table">
          {rows.length === 0 ? (
            <EmptyState
              title="No saved patients match"
              body="Clear the search or the runs filter to see every saved patient."
              action={
                <button
                  type="button"
                  className="vp-btn"
                  onClick={() => {
                    setQ("");
                    setWithRuns(false);
                  }}
                >
                  Clear search and filter
                </button>
              }
            />
          ) : (
            <DataTable
              caption="Saved patients; open one to see its versions and runs"
              columns={cols}
              rows={rows}
              rowKey={(p) => p.patient_id}
              onOpen={(p) => {
                // Remember what the reader pressed, so closing can take them back to it.
                const el = document.activeElement;
                opener.current = el instanceof HTMLElement ? el : null;
                onOpen(p.patient_id);
              }}
              selectedKey={open}
              height={Math.min(560, 44 + rows.length * 37)}
              csvFileName="saved-patients"
              initialSort={{ id: "saved", dir: "desc" }}
            />
          )}
        </div>
        {open && (
          <div className="vp-sticky-panel xl:self-start">
            {/* Closing the record returns focus to the row that opened it: it used to land
                on <body>, which throws a keyboard reader back to the top of the page
                (docs/FAULT_LIST.md F-158). */}
            <PatientRecord
              key={open}
              id={open}
              onClose={() => {
                const row = opener.current;
                onOpen(null);
                requestAnimationFrame(() => row?.focus());
              }}
            />
          </div>
        )}
      </div>
    </div>
  );
}

/** The Home list links to /patients?open=<id>: open that patient once on arrival. */
function OpenFromLink({ onOpen }: { onOpen: (id: string) => void }) {
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("open");
    if (id) onOpen(id);
  }, [onOpen]);
  return null;
}

type Load =
  | { kind: "loading" }
  | { kind: "ready"; p: PatientDetail }
  | { kind: "error"; message: string };

function PatientRecord({ id, onClose }: { id: string; onClose: () => void }) {
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const heading = useRef<HTMLHeadingElement>(null);
  const ready = load.kind === "ready";
  useEffect(() => {
    if (ready) heading.current?.focus();
  }, [ready]);
  useEffect(() => {
    let live = true;
    void getPatient(id).then((r) => {
      if (live)
        setLoad(
          r.ok
            ? { kind: "ready", p: r.data }
            : { kind: "error", message: r.message },
        );
    });
    return () => {
      live = false;
    };
  }, [id]);

  if (load.kind === "loading") return <p role="status">Loading the patient…</p>;
  if (load.kind === "error")
    return (
      <p
        role="alert"
        className="vp-notice vp-tone-danger"
        data-urgency="Action needed"
      >
        This patient could not be loaded: {load.message}
      </p>
    );
  const p = load.p;
  return (
    <div
      className="vp-panel space-y-4 p-4"
      data-testid="patient-record"
      onKeyDown={(e) => {
        if (e.key === "Escape") onClose();
      }}
    >
      <div className="flex items-start justify-between gap-2">
        <h3
          ref={heading}
          tabIndex={-1}
          className="text-lg font-semibold outline-none"
        >
          {p.label}
        </h3>
        <button
          type="button"
          className="vp-btn vp-btn-ghost vp-btn-sm"
          aria-label="Close patient record"
          onClick={onClose}
        >
          <X aria-hidden="true" size={16} strokeWidth={1.5} />
        </button>
      </div>
      <div className="space-y-2">
        <h4 className="font-semibold">Versions</h4>
        <p className="text-ink-2">
          Each change makes a new version. Nothing is overwritten.
        </p>
        <ol className="space-y-2">
          {[...p.versions].reverse().map((v) => (
            <li key={v.version} className="border-l-2 border-line-strong pl-3">
              <span className="font-semibold">Version {v.version}</span>:{" "}
              {inputsSummary(v.inputs)}
              <span className="block text-ink-2">
                {v.change_note ? `${v.change_note}. ` : "First saved. "}
                {v.created_by}, {shortDate(v.created_at)}
              </span>
            </li>
          ))}
        </ol>
      </div>
      <div className="space-y-2">
        <h4 className="font-semibold">Saved runs</h4>
        {p.runs.length === 0 ? (
          <p>No runs saved for this patient yet.</p>
        ) : (
          <ul className="space-y-3">
            {p.runs.map((r) => (
              <RunRow key={r.run_id} run={r} />
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

type ReplayState =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "done"; r: Replay }
  | { kind: "error"; message: string };

function RunRow({ run }: { run: PatientDetail["runs"][number] }) {
  const [rep, setRep] = useState<ReplayState>({ kind: "idle" });
  const check = () => {
    setRep({ kind: "running" });
    void replayRun(run.run_id).then((r) =>
      setRep(
        r.ok
          ? { kind: "done", r: r.data }
          : { kind: "error", message: r.message },
      ),
    );
  };
  return (
    <li className="space-y-2 border-b border-line pb-3" data-testid="saved-run">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <span className="font-semibold">
          {tallMan(run.drug.charAt(0).toUpperCase() + run.drug.slice(1))},{" "}
          {routeName(run.route).toLowerCase()}
        </span>
        <ConfidenceBadge grade={run.grade} size="sm" />
        <span>Version {formatCount(run.patient_version)}</span>
        <span className="text-ink-2">
          {run.created_by}, {shortDate(run.created_at)}
        </span>
        <span className="font-mono text-sm text-ink-2" title={run.snapshot_id}>
          Snapshot {run.snapshot_id.slice(0, 12)}
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          className="vp-btn"
          onClick={check}
          disabled={rep.kind === "running"}
        >
          {rep.kind === "running" ? "Re-running…" : "Check it re-runs the same"}
        </button>
        <span role="status" aria-live="polite">
          {rep.kind === "done" &&
            rep.r.identical &&
            (rep.r.stored_snapshot_id === rep.r.replay_snapshot_id
              ? "Identical: the re-run matches every stored number."
              : "Identical numbers. The snapshot id differs because the software version changed.")}
        </span>
      </div>
      {rep.kind === "done" && !rep.r.identical && (
        <p
          role="alert"
          className="vp-notice vp-tone-caution"
          data-urgency="Caution"
        >
          The re-run differs in: {rep.r.differences.join(", ")}. Stored snapshot{" "}
          {rep.r.stored_snapshot_id.slice(0, 12)}, re-run{" "}
          {rep.r.replay_snapshot_id.slice(0, 12)}. The model or the evidence
          changed since this run was saved.
        </p>
      )}
      {rep.kind === "error" && (
        <p
          role="alert"
          className="vp-notice vp-tone-danger"
          data-urgency="Action needed"
        >
          The re-run failed: {rep.message}
        </p>
      )}
    </li>
  );
}
