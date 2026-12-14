import { Moon, Sun } from "lucide-react";
import { useState } from "react";

import { currentTheme, setTheme, type Theme } from "../theme";

/** Light/dark switch. The icon shows the mode it switches to; the label says it in words. */
export function ThemeToggle() {
  const [theme, setLocal] = useState<Theme>(currentTheme());
  const next: Theme = theme === "dark" ? "light" : "dark";
  const Icon = next === "dark" ? Moon : Sun;
  return (
    <button
      type="button"
      onClick={() => {
        setTheme(next);
        setLocal(next);
      }}
      className="vp-btn vp-btn-sm w-full justify-start"
    >
      <Icon aria-hidden="true" size={16} strokeWidth={1.5} />
      Switch to {next} mode
    </button>
  );
}
