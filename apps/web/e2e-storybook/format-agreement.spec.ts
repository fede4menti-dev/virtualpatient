// Covers: REQ-103
// The screen and the report write every number, unit and quantity the same way.
//
// Not a style rule. A clinician who reads "25.6 mcg/L" on screen and "2.56e-02 mg/L" in the
// printed report has to work out whether they are the same number, and sooner or later one
// of them will be read wrong. The two formatters are written in different languages, so the
// only thing that keeps them in step is running both over the same cases.
//
// The cases live in packages/reporting/tests/display_cases.json. The story renders what the
// TypeScript formatter makes of each one, beside what that file says the report writes;
// packages/reporting/tests/test_display.py holds the Python side to the same file. The
// formatter has never seen the expected strings, so neither side grades its own homework.
import { expect, test } from "@playwright/test";

const STORY = "values-formatter-agreement--shared-cases";

// The groups in display_cases.json as they stand. Written out rather than read from the
// file: this harness has no Node types, and a hard floor also catches a story whose import
// quietly resolved to nothing (the comparison below would then have no rows to disagree on).
const LEAST_CASES = 29;

test("the screen writes every shared case exactly as the report does", async ({
  page,
}) => {
  await page.goto(`/iframe.html?id=${STORY}&viewMode=story`);
  await expect(page.getByTestId("format-cases")).toBeVisible();
  const disagreements = await page.evaluate(() =>
    [...document.querySelectorAll("[data-case]")]
      .map((el) => ({
        what: el.getAttribute("data-case") ?? "?",
        want: el.getAttribute("data-expected") ?? "",
        got: (el.textContent ?? "").trim(),
      }))
      .filter((r) => r.got !== r.want)
      .map(
        (r) =>
          `${r.what}: the report writes "${r.want}", the screen "${r.got}"`,
      ),
  );
  expect(disagreements, disagreements.join("; ")).toEqual([]);
});

test("there are cases to check, so the test cannot pass on an empty table", async ({
  page,
}) => {
  await page.goto(`/iframe.html?id=${STORY}&viewMode=story`);
  await expect(page.locator("[data-case]")).toHaveCount(LEAST_CASES);
});
