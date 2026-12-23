import { useEffect, useState } from "react";

/**
 * Marks a shown result as no longer matching the inputs on screen.
 *
 * Eight testers each found the same fault in a different screen: edit a field after a run and
 * the numbers, the charts and the patient banner all stay exactly as they were, with nothing
 * to say they describe a patient who is no longer on the form. In a tool that reports drug
 * concentrations that is the worst kind of error, because every part of the screen still
 * looks right.
 *
 * The rule: whatever is shown is stamped with the inputs that produced it, and the moment the
 * inputs differ, the result says so.
 */

/** A stable text of the values that were sent, for comparing with what is on screen now. */
export function inputStamp(
  values: readonly (string | number | boolean | null)[],
): string {
  return values.map((v) => (v === null ? "" : String(v))).join("\u001f");
}

export interface StaleBannerProps {
  /** The stamp of the inputs that produced what is on screen, or null when nothing is shown. */
  ranWith: string | null;
  /** The stamp of the inputs as they are now. */
  now: string;
  /** What the shown thing is, in the reader's words, e.g. "These results". */
  what?: string;
}

/** The notice itself. Renders nothing while the result still matches the inputs. */
export function StaleBanner({
  ranWith,
  now,
  what = "These results",
}: StaleBannerProps) {
  if (ranWith === null || ranWith === now) return null;
  return (
    <div
      role="status"
      id="vp-stale-note"
      data-testid="stale-result"
      className="vp-notice vp-tone-caution"
      data-urgency="Caution"
    >
      <strong>{what} are from the previous inputs.</strong> Something on the
      form has changed since they were worked out, so they no longer describe
      the patient on screen. Run it again to bring them up to date.
    </div>
  );
}

/** True while the shown result no longer matches the inputs. */
export function useIsStale(ranWith: string | null, now: string): boolean {
  const [stale, setStale] = useState(false);
  useEffect(() => {
    setStale(ranWith !== null && ranWith !== now);
  }, [ranWith, now]);
  return stale;
}
