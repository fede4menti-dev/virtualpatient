/** Wire types for /api/v1/demo/published-pd (apps/api/src/vp_api/published_pd.py).
 *
 * The effect screen next door runs on numbers the reader types in. This one runs on a
 * published model, so the request carries a patient rather than a parameter set, and the
 * answer carries the table every number is printed in.
 */

import {
  abortedByCaller,
  serverMessage,
  type GradeReason,
  type Quantity,
} from "./demoApi";
import { firstBadField, wrongShapeMessage } from "./shape";
import type { Band } from "./pdApi";

export interface PublishedPdRequest {
  model_id: string;
  route: string;
  dose: Quantity;
  interval: Quantity;
  number_of_doses: number;
  horizon: Quantity;
  age: Quantity;
  weight?: Quantity;
  samples: number;
  seed: number;
}

/** One number the model is built from, with where it is printed. */
export interface Parameter {
  key: string;
  value: number;
  unit: string;
  source: string;
  source_locator: string;
  note: string | null;
  verified: boolean;
}

export interface CatalogueEntry {
  model_id: string;
  name: string;
  /** The paper every number comes from, as the server words it. */
  source: string;
  response_label: string;
  response_unit: string;
  routes: string[];
  blocked_routes: Record<string, string>;
  dose_unit: string;
  population_note: string;
  model_note: string;
}

export interface Catalogue {
  models: CatalogueEntry[];
  blocked: { drug: string; why: string }[];
}

export interface PublishedPdResponse {
  model_id: string;
  name: string;
  times_unit: "h";
  times: number[];
  concentration: Band;
  response: { unit: string; p05: number[]; p50: number[]; p95: number[] };
  response_label: string;
  explanation: string;
  population_note: string;
  model_note: string;
  spread_note: string;
  parameters: Parameter[];
  grade: string;
  grade_reasons: GradeReason[];
  assumptions: string[];
  samples: number;
  seed: number;
  solver: string;
  disclaimer: string;
}

export type PublishedPdOutcome =
  | { ok: true; data: PublishedPdResponse }
  | { ok: false; message: string };

const OLDER_SERVER =
  "The demo server that is running is an older version without the published effect models. Stop it (Ctrl+C in its window) and start it again with ./demo.sh";
const NO_SERVER = "The demo server is not running. Start it with ./demo.sh";

const SHAPE = {
  times: "number[]",
  "response.p50": "number[]",
  "concentration.p50": "number[]",
  explanation: "string",
  grade: "string",
} as const;

async function reachable(): Promise<boolean> {
  return fetch("/health").then(
    (h) => h.ok,
    () => false,
  );
}

/** The models this server ships, and the drugs it does not, each with its reason. */
export async function loadPublishedPdCatalogue(
  signal?: AbortSignal,
): Promise<{ ok: true; data: Catalogue } | { ok: false; message: string }> {
  let r: Response;
  try {
    r = await fetch("/api/v1/demo/published-pd/models", { signal });
  } catch (e) {
    return {
      ok: false,
      message: abortedByCaller(e)
        ? "The list was not loaded."
        : "The demo server could not be reached. Check that it is running, then try again.",
    };
  }
  if (r.status === 404)
    return {
      ok: false,
      message: (await reachable()) ? OLDER_SERVER : NO_SERVER,
    };
  if (!r.ok)
    return {
      ok: false,
      message: `The server refused the list: ${await serverMessage(r)}`,
    };
  const body: unknown = await r.json();
  const bad = firstBadField(body, { models: "array" } as const);
  if (bad !== null)
    return { ok: false, message: wrongShapeMessage(bad, "list of models") };
  return { ok: true, data: body as Catalogue };
}

/** Never throws: a failed run becomes a message the page shows as it is. */
export async function runPublishedPd(
  req: PublishedPdRequest,
  signal?: AbortSignal,
): Promise<PublishedPdOutcome> {
  let r: Response;
  try {
    r = await fetch("/api/v1/demo/published-pd", {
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
      message: (await reachable()) ? OLDER_SERVER : NO_SERVER,
    };
  if (!r.ok)
    return {
      ok: false,
      message: `The server refused the run: ${await serverMessage(r)}`,
    };
  const body: unknown = await r.json();
  const bad = firstBadField(body, SHAPE);
  if (bad !== null)
    return { ok: false, message: wrongShapeMessage(bad, "result") };
  return { ok: true, data: body as PublishedPdResponse };
}
