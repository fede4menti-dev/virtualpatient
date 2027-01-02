// Covers: REQ-031, REQ-034, REQ-082, REQ-080
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** API-shaped responses with made-up numbers. */
const OK_ITEM = {
  key: "bsa",
  label: "Body-surface area (Mosteller)",
  status: "ok",
  value: "1.77 m²",
  per: null,
  grade: "C",
  grade_reasons: [
    {
      code: "UNVERIFIED_PARAMETERS",
      message: "1 of 1 parameters not yet verified",
    },
  ],
  domain: "extrapolated_not_validated",
  domain_reasons: ["RANGE_NOT_STATED_IN_SOURCE: no validity range in source"],
  missing: [],
  formula: "BSA = sqrt(height · weight / k)",
  citation: "Mosteller RD. N Engl J Med 1987;317:1098",
  inputs: { height: "165 cm", weight: "68 kg" },
  records: [
    {
      key: "bsa_mosteller.divisor",
      check: "secondary_sources",
      source_locator: "Letter text",
      citation_doi: "10.1056/x",
    },
  ],
};
const BLOCKED_ITEM = {
  ...OK_ITEM,
  key: "egfr",
  label: "eGFR (CKD-EPI 2021, creatinine, race-free)",
  status: "blocked",
  value: null,
  grade: null,
  domain: "blocked",
  domain_reasons: [
    "AGE_BELOW_VALIDATED_RANGE: not classified (Q5: if in doubt, blocked)",
  ],
  formula: null,
  records: [],
};
const MISSING_ITEM = {
  ...BLOCKED_ITEM,
  key: "qtc",
  label: "QTc (Fridericia)",
  status: "missing",
  domain: null,
  domain_reasons: [],
  missing: ["QT", "RR"],
};

function respond(items: unknown[]) {
  return {
    items,
    bundle_id: "patient_equations",
    bundle_hash: "a".repeat(64),
    notice: "Coefficients are unverified drafts.",
  };
}

async function mock(
  page: Page,
  items: unknown[],
  sent?: Record<string, unknown>[],
) {
  await page.route("**/api/v1/demo/derive", async (route) => {
    sent?.push(route.request().postDataJSON() as Record<string, unknown>);
    await route.fulfill({ json: respond(items) });
  });
}

test("sends only what was typed, with units, never defaults", async ({
  page,
}) => {
  const sent: Record<string, unknown>[] = [];
  await mock(page, [OK_ITEM], sent);
  await page.goto("/patients");
  await page.getByLabel("Height (cm)").fill("165");
  await page.getByLabel("Serum creatinine (µmol/L)").fill("70");
  await expect
    .poll(() => sent.at(-1))
    .toEqual({
      height: { value: 165, unit: "cm" },
      creatinine: { value: 70, unit: "umol/L" },
    });
});

test("creatinine unit switch changes the unit sent", async ({ page }) => {
  const sent: Record<string, unknown>[] = [];
  await mock(page, [OK_ITEM], sent);
  await page.goto("/patients");
  await page.getByLabel("Unit").selectOption("mg/dL");
  await page.getByLabel("Serum creatinine (mg/dL)").fill("0.8");
  await expect
    .poll(() => sent.at(-1))
    .toEqual({ creatinine: { value: 0.8, unit: "mg/dL" } });
});

test("switching the unit never reinterprets a typed creatinine (brief §6.4)", async ({
  page,
}) => {
  const sent: Record<string, unknown>[] = [];
  await mock(page, [OK_ITEM], sent);
  await page.goto("/patients");
  await page.getByLabel("Serum creatinine (µmol/L)").fill("70");
  await expect
    .poll(() => sent.at(-1))
    .toEqual({ creatinine: { value: 70, unit: "umol/L" } });
  await page.getByLabel("Unit").selectOption("mg/dL");
  await expect(page.getByLabel("Serum creatinine (mg/dL)")).toHaveValue("");
  await expect(page.getByTestId("unit-note")).toHaveText(
    "Unit changed to mg/dL. The value 70 µmol/L was cleared: enter it again in mg/dL.",
  );
  // 70 is never sent as mg/dL.
  await expect.poll(() => sent.at(-1)).toEqual({});
});

test("section progress counts what is entered and links to each section", async ({
  page,
}) => {
  await mock(page, [OK_ITEM]);
  await page.goto("/patients");
  const strip = page.getByRole("navigation", { name: "Sections" });
  await expect(strip.getByRole("link", { name: /Body/ })).toContainText(
    "not entered",
  );
  await page.getByRole("radio", { name: "Female", exact: true }).check();
  await page.getByLabel("Age (years)").fill("45");
  await expect(strip.getByRole("link", { name: /Body/ })).toContainText(
    "2 missing",
  );
  await page.getByLabel("Height (cm)").fill("165");
  await page.getByLabel("Weight (kg)").fill("68");
  await expect(strip.getByRole("link", { name: /Body/ })).toContainText(
    "complete",
  );
  await expect(strip.getByRole("link", { name: /ECG/ })).toContainText(
    "optional",
  );
  await expect(page.getByTestId("not-built")).toContainText("allergies");
});

test("clear has undo", async ({ page }) => {
  await mock(page, [OK_ITEM]);
  await page.goto("/patients");
  await page.getByLabel("Height (cm)").fill("165");
  await page.getByRole("button", { name: "Clear" }).click();
  await expect(page.getByLabel("Height (cm)")).toHaveValue("");
  await page
    .getByTestId("cleared-note")
    .getByRole("button", { name: "Undo" })
    .click();
  await expect(page.getByLabel("Height (cm)")).toHaveValue("165");
});

test("the banner shows the patient being built, with what is not recorded", async ({
  page,
}) => {
  await mock(page, [OK_ITEM]);
  await page.goto("/patients");
  const banner = page.getByTestId("patient-banner");
  await expect(banner).toContainText("No patient loaded");
  await page.getByRole("radio", { name: "Male", exact: true }).check();
  await page.getByLabel("Age (years)").fill("71");
  await expect(banner).toContainText("71 years M");
  await expect(banner).toContainText("Weight not recorded");
  await page.getByLabel("Weight (kg)").fill("80");
  await expect(banner).toContainText("80 kg");
});

test("shows value, grade, extrapolation flag and evidence trail", async ({
  page,
}) => {
  await mock(page, [OK_ITEM]);
  await page.goto("/patients");
  const card = page.getByTestId("derived-bsa");
  await expect(card.getByTestId("value-bsa")).toHaveText("1.77 m²");
  await expect(card).toContainText("Grade C");
  await expect(card).toContainText("Extrapolated, not validated");
  await card.getByText("How calculated").click();
  await expect(card).toContainText("bsa_mosteller.divisor");
  await expect(card).toContainText("via 2+ secondary sources");
});

test("blocked values show reasons and no number", async ({ page }) => {
  await mock(page, [BLOCKED_ITEM, MISSING_ITEM]);
  await page.goto("/patients");
  const egfr = page.getByTestId("derived-egfr");
  await expect(egfr).toContainText("Blocked");
  await expect(egfr).toContainText("AGE_BELOW_VALIDATED_RANGE");
  await expect(egfr.getByTestId("value-egfr")).toHaveCount(0);
  await expect(page.getByTestId("derived-qtc")).toContainText("Needs: QT, RR");
});

test("says plainly when the demo server is not running", async ({ page }) => {
  await page.route("**/api/v1/demo/derive", (route) =>
    route.fulfill({ status: 404, json: {} }),
  );
  await page.goto("/patients");
  await expect(page.getByRole("alert")).toContainText(
    "demo server is not running",
  );
});

for (const scheme of ["light", "dark"] as const) {
  test(`derived panel has no WCAG 2.2 AA violations (${scheme})`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await mock(page, [OK_ITEM, BLOCKED_ITEM, MISSING_ITEM]);
    await page.goto("/patients");
    await expect(page.getByTestId("derived-list")).toBeVisible();
    await page.getByTestId("derived-bsa").getByText("How calculated").click();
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

const PGX_OK = {
  status: "ok",
  message: null,
  diplotype: "*1/*10",
  activity_score: "1.25",
  score_is_exact: true,
  phenotype: "normal metabolizer",
  possible: ["normal metabolizer"],
  working: "AS = *1 (1) + *10 (0.25) = 1.25",
  grade: "C",
  grade_reasons: [
    {
      code: "UNVERIFIED_PARAMETERS",
      message: "4 of 4 parameters not yet verified",
    },
  ],
  citation: "Caudle KE et al. Clin Transl Sci 2020;13:116-124",
  records: [
    {
      key: "cyp2d6_star10.activity_value",
      check: "primary_text",
      source_locator: "Table 3",
      citation_doi: "10.1111/cts.12692",
      note: null,
    },
  ],
  bundle_id: "pgx_cyp2d6",
  bundle_hash: "b".repeat(64),
};

test("CYP2D6: empty means not given, never assumed normal", async ({
  page,
}) => {
  await mock(page, [OK_ITEM]);
  await page.goto("/patients");
  await expect(page.getByTestId("pgx-result")).toContainText(
    "no phenotype is assumed",
  );
});

test("CYP2D6: shows phenotype, score and the working", async ({ page }) => {
  const sent: unknown[] = [];
  await mock(page, [OK_ITEM]);
  await page.route("**/api/v1/demo/pgx/cyp2d6", async (route) => {
    sent.push(route.request().postDataJSON());
    await route.fulfill({ json: PGX_OK });
  });
  await page.goto("/patients");
  await page.getByLabel(/CYP2D6 diplotype/).fill(" *1/*10 ");
  await expect(page.getByTestId("pgx-phenotype")).toHaveText(
    "Normal metabolizer",
  );
  await expect(page.getByTestId("pgx-score")).toHaveText("1.25");
  await page.getByTestId("pgx-result").getByText("How calculated").click();
  await expect(page.getByTestId("pgx-working")).toHaveText(
    "AS = *1 (1) + *10 (0.25) = 1.25",
  );
  expect(sent.at(-1)).toEqual({ diplotype: "*1/*10" });
});

test("CYP2D6: unknown copy number lists the possibilities", async ({
  page,
}) => {
  await mock(page, [OK_ITEM]);
  const body = {
    ...PGX_OK,
    diplotype: "*10xN/*4",
    activity_score: ">= 0.5",
    score_is_exact: false,
    phenotype: null,
    possible: [
      "intermediate metabolizer",
      "normal metabolizer",
      "ultrarapid metabolizer",
    ],
  };
  await page.route("**/api/v1/demo/pgx/cyp2d6", (route) =>
    route.fulfill({ json: body }),
  );
  await page.goto("/patients");
  await page.getByLabel(/CYP2D6 diplotype/).fill("*10xN/*4");
  await expect(page.getByTestId("pgx-phenotype")).toHaveText("Indeterminate");
  await expect(page.getByTestId("pgx-possible")).toContainText(
    "intermediate metabolizer, normal metabolizer, ultrarapid metabolizer",
  );
});

test("CYP2D6: an allele with no record is refused", async ({ page }) => {
  await mock(page, [OK_ITEM]);
  const body = {
    ...PGX_OK,
    status: "unknown_allele",
    message:
      "no activity value on record for CYP2D6 *17: phenotype not assigned",
    phenotype: null,
  };
  await page.route("**/api/v1/demo/pgx/cyp2d6", (route) =>
    route.fulfill({ json: body }),
  );
  await page.goto("/patients");
  await page.getByLabel(/CYP2D6 diplotype/).fill("*1/*17");
  await expect(page.getByTestId("pgx-refused")).toContainText(
    "No phenotype assigned",
  );
  await expect(page.getByTestId("pgx-refused")).toContainText("*17");
});

for (const mode of ["light", "dark"] as const) {
  test(`CYP2D6 result has no WCAG 2.2 AA violations (${mode})`, async ({
    page,
  }) => {
    await mock(page, [OK_ITEM]);
    await page.route("**/api/v1/demo/pgx/cyp2d6", (route) =>
      route.fulfill({ json: PGX_OK }),
    );
    await page.goto("/patients");
    if (mode === "dark")
      await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.getByLabel(/CYP2D6 diplotype/).fill("*1/*10");
    // Wait for the result before opening its own working: clicking "the last How calculated"
    // before the result rendered opened another panel and failed intermittently in CI (M-22).
    await expect(page.getByTestId("pgx-phenotype")).toBeVisible();
    await page.getByTestId("pgx-result").getByText("How calculated").click();
    await expect(page.getByTestId("pgx-working")).toBeVisible();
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

test("an impossible measurement is refused at the box, with nothing sent", async ({
  page,
}) => {
  // Covers: REQ-102, REQ-104
  const sent: Record<string, unknown>[] = [];
  await mock(page, [OK_ITEM], sent);
  await page.route("**/api/v1/demo/ranges", (r) =>
    r.fulfill({
      json: {
        note: "test",
        fields: [
          {
            field: "age",
            ranges: [
              {
                kind: "plausible",
                label: "Accepted here",
                low: 0,
                high: 130,
                unit: "years",
                qualifier: null,
                source: "VirtualPatient input check, not a clinical range",
                source_locator: "set by this app, not by a source",
              },
            ],
          },
          {
            field: "qt_ms",
            ranges: [
              {
                kind: "plausible",
                label: "Accepted here",
                low: 100,
                high: 1000,
                unit: "ms",
                qualifier: null,
                source: "VirtualPatient input check, not a clinical range",
                source_locator: "set by this app, not by a source",
              },
            ],
          },
        ],
      },
    }),
  );
  await page.goto("/patients");
  // The accepted range is on the screen before anything is typed, and it excludes the 0 this
  // box refuses: it read "0 to 130 years" while refusing 0 right underneath (F-244).
  await expect(
    page.getByText("Accepted here: more than 0 to 130 years"),
  ).toBeVisible();

  await page.getByLabel("Age (years)").fill("1000000000");
  await expect(
    page.getByText(
      "1,000,000,000 years is outside what is physically possible",
    ),
  ).toBeVisible();
  await page.getByLabel("QT interval (ms)").fill("10000000");
  await expect(
    page.getByText("10,000,000 ms is outside what is physically possible"),
  ).toBeVisible();
  // Nothing impossible was ever sent to be derived from.
  for (const body of sent) {
    expect(body.age).toBeUndefined();
    expect(body.qt).toBeUndefined();
  }
});

test("a derived readout carries its published band, open end and all", async ({
  page,
}) => {
  // Covers: REQ-102
  // A number the app works out said nothing about whether it was ordinary (F-093). The band
  // is printed as the source states it: 24.99 is not rounded up into the next class, and a
  // category with no upper bound keeps its open end.
  await mock(page, [
    { ...OK_ITEM, key: "bmi", label: "Body-mass index", value: "25.5" },
    { ...OK_ITEM, key: "egfr", label: "eGFR", value: "99", per: "per 1.73 m²" },
  ]);
  await page.route("**/api/v1/demo/ranges", (r) =>
    r.fulfill({
      json: {
        note: "test",
        fields: [
          {
            field: "bmi",
            ranges: [
              {
                kind: "reference",
                label: "WHO normal range",
                low: 18.5,
                high: 24.99,
                unit: "kg/m**2",
                qualifier: null,
                source: "WHO consultation (2000)",
                source_locator: "Table 2.1, printed page 9",
              },
            ],
          },
          {
            field: "egfr",
            ranges: [
              {
                kind: "reference",
                label: "KDIGO G1, normal or high",
                low: 90,
                high: null,
                unit: "mL/min",
                qualifier: "without kidney damage, G2 is not CKD either",
                source: "KDIGO 2024 (2024)",
                source_locator: "Table 2, printed page S137",
              },
            ],
          },
        ],
      },
    }),
  );
  await page.goto("/patients");
  await page.getByLabel("Height (cm)").fill("175");

  const bmi = page.getByTestId("band-bmi");
  await expect(bmi).toContainText("18.5 to 24.99 kg/m²");
  await expect(bmi).toContainText("WHO consultation (2000)");
  await expect(bmi).not.toContainText("25 kg");

  const egfr = page.getByTestId("band-egfr");
  await expect(egfr).toContainText("90 mL/min or more");
  await expect(egfr).toContainText("G2 is not CKD either");
});

test("a typed zero is refused in the box, not reported as empty", async ({
  page,
}) => {
  // Covers: REQ-100
  // 0 and negatives were dropped from the request, and the derived row then said the field
  // was "not entered" while the number sat in the box (F-115).
  await mock(page, []);
  await page.goto("/patients");
  await page.getByLabel(/^Serum creatinine/).fill("0");
  const alert = page.getByRole("alert").filter({ hasText: "Serum creatinine" });
  await expect(alert).toContainText("must be more than 0");

  await page.getByLabel(/^Serum creatinine/).fill("-5");
  await expect(alert).toContainText("must be more than 0");

  // A usable value clears it.
  await page.getByLabel(/^Serum creatinine/).fill("70");
  await expect(alert).toHaveCount(0);
});

test("the file import is findable from the screen people look on", async ({
  page,
}) => {
  // F-202: the import lives on the doctor screen, and this is the screen about the patient.
  await page.goto("/patients");
  const where = page.getByTestId("where-import-is");
  await expect(where).toContainText(/lab report PDF/i);
  const link = where.getByRole("link", { name: "Simulate" });
  await expect(link).toHaveAttribute("href", "/simulate");
  await link.click();
  await expect(page).toHaveURL(/\/simulate/);
  await expect(page.locator("input[type=file]")).toHaveCount(1);
});
