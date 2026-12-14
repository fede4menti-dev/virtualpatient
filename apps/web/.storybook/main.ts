import { defineMain } from "@storybook/react-vite/node";

// Component library (brief §4): every state of every component in light and dark.
export default defineMain({
  framework: "@storybook/react-vite",
  stories: ["../src/**/*.stories.@(ts|tsx)"],
  addons: ["@storybook/addon-a11y"],
  core: { disableTelemetry: true },
});
