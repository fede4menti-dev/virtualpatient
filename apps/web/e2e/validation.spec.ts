// Covers: REQ-060, REQ-062, REQ-002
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

async function mock(page: Page, body: object | null = DRUGS) {
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    body === null
      ? r.fulfill({ status: 502, body: "bad gateway" })
      : r.fulfill({ json: body }),
  );
}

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

test("acceptance rules are shown with their numbers and formulas", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/validate");
  const rules = page.getByTestId("validation-rules");
  await expect(rules).toContainText(
    "at least 90% of its predictions are within 2-fold",
  );
  await expect(rules).toContainText(
    "GMFE = 10^( (1/n) · Σ |log10(fold error)| )",
  );
  await expect(rules).toContainText("1.25-fold and 1.5-fold are reported too");
  await expect(rules).toContainText("more than 10% worse");
});

test("coverage shows simulated routes as untested and blocked routes with the reason", async ({
  page,
}) => {
  await mock(page);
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
  await expect(oral).toContainText(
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
  await mock(page, null);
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
