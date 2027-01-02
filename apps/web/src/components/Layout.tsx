import * as Tooltip from "@radix-ui/react-tooltip";
import {
  ChevronRight,
  Keyboard,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Rows2,
  Rows3,
  Search,
} from "lucide-react";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from "react";
import {
  Link,
  NavLink,
  Outlet,
  useLocation,
  useMatch,
  useNavigate,
} from "react-router";

import { AuthStatus } from "../auth/AuthStatus";
import { CommandPalette } from "../shell/CommandPalette";
import { GO_KEYS, GROUPS, HOME, ICONS, labelFor } from "../shell/nav";
import { ShellProvider, useShell } from "../shell/ShellContext";
import { ShortcutsDialog } from "../shell/ShortcutsDialog";
import { useReturnFocus } from "../shell/useReturnFocus";
import { useRouteTitle } from "../shell/useTitle";
import { usePrefs, useStored } from "../shell/usePrefs";
import { useShortcuts } from "../shell/useShortcuts";
import { usePanelDocks } from "../shell/useWide";
import { formatCount } from "../ui/format";
import { NAV, pageName, type NavItem } from "../routes";
import { setDensity } from "../theme";
import { PatientBanner } from "../ui/PatientBanner";
import { SafetyFooter } from "./SafetyFooter";
import { ThemeToggle } from "./ThemeToggle";
import { TraceMark } from "./TraceMark";
import { Watermark } from "./Watermark";
import { ErrorBoundary } from "../ui/ErrorBoundary";
import { ScenarioProvider } from "../state/scenarios";

const PANEL_MIN = 280;
const PANEL_MAX = 560;
const PANEL_STEP = 24;

/**
 * App shell (brief §5): top bar with breadcrumbs and search, the sticky patient banner, a menu
 * that collapses to an icon rail, the workspace, a resizable context panel, and the footer.
 * Layout choices (rail, panel open and width) are remembered in this browser. On phones the
 * menu becomes a wrapping row above the page.
 */
export function Layout() {
  return (
    <ShellProvider>
      <ScenarioProvider>
        <Tooltip.Provider delayDuration={150}>
          <Shell />
        </Tooltip.Provider>
      </ScenarioProvider>
    </ShellProvider>
  );
}

function Shell() {
  const shell = useShell();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  // One tab title per screen, including the not-found page and the current tab within a
  // screen, and the research-use wording in every one of them (F-128).
  useRouteTitle(shell.crumb);
  const [railed, setRailed] = useStored<boolean>("vp-nav-rail", false);
  const [panelOpen, setPanelOpen] = useStored<boolean>("vp-panel-open", true);
  const [storedW, setPanelW] = useStored<number>("vp-panel-width", 340);
  // Clamped on the way out as well as on the way in. The resizer clamps what it writes, so
  // only a stale or hand-edited value is out of range, and that is exactly the case this
  // guards: a width of 5000 in localStorage gave a panel wider than the window with no way
  // back to a sane one, since the resizer's own handle was off screen (F-238).
  const panelW = Math.max(PANEL_MIN, Math.min(PANEL_MAX, Math.round(storedW)));
  const panelDocks = usePanelDocks();
  const [palette, setPalette] = useState(false);
  useReturnFocus(palette);
  const [help, setHelp] = useState(false);
  // Closing either overlay returns focus to whatever opened it (F-124).
  useReturnFocus(help);
  const toggleNav = () => setRailed(!railed);
  // Where the panel floats, "open" is this visit's choice, not a stored preference: it would
  // otherwise come back covering the page on the next load.
  const [floatOpen, setFloatOpen] = useState(false);
  const togglePanel = () =>
    panelDocks ? setPanelOpen(!panelOpen) : setFloatOpen(!floatOpen);
  useShortcuts({
    // One overlay at a time: the palette could open on top of the shortcuts dialog, and
    // one Escape then left the reader still inside a modal (docs/FAULT_LIST.md F-178).
    // Ctrl+K while the palette is open closes it, as the same key does elsewhere.
    palette: () => {
      setHelp(false);
      setPalette((o) => !o);
    },
    help: () => {
      setPalette(false);
      setHelp(true);
    },
    toggleNav,
    togglePanel,
    go: (k) => {
      const path = GO_KEYS[k];
      if (!path) return false;
      navigate(path);
      return true;
    },
  });
  // Open by default only where it docks beside the content; where it floats, the reader
  // opens it from the tab, so it never covers what they are working on.
  const showPanel =
    shell.panelTitle !== null && (panelDocks ? panelOpen : floatOpen);
  // Escape closes the panel where it floats over the page, as it closes the palette and the
  // dialogs: it was the one overlay on the screen that ignored the key
  // (docs/FAULT_LIST.md F-134). Where the panel docks beside the content it is not covering
  // anything, so Escape leaves it alone and the reader keeps what they chose.
  useEffect(() => {
    if (panelDocks || !floatOpen) return;
    // globalThis, because this file imports React's own KeyboardEvent type for its props.
    const on = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      // Not while a dialog is over it: that Escape belongs to the dialog.
      if (document.querySelector('[role="dialog"][data-state="open"]')) return;
      setFloatOpen(false);
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [panelDocks, floatOpen]);
  // Stable, so React calls it only when the panel body mounts or unmounts.
  const { set } = shell;
  // The sticky header's real height (it holds the research-use label too), so the menu and the
  // context panel can sit right under it.
  const headerRef = useCallback((el: HTMLElement | null) => {
    if (!el) return;
    const ro = new ResizeObserver(() =>
      document.documentElement.style.setProperty(
        "--vp-header-h",
        // Rounded up, not to the nearest: a header 111.3 px tall rounded to 111 left the
        // sticky menu a third of a pixel under it (F-121).
        `${Math.ceil(el.getBoundingClientRect().height)}px`,
      ),
    );
    ro.observe(el);
  }, []);
  const panelRef = useCallback(
    (el: HTMLDivElement | null) => set({ panelEl: el }),
    [set],
  );

  return (
    <div className="relative flex min-h-svh flex-col bg-canvas text-ink">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:rounded-sm focus:bg-surface focus:p-2"
      >
        Skip to main content
      </a>
      <header
        aria-label="Application header"
        className="sticky top-0 z-30"
        ref={headerRef}
      >
        <Watermark />
        <TopBar
          onSearch={() => {
            setHelp(false);
            setPalette(true);
          }}
          onHelp={() => setHelp(true)}
          panelTitle={shell.panelTitle}
          panelShown={showPanel}
          onPanel={togglePanel}
          warnings={shell.panelWarnings}
        />
        <PatientBanner patient={shell.patient} alerts={shell.alerts} />
      </header>
      <div className="relative z-10 flex flex-1 flex-col md:flex-row">
        <NavMenu railed={railed} onToggle={toggleNav} />
        <main
          id="main"
          // Focusable only from code: where an overlay closes with nothing to go back to,
          // focus lands here rather than on <body> (F-124).
          tabIndex={-1}
          className="min-w-0 flex-1 overflow-x-clip px-4 py-4 outline-none md:px-8 md:py-6"
        >
          <div className="max-w-6xl">
            <ErrorBoundary key={pathname} what={pageName(pathname)}>
              <Outlet />
            </ErrorBoundary>
          </div>
        </main>
        {shell.panelTitle !== null && (
          <aside
            aria-label={`Context: ${shell.panelTitle}`}
            id="vp-context-panel"
            className={`vp-context ${showPanel ? "" : "hidden"}`}
            style={{ width: panelW }}
            data-testid="context-panel"
          >
            {panelDocks && <Resizer width={panelW} onWidth={setPanelW} />}
            <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-2">
              {/* Not a heading: the aside is already named by its aria-label, and an H2 here
                  put a second, smaller H2 size on a page whose sections are 23 px (F-080). */}
              <p className="font-semibold">{shell.panelTitle}</p>
              <button
                type="button"
                className="vp-btn vp-btn-ghost vp-btn-sm"
                onClick={togglePanel}
                aria-label="Hide the context panel"
              >
                <PanelRightClose
                  aria-hidden="true"
                  size={16}
                  strokeWidth={1.5}
                />
              </button>
            </div>
            <div ref={panelRef} className="space-y-3 overflow-y-auto p-4" />
          </aside>
        )}
      </div>
      <PrintMarks />
      <SafetyFooter save={shell.save} provenance={shell.provenance} />
      <CommandPalette
        open={palette}
        onOpenChange={setPalette}
        actions={{ toggleNav, togglePanel, help: () => setHelp(true) }}
      />
      <ShortcutsDialog open={help} onOpenChange={setHelp} />
    </div>
  );
}

function TopBar({
  onSearch,
  onHelp,
  panelTitle,
  panelShown,
  onPanel,
  warnings,
}: {
  onSearch: () => void;
  onHelp: () => void;
  /** Null on a screen with no context panel, and then no toggle is drawn. */
  panelTitle: string | null;
  panelShown: boolean;
  onPanel: () => void;
  warnings: { count: number; worst: "critical" | "warning" } | null;
}) {
  const { pathname } = useLocation();
  const { crumb } = useShell();
  const { density } = usePrefs();
  const page = pathname === "/" ? null : labelFor(pathname);
  const mac = /Mac|iPhone|iPad/.test(navigator.platform);
  return (
    <div className="vp-topbar">
      <Link
        to="/"
        className="flex shrink-0 items-center gap-2 font-semibold"
        aria-label="VirtualPatient home"
      >
        <TraceMark />
        <span className="hidden sm:inline">VirtualPatient</span>
      </Link>
      <nav aria-label="Breadcrumb" className="min-w-0 flex-1">
        <ol className="flex items-center gap-1 truncate text-ink-2">
          {/* On a phone the ancestor goes, not the page the reader is on: "Interactions
              (expe..." told them less than nothing (docs/FAULT_LIST.md F-181). The nav rail
              and the title still say where they are, so nothing is lost. */}
          <li className="hidden sm:block">
            {/* A breadcrumb link is small text, but its target is not allowed to be: 24px
                of height is the floor (WCAG 2.2 AA 2.5.8, F-204). The text size is
                unchanged; only what the pointer can hit grows. */}
            <Link to="/" className="vp-hit hover:text-ink">
              Home
            </Link>
          </li>
          {page && (
            <li className="flex items-center gap-1">
              <ChevronRight
                aria-hidden="true"
                size={14}
                strokeWidth={1.5}
                className="hidden sm:block"
              />
              {crumb ? (
                <Link to={pathname} className="vp-hit hover:text-ink">
                  {page}
                </Link>
              ) : (
                <span aria-current="page" className="text-ink">
                  {page}
                </span>
              )}
            </li>
          )}
          {page && crumb && (
            <li className="flex items-center gap-1">
              <ChevronRight aria-hidden="true" size={14} strokeWidth={1.5} />
              <span aria-current="page" className="text-ink">
                {crumb}
              </span>
            </li>
          )}
        </ol>
      </nav>
      <button
        type="button"
        className="vp-btn vp-btn-sm vp-search"
        onClick={onSearch}
        data-testid="open-palette"
      >
        <Search aria-hidden="true" size={14} strokeWidth={1.5} />
        <span className="hidden md:inline">Search</span>
        <kbd className="vp-kbd hidden md:inline">{mac ? "⌘ K" : "Ctrl K"}</kbd>
      </button>
      {/* Only where there is a keyboard: on a touch screen the list named keys the reader
          has no way to press, and the dialog cut its own text (docs/FAULT_LIST.md F-187). */}
      <span className="vp-keyboard-only">
        <IconButton label="Keyboard shortcuts (?)" onClick={onHelp}>
          <Keyboard aria-hidden="true" size={16} strokeWidth={1.5} />
        </IconButton>
      </span>
      <IconButton
        label={`Switch to ${density === "compact" ? "comfortable" : "compact"} density`}
        onClick={() =>
          setDensity(density === "compact" ? "comfortable" : "compact")
        }
        testId="density-toggle"
      >
        {density === "compact" ? (
          <Rows2 aria-hidden="true" size={16} strokeWidth={1.5} />
        ) : (
          <Rows3 aria-hidden="true" size={16} strokeWidth={1.5} />
        )}
      </IconButton>
      <ThemeToggle compact />
      {panelTitle !== null && (
        <IconButton
          label={
            // The count travels with the button, so hiding the panel never takes the
            // warnings off the screen without trace (F-102).
            `${panelShown ? "Hide" : "Show"} ${panelTitle}` +
            (warnings
              ? `, ${formatCount(warnings.count)} open ${warnings.count === 1 ? "warning" : "warnings"}, worst ${warnings.worst === "critical" ? "critical" : "a caution"}`
              : "")
          }
          onClick={onPanel}
          testId="context-panel-open"
          expanded={panelShown}
          controls="vp-context-panel"
        >
          {panelShown ? (
            <PanelRightClose aria-hidden="true" size={16} strokeWidth={1.5} />
          ) : (
            <PanelRightOpen aria-hidden="true" size={16} strokeWidth={1.5} />
          )}
          {warnings && (
            <span
              className={`vp-count ${warnings.worst === "critical" ? "vp-count-critical" : "vp-count-caution"}`}
              data-testid="panel-warning-count"
            >
              {formatCount(warnings.count)}
            </span>
          )}
        </IconButton>
      )}
      <AuthStatus />
    </div>
  );
}

/** An icon-only button: its name is the label, which also shows as a tooltip (brief §3.5). */
export function IconButton({
  label,
  onClick,
  children,
  testId,
  expanded,
  controls,
}: {
  label: string;
  onClick: () => void;
  children: React.ReactNode;
  testId?: string;
  /** For a button that shows and hides something: its state, for anyone not looking at it. */
  expanded?: boolean;
  controls?: string;
}) {
  return (
    <Tooltip.Root>
      <Tooltip.Trigger asChild>
        <button
          type="button"
          className="vp-btn vp-btn-ghost vp-btn-sm"
          aria-label={label}
          onClick={onClick}
          data-testid={testId}
          aria-expanded={expanded}
          aria-controls={controls}
        >
          {children}
        </button>
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content className="vp-tooltip" sideOffset={6}>
          {label}
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}

function NavMenu({
  railed,
  onToggle,
}: {
  railed: boolean;
  onToggle: () => void;
}) {
  return (
    <nav
      aria-label="Main"
      className={`vp-nav ${railed ? "vp-nav-rail" : ""}`}
      data-railed={railed}
    >
      {/* Phones: one wrapping row of links. */}
      <ul className="flex flex-wrap gap-1 md:hidden">
        {[HOME, ...NAV].map((item) => (
          <li key={item.path}>
            <NavLink
              to={item.path}
              end={item.path === "/"}
              className={navClass}
            >
              {/* A space between the name and the badge: without one they were read as
                  "Adminlater", one word (docs/FAULT_LIST.md F-180). The name is left to
                  the content, so what is read matches what is shown. */}
              {item.label}
              {item.status === "later" && (
                <span className="ml-1 text-sm text-ink-2"> later</span>
              )}
            </NavLink>
          </li>
        ))}
      </ul>
      <div className="vp-nav-inner hidden md:flex md:flex-col md:gap-4">
        <ul>
          <NavEntry item={HOME} railed={railed} />
        </ul>
        {GROUPS.map((g) => (
          <div key={g.label}>
            {railed ? (
              <hr className="mx-2 mb-2 border-line" />
            ) : (
              <p className="mb-1 px-3 text-sm text-ink-2">{g.label}</p>
            )}
            <ul className="space-y-1">
              {g.items.map((item) => (
                <NavEntry key={item.path} item={item} railed={railed} />
              ))}
            </ul>
          </div>
        ))}
        <button
          type="button"
          className="vp-btn vp-btn-ghost vp-btn-sm mt-auto justify-start"
          onClick={onToggle}
          aria-label={railed ? "Expand the menu" : undefined}
          aria-expanded={!railed}
          data-testid="nav-toggle"
        >
          {railed ? (
            <PanelLeftOpen aria-hidden="true" size={16} strokeWidth={1.5} />
          ) : (
            <PanelLeftClose aria-hidden="true" size={16} strokeWidth={1.5} />
          )}
          {!railed && "Collapse menu"}
        </button>
      </div>
    </nav>
  );
}

function NavEntry({ item, railed }: { item: NavItem; railed: boolean }) {
  const Icon = ICONS[item.path]!;
  const end = item.path === "/";
  // The class is worked out here rather than left to NavLink's function form. In the
  // collapsed rail the link is the child of a Radix Tooltip.Trigger with asChild, which
  // merges className as a string: the function was stringified, so every link in the rail
  // carried its own source code as its class, with no layout and no current-page mark
  // (docs/FAULT_LIST.md F-119).
  const active = useMatch({ path: item.path, end }) !== null;
  const link = (
    <NavLink
      to={item.path}
      end={end}
      className={navClass({ isActive: active })}
      // Only the icon rail needs a name of its own: with the label visible, the name is
      // taken from the content, so the two cannot disagree (docs/FAULT_LIST.md F-180).
      aria-label={railed ? item.label : undefined}
    >
      <span className="flex items-center gap-2">
        <Icon aria-hidden="true" size={18} strokeWidth={1.5} />
        {!railed && item.label}
      </span>
      {!railed && item.status === "later" && (
        <span className="text-sm text-ink-2"> later</span>
      )}
    </NavLink>
  );
  if (!railed) return <li>{link}</li>;
  return (
    <li>
      <Tooltip.Root>
        <Tooltip.Trigger asChild>{link}</Tooltip.Trigger>
        <Tooltip.Portal>
          <Tooltip.Content side="right" className="vp-tooltip" sideOffset={6}>
            {item.label}
            {item.status === "later" ? " (later)" : ""}
          </Tooltip.Content>
        </Tooltip.Portal>
      </Tooltip.Root>
    </li>
  );
}

/** Drag the panel's left edge, or focus it and use the arrow keys, to change its width. */
function Resizer({
  width,
  onWidth,
}: {
  width: number;
  onWidth: (w: number) => void;
}) {
  const live = useRef(width);
  live.current = width;
  const clamp = (w: number) =>
    Math.max(PANEL_MIN, Math.min(PANEL_MAX, Math.round(w)));
  const down = (e: PointerEvent<HTMLDivElement>) => {
    const x0 = e.clientX;
    const w0 = live.current;
    const el = e.currentTarget;
    el.setPointerCapture(e.pointerId);
    const move = (ev: globalThis.PointerEvent) =>
      onWidth(clamp(w0 - (ev.clientX - x0)));
    const up = () => {
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
    };
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
  };
  const key = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "ArrowLeft") onWidth(clamp(width + PANEL_STEP));
    else if (e.key === "ArrowRight") onWidth(clamp(width - PANEL_STEP));
    else return;
    e.preventDefault();
  };
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize the context panel"
      aria-valuenow={width}
      aria-valuemin={PANEL_MIN}
      aria-valuemax={PANEL_MAX}
      tabIndex={0}
      onPointerDown={down}
      onKeyDown={key}
      className="vp-resizer"
    />
  );
}

/** The current page carries a solid accent bar and heavier type. */
function navClass({ isActive }: { isActive: boolean }): string {
  const base =
    "relative flex min-h-8 items-center justify-between gap-2 rounded-md px-3 hover:bg-accent-soft";
  return isActive
    ? `${base} bg-accent-soft font-semibold before:absolute before:inset-y-2 before:left-0 before:w-1 before:rounded-full before:bg-accent`
    : base;
}

/**
 * The lines every printed page must carry, whichever screen it came from.
 *
 * On screen these are already in the banner at the top and the footer at the bottom, so
 * they are hidden here. In print the app chrome is stripped, which used to take both
 * notices with it on every screen but Reports, and left pages 2 and beyond of a long report
 * with nothing at all. Fixed positioning makes the browser repeat them on every sheet.
 */
function PrintMarks() {
  const [printed, setPrinted] = useState("");
  useEffect(() => {
    const stamp = () =>
      setPrinted(
        new Intl.DateTimeFormat("en-GB", {
          dateStyle: "long",
          timeStyle: "short",
        }).format(new Date()),
      );
    stamp();
    window.addEventListener("beforeprint", stamp);
    return () => window.removeEventListener("beforeprint", stamp);
  }, []);
  return (
    <>
      <div className="vp-print-only vp-print-header" data-testid="print-header">
        Research use only. Not validated for clinical use.
      </div>
      <div className="vp-print-only vp-print-footer" data-testid="print-footer">
        Decision support only. Not a prescription. The clinician decides.
        Printed {printed}.
      </div>
    </>
  );
}
