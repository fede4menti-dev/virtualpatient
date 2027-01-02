// Covers: REQ-060, REQ-062, REQ-002, REQ-061
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** Made-up drug list in the server's shape: one IV-only drug with oral blocked. */
const DRUGS = [
  {
    id: "drug_x",
    name: "Drug X",
    routes: ["iv_bolus", "iv_infusion"],
    blocked_routes: {
      oral: "Not available yet: absorption values are not in the knowledge base.",
    },
  },
];

/** The same in the published-model catalogue's shape: a second engine, a second drug. */
const PUBLISHED = {
  drugs: [
    {
      drug_id: "drug_y",
      name: "Drug Y",
      routes: ["iv_infusion"],
      blocked_routes: {
        oral: "Almost none of it is absorbed from the gut.",
      },
      population_note: "560 adults in one hospital.",
      model_note: "One compartment, volume fixed from an earlier study.",
      needs_mannitol_answer: true,
      covariate_ranges: [],
    },
  ],
  not_shipped: {},
};

async function mock(
  page: Page,
  body: object | null = DRUGS,
  published: object | null = PUBLISHED,
) {
  // 404 is what a server with no observed data really answers, and it is what this harness
  // must answer too: left unrouted, the preview server's SPA fallback returns HTML with a
  // 200, which the page reads as a comparison that failed to load.
  await page.route("**/api/v1/demo/validation", (r) =>
    r.fulfill({ status: 404, json: { detail: "Not Found" } }),
  );
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    body === null
      ? r.fulfill({ status: 502, body: "bad gateway" })
      : r.fulfill({ json: body }),
  );
  await page.route("**/api/v1/demo/poppk/drugs", (r) =>
    published === null
      ? r.fulfill({ status: 404, json: { detail: "Not Found" } })
      : r.fulfill({ json: published }),
  );
}

test("every model the app can run is listed, whichever engine runs it", async ({
  page,
}) => {
  // Covers: REQ-060
  // The page listed only the whole-body engine's drugs, so a reader was told the app had
  // one model when it had two (docs/FAULT_LIST.md F-194).
  await mock(page);
  await page.goto("/validate");
  const rows = page.getByTestId("validation-drugs").locator("tbody tr");
  await expect(rows).toHaveCount(2);
  await expect(page.locator('[data-drug="drug_x"]')).toContainText(
    "Whole-body physiology",
  );
  await expect(page.locator('[data-drug="drug_y"]')).toContainText(
    "Published population model",
  );
  // Neither is validated, and the page must not imply either is.
  await expect(page.getByTestId("validation-drugs")).not.toContainText(
    "Validated",
  );
});

test("a published model's routes appear in the coverage matrix with its reasons", async ({
  page,
}) => {
  // Covers: REQ-060
  await mock(page);
  await page.goto("/validate");
  await expect(page.getByTestId("validation-coverage")).toContainText("Drug Y");
  await expect(page.getByText(/Almost none of it is absorbed/)).toBeVisible();
});

test("a server without the published-model endpoint still lists what it has", async ({
  page,
}) => {
  // Covers: REQ-060
  await mock(page, DRUGS, null);
  await page.goto("/validate");
  const rows = page.getByTestId("validation-drugs").locator("tbody tr");
  await expect(rows).toHaveCount(1);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("says no drug model is validated, and never shows one as validated", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/validate");
  await expect(
    page.getByRole("heading", { level: 1, name: "Validation" }),
  ).toBeVisible();
  const none = page.getByTestId("validation-none");
  await expect(none).toHaveAttribute("role", "status");
  await expect(none).toContainText("No drug model is validated yet");
  const row = page
    .getByTestId("validation-drugs")
    .locator("tr[data-drug=drug_x]");
  await expect(row).toContainText("Drug X");
  await expect(row.getByTestId("validation-status")).toHaveText(
    "Not validated",
  );
  await expect(row).toContainText("None yet");
  await expect(page.getByTestId("validation-drugs")).not.toContainText(
    /\bValidated\b/,
  );
});

test("the one published comparison is stated, and is not sold as a validation", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/validate");
  const one = page.getByTestId("one-comparison");
  // The numbers, so a changed model cannot quietly leave an old figure on the page.
  await expect(one).toContainText("Mepolizumab");
  await expect(one).toContainText("0.204");
  await expect(one).toContainText("0.14");
  await expect(one).toContainText("1.46");
  // And the limits of it, which matter more than the numbers.
  await expect(one).toContainText("not a validation set");
  await expect(one).toContainText("no drug is marked validated");
  await expect(one).toContainText("nothing here is a measured blood level");
  // The page-level caution must still come first and still say what it said.
  await expect(page.getByTestId("validation-none")).toContainText(
    "No drug model is validated yet",
  );
});

test("acceptance rules are shown with their numbers and formulas", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/validate");
  const rules = page.getByTestId("validation-rules");
  await expect(rules).toContainText(
    "at least 90% of its predictions are within 2-fold",
  );
  await expect(
    rules.getByRole("math", { name: /^log base ten of GMFE equals/ }),
  ).toBeVisible();
  await expect(rules).toContainText("1.25-fold and 1.5-fold are reported too");
  await expect(rules).toContainText("more than 10% worse");
});

test("coverage shows simulated routes as untested and blocked routes with the reason", async ({
  page,
}) => {
  // One engine only, so each route appears in exactly one row and the cell can be named.
  await mock(page, DRUGS, null);
  await page.goto("/validate");
  const cov = page.getByTestId("validation-coverage");
  await expect(cov.getByRole("columnheader")).toHaveText([
    "Drug",
    "Intravenous bolus",
    "Intravenous infusion",
    "By mouth",
  ]);
  await expect(cov.locator("td[data-route=iv_bolus]")).toHaveAttribute(
    "data-coverage",
    "untested",
  );
  await expect(cov.locator("td[data-route=iv_bolus]")).toHaveText(
    "Simulated, not validated",
  );
  const oral = cov.locator("td[data-route=oral]");
  await expect(oral).toHaveAttribute("data-coverage", "blocked");
  await expect(oral).toContainText("Blocked");
  await expect(page.getByTestId("coverage-notes")).toContainText(
    "absorption values are not in the knowledge base",
  );
});

test("predicted against observed shows an empty state, not a chart with invented points", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/validate");
  await expect(page.getByTestId("pred-obs")).toHaveCount(0);
  const empty = page.getByTestId("empty-state");
  await expect(empty).toContainText("no observed data loaded");
  await empty.getByRole("link", { name: "Open the Doctor screen" }).click();
  await expect(page).toHaveURL(/\/simulate$/);
});

test("a drug list that fails to load is an alert with the reason; the rules still show", async ({
  page,
}) => {
  // Both engines unreachable. One of the two answering is not a failure: the page reports
  // on the models it could read (F-194), which the test above this one covers.
  await mock(page, null, null);
  await page.goto("/validate");
  await expect(page.getByRole("alert")).toContainText(
    "Could not load the drug models",
  );
  await expect(page.getByTestId("validation-rules")).toBeVisible();
  await expect(page.getByTestId("validation-drugs")).toHaveCount(0);
});

for (const scheme of ["light", "dark"] as const) {
  for (const density of ["comfortable", "compact"] as const) {
    test(`Validation page passes axe (${scheme}, ${density})`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme: scheme });
      await page.addInitScript(
        (d) => localStorage.setItem("vp-density", d),
        density,
      );
      await mock(page);
      await page.goto("/validate");
      await expect(page.getByTestId("validation-coverage")).toBeVisible();
      const res = await new AxeBuilder({ page })
        .include("main")
        .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
        .analyze();
      expect(res.violations).toEqual([]);
    });
  }
}

test("one right edge for the tables, footnotes for the long reasons", async ({
  page,
}) => {
  // Covers: REQ-061
  // Four right edges in one scroll, a five-line cell that made a row 130 px tall, the GMFE
  // formula set as monospace code, and no picture of the page's own subject (F-094).
  await mock(page);
  await page.goto("/validate");
  await expect(page.getByTestId("validation-drugs")).toBeVisible();

  const edges = await page.evaluate(() =>
    ["validation-drugs", "validation-coverage"].map((id) =>
      Math.round(
        document.querySelector(`[data-testid="${id}"]`)!.getBoundingClientRect()
          .right,
      ),
    ),
  );
  expect(new Set(edges).size).toBe(1);

  // The reason a route is blocked is read under the table, not inside a cell.
  const notes = page.getByTestId("coverage-notes");
  await expect(notes).toContainText(
    "absorption values are not in the knowledge base",
  );
  const tallest = await page.evaluate(() =>
    Math.max(
      ...[
        ...document.querySelectorAll(
          '[data-testid="validation-coverage"] tbody tr',
        ),
      ].map((r) => r.getBoundingClientRect().height),
    ),
  );
  expect(tallest).toBeLessThan(70);

  // Formulas are mathematics, not code; and the empty plot shows its axes.
  await expect(page.locator("code.font-mono")).toHaveCount(0);
  await expect(page.getByRole("math").first()).toHaveAttribute(
    "aria-label",
    /fold error equals predicted divided by observed/,
  );
  await expect(page.getByTestId("pvo-axes")).toBeVisible();
});

/**
 * A made-up comparison in the endpoint's shape. The numbers are invented, as everything in
 * this harness is; what is being tested is that the page reports what it is given, including
 * the parts a reader could be harmed by not seeing.
 */
const COMPARISON = {
  drug: "drug_x",
  measure: "AUC extrapolated to infinity",
  reference_body:
    "Female, 30 years, creatinine 70 umol/L. Predicted plasma clearance 30.0 L/h.",
  groups: [
    {
      route_group: "intravenous",
      routes: ["iv_bolus", "iv_infusion"],
      arms: [
        {
          arm_id: "one_1990_iv",
          study: "One 1990",
          route: "iv_bolus",
          dose_mg: 5,
          n_subjects: 8,
          matrix: "plasma",
          observed: 200,
          predicted: 170,
          unit: "ug*h/L",
          ratio: 0.85,
          fold: 1.18,
          within_two_fold: true,
          converted: false,
          note: "A made-up arm.",
        },
        {
          arm_id: "two_1995_iv",
          study: "Two 1995",
          route: "iv_bolus",
          dose_mg: 10,
          n_subjects: 12,
          matrix: "whole_blood",
          observed: 400,
          predicted: 150,
          unit: "ug*h/L",
          ratio: 0.375,
          fold: 2.67,
          within_two_fold: false,
          converted: true,
          note: "A made-up arm that misses.",
        },
      ],
      gmfe: 1.7,
      baseline_gmfe: 1.7,
      fraction_within_two_fold: 0.5,
      accepted: false,
      bias: "low",
      bands: { "1.25": 0.5, "1.5": 0.5, "2": 0.5 },
      verdict:
        "The intravenous route does NOT meet the acceptance rule: only 50% of predictions " +
        "are within 2-fold against the 90% required.",
    },
    {
      route_group: "oral",
      routes: ["oral"],
      arms: [
        {
          arm_id: "three_2001_oral",
          study: "Three 2001",
          route: "oral",
          dose_mg: 10,
          n_subjects: 9,
          matrix: "plasma",
          observed: 180,
          predicted: 120,
          unit: "ug*h/L",
          ratio: 0.667,
          fold: 1.5,
          within_two_fold: true,
          converted: false,
          note: "A made-up oral arm.",
        },
      ],
      gmfe: 1.5,
      baseline_gmfe: 1.5,
      fraction_within_two_fold: 1,
      accepted: true,
      bias: "low",
      bands: { "1.25": 0, "1.5": 1, "2": 1 },
      verdict:
        "The oral route meets the acceptance rule: 100% of predictions are within 2-fold.",
    },
  ],
  arms: [
    {
      arm_id: "one_1990_iv",
      study: "One 1990",
      route: "iv_bolus",
      dose_mg: 5,
      n_subjects: 8,
      matrix: "plasma",
      observed: 200,
      predicted: 170,
      unit: "ug*h/L",
      ratio: 0.85,
      fold: 1.18,
      within_two_fold: true,
      converted: false,
      note: "A made-up arm.",
    },
    {
      arm_id: "two_1995_iv",
      study: "Two 1995",
      route: "iv_bolus",
      dose_mg: 10,
      n_subjects: 12,
      matrix: "whole_blood",
      observed: 400,
      predicted: 150,
      unit: "ug*h/L",
      ratio: 0.375,
      fold: 2.67,
      within_two_fold: false,
      converted: true,
      note: "A made-up arm that misses.",
    },
    {
      arm_id: "three_2001_oral",
      study: "Three 2001",
      route: "oral",
      dose_mg: 10,
      n_subjects: 9,
      matrix: "plasma",
      observed: 180,
      predicted: 120,
      unit: "ug*h/L",
      ratio: 0.667,
      fold: 1.5,
      within_two_fold: true,
      converted: false,
      note: "A made-up oral arm.",
    },
  ],
  gmfe: 1.7,
  baseline_gmfe: 1.7,
  fraction_within_two_fold: 0.5,
  accepted: false,
  bias: "low",
  bands: { "1.25": 0.5, "1.5": 0.5, "2": 0.5 },
  between_study_spread: 1.4,
  acceptance: {
    two_fold: 2,
    fraction_within_two_fold: 0.9,
    gmfe_regression_tolerance: 0.1,
  },
  caveats: [
    "Two arms of one drug is not a validation set.",
    "The bodies are not the subjects.",
  ],
  excluded: [
    "A made-up arm reported as a geometric mean, which the others are not.",
  ],
};

async function withComparison(page: Page, body: object | null = COMPARISON) {
  await mock(page);
  await page.route("**/api/v1/demo/validation", (r) =>
    body === null
      ? r.fulfill({ status: 404, json: { detail: "Not Found" } })
      : r.fulfill({ json: body }),
  );
}

test("the comparison shows one row and one point per study arm", async ({
  page,
}) => {
  // Covers: REQ-060
  await withComparison(page);
  await page.goto("/validate");
  const rows = page.getByTestId("pvo-table-intravenous").locator("tbody tr");
  await expect(rows).toHaveCount(2);
  await expect(rows.first()).toContainText("One 1990");
  await expect(
    page.getByTestId("pvo-table-oral").locator("tbody tr"),
  ).toHaveCount(1);
  // Each chart named, not .first(): both charts used to carry the same test id, so this read
  // as "the first one on the page" and said nothing about which route it meant (F-230).
  await expect(
    page.getByTestId("pvo-axes-intravenous").locator("[data-arm]"),
  ).toHaveCount(2);
  await expect(
    page.getByTestId("pvo-axes-oral").locator("[data-arm]"),
  ).toHaveCount(1);
});

test("each route is judged on its own, and a failing one is marked", async ({
  page,
}) => {
  // Covers: REQ-060, REQ-002
  // SPEC 7.3 and 10 make accuracy per route. The fixture deliberately has the INTRAVENOUS
  // group failing and the oral one passing, which is the opposite of the real midazolam
  // result, so this cannot pass by the page assuming which route is the weak one.
  await withComparison(page);
  await page.goto("/validate");
  await expect(page.getByTestId("pvo-badge-intravenous")).toContainText(
    "Does not meet the rule",
  );
  await expect(page.getByTestId("pvo-badge-oral")).toContainText(
    "Meets the rule",
  );
  await expect(page.getByTestId("pvo-verdict-intravenous")).toContainText(
    "does NOT meet the acceptance rule",
  );
  await expect(page.getByTestId("pvo-per-route")).toContainText(
    "Each route is judged on its own",
  );
});

test("an arm outside 2-fold is marked in the table and on the plot", async ({
  page,
}) => {
  // Covers: REQ-060, REQ-002
  // A miss that looks like a hit is the worst thing this page could do.
  await withComparison(page);
  await page.goto("/validate");
  await expect(page.locator('[data-arm="two_1995_iv"]').first()).toContainText(
    "outside",
  );
  await expect(
    page.locator('[data-arm="one_1990_iv"]').first(),
  ).not.toContainText("outside");
});

test("the direction of the error is reported, not only its size", async ({
  page,
}) => {
  // Covers: REQ-003
  // GMFE takes absolute values, so a run of predictions all low scores the same as a
  // scattered one. For exposure those are not the same finding.
  await withComparison(page);
  await page.goto("/validate");
  const metrics = page.getByTestId("pvo-metrics-intravenous");
  await expect(metrics).toContainText("Direction of the error");
  await expect(metrics).toContainText("All low");
});

test("the GMFE is shown beside the baseline the build is held to", async ({
  page,
}) => {
  // Covers: REQ-061
  await withComparison(page);
  await page.goto("/validate");
  const metrics = page.getByTestId("pvo-metrics-intravenous");
  await expect(metrics).toContainText("1.7");
  await expect(metrics).toContainText("stored baseline");
});

test("a study that did not measure plasma says so, and says it was converted", async ({
  page,
}) => {
  // Covers: REQ-060
  await withComparison(page);
  await page.goto("/validate");
  await expect(page.locator('[data-arm="two_1995_iv"]').first()).toContainText(
    "Whole blood",
  );
  await expect(page.getByTestId("pvo-matrix")).toContainText("converted");
});

test("what the comparison is not, and what was left out, are both on the page", async ({
  page,
}) => {
  // Covers: REQ-002
  await withComparison(page);
  await page.goto("/validate");
  const caveats = page.getByTestId("pvo-caveats");
  await expect(caveats).toContainText("What this comparison is not");
  await caveats.getByRole("group").or(caveats).click();
  await expect(caveats).toContainText("not a validation set");
  const excluded = page.getByTestId("pvo-excluded");
  await excluded.click();
  await expect(excluded).toContainText("geometric mean");
});

test("no drug is ever shown as validated, however well it did", async ({
  page,
}) => {
  // Covers: REQ-002
  // Passing every arm must not become a claim of validation: the set is too small.
  await withComparison(page, {
    ...COMPARISON,
    accepted: true,
    fraction_within_two_fold: 1,
  });
  await page.goto("/validate");
  await expect(page.getByTestId("validation-none")).toContainText(
    "No drug model is validated yet",
  );
  await expect(page.getByTestId("validation-drugs")).not.toContainText(
    "Validated",
  );
});

test("a server with no observed data says so instead of showing an empty chart", async ({
  page,
}) => {
  // Covers: REQ-060
  await withComparison(page, null);
  await page.goto("/validate");
  await expect(page.getByTestId("pvo-compared")).toHaveCount(0);
  await expect(page.getByTestId("pvo-axes")).toBeVisible();
  await expect(page.getByText("no observed data loaded")).toBeVisible();
});

test("a comparison that fails to load is an alert, not a silent blank", async ({
  page,
}) => {
  // Covers: REQ-060, REQ-002
  await mock(page);
  await page.route("**/api/v1/demo/validation", (r) =>
    r.fulfill({ status: 500, body: "boom" }),
  );
  await page.goto("/validate");
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("Could not load the comparison");
  await expect(alert).toContainText("should be read as a validation result");
});

for (const scheme of ["light", "dark"] as const) {
  test(`the comparison passes axe (${scheme})`, async ({ page }) => {
    // Covers: REQ-080
    await page.emulateMedia({ colorScheme: scheme });
    await withComparison(page);
    await page.goto("/validate");
    await expect(page.getByTestId("pvo-compared")).toBeVisible();
    const scan = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(scan.violations).toEqual([]);
  });
}
