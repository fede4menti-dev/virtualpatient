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
const SUMMARY = {
  patient_id: PID,
  label: "Bed 4 test",
  created_at: T,
  created_by: "dr_a",
  latest_version: 1,
  runs: 1,
};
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
  versions: [
    {
      version: 1,
      inputs: INPUTS,
      inputs_hash: "1".repeat(64),
      change_note: null,
      created_at: T,
      created_by: "dr_a",
    },
  ],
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
  test(`when ${why}, the list says so quietly and adds no alert`, async ({
    page,
  }) => {
    await page.route("**/api/v1/patients**", (r) =>
      "abort" in answer
        ? r.abort()
        : r.fulfill({ status: answer.status, body: "Bad Gateway" }),
    );
    for (const path of ["/", "/patients"]) {
      await page.goto(path);
      await expect(page.getByTestId("saving-unreachable")).toContainText(
        "could not be reached",
      );
      await expect(
        page.getByTestId("saved-patients").getByRole("alert"),
      ).toHaveCount(0);
    }
  });
}

test("any other failure is still an alert", async ({ page }) => {
  await page.route("**/api/v1/patients**", (r) =>
    r.fulfill({ status: 500, json: { detail: "database is down" } }),
  );
  await page.goto("/patients");
  await expect(
    page.getByTestId("saved-patients").getByRole("alert"),
  ).toContainText("database is down");
});

test.describe("where saving is off (the demos)", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/api/v1/patients**", (r) =>
      r.fulfill({ status: 404, json: { detail: "Not Found" } }),
    );
  });

  test("Home and Patients say nothing is stored", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByTestId("saving-off")).toContainText(
      "never stores what you type",
    );
    await page.goto("/patients");
    await expect(page.getByTestId("saving-off")).toContainText(
      "needs the hospital database and a login",
    );
  });

  test("the doctor screen offers no save, and says why", async ({ page }) => {
    await open(page);
    await fill(page);
    await page.getByRole("button", { name: "Simulate" }).click();
    await expect(page.getByTestId("doctor-results")).toBeVisible();
    await expect(page.getByTestId("save-run")).toContainText(
      "Saving patients is off here",
    );
    await expect(
      page.getByRole("button", { name: "Save this run" }),
    ).toHaveCount(0);
  });
});

test("Home lists recent patients and links to the record", async ({ page }) => {
  await store(page);
  await page.route(`**/api/v1/patients/${PID}`, (r) =>
    r.fulfill({ json: DETAIL }),
  );
  await page.goto("/");
  const link = page.getByRole("link", { name: "Bed 4 test" });
  await expect(link).toBeVisible();
  await link.click();
  await expect(page).toHaveURL(/\/patients\?open=/);
  await expect(page.getByTestId("patient-record")).toContainText(
    "Version 1: Female, 30 y, creatinine 70 µmol/L",
  );
});

test("a saved run re-runs and says whether it matches", async ({ page }) => {
  await store(page);
  await page.route(`**/api/v1/patients/${PID}`, (r) =>
    r.fulfill({ json: DETAIL }),
  );
  let replays = 0;
  await page.route(`**/api/v1/patients/runs/${RID}/replay`, (r) => {
    replays += 1;
    return r.fulfill({
      json:
        replays === 1
          ? {
              run_id: RID,
              identical: true,
              stored_snapshot_id: RUN.snapshot_id,
              replay_snapshot_id: RUN.snapshot_id,
              differences: [],
            }
          : {
              run_id: RID,
              identical: false,
              stored_snapshot_id: RUN.snapshot_id,
              replay_snapshot_id: "d".repeat(64),
              differences: ["headline", "plasma"],
            },
    });
  });
  await page.goto("/patients");
  await page.getByRole("button", { name: "Bed 4 test" }).click();
  const run = page.getByTestId("saved-run");
  await expect(run).toContainText("Midazolam, intravenous bolus");
  await expect(run).toContainText("Grade D");
  await run.getByRole("button", { name: "Check it re-runs the same" }).click();
  await expect(run.getByRole("status")).toHaveText(
    "Identical: the re-run matches every stored number.",
  );
  await run.getByRole("button", { name: "Check it re-runs the same" }).click();
  await expect(run.getByRole("alert")).toContainText(
    "The re-run differs in: headline, plasma",
  );
  await expect(run.getByRole("alert")).toHaveAttribute(
    "data-urgency",
    "Caution",
  );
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
      json: {
        run_id: RID,
        patient_id: PID,
        patient_version: 1,
        created_at: T,
        created_by: "dr_a",
        request: req,
        result: {
          ...fakeResult(),
          snapshot: { ...fakeResult().snapshot, snapshot_id: idOf(req) },
        },
      },
    });
  });
  await open(page, sent);
  await fill(page);
  await page.getByRole("button", { name: "Simulate" }).click();
  const panel = page.getByTestId("save-run");
  await expect(
    panel.getByRole("heading", { name: "Save this run" }),
  ).toBeVisible();
  await expect(
    panel.getByRole("radio", { name: "Add to a saved patient" }),
  ).toBeDisabled();

  // An NHS-number-shaped label is refused before anything is sent.
  await panel.getByLabel("Local reference").fill("943 476 5919");
  await panel.getByRole("button", { name: "Save this run" }).click();
  await expect(panel.getByRole("alert")).toContainText(
    "looks like an NHS or hospital number",
  );
  expect(posted.create).toBeUndefined();

  await panel.getByLabel("Local reference").fill("Bed 4 test");
  await panel.getByRole("button", { name: "Save this run" }).click();
  await expect(panel.getByRole("status")).toHaveText(
    "Saved to Bed 4 test, version 1.",
  );
  await expect(panel).toContainText("The stored result is the one on screen");
  expect(posted.create).toEqual({
    label: "Bed 4 test",
    inputs: expect.objectContaining({ sex: "female", confirmed_none: true }),
  });
  // Only the regimen goes with the run: the patient part comes from the saved version.
  const run = posted.run as {
    version: number;
    regimen: Record<string, unknown>;
  };
  expect(run.version).toBe(1);
  expect(run.regimen.drug).toBe("midazolam");
  expect(run.regimen).not.toHaveProperty("creatinine");
  expect(run.regimen).not.toHaveProperty("sex");
  await expect(
    panel.getByRole("link", { name: "Open Bed 4 test in Saved patients" }),
  ).toHaveAttribute("href", `/patients?open=${PID}`);
});

test("saving to a saved patient with changed inputs adds a version with a note", async ({
  page,
}) => {
  const sent: unknown[] = [];
  await store(page);
  await page.route(`**/api/v1/patients/${PID}`, (r) =>
    r.fulfill({ json: DETAIL }),
  );
  await page.route("**/api/v1/patients/inputs-hash", (r) =>
    r.fulfill({ json: { inputs_hash: "2".repeat(64) } }),
  );
  let versionBody: unknown = null;
  await page.route(`**/api/v1/patients/${PID}/versions`, (r) => {
    versionBody = r.request().postDataJSON();
    return r.fulfill({
      status: 201,
      json: {
        ...DETAIL,
        versions: [
          ...DETAIL.versions,
          {
            ...DETAIL.versions[0],
            version: 2,
            inputs_hash: "2".repeat(64),
            change_note: "repeat creatinine",
          },
        ],
      },
    });
  });
  let runBody: { version?: number } = {};
  await page.route(`**/api/v1/patients/${PID}/runs`, (r) => {
    runBody = r.request().postDataJSON();
    const req = sent[sent.length - 1] as object;
    return r.fulfill({
      status: 201,
      json: {
        run_id: RID,
        patient_id: PID,
        patient_version: 2,
        created_at: T,
        created_by: "dr_a",
        request: req,
        result: {
          ...fakeResult(),
          snapshot: { ...fakeResult().snapshot, snapshot_id: "e".repeat(64) },
        },
      },
    });
  });
  await open(page, sent);
  await fill(page);
  await page.getByLabel("Serum creatinine (µmol/L)").fill("90");
  await page.getByRole("button", { name: "Simulate" }).click();
  const panel = page.getByTestId("save-run");
  await panel.getByRole("radio", { name: "Add to a saved patient" }).check();
  await expect(panel.getByTestId("version-match")).toContainText(
    "The inputs differ from version 1",
  );
  await expect(panel.getByTestId("version-match")).toContainText(
    "Saving adds version 2",
  );
  await panel.getByRole("button", { name: "Save this run" }).click();
  await expect(panel.getByRole("alert")).toContainText("Say what changed");
  expect(versionBody).toBeNull();
  await panel.getByLabel("What changed").fill("repeat creatinine");
  await panel.getByRole("button", { name: "Save this run" }).click();
  await expect(panel.getByRole("status")).toHaveText(
    "Saved to Bed 4 test, version 2.",
  );
  expect(versionBody).toMatchObject({
    change_note: "repeat creatinine",
    inputs: { creatinine: { value: 90 } },
  });
  expect(runBody.version).toBe(2);
  // The mock returns a different snapshot: the screen must not claim it is the same result.
  await expect(panel.getByRole("alert")).toContainText(
    "The stored result differs from the one on screen",
  );
});

for (const scheme of ["light", "dark"] as const) {
  test(`saved patients and the save panel pass axe (${scheme})`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await store(page);
    await page.route(`**/api/v1/patients/${PID}`, (r) =>
      r.fulfill({ json: DETAIL }),
    );
    await page.route("**/api/v1/patients/inputs-hash", (r) =>
      r.fulfill({ json: { inputs_hash: "1".repeat(64) } }),
    );
    await page.goto("/patients");
    await page.getByRole("button", { name: "Bed 4 test" }).click();
    await expect(page.getByTestId("patient-record")).toBeVisible();
    let r = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(r.violations).toEqual([]);

    await open(page);
    await fill(page);
    await page.getByRole("button", { name: "Simulate" }).click();
    const panel = page.getByTestId("save-run");
    await panel.getByRole("radio", { name: "Add to a saved patient" }).check();
    await expect(panel.getByTestId("version-match")).toContainText(
      "The inputs match version 1",
    );
    r = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(r.violations).toEqual([]);
  });
}

/** Three made-up saved patients: one without runs, saved by someone else. */
const MANY = [
  SUMMARY,
  {
    ...SUMMARY,
    patient_id: "33333333-3333-4333-8333-333333333333",
    label: "Ward 7 check",
    created_by: "dr_b",
    runs: 0,
    created_at: "2026-12-12T09:00:00Z",
  },
  {
    ...SUMMARY,
    patient_id: "44444444-4444-4444-8444-444444444444",
    label: "Bed 12 trial",
    runs: 3,
    latest_version: 2,
    created_at: "2026-12-14T08:00:00Z",
  },
];

test("the patient list searches by reference or saver, and filters to patients with runs", async ({
  page,
}) => {
  await store(page, MANY);
  await page.goto("/patients");
  const count = page.getByTestId("patient-count");
  await expect(count).toHaveText("3 patients");
  await page.getByLabel("Search saved patients").fill("bed");
  await expect(count).toHaveText("2 of 3 patients");
  await expect(
    page.getByTestId("patient-table").locator("mark").first(),
  ).toHaveText(/bed/i);
  await page.getByLabel("Search saved patients").fill("dr_b");
  await expect(count).toHaveText("1 of 3 patients");
  await page.getByLabel("Search saved patients").fill("");
  await page
    .getByRole("checkbox", { name: "Only patients with saved runs (2)" })
    .check();
  await expect(count).toHaveText("2 of 3 patients");
  await expect(page.getByTestId("patient-table")).not.toContainText(
    "Ward 7 check",
  );
  await page.getByLabel("Search saved patients").fill("ward");
  await expect(page.getByTestId("empty-state")).toContainText(
    "No saved patients match",
  );
  await page.getByRole("button", { name: "Clear search and filter" }).click();
  await expect(count).toHaveText("3 patients");
});

test("newest first by default; a column header sorts and CSV downloads the rows", async ({
  page,
}) => {
  await store(page, MANY);
  await page.goto("/patients");
  const firstRef = () =>
    page.getByTestId("patient-table").getByTestId("data-row").first();
  await expect(firstRef()).toContainText("Bed 12 trial");
  // Natural order: "Bed 4" before "Bed 12".
  await page.getByRole("button", { name: /^Reference/ }).click();
  await expect(firstRef()).toContainText("Bed 4 test");
  await page.getByRole("button", { name: /^Runs/ }).click();
  await expect(firstRef()).toContainText("Ward 7 check");
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Download CSV" }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/^saved-patients/);
});

test("opening a patient shows the record beside the list; Escape or Close shuts it", async ({
  page,
}) => {
  await store(page);
  await page.route(`**/api/v1/patients/${PID}`, (r) =>
    r.fulfill({ json: DETAIL }),
  );
  await page.goto("/patients");
  const ref = page.getByRole("button", { name: "Bed 4 test" });
  await ref.click();
  await expect(ref).toHaveAttribute("aria-expanded", "true");
  const record = page.getByTestId("patient-record");
  await expect(
    record.getByRole("heading", { name: "Bed 4 test" }),
  ).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(record).toHaveCount(0);
  await ref.click();
  await record.getByRole("button", { name: "Close patient record" }).click();
  await expect(record).toHaveCount(0);
});

for (const scheme of ["light", "dark"] as const) {
  for (const density of ["comfortable", "compact"] as const) {
    test(`patient list with a record open passes axe (${scheme}, ${density})`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme: scheme });
      await page.addInitScript(
        (d) => localStorage.setItem("vp-density", d),
        density,
      );
      await store(page, MANY);
      await page.route(`**/api/v1/patients/${PID}`, (r) =>
        r.fulfill({ json: DETAIL }),
      );
      await page.goto("/patients");
      await page.getByRole("button", { name: "Bed 4 test" }).click();
      await expect(page.getByTestId("patient-record")).toBeVisible();
      const res = await new AxeBuilder({ page })
        .include("[data-testid=saved-patients]")
        .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
        .analyze();
      expect(res.violations).toEqual([]);
    });
  }
}

test("a very long reference does not push the other columns out of the table", async ({
  page,
}) => {
  // Covers: REQ-082
  await store(page, [
    {
      ...SUMMARY,
      label: "Bay 3 side room, left of the door, afternoon round, long label",
    },
  ]);
  await page.goto("/patients");
  await expect(page.getByTestId("patient-count")).toHaveText("1 patient");
  const box = await page.evaluate(() => {
    const table = document.querySelector("table[aria-rowcount]")!;
    const cells = [...table.querySelectorAll("tbody td")];
    const t = table.getBoundingClientRect();
    return {
      firstWidth: Math.round(cells[0]!.getBoundingClientRect().width),
      lastRight: Math.round(
        cells[cells.length - 1]!.getBoundingClientRect().right,
      ),
      tableRight: Math.round(t.right),
      cells: cells.length,
    };
  });
  expect(box.cells).toBeGreaterThan(3);
  // The Reference column keeps its configured width whatever is in it.
  expect(box.firstWidth).toBeLessThan(400);
  // The last column still ends inside the table, so none is pushed out of reach.
  expect(box.lastRight).toBeLessThanOrEqual(box.tableRight + 2);
});

test("a reference that reads as a spreadsheet formula is exported as text", async ({
  page,
}) => {
  // Covers: REQ-082
  await store(page, [{ ...SUMMARY, label: "=cmd|'/C calc'!A0" }]);
  await page.goto("/patients");
  // The file's own bytes, caught where the app makes them: the test needs no file system.
  await page.evaluate(() => {
    const real = URL.createObjectURL.bind(URL);
    URL.createObjectURL = (o: Blob | MediaSource) => {
      if (o instanceof Blob && o.type === "text/csv")
        (window as unknown as { csvBytes?: Promise<number[]> }).csvBytes = o
          .arrayBuffer()
          .then((b) => [...new Uint8Array(b)]);
      return real(o);
    };
  });
  await page.getByRole("button", { name: "Download CSV" }).click();
  const bytes = await page.evaluate(
    () => (window as unknown as { csvBytes: Promise<number[]> }).csvBytes,
  );
  // Byte for byte, as a spreadsheet will read the file.
  expect(bytes.slice(0, 3)).toEqual([0xef, 0xbb, 0xbf]);
  const text = new TextDecoder().decode(new Uint8Array(bytes));
  // The apostrophe keeps the cell text in Excel, Numbers and LibreOffice.
  expect(text).toContain("'=cmd|'/C calc'!A0");
  expect(text).not.toContain("\n=cmd");
});

test("a screen that says nothing is stored never prints a stored record", async ({
  page,
}) => {
  // Covers: REQ-096
  // The list is unavailable (as in demo mode), but the record endpoint answers.
  let recordAsked = 0;
  await page.route("**/api/v1/patients", (r) =>
    r.request().method() === "GET" ? r.fulfill({ status: 404 }) : r.fallback(),
  );
  await page.route(`**/api/v1/patients/${PID}`, (r) => {
    recordAsked += 1;
    return r.fulfill({ json: DETAIL });
  });
  await page.goto(`/patients?open=${PID}`);
  await expect(page.getByTestId("record-unavailable")).toBeVisible();
  await expect(page.getByTestId("patient-record")).toBeHidden();
  // Nothing stored was even asked for.
  expect(recordAsked).toBe(0);
});

test("a malformed patient list ends the loading state with a reason", async ({
  page,
}) => {
  // Covers: REQ-096
  // The JSON parse sat outside the fetch's try, so a body that was not JSON threw out of the
  // promise and the section read "Loading saved patients…" for ever (F-109).
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.route("**/api/v1/patients", (r) =>
    r.fulfill({
      status: 200,
      contentType: "application/json",
      body: "{not json",
    }),
  );
  await page.goto("/");
  const saved = page.getByTestId("saved-patients");
  await expect(saved).toContainText("could not be read");
  await expect(saved).not.toContainText("Loading saved patients");
  expect(errors).toEqual([]);
});

test("the API badge follows the API, not the page load", async ({ page }) => {
  // Covers: REQ-096
  // The footer checked /health once at mount and kept "connected" in green while every
  // request on the page was failing (F-110).
  let healthy = true;
  await page.route("**/health", (r) =>
    healthy
      ? r.fulfill({ json: { status: "ok" } })
      : r.fulfill({ status: 503, json: { status: "down" } }),
  );
  await page.goto("/");
  await expect(page.getByTestId("api-status")).toHaveText("connected");

  // The next failed request is enough: the badge does not wait for its own interval.
  healthy = false;
  await page.route("**/api/v1/patients", (r) => r.fulfill({ status: 503 }));
  await page.reload();
  await expect(page.getByTestId("api-status")).toHaveText("not reachable");
});
