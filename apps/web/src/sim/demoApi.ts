/** Wire types for POST /api/v1/demo/simulate (apps/api/src/vp_api/demo.py). */

import { firstBadField, wrongShapeMessage } from "./shape";

export interface Quantity {
  value: number;
  unit: string;
}

export interface DemoRequest {
  route: "iv_bolus" | "oral";
  dose: Quantity;
  interval: Quantity;
  number_of_doses: number;
  clearance: { median: Quantity; cv: Quantity };
  volume: { median: Quantity; cv: Quantity };
  absorption_rate?: { median: Quantity; cv: Quantity };
  bioavailability?: Quantity;
  target_lower: Quantity;
  target_upper: Quantity;
  horizon: Quantity;
  samples: number;
  seed: number;
}

export interface GradeReason {
  code: string;
  message: string;
}

export interface DemoResponse {
  times_unit: "h";
  times: number[];
  concentration: { unit: "mg/L"; p05: number[]; p50: number[]; p95: number[] };
  band_precision: number;
  probability_in_window: string;
  probability_in_window_value: number;
  probability_ci: [number, number];
  window_definition: string;
  grade: string;
  grade_reasons: GradeReason[];
  samples: number;
  seed: number;
  solver: string;
  worst_numerical_error: number;
  sensitivity: Sensitivity | null;
  sensitivity_note: string | null;
}

export interface Sensitivity {
  metric: string;
  method: string;
  rows_per_matrix: number;
  evaluations: number;
  items: SensitivityItem[];
}

export interface SensitivityItem {
  parameter: string;
  first_order: number;
  first_order_ci: [number, number];
  total: number;
  total_ci: [number, number];
}

export type DemoOutcome =
  | { ok: true; data: DemoResponse }
  | { ok: false; message: string };

/** Never throws: a failed run becomes a message the page shows as it is. */
/** The fields the simple-model screen reads before it draws anything. */
const SIMPLE_SHAPE = {
  times: "number[]",
  times_unit: "string",
  "concentration.p50": "number[]",
  grade: "string",
  grade_reasons: "array",
  samples: "number",
} as const;

export async function runDemo(
  req: DemoRequest,
  signal?: AbortSignal,
): Promise<DemoOutcome> {
  let r: Response;
  try {
    r = await fetch("/api/v1/demo/simulate", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(req),
      signal,
    });
  } catch (e) {
    return {
      ok: false,
      message: `Could not reach the demo server (${e instanceof Error ? e.message : String(e)}).`,
    };
  }
  if (r.status === 404) {
    return {
      ok: false,
      message:
        "The demo server is not running. Start it with: uv run vp-api-demo",
    };
  }
  if (!r.ok) {
    return {
      ok: false,
      message: `The server refused the run (HTTP ${r.status}): ${await errorDetail(r)}`,
    };
  }
  const body: unknown = await r.json();
  const bad = firstBadField(body, SIMPLE_SHAPE);
  if (bad !== null)
    return { ok: false, message: wrongShapeMessage(bad, "simulation result") };
  return { ok: true, data: body as DemoResponse };
}

export async function errorDetail(r: Response): Promise<string> {
  try {
    const body = (await r.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) {
      return body.detail
        .map(
          (d: { loc?: unknown[]; msg?: string }) =>
            `${(d.loc ?? []).slice(1).join(".")}: ${d.msg ?? ""}`,
        )
        .join("; ");
    }
    return JSON.stringify(body);
  } catch {
    return r.statusText;
  }
}
