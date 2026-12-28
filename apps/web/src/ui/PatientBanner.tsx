import {
  ChevronDown,
  ChevronUp,
  OctagonAlert,
  TriangleAlert,
  Info,
  Baby,
} from "lucide-react";
import { useId, useState } from "react";

import { formatExact, formatQuantity } from "./format";

export interface BannerAllergy {
  substance: string;
  reaction: string;
  /** "severe" for anaphylaxis-type reactions; shown in words as well as colour. */
  severity: "severe" | "moderate" | "mild" | "unknown";
}

export interface BannerPatient {
  id: string;
  /** Display name or initials; may be withheld in a de-identified view. */
  name?: string;
  ageYears: number;
  sex: "F" | "M";
  weightKg?: number | null;
  pregnancyWeeks?: number | null;
  lactating?: boolean;
  egfr?: { value: number; unit: string; method: string } | null;
  hepatic?: string | null;
  allergies: BannerAllergy[];
  /** "No known allergies" was recorded (not the same as no allergies listed). */
  nkda?: boolean;
}

export interface AlertCounts {
  critical: number;
  warning: number;
  info: number;
}

/**
 * The persistent patient banner (brief §4, §5): one 36 px line that stays at the top while the
 * page scrolls, with allergies as chips and the alert counts per tier. Missing values say
 * "not recorded" rather than disappearing. The toggle opens the details (reactions, the eGFR
 * method) below the line.
 */
/**
 * The widest age this app accepts anywhere, matching the served "age" range.
 *
 * Nobody has lived past 122 years, and an age at or below zero is a typing mistake. The
 * banner printed both without comment (F-125).
 */
const MAX_AGE_YEARS = 130;

/** Whether an age can belong to a person at all. */
export function usableAge(years: number): boolean {
  return Number.isFinite(years) && years > 0 && years <= MAX_AGE_YEARS;
}

export function PatientBanner({
  patient,
  alerts,
}: {
  patient: BannerPatient | null;
  alerts?: AlertCounts;
}) {
  const [open, setOpen] = useState(false);
  const detailId = useId();
  if (!patient) {
    return (
      <div
        role="region"
        aria-label="Patient"
        data-testid="patient-banner"
        className="vp-banner-wrap"
      >
        <div className="vp-banner">
          <span className="text-ink-2" data-testid="patient-banner-status">
            No patient loaded
          </span>
        </div>
      </div>
    );
  }
  const p = patient;
  const missing = <span className="text-ink-2">not recorded</span>;
  return (
    <div
      role="region"
      aria-label="Patient"
      data-testid="patient-banner"
      className="vp-banner-wrap"
    >
      <div className="vp-banner">
        <span className="font-semibold" data-testid="banner-who">
          {p.name ? `${p.name} ` : ""}
          <span className="font-mono text-sm font-normal text-ink-2">
            {p.id}
          </span>
        </span>
        {/* The age carries its unit and a thousands separator, and an age that cannot be a
            person's is said to be unusable rather than printed as fact: the banner showed
            "-7 F" and "1000000000 F" (docs/FAULT_LIST.md F-125). The bound is the widest
            this app accepts anywhere, not a clinical claim. */}
        <Item label="Age and sex">
          {usableAge(p.ageYears) ? (
            <>
              {formatQuantity(p.ageYears, "years")} {p.sex}
            </>
          ) : (
            <span className="text-critical">
              {formatExact(p.ageYears)} years cannot be an age, {p.sex}
            </span>
          )}
        </Item>
        <Item label="Weight">
          {p.weightKg != null ? (
            formatQuantity(p.weightKg, "kg")
          ) : (
            <>Weight {missing}</>
          )}
        </Item>
        {p.pregnancyWeeks != null && (
          <Item label="Pregnancy">
            <span
              className="inline-flex items-center gap-1 font-semibold"
              data-testid="banner-pregnant"
            >
              <Baby aria-hidden="true" size={14} strokeWidth={1.5} />
              Pregnant {p.pregnancyWeeks} w
            </span>
          </Item>
        )}
        {p.lactating && <Item label="Lactation">Breastfeeding</Item>}
        <Item label="Kidney function">
          {p.egfr ? (
            <>eGFR {formatQuantity(p.egfr.value, p.egfr.unit)}</>
          ) : (
            <>eGFR {missing}</>
          )}
        </Item>
        <Item label="Liver function">{p.hepatic ?? <>Liver {missing}</>}</Item>
        <span
          className="flex flex-wrap items-center gap-1"
          data-testid="banner-allergies"
        >
          <span className="sr-only">Allergies:</span>
          {p.allergies.length === 0 ? (
            <span className={p.nkda ? "" : "text-ink-2"}>
              {p.nkda ? "No known allergies" : "Allergies not recorded"}
            </span>
          ) : (
            p.allergies.map((a) => (
              <span
                key={a.substance}
                className="vp-allergy"
                data-severity={a.severity}
                title={`${a.substance}: ${a.reaction}`}
              >
                <TriangleAlert aria-hidden="true" size={14} strokeWidth={1.5} />
                {a.substance.toUpperCase()}
                {a.severity === "severe" && (
                  <span className="font-normal">({a.reaction})</span>
                )}
              </span>
            ))
          )}
        </span>
        {alerts && (
          <span
            className="ml-auto flex items-center gap-2 text-sm"
            data-testid="banner-alerts"
            aria-label="Alerts on this screen"
          >
            <Count
              n={alerts.critical}
              word="critical"
              icon={
                <OctagonAlert aria-hidden="true" size={14} strokeWidth={1.5} />
              }
              tone="critical"
            />
            <Count
              n={alerts.warning}
              word="warning"
              icon={
                <TriangleAlert aria-hidden="true" size={14} strokeWidth={1.5} />
              }
              tone="warning"
            />
            <Count
              n={alerts.info}
              word="info"
              icon={<Info aria-hidden="true" size={14} strokeWidth={1.5} />}
              tone="info"
            />
          </span>
        )}
        <button
          type="button"
          className={`vp-btn vp-btn-ghost vp-btn-sm ${alerts ? "" : "ml-auto"}`}
          aria-expanded={open}
          aria-controls={detailId}
          onClick={() => setOpen((o) => !o)}
        >
          {open ? (
            <ChevronUp aria-hidden="true" size={14} strokeWidth={1.5} />
          ) : (
            <ChevronDown aria-hidden="true" size={14} strokeWidth={1.5} />
          )}
          Details
        </button>
      </div>
      <dl
        id={detailId}
        hidden={!open}
        className="vp-banner-detail"
        data-testid="banner-detail"
      >
        <dt>Allergies</dt>
        <dd>
          {p.allergies.length === 0
            ? p.nkda
              ? "No known allergies (recorded)"
              : "Not recorded"
            : p.allergies
                .map((a) => `${a.substance}: ${a.reaction} (${a.severity})`)
                .join("; ")}
        </dd>
        <dt>Kidney function</dt>
        <dd>
          {p.egfr
            ? `eGFR ${formatQuantity(p.egfr.value, p.egfr.unit)}, ${p.egfr.method}`
            : "Not recorded"}
        </dd>
        <dt>Liver function</dt>
        <dd>{p.hepatic ?? "Not recorded"}</dd>
        <dt>Pregnancy and lactation</dt>
        <dd>
          {p.pregnancyWeeks != null
            ? `Pregnant, ${p.pregnancyWeeks} weeks`
            : "Not pregnant or not recorded"}
          {p.lactating ? "; breastfeeding" : ""}
        </dd>
      </dl>
    </div>
  );
}

function Item({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <span className="tabular-nums">
      <span className="sr-only">{label}: </span>
      {children}
    </span>
  );
}

const TONE = {
  critical: "text-critical",
  warning: "text-warning",
  info: "text-info",
} as const;

function Count({
  n,
  word,
  icon,
  tone,
}: {
  n: number;
  word: string;
  icon: React.ReactNode;
  tone: keyof typeof TONE;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 ${n > 0 ? `${TONE[tone]} font-semibold` : "text-ink-2"}`}
      data-testid={`banner-count-${word}`}
    >
      {icon}
      {n} {word}
    </span>
  );
}
