// The span a course asks the server for, worked out on the form (F-245).
// Covers: REQ-098, REQ-104
import { expect, test } from "@playwright/test";

import { courseSpanHours } from "../src/sim/clinicianApi";
import { DRUGS, ROUTES, fill, open } from "./fixtures/doctor";

const W = 24; // the observation window the server serves

test("the span matches the server's own arithmetic", () => {
  // From _pbpk_request in apps/api/src/vp_api/clinician.py:
  //   tau = interval, or the observation window for a single dose
  //   tail = the window if tau is shorter than it, else tau
  //   span = tau x (doses - 1) + tail + infusion duration
  // Each case below was put to the real server: 223 h is accepted and 240 h refused, with the
  // server naming 240 hours back.
  expect(courseSpanHours(1, null, null, W)).toBe(24);
  expect(courseSpanHours(200, 1, null, W)).toBe(223);
  expect(courseSpanHours(10, 24, null, W)).toBe(240);
  expect(courseSpanHours(200, 24, null, W)).toBe(4800);
  // An infusion pushes the watch out by its own length.
  expect(courseSpanHours(1, null, 2, W)).toBe(26);
});

test("no span is claimed from a half-filled form", () => {
  expect(courseSpanHours(Number(""), null, null, W)).toBe(null);
  expect(courseSpanHours(0, null, null, W)).toBe(null);
  expect(courseSpanHours(Number("abc"), null, null, W)).toBe(null);
  // More than one dose with no interval yet: nothing to multiply.
  expect(courseSpanHours(5, null, null, W)).toBe(null);
  expect(courseSpanHours(5, 0, null, W)).toBe(null);
  // No window served yet, so nothing is assumed about one.
  expect(courseSpanHours(1, null, null, 0)).toBe(null);
});

/** The served bands this screen needs to work the span out. */
async function withWindow(page: import("@playwright/test").Page) {
  await page.route("**/api/v1/demo/ranges", (r) =>
    r.fulfill({
      json: {
        note: "test",
        fields: [
          {
            field: "observation_window",
            ranges: [
              {
                kind: "plausible",
                label: "Watched after the last dose",
                low: W,
                high: W,
                unit: "h",
                source: "set by this app",
                source_locator: "set by this app, not by a source",
              },
            ],
          },
          {
            field: "simulated_window",
            ranges: [
              {
                kind: "plausible",
                label: "Accepted here",
                low: 1,
                high: 232,
                unit: "h",
                source: "set by this app",
                source_locator: "set by this app, not by a source",
              },
            ],
          },
        ],
      },
    }),
  );
}

test("a course too long to simulate is refused on the form, not by the server", async ({
  page,
}) => {
  await open(page);
  await withWindow(page);
  await page.reload();
  await fill(page);
  const run = page.getByRole("button", { name: "Simulate", exact: true });
  await expect(run).toBeEnabled();
  await expect(page.getByTestId("course-too-long")).toHaveCount(0);

  // 10 doses a day apart is 240 h, which the server refuses; every box is inside its own band.
  await page.getByLabel("Number of doses").fill("10");
  await page.getByLabel("Time between doses").fill("24");
  const said = page.getByTestId("course-too-long");
  await expect(said).toBeVisible();
  await expect(said).toContainText("10 days of simulation");
  await expect(said).toContainText("9 days 16 h");
  await expect(run).toBeDisabled();

  // Closer together is inside what the app simulates, and the warning goes.
  await page.getByLabel("Time between doses").fill("1");
  await expect(said).toHaveCount(0);
  await expect(run).toBeEnabled();
});

test("the medicine and routes are the ones this screen was given", async ({
  page,
}) => {
  // Guards the fixture the test above leans on: if open() stopped serving these, the form
  // could not be filled and the span test would pass for the wrong reason.
  await open(page);
  await expect(page.locator("#doc-drug")).toBeVisible();
  expect(DRUGS.length).toBeGreaterThan(0);
  expect(ROUTES.length).toBeGreaterThan(0);
});
