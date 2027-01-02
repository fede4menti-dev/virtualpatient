import { useEffect, useId, useState, type ReactNode } from "react";

import { useRegisterIssue } from "./fieldIssues";

import { formatExact, formatNumber, formatUnit } from "./format";

/**
 * One labelled number input with the ranges that make its value readable.
 *
 * Testing found that no field anywhere in the app said what a plausible value was, that a
 * value past the model's limits was only caught after a twenty-second round trip, and that
 * a stray mouse wheel over a focused field silently changed a dose. All three are fixed
 * here, once, for every screen.
 *
 * The three kinds of range are different things and are never merged:
 *
 * * **reference**: what a laboratory calls usual in a healthy adult. A patient outside it is
 *   ordinary clinical reality, so it is shown for orientation and never blocks anything.
 * * **validity**: the range of patients the model behind this screen was built from. Outside
 *   it the model is extrapolating, so the field says so and the server refuses the run.
 * * **plausible**: the physically possible range. Outside it the value is a typing mistake,
 *   so the field says so before anything is sent.
 *
 * Every range carries where it came from. A range with no source does not go on screen.
 */

export type RangeKind = "reference" | "validity" | "plausible" | "licensed";

export interface RangeHint {
  kind: RangeKind;
  /** What this range is, in the clinician's words, e.g. "Usual adult range". */
  label: string;
  low?: number;
  high?: number;
  unit: string;
  /** Where the range comes from. Required: an unsourced range must not be shown. */
  source: string;
  /** Qualifier shown with the range, e.g. "women" or "enzymatic assay". */
  qualifier?: string;
  /**
   * The low bound is a value the box will NOT take: print "more than 0", not "0".
   *
   * Set by the field itself, never served. Eight boxes declare `positive`, which refuses 0
   * with "must be more than 0", and printed a served band reading "Accepted here: 0 to 130
   * years" right underneath it: the box contradicted itself, and a reader following the
   * printed range was refused (docs/FAULT_LIST.md F-244).
   */
  exclusiveLow?: boolean;
}

const WORDING: Record<RangeKind, string> = {
  reference:
    "outside the usual range for a healthy adult, which is common and does not stop a run",
  validity: "outside the range of patients this model was built from",
  plausible:
    "outside what is physically possible, so it looks like a typing mistake",
  licensed: "outside the licensed dose in the product information",
};

export function rangeText(hint: RangeHint): string {
  const unit = formatUnit(hint.unit);
  // A band's bounds are stated, not measured: printed as stated, never rounded.
  const low = hint.low === undefined ? null : formatExact(hint.low);
  const high = hint.high === undefined ? null : formatExact(hint.high);
  const from = hint.exclusiveLow === true ? `more than ${low}` : low;
  const span =
    low !== null && high !== null
      ? `${from} to ${high}${unit ? ` ${unit}` : ""}`
      : low !== null
        ? `${from}${unit ? ` ${unit}` : ""} or more`
        : high !== null
          ? `up to ${high}${unit ? ` ${unit}` : ""}`
          : "not stated";
  return hint.qualifier ? `${span} (${hint.qualifier})` : span;
}

/** The limits the app accepts in this box, when a range says so. */
export function acceptedBounds(hints: readonly RangeHint[]): {
  min?: number;
  max?: number;
} {
  // The narrowest of them, not the first. rangeProblem refuses a value that fails ANY
  // plausible band, so taking hints.find() gave the browser the first band's bounds while the
  // app enforced all of them: with two bands the box would accept a value the screen then
  // refused, or refuse one nothing objected to (docs/FAULT_LIST.md F-237).
  const limits = hints.filter((h) => h.kind === "plausible");
  if (limits.length === 0) return {};
  const lows = limits.map((h) => h.low).filter((x) => x !== undefined);
  const highs = limits.map((h) => h.high).filter((x) => x !== undefined);
  return {
    min: lows.length ? Math.max(...lows) : undefined,
    max: highs.length ? Math.min(...highs) : undefined,
  };
}

/** Whether ``value`` sits inside ``hint``. An empty or unreadable value is not judged. */
export function withinRange(value: string, hint: RangeHint): boolean | null {
  if (value.trim() === "") return null;
  const x = Number(value);
  if (!Number.isFinite(x)) return null;
  if (hint.low !== undefined && x < hint.low) return false;
  if (hint.high !== undefined && x > hint.high) return false;
  return true;
}

/** The worst problem with ``value``, or null when every range it is judged against is met. */
export function rangeProblem(
  value: string,
  hints: readonly RangeHint[],
): RangeHint | null {
  const order: RangeKind[] = ["plausible", "validity", "licensed", "reference"];
  for (const kind of order) {
    const hit = hints.find(
      (h) => h.kind === kind && withinRange(value, h) === false,
    );
    if (hit) return hit;
  }
  return null;
}

/** The ranges under a box: each one's label, its span and where it comes from. */
export function RangeHints({
  hints,
  id,
}: {
  hints: readonly RangeHint[];
  id?: string;
}) {
  return (
    <ul className="vp-field-hints" id={id}>
      {hints.map((h, i) => (
        <li
          key={`${i}-${h.kind}-${h.label}-${h.qualifier ?? ""}`}
          data-kind={h.kind}
        >
          <span className="vp-field-hint-label">{h.label}:</span> {rangeText(h)}{" "}
          <span className="vp-field-source">{h.source}</span>
        </li>
      ))}
    </ul>
  );
}

export interface NumProps {
  label: string;
  /** Unit shown beside the label and used for the ranges, e.g. "umol/L". */
  unit?: string;
  value: string;
  /** Kept in the shape the screens already use, so a plain input can be swapped in. */
  onChange: (e: { target: { value: string } }) => void;
  hints?: readonly RangeHint[];
  /** A sentence under the label saying what the field is for. */
  help?: ReactNode;
  required?: boolean;
  step?: string;
  /** Whole numbers only (a count of doses, not a measurement). */
  integer?: boolean;
  /** Smallest value the field accepts. Defaults to 0: no measurement here is negative. */
  min?: string;
  /** Largest value the field accepts, where a range does not already say. */
  max?: string;
  name?: string;
  disabled?: boolean;
  /** An error from elsewhere (the server, or a rule across two fields). */
  error?: string | null;
  /**
   * This is a measurement, so zero and below are not usable.
   *
   * Without it a typed 0 or -5 was dropped from the request and the screen then said the
   * field was "not entered" while the number sat in the box (docs/FAULT_LIST.md F-115).
   */
  positive?: boolean;
}

/**
 * The one number input in the app.
 *
 * Before this there were three copies, none of which stopped a mouse wheel from changing a
 * focused dose, said what a plausible value was, or refused a fraction where only whole
 * doses make sense.
 */
export function Num({
  label,
  unit,
  value,
  onChange,
  hints: rawHints = [],
  help,
  required = true,
  step,
  integer = false,
  min = "0",
  max,
  name,
  disabled,
  error,
  positive = false,
}: NumProps) {
  const id = useId();
  // A comma typed into a number box is dropped by the browser without a word, so "2,5"
  // becomes 25: a ten-fold dose, which the browser then reports as perfectly valid (F-203).
  // Most of the world writes a decimal comma, so this reads it as a decimal point instead.
  //
  // It has to be done in two steps. A number input cannot hold "2." at all (setting it
  // empties the box), so the comma cannot simply be turned into a point as it is typed.
  // Instead the comma is caught before the browser sees it, what was in the box is kept,
  // and when the next digits arrive they become the fraction: "2" then "," then "5" is
  // read as 2.5, and ",5" with an empty box as 0.5. The box says a comma was read that
  // way, so nothing changes quietly.
  //
  // `selectionStart` is null on a number input, so this assumes the caret is at the end,
  // which is where typing leaves it. If someone had clicked into the middle, the number on
  // screen is visibly odd and the note says why, rather than being wrong and silent.
  const [awaitingFraction, setAwaitingFraction] = useState<string | null>(null);
  const [readComma, setReadComma] = useState(false);
  // A comma waiting for its fraction is only ever about the value it was typed into. If the
  // box changes by any other route (cleared, filled from an import, a new patient loaded),
  // the wait is over, so the next digit typed is a digit and not a fraction.
  useEffect(() => {
    if (awaitingFraction !== null && value !== awaitingFraction)
      setAwaitingFraction(null);
  }, [value, awaitingFraction]);
  // A box that refuses 0 must not print a band that offers it. The server states magnitude,
  // not this box's own rule, so the marking is done here (docs/FAULT_LIST.md F-244).
  const hints = positive
    ? rawHints.map((h) =>
        h.kind === "plausible" && h.low === 0
          ? { ...h, exclusiveLow: true }
          : h,
      )
    : rawHints;
  const hintId = `${id}-hint`;
  const helpId = `${id}-help`;
  const problem = rangeProblem(value, hints);
  const n = Number(value);
  const nonInteger =
    integer &&
    value.trim() !== "" &&
    Number.isFinite(n) &&
    !Number.isInteger(n);
  const overMax =
    max !== undefined &&
    value.trim() !== "" &&
    Number.isFinite(n) &&
    n > Number(max);
  const typed = value.trim() !== "";
  // A box with something in it is never reported as empty. Either the value is usable or the
  // field says why it is not (F-115).
  const notANumber = typed && !Number.isFinite(n);
  const underMin =
    typed && Number.isFinite(n) && (positive ? n <= 0 : n < Number(min));
  const message =
    error ??
    (notANumber
      ? `${label} must be a number. "${value.trim()}" cannot be read as one.`
      : underMin
        ? positive
          ? `${label} must be more than 0. A measurement of 0 or less cannot be used.`
          : `${label} cannot be less than ${formatNumber(Number(min))}.`
        : nonInteger
          ? `${label} is a count of doses, so it must be a whole number.`
          : overMax
            ? `${label} cannot be more than ${formatNumber(Number(max))} here.`
            : problem
              ? `${formatExact(n)}${unit ? ` ${formatUnit(unit)}` : ""} is ${WORDING[problem.kind]} (${rangeText(problem)}).`
              : null);
  const blocking =
    Boolean(error) ||
    notANumber ||
    underMin ||
    nonInteger ||
    overMax ||
    problem?.kind === "plausible" ||
    problem?.kind === "validity";
  // The surrounding form hears about a refused box, so its button can name it (F-191).
  const register = useRegisterIssue();
  useEffect(() => {
    register(id, blocking ? label : null);
    return () => register(id, null);
  }, [register, id, label, blocking]);
  const accepted = acceptedBounds(hints);
  const described = [hints.length ? hintId : null, help ? helpId : null]
    .filter(Boolean)
    .join(" ");
  return (
    <div className="vp-field">
      <label htmlFor={id} className="vp-field-label">
        {label}
        {unit ? (
          <span className="text-ink-2"> ({formatUnit(unit)})</span>
        ) : null}
      </label>
      {help ? (
        <p className="vp-field-help" id={helpId}>
          {help}
        </p>
      ) : null}
      <input
        id={id}
        name={name}
        type="number"
        inputMode="decimal"
        step={step ?? (integer ? "1" : "any")}
        // The browser's own check is the backstop: a value past what the app accepts cannot
        // be submitted at all, not merely flagged.
        min={accepted.min !== undefined ? String(accepted.min) : min}
        max={accepted.max !== undefined ? String(accepted.max) : max}
        required={required}
        disabled={disabled}
        value={value}
        aria-describedby={described || undefined}
        aria-invalid={blocking ? true : undefined}
        onChange={(e) => {
          const raw = e.target.value;
          if (
            awaitingFraction !== null &&
            raw.startsWith(awaitingFraction) &&
            raw.length > awaitingFraction.length
          ) {
            const fraction = raw.slice(awaitingFraction.length);
            setAwaitingFraction(null);
            onChange({
              target: { value: `${awaitingFraction || "0"}.${fraction}` },
            });
            return;
          }
          setAwaitingFraction(null);
          // The note belongs to the number it describes, so it stays while that number is
          // still being edited and goes once there is no decimal point left to explain.
          if (!raw.includes(".")) setReadComma(false);
          onChange(e);
        }}
        onBlur={() => setAwaitingFraction(null)}
        onBeforeInput={(e) => {
          const typedChar = (e as unknown as { data: string | null }).data;
          if (typedChar !== "," && typedChar !== "\u066B") return;
          // The browser would drop it. Keep it instead, as a decimal point to come.
          e.preventDefault();
          if (value.includes(".")) return;
          setAwaitingFraction(value);
          setReadComma(true);
        }}
        // A mouse wheel over a focused number input changes it in every browser. A dose must
        // never change because someone scrolled the page.
        onWheel={(e) => e.currentTarget.blur()}
        className="vp-input w-full"
      />
      {hints.length > 0 && <RangeHints hints={hints} id={hintId} />}
      {readComma && !message ? (
        <p className="vp-field-message" data-testid="field-comma">
          A comma was read as a decimal point. Check the number before you run.
        </p>
      ) : null}
      {message ? (
        <p
          className={`vp-field-message ${blocking ? "vp-field-message-blocking" : ""}`}
          role={blocking ? "alert" : undefined}
          data-testid="field-message"
        >
          {message}
        </p>
      ) : null}
    </div>
  );
}
