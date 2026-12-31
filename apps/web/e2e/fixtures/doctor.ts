// Shared made-up API responses and helpers for the doctor screen tests.
import type { Page } from "@playwright/test";

/** Made-up responses in the API's shape. Arbitrary numbers, not real results. */
export const DRUGS = [
  {
    id: "midazolam",
    name: "Midazolam",
    routes: ["iv_bolus", "iv_infusion", "oral"],
    // A route the engine models but this drug has no absorption values for. Kept in the
    // fixture so the "blocked for this drug" path stays covered now that oral, which used
    // to be the example, is open.
    blocked_routes: {
      intramuscular:
        "Not available yet: no absorption values on record for this drug.",
    },
  },
];

export const ROUTES = [
  {
    id: "iv_bolus",
    name: "Intravenous bolus",
    status: "modelled",
    detail: "x",
    assumptions: ["A-0028"],
  },
  {
    id: "iv_infusion",
    name: "Intravenous infusion (constant rate)",
    status: "modelled",
    detail: "x",
    assumptions: ["A-0035"],
  },
  {
    id: "oral",
    name: "Oral",
    status: "modelled",
    detail: "x",
    assumptions: ["A-0050"],
  },
  {
    id: "intramuscular",
    name: "Intramuscular (deltoid, gluteal, vastus lateralis)",
    status: "modelled",
    detail: "x",
    assumptions: [],
  },
  {
    id: "inhaled",
    name: "Inhaled",
    status: "not_modelled",
    detail: "x",
    assumptions: [],
  },
  {
    id: "rectal",
    name: "Rectal",
    status: "not_modelled",
    detail: "x",
    assumptions: [],
  },
];

export function fakeResult(id = "a".repeat(64)) {
  const times = Array.from({ length: 25 }, (_, i) => i);
  const p50 = times.map((t) => 30 * Math.exp(-0.3 * t));
  return {
    snapshot: {
      snapshot_id: id,
      request_hash: id,
      drug_bundle: "d",
      physiology_bundle: "p",
      equations_bundle: "e",
      code_commit: "0123456789abcdef",
      solver: "LSODA rtol=1e-06 atol=1e-09",
      seed: 1,
      samples: 300,
    },
    citations: [
      { key: "bjorkman_2005", identifier: "10.1111/x", title: "t", year: 2005 },
    ],
    drug: "Midazolam",
    route: "iv_bolus",
    times_unit: "h",
    times,
    plasma: {
      unit: "ug/L",
      p05: p50.map((c) => c * 0.6),
      p50,
      p95: p50.map((c) => c * 1.6),
    },
    headline: [
      {
        name: "Plasma level 1 h after the last dose",
        unit: "ug/L",
        p05: 10,
        p50: 15,
        p95: 22,
        explanation: "x",
      },
      {
        name: "Plasma level 24 h after the last dose",
        unit: "ug/L",
        p05: 0,
        p50: 0.02,
        p95: 0.1,
        explanation: "x",
      },
      {
        name: "Total exposure (AUC 0 to 24 h)",
        unit: "ug*h/L",
        p05: 20,
        p50: 31,
        p95: 55,
        explanation: "x",
      },
    ],
    clearance_check: {
      unit: "L/h",
      predicted_p05: 18,
      predicted_p50: 31.7,
      predicted_p95: 47.5,
      observed_mean: 31,
      observed_sd: 9.9,
      observed_population: {
        n: "33",
        sex: "26 female, 7 male",
        age: "28 +/- 8 years (mean +/- SD)",
      },
      observed_source: "Kvitne 2023",
      note: "The model's average clearance comes from liver data.",
    },
    kidney: {
      egfr_ml_min_173: 102.8,
      body_surface_area_m2: 1.65,
      gfr_ml_min: 98,
      formula: "eGFR = ...",
      citation: "Inker 2021",
      flags: ["RANGE_NOT_STATED_IN_SOURCE: shown as extrapolated"],
      note: "Midazolam is cleared almost entirely by the liver.",
    },
    drug_values: [
      {
        key: "midazolam.fu",
        value: 0.024,
        unit: "dimensionless",
        source: "Björkman 2005",
        source_locator: "Methods",
        population: { age_group: "adult" },
        note: null,
        verified: false,
      },
    ],
    kp_used: [
      {
        tissue: "gut",
        kp: 1.384,
        from_source_tissues: ["gi: intestines", "pancreas: spleen_pancreas"],
      },
    ],
    variability: "Between-person spread: CV = 32%.",
    renal_note: "Renal excretion is below 0.1% of the dose.",
    peak_note:
      "No peak level is shown: in the first minutes after an IV bolus ...",
    assumptions: ["A-0025", "A-0026", "A-0027", "A-0028"],
    body_note: "Body: the reference female aged 30 y.",
    grade: "D",
    grade_reasons: [
      {
        code: "DRUG_MODEL_UNVERIFIED",
        message:
          "Midazolam model built from 20 draft records nobody has checked yet",
      },
      {
        code: "MODEL_NOT_VALIDATED",
        message: "checked against one study of healthy volunteers so far",
      },
    ],
    samples: 1000,
    seed: 1,
    tissues: {
      // Made-up levels: each organ is the plasma curve times a ratio; first hour after the dose marked.
      levels: (
        [
          ["lung", 1.5],
          ["liver", 3],
          ["gut", 2.5],
          ["kidney", 3],
          ["brain", 0.8],
          ["heart", 2],
          ["muscle", 1.2],
          ["adipose", 6],
          ["skin", 1.5],
          ["bone", 1],
          ["gonads", 1],
        ] as const
      ).map(([tissue, kp]) => ({
        tissue,
        kp,
        band: {
          unit: "ug/L",
          p05: p50.map((c) => c * kp * 0.5),
          p50: p50.map((c) => c * kp),
          p95: p50.map((c) => c * kp * 1.8),
        },
      })),
      early: times.map((t) => t < 1),
      note: "Each organ's level is the average over the whole organ (A-0016). It is not the level at the drug's site of action.",
    },
    detail: {
      derived: [
        {
          name: "Hepatic blood flow",
          value: 97.3,
          unit: "L/h",
          formula: "Q_H = ...",
        },
      ],
      solver: "LSODA rtol=1e-06 atol=1e-08",
      worst_numerical_error: 3.6e-7,
    },
    tdm: null as object | null,
  };
}

export function fakeTdmResult() {
  const r = fakeResult();
  const after = r.plasma.p50.map((c) => c * 0.7);
  r.tdm = {
    n_levels: 2,
    measured_times: [2, 6],
    measured_levels: [12, 4],
    weighted_residuals: [0.3, -0.4],
    clearance_before: {
      unit: "L/h",
      p05: 18,
      p50: 31.7,
      p95: 47.5,
      most_likely: null,
    },
    clearance_after: {
      unit: "L/h",
      p05: 38,
      p50: 41,
      p95: 45,
      most_likely: 41.2,
    },
    plasma_after: {
      unit: "ug/L",
      p05: after.map((c) => c * 0.9),
      p50: after,
      p95: after.map((c) => c * 1.1),
    },
    headline_after: r.headline,
    effective_sample_size: 870,
    proposals: 1000,
    method: "MAP estimate of liver intrinsic clearance ...",
    citation: "Sheiner LB, Beal SL. ... doi:10.1002/jps.2600711209",
    warnings: ["The level at 2 h was drawn 30 min after a dose."],
    assumptions: ["A-0029", "A-0030"],
  };
  return r;
}

export async function open(
  page: Page,
  sent: unknown[] = [],
  result: object | null = fakeResult(),
) {
  await page.route("**/api/v1/demo/clinician/drugs", (route) =>
    route.fulfill({ json: DRUGS }),
  );
  await page.route("**/api/v1/demo/clinician/routes", (route) =>
    route.fulfill({ json: ROUTES }),
  );
  await page.route("**/api/v1/demo/clinician/simulate", async (route) => {
    const body = route.request().postDataJSON();
    sent.push(body);
    // Each distinct request gets its own snapshot id, as the server does.
    const id = Array.from(JSON.stringify(body))
      .reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) >>> 0, 7)
      .toString(16)
      .padStart(64, "0");
    await route.fulfill(
      result === null
        ? { status: 422, json: { detail: "BLOCKED: x" } }
        : {
            json: {
              ...result,
              // The real server answers for the route it was asked about, so the fixture
              // must too: a mock that always says "iv_bolus" would let a screen that
              // mislabels the route pass, which is a fault this suite once missed.
              route: (body as { route?: string }).route ?? "iv_bolus",
              snapshot: {
                ...(result as { snapshot: object }).snapshot,
                snapshot_id: id,
              },
            },
          },
    );
  });
  await page.goto("/simulate");
}

/**
 * Fill the doctor screen with a valid run.
 *
 * `skipRoute` leaves the route alone for a test that has chosen one itself; without it the
 * intravenous bolus is picked, which is what most tests want.
 */
export async function fill(page: Page, opts: { skipRoute?: boolean } = {}) {
  await page.getByRole("radio", { name: "Female", exact: true }).check();
  await page.getByLabel("Age (years)").fill("30");
  await page.getByLabel("Serum creatinine (µmol/L)").fill("70");
  await page.getByLabel("Drug", { exact: true }).selectOption("midazolam");
  if (!opts.skipRoute) {
    await page.getByRole("radio", { name: "Intravenous bolus" }).check();
  }
  await page.getByLabel("Dose (mg)").fill("1");
  await page.getByRole("checkbox", { name: "None of these apply" }).check();
}
