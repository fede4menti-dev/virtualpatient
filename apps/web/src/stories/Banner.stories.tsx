import type { Meta, StoryObj } from "@storybook/react-vite";

import { PatientBanner } from "../ui/PatientBanner";
import { PATIENT, PATIENT_LONG } from "./data";

const meta: Meta<typeof PatientBanner> = {
  title: "Shell/Patient banner",
  component: PatientBanner,
};
export default meta;
type S = StoryObj<typeof PatientBanner>;

export const Pregnant: S = {
  args: { patient: PATIENT, alerts: { critical: 2, warning: 3, info: 5 } },
};
export const NoAlerts: S = {
  args: { patient: PATIENT, alerts: { critical: 0, warning: 0, info: 0 } },
};
export const MissingValues: S = {
  args: {
    patient: {
      id: "VP-000099",
      ageYears: 71,
      sex: "M",
      allergies: [],
      weightKg: null,
      egfr: null,
      hepatic: null,
    },
  },
};
export const NoKnownAllergies: S = {
  args: {
    patient: {
      id: "VP-000100",
      ageYears: 45,
      sex: "M",
      allergies: [],
      nkda: true,
      weightKg: 80,
    },
  },
};
export const LongValues: S = {
  args: {
    patient: PATIENT_LONG,
    alerts: { critical: 12, warning: 40, info: 9 },
  },
};
export const NoPatient: S = { args: { patient: null } };
