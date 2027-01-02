// Covers: REQ-071, REQ-003, REQ-005, REQ-002
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { fakeResult, fakeTdmResult, fill, open } from "./fixtures/doctor";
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

/** A result on screen without a real run, then the Reports page. */
async function seedRun(page: Page) {
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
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
    page.locator('header[aria-label="Application header"]'),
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

test("the download button is held while the file is being made", async ({
  page,
}) => {
  // Covers: REQ-098
  // Each press started another server run of the same simulation and nothing said a run was
  // under way (F-138).
  await seedRun(page);
  let answered = 0;
  await page.route("**/api/v1/demo/clinician/report**", async (r) => {
    answered += 1;
    await new Promise((done) => setTimeout(done, 1200));
    await r.fulfill({
      status: 200,
      headers: {
        "content-type": "text/html",
        "content-disposition": 'attachment; filename="r.html"',
      },
      body: "<!doctype html><title>r</title>",
    });
  });
  await nav(page, "Reports");
  const button = page.getByRole("button", {
    name: /Download the server's HTML report|Preparing the file/,
  });
  await button.click();
  await expect(button).toBeDisabled();
  await expect(button).toContainText("Preparing the file");
  // Further presses while it works change nothing.
  await button.click({ force: true });
  await button.click({ force: true });
  await expect(button).toBeEnabled({ timeout: 15_000 });
  expect(answered).toBe(1);
});

test("a report that cannot be made is an alert, not a status line", async ({
  page,
}) => {
  // Covers: REQ-098
  await seedRun(page);
  await page.route("**/api/v1/demo/clinician/report**", (r) =>
    r.fulfill({ status: 500, json: { detail: "no" } }),
  );
  await nav(page, "Reports");
  await page
    .getByRole("button", { name: "Download the server's HTML report" })
    .click();
  await expect(page.getByRole("alert")).toContainText(
    "Could not make the file",
  );
});

test("a report of a run with measured levels says which table is which", async ({
  page,
}) => {
  // Covers: REQ-089
  //
  // The report led with the population prediction under a bare "Results" heading, so a reader
  // took the first table as the answer and stopped; and the measured concentrations, the input
  // the whole update rests on, appeared nowhere, so the sheet could not be checked against the
  // lab report it came from (docs/FAULT_LIST.md F-241).
  await open(page, [], fakeTdmResult());
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
  await nav(page, "Reports");
  await expect(page.getByTestId("report-sheet")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Results before the measured levels" }),
  ).toBeVisible();
  await expect(page.getByTestId("report-results")).toBeVisible();
  const measured = page.getByTestId("report-tdm").getByText(/^Measured:/);
  await expect(measured).toBeVisible();
  await expect(measured).toContainText("12 mcg/L at 2 h after the first dose");
  await expect(measured).toContainText("4 mcg/L at 6 h after the first dose");
});

test("a report with no measured levels keeps the plain heading", async ({
  page,
}) => {
  // Covers: REQ-089
  await runThenReport(page);
  await expect(
    page.getByRole("heading", { name: "Results", exact: true }),
  ).toBeVisible();
  await expect(page.getByTestId("report-tdm")).toHaveCount(0);
});
