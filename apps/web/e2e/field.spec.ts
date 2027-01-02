// The shared numeric field's pure helpers. Pure functions, no browser needed.
// Covers: REQ-098, REQ-086
import { expect, test } from "@playwright/test";

import {
  acceptedBounds,
  rangeProblem,
  rangeText,
  type RangeHint,
} from "../src/ui/Field";

const band = (
  kind: RangeHint["kind"],
  low: number | undefined,
  high: number | undefined,
  label = "band",
): RangeHint => ({ kind, label, low, high, unit: "mg", source: "made up" });

test("two plausible bands bound the box by the narrower of them", () => {
  // acceptedBounds took hints.find(), the FIRST plausible band, while rangeProblem refuses a
  // value failing ANY of them. So the box accepted values the screen then refused, and the
  // browser's own check, which is meant to be the backstop, let them through (F-237).
  const hints = [
    band("plausible", 0, 100),
    band("plausible", 10, 50, "narrower"),
  ];
  expect(acceptedBounds(hints)).toEqual({ min: 10, max: 50 });
  // And that is exactly what the screen enforces, which is the point of keeping them in step.
  expect(rangeProblem("75", hints)).not.toBeNull();
  expect(rangeProblem("30", hints)).toBeNull();
});

test("one plausible band bounds the box by itself", () => {
  expect(acceptedBounds([band("plausible", 1, 9)])).toEqual({ min: 1, max: 9 });
});

test("a band open at one end leaves that end open", () => {
  expect(acceptedBounds([band("plausible", 1, undefined)])).toEqual({
    min: 1,
    max: undefined,
  });
  expect(acceptedBounds([band("plausible", undefined, 9)])).toEqual({
    min: undefined,
    max: 9,
  });
});

test("a reference range does not bound the box", () => {
  // A reference range says what is usual, not what the app can take: a value outside it is
  // flagged and still simulated.
  expect(acceptedBounds([band("reference", 60, 110)])).toEqual({});
});

test("with no bands at all the box is unbounded", () => {
  expect(acceptedBounds([])).toEqual({});
});

test("a box that refuses 0 does not print a band offering it", () => {
  // Eight boxes declare `positive`, which refuses 0 with "must be more than 0", and printed a
  // served band reading "Accepted here: 0 to 130 years" right underneath: the box contradicted
  // itself, and a reader following the printed range was refused (F-244).
  expect(rangeText({ ...band("plausible", 0, 130), unit: "year" })).toBe(
    "0 to 130 year",
  );
  expect(
    rangeText({
      ...band("plausible", 0, 130),
      unit: "year",
      exclusiveLow: true,
    }),
  ).toBe("more than 0 to 130 year");
});

test("an open-ended band marked exclusive says so too", () => {
  expect(
    rangeText({ ...band("plausible", 0, undefined), exclusiveLow: true }),
  ).toBe("more than 0 mg or more");
});
