/**
 * "Research use only" marking (SPEC §12). Shown as a visible label (readable by screen
 * readers) and as a faint background watermark that cannot block clicks.
 */

/** Set at build time for the hosted review demo (deploy/space): warns against real data. */
const HOSTED_DEMO = (import.meta.env.VITE_HOSTED_DEMO as string | undefined) === "1";

export function Watermark() {
  return (
    <>
      {HOSTED_DEMO && (
        <p
          role="note"
          data-testid="hosted-demo-label"
          className="bg-danger px-4 py-1.5 text-center text-sm font-semibold text-white dark:bg-danger-dark dark:text-black"
        >
          Online demo with made-up data. Never enter real patient details.
        </p>
      )}
      <p
        role="note"
        data-testid="research-use-label"
        className="bg-caution px-4 py-1.5 text-center text-sm font-semibold text-white dark:bg-caution-dark dark:text-black"
      >
        Research use only. Not validated for clinical use.
      </p>
      {/* Decorative repeat of the label above, drawn as an image so it is not text content
          (axe flagged faint watermark text for contrast; the readable label carries the meaning). */}
      <div
        aria-hidden="true"
        data-testid="watermark"
        className="vp-watermark pointer-events-none fixed inset-0 z-50 opacity-[0.06] select-none"
      />
    </>
  );
}
