// Body map on the doctor screen: organ levels at a chosen time (SPEC §11.3 item 5).
// The API is mocked with made-up levels (fixtures/doctor.ts).
// Covers: REQ-086, REQ-080, REQ-082, REQ-048
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { fill, open } from "./fixtures/doctor";

async function result(page: Page) {
  await page.route("**/api/v1/patients**", (r) =>
    r.fulfill({ status: 404, json: {} }),
  );
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  const map = page.getByTestId("body-map");
  await expect(map).toBeVisible();
  return map;
}

/**
 * The same result, switched to the flat diagram.
 *
 * The panel opens on the 3D body, so a test about the schematic SVG has to ask for it. The
 * tests that are about the list, the time slider or the legend need no such switch, and are
 * left alone on purpose: those are the parts that must be the same in both views.
 */
async function flat(page: Page) {
  const map = await result(page);
  await map.getByTestId("body-view").click();
  await expect(map.getByTestId("body-3d")).toHaveCount(0);
  return map;
}

test("opens at the first time after the dose's first hour, with every organ listed", async ({
  page,
}) => {
  const map = await result(page);
  await expect(map.getByTestId("body-map-time")).toHaveText("1 h");
  await expect(map.getByTestId("body-map-early")).toHaveCount(0);
  const rows = map.getByTestId("organ-list").getByRole("button");
  await expect(rows).toHaveCount(11);
  // Ranked, highest first (F-088): fat has the largest Kp in the fixture, brain the smallest.
  await expect(rows.first()).toContainText("Fat");
  await expect(rows.last()).toContainText("Brain");
  // Liver at 1 h: 30·e^(−0.3)·3 = 66.7, range ×0.5 and ×1.8 (fixture values).
  const liver = map.getByTestId("organ-liver");
  await expect(liver).toContainText("66.7 mcg/L");
  await expect(liver).toContainText("90% range 33.3 to 120");
  await expect(liver).toHaveAttribute("aria-pressed", "true");
  await expect(
    map.getByRole("img", { name: /Midazolam level in liver/ }),
  ).toBeVisible();
});

test("the first hour after a dose is marked as not representative", async ({
  page,
}) => {
  const map = await result(page);
  await map.getByLabel("Time after the first dose").fill("0");
  await expect(map.getByTestId("body-map-time")).toHaveText("0 h");
  const note = map.getByTestId("body-map-early");
  await expect(note).toContainText("not representative (A-0028)");
  await expect(note).toHaveAttribute("data-urgency", "Caution");
});

test("choosing an organ on the body or in the list draws its curve", async ({
  page,
}) => {
  const map = await flat(page);
  // Paired organs are two shapes: click one of them (the group's centre is the gap between).
  await map.locator('[data-tissue="adipose"] ellipse').first().click();
  await expect(map.getByTestId("organ-adipose")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(
    map.getByRole("img", { name: /Midazolam level in fat \(adipose\)/ }),
  ).toBeVisible();
  // Keyboard on the body shape.
  await map.locator('[data-tissue="brain"]').focus();
  await page.keyboard.press("Enter");
  await expect(map.getByTestId("organ-brain")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  // The list works the same way.
  await map.getByTestId("organ-kidney").click();
  await expect(map.locator('[data-tissue="kidney"]')).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("shade follows the level and the legend names every step", async ({
  page,
}) => {
  const map = await flat(page);
  const legend = map.getByTestId("body-map-legend").getByRole("listitem");
  await expect(legend).toHaveCount(5);
  await expect(legend.first()).toContainText("below");
  await expect(legend.last()).toContainText("and above");
  // Adipose has the highest ratio in the fixture, so it is in the top step at 1 h.
  await expect(
    map.locator('[data-tissue="adipose"] ellipse').first(),
  ).toHaveAttribute("fill", "var(--color-seq-5)");
  // Each organ's description says its value in words, so shade is never the only cue.
  await expect(map.locator('[data-tissue="liver"]')).toHaveAttribute(
    "aria-label",
    "Liver: 66.7 mcg/L, 90% range 33.3 to 120 mcg/L",
  );
});

test("the shade can compare organs now or over the whole run", async ({
  page,
}) => {
  const map = await flat(page);
  const fat = map.locator('[data-tissue="adipose"] ellipse').first();
  await map.getByLabel("Time after the first dose").fill("24");
  // At 24 h fat is still the highest organ, so "organs at this time" puts it in the top step...
  await expect(fat).toHaveAttribute("fill", "var(--color-seq-5)");
  // ...but over the whole run its level has fallen near the bottom of the scale.
  await map.getByRole("radio", { name: "The whole run" }).check();
  await expect(fat).toHaveAttribute("fill", "var(--color-seq-2)");
  await expect(map.getByText("over the whole run")).toBeVisible();
});

test("play steps through time to the end", async ({ page }) => {
  const map = await result(page);
  await map.getByRole("button", { name: "Play" }).click();
  // Twenty-four steps at PLAY_STEP_MS is under three seconds, and ten was ample while this
  // was an SVG. The 3D view redraws the whole scene on each step, which a machine with no
  // graphics card rasterises in software: measured at 5.5s locally against 3.3s flat, and
  // slower still on a CI runner, where ten seconds got eighteen hours in and failed. The
  // assertion is unchanged, only the patience. Lowering the triangle count to suit a software
  // renderer would cost the still picture that people actually read, so it was left alone.
  await expect(map.getByTestId("body-map-time")).toHaveText("24 h", {
    timeout: 60_000,
  });
  await expect(
    map.getByRole("button", { name: "Play from the start" }),
  ).toBeVisible();
});

for (const scheme of ["light", "dark"] as const) {
  test(`body map passes axe (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    const map = await result(page);
    await map.getByTestId("organ-adipose").click();
    const r = await new AxeBuilder({ page })
      .include('[data-testid="body-map"]')
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(r.violations).toEqual([]);
  });
}

// The scale is one hue, the app's accent, and its lightness must move one way step by step,
// away from the surface: in light mode each step is darker than the one below it, in dark mode
// lighter. It was viridis, which rose in lightness but put its most saturated, most
// eye-catching swatch on the LOWEST band, so colour pointed away from meaning (F-087).
// Every organ must also keep an outline of at least 3:1 against the body fill (WCAG 2.2
// SC 1.4.11), so a step close to the body colour still has a visible edge. The value is
// always in text too. This replaces the earlier rule that the faintest step itself be 2:1
// against the body (M-31), which no five-step ramp meets at both ends; the outline carries
// the edge instead (W-61).
for (const scheme of ["light", "dark"] as const) {
  test(`organ scale moves one way in lightness and every organ keeps a 3:1 outline (${scheme})`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: scheme });
    const map = await flat(page);
    const lum = await page.evaluate(() => {
      const ctx = document
        .createElement("canvas")
        .getContext("2d", { willReadFrequently: true });
      if (!ctx) throw new Error("no 2D canvas");
      const probe = document.createElement("div");
      document.body.append(probe);
      const read = (v: string) => {
        probe.style.color = v.startsWith("--") ? `var(${v})` : v;
        ctx.clearRect(0, 0, 1, 1);
        ctx.fillStyle = getComputedStyle(probe).color;
        ctx.fillRect(0, 0, 1, 1);
        const [r, g, b] = [...ctx.getImageData(0, 0, 1, 1).data].map((x) => {
          const c = x / 255;
          return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
        }) as [number, number, number];
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
      };
      const out = {
        steps: [1, 2, 3, 4, 5].map((i) => read(`--color-seq-${i}`)),
        body: read("--vp-body"),
        outline: read("--vp-organ-line"),
      };
      probe.remove();
      return out;
    });
    const ratio = (a: number, b: number) =>
      (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    const s = lum.steps;
    const darker = scheme === "light";
    for (let i = 1; i < s.length; i++)
      if (darker)
        expect(s[i]!, `step ${i + 1} darker than step ${i}`).toBeLessThan(
          s[i - 1]!,
        );
      else
        expect(s[i]!, `step ${i + 1} lighter than step ${i}`).toBeGreaterThan(
          s[i - 1]!,
        );
    expect(
      ratio(lum.outline, lum.body),
      "organ outline vs body fill",
    ).toBeGreaterThanOrEqual(3);
    // Every organ shape is drawn with that outline.
    const strokes = await map
      .locator("[data-tissue] ellipse, [data-tissue] rect, [data-tissue] path")
      .evaluateAll((els) => els.map((e) => getComputedStyle(e).strokeWidth));
    expect(strokes.length).toBeGreaterThan(0);
    for (const w of strokes) expect(parseFloat(w)).toBeGreaterThanOrEqual(1);
  });
}

test("organs are ranked by level, highest first", async ({ page }) => {
  // Covers: REQ-048
  // Anatomical order put the largest level ninth of eleven with nothing ranking them (F-088).
  await result(page);

  const values = async () =>
    page.evaluate(() =>
      [...document.querySelectorAll('[data-testid^="organ-"]')]
        .filter((el) => el.getAttribute("data-testid") !== "organ-order")
        .map((el) => {
          const text = el.querySelector(".tabular-nums")?.textContent ?? "";
          return Number(text.replace(/,/g, "").match(/[\d.]+/)?.[0] ?? NaN);
        }),
    );

  const ranked = await values();
  expect(ranked.length).toBeGreaterThan(5);
  for (let i = 1; i < ranked.length; i++)
    expect(ranked[i]!).toBeLessThanOrEqual(ranked[i - 1]!);

  // Anatomical order is one click away, and says so.
  await page.getByTestId("organ-order").click();
  await expect(
    page.getByText("Head to foot, as the body map is drawn."),
  ).toBeVisible();
  const anatomical = await values();
  expect(anatomical).not.toEqual(ranked);
});
