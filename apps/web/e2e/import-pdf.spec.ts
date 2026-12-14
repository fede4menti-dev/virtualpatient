// Covers: REQ-070, REQ-082
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** Made-up responses in the API's shape (a PDF import). Not real patient data. */
const PAGE = { width: 595, height: 842 };
const box = (top: number) => ({
  page: 1,
  x0: 72,
  top,
  x1: 300,
  bottom: top + 10,
});
const cand = (id: string, name: string, value: string, unit: string | null, top: number, critical = true) => ({
  id, name, critical, value, unit, observed_on: "2026-12-01", locator: `page 1, box (72,${top},300,${top + 10})`,
  excerpt: `${name} ${value} ${unit ?? ""}`, extraction: "text", confidence: 0.9, code: null, issues: [],
  box: box(top),
}); // prettier-ignore

const WHITE_PAGE =
  "data:image/svg+xml;utf8," +
  encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${PAGE.width}" height="${PAGE.height}"><rect width="100%" height="100%" fill="white"/></svg>`,
  );

const IMPORTED = {
  document: "made-up-lab-report.pdf",
  candidates: [
    cand("p1-l3-sex", "sex", "female", null, 100),
    cand("p1-l3-birth_date", "birth_date", "1980-03-25", null, 120),
    cand("p1-l9-creatinine", "creatinine", "80", "umol/L", 220),
    cand("p1-l5-weight", "weight", "68", "kg", 136, false),
  ],
  conflicts: [],
  unread: [
    "page 1, line 11: 'Urine creatinine 9.1 mmol/L' is not serum creatinine; not read",
  ],
  pages: [{ number: 1, ...PAGE, image: WHITE_PAGE }],
};

async function open(page: Page, sent: unknown[] = []) {
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/demo/ingest/import", async (r) => {
    sent.push(r.request().postDataJSON());
    await r.fulfill({ json: IMPORTED });
  });
  await page.goto("/simulate");
  await page.getByText("Import from a patient file").click();
}

async function read(page: Page) {
  await page
    .getByRole("button", { name: "Load made-up lab report (PDF)" })
    .click();
  await expect(page.getByText("Loaded: made-up-lab-report.pdf")).toBeVisible();
  await page.getByLabel("Flag values older than (days)").fill("365");
  await page.getByRole("button", { name: "Read file" }).click();
  await expect(page.getByTestId("pdf-pages")).toBeVisible();
}

/** The example file's bytes as base64, worked out in the browser (no Node APIs here). */
const exampleBase64 = (page: Page) =>
  page.evaluate(async () => {
    const buf = new Uint8Array(
      await (await fetch("/examples/made-up-lab-report.pdf")).arrayBuffer(),
    );
    let bin = "";
    for (const x of buf) bin += String.fromCharCode(x);
    return btoa(bin);
  });

test("the example PDF is sent as base64 with kind pdf", async ({ page }) => {
  const sent: { kind: string; content: string; filename: string }[] = [];
  await open(page, sent);
  await read(page);
  expect(sent[0]!.kind).toBe("pdf");
  expect(sent[0]!.filename).toBe("made-up-lab-report.pdf");
  expect(sent[0]!.content).toBe(await exampleBase64(page));
});

test("an uploaded .pdf file is read as base64, not as text", async ({
  page,
}) => {
  const sent: { kind: string; content: string }[] = [];
  await open(page, sent);
  await page
    .getByLabel("File")
    .setInputFiles("public/examples/made-up-lab-report.pdf");
  await expect(page.getByText("Loaded: made-up-lab-report.pdf")).toBeVisible();
  await page.getByLabel("Flag values older than (days)").fill("30");
  await page.getByRole("button", { name: "Read file" }).click();
  await expect(page.getByTestId("pdf-pages")).toBeVisible();
  expect(sent[0]!.kind).toBe("pdf");
  expect(sent[0]!.content).toBe(await exampleBase64(page));
});

test("each value read has a labelled box on the page image", async ({
  page,
}) => {
  await open(page);
  await read(page);
  await expect(
    page.getByRole("img", { name: "Page 1 of made-up-lab-report.pdf" }),
  ).toBeVisible();
  for (const c of IMPORTED.candidates)
    await expect(page.getByTestId(`box-${c.id}`)).toHaveAttribute(
      "aria-label",
      new RegExp(`read on page 1`),
    );
  const b = await page.getByTestId("box-p1-l9-creatinine").boundingBox();
  const img = await page.getByRole("img", { name: /Page 1/ }).boundingBox();
  // The box sits where the server said, as a share of the page (x0 72 of 595 points wide).
  expect(Math.abs((b!.x + 4 - img!.x) / img!.width - 72 / 595)).toBeLessThan(
    0.01,
  );
});

test("clicking a box selects its row, and moving rows moves the box", async ({
  page,
}) => {
  await open(page);
  await read(page);
  await page.getByTestId("box-p1-l9-creatinine").click();
  const row = page.getByTestId("cand-p1-l9-creatinine");
  await expect(row).toBeFocused();
  await expect(row).toHaveAttribute("data-selected", "true");
  await expect(page.getByTestId("box-p1-l9-creatinine")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await page.keyboard.press("j");
  await expect(page.getByTestId("box-p1-l5-weight")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByTestId("box-p1-l9-creatinine")).toHaveAttribute(
    "aria-pressed",
    "false",
  );
});

test("zoom makes the page larger and is a labelled choice", async ({
  page,
}) => {
  await open(page);
  await read(page);
  const img = page.getByRole("img", { name: /Page 1/ });
  const before = (await img.boundingBox())!.width;
  await page
    .getByRole("radiogroup", { name: "Page zoom" })
    .getByLabel("200%")
    .check();
  await expect
    .poll(async () => (await img.boundingBox())!.width)
    .toBeGreaterThan(before * 1.9);
});

test("the screen says scans are not read and what the reader looks for", async ({
  page,
}) => {
  await open(page);
  await expect(
    page.getByText(/A scan or photo has no text to read/),
  ).toBeVisible();
  await expect(
    page.getByText(/serum creatinine, weight, height, sex and date of birth/),
  ).toBeVisible();
});

for (const scheme of ["light", "dark"] as const) {
  test(`PDF review passes axe (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await open(page);
    await read(page);
    await page.getByTestId("box-p1-l9-creatinine").click();
    const res = await new AxeBuilder({ page })
      .include('[data-testid="import"]')
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(res.violations).toEqual([]);
  });
}
