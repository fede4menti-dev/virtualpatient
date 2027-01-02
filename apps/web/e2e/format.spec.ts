// The one number/unit formatter (UI brief §6.3, ISMP). Pure functions, no browser needed.
// Covers: REQ-098, REQ-099
import { expect, test } from "@playwright/test";

import {
  formatCount,
  formatHours,
  formatNumber,
  formatPerWeight,
  formatQuantity,
  formatRange,
  formatUnit,
  unitsInText,
  ismpText,
  tallMan,
} from "../src/ui/format";

test("leading zero always, never a trailing zero", () => {
  expect(formatNumber(0.5)).toBe("0.5");
  expect(formatNumber(5)).toBe("5");
  expect(formatNumber(5.0)).toBe("5");
  expect(formatNumber(6.0001)).toBe("6");
  expect(formatNumber(0.0501)).toBe("0.0501");
  expect(formatNumber(-0.25)).toBe("-0.25");
  expect(formatNumber(0)).toBe("0");
});

test("three significant figures by default, thousands separators", () => {
  expect(formatNumber(1234.5)).toBe("1,230");
  expect(formatNumber(10000)).toBe("10,000");
  expect(formatNumber(66.6667)).toBe("66.7");
  expect(formatNumber(1.23456, 2)).toBe("1.2");
  expect(formatCount(1000)).toBe("1,000");
});

test("very small values use powers of ten, never 1.00e-9", () => {
  expect(formatNumber(1.234e-9)).toBe("1.23 × 10⁻⁹");
  expect(formatNumber(0.0001)).toBe("0.0001");
});

test("non-numbers are said, not shown as NaN", () => {
  expect(formatNumber(Number.NaN)).toBe("not available");
  expect(formatNumber(Number.POSITIVE_INFINITY)).toBe("not available");
});

test("units: mcg not µg, units not U or IU, a middle dot for products", () => {
  expect(formatUnit("ug/L")).toBe("mcg/L");
  expect(formatUnit("µg/L")).toBe("mcg/L");
  expect(formatUnit("μg")).toBe("mcg");
  expect(formatUnit("U")).toBe("units");
  expect(formatUnit("IU/mL")).toBe("units/mL");
  expect(formatUnit("umol/L")).toBe("µmol/L");
  // Every power, not only squares and cubes: the Mosteller divisor is in m**4 and rendered
  // as "m··4" through two fixes that claimed to have settled it (F-051, F-092, F-229).
  expect(formatUnit("cm*kg/m**4")).toBe("cm·kg/m\u2074");
  expect(formatUnit("m**2")).toBe("m²");
  expect(formatUnit("m**3")).toBe("m³");
  expect(formatUnit("m**10")).toBe("m\u00b9\u2070");
  // A negative power too. The Evidence screen handled this in its own copy of the rule and
  // no other screen did, which is why the copy is gone and the case is here (F-232).
  expect(formatUnit("L*h**-1")).toBe("L·h\u207b\u00b9");
  expect(formatUnit("ug*h/L")).toBe("mcg·h/L");
  expect(formatUnit("mg")).toBe("mg");
  expect(formatUnit("percent")).toBe("%");
  expect(formatUnit("mL/min/1.73m^2")).toBe("mL/min/1.73 m²");
  expect(formatUnit("m^2")).toBe("m²");
});

test("a space between number and unit, except a percent sign", () => {
  expect(formatQuantity(0.5, "mg")).toBe("0.5 mg");
  expect(formatQuantity(10000, "U")).toBe("10,000 units");
  expect(formatQuantity(12, "percent")).toBe("12%");
  expect(formatQuantity(3, "")).toBe("3");
});

test("a range reads median (low to high)", () => {
  expect(formatRange(4.2, 3.1, 5.8, "mg/L")).toBe("4.2 mg/L (3.1 to 5.8)");
});

test("weight-based doses show both forms", () => {
  expect(formatPerWeight(5, "mg/kg", 68)).toBe("5 mg/kg → 340 mg");
});

test("hours read as minutes, hours or days", () => {
  expect(formatHours(0.75)).toBe("45 min");
  expect(formatHours(6)).toBe("6 h");
  expect(formatHours(76)).toBe("3 days 4 h");
  expect(formatHours(72)).toBe("3 days");
});

test("Tall Man lettering for listed look-alike names only", () => {
  expect(tallMan("hydroxyzine")).toBe("hydrOXYzine");
  expect(tallMan("Hydralazine 25 mg")).toBe("hydrALAZINE 25 mg");
  expect(tallMan("midazolam")).toBe("midazolam");
});

test("ismpText: unit words inside a server sentence", () => {
  expect(
    ismpText("reversible inhibition (Ki 10 µg/L), inactivation (KI 50 ug/L)"),
  ).toBe("reversible inhibition (Ki 10 mcg/L), inactivation (KI 50 mcg/L)");
  expect(ismpText("dose 100 IU, then 5 U")).toBe(
    "dose 100 units, then 5 units",
  );
  // Gene and enzyme names stay as they are.
  expect(ismpText("UGT1A1 and CYP3A4: U-shaped curve")).toBe(
    "UGT1A1 and CYP3A4: U-shaped curve",
  );
});

test("a unit inside a sentence the server wrote gets the app's spelling", () => {
  // Covers: REQ-003
  // A conflict message read "72 umol/L" beside a form labelled "µmol/L" for the same
  // quantity (F-156).
  expect(unitsInText("two values: 72 umol/L and 80 umol/L")).toBe(
    "two values: 72 µmol/L and 80 µmol/L",
  );
  // Micrograms become mcg, NOT µg. This line used to assert "µg/L" and so enshrined the
  // fault: the app's own ISMP rule is mcg and never µg, and formatUnit exists to enforce it,
  // so prose writing µg/L contradicted the box beside it (F-229). The assertion was what was
  // wrong here, not the behaviour it described.
  expect(unitsInText("the number 80 ug/L")).toBe("the number 80 mcg/L");
  expect(unitsInText("80 µg/L in a sentence")).toBe("80 mcg/L in a sentence");
  // Units that are already right, and words that merely start with u, are left alone.
  expect(unitsInText("fine at 5 mg/L")).toBe("fine at 5 mg/L");
  expect(unitsInText("80 µmol/L")).toBe("80 µmol/L");
  expect(unitsInText("units of urea")).toBe("units of urea");
});
