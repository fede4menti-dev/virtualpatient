import { abortedByCaller, serverMessage } from "./demoApi";
import { firstBadField, wrongShapeMessage } from "./shape";
import type { ClinicianRequest, Outcome } from "./clinicianApi";

/** Wire types for POST /api/v1/demo/clinician/interaction (apps/api/src/vp_api/clinician.py). */

type Q = { value: number; unit: string };

/** What one other medicine does to one enzyme. At least one mechanism. */
export interface EffectInput {
  enzyme: string;
  ki?: Q;
  kinact?: Q;
  ki_inact?: Q;
  emax?: Q;
  ec50?: Q;
}

export interface OtherMedicineInput {
  name: string;
  /** First dose on the regimen clock (0 h is the earliest first dose of any medicine). */
  start: Q;
  dose: Q;
  number_of_doses: number;
  interval?: Q;
  clearance_over_f: Q;
  volume_over_f: Q;
  absorption_rate: Q;
  fu: Q;
  effects: EffectInput[];
}

export interface EnzymeInput {
  name: string;
  kdeg: Q;
  fm: Q;
}

/** Up to 4 other medicines and 4 enzymes (the server's MAX_OTHER and MAX_ENZYMES). */
export const MAX_OTHER = 4;
export const MAX_ENZYMES = 4;

export interface InteractionRequest {
  victim: ClinicianRequest;
  victim_start: Q;
  medicines: OtherMedicineInput[];
  enzymes: EnzymeInput[];
}

type Band = { unit: "ug/L"; p05: number[]; p50: number[]; p95: number[] };
export type Ratio = { p05: number; p50: number; p95: number };

/** Every dose of one medicine on the regimen clock, as simulated. */
export interface DoseLine {
  name: string;
  role: "victim" | "other";
  dose: string;
  route: string;
  times: number[];
  infusion_hours: number | null;
}

export interface MedicineResult {
  name: string;
  start: number;
  unbound: number[];
  peak_unbound_ug_l: number;
  /** The victim's AUC ratio with this medicine alone. */
  alone: Ratio;
  static_alone: number;
  effects: string[];
}

export interface EnzymeCurve {
  name: string;
  reversible: number[];
  amount: number[];
  activity: number[];
}

export interface InteractionResponse {
  drug: string;
  times_unit: "h";
  times: number[];
  victim_start: number;
  schedule: DoseLine[];
  without: Band;
  /** With every other medicine at once. */
  with_interaction: Band;
  medicines: MedicineResult[];
  medicines_note: string;
  enzymes: EnzymeCurve[];
  /** All other medicines together. */
  auc_ratio: Ratio;
  combination_note: string | null;
  auc_window: string;
  static_check: {
    activity_at_peak: Record<string, number>;
    ratio_at_peak: number;
    same_direction: boolean;
    formula: string;
    note: string;
  };
  method: string;
  citations: string[];
  warnings: string[];
  assumptions: string[];
  grade: string;
  grade_reasons: { code: string; message: string }[];
  samples: number;
  seed: number;
}

/** The fields the interaction screen reads before it draws anything. */
const INTERACTION_SHAPE = {
  drug: "string",
  times: "number[]",
  "without.p50": "number[]",
  "with_interaction.p50": "number[]",
  medicines: "array",
  enzymes: "array",
  "auc_ratio.p50": "number",
} as const;

export async function runInteraction(
  req: InteractionRequest,
  signal?: AbortSignal,
): Promise<Outcome<InteractionResponse>> {
  let r: Response;
  try {
    r = await fetch("/api/v1/demo/clinician/interaction", {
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
  if (r.status === 404)
    return {
      ok: false,
      message:
        "The demo server that is running has no interactions screen. Stop it (Ctrl+C in its window) and start it again with ./demo.sh",
    };
  if (!r.ok) return { ok: false, message: await serverMessage(r) };
  const body: unknown = await r.json();
  const bad = firstBadField(body, INTERACTION_SHAPE);
  if (bad !== null)
    return { ok: false, message: wrongShapeMessage(bad, "interaction result") };
  return { ok: true, data: body as InteractionResponse };
}
