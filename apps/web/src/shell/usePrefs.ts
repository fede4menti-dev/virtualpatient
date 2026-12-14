import { useEffect, useState } from "react";

import { currentDensity, currentTheme, PREFS_EVENT, type Density, type Theme } from "../theme";

/** The current theme and density, updated whenever any control changes them. */
export function usePrefs(): { theme: Theme; density: Density } {
  const read = () => ({ theme: currentTheme(), density: currentDensity() });
  const [prefs, setPrefs] = useState(read);
  useEffect(() => {
    const on = () => setPrefs(read());
    window.addEventListener(PREFS_EVENT, on);
    return () => window.removeEventListener(PREFS_EVENT, on);
  }, []);
  return prefs;
}

/** A boolean or number kept in localStorage, per browser (brief §5: layout remembered). */
export function useStored<T extends boolean | number>(key: string, initial: T): [T, (v: T) => void] {
  const [v, setV] = useState<T>(() => {
    const raw = localStorage.getItem(key);
    if (raw === null) return initial;
    const parsed = JSON.parse(raw) as unknown;
    return typeof parsed === typeof initial ? (parsed as T) : initial;
  });
  return [
    v,
    (next: T) => {
      localStorage.setItem(key, JSON.stringify(next));
      setV(next);
    },
  ];
}
