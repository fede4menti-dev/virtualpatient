// Made-up example data for the component library. Arbitrary numbers, not real results.
import type { DrugEntry } from "../ui/DrugSearch";
import type { PairCell } from "../ui/InteractionMatrix";
import type { BannerPatient } from "../ui/PatientBanner";
import type { Derivation } from "../ui/EvidencePopover";

export const EXAMPLE_NOTE =
  "Made-up example data for the component library, not real results.";

export const DERIVATION: Derivation = {
  title: "Hepatic clearance (well-stirred liver)",
  formula: "CL_H = Q_H · fu_b · CL_int / (Q_H + fu_b · CL_int)",
  inputs: [
    { name: "Q_H (liver blood flow)", value: "90 L/h" },
    { name: "fu_b (unbound in blood)", value: "0.04" },
    { name: "CL_int", value: "800 L/h" },
  ],
  sources: [
    {
      citation: "Example source, 2005",
      doi: "10.0000/example",
      locator: "Table 2",
    },
  ],
  status: "draft",
  note: EXAMPLE_NOTE,
};

export const PATIENT: BannerPatient = {
  id: "VP-000142",
  name: "J. Doe",
  ageYears: 34,
  sex: "F",
  weightKg: 68,
  pregnancyWeeks: 22,
  egfr: {
    value: 95,
    unit: "mL/min/1.73m^2",
    method: "CKD-EPI 2021 (creatinine)",
  },
  hepatic: "Child-Pugh A",
  allergies: [
    { substance: "Penicillin", reaction: "anaphylaxis", severity: "severe" },
  ],
};

export const PATIENT_LONG: BannerPatient = {
  ...PATIENT,
  id: "VP-2026-000000000142-REVIEW",
  name: "Alexandra Konstantinopoulou-Featherstonehaugh",
  allergies: [
    { substance: "Penicillin", reaction: "anaphylaxis", severity: "severe" },
    {
      substance: "Sulfonamide antibiotics",
      reaction: "rash",
      severity: "moderate",
    },
    { substance: "Codeine", reaction: "nausea", severity: "mild" },
    { substance: "Latex", reaction: "unknown", severity: "unknown" },
  ],
};

export const DRUGS: DrugEntry[] = [
  {
    id: "mdz",
    generic: "midazolam",
    brands: ["Example brand M"],
    drugClass: "Benzodiazepine",
    codes: ["EX-0001"],
    forms: ["Solution for injection (example strength)"],
    modelled: true,
  },
  {
    id: "hdx",
    generic: "hydroxyzine",
    brands: [],
    drugClass: "Antihistamine",
    codes: ["EX-0002"],
    forms: ["Tablet (example strength)"],
    modelled: false,
  },
  {
    id: "hdl",
    generic: "hydralazine",
    brands: [],
    drugClass: "Vasodilator",
    codes: ["EX-0003"],
    forms: ["Tablet (example strength)"],
    modelled: false,
  },
  {
    id: "ktz",
    generic: "ketoconazole",
    brands: [],
    drugClass: "Azole antifungal",
    codes: ["EX-0004"],
    forms: ["Tablet (example strength)"],
    modelled: false,
  },
];

export const PAIRS: PairCell[] = [
  {
    a: "Midazolam",
    b: "Ketoconazole",
    severity: "critical",
    mechanism: "CYP3A4 inhibition (reversible)",
    magnitude: "AUC ratio 4.2 (3.4 to 4.4)",
    grade: "D",
  },
  {
    a: "Midazolam",
    b: "Rifampicin",
    severity: "warning",
    mechanism: "CYP3A4 induction",
    magnitude: "AUC ratio 0.4 (0.3 to 0.5)",
    grade: "D",
  },
  {
    a: "Ketoconazole",
    b: "Rifampicin",
    severity: "info",
    mechanism: "Example minor interaction",
    grade: "D",
  },
  { a: "Midazolam", b: "Paracetamol", severity: "none-found", grade: "D" },
];

/** A smooth made-up concentration curve with a widening band. */
export function curve(n = 97, tMax = 24) {
  const times = Array.from({ length: n }, (_, i) => (i * tMax) / (n - 1));
  const p50 = times.map(
    (t) =>
      120 * Math.exp(-0.25 * t) +
      (t > 12 ? 120 * Math.exp(-0.25 * (t - 12)) : 0),
  );
  const scale = (k: number) => p50.map((c, i) => c * k ** (1 + i / n));
  return {
    times,
    p50,
    p05: scale(0.6),
    p95: scale(1.6),
    p025: scale(0.5),
    p975: scale(1.9),
  };
}
