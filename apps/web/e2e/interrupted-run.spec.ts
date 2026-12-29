// Covers: REQ-107
// Leaving a tab while a run is in flight must not leave the Run button dead.
//
// The expert tabs are mounted one at a time and their answers are kept in memory, so a
// panel that is showing "Running..." when the reader switches tabs comes back showing
// "Running..." forever: the request it was waiting for resolved into a component that no
// longer existed, so nothing ever cleared the state, and the button stays disabled until
// the whole page is reloaded (docs/FAULT_LIST.md F-197). The doctor screen already
// recovered from this; the three expert tabs and the effect tab did not.
import { expect, test, type Page } from "@playwright/test";

const SLOW = 4000;

/** A server that answers slowly, so the tab can be left while the run is in flight. */
async function slowServer(page: Page, path: string, body: object) {
  await page.route(path, async (route) => {
    await new Promise((r) => setTimeout(r, SLOW));
    await route.fulfill({ json: body });
  });
}

function fakeEffectRun() {
  const times = [0, 1, 2, 3];
  const flat = times.map(() => 1);
  return {
    times_unit: "h" as const,
    times,
    concentration: { unit: "mg/L" as const, p05: flat, p50: flat, p95: flat },
    effect: { unit: "mmHg", p05: flat, p50: flat, p95: flat },
    effect_site: null,
    effect_explanation: "E = E0 + Emax x C / (EC50 + C).",
    spread_note: "The band is the pharmacokinetic spread only.",
    grade: "D",
    grade_reasons: [{ code: "USER_SUPPLIED_PARAMETERS", message: "typed in" }],
    assumptions: ["A-0034"],
    samples: 500,
    seed: 1,
    solver: "LSODA",
    disclaimer: "Decision support only.",
  };
}

function fakeInteractionRun() {
  const times = [0, 1, 2, 3];
  const flat = times.map(() => 1);
  const band = { unit: "mg/L" as const, p05: flat, p50: flat, p95: flat };
  return {
    times_unit: "h" as const,
    times,
    victim_alone: band,
    victim_with_perpetrator: band,
    auc_ratio: 1.2,
    auc_ratio_ci: [1.1, 1.3],
    cmax_ratio: 1.1,
    cmax_ratio_ci: [1.05, 1.2],
    classification: "weak",
    classification_note: "An example run.",
    mechanism_note: "Reversible inhibition.",
    grade: "D",
    grade_reasons: [{ code: "USER_SUPPLIED_PARAMETERS", message: "typed in" }],
    assumptions: ["A-0034"],
    samples: 500,
    seed: 1,
    solver: "LSODA",
    disclaimer: "Decision support only.",
  };
}

function fakeSimpleRun() {
  const times = [0, 1, 2, 3];
  const flat = times.map(() => 1);
  return {
    times_unit: "h" as const,
    times,
    concentration: { unit: "mg/L" as const, p05: flat, p50: flat, p95: flat },
    band_precision: 0.01,
    probability_in_window: "about half",
    probability_in_window_value: 0.5,
    probability_ci: [0.4, 0.6],
    window_definition: "the last dosing interval",
    grade: "D",
    grade_reasons: [{ code: "USER_SUPPLIED_PARAMETERS", message: "typed in" }],
    samples: 500,
    seed: 1,
    solver: "LSODA",
    worst_numerical_error: 1e-9,
    sensitivity: null,
    sensitivity_note: null,
  };
}

const CASES = [
  {
    name: "Effect (expert)",
    tab: "effect",
    api: "**/api/v1/demo/pd",
    body: fakeEffectRun(),
    fill: "Fill with example numbers",
    run: "Run",
  },
  {
    name: "Interactions (expert)",
    tab: "interaction",
    api: "**/api/v1/demo/interaction",
    body: fakeInteractionRun(),
    fill: "Fill in made-up example",
    run: "Run interaction",
  },
  {
    name: "Simple model",
    tab: "simple",
    api: "**/api/v1/demo/simulate",
    body: fakeSimpleRun(),
    fill: "Fill in made-up example",
    run: "Run simulation",
  },
] as const;

for (const c of CASES) {
  test(`${c.name}: leaving mid-run leaves a button that still works`, async ({
    page,
  }) => {
    await slowServer(page, c.api, c.body);
    await page.goto(`/simulate?tab=${c.tab}`);
    await page.getByRole("button", { name: c.fill }).click();
    await page.getByRole("button", { name: c.run, exact: true }).click();
    // Leave while it is still running.
    await page.getByRole("tab", { name: "Doctor screen" }).click();
    await page.waitForTimeout(SLOW + 500);
    await page.getByRole("tab", { name: c.name }).click();

    const button = page.getByRole("button", { name: c.run, exact: true });
    await expect(button).toBeVisible();
    await expect(button).toBeEnabled();
    await expect(page.getByRole("alert")).toContainText("interrupted");
  });
}
