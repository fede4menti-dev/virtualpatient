import { useEffect, useRef } from "react";

/**
 * Put focus back where it was when an overlay closes.
 *
 * The palette and the shortcuts dialog are opened by a key press, not by a trigger element,
 * so Radix had nothing to return focus to: closing either left focus on <body>, and the next
 * Tab started again from the top of the page (docs/FAULT_LIST.md F-124). The element that had
 * focus is remembered on the way in, and the main region catches the case where nothing did.
 */
export function useReturnFocus(open: boolean): void {
  const prev = useRef<HTMLElement | null>(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    if (open) {
      const el = document.activeElement;
      prev.current =
        el instanceof HTMLElement && el !== document.body ? el : null;
      wasOpen.current = true;
      return;
    }
    if (!wasOpen.current) return; // The first render is not a close.
    wasOpen.current = false;
    const el = prev.current;
    prev.current = null;
    if (el && document.contains(el)) el.focus();
    else document.getElementById("main")?.focus();
  }, [open]);
}
