// Covers: REQ-044, REQ-004, REQ-025
// The published effect screen: a drug effect on numbers nobody on the screen typed in.
//
// What this screen must never lose, whatever it looks like: that the numbers come from one
// paper and which table each is in, that the patient is checked against that paper's
// population, that the grade says what is still missing, and that the drugs which are NOT
// here say why. Those are the assertions below; the layout is free to change under them.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const MODEL = {
  model_id: "mepolizumab_eosinophils",
  name: "Mepolizumab, blood eosinophil count",
  source:
    "Characterization of the relationship between dose and blood eosinophil response (2015)",
  response_label: "Blood eosinophil count",
  response_unit: "1/nL",
  routes: ["iv_bolus"],
  blocked_routes: {
    subcutaneous:
      "The study did give it under the skin, but its clearance there is divided by a bioavailability the study did not measure.",
  },
  dose_unit: "mg",
  population_note:
    "70 adults with mild asthma, 18 to 63 years old and 42.0 to 160.0 kg, given it into a vein every 4 weeks.",
  model_note:
    "Model I of Dayneka, Garg and Jusko, with the Hill slope fixed to 1.",
};

const CATALOGUE = {
  models: [MODEL],
  blocked: [
    {
      drug: "warfarin (clotting factors, INR)",
      why: "The paper's equation writes Dose without saying whether that is the racemic dose or the S-enantiomer half of it, and the two differ by a factor of two in every concentration it predicts.",
    },
  ],
};

function fakeRun() {
  const times = [0, 24, 48, 72];
  return {
    model_id: "mepolizumab_eosinophils",
    name: "Mepolizumab, blood eosinophil count",
    times_unit: "h" as const,
    times,
    concentration: {
      unit: "mg/L" as const,
      p05: [18, 9, 5, 3],
      p50: [21, 11, 6, 4],
      p95: [25, 14, 8, 5],
    },
    response: {
      unit: "1/nL",
      p05: [0.4, 0.2, 0.12, 0.1],
      p50: [0.71, 0.4, 0.24, 0.18],
      p95: [1.3, 0.8, 0.5, 0.4],
    },
    response_label: "Blood eosinophil count",
    explanation:
      "The drug slows the making of the response. Blood eosinophil count starts at its published baseline of 0.71 per nanolitre and is lost at 0.414 per day.",
    population_note: MODEL.population_note,
    model_note: MODEL.model_note,
    spread_note:
      "The band is this one effect model over patients who differ in clearance and in the volume the drug spreads through.",
    parameters: [
      {
        key: "mepolizumab.pd_ic50",
        value: 1261,
        unit: "ng/mL",
        source: "Pouliquen et al. (2015), doi:10.5414/CP202446",
        source_locator: "Table 3, row 'IC_50 (ng/mL)': 1261 (878 - 1813)",
        note: null,
        verified: false,
      },
    ],
    grade: "C",
    grade_reasons: [
      {
        code: "UNVERIFIED_PARAMETERS",
        message: "nobody has checked these records against the paper yet",
      },
    ],
    assumptions: ["A-0048"],
    samples: 1000,
    seed: 11,
    solver: "LSODA",
    disclaimer: "Decision support only. Not a prescription.",
  };
}

async function withServer(page: Page, run: object = fakeRun()) {
  await page.route("**/api/v1/demo/published-pd/models", (r) =>
    r.fulfill({ json: CATALOGUE }),
  );
  await page.route("**/api/v1/demo/published-pd", (r) =>
    r.fulfill({ json: run }),
  );
}

async function open(page: Page) {
  await page.goto("/simulate?tab=published-effect");
  await expect(page.getByLabel("Published model")).toBeVisible();
}

async function runExample(page: Page) {
  await page
    .getByRole("button", { name: "Fill in the study's own arm" })
    .click();
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByTestId("published-pd-result")).toBeVisible();
}

test("says plainly that the numbers are published and that nothing is validated", async ({
  page,
}) => {
  await withServer(page);
  await open(page);
  const notice = page.getByTestId("published-warning");
  await expect(notice).toContainText("one published study");
  await expect(notice).toContainText("not validated");
});

test("names the model, what it is, and the people it was fitted to", async ({
  page,
}) => {
  await withServer(page);
  await open(page);
  await expect(page.getByTestId("model-note")).toContainText("Dayneka");
  await expect(page.getByTestId("population-note")).toContainText(
    "18 to 63 years old",
  );
});

test("offers only the route the study used, and says why the others are missing", async ({
  page,
}) => {
  await withServer(page);
  await open(page);
  await expect(page.getByRole("radio")).toHaveCount(1);
  await page
    .getByText("Why the other ways of giving it are not offered")
    .click();
  await expect(
    page.getByText(/bioavailability the study did not measure/),
  ).toBeVisible();
});

test("the age box carries the study's own range, cited to the paper", async ({
  page,
}) => {
  await withServer(page);
  await open(page);
  const hint = page.locator('li[data-kind="validity"]');
  await expect(hint).toContainText("18");
  await expect(hint).toContainText("63");
  await expect(hint).toContainText("dose and blood eosinophil response");
});

const RANGES = {
  note: "Made-up ranges in the server's own shape.",
  fields: [
    {
      field: "dose",
      ranges: [
        {
          kind: "plausible",
          label: "What the engine takes",
          low: 0.0001,
          high: 50000,
          unit: "mg",
          source: "vp_api.ranges",
          qualifier: null,
        },
      ],
    },
    {
      field: "dose_interval",
      ranges: [
        {
          kind: "plausible",
          label: "What the engine takes",
          low: 0,
          high: 8760,
          unit: "h",
          source: "vp_api.ranges",
          qualifier: null,
        },
      ],
    },
  ],
};

test("every box says what it will take, with the hour limits said in days", async ({
  page,
}) => {
  await withServer(page);
  await page.route("**/api/v1/demo/ranges", (r) => r.fulfill({ json: RANGES }));
  await open(page);
  const hints = page.locator("li[data-kind]");
  await expect(hints.filter({ hasText: "50,000 mg" })).toHaveCount(1);
  // The server states the interval in hours and this screen asks for days, so 8,760 h is
  // shown as 365 days. An hour figure beside a box labelled days would be worse than none.
  await expect(hints.filter({ hasText: "365 days" })).toHaveCount(1);
  await expect(hints.filter({ hasText: "8,760" })).toHaveCount(0);
});

test("sends the patient and the schedule, and nothing else", async ({
  page,
}) => {
  await withServer(page);
  await open(page);
  const sent = page.waitForRequest(
    (r) =>
      r.url().endsWith("/api/v1/demo/published-pd") && r.method() === "POST",
  );
  await runExample(page);
  const body = JSON.parse((await sent).postData() ?? "{}") as Record<
    string,
    unknown
  >;
  expect(body).toEqual({
    model_id: "mepolizumab_eosinophils",
    route: "iv_bolus",
    dose: { value: 75, unit: "mg" },
    interval: { value: 28, unit: "day" },
    number_of_doses: 3,
    horizon: { value: 140, unit: "day" },
    age: { value: 42, unit: "year" },
    weight: { value: 75, unit: "kg" },
    samples: 1000,
    seed: 11,
  });
});

test("draws the response in its own unit, not in mg/L", async ({ page }) => {
  await withServer(page);
  await open(page);
  await runExample(page);
  await expect(
    page.getByText("Blood eosinophil count over time"),
  ).toBeVisible();
  await expect(
    page.getByText("Drug level in the blood over time"),
  ).toBeVisible();
});

test("shows the formula in words with its own numbers", async ({ page }) => {
  await withServer(page);
  await open(page);
  await runExample(page);
  await expect(page.getByTestId("explanation")).toContainText("0.414 per day");
});

test("every number is listed with the table it is printed in", async ({
  page,
}) => {
  await withServer(page);
  await open(page);
  await runExample(page);
  await page
    .getByText(/Every number this used, and where it is printed/)
    .click();
  const row = page.locator('[data-testid="parameters"] tbody tr').first();
  await expect(row).toContainText("mepolizumab.pd_ic50");
  await expect(row).toContainText("Table 3");
  await expect(row).toContainText("not yet");
});

test("on a phone the table scrolls sideways instead of clipping its last column", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await withServer(page);
  await open(page);
  await runExample(page);
  await page
    .getByText(/Every number this used, and where it is printed/)
    .click();
  // The locator column is the reason the table exists, so on a narrow screen it has to be
  // reachable rather than clipped away (F-199, and F-054 before it). A real run has 17 rows
  // with long locators; this mock has one, so the check is that the scroller is in place
  // and the column is on screen, not that this particular table overflows.
  const box = page.locator('[data-testid="parameters"] .overflow-x-auto');
  await expect(box).toHaveCount(1);
  await box.evaluate((el) => el.scrollTo({ left: el.scrollWidth }));
  const cell = page
    .locator('[data-testid="parameters"] tbody tr')
    .first()
    .locator("td")
    .nth(2);
  await expect(cell).toContainText("Table 3");
  const seen = await cell.boundingBox();
  expect(seen).not.toBeNull();
  expect(seen?.x ?? -1).toBeGreaterThanOrEqual(0);
  expect((seen?.x ?? 0) + (seen?.width ?? 0)).toBeLessThanOrEqual(391);
});

test("says why the grade is not higher", async ({ page }) => {
  await withServer(page);
  await open(page);
  await runExample(page);
  await expect(page.getByText(/graded C, and not higher/)).toBeVisible();
  await expect(
    page.getByText(/nobody has checked these records/),
  ).toBeVisible();
});

test("spells the assumption out rather than leaving a code", async ({
  page,
}) => {
  await withServer(page);
  await open(page);
  await runExample(page);
  const item = page.getByRole("listitem").filter({ hasText: "A-0048" });
  await expect(item).toContainText("PRODUCTION");
});

test("says what the band is and what it is not", async ({ page }) => {
  await withServer(page);
  await open(page);
  await runExample(page);
  await expect(page.getByTestId("spread-note")).toContainText(
    "differ in clearance",
  );
});

test("lists the drugs that are not here, with the reason for each", async ({
  page,
}) => {
  await withServer(page);
  await open(page);
  await page.getByText(/Drugs that are not here, and why/).click();
  await expect(
    page.getByText(/factor of two in every concentration/),
  ).toBeVisible();
});

test("a patient outside the study's population is refused before anything is sent", async ({
  page,
}) => {
  await withServer(page);
  await open(page);
  await page
    .getByRole("button", { name: "Fill in the study's own arm" })
    .click();
  let sent = false;
  page.on("request", (r) => {
    if (r.url().endsWith("/api/v1/demo/published-pd") && r.method() === "POST")
      sent = true;
  });
  await page.getByRole("spinbutton", { name: "Age (years)" }).fill("9");
  await expect(page.getByTestId("field-message").first()).toContainText(
    "outside the range",
  );
  await page.getByRole("button", { name: "Run", exact: true }).click();
  expect(sent).toBe(false);
});

test("a refusal the screen cannot predict is shown in the server's own words", async ({
  page,
}) => {
  await page.route("**/api/v1/demo/published-pd/models", (r) =>
    r.fulfill({ json: CATALOGUE }),
  );
  await page.route("**/api/v1/demo/published-pd", (r) =>
    r.fulfill({
      status: 422,
      json: {
        detail:
          "the horizon must reach the end of the last dosing interval, which is 84 days.",
      },
    }),
  );
  await open(page);
  await page
    .getByRole("button", { name: "Fill in the study's own arm" })
    .click();
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("last dosing interval");
});

test("an unreachable server is said so, not left spinning", async ({
  page,
}) => {
  await page.route("**/api/v1/demo/published-pd/models", (r) =>
    r.fulfill({ json: CATALOGUE }),
  );
  await page.route("**/api/v1/demo/published-pd", (r) => r.abort("failed"));
  await open(page);
  await page
    .getByRole("button", { name: "Fill in the study's own arm" })
    .click();
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("could not be reached");
});

test("an edited field marks the result stale instead of leaving it looking current", async ({
  page,
}) => {
  await withServer(page);
  await open(page);
  await runExample(page);
  await page.getByRole("spinbutton", { name: "Dose (mg)" }).fill("250");
  await expect(page.getByTestId("stale-result")).toBeVisible();
});

test("Clear empties the form and takes the result away", async ({ page }) => {
  await withServer(page);
  await open(page);
  await runExample(page);
  await page.getByRole("button", { name: "Clear" }).click();
  await expect(page.getByTestId("published-pd-result")).toHaveCount(0);
  await expect(page.getByRole("spinbutton", { name: "Dose (mg)" })).toHaveValue(
    "",
  );
});

for (const dark of [false, true]) {
  test(`no accessibility violations, ${dark ? "dark" : "light"}`, async ({
    page,
  }) => {
    await withServer(page);
    await page.emulateMedia({ colorScheme: dark ? "dark" : "light" });
    await open(page);
    await runExample(page);
    const r = await new AxeBuilder({ page }).analyze();
    expect(r.violations).toEqual([]);
  });
}

test("fits a 390 px phone with nothing cut off sideways", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await withServer(page);
  await open(page);
  await runExample(page);
  const over = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  expect(over).toBeLessThanOrEqual(1);
});
