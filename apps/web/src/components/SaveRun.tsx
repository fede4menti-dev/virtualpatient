import { useEffect, useId, useState } from "react";
import { Link } from "react-router";

import type { ClinicianRequest, ClinicianResponse } from "../sim/clinicianApi";
import {
  type PatientDetail,
  addVersion,
  createPatient,
  getPatient,
  inputsHash,
  labelProblem,
  latestVersion,
  saveRun,
  splitRequest,
} from "../sim/patientsApi";
import {
  SavingUnavailable,
  inputsSummary,
  useSavedPatients,
} from "./SavedPatients";

/**
 * "Save this run" under a doctor-screen result (REQ-096). The server re-runs the request from
 * the saved patient version, so what is stored is tied to exactly those inputs; the screen then
 * says whether the stored result matches the one shown.
 */

type Target = { kind: "new" } | { kind: "existing"; id: string };
type Match =
  | { kind: "none" }
  | { kind: "loading" }
  | { kind: "ready"; p: PatientDetail; same: boolean }
  | { kind: "error"; message: string };
type Saving =
  | { kind: "idle" }
  | { kind: "saving" }
  | {
      kind: "saved";
      id: string;
      label: string;
      version: number;
      sameResult: boolean;
      snapshot: string;
    }
  | { kind: "error"; message: string };

export function SaveRun({
  req,
  data,
}: {
  req: ClinicianRequest;
  data: ClinicianResponse;
}) {
  const [a, refresh] = useSavedPatients();
  const [target, setTarget] = useState<Target>({ kind: "new" });
  const [label, setLabel] = useState("");
  const [touched, setTouched] = useState(false);
  const [note, setNote] = useState("");
  const [match, setMatch] = useState<Match>({ kind: "none" });
  const [saving, setSaving] = useState<Saving>({ kind: "idle" });
  const ids = {
    label: useId(),
    labelHelp: useId(),
    note: useId(),
    pick: useId(),
  };
  const { inputs, regimen } = splitRequest(req);

  const existingId = target.kind === "existing" ? target.id : "";
  useEffect(() => {
    if (!existingId) return setMatch({ kind: "none" });
    let live = true;
    setMatch({ kind: "loading" });
    void Promise.all([getPatient(existingId), inputsHash(inputs)]).then(
      ([p, h]) => {
        if (!live) return;
        if (!p.ok) return setMatch({ kind: "error", message: p.message });
        if (!h.ok) return setMatch({ kind: "error", message: h.message });
        const latest = latestVersion(p.data);
        setMatch({
          kind: "ready",
          p: p.data,
          same: latest.inputs_hash === h.data.inputs_hash,
        });
      },
    );
    return () => {
      live = false;
    };
    // inputs come from req, which is fixed for this result (the component is keyed by it).
  }, [existingId]); // eslint-disable-line react-hooks/exhaustive-deps

  if (a === null) return null;
  if (a.state !== "ready")
    return (
      <div className="text-sm" data-testid="save-run">
        <SavingUnavailable a={a} />
      </div>
    );

  const labelError = target.kind === "new" ? labelProblem(label) : null;
  const needNote = match.kind === "ready" && !match.same;

  const submit = async () => {
    setTouched(true);
    if (target.kind === "new" && labelError) return;
    if (
      target.kind === "existing" &&
      (match.kind !== "ready" || (needNote && !note.trim()))
    )
      return;
    setSaving({ kind: "saving" });
    let id: string;
    let version: number;
    let patientLabel: string;
    if (target.kind === "new") {
      const made = await createPatient(label.trim(), inputs);
      if (!made.ok) return setSaving({ kind: "error", message: made.message });
      id = made.data.patient_id;
      version = 1;
      patientLabel = made.data.label;
    } else {
      if (match.kind !== "ready") return;
      id = match.p.patient_id;
      patientLabel = match.p.label;
      if (match.same) {
        version = latestVersion(match.p).version;
      } else {
        const v = await addVersion(id, inputs, note.trim());
        if (!v.ok) return setSaving({ kind: "error", message: v.message });
        version = latestVersion(v.data).version;
      }
    }
    const run = await saveRun(id, version, regimen);
    if (!run.ok) return setSaving({ kind: "error", message: run.message });
    const snapshot = run.data.result.snapshot.snapshot_id;
    setSaving({
      kind: "saved",
      id,
      label: patientLabel,
      version,
      snapshot,
      sameResult: snapshot === data.snapshot.snapshot_id,
    });
    refresh();
  };

  if (saving.kind === "saved")
    return (
      <div className="vp-panel space-y-2 p-4 md:p-4" data-testid="save-run">
        <p role="status" className="font-semibold">
          Saved to {saving.label}, version {saving.version}.
        </p>
        {saving.sameResult ? (
          <p>
            The stored result is the one on screen (snapshot{" "}
            {saving.snapshot.slice(0, 12)}).
          </p>
        ) : (
          <p
            role="alert"
            className="vp-notice vp-tone-caution"
            data-urgency="Caution"
          >
            The stored result differs from the one on screen (snapshot{" "}
            {saving.snapshot.slice(0, 12)} against{" "}
            {data.snapshot.snapshot_id.slice(0, 12)}). Open the saved run before
            relying on either.
          </p>
        )}
        <Link
          to={`/patients?open=${saving.id}`}
          className="font-semibold underline underline-offset-4"
        >
          Open {saving.label} in Saved patients
        </Link>
      </div>
    );

  return (
    <form
      className="vp-panel space-y-3 p-4 md:p-4"
      aria-labelledby={`${ids.label}-title`}
      data-testid="save-run"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <h2 id={`${ids.label}-title`} className="text-xl font-semibold">
        Save this run
      </h2>
      <fieldset className="flex flex-wrap gap-x-6 gap-y-2">
        <legend className="sr-only">Save to</legend>
        <label className="flex items-center gap-2">
          <input
            type="radio"
            name="save-target"
            checked={target.kind === "new"}
            onChange={() => setTarget({ kind: "new" })}
          />
          New patient
        </label>
        <label className="flex items-center gap-2">
          <input
            type="radio"
            name="save-target"
            disabled={a.patients.length === 0}
            checked={target.kind === "existing"}
            onChange={() =>
              setTarget({
                kind: "existing",
                id: a.patients[0]?.patient_id ?? "",
              })
            }
          />
          Add to a saved patient
        </label>
      </fieldset>

      {target.kind === "new" && (
        <div className="max-w-md space-y-1">
          <label htmlFor={ids.label} className="block font-semibold">
            Local reference
          </label>
          <input
            id={ids.label}
            className="vp-input w-full"
            value={label}
            maxLength={40}
            aria-describedby={ids.labelHelp}
            aria-invalid={touched && labelError !== null}
            onChange={(e) => setLabel(e.target.value)}
            onBlur={() => setTouched(true)}
          />
          <p id={ids.labelHelp} className="text-sm text-ink-2">
            For example "Bed 4 test". No names, NHS or hospital numbers, dates
            or e-mail addresses: identity stays in the hospital record.
          </p>
          {touched && labelError && (
            <p role="alert" className="text-sm font-semibold text-critical">
              {labelError}
            </p>
          )}
        </div>
      )}

      {target.kind === "existing" && (
        <div className="max-w-md space-y-2">
          <label htmlFor={ids.pick} className="block font-semibold">
            Saved patient
          </label>
          <select
            id={ids.pick}
            className="vp-input w-full"
            value={target.id}
            onChange={(e) =>
              setTarget({ kind: "existing", id: e.target.value })
            }
          >
            {a.patients.map((p) => (
              <option key={p.patient_id} value={p.patient_id}>
                {p.label} (version {p.latest_version})
              </option>
            ))}
          </select>
          {match.kind === "loading" && (
            <p role="status">Comparing with the saved version…</p>
          )}
          {match.kind === "error" && (
            <p
              role="alert"
              className="vp-notice vp-tone-danger"
              data-urgency="Action needed"
            >
              {match.message}
            </p>
          )}
          {match.kind === "ready" && <VersionMatch m={match} />}
          {needNote && (
            <div className="space-y-1">
              <label htmlFor={ids.note} className="block font-semibold">
                What changed
              </label>
              <input
                id={ids.note}
                className="vp-input w-full"
                value={note}
                maxLength={500}
                aria-invalid={touched && !note.trim()}
                onChange={(e) => setNote(e.target.value)}
              />
              {touched && !note.trim() && (
                <p role="alert" className="text-sm font-semibold text-critical">
                  Say what changed, for example "repeat creatinine".
                </p>
              )}
            </div>
          )}
        </div>
      )}

      <p className="text-sm text-ink-2">
        Saves: {inputsSummary(inputs)}, with this regimen and its result.
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="submit"
          className="vp-btn"
          disabled={saving.kind === "saving" || match.kind === "loading"}
        >
          {saving.kind === "saving" ? "Saving…" : "Save this run"}
        </button>
        {saving.kind === "saving" && (
          <span role="status">
            Saving and re-running from the saved inputs…
          </span>
        )}
      </div>
      {saving.kind === "error" && (
        <p
          role="alert"
          className="vp-notice vp-tone-danger"
          data-urgency="Action needed"
        >
          Not saved: {saving.message}
        </p>
      )}
    </form>
  );
}

function VersionMatch({ m }: { m: Extract<Match, { kind: "ready" }> }) {
  const latest = latestVersion(m.p);
  return m.same ? (
    <p data-testid="version-match">
      The inputs match version {latest.version}. The run is saved against it.
    </p>
  ) : (
    <p data-testid="version-match">
      The inputs differ from version {latest.version} (
      {inputsSummary(latest.inputs)}). Saving adds version {latest.version + 1}.
    </p>
  );
}
