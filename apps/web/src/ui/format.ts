/**
 * The one formatter for every number, unit and drug name on screen and in reports (UI brief §6.3,
 * ISMP list of error-prone abbreviations, symbols and dose designations).
 *
 * - Leading zero always (0.5, never .5); no trailing zero (5, never 5.0).
 * - Thousands separators (10,000).
 * - A space between number and unit (5 mg), except a percent sign (5%).
 * - "mcg", never "µg"/"ug"; "units", never "U" or "IU".
 * - Weight-based doses show both forms: "5 mg/kg → 340 mg".
 * - Tall Man lettering for look-alike drug names.
 *
 * Significant figures: 3 by default, the precision the engine's summaries carry.
 */

const LOCALE = "en-GB";
export const DEFAULT_SIG = 3;
/** Below this magnitude a plain decimal gets too long to read; use powers of ten. */
const SMALL = 1e-4;

const SUPERSCRIPT: Record<string, string> = {
  "-": "⁻",
  "0": "⁰",
  "1": "¹",
  "2": "²",
  "3": "³",
  "4": "⁴",
  "5": "⁵",
  "6": "⁶",
  "7": "⁷",
  "8": "⁸",
  "9": "⁹",
};

/** A number rounded to ``sig`` significant figures, ISMP style. Not-a-number reads "not available". */
export function formatNumber(value: number, sig: number = DEFAULT_SIG): string {
  if (!Number.isFinite(value)) return "not available";
  if (value === 0) return "0";
  const abs = Math.abs(value);
  if (abs < SMALL) {
    const [mantissa, exp] = value.toExponential(sig - 1).split("e");
    const m = formatNumber(Number(mantissa), sig);
    const e = String(Number(exp)).replace(/./g, (c) => SUPERSCRIPT[c] ?? c);
    return `${m} × 10${e}`;
  }
  return new Intl.NumberFormat(LOCALE, {
    maximumSignificantDigits: sig,
  }).format(value);
}

/**
 * A stated number, printed as stated: separators and a leading zero, but no rounding.
 *
 * A published band's bound is not a measurement to round. Three significant figures turned the
 * WHO normal range's upper bound of 24.99 into 25, which is the first value of the next class
 * (docs/FAULT_LIST.md F-093). Use this for a value a source states, formatNumber for one the
 * engine works out.
 */
export function formatExact(value: number): string {
  if (!Number.isFinite(value)) return "not available";
  return new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 20 }).format(
    value,
  );
}

/** Whole numbers with separators, no rounding to significant figures (counts, IDs, runs). */
export function formatCount(value: number): string {
  return new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 }).format(
    value,
  );
}

const SUPERSCRIPT_DIGITS =
  "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079";

/** "12" to "¹²", and "-1" to "⁻¹", for any power pint writes with "**". */
function superscript(digits: string): string {
  return [...digits]
    .map((d) => (d === "-" ? "\u207b" : (SUPERSCRIPT_DIGITS[Number(d)] ?? d)))
    .join("");
}

const UNIT_WORDS: [RegExp, string | ((m: string, d: string) => string)][] = [
  // mcg, never µg / μg / ug (ISMP).
  [/(^|[^a-zA-Z])(?:µ|μ|u)g(?![a-zA-Z])/g, "$1mcg"],
  // units, never U or IU.
  [/(^|[^a-zA-Z])I?U(?![a-zA-Z])/g, "$1units"],
  // micromol: the wire's ASCII "umol" becomes µmol (not on the ISMP list; the UK unit for creatinine).
  [/(^|[^a-zA-Z])umol(?![a-zA-Z])/g, "$1µmol"],
  // Powers first: pint writes a square metre as "m**2", and the multiplication rule below
  // would otherwise leave "m··2" (F-093). Every power, not just 2 and 3: the Mosteller
  // divisor is in m**4 and came out as "m··4" for two fixes running (F-051, F-092, F-229).
  [/\*\*(-?\d+)/g, (_m: string, digits: string) => superscript(digits)],
  [/\*/g, "·"],
  // Powers as superscripts, and a space between a body-surface number and its unit: 1.73 m².
  [/\^2/g, "²"],
  [/\^3/g, "³"],
  [/(\d)(m[²³])/g, "$1 $2"],
  // pint's short form for a year is "yr"; a clinician reads "years". The unit only ever
  // follows a number here, so the plural is right.
  [/(^|[^a-zA-Z])yr(?![a-zA-Z])/g, "$1years"],
  [/^percent$/, "%"],
  [/^1\/h$/, "/h"],
];

/** Display form of a unit string from the API (which uses plain ASCII). */
export function formatUnit(unit: string): string {
  let u = unit.trim();
  for (const [re, to] of UNIT_WORDS) {
    u = typeof to === "string" ? u.replace(re, to) : u.replace(re, to);
  }
  return u;
}

/**
 * The app's spelling of any unit inside a sentence the server wrote.
 *
 * A conflict message read "72 umol/L and 80 umol/L" beside a form labelled "µmol/L" for the
 * same quantity (docs/FAULT_LIST.md F-156). Only whole unit tokens are rewritten, so the
 * words around them are left exactly as the server wrote them.
 */
/**
 * The app's sign for "plus or minus", in text that came from a source.
 *
 * Sourced strings keep the paper's own "+/-" in the evidence base, where the record must
 * match what was published; on screen it sat in the same sentence as the app's own "±"
 * (docs/FAULT_LIST.md F-168). Only the sign changes: no number is touched.
 */
export function plusMinusInText(text: string): string {
  return text.replace(/\s*\+\/-\s*/g, " ± ");
}

export function unitsInText(text: string): string {
  return (
    text
      // (^|[^a-zA-Z]) rather than \b: µ is not a word character, so \b never matches before
      // it and an already-Greek "µg/L" slipped through untouched.
      // Micromoles keep the mu: not on the ISMP list, and the UK unit for creatinine.
      .replace(
        /(^|[^a-zA-Z])(?:u|µ|μ)mol\/(L|dL|mL|kg|h)(?![a-zA-Z])/g,
        (_m, before: string, per: string) => `${before}µmol/${per}`,
      )
      // Micrograms do NOT. This used to fold "g" into the rule above and write "µg/L" into
      // prose, the exact spelling formatUnit exists to remove and that ISMP forbids, in the
      // same sentence as a box labelled mcg/L (F-229).
      .replace(
        /(^|[^a-zA-Z])(?:u|µ|μ)g\/(L|dL|mL|kg|h)(?![a-zA-Z])/g,
        (_m, before: string, per: string) => `${before}mcg/${per}`,
      )
  );
}

/** "0.5 mg", "10,000 units", "12%". An empty unit gives the number alone. */
export function formatQuantity(
  value: number,
  unit: string,
  sig: number = DEFAULT_SIG,
): string {
  const n = formatNumber(value, sig);
  const u = formatUnit(unit);
  if (!u) return n;
  return u === "%" ? `${n}%` : `${n} ${u}`;
}

/** "4.2 mg/L (3.1 to 5.8)": median with its 5th to 95th percentile. */
export function formatRange(
  median: number,
  low: number,
  high: number,
  unit: string,
  sig: number = DEFAULT_SIG,
): string {
  return `${formatQuantity(median, unit, sig)} (${formatNumber(low, sig)} to ${formatNumber(high, sig)})`;
}

/**
 * "21 to 57.4 mcg/L": a range that carries its unit.
 *
 * A tester read "90% of simulated patients: 21 to 57.4" under a headline in one unit, beside
 * a chart in another, and could not tell which the pair was in. A range without a unit is not
 * a measurement, so there is one way to write one.
 */
export function formatSpan(
  low: number,
  high: number,
  unit: string,
  sig: number = DEFAULT_SIG,
): string {
  const u = formatUnit(unit);
  const text = `${formatNumber(low, sig)} to ${formatNumber(high, sig)}`;
  if (!u) return text;
  return u === "%" ? `${text}%` : `${text} ${u}`;
}

/** "5 mg/kg → 340 mg": a weight-based dose with the dose for this patient. */
export function formatPerWeight(
  dosePerKg: number,
  unitPerKg: string,
  weightKg: number,
): string {
  const base = unitPerKg.replace(/\/kg$/, "");
  return `${formatQuantity(dosePerKg, unitPerKg)} → ${formatQuantity(dosePerKg * weightKg, base)}`;
}

/**
 * ISMP unit words inside a sentence from the server ("Ki 10 µg/L" becomes "Ki 10 mcg/L").
 * Only the mass and units rules: a sentence is not a unit, so the unit-only rules stay out.
 */
export function ismpText(sentence: string): string {
  return sentence
    .replace(/(^|[^a-zA-Z])(?:µ|μ|u)g(?![a-zA-Z])/g, "$1mcg")
    .replace(/(\d\s?)I?U(?![a-zA-Z])/g, "$1units");
}

/** Hours as "45 min", "6 h" or "3 days 4 h", for time axes and schedules. */
export function formatHours(hours: number): string {
  if (!Number.isFinite(hours)) return "not available";
  if (hours > 0 && hours < 1) return `${formatNumber(hours * 60)} min`;
  if (hours < 48) return `${formatNumber(hours)} h`;
  const days = Math.floor(hours / 24);
  const rest = hours - days * 24;
  return rest ? `${days} days ${formatNumber(rest)} h` : `${days} days`;
}

/**
 * Tall Man lettering for look-alike, sound-alike drug names (brief §6.3). Only pairs from a
 * named list belong here. Source: the UI overhaul brief's own example; the full ISMP and FDA
 * lists are to be added from the primary source once its terms of use are checked (W-63).
 */
const TALL_MAN: Record<string, string> = {
  hydroxyzine: "hydrOXYzine",
  hydralazine: "hydrALAZINE",
};

/** The Tall Man form of a drug name, or the name as given. Case-insensitive, whole words. */
export function tallMan(name: string): string {
  return name.replace(/[A-Za-z]+/g, (w) => TALL_MAN[w.toLowerCase()] ?? w);
}

/**
 * The same concentration in the unit the result screens use, for a box that takes mg/L.
 *
 * The expert screens take their targets in mg/L, which is the unit the models they
 * reproduce are published in, while every result in the product is reported in mcg/L. A
 * target typed as 0.05 on one tab was the same number as 50 on another, with nothing on
 * screen saying so (docs/FAULT_LIST.md F-020). Returns null for an empty or unreadable box,
 * which has nothing to say yet.
 */
export function alsoInMicrogramsPerLitre(mgPerL: string): string | null {
  const text = mgPerL.trim();
  if (text === "") return null;
  const n = Number(text);
  if (!Number.isFinite(n)) return null;
  return `${formatQuantity(n, "mg/L")} is ${formatQuantity(n * 1000, "mcg/L")}, the unit every result in this app is reported in.`;
}
