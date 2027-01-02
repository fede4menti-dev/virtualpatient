// Every control a finger has to hit is at least 44 px tall (WCAG 2.5.5).
// Covers: REQ-082, REQ-094
import { expect, test } from "@playwright/test";

// hasTouch, not just a narrow viewport: the floor is written as @media (pointer: coarse), and
// the existing phone tests set the size alone, which is why they passed for months against a
// rule that applied to nothing (docs/FAULT_LIST.md F-242).
test.use({
  viewport: { width: 390, height: 844 },
  hasTouch: true,
  isMobile: true,
});

/** Controls whose height a finger depends on, and which the floor names. */
const CONTROLS = [
  ".vp-btn",
  ".vp-btn-sm",
  ".vp-nav a",
  "details.vp-fold > summary",
  'label:has(> input[type="radio"])',
  'label:has(> input[type="checkbox"])',
].join(", ");

const MIN = 44;

for (const path of ["/", "/simulate", "/regimens", "/evidence", "/patients"]) {
  test(`every touch target on ${path} is at least ${MIN} px tall`, async ({
    page,
  }) => {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const small = await page.evaluate((sel) => {
      return [...document.querySelectorAll(sel)]
        .filter((n) => (n as HTMLElement).offsetParent !== null)
        .map((n) => ({
          text: (n.textContent ?? "").trim().slice(0, 40),
          height: Math.round(n.getBoundingClientRect().height),
        }))
        .filter((x) => x.height > 0 && x.height < 44);
    }, CONTROLS);
    expect(
      small,
      `controls under ${MIN} px on ${path}: ${JSON.stringify(small)}`,
    ).toEqual([]);
  });
}

test("a mouse still gets the denser sizes", async ({ browser }) => {
  // The floor is for fingers. Applying it everywhere would loosen a deliberately dense screen,
  // so this checks the other half of the media query.
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
  });
  await page.goto("/simulate");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const navHeights = await page
    .locator(".vp-nav a")
    .evaluateAll((ns) =>
      ns.map((n) => Math.round(n.getBoundingClientRect().height)),
    );
  expect(navHeights.length).toBeGreaterThan(0);
  expect(Math.min(...navHeights)).toBeLessThan(44);
  await page.close();
});
