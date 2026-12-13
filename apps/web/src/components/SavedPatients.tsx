import { useEffect, useState } from "react";
import { Link } from "react-router";

import { login } from "../auth/oidc";
import {
  type Availability,
  type PatientDetail,
  type PatientInputs,
  type Replay,
  getPatient,
  replayRun,
  savedPatients,
  shortDate,
} from "../sim/patientsApi";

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
  const n = (v: number) => (Number.isInteger(v) ? String(v) : v.toPrecision(3));
  return `${i.sex === "female" ? "Female" : "Male"}, ${n(i.age.value)} ${unit(i.age.unit)}, creatinine ${n(
    i.creatinine.value,
  )} ${unit(i.creatinine.unit)}`;
}

export function useSavedPatients(): [Availability | null, () => void] {
  const [state, setState] = useState<Availability | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    void savedPatients().then((a) => live && setState(a));
    return () => {
      live = false;
    };
  }, [tick]);
  return [state, () => setTick((t) => t + 1)];
}

/** Why there is no list: one sentence, and a login button where logging in would help. */
export function SavingUnavailable({ a }: { a: Exclude<Availability, { state: "ready" }> }) {
  if (a.state === "login")
    return (
      <div className="flex flex-wrap items-center gap-3">
        <p>{a.message}</p>
        <button type="button" className="vp-btn" onClick={() => void login(window.location.pathname)}>
          Log in
        </button>
      </div>
    );
  if (a.state === "error")
    return (
      <p role="alert" className="vp-notice vp-tone-danger" data-urgency="Action needed">
        Saved patients could not be loaded: {a.message}
      </p>
    );
  // "off" and "unreachable" are facts about this setup, not something to act on now: a quiet
  // line, so the page's own alerts (such as "the demo server is not running") stay the only ones.
  return (
    <p data-testid={a.state === "unreachable" ? "saving-unreachable" : "saving-off"} className="text-[var(--vp-ink-2)]">
      {a.message}
    </p>
  );
}

export function SavedPatients({ compact = false }: { compact?: boolean }) {
  const [a] = useSavedPatients();
  const [open, setOpen] = useState<string | null>(null);

  return (
    <section aria-labelledby="saved-title" className="space-y-3" data-testid="saved-patients">
      <h2 id="saved-title" className="text-xl font-bold">
        {compact ? "Recent patients" : "Saved patients"}
      </h2>
      {a === null && <p role="status">Loading saved patients…</p>}
      {a !== null && a.state !== "ready" && <SavingUnavailable a={a} />}
      {a?.state === "ready" && a.patients.length === 0 && (
        <p>
          No saved patients yet. Run a simulation on the{" "}
          <Link to="/simulate" className="font-semibold underline underline-offset-4">
            Doctor screen
          </Link>{" "}
          and choose Save this run.
        </p>
      )}
      {a?.state === "ready" && a.patients.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse">
            <caption className="sr-only">Saved patients, newest first</caption>
            <thead>
              <tr className="border-b border-[var(--vp-line-strong)] text-left">
                <th scope="col" className="py-2 pr-4">Reference</th>
                <th scope="col" className="py-2 pr-4 text-right">Version</th>
                <th scope="col" className="py-2 pr-4 text-right">Runs</th>
                <th scope="col" className="hidden py-2 pr-4 sm:table-cell">Saved by</th>
                <th scope="col" className="py-2">Saved</th>
              </tr>
            </thead>
            <tbody>
              {(compact ? a.patients.slice(0, COMPACT_ROWS) : a.patients).map((p) => (
                <tr key={p.patient_id} className="border-b border-[var(--vp-line)]">
                  <td className="py-2 pr-4">
                    {compact ? (
                      <Link
                        to={`/patients?open=${p.patient_id}`}
                        className="font-semibold underline decoration-[var(--vp-line-strong)] underline-offset-4"
                      >
                        {p.label}
                      </Link>
                    ) : (
                      <button
                        type="button"
                        aria-expanded={open === p.patient_id}
                        onClick={() => setOpen((o) => (o === p.patient_id ? null : p.patient_id))}
                        className="min-h-11 text-left font-semibold underline decoration-[var(--vp-line-strong)] underline-offset-4"
                      >
                        {p.label}
                      </button>
                    )}
                  </td>
                  <td className="py-2 pr-4 text-right tabular-nums">{p.latest_version}</td>
                  <td className="py-2 pr-4 text-right tabular-nums">{p.runs}</td>
                  <td className="hidden py-2 pr-4 sm:table-cell">{p.created_by}</td>
                  <td className="py-2 text-[var(--vp-ink-2)]">{shortDate(p.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {compact && a?.state === "ready" && a.patients.length > COMPACT_ROWS && (
        <Link to="/patients" className="font-semibold underline underline-offset-4">
          All saved patients
        </Link>
      )}
      {!compact && <OpenFromLink onOpen={setOpen} />}
      {!compact && open && <PatientRecord key={open} id={open} />}
    </section>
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

type Load = { kind: "loading" } | { kind: "ready"; p: PatientDetail } | { kind: "error"; message: string };

function PatientRecord({ id }: { id: string }) {
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  useEffect(() => {
    let live = true;
    void getPatient(id).then((r) => {
      if (live) setLoad(r.ok ? { kind: "ready", p: r.data } : { kind: "error", message: r.message });
    });
    return () => {
      live = false;
    };
  }, [id]);

  if (load.kind === "loading") return <p role="status">Loading the patient…</p>;
  if (load.kind === "error")
    return (
      <p role="alert" className="vp-notice vp-tone-danger" data-urgency="Action needed">
        This patient could not be loaded: {load.message}
      </p>
    );
  const p = load.p;
  return (
    <div className="vp-panel space-y-4 p-4 md:p-5" data-testid="patient-record">
      <h3 className="text-lg font-bold">{p.label}</h3>
      <div className="space-y-2">
        <h4 className="font-semibold">Versions</h4>
        <p className="text-[var(--vp-ink-2)]">Each change makes a new version. Nothing is overwritten.</p>
        <ol className="space-y-2">
          {[...p.versions].reverse().map((v) => (
            <li key={v.version} className="border-l-2 border-[var(--vp-line-strong)] pl-3">
              <span className="font-semibold">Version {v.version}</span>: {inputsSummary(v.inputs)}
              <span className="block text-[var(--vp-ink-2)]">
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

type ReplayState = { kind: "idle" } | { kind: "running" } | { kind: "done"; r: Replay } | { kind: "error"; message: string };

function RunRow({ run }: { run: PatientDetail["runs"][number] }) {
  const [rep, setRep] = useState<ReplayState>({ kind: "idle" });
  const check = () => {
    setRep({ kind: "running" });
    void replayRun(run.run_id).then((r) =>
      setRep(r.ok ? { kind: "done", r: r.data } : { kind: "error", message: r.message }),
    );
  };
  return (
    <li className="space-y-1.5 border-b border-[var(--vp-line)] pb-3" data-testid="saved-run">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <span className="font-semibold">
          {run.drug}, {run.route.replace("_", " ")}
        </span>
        <span className="vp-grade vp-grade-sm">
          Grade {run.grade}
        </span>
        <span>Version {run.patient_version}</span>
        <span className="text-[var(--vp-ink-2)]">
          {run.created_by}, {shortDate(run.created_at)}
        </span>
        <span className="font-mono text-sm text-[var(--vp-ink-2)]" title={run.snapshot_id}>
          Snapshot {run.snapshot_id.slice(0, 12)}
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className="vp-btn" onClick={check} disabled={rep.kind === "running"}>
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
        <p role="alert" className="vp-notice vp-tone-caution" data-urgency="Caution">
          The re-run differs in: {rep.r.differences.join(", ")}. Stored snapshot{" "}
          {rep.r.stored_snapshot_id.slice(0, 12)}, re-run {rep.r.replay_snapshot_id.slice(0, 12)}. The model or the
          evidence changed since this run was saved.
        </p>
      )}
      {rep.kind === "error" && (
        <p role="alert" className="vp-notice vp-tone-danger" data-urgency="Action needed">
          The re-run failed: {rep.message}
        </p>
      )}
    </li>
  );
}
