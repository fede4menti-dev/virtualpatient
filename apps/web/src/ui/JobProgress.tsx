import { Check, Circle, LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";

import { formatCount } from "./format";

export interface Stage {
  name: string;
  state: "done" | "active" | "pending";
}

/**
 * A simulation run in progress (brief §4): stages, percent when known, time so far and an
 * estimate when there is one, a cancel button, and partial results when available. The API
 * reports no progress yet (UI_BACKEND_REQUESTS UB-1), so callers pass what they know; with no
 * percent the bar is indeterminate and says so.
 */
export function JobProgress({
  title,
  stages = [],
  percent = null,
  elapsedS,
  etaS = null,
  onCancel,
  partial,
}: {
  title: string;
  stages?: Stage[];
  percent?: number | null;
  elapsedS: number;
  etaS?: number | null;
  onCancel?: () => void;
  partial?: ReactNode;
}) {
  return (
    <div
      className="vp-panel space-y-3 p-4"
      role="status"
      aria-live="polite"
      data-testid="job-progress"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="font-semibold">{title}</p>
        {onCancel && (
          <button type="button" className="vp-btn vp-btn-sm" onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
      <div
        className="vp-progress"
        role="progressbar"
        aria-label={title}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent ?? undefined}
      >
        {percent === null ? (
          <span />
        ) : (
          <span style={{ width: `${percent}%` }} />
        )}
      </div>
      <p className="text-sm text-ink-2" data-testid="job-progress-time">
        {percent !== null && `${formatCount(percent)}% · `}
        {formatCount(elapsedS)} s so far
        {etaS !== null
          ? ` · about ${formatCount(etaS)} s left`
          : " · no estimate yet"}
      </p>
      {stages.length > 0 && (
        <ol className="space-y-1 text-sm">
          {stages.map((s) => {
            const Icon =
              s.state === "done"
                ? Check
                : s.state === "active"
                  ? LoaderCircle
                  : Circle;
            return (
              <li
                key={s.name}
                className={`flex items-center gap-2 ${s.state === "pending" ? "text-ink-2" : ""}`}
              >
                <Icon aria-hidden="true" size={14} strokeWidth={1.5} />
                {s.name}
                <span className="sr-only">
                  :{" "}
                  {s.state === "done"
                    ? "done"
                    : s.state === "active"
                      ? "running"
                      : "waiting"}
                </span>
              </li>
            );
          })}
        </ol>
      )}
      {partial && <div className="border-t border-line pt-3">{partial}</div>}
    </div>
  );
}
