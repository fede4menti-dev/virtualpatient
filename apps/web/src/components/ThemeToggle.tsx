import { useState } from "react";

import { currentTheme, setTheme, type Theme } from "../theme";

export function ThemeToggle() {
  const [theme, setLocal] = useState<Theme>(currentTheme());
  const next: Theme = theme === "dark" ? "light" : "dark";
  return (
    <button
      type="button"
      onClick={() => {
        setTheme(next);
        setLocal(next);
      }}
      className="rounded border border-neutral-400 px-2 py-1 text-sm hover:bg-neutral-200 dark:border-neutral-600 dark:hover:bg-neutral-800"
    >
      Switch to {next} mode
    </button>
  );
}
