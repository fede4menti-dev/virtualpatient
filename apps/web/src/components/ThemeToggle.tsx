import * as Tooltip from "@radix-ui/react-tooltip";
import { Moon, Sun } from "lucide-react";

import { usePrefs } from "../shell/usePrefs";
import { setTheme, type Theme } from "../theme";

/**
 * Light/dark switch. The icon shows the mode it switches to; the name says it in words. The
 * compact form (top bar) is icon-only with the same name as a tooltip.
 */
export function ThemeToggle({ compact = false }: { compact?: boolean }) {
  const { theme } = usePrefs();
  const next: Theme = theme === "dark" ? "light" : "dark";
  const Icon = next === "dark" ? Moon : Sun;
  const label = `Switch to ${next} mode`;
  if (!compact)
    return (
      <button
        type="button"
        onClick={() => setTheme(next)}
        className="vp-btn vp-btn-sm w-full justify-start"
      >
        <Icon aria-hidden="true" size={16} strokeWidth={1.5} />
        {label}
      </button>
    );
  return (
    <Tooltip.Root>
      <Tooltip.Trigger asChild>
        <button
          type="button"
          onClick={() => setTheme(next)}
          className="vp-btn vp-btn-ghost vp-btn-sm"
          aria-label={label}
        >
          <Icon aria-hidden="true" size={16} strokeWidth={1.5} />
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
