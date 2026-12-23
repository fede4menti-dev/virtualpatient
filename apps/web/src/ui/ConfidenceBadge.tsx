import * as Tooltip from "@radix-ui/react-tooltip";
import { Shield, ShieldAlert, ShieldCheck, ShieldHalf } from "lucide-react";

export type Grade = "A" | "B" | "C" | "D";

const META: Record<Grade, { icon: typeof Shield; word: string }> = {
  A: { icon: ShieldCheck, word: "validated in a similar population" },
  B: { icon: Shield, word: "validated, some extrapolation" },
  C: {
    icon: ShieldHalf,
    word: "significant extrapolation or unverified values",
  },
  D: { icon: ShieldAlert, word: "no validated model" },
};

export function isGrade(g: string): g is Grade {
  return g === "A" || g === "B" || g === "C" || g === "D";
}

/**
 * Confidence grade (SPEC §9): letter, icon and word, its own colour family apart from severity,
 * never colour alone (brief §4, §6.2). The reasons open on hover or keyboard focus.
 */
export function ConfidenceBadge({
  grade,
  reasons = [],
  size = "md",
}: {
  grade: Grade;
  reasons?: string[];
  size?: "sm" | "md";
}) {
  const { icon: Icon, word } = META[grade];
  const label = `Confidence grade ${grade}: ${word}`;
  const badge = (
    <span
      data-grade={grade}
      className={`vp-grade ${size === "sm" ? "vp-grade-sm" : ""}`}
      data-testid="confidence-badge"
    >
      <Icon
        aria-hidden="true"
        size={size === "sm" ? 14 : 16}
        strokeWidth={1.5}
      />
      Grade {grade}
    </span>
  );
  if (!reasons.length) return <span aria-label={label}>{badge}</span>;
  return (
    <Tooltip.Provider delayDuration={150}>
      <Tooltip.Root>
        <Tooltip.Trigger asChild>
          <button
            type="button"
            aria-label={`${label}. Why?`}
            className="rounded-sm"
          >
            {badge}
          </button>
        </Tooltip.Trigger>
        <Tooltip.Portal>
          <Tooltip.Content
            side="bottom"
            align="start"
            sideOffset={4}
            className="z-50 max-w-sm rounded-md border border-line bg-surface p-3 text-sm text-ink shadow-popover"
          >
            <p className="font-semibold">
              Grade {grade}: {word}
            </p>
            <ul className="mt-1 list-disc space-y-1 pl-4 text-ink-2">
              {reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          </Tooltip.Content>
        </Tooltip.Portal>
      </Tooltip.Root>
    </Tooltip.Provider>
  );
}
