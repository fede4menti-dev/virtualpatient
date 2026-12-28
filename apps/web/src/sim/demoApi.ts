/** Wire types for POST /api/v1/demo/simulate (apps/api/src/vp_api/demo.py). */

import { noteApiTrouble } from "./health";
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
    noteApiTrouble();
    return {
      ok: false,
      message: `Could not reach the demo server (${e instanceof Error ? e.message : String(e)}).`,
    };
  }
  if (r.status >= 500) noteApiTrouble();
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
      message: `The server refused the run: ${await serverMessage(r)}`,
    };
  }
  // A body that is not the JSON it claims to be is a failed run with a message, not a thrown
  // promise the caller never hears about (F-109).
  let body: unknown;
  try {
    body = await r.json();
  } catch (e) {
    return {
      ok: false,
      message: `The server's answer could not be read (${e instanceof Error ? e.message : String(e)}).`,
    };
  }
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

/**
 * What the reader is told when the server refuses. No status code and no wire field path:
 * those named nothing a clinician could act on (docs/FAULT_LIST.md F-071). The server's own
 * sentence is used when it sends one; otherwise the class of failure is said in words.
 */
export async function serverMessage(r: Response): Promise<string> {
  const said = (await errorDetail(r)).trim();
  const usable = said !== "" && said !== r.statusText && !/^\{/.test(said);
  if (usable) return said;
  if (r.status === 404)
    return "This part of the app is not available on this server.";
  if (r.status === 413) return "That file is too large for this screen.";
  if (r.status === 401 || r.status === 403)
    return "You are not signed in for this, so nothing was read or written.";
  if (r.status >= 500)
    return "The server could not finish that. Nothing was saved. Try again in a moment.";
  return "The server would not accept that. Nothing was sent anywhere.";
}
