import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";

import { EmptyState } from "../ui/EmptyState";
import { JobProgress } from "../ui/JobProgress";
import { SeverityAlert } from "../ui/SeverityAlert";
import { Loading, Skeleton } from "../ui/Skeleton";

const meta: Meta = { title: "Feedback/Alerts, progress and states" };
export default meta;

function AckDemo() {
  const [at, setAt] = useState<string | null>(null);
  return (
    <SeverityAlert
      severity="critical"
      title="Predicted peak above the toxic level"
      reason="The 95th percentile peak is twice the example toxic threshold."
      grade="D"
      evidence={{ label: "Show evidence", onOpen: () => undefined }}
      onAcknowledge={() => setAt("14:02")}
      acknowledgedAt={at}
    />
  );
}

export const Alerts: StoryObj = {
  render: () => (
    <div className="max-w-3xl space-y-3">
      <AckDemo />
      <SeverityAlert
        severity="critical"
        title="Acknowledged alert"
        reason="Shown with the time it was acknowledged."
        onAcknowledge={() => undefined}
        acknowledgedAt="13:58"
      />
      <SeverityAlert
        severity="warning"
        title="Kidney function not recorded"
        reason="Renal clearance uses a population value, so the band is wider."
        grade="C"
        count={3}
      />
      <SeverityAlert
        severity="info"
        title="Infusion rate shown to 3 significant figures"
        reason="The pump setting is not changed; only the display."
      />
      <SeverityAlert
        severity="warning"
        title="A very long alert title that keeps going to show how the component wraps when the text is much longer than usual"
        reason="An equally long reason, which should wrap onto several lines without overflowing the panel or hiding the evidence link that sits beside it."
        evidence={{ label: "Show evidence", href: "#" }}
      />
    </div>
  ),
};

export const Progress: StoryObj = {
  render: () => (
    <div className="max-w-xl space-y-6">
      <JobProgress
        title="Simulating 300 virtual patients"
        stages={[
          { name: "Build patient", state: "done" },
          { name: "Sample population", state: "done" },
          { name: "Solve PBPK", state: "active" },
          { name: "Summarise", state: "pending" },
        ]}
        percent={62}
        elapsedS={8}
        etaS={5}
        onCancel={() => undefined}
      />
      <JobProgress
        title="Starting"
        percent={null}
        elapsedS={1}
        etaS={null}
        onCancel={() => undefined}
      />
    </div>
  ),
};

export const LoadingAndEmpty: StoryObj = {
  render: () => (
    <div className="max-w-xl space-y-6">
      <Loading label="Loading results">
        <div className="space-y-2">
          <Skeleton className="h-6 w-1/3" />
          <Skeleton className="h-48 w-full" />
        </div>
      </Loading>
      <EmptyState
        title="No simulation yet"
        body="Enter the patient and the dose, then run the simulation."
        action={
          <button type="button" className="vp-btn vp-btn-primary">
            Run simulation
          </button>
        }
      />
    </div>
  ),
};

export const Buttons: StoryObj = {
  render: () => (
    <div className="flex flex-wrap gap-3">
      <button type="button" className="vp-btn vp-btn-primary">
        Primary
      </button>
      <button type="button" className="vp-btn">
        Secondary
      </button>
      <button type="button" className="vp-btn vp-btn-ghost">
        Ghost
      </button>
      <button type="button" className="vp-btn vp-btn-primary" disabled>
        Disabled
      </button>
      <button type="button" className="vp-btn vp-btn-sm">
        Small
      </button>
    </div>
  ),
};
