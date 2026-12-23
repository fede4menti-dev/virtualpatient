import { useEffect, useState } from "react";

import { loadRanges, type RangeMap } from "../sim/rangesApi";

let cache: RangeMap | null = null;

/**
 * The input ranges, fetched once per page load and shared by every screen.
 *
 * Empty until they arrive, and empty for good if the server cannot be reached, so a screen
 * never waits on them and never shows a half-loaded range.
 */
export function useRanges(): RangeMap {
  const [ranges, setRanges] = useState<RangeMap>(cache ?? {});
  useEffect(() => {
    if (cache !== null) return;
    let live = true;
    void loadRanges().then((r) => {
      cache = r;
      if (live) setRanges(r);
    });
    return () => {
      live = false;
    };
  }, []);
  return ranges;
}
