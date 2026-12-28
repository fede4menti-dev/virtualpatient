// Covers: REQ-070, REQ-002, REQ-082
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** Made-up responses in the API's shape. Not real patient data. */
const cand = (id: string, name: string, value: string, unit: string | null, critical: boolean, issues: object[] = []) => ({
  id, name, critical, value, unit, observed_on: "2026-12-01", locator: `Observation/${id} .valueQuantity`,
  excerpt: "{}", extraction: "structured", confidence: 1, code: null, issues,
}); // prettier-ignore

const IMPORTED = {
  document: "made-up-patient.fhir.json",
  candidates: [
    cand("c1", "sex", "female", null, true, [
      {
        code: "ADMIN_GENDER",
        severity: "warning",
        message: "administrative gender",
      },
    ]),
    cand("c2", "birth_date", "1981-03-14", null, true),
    cand("c3", "creatinine", "72", "umol/L", true),
    cand("c4", "weight", "64", "kg", false),
    cand("c5", "weight", "69", "kg", false, [
      { code: "STALE", severity: "warning", message: "1043 days old" },
    ]),
  ],
  conflicts: [
    {
      name: "weight",
      candidate_ids: ["c4", "c5"],
      message: "2 different values: 64 kg, 69 kg",
    },
  ],
  unread: ["Encounter/enc-1"],
};

const BUILT = {
  sex: "female", birth_date: "1981-03-14", age_years: 45, creatinine_umol_l: 72, weight_kg: 64, height_cm: null,
  allergies: ["Penicillin"], medications: ["Omeprazole 20 mg capsule"], conditions: [], missing: [], log: [],
  audit_note: "Demo mode: these review decisions are returned to you but not written to the audit log.",
}; // prettier-ignore

async function open(page: Page, built: unknown[] = []) {
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/demo/ingest/import", (r) =>
    r.fulfill({ json: IMPORTED }),
  );
  await page.route("**/api/v1/demo/ingest/build", async (r) => {
    built.push(r.request().postDataJSON());
    await r.fulfill({ json: BUILT });
  });
  await page.goto("/simulate");
  await page.getByText("Import from a patient file").click();
}

async function read(page: Page) {
  await page.getByRole("button", { name: "Load made-up FHIR file" }).click();
  await expect(
    page.getByText("Loaded: made-up-patient.fhir.json"),
  ).toBeVisible();
  await page.getByLabel("Flag values older than (days)").fill("365");
  await page.getByRole("button", { name: "Read file" }).click();
  await expect(page.getByTestId("import-review")).toBeVisible();
}

test("staleness threshold has no default and must be entered", async ({
  page,
}) => {
  await open(page);
  await page.getByRole("button", { name: "Load made-up FHIR file" }).click();
  await expect(
    page.getByText("Loaded: made-up-patient.fhir.json"),
  ).toBeVisible();
  await page.getByRole("button", { name: "Read file" }).click();
  await expect(page.getByRole("alert")).toContainText("how old a value can be");
});

test("conflicts come first and nothing is used until reviewed", async ({
  page,
}) => {
  await open(page);
  await read(page);
  await expect(page.getByTestId("import-conflicts")).toContainText(
    "Weight: 2 different values",
  );
  const use = page.getByRole("button", { name: "Use reviewed values" });
  await expect(use).toBeDisabled();
  await expect(page.getByTestId("import-open")).toContainText(
    "Sex (c1) not reviewed",
  );
  await expect(page.getByLabel("Age (years)")).toHaveValue("");
});

test("decisions are sent and the doctor form is filled for checking", async ({
  page,
}) => {
  const built: Record<string, unknown>[] = [];
  await open(page, built);
  await read(page);
  for (const id of ["c1", "c2", "c4"])
    await page
      .getByRole("radiogroup", { name: `Decision for ${id}` })
      .getByLabel("Accept")
      .check();
  await page
    .getByRole("radiogroup", { name: "Decision for c5" })
    .getByLabel("Reject")
    .check();
  await page
    .getByRole("radiogroup", { name: "Decision for c3" })
    .getByLabel("Edit")
    .check();
  await page.getByLabel("New value for c3").fill("71");
  await page.getByLabel("Reason for c3").fill("lab report");
  await page.getByRole("button", { name: "Use reviewed values" }).click();
  await expect(page.getByTestId("import-applied")).toContainText(
    "Check each value",
  );
  expect(built[0]!.decisions).toEqual(
    expect.arrayContaining([
      { candidate_id: "c5", action: "reject", reason: "" },
      {
        candidate_id: "c3",
        action: "edit",
        value: "71",
        unit: "umol/L",
        reason: "lab report",
      },
    ]),
  );
  expect(built[0]!.stale_after_days).toBe(365);
  await expect(
    page.getByRole("radio", { name: "Female", exact: true }),
  ).toBeChecked();
  await expect(page.getByLabel("Age (years)")).toHaveValue("45");
  await expect(page.getByLabel("Serum creatinine (µmol/L)")).toHaveValue("72");
  await expect(page.getByTestId("import-applied")).toContainText("Omeprazole");
  await expect(page.getByTestId("import-applied")).toContainText(
    "not written to the audit log",
  );
  await expect(
    page.getByRole("checkbox", { name: "None of these apply" }),
  ).not.toBeChecked();
});

for (const scheme of ["light", "dark"] as const) {
  for (const density of ["comfortable", "compact"] as const) {
    test(`import review passes axe (${scheme}, ${density})`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme: scheme });
      await page.addInitScript(
        (d) => localStorage.setItem("vp-density", d),
        density,
      );
      await open(page);
      await read(page);
      // Scan with an edit open too, so its labelled fields are checked.
      await page
        .getByRole("radiogroup", { name: "Decision for c3" })
        .getByLabel("Edit")
        .check();
      const res = await new AxeBuilder({ page })
        .include('[data-testid="import"]')
        .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
        .analyze();
      expect(res.violations).toEqual([]);
    });
  }
}

test("progress counts reviewed fields out of the total", async ({ page }) => {
  await open(page);
  await read(page);
  const progress = page.getByTestId("import-progress");
  await expect(progress.getByRole("status")).toHaveText("0 of 5 reviewed");
  await page
    .getByRole("radiogroup", { name: "Decision for c1" })
    .getByLabel("Accept")
    .check();
  await expect(progress.getByRole("status")).toHaveText("1 of 5 reviewed");
});

test("keyboard review: J and K move, A accepts, R rejects, E edits", async ({
  page,
}) => {
  await open(page);
  await read(page);
  const row = (id: string) =>
    page.getByTestId("import-review").locator(`tr[data-candidate="${id}"]`);
  await row("c1").focus();
  await page.keyboard.press("a");
  await expect(row("c1")).toHaveAttribute("data-decision", "accept");
  await expect(row("c2")).toBeFocused();
  await page.keyboard.press("j");
  await expect(row("c3")).toBeFocused();
  await page.keyboard.press("k");
  await expect(row("c2")).toBeFocused();
  await page.keyboard.press("r");
  await expect(row("c2")).toHaveAttribute("data-decision", "reject");
  await expect(row("c3")).toBeFocused();
  await page.keyboard.press("e");
  await expect(page.getByLabel("New value for c3")).toBeFocused();
  // Typing in the edit field never triggers the review keys, and the box opens with its
  // value selected, so a correction replaces the number instead of being appended to it
  // (docs/FAULT_LIST.md F-018: "72" + "5" used to become "725").
  await page.keyboard.type("are");
  await expect(page.getByLabel("New value for c3")).toHaveValue("are");
  await expect(row("c3")).toHaveAttribute("data-decision", "edit");
  await expect(
    page.getByTestId("import-progress").getByRole("status"),
  ).toHaveText("3 of 5 reviewed");
  // The app-wide shortcuts list mentions the review keys.
  await row("c4").focus();
  await page.keyboard.press("?");
  await expect(
    page.getByRole("dialog", { name: "Keyboard shortcuts" }),
  ).toContainText("Reviewing an imported file");
});

test("conflict entries jump to the rows in conflict, which are labelled", async ({
  page,
}) => {
  await open(page);
  await read(page);
  await page
    .getByTestId("import-conflicts")
    .getByRole("button", { name: "Go to row c5" })
    .click();
  const c5 = page
    .getByTestId("import-review")
    .locator('tr[data-candidate="c5"]');
  await expect(c5).toBeFocused();
  await expect(c5).toContainText("in conflict");
  await expect(c5).toHaveAccessibleName(/in conflict/);
  await expect(
    page.getByTestId("import-review").locator('tr[data-candidate="c3"]'),
  ).not.toContainText("in conflict");
});

test("edit fields have visible labels, not placeholders", async ({ page }) => {
  await open(page);
  await read(page);
  await page
    .getByRole("radiogroup", { name: "Decision for c3" })
    .getByLabel("Edit")
    .check();
  const cell = page
    .getByTestId("import-review")
    .locator('tr[data-candidate="c3"]');
  for (const text of ["New value", "Unit", "Reason for the change"])
    await expect(cell.getByText(text, { exact: true })).toBeVisible();
  await expect(cell.locator("input[placeholder]")).toHaveCount(0);
});

test("a value the server would refuse cannot be accepted here", async ({
  page,
}) => {
  // Covers: REQ-104
  const blocked = {
    ...IMPORTED,
    candidates: [
      IMPORTED.candidates[0]!,
      IMPORTED.candidates[1]!,
      cand("c3", "creatinine", "-5", "umol/L", true, [
        {
          code: "NOT_POSITIVE",
          severity: "blocking",
          message: "-5 is not greater than 0",
        },
      ]),
    ],
    conflicts: [],
  };
  const built: unknown[] = [];
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/demo/ingest/import", (r) =>
    r.fulfill({ json: blocked }),
  );
  await page.route("**/api/v1/demo/ingest/build", async (r) => {
    built.push(r.request().postDataJSON());
    await r.fulfill({ json: BUILT });
  });
  await page.goto("/simulate");
  await page.getByText("Import from a patient file").click();
  await read(page);

  for (const id of ["c1", "c2", "c3"]) {
    await page.getByRole("radio", { name: `Accept ${id}` }).check();
  }
  await expect(page.getByTestId("import-open")).toContainText(
    "cannot be accepted as it is",
  );
  await expect(
    page.getByRole("button", { name: "Use reviewed values" }),
  ).toBeDisabled();
  expect(built).toHaveLength(0);

  // Rejecting it clears the way: nothing unusable is sent.
  await page.getByRole("radio", { name: "Reject c3" }).check();
  await expect(
    page.getByRole("button", { name: "Use reviewed values" }),
  ).toBeEnabled();
});

test("a file with no values cannot be applied", async ({ page }) => {
  // Covers: REQ-104
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/demo/ingest/import", (r) =>
    r.fulfill({
      json: { ...IMPORTED, candidates: [], conflicts: [], unread: [] },
    }),
  );
  await page.goto("/simulate");
  await page.getByText("Import from a patient file").click();
  await read(page);
  await expect(page.getByTestId("import-open")).toContainText(
    "gave no values to review",
  );
  await expect(
    page.getByRole("button", { name: "Use reviewed values" }),
  ).toBeDisabled();
});

test("on a phone the accept column can be reached", async ({ page }) => {
  // Covers: REQ-082
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page);
  await read(page);
  // Before anything is scrolled, the hint says what is cut off.
  await expect(page.getByTestId("scroll-hint")).toContainText(
    "Accept, Edit and Reject",
  );
  const accept = page.getByRole("radio", { name: "Accept c1" });
  await accept.scrollIntoViewIfNeeded();
  await accept.check();
  await expect(accept).toBeChecked();
});

test("an edit needs a reason and a value before it counts as reviewed", async ({
  page,
}) => {
  // Covers: REQ-104
  const built: unknown[] = [];
  await open(page, built);
  await read(page);
  for (const id of ["c1", "c2"]) {
    await page.getByRole("radio", { name: `Accept ${id}` }).check();
  }
  await page.getByRole("radio", { name: "Accept c4" }).check();
  await page.getByRole("radio", { name: "Reject c5" }).check();
  await page.getByRole("radio", { name: "Edit c3" }).check();

  await expect(page.getByTestId("import-open")).toContainText(
    "edited without a reason",
  );
  await expect(
    page.getByRole("button", { name: "Use reviewed values" }),
  ).toBeDisabled();

  await page.getByLabel("New value for c3").fill("");
  await expect(page.getByTestId("import-open")).toContainText(
    "edited to an empty value",
  );

  await page.getByLabel("New value for c3").fill("81");
  await page.getByLabel("Reason for c3").fill("re-checked against the sample");
  await expect(
    page.getByRole("button", { name: "Use reviewed values" }),
  ).toBeEnabled();
  expect(built).toHaveLength(0);
});

test("the controls are checked here, so no wire field name is ever shown", async ({
  page,
}) => {
  // Covers: REQ-105
  let sent = 0;
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/demo/ingest/import", (r) => {
    sent += 1;
    return r.fulfill({ json: IMPORTED });
  });
  await page.goto("/simulate");
  await page.getByText("Import from a patient file").click();
  await page.getByRole("button", { name: "Load made-up FHIR file" }).click();
  await expect(
    page.getByText("Loaded: made-up-patient.fhir.json"),
  ).toBeVisible();

  const days = page.getByLabel("Flag values older than (days)");
  const note = page.getByTestId("import-message");
  await days.fill("-5");
  await page.getByRole("button", { name: "Read file" }).click();
  await expect(note).toContainText("whole number of days, 1 to 3,650");
  await days.fill("0.5");
  await page.getByRole("button", { name: "Read file" }).click();
  await expect(note).toContainText("whole number of days, 1 to 3,650");
  expect(sent).toBe(0);

  await days.fill("365");
  await page.getByRole("button", { name: "Read file" }).click();
  await expect(page.getByTestId("import-review")).toBeVisible();
  expect(sent).toBe(1);
});

test("the review survives a tab switch", async ({ page }) => {
  // Covers: REQ-070
  await open(page);
  await read(page);
  await page.getByRole("radio", { name: "Accept c1" }).check();
  await expect(page.getByTestId("import-progress")).toContainText(
    "1 of 5 reviewed",
  );

  await page.getByRole("tab", { name: /Simple model/ }).click();
  await page.getByRole("tab", { name: /Doctor screen/ }).click();

  // Open, with the file, the rows and the decision still there.
  await expect(page.getByTestId("import-review")).toBeVisible();
  await expect(
    page.getByText("Loaded: made-up-patient.fhir.json"),
  ).toBeVisible();
  await expect(page.getByTestId("import-progress")).toContainText(
    "1 of 5 reviewed",
  );
  await expect(page.getByRole("radio", { name: "Accept c1" })).toBeChecked();
});

test("a slow read says it is reading, refuses a second press, and only the newest answer lands", async ({
  page,
}) => {
  // Covers: REQ-073
  // Three quick presses used to fire three imports with the panel looking idle, and a slow
  // first answer landed on top of a fast second one, so the table showed one request's
  // values with another request's settings in the boxes (F-013).
  let n = 0;
  const sent: number[] = [];
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (r) =>
    r.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/demo/ingest/import", async (r) => {
    const body = r.request().postDataJSON() as { stale_after_days: number };
    sent.push(body.stale_after_days);
    n += 1;
    const slow = n === 1;
    const answer = {
      ...IMPORTED,
      // The marker rides in a field the screen shows, so the test can see which answer won.
      unread: [
        ...IMPORTED.unread,
        `answer ${n}, threshold ${body.stale_after_days}`,
      ],
    };
    if (slow) await new Promise((done) => setTimeout(done, 3000));
    await r.fulfill({ json: answer });
  });
  await page.goto("/simulate");
  await page.getByText("Import from a patient file").click();
  await page.getByRole("button", { name: "Load made-up FHIR file" }).click();
  await page.getByLabel("Flag values older than (days)").fill("30");

  const button = page.getByRole("button", { name: /Read file|Reading file/ });
  await button.click();
  // It says so, and a second press cannot start a second read.
  await expect(button).toHaveText("Reading file...");
  await expect(button).toBeDisabled();
  await expect(page.getByText(/Reading made-up-patient/)).toBeVisible();

  await expect(page.getByTestId("import-review")).toBeVisible({
    timeout: 10_000,
  });
  expect(sent).toEqual([30]);
  // The second read's answer is the one shown, and the first cannot overwrite it.
  await page.getByLabel("Flag values older than (days)").fill("3650");
  await button.click();
  // The marker sits in the "not read" list, which the screen keeps folded away, so this
  // checks the answer that is in the page, not what is on screen.
  await expect(page.getByText("answer 2, threshold 3650")).toHaveCount(1);
  await page.waitForTimeout(1500);
  await expect(page.getByText("answer 2, threshold 3650")).toHaveCount(1);
  await expect(page.getByText("answer 1, threshold 30")).toHaveCount(0);
});

test("an edited value is checked against the same range as the form's own boxes", async ({
  page,
}) => {
  // Covers: REQ-073, REQ-102
  // An edited value had no check at all: 999,999 umol/L went from the review into the
  // creatinine box and into the audit entry, with no warning anywhere (F-017).
  await page.route("**/api/v1/demo/ranges", (r) =>
    r.fulfill({
      json: {
        note: "test",
        fields: [
          {
            field: "serum_creatinine",
            ranges: [
              {
                kind: "plausible",
                label: "Accepted here",
                low: 1,
                high: 5000,
                unit: "umol/L",
                qualifier: null,
                source: "VirtualPatient input check, not a clinical range",
                source_locator: "set by this app, not by a source",
              },
            ],
          },
        ],
      },
    }),
  );
  await open(page);
  await read(page);
  const row = page
    .locator("[data-testid=import-review] tbody tr")
    .filter({ hasText: "Serum creatinine" })
    .first();
  await row.getByRole("radio", { name: /Edit/ }).click();
  await row.getByLabel(/New value/).fill("999999");
  await row.getByLabel(/^Reason for /).fill("typed by hand for this test");

  const still = page.getByTestId("import-open");
  await expect(still).toContainText(
    "edited to 999,999 µmol/L, which is outside what this app accepts here: 1 to 5,000 µmol/L",
  );
  await expect(
    page.getByRole("button", { name: /Use reviewed values/ }),
  ).toBeDisabled();

  // A value inside the range is accepted, and the warning goes.
  await row.getByLabel(/New value/).fill("88");
  await expect(still).not.toContainText("what this app accepts here");
});
