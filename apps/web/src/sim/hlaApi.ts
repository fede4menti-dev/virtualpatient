import { serverMessage } from "./demoApi";
import { firstBadField, wrongShapeMessage } from "./shape";
import type { Outcome } from "./clinicianApi";

/** Wire types for /api/v1/demo/hla (apps/api/src/vp_api/hla_api.py). */

export type HlaResult = "positive" | "negative" | "not_tested";

export interface HlaResponse {
  drug: string;
  status: "rule_applied" | "genotype_needed" | "pending_source";
  genotype_row: string | null;
  implication: string | null;
  recommendations: { text: string; classification: string }[];
  reactions: string[];
  hypersensitivity_type: string;
  notes: string[];
  source: string;
  source_locator: string;
  grade: string;
  grade_note: string;
}

const UNREACHABLE = (e: unknown) =>
  `Could not reach the demo server (${e instanceof Error ? e.message : String(e)}).`;
const OLD_SERVER =
  "The demo server that is running has no HLA check. Stop it (Ctrl+C in its window) and start it again with ./demo.sh";

export async function listHla(): Promise<
  Outcome<{ drugs: string[]; alleles: string[] }>
> {
  let r: Response;
  try {
    r = await fetch("/api/v1/demo/hla/drugs");
  } catch (e) {
    return { ok: false, message: UNREACHABLE(e) };
  }
  if (r.status === 404) return { ok: false, message: OLD_SERVER };
  if (!r.ok) return { ok: false, message: await serverMessage(r) };
  return {
    ok: true,
    data: (await r.json()) as { drugs: string[]; alleles: string[] },
  };
}

/** The fields the HLA check reads before it draws anything. */
const HLA_SHAPE = {
  drug: "string",
  status: "string",
  recommendations: "array",
  reactions: "string[]",
  notes: "string[]",
  grade: "string",
} as const;

export async function assessHla(
  drug: string,
  genotypes: Record<string, HlaResult>,
): Promise<Outcome<HlaResponse>> {
  let r: Response;
  try {
    r = await fetch("/api/v1/demo/hla/assess", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ drug, genotypes }),
    });
  } catch (e) {
    return { ok: false, message: UNREACHABLE(e) };
  }
  if (r.status === 404) return { ok: false, message: OLD_SERVER };
  if (!r.ok) return { ok: false, message: await serverMessage(r) };
  const body: unknown = await r.json();
  const bad = firstBadField(body, HLA_SHAPE);
  if (bad !== null)
    return { ok: false, message: wrongShapeMessage(bad, "HLA answer") };
  return { ok: true, data: body as HlaResponse };
}
