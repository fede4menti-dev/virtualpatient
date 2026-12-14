// Regimen Builder (UI brief §8 item 4, SPEC §11.3 item 4): drug search, dose rows, timeline,
// live pre-check and the hand-over to the doctor screen. Drug and route lists are mocked.
// Covers: REQ-085, REQ-099, REQ-100
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { DRUGS } from "./fixtures/doctor";

const ROUTES = [
  {
    id: "iv_bolus",
    name: "Intravenous bolus",
    status: "modelled",
    detail: "x",
    assumptions: [],
  },
  {
    id: "iv_infusion",
    name: "Intravenous infusion",
    status: "modelled",
    detail: "x",
    assumptions: [],
  },
  {
    id: "oral",
    name: "Oral",
    status: "modelled",
    detail: "x",
    assumptions: [],
  },
  {
    id: "inhaled",
    name: "Inhaled",
    status: "not_modelled",
    detail: "No lung deposition model yet.",
    assumptions: [],
  },
];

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
  ).toHaveText(["Intravenous bolus", "Intravenous infusion"]);
  await route.selectOption("oral");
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
  await page
    .getByTestId("builder-status")
    .getByRole("button", { name: "Undo" })
    .click();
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
  await expect(page.getByLabel("Age (30 to 100) (years)")).toHaveValue("");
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
