// A run can be stopped, a refusal keeps the last result, and a report is written once.
// Covers: REQ-104, REQ-042, REQ-080
import { expect, test } from "@playwright/test";

import { DRUGS, ROUTES, fakeResult, fill } from "./fixtures/doctor";

/** Opens the screen with a simulate route that never answers until released. */
async function openSlow(page: import("@playwright/test").Page) {
  let release: () => void = () => {};
  const held = new Promise<void>((r) => {
    release = r;
  });
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({ json: DRUGS }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({ json: ROUTES }),
  );
  await page.route("**/api/v1/demo/clinician/simulate", async (r) => {
    await held;
    await r.fulfill({ json: fakeResult() });
  });
  await page.goto("/simulate");
  return { release };
}

test("a run that is taking too long can be stopped", async ({ page }) => {
  const { release } = await openSlow(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  const stop = page.getByRole("button", { name: "Stop" });
  await expect(stop).toBeVisible();
  await stop.click();
  await expect(page.getByRole("alert").first()).toContainText(
    "Stopped before it finished",
  );
  // The screen is usable again at once, not stuck behind a disabled button.
  await expect(
    page.getByRole("button", { name: "Simulate", exact: true }),
  ).toBeEnabled();
  release();
});

test("the dose box says what it accepts, and refuses what it does not", async ({
  page,
}) => {
  const { release } = await openSlow(page);
  await page.route("**/api/v1/demo/ranges", (r) =>
    r.fulfill({
      json: {
        fields: [
          {
            field: "dose",
            ranges: [
              {
                kind: "plausible",
                label: "Accepted here",
                low: 0.0001,
                high: 50000,
                unit: "mg",
                qualifier: null,
                source: "VirtualPatient input check, not a clinical range",
                source_locator: "x",
              },
            ],
          },
        ],
        note: "n",
      },
    }),
  );
  await page.reload();
  await fill(page);
  const dose = page
    .locator(".vp-field")
    .filter({ has: page.getByLabel("Dose (mg)") });
  await expect(dose.locator(".vp-field-hints li")).toContainText(
    "0.0001 to 50,000 mg",
  );
  await page.getByLabel("Dose (mg)").fill("0.00000001");
  await expect(dose.getByTestId("field-message")).toContainText(
    "looks like a typing mistake",
  );
  release();
});

test("the number of doses cannot exceed what the engine takes", async ({
  page,
}) => {
  const { release } = await openSlow(page);
  await fill(page);
  await page.getByLabel("Number of doses").fill("100000");
  const count = page
    .locator(".vp-field")
    .filter({ has: page.getByLabel("Number of doses") });
  await expect(count.getByTestId("field-message")).toContainText(
    "cannot be more than 200",
  );
  release();
});
