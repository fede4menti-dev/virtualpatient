import { errorDetail } from "./demoApi";
import type { ClinicianRequest, Outcome } from "./clinicianApi";

/** Wire types for POST /api/v1/demo/clinician/interaction (apps/api/src/vp_api/clinician.py). */

type Q = { value: number; unit: string };

export interface PerpetratorInput {
  name: string;
  dose: Q;
  number_of_doses: number;
  interval?: Q;
  clearance_over_f: Q;
  volume_over_f: Q;
  absorption_rate: Q;
  fu: Q;
  ki?: Q;
  kinact?: Q;
  ki_inact?: Q;
  emax?: Q;
  ec50?: Q;
}

export interface InteractionRequest {
  victim: ClinicianRequest;
  victim_start: Q;
  perpetrator: PerpetratorInput;
  enzyme: { name: string; kdeg: Q; fm: Q };
}

type Band = { unit: "ug/L"; p05: number[]; p50: number[]; p95: number[] };

export interface InteractionResponse {
  drug: string;
  perpetrator: string;
  enzyme: string;
  times_unit: "h";
  times: number[];
  victim_start: number;
  without: Band;
  with_interaction: Band;
  perpetrator_unbound: number[];
  perpetrator_note: string;
  enzyme_curve: { name: string; reversible: number[]; amount: number[]; activity: number[] };
  auc_ratio: { p05: number; p50: number; p95: number };
  auc_window: string;
  static_check: {
    peak_unbound_ug_l: number;
    activity_at_peak: number;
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
    return { ok: false, message: `Could not reach the demo server (${e instanceof Error ? e.message : String(e)}).` };
  }
  if (r.status === 404)
    return {
      ok: false,
      message:
        "The demo server that is running has no interactions screen. Stop it (Ctrl+C in its window) and start it again with ./demo.sh",
    };
  if (!r.ok) return { ok: false, message: await errorDetail(r) };
  return { ok: true, data: (await r.json()) as InteractionResponse };
}
