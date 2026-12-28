// Covers: REQ-084, REQ-025, REQ-082
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** API-shaped records. Values are arbitrary test data, not evidence. */
const record = (over: Record<string, unknown>) => ({
  id: "draft:b:x.y",
  store: "draft",
  name: "y",
  entity_type: "threshold",
  entity_ref: "x",
  value_kind: "point",
  value: "1.25",
  unit: "dimensionless",
  dimension: "[]",
  ci_low: null,
  ci_high: null,
  ci_level: null,
  population: { scope: "test population" },
  status: "unverified",
  dosing_critical: true,
  source: {
    kind: "doi",
    identifier: "10.0000/test",
    title: "A test source",
    year: 2020,
    url: null,
    pmid: "123",
    access_note: "read in full",
  },
  source_locator: "Table 3, column 2",
  check_basis: "primary_text",
  secondary: [],
  note: "a note",
  extraction_method: "assisted",
  extracted_by: "Claude (AI-assisted draft)",
  version: 1,
  bundle: "b@abc",
  quality_grade: null,
  verifiers: 0,
  verifiers_needed: 2,
  ...over,
});

/** The row itself opens the record; there is no button inside the cell (F-048). */
async function openRecord(page: Page, name = "x.y") {
  await page
    .getByTestId("evidence-table")
    .getByTestId("data-row")
    .filter({ hasText: name })
    .first()
    .click();
}

const LIST = {
  items: [
    record({}),
    record({
      id: "draft:b:x.z",
      name: "z",
      status: "disputed",
      value: "2",
      unit: "mL/min",
      dosing_critical: false,
    }),
    record({
      id: "draft:b:x.w",
      name: "w",
      entity_type: "enzyme",
      value: "3",
      unit: "mL/min",
    }),
  ],
  total: 3,
  store: "draft",
  notice:
    "Draft records. None has been checked by a person yet, so every one is unverified.",
  can_verify: false,
};

const TYPES = {
  types: [
    { entity_type: "threshold", count: 2 },
    { entity_type: "enzyme", count: 1 },
  ],
};

async function mock(page: Page, seen: string[] = []) {
  await page.route("**/api/v1/evidence/record-types", async (route) => {
    await route.fulfill({ json: TYPES });
  });
  await page.route("**/api/v1/evidence/records**", async (route) => {
    seen.push(route.request().url());
    await route.fulfill({ json: LIST });
  });
}

test("says so when the list is cut short, never shows a partial list as complete", async ({
  page,
}) => {
  await page.route("**/api/v1/evidence/records**", async (route) => {
    await route.fulfill({ json: { ...LIST, total: 750 } });
  });
  await page.goto("/evidence");
  await expect(page.getByTestId("evidence-count")).toHaveText(
    "Showing the first 3 of 750 records: search or filter to narrow the list",
  );
});

test("lists records with value, unit, status text and draft notice", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/evidence");
  await expect(page.getByTestId("evidence-count")).toHaveText("3 records");
  await expect(page.getByTestId("evidence-notice")).toContainText(
    "Drafts only",
  );
  await expect(page.getByTestId("evidence-notice")).toContainText(
    "not available here",
  );
  const table = page.getByTestId("evidence-table");
  await expect(table).toContainText("x.y");
  await expect(table).toContainText("(no unit)");
  await expect(table).toContainText("mL/min");
  await expect(table.getByText("Unverified").first()).toBeVisible();
  await expect(table.getByText("⚠ Disputed")).toBeVisible();
});

test("filters go to the API, nothing filtered in the page", async ({
  page,
}) => {
  const seen: string[] = [];
  await mock(page, seen);
  await page.goto("/evidence");
  await page.getByLabel("Search").fill("cyp2d6");
  await page.getByLabel("Status").selectOption("verified");
  await page.getByLabel("Type").selectOption("enzyme");
  await expect.poll(() => seen.at(-1) ?? "").toContain("entity_type=enzyme");
  const last = new URL(seen.at(-1) ?? "");
  expect(last.searchParams.get("q")).toBe("cyp2d6");
  expect(last.searchParams.get("status")).toBe("verified");
});

test("choosing a record shows the source, the exact place and the extraction", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/evidence");
  await openRecord(page);
  const detail = page.getByTestId("evidence-detail");
  await expect(detail).toContainText("dosing-critical");
  await expect(detail).toContainText("Applies to");
  await expect(detail).toContainText("AI-assisted draft");
  await expect(detail).toContainText("read in the primary source");
  const src = page.getByTestId("evidence-source");
  await expect(src).toContainText("Table 3, column 2");
  await expect(
    src.getByRole("link", { name: "DOI 10.0000/test" }),
  ).toHaveAttribute("href", "https://doi.org/10.0000/test");
});

test("AI-drafted dosing-critical record says two people are needed", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/evidence");
  await openRecord(page);
  await expect(page.getByTestId("evidence-detail")).toContainText(
    "needs two different people to verify",
  );
  await expect(page.getByTestId("verify-progress")).toHaveText("0 of 2 people");
  await expect(page.getByTestId("evidence-actions")).toHaveCount(0); // demo: no actions
});

const DB_LIST = {
  ...LIST,
  store: "database",
  can_verify: true,
  items: [
    record({ id: "11111111-1111-1111-1111-111111111111@1", store: "database" }),
  ],
};

test("verifier actions: comment required, database message shown, success reloads", async ({
  page,
}) => {
  const posts: unknown[] = [];
  let reply: { status: number; json: unknown } = {
    status: 409,
    json: { detail: "two-person rule: ..." },
  };
  await page.route("**/api/v1/evidence/records?**", (r) =>
    r.fulfill({ json: DB_LIST }),
  );
  await page.route("**/api/v1/evidence/records/*/actions", async (r) => {
    posts.push(r.request().postDataJSON());
    await r.fulfill({ status: reply.status, json: reply.json });
  });
  await page.goto("/evidence");
  await openRecord(page);
  await page.getByRole("button", { name: "Dispute" }).click();
  await expect(page.getByRole("alert")).toContainText("Write a comment first");
  expect(posts).toHaveLength(0);
  await page
    .getByRole("button", { name: "Verify: matches the source" })
    .click();
  await expect(page.getByRole("alert")).toContainText(
    "Not recorded: two-person rule",
  );
  reply = {
    status: 200,
    json: { ...DB_LIST.items[0], status: "unverified", verifiers: 1 },
  };
  await page
    .getByRole("button", { name: "Verify: matches the source" })
    .click();
  await expect(
    page.getByTestId("evidence-actions").getByRole("status"),
  ).toContainText("Recorded");
  expect(posts.at(-1)).toEqual({ action: "verify", comment: null });
});

test("server down is an alert, not an empty library", async ({ page }) => {
  await page.route("**/api/v1/evidence/records**", (r) =>
    r.fulfill({ status: 404 }),
  );
  await page.goto("/evidence");
  await expect(page.getByRole("alert")).toContainText(
    "demo server is not running",
  );
});

for (const scheme of ["light", "dark"] as const) {
  test(`evidence page passes axe (${scheme})`, async ({ page }) => {
    await mock(page);
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto("/evidence");
    await openRecord(page);
    await expect(page.getByTestId("evidence-detail")).toBeVisible();
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(results.violations).toEqual([]);
  });
}

/** n made-up records; every third is not dosing-critical. */
const many = (n: number) =>
  Array.from({ length: n }, (_, i) =>
    record({
      id: `draft:b:p.r${i}`,
      entity_ref: "p",
      name: `r${i}`,
      dosing_critical: i % 3 !== 0,
    }),
  );

test("pages through the API until the list is complete", async ({ page }) => {
  const all = many(520);
  const seen: string[] = [];
  await page.route("**/api/v1/evidence/records**", async (route) => {
    const url = new URL(route.request().url());
    seen.push(url.search);
    const offset = Number(url.searchParams.get("offset") ?? 0);
    const limit = Number(url.searchParams.get("limit"));
    await route.fulfill({
      json: {
        ...LIST,
        items: all.slice(offset, offset + limit),
        total: all.length,
      },
    });
  });
  await page.goto("/evidence");
  await expect(page.getByTestId("evidence-count")).toHaveText("520 records");
  expect(seen.some((q) => q.includes("offset=500"))).toBe(true);
});

test("page filters narrow a complete list and show counts", async ({
  page,
}) => {
  const all = many(9);
  await page.route("**/api/v1/evidence/records**", (r) =>
    r.fulfill({ json: { ...LIST, items: all, total: 9 } }),
  );
  await page.goto("/evidence");
  await expect(
    page.getByTestId("facet-kind").locator("option").nth(1),
  ).toHaveText("DOI (journal article) (9)");
  const critical = page.getByTestId("facet-critical");
  await expect(page.getByText("Dosing-critical only (6)")).toBeVisible();
  await critical.check();
  await expect(page.getByTestId("evidence-count")).toHaveText("6 of 9 records");
  await expect(
    page.getByTestId("evidence-table").getByTestId("data-row"),
  ).toHaveCount(6);
});

test("page filters are off for a partial list, and say why", async ({
  page,
}) => {
  await page.route("**/api/v1/evidence/records**", (r) =>
    r.fulfill({ json: { ...LIST, total: 750 } }),
  );
  await page.goto("/evidence");
  await expect(page.getByTestId("facet-critical")).toBeDisabled();
  await expect(page.getByTestId("facet-kind")).toBeDisabled();
  await expect(page.getByTestId("facet-note")).toContainText(
    "complete list only",
  );
});

test("the record drawer opens from the keyboard, takes focus, and closes with Escape", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/evidence");
  const rows = page.getByTestId("evidence-table").getByTestId("data-row");
  await rows.first().focus();
  await page.keyboard.press("ArrowDown");
  await expect(rows.nth(1)).toBeFocused();
  await page.keyboard.press("Enter");
  const heading = page
    .getByTestId("evidence-detail")
    .getByRole("heading", { level: 2 });
  await expect(heading).toHaveText("x.z");
  await expect(heading).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("evidence-detail")).toHaveCount(0);
  await openRecord(page);
  await page.getByRole("button", { name: "Close record details" }).click();
  await expect(page.getByTestId("evidence-detail")).toHaveCount(0);
});

test("columns sort and the list downloads as CSV", async ({ page }) => {
  await mock(page);
  await page.goto("/evidence");
  const table = page.getByTestId("evidence-table");
  await table.getByRole("button", { name: "Status" }).click();
  await expect(
    table.getByRole("columnheader", { name: "Status" }),
  ).toHaveAttribute("aria-sort", "ascending");
  await expect(table.getByTestId("data-row").first()).toContainText("Disputed");
  const download = page.waitForEvent("download");
  await table.getByRole("button", { name: "Download CSV" }).click();
  expect((await download).suggestedFilename()).toBe("evidence-records.csv");
});

test("evidence page passes axe in compact density with a record open", async ({
  page,
}) => {
  await mock(page);
  await page.addInitScript(() => localStorage.setItem("vp-density", "compact"));
  await page.goto("/evidence");
  await openRecord(page);
  await expect(page.getByTestId("evidence-detail")).toBeVisible();
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(results.violations).toEqual([]);
});

test("the open record says when the filters exclude it", async ({ page }) => {
  // Covers: REQ-084
  // The drawer kept showing a record the page filters had excluded, with nothing to say so
  // (F-141).
  const all = many(9);
  await page.route("**/api/v1/evidence/records**", (r) =>
    r.fulfill({ json: { ...LIST, items: all, total: 9 } }),
  );
  await page.goto("/evidence");
  // r0 is not dosing-critical (i % 3 !== 0), so the filter below excludes it.
  await page.getByTestId("evidence-table").getByText("r0").first().click();
  await expect(page.getByTestId("evidence-detail")).toBeVisible();
  await expect(page.getByTestId("detail-filtered-out")).toHaveCount(0);

  await page.getByTestId("facet-critical").check();
  await expect(page.getByTestId("detail-filtered-out")).toContainText(
    "not in the list beside it",
  );
  await expect(page.getByTestId("evidence-detail")).toBeVisible();
});

test("Escape closes the open record from anywhere on the page", async ({
  page,
}) => {
  // Covers: REQ-084
  // The handler was bound to the drawer, so Escape worked only once focus was inside it
  // (F-142).
  await page.route("**/api/v1/evidence/records**", (r) =>
    r.fulfill({ json: { ...LIST, items: many(9), total: 9 } }),
  );
  await page.goto("/evidence");
  await page.getByTestId("evidence-table").getByText("r1").first().click();
  await expect(page.getByTestId("evidence-detail")).toBeVisible();

  // Focus somewhere else entirely, then press Escape.
  await page.getByTestId("facet-critical").focus();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("evidence-detail")).toHaveCount(0);
  await expect(page).not.toHaveURL(/record=/);
});
