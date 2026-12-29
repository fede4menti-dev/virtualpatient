// Covers: REQ-060, REQ-062, REQ-002, REQ-061
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** Made-up drug list in the server's shape: one IV-only drug with oral blocked. */
const DRUGS = [
  {
    id: "drug_x",
    name: "Drug X",
    routes: ["iv_bolus", "iv_infusion"],
    blocked_routes: {
      oral: "Not available yet: absorption values are not in the knowledge base.",
    },
  },
];

/** The same in the published-model catalogue's shape: a second engine, a second drug. */
const PUBLISHED = {
  drugs: [
    {
      drug_id: "drug_y",
      name: "Drug Y",
      routes: ["iv_infusion"],
      blocked_routes: {
        oral: "Almost none of it is absorbed from the gut.",
      },
      population_note: "560 adults in one hospital.",
      model_note: "One compartment, volume fixed from an earlier study.",
      needs_mannitol_answer: true,
      covariate_ranges: [],
    },
  ],
  not_shipped: {},
};

async function mock(
  page: Page,
  body: object | null = DRUGS,
  published: object | null = PUBLISHED,
) {
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    body === null
      ? r.fulfill({ status: 502, body: "bad gateway" })
      : r.fulfill({ json: body }),
  );
  await page.route("**/api/v1/demo/poppk/drugs", (r) =>
    published === null
      ? r.fulfill({ status: 404, json: { detail: "Not Found" } })
      : r.fulfill({ json: published }),
  );
}

test("every model the app can run is listed, whichever engine runs it", async ({
  page,
}) => {
  // Covers: REQ-060
  // The page listed only the whole-body engine's drugs, so a reader was told the app had
  // one model when it had two (docs/FAULT_LIST.md F-194).
  await mock(page);
  await page.goto("/validate");
  const rows = page.getByTestId("validation-drugs").locator("tbody tr");
  await expect(rows).toHaveCount(2);
  await expect(page.locator('[data-drug="drug_x"]')).toContainText(
    "Whole-body physiology",
  );
  await expect(page.locator('[data-drug="drug_y"]')).toContainText(
    "Published population model",
  );
  // Neither is validated, and the page must not imply either is.
  await expect(page.getByTestId("validation-drugs")).not.toContainText(
    "Validated",
  );
});

test("a published model's routes appear in the coverage matrix with its reasons", async ({
  page,
}) => {
  // Covers: REQ-060
  await mock(page);
  await page.goto("/validate");
  await expect(page.getByTestId("validation-coverage")).toContainText("Drug Y");
  await expect(page.getByText(/Almost none of it is absorbed/)).toBeVisible();
});

test("a server without the published-model endpoint still lists what it has", async ({
  page,
}) => {
  // Covers: REQ-060
  await mock(page, DRUGS, null);
  await page.goto("/validate");
  const rows = page.getByTestId("validation-drugs").locator("tbody tr");
  await expect(rows).toHaveCount(1);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("says no drug model is validated, and never shows one as validated", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/validate");
  await expect(
    page.getByRole("heading", { level: 1, name: "Validation" }),
  ).toBeVisible();
  const none = page.getByTestId("validation-none");
  await expect(none).toHaveAttribute("role", "status");
  await expect(none).toContainText("No drug model is validated yet");
  const row = page
    .getByTestId("validation-drugs")
    .locator("tr[data-drug=drug_x]");
  await expect(row).toContainText("Drug X");
  await expect(row.getByTestId("validation-status")).toHaveText(
    "Not validated",
  );
  await expect(row).toContainText("None yet");
  await expect(page.getByTestId("validation-drugs")).not.toContainText(
    /\bValidated\b/,
  );
});

test("the one published comparison is stated, and is not sold as a validation", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/validate");
  const one = page.getByTestId("one-comparison");
  // The numbers, so a changed model cannot quietly leave an old figure on the page.
  await expect(one).toContainText("Mepolizumab");
  await expect(one).toContainText("0.204");
  await expect(one).toContainText("0.14");
  await expect(one).toContainText("1.46");
  // And the limits of it, which matter more than the numbers.
  await expect(one).toContainText("not a validation set");
  await expect(one).toContainText("no drug is marked validated");
  await expect(one).toContainText("nothing here is a measured blood level");
  // The page-level caution must still come first and still say what it said.
  await expect(page.getByTestId("validation-none")).toContainText(
    "No drug model is validated yet",
  );
});

test("acceptance rules are shown with their numbers and formulas", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/validate");
  const rules = page.getByTestId("validation-rules");
  await expect(rules).toContainText(
    "at least 90% of its predictions are within 2-fold",
  );
  await expect(
    rules.getByRole("math", { name: /^log base ten of GMFE equals/ }),
  ).toBeVisible();
  await expect(rules).toContainText("1.25-fold and 1.5-fold are reported too");
  await expect(rules).toContainText("more than 10% worse");
});

test("coverage shows simulated routes as untested and blocked routes with the reason", async ({
  page,
}) => {
  // One engine only, so each route appears in exactly one row and the cell can be named.
  await mock(page, DRUGS, null);
  await page.goto("/validate");
  const cov = page.getByTestId("validation-coverage");
  await expect(cov.getByRole("columnheader")).toHaveText([
    "Drug",
    "Intravenous bolus",
    "Intravenous infusion",
    "By mouth",
  ]);
  await expect(cov.locator("td[data-route=iv_bolus]")).toHaveAttribute(
    "data-coverage",
    "untested",
  );
  await expect(cov.locator("td[data-route=iv_bolus]")).toHaveText(
    "Simulated, not validated",
  );
  const oral = cov.locator("td[data-route=oral]");
  await expect(oral).toHaveAttribute("data-coverage", "blocked");
  await expect(oral).toContainText("Blocked");
  await expect(page.getByTestId("coverage-notes")).toContainText(
    "absorption values are not in the knowledge base",
  );
});

test("predicted against observed shows an empty state, not a chart with invented points", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/validate");
  await expect(page.getByTestId("pred-obs")).toHaveCount(0);
  const empty = page.getByTestId("empty-state");
  await expect(empty).toContainText("No observed data to compare with yet");
  await empty.getByRole("link", { name: "Open the Doctor screen" }).click();
  await expect(page).toHaveURL(/\/simulate$/);
});

test("a drug list that fails to load is an alert with the reason; the rules still show", async ({
  page,
}) => {
  // Both engines unreachable. One of the two answering is not a failure: the page reports
  // on the models it could read (F-194), which the test above this one covers.
  await mock(page, null, null);
  await page.goto("/validate");
  await expect(page.getByRole("alert")).toContainText(
    "Could not load the drug models",
  );
  await expect(page.getByTestId("validation-rules")).toBeVisible();
  await expect(page.getByTestId("validation-drugs")).toHaveCount(0);
});

for (const scheme of ["light", "dark"] as const) {
  for (const density of ["comfortable", "compact"] as const) {
    test(`Validation page passes axe (${scheme}, ${density})`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme: scheme });
      await page.addInitScript(
        (d) => localStorage.setItem("vp-density", d),
        density,
      );
      await mock(page);
      await page.goto("/validate");
      await expect(page.getByTestId("validation-coverage")).toBeVisible();
      const res = await new AxeBuilder({ page })
        .include("main")
        .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
        .analyze();
      expect(res.violations).toEqual([]);
    });
  }
}

test("one right edge for the tables, footnotes for the long reasons", async ({
  page,
}) => {
  // Covers: REQ-061
  // Four right edges in one scroll, a five-line cell that made a row 130 px tall, the GMFE
  // formula set as monospace code, and no picture of the page's own subject (F-094).
  await mock(page);
  await page.goto("/validate");
  await expect(page.getByTestId("validation-drugs")).toBeVisible();

  const edges = await page.evaluate(() =>
    ["validation-drugs", "validation-coverage"].map((id) =>
      Math.round(
        document.querySelector(`[data-testid="${id}"]`)!.getBoundingClientRect()
          .right,
      ),
    ),
  );
  expect(new Set(edges).size).toBe(1);

  // The reason a route is blocked is read under the table, not inside a cell.
  const notes = page.getByTestId("coverage-notes");
  await expect(notes).toContainText(
    "absorption values are not in the knowledge base",
  );
  const tallest = await page.evaluate(() =>
    Math.max(
      ...[
        ...document.querySelectorAll(
          '[data-testid="validation-coverage"] tbody tr',
        ),
      ].map((r) => r.getBoundingClientRect().height),
    ),
  );
  expect(tallest).toBeLessThan(70);

  // Formulas are mathematics, not code; and the empty plot shows its axes.
  await expect(page.locator("code.font-mono")).toHaveCount(0);
  await expect(page.getByRole("math").first()).toHaveAttribute(
    "aria-label",
    /fold error equals predicted divided by observed/,
  );
  await expect(page.getByTestId("pvo-axes")).toBeVisible();
});
