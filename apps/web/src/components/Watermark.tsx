/**
 * "Research use only" marking (SPEC §12), the first line of every screen and of every
 * printed page.
 *
 * It used to be a heavy amber bar with a tiled wash of the same words over the whole page.
 * Both are gone: the bar made amber mean "this app" instead of "be careful", and the wash
 * sat over the numbers it was meant to caption. The marking is now a quiet strip with a
 * coloured rule, in full-contrast ink, and the words have not changed.
 */

/** Set at build time for the hosted review demo (deploy/cloudrun): warns against real data. */
const HOSTED_DEMO =
  (import.meta.env.VITE_HOSTED_DEMO as string | undefined) === "1";

export function Watermark() {
  return (
    <>
      {HOSTED_DEMO && (
        <p
          role="note"
          data-testid="hosted-demo-label"
          className="border-b border-critical bg-critical-bg px-4 py-1 text-center text-sm font-semibold text-critical"
        >
          Online demo with made-up data. Never enter real patient details.
        </p>
      )}
      <p
        role="note"
        data-testid="research-use-label"
        className="border-b-2 border-warning-line bg-surface-2 px-4 py-1 text-center text-sm font-semibold text-ink"
      >
        Research use only. Not validated for clinical use.
      </p>
    </>
  );
}
