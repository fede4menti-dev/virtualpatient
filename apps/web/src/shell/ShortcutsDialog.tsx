import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";

import { GO_KEYS, labelFor } from "./nav";

const GENERAL: [string, string][] = [
  ["Ctrl K or ⌘ K", "Command palette"],
  ["?", "This list"],
  ["[", "Collapse or expand the menu"],
  ["]", "Show or hide the context panel"],
  ["Esc", "Close a dialog or popover"],
];

/** The "?" overlay (brief §5): every keyboard shortcut in one list. */
export function ShortcutsDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="vp-overlay" />
        <Dialog.Content
          className="vp-dialog vp-popover"
          aria-describedby={undefined}
        >
          <div className="flex items-center justify-between gap-4">
            <Dialog.Title className="text-lg font-semibold">
              Keyboard shortcuts
            </Dialog.Title>
            <Dialog.Close
              className="vp-btn vp-btn-ghost vp-btn-sm"
              aria-label="Close"
            >
              <X aria-hidden="true" size={16} strokeWidth={1.5} />
            </Dialog.Close>
          </div>
          <p className="text-sm text-ink-2">
            Single keys work when no text field has focus.
          </p>
          <table className="w-full text-sm" data-testid="shortcuts-table">
            <tbody>
              {[
                ...GENERAL,
                ...Object.entries(GO_KEYS).map(
                  ([k, p]) =>
                    [`g then ${k}`, `Go to ${labelFor(p)}`] as [string, string],
                ),
              ].map(([k, what]) => (
                <tr key={k} className="border-t border-line">
                  <td className="py-1 pr-4">
                    <kbd className="vp-kbd">{k}</kbd>
                  </td>
                  <td className="py-1">{what}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-sm text-ink-2">
            Tables, charts and the timeline add their own keys: arrows move,
            Enter opens.
          </p>
          <p className="text-sm text-ink-2">
            Reviewing an imported file, with a row focused:{" "}
            <kbd className="vp-kbd">J</kbd> and <kbd className="vp-kbd">K</kbd>{" "}
            move, <kbd className="vp-kbd">A</kbd> accepts,{" "}
            <kbd className="vp-kbd">E</kbd> edits,{" "}
            <kbd className="vp-kbd">R</kbd> rejects.
          </p>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
