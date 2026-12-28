// A run can be stopped, a refusal keeps the last result, and a report is written once.
// Covers: REQ-104, REQ-042, REQ-080
import { expect, test } from "@playwright/test";

import { DRUGS, ROUTES, fakeResult, fill, open } from "./fixtures/doctor";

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

test("a run that never answers is abandoned with a reason", async ({
  page,
}) => {
  // Covers: REQ-104
  // A hung request left the screen on "Simulating…" for as long as the tab stayed open
  // (F-111). The ceiling is two minutes in the app; this run uses a short one.
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({ json: DRUGS }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({ json: ROUTES }),
  );
  // Hang for longer than the ceiling this page is built with.
  await page.route("**/api/v1/demo/clinician/simulate", async () => {
    await new Promise(() => {});
  });
  await page.addInitScript(() => {
    (window as unknown as { __vpRunTimeoutMs?: number }).__vpRunTimeoutMs =
      1500;
  });
  await page.goto("/simulate");
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("run-progress")).toBeVisible();
  await expect(page.getByRole("alert").first()).toContainText(
    "the run was abandoned",
    { timeout: 10_000 },
  );
  await expect(
    page.getByRole("button", { name: "Simulate", exact: true }),
  ).toBeEnabled();
});

test("a long run stops promising it will be quick", async ({ page }) => {
  // Covers: REQ-104
  // "usually a few seconds" was printed at 190 s too (F-111).
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({ json: DRUGS }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({ json: ROUTES }),
  );
  await page.route("**/api/v1/demo/clinician/simulate", async () => {
    await new Promise(() => {});
  });
  await page.addInitScript(() => {
    (window as unknown as { __vpSlowRunS?: number }).__vpSlowRunS = 1;
  });
  await page.goto("/simulate");
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  const progress = page.getByTestId("run-progress");
  await expect(progress).toContainText("usually a few seconds");
  await expect(progress).toContainText("longer than usual", {
    timeout: 10_000,
  });
  await expect(progress).not.toContainText("usually a few seconds");
});

test("a finished run survives leaving the screen and coming back", async ({
  page,
}) => {
  // Covers: REQ-104
  // Switching to the Simple model tab and back threw away a finished run of 1,000 patients,
  // with every field blanked and no warning (F-112).
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("doctor-headline")).toBeVisible();
  const headline = await page.getByTestId("doctor-headline").textContent();

  await page.getByRole("tab", { name: "Simple model" }).click();
  await expect(page.getByTestId("doctor-headline")).toHaveCount(0);
  await page.getByRole("tab", { name: "Doctor screen" }).click();

  // The inputs and the result are both still there.
  await expect(page.getByLabel("Age (years)")).toHaveValue("30");
  await expect(page.getByTestId("doctor-headline")).toHaveText(headline!);
});

test("a run interrupted by leaving the screen says so", async ({ page }) => {
  // Covers: REQ-104
  // A kept "running" state has no request behind it any more, so it must not come back as a
  // spinner that never ends (F-112).
  const { release } = await openSlow(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("run-progress")).toBeVisible();
  await page.getByRole("tab", { name: "Simple model" }).click();
  await page.getByRole("tab", { name: "Doctor screen" }).click();
  await expect(page.getByTestId("run-progress")).toHaveCount(0);
  await expect(page.getByRole("alert").first()).toContainText("interrupted");
  await expect(
    page.getByRole("button", { name: "Simulate", exact: true }),
  ).toBeEnabled();
  release();
});
