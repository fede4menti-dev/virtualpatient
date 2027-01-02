import { abortedByCaller, serverMessage } from "./demoApi";
import { firstBadField, wrongShapeMessage } from "./shape";
import type { PbpkResponse } from "./pbpkApi";
import { formatUnit } from "../ui/format";

/** Wire types for /api/v1/demo/clinician (apps/api/src/vp_api/clinician.py). */

type Q = { value: number; unit: string };

export type Exclusion =
  | "acutely_unwell"
  | "liver_disease"
  | "interacting_medicine"
  | "pregnant";

export interface ClinicianRequest {
  sex: "female" | "male";
  age: Q;
  creatinine: Q;
  exclusions: Exclusion[];
  confirmed_none: boolean;
  drug: string;
  route: "iv_bolus" | "iv_infusion" | "oral";
  infusion_duration?: Q;
  dose: Q;
  number_of_doses: number;
  interval?: Q;
  tdm?: TdmInput;
}

export interface TdmInput {
  levels: { time_after_first_dose: Q; level: Q }[];
  assay_error: { cv: Q; sd: Q };
}

export interface ClearanceRange {
  unit: "L/h";
  p05: number;
  p50: number;
  p95: number;
  most_likely: number | null;
}

export interface TdmResult {
  n_levels: number;
  measured_times: number[];
  measured_levels: number[];
  weighted_residuals: number[];
  clearance_before: ClearanceRange;
  clearance_after: ClearanceRange;
  plasma_after: { unit: "ug/L"; p05: number[]; p50: number[]; p95: number[] };
  headline_after: Metric[];
  effective_sample_size: number;
  proposals: number;
  method: string;
  citation: string;
  warnings: string[];
  assumptions: string[];
}

/** Every organ's level over time, same unit and times as the plasma (clinician.py TissueLevels). */
export interface TissueLevels {
  levels: {
    tissue: string;
    band: { unit: "ug/L"; p05: number[]; p50: number[]; p95: number[] };
    kp: number;
  }[];
  /** One per time: true in the hour after each dose (or infusion end), when levels are not representative. */
  early: boolean[];
  note: string;
}

export interface DrugInfo {
  id: string;
  name: string;
  routes: string[];
  blocked_routes: Record<string, string>;
}

export interface Metric {
  name: string;
  unit: string;
  p05: number;
  p50: number;
  p95: number;
  explanation: string;
}

export interface Snapshot {
  snapshot_id: string;
  request_hash: string;
  drug_bundle: string;
  physiology_bundle: string;
  equations_bundle: string;
  code_commit: string;
  solver: string;
  seed: number;
  samples: number;
}

export interface Citation {
  key: string;
  identifier: string;
  title: string;
  year: number;
}

export interface ClinicianResponse {
  snapshot: Snapshot;
  citations: Citation[];
  drug: string;
  route: string;
  times_unit: "h";
  times: number[];
  plasma: { unit: "ug/L"; p05: number[]; p50: number[]; p95: number[] };
  headline: Metric[];
  clearance_check: {
    unit: "L/h";
    predicted_p05: number;
    predicted_p50: number;
    predicted_p95: number;
    observed_mean: number;
    observed_sd: number;
    observed_population: Record<string, string>;
    observed_source: string;
    note: string;
  };
  kidney: {
    egfr_ml_min_173: number;
    body_surface_area_m2: number;
    gfr_ml_min: number;
    formula: string;
    citation: string;
    flags: string[];
    note: string;
  };
  drug_values: {
    key: string;
    value: number;
    unit: string;
    source: string;
    source_locator: string;
    population: Record<string, string>;
    note: string | null;
    verified: boolean;
  }[];
  kp_used: { tissue: string; kp: number; from_source_tissues: string[] }[];
  variability: string;
  renal_note: string;
  peak_note: string;
  assumptions: string[];
  body_note: string;
  grade: string;
  grade_reasons: { code: string; message: string }[];
  samples: number;
  seed: number;
  tissues: TissueLevels;
  detail: PbpkResponse;
  tdm: TdmResult | null;
}

/** Display form of a wire unit (the wire uses plain ASCII): the ISMP forms, "mcg" never "µg". */
export function showUnit(u: string): string {
  return formatUnit(u);
}

async function notRunning(): Promise<string> {
  const serverUp = await fetch("/health").then(
    (h) => h.ok,
    () => false,
  );
  return serverUp
    ? "The demo server that is running is an older version without the doctor screen. Stop it (Ctrl+C in its window) and start it again with ./demo.sh"
    : "The demo server is not running. Start it with ./demo.sh";
}

export type Outcome<T> = { ok: true; data: T } | { ok: false; message: string };

/** Never throws: a failed call becomes a message the page shows as it is. */
export async function listDrugs(): Promise<Outcome<DrugInfo[]>> {
  try {
    const r = await fetch("/api/v1/demo/clinician/drugs");
    if (r.status === 404) return { ok: false, message: await notRunning() };
    if (!r.ok)
      return {
        ok: false,
        message: await serverMessage(r),
      };
    return { ok: true, data: (await r.json()) as DrugInfo[] };
  } catch (e) {
    return {
      ok: false,
      message: abortedByCaller(e)
        ? "The run was stopped before the server answered."
        : "The demo server could not be reached. Check that it is running, then try again.",
    };
  }
}

export interface RouteListing {
  id: string;
  name: string;
  status: "modelled" | "not_modelled";
  detail: string;
  assumptions: string[];
}

/**
 * A route's name as the engine's own registry gives it: "Intravenous infusion (constant
 * rate)", "Oral".
 *
 * Use this wherever the reader is choosing or reading back what the engine was asked to do,
 * so the name beside a result matches the name on the control that produced it. The dose
 * timeline once said "IV bolus" and "by mouth" where the radio above it said "Intravenous
 * bolus" and "Oral", from three separate tables (F-220).
 *
 * The other list, `src/ui/routeNames.ts`, names a route for someone skimming a table or a
 * report ("By mouth", "Under the tongue"). That split is deliberate: see the comment there.
 * The two are not interchangeable, which is why neither is called plain `routeName`.
 *
 * The fallback is the raw id, which is ugly on purpose: a route the registry does not know
 * should look wrong rather than get a plausible name invented for it.
 */
export function registryRouteName(
  id: string,
  all: readonly RouteListing[],
): string {
  return all.find((r) => r.id === id)?.name ?? id;
}

export async function listRoutes(): Promise<Outcome<RouteListing[]>> {
  try {
    const r = await fetch("/api/v1/demo/clinician/routes");
    if (!r.ok)
      return {
        ok: false,
        message: await serverMessage(r),
      };
    return { ok: true, data: (await r.json()) as RouteListing[] };
  } catch (e) {
    return {
      ok: false,
      message: abortedByCaller(e)
        ? "The run was stopped before the server answered."
        : "The demo server could not be reached. Check that it is running, then try again.",
    };
  }
}

/** Ask the server for the HTML report of this request (it re-runs the same seeded simulation). */
export async function downloadReport(
  req: ClinicianRequest,
): Promise<Outcome<{ blob: Blob; name: string }>> {
  try {
    const r = await fetch("/api/v1/demo/clinician/report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    });
    if (!r.ok)
      return {
        ok: false,
        message: await serverMessage(r),
      };
    const cd = r.headers.get("Content-Disposition") ?? "";
    const name =
      /filename="([^"]+)"/.exec(cd)?.[1] ?? "virtualpatient-report.html";
    return { ok: true, data: { blob: await r.blob(), name } };
  } catch (e) {
    return {
      ok: false,
      message: abortedByCaller(e)
        ? "The run was stopped before the server answered."
        : "The demo server could not be reached. Check that it is running, then try again.",
    };
  }
}

/** The fields the doctor screen reads before it draws anything. */
const SIMULATE_SHAPE = {
  drug: "string",
  grade: "string",
  grade_reasons: "array",
  headline: "array",
  times: "number[]",
  times_unit: "string",
  "plasma.p50": "number[]",
  "kidney.egfr_ml_min_173": "number",
  "snapshot.snapshot_id": "string",
  assumptions: "string[]",
  citations: "array",
} as const;

export async function runClinician(
  req: ClinicianRequest,
  signal?: AbortSignal,
): Promise<Outcome<ClinicianResponse>> {
  let r: Response;
  try {
    r = await fetch("/api/v1/demo/clinician/simulate", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(req),
      signal,
    });
  } catch (e) {
    return {
      ok: false,
      message: abortedByCaller(e)
        ? "The run was stopped before the server answered."
        : "The demo server could not be reached. Check that it is running, then try again.",
    };
  }
  if (r.status === 404) return { ok: false, message: await notRunning() };
  if (!r.ok) return { ok: false, message: await serverMessage(r) };
  const body: unknown = await r.json();
  const bad = firstBadField(body, SIMULATE_SHAPE);
  if (bad !== null)
    return { ok: false, message: wrongShapeMessage(bad, "simulation result") };
  return { ok: true, data: body as ClinicianResponse };
}

/**
 * How many hours of simulation a course asks for, by the server's own arithmetic.
 *
 * Mirrors _pbpk_request in apps/api/src/vp_api/clinician.py: the course runs to the last dose,
 * then the app watches for the observation window, and an infusion pushes that window out by
 * its own length because the watch starts when the last infusion ends.
 *
 *   tau  = the interval, or the observation window for a single dose
 *   tail = the observation window if tau is shorter than it, else tau
 *   span = tau x (doses - 1) + tail + infusion duration
 *
 * Each box on the form bounds its own value, so 200 doses 24 h apart is inside every band and
 * 4,800 hours of simulation, which the server refuses after the click. Worked out here so the
 * form can say so while it is being filled in (docs/FAULT_LIST.md F-245).
 *
 * Returns null when a value needed for the sum is missing or not a number: no span is claimed
 * from a half-filled form.
 */
export function courseSpanHours(
  doses: number,
  intervalH: number | null,
  infusionH: number | null,
  observationWindowH: number,
): number | null {
  if (!Number.isFinite(doses) || doses < 1) return null;
  if (!Number.isFinite(observationWindowH) || observationWindowH <= 0)
    return null;
  const tau =
    doses > 1
      ? intervalH !== null && Number.isFinite(intervalH) && intervalH > 0
        ? intervalH
        : null
      : observationWindowH;
  if (tau === null) return null;
  const tail = tau < observationWindowH ? observationWindowH : tau;
  const infusion =
    infusionH !== null && Number.isFinite(infusionH) && infusionH > 0
      ? infusionH
      : 0;
  return tau * (doses - 1) + tail + infusion;
}
