/** Plain names for route ids from the server (one list, so every screen says the same). */
const ROUTE_NAME: Record<string, string> = {
  iv_bolus: "Intravenous bolus",
  iv_infusion: "Intravenous infusion",
  oral: "By mouth",
};

export function routeName(id: string): string {
  return ROUTE_NAME[id] ?? id.replaceAll("_", " ");
}
