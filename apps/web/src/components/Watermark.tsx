/**
 * "Research use only" marking (SPEC §12). Shown as a visible label (readable by screen
 * readers) and as a faint background watermark that cannot block clicks.
 */

/** Set at build time for the hosted review demo (deploy/space): warns against real data. */
const HOSTED_DEMO =
  (import.meta.env.VITE_HOSTED_DEMO as string | undefined) === "1";

export function Watermark() {
  return (
    <>
      {HOSTED_DEMO && (
        <p
          role="note"
          data-testid="hosted-demo-label"
          className="bg-critical px-4 py-2 text-center text-sm font-semibold text-on-accent"
        >
          Online demo with made-up data. Never enter real patient details.
        </p>
      )}
      <p
        role="note"
        data-testid="research-use-label"
        className="bg-warning px-4 py-1 text-center text-sm font-semibold text-on-accent"
      >
        Research use only. Not validated for clinical use.
      </p>
    </>
  );
}

/**
 * The faint repeat of the label, drawn as an image so it is not text content (axe flagged
 * faint watermark text for contrast; the readable label above carries the meaning).
 *
 * It sits behind everything rather than over it: painted on top it covered dialogs, charts
 * and the clinician's own typing, which is both ugly and, over a number, unsafe.
 */
export function WatermarkWash() {
  return (
    <div
      aria-hidden="true"
      data-testid="watermark"
      className="vp-watermark pointer-events-none fixed inset-0 z-0 select-none"
    />
  );
}
