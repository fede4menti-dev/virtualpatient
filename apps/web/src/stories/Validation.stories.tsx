import type { Meta, StoryObj } from "@storybook/react-vite";

import { PredObsChart } from "../ui/PredObsChart";

const meta: Meta = { title: "Data/Predicted against observed" };
export default meta;

// Made-up points to show the chart's layout; they are not results of any model or study.
export const ExampleData: StoryObj = {
  render: () => (
    <div className="max-w-xl">
      <PredObsChart
        title="Exposure, predicted against observed (made-up example, not results)"
        unit="ug*h/L"
        fold={2}
        innerFold={1.25}
        points={[
          { label: "Example A", predicted: 30, observed: 32 },
          { label: "Example B", predicted: 85, observed: 60 },
          { label: "Example C", predicted: 12, observed: 26 },
          { label: "Example D", predicted: 210, observed: 190 },
        ]}
      />
    </div>
  ),
};
