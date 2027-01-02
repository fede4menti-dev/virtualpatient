// Covers: REQ-040, REQ-050, REQ-080, REQ-086
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const TISSUES = [
  "lung",
  "liver",
  "gut",
  "kidney",
  "brain",
  "heart",
  "muscle",
  "adipose",
  "skin",
  "bone",
  "gonads",
];

/** A made-up response in the API's shape. Arbitrary numbers, not a drug, not a body. */
function fakeResponse() {
  const times = Array.from({ length: 25 }, (_, i) => i);
  const p50 = times.map((t) => (t === 0 ? 0 : 5 * Math.exp(-0.1 * t)));
  const band = {
    unit: "mg/L",
    p05: p50.map((c) => c * 0.7),
    p50,
    p95: p50.map((c) => c * 1.4),
  };
  return {
    times_unit: "h",
    times,
    plasma: band,
    body: {
      sex: "female",
      age_years: 45,
      body_weight_kg: 64.3,
      height_cm: 160,
      arterial_volume_l: 0.458,
      venous_volume_l: 1.37,
      interpolated_between: [40, 50],
      record_count: 68,
      all_verified: false,
      sources: ["schlender_2016: 10.1007/s40262-016-0422-3"],
    },
    tissues: TISSUES.map((name, i) => ({
      name,
      volume_l: 1 + i,
      blood_flow_l_per_h: name === "lung" ? null : 10 + i,
      drains_to: name === "gut" ? "liver" : "venous",
      kp: 1,
      median_cmax_mg_per_l: 2 + i,
      median_tmax_h: 1,
      curve: { ...band, p50: band.p50.map((c) => c * (1 + i / 10)) },
    })),
    derived: [
      {
        name: "Cardiac output",
        value: 326,
        unit: "L/h",
        formula: "Q_CO = sum of organ blood flows (reference body)",
      },
      {
        name: "Hepatic availability",
        value: 0.865,
        unit: "fraction",
        formula: "F_H = 1 - CL_H / Q_H",
      },
    ],
    probability_in_window: null as string | null,
    probability_ci: null as [number, number] | null,
    window_definition: null as string | null,
    grade: "D",
    grade_reasons: [
      {
        code: "DEMO_USER_PARAMETERS",
        message:
          "drug values and GFR typed by the user, not from the evidence base",
      },
      {
        code: "REFERENCE_BODY_UNVERIFIED",
        message: "body built from 68 draft records nobody has checked yet",
      },
      {
        code: "REFERENCE_INDIVIDUAL_NOT_SCALED",
        message: "reference adult, not scaled to any person",
      },
      {
        code: "MODEL_NOT_VALIDATED",
        message: "no validated drug model is involved",
      },
    ],
    samples: 300,
    seed: 1,
    solver: "LSODA rtol=1e-06 atol=1e-08",
    worst_numerical_error: 5e-7,
  };
}

async function openTab(page: Page) {
  await page.goto("/simulate");
  await page.getByRole("tab", { name: /Whole body/ }).click();
}

async function runExample(
  page: Page,
  sent: unknown[] = [],
  body: object = fakeResponse(),
) {
  await page.route("**/api/v1/demo/pbpk", async (route) => {
    sent.push(route.request().postDataJSON());
    await route.fulfill({ json: body });
  });
  await openTab(page);
  await page.getByRole("button", { name: "Fill in made-up example" }).click();
  await page.getByRole("button", { name: "Run whole-body simulation" }).click();
}

test("whole-body tab warns that the body is unverified and the drug values are typed in", async ({
  page,
}) => {
  await openTab(page);
  await expect(page.getByTestId("pbpk-warning")).toContainText(
    "nobody has checked yet",
  );
  await expect(page.getByTestId("pbpk-warning")).toContainText("grade D");
  await expect(page.getByRole("tab", { name: /Whole body/ })).toHaveAttribute(
    "aria-selected",
    "true",
  );
});

test("no drug value or Kp is pre-filled", async ({ page }) => {
  await openTab(page);
  await expect(
    page.getByLabel("Hepatic intrinsic clearance, median (L/h)"),
  ).toHaveValue("");
  await expect(page.getByLabel("Adipose", { exact: true })).toHaveValue("");
  await expect(page.getByLabel("Age (years)")).toHaveValue("");
});

test("a missing Kp is named and nothing is sent", async ({ page }) => {
  const sent: unknown[] = [];
  await page.route("**/api/v1/demo/pbpk", async (route) => {
    sent.push(route.request().postDataJSON());
    await route.fulfill({ json: fakeResponse() });
  });
  await openTab(page);
  await page.getByRole("button", { name: "Fill in made-up example" }).click();
  await page.getByLabel("Brain", { exact: true }).fill("");
  await page
    .locator("form[aria-label='Whole-body simulation inputs']")
    .evaluate((f) => ((f as HTMLFormElement).noValidate = true));
  await page.getByRole("button", { name: "Run whole-body simulation" }).click();
  await expect(page.getByRole("alert")).toHaveText("Kp for brain is missing.");
  expect(sent).toHaveLength(0);
});

test("one target limit without the other is refused", async ({ page }) => {
  await openTab(page);
  await page.getByRole("button", { name: "Fill in made-up example" }).click();
  await page.getByLabel("Target lower (mg/L)").fill("1");
  await page.getByRole("button", { name: "Run whole-body simulation" }).click();
  await expect(page.getByRole("alert")).toHaveText(
    "Give both target limits, or leave both empty.",
  );
});

test("apply-to-all sets every tissue Kp", async ({ page }) => {
  await openTab(page);
  await page.getByLabel("Set every tissue to").fill("2.5");
  await page.getByRole("button", { name: "Apply to all tissues" }).click();
  for (const name of ["Lung", "Liver", "Adipose", "Gonads"]) {
    await expect(page.getByLabel(name, { exact: true })).toHaveValue("2.5");
  }
});

test("sends units with every number and every tissue Kp", async ({ page }) => {
  const sent: Record<string, unknown>[] = [];
  await runExample(page, sent);
  await expect(page.getByTestId("pbpk-results")).toBeVisible();
  const req = sent[0]! as {
    age: unknown;
    gfr: unknown;
    drug: {
      fu: unknown;
      kp: Record<string, unknown>;
      hepatic_intrinsic_clearance: { cv: unknown };
    };
    target_lower?: unknown;
  };
  expect(req.age).toEqual({ value: 45, unit: "year" });
  expect(req.gfr).toEqual({ value: 100, unit: "mL/min" });
  expect(req.drug.fu).toEqual({ value: 0.3, unit: "dimensionless" });
  expect(req.drug.hepatic_intrinsic_clearance.cv).toEqual({
    value: 0.3,
    unit: "dimensionless",
  });
  expect(Object.keys(req.drug.kp).sort()).toEqual([...TISSUES].sort());
  expect(req.target_lower).toBeUndefined();
});

test("results show grade, reasons, the body, formulas and every tissue", async ({
  page,
}) => {
  await runExample(page);
  await expect(page.getByTestId("pbpk-grade")).toHaveText("Confidence grade D");
  // The reason is a sentence in the grade panel; the machine code stays in the title, for a
  // bug report (F-153).
  const reason = page
    .locator("li")
    .filter({ hasText: "68 draft records nobody has checked yet" })
    .first();
  await expect(reason).toBeVisible();
  await expect(reason).toHaveAttribute("title", /^[A-Z][A-Z0-9_]*$/);
  await expect(page.getByText("REFERENCE_BODY_UNVERIFIED")).toHaveCount(0);
  await expect(page.getByTestId("pbpk-body")).toContainText(
    "Interpolated between the 40- and 50-year tables",
  );
  await expect(page.getByTestId("pbpk-body")).toContainText(
    "none verified yet",
  );
  await expect(page.getByTestId("pbpk-derived")).toContainText(
    "Q_CO = sum of organ blood flows",
  );
  await expect(
    page.getByTestId("pbpk-tissues").locator("tbody tr"),
  ).toHaveCount(TISSUES.length);
  await expect(page.getByTestId("pbpk-tissues")).toContainText(
    "whole cardiac output",
  );
  await expect(page.getByTestId("pbpk-tissues")).toContainText(
    "liver (portal vein)",
  );
});

test("plasma chart starts on a log axis and says what it cannot draw", async ({
  page,
}) => {
  await runExample(page);
  const toggle = page.getByTestId("log-toggle").first();
  await expect(toggle).toBeChecked();
  await expect(page.getByTestId("pbpk-results")).toContainText(
    "including zero, fall below the axis and are not drawn",
  );
  await toggle.uncheck();
  await expect(page.getByTestId("pbpk-results")).not.toContainText(
    "including zero",
  );
  await expect(page.getByTestId("target-window")).toHaveCount(0);
});

test("choosing a tissue switches its chart", async ({ page }) => {
  await runExample(page);
  await expect(
    page.getByText("Liver tissue concentration, 300 simulated patients"),
  ).toBeVisible();
  await page.getByTestId("pbpk-tissues").getByLabel("Adipose").check();
  await expect(
    page.getByText("Adipose tissue concentration, 300 simulated patients"),
  ).toBeVisible();
});

test("a blocked age is shown as the server says it", async ({ page }) => {
  await page.route("**/api/v1/demo/pbpk", (route) =>
    route.fulfill({
      status: 422,
      json: {
        detail:
          "reference_body: reference physiology covers ages 30 to 100 years; got 25.0 (BLOCKED)",
      },
    }),
  );
  const sent: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/demo/pbpk")) sent.push(r.url());
  });
  // The box can only refuse an age it has been told about, so the range the live server
  // serves is served here too.
  await page.route("**/api/v1/demo/ranges", (r) =>
    r.fulfill({
      json: {
        note: "test",
        fields: [
          {
            field: "age",
            ranges: [
              {
                kind: "validity",
                label: "This model covers",
                low: 30,
                high: 100,
                unit: "years",
                qualifier: null,
                source: "test",
                source_locator: "test",
              },
            ],
          },
        ],
      },
    }),
  );
  await openTab(page);
  await page.getByRole("button", { name: "Fill in made-up example" }).click();

  // An age the model was not built for is refused where it is typed, in the same words the
  // server would use, and the run is held rather than sent and rejected (F-191).
  await page.getByLabel("Age (years)").fill("25");
  await expect(
    page.getByTestId("field-message").filter({ hasText: "25 years" }),
  ).toContainText("30 to 100 years");
  await expect(
    page.getByRole("button", { name: "Run whole-body simulation" }),
  ).toBeDisabled();
  await expect(page.getByTestId("wholebody-blocked")).toContainText("Age");
  expect(sent).toHaveLength(0);

  // A refusal that only the server can know is still printed as the server words it.
  await page.getByLabel("Age (years)").fill("45");
  await page.getByRole("button", { name: "Run whole-body simulation" }).click();
  await expect(page.getByRole("alert")).toContainText("BLOCKED");
  await expect(page.getByTestId("pbpk-results")).toHaveCount(0);
});

test("an older server without the whole-body model is named as such", async ({
  page,
}) => {
  await page.route("**/api/v1/demo/pbpk", (route) =>
    route.fulfill({ status: 404, json: { detail: "Not Found" } }),
  );
  await page.route("**/health", (route) =>
    route.fulfill({ json: { status: "ok", disclaimer: "x" } }),
  );
  await openTab(page);
  await page.getByRole("button", { name: "Fill in made-up example" }).click();
  await page.getByRole("button", { name: "Run whole-body simulation" }).click();
  await expect(page.getByRole("alert")).toContainText(
    "older version without the whole-body model",
  );
});

test("no server at all is named as such", async ({ page }) => {
  await page.route("**/api/v1/demo/pbpk", (route) =>
    route.fulfill({ status: 404 }),
  );
  await page.route("**/health", (route) => route.fulfill({ status: 502 }));
  await openTab(page);
  await page.getByRole("button", { name: "Fill in made-up example" }).click();
  await page.getByRole("button", { name: "Run whole-body simulation" }).click();
  await expect(page.getByRole("alert")).toHaveText(
    "The demo server is not running. Start it with ./demo.sh",
  );
});

for (const scheme of ["light", "dark"] as const) {
  test(`whole-body results pass axe (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await runExample(page);
    await expect(page.getByTestId("pbpk-results")).toBeVisible();
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(results.violations).toEqual([]);
  });
}

test("every box in a Kp row lines up, even the one whose label wraps", async ({
  page,
}) => {
  // Covers: REQ-102
  await openTab(page);
  await page.getByRole("button", { name: "Fill in made-up example" }).click();
  const tops = await page.evaluate(() => {
    const labels = ["Lung", "Liver", "Gut (GI, pancreas, spleen)", "Kidney"];
    return labels.map((l) => {
      const el = [...document.querySelectorAll("label")].find((x) =>
        x.textContent?.trim().startsWith(l),
      );
      const input = el?.htmlFor ? document.getElementById(el.htmlFor) : null;
      return input ? Math.round(input.getBoundingClientRect().top) : -1;
    });
  });
  expect(tops.every((t) => t > 0)).toBe(true);
  expect(Math.max(...tops) - Math.min(...tops)).toBeLessThanOrEqual(1);
});

test("an absurd horizon is refused, naming the limit", async ({ page }) => {
  // Covers: REQ-104, REQ-105
  await page.route("**/api/v1/demo/pbpk", (route) =>
    route.fulfill({
      status: 422,
      json: {
        detail:
          "the longest window this app simulates is 8760 hours (one year); you asked for 1,000,000,000",
      },
    }),
  );
  await openTab(page);
  await page.getByRole("button", { name: "Fill in made-up example" }).click();
  const horizon = page.getByLabel("Simulate up to (h)");
  await expect(horizon).toHaveAttribute("max", "8760");
  await horizon.fill("1000000000");
  await expect(page.getByText("cannot be more than 8,760 here")).toBeVisible();
  // The box is marked invalid, so pressing Run sends nothing at all.
  await expect(horizon).toHaveJSProperty("validity.rangeOverflow", true);
  let sent = 0;
  await page.route("**/api/v1/demo/pbpk", async (route) => {
    sent += 1;
    await route.fulfill({
      status: 422,
      json: { detail: "should not be reached" },
    });
  });
  // The run button is now held until the box is fixed, and says which box (F-191), so there
  // is nothing to press and nothing is sent.
  const run = page.getByRole("button", { name: "Run whole-body simulation" });
  await expect(run).toBeDisabled();
  await expect(page.getByTestId("wholebody-blocked")).toContainText(
    "Simulate up to",
  );
  await expect(page.getByTestId("pbpk-results")).toBeHidden();
  expect(sent).toBe(0);

  await horizon.fill("24");
  await expect(run).toBeEnabled();
  await expect(page.getByTestId("wholebody-blocked")).toHaveCount(0);
});

test("a box says it takes zero only where the engine takes zero", async ({
  page,
}) => {
  // Covers: REQ-086
  //
  // Seven boxes here feed values the engine divides by, and each printed "Accepted here: 0 to
  // X" (docs/FAULT_LIST.md F-249). Which of them the engine actually refuses at zero was not
  // a matter of taste: every case below was put to the real engine. It refuses a fraction
  // unbound, a blood:plasma ratio, a liver clearance median and any Kp of zero, and it accepts
  // a GFR, a renal secretion clearance and a reabsorbed fraction of zero, which are anuria, no
  // active secretion and no reabsorption. Marking those three would have refused real input.
  const band = (field: string, low: number, high: number, unit: string) => ({
    field,
    ranges: [
      {
        kind: "plausible",
        label: "Accepted here",
        low,
        high,
        unit,
        qualifier: null,
        source: "VirtualPatient input check, not a clinical range",
        source_locator: "set by this app, not by a source",
      },
    ],
  });
  await page.route("**/api/v1/demo/ranges", (r) =>
    r.fulfill({
      json: {
        note: "test",
        fields: [
          band("fu_percent", 0, 100, "%"),
          band("blood_plasma_ratio", 0, 100, ""),
          band("clearance_l_h", 0, 300, "L/h"),
          band("kp_ratio", 0, 10000, ""),
          band("gfr_ml_min", 0, 300, "mL/min"),
        ],
      },
    }),
  );
  await openTab(page);
  const says = async (label: string) =>
    (
      await page
        .locator(".vp-field")
        .filter({ has: page.getByLabel(new RegExp(`^${label}`)) })
        .first()
        .locator(".vp-field-hints li")
        .first()
        .textContent()
    )?.replace(/\s+/g, " ");

  for (const label of [
    "Fraction unbound in plasma",
    "Blood:plasma ratio",
    "Hepatic intrinsic clearance, median",
  ])
    expect(await says(label), label).toContain("more than 0");

  for (const label of [
    "Renal secretion clearance",
    "Glomerular filtration rate",
  ]) {
    const said = await says(label);
    expect(said, label).toContain("Accepted here: 0 to");
    expect(said, label).not.toContain("more than 0");
  }
});
