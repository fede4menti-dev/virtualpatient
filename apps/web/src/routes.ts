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
  {
    path: "/patients",
    label: "Patients",
    phase: "Phase 1",
    status: "ready",
    purpose: "Build a virtual patient and see derived physiology.",
  },
  {
    path: "/regimens",
    label: "Regimens",
    phase: "Phase 1",
    status: "ready",
    purpose: "Build a drug regimen: dose, route, schedule.",
  },
  {
    path: "/simulate",
    label: "Simulate",
    phase: "Phase 1",
    status: "ready",
    purpose: "Run a simulation and view results with uncertainty.",
  },
  {
    path: "/compare",
    label: "Compare",
    phase: "Phase 7",
    status: "ready",
    purpose: "What-if scenarios side by side.",
  },
  {
    path: "/evidence",
    label: "Evidence",
    phase: "Phase 0",
    status: "ready",
    purpose: "Search parameter records, sources and verification status.",
  },
  {
    path: "/validate",
    label: "Validate",
    phase: "Phase 1",
    status: "ready",
    purpose: "Predicted vs observed, GMFE, applicability domain.",
  },
  {
    path: "/reports",
    label: "Reports",
    phase: "Phase 7",
    status: "ready",
    purpose: "Print a report with citations and the reproducibility snapshot.",
  },
  {
    path: "/admin",
    label: "Admin",
    phase: "no phase yet",
    status: "later",
    purpose: "Users, roles, audit log, knowledge base snapshots.",
  },
];

/** The screen's name for a URL, for breadcrumbs, the tab title and error messages. */
/**
 * A route's own spelling, for a path the router may have matched loosely.
 *
 * React Router matches case-insensitively and ignores a trailing slash, so "/Simulate" and
 * "/simulate/" both render the Simulate screen. An exact lookup returned null for them, and
 * the tab title then read "Page not found" over the real screen (docs/FAULT_LIST.md F-238).
 */
export function canonicalPath(path: string): string {
  const lower = path.toLowerCase();
  return lower.length > 1 && lower.endsWith("/") ? lower.slice(0, -1) : lower;
}

export function pageName(pathname: string): string {
  const p = canonicalPath(pathname);
  if (p === "/" || p === "") return "Home";
  const item = NAV.find((n) => n.path === p);
  return item ? item.label : "Page not found";
}
