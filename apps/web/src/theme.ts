import { readText, writeText } from "./storage";

export type Theme = "light" | "dark";
export type Density = "comfortable" | "compact";
const KEY = "vp-theme";
const DENSITY_KEY = "vp-density";

export function currentTheme(): Theme {
  return document.documentElement.classList.contains("dark") ? "dark" : "light";
}

/** Fired on window whenever the theme or density changes, so every control stays in step. */
export const PREFS_EVENT = "vp-prefs";

export function setTheme(theme: Theme): void {
  document.documentElement.classList.toggle("dark", theme === "dark");
  writeText(KEY, theme);
  window.dispatchEvent(new Event(PREFS_EVENT));
}

/** Brief §3.2: Comfortable (default) or Compact (about 25% tighter spacing). */
export function currentDensity(): Density {
  return document.documentElement.dataset.density === "compact"
    ? "compact"
    : "comfortable";
}

export function setDensity(density: Density): void {
  if (density === "compact")
    document.documentElement.dataset.density = "compact";
  else delete document.documentElement.dataset.density;
  writeText(DENSITY_KEY, density);
  window.dispatchEvent(new Event(PREFS_EVENT));
}

export function initTheme(): void {
  const saved = readText(KEY);
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  const theme: Theme =
    saved === "dark" || saved === "light"
      ? saved
      : prefersDark
        ? "dark"
        : "light";
  document.documentElement.classList.toggle("dark", theme === "dark");
  if (readText(DENSITY_KEY) === "compact")
    document.documentElement.dataset.density = "compact";
}
