// Covers: REQ-101, REQ-102, REQ-105
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** A made-up answer in the endpoint's shape. The numbers are arbitrary, not a drug. */
function fakeRun() {
  const times = Array.from({ length: 25 }, (_, i) => i);
  const p50 = times.map((t) => (t === 0 ? 0 : 20 * Math.exp(-0.1 * t)));
  return {
    drug_id: "vancomycin",
    drug_name: "Vancomycin",
    model_note: "One compartment with first-order elimination.",
    population_note: "560 adults after neurosurgery.",
    sources: ["Wei 2022"],
    derived: [
      {
        quantity_name: "Kidney function this model is driven by",
        value: 108.6,
        unit: "mL/min",
        equation_id: "egfr_as_printed_wei_2022",
        formula: "eGFR = 144 x (Scr/a)^b x 0.993^Age",
        citation: "Wei X, et al. Front Pharmacol 2022;13:1005791",
        records: [
          {
            key: "egfr_as_printed_wei_2022.intercept",
            value: 144,
            unit: "mL/min",
            source: "Wei 2022",
            source_locator: "Equation 4",
            note: null,
            verified: false,
          },
        ],
        note: "Worked out as the paper prints it, not with the 2021 equation.",
      },
    ],
    parameters: [
      {
        metric_id: "clearance",
        label: "Clearance",
        unit: "L/h",
        p05: 5.4,
        p50: 7.6,
        p95: 10.8,
        explanation: "7.98 L/h x (108.6 mL/min / 115.2 mL/min)^0.8",
      },
      {
        metric_id: "central_volume",
        label: "Central volume",
        unit: "L",
        p05: 60.2,
        p50: 60.2,
        p95: 60.2,
        explanation: "60.2 L, fixed by the paper.",
      },
    ],
    metrics: [
      {
        metric_id: "auc_24",
        label: "AUC over 24 hours",
        unit: "mg*h/L",
        p05: 185,
        p50: 263,
        p95: 371,
        explanation: "The 24 hours from 72 h to 96 h after the first dose.",
      },
      {
        metric_id: "cmax_window",
        label: "Highest level in that stretch",
        unit: "mg/L",
        p05: 17.2,
        p50: 20,
        p95: 24.1,
        explanation: "The highest plasma level in the same stretch.",
      },
    ],
    targets: [
      {
        target_id: "auc24",
        label: "AUC over 24 hours",
        metric: "auc_24",
        unit: "mg*h/L",
        low: 400,
        high: 600,
        population:
          "adults with serious Gram-positive infection, from Rybak 2020",
        inside_probability: 0.022,
        inside_probability_low: 0.0146,
        inside_probability_high: 0.0331,
      },
    ],
    times_h: times,
    band: {
      unit: "mg/L",
      p05: p50.map((c) => c * 0.7),
      p50,
      p95: p50.map((c) => c * 1.4),
    },
    samples: 1000,
    seed: 1,
    grade: "D",
    grade_reasons: [
      {
        code: "UNVERIFIED_PARAMETERS",
        message: "all 16 model parameters come from draft records",
      },
      {
        code: "VOLUME_FIXED_FROM_ANOTHER_STUDY",
        message: "the central volume was fixed at 60.2 L from an earlier model",
      },
    ],
    domain_status: "in_domain",
    domain_reasons: [],
    values: [
      {
        key: "vancomycin.cl_typical",
        value: 7.98,
        unit: "L/h",
        source: "Wei 2022",
        source_locator: "Table 3",
        note: null,
        verified: false,
      },
    ],
    assumptions: ["A-0045", "A-0046"],
    disclaimer: "Decision support only. Not a prescription.",
  };
}

function fakeCatalogue() {
  return {
    drugs: [
      {
        drug_id: "vancomycin",
        name: "Vancomycin",
        routes: ["iv_infusion"],
        blocked_routes: {
          oral: "Vancomycin is almost not absorbed from the gut.",
          iv_bolus: "The study's doses were infused over an hour.",
        },
        population_note: "560 adults after neurosurgery in one hospital.",
        model_note: "One compartment, volume fixed from an earlier study.",
        needs_mannitol_answer: true,
        covariate_ranges: [
          {
            covariate: "age",
            label: "age",
            unit: "yr",
            low: 18,
            high: 89,
            source: "Wei 2022",
            source_locator: "Table 1",
          },
          {
            covariate: "weight",
            label: "body weight",
            unit: "kg",
            low: 37.5,
            high: 130,
            source: "Wei 2022",
            source_locator: "Table 1",
          },
          {
            covariate: "estimated_gfr",
            label: "estimated glomerular filtration rate",
            unit: "mL/min",
            low: 3.52,
            high: 244.48,
            source: "Wei 2022",
            source_locator: "Table 1",
          },
        ],
      },
    ],
    not_shipped: {
      "gentamicin, amikacin, tobramycin":
        "The models read are licensed CC BY-NC, which does not allow this project to redistribute their numbers.",
    },
  };
}

async function openTab(
  page: Page,
  catalogue: object = fakeCatalogue(),
  expectModel = true,
) {
  await page.route("**/api/v1/demo/poppk/drugs", (r) =>
    r.fulfill({ json: catalogue }),
  );
  await page.goto("/simulate?tab=published");
  if (expectModel) await expect(page.getByTestId("poppk-model")).toBeVisible();
}

async function runExample(
  page: Page,
  sent: unknown[] = [],
  body: object = fakeRun(),
  status = 200,
) {
  await page.route("**/api/v1/demo/poppk", async (route) => {
    sent.push(route.request().postDataJSON());
    await route.fulfill({ status, json: body });
  });
  await openTab(page);
  await page.getByRole("button", { name: "Fill in an example" }).click();
  await page.getByRole("button", { name: "Run this patient" }).click();
}

test("the tab says the numbers come from a study and that the result is grade D", async ({
  page,
}) => {
  await openTab(page);
  const note = page.getByTestId("poppk-note");
  await expect(note).toContainText("one published study");
  await expect(note).toContainText("grade D");
  await expect(page.getByTestId("poppk-model")).toContainText("Vancomycin");
});

test("nothing can be run until every answer the model needs is given", async ({
  page,
}) => {
  await openTab(page);
  const run = page.getByRole("button", { name: "Run this patient" });
  await expect(run).toBeDisabled();
  const missing = page.getByTestId("poppk-missing");
  await expect(missing).toContainText("sex");
  await expect(missing).toContainText("whether mannitol is given");
  await page.getByRole("button", { name: "Fill in an example" }).click();
  await expect(run).toBeEnabled();
});

test("mannitol has no default: neither answer is selected until one is chosen", async ({
  page,
}) => {
  // Covers: REQ-101
  await openTab(page);
  const yes = page.getByRole("radio", { name: "Yes" });
  const no = page.getByRole("radio", { name: "No" });
  await expect(yes).not.toBeChecked();
  await expect(no).not.toBeChecked();
  await yes.check();
  await expect(yes).toBeChecked();
});

test("the regimen says which route the model covers, and why the others are refused", async ({
  page,
}) => {
  await openTab(page);
  // "intravenous infusion", not "iv infusion": the screen swapped underscores for spaces
  // instead of using the app's route-name table, so it was the one place naming the route
  // that way. The old assertion described the fault (docs/FAULT_LIST.md F-239).
  await expect(
    page.getByText("This model covers intravenous infusion only."),
  ).toBeVisible();
  await page.getByText("Routes this model will not answer for").click();
  await expect(
    page.getByText("almost not absorbed from the gut"),
  ).toBeVisible();
});

test("the drugs that were left out say why, where a clinician would look for them", async ({
  page,
}) => {
  await openTab(page);
  await page.getByText(/Drugs that were read and left out/).click();
  await expect(page.getByText(/CC BY-NC/)).toBeVisible();
});

test("the model's own covariate range is shown under the box, with its source", async ({
  page,
}) => {
  // Covers: REQ-102
  await openTab(page);
  const hints = page.locator('li[data-kind="validity"]');
  await expect(hints.first()).toContainText("This model covers");
  await expect(hints.first()).toContainText("Wei 2022");
  await expect(
    page.getByText(/kidney function this model covers/i),
  ).toBeVisible();
});

test("a result shows every number with the spread around it, never alone", async ({
  page,
}) => {
  // Covers: REQ-101
  await runExample(page);
  const results = page.getByTestId("poppk-results");
  await expect(results).toContainText("263 mg·h/L");
  await expect(results).toContainText("185 to 371 mg·h/L");
  await expect(results).toContainText("7.6 L/h");
  await expect(results).toContainText("5.4 to 10.8 L/h");
});

test("the published target says whose it is and never becomes a dose", async ({
  page,
}) => {
  // Covers: REQ-101
  await runExample(page);
  const results = page.getByTestId("poppk-results");
  await expect(results).toContainText("400 to 600 mg·h/L");
  await expect(results).toContainText("Rybak 2020");
  await expect(results).toContainText("this app does not choose a dose");
  await expect(page.getByTestId("target-share")).toContainText(
    "share of simulated patients",
  );
});

test("a target measured over another stretch of time is shown without a share", async ({
  page,
}) => {
  // Covers: REQ-101
  const body = fakeRun();
  body.metrics[0]!.metric_id = "auc_interval";
  const target = body.targets[0] as Record<string, unknown>;
  target.inside_probability = null;
  target.inside_probability_low = null;
  target.inside_probability_high = null;
  await runExample(page, [], body);
  await expect(page.getByTestId("target-share")).toHaveCount(0);
  await expect(page.getByTestId("poppk-results")).toContainText(
    "not measured over the stretch of time this target describes",
  );
});

test("the grade reasons and assumptions are sentences, not codes", async ({
  page,
}) => {
  // Covers: REQ-105
  await runExample(page);
  const results = page.getByTestId("poppk-results");
  await expect(results).toContainText("the central volume was fixed at 60.2 L");
  await expect(results).toContainText("A-0045");
  await expect(results).toContainText("one compartment with first-order");
});

test("every parameter the run used can be read with its source", async ({
  page,
}) => {
  // Covers: REQ-101
  await runExample(page);
  await page.getByText(/Every number this model used/).click();
  await expect(page.getByText("vancomycin.cl_typical")).toBeVisible();
  await expect(page.getByRole("cell", { name: "7.98 L/h" })).toBeVisible();
});

test("a parameter's name is a link to its record in the evidence library", async ({
  page,
}) => {
  // Covers: REQ-023
  // Reading the key and typing it into another screen by hand is the kind of errand that
  // ends in nobody checking the number (docs/FAULT_LIST.md F-193).
  await runExample(page);
  await page.getByText(/Every number this model used/).click();
  const link = page.getByRole("link", { name: "vancomycin.cl_typical" });
  await expect(link).toHaveAttribute(
    "href",
    "/evidence?q=vancomycin.cl_typical",
  );
});

test("the request carries what was typed, in the units the server asks for", async ({
  page,
}) => {
  const sent: unknown[] = [];
  await runExample(page, sent);
  await expect(page.getByTestId("poppk-results")).toBeVisible();
  expect(sent).toHaveLength(1);
  const req = sent[0] as Record<string, unknown>;
  expect(req.drug_id).toBe("vancomycin");
  expect(req.mannitol_co_administered).toBe(false);
  expect(req.infusion_duration).toEqual({ value: 1, unit: "h" });
  expect(req.samples).toBe(1000);
});

test("a single dose sends no interval", async ({ page }) => {
  // Covers: REQ-101
  const sent: unknown[] = [];
  await page.route("**/api/v1/demo/poppk", async (route) => {
    sent.push(route.request().postDataJSON());
    await route.fulfill({ json: fakeRun() });
  });
  await openTab(page);
  await page.getByRole("button", { name: "Fill in an example" }).click();
  await page.getByLabel("Number of doses").fill("1");
  await expect(page.getByLabel("Time between doses")).toHaveCount(0);
  await page.getByRole("button", { name: "Run this patient" }).click();
  await expect(page.getByTestId("poppk-results")).toBeVisible();
  expect((sent[0] as Record<string, unknown>).interval).toBeUndefined();
});

test("a refusal from the server is shown as the sentence the server wrote", async ({
  page,
}) => {
  // Covers: REQ-105
  await runExample(
    page,
    [],
    {
      detail:
        "Vancomycin: this patient's age is 95 years, outside the 18 to 89 years of the patients this model was built from.",
    },
    422,
  );
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("95 years");
  await expect(alert).not.toContainText("Traceback");
});

test("an unreachable server says what to do about it", async ({ page }) => {
  await page.route("**/api/v1/demo/poppk", (route) => route.abort("failed"));
  await page.route("**/health", (route) => route.abort("failed"));
  await openTab(page);
  await page.getByRole("button", { name: "Fill in an example" }).click();
  await page.getByRole("button", { name: "Run this patient" }).click();
  await expect(page.getByRole("alert")).toContainText("could not be reached");
});

test("a server without this endpoint is told apart from a server that is down", async ({
  page,
}) => {
  await page.route("**/api/v1/demo/poppk", (route) =>
    route.fulfill({ status: 404, json: { detail: "Not Found" } }),
  );
  await page.route("**/health", (route) =>
    route.fulfill({ json: { status: "ok" } }),
  );
  await openTab(page);
  await page.getByRole("button", { name: "Fill in an example" }).click();
  await page.getByRole("button", { name: "Run this patient" }).click();
  await expect(page.getByRole("alert")).toContainText("older version");
});

test("a server with no models loaded says so instead of showing an empty form", async ({
  page,
}) => {
  await openTab(page, { drugs: [], not_shipped: {} }, false);
  await expect(page.getByRole("alert")).toContainText(
    "no published drug models loaded",
  );
});

test("changing an input after a run marks the result as stale", async ({
  page,
}) => {
  await runExample(page);
  await expect(page.getByTestId("poppk-results")).toBeVisible();
  await page.getByLabel("Dose", { exact: false }).first().fill("1500");
  await expect(page.getByTestId("stale-result")).toContainText(
    "from the previous inputs",
  );
});

for (const scheme of ["light", "dark"] as const) {
  test(`the published-model result passes axe (${scheme})`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await runExample(page);
    await expect(page.getByTestId("poppk-results")).toBeVisible();
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(results.violations).toEqual([]);
  });
}

test("the whole screen works on a phone without sideways scrolling", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await runExample(page);
  await expect(page.getByTestId("poppk-results")).toBeVisible();
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});
