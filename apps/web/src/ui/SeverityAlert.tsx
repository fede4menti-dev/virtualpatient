import { Info, OctagonAlert, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

import { Reason } from "./Reason";
import { ConfidenceBadge, type Grade } from "./ConfidenceBadge";

export type Severity = "critical" | "warning" | "info";

const META: Record<
  Severity,
  { icon: typeof Info; word: string; tone: string }
> = {
  critical: { icon: OctagonAlert, word: "Critical", tone: "vp-tone-critical" },
  warning: { icon: TriangleAlert, word: "Warning", tone: "vp-tone-warning" },
  info: { icon: Info, word: "Info", tone: "vp-tone-info" },
};

export interface SeverityAlertProps {
  severity: Severity;
  /** What happened, in a few words. */
  title: string;
  /** Why, in one line. */
  reason: ReactNode;
  /** How sure the model is. */
  grade?: Grade;
  /** Opens the evidence (the "Why?" trace or a source). */
  evidence?:
    | { label: string; onOpen: () => void }
    | { label: string; href: string };
  /** Critical alerts must be acknowledged (brief §6.1); the time is shown once done. */
  onAcknowledge?: () => void;
  acknowledgedAt?: string | null;
  /** How many identical alerts were grouped into this one. */
  count?: number;
}

/**
 * One alert (brief §4, §6.1): icon, severity word, title, one-line reason, confidence and the
 * evidence link. Severity is never colour alone.
 */
export function SeverityAlert(p: SeverityAlertProps) {
  const { icon: Icon, word, tone } = META[p.severity];
  const needsAck =
    p.severity === "critical" && p.onAcknowledge && !p.acknowledgedAt;
  return (
    <div
      role={needsAck ? "alert" : "note"}
      className={`vp-notice ${tone} flex gap-3`}
      data-severity={p.severity}
      data-testid="severity-alert"
    >
      <Icon
        aria-hidden="true"
        size={20}
        strokeWidth={1.5}
        className="mt-px shrink-0"
      />
      <div className="min-w-0 flex-1 space-y-1">
        <p>
          <span className="font-semibold">{word}: </span>
          <span className="font-semibold text-ink">{p.title}</span>
          {p.count && p.count > 1 ? (
            <span className="text-ink-2"> ({p.count} times)</span>
          ) : null}
        </p>
        <p className="text-ink">
          {typeof p.reason === "string" ? <Reason text={p.reason} /> : p.reason}
        </p>
        <div className="flex flex-wrap items-center gap-3 pt-1">
          {p.grade && <ConfidenceBadge grade={p.grade} size="sm" />}
          {p.evidence &&
            ("href" in p.evidence ? (
              <a
                className="text-accent underline underline-offset-2"
                href={p.evidence.href}
                target="_blank"
                rel="noreferrer"
              >
                {p.evidence.label}
              </a>
            ) : (
              <button
                type="button"
                className="text-accent underline underline-offset-2"
                onClick={p.evidence.onOpen}
              >
                {p.evidence.label}
              </button>
            ))}
          {needsAck && (
            <button
              type="button"
              className="vp-btn vp-btn-sm"
              onClick={p.onAcknowledge}
            >
              Acknowledge
            </button>
          )}
          {p.acknowledgedAt && (
            <span className="text-xs text-ink-2">
              Acknowledged {p.acknowledgedAt}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
