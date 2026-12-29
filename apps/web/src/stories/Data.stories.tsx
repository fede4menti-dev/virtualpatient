import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";

import { fakeResult } from "../../e2e/fixtures/doctor";
import { BodyMap } from "../components/BodyMap";
import type { ClinicianResponse } from "../sim/clinicianApi";
import { DataTable, type Column } from "../ui/DataTable";
import { InteractionMatrix } from "../ui/InteractionMatrix";
import { RegimenTimeline, type TimelineLine } from "../ui/RegimenTimeline";
import { SmallMultiples, UncertaintyChart } from "../ui/UncertaintyChart";
import { ConfidenceBadge } from "../ui/ConfidenceBadge";
import { formatQuantity } from "../ui/format";
import { PAIRS, curve } from "./data";

const meta: Meta = { title: "Data/Charts, tables and maps" };
export default meta;

const c = curve();

export const Chart: StoryObj = {
  render: () => (
    <div className="max-w-4xl">
      <UncertaintyChart
        title="Plasma concentration (made-up example)"
        times={c.times}
        timeUnit="h"
        unit="ng/mL"
        p05={c.p05}
        p50={c.p50}
        p95={c.p95}
        p025={c.p025}
        p975={c.p975}
        targetLower={40}
        targetUpper={100}
        thresholds={[
          { label: "Toxic", value: 180, kind: "toxic" },
          { label: "Minimum effective", value: 20, kind: "minimum" },
        ]}
        doses={[
          { t: 0, label: "Dose 1" },
          { t: 12, label: "Dose 2" },
        ]}
        points={[{ t: 6, c: 35 }]}
      />
    </div>
  ),
};

export const SmallMultiplesSynced: StoryObj = {
  render: () => (
    <SmallMultiples
      charts={["Plasma", "Unbound", "Liver", "Brain"].map((name, k) => ({
        title: `${name} (made-up example)`,
        times: c.times,
        timeUnit: "h",
        unit: "ng/mL",
        p05: c.p05.map((v) => v / (k + 1)),
        p50: c.p50.map((v) => v / (k + 1)),
        p95: c.p95.map((v) => v / (k + 1)),
      }))}
    />
  ),
};

export const ChartWithNoSpread: StoryObj = {
  render: () => (
    <div className="max-w-3xl">
      <UncertaintyChart
        title="Typical patient only"
        times={c.times}
        timeUnit="h"
        unit="ng/mL"
        p05={c.p50}
        p50={c.p50}
        p95={c.p50}
        single={{
          name: "Typical patient",
          note: "One curve: the spread was not simulated for this run.",
        }}
      />
    </div>
  ),
};

const LINES: TimelineLine[] = [
  {
    key: "midazolam",
    name: "Midazolam",
    role: "victim",
    dose: "2 mg",
    route: "IV bolus",
    times: [0, 8, 16],
    infusion_hours: null,
  },
  {
    key: "ketoconazole",
    name: "Ketoconazole",
    role: "other",
    dose: "200 mg",
    route: "oral",
    times: [0, 24],
    infusion_hours: null,
  },
  {
    key: "infusion",
    name: "Example infusion",
    role: "other",
    dose: "1 g",
    route: "IV infusion",
    times: [2, 14],
    infusion_hours: 1,
  },
];

function EditableTimeline() {
  const [lines, setLines] = useState(LINES);
  const [edit, setEdit] = useState<string | null>(null);
  return (
    <div className="max-w-4xl space-y-2">
      <RegimenTimeline
        title="Regimen (drag a dose, or Enter to edit)"
        lines={lines}
        end={48}
        onEditDose={(l, d) => setEdit(`${lines[l]!.name} dose ${d + 1}`)}
        onMoveDose={(l, d, t) =>
          setLines((ls) =>
            ls.map((x, i) =>
              i === l
                ? { ...x, times: x.times.map((y, j) => (j === d ? t : y)) }
                : x,
            ),
          )
        }
      />
      <p aria-live="polite">{edit ? `Editing ${edit}` : "No dose selected"}</p>
    </div>
  );
}

export const Timeline: StoryObj = { render: () => <EditableTimeline /> };

const MANY: TimelineLine[] = Array.from({ length: 15 }, (_, i) => ({
  key: `many-${i}`,
  name: `Medicine ${i + 1} with a name long enough to wrap`,
  role: i === 0 ? "victim" : "other",
  dose: `${(i + 1) * 5} mg`,
  route: i % 3 === 0 ? "IV bolus" : "oral",
  times: Array.from({ length: 6 }, (_, k) => k * (4 + i)),
  infusion_hours: null,
}));

export const TimelineFifteenDrugs: StoryObj = {
  render: () => (
    <RegimenTimeline title="Regimen with 15 medicines" lines={MANY} />
  ),
};

export const Matrix: StoryObj = {
  render: () => (
    <div className="max-w-4xl">
      <InteractionMatrix
        title="Interactions (made-up example)"
        drugs={["Midazolam", "Ketoconazole", "Rifampicin", "Paracetamol"]}
        cells={PAIRS}
      />
    </div>
  ),
};

interface Row {
  id: string;
  name: string;
  age: number;
  egfr: number | null;
  flags: number;
  grade: "A" | "B" | "C" | "D";
}
const ROWS: Row[] = Array.from({ length: 400 }, (_, i) => ({
  id: `VP-${String(i + 1).padStart(6, "0")}`,
  name:
    i === 3
      ? "A patient with an extremely long name that will not fit in its column"
      : `Patient ${i + 1}`,
  age: 18 + ((i * 37) % 80),
  egfr: i % 7 === 0 ? null : 30 + ((i * 13) % 90),
  flags: i % 5,
  grade: "D",
}));
const COLS: Column<Row>[] = [
  {
    id: "id",
    header: "ID",
    cell: (r) => <span className="font-mono">{r.id}</span>,
    sortValue: (r) => r.id,
    width: 140,
  },
  {
    id: "name",
    header: "Name",
    cell: (r) => r.name,
    sortValue: (r) => r.name,
    width: 220,
  },
  {
    id: "age",
    header: "Age (years)",
    cell: (r) => r.age,
    sortValue: (r) => r.age,
    align: "right",
    width: 120,
  },
  {
    id: "egfr",
    header: "eGFR",
    cell: (r) =>
      r.egfr === null ? (
        <span className="text-ink-2">not recorded</span>
      ) : (
        formatQuantity(r.egfr, "mL/min/1.73m^2")
      ),
    sortValue: (r) => r.egfr ?? -1,
    csv: (r) => (r.egfr === null ? "" : String(r.egfr)),
    align: "right",
    width: 200,
  },
  {
    id: "flags",
    header: "Risk flags",
    cell: (r) => r.flags,
    sortValue: (r) => r.flags,
    align: "right",
    width: 120,
  },
  {
    id: "grade",
    header: "Grade",
    cell: (r) => <ConfidenceBadge grade={r.grade} size="sm" />,
    width: 140,
  },
];

function TableDemo({ rows }: { rows: Row[] }) {
  const [sel, setSel] = useState<string | null>(null);
  return (
    <div className="max-w-5xl">
      <DataTable
        caption="Patients (made-up example)"
        columns={COLS}
        rows={rows}
        rowKey={(r) => r.id}
        onOpen={(r) => setSel(r.id)}
        selectedKey={sel}
        height={360}
      />
    </div>
  );
}

export const Table: StoryObj = { render: () => <TableDemo rows={ROWS} /> };
export const TableEmpty: StoryObj = { render: () => <TableDemo rows={[]} /> };

/**
 * The flat diagram, not the reconstructed scan.
 *
 * A reviewed screenshot has to mean the same thing on every machine, and a WebGL canvas does
 * not: the same scene comes out differently from a graphics card and from a software
 * rasteriser, which is what CI has. The 3D view has its own story below and its own tests in
 * e2e/body-3d.spec.ts, which assert what was drawn rather than compare pictures.
 */
export const Body: StoryObj = {
  render: () => (
    <div className="max-w-5xl">
      <BodyMap
        data={fakeResult() as unknown as ClinicianResponse}
        initialView="diagram"
      />
    </div>
  ),
};

/** The reconstructed scan, excluded from the screenshot run for the reason above. */
export const BodyScan: StoryObj = {
  render: () => (
    <div className="max-w-5xl">
      <BodyMap data={fakeResult() as unknown as ClinicianResponse} />
    </div>
  ),
};
