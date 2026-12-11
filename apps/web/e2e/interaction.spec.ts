// Covers: REQ-003, REQ-004, REQ-042, REQ-080, REQ-082
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** Made-up responses in the API's shape. Arbitrary numbers, not real results. */
const DRUGS = [{ id: "midazolam", name: "Midazolam", routes: ["iv_bolus"], blocked_routes: {} }];

function fakeResult(sameDirection = true) {
  const times = Array.from({ length: 41 }, (_, i) => i * 6);
  const without = times.map((t) => (t < 96 ? 0 : 30 * Math.exp(-0.3 * (t - 96))));
  const withI = times.map((t) => (t < 96 ? 0 : 30 * Math.exp(-0.05 * (t - 96))));
  const band = (p: number[]) => ({ unit: "ug/L", p05: p.map((c) => c * 0.6), p50: p, p95: p.map((c) => c * 1.6) });
  return {
    drug: "Midazolam",
    perpetrator: "Made-up inhibitor",
    enzyme: "CYP3A",
    times_unit: "h",
    times,
    victim_start: 96,
    without: band(without),
    with_interaction: band(withI),
    perpetrator_unbound: times.map((t) => (t < 120 ? 50 : 50 * Math.exp(-0.1 * (t - 120)))),
    perpetrator_note: "Unbound plasma concentration of the other medicine. It has no spread.",
    enzyme_curve: {
      name: "CYP3A",
      reversible: times.map(() => 0.5),
      amount: times.map(() => 0.5),
      activity: times.map((t) => Math.max(0.01, Math.exp(-0.05 * t))),
    },
    auc_ratio: { p05: 4.3, p50: 5.7, p95: 6.05 },
    auc_window: "AUC of Midazolam plasma from its first dose (96 h) to 240 h",
    static_check: {
      peak_unbound_ug_l: 52,
      activity_at_peak: 0.0015,
      ratio_at_peak: 6.15,
      same_direction: sameDirection,
      formula: "a = A x B x C",
      note: "Static model, screening worst case.",
    },
    method: "Enzyme turnover coupled to the whole-body model.",
    citations: ["Fahmi 2009"],
    warnings: ["The enzyme was still changing when the victim drug started."],
    assumptions: ["A-0031", "A-0032", "A-0033"],
    grade: "D",
    grade_reasons: [
      { code: "PERPETRATOR_TYPED", message: "Made-up inhibitor: every value was typed in" },
      { code: "FM_TYPED", message: "fm was typed in" },
    ],
    samples: 1000,
    seed: 1,
  };
}

async function open(page: Page, result: object, seen?: object[]) {
  await page.route("**/api/v1/demo/clinician/drugs", (route) => route.fulfill({ json: DRUGS }));
  await page.route("**/api/v1/demo/clinician/interaction", async (route) => {
    seen?.push(route.request().postDataJSON() as object);
    await route.fulfill({ json: result });
  });
  await page.goto("/simulate");
  await page.getByRole("tab", { name: "Interactions (expert)" }).click();
  await expect(page.getByTestId("int-drug")).toBeVisible();
}

test("interactions tab is an expert test bench with nothing pre-filled", async ({ page }) => {
  const seen: object[] = [];
  await open(page, fakeResult(), seen);
  await expect(page.getByTestId("interaction-warning")).toContainText("grade D");
  for (const label of ["Age (30 to 100)", "Ki (unbound)", "Apparent clearance CL/F"]) {
    const box = page.getByLabel(label);
    if ((await box.count()) > 0) await expect(box).toHaveValue("");
  }
  await expect(page.getByLabel("Unbound fraction in plasma fu")).toHaveValue("");
  await expect(page.getByLabel("Share of the victim's liver clearance through it (fm)")).toHaveValue("");
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByTestId("interaction-results")).toHaveCount(0);
  expect(seen).toHaveLength(0);
});

test("made-up example is labelled and sends units with every value", async ({ page }) => {
  const seen: object[] = [];
  await open(page, fakeResult(), seen);
  await expect(page.getByTestId("int-drug")).toBeVisible();
  await page.getByTestId("interaction-example").click();
  await expect(page.getByTestId("interaction-example-note")).toContainText("describe no real drug");
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByTestId("interaction-results")).toBeVisible();
  const body = seen[0] as {
    victim: { exclusions: string[]; confirmed_none: boolean };
    perpetrator: { ki: { unit: string }; fu: { unit: string }; emax?: unknown };
    enzyme: { fm: { unit: string } };
  };
  expect(body.perpetrator.ki.unit).toBe("mg/L");
  expect(body.perpetrator.fu.unit).toBe("percent");
  expect(body.enzyme.fm.unit).toBe("percent");
  expect(body.perpetrator.emax).toBeUndefined();
  expect(body.victim.exclusions).toEqual([]);
});

test("results lead with the ratio band, the static check and grade D", async ({ page }) => {
  await open(page, fakeResult());
  await page.getByTestId("interaction-example").click();
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByTestId("interaction-grade")).toHaveText("Confidence grade D");
  await expect(page.getByTestId("auc-ratio")).toContainText("4.30× to 6.05×");
  await expect(page.getByTestId("static-check")).toContainText("6.15×");
  await expect(page.getByTestId("interaction-warnings")).toContainText("still changing");
  await expect(page.getByTestId("mixed-direction")).toHaveCount(0);
  await expect(page.getByTestId("band-chart")).toHaveCount(4);
  // The two curves with no spread on record draw no band.
  await expect(page.getByTestId("band-area")).toHaveCount(2);
});

test("mixed mechanisms say the static value is not a bound", async ({ page }) => {
  await open(page, fakeResult(false));
  await page.getByTestId("interaction-example").click();
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByTestId("mixed-direction")).toBeVisible();
});

test("a refusal from the server is shown as it is", async ({ page }) => {
  await page.route("**/api/v1/demo/clinician/drugs", (route) => route.fulfill({ json: DRUGS }));
  await page.route("**/api/v1/demo/clinician/interaction", (route) =>
    route.fulfill({ status: 422, json: { detail: "fm must be above 0 and at most 1" } }),
  );
  await page.goto("/simulate");
  await page.getByRole("tab", { name: "Interactions (expert)" }).click();
  await expect(page.getByTestId("int-drug")).toBeVisible();
  await page.getByTestId("interaction-example").click();
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByRole("alert")).toContainText("fm must be above 0");
});

for (const scheme of ["light", "dark"] as const) {
  test(`interaction results pass axe (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await open(page, fakeResult(false));
    await page.getByTestId("interaction-example").click();
    await page.getByRole("button", { name: "Run interaction" }).click();
    await expect(page.getByTestId("interaction-results")).toBeVisible();
    await page.getByTestId("interaction-working").locator("summary").click();
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
    expect(results.violations).toEqual([]);
  });
}
