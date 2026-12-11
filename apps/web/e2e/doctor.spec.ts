// Covers: REQ-001, REQ-003, REQ-004, REQ-005, REQ-014, REQ-041, REQ-047, REQ-071, REQ-072, REQ-080, REQ-082, REQ-086
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** Made-up responses in the API's shape. Arbitrary numbers, not real results. */
const DRUGS = [
  {
    id: "midazolam",
    name: "Midazolam",
    routes: ["iv_bolus", "iv_infusion"],
    blocked_routes: { oral: "Not available yet: ... so the oral route is blocked." },
  },
];

const ROUTES = [
  { id: "iv_bolus", name: "Intravenous bolus", status: "modelled", detail: "x", assumptions: ["A-0028"] },
  { id: "inhaled", name: "Inhaled", status: "not_modelled", detail: "x", assumptions: [] },
  { id: "rectal", name: "Rectal", status: "not_modelled", detail: "x", assumptions: [] },
];

function fakeResult(id = "a".repeat(64)) {
  const times = Array.from({ length: 25 }, (_, i) => i);
  const p50 = times.map((t) => 30 * Math.exp(-0.3 * t));
  return {
    snapshot: {
      snapshot_id: id,
      request_hash: id,
      drug_bundle: "d",
      physiology_bundle: "p",
      equations_bundle: "e",
      code_commit: "0123456789abcdef",
      solver: "LSODA rtol=1e-06 atol=1e-09",
      seed: 1,
      samples: 300,
    },
    citations: [{ key: "bjorkman_2005", identifier: "10.1111/x", title: "t", year: 2005 }],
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
    tdm: null as object | null,
  };
}

function fakeTdmResult() {
  const r = fakeResult();
  const after = r.plasma.p50.map((c) => c * 0.7);
  r.tdm = {
    n_levels: 2,
    measured_times: [2, 6],
    measured_levels: [12, 4],
    weighted_residuals: [0.3, -0.4],
    clearance_before: { unit: "L/h", p05: 18, p50: 31.7, p95: 47.5, most_likely: null },
    clearance_after: { unit: "L/h", p05: 38, p50: 41, p95: 45, most_likely: 41.2 },
    plasma_after: { unit: "ug/L", p05: after.map((c) => c * 0.9), p50: after, p95: after.map((c) => c * 1.1) },
    headline_after: r.headline,
    effective_sample_size: 870,
    proposals: 1000,
    method: "MAP estimate of liver intrinsic clearance ...",
    citation: "Sheiner LB, Beal SL. ... doi:10.1002/jps.2600711209",
    warnings: ["The level at 2 h was drawn 30 min after a dose."],
    assumptions: ["A-0029", "A-0030"],
  };
  return r;
}

async function open(page: Page, sent: unknown[] = [], result: object | null = fakeResult()) {
  await page.route("**/api/v1/demo/clinician/drugs", (route) => route.fulfill({ json: DRUGS }));
  await page.route("**/api/v1/demo/clinician/routes", (route) => route.fulfill({ json: ROUTES }));
  await page.route("**/api/v1/demo/clinician/simulate", async (route) => {
    const body = route.request().postDataJSON();
    sent.push(body);
    // Each distinct request gets its own snapshot id, as the server does.
    const id = Array.from(JSON.stringify(body)).reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) >>> 0, 7).toString(16).padStart(64, "0");
    await route.fulfill(result === null ? { status: 422, json: { detail: "BLOCKED: x" } } : { json: { ...result, snapshot: { ...(result as { snapshot: object }).snapshot, snapshot_id: id } } });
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

test("infusion asks for its duration and sends it in minutes", async ({ page }) => {
  const sent: Record<string, unknown>[] = [];
  await open(page, sent);
  await fill(page);
  await expect(page.getByLabel("Infusion duration (each dose) (minutes)")).toHaveCount(0);
  await page.getByRole("radio", { name: "Intravenous infusion (constant rate)" }).check();
  await page.getByLabel("Infusion duration (each dose) (minutes)").fill("30");
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
  expect(sent[0]).toMatchObject({ route: "iv_infusion", infusion_duration: { value: 30, unit: "min" } });
});

test("report download posts the same request and saves an HTML file", async ({ page }) => {
  const sent: Record<string, unknown>[] = [];
  const reported: unknown[] = [];
  await open(page, sent);
  await page.route("**/api/v1/demo/clinician/report", async (route) => {
    reported.push(route.request().postDataJSON());
    await route.fulfill({
      body: "<!DOCTYPE html><title>r</title>",
      headers: { "Content-Type": "text/html", "Content-Disposition": 'attachment; filename="virtualpatient-report-abc.html"' },
    });
  });
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-snapshot")).toContainText("Reproducibility snapshot");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download report (HTML)" }).click();
  expect((await download).suggestedFilename()).toBe("virtualpatient-report-abc.html");
  expect(reported[0]).toEqual(sent[0]);
  await expect(page.getByRole("status")).toContainText("Report saved");
});

test("what-if: keep A, change the dose, see both side by side", async ({ page }) => {
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  await page.getByRole("button", { name: /Keep as scenario A/ }).click();
  await expect(page.getByTestId("scenario-a-kept")).toBeVisible();
  await expect(page.getByTestId("compare")).toHaveCount(0);
  await page.getByLabel("Dose (mg)").fill("2");
  await page.getByRole("button", { name: "Simulate" }).click();
  const cmp = page.getByTestId("compare");
  await expect(cmp).toBeVisible();
  await expect(cmp.getByTestId("compare-changes")).toContainText("Dose");
  await expect(cmp.getByTestId("compare-changes")).toContainText("1 mg");
  await expect(cmp.getByTestId("compare-changes")).toContainText("2 mg");
  await expect(cmp.getByTestId("compare-changes")).not.toContainText("Sex");
  await expect(cmp.getByTestId("compare-metrics")).toContainText("Total exposure");
  await expect(cmp).toContainText("does not pick between them");
  await expect(cmp.getByRole("img")).toHaveCount(2);
  await cmp.getByRole("button", { name: "Clear scenario A" }).click();
  await expect(page.getByTestId("compare")).toHaveCount(0);
});

for (const scheme of ["light", "dark"] as const) {
  test(`what-if comparison passes axe (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await open(page);
    await fill(page);
    await page.getByRole("button", { name: "Simulate" }).click();
    await page.getByRole("button", { name: /Keep as scenario A/ }).click();
    await page.getByLabel("Dose (mg)").fill("2");
    await page.getByRole("button", { name: "Simulate" }).click();
    await expect(page.getByTestId("compare")).toBeVisible();
    const res = await new AxeBuilder({ page }).include('[data-testid="compare"]').withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
    expect(res.violations).toEqual([]);
  });
}

test("routes with no model are listed as blocked for every drug", async ({ page }) => {
  await open(page);
  await page.getByLabel("Drug", { exact: true }).selectOption("midazolam");
  const box = page.getByTestId("unmodelled-routes");
  await expect(box).toContainText("2 not modelled yet");
  await box.locator("summary").click();
  await expect(box).toContainText("Inhaled, Rectal");
});

test("an infusion without a duration is not sent", async ({ page }) => {
  const sent: unknown[] = [];
  await open(page, sent);
  await fill(page);
  await page.getByRole("radio", { name: "Intravenous infusion (constant rate)" }).check();
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByLabel("Infusion duration (each dose) (minutes)")).toHaveValue("");
  expect(sent).toHaveLength(0);
});

test("a bolus never sends an infusion duration", async ({ page }) => {
  const sent: Record<string, unknown>[] = [];
  await open(page, sent);
  await fill(page);
  await page.getByRole("radio", { name: "Intravenous infusion (constant rate)" }).check();
  await page.getByLabel("Infusion duration (each dose) (minutes)").fill("30");
  await page.getByRole("radio", { name: "Intravenous bolus" }).check();
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
  expect(sent[0]).not.toHaveProperty("infusion_duration");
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

test("measured levels need the lab's assay error and are sent with units", async ({ page }) => {
  const sent: Record<string, unknown>[] = [];
  await open(page, sent);
  await fill(page);
  await page.getByRole("button", { name: "Add a measured level" }).click();
  await page.getByLabel("Level 1: time after first dose (hours)").fill("6");
  await page.getByLabel("Level 1: plasma concentration (µg/L)").fill("4.5");
  await page.getByRole("button", { name: "Simulate" }).click();
  // Required fields: the browser refuses to submit, so nothing reaches the server.
  await expect(page.getByLabel("Assay CV (from your lab) (%)")).toHaveJSProperty("validity.valueMissing", true);
  expect(sent).toHaveLength(0);
  await page.getByLabel("Assay CV (from your lab) (%)").fill("8");
  await page.getByLabel("Assay SD at low levels (from your lab) (µg/L)").fill("0.2");
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
  expect(sent[0]!.tdm).toEqual({
    levels: [{ time_after_first_dose: { value: 6, unit: "h" }, level: { value: 4.5, unit: "ug/L" } }],
    assay_error: { cv: { value: 8, unit: "percent" }, sd: { value: 0.2, unit: "ug/L" } },
  });
});

test("an empty level row must be filled or removed", async ({ page }) => {
  const sent: unknown[] = [];
  await open(page, sent);
  await fill(page);
  await page.getByRole("button", { name: "Add a measured level" }).click();
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByLabel("Level 1: time after first dose (hours)")).toHaveJSProperty(
    "validity.valueMissing",
    true,
  );
  expect(sent).toHaveLength(0);
  await page.getByRole("button", { name: "Remove level 1" }).click();
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
  expect((sent[0] as Record<string, unknown>).tdm).toBeUndefined();
});

test("an update shows before and after, the levels and any warning", async ({ page }) => {
  await open(page, [], fakeTdmResult());
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  const tdm = page.getByTestId("tdm-section");
  await expect(tdm).toContainText("Updated with 2 measured levels");
  await expect(page.getByTestId("tdm-clearance")).toContainText("before: 31.7 L/h (90% range 18.0 to 47.5)");
  await expect(page.getByTestId("tdm-clearance")).toContainText("most likely 41.2 L/h (90% range 38.0 to 45.0)");
  await expect(page.getByTestId("tdm-warnings")).toContainText("30 min after a dose");
  await expect(page.getByTestId("band-chart")).toHaveCount(2);
  await expect(page.getByTestId("measured-point")).toHaveCount(4);
  await expect(page.getByTestId("tdm-levels").locator("tbody tr")).toHaveCount(2);
  for (const card of await page.getByTestId("tdm-headline").locator("> div").all())
    await expect(card).toContainText("90% of simulated patients");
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
    await open(page, [], fakeTdmResult());
    await fill(page);
    await page.getByRole("button", { name: "Simulate" }).click();
    await expect(page.getByTestId("doctor-results")).toBeVisible();
    await page.getByTestId("doctor-working").locator("summary").click();
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
    expect(results.violations).toEqual([]);
  });
}
