import { NavLink, Outlet } from "react-router";

import { AuthStatus } from "../auth/AuthStatus";
import { NAV, type NavItem } from "../routes";
import { PatientBanner } from "./PatientBanner";
import { SafetyFooter } from "./SafetyFooter";
import { ThemeToggle } from "./ThemeToggle";
import { Watermark } from "./Watermark";

const GROUPS: { label: string; items: NavItem[] }[] = [
  { label: "Work", items: NAV.filter((n) => ["/patients", "/regimens", "/simulate", "/compare"].includes(n.path)) },
  { label: "Knowledge", items: NAV.filter((n) => ["/evidence", "/validate"].includes(n.path)) },
  { label: "Records", items: NAV.filter((n) => ["/reports", "/admin"].includes(n.path)) },
];

/**
 * Screen layout from SPEC §11.2: banner, nav, workspace, footer, on every route. On narrow
 * screens (phones) the nav sits above the workspace as a wrapping row instead of a side column.
 * P15: the shell fills the small viewport height (svh), so mobile browser bars never hide the footer.
 */
export function Layout() {
  return (
    <div className="flex min-h-svh flex-col bg-[var(--vp-canvas)] text-[var(--vp-ink)]">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:rounded focus:bg-[var(--vp-surface)] focus:p-2"
      >
        Skip to main content
      </a>
      <Watermark />
      <PatientBanner />
      <div className="flex flex-1 flex-col md:flex-row">
        <nav
          aria-label="Main"
          className="shrink-0 border-b border-[var(--vp-line)] px-3 py-2 md:w-52 md:border-r md:border-b-0 md:px-3 md:py-5"
        >
          <div className="flex flex-wrap gap-x-4 gap-y-1 md:block md:space-y-5">
            <ul className="flex flex-wrap gap-1 md:hidden">
              <li>
                <NavLink to="/" end className={navClass}>
                  Home
                </NavLink>
              </li>
              {NAV.filter((n) => n.status !== "later").map((item) => (
                <li key={item.path}>
                  <NavLink to={item.path} className={navClass}>
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
            <div className="hidden md:block">
              <NavLink to="/" end className={navClass}>
                Home
              </NavLink>
            </div>
            {GROUPS.map((g) => (
              <div key={g.label} className="hidden md:block">
                <p className="mb-1 px-3 text-sm text-[var(--vp-ink-2)]">{g.label}</p>
                <ul className="space-y-0.5">
                  {g.items.map((item) => (
                    <li key={item.path}>
                      <NavLink to={item.path} className={navClass}>
                        <span>{item.label}</span>
                        {item.status === "later" && <span className="text-sm text-[var(--vp-ink-2)]">later</span>}
                      </NavLink>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-3 md:mt-8 md:block md:space-y-3">
            <ThemeToggle />
            <AuthStatus />
          </div>
        </nav>
        <main id="main" className="min-w-0 flex-1 overflow-x-auto px-4 py-5 md:px-10 md:py-8">
          <div className="max-w-6xl">
            <Outlet />
          </div>
        </main>
      </div>
      <SafetyFooter />
    </div>
  );
}

/** P9 highlights stick out: the current page carries a solid signal bar and heavier type. */
function navClass({ isActive }: { isActive: boolean }): string {
  const base =
    "relative flex min-h-10 items-center justify-between gap-2 rounded-md px-3 hover:bg-[var(--vp-signal-soft)]";
  return isActive
    ? `${base} bg-[var(--vp-signal-soft)] font-bold before:absolute before:inset-y-2 before:left-0 before:w-1 before:rounded-full before:bg-[var(--vp-signal)]`
    : base;
}
