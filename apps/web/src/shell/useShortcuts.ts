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
 * True while a modal dialog or the command palette is open.
 *
 * The guard only knew about text fields, so "[" collapsed the menu behind an open dialog and
 * "g" then "p" navigated the app underneath one, leaving the reader on a different screen
 * with the dialog still over it (docs/FAULT_LIST.md F-123). Radix marks the rest of the page
 * inert while a modal is open, which is what this reads.
 */
/** Whether the open modal is the command palette, which Ctrl or Cmd+K may close. */
function paletteOpen(): boolean {
  return document.querySelector(".vp-palette") !== null;
}

function modalOpen(): boolean {
  return (
    document.querySelector('[role="dialog"][data-state="open"]') !== null ||
    document.querySelector("[data-vp-modal-open]") !== null ||
    document.body.hasAttribute("data-scroll-locked") ||
    document.body.style.pointerEvents === "none"
  );
}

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
        // Every modal but the palette itself. The palette IS a modal, so the plain guard
        // swallowed the key that closes it, and the shell's own comment claimed the toggle
        // worked (docs/FAULT_LIST.md F-238). Other modals still swallow it, which is the
        // point of the guard: one overlay at a time.
        if (modalOpen() && !paletteOpen()) return;
        e.preventDefault();
        k.palette();
        return;
      }
      if (
        e.metaKey ||
        e.ctrlKey ||
        e.altKey ||
        typing(e) ||
        e.defaultPrevented ||
        modalOpen()
      )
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
