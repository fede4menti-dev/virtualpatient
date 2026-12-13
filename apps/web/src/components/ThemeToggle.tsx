import { useState } from "react";

import { currentTheme, setTheme, type Theme } from "../theme";

/** U3: the sun and moon crossfade with a blur as the theme flips. */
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
      className="vp-btn vp-btn-sm w-full justify-start font-medium"
    >
      <span aria-hidden="true" className="vp-icon-swap">
        <svg data-shown={theme === "dark"} width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
        </svg>
        <svg data-shown={theme === "light"} width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z" />
        </svg>
      </span>
      Switch to {next} mode
    </button>
  );
}
