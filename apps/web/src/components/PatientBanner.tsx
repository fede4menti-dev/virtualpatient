/**
 * Persistent patient safety banner (SPEC §11.1). Phase 0 has no patient model, so it states
 * that plainly instead of showing invented example values.
 */
export function PatientBanner() {
  return (
    <header
      aria-label="Patient safety banner"
      className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-neutral-300 bg-neutral-100 px-4 py-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
    >
      <span className="font-semibold">VirtualPatient</span>
      <span data-testid="patient-banner-status" className="text-neutral-700 dark:text-neutral-300">
        No patient loaded
      </span>
    </header>
  );
}
