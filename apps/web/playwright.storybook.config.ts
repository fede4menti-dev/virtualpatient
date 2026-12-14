import { defineConfig } from "@playwright/test";

// Component library checks (brief §4, §10): axe in light, dark and compact, interaction tests and
// screenshot comparisons over the static Storybook build.
export default defineConfig({
  testDir: "e2e-storybook",
  timeout: 60_000,
  retries: 0,
  reporter: [["list"]],
  snapshotPathTemplate: "{testDir}/__screenshots__/{arg}{ext}",
  expect: { toHaveScreenshot: { maxDiffPixelRatio: 0.02, animations: "disabled" } },
  use: { baseURL: "http://localhost:6007", trace: "off", reducedMotion: "reduce", viewport: { width: 1280, height: 800 } },
  webServer: {
    command: "pnpm run build-storybook && pnpm exec vite preview --outDir storybook-static --port 6007 --strictPort",
    url: "http://localhost:6007/iframe.html",
    reuseExistingServer: false,
    timeout: 300_000,
  },
});
