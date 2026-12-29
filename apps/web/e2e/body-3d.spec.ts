// The 3D body on the doctor screen (SPEC §11.3 item 5).
// The API is mocked with made-up levels (fixtures/doctor.ts).
// Covers: REQ-086, REQ-080, REQ-003
//
// The view is a locator, never the datum: these check that every value and every tissue is
// still in words beside it, that the flat diagram is always reachable, and that a reader who
// never touches the canvas loses nothing.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { fill, open } from "./fixtures/doctor";

async function runDoctor(page: Page): Promise<void> {
  await page.route("**/api/v1/patients**", (r) =>
    r.fulfill({ status: 404, json: {} }),
  );
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  await expect(page.getByTestId("body-map")).toBeVisible();
}

test.describe("the body in 3D", () => {
  test("opens on the 3D body, and the flat diagram is one click away", async ({
    page,
  }) => {
    await runDoctor(page);
    await expect(page.getByTestId("body-3d")).toBeVisible();
    await page.getByTestId("body-view").click();
    await expect(page.getByTestId("body-3d")).toHaveCount(0);
    await expect(
      page.getByRole("group", { name: /Schematic body/ }),
    ).toBeVisible();
    await page.getByTestId("body-view").click();
    await expect(page.getByTestId("body-3d")).toBeVisible();
  });

  test("every tissue and every value is in words beside the body", async ({
    page,
  }) => {
    await runDoctor(page);
    await expect(page.getByTestId("body-3d")).toBeVisible();
    const rows = page.getByTestId("organ-list").getByRole("button");
    // The eleven tissues the fixture reports, each with a median and a 90% range, whichever
    // view is open: the canvas adds a picture and takes nothing away.
    await expect(rows).toHaveCount(11);
    for (const t of ["liver", "brain", "adipose", "skin"]) {
      await expect(page.getByTestId(`organ-${t}`)).toContainText("mcg/L");
      await expect(page.getByTestId(`organ-${t}`)).toContainText("90% range");
    }
  });

  test("the body can be turned without a pointer", async ({ page }) => {
    await runDoctor(page);
    const facing = page.getByTestId("body-facing");
    await expect(facing.getByRole("radio")).toHaveCount(4);
    await expect(facing.getByRole("radio", { name: "Front" })).toBeChecked();
    await facing.getByRole("radio", { name: "Front" }).focus();
    await page.keyboard.press("ArrowRight");
    await expect(
      facing.getByRole("radio", { name: "Left side" }),
    ).toBeChecked();
    await expect(page.getByTestId("body-3d")).toHaveAccessibleName(
      /90 degrees/,
    );
  });

  test("a tissue with no one place says the shape is a stand-in", async ({
    page,
  }) => {
    await runDoctor(page);
    // Fat is spread through the body, so no shape on the screen is where it is.
    await page.getByTestId("organ-adipose").click();
    await expect(page.getByTestId("body-3d-standin")).toContainText(
      "stand-in and not where it is",
    );
    // The liver is where it is drawn, so it carries no such warning.
    await page.getByTestId("organ-liver").click();
    await expect(page.getByTestId("body-3d-standin")).toHaveCount(0);
  });

  test("choosing an organ in the list draws its curve, with the 3D body open", async ({
    page,
  }) => {
    await runDoctor(page);
    await page.getByTestId("organ-brain").click();
    await expect(page.getByTestId("organ-brain")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await expect(
      page.getByText(/level in brain \(median and 5th to 95th percentile\)/),
    ).toBeVisible();
  });

  test("the scene is not empty, and turning it redraws", async ({ page }) => {
    await runDoctor(page);
    const view = page.getByTestId("body-3d");
    await expect(view).toBeVisible();
    // Reading the canvas back gives nothing, because WebGL clears its drawing buffer once
    // the frame is composited, and two screenshots of a blank canvas are not reliably
    // identical either, so neither catches an empty scene. What the renderer reports it
    // submitted does: a geometry bug that produced no contours, or an organ list that came
    // out empty, lands here as a count that has collapsed.
    await expect(view).toHaveAttribute(
      "data-drawn",
      /^[1-9]\d* triangles in [1-9]\d* calls, frame \d+$/,
    );
    const drawn = (await view.getAttribute("data-drawn"))!;
    // The wireframe alone is thousands of segments, each drawn as a pair of screen-space
    // quads, and the seven organs add thousands of faces on top.
    expect(Number(drawn.split(" ")[0])).toBeGreaterThan(20_000);
    await page
      .getByTestId("body-facing")
      .getByRole("radio", { name: "Left side" })
      .check();
    await expect(view).toHaveAccessibleName(/90 degrees/);
    // The scene draws on demand and never on a timer, so a later frame number is proof that
    // the turn reached the renderer rather than only the label.
    const after = (await view.getAttribute("data-drawn"))!;
    const frameOf = (a: string) => Number(a.split("frame ")[1]);
    expect(frameOf(after)).toBeGreaterThan(frameOf(drawn));
    expect(Number(after.split(" ")[0])).toBeGreaterThan(20_000);
  });

  test("no accessibility violations with the 3D body on screen", async ({
    page,
  }) => {
    await runDoctor(page);
    await expect(page.getByTestId("body-3d")).toBeVisible();
    const results = await new AxeBuilder({ page })
      .include('[data-testid="body-map"]')
      .analyze();
    expect(results.violations).toEqual([]);
  });
});
