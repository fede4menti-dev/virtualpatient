// Regimen Builder (UI brief §8 item 4, SPEC §11.3 item 4): drug search, dose rows, timeline,
// live pre-check and the hand-over to the doctor screen. Drug and route lists are mocked.
// Covers: REQ-085, REQ-099, REQ-100
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { DRUGS, ROUTES } from "./fixtures/doctor";

async function open(page: Page) {
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({ json: DRUGS }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({ json: ROUTES }),
  );
  await page.route("**/api/v1/demo/hla/drugs", (r) =>
    r.fulfill({ json: { drugs: [], alleles: [] } }),
  );
  await page.goto("/regimens");
}

async function addMidazolam(page: Page) {
  await page
    .getByRole("combobox", { name: "Find a drug with a model" })
    .fill("midaz");
  await page.keyboard.press("Enter");
  await expect(
    page.getByLabel("Dose, Midazolam", { exact: true }).last(),
  ).toBeFocused();
}

test("empty to start; nothing filled in for you", async ({ page }) => {
  await open(page);
  await expect(
    page.getByTestId("regimen-builder").getByTestId("empty-state"),
  ).toContainText("No medicines yet");
  await expect(
    page.getByRole("button", { name: "Simulate this regimen" }),
  ).toBeDisabled();
  await expect(page.getByTestId("handoff-problem")).toHaveText(
    "Add a medicine first.",
  );
  await addMidazolam(page);
  await expect(page.getByLabel("Dose, Midazolam", { exact: true })).toHaveValue(
    "",
  );
  await expect(page.getByLabel("Route, Midazolam")).toHaveValue("");
  await expect(page.getByTestId("precheck")).toContainText(
    "Midazolam: dose, route not entered yet",
  );
});

test("routes the drug model cannot take are grouped apart and flagged", async ({
  page,
}) => {
  await open(page);
  await addMidazolam(page);
  const route = page.getByLabel("Route, Midazolam");
  await expect(
    route.locator('optgroup[label="Can be simulated"] option'),
  ).toHaveText([
    "Intravenous bolus",
    "Intravenous infusion (constant rate)",
    "Oral",
  ]);
  await route.selectOption("intramuscular");
  await expect(page.getByTestId("precheck")).toContainText(
    "Midazolam: this route is blocked",
  );
  await route.selectOption("inhaled");
  await expect(page.getByTestId("precheck")).toContainText(
    "Inhaled is not modelled",
  );
});

test("switching unit converts the value and says so", async ({ page }) => {
  await open(page);
  await addMidazolam(page);
  await page.getByLabel("Dose, Midazolam", { exact: true }).fill("2.5");
  await page.getByLabel("Dose unit, Midazolam").selectOption("mcg");
  await expect(page.getByLabel("Dose, Midazolam", { exact: true })).toHaveValue(
    "2500",
  );
  await expect(page.getByTestId("builder-status")).toContainText(
    "Converted 2.5 mg to 2,500 mcg",
  );
});

test("every dose of every medicine is on the timeline; moving a dose moves the schedule", async ({
  page,
}) => {
  await open(page);
  await addMidazolam(page);
  await page.getByLabel("Dose, Midazolam", { exact: true }).fill("2");
  await page.getByLabel("Route, Midazolam").selectOption("iv_bolus");
  await page.getByLabel("Number of doses, Midazolam").fill("3");
  await page.getByLabel("Every (h), Midazolam").fill("8");
  await page.getByLabel("Other medicine (no model)").fill("Paracetamol");
  await page.getByRole("button", { name: "Add to timeline" }).click();
  const timeline = page.getByTestId("builder-timeline");
  await expect(timeline.getByTestId("dose-control")).toHaveCount(4);
  const first = timeline.getByTestId("dose-control").first();
  await first.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByLabel("First dose at (h), Midazolam")).toHaveValue(
    "0.5",
  );
  const pre = page.getByTestId("precheck");
  await expect(pre).toContainText("No drug model for Paracetamol");
  await expect(pre.getByTestId("precheck-info")).toContainText(
    "Drug pairs not assessed here",
  );
});

test("remove has undo; a duplicate medicine is flagged", async ({ page }) => {
  await open(page);
  await addMidazolam(page);
  await addMidazolam(page);
  await expect(page.getByTestId("precheck")).toContainText(
    "Midazolam is listed 2 times",
  );
  await page.getByRole("button", { name: "Remove, Midazolam" }).first().click();
  await expect(page.getByTestId("dose-row")).toHaveCount(1);
  await page.getByTestId("builder-undo").click();
  await expect(page.getByTestId("dose-row")).toHaveCount(2);
});

test("a complete single IV regimen goes to the doctor screen, patient still to enter", async ({
  page,
}) => {
  await open(page);
  await addMidazolam(page);
  await page.getByLabel("Dose, Midazolam", { exact: true }).fill("2");
  await page.getByLabel("Route, Midazolam").selectOption("iv_bolus");
  await page.getByLabel("Number of doses, Midazolam").fill("2");
  await page.getByLabel("Every (h), Midazolam").fill("6");
  await page.getByRole("button", { name: "Simulate this regimen" }).click();
  await expect(page).toHaveURL(/\/simulate$/);
  await expect(page.getByTestId("prefill-note")).toBeVisible();
  await expect(page.getByLabel("Dose (mg)")).toHaveValue("2");
  await expect(page.getByLabel("Number of doses")).toHaveValue("2");
  await expect(page.getByLabel("Age (years)")).toHaveValue("");
});

test("a complete oral regimen goes to the doctor screen too", async ({
  page,
}) => {
  // The builder held its own list of simulable routes and refused oral with "Choose an
  // intravenous route: only these are modelled", which stopped being true the day the oral
  // route opened (F-221). What a drug can be simulated on is the drug's own route list.
  await open(page);
  await addMidazolam(page);
  await page.getByLabel("Dose, Midazolam", { exact: true }).fill("10");
  await page.getByLabel("Route, Midazolam").selectOption("oral");
  await page.getByLabel("Number of doses, Midazolam").fill("1");
  await expect(page.getByTestId("handoff-problem")).toHaveCount(0);
  await page.getByRole("button", { name: "Simulate this regimen" }).click();
  await expect(page).toHaveURL(/\/simulate$/);
  await expect(page.getByLabel("Dose (mg)")).toHaveValue("10");
  await expect(page.getByTestId("route-oral").getByRole("radio")).toBeChecked();
});

for (const scheme of ["light", "dark"] as const) {
  test(`builder with two medicines passes axe (${scheme})`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await open(page);
    await addMidazolam(page);
    await page.getByLabel("Other medicine (no model)").fill("Paracetamol");
    await page.getByRole("button", { name: "Add to timeline" }).click();
    await expect(page.getByTestId("builder-timeline")).toBeVisible();
    const r = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(
      r.violations.map(
        (v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`,
      ),
    ).toEqual([]);
  });
}

test("a drug list that fails to load is a caution, not an alert, and other medicines still work", async ({
  page,
}) => {
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({ status: 502, body: "Bad Gateway" }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({ status: 502, body: "Bad Gateway" }),
  );
  await page.route("**/api/v1/demo/hla/drugs", (r) =>
    r.fulfill({ json: { drugs: [], alleles: [] } }),
  );
  await page.goto("/regimens");
  const note = page.getByText("Could not load the drug list");
  await expect(note).toBeVisible();
  await expect(note).toHaveAttribute("role", "status");
  await expect(note).toHaveAttribute("data-urgency", "Caution");
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("no schedule means no clock, and missing facts stay separate", async ({
  page,
}) => {
  // Covers: REQ-071
  // A medicine with nothing scheduled drew a 0 to 1 h axis with twelve-minute ticks standing
  // for nothing, live zoom buttons on it, and a caption that wrapped into "dose not entered
  // route not chosen" as one phrase (F-091).
  await open(page);
  await page.getByLabel("Other medicine (no model)").fill("Warfarin 5 mg");
  await page.getByRole("button", { name: /Add to timeline/ }).click();

  const timeline = page.getByTestId("builder-timeline");
  await expect(timeline.getByTestId("timeline-no-clock")).toContainText(
    "No schedule yet, so there is no clock to draw.",
  );
  await expect(
    timeline.getByRole("group", { name: "Zoom the timeline" }),
  ).toBeHidden();
  const row = timeline.getByTestId("timeline-row").first();
  await expect(row).toContainText("Dose not entered");
  await expect(row).toContainText("Route not chosen");

  // Two facts, two lines: they cannot fuse however the column wraps.
  const lines = await row.evaluate((el) =>
    [...el.querySelectorAll(".text-warning")].map((n) => n.textContent),
  );
  expect(lines).toEqual(["Dose not entered", "Route not chosen"]);

  // Once a schedule is entered the clock appears.
  await page
    .getByLabel(/^Number of doses, /)
    .first()
    .fill("3");
  await page
    .getByLabel(/^Every \(h\), /)
    .first()
    .fill("8");
  await expect(timeline.getByTestId("timeline-no-clock")).toBeHidden();
  await expect(
    timeline.getByRole("group", { name: "Zoom the timeline" }),
  ).toBeVisible();
});

test("two removals, two undos, nothing lost", async ({ page }) => {
  // Covers: REQ-085
  // Each removal used to overwrite one undo closure taken over the list as it then stood, so
  // after two removals the first medicine was gone for good and nothing said so (F-096).
  await open(page);
  for (const [name, dose] of [
    ["Amiodarone", "100"],
    ["Bisoprolol", "200"],
    ["Clopidogrel", "300"],
  ] as const) {
    await page.getByLabel("Other medicine (no model)").fill(name);
    await page.getByRole("button", { name: /Add to timeline/ }).click();
    await page.getByLabel(`Dose, ${name}`, { exact: true }).fill(dose);
  }

  await page.getByRole("button", { name: "Remove, Amiodarone" }).click();
  await page.getByRole("button", { name: "Remove, Bisoprolol" }).click();
  await expect(page.getByTestId("builder-status")).toContainText(
    "2 removed, newest first",
  );

  const doses = () =>
    page.evaluate(() =>
      [...document.querySelectorAll('input[aria-label^="Dose, "]')].map(
        (el) =>
          `${el.getAttribute("aria-label")!.replace("Dose, ", "")}=${(el as HTMLInputElement).value}`,
      ),
    );
  expect(await doses()).toEqual(["Clopidogrel=300"]);

  await page.getByTestId("builder-undo").click();
  await page.getByTestId("builder-undo").click();
  // Both are back, with their doses and in their original order.
  expect(await doses()).toEqual([
    "Amiodarone=100",
    "Bisoprolol=200",
    "Clopidogrel=300",
  ]);
  await expect(page.getByTestId("builder-undo")).toHaveCount(0);
});

test("the regimen survives leaving the screen and coming back", async ({
  page,
}) => {
  // Covers: REQ-085
  // Back used to return to "No medicines yet" while the footer still read "Nothing unsaved"
  // (F-095).
  await open(page);
  await page.getByLabel("Other medicine (no model)").fill("Ceftriaxone");
  await page.getByRole("button", { name: /Add to timeline/ }).click();
  await page.getByLabel("Dose, Ceftriaxone", { exact: true }).fill("2000");
  await expect(page.getByTestId("save-status")).toContainText(
    "Unsaved changes",
  );

  await page.getByRole("link", { name: /^Simulate/ }).click();
  await expect(page).toHaveURL(/simulate/);
  await page.goBack();

  await expect(
    page.getByLabel("Dose, Ceftriaxone", { exact: true }),
  ).toHaveValue("2000");
});

test("moving a dose says the whole course moved", async ({ page }) => {
  // Covers: REQ-085
  // A course is a first dose, an interval and a count, so one dose cannot move alone. The
  // arrow keys claimed to "move it" and silently re-timed every dose (F-097).
  await open(page);
  await addMidazolam(page);
  await page.getByLabel("Dose, Midazolam", { exact: true }).fill("5");
  await page
    .getByLabel("Route, Midazolam", { exact: true })
    .selectOption("iv_bolus");
  await page.getByLabel(/^Number of doses, /).fill("4");
  await page.getByLabel(/^Every \(h\), /).fill("6");

  const dose = page
    .getByTestId("builder-timeline")
    .getByRole("button", { name: /Midazolam 5 mg/ })
    .last();
  await expect(dose).toHaveAttribute(
    "aria-label",
    /Left and right arrows move the whole course/,
  );
  await dose.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByTestId("builder-status")).toContainText(
    "the whole course moved, first dose 0 h to 0.5 h",
  );
});

test("hiding the pre-check leaves its count and severity on the toggle", async ({
  page,
}) => {
  // Covers: REQ-082
  // Hiding the panel took every warning off the screen with no count, no severity and no
  // state on the button that hid it (F-102).
  await open(page);
  await page.getByLabel("Other medicine (no model)").fill("Amiodarone");
  await page.getByRole("button", { name: /Add to timeline/ }).click();

  const toggle = page.getByTestId("context-panel-open");
  await expect(toggle).toHaveAttribute("aria-controls", "vp-context-panel");
  await expect(toggle.getByTestId("panel-warning-count")).toHaveText("1");
  await expect(toggle).toHaveAccessibleName(/1 open warning, worst a caution/);

  // Whatever state it starts in, the count survives being toggled both ways.
  const before = await toggle.getAttribute("aria-expanded");
  await toggle.click();
  await expect(toggle).not.toHaveAttribute("aria-expanded", before!);
  await expect(toggle.getByTestId("panel-warning-count")).toHaveText("1");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", before!);
  await expect(toggle.getByTestId("panel-warning-count")).toHaveText("1");
});

test("two lines of one medicine each keep their own warning", async ({
  page,
}) => {
  // Covers: REQ-082
  // The pre-check list was keyed by its human-readable title, so two lines of the same
  // medicine produced the same key and React dropped one warning (F-105).
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  await open(page);
  for (let i = 0; i < 2; i++) {
    await page.getByLabel("Other medicine (no model)").fill("Amiodarone");
    await page.getByRole("button", { name: /Add to timeline/ }).click();
  }
  const panel = page.getByTestId("precheck");
  await expect(
    panel.getByText("No drug model for Amiodarone", { exact: false }),
  ).toHaveCount(2);
  await expect(panel).toContainText("Amiodarone is listed 2 times");
  expect(errors.filter((e) => /same key/i.test(e))).toEqual([]);
});

test("a dose that is not a number is named, not reported as empty", async ({
  page,
}) => {
  // Covers: REQ-102
  // "abc" and "-5" were both collapsed into "dose not entered yet", while the typing sat in
  // the box (F-107).
  await open(page);
  await page.getByLabel("Other medicine (no model)").fill("Amiodarone");
  await page.getByRole("button", { name: /Add to timeline/ }).click();
  const panel = page.getByTestId("precheck");

  await page.getByLabel(/^Dose, Amiodarone/).fill("abc");
  await expect(panel).toContainText('"abc" is not a dose');
  await expect(panel).toContainText("must be a number");
  await expect(panel).not.toContainText("dose not entered yet");

  await page.getByLabel(/^Dose, Amiodarone/).fill("-5");
  await expect(panel).toContainText('"-5" is not a dose');
  await expect(panel).toContainText("must be more than zero");

  // An empty box is still reported as empty, which is a different thing.
  await page.getByLabel(/^Dose, Amiodarone/).fill("");
  await expect(panel).toContainText("not entered yet");
  await expect(panel).not.toContainText("is not a dose");
});

test("the timeline can always get back to the whole course", async ({
  page,
}) => {
  // Covers: REQ-082
  // Zooming centred on the middle of the window, so a window could end up holding no dose
  // and only repeated zooming out got back (F-106).
  await open(page);
  await page.getByLabel("Other medicine (no model)").fill("Amiodarone");
  await page.getByRole("button", { name: /Add to timeline/ }).click();
  await page.getByLabel(/^Dose, Amiodarone/).fill("200");
  await page.getByLabel(/^Number of doses, Amiodarone/).fill("3");
  await page.getByLabel(/^Every \(h\), Amiodarone/).fill("8");

  const fit = page.getByTestId("timeline-fit");
  await expect(fit).toBeDisabled();
  for (let i = 0; i < 5; i++)
    await page.getByRole("button", { name: "Zoom in" }).click();
  await expect(page.getByTestId("timeline-window")).toBeVisible();
  await expect(page.getByTestId("timeline-empty-window")).toContainText(
    "No dose falls between",
  );
  await fit.click();
  await expect(page.getByTestId("timeline-window")).toHaveCount(0);
  await expect(page.getByTestId("timeline-empty-window")).toHaveCount(0);
  await expect(fit).toBeDisabled();
});

test("the search box promises only what it can match", async ({ page }) => {
  // Covers: REQ-082
  // The placeholder invited a brand, a class or a code while every entry carried none of
  // them, so three of the four ways to search matched nothing (F-108).
  await open(page);
  const box = page.getByLabel("Find a drug with a model");
  await expect(box).toHaveAttribute("placeholder", "Generic name");
  await box.fill("zzzz");
  await expect(page.getByRole("listbox")).toContainText(
    "can be searched by generic name",
  );
});

test("a catalogue that failed to load is not reported as a spelling mistake", async ({
  page,
}) => {
  // Covers: REQ-082
  // The dropdown said "Check the spelling" when the list had never arrived (F-108).
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({ status: 503 }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.goto("/regimens");
  const box = page.getByLabel("Find a drug with a model");
  await box.fill("mida");
  const list = page.getByRole("listbox");
  await expect(list).toContainText("could not be loaded");
  await expect(list).not.toContainText("Check the spelling");
});

test("a tiny dose keeps its own spelling through a unit change and back", async ({
  page,
}) => {
  // Covers: REQ-099
  // The timeline drew a sub-microgram dose as "0 mg" and the conversion line then claimed
  // 0 mg was 0.0001 mcg (F-027); converting back wrote "1e-7" into the box, an editable
  // clinical value in exponent form.
  await open(page);
  await addMidazolam(page);
  const dose = page.getByLabel(/^Dose/).first();
  const unit = page.getByLabel(/Dose unit/i).first();
  await dose.fill("0.0000001");
  await unit.selectOption("mcg");
  await expect(page.getByRole("status")).toContainText(
    "Converted 1 × 10⁻⁷ mg to 0.0001 mcg, the same amount.",
  );
  await expect(dose).toHaveValue("0.0001");
  await unit.selectOption("mg");
  await expect(dose).toHaveValue("0.0000001");
  // And the common case keeps its exact decimal, with no floating-point tail (F-026).
  await dose.fill("1.005");
  await unit.selectOption("mcg");
  await expect(dose).toHaveValue("1005");
  await expect(page.getByRole("status")).toContainText(
    "Converted 1.005 mg to 1,005 mcg, the same amount.",
  );
});

test("a finished single dose is not told to enter a schedule", async ({
  page,
}) => {
  // Covers: REQ-071
  //
  // One dose needs no interval, so its last dose time is hour 0 and the timeline has no span
  // to draw. The axis is right to stay away; the sentence beside it was not, telling someone
  // who had finished to "enter how many doses and how far apart"
  // (docs/FAULT_LIST.md F-239).
  await open(page);
  await page.getByLabel("Other medicine (no model)").fill("Warfarin");
  await page.getByRole("button", { name: /Add to timeline/ }).click();
  await page
    .getByLabel(/^Dose, /)
    .first()
    .fill("5");
  await page
    .getByLabel(/^Route, /)
    .first()
    .selectOption({ index: 1 });
  await page
    .getByLabel(/^Number of doses, /)
    .first()
    .fill("1");

  const note = page
    .getByTestId("builder-timeline")
    .getByTestId("timeline-no-clock");
  await expect(note).toContainText("complete schedule");
  await expect(note).not.toContainText("No schedule yet");
});

test("every box on a dose row says what it will take, in its own unit", async ({
  page,
}) => {
  // Covers: REQ-071, REQ-098
  //
  // These five were raw inputs with no stated range at all, on a screen whose every other
  // number says what it will take. The dose box carries its own unit select, so printing the
  // server's milligram band beside a microgram value would have repeated F-228 and, worse,
  // bounded a microgram value by milligram numbers: 50,000 mcg is 50 mg, well inside the real
  // limit, so the browser would have refused valid doses (docs/FAULT_LIST.md F-240).
  await page.route("**/api/v1/demo/ranges", (r) =>
    r.fulfill({
      json: {
        note: "made up for this test",
        fields: [
          ["dose", 0.0001, 50000, "mg"],
          ["number_of_doses", 1, 200, "doses"],
          ["dose_interval", 0, 8760, "h"],
          ["start_h", 0, 8760, "h"],
        ].map(([field, low, high, unit]) => ({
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
              source_locator: "made up for this test",
            },
          ],
        })),
      },
    }),
  );
  await open(page);
  await page.reload();
  await page.getByLabel("Other medicine (no model)").fill("Warfarin");
  await page.getByRole("button", { name: /Add to timeline/ }).click();

  const row = page.getByTestId("dose-row").first();
  const hints = row.locator(".vp-field-hints li");
  await expect(hints).toHaveCount(4);
  await expect(hints.nth(0)).toContainText("0.0001 to 50,000 mg");
  await expect(hints.nth(1)).toContainText("1 to 200 doses");

  const dose = row.getByLabel(/^Dose, /);
  await expect(dose).toHaveAttribute("max", "50000");

  // Switch the unit and the band follows it, in the box's own unit.
  await row.getByLabel(/^Dose unit, /).selectOption("mcg");
  await expect(hints.nth(0)).toContainText("0.1 to 50,000,000 mcg");
  await expect(hints.nth(0)).not.toContainText("mg ");
  await expect(dose).toHaveAttribute("max", "50000000");
});
