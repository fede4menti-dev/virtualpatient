// Covers: REQ-044, REQ-050, REQ-105
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** A made-up answer in the endpoint's shape: a blood pressure falling as a level rises. */
function fakeRun(withSite = false) {
  const times = Array.from({ length: 25 }, (_, i) => i * 2);
  const c = times.map((t) => 2 * Math.exp(-0.1 * t));
  const e = c.map((x) => 120 - (40 * x) / (1 + x));
  return {
    times_unit: "h" as const,
    times,
    concentration: {
      unit: "mg/L" as const,
      p05: c.map((x) => x * 0.7),
      p50: c,
      p95: c.map((x) => x * 1.4),
    },
    effect: {
      unit: "mmHg",
      p05: e.map((x) => x - 6),
      p50: e,
      p95: e.map((x) => x + 6),
    },
    effect_site: withSite
      ? {
          unit: "mg/L" as const,
          p05: c.map((x) => x * 0.5),
          p50: c.map((x) => x * 0.8),
          p95: c.map((x) => x * 1.1),
        }
      : null,
    effect_explanation:
      "E = E0 + Emax x C / (EC50 + C), with E0 = 120 mmHg, Emax = -40 mmHg and EC50 = 1 mg/L, driven by the plasma concentration C.",
    spread_note:
      "The band is this one effect model over patients who differ in clearance and volume. It is not the uncertainty in the effect model itself.",
    grade: "D",
    grade_reasons: [
      {
        code: "USER_SUPPLIED_PARAMETERS",
        message: "every number here was typed in on this screen",
      },
      {
        code: "NO_VALIDATED_MODEL",
        message:
          "no drug in the knowledge base has a pharmacodynamic model yet",
      },
    ],
    assumptions: ["A-0034", "A-0047"],
    samples: 500,
    seed: 1,
    solver: "LSODA rtol=1e-06 atol=1e-08",
    disclaimer: "Decision support only. Not a prescription.",
  };
}

async function openTab(page: Page) {
  await page.goto("/simulate?tab=effect");
  await expect(page.getByTestId("effect-warning")).toBeVisible();
}

async function runExample(
  page: Page,
  sent: unknown[] = [],
  body: object = fakeRun(),
  status = 200,
) {
  await page.route("**/api/v1/demo/pd", async (route) => {
    sent.push(route.request().postDataJSON());
    await route.fulfill({ status, json: body });
  });
  await openTab(page);
  await page.getByRole("button", { name: "Fill with example numbers" }).click();
  await page.getByRole("button", { name: "Run", exact: true }).click();
}

test("the tab is reachable and says every number on it is the reader's own", async ({
  page,
}) => {
  await openTab(page);
  await expect(page.getByTestId("effect-warning")).toContainText(
    "No medicine in this knowledge base has a sourced effect model",
  );
});

test("an empty form sends nothing and the browser marks the first box", async ({
  page,
}) => {
  const sent: unknown[] = [];
  await page.route("**/api/v1/demo/pd", async (route) => {
    sent.push(route.request().postDataJSON());
    await route.fulfill({ json: fakeRun() });
  });
  await openTab(page);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  // The boxes are required, so the browser's own check stops the submit before any of this
  // screen's code runs. That is the first line of defence; the sentences below are the
  // second, for everything the browser cannot know.
  expect(sent).toHaveLength(0);
  await expect(
    page.getByLabel("Dose", { exact: false }).first(),
  ).toHaveJSProperty("validity.valueMissing", true);
});

test("a filled form with no effect unit is refused in words, not sent", async ({
  page,
}) => {
  const sent: unknown[] = [];
  await page.route("**/api/v1/demo/pd", async (route) => {
    sent.push(route.request().postDataJSON());
    await route.fulfill({ json: fakeRun() });
  });
  await openTab(page);
  await page.getByRole("button", { name: "Fill with example numbers" }).click();
  await page.getByLabel("What the effect is measured in").fill("");
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(
    "Say what the effect is measured in",
  );
  expect(sent).toHaveLength(0);
});

test("the effect is drawn in the unit the reader named, not in mg/L", async ({
  page,
}) => {
  await runExample(page);
  await expect(page.getByText("Effect over time (mmHg)")).toBeVisible();
  await expect(page.getByText("Blood level over time")).toBeVisible();
});

test("the formula that ran is shown with the numbers it used", async ({
  page,
}) => {
  await runExample(page);
  // The first match is the sentence under the charts; the second is assumption A-0034,
  // which quotes the same formula.
  const said = page.getByText("E = E0 + Emax").first();
  await expect(said).toContainText("120 mmHg");
  await expect(said).toContainText("1 mg/L");
});

test("the band is explained as patient variability, not as effect uncertainty", async ({
  page,
}) => {
  await runExample(page);
  await expect(page.getByTestId("spread-note")).toContainText(
    "not the uncertainty in the effect model itself",
  );
});

test("the grade and both of its reasons are shown as sentences", async ({
  page,
}) => {
  await runExample(page);
  await expect(
    page.getByRole("heading", {
      name: "Why this result is graded D, and not higher",
    }),
  ).toBeVisible();
  await expect(page.getByText("typed in on this screen")).toBeVisible();
  await expect(
    page.getByText("no drug in the knowledge base has a pharmacodynamic model"),
  ).toBeVisible();
});

test("both assumptions are spelled out, not left as codes", async ({
  page,
}) => {
  await runExample(page);
  await expect(page.getByText("A-0034:")).toBeVisible();
  await expect(
    page.getByRole("listitem").filter({ hasText: "A-0047:" }),
  ).toContainText("is a LABEL the reader writes");
  await expect(
    page.getByRole("listitem").filter({ hasText: "A-0034:" }),
  ).toContainText("sigmoid Emax");
});

test("a direct-effect run sends the Emax block and no effect compartment", async ({
  page,
}) => {
  const sent: unknown[] = [];
  await runExample(page, sent);
  await expect(page.getByTestId("spread-note")).toBeVisible();
  expect(sent).toHaveLength(1);
  const body = sent[0] as {
    effect: Record<string, unknown>;
    route: string;
    samples: number;
  };
  expect(body.route).toBe("iv_bolus");
  expect(body.samples).toBe(500);
  expect(body.effect.kind).toBe("sigmoid_emax");
  expect(body.effect.effect_unit).toBe("mmHg");
  expect(body.effect.e0).toBe(120);
  expect(body.effect.emax).toBe(-40);
  expect(body.effect.ke0).toBeUndefined();
});

test("ticking the lag sends ke0 and draws the effect-site curve", async ({
  page,
}) => {
  const sent: unknown[] = [];
  await page.route("**/api/v1/demo/pd", async (route) => {
    sent.push(route.request().postDataJSON());
    await route.fulfill({ json: fakeRun(true) });
  });
  await openTab(page);
  await page.getByRole("button", { name: "Fill with example numbers" }).click();
  await page.getByLabel("The effect lags behind the blood level").check();
  await page.getByLabel("How fast the effect site fills").fill("0.2");
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByText("Effect-site level over time")).toBeVisible();
  const body = sent[0] as { effect: { ke0?: { value: number; unit: string } } };
  expect(body.effect.ke0).toEqual({ value: 0.2, unit: "1/h" });
});

test("choosing the indirect model asks for its own numbers and sends them", async ({
  page,
}) => {
  const sent: unknown[] = [];
  await page.route("**/api/v1/demo/pd", async (route) => {
    sent.push(route.request().postDataJSON());
    await route.fulfill({ json: fakeRun() });
  });
  await openTab(page);
  await page.getByRole("button", { name: "Fill with example numbers" }).click();
  await page.getByLabel("Which effect model").selectOption("indirect_response");
  await expect(page.getByLabel("Production rate (kin)")).toBeVisible();
  await expect(page.getByLabel("Most the drug can block")).toBeVisible();
  await page.getByRole("button", { name: "Run", exact: true }).click();
  const body = sent[0] as { effect: Record<string, unknown> };
  expect(body.effect.kind).toBe("indirect_response");
  expect(body.effect.indirect_kind).toBe("I");
  expect(body.effect.kin).toBe(10);
  expect(body.effect.max_effect).toEqual({
    value: 0.8,
    unit: "dimensionless",
  });
});

test("each of the four indirect models says in words which way it moves", async ({
  page,
}) => {
  await openTab(page);
  await page.getByLabel("Which effect model").selectOption("indirect_response");
  for (const [value, words] of [
    ["I", "falls below its baseline"],
    ["II", "rises above its baseline"],
    ["III", "speeds the response's production"],
    ["IV", "speeds the response's loss"],
  ] as const) {
    await page.getByLabel("Which of the four").selectOption(value);
    await expect(page.getByText(words)).toBeVisible();
  }
});

test("switching to the indirect model renames the half-effect box", async ({
  page,
}) => {
  await openTab(page);
  await expect(
    page.getByLabel("Concentration for half of it (EC50)"),
  ).toBeVisible();
  await page.getByLabel("Which effect model").selectOption("indirect_response");
  await expect(
    page.getByLabel("Concentration for half of it (IC50)"),
  ).toBeVisible();
  await page.getByLabel("Which of the four").selectOption("III");
  await expect(
    page.getByLabel("Concentration for half of it (SC50)"),
  ).toBeVisible();
});

test("the oral route asks for the three numbers it needs", async ({ page }) => {
  await openTab(page);
  await expect(page.getByLabel("Bioavailability")).toBeHidden();
  await page.getByLabel("By mouth (first-order absorption)").check();
  await expect(page.getByLabel("Absorption rate, median")).toBeVisible();
  await expect(page.getByLabel("Bioavailability")).toBeVisible();
});

test("a refusal from the server is shown as the server worded it", async ({
  page,
}) => {
  await runExample(
    page,
    [],
    { detail: "the Hill coefficient must be above 0" },
    422,
  );
  await expect(page.getByRole("alert")).toContainText(
    "the Hill coefficient must be above 0",
  );
});

test("an unreachable server says so instead of showing nothing", async ({
  page,
}) => {
  await page.route("**/api/v1/demo/pd", (r) => r.abort());
  await openTab(page);
  await page.getByRole("button", { name: "Fill with example numbers" }).click();
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(
    "demo server could not be reached",
  );
});

test("a server without the endpoint says it is an older version", async ({
  page,
}) => {
  await page.route("**/api/v1/demo/pd", (r) =>
    r.fulfill({ status: 404, json: { detail: "Not Found" } }),
  );
  await page.route("**/health", (r) => r.fulfill({ json: { ok: true } }));
  await openTab(page);
  await page.getByRole("button", { name: "Fill with example numbers" }).click();
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("an older version");
});

test("editing a box after a run marks the result out of date", async ({
  page,
}) => {
  await runExample(page);
  await expect(page.getByTestId("spread-note")).toBeVisible();
  await page.getByLabel("Dose", { exact: false }).first().fill("200");
  await expect(page.getByTestId("stale-result")).toBeVisible();
});

test("clearing empties the form and takes the result away", async ({
  page,
}) => {
  await runExample(page);
  await expect(page.getByTestId("spread-note")).toBeVisible();
  await page.getByRole("button", { name: "Clear" }).click();
  await expect(page.getByTestId("spread-note")).toBeHidden();
  await expect(page.getByLabel("What the effect is measured in")).toHaveValue(
    "",
  );
});

test("no axe violations, light and dark", async ({ page }) => {
  await runExample(page);
  for (const theme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: theme });
    const r = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(r.violations, `${theme}: ${JSON.stringify(r.violations)}`).toEqual(
      [],
    );
  }
});

test("a 390 px phone has no sideways overflow", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await runExample(page);
  const over = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(over).toBeLessThanOrEqual(0);
});

test("an effect that goes below zero is drawn, not clipped off the chart", async ({
  page,
}) => {
  // A signed Emax with a baseline of zero puts the whole curve below the axis. A chart that
  // anchors at zero would draw a blank panel and the reader would see no effect at all.
  const body = fakeRun();
  body.effect = {
    unit: "points",
    p05: body.effect.p50.map((e) => e - 120 - 8),
    p50: body.effect.p50.map((e) => e - 120),
    p95: body.effect.p50.map((e) => e - 120 + 8),
  };
  await runExample(page, [], body);
  await expect(page.getByText("Effect over time (points)")).toBeVisible();
  // The axis must reach below zero. A bounding box proves nothing here (the browser clamps
  // a clipped path to its SVG), so read the axis labels: with a floor stuck at zero the
  // lowest label is 0 and the whole curve is under the chart.
  const chart = page
    .locator("figure")
    .filter({ hasText: "Effect over time (points)" })
    .first();
  const labels = await chart.locator("svg text").allTextContents();
  const numbers = labels
    .map((t) => Number((t ?? "").replace(/,/g, "").replace(/\u2212/g, "-")))
    .filter((n) => Number.isFinite(n));
  expect(Math.min(...numbers)).toBeLessThan(0);
});
