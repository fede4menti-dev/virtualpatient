/**
 * Plain names for route ids from the server: one list, so every screen says the same.
 *
 * These are the reader's words, not the engine's. The route registry in
 * packages/routes names a route for a pharmacologist ("Intravenous infusion (constant
 * rate)"); here it is named for someone reading a table quickly ("Intravenous infusion").
 * What must not happen is a route reaching a screen as a bare id, which is what
 * "intraventricular" did beside "Intravenous bolus" and "By mouth"
 * (docs/FAULT_LIST.md F-195). tools/tests/test_web_route_names_sync.py fails if the
 * registry knows a route this map does not.
 *
 * Which list a screen uses follows who is reading it. Here: tables and reports that are
 * skimmed (Reports, Validation, Home, Saved patients, Published effect). The registry's own
 * names, through `registryRouteName` in src/sim/clinicianApi.ts: anywhere the reader is
 * choosing a route or reading back what the engine was asked to do, so the name beside a
 * result matches the control that produced it (the doctor screen, the interactions screen,
 * the regimen builder). Within one screen it is always one of the two, never both.
 */
const ROUTE_NAME: Record<string, string> = {
  iv_bolus: "Intravenous bolus",
  iv_infusion: "Intravenous infusion",
  oral: "By mouth",
  sublingual: "Under the tongue",
  buccal: "Inside the cheek",
  rectal: "Rectal",
  intramuscular: "Into a muscle",
  subcutaneous: "Under the skin",
  intradermal: "Into the skin",
  transdermal: "Patch through the skin",
  topical: "On the skin",
  inhaled: "Inhaled",
  intranasal: "Into the nose",
  ophthalmic: "Into the eye",
  otic: "Into the ear",
  vaginal: "Vaginal",
  intrathecal: "Into the spinal fluid",
  epidural: "Epidural",
  intra_articular: "Into a joint",
  intravitreal: "Into the eyeball",
  intraosseous: "Into bone marrow",
  intraperitoneal: "Into the abdominal cavity",
  intratumoral: "Into a tumour",
  intraventricular: "Into the brain ventricles",
  local_injection: "Local injection",
};

export function routeName(id: string): string {
  return ROUTE_NAME[id] ?? id.replaceAll("_", " ");
}
