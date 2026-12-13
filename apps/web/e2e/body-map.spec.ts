// Body map on the doctor screen: organ levels at a chosen time (SPEC §11.3 item 5).
// The API is mocked with made-up levels (fixtures/doctor.ts).
// Covers: REQ-086, REQ-080, REQ-082
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { fill, open } from "./fixtures/doctor";

async function result(page: Page) {
  await page.route("**/api/v1/patients**", (r) => r.fulfill({ status: 404, json: {} }));
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  const map = page.getByTestId("body-map");
  await expect(map).toBeVisible();
  return map;
}

test("opens at the first time after the dose's first hour, with every organ listed", async ({ page }) => {
  const map = await result(page);
  await expect(map.getByTestId("body-map-time")).toHaveText("1 h");
  await expect(map.getByTestId("body-map-early")).toHaveCount(0);
  const rows = map.getByRole("list").last().getByRole("button");
  await expect(rows).toHaveCount(11);
  await expect(rows.first()).toContainText("Brain");
  await expect(rows.last()).toContainText("Skin (body outline)");
  // Liver at 1 h: 30·e^(−0.3)·3 = 66.7, range ×0.5 and ×1.8 (fixture values).
  const liver = map.getByTestId("organ-liver");
  await expect(liver).toContainText("66.7 µg/L");
  await expect(liver).toContainText("90% range 33.3 to 120");
  await expect(liver).toHaveAttribute("aria-pressed", "true");
  await expect(map.getByRole("img", { name: /Midazolam level in liver/ })).toBeVisible();
});

test("the first hour after a dose is marked as not representative", async ({ page }) => {
  const map = await result(page);
  await map.getByLabel("Time after the first dose").fill("0");
  await expect(map.getByTestId("body-map-time")).toHaveText("0 h");
  const note = map.getByTestId("body-map-early");
  await expect(note).toContainText("not representative (A-0028)");
  await expect(note).toHaveAttribute("data-urgency", "Caution");
});

test("choosing an organ on the body or in the list draws its curve", async ({ page }) => {
  const map = await result(page);
  // Paired organs are two shapes: click one of them (the group's centre is the gap between).
  await map.locator('[data-tissue="adipose"] ellipse').first().click();
  await expect(map.getByTestId("organ-adipose")).toHaveAttribute("aria-pressed", "true");
  await expect(map.getByRole("img", { name: /Midazolam level in fat \(adipose\)/ })).toBeVisible();
  // Keyboard on the body shape.
  await map.locator('[data-tissue="brain"]').focus();
  await page.keyboard.press("Enter");
  await expect(map.getByTestId("organ-brain")).toHaveAttribute("aria-pressed", "true");
  // The list works the same way.
  await map.getByTestId("organ-kidney").click();
  await expect(map.locator('[data-tissue="kidney"]')).toHaveAttribute("aria-pressed", "true");
});

test("shade follows the level and the legend names every step", async ({ page }) => {
  const map = await result(page);
  const legend = map.getByTestId("body-map-legend").getByRole("listitem");
  await expect(legend).toHaveCount(5);
  await expect(legend.first()).toContainText("below");
  await expect(legend.last()).toContainText("and above");
  // Adipose has the highest ratio in the fixture, so it is in the top step at 1 h.
  await expect(map.locator('[data-tissue="adipose"] ellipse').first()).toHaveAttribute("fill", "var(--vp-seq-5)");
  // Each organ's description says its value in words, so shade is never the only cue.
  await expect(map.locator('[data-tissue="liver"]')).toHaveAttribute("aria-label", "Liver: 66.7 µg/L, 90% range 33.3 to 120");
});

test("the shade can compare organs now or over the whole run", async ({ page }) => {
  const map = await result(page);
  const fat = map.locator('[data-tissue="adipose"] ellipse').first();
  await map.getByLabel("Time after the first dose").fill("24");
  // At 24 h fat is still the highest organ, so "organs at this time" puts it in the top step...
  await expect(fat).toHaveAttribute("fill", "var(--vp-seq-5)");
  // ...but over the whole run its level has fallen near the bottom of the scale.
  await map.getByRole("radio", { name: "The whole run" }).check();
  await expect(fat).toHaveAttribute("fill", "var(--vp-seq-2)");
  await expect(map.getByText("over the whole run")).toBeVisible();
});

test("play steps through time to the end", async ({ page }) => {
  const map = await result(page);
  await map.getByRole("button", { name: "Play" }).click();
  await expect(map.getByTestId("body-map-time")).toHaveText("24 h", { timeout: 10_000 });
  await expect(map.getByRole("button", { name: "Play from the start" })).toBeVisible();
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

// The scale must stay readable on what the organs sit on: each step darker (light mode) or lighter
// (dark mode) than the last, and the faintest step at least 2:1 against both the body fill and the
// page (M-31: the first scale's lowest step was 1.18:1 and nearly vanished).
for (const scheme of ["light", "dark"] as const) {
  test(`organ scale stays ordered and visible on the body and the page (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto("/");
    const lum = await page.evaluate(() => {
      const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
      if (!ctx) throw new Error("no 2D canvas");
      const probe = document.createElement("div");
      document.body.append(probe);
      const read = (v: string) => {
        probe.style.color = `var(${v})`;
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
        steps: [1, 2, 3, 4, 5].map((i) => read(`--vp-seq-${i}`)),
        body: read("--vp-body"),
        page: read("--vp-surface"),
      };
      probe.remove();
      return out;
    });
    const ratio = (a: number, b: number) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    const s = lum.steps;
    for (let i = 1; i < s.length; i++) {
      if (scheme === "light") expect(s[i]!, `step ${i + 1} darker than step ${i}`).toBeLessThan(s[i - 1]!);
      else expect(s[i]!, `step ${i + 1} lighter than step ${i}`).toBeGreaterThan(s[i - 1]!);
    }
    expect(ratio(s[0]!, lum.body), "faintest step vs body fill").toBeGreaterThanOrEqual(2);
    expect(ratio(s[0]!, lum.page), "faintest step vs page").toBeGreaterThanOrEqual(2);
  });
}
