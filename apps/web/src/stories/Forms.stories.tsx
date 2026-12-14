import type { Meta, StoryObj } from "@storybook/react-vite";

import { DrugSearch } from "../ui/DrugSearch";
import { EvidencePopover } from "../ui/EvidencePopover";
import { ProvenanceField } from "../ui/ProvenanceField";
import { DERIVATION, DRUGS } from "./data";

const meta: Meta = { title: "Forms/Fields and search" };
export default meta;

export const Provenance: StoryObj = {
  render: () => (
    <div className="grid max-w-xl gap-4">
      <ProvenanceField label="Weight (kg)" htmlFor="w1" provenance={{ kind: "typed" }}>
        <input id="w1" className="vp-input" defaultValue="68" />
      </ProvenanceField>
      <ProvenanceField label="Serum creatinine (umol/L)" htmlFor="w2" provenance={{ kind: "imported", from: "page 3 of the referral letter" }}>
        <input id="w2" className="vp-input" defaultValue="72" />
      </ProvenanceField>
      <ProvenanceField label="BSA (m^2)" htmlFor="w3" provenance={{ kind: "derived", how: "Mosteller, from height and weight" }}>
        <input id="w3" className="vp-input" defaultValue="1.78" readOnly />
      </ProvenanceField>
      <ProvenanceField label="Albumin (g/L)" htmlFor="w4" provenance={{ kind: "imputed", note: "population value for her age and sex" }}>
        <input id="w4" className="vp-input" defaultValue="40" />
      </ProvenanceField>
      <ProvenanceField label="Weight (kg)" htmlFor="w5" provenance={{ kind: "typed" }} error="680 kg is outside the plausible range. Did you mean 68 kg?">
        <input id="w5" className="vp-input" defaultValue="680" aria-invalid="true" />
      </ProvenanceField>
      <ProvenanceField label="Disabled field" htmlFor="w6" provenance={{ kind: "typed" }}>
        <input id="w6" className="vp-input" defaultValue="Locked" disabled />
      </ProvenanceField>
    </div>
  ),
};

export const Search: StoryObj = {
  render: () => (
    <div className="max-w-xl pb-12">
      <DrugSearch drugs={DRUGS} onPick={() => undefined} />
    </div>
  ),
};

export const Evidence: StoryObj = {
  render: () => (
    <p className="pt-2">
      Liver clearance{" "}
      <EvidencePopover derivation={DERIVATION}>
        <span className="tabular-nums">3.42 L/h</span>
      </EvidencePopover>{" "}
      (hover or click the value).
    </p>
  ),
};
