/** Navigation from SPEC §11.2. `phase` says when the screen gets real content. */
export interface NavItem {
  path: string;
  label: string;
  phase: string;
  purpose: string;
  /** "ready": the page does something today; "elsewhere": works inside another page; "later": placeholder. */
  status: "ready" | "elsewhere" | "later";
  note?: string;
}

export const NAV: readonly NavItem[] = [
  { path: "/patients", label: "Patients", phase: "Phase 1", status: "ready", purpose: "Build a virtual patient and see derived physiology." },
  { path: "/regimens", label: "Regimens", phase: "Phase 1", status: "ready", purpose: "Build a drug regimen: dose, route, schedule." },
  { path: "/simulate", label: "Simulate", phase: "Phase 1", status: "ready", purpose: "Run a simulation and view results with uncertainty." },
  {
    path: "/compare",
    label: "Compare",
    phase: "Phase 7",
    status: "elsewhere",
    purpose: "What-if scenarios side by side.",
    note: "Works inside Simulate for now: run a simulation, keep it as scenario A, change one thing and run again.",
  },
  { path: "/evidence", label: "Evidence", phase: "Phase 0", status: "ready", purpose: "Search parameter records, sources and verification status." },
  { path: "/validate", label: "Validate", phase: "Phase 1", status: "later", purpose: "Predicted vs observed, GMFE, applicability domain." },
  { path: "/reports", label: "Reports", phase: "Phase 7", status: "elsewhere", purpose: "Export a report with citations and the reproducibility snapshot.", note: "Download a report from a result on the Simulate page." },
  { path: "/admin", label: "Admin", phase: "Phase 0", status: "later", purpose: "Users, roles, audit log, knowledge base snapshots." },
];
