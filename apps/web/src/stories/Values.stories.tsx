import type { Meta, StoryObj } from "@storybook/react-vite";

import { ConfidenceBadge } from "../ui/ConfidenceBadge";
import { Quantity, QuantityRange } from "../ui/Quantity";
import { DERIVATION } from "./data";

const meta: Meta = { title: "Values/Quantity and confidence" };
export default meta;

export const Quantities: StoryObj = {
  render: () => (
    <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2">
      <dt>Small value (leading zero)</dt>
      <dd>
        <Quantity value={0.5} unit="mg" />
      </dd>
      <dt>No trailing zero</dt>
      <dd>
        <Quantity value={5} unit="mg" />
      </dd>
      <dt>Micrograms as mcg</dt>
      <dd>
        <Quantity value={250} unit="ug" />
      </dd>
      <dt>Thousands separator, units</dt>
      <dd>
        <Quantity value={10000} unit="IU" />
      </dd>
      <dt>Very small</dt>
      <dd>
        <Quantity value={0.0000123} unit="mg/L" />
      </dd>
      <dt>Not available</dt>
      <dd>
        <Quantity value={Number.NaN} unit="mg/L" />
      </dd>
      <dt>With derivation (hover or click)</dt>
      <dd>
        <Quantity value={3.42} unit="L/h" derivation={DERIVATION} />
      </dd>
    </dl>
  ),
};

export const Ranges: StoryObj = {
  render: () => (
    <div className="space-y-3">
      <QuantityRange median={4.2} low={3.1} high={5.8} unit="mg/L" />
      <QuantityRange median={4.2} low={3.1} high={5.8} unit="mg/L" emphasis />
      <QuantityRange
        median={31.5}
        low={21}
        high={47}
        unit="mg*h/L"
        derivation={DERIVATION}
      />
    </div>
  ),
};

export const Grades: StoryObj = {
  render: () => (
    <div className="flex flex-wrap items-center gap-3">
      <ConfidenceBadge grade="A" />
      <ConfidenceBadge grade="B" />
      <ConfidenceBadge grade="C" />
      <ConfidenceBadge
        grade="D"
        reasons={[
          "No validated drug model",
          "Values not verified by two people",
        ]}
      />
      <ConfidenceBadge grade="D" size="sm" />
    </div>
  ),
};
