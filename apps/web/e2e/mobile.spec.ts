// Covers: REQ-082, REQ-094
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { NAV } from "../src/routes";

test.use({ viewport: { width: 390, height: 844 } });

for (const path of ["/", ...NAV.map((n) => n.path)]) {
  test(`phone width: ${path} fits the screen and keeps the safety labels`, async ({
    page,
  }) => {
    await page.goto(path);
    await expect(page.getByTestId("research-use-label")).toBeVisible();
    const [scroll, inner] = await page.evaluate(() => [
      document.documentElement.scrollWidth,
      window.innerWidth,
    ]);
    expect(scroll).toBeLessThanOrEqual(inner);
    const nav = await page
      .getByRole("navigation", { name: "Main" })
      .boundingBox();
    const main = await page.locator("main").boundingBox();
    expect(nav && main && main.y >= nav.y + nav.height - 1).toBe(true);
  });
}

test("phone width passes axe", async ({ page }) => {
  await page.goto("/simulate");
  const r = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(r.violations).toEqual([]);
});

test("the no-real-data banner is only in the hosted build", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByTestId("hosted-demo-label")).toHaveCount(0);
});
