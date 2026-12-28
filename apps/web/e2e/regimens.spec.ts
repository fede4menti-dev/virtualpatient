// Covers: REQ-085, REQ-042
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** API-shaped response, arbitrary numbers. */
/** The static calculator sits in a fold under the Regimen Builder. */
async function openCalculator(page: Page) {
  await page.goto("/regimens");
  await page.getByTestId("static-calculator").locator("summary").click();
}

const RESULT = {
  auc_ratio: 2.84,
  summary:
    "The victim drug's AUC is predicted to rise: ratio 2.84 (with / without the perpetrator).",
  factors: [
    {
      mechanism: "reversible",
      site: "liver",
      symbol: "A",
      value: 0.333,
      given: true,
    },
    {
      mechanism: "time_dependent",
      site: "liver",
      symbol: "B",
      value: 1,
      given: false,
    },
    {
      mechanism: "induction",
      site: "liver",
      symbol: "C",
      value: 1,
      given: false,
    },
    {
      mechanism: "reversible",
      site: "gut",
      symbol: "A",
      value: 0.0909,
      given: true,
    },
    {
      mechanism: "time_dependent",
      site: "gut",
      symbol: "B",
      value: 1,
      given: false,
    },
    {
      mechanism: "induction",
      site: "gut",
      symbol: "C",
      value: 1,
      given: false,
    },
  ],
  liver_product: 0.333,
  gut_product: 0.0909,
  formula: "AUCR = ...",
  citation: "Fahmi OA et al. 2009",
  grade: "D",
  grade_reasons: [
    { code: "DEMO_USER_PARAMETERS", message: "parameters typed by the user" },
  ],
};

test("nothing pre-filled and no mechanism chosen", async ({ page }) => {
  await openCalculator(page);
  await expect(page.getByTestId("ddi-warning")).toContainText("grade D");
  await expect(page.getByLabel(/^fm/)).toHaveValue("");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(page.getByRole("alert")).toHaveText(
    "Choose at least one mechanism.",
  );
});

test("sends fractions and units, shows ratio, factors and grade", async ({
  page,
}) => {
  let sent: Record<string, unknown> | null = null;
  await page.route("**/api/v1/demo/ddi/static", async (route) => {
    sent = route.request().postDataJSON() as Record<string, unknown>;
    await route.fulfill({ json: RESULT });
  });
  await openCalculator(page);
  await page.getByRole("button", { name: "Fill in made-up example" }).click();
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(page.getByTestId("ddi-aucr")).toHaveText("2.84");
  await expect(page.getByTestId("ddi-factors")).toContainText("1 (not given)");
  expect(sent).toEqual({
    fm: { value: 0.9, unit: "dimensionless" },
    fg: { value: 0.5, unit: "dimensionless" },
    inhibitor_liver: { value: 2, unit: "umol/L" },
    inhibitor_gut: { value: 10, unit: "umol/L" },
    reversible: { ki: { value: 1, unit: "umol/L" } },
  });
});

test("a missing value is named, never filled in", async ({ page }) => {
  await openCalculator(page);
  await page.getByLabel("Reversible inhibition").check();
  await page.getByLabel(/^fm/).fill("90");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(page.getByRole("alert")).toHaveText("Fg is missing.");
});

for (const mode of ["light", "dark"] as const) {
  test(`result has no WCAG 2.2 AA violations (${mode})`, async ({ page }) => {
    await page.route("**/api/v1/demo/ddi/static", (route) =>
      route.fulfill({ json: RESULT }),
    );
    await openCalculator(page);
    if (mode === "dark")
      await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.getByRole("button", { name: "Fill in made-up example" }).click();
    await page.getByRole("button", { name: "Calculate" }).click();
    await expect(page.getByTestId("ddi-result")).toBeVisible();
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
