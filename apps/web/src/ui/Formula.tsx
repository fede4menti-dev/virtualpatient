import type { ReactNode } from "react";

/**
 * A formula set as typography rather than as code.
 *
 * The validation page printed "GMFE = 10^( (1/n) · Σ |log10(fold error)| )" in a monospace
 * block, which reads as a shell command, not as mathematics (docs/FAULT_LIST.md F-094).
 * Variables are italic, operators keep their own spacing, and a real fraction stacks.
 */
export function Formula({
  children,
  label,
}: {
  children: ReactNode;
  /** Read out in place of the symbols, for anyone who cannot see them. */
  label: string;
}) {
  return (
    <span
      role="math"
      aria-label={label}
      // Set a step up, so a subscript or a stacked fraction still clears the 12 px
      // legibility floor the brief sets for any text (§3.1).
      className="mt-1 block text-lg leading-tight"
    >
      <span aria-hidden="true">{children}</span>
    </span>
  );
}

/** A variable name: italic, as mathematics sets it. */
export function Var({ children }: { children: ReactNode }) {
  return <i className="italic">{children}</i>;
}

/** A stacked fraction, numerator over denominator. */
export function Frac({ over, under }: { over: ReactNode; under: ReactNode }) {
  return (
    <span className="inline-grid translate-y-1 justify-items-center align-middle">
      <span className="px-1 text-base leading-tight">{over}</span>
      <span className="border-t border-current px-1 text-base leading-tight">
        {under}
      </span>
    </span>
  );
}
