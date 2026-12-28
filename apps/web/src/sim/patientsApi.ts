import { apiFetch, loginAvailable } from "../auth/oidc";
import type { ClinicianRequest, ClinicianResponse } from "./clinicianApi";
import { abortedByCaller, serverMessage } from "./demoApi";
import { savesPatients } from "./health";

/** Wire types for /api/v1/patients (apps/api/src/vp_api/patients.py). */

const BASE = "/api/v1/patients";

export type PatientInputs = Pick<
  ClinicianRequest,
  "sex" | "age" | "creatinine" | "exclusions" | "confirmed_none"
>;
export type RegimenInput = Omit<ClinicianRequest, keyof PatientInputs>;

export interface PatientVersion {
  version: number;
  inputs: PatientInputs;
  inputs_hash: string;
  change_note: string | null;
  created_at: string;
  created_by: string;
}

export interface RunSummary {
  run_id: string;
  patient_version: number;
  drug: string;
  route: string;
  grade: "A" | "B" | "C" | "D";
  snapshot_id: string;
  created_at: string;
  created_by: string;
}

export interface PatientSummary {
  patient_id: string;
  label: string;
  created_at: string;
  created_by: string;
  latest_version: number;
  runs: number;
}

export interface PatientDetail {
  patient_id: string;
  label: string;
  created_at: string;
  created_by: string;
  versions: PatientVersion[];
  runs: RunSummary[];
}

export interface SavedRun {
  run_id: string;
  patient_id: string;
  patient_version: number;
  created_at: string;
  created_by: string;
  request: ClinicianRequest;
  result: ClinicianResponse;
}

export interface Replay {
  run_id: string;
  identical: boolean;
  stored_snapshot_id: string;
  replay_snapshot_id: string;
  differences: string[];
}

/**
 * Why saving is or is not offered here. Saving needs the hospital database and a login; the
 * local and hosted demos have neither, on purpose (H-022, H-024).
 */
export type Availability =
  | { state: "ready"; patients: PatientSummary[] }
  | { state: "off"; message: string }
  | { state: "login"; message: string }
  | { state: "forbidden"; message: string }
  | { state: "unreachable"; message: string }
  | { state: "error"; message: string };

export const SAVING_OFF =
  "Saving patients is off here. It needs the hospital database and a login, so the demo never stores what you type.";

export const SAVING_UNREACHABLE =
  "Saved patients are not available right now: the server could not be reached. Nothing you type here is stored.";

/** No answer from the API itself: the network failed (0) or the proxy in front of it did. */
const UNREACHABLE_STATUS = new Set([0, 502, 504]);

export type Outcome<T> =
  | { ok: true; data: T }
  | { ok: false; status: number; message: string };

async function call<T>(path: string, init?: RequestInit): Promise<Outcome<T>> {
  let r: Response;
  try {
    r = await apiFetch(path, {
      ...init,
      headers: init?.body ? { "content-type": "application/json" } : undefined,
    });
  } catch (e) {
    return {
      ok: false,
      status: 0,
      message: abortedByCaller(e)
        ? "The request was stopped before the server answered."
        : "The server could not be reached. Check your connection, then try again.",
    };
  }
  if (!r.ok)
    return { ok: false, status: r.status, message: await serverMessage(r) };
  // A body that is not the JSON it claims to be used to throw out of this promise, so the
  // caller's loading state never ended and the list spun for ever (docs/FAULT_LIST.md F-109).
  try {
    return { ok: true, data: (await r.json()) as T };
  } catch (e) {
    return {
      ok: false,
      status: r.status,
      message:
        "The server's answer could not be read. It replied, but not with the list this page expects. Try again.",
    };
  }
}

const post = <T>(path: string, body: unknown) =>
  call<T>(path, { method: "POST", body: JSON.stringify(body) });

/** Never throws. 404 means this server has no patient store (no database). */
export async function savedPatients(): Promise<Availability> {
  // Asked first, so a deployment that stores nothing is never probed with a request the
  // browser will log as a 404 (docs/FAULT_LIST.md F-160). Only a clear "no" stops the ask:
  // a /health that could not be read says nothing about saving, so the request goes out and
  // reports what it finds.
  if ((await savesPatients()) === "no")
    return { state: "off", message: SAVING_OFF };
  const r = await call<PatientSummary[]>(BASE);
  if (r.ok) return { state: "ready", patients: r.data };
  if (r.status === 404) return { state: "off", message: SAVING_OFF };
  if (UNREACHABLE_STATUS.has(r.status))
    return { state: "unreachable", message: SAVING_UNREACHABLE };
  if (r.status === 401)
    return loginAvailable()
      ? { state: "login", message: "Log in to see and save patients." }
      : { state: "off", message: SAVING_OFF };
  if (r.status === 403)
    return {
      state: "forbidden",
      message:
        "Your role cannot see saved patients. Clinicians and pharmacists can.",
    };
  return { state: "error", message: r.message };
}

export const getPatient = (id: string) => call<PatientDetail>(`${BASE}/${id}`);
export const createPatient = (label: string, inputs: PatientInputs) =>
  post<PatientDetail>(BASE, { label, inputs });
export const addVersion = (
  id: string,
  inputs: PatientInputs,
  changeNote: string,
) =>
  post<PatientDetail>(`${BASE}/${id}/versions`, {
    inputs,
    change_note: changeNote,
  });
export const inputsHash = (inputs: PatientInputs) =>
  post<{ inputs_hash: string }>(`${BASE}/inputs-hash`, inputs);
export const saveRun = (id: string, version: number, regimen: RegimenInput) =>
  post<SavedRun>(`${BASE}/${id}/runs`, { version, regimen });
export const getRun = (runId: string) =>
  call<SavedRun>(`${BASE}/runs/${runId}`);
export const replayRun = (runId: string) =>
  post<Replay>(`${BASE}/runs/${runId}/replay`, {});

/** The newest version. The server always creates version 1 with the patient. */
export function latestVersion(p: PatientDetail): PatientVersion {
  const v = p.versions.at(-1);
  if (!v) throw new Error("a saved patient always has a version 1");
  return v;
}

/** Split a doctor-screen request into the saved patient part and the regimen part. */
export function splitRequest(req: ClinicianRequest): {
  inputs: PatientInputs;
  regimen: RegimenInput;
} {
  const { sex, age, creatinine, exclusions, confirmed_none, ...regimen } = req;
  return {
    inputs: { sex, age, creatinine, exclusions, confirmed_none },
    regimen,
  };
}

/** Same rule as the server (patients.py _IDENTIFIER), so the screen can say why before saving. */
export function labelProblem(label: string): string | null {
  const v = label.trim();
  if (!v) return "Give the patient a local reference, such as 'Bed 4 test'.";
  if (v.length > 40) return "Keep the reference to 40 characters or fewer.";
  if (/\d(?:[\s-]?\d){5,}|\b\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}\b|@/.test(v))
    return "This looks like an NHS or hospital number, a date or an e-mail address. Use a local reference instead and keep identity in the hospital record.";
  return null;
}

export function shortDate(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}
