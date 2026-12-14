// Covers: REQ-071, REQ-003, REQ-005, REQ-002
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { fakeResult, fill, open } from "./fixtures/doctor";
import { ismpProblems, visibleText } from "./fixtures/ismp";

const nav = (page: Page, name: string) =>
  page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name })
    .click();

/** Run once on Simulate, read the headline as the screen shows it, then open Reports. */
async function runThenReport(page: Page) {
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
  const onScreen = await page
    .getByTestId("doctor-headline")
    .locator(".vp-readout-value")
    .allTextContents();
  await nav(page, "Reports");
  await expect(page.getByTestId("report-sheet")).toBeVisible();
  return onScreen;
}

test("with nothing run, Reports says what is missing and links to Simulate", async ({
  page,
}) => {
  await page.goto("/reports");
  await expect(
    page.getByRole("heading", { level: 1, name: "Reports" }),
  ).toBeVisible();
  await expect(page.getByTestId("empty-state")).toContainText(
    "No result to report yet",
  );
  await page.getByRole("link", { name: "Go to Simulate" }).click();
  await expect(page).toHaveURL(/\/simulate$/);
});

test("the report repeats the screen's numbers exactly, with every required section", async ({
  page,
}) => {
  const onScreen = await runThenReport(page);
  const sheet = page.getByTestId("report-sheet");
  const results = sheet.getByTestId("report-results");
  for (const v of onScreen) await expect(results).toContainText(v);
  await expect(sheet.getByTestId("report-research")).toHaveText(
    "Research use only. Not validated for clinical use.",
  );
  await expect(sheet).toContainText(
    "Decision support only. Not a prescription.",
  );
  await expect(sheet.getByTestId("confidence-badge")).toContainText("Grade");
  await expect(
    sheet.getByTestId("report-grade-reasons").locator("li"),
  ).not.toHaveCount(0);
  await expect(sheet.getByTestId("report-patient")).toContainText(
    "Serum creatinine",
  );
  await expect(sheet.getByTestId("report-regimen")).toContainText("Dose");
  await expect(sheet.getByTestId("report-alerts")).toContainText(
    "RANGE_NOT_STATED_IN_SOURCE",
  );
  await expect(sheet.getByTestId("report-alerts")).toContainText(
    "No safety checks for this drug yet",
  );
  await expect(sheet.getByTestId("report-citations").locator("li")).toHaveCount(
    fakeResult().citations.length,
  );
  await expect(sheet.getByTestId("report-snapshot")).toContainText(
    fakeResult().snapshot.snapshot_id,
  );
});

test("every number and unit on the report follows the ISMP rules", async ({
  page,
}) => {
  await runThenReport(page);
  expect(ismpProblems(await visibleText(page))).toEqual([]);
});

test("paper size sets the preview width and the printed page size", async ({
  page,
}) => {
  await runThenReport(page);
  const sheet = page.getByTestId("report-sheet");
  const width = async () => (await sheet.boundingBox())!.width;
  const pageRule = () =>
    page
      .locator("style")
      .evaluateAll((els) => els.map((e) => e.textContent).join(" "));
  // 210 mm and 8.5 in at 96 px per inch.
  expect(Math.round(await width())).toBe(Math.round((210 / 25.4) * 96));
  expect(await pageRule()).toContain("@page { size: A4;");
  await page.getByRole("radio", { name: "US Letter" }).check();
  await expect(sheet).toHaveAttribute("data-paper", "letter");
  expect(Math.round(await width())).toBe(Math.round(8.5 * 96));
  expect(await pageRule()).toContain("@page { size: letter;");
});

test("printing shows the sheet only: no menu, banner, toolbar or footer", async ({
  page,
}) => {
  await runThenReport(page);
  await page.emulateMedia({ media: "print" });
  await expect(page.getByTestId("report-sheet")).toBeVisible();
  await expect(page.getByTestId("report-toolbar")).toBeHidden();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeHidden();
  await expect(page.locator(".vp-footer")).toBeHidden();
  await expect(
    page.locator('header[aria-label="Patient safety banner"]'),
  ).toBeHidden();
});

test("the sheet stays paper-white in dark mode", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await runThenReport(page);
  const bg = await page
    .getByTestId("report-sheet")
    .evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(bg).toBe("rgb(255, 255, 255)");
});

test("the results screen links to the printable report", async ({ page }) => {
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await page
    .getByTestId("doctor-actions")
    .getByRole("link", { name: "Print report" })
    .click();
  await expect(page.getByTestId("report-sheet")).toBeVisible();
});

for (const scheme of ["light", "dark"] as const) {
  for (const density of ["comfortable", "compact"] as const) {
    test(`Reports page passes axe (${scheme}, ${density})`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme: scheme });
      await page.addInitScript(
        (d) => localStorage.setItem("vp-density", d),
        density,
      );
      await runThenReport(page);
      const res = await new AxeBuilder({ page })
        .include("main")
        .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
        .analyze();
      expect(res.violations).toEqual([]);
    });
  }
}
