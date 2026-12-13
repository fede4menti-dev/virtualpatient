import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  timeout: 30_000,
  retries: 0,
  reporter: [["list"]],
  // Reduced motion by default so axe and screenshots see the settled page; the motion rules
  // are tested in their own context with motion on (e2e/ui-rules.spec.ts).
  use: { baseURL: "http://localhost:4173", trace: "off", reducedMotion: "reduce" },
  webServer: {
    command: "pnpm run build && pnpm run preview",
    url: "http://localhost:4173",
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
