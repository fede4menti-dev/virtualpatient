import { Command } from "cmdk";
import {
  Keyboard,
  Moon,
  PanelLeft,
  PanelRight,
  Rows3,
  Search,
  Sun,
  X,
} from "lucide-react";
import { useNavigate } from "react-router";

import { NAV } from "../routes";
import { setDensity, setTheme } from "../theme";
import { usePrefs } from "./usePrefs";
import { HOME, ICONS, keyFor } from "./nav";

/**
 * Command palette (brief §5): Ctrl or Cmd+K. Jump to a screen or run an action. Patients and
 * drugs join the list once they are stored on the server for the signed-in user (step 5).
 */
export function CommandPalette({
  open,
  onOpenChange,
  actions,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  actions: { toggleNav: () => void; togglePanel: () => void; help: () => void };
}) {
  const navigate = useNavigate();
  const { theme, density } = usePrefs();
  const run = (f: () => void) => {
    onOpenChange(false);
    f();
  };
  const screens = [HOME, ...NAV];
  return (
    <Command.Dialog
      open={open}
      onOpenChange={onOpenChange}
      label="Command palette"
      overlayClassName="vp-overlay"
      contentClassName="vp-palette vp-popover"
      loop
    >
      {/* A search field that looks like one: it was an unbordered line that read as a
          heading, and a close button, since Escape is not discoverable
          (docs/FAULT_LIST.md F-164). */}
      <div className="vp-palette-search">
        <Search aria-hidden="true" size={16} strokeWidth={1.5} />
        <Command.Input
          className="vp-palette-input"
          placeholder="Go to a screen or run an action"
        />
        <button
          type="button"
          className="vp-btn vp-btn-ghost vp-btn-sm"
          onClick={() => onOpenChange(false)}
          aria-label="Close the command palette"
        >
          <X aria-hidden="true" size={16} strokeWidth={1.5} />
        </button>
      </div>
      <Command.List className="vp-palette-list">
        <Command.Empty className="px-3 py-2 text-ink-2">
          Nothing matches. Try a screen name such as "Simulate".
        </Command.Empty>
        <Command.Group heading="Go to">
          {screens.map((s) => {
            const Icon = ICONS[s.path]!;
            const k = keyFor(s.path);
            return (
              <Command.Item
                key={s.path}
                value={`go ${s.label}`}
                onSelect={() =>
                  run(() => {
                    if (window.location.pathname !== s.path) navigate(s.path);
                  })
                }
                className="vp-palette-item"
              >
                <Icon aria-hidden="true" size={16} strokeWidth={1.5} />
                <span className="flex-1">{s.label}</span>
                {s.status === "later" && (
                  <span className="text-sm text-ink-2">Not built yet</span>
                )}
                {k && <kbd className="vp-kbd">g {k}</kbd>}
              </Command.Item>
            );
          })}
        </Command.Group>
        <Command.Group heading="Actions">
          <Command.Item
            value="new simulation"
            onSelect={() =>
              run(() => {
                if (window.location.pathname !== "/simulate")
                  navigate("/simulate");
              })
            }
            className="vp-palette-item"
          >
            <ICONS_SIM />
            <span className="flex-1">New simulation</span>
          </Command.Item>
          <Command.Item
            value="theme switch dark light mode"
            onSelect={() =>
              run(() => setTheme(theme === "dark" ? "light" : "dark"))
            }
            className="vp-palette-item"
          >
            {theme === "dark" ? (
              <Sun aria-hidden="true" size={16} strokeWidth={1.5} />
            ) : (
              <Moon aria-hidden="true" size={16} strokeWidth={1.5} />
            )}
            <span className="flex-1">
              Switch to {theme === "dark" ? "light" : "dark"} mode
            </span>
          </Command.Item>
          <Command.Item
            value="density compact comfortable"
            onSelect={() =>
              run(() =>
                setDensity(density === "compact" ? "comfortable" : "compact"),
              )
            }
            className="vp-palette-item"
          >
            <Rows3 aria-hidden="true" size={16} strokeWidth={1.5} />
            <span className="flex-1">
              Switch to {density === "compact" ? "comfortable" : "compact"}{" "}
              density
            </span>
          </Command.Item>
          <Command.Item
            value="toggle navigation menu rail"
            onSelect={() => run(actions.toggleNav)}
            className="vp-palette-item"
          >
            <PanelLeft aria-hidden="true" size={16} strokeWidth={1.5} />
            <span className="flex-1">Collapse or expand the menu</span>
            <kbd className="vp-kbd">[</kbd>
          </Command.Item>
          <Command.Item
            value="toggle context panel"
            onSelect={() => run(actions.togglePanel)}
            className="vp-palette-item"
          >
            <PanelRight aria-hidden="true" size={16} strokeWidth={1.5} />
            <span className="flex-1">Show or hide the context panel</span>
            <kbd className="vp-kbd">]</kbd>
          </Command.Item>
          <Command.Item
            value="keyboard shortcuts help"
            onSelect={() => run(actions.help)}
            className="vp-palette-item"
          >
            <Keyboard aria-hidden="true" size={16} strokeWidth={1.5} />
            <span className="flex-1">Keyboard shortcuts</span>
            <kbd className="vp-kbd">?</kbd>
          </Command.Item>
        </Command.Group>
      </Command.List>
    </Command.Dialog>
  );
}

function ICONS_SIM() {
  const Icon = ICONS["/simulate"]!;
  return <Icon aria-hidden="true" size={16} strokeWidth={1.5} />;
}
