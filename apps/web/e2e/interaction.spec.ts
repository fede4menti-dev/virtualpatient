// Covers: REQ-003, REQ-004, REQ-042, REQ-097, REQ-080, REQ-082
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { DRUGS, ROUTES } from "./fixtures/doctor";

// The drug list and the route registry come from the one shared fixture. This file kept its
// own copy, which had drifted to a single route, so a screen that offered only intravenous
// bolus looked correct here (F-219).

function fakeResult(sameDirection = true) {
  const times = Array.from({ length: 41 }, (_, i) => i * 6);
  const without = times.map((t) =>
    t < 96 ? 0 : 30 * Math.exp(-0.3 * (t - 96)),
  );
  const withI = times.map((t) =>
    t < 96 ? 0 : 30 * Math.exp(-0.05 * (t - 96)),
  );
  const band = (p: number[]) => ({
    unit: "ug/L",
    p05: p.map((c) => c * 0.6),
    p50: p,
    p95: p.map((c) => c * 1.6),
  });
  const curve = (name: string, k: number) => ({
    name,
    reversible: times.map(() => 0.5),
    amount: times.map(() => 0.5),
    activity: times.map((t) => Math.max(0.01, Math.exp(-k * t))),
  });
  return {
    drug: "Midazolam",
    times_unit: "h",
    times,
    victim_start: 96,
    schedule: [
      {
        name: "Midazolam",
        role: "victim",
        dose: "2 mg",
        route: "IV bolus",
        times: [96],
        infusion_hours: null,
      },
      {
        name: "Made-up inhibitor",
        role: "other",
        dose: "200 mg",
        route: "by mouth",
        times: times.slice(0, 10).map((t) => t * 2),
        infusion_hours: null,
      },
      {
        name: "Made-up second inhibitor",
        role: "other",
        dose: "100 mg",
        route: "by mouth",
        times: [24, 36, 48, 60, 72, 84],
        infusion_hours: null,
      },
    ],
    without: band(without),
    with_interaction: band(withI),
    medicines: [
      {
        name: "Made-up inhibitor",
        start: 0,
        unbound: times.map((t) =>
          t < 120 ? 50 : 50 * Math.exp(-0.1 * (t - 120)),
        ),
        peak_unbound_ug_l: 52,
        alone: { p05: 3.1, p50: 4.2, p95: 4.9 },
        static_alone: 5.5,
        effects: [
          "CYP3A: reversible inhibition (Ki 10 µg/L), inactivation (kinact 1 /h, KI 50 µg/L)",
        ],
      },
      {
        name: "Made-up second inhibitor",
        start: 24,
        unbound: times.map((t) => (t < 24 ? 0 : 20)),
        peak_unbound_ug_l: 20,
        alone: { p05: 1.1, p50: 1.2, p95: 1.3 },
        static_alone: 1.25,
        effects: ["CYP2C: reversible inhibition (Ki 20 µg/L)"],
      },
    ],
    medicines_note:
      "Unbound plasma concentration of each other medicine. It has no spread.",
    enzymes: [curve("CYP3A", 0.05), curve("CYP2C", 0.01)],
    auc_ratio: { p05: 4.3, p50: 5.7, p95: 6.05 },
    combination_note: "Together is not the product of the single ratios.",
    auc_window: "AUC of Midazolam plasma from its first dose (96 h) to 240 h",
    static_check: {
      activity_at_peak: { CYP3A: 0.0015, CYP2C: 0.5 },
      ratio_at_peak: 6.15,
      same_direction: sameDirection,
      formula: "a = A x B x C",
      note: "Static model, screening worst case.",
    },
    method: "Enzyme turnover coupled to the whole-body model.",
    citations: ["Fahmi 2009"],
    warnings: ["CYP3A was still changing when the victim drug started."],
    assumptions: ["A-0031", "A-0032", "A-0033", "A-0042"],
    grade: "D",
    grade_reasons: [
      {
        code: "PERPETRATOR_TYPED",
        message:
          "Made-up inhibitor, Made-up second inhibitor: every value was typed in",
      },
      { code: "FM_TYPED", message: "fm was typed in" },
    ],
    samples: 1000,
    seed: 1,
  };
}

async function open(page: Page, result: object, seen?: object[]) {
  await page.route("**/api/v1/demo/clinician/drugs", (route) =>
    route.fulfill({ json: DRUGS }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (route) =>
    route.fulfill({ json: ROUTES }),
  );
  await page.route("**/api/v1/demo/clinician/interaction", async (route) => {
    seen?.push(route.request().postDataJSON() as object);
    await route.fulfill({ json: result });
  });
  await page.goto("/simulate");
  await page.getByRole("tab", { name: "Interactions (expert)" }).click();
  await expect(page.getByTestId("int-drug")).toBeVisible();
}

test("interactions tab is an expert test bench with nothing pre-filled", async ({
  page,
}) => {
  const seen: object[] = [];
  await open(page, fakeResult(), seen);
  await expect(page.getByTestId("interaction-warning")).toContainText(
    "grade D",
  );
  for (const label of ["Age", "Ki (unbound)", "Apparent clearance CL/F"]) {
    const box = page.getByLabel(label);
    if ((await box.count()) > 0) await expect(box).toHaveValue("");
  }
  await expect(page.getByLabel("Unbound fraction in plasma fu")).toHaveValue(
    "",
  );
  await expect(
    page.getByLabel("Share of the victim's liver clearance through it (fm)"),
  ).toHaveValue("");
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByTestId("interaction-results")).toHaveCount(0);
  expect(seen).toHaveLength(0);
});

test("made-up example is labelled and sends units with every value", async ({
  page,
}) => {
  const seen: object[] = [];
  await open(page, fakeResult(), seen);
  await expect(page.getByTestId("int-drug")).toBeVisible();
  await page.getByTestId("interaction-example").click();
  await expect(page.getByTestId("interaction-example-note")).toContainText(
    "describe no real drug",
  );
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByTestId("interaction-results")).toBeVisible();
  const body = seen[0] as {
    victim: { exclusions: string[]; confirmed_none: boolean };
    medicines: {
      name: string;
      start: { value: number; unit: string };
      fu: { unit: string };
      effects: {
        enzyme: string;
        ki?: { unit: string };
        kinact?: { unit: string };
        emax?: unknown;
      }[];
    }[];
    enzymes: { name: string; fm: { unit: string } }[];
  };
  expect(body.medicines).toHaveLength(2);
  expect(body.enzymes).toHaveLength(2);
  const [first, second] = body.medicines;
  expect(first!.effects[0]!.ki!.unit).toBe("mg/L");
  expect(first!.effects[0]!.kinact!.unit).toBe("1/h");
  expect(first!.effects[0]!.emax).toBeUndefined();
  expect(first!.fu.unit).toBe("percent");
  expect(second!.start).toEqual({ value: 24, unit: "h" });
  // Each effect names an enzyme from the list, and only enzymes it acts on are sent.
  expect(first!.effects.map((e) => e.enzyme)).toEqual([body.enzymes[0]!.name]);
  expect(second!.effects.map((e) => e.enzyme)).toEqual([body.enzymes[1]!.name]);
  for (const e of body.enzymes) expect(e.fm.unit).toBe("percent");
  expect(body.victim.exclusions).toEqual([]);
});

test("results lead with the ratio band, the static check and grade D", async ({
  page,
}) => {
  await open(page, fakeResult());
  await page.getByTestId("interaction-example").click();
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByTestId("interaction-grade")).toHaveText(
    "Confidence grade D",
  );
  await expect(page.getByTestId("auc-ratio")).toContainText("4.3× to 6.05×");
  await expect(page.getByTestId("static-check")).toContainText("6.15×");
  await expect(page.getByTestId("interaction-warnings")).toContainText(
    "still changing",
  );
  await expect(page.getByTestId("mixed-direction")).toHaveCount(0);
  // Victim without and with, then one curve per other medicine and per enzyme.
  await expect(page.getByTestId("band-chart")).toHaveCount(6);
  // Only the victim's curves have a spread on record; the typed ones draw no band.
  await expect(page.getByTestId("band-area")).toHaveCount(2);
});

test("the matrix shows each medicine alone, all together, and says what is not modelled", async ({
  page,
}) => {
  await open(page, fakeResult());
  await page.getByTestId("interaction-example").click();
  await page.getByRole("button", { name: "Run interaction" }).click();
  const matrix = page.getByTestId("interaction-matrix");
  await expect(matrix.getByRole("columnheader")).toHaveText([
    "Exposure of ↓, changed by →",
    "Midazolam",
    "Made-up inhibitor",
    "Made-up second inhibitor",
    "All together",
  ]);
  await expect(matrix.getByTestId("matrix-cell-1")).toContainText("4.2×");
  await expect(matrix.getByTestId("matrix-cell-1")).toContainText(
    "3.1× to 4.9×",
  );
  await expect(matrix.getByTestId("matrix-cell-1")).toContainText(
    "static 5.5×",
  );
  await expect(matrix.getByTestId("matrix-cell-2")).toContainText(
    "CYP2C: reversible inhibition",
  );
  await expect(matrix.getByTestId("matrix-together")).toContainText("5.7×");
  // 3 rows × 4 cells = 12: 3 same-medicine cells and 3 modelled (the victim's row), so 6 say
  // "Not modelled".
  await expect(matrix.getByRole("cell", { name: "Same medicine" })).toHaveCount(
    3,
  );
  await expect(matrix.getByRole("cell", { name: "Not modelled" })).toHaveCount(
    6,
  );
  await expect(matrix.getByTestId("combination-note")).toBeVisible();
});

test("the timeline shows every planned dose, then every simulated dose", async ({
  page,
}) => {
  await open(page, fakeResult());
  await expect(page.getByTestId("planned-timeline")).toHaveCount(0);
  await page.getByTestId("interaction-example").click();
  const planned = page.getByTestId("planned-timeline");
  await expect(planned.getByTestId("timeline-row")).toHaveCount(3);
  await expect(
    planned.getByRole("img", {
      name: /^Midazolam: 2 mg Intravenous bolus, at 96 h$/,
    }),
  ).toBeVisible();
  await expect(
    planned.getByRole("img", {
      name: /^Made-up second inhibitor: 100 mg Oral, at 24, 36, 48, 60, 72 and 84 h$/,
    }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Run interaction" }).click();
  const done = page
    .getByTestId("interaction-results")
    .getByTestId("dose-timeline");
  await expect(done.getByTestId("timeline-row")).toHaveCount(3);
  await done.getByText("Show the doses as a table").click();
  await expect(done.getByTestId("timeline-table")).toContainText(
    "24, 36, 48, 60, 72, 84",
  );
});

test("medicines and enzymes can be added and removed, within the limits", async ({
  page,
}) => {
  await open(page, fakeResult());
  const addMed = page.getByRole("button", { name: "Add another medicine" });
  const addEnz = page.getByRole("button", { name: "Add an enzyme" });
  for (let i = 0; i < 3; i++) await addMed.click();
  await expect(page.getByTestId("medicine-row")).toHaveCount(4);
  await expect(addMed).toBeDisabled();
  for (let i = 0; i < 3; i++) await addEnz.click();
  await expect(page.getByTestId("enzyme-row")).toHaveCount(4);
  await expect(addEnz).toBeDisabled();
  // Every medicine has one effect section per enzyme; removing an enzyme removes its sections.
  await expect(page.getByTestId("effect")).toHaveCount(16);
  await page.getByRole("button", { name: "Remove enzyme 2" }).click();
  await expect(page.getByTestId("effect")).toHaveCount(12);
  await page.getByRole("button", { name: "Remove other medicine 3" }).click();
  await expect(page.getByTestId("medicine-row")).toHaveCount(3);
  await expect(addMed).toBeEnabled();
});

test("a missing value is caught on its medicine, and nothing is sent", async ({
  page,
}) => {
  const seen: object[] = [];
  await open(page, fakeResult(), seen);
  await page.getByTestId("interaction-example").click();
  const second = page.getByRole("group", { name: "Other medicine 2" });
  // An empty number is stopped by the browser on the field itself.
  const cl = second.getByLabel("Apparent clearance CL/F");
  await cl.fill("");
  await page.getByRole("button", { name: "Run interaction" }).click();
  expect(
    await cl.evaluate((el) => (el as HTMLInputElement).validity.valueMissing),
  ).toBe(true);
  await cl.fill("5");
  // A medicine with no mechanism ticked is named in the message.
  await second
    .getByRole("group", { name: /^Effect on CYP2C/ })
    .getByLabel("Reversible inhibition")
    .uncheck();
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByRole("alert")).toHaveText(
    "Other medicine 2: tick at least one mechanism on an enzyme.",
  );
  expect(seen).toHaveLength(0);
});

test("results fit a phone: only the matrix scrolls sideways, inside its own box", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, fakeResult());
  await page.getByTestId("interaction-example").click();
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByTestId("interaction-results")).toBeVisible();
  const wide = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  expect(wide).toBeLessThanOrEqual(0);
  const box = page.getByTestId("interaction-matrix").getByRole("region");
  await expect(box).toHaveAttribute("tabindex", "0");
});

test("mixed mechanisms say the static value is not a bound", async ({
  page,
}) => {
  await open(page, fakeResult(false));
  await page.getByTestId("interaction-example").click();
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByTestId("mixed-direction")).toBeVisible();
});

test("a refusal from the server is shown as it is", async ({ page }) => {
  await page.route("**/api/v1/demo/clinician/drugs", (route) =>
    route.fulfill({ json: DRUGS }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (route) =>
    route.fulfill({ json: ROUTES }),
  );
  await page.route("**/api/v1/demo/clinician/interaction", (route) =>
    route.fulfill({
      status: 422,
      json: { detail: "fm must be above 0 and at most 1" },
    }),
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
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(results.violations).toEqual([]);
  });
}

test("Enter in a field does not start the run, and a run can be stopped", async ({
  page,
}) => {
  // Covers: REQ-104
  let release: () => void = () => {};
  const held = new Promise<void>((r) => {
    release = r;
  });
  let sent = 0;
  await page.route("**/api/v1/demo/clinician/drugs", (route) =>
    route.fulfill({ json: DRUGS }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (route) =>
    route.fulfill({ json: ROUTES }),
  );
  await page.route("**/api/v1/demo/clinician/interaction", async (route) => {
    sent += 1;
    await held;
    await route.fulfill({ json: fakeResult() });
  });
  await page.goto("/simulate");
  await page.getByRole("tab", { name: "Interactions (expert)" }).click();
  await page.getByTestId("interaction-example").click();

  // A stray Enter on a forty-field form must not start an eighty-second run.
  await page.getByLabel("Age (years)").press("Enter");
  await expect(page.getByTestId("interaction-stop")).toBeHidden();
  expect(sent).toBe(0);

  await page.getByRole("button", { name: "Run interaction" }).click();
  const stop = page.getByTestId("interaction-stop");
  await expect(stop).toBeVisible();
  await stop.click();
  await expect(stop).toBeHidden();
  await expect(page.getByTestId("interaction-results")).toBeHidden();
  // The form is usable again at once.
  await expect(
    page.getByRole("button", { name: "Run interaction" }),
  ).toBeEnabled();
  release();
});

test("Clear empties the whole tab, after asking", async ({ page }) => {
  // Covers: REQ-104
  await open(page, fakeResult());
  await page.getByTestId("interaction-example").click();
  await expect(page.getByLabel("Age (years)")).not.toHaveValue("");

  // A route and an infusion length, chosen here rather than by the example, which sets
  // neither: without them Clear has nothing to leave behind and the check below passes
  // whether or not Clear forgets the route.
  await page.getByTestId("int-route-iv_infusion").getByRole("radio").check();
  await page.getByLabel("Infusion duration (each dose)").fill("45");

  page.once("dialog", (d) => void d.dismiss());
  await page.getByTestId("interaction-clear").click();
  await expect(page.getByLabel("Age (years)")).not.toHaveValue("");

  page.once("dialog", (d) => void d.accept());
  await page.getByTestId("interaction-clear").click();
  await expect(page.getByLabel("Age (years)")).toHaveValue("");
  await expect(page.getByTestId("int-drug")).toHaveValue("");
  // No drug means no routes offered, so they are gone rather than merely unchecked.
  for (const r of ["iv_bolus", "iv_infusion", "oral"]) {
    await expect(page.getByTestId(`int-route-${r}`)).toHaveCount(0);
  }
  // And nothing is kept behind them: choosing a drug again must not bring the old route
  // back with it. Clear used to leave the route set, so an infusion length box could
  // reappear with no route chosen for it to belong to (F-233).
  await page.getByTestId("int-drug").selectOption("midazolam");
  for (const r of ["iv_bolus", "iv_infusion", "oral"]) {
    await expect(
      page.getByTestId(`int-route-${r}`).getByRole("radio"),
    ).not.toBeChecked();
  }
  await expect(page.getByLabel("Infusion duration (each dose)")).toHaveCount(0);
  // Nor the infusion length. It only reappears once a route is chosen again, so checking
  // for its absence alone said nothing: the box has to be asked for before it can be seen
  // to be stale.
  await page.getByTestId("int-route-iv_infusion").getByRole("radio").check();
  await expect(page.getByLabel("Infusion duration (each dose)")).toHaveValue(
    "",
  );
});

test("the drug, route and infusion length survive a trip to another tab", async ({
  page,
}) => {
  // Covers: REQ-086
  //
  // These three were plain useState while the rest of the form was kept, so coming back to
  // the tab left a form that looked filled in and could not be run: the drug was empty, so
  // no route was offered at all (F-233).
  await open(page, fakeResult());
  await page.getByTestId("int-drug").selectOption("midazolam");
  await page.getByTestId("int-route-iv_infusion").getByRole("radio").check();
  await page.getByLabel("Infusion duration (each dose)").fill("45");

  await page.getByRole("tab", { name: "Doctor screen" }).click();
  await page.getByRole("tab", { name: "Interactions (expert)" }).click();

  await expect(page.getByTestId("int-drug")).toHaveValue("midazolam");
  await expect(
    page.getByTestId("int-route-iv_infusion").getByRole("radio"),
  ).toBeChecked();
  await expect(page.getByLabel("Infusion duration (each dose)")).toHaveValue(
    "45",
  );
});

test("number of doses takes whole numbers only, and shows what is accepted", async ({
  page,
}) => {
  // Covers: REQ-102, REQ-104
  await page.route("**/api/v1/demo/ranges", (route) =>
    route.fulfill({
      json: {
        note: "test",
        fields: [
          {
            field: "number_of_doses",
            ranges: [
              {
                kind: "plausible",
                label: "Accepted here",
                low: 1,
                high: 200,
                unit: "doses",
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
  await open(page, fakeResult());
  const doses = page.getByLabel("Number of doses").first();
  await expect(doses).toHaveAttribute("max", "200");
  await expect(doses).toHaveAttribute("min", "1");
  await doses.fill("2.5");
  await expect(page.getByText("must be a whole number").first()).toBeVisible();
});

test("hour 0 is accepted as a first dose, because it starts the regimen clock", async ({
  page,
}) => {
  // Covers: REQ-102
  // Both start boxes read the simulation horizon's range (1 h and up), so the screen called
  // its own made-up example "outside what is physically possible" (F-190).
  await page.route("**/api/v1/demo/ranges", (route) =>
    route.fulfill({
      json: {
        note: "test",
        fields: [
          {
            field: "start_h",
            ranges: [
              {
                kind: "plausible",
                label: "Accepted here",
                low: 0,
                high: 8760,
                unit: "h",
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
  await open(page, fakeResult());
  const start = page
    .getByLabel("First dose of the victim drug, on the regimen clock")
    .first();
  await expect(start).toHaveAttribute("min", "0");
  await start.fill("0");
  await expect(
    page.getByText("outside what is physically possible"),
  ).toHaveCount(0);
});

test("the run button says which box it is waiting on, and will not fire meanwhile", async ({
  page,
}) => {
  // Covers: REQ-102
  // The button stayed live with a refused value in the form, and pressing it did nothing at
  // all: no run, no message, and the field's own message forty boxes up the page (F-191).
  const seen: object[] = [];
  await open(page, fakeResult(), seen);
  await page.getByRole("button", { name: /made-up example/ }).click();
  const run = page.getByRole("button", { name: "Run interaction" });
  await expect(run).toBeEnabled();

  await page.getByLabel("Number of doses").first().fill("201");
  await expect(page.getByTestId("interaction-blocked")).toContainText(
    "Number of doses",
  );
  await expect(run).toBeDisabled();
  expect(seen).toHaveLength(0);

  await page.getByLabel("Number of doses").first().fill("6");
  await expect(page.getByTestId("interaction-blocked")).toHaveCount(0);
  await expect(run).toBeEnabled();
});

// --- The victim's route ---------------------------------------------------------------------
//
// This screen sent iv_bolus whatever the drug offered, so an oral interaction could not be
// asked for at all even once the server answered them (F-219), and the dose timeline named
// routes with its own words rather than the registry's (F-220).

test("the routes offered are the ones the drug has", async ({ page }) => {
  const midazolam = DRUGS[0];
  if (!midazolam) throw new Error("the shared drug fixture is empty");
  await open(page, fakeResult());
  await page.getByTestId("int-drug").selectOption("midazolam");
  for (const r of midazolam.routes)
    await expect(page.getByTestId(`int-route-${r}`)).toBeVisible();
  await expect(page.getByTestId("int-route-oral")).toContainText("Oral");
  await expect(page.getByTestId("int-route-iv_bolus")).toContainText(
    "Intravenous bolus",
  );
  for (const [r, why] of Object.entries(midazolam.blocked_routes))
    await expect(page.getByTestId(`int-blocked-${r}`)).toContainText(why);
});

test("the route chosen is the route sent", async ({ page }) => {
  const seen: object[] = [];
  await open(page, fakeResult(), seen);
  await page.getByTestId("interaction-example").click();
  await page.getByTestId("int-route-oral").getByRole("radio").check();
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByTestId("interaction-results")).toBeVisible();
  expect((seen[0] as { victim: { route: string } }).victim.route).toBe("oral");
});

test("an infusion asks how long it runs, and sends it", async ({ page }) => {
  const seen: object[] = [];
  await open(page, fakeResult(), seen);
  await page.getByTestId("interaction-example").click();
  await page.getByTestId("int-route-iv_infusion").getByRole("radio").check();
  const minutes = page.getByLabel("Infusion duration (each dose)");
  await expect(minutes).toBeVisible();
  // Left empty it is a required field, so the browser stops the submit and nothing is sent:
  // an infusion cannot be simulated without knowing how long it runs. build() keeps its own
  // guard for the same case, as the last line of defence if the field stops being required.
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByTestId("interaction-results")).toHaveCount(0);
  expect(seen).toHaveLength(0);
  await minutes.fill("30");
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByTestId("interaction-results")).toBeVisible();
  const body = seen[0] as {
    victim: { route: string; infusion_duration: { value: number } };
  };
  expect(body.victim.route).toBe("iv_infusion");
  expect(body.victim.infusion_duration.value).toBe(30);
});

test("changing the route marks the shown result out of date", async ({
  page,
}) => {
  await open(page, fakeResult());
  await page.getByTestId("interaction-example").click();
  await page.getByRole("button", { name: "Run interaction" }).click();
  await expect(page.getByTestId("interaction-results")).toBeVisible();
  await page.getByTestId("int-route-oral").getByRole("radio").check();
  await expect(page.getByTestId("stale-result")).toBeVisible();
});
