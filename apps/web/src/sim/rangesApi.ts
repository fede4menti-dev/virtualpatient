import type { RangeHint } from "../ui/Field";

/** Wire types for /api/v1/demo/ranges (apps/api/src/vp_api/ranges.py). */

interface RangesResponse {
  fields: { field: string; ranges: RangeHint[] }[];
  note: string;
}

export type RangeMap = Readonly<Record<string, readonly RangeHint[]>>;

/**
 * The ranges the screens show beside their inputs, by field name.
 *
 * A screen that cannot reach the server shows no ranges and says nothing about it: a missing
 * range is a missing nicety, not a missing safeguard, and a false one would be worse than none.
 */
export async function loadRanges(): Promise<RangeMap> {
  try {
    const r = await fetch("/api/v1/demo/ranges");
    if (!r.ok) return {};
    const body = (await r.json()) as RangesResponse;
    const out: Record<string, readonly RangeHint[]> = {};
    for (const f of body.fields) out[f.field] = f.ranges;
    return out;
  } catch {
    return {};
  }
}

/**
 * Only the ranges that apply to this patient, e.g. the woman's creatinine range for a woman.
 *
 * With no sex chosen yet, both are shown rather than one picked for the reader.
 */
export function forSex(
  hints: readonly RangeHint[] | undefined,
  sex: "female" | "male" | null,
): readonly RangeHint[] {
  if (!hints) return [];
  if (sex === null) return hints;
  const wanted = sex === "female" ? "women" : "men";
  const matching = hints.filter(
    (h) => h.qualifier === wanted || h.qualifier === null,
  );
  return matching.length > 0 ? matching : hints;
}
