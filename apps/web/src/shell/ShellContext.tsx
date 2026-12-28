import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";

import type { AlertCounts, BannerPatient } from "../ui/PatientBanner";

/** Unsaved work and the last save, shown in the footer (brief §5). */
export interface SaveState {
  kind: "none" | "dirty" | "saved";
  /** Time of the last save, shown as "Saved 14:02". */
  at?: string;
}

interface ShellState {
  patient: BannerPatient | null;
  alerts: AlertCounts | undefined;
  /** An extra breadcrumb after the page name, e.g. the open tab. */
  crumb: string | null;
  /** Title of the content a page has put in the context panel, if any. */
  panelTitle: string | null;
  /**
   * How many warnings the panel holds and the worst of them, so the toggle can say what is
   * behind it. Hiding the panel used to take every warning off the screen with no trace
   * (docs/FAULT_LIST.md F-102).
   */
  panelWarnings: { count: number; worst: "critical" | "warning" } | null;
  /** The context panel's body element, where page content is portalled. */
  panelEl: HTMLElement | null;
  save: SaveState;
  /**
   * What produced the result on screen: the evidence bundle and the code it ran on.
   *
   * The footer printed "KB snapshot: none" and "Model: none" whatever had been run, so the
   * two fields that say which evidence and which code a number came from were decoration
   * (docs/FAULT_LIST.md F-126). Null until a run lands, which is the honest reading of
   * "none".
   */
  provenance: Provenance | null;
}

/** The identifiers a result carries, as the footer shows them. */
export interface Provenance {
  /** The drug evidence bundle's hash, as the server reports it. */
  kb: string;
  /** The commit the engine ran on. */
  commit: string;
  /** The solver and its tolerances. */
  solver: string;
}

interface Shell extends ShellState {
  set: (patch: Partial<ShellState>) => void;
}

const Ctx = createContext<Shell | null>(null);

export function ShellProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<ShellState>({
    patient: null,
    alerts: undefined,
    crumb: null,
    panelTitle: null,
    panelWarnings: null,
    panelEl: null,
    save: { kind: "none" },
    provenance: null,
  });
  const set = useCallback(
    (patch: Partial<ShellState>) => setState((s) => ({ ...s, ...patch })),
    [],
  );
  const value = useMemo(() => ({ ...state, set }), [state, set]);
  // Unsaved work is never lost silently (brief §5): the browser asks before leaving.
  useEffect(() => {
    if (state.save.kind !== "dirty") return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [state.save.kind]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useShell(): Shell {
  const s = useContext(Ctx);
  if (!s) throw new Error("useShell outside ShellProvider");
  return s;
}

/**
 * Tell the shell whether this screen holds typed work that has not been simulated or saved.
 *
 * The footer used to read "Nothing unsaved" whatever was on the form, and the guard that
 * warns before leaving was therefore never armed: a tester filled a form, pressed reload,
 * and lost it without being asked.
 */
export function useUnsavedWork(dirty: boolean) {
  const { set } = useShell();
  useEffect(() => {
    set({ save: { kind: dirty ? "dirty" : "none" } });
  }, [dirty, set]);
  useEffect(() => () => set({ save: { kind: "none" } }), [set]);
}

/**
 * Say what produced the result on screen, for as long as it is on screen.
 *
 * Cleared when the page goes, because the footer must not credit a bundle for a screen that
 * is showing nothing (F-126).
 */
export function useProvenance(p: Provenance | null) {
  const { set } = useShell();
  const key = p === null ? "" : `${p.kb}|${p.commit}|${p.solver}`;
  useEffect(() => {
    set({ provenance: key === "" ? null : p });
    // The identifiers are the dependency, not the object: a new object each render would
    // otherwise set the same values forever.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, set]);
  useEffect(() => () => set({ provenance: null }), [set]);
}

/** Show the patient (and alert counts) in the banner while the calling page is on screen. */
export function useBannerPatient(
  patient: BannerPatient | null,
  alerts?: AlertCounts,
) {
  const { set } = useShell();
  const key = JSON.stringify([patient, alerts]);
  useEffect(() => {
    set({ patient, alerts });
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => set({ patient: null, alerts: undefined }), [set]);
}

/** Set the extra breadcrumb while the calling page is on screen. */
export function useCrumb(crumb: string | null) {
  const { set } = useShell();
  useEffect(() => {
    set({ crumb });
    return () => set({ crumb: null });
  }, [crumb, set]);
}

/**
 * Content for the right-hand context panel (alerts, evidence, the "Why?" trace). It renders
 * into the panel, which opens when content arrives; the panel empties when this unmounts.
 */
export function ContextPanelContent({
  title,
  warnings,
  children,
}: {
  title: string;
  /** Open warnings inside the panel, for the toggle to carry while the panel is hidden. */
  warnings?: { count: number; worst: "critical" | "warning" } | null;
  children: ReactNode;
}) {
  const { set, panelEl } = useShell();
  const count = warnings?.count ?? 0;
  const worst = warnings?.worst ?? null;
  useEffect(() => {
    set({
      panelTitle: title,
      panelWarnings: count > 0 && worst !== null ? { count, worst } : null,
    });
    return () => set({ panelTitle: null, panelWarnings: null });
  }, [title, count, worst, set]);
  return panelEl ? createPortal(children, panelEl) : null;
}
