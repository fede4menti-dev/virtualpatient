/** Navigation from SPEC §11.2. `phase` says when the screen gets real content. */
export interface NavItem {
  path: string;
  label: string;
  phase: string;
  purpose: string;
}

export const NAV: readonly NavItem[] = [
  { path: "/patients", label: "Patients", phase: "Phase 1", purpose: "Build a virtual patient and see derived physiology." },
  { path: "/regimens", label: "Regimens", phase: "Phase 1", purpose: "Build a drug regimen: dose, route, schedule." },
  { path: "/simulate", label: "Simulate", phase: "Phase 1", purpose: "Run a simulation and view results with uncertainty." },
  { path: "/compare", label: "Compare", phase: "Phase 7", purpose: "What-if scenarios side by side." },
  { path: "/evidence", label: "Evidence", phase: "Phase 0", purpose: "Search parameter records, sources and verification status." },
  { path: "/validate", label: "Validate", phase: "Phase 1", purpose: "Predicted vs observed, GMFE, applicability domain." },
  { path: "/reports", label: "Reports", phase: "Phase 7", purpose: "Export a report with citations and the reproducibility snapshot." },
  { path: "/admin", label: "Admin", phase: "Phase 0", purpose: "Users, roles, audit log, knowledge base snapshots." },
];
