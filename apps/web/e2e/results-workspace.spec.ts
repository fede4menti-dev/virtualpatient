// Results workspace layout (UI brief §8 item 5): run header with grade and actions, key metrics,
// alerts, chart with dose markers, body map, detail tabs and the "Why?" panel. Made-up data.
// Covers: REQ-100, REQ-086, REQ-082
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { fill, open } from "./fixtures/doctor";

async function run(page: Page, doses = 1) {
  await page.route("**/api/v1/patients**", (r) =>
    r.fulfill({ status: 404, json: {} }),
  );
  await open(page);
  await fill(page);
  if (doses > 1) {
    await page.getByLabel("Number of doses").fill(String(doses));
    await page.getByLabel("Time between doses (hours)").fill("6");
  }
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
}

test("the run header holds the grade, the snapshot and the actions", async ({
  page,
}) => {
  await run(page);
  const header = page.getByTestId("run-header");
  await expect(header.getByTestId("confidence-badge")).toHaveText("Grade D");
  await expect(
    header
      .getByTestId("doctor-actions")
      .getByRole("button", { name: "Download report (HTML)" }),
  ).toBeVisible();
  await expect(header.getByTestId("grade-reasons")).toContainText(
    "nobody has checked yet",
  );
  await expect(header).toContainText("simulated patients");
});

test("alerts say plainly that no safety checks exist yet, and show kidney flags", async ({
  page,
}) => {
  await run(page);
  const alerts = page.getByTestId("doctor-alerts");
  await expect(alerts.locator('[data-severity="info"]')).toContainText(
    "No safety checks for this drug yet",
  );
  await expect(alerts.locator('[data-severity="warning"]')).toContainText(
    "RANGE_NOT_STATED_IN_SOURCE",
  );
});

test("one dose marker per dose on the plasma chart", async ({ page }) => {
  await run(page, 3);
  const chart = page
    .getByRole("figure")
    .filter({ hasText: "plasma concentration" })
    .first();
  await expect(chart.getByTestId("dose-marker")).toHaveCount(3);
});

test("the banner shows the simulated patient, and details sit in tabs", async ({
  page,
}) => {
  await run(page);
  const banner = page.getByTestId("patient-banner");
  await expect(banner).toContainText("30");
  await expect(banner).toContainText("Allergies not recorded");
  await expect(banner).toContainText("Weight not recorded");
  await expect(
    page.getByRole("tab", { name: "Check against real patients" }),
  ).toHaveAttribute("aria-selected", "true");
  await page
    .getByRole("tab", { name: "Check against real patients" })
    .press("ArrowRight");
  await expect(
    page.getByRole("tab", { name: "How it was worked out" }),
  ).toBeFocused();
  await expect(page.getByTestId("doctor-working")).toContainText(
    "midazolam.fu",
  );
});

test("the focused result heading is not hidden under the sticky header", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await run(page);
  const heading = page.getByRole("heading", {
    level: 2,
    name: /what to expect/,
  });
  await expect(heading).toBeFocused();
  const headerBottom = await page
    .locator("header")
    .first()
    .evaluate((h) => h.getBoundingClientRect().bottom);
  const top = await heading.evaluate((h) => h.getBoundingClientRect().top);
  expect(top).toBeGreaterThanOrEqual(headerBottom);
  // ...and the result starts near the top of the screen, not below the form.
  expect(top).toBeLessThan(headerBottom + 120);
});

test("the context panel explains the grade and links to the working", async ({
  page,
}) => {
  // Wide enough for the panel to dock beside the body column rather than float over it.
  await page.setViewportSize({ width: 1800, height: 900 });
  await run(page);
  const why = page.getByTestId("context-panel").getByTestId("why-panel");
  await expect(why).toContainText("Grade D because of the 2 reasons");
  await expect(why).toContainText("Modelling assumptions used");
  await why
    .getByRole("button", { name: "Show every value and its source" })
    .click();
  await expect(page.getByTestId("doctor-working")).toBeVisible();
});

for (const scheme of ["light", "dark"] as const) {
  for (const density of ["comfortable", "compact"] as const) {
    test(`results workspace passes axe (${scheme}, ${density})`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme: scheme });
      await page.addInitScript(
        (d) => localStorage.setItem("vp-density", d),
        density,
      );
      await page.setViewportSize({ width: 1440, height: 900 });
      await run(page);
      const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
        .analyze();
      expect(results.violations).toEqual([]);
    });
  }
}
