// Saved patients and "Save this run" (REQ-096). The API is mocked; values are made up.
// Covers: REQ-096, REQ-082
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { fakeResult, fill, open } from "./fixtures/doctor";

const PID = "11111111-1111-4111-8111-111111111111";
const RID = "22222222-2222-4222-8222-222222222222";
const T = "2026-12-13T10:00:00Z";
const INPUTS = {
  sex: "female",
  age: { value: 30, unit: "year" },
  creatinine: { value: 70, unit: "micromole / liter" },
  exclusions: [],
  confirmed_none: true,
};
const SUMMARY = { patient_id: PID, label: "Bed 4 test", created_at: T, created_by: "dr_a", latest_version: 1, runs: 1 };
const RUN = {
  run_id: RID,
  patient_version: 1,
  drug: "midazolam",
  route: "iv_bolus",
  grade: "D",
  snapshot_id: "c".repeat(64),
  created_at: T,
  created_by: "dr_a",
};
const DETAIL = {
  patient_id: PID,
  label: "Bed 4 test",
  created_at: T,
  created_by: "dr_a",
  versions: [{ version: 1, inputs: INPUTS, inputs_hash: "1".repeat(64), change_note: null, created_at: T, created_by: "dr_a" }],
  runs: [RUN],
};

/** The same id the simulate mock in fixtures/doctor.ts gives a request. */
const idOf = (body: unknown) =>
  Array.from(JSON.stringify(body))
    .reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) >>> 0, 7)
    .toString(16)
    .padStart(64, "0");

async function store(page: Page, list: object[] = [SUMMARY]) {
  await page.route("**/api/v1/patients", (r) =>
    r.request().method() === "GET" ? r.fulfill({ json: list }) : r.fallback(),
  );
}

for (const [why, answer] of [
  ["the network fails", { abort: true }],
  ["the proxy in front of the API fails", { status: 502 }],
] as const) {
  test(`when ${why}, the list says so quietly and adds no alert`, async ({ page }) => {
    await page.route("**/api/v1/patients**", (r) =>
      "abort" in answer ? r.abort() : r.fulfill({ status: answer.status, body: "Bad Gateway" }),
    );
    for (const path of ["/", "/patients"]) {
      await page.goto(path);
      await expect(page.getByTestId("saving-unreachable")).toContainText("could not be reached");
      await expect(page.getByTestId("saved-patients").getByRole("alert")).toHaveCount(0);
    }
  });
}

test("any other failure is still an alert", async ({ page }) => {
  await page.route("**/api/v1/patients**", (r) => r.fulfill({ status: 500, json: { detail: "database is down" } }));
  await page.goto("/patients");
  await expect(page.getByTestId("saved-patients").getByRole("alert")).toContainText("database is down");
});

test.describe("where saving is off (the demos)", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/api/v1/patients**", (r) => r.fulfill({ status: 404, json: { detail: "Not Found" } }));
  });

  test("Home and Patients say nothing is stored", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByTestId("saving-off")).toContainText("never stores what you type");
    await page.goto("/patients");
    await expect(page.getByTestId("saving-off")).toContainText("needs the hospital database and a login");
  });

  test("the doctor screen offers no save, and says why", async ({ page }) => {
    await open(page);
    await fill(page);
    await page.getByRole("button", { name: "Simulate" }).click();
    await expect(page.getByTestId("doctor-results")).toBeVisible();
    await expect(page.getByTestId("save-run")).toContainText("Saving patients is off here");
    await expect(page.getByRole("button", { name: "Save this run" })).toHaveCount(0);
  });
});

test("Home lists recent patients and links to the record", async ({ page }) => {
  await store(page);
  await page.route(`**/api/v1/patients/${PID}`, (r) => r.fulfill({ json: DETAIL }));
  await page.goto("/");
  const link = page.getByRole("link", { name: "Bed 4 test" });
  await expect(link).toBeVisible();
  await link.click();
  await expect(page).toHaveURL(/\/patients\?open=/);
  await expect(page.getByTestId("patient-record")).toContainText("Version 1: Female, 30 y, creatinine 70 µmol/L");
});

test("a saved run re-runs and says whether it matches", async ({ page }) => {
  await store(page);
  await page.route(`**/api/v1/patients/${PID}`, (r) => r.fulfill({ json: DETAIL }));
  let replays = 0;
  await page.route(`**/api/v1/patients/runs/${RID}/replay`, (r) => {
    replays += 1;
    return r.fulfill({
      json:
        replays === 1
          ? { run_id: RID, identical: true, stored_snapshot_id: RUN.snapshot_id, replay_snapshot_id: RUN.snapshot_id, differences: [] }
          : { run_id: RID, identical: false, stored_snapshot_id: RUN.snapshot_id, replay_snapshot_id: "d".repeat(64), differences: ["headline", "plasma"] },
    });
  });
  await page.goto("/patients");
  await page.getByRole("button", { name: "Bed 4 test" }).click();
  const run = page.getByTestId("saved-run");
  await expect(run).toContainText("midazolam, iv bolus");
  await expect(run).toContainText("Grade D");
  await run.getByRole("button", { name: "Check it re-runs the same" }).click();
  await expect(run.getByRole("status")).toHaveText("Identical: the re-run matches every stored number.");
  await run.getByRole("button", { name: "Check it re-runs the same" }).click();
  await expect(run.getByRole("alert")).toContainText("The re-run differs in: headline, plasma");
  await expect(run.getByRole("alert")).toHaveAttribute("data-urgency", "Caution");
});

test("save a run as a new patient", async ({ page }) => {
  const sent: unknown[] = [];
  await store(page, []);
  const posted: { create?: unknown; run?: unknown } = {};
  await page.route("**/api/v1/patients", (r) => {
    if (r.request().method() !== "POST") return r.fallback();
    posted.create = r.request().postDataJSON();
    return r.fulfill({ status: 201, json: { ...DETAIL, runs: [] } });
  });
  await page.route(`**/api/v1/patients/${PID}/runs`, (r) => {
    posted.run = r.request().postDataJSON();
    const req = sent[sent.length - 1] as object;
    return r.fulfill({
      status: 201,
      json: { run_id: RID, patient_id: PID, patient_version: 1, created_at: T, created_by: "dr_a", request: req, result: { ...fakeResult(), snapshot: { ...fakeResult().snapshot, snapshot_id: idOf(req) } } },
    });
  });
  await open(page, sent);
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  const panel = page.getByTestId("save-run");
  await expect(panel.getByRole("heading", { name: "Save this run" })).toBeVisible();
  await expect(panel.getByRole("radio", { name: "Add to a saved patient" })).toBeDisabled();

  // An NHS-number-shaped label is refused before anything is sent.
  await panel.getByLabel("Local reference").fill("943 476 5919");
  await panel.getByRole("button", { name: "Save this run" }).click();
  await expect(panel.getByRole("alert")).toContainText("looks like an NHS or hospital number");
  expect(posted.create).toBeUndefined();

  await panel.getByLabel("Local reference").fill("Bed 4 test");
  await panel.getByRole("button", { name: "Save this run" }).click();
  await expect(panel.getByRole("status")).toHaveText("Saved to Bed 4 test, version 1.");
  await expect(panel).toContainText("The stored result is the one on screen");
  expect(posted.create).toEqual({ label: "Bed 4 test", inputs: expect.objectContaining({ sex: "female", confirmed_none: true }) });
  // Only the regimen goes with the run: the patient part comes from the saved version.
  const run = posted.run as { version: number; regimen: Record<string, unknown> };
  expect(run.version).toBe(1);
  expect(run.regimen.drug).toBe("midazolam");
  expect(run.regimen).not.toHaveProperty("creatinine");
  expect(run.regimen).not.toHaveProperty("sex");
  await expect(panel.getByRole("link", { name: "Open Bed 4 test in Saved patients" })).toHaveAttribute("href", `/patients?open=${PID}`);
});

test("saving to a saved patient with changed inputs adds a version with a note", async ({ page }) => {
  const sent: unknown[] = [];
  await store(page);
  await page.route(`**/api/v1/patients/${PID}`, (r) => r.fulfill({ json: DETAIL }));
  await page.route("**/api/v1/patients/inputs-hash", (r) => r.fulfill({ json: { inputs_hash: "2".repeat(64) } }));
  let versionBody: unknown = null;
  await page.route(`**/api/v1/patients/${PID}/versions`, (r) => {
    versionBody = r.request().postDataJSON();
    return r.fulfill({
      status: 201,
      json: { ...DETAIL, versions: [...DETAIL.versions, { ...DETAIL.versions[0], version: 2, inputs_hash: "2".repeat(64), change_note: "repeat creatinine" }] },
    });
  });
  let runBody: { version?: number } = {};
  await page.route(`**/api/v1/patients/${PID}/runs`, (r) => {
    runBody = r.request().postDataJSON();
    const req = sent[sent.length - 1] as object;
    return r.fulfill({
      status: 201,
      json: { run_id: RID, patient_id: PID, patient_version: 2, created_at: T, created_by: "dr_a", request: req, result: { ...fakeResult(), snapshot: { ...fakeResult().snapshot, snapshot_id: "e".repeat(64) } } },
    });
  });
  await open(page, sent);
  await fill(page);
  await page.getByLabel("Serum creatinine (µmol/L)").fill("90");
  await page.getByRole("button", { name: "Simulate" }).click();
  const panel = page.getByTestId("save-run");
  await panel.getByRole("radio", { name: "Add to a saved patient" }).check();
  await expect(panel.getByTestId("version-match")).toContainText("The inputs differ from version 1");
  await expect(panel.getByTestId("version-match")).toContainText("Saving adds version 2");
  await panel.getByRole("button", { name: "Save this run" }).click();
  await expect(panel.getByRole("alert")).toContainText("Say what changed");
  expect(versionBody).toBeNull();
  await panel.getByLabel("What changed").fill("repeat creatinine");
  await panel.getByRole("button", { name: "Save this run" }).click();
  await expect(panel.getByRole("status")).toHaveText("Saved to Bed 4 test, version 2.");
  expect(versionBody).toMatchObject({ change_note: "repeat creatinine", inputs: { creatinine: { value: 90 } } });
  expect(runBody.version).toBe(2);
  // The mock returns a different snapshot: the screen must not claim it is the same result.
  await expect(panel.getByRole("alert")).toContainText("The stored result differs from the one on screen");
});

for (const scheme of ["light", "dark"] as const) {
  test(`saved patients and the save panel pass axe (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await store(page);
    await page.route(`**/api/v1/patients/${PID}`, (r) => r.fulfill({ json: DETAIL }));
    await page.route("**/api/v1/patients/inputs-hash", (r) => r.fulfill({ json: { inputs_hash: "1".repeat(64) } }));
    await page.goto("/patients");
    await page.getByRole("button", { name: "Bed 4 test" }).click();
    await expect(page.getByTestId("patient-record")).toBeVisible();
    let r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
    expect(r.violations).toEqual([]);

    await open(page);
    await fill(page);
    await page.getByRole("button", { name: "Simulate" }).click();
    const panel = page.getByTestId("save-run");
    await panel.getByRole("radio", { name: "Add to a saved patient" }).check();
    await expect(panel.getByTestId("version-match")).toContainText("The inputs match version 1");
    r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
    expect(r.violations).toEqual([]);
  });
}
