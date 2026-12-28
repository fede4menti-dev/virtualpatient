import { useEffect } from "react";
import { useLocation } from "react-router";

import { labelFor } from "./nav";

export const SUFFIX = "VirtualPatient (research use only)";

/**
 * The tab's title for the screen and, where a screen sets one, its third breadcrumb level.
 *
 * Every route carried the same title, the not-found page included, so several tabs of the
 * same tool, which is exactly how this gets used, were indistinguishable in the tab strip,
 * in history and in a bookmark (docs/FAULT_LIST.md F-128). The research-use wording stays in
 * every title: it is a safety notice, not decoration.
 */
export function titleFor(pathname: string, crumb: string | null): string {
  if (pathname === "/") return SUFFIX;
  const page = labelFor(pathname);
  if (page === null) return `Page not found — ${SUFFIX}`;
  return `${crumb ? `${page}: ${crumb}` : page} — ${SUFFIX}`;
}

/** Keeps document.title in step with the route and the current screen's own crumb. */
export function useRouteTitle(crumb: string | null): void {
  const { pathname } = useLocation();
  useEffect(() => {
    document.title = titleFor(pathname, crumb);
  }, [pathname, crumb]);
}
