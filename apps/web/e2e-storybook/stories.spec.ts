// Covers: REQ-098, REQ-095, REQ-099
// Every component story in light, dark and compact: no axe violations (WCAG 2.2 AA), no console
// errors, and a screenshot that matches the reviewed one. Then interaction tests for the
// components with behaviour (brief §4, §10).
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

type Entry = { id: string; type: string; title: string; name: string };

/** Stories that draw with WebGL, so no stored picture of them can be a constant. */
const WEBGL_STORIES = ["data-charts-tables-and-maps--body-scan"];

async function storyIds(page: Page): Promise<string[]> {
  const res = await page.request.get("/index.json");
  const json = (await res.json()) as { entries: Record<string, Entry> };
  return Object.values(json.entries)
    .filter((e) => e.type === "story")
    .map((e) => e.id)
    .sort();
}

async function show(page: Page, id: string, globals = "theme:light") {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  await page.goto(`/iframe.html?id=${id}&viewMode=story&globals=${globals}`);
  await expect(page.locator("#storybook-root > *").first()).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  return errors;
}

test("the library has a story for every component", async ({ page }) => {
  const ids = await storyIds(page);
  const want = [
    "values-quantity-and-confidence--quantities",
    "values-quantity-and-confidence--ranges",
    "values-quantity-and-confidence--grades",
    "feedback-alerts-progress-and-states--alerts",
    "feedback-alerts-progress-and-states--progress",
    "feedback-alerts-progress-and-states--loading-and-empty",
    "forms-fields-and-search--provenance",
    "forms-fields-and-search--search",
    "forms-fields-and-search--evidence",
    "forms-fields-and-search--result-tabs",
    "data-charts-tables-and-maps--chart",
    "data-charts-tables-and-maps--small-multiples-synced",
    "data-charts-tables-and-maps--timeline",
    "data-charts-tables-and-maps--matrix",
    "data-charts-tables-and-maps--table",
    "data-charts-tables-and-maps--body",
    "shell-patient-banner--pregnant",
  ];
  for (const w of want) expect(ids, w).toContain(w);
});

for (const globals of [
  "theme:light",
  "theme:dark",
  "theme:light;density:compact",
]) {
  test(`every story passes axe and logs no errors (${globals})`, async ({
    page,
  }) => {
    test.setTimeout(240_000);
    const ids = await storyIds(page);
    for (const id of ids) {
      const errors = await show(page, id, globals);
      const r = await new AxeBuilder({ page })
        .include("#storybook-root")
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
        .analyze();
      expect(
        r.violations.map(
          (v) =>
            `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`,
        ),
        `${id} ${globals}`,
      ).toEqual([]);
      expect(errors, `${id} ${globals}`).toEqual([]);
    }
  });
}

for (const theme of ["light", "dark"]) {
  test(`stories look as reviewed (${theme})`, async ({ page }) => {
    test.setTimeout(240_000);
    for (const id of await storyIds(page)) {
      await show(page, id, `theme:${theme}`);
      // A WebGL canvas cannot have a reviewed baseline: the same scene comes out differently
      // from a graphics card and from the software rasteriser CI runs on, so a stored picture
      // would fail for the machine rather than for the change. Those stories are covered by
      // e2e/body-3d.spec.ts, which asserts what was drawn instead of what it looks like.
      if (WEBGL_STORIES.includes(id)) continue;
      // Soft, so one run reports every story that changed, not just the first.
      await expect
        .soft(page.locator("#storybook-root"))
        .toHaveScreenshot(`${id}--${theme}.png`);
    }
  });
}

test.describe("interactions", () => {
  test("data table: sort, keyboard, open and CSV", async ({ page }) => {
    await show(page, "data-charts-tables-and-maps--table");
    const age = page.getByRole("columnheader", { name: /Age/ });
    await age.getByRole("button").click();
    await expect(age).toHaveAttribute("aria-sort", "ascending");
    await age.getByRole("button").click();
    await expect(age).toHaveAttribute("aria-sort", "descending");
    await expect(page.getByText(/400 rows, sorted by Age/)).toBeVisible();
    // Only the rows in view are in the DOM.
    expect(await page.getByTestId("data-row").count()).toBeLessThan(40);
    const first = page.getByTestId("data-row").first();
    await first.focus();
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    await expect(page.locator("tr[aria-selected='true']")).toHaveCount(1);
    await page.keyboard.press("End");
    await expect(page.locator("tr[aria-rowindex='401']")).toBeFocused();
    const dl = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download CSV" }).click();
    const file = await dl;
    expect(file.suggestedFilename()).toMatch(/\.csv$/);
  });

  test("data table: the column edge resizes with the keyboard", async ({
    page,
  }) => {
    await show(page, "data-charts-tables-and-maps--table");
    const sep = page.getByRole("separator", { name: "Resize Name" });
    const before = Number(await sep.getAttribute("aria-valuenow"));
    await sep.focus();
    await page.keyboard.press("ArrowRight");
    await expect(sep).toHaveAttribute("aria-valuenow", String(before + 16));
  });

  test("tabs: arrow keys move and select; only the chosen tab is in the tab order", async ({
    page,
  }) => {
    await show(page, "forms-fields-and-search--result-tabs");
    const check = page.getByRole("tab", {
      name: "Check against real patients",
    });
    await expect(check).toHaveAttribute("aria-selected", "true");
    await expect(
      page.getByRole("tab", { name: "Measured levels" }),
    ).toHaveAttribute("tabindex", "-1");
    await check.focus();
    await page.keyboard.press("ArrowRight");
    await expect(
      page.getByRole("tab", { name: "How it was worked out" }),
    ).toBeFocused();
    await expect(page.getByTestId("tab-body")).toHaveText("Showing: working");
    await page.keyboard.press("ArrowRight");
    await expect(
      page.getByRole("tab", { name: "Measured levels" }),
    ).toBeFocused();
    await page.keyboard.press("End");
    await expect(page.getByTestId("tab-body")).toHaveText("Showing: working");
  });

  test("drug search: type, arrow, enter; Tall Man; no-match message", async ({
    page,
  }) => {
    await show(page, "forms-fields-and-search--search");
    const box = page.getByRole("combobox");
    await box.fill("hydr");
    await expect(page.getByRole("option")).toHaveCount(2);
    await expect(page.getByRole("listbox")).toContainText("hydrOXYzine");
    await expect(page.getByRole("listbox")).toContainText("hydrALAZINE");
    await page.keyboard.press("ArrowDown");
    await expect(page.getByRole("option").nth(1)).toHaveAttribute(
      "aria-selected",
      "true",
    );
    await page.keyboard.press("Enter");
    await expect(box).toHaveValue("");
    await box.fill("Benzodiazepine");
    await expect(page.getByRole("option")).toHaveCount(1);
    await expect(page.getByRole("option")).toContainText("Model available");
    await box.fill("zzzz");
    await expect(page.getByRole("listbox")).toContainText("No drug matches");
  });

  test("interaction matrix: a cell opens its detail; unchecked pairs say so", async ({
    page,
  }) => {
    await show(page, "data-charts-tables-and-maps--matrix");
    await page.getByTestId("pair-Midazolam-Ketoconazole").click();
    await expect(page.getByTestId("pair-detail")).toContainText(
      "CYP3A4 inhibition",
    );
    await expect(page.getByTestId("pair-detail")).toContainText(
      "AUC ratio 4.2",
    );
    await page.getByTestId("pair-Rifampicin-Paracetamol").click();
    await expect(page.getByTestId("pair-detail")).toContainText(
      "not the same as no interaction",
    );
  });

  test("regimen timeline: arrows move a dose, Enter edits, zoom", async ({
    page,
  }) => {
    await show(page, "data-charts-tables-and-maps--timeline");
    const dose = page.getByTestId("dose-control").first();
    await dose.focus();
    await page.keyboard.press("ArrowRight");
    await expect(page.getByTestId("dose-control").first()).toHaveAttribute(
      "aria-label",
      /at 0\.5 h/,
    );
    await page.getByTestId("dose-control").first().focus();
    await page.keyboard.press("Enter");
    await expect(page.getByText("Editing Midazolam dose 1")).toBeVisible();
    await page.getByRole("button", { name: "Zoom in" }).click();
    await expect(page.getByTestId("timeline-window")).toBeVisible();
    await page.getByRole("button", { name: "Zoom out" }).click();
    await expect(page.getByTestId("timeline-window")).toHaveCount(0);
  });

  test("critical alert needs an acknowledgment, then shows the time", async ({
    page,
  }) => {
    await show(page, "feedback-alerts-progress-and-states--alerts");
    await expect(page.getByRole("alert")).toHaveCount(1);
    await page
      .getByRole("button", { name: /Acknowledge/ })
      .first()
      .click();
    await expect(page.getByRole("alert")).toHaveCount(0);
    await expect(page.getByText(/Acknowledged 14:02/)).toBeVisible();
  });

  test("patient banner: details open and close; counts and allergy chips are words", async ({
    page,
  }) => {
    await show(page, "shell-patient-banner--pregnant");
    await expect(page.getByTestId("banner-allergies")).toContainText(
      "PENICILLIN",
    );
    await expect(page.getByTestId("banner-count-critical")).toHaveText(
      "2 critical",
    );
    await expect(page.getByTestId("banner-detail")).toBeHidden();
    await page.getByRole("button", { name: "Details" }).click();
    await expect(page.getByTestId("banner-detail")).toContainText(
      "CKD-EPI 2021",
    );
  });

  test("small multiples share one crosshair", async ({ page }) => {
    await show(page, "data-charts-tables-and-maps--small-multiples-synced");
    const charts = page.getByTestId("band-chart");
    await expect(charts).toHaveCount(4);
    await charts.first().focus();
    await page.keyboard.press("ArrowRight");
    await expect(page.locator(".viz-crosshair")).toHaveCount(4);
  });

  test("chart: thresholds and doses are drawn and named; CSV holds every percentile", async ({
    page,
  }) => {
    await show(page, "data-charts-tables-and-maps--chart");
    await expect(page.getByTestId("threshold-toxic")).toHaveCount(1);
    await expect(page.getByTestId("threshold-minimum")).toHaveCount(1);
    await expect(page.getByTestId("dose-marker")).toHaveCount(2);
    await expect(page.getByTestId("outer-band")).toHaveCount(1);
    await expect(
      page.locator("svg text").filter({ hasText: "Toxic 180" }),
    ).toHaveCount(1);
    await page.evaluate(() => {
      const orig = URL.createObjectURL.bind(URL);
      URL.createObjectURL = (b: Blob | MediaSource) => {
        if (b instanceof Blob)
          void b
            .text()
            .then(
              (t) => ((window as unknown as { lastCsv: string }).lastCsv = t),
            );
        return orig(b);
      };
    });
    await page.getByTestId("chart-csv").click();
    const csv = await page.waitForFunction(
      () => (window as unknown as { lastCsv?: string }).lastCsv,
    );
    const text = (await csv.jsonValue()) as string;
    // CRLF and a byte-order mark, so a spreadsheet reads the file as UTF-8 (F-075).
    const lines = text.replace(/^\uFEFF/, "").split("\r\n");
    expect(lines[0]).toBe(
      "Time (h),2.5th (ng/mL),5th (ng/mL),Median (ng/mL),95th (ng/mL),97.5th (ng/mL)",
    );
    expect(lines.filter((l) => l !== "")).toHaveLength(98);
  });
});
