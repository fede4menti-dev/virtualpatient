// Covers: REQ-045, REQ-052
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const LIST = {
  drugs: ["carbamazepine", "oxcarbazepine", "abacavir", "allopurinol"],
  alleles: ["HLA-B*15:02", "HLA-A*31:01"],
  alleles_by_drug: {
    carbamazepine: ["HLA-B*15:02", "HLA-A*31:01"],
    oxcarbazepine: ["HLA-B*15:02"],
    abacavir: ["HLA-B*57:01"],
    allopurinol: ["HLA-B*58:01"],
  },
};

const RESULT_BASE = {
  drug: "carbamazepine",
  status: "rule_applied",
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
const RESULT = { ...RESULT_BASE, genotype_row: "HLA-B*15:02 positive" };

/** The carbamazepine row that rests on CPIC Table 2 footnote a. */
const ASSUMED = {
  ...RESULT_BASE,
  genotype_row: "HLA-B*15:02 negative and HLA-A*31:01 negative",
  assumed_negative: ["HLA-B*15:02"],
  implication: "Normal risk of carbamazepine-induced SJS/TEN, DRESS, and MPE",
};

/** The same row with both alleles actually tested. */
const TESTED = {
  ...RESULT_BASE,
  genotype_row: "HLA-B*15:02 negative and HLA-A*31:01 negative",
  assumed_negative: [],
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

/** The HLA panel with the listing mocked and both carbamazepine answers ready. */
async function open(page: import("@playwright/test").Page) {
  let both = false;
  await page.route("**/api/v1/demo/hla/assess", async (r) => {
    const sent = r.request().postDataJSON() as {
      genotypes: Record<string, string>;
    };
    both = sent.genotypes["HLA-B*15:02"] === "negative";
    await r.fulfill({ json: both ? TESTED : ASSUMED });
  });
  await page.goto("/regimens");
}

test("only the alleles the chosen drug's own table reads are offered", async ({
  page,
}) => {
  // Covers: REQ-045
  // Both carbamazepine alleles were offered for every drug, so nine combinations of radios
  // gave abacavir the same answer and HLA-B*57:01 could not be entered at all (F-103).
  await open(page);
  const drug = page.getByRole("combobox", { name: "Drug", exact: true });

  await drug.selectOption("carbamazepine");
  await expect(page.getByRole("group", { name: "HLA-B*15:02" })).toBeVisible();
  await expect(page.getByRole("group", { name: "HLA-A*31:01" })).toBeVisible();
  await expect(page.getByTestId("hla-ignored")).toHaveCount(0);

  await drug.selectOption("oxcarbazepine");
  await expect(page.getByRole("group", { name: "HLA-B*15:02" })).toBeVisible();
  await expect(page.getByRole("group", { name: "HLA-A*31:01" })).toHaveCount(0);
  await expect(page.getByTestId("hla-ignored")).toContainText(
    "HLA-A*31:01 is not used for oxcarbazepine",
  );

  await drug.selectOption("abacavir");
  await expect(page.getByRole("group", { name: "HLA-B*15:02" })).toHaveCount(0);
  await expect(page.getByTestId("hla-needs-allele")).toContainText(
    "HLA-B*57:01",
  );
  // One note, not two: nothing here can be entered, so there is nothing to ignore.
  await expect(page.getByTestId("hla-ignored")).toHaveCount(0);
});

test("a row that assumes an untested allele says so beside the claim", async ({
  page,
}) => {
  // Covers: REQ-045
  // The headline read "HLA-B*15:02 negative and HLA-A*31:01 negative" with "Not tested"
  // still selected on screen (F-104).
  await open(page);
  await page
    .getByRole("combobox", { name: "Drug", exact: true })
    .selectOption("carbamazepine");
  await page
    .getByRole("group", { name: "HLA-A*31:01" })
    .getByLabel("Negative")
    .check();
  await page.getByRole("button", { name: "Check HLA risk" }).click();
  await expect(page.getByTestId("hla-status")).toContainText(
    "HLA-B*15:02 negative and HLA-A*31:01 negative",
  );
  await expect(page.getByTestId("hla-assumed")).toContainText(
    "HLA-B*15:02 was not tested",
  );
  await expect(page.getByTestId("hla-assumed")).toContainText(
    "not a result for this patient",
  );

  // Both tested: nothing is assumed, so no qualifier.
  await page
    .getByRole("group", { name: "HLA-B*15:02" })
    .getByLabel("Negative")
    .check();
  await page.getByRole("button", { name: "Check HLA risk" }).click();
  await expect(page.getByTestId("hla-assumed")).toHaveCount(0);
});
