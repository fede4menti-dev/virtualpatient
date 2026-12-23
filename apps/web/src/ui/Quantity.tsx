import { EvidencePopover, type Derivation } from "./EvidencePopover";
import {
  DEFAULT_SIG,
  formatNumber,
  formatQuantity,
  formatUnit,
} from "./format";

/**
 * A value and its unit, always together (brief §4): tabular figures, significant figures and
 * ISMP formatting from format.ts. With a derivation, hover or click opens where it comes from.
 */
export function Quantity({
  value,
  unit,
  sig = DEFAULT_SIG,
  derivation,
  className = "",
}: {
  value: number;
  unit: string;
  sig?: number;
  derivation?: Derivation;
  className?: string;
}) {
  const text = formatQuantity(value, unit, sig);
  const el = (
    <span
      className={`whitespace-nowrap tabular-nums ${className}`}
      data-testid="quantity"
    >
      {text}
    </span>
  );
  return derivation ? (
    <EvidencePopover derivation={derivation}>{el}</EvidencePopover>
  ) : (
    el
  );
}

/**
 * Median with its 5th to 95th percentile: "4.2 mg/L (3.1 to 5.8)". A single number is never shown
 * without its range (SPEC rule 2).
 */
export function QuantityRange({
  median,
  low,
  high,
  unit,
  sig = DEFAULT_SIG,
  derivation,
  emphasis = false,
}: {
  median: number;
  low: number;
  high: number;
  unit: string;
  sig?: number;
  derivation?: Derivation;
  /** Larger median for key-metric readouts. */
  emphasis?: boolean;
}) {
  const u = formatUnit(unit);
  const spoken = `median ${formatQuantity(median, unit, sig)}, 90% of simulated patients between ${formatNumber(low, sig)} and ${formatNumber(high, sig)} ${u}`;
  const el = (
    <span
      className="whitespace-nowrap tabular-nums"
      aria-label={spoken}
      data-testid="quantity-range"
    >
      <span className={emphasis ? "text-xl font-semibold" : ""}>
        {formatNumber(median, sig)}
      </span>
      {u && u !== "%" ? " " : ""}
      <span className={emphasis ? "text-ink-2" : ""}>{u}</span>{" "}
      <span className="text-ink-2">
        ({formatNumber(low, sig)} to {formatNumber(high, sig)})
      </span>
    </span>
  );
  return derivation ? (
    <EvidencePopover derivation={derivation}>{el}</EvidencePopover>
  ) : (
    el
  );
}
