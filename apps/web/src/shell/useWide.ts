import { useEffect, useState } from "react";

/**
 * True when the window is wide enough for the nav, a full content measure and the context
 * panel side by side.
 *
 * Below this the panel floats over the page, so it starts closed and the reader opens it
 * from its tab: an open floating panel covered the controls under it, which was worse than
 * the narrow measure it replaced (docs/FAULT_LIST.md F-082, mistake M-45).
 */
const DOCKS = "(min-width: 110rem)";

export function usePanelDocks(): boolean {
  const [docks, setDocks] = useState(
    () => window.matchMedia?.(DOCKS).matches ?? true,
  );
  useEffect(() => {
    const mq = window.matchMedia(DOCKS);
    const on = () => setDocks(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return docks;
}
