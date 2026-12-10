import { NavLink, Outlet } from "react-router";

import { AuthStatus } from "../auth/AuthStatus";
import { NAV } from "../routes";
import { PatientBanner } from "./PatientBanner";
import { SafetyFooter } from "./SafetyFooter";
import { ThemeToggle } from "./ThemeToggle";
import { Watermark } from "./Watermark";

/** Screen layout from SPEC §11.2: banner, nav, workspace, footer, on every route. */
export function Layout() {
  return (
    <div className="flex min-h-screen flex-col bg-white text-neutral-900 dark:bg-neutral-950 dark:text-neutral-100">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:p-2">
        Skip to main content
      </a>
      <Watermark />
      <PatientBanner />
      <div className="flex flex-1">
        <nav aria-label="Main" className="w-44 shrink-0 border-r border-neutral-300 p-3 dark:border-neutral-700">
          <ul className="space-y-1">
            <li>
              <NavLink to="/" end className={navClass}>
                Home
              </NavLink>
            </li>
            {NAV.map((item) => (
              <li key={item.path}>
                <NavLink to={item.path} className={navClass}>
                  {item.label}
                </NavLink>
              </li>
            ))}
          </ul>
          <div className="mt-6 space-y-4">
            <ThemeToggle />
            <AuthStatus />
          </div>
        </nav>
        <main id="main" className="flex-1 p-6">
          <Outlet />
        </main>
      </div>
      <SafetyFooter />
    </div>
  );
}

function navClass({ isActive }: { isActive: boolean }): string {
  const base = "block rounded px-2 py-1 hover:bg-neutral-200 dark:hover:bg-neutral-800";
  return isActive ? `${base} bg-neutral-200 font-semibold dark:bg-neutral-800` : base;
}
