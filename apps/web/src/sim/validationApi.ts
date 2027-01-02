/** Wire types for /api/v1/demo/validation (apps/api/src/vp_api/validation_api.py). */

import { useEffect, useState } from "react";

export interface ValidationArm {
  readonly arm_id: string;
  readonly study: string;
  readonly route: string;
  readonly dose_mg: number;
  readonly n_subjects: number;
  /** "plasma" or "whole_blood": what the study actually measured. */
  readonly matrix: string;
  readonly observed: number;
  readonly predicted: number;
  readonly unit: string;
  /** Predicted over observed. Below 1 means the model predicted less than was measured. */
  readonly ratio: number;
  /** How far out either way: 1.5 means out by half, over or under. */
  readonly fold: number;
  readonly within_two_fold: boolean;
  /** True when the prediction was converted into the matrix the study sampled. */
  readonly converted: boolean;
  readonly note: string;
}

/**
 * One route group, judged on its own.
 *
 * SPEC 7.3 and 10 both make validation per drug, per population and per route, so a single
 * figure across routes would let a strong route carry a weak one. Which groups are accepted
 * is not written down here: it is read off the response, because a comment naming a date and
 * an outcome is what went stale in F-243 and F-230.
 */
export interface ValidationGroup {
  readonly route_group: string;
  readonly routes: readonly string[];
  readonly arms: readonly ValidationArm[];
  readonly gmfe: number;
  readonly baseline_gmfe: number;
  readonly fraction_within_two_fold: number;
  readonly accepted: boolean;
  readonly bias: string;
  readonly bands: Readonly<Record<string, number>>;
  /** What this group's result means, in words, written by the server. */
  readonly verdict: string;
}

export interface ValidationResult {
  readonly drug: string;
  readonly measure: string;
  readonly reference_body: string;
  readonly groups: readonly ValidationGroup[];
  readonly arms: readonly ValidationArm[];
  readonly gmfe: number;
  readonly baseline_gmfe: number;
  readonly fraction_within_two_fold: number;
  readonly accepted: boolean;
  /** "low", "high" or "mixed": the direction of the error, which GMFE throws away. */
  readonly bias: string;
  readonly bands: Readonly<Record<string, number>>;
  readonly between_study_spread: number;
  readonly acceptance: Readonly<Record<string, number>>;
  readonly caveats: readonly string[];
  readonly excluded: readonly string[];
}

export type ValidationLoad =
  | { kind: "loading" }
  | { kind: "ready"; result: ValidationResult }
  | { kind: "none" }
  | { kind: "error"; message: string };

/**
 * The predicted-against-observed comparison, or nothing when this server has no observed data.
 *
 * A server without the observed bundle does not serve this at all, which is "none" rather than
 * an error: an older build has nothing to report and the page should say so in its own words
 * instead of showing a failure. Anything else that goes wrong is an error, because a
 * validation page that silently shows no comparison is the one thing it must never be.
 */
export function useValidation(): ValidationLoad {
  const [load, setLoad] = useState<ValidationLoad>({ kind: "loading" });
  useEffect(() => {
    let live = true;
    void (async () => {
      try {
        const r = await fetch("/api/v1/demo/validation");
        if (!live) return;
        if (r.status === 404) {
          setLoad({ kind: "none" });
          return;
        }
        if (!r.ok) {
          setLoad({
            kind: "error",
            message: `the server answered ${r.status}`,
          });
          return;
        }
        setLoad({
          kind: "ready",
          result: (await r.json()) as ValidationResult,
        });
      } catch {
        if (live)
          setLoad({
            kind: "error",
            message: "the server could not be reached",
          });
      }
    })();
    return () => {
      live = false;
    };
  }, []);
  return load;
}
