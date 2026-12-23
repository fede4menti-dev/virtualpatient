import { useId, type ReactNode } from "react";

import { formatNumber, formatUnit } from "./format";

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
  const low = hint.low === undefined ? null : formatNumber(hint.low);
  const high = hint.high === undefined ? null : formatNumber(hint.high);
  const span =
    low !== null && high !== null
      ? `${low} to ${high}${unit ? ` ${unit}` : ""}`
      : low !== null
        ? `${low}${unit ? ` ${unit}` : ""} or more`
        : high !== null
          ? `up to ${high}${unit ? ` ${unit}` : ""}`
          : "not stated";
  return hint.qualifier ? `${span} (${hint.qualifier})` : span;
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

export interface NumberFieldProps {
  label: string;
  /** Unit shown beside the label and used for the ranges, e.g. "umol/L". */
  unit?: string;
  value: string;
  onChange: (value: string) => void;
  hints?: readonly RangeHint[];
  /** A sentence under the label saying what the field is for. */
  help?: ReactNode;
  required?: boolean;
  step?: string;
  /** Whole numbers only (a count of doses, not a measurement). */
  integer?: boolean;
  name?: string;
  disabled?: boolean;
  /** An error from elsewhere (the server, or a cross-field rule). */
  error?: string | null;
}

export function NumberField({
  label,
  unit,
  value,
  onChange,
  hints = [],
  help,
  required = true,
  step,
  integer = false,
  name,
  disabled,
  error,
}: NumberFieldProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  const problem = rangeProblem(value, hints);
  const nonInteger =
    integer &&
    value.trim() !== "" &&
    Number.isFinite(Number(value)) &&
    !Number.isInteger(Number(value));
  const message =
    error ??
    (nonInteger
      ? `${label} must be a whole number.`
      : problem
        ? `${formatNumber(Number(value))}${unit ? ` ${formatUnit(unit)}` : ""} is ${WORDING[problem.kind]} (${rangeText(problem)}).`
        : null);
  const blocking =
    Boolean(error) ||
    nonInteger ||
    problem?.kind === "plausible" ||
    problem?.kind === "validity";
  return (
    <div className="vp-field">
      <label htmlFor={id} className="vp-field-label">
        {label}
        {unit ? (
          <span className="text-ink-2"> ({formatUnit(unit)})</span>
        ) : null}
      </label>
      {help ? (
        <p className="vp-field-help" id={`${id}-help`}>
          {help}
        </p>
      ) : null}
      <input
        id={id}
        name={name}
        type="number"
        inputMode="decimal"
        step={step ?? (integer ? "1" : "any")}
        required={required}
        disabled={disabled}
        value={value}
        aria-describedby={[
          hints.length ? hintId : null,
          help ? `${id}-help` : null,
        ]
          .filter(Boolean)
          .join(" ")}
        aria-invalid={blocking ? true : undefined}
        onChange={(e) => onChange(e.target.value)}
        // A mouse wheel over a focused number input changes it in every browser. A dose must
        // never change because someone scrolled the page.
        onWheel={(e) => e.currentTarget.blur()}
        className="vp-input w-full"
      />
      {hints.length > 0 && (
        <ul className="vp-field-hints" id={hintId}>
          {hints.map((h) => (
            <li key={`${h.kind}-${h.label}`} data-kind={h.kind}>
              <span className="vp-field-hint-label">{h.label}:</span>{" "}
              {rangeText(h)} <span className="vp-field-source">{h.source}</span>
            </li>
          ))}
        </ul>
      )}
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
