/**
 * Placeholder blocks that take the exact size of what will load, so nothing shifts (brief §4,
 * §9 CLS < 0.05). Static: no shimmer, the run progress shows the movement.
 */
export function Skeleton({ className = "" }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={`block rounded-sm bg-sunken ${className}`}
    />
  );
}

/** A labelled loading region: screen readers hear the label, sighted users see the shapes. */
export function Loading({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label={label}
      data-testid="skeleton"
    >
      {children}
    </div>
  );
}
