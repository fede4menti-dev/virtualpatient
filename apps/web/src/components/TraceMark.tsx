/** The product mark: one beat of a monitor trace. Decorative; the name beside it is the label. */
export function TraceMark() {
  return (
    <svg
      aria-hidden="true"
      width="26"
      height="26"
      viewBox="0 0 26 26"
      className="shrink-0"
    >
      <rect
        x="0.5"
        y="0.5"
        width="25"
        height="25"
        rx="7"
        fill="var(--vp-accent)"
      />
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
