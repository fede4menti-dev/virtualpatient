// Covers: REQ-086, REQ-050, REQ-051, REQ-080
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** A made-up response in the API's shape: a single IV bolus, arbitrary numbers. */
function fakeResponse() {
  const times = Array.from({ length: 25 }, (_, i) => i);
  const p50 = times.map((t) => 5 * Math.exp(-0.1 * t));
  return {
    times_unit: "h",
    times,
    concentration: {
      unit: "mg/L",
      p05: p50.map((c) => c * 0.7),
      p50,
      p95: p50.map((c) => c * 1.4),
    },
    band_precision: 0.05,
    probability_in_window: "61.0% (95% CI 56.7 to 65.1%, n=500)",
    probability_in_window_value: 0.61,
    probability_ci: [0.567, 0.651],
    window_definition:
      "share of simulated patients whose concentration stays in the window",
    grade: "D",
    grade_reasons: [
      {
        code: "DEMO_USER_PARAMETERS",
        message: "parameters typed by the user, not from the evidence base",
      },
      {
        code: "MODEL_NOT_VALIDATED",
        message: "no validated drug model is involved",
      },
    ],
    samples: 500,
    seed: 1,
    solver: "LSODA rtol=1e-06 atol=1e-08",
    worst_numerical_error: 3e-6,
    sensitivity: {
      metric:
        "AUC over the last dosing interval (linear-up / log-down trapezoid)",
      method: "Sobol indices",
      rows_per_matrix: 128,
      evaluations: 512,
      items: [
        {
          parameter: "Clearance",
          first_order: 1.007,
          first_order_ci: [0.756, 1.256],
          total: 1.0,
          total_ci: [0.847, 1.162],
        },
        {
          parameter: "Central volume",
          first_order: -0.0004,
          first_order_ci: [-0.017, 0.016],
          total: 0.008,
          total_ci: [0.004, 0.015],
        },
      ],
    },
    sensitivity_note: null as string | null,
  };
}

/** The doctor screen is the default tab since 2026-12-11; these tests cover the simple model. */
async function openSimple(page: Page) {
  await page.goto("/simulate");
  await page.getByRole("tab", { name: /Simple model/ }).click();
}

async function runExample(page: Page) {
  await openSimple(page);
  await page.getByRole("button", { name: "Fill in made-up example" }).click();
  await page.getByRole("button", { name: "Run simulation" }).click();
}

test("demo warning is always shown", async ({ page }) => {
  await openSimple(page);
  await expect(page.getByTestId("demo-warning")).toContainText("grade D");
});

test("no values are pre-filled except run settings", async ({ page }) => {
  await openSimple(page);
  await expect(page.getByLabel("Dose (mg)")).toHaveValue("");
  await expect(page.getByLabel("Clearance, median (L/h)")).toHaveValue("");
});

test("sends units with every number and shows grade, probability and chart", async ({
  page,
}) => {
  let sent: Record<string, unknown> | null = null;
  await page.route("**/api/v1/demo/simulate", async (route) => {
    sent = route.request().postDataJSON() as Record<string, unknown>;
    await route.fulfill({ json: fakeResponse() });
  });
  await runExample(page);
  await expect(page.getByTestId("grade-badge")).toHaveText(
    "Confidence grade D",
  );
  await expect(page.getByTestId("probability")).toHaveText(
    "61.0% (95% CI 56.7 to 65.1%, n=500)",
  );
  await expect(page.getByTestId("median-line")).toBeVisible();
  await expect(page.getByTestId("band-area")).toBeVisible();
  await expect(page.getByTestId("target-window")).toBeVisible();
  expect(sent).toMatchObject({
    route: "iv_bolus",
    dose: { value: 100, unit: "mg" },
    clearance: {
      median: { value: 2, unit: "L/h" },
      cv: { value: 0.3, unit: "dimensionless" },
    },
    target_lower: { unit: "mg/L" },
  });
});

test("oral route sends absorption rate and bioavailability as a fraction", async ({
  page,
}) => {
  let sent: Record<string, unknown> | null = null;
  await page.route("**/api/v1/demo/simulate", async (route) => {
    sent = route.request().postDataJSON() as Record<string, unknown>;
    await route.fulfill({ json: fakeResponse() });
  });
  await openSimple(page);
  await page.getByLabel("Oral (first-order absorption)").check();
  await page.getByRole("button", { name: "Fill in made-up example" }).click();
  await page.getByRole("button", { name: "Run simulation" }).click();
  await expect(page.getByTestId("demo-results")).toBeVisible();
  expect(sent).toMatchObject({
    route: "oral",
    absorption_rate: { median: { value: 1, unit: "1/h" } },
    bioavailability: { value: 0.8, unit: "dimensionless" },
  });
});

test("keyboard moves the crosshair and reads out all three percentiles", async ({
  page,
}) => {
  await page.route("**/api/v1/demo/simulate", (route) =>
    route.fulfill({ json: fakeResponse() }),
  );
  await runExample(page);
  await page.getByTestId("band-chart").focus();
  await page.keyboard.press("ArrowRight");
  const tip = page.getByTestId("chart-tooltip");
  await expect(tip).toContainText("0 h");
  await expect(tip).toContainText("95th: 7 mg/L");
  await expect(tip).toContainText("Median: 5 mg/L");
  await expect(tip).toContainText("5th: 3.5 mg/L");
});

test("table view holds the same numbers", async ({ page }) => {
  await page.route("**/api/v1/demo/simulate", (route) =>
    route.fulfill({ json: fakeResponse() }),
  );
  await runExample(page);
  await page.getByText("Show the numbers as a table").click();
  await expect(page.getByTestId("band-table").locator("tbody tr")).toHaveCount(
    25,
  );
});

test("server refusal is shown as it is, never as a result", async ({
  page,
}) => {
  await page.route("**/api/v1/demo/simulate", (route) =>
    route.fulfill({
      status: 422,
      json: { detail: "target_lower must be below target_upper" },
    }),
  );
  await runExample(page);
  await expect(page.getByRole("alert")).toContainText(
    "target_lower must be below target_upper",
  );
  await expect(page.getByTestId("demo-results")).toHaveCount(0);
});

test("missing input is named and nothing is sent", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/v1/demo/simulate", (route) => {
    calls++;
    return route.fulfill({ json: fakeResponse() });
  });
  await openSimple(page);
  await page.getByRole("button", { name: "Fill in made-up example" }).click();
  await page.getByLabel("Dose (mg)").fill("");
  // The browser's own required-field check stops the submit before our code runs.
  await page.getByRole("button", { name: "Run simulation" }).click();
  await expect(page.getByTestId("demo-results")).toHaveCount(0);
  expect(calls).toBe(0);
});

for (const scheme of ["light", "dark"] as const) {
  test(`results have no WCAG 2.2 AA violations (${scheme})`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.route("**/api/v1/demo/simulate", (route) =>
      route.fulfill({ json: fakeResponse() }),
    );
    await runExample(page);
    await expect(page.getByTestId("demo-results")).toBeVisible();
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

test("sensitivity panel names the top driver with its interval", async ({
  page,
}) => {
  await page.route("**/api/v1/demo/simulate", (route) =>
    route.fulfill({ json: fakeResponse() }),
  );
  await runExample(page);
  await expect(page.getByTestId("sensitivity-summary")).toContainText(
    "Clearance",
  );
  await expect(page.getByTestId("sensitivity-summary")).toContainText(
    "85% to 116%",
  );
  await expect(page.getByTestId("sensitivity-bar")).toHaveCount(2);
  await page.getByTestId("sensitivity-bar").nth(1).focus();
  await expect(page.getByTestId("sensitivity-tooltip")).toContainText(
    "Central volume",
  );
  await expect(page.getByTestId("sensitivity-tooltip")).toContainText(
    "Total: 0.8% (95% interval 0.4% to 1.5%)",
  );
  await expect(page.getByTestId("sensitivity-tooltip")).toContainText(
    "First-order (alone): 0%",
  );
});

test("a failed sensitivity analysis is said, not hidden", async ({ page }) => {
  const body = {
    ...fakeResponse(),
    sensitivity: null,
    sensitivity_note: "sensitivity analysis could not run: x",
  };
  await page.route("**/api/v1/demo/simulate", (route) =>
    route.fulfill({ json: body }),
  );
  await runExample(page);
  await expect(page.getByTestId("sensitivity-note")).toHaveText(
    "sensitivity analysis could not run: x",
  );
});
