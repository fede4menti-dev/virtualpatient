import { errorDetail } from "./demoApi";

/** Wire types for /api/v1/demo/ingest (apps/api/src/vp_api/ingest_api.py). */

export interface ImportRequest {
  filename: string;
  kind: "fhir" | "csv";
  content: string;
  reference_date: string;
  stale_after_days: number;
}

export interface Issue {
  code: string;
  severity: "info" | "warning" | "blocking";
  message: string;
}

export interface Candidate {
  id: string;
  name: string;
  critical: boolean;
  value: string;
  unit: string | null;
  observed_on: string | null;
  locator: string;
  excerpt: string;
  extraction: string;
  confidence: number;
  code: string | null;
  issues: Issue[];
}

export interface ImportResponse {
  document: string;
  candidates: Candidate[];
  conflicts: { name: string; candidate_ids: string[]; message: string }[];
  unread: string[];
}

export interface DecisionIn {
  candidate_id: string;
  action: "accept" | "edit" | "reject";
  value?: string;
  unit?: string;
  reason?: string;
}

export interface ReviewedPatient {
  sex: "female" | "male" | null;
  birth_date: string | null;
  age_years: number | null;
  creatinine_umol_l: number | null;
  weight_kg: number | null;
  height_cm: number | null;
  allergies: string[];
  medications: string[];
  conditions: string[];
  missing: string[];
  log: { candidate_id: string; field: string; action: string; before: string; after: string | null; reason: string }[];
  audit_note: string;
}

type Outcome<T> = { ok: true; data: T } | { ok: false; message: string };

async function post<T>(path: string, body: unknown): Promise<Outcome<T>> {
  try {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) return { ok: false, message: `HTTP ${r.status}: ${await errorDetail(r)}` };
    return { ok: true, data: (await r.json()) as T };
  } catch (e) {
    return { ok: false, message: `Could not reach the demo server (${e instanceof Error ? e.message : String(e)}).` };
  }
}

export const importDocument = (req: ImportRequest) => post<ImportResponse>("/api/v1/demo/ingest/import", req);
export const buildPatient = (req: ImportRequest, decisions: DecisionIn[]) =>
  post<ReviewedPatient>("/api/v1/demo/ingest/build", { ...req, decisions });
