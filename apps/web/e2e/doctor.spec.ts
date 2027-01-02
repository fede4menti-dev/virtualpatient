// Covers: REQ-001, REQ-003, REQ-004, REQ-005, REQ-014, REQ-041, REQ-047, REQ-071, REQ-072, REQ-080, REQ-082, REQ-086
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import {
  DRUGS,
  ROUTES,
  fakeResult,
  fakeTdmResult,
  open,
  fill,
} from "./fixtures/doctor";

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
  await expect(page.getByLabel("Age (years)")).toHaveValue("");
  await expect(page.getByLabel("Serum creatinine (µmol/L)")).toHaveValue("");
  await expect(page.getByLabel("Dose (mg)")).toHaveValue("");
  await expect(
    page.getByRole("checkbox", { name: "None of these apply" }),
  ).not.toBeChecked();
  await expect(
    page.getByText(/partition|intrinsic clearance|unbound/i),
  ).toHaveCount(0);
});

test("the routes offered are the ones the server says the drug has", async ({
  page,
}) => {
  // The radios used to be two hard-coded intravenous ones, so opening the oral route on the
  // server left it invisible on the screen. They are built from the drug's own route list
  // now, and named from the server's route registry.
  await open(page);
  await page.getByLabel("Drug", { exact: true }).selectOption("midazolam");
  await expect(page.getByTestId("route-oral")).toBeVisible();
  await expect(page.getByTestId("route-oral")).toContainText("Oral");
  await expect(page.getByTestId("route-iv_bolus")).toContainText(
    "Intravenous bolus",
  );
  await expect(page.getByTestId("route-rectal")).toHaveCount(0);
});

test("the result headline names the route it is actually for", async ({
  page,
}) => {
  // A real fault: an oral result was headed "Midazolam, intravenous". Someone skimming the
  // heading and the exposure figure would have read an oral number as an intravenous one,
  // and for this drug those differ about threefold.
  await open(page);
  await page.getByLabel("Drug", { exact: true }).selectOption("midazolam");
  await fill(page, { skipRoute: true });
  await page.getByTestId("route-oral").locator("input").check();
  await page.getByRole("button", { name: "Simulate" }).click();
  const heading = page.getByTestId("run-header").getByRole("heading").first();
  await expect(heading).toContainText("oral");
  await expect(heading).not.toContainText("intravenous");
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
    "before: 31.7 L/h (90% range 18 to 47.5 L/h)",
  );
  await expect(page.getByTestId("tdm-clearance")).toContainText(
    "most likely 41.2 L/h (90% range 38 to 45 L/h)",
  );
  await expect(page.getByTestId("tdm-warnings")).toContainText(
    "30 min after a dose",
  );
  // A semantic colour always carries an icon and a word (docs/DESIGN_SYSTEM.md). This list
  // carried a bare U+26A0 instead, which VoiceOver reads as "warning" and NVDA often reads not
  // at all, so for some readers a safety message was colour alone (F-251). The word is real
  // announced content now, and the dingbat is gone.
  await expect(
    page.getByTestId("tdm-warnings").locator("li").first(),
  ).toHaveClass(/vp-tone-caution/);
  expect(
    await page
      .getByTestId("tdm-warnings")
      .locator("li")
      .first()
      .evaluate((el) => getComputedStyle(el, "::before").content),
  ).toContain("Check");
  await expect(page.getByTestId("tdm-warnings")).not.toContainText("\u26A0");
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

test("a run that cannot start marks every box it is waiting for", async ({
  page,
}) => {
  // Covers: REQ-082
  // The only sign used to be Chrome's grey bubble, which overhung the page and vanished on
  // the next click; no field carried an error border or message (F-084).
  await open(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();

  const alert = page
    .getByRole("alert")
    .filter({ hasText: "Choose a medicine" });
  await expect(alert).toContainText("Choose the patient's sex.");
  await expect(alert).toContainText("Enter age and serum creatinine.");

  const marked = await page.evaluate(() => {
    const form = document.querySelector<HTMLFormElement>(
      'form[aria-label="Doctor screen inputs"]',
    )!;
    const bad = [...form.querySelectorAll<HTMLElement>(".vp-input:invalid")];
    return {
      checked: form.dataset.checked,
      count: bad.length,
      coloured: bad.every(
        (el) =>
          getComputedStyle(el).borderColor !==
          getComputedStyle(form).borderColor,
      ),
      focusedIsWaiting: bad.includes(document.activeElement as HTMLElement),
    };
  });
  expect(marked.checked).toBe("true");
  expect(marked.count).toBeGreaterThan(0);
  expect(marked.coloured).toBe(true);
  expect(marked.focusedIsWaiting).toBe(true);
});

test("the headline bar prints its own ends and names its scale", async ({
  page,
}) => {
  // Covers: REQ-082
  // Unlabelled, with no scale and no caption, it read as a progress bar in the most
  // important tile on the screen (F-089).
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();

  const tile = page.locator(".vp-readout").first();
  await expect(tile).toContainText("90% of simulated patients, on a log scale");
  const ends = await tile.locator(".vp-range").evaluate((bar) => {
    const row = bar.parentElement!;
    return [...row.children]
      .filter((c) => c !== bar)
      .map((c) => c.textContent?.trim());
  });
  expect(ends).toHaveLength(2);
  for (const e of ends) expect(e).toMatch(/[0-9]/);
});

test("the chart names its band and ends on the simulated horizon", async ({
  page,
}) => {
  // Covers: REQ-082
  // The band's meaning lived only in prose below the chart, the one series was named by text
  // floating outside the plot, and the axis stopped at the last round number below the
  // horizon (F-090).
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();

  const legend = page.getByRole("list", { name: /^Marks on / }).first();
  await expect(legend).toContainText("Median");
  await expect(legend).toContainText("5th to 95th percentile");

  // The last x tick is the horizon itself: the curve no longer runs on past the last label.
  const axis = await page
    .getByTestId("median-line")
    .first()
    .evaluate((line) => {
      const svg = (line as SVGPathElement).ownerSVGElement!;
      const ticks = [...svg.querySelectorAll('text.viz-tick[data-axis="x"]')]
        .map((t) => ({
          v: Number((t.textContent ?? "").replace(/,/g, "")),
          x: Number(t.getAttribute("x")),
        }))
        .filter((t) => Number.isFinite(t.v) && Number.isFinite(t.x));
      const lastX = Math.max(...ticks.map((t) => t.x));
      return {
        lastTick: ticks.find((t) => t.x === lastX)!.v,
        ticks: ticks.map((t) => t.v).sort((a, b) => a - b),
      };
    });
  // 25 hourly points, so the run ends at hour 24 and that is the last label.
  expect(axis.lastTick).toBe(24);
  // It is a tick the round sequence does not give: 0, 10, 20 stopped four hours short.
  expect(axis.ticks).toEqual([0, 10, 20, 24]);
});

test("a server with no drug model says so and cannot be simulated", async ({
  page,
}) => {
  // Covers: REQ-104
  // An empty list looked exactly like a page about to work, and Simulate did nothing
  // visible (F-116).
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({ json: ROUTES }),
  );
  await page.goto("/simulate");
  await expect(page.getByTestId("no-drugs")).toContainText(
    "No medicine with a model is available",
  );
  await expect(page.getByRole("combobox", { name: "Drug" })).toHaveCount(0);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByRole("alert").first()).toContainText(
    "Choose a medicine",
  );
});

test("a dose that is typed but unusable is refused in words", async ({
  page,
}) => {
  // Covers: REQ-104
  // -5 in the dose box was not "missing", so the press did nothing at all (F-116).
  await open(page);
  await fill(page);
  await page.getByLabel(/^Dose/).fill("-5");
  // The box says it where it was typed...
  await expect(
    page.getByTestId("field-message").filter({ hasText: "Dose" }),
  ).toContainText("must be more than 0");
  // ...and the button is held rather than being pressed to no effect, naming the box to
  // look at (F-191, which replaced the press-then-be-told answer this test first checked).
  const run = page.getByRole("button", { name: "Simulate", exact: true });
  await expect(run).toBeDisabled();
  await expect(page.getByTestId("doctor-blocked")).toContainText(
    "Simulate is waiting on a box that cannot be used as typed: Dose",
  );

  await page.getByLabel(/^Dose/).fill("5");
  await expect(run).toBeEnabled();
  await expect(page.getByTestId("doctor-blocked")).toHaveCount(0);
});

// A course that is longer than the app can simulate in the time the server allows is refused
// with its own numbers, but only after the reader has filled the form in and waited. The limit
// is stated beside the box that makes a course long, from the server that enforces it (F-222).

test("the window a whole course must fit inside is stated before the run", async ({
  page,
}) => {
  // Covers: REQ-102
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
  await page.route("**/api/v1/demo/ranges", (route) =>
    route.fulfill({
      json: {
        note: "test",
        fields: [
          band("dose_interval", 0, 8760, "h"),
          band("simulated_window", 1, 232, "h"),
        ],
      },
    }),
  );
  await open(page);
  await page.getByLabel("Number of doses").fill("3");
  const field = page
    .getByLabel("Time between doses")
    .locator('xpath=ancestor::*[contains(@class,"vp-field")][1]');
  await expect(field).toContainText("232");
  await expect(field).toContainText("8,760");
});

test("the route and the infusion length survive a trip to another tab", async ({
  page,
}) => {
  // Covers: REQ-086
  //
  // Every other box on this screen was kept across a tab switch and these two were not, so
  // coming back showed a form that looked complete with no route chosen. Worse, the screen
  // compares the form against the inputs it last ran: with the route cleared it decided the
  // form had changed and marked a correct result "out of date" (F-233).
  await open(page);
  await fill(page, { skipRoute: true });
  await page.getByRole("radio", { name: "Intravenous infusion" }).check();
  await page.getByLabel("Infusion duration (each dose)").fill("30");

  await page.getByRole("tab", { name: "Whole body (expert)" }).click();
  await page.getByRole("tab", { name: "Doctor screen" }).click();

  await expect(
    page.getByRole("radio", { name: "Intravenous infusion" }),
  ).toBeChecked();
  await expect(page.getByLabel("Infusion duration (each dose)")).toHaveValue(
    "30",
  );
  // And the rest of the form, so this is a check that nothing regressed, not that one box
  // was special-cased.
  await expect(page.getByLabel("Age (years)")).toHaveValue("30");
  await expect(page.getByLabel("Dose (mg)")).toHaveValue("1");
});

test("a result is not called out of date just because the reader changed tab", async ({
  page,
}) => {
  // Covers: REQ-086
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
  await expect(page.getByTestId("stale-result")).toHaveCount(0);

  await page.getByRole("tab", { name: "Whole body (expert)" }).click();
  await page.getByRole("tab", { name: "Doctor screen" }).click();

  await expect(page.getByTestId("doctor-results")).toBeVisible();
  await expect(page.getByTestId("stale-result")).toHaveCount(0);
});

test("the measured-level list stops at what the server takes", async ({
  page,
}) => {
  // Covers: REQ-086
  //
  // "Add a measured level" had no cap, so the 21st was typed in full and then refused by
  // Pydantic with a message naming an internal model. The cap is the server's own, read from
  // /ranges rather than written down a second time (docs/FAULT_LIST.md F-239).
  // The cap comes from the server, so the test has to serve one.
  await page.route("**/api/v1/demo/ranges", (r) =>
    r.fulfill({
      json: {
        fields: [
          {
            field: "n_levels",
            ranges: [
              {
                kind: "plausible",
                label: "Accepted here",
                low: 1,
                high: 20,
                unit: "levels",
                qualifier: null,
                source: "VirtualPatient input check, not a clinical range",
                source_locator: "made up for this test",
              },
            ],
          },
        ],
        note: "made up for this test",
      },
    }),
  );
  await open(page);
  const add = page.getByRole("button", { name: "Add a measured level" });
  for (let i = 0; i < 20; i++) await add.click();
  await expect(page.getByTestId("levels-full")).toBeVisible();
  await expect(add).toBeDisabled();
  // Removing one offers the button back.
  // exact: the default is a substring match, and "Remove level 1" is a prefix of ten
  // others once the list is full.
  await page
    .getByRole("button", { name: "Remove level 1", exact: true })
    .click();
  await expect(add).toBeEnabled();
  await expect(page.getByTestId("levels-full")).toHaveCount(0);
});

test("a finished run still counts as work that would be lost", async ({
  page,
}) => {
  // Covers: REQ-086
  //
  // The footer compared the form against the inputs of the last run, so it read "Nothing
  // unsaved" at exactly the moment there was a result worth losing. Nothing here is kept at
  // rest (SPEC §12), so a reload throws away the form and the result (F-239).
  await open(page);
  await expect(page.getByTestId("save-status")).toHaveText("Nothing unsaved");
  await fill(page);
  await expect(page.getByTestId("save-status")).toHaveText("Unsaved changes");
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
  await expect(page.getByTestId("save-status")).toHaveText("Unsaved changes");
});

test("a route the sentence table does not name still reads as words", async ({
  page,
}) => {
  // Covers: REQ-086
  //
  // The heading's route table names the three routes a model covers today and fell back to
  // the raw id, so a fourth route would have put "sublingual" or "iv_bolus" into a clinical
  // heading. It now falls back to the app's plain-words table (docs/FAULT_LIST.md F-239).
  // The drug has to offer the route, because the fixture answers for the route it was asked
  // about, as the real server does. Registered AFTER open(), whose own handler would
  // otherwise win: Playwright gives the last matching route priority.
  await open(page, [], fakeResult());
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({
      json: [{ ...DRUGS[0]!, routes: ["sublingual"], blocked_routes: {} }],
    }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({
      json: [
        {
          id: "sublingual",
          name: "Sublingual",
          status: "modelled",
          detail: "made up for this test",
          assumptions: [],
        },
      ],
    }),
  );
  await page.reload();
  await fill(page, { skipRoute: true });
  await page.getByTestId("route-sublingual").locator("input").check();
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  const heading = page.getByTestId("run-header").getByRole("heading").first();
  await expect(heading).toContainText("under the tongue");
  await expect(heading).not.toContainText("sublingual");
});

test("the age box prints the same bound it enforces", async ({ page }) => {
  // Covers: REQ-098
  //
  // The box refuses 0 with "must be more than 0" and printed "Accepted here: 0 to 130 years"
  // right underneath, so it contradicted itself and a reader following the printed range was
  // refused (docs/FAULT_LIST.md F-244).
  await open(page);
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
                source: "VirtualPatient input check, not a clinical range",
                source_locator: "set by this app, not by a source",
              },
            ],
          },
        ],
      },
    }),
  );
  await page.reload();
  const box = page
    .locator(".vp-field")
    .filter({ has: page.getByLabel("Age (years)") })
    .first();
  await expect(box.locator(".vp-field-hints li").first()).toContainText(
    "more than 0 to 130 years",
  );
  await page.getByLabel("Age (years)").fill("0");
  await expect(box).toContainText("must be more than 0");
});
