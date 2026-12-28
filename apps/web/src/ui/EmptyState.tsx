import type { ReactNode } from "react";

/** What is missing and the one action that fixes it (brief §4). No illustration. */
export function EmptyState({
  title,
  body,
  action,
  className = "",
}: {
  title: string;
  body?: ReactNode;
  action?: ReactNode;
  /** Extra classes, e.g. print:hidden where the empty state must not reach paper. */
  className?: string;
}) {
  return (
    <div
      className={`rounded-md border border-dashed border-line-strong bg-surface-2 p-6 ${className}`}
      data-testid="empty-state"
    >
      <p className="font-semibold">{title}</p>
      {body && <p className="mt-1 max-w-prose text-ink-2">{body}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
