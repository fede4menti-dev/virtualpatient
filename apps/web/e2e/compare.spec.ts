// Covers: REQ-082, REQ-002
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { fakeResult, fakeTdmResult, fill, open } from "./fixtures/doctor";

/** Scenario B: three times the exposure, and a longer run (48 h instead of 24 h). Made-up numbers. */
function tripled() {
  const r = fakeResult("b".repeat(64));
  const times = Array.from({ length: 25 }, (_, i) => 2 * i);
  const p50 = times.map((t) => 90 * Math.exp(-0.3 * t));
  return {
    ...r,
    times,
    plasma: {
      unit: "ug/L",
      p05: p50.map((c) => c * 0.6),
      p50,
      p95: p50.map((c) => c * 1.6),
    },
    headline: r.headline.map((m) => ({
      ...m,
      p05: m.p05 * 3,
      p50: m.p50 * 3,
      p95: m.p95 * 3,
    })),
  };
}

const nav = (page: Page, name: string) =>
  page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name })
    .click();

/** Run A, keep it, then run B with dose 2 mg. Client-side navigation keeps the scenarios. */
async function twoRuns(page: Page, bResult?: object) {
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await page.getByRole("button", { name: /Keep as scenario A/ }).click();
  if (bResult) {
    await page.route("**/api/v1/demo/clinician/simulate", (r) =>
      r.fulfill({ json: bResult }),
    );
  }
  await page.getByLabel("Dose (mg)").fill("2");
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("compare")).toBeVisible();
}

test("with nothing run, Compare says what is missing and links to Simulate", async ({
  page,
}) => {
  await page.goto("/compare");
  await expect(
    page.getByRole("heading", { level: 1, name: "Compare" }),
  ).toBeVisible();
  await expect(page.getByTestId("empty-state")).toContainText(
    "No scenarios to compare yet",
  );
  await expect(page.getByText("reloading the page clears them")).toBeVisible();
  await page.getByRole("link", { name: "Go to Simulate" }).click();
  await expect(page).toHaveURL(/\/simulate$/);
});

test("with only scenario A kept, Compare asks for scenario B", async ({
  page,
}) => {
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await page.getByRole("button", { name: /Keep as scenario A/ }).click();
  await nav(page, "Compare");
  await expect(page.getByTestId("empty-state")).toContainText(
    "Scenario A is kept; scenario B is missing",
  );
});

test("Compare shows both scenarios with grade, snapshot, changes and an overlap verdict", async ({
  page,
}) => {
  await twoRuns(page, tripled());
  await nav(page, "Compare");
  const cmp = page.getByTestId("compare");
  await expect(cmp).toBeVisible();
  for (const tag of ["A", "B"]) {
    const card = cmp.getByTestId(`scenario-${tag}`);
    await expect(card).toContainText("300 simulated patients");
    await expect(card.getByText(/^Confidence|Grade D/).first()).toBeVisible();
  }
  await expect(cmp.getByTestId("scenario-B")).toContainText("bbbbbbbbbbbb");
  await expect(cmp.getByTestId("compare-changes")).toContainText("2 mg");
  await expect(cmp.getByTestId("compare-many")).toHaveCount(0);
  const metrics = cmp.getByTestId("compare-metrics");
  const row = (name: string) =>
    metrics.getByRole("row", { name: new RegExp(name) });
  // The change in the middle leads, the spread between patients follows (F-098).
  await expect(row("Total exposure")).toHaveAttribute("data-overlap", "higher");
  await expect(row("Total exposure")).toContainText("Median 3× higher.");
  await expect(row("Total exposure")).toContainText(
    "The two ranges of patients do not overlap.",
  );
  await expect(row("24 h after")).toHaveAttribute("data-overlap", "overlap");
  await expect(row("24 h after")).toContainText(
    "The two ranges of patients overlap.",
  );
  await expect(cmp.getByTestId("compare-overlap-note")).toContainText(
    "not the range of the change for one patient",
  );
  // ISMP units in the table.
  await expect(row("Total exposure")).toContainText("mcg·h/L");
});

test("both charts share one scale, one time axis and one crosshair", async ({
  page,
}) => {
  await twoRuns(page, tripled());
  const charts = page.getByTestId("compare").getByTestId("band-chart");
  await expect(charts).toHaveCount(2);
  const ticks = async (i: number) =>
    charts.nth(i).locator("text.viz-tick").allTextContents();
  expect(await ticks(0)).toEqual(await ticks(1));
  // Hover late in the run: B (48 h) reads out, A (24 h) has no data there and shows nothing.
  await charts.nth(1).scrollIntoViewIfNeeded();
  const box = (await charts.nth(1).boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.85, box.y + box.height / 2);
  const tips = page.getByTestId("compare").getByTestId("chart-tooltip");
  await expect(tips).toHaveCount(1);
  // Hover early: both read out the same time.
  await page.mouse.move(box.x + box.width * 0.3, box.y + box.height / 2);
  await expect(tips).toHaveCount(2);
  const [a, b] = await tips.allTextContents();
  expect(a!.match(/\d+(\.\d+)? h/)?.[0]).toBe(b!.match(/\d+(\.\d+)? h/)?.[0]);
});

test("changing more than one input is flagged", async ({ page }) => {
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await page.getByRole("button", { name: /Keep as scenario A/ }).click();
  await page.getByLabel("Dose (mg)").fill("2");
  await page.getByLabel("Age (years)").fill("60");
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("compare-many")).toContainText(
    "differ in 2 inputs",
  );
});

for (const scheme of ["light", "dark"] as const) {
  for (const density of ["comfortable", "compact"] as const) {
    test(`Compare page passes axe (${scheme}, ${density})`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme: scheme });
      await page.addInitScript(
        (d) => localStorage.setItem("vp-density", d),
        density,
      );
      await twoRuns(page, tripled());
      await nav(page, "Compare");
      await expect(page.getByTestId("compare")).toBeVisible();
      const res = await new AxeBuilder({ page })
        .include("main")
        .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
        .analyze();
      expect(res.violations).toEqual([]);
    });
  }
}

test("one log switch sets both charts, which start on a log axis", async ({
  page,
}) => {
  await twoRuns(page, tripled());
  const cmp = page.getByTestId("compare");
  await expect(cmp.getByTestId("log-toggle")).toHaveCount(0);
  const toggle = cmp.getByTestId("compare-log");
  await expect(toggle).toBeChecked();
  const ticks = async (i: number) =>
    cmp
      .getByTestId("band-chart")
      .nth(i)
      .locator("text.viz-tick")
      .allTextContents();
  const logTicks = await ticks(0);
  expect(logTicks).toEqual(await ticks(1));
  await toggle.uncheck();
  await expect.poll(() => ticks(0)).not.toEqual(logTicks);
  expect(await ticks(0)).toEqual(await ticks(1));
});

test("a doubled dose reads as a doubled median, not as overlapping ranges", async ({
  page,
}) => {
  // Covers: REQ-082
  // The verdict column said "Ranges overlap" with an equals sign while every number had
  // doubled: the one thing that changed was the one thing it did not say (F-098).
  await twoRuns(page, tripled());
  await nav(page, "Compare");
  const metrics = page.getByTestId("compare").getByTestId("compare-metrics");
  const changes = await metrics.getByTestId("median-change").allTextContents();
  expect(changes.length).toBeGreaterThan(0);
  for (const c of changes)
    expect(c).toMatch(/Median .* (higher|lower)\.|Same median\./);
  // Three times the exposure, so no row may claim the medians are the same.
  expect(changes.join(" ")).not.toContain("Same median");
});

test("a linear axis that flattens the course says so instead of looking blank", async ({
  page,
}) => {
  // Covers: REQ-082
  // Unticking the log switch left both plots apparently empty, with no word of explanation
  // (F-099): the first minutes after a bolus take the whole height.
  await twoRuns(page, tripled());
  const cmp = page.getByTestId("compare");
  const spike = cmp.getByTestId("flattened-note");
  await expect(spike).toHaveCount(0);
  await cmp.getByTestId("compare-log").uncheck();
  // The fake curve decays from 90 to under 0.1, so most of it is under one pixel.
  await expect(spike.first()).toContainText("under one pixel");
  await expect(spike.first()).toContainText("log scale");
  await cmp.getByTestId("compare-log").check();
  await expect(spike).toHaveCount(0);
});

/**
 * Scenario B: the same inputs, but with measured levels that put the exposure well above the
 * population prediction. The population headline is left exactly as scenario A's, which is
 * what makes this the case the screen used to get wrong.
 */
function withLevels() {
  const r = fakeTdmResult();
  r.snapshot = { ...r.snapshot, snapshot_id: "b".repeat(64) };
  r.tdm = {
    ...r.tdm!,
    headline_after: r.headline.map((m) => ({
      ...m,
      p05: m.p05 * 4,
      p50: m.p50 * 4,
      p95: m.p95 * 4,
    })),
  };
  return r;
}

test("a run updated by measured levels is compared on the numbers it reports", async ({
  page,
}) => {
  // Covers: REQ-082
  //
  // The screen read data.headline, the population prediction, and never data.tdm
  // headline_after. Scenario B's population headline is identical to A's here, so the
  // comparison read "Same median" while the exposure the app would actually report for B was
  // four times A's: the entire point of having taken a level (F-236).
  await twoRuns(page, withLevels());
  const table = page.getByTestId("compare-metrics");
  await expect(table).toBeVisible();
  await expect(table).not.toContainText("Same median");
  // And the reader is told the two columns are different kinds of answer.
  await expect(page.getByTestId("compare-updated")).toContainText(
    "population prediction",
  );
});

test("with no measured levels in either scenario, nothing claims an update", async ({
  page,
}) => {
  // Covers: REQ-082
  await twoRuns(page, tripled());
  await expect(page.getByTestId("compare-updated")).toHaveCount(0);
});
