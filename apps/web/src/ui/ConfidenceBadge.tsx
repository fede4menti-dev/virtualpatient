import * as Popover from "@radix-ui/react-popover";
import { Shield, ShieldAlert, ShieldCheck, ShieldHalf } from "lucide-react";
import { useRef, useState } from "react";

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

/** Long enough that passing the pointer over the badge does not open it. */
const HOVER_DELAY_MS = 150;

export function isGrade(g: string): g is Grade {
  return g === "A" || g === "B" || g === "C" || g === "D";
}

/**
 * Confidence grade (SPEC §9): letter, icon and word, its own colour family apart from severity,
 * never colour alone (brief §4, §6.2).
 *
 * The reasons open on hover, on keyboard focus, on click and on tap. This is a popover rather
 * than a tooltip because a tooltip opens on hover and focus only: on a touch screen the badge
 * looked and read as a button and did nothing at all (docs/FAULT_LIST.md F-046).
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
  const [open, setOpen] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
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

  const later = (to: boolean) => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setOpen(to), HOVER_DELAY_MS);
  };
  const now = (to: boolean) => {
    if (timer.current) clearTimeout(timer.current);
    setOpen(to);
  };

  return (
    <Popover.Root open={open} onOpenChange={now}>
      <Popover.Trigger asChild>
        <button
          type="button"
          aria-label={`${label}. Why?`}
          className="rounded-sm"
          onPointerEnter={(e) => {
            if (e.pointerType === "mouse") later(true);
          }}
          onPointerLeave={(e) => {
            if (e.pointerType === "mouse") later(false);
          }}
          // Only keyboard focus opens it. A tap focuses the button first and then clicks it, so
          // opening on any focus meant the click that followed closed it again and a tap did
          // nothing at all (docs/FAULT_LIST.md F-046).
          onFocus={(e) => {
            if (e.target.matches(":focus-visible")) now(true);
          }}
          onBlur={() => later(false)}
        >
          {badge}
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="bottom"
          align="start"
          sideOffset={4}
          role="tooltip"
          // Opening on hover must not steal the caret from whatever the reader is typing in,
          // and closing must not yank focus back to the badge they only passed over.
          onOpenAutoFocus={(e) => e.preventDefault()}
          onCloseAutoFocus={(e) => e.preventDefault()}
          onPointerEnter={() => now(true)}
          onPointerLeave={() => later(false)}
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
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
