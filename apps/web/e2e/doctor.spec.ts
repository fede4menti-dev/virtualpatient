// Covers: REQ-001, REQ-003, REQ-004, REQ-005, REQ-014, REQ-041, REQ-047, REQ-071, REQ-072, REQ-080, REQ-082, REQ-086
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { fakeTdmResult, open, fill } from "./fixtures/doctor";

test("doctor screen is the default tab and warns about grade D", async ({
  page,
}) => {
  await open(page);
  await expect(
    page.getByRole("tab", { name: "Doctor screen" }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("doctor-warning")).toContainText("grade D");
});

test("nothing is pre-filled and no drug value is asked for", async ({
  page,
}) => {
  await open(page);
  await expect(
    page.getByRole("radio", { name: "Female", exact: true }),
  ).not.toBeChecked();
  await expect(
    page.getByRole("radio", { name: "Male", exact: true }),
  ).not.toBeChecked();
  await expect(page.getByLabel("Age (30 to 100) (years)")).toHaveValue("");
  await expect(page.getByLabel("Serum creatinine (µmol/L)")).toHaveValue("");
  await expect(page.getByLabel("Dose (mg)")).toHaveValue("");
  await expect(
    page.getByRole("checkbox", { name: "None of these apply" }),
  ).not.toBeChecked();
  await expect(
    page.getByText(/partition|intrinsic clearance|unbound/i),
  ).toHaveCount(0);
});

test("oral route shows why it is blocked", async ({ page }) => {
  await open(page);
  await page.getByLabel("Drug", { exact: true }).selectOption("midazolam");
  await expect(page.getByTestId("blocked-oral")).toContainText(
    "oral route is blocked",
  );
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

test("infusion asks for its duration and sends it in minutes", async ({
  page,
}) => {
  const sent: Record<string, unknown>[] = [];
  await open(page, sent);
  await fill(page);
  await expect(
    page.getByLabel("Infusion duration (each dose) (minutes)"),
  ).toHaveCount(0);
  await page
    .getByRole("radio", { name: "Intravenous infusion (constant rate)" })
    .check();
  await page.getByLabel("Infusion duration (each dose) (minutes)").fill("30");
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
  expect(sent[0]).toMatchObject({
    route: "iv_infusion",
    infusion_duration: { value: 30, unit: "min" },
  });
});

test("report download posts the same request and saves an HTML file", async ({
  page,
}) => {
  const sent: Record<string, unknown>[] = [];
  const reported: unknown[] = [];
  await open(page, sent);
  await page.route("**/api/v1/demo/clinician/report", async (route) => {
    reported.push(route.request().postDataJSON());
    await route.fulfill({
      body: "<!DOCTYPE html><title>r</title>",
      headers: {
        "Content-Type": "text/html",
        "Content-Disposition":
          'attachment; filename="virtualpatient-report-abc.html"',
      },
    });
  });
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-snapshot")).toContainText(
    "Reproducibility snapshot",
  );
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download report (HTML)" }).click();
  expect((await download).suggestedFilename()).toBe(
    "virtualpatient-report-abc.html",
  );
  expect(reported[0]).toEqual(sent[0]);
  await expect(
    page.getByTestId("doctor-actions").getByRole("status"),
  ).toContainText("Report saved");
});

test("what-if: keep A, change the dose, see both side by side", async ({
  page,
}) => {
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
  await expect(cmp.getByTestId("compare-metrics")).toContainText(
    "Total exposure",
  );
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
    const res = await new AxeBuilder({ page })
      .include('[data-testid="compare"]')
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(res.violations).toEqual([]);
  });
}

test("routes with no model are listed as blocked for every drug", async ({
  page,
}) => {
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
  await page
    .getByRole("radio", { name: "Intravenous infusion (constant rate)" })
    .check();
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(
    page.getByLabel("Infusion duration (each dose) (minutes)"),
  ).toHaveValue("");
  expect(sent).toHaveLength(0);
});

test("a bolus never sends an infusion duration", async ({ page }) => {
  const sent: Record<string, unknown>[] = [];
  await open(page, sent);
  await fill(page);
  await page
    .getByRole("radio", { name: "Intravenous infusion (constant rate)" })
    .check();
  await page.getByLabel("Infusion duration (each dose) (minutes)").fill("30");
  await page.getByRole("radio", { name: "Intravenous bolus" }).check();
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
  expect(sent[0]).not.toHaveProperty("infusion_duration");
});

test("results lead with ranges, the real-patient check and the working", async ({
  page,
}) => {
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-grade")).toHaveText(
    "Confidence grade D",
  );
  const cards = page.getByTestId("doctor-headline").locator("> div");
  await expect(cards).toHaveCount(3);
  for (let i = 0; i < 3; i++)
    await expect(cards.nth(i)).toContainText("90% of simulated patients");
  await expect(page.getByTestId("doctor-check")).toContainText("31 ± 9.9 L/h");
  await expect(page.getByText("No peak level is shown")).toBeVisible();
  await page.getByRole("tab", { name: "How it was worked out" }).click();
  const working = page.getByTestId("doctor-working");
  await expect(working).toContainText("midazolam.fu");
  await expect(working).toContainText("Björkman 2005");
  await expect(working).toContainText("gi: intestines");
});

test("measured levels need the lab's assay error and are sent with units", async ({
  page,
}) => {
  const sent: Record<string, unknown>[] = [];
  await open(page, sent);
  await fill(page);
  await page.getByRole("button", { name: "Add a measured level" }).click();
  await page.getByLabel("Level 1: time after first dose (hours)").fill("6");
  await page.getByLabel("Level 1: plasma concentration (mcg/L)").fill("4.5");
  await page.getByRole("button", { name: "Simulate" }).click();
  // Required fields: the browser refuses to submit, so nothing reaches the server.
  await expect(
    page.getByLabel("Assay CV (from your lab) (%)"),
  ).toHaveJSProperty("validity.valueMissing", true);
  expect(sent).toHaveLength(0);
  await page.getByLabel("Assay CV (from your lab) (%)").fill("8");
  await page
    .getByLabel("Assay SD at low levels (from your lab) (mcg/L)")
    .fill("0.2");
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
  expect(sent[0]!.tdm).toEqual({
    levels: [
      {
        time_after_first_dose: { value: 6, unit: "h" },
        level: { value: 4.5, unit: "ug/L" },
      },
    ],
    assay_error: {
      cv: { value: 8, unit: "percent" },
      sd: { value: 0.2, unit: "ug/L" },
    },
  });
});

test("an empty level row must be filled or removed", async ({ page }) => {
  const sent: unknown[] = [];
  await open(page, sent);
  await fill(page);
  await page.getByRole("button", { name: "Add a measured level" }).click();
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(
    page.getByLabel("Level 1: time after first dose (hours)"),
  ).toHaveJSProperty("validity.valueMissing", true);
  expect(sent).toHaveLength(0);
  await page.getByRole("button", { name: "Remove level 1" }).click();
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
  expect((sent[0] as Record<string, unknown>).tdm).toBeUndefined();
});

test("an update shows before and after, the levels and any warning", async ({
  page,
}) => {
  await open(page, [], fakeTdmResult());
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  const tdm = page.getByTestId("tdm-section");
  await expect(tdm).toContainText("Updated with 2 measured levels");
  await expect(page.getByTestId("tdm-clearance")).toContainText(
    "before: 31.7 L/h (90% range 18.0 to 47.5)",
  );
  await expect(page.getByTestId("tdm-clearance")).toContainText(
    "most likely 41.2 L/h (90% range 38.0 to 45.0)",
  );
  await expect(page.getByTestId("tdm-warnings")).toContainText(
    "30 min after a dose",
  );
  // Plasma before and after the update (the body map adds an organ chart of its own).
  await expect(
    page.getByRole("img", { name: /plasma concentration/ }),
  ).toHaveCount(2);
  await expect(page.getByTestId("measured-point")).toHaveCount(4);
  await expect(page.getByTestId("tdm-levels").locator("tbody tr")).toHaveCount(
    2,
  );
  for (const card of await page
    .getByTestId("tdm-headline")
    .locator("> div")
    .all())
    await expect(card).toContainText("90% of simulated patients");
});

test("a blocked case shows the server's reason", async ({ page }) => {
  await open(page, [], null);
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByRole("alert")).toContainText("BLOCKED");
});

test("old demo server is named when the doctor endpoints are missing", async ({
  page,
}) => {
  await page.route("**/api/v1/demo/clinician/drugs", (route) =>
    route.fulfill({ status: 404 }),
  );
  await page.route("**/health", (route) =>
    route.fulfill({ json: { status: "ok" } }),
  );
  await page.goto("/simulate");
  await expect(page.getByRole("alert")).toContainText(
    "older version without the doctor screen",
  );
});

for (const scheme of ["light", "dark"] as const) {
  test(`doctor results pass axe (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await open(page, [], fakeTdmResult());
    await fill(page);
    await page.getByRole("button", { name: "Simulate" }).click();
    await expect(page.getByTestId("doctor-results")).toBeVisible();
    await page.getByRole("tab", { name: "How it was worked out" }).click();
    await expect(page.getByTestId("doctor-working")).toBeVisible();
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(results.violations).toEqual([]);
  });
}
