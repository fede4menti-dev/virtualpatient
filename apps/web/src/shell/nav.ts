import {
  Activity,
  BookOpen,
  ChartScatter,
  Columns2,
  FileText,
  House,
  Pill,
  Settings,
  Users,
  type LucideIcon,
} from "lucide-react";

import { canonicalPath, NAV, type NavItem } from "../routes";

/** Icon and go-to key for each screen (brief §3.5, §5). Keys follow "g" (Linear style). */
export const ICONS: Record<string, LucideIcon> = {
  "/": House,
  "/patients": Users,
  "/regimens": Pill,
  "/simulate": Activity,
  "/compare": Columns2,
  "/evidence": BookOpen,
  "/validate": ChartScatter,
  "/reports": FileText,
  "/admin": Settings,
};

export const GO_KEYS: Record<string, string> = {
  h: "/",
  p: "/patients",
  r: "/regimens",
  s: "/simulate",
  c: "/compare",
  e: "/evidence",
  v: "/validate",
  o: "/reports",
  a: "/admin",
};

export const HOME: NavItem = {
  path: "/",
  label: "Home",
  phase: "",
  status: "ready",
  purpose: "Recent work and system status.",
};

export const GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: "Work",
    items: NAV.filter((n) =>
      ["/patients", "/regimens", "/simulate", "/compare"].includes(n.path),
    ),
  },
  {
    label: "Knowledge",
    items: NAV.filter((n) => ["/evidence", "/validate"].includes(n.path)),
  },
  {
    label: "Records",
    items: NAV.filter((n) => ["/reports", "/admin"].includes(n.path)),
  },
];

export function labelFor(path: string): string | null {
  const p = canonicalPath(path);
  if (p === "/") return HOME.label;
  return NAV.find((n) => n.path === p)?.label ?? null;
}

export function keyFor(path: string): string | undefined {
  return Object.entries(GO_KEYS).find(([, p]) => p === path)?.[0];
}
