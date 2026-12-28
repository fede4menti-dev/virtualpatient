// Covers: REQ-045, REQ-052
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const LIST = {
  drugs: ["carbamazepine", "oxcarbazepine", "abacavir", "allopurinol"],
  alleles: ["HLA-B*15:02", "HLA-A*31:01"],
};
const RESULT = {
  drug: "carbamazepine",
  status: "rule_applied",
  genotype_row: "HLA-B*15:02 positive",
  implication: "Greater risk of SJS/TEN",
  recommendations: [
    {
      text: "If patient is carbamazepine-naïve, do not use carbamazepine.",
      classification: "Strong",
    },
  ],
  reactions: ["SJS/TEN"],
  hypersensitivity_type: "Delayed (type IV)",
  notes: [],
  source: "Phillips EJ et al. 2018",
  source_locator: "Table 2",
  grade: "D",
  grade_note: "unverified",
};

test.beforeEach(async ({ page }) => {
  await page.route("**/api/v1/demo/hla/drugs", (r) =>
    r.fulfill({ json: LIST }),
  );
});

test("starts with every allele not tested and no drug chosen", async ({
  page,
}) => {
  await page.goto("/regimens");
  await expect(page.getByTestId("hla-intro")).toContainText("grade D");
  await expect(
    page.getByRole("group", { name: "HLA-B*15:02" }).getByLabel("Not tested"),
  ).toBeChecked();
  await page.getByRole("button", { name: "Check HLA risk" }).click();
  await expect(page.getByRole("alert")).toHaveText("Choose a drug.");
});

test("sends the results and shows the guideline row word for word", async ({
  page,
}) => {
  let sent: unknown = null;
  await page.route("**/api/v1/demo/hla/assess", async (r) => {
    sent = r.request().postDataJSON();
    await r.fulfill({ json: RESULT });
  });
  await page.goto("/regimens");
  await page
    .getByRole("combobox", { name: "Drug", exact: true })
    .selectOption("carbamazepine");
  await page
    .getByRole("group", { name: "HLA-B*15:02" })
    .getByLabel("Positive (carrier)")
    .check();
  await page.getByRole("button", { name: "Check HLA risk" }).click();
  await expect(page.getByTestId("hla-status")).toHaveText(
    "Guideline row found: HLA-B*15:02 positive",
  );
  await expect(page.getByTestId("hla-recs")).toContainText(
    "do not use carbamazepine",
  );
  await expect(page.getByTestId("hla-result")).toContainText("Table 2");
  expect(sent).toEqual({
    drug: "carbamazepine",
    genotypes: { "HLA-B*15:02": "positive", "HLA-A*31:01": "not_tested" },
  });
});

test("old server: says how to restart", async ({ page }) => {
  await page.unroute("**/api/v1/demo/hla/drugs");
  await page.route("**/api/v1/demo/hla/drugs", (r) =>
    r.fulfill({ status: 404, json: {} }),
  );
  await page.goto("/regimens");
  await expect(page.getByTestId("hla-unavailable")).toContainText("./demo.sh");
});

for (const scheme of ["light", "dark"] as const) {
  test(`HLA result passes axe (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.route("**/api/v1/demo/hla/assess", (r) =>
      r.fulfill({ json: RESULT }),
    );
    await page.goto("/regimens");
    await page
      .getByRole("combobox", { name: "Drug", exact: true })
      .selectOption("carbamazepine");
    await page.getByRole("button", { name: "Check HLA risk" }).click();
    await expect(page.getByTestId("hla-result")).toBeVisible();
    const r = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(r.violations).toEqual([]);
  });
}
