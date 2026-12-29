/** Wire types for /api/v1/demo/poppk (apps/api/src/vp_api/poppk.py). */

import {
  abortedByCaller,
  serverMessage,
  type GradeReason,
  type Quantity,
} from "./demoApi";
import { firstBadField, wrongShapeMessage } from "./shape";

export interface PopPkRequest {
  drug_id: string;
  sex: "female" | "male";
  age: Quantity;
  weight: Quantity;
  creatinine: Quantity;
  /** Asked, never assumed: the model multiplies clearance by a published factor for it. */
  mannitol_co_administered?: boolean;
  dose: Quantity;
  number_of_doses: number;
  /** Time between doses. Left out for a single dose, where it means nothing. */
  interval?: Quantity;
  infusion_duration: Quantity;
  samples: number;
  seed: number;
}

export interface SourcedValue {
  key: string;
  value: number;
  unit: string;
  source: string;
  source_locator: string;
  note: string | null;
  verified: boolean;
}

export interface CovariateRange {
  covariate: string;
  label: string;
  unit: string;
  low: number;
  high: number;
  source: string;
  source_locator: string;
}

export interface PopPkDrug {
  drug_id: string;
  name: string;
  routes: string[];
  blocked_routes: Record<string, string>;
  population_note: string;
  model_note: string;
  needs_mannitol_answer: boolean;
  covariate_ranges: CovariateRange[];
}

export interface PopPkCatalogue {
  drugs: PopPkDrug[];
  not_shipped: Record<string, string>;
}

export interface PopPkMetric {
  metric_id: string;
  label: string;
  unit: string;
  p05: number;
  p50: number;
  p95: number;
  explanation: string;
}

export interface PopPkTarget {
  target_id: string;
  label: string;
  metric: string;
  unit: string;
  low: number | null;
  high: number | null;
  population: string;
  inside_probability: number | null;
  inside_probability_low: number | null;
  inside_probability_high: number | null;
}

export interface PopPkDerivation {
  quantity_name: string;
  value: number;
  unit: string;
  equation_id: string;
  formula: string;
  citation: string;
  records: SourcedValue[];
  note: string;
}

export interface PopPkResponse {
  drug_id: string;
  drug_name: string;
  model_note: string;
  population_note: string;
  sources: string[];
  derived: PopPkDerivation[];
  parameters: PopPkMetric[];
  metrics: PopPkMetric[];
  targets: PopPkTarget[];
  times_h: number[];
  band: { unit: "mg/L"; p05: number[]; p50: number[]; p95: number[] };
  samples: number;
  seed: number;
  grade: string;
  grade_reasons: GradeReason[];
  domain_status: string;
  domain_reasons: string[];
  values: SourcedValue[];
  assumptions: string[];
  disclaimer: string;
}

export type PopPkOutcome =
  | { ok: true; data: PopPkResponse }
  | { ok: false; message: string };

const OLDER_SERVER =
  "The demo server that is running is an older version without the published drug models. Stop it (Ctrl+C in its window) and start it again with ./demo.sh";
const NO_SERVER = "The demo server is not running. Start it with ./demo.sh";

async function notFound(): Promise<string> {
  const serverUp = await fetch("/health").then(
    (h) => h.ok,
    () => false,
  );
  return serverUp ? OLDER_SERVER : NO_SERVER;
}

const RUN_SHAPE = {
  times_h: "number[]",
  "band.p50": "number[]",
  metrics: "array",
  parameters: "array",
  grade: "string",
} as const;

/** Which published models this server has, and which drug families it does not. */
export async function popPkDrugs(
  signal?: AbortSignal,
): Promise<
  { ok: true; data: PopPkCatalogue } | { ok: false; message: string }
> {
  let r: Response;
  try {
    r = await fetch("/api/v1/demo/poppk/drugs", { signal });
  } catch (e) {
    return {
      ok: false,
      message: abortedByCaller(e)
        ? "The list was not loaded: the request was stopped."
        : "The demo server could not be reached. Check that it is running, then try again.",
    };
  }
  if (r.status === 404) return { ok: false, message: await notFound() };
  if (!r.ok)
    return {
      ok: false,
      message: `The list of models could not be loaded: ${await serverMessage(r)}`,
    };
  const body: unknown = await r.json();
  const bad = firstBadField(body, { drugs: "array" } as const);
  if (bad !== null)
    return { ok: false, message: wrongShapeMessage(bad, "list of models") };
  return { ok: true, data: body as PopPkCatalogue };
}

/** Never throws: a failed run becomes a message the page shows as it is. */
export async function runPopPk(
  req: PopPkRequest,
  signal?: AbortSignal,
): Promise<PopPkOutcome> {
  let r: Response;
  try {
    r = await fetch("/api/v1/demo/poppk", {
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
  if (r.status === 404) return { ok: false, message: await notFound() };
  if (!r.ok)
    return {
      ok: false,
      message: `The server refused the run: ${await serverMessage(r)}`,
    };
  const body: unknown = await r.json();
  const bad = firstBadField(body, RUN_SHAPE);
  if (bad !== null)
    return { ok: false, message: wrongShapeMessage(bad, "result") };
  return { ok: true, data: body as PopPkResponse };
}
