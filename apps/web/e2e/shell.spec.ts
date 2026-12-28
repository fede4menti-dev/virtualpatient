// Covers: REQ-005, REQ-006, REQ-081, REQ-082, REQ-083
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { NAV } from "../src/routes";

const ROUTES = ["/", ...NAV.map((n) => n.path), "/no-such-page"];

for (const route of ROUTES) {
  test(`safety elements present on ${route}`, async ({ page }) => {
    await page.goto(route);
    await expect(page.getByTestId("decision-support-notice")).toHaveText(
      "Decision support only. Not a prescription.",
    );
    await expect(page.getByTestId("research-use-label")).toBeVisible();
    await expect(
      page.getByRole("banner", { name: "Application header" }),
    ).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  });

  for (const scheme of ["light", "dark"] as const) {
    test(`no WCAG 2.2 AA violations on ${route} (${scheme})`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme: scheme });
      await page.goto(route);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
        .analyze();
      expect(
        results.violations.map(
          (v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`,
        ),
      ).toEqual([]);
    });
  }
}

test("theme choice persists across reloads", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
});

test("watermark never blocks clicks", async ({ page }) => {
  await page.goto("/");
  await page
    .getByRole("link", { name: "Evidence", exact: true })
    .first()
    .click();
  await expect(page).toHaveURL(/\/evidence$/);
});

test("evidence page says plainly when the service is unavailable", async ({
  page,
}) => {
  await page.route("**/api/v1/evidence/records**", (r) =>
    r.fulfill({ status: 500 }),
  );
  await page.goto("/evidence");
  await expect(page.getByRole("alert")).toContainText(
    "The evidence library could not be loaded",
  );
  // Never the status code, and never the browser's own words
  // (docs/FAULT_LIST.md F-175).
  await expect(page.getByRole("alert")).not.toContainText("500");
  await expect(page.getByRole("alert")).not.toContainText("fetch");
});

test("no invented patient values in the banner", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("patient-banner-status")).toHaveText(
    "No patient loaded",
  );
});
