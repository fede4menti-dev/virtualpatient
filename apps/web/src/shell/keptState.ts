import {
  useEffect,
  useState,
  type Dispatch,
  type RefObject,
  type SetStateAction,
} from "react";

/**
 * State that survives the component being unmounted, for as long as the page is open.
 *
 * Switching from "Whole body (expert)" to another tab unmounted the panel, and a form that
 * had taken minutes to fill in was gone, with no warning and no way back. The panels are
 * still mounted one at a time, which keeps the page small and the screen reader's job
 * simple; what changed is that their answers are kept here instead of inside them.
 *
 * Deliberately in memory only: a patient's values are never written to the browser's
 * storage, so closing the tab still leaves nothing behind (SPEC §12, no patient data at
 * rest in the demo).
 */
const kept = new Map<string, unknown>();

/** Like useState, but the value is remembered under ``key`` across mounts of this page. */
export function useKept<T>(
  key: string,
  initial: T,
): [T, Dispatch<SetStateAction<T>>] {
  const [value, setValue] = useState<T>(() =>
    kept.has(key) ? (kept.get(key) as T) : initial,
  );
  useEffect(() => {
    kept.set(key, value);
  }, [key, value]);
  return [value, setValue];
}

/** Forget everything kept. Used when a screen is deliberately cleared. */
export function forgetKept(prefix: string): void {
  for (const k of [...kept.keys()]) if (k.startsWith(prefix)) kept.delete(k);
}

/** What a screen says about a run that was in flight when the reader left it. */
export const INTERRUPTED =
  "The run was interrupted when you left this screen, so there is no result for these inputs. Start it again to work them out.";

/**
 * Recover a kept run that was left in flight, so no screen comes back with a dead button.
 *
 * The expert panels are mounted one at a time and their answers are kept here, so a panel
 * showing "Running..." when the reader switches tabs used to come back showing
 * "Running..." for good: the request resolved into a component that no longer existed, so
 * nothing cleared the state and the button stayed disabled until the page was reloaded
 * (docs/FAULT_LIST.md F-197). The controller that could have cancelled it went with the
 * component, so the run cannot be waited for either; it is reported as interrupted.
 *
 * ``abort`` is the screen's own controller ref. It is null on a fresh mount, which is how
 * a run left behind is told apart from one this mount started.
 */
export function useInterruptedRun<T extends { kind: string }>(
  setRun: Dispatch<SetStateAction<T>>,
  abort: RefObject<AbortController | null>,
  interrupted: (previous: T) => T,
): void {
  useEffect(() => {
    setRun((r) =>
      r.kind === "running" && abort.current === null ? interrupted(r) : r,
    );
    // Once, on mount: this is about what the screen came back to, not about later runs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
}
