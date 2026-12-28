import { abortedByCaller, serverMessage } from "./demoApi";
import { firstBadField, wrongShapeMessage } from "./shape";
import type { Outcome } from "./clinicianApi";

/** Wire types for /api/v1/demo/hla (apps/api/src/vp_api/hla_api.py). */

export type HlaResult = "positive" | "negative" | "not_tested";

export interface HlaResponse {
  drug: string;
  status: "rule_applied" | "genotype_needed" | "pending_source";
  genotype_row: string | null;
  /** Alleles the row treats as negative that the patient was not tested for (F-104). */
  assumed_negative?: string[];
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
  abortedByCaller(e)
    ? "The run was stopped before the server answered."
    : "The demo server could not be reached. Check that it is running, then try again.";
const OLD_SERVER =
  "The demo server that is running has no HLA check. Stop it (Ctrl+C in its window) and start it again with ./demo.sh";

export interface HlaListing {
  drugs: string[];
  alleles: string[];
  /** Which alleles each drug's own guideline table reads (F-103). */
  alleles_by_drug?: Record<string, string[]>;
}

export async function listHla(): Promise<Outcome<HlaListing>> {
  let r: Response;
  try {
    r = await fetch("/api/v1/demo/hla/drugs");
  } catch (e) {
    return { ok: false, message: UNREACHABLE(e) };
  }
  if (r.status === 404) return { ok: false, message: OLD_SERVER };
  if (!r.ok) return { ok: false, message: await serverMessage(r) };
  // A body that is not the JSON it claims to be is an answer with a message, not a thrown
  // promise the caller never hears about (F-109).
  try {
    return { ok: true, data: (await r.json()) as HlaListing };
  } catch (e) {
    return {
      ok: false,
      message:
        "The server sent a reply this page could not read. Try again, or restart the demo server.",
    };
  }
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
  let body: unknown;
  try {
    body = await r.json();
  } catch (e) {
    return {
      ok: false,
      message:
        "The server sent a reply this page could not read. Try again, or restart the demo server.",
    };
  }
  const bad = firstBadField(body, HLA_SHAPE);
  if (bad !== null)
    return { ok: false, message: wrongShapeMessage(bad, "HLA answer") };
  return { ok: true, data: body as HlaResponse };
}
