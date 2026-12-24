import { useEffect, useState, type Dispatch, type SetStateAction } from "react";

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
