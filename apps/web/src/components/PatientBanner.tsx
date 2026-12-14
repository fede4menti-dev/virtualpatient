/**
 * Persistent patient safety banner (SPEC §11.1). There is no stored patient yet, so it states
 * that plainly instead of showing invented example values.
 */
export function PatientBanner() {
  return (
    <header
      aria-label="Patient safety banner"
      className="flex flex-wrap items-center gap-x-6 gap-y-1 border-b border-line bg-surface px-4 py-3 md:px-6"
    >
      <span className="flex items-center gap-2 text-lg font-semibold tracking-tight">
        <TraceMark />
        VirtualPatient
      </span>
      <span data-testid="patient-banner-status" className="text-ink-2">
        No patient loaded
      </span>
    </header>
  );
}

/** The product mark: one beat of a monitor trace. Decorative; the name beside it is the label. */
export function TraceMark() {
  return (
    <svg aria-hidden="true" width="26" height="26" viewBox="0 0 26 26" className="shrink-0">
      <rect x="0.5" y="0.5" width="25" height="25" rx="7" fill="var(--vp-accent)" />
      <path
        d="M4 14h4.5l2-5 3.5 10 2.5-7 1.5 2H22"
        fill="none"
        stroke="var(--vp-on-accent)"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
