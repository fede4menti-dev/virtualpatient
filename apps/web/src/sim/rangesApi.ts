import type { RangeHint } from "../ui/Field";

/** Wire types for /api/v1/demo/ranges (apps/api/src/vp_api/ranges.py). */

/** On the wire an open end is null, which TypeScript's optional fields are not. */
type WireHint = Omit<RangeHint, "low" | "high" | "qualifier"> & {
  low: number | null;
  high: number | null;
  qualifier: string | null;
};

interface RangesResponse {
  fields: { field: string; ranges: WireHint[] }[];
  note: string;
}

/** A one-sided band keeps its open end open, rather than printing a null as a number. */
function hintOf(w: WireHint): RangeHint {
  return {
    kind: w.kind,
    label: w.label,
    unit: w.unit,
    source: w.source,
    ...(w.low === null ? {} : { low: w.low }),
    ...(w.high === null ? {} : { high: w.high }),
    ...(w.qualifier === null ? {} : { qualifier: w.qualifier }),
  };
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
    for (const f of body.fields) out[f.field] = f.ranges.map(hintOf);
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
    (h) => h.qualifier === wanted || h.qualifier === undefined,
  );
  return matching.length > 0 ? matching : hints;
}
