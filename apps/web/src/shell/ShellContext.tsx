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
  /** The context panel's body element, where page content is portalled. */
  panelEl: HTMLElement | null;
  save: SaveState;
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
    panelEl: null,
    save: { kind: "none" },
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
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  const { set, panelEl } = useShell();
  useEffect(() => {
    set({ panelTitle: title });
    return () => set({ panelTitle: null });
  }, [title, set]);
  return panelEl ? createPortal(children, panelEl) : null;
}
