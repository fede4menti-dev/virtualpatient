// Covers: REQ-001, REQ-003, REQ-004, REQ-005, REQ-080, REQ-082, REQ-086
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** Made-up responses in the API's shape. Arbitrary numbers, not real results. */
const DRUGS = [
  {
    id: "midazolam",
    name: "Midazolam",
    routes: ["iv_bolus"],
    blocked_routes: { oral: "Not available yet: ... so the oral route is blocked." },
  },
];

function fakeResult() {
  const times = Array.from({ length: 25 }, (_, i) => i);
  const p50 = times.map((t) => 30 * Math.exp(-0.3 * t));
  return {
    drug: "Midazolam",
    route: "iv_bolus",
    times_unit: "h",
    times,
    plasma: { unit: "ug/L", p05: p50.map((c) => c * 0.6), p50, p95: p50.map((c) => c * 1.6) },
    headline: [
      { name: "Plasma level 1 h after the last dose", unit: "ug/L", p05: 10, p50: 15, p95: 22, explanation: "x" },
      { name: "Plasma level 24 h after the last dose", unit: "ug/L", p05: 0, p50: 0.02, p95: 0.1, explanation: "x" },
      { name: "Total exposure (AUC 0 to 24 h)", unit: "ug*h/L", p05: 20, p50: 31, p95: 55, explanation: "x" },
    ],
    clearance_check: {
      unit: "L/h",
      predicted_p05: 18,
      predicted_p50: 31.7,
      predicted_p95: 47.5,
      observed_mean: 31,
      observed_sd: 9.9,
      observed_population: { n: "33", sex: "26 female, 7 male", age: "28 +/- 8 years (mean +/- SD)" },
      observed_source: "Kvitne 2023",
      note: "The model's average clearance comes from liver data.",
    },
    kidney: {
      egfr_ml_min_173: 102.8,
      body_surface_area_m2: 1.65,
      gfr_ml_min: 98,
      formula: "eGFR = ...",
      citation: "Inker 2021",
      flags: ["RANGE_NOT_STATED_IN_SOURCE: shown as extrapolated"],
      note: "Midazolam is cleared almost entirely by the liver.",
    },
    drug_values: [
      {
        key: "midazolam.fu",
        value: 0.024,
        unit: "dimensionless",
        source: "Björkman 2005",
        source_locator: "Methods",
        population: { age_group: "adult" },
        note: null,
        verified: false,
      },
    ],
    kp_used: [{ tissue: "gut", kp: 1.384, from_source_tissues: ["gi: intestines", "pancreas: spleen_pancreas"] }],
    variability: "Between-person spread: CV = 32%.",
    renal_note: "Renal excretion is below 0.1% of the dose.",
    peak_note: "No peak level is shown: in the first minutes after an IV bolus ...",
    assumptions: ["A-0025", "A-0026", "A-0027", "A-0028"],
    body_note: "Body: the reference female aged 30 y.",
    grade: "D",
    grade_reasons: [
      { code: "DRUG_MODEL_UNVERIFIED", message: "Midazolam model built from 20 draft records nobody has checked yet" },
      { code: "MODEL_NOT_VALIDATED", message: "checked against one study of healthy volunteers so far" },
    ],
    samples: 1000,
    seed: 1,
    detail: {
      derived: [{ name: "Hepatic blood flow", value: 97.3, unit: "L/h", formula: "Q_H = ..." }],
      solver: "LSODA rtol=1e-06 atol=1e-08",
      worst_numerical_error: 3.6e-7,
    },
  };
}

async function open(page: Page, sent: unknown[] = [], result: object | null = fakeResult()) {
  await page.route("**/api/v1/demo/clinician/drugs", (route) => route.fulfill({ json: DRUGS }));
  await page.route("**/api/v1/demo/clinician/simulate", async (route) => {
    sent.push(route.request().postDataJSON());
    await route.fulfill(result === null ? { status: 422, json: { detail: "BLOCKED: x" } } : { json: result });
  });
  await page.goto("/simulate");
}

async function fill(page: Page) {
  await page.getByRole("radio", { name: "Female", exact: true }).check();
  await page.getByLabel("Age (30 to 100) (years)").fill("30");
  await page.getByLabel("Serum creatinine (µmol/L)").fill("70");
  await page.getByLabel("Drug", { exact: true }).selectOption("midazolam");
  await page.getByRole("radio", { name: "Intravenous bolus" }).check();
  await page.getByLabel("Dose (mg)").fill("1");
  await page.getByRole("checkbox", { name: "None of these apply" }).check();
}

test("doctor screen is the default tab and warns about grade D", async ({ page }) => {
  await open(page);
  await expect(page.getByRole("tab", { name: "Doctor screen" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("doctor-warning")).toContainText("grade D");
});

test("nothing is pre-filled and no drug value is asked for", async ({ page }) => {
  await open(page);
  await expect(page.getByRole("radio", { name: "Female", exact: true })).not.toBeChecked();
  await expect(page.getByRole("radio", { name: "Male", exact: true })).not.toBeChecked();
  await expect(page.getByLabel("Age (30 to 100) (years)")).toHaveValue("");
  await expect(page.getByLabel("Serum creatinine (µmol/L)")).toHaveValue("");
  await expect(page.getByLabel("Dose (mg)")).toHaveValue("");
  await expect(page.getByRole("checkbox", { name: "None of these apply" })).not.toBeChecked();
  await expect(page.getByText(/partition|intrinsic clearance|unbound/i)).toHaveCount(0);
});

test("oral route shows why it is blocked", async ({ page }) => {
  await open(page);
  await page.getByLabel("Drug", { exact: true }).selectOption("midazolam");
  await expect(page.getByTestId("blocked-oral")).toContainText("oral route is blocked");
});

test("checklist must be answered before a run", async ({ page }) => {
  const sent: unknown[] = [];
  await open(page, sent);
  await fill(page);
  await page.getByRole("checkbox", { name: "None of these apply" }).uncheck();
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByRole("alert")).toContainText("Answer the checklist");
  expect(sent).toHaveLength(0);
});

test("time between doses appears only for repeated doses", async ({ page }) => {
  await open(page);
  await expect(page.getByLabel("Time between doses (hours)")).toHaveCount(0);
  await page.getByLabel("Number of doses").fill("3");
  await expect(page.getByLabel("Time between doses (hours)")).toBeVisible();
});

test("sends only patient and regimen values, with units", async ({ page }) => {
  const sent: Record<string, unknown>[] = [];
  await open(page, sent);
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
  expect(sent[0]).toEqual({
    sex: "female",
    age: { value: 30, unit: "year" },
    creatinine: { value: 70, unit: "umol/L" },
    exclusions: [],
    confirmed_none: true,
    drug: "midazolam",
    route: "iv_bolus",
    dose: { value: 1, unit: "mg" },
    number_of_doses: 1,
  });
});

test("results lead with ranges, the real-patient check and the working", async ({ page }) => {
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-grade")).toHaveText("Confidence grade D");
  const cards = page.getByTestId("doctor-headline").locator("> div");
  await expect(cards).toHaveCount(3);
  for (let i = 0; i < 3; i++) await expect(cards.nth(i)).toContainText("90% of simulated patients");
  await expect(page.getByTestId("doctor-check")).toContainText("31 ± 9.9 L/h");
  await expect(page.getByText("No peak level is shown")).toBeVisible();
  const working = page.getByTestId("doctor-working");
  await working.locator("summary").click();
  await expect(working).toContainText("midazolam.fu");
  await expect(working).toContainText("Björkman 2005");
  await expect(working).toContainText("gi: intestines");
});

test("a blocked case shows the server's reason", async ({ page }) => {
  await open(page, [], null);
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByRole("alert")).toContainText("BLOCKED");
});

test("old demo server is named when the doctor endpoints are missing", async ({ page }) => {
  await page.route("**/api/v1/demo/clinician/drugs", (route) => route.fulfill({ status: 404 }));
  await page.route("**/health", (route) => route.fulfill({ json: { status: "ok" } }));
  await page.goto("/simulate");
  await expect(page.getByRole("alert")).toContainText("older version without the doctor screen");
});

for (const scheme of ["light", "dark"] as const) {
  test(`doctor results pass axe (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await open(page);
    await fill(page);
    await page.getByRole("button", { name: "Simulate" }).click();
    await expect(page.getByTestId("doctor-results")).toBeVisible();
    await page.getByTestId("doctor-working").locator("summary").click();
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
    expect(results.violations).toEqual([]);
  });
}
