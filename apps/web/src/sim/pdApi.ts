/** Wire types for /api/v1/demo/pd (apps/api/src/vp_api/pd_demo.py). */

import {
  abortedByCaller,
  serverMessage,
  type GradeReason,
  type Quantity,
} from "./demoApi";

/** Percentile curves in mg/L, the same shape the simple model's response uses. */
export interface Band {
  unit: "mg/L";
  p05: number[];
  p50: number[];
  p95: number[];
}
import { firstBadField, wrongShapeMessage } from "./shape";

export interface Uncertain {
  median: Quantity;
  cv: Quantity;
}

export interface SigmoidEmaxSpec {
  kind: "sigmoid_emax";
  /** A label, not a unit the server parses: an effect can be mmHg, a score, or nothing. */
  effect_unit: string;
  e0: number;
  /** May be negative: an effect that falls as the concentration rises. */
  emax: number;
  ec50: Quantity;
  hill: Quantity;
  /** Given, the effect follows an effect compartment filling at this rate, not the plasma. */
  ke0?: Quantity;
}

export interface IndirectSpec {
  kind: "indirect_response";
  indirect_kind: "I" | "II" | "III" | "IV";
  effect_unit: string;
  kin: number;
  kout: Quantity;
  max_effect: Quantity;
  c50: Quantity;
  ke0?: Quantity;
}

export type EffectSpec = SigmoidEmaxSpec | IndirectSpec;

export interface PdRequest {
  route: "iv_bolus" | "oral";
  dose: Quantity;
  interval: Quantity;
  number_of_doses: number;
  clearance: Uncertain;
  volume: Uncertain;
  absorption_rate?: Uncertain;
  bioavailability?: Quantity;
  horizon: Quantity;
  samples: number;
  seed: number;
  effect: EffectSpec;
}

export interface PdResponse {
  times_unit: "h";
  times: number[];
  concentration: Band;
  effect: { unit: string; p05: number[]; p50: number[]; p95: number[] };
  effect_site: Band | null;
  effect_explanation: string;
  spread_note: string;
  grade: string;
  grade_reasons: GradeReason[];
  assumptions: string[];
  samples: number;
  seed: number;
  solver: string;
  disclaimer: string;
}

export type PdOutcome =
  | { ok: true; data: PdResponse }
  | { ok: false; message: string };

const OLDER_SERVER =
  "The demo server that is running is an older version without the effect screen. Stop it (Ctrl+C in its window) and start it again with ./demo.sh";
const NO_SERVER = "The demo server is not running. Start it with ./demo.sh";

const SHAPE = {
  times: "number[]",
  "effect.p50": "number[]",
  "concentration.p50": "number[]",
  effect_explanation: "string",
  grade: "string",
} as const;

/** Never throws: a failed run becomes a message the page shows as it is. */
export async function runPd(
  req: PdRequest,
  signal?: AbortSignal,
): Promise<PdOutcome> {
  let r: Response;
  try {
    r = await fetch("/api/v1/demo/pd", {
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
    const up = await fetch("/health").then(
      (h) => h.ok,
      () => false,
    );
    return { ok: false, message: up ? OLDER_SERVER : NO_SERVER };
  }
  if (!r.ok)
    return {
      ok: false,
      message: `The server refused the run: ${await serverMessage(r)}`,
    };
  const body: unknown = await r.json();
  const bad = firstBadField(body, SHAPE);
  if (bad !== null)
    return { ok: false, message: wrongShapeMessage(bad, "result") };
  return { ok: true, data: body as PdResponse };
}
