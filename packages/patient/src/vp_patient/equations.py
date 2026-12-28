"""Derived physiology equations for adults (SPEC §4.2, Phase 1).

Python holds only each equation's functional form. Every coefficient, unit-conversion factor
and validity bound comes from an evidence record through a ``CoefficientSource`` (DES-012),
so changing one is an evidence change with verification, never a code change.

Each function:
* takes pint quantities and converts them explicitly (no silent unit assumptions);
* checks its inputs against the source's stated validity range and applies the equation's
  domain rule table (Q5): an unlisted or BLOCKED gap raises ``OutsideValidityError`` and
  no number is returned; an EXTRAPOLATED gap returns the number flagged;
* returns a ``Derived`` carrying the formula, citation, the records used and the grade
  ceiling, so the UI can show "how calculated" for every value.

Numbers that appear below are structural (0, 1, the 1/2 of a square root) and are marked.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

import pint
from pydantic import BaseModel, ConfigDict

from vp_core import (
    DomainRule,
    DomainRuleTable,
    DomainStatus,
    DomainVerdict,
    Grade,
    GradeCeiling,
    RecordRef,
    grade_ceiling,
)
from vp_patient.coefficients import Coefficient, CoefficientSource
from vp_units import Dimension, check_quantity, quantity

Sex = Literal["female", "male"]
SQUARE_ROOT = 0.5  # literal-ok: functional form of a square root, not a coefficient


class OutsideValidityError(ValueError):
    """The inputs fall in a BLOCKED part of the equation's domain: no value is produced."""

    def __init__(self, equation: str, verdict: DomainVerdict) -> None:
        self.equation = equation
        self.verdict = verdict
        super().__init__(f"{equation}: {'; '.join(verdict.reasons)}")


class Derived(BaseModel):
    """One derived value with everything needed to explain it."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    quantity_name: str
    value: pint.Quantity
    reference_bsa: pint.Quantity | None = None
    """Set for BSA-indexed values (e.g. eGFR per 1.73 m²): see vp_units.IndexedQuantity."""
    equation_id: str
    formula: str
    citation: str
    inputs: dict[str, str]
    records: tuple[RecordRef, ...]
    verdict: DomainVerdict
    ceiling: GradeCeiling


def _rules(model_id: str, version: str, *rules: DomainRule) -> DomainRuleTable:
    return DomainRuleTable(model_id=model_id, version=version, rules=rules)


RANGE_NOT_STATED = DomainRule(
    gap="RANGE_NOT_STATED_IN_SOURCE",
    status=DomainStatus.EXTRAPOLATED,
    best_grade=Grade.C,
    # W-33 in docs/WORKLOG.md: the product owner is to confirm this decision. That note is
    # internal and no longer travels into the clinician's report (docs/FAULT_LIST.md F-055).
    rationale=(
        "the source gives no validity range; in routine clinical use for adults, so shown as "
        "extrapolated rather than blocked"
    ),
)

TABLES: dict[str, DomainRuleTable] = {
    "bsa_mosteller": _rules("bsa_mosteller", "1", RANGE_NOT_STATED),
    "qtc_fridericia": _rules("qtc_fridericia", "1", RANGE_NOT_STATED),
    # Janmahasatian and CKD-EPI: every gap outside the development data is left unlisted, so
    # it is BLOCKED (Q5: if in doubt, blocked). Listing a gap here is a reviewed decision.
    "ffm_janmahasatian_2005": _rules("ffm_janmahasatian_2005", "1"),
    "ckd_epi_2021_cr": _rules("ckd_epi_2021_cr", "1"),
    # The eGFR the vancomycin population model was fitted against, reproduced as that paper
    # prints it. The only range it carries is the study's own "age 18 and over", and an age
    # outside it is blocked rather than classified, as for CKD-EPI above (Q5).
    "egfr_as_printed_wei_2022": _rules("egfr_as_printed_wei_2022", "1"),
    # The label states no validity range for Cockcroft-Gault, and it is used for renal dosing
    # in adults every day, so a missing range is extrapolated rather than blocked, as for the
    # other range-less equations above.
    "cockcroft_gault": _rules("cockcroft_gault", "1", RANGE_NOT_STATED),
}


@dataclass(frozen=True)
class _Equation:
    id: str
    formula: str
    citation: str


EQUATIONS = {
    e.id: e
    for e in (
        _Equation(
            "bsa_mosteller",
            "BSA = sqrt(height · weight / k)",
            "Mosteller RD. N Engl J Med 1987;317:1098",
        ),
        _Equation(
            "ffm_janmahasatian_2005",
            "FFM = n · W / (a_sex + b_sex · BMI)",
            "Janmahasatian S, et al. Clin Pharmacokinet 2005;44:1051-65",
        ),
        _Equation(
            "ckd_epi_2021_cr",
            "eGFR = μ · min(Scr/κ,1)^a1 · max(Scr/κ,1)^a2 · c^Age · d[female]",
            "Inker LA, et al. N Engl J Med 2021;385:1737-49 (Table 2)",
        ),
        _Equation(
            "egfr_as_printed_wei_2022",
            "eGFR = 144 · (Scr/a)^b · 0.993^Age, a and b by sex and whether Scr is above a",
            "Wei X, et al. Front Pharmacol 2022;13:1005791, Equation 4, as printed there",
        ),
        _Equation(
            "cockcroft_gault",
            "CLcr = (140 - Age) * W / (72 * Scr) * 0.85[female]",
            "Cockcroft-Gault, as printed in the FDA label for levetiracetam tablets "
            "(SPL 01aef7f7-6092-4e39-8451-dc02d8db9254, effective 2025-11-21)",
        ),
        _Equation(
            "qtc_fridericia",
            "QTc = QT / (RR / RR_ref)^e",
            "Fridericia LS 1920; translation Ann Noninvasive Electrocardiol 2003;8:343",
        ),
    )
}


class _Run:
    """Collects the coefficients used and the domain gaps found while evaluating one equation."""

    def __init__(self, equation_id: str, src: CoefficientSource) -> None:
        self.eq = EQUATIONS[equation_id]
        self.src = src
        self.used: list[Coefficient] = []
        self.gaps: list[str] = []

    def get(self, name: str, dimension: Dimension) -> Coefficient:
        c = self.src.get(f"{self.eq.id}.{name}", dimension)
        self.used.append(c)
        return c

    def check_range(
        self, label: str, value: pint.Quantity, dimension: Dimension, *, has_max: bool
    ) -> None:
        if value < self.get(f"validity_{label}_min", dimension).value:
            self.gaps.append(f"{label.upper()}_BELOW_VALIDATED_RANGE")
        if has_max and value > self.get(f"validity_{label}_max", dimension).value:
            self.gaps.append(f"{label.upper()}_ABOVE_VALIDATED_RANGE")

    def finish(
        self,
        name: str,
        value: pint.Quantity,
        inputs: Mapping[str, pint.Quantity | str],
        reference_bsa: pint.Quantity | None = None,
    ) -> Derived:
        verdict, best = TABLES[self.eq.id].evaluate(self.gaps)
        ceiling = grade_ceiling(
            model_validated=True,
            domain=(verdict, best),
            parameters_verified=[c.verified for c in self.used],
        )
        if ceiling.blocked:
            raise OutsideValidityError(self.eq.id, verdict)
        return Derived(
            quantity_name=name,
            value=value,
            reference_bsa=reference_bsa,
            equation_id=self.eq.id,
            formula=self.eq.formula,
            citation=self.eq.citation,
            inputs={k: (v if isinstance(v, str) else f"{v:.4g~P}") for k, v in inputs.items()},
            records=tuple(dict.fromkeys(c.ref for c in self.used)),
            verdict=verdict,
            ceiling=ceiling,
        )


def _positive(name: str, q: pint.Quantity, dimension: Dimension) -> pint.Quantity:
    q = check_quantity(q, dimension)
    if q.magnitude <= 0:
        raise ValueError(f"{name} must be greater than zero, got {q:~P}")
    return q


def bsa_mosteller(height: pint.Quantity, weight: pint.Quantity, src: CoefficientSource) -> Derived:
    """Body-surface area, Mosteller (1987).

    Citation: Mosteller RD. N Engl J Med 1987;317:1098. doi:10.1056/NEJM198710223171717.
    Equation: BSA = sqrt(H · W / k), with k = bsa_mosteller.divisor (3600 in cm·kg/m⁴, so
    BSA comes out in m² whatever units H and W are given in).
    Validity: the source states no range; flagged RANGE_NOT_STATED_IN_SOURCE (extrapolated).
    Units: height [length], weight [mass] -> BSA [area].
    """
    run = _Run("bsa_mosteller", src)
    h = _positive("height", height, Dimension.LENGTH)
    w = _positive("weight", weight, Dimension.MASS)
    k = run.get("divisor", Dimension.MASS_CONCENTRATION)
    run.gaps.append("RANGE_NOT_STATED_IN_SOURCE")
    bsa = check_quantity(((h * w / k.value) ** SQUARE_ROOT).to("m**2"), Dimension.AREA)
    return run.finish("body_surface_area", bsa, {"height": h, "weight": w})


def bmi(height: pint.Quantity, weight: pint.Quantity) -> pint.Quantity:
    """Body-mass index, W / H² (a definition, no coefficients). Returns kg/m²."""
    h = _positive("height", height, Dimension.LENGTH)
    w = _positive("weight", weight, Dimension.MASS)
    squared = 2  # literal-ok: BMI definition, height squared
    return check_quantity((w / h**squared).to("kg/m**2"), Dimension.MASS_PER_AREA)


def ffm_janmahasatian(
    height: pint.Quantity,
    weight: pint.Quantity,
    age: pint.Quantity,
    sex: Sex,
    src: CoefficientSource,
) -> Derived:
    """Fat-free mass (used as lean body weight), Janmahasatian et al. (2005).

    Citation: Janmahasatian S, et al. Clin Pharmacokinet 2005;44:1051-65.
    doi:10.2165/00003088-200544100-00004.
    Equation: FFM = n · W / (a_sex + b_sex · BMI), BMI = W / H².
    Validity: development data (population A) age, weight and BMI ranges, each an evidence
    record. Outside them the value is BLOCKED (no rule lists those gaps).
    Units: height [length], weight [mass], age [time] -> FFM [mass].
    """
    run = _Run("ffm_janmahasatian_2005", src)
    w = _positive("weight", weight, Dimension.MASS)
    a = _positive("age", age, Dimension.TIME)
    b = bmi(height, w)
    run.check_range("age", a, Dimension.TIME, has_max=True)
    run.check_range("weight", w, Dimension.MASS, has_max=True)
    run.check_range("bmi", b, Dimension.MASS_PER_AREA, has_max=True)
    n = run.get("numerator", Dimension.DIMENSIONLESS)
    i = run.get(f"intercept_{sex}", Dimension.DIMENSIONLESS)
    s = run.get(f"slope_{sex}", Dimension.AREA_PER_MASS)
    denominator = check_quantity(i.value + s.value * b, Dimension.DIMENSIONLESS)
    ffm = check_quantity((n.value * w / denominator).to("kg"), Dimension.MASS)
    inputs = {"height": height, "weight": w, "age": a, "sex": sex, "BMI": b}
    return run.finish("fat_free_mass", ffm, inputs)


def creatinine_clearance_cockcroft_gault(
    creatinine: pint.Quantity,
    age: pint.Quantity,
    weight: pint.Quantity,
    sex: Sex,
    src: CoefficientSource,
) -> Derived:
    """Estimated creatinine clearance, Cockcroft-Gault, as printed in an FDA label.

    Citation: FDA Structured Product Label for levetiracetam tablets, set id
    01aef7f7-6092-4e39-8451-dc02d8db9254, effective 2025-11-21, Dosage and Administration,
    "Adjustments in Adult Patients with Renal Impairment". Public-domain text (openFDA, CC0).
    Equation: CLcr = [140 - Age(years)] x Weight(kg) / (72 x Scr(mg/dL)), multiplied by 0.85
    for female patients. The equation is written in those units and gives mL/min; the inputs
    are converted to them first and the result is labelled mL/min (A-0044).
    Validity: the label states no range; flagged RANGE_NOT_STATED_IN_SOURCE (extrapolated).
    Age above the age constant would give a negative clearance, so it is refused.
    Units: creatinine [mass]/[length]**3 or [substance]/[length]**3, age [time],
    weight [mass] -> mL/min. This is NOT the same quantity as a BSA-indexed eGFR: it is the
    whole patient's estimated clearance, which is what dosing equations are built on.
    """
    run = _Run("cockcroft_gault", src)
    a = _positive("age", age, Dimension.TIME)
    w = _positive("weight", weight, Dimension.MASS)
    if not isinstance(creatinine, pint.Quantity):
        raise TypeError("creatinine must be a pint Quantity with units")
    if creatinine.check(Dimension.MOLAR_CONCENTRATION.value):
        scr_molar = _positive("creatinine", creatinine, Dimension.MOLAR_CONCENTRATION)
        conv = run.get("creatinine_conversion", Dimension.AMOUNT_PER_MASS)
        scr = check_quantity((scr_molar / conv.value).to("mg/dL"), Dimension.MASS_CONCENTRATION)
    else:
        scr = _positive("creatinine", creatinine, Dimension.MASS_CONCENTRATION).to("mg/dL")
    constant = run.get("age_constant", Dimension.TIME)
    divisor = _number(run.get("divisor", Dimension.DIMENSIONLESS))
    run.gaps.append("RANGE_NOT_STATED_IN_SOURCE")
    years = float(constant.value.to("year").magnitude) - float(a.to("year").magnitude)
    if years <= 0:
        raise ValueError(
            f"Cockcroft-Gault cannot be used at age {a:~P}: the equation subtracts the age "
            f"from {constant.value:~P}, so it gives nothing at or above that age"
        )
    value = years * float(w.to("kg").magnitude) / (divisor * float(scr.magnitude))
    if sex == "female":
        value *= _number(run.get("female_factor", Dimension.DIMENSIONLESS))
    clcr = check_quantity(quantity(value, "mL/min"), Dimension.VOLUMETRIC_FLOW)
    inputs = {"creatinine": creatinine, "creatinine_mg_dl": scr, "age": a, "weight": w, "sex": sex}
    return run.finish("creatinine_clearance", clcr, inputs)


def _number(c: Coefficient) -> float:
    return float(check_quantity(c.value, Dimension.DIMENSIONLESS).to("").magnitude)


def egfr_ckd_epi_2021_cr(
    creatinine: pint.Quantity,
    age: pint.Quantity,
    sex: Sex,
    src: CoefficientSource,
    *,
    acute_care: bool,
) -> Derived:
    """eGFR from serum creatinine, CKD-EPI 2021 race-free equation, eGFRcr(AS).

    Citation: Inker LA, et al. N Engl J Med 2021;385:1737-49, Table 2.
    doi:10.1056/NEJMoa2102953.
    Equation: eGFR = μ · min(Scr/κ, 1)^a1 · max(Scr/κ, 1)^a2 · c^Age · d[if female],
    with Scr in mg/dL (a µmol/L value is converted with the source's own factor) and Age in
    years. Result is per reference BSA (1.73 m²), returned with ``reference_bsa`` set.
    Validity: adults (age ≥ 18 y, a record). Development and validation used ambulatory adults
    without serious coexisting conditions; the paper says results may not apply in acute care,
    so ``acute_care=True`` is a gap with no rule, hence BLOCKED.
    Units: creatinine [mass]/[length]³ or [substance]/[length]³, age [time] -> mL/min.
    """
    run = _Run("ckd_epi_2021_cr", src)
    a = _positive("age", age, Dimension.TIME)
    if not isinstance(creatinine, pint.Quantity):
        raise TypeError("creatinine must be a pint Quantity with units")
    if creatinine.check(Dimension.MOLAR_CONCENTRATION.value):
        scr_molar = _positive("creatinine", creatinine, Dimension.MOLAR_CONCENTRATION)
        conv = run.get("creatinine_conversion", Dimension.AMOUNT_PER_MASS)
        scr = check_quantity((scr_molar / conv.value).to("mg/dL"), Dimension.MASS_CONCENTRATION)
    else:
        scr = _positive("creatinine", creatinine, Dimension.MASS_CONCENTRATION).to("mg/dL")
    run.check_range("age", a, Dimension.TIME, has_max=False)
    if acute_care:
        run.gaps.append("ACUTE_CARE_SETTING")
    mu = run.get("intercept", Dimension.VOLUMETRIC_FLOW)
    kappa = run.get(f"kappa_{sex}", Dimension.MASS_CONCENTRATION)
    a1 = _number(run.get(f"a1_{sex}", Dimension.DIMENSIONLESS))
    a2 = _number(run.get("a2", Dimension.DIMENSIONLESS))
    c = _number(run.get("age_base", Dimension.DIMENSIONLESS))
    ref_bsa = run.get("reference_bsa", Dimension.AREA)
    ratio = float(check_quantity(scr / kappa.value, Dimension.DIMENSIONLESS).to("").magnitude)
    hinge = 1.0
    factor = min(ratio, hinge) ** a1 * max(ratio, hinge) ** a2 * c ** float(a.to("year").magnitude)
    if sex == "female":
        factor *= _number(run.get("female_factor", Dimension.DIMENSIONLESS))
    egfr = check_quantity((mu.value * factor).to("mL/min"), Dimension.VOLUMETRIC_FLOW)
    inputs = {"creatinine": creatinine, "creatinine_mg_dl": scr, "age": a, "sex": sex}
    return run.finish("egfr", egfr, inputs, reference_bsa=ref_bsa.value)


def egfr_as_printed_wei_2022(
    creatinine: pint.Quantity,
    age: pint.Quantity,
    sex: Sex,
    src: CoefficientSource,
) -> Derived:
    """eGFR exactly as Wei et al. (2022) print it, for the vancomycin population model.

    Citation: Wei X, Zhang J, Zhao Y, Mei S. Front Pharmacol 2022;13:1005791, Equation 4 in
    Methods 2.2.2. doi:10.3389/fphar.2022.1005791.
    Equation: eGFR = 144 · (Scr/a)^b · 0.993^Age, with Scr in mg/dL and Age in years;
    a = 0.7 and b = -0.329 or -1.209 for women, a = 0.9 and b = -0.411 or -1.210 for men,
    the first b when Scr is at or below a and the second when it is above.
    Why not :func:`egfr_ckd_epi_2021_cr`: the vancomycin model's coefficients were fitted
    against eGFR worked out this way, so using a different eGFR would feed that model a
    covariate it was not estimated on. The paper prints one intercept for both sexes where
    the 2009 CKD-EPI equation it cites prints 141 with a separate female factor; reproduced
    as printed (assumption A-0046).
    Validity: adults, age >= 18 years, which is the study's own inclusion criterion and the
    only range it states (a record). An age below it is BLOCKED, not extrapolated. The paper
    states no creatinine range for the equation itself; the population's measured creatinine
    range is carried by the vancomycin model, which refuses outside it.
    Units: creatinine [mass]/[length]³ or [substance]/[length]³, age [time] -> mL/min.
    """
    run = _Run("egfr_as_printed_wei_2022", src)
    a = _positive("age", age, Dimension.TIME)
    if not isinstance(creatinine, pint.Quantity):
        raise TypeError("creatinine must be a pint Quantity with units")
    if creatinine.check(Dimension.MOLAR_CONCENTRATION.value):
        scr_molar = _positive("creatinine", creatinine, Dimension.MOLAR_CONCENTRATION)
        per_mg_dl = run.get("creatinine_conversion", Dimension.MOLAR_CONCENTRATION)
        ratio_to_mg_dl = check_quantity(scr_molar / per_mg_dl.value, Dimension.DIMENSIONLESS).to("")
        scr = check_quantity(
            float(ratio_to_mg_dl.magnitude) * quantity(1, "mg/dL"), Dimension.MASS_CONCENTRATION
        )
    else:
        scr = _positive("creatinine", creatinine, Dimension.MASS_CONCENTRATION).to("mg/dL")
    run.check_range("age", a, Dimension.TIME, has_max=False)
    intercept = run.get("intercept", Dimension.VOLUMETRIC_FLOW)
    kappa = run.get(f"kappa_{sex}", Dimension.MASS_CONCENTRATION)
    ratio = float(check_quantity(scr / kappa.value, Dimension.DIMENSIONLESS).to("").magnitude)
    high = scr > kappa.value
    b = _number(run.get(f"b_{sex}_{'high' if high else 'low'}", Dimension.DIMENSIONLESS))
    c = _number(run.get("age_base", Dimension.DIMENSIONLESS))
    egfr = check_quantity(
        (intercept.value * ratio**b * c ** float(a.to("year").magnitude)).to("mL/min"),
        Dimension.VOLUMETRIC_FLOW,
    )
    inputs = {"creatinine": creatinine, "creatinine_mg_dl": scr, "age": a, "sex": sex}
    return run.finish("egfr", egfr, inputs)


def qtc_fridericia(qt: pint.Quantity, rr: pint.Quantity, src: CoefficientSource) -> Derived:
    """Heart-rate-corrected QT, Fridericia (1920).

    Citation: Fridericia LS. Acta Med Scand 1920;53:469; English translation Ann Noninvasive
    Electrocardiol 2003;8:343-51. doi:10.1046/j.1542-474x.2003.08413.x.
    Equation: QTc = QT / (RR / RR_ref)^e, RR_ref = 1 s, e = 1/3 (both records).
    Validity: the source states no range; flagged RANGE_NOT_STATED_IN_SOURCE (extrapolated).
    Units: QT [time], RR [time] -> QTc [time].
    """
    run = _Run("qtc_fridericia", src)
    q = _positive("QT interval", qt, Dimension.TIME)
    r = _positive("RR interval", rr, Dimension.TIME)
    e = _number(run.get("exponent", Dimension.DIMENSIONLESS))
    ref = run.get("rr_reference", Dimension.TIME)
    run.gaps.append("RANGE_NOT_STATED_IN_SOURCE")
    ratio = float(check_quantity(r / ref.value, Dimension.DIMENSIONLESS).to("").magnitude)
    qtc = check_quantity((q / ratio**e).to("ms"), Dimension.TIME)
    return run.finish("qtc", qtc, {"QT": q, "RR": r})
