import type { Preview } from "@storybook/react-vite";
import { useEffect } from "react";

import "@fontsource-variable/ibm-plex-sans";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "../src/index.css";

const preview: Preview = {
  globalTypes: {
    theme: {
      description: "Colour theme",
      toolbar: { title: "Theme", items: ["light", "dark"], dynamicTitle: true },
    },
    density: {
      description: "Density",
      toolbar: { title: "Density", items: ["comfortable", "compact"], dynamicTitle: true },
    },
  },
  // The a11y panel runs on request; the automated axe pass is e2e-storybook (two runs at once clash).
  initialGlobals: { theme: "light", density: "comfortable", a11y: { manual: true } },
  parameters: {
    layout: "padded",
    a11y: { test: "error" },
    controls: { expanded: true },
  },
  decorators: [
    (Story, ctx) => {
      const dark = ctx.globals.theme === "dark";
      const compact = ctx.globals.density === "compact";
      useEffect(() => {
        document.documentElement.classList.toggle("dark", dark);
        if (compact) document.documentElement.dataset.density = "compact";
        else delete document.documentElement.dataset.density;
      }, [dark, compact]);
      return (
        <div className="min-h-svh bg-canvas p-4 text-ink">
          <Story />
        </div>
      );
    },
  ],
};

export default preview;
