import { useEffect, useRef } from "react";

/** True when the key press belongs to a text field, so single-key shortcuts must not fire. */
function typing(e: KeyboardEvent): boolean {
  const t = e.target as HTMLElement | null;
  if (!t) return false;
  return (
    t.isContentEditable ||
    ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName) ||
    t.getAttribute("role") === "combobox"
  );
}

const CHORD_MS = 1200;

/**
 * App-wide keys (brief §5): Ctrl or Cmd+K opens the command palette everywhere; "?", "[", "]"
 * and "g" then a letter work when no text field has focus.
 */
export function useShortcuts(h: {
  palette: () => void;
  help: () => void;
  toggleNav: () => void;
  togglePanel: () => void;
  go: (letter: string) => boolean;
}) {
  const ref = useRef(h);
  ref.current = h;
  useEffect(() => {
    let chord = 0;
    const on = (e: KeyboardEvent) => {
      const k = ref.current;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        k.palette();
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey || typing(e) || e.defaultPrevented)
        return;
      if (chord && Date.now() - chord < CHORD_MS) {
        chord = 0;
        if (k.go(e.key.toLowerCase())) e.preventDefault();
        return;
      }
      chord = 0;
      if (e.key === "g") chord = Date.now();
      else if (e.key === "?") k.help();
      else if (e.key === "[") k.toggleNav();
      else if (e.key === "]") k.togglePanel();
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, []);
}
