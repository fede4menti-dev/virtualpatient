/** Wire types for POST /api/v1/demo/pbpk (apps/api/src/vp_api/pbpk_demo.py). */

import {
  abortedByCaller,
  serverMessage,
  type GradeReason,
  type Quantity,
} from "./demoApi";
import { firstBadField, wrongShapeMessage } from "./shape";

export const TISSUES = [
  "lung",
  "liver",
  "gut",
  "kidney",
  "brain",
  "heart",
  "muscle",
  "adipose",
  "skin",
  "bone",
  "gonads",
] as const;
export type Tissue = (typeof TISSUES)[number];

export interface PbpkRequest {
  sex: "female" | "male";
  age: Quantity;
  gfr: Quantity;
  drug: {
    fu: Quantity;
    blood_plasma_ratio: Quantity;
    kp: Record<Tissue, Quantity>;
    hepatic_intrinsic_clearance: { median: Quantity; cv: Quantity };
    renal_secretion: Quantity;
    fraction_reabsorbed: Quantity;
  };
  route: "iv_bolus" | "oral";
  oral?: {
    absorption_rate: { median: Quantity; cv: Quantity };
    fa: Quantity;
    fg: Quantity;
  };
  dose: Quantity;
  /** Time between doses. Left out for a single dose (F-148). */
  interval?: Quantity;
  number_of_doses: number;
  horizon: Quantity;
  target_lower?: Quantity;
  target_upper?: Quantity;
  samples: number;
  seed: number;
}

export interface TissueRow {
  name: Tissue;
  volume_l: number;
  blood_flow_l_per_h: number | null;
  drains_to: "venous" | "liver";
  kp: number;
  median_cmax_mg_per_l: number;
  median_tmax_h: number;
  curve: { unit: "mg/L"; p05: number[]; p50: number[]; p95: number[] };
}

export interface DerivedValue {
  name: string;
  value: number;
  unit: string;
  formula: string;
}

export interface PbpkResponse {
  times_unit: "h";
  times: number[];
  plasma: { unit: "mg/L"; p05: number[]; p50: number[]; p95: number[] };
  body: {
    sex: string;
    age_years: number;
    body_weight_kg: number;
    height_cm: number;
    arterial_volume_l: number;
    venous_volume_l: number;
    interpolated_between: [number, number];
    record_count: number;
    all_verified: boolean;
    sources: string[];
  };
  tissues: TissueRow[];
  derived: DerivedValue[];
  probability_in_window: string | null;
  probability_ci: [number, number] | null;
  window_definition: string | null;
  grade: string;
  grade_reasons: GradeReason[];
  samples: number;
  seed: number;
  solver: string;
  worst_numerical_error: number;
}

export type PbpkOutcome =
  | { ok: true; data: PbpkResponse }
  | { ok: false; message: string };

/** Never throws: a failed run becomes a message the page shows as it is. */
/** The fields the whole-body screen reads before it draws anything. */
const PBPK_SHAPE = {
  times: "number[]",
  times_unit: "string",
  "plasma.p50": "number[]",
  "body.age_years": "number",
  tissues: "array",
} as const;

export async function runPbpk(
  req: PbpkRequest,
  signal?: AbortSignal,
): Promise<PbpkOutcome> {
  let r: Response;
  try {
    r = await fetch("/api/v1/demo/pbpk", {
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
  if (r.status === 404) {
    const serverUp = await fetch("/health").then(
      (h) => h.ok,
      () => false,
    );
    return {
      ok: false,
      message: serverUp
        ? "The demo server that is running is an older version without the whole-body model. Stop it (Ctrl+C in its window) and start it again with ./demo.sh"
        : "The demo server is not running. Start it with ./demo.sh",
    };
  }
  if (!r.ok) {
    return {
      ok: false,
      message: `The server refused the run: ${await serverMessage(r)}`,
    };
  }
  const body: unknown = await r.json();
  const bad = firstBadField(body, PBPK_SHAPE);
  if (bad !== null)
    return { ok: false, message: wrongShapeMessage(bad, "whole-body result") };
  return { ok: true, data: body as PbpkResponse };
}
