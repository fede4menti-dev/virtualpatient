"""Which observed measurements exist, and which of them may be claimed.

The measurements themselves live in the Evidence KB, in
``kb/drafts/observed_midazolam_pk.json``, with their sources and locators. Nothing here
restates a value; a test enforces that, because a second copy is a copy that can drift.

What this module adds is everything the KB record has no field for and a comparison cannot be
done without: which study arm the observation belongs to, the absolute dose given, what was
sampled, and how thoroughly the observation itself has been checked.

That last one is the point. An accuracy claim is only worth what its observations are worth,
so ``claimable`` keeps anything read once and never confirmed out of the headline figure. It
is deliberately separate from the KB's own ``check`` field: that one says how the *value* was
read, this one says how the *measurement* was corroborated, and the two can differ.
"""

from __future__ import annotations

import json
import pathlib
from dataclasses import dataclass
from enum import StrEnum

import pint

from vp_units import quantity


class Measure(StrEnum):
    """What the number is."""

    AUC_INF = "auc_inf"
    """Area under the concentration-time curve, extrapolated to infinity."""
    CMAX = "cmax"
    """Highest concentration observed, which depends on when samples were drawn."""


class Matrix(StrEnum):
    """What was sampled.

    Not interchangeable. Midazolam's blood-to-plasma ratio is well below one, so a whole-blood
    concentration and a plasma concentration from the same person differ by tens of per cent.
    """

    PLASMA = "plasma"
    WHOLE_BLOOD = "whole_blood"


class Verification(StrEnum):
    """How well an observation has been checked, worst last."""

    PRIMARY_READ = "primary_read"
    """The original study was read here and the value taken from its own table."""
    CORROBORATED = "corroborated"
    """Two independent readings of the original agree, though the original was not read."""
    SINGLE_COMPILATION = "single_compilation"
    """One compilation, unconfirmed. Usable for a sanity check, never for a claim."""


CLAIMABLE = (Verification.PRIMARY_READ, Verification.CORROBORATED)


@dataclass(frozen=True)
class ObservedArm:
    """One study arm's one measurement."""

    arm_id: str
    record_key: str
    """The Evidence KB record holding the number. The number is not repeated here."""
    drug: str
    route: str
    measure: Measure
    matrix: Matrix
    verification: Verification
    note: str


MIDAZOLAM_ARMS: tuple[ObservedArm, ...] = (
    ObservedArm(
        arm_id="gorski_1998_iv",
        record_key="midazolam_observed.gorski_1998_iv_infusion_auc",
        drug="midazolam",
        route="iv_infusion",
        measure=Measure.AUC_INF,
        matrix=Matrix.WHOLE_BLOOD,
        verification=Verification.CORROBORATED,
        note=(
            "Whole blood, not plasma: a prediction must be converted before it is compared, or"
            " the arm left out. Hanke's table and the Open Systems Pharmacology database agree"
            " on the value; neither original was read here."
        ),
    ),
    ObservedArm(
        arm_id="smith_1981_iv_auc",
        record_key="midazolam_observed.smith_1981_iv_bolus_auc",
        drug="midazolam",
        route="iv_bolus",
        measure=Measure.AUC_INF,
        matrix=Matrix.PLASMA,
        verification=Verification.CORROBORATED,
        note="Two independent readings agree, and the second adds a standard deviation.",
    ),
    ObservedArm(
        arm_id="smith_1981_iv_cmax",
        record_key="midazolam_observed.smith_1981_iv_bolus_cmax",
        drug="midazolam",
        route="iv_bolus",
        measure=Measure.CMAX,
        matrix=Matrix.PLASMA,
        verification=Verification.CORROBORATED,
        note=(
            "A peak after an intravenous bolus is decided by when the first sample was drawn,"
            " so it tests the sampling schedule as much as the model."
        ),
    ),
    ObservedArm(
        arm_id="heizmann_1983_iv",
        record_key="midazolam_observed.heizmann_1983_iv_bolus_auc",
        drug="midazolam",
        route="iv_bolus",
        measure=Measure.AUC_INF,
        matrix=Matrix.PLASMA,
        verification=Verification.PRIMARY_READ,
        note="Read from Table 3 of the original paper, with every subject's own value.",
    ),
    ObservedArm(
        arm_id="chung_2006_oral_auc",
        record_key="midazolam_observed.chung_2006_oral_auc",
        drug="midazolam",
        route="oral",
        measure=Measure.AUC_INF,
        matrix=Matrix.PLASMA,
        verification=Verification.CORROBORATED,
        note=(
            "A GEOMETRIC mean with a range of 22 to 103, which only the second source states."
            " Compared with a predicted arithmetic mean it would read low."
        ),
    ),
    ObservedArm(
        arm_id="chung_2006_oral_cmax",
        record_key="midazolam_observed.chung_2006_oral_cmax",
        drug="midazolam",
        route="oral",
        measure=Measure.CMAX,
        matrix=Matrix.PLASMA,
        verification=Verification.CORROBORATED,
        note="A geometric mean with a range of 9 to 41, again only stated by the second source.",
    ),
    ObservedArm(
        arm_id="smith_1981_oral_auc",
        record_key="midazolam_observed.smith_1981_oral_auc",
        drug="midazolam",
        route="oral",
        measure=Measure.AUC_INF,
        matrix=Matrix.PLASMA,
        verification=Verification.CORROBORATED,
        note=(
            "An oral solution. The one arm Hanke used to build their model rather than to test"
            " it, so it is the least independent of the seven they report."
        ),
    ),
    ObservedArm(
        arm_id="smith_1981_oral_cmax",
        record_key="midazolam_observed.smith_1981_oral_cmax",
        drug="midazolam",
        route="oral",
        measure=Measure.CMAX,
        matrix=Matrix.PLASMA,
        verification=Verification.CORROBORATED,
        note="Oral solution; two independent readings agree, the second adding an SD of 13.8.",
    ),
    ObservedArm(
        arm_id="heizmann_1983_oral_10mg_auc",
        record_key="midazolam_observed.heizmann_1983_oral_10mg_auc",
        drug="midazolam",
        route="oral",
        measure=Measure.AUC_INF,
        matrix=Matrix.PLASMA,
        verification=Verification.PRIMARY_READ,
        note=(
            "A tablet, and the smallest arm anywhere in this set: only four of the six"
            " volunteers took this dose, which the original paper says outright."
        ),
    ),
    ObservedArm(
        arm_id="heizmann_1983_oral_10mg_cmax",
        record_key="midazolam_observed.heizmann_1983_oral_10mg_cmax",
        drug="midazolam",
        route="oral",
        measure=Measure.CMAX,
        matrix=Matrix.PLASMA,
        verification=Verification.PRIMARY_READ,
        note=(
            "Read from the original. Its standard deviation is 38.9 on four subjects, and the"
            " paper says the peak arrives within 15 minutes, which is its first sample."
        ),
    ),
    ObservedArm(
        arm_id="heizmann_1983_oral_20mg_auc",
        record_key="midazolam_observed.heizmann_1983_oral_20mg_auc",
        drug="midazolam",
        route="oral",
        measure=Measure.AUC_INF,
        matrix=Matrix.PLASMA,
        verification=Verification.PRIMARY_READ,
        note=(
            "Two tablets. Read from the original, whose six subject values average 436.5 while"
            " the table prints 437; the printed figure is the one recorded."
        ),
    ),
    ObservedArm(
        arm_id="heizmann_1983_oral_20mg_cmax",
        record_key="midazolam_observed.heizmann_1983_oral_20mg_cmax",
        drug="midazolam",
        route="oral",
        measure=Measure.CMAX,
        matrix=Matrix.PLASMA,
        verification=Verification.PRIMARY_READ,
        note="Read from the original, standard deviation 106 on six subjects.",
    ),
)


def claimable(arms: list[ObservedArm] | tuple[ObservedArm, ...]) -> list[ObservedArm]:
    """The arms whose verification is good enough to stand behind an accuracy figure.

    Anything read once and never confirmed is left out. It is still worth simulating and
    still worth showing; it just does not get to move the number the app claims about itself.
    """
    return [a for a in arms if a.verification in CLAIMABLE]


def load_subject_counts(
    arms: list[ObservedArm] | tuple[ObservedArm, ...],
    bundle: pathlib.Path,
) -> dict[str, int]:
    """How many people each arm measured, from the Evidence KB.

    Worth having beside a fold error: Heizmann's 10 mg tablet arm is four people, and a mean
    of four is not evidence of the same weight as a mean of nineteen.
    """
    records = {r["key"]: r for r in json.loads(bundle.read_text())["records"]}
    return {a.arm_id: int(records[a.record_key]["population"]["n"]) for a in arms}


def load_doses(
    arms: list[ObservedArm] | tuple[ObservedArm, ...],
    bundle: pathlib.Path,
) -> dict[str, pint.Quantity]:
    """Read each arm's absolute dose out of the Evidence KB, with the basis it was set on.

    The dose is part of the observation, not of this manifest: a study gave what it gave. Two
    of these arms dosed by weight, and their milligram figure is that dose at the weight the
    study itself reports, which the KB record states alongside it.
    """
    records = {r["key"]: r for r in json.loads(bundle.read_text())["records"]}
    out: dict[str, pint.Quantity] = {}
    for arm in arms:
        rec = records.get(arm.record_key)
        if rec is None:
            raise KeyError(f"{arm.arm_id}: no KB record {arm.record_key!r} in {bundle.name}")
        out[arm.arm_id] = quantity(float(rec["population"]["dose_mg"]), "mg")
    return out


def load_values(
    arms: list[ObservedArm] | tuple[ObservedArm, ...],
    bundle: pathlib.Path,
) -> dict[str, pint.Quantity]:
    """Read each arm's observed value out of the Evidence KB bundle, with its unit.

    Raises if an arm names a record the bundle does not hold, rather than skipping it: a
    silently shortened dataset is a silently flattered accuracy figure.
    """
    records = {r["key"]: r for r in json.loads(bundle.read_text())["records"]}
    out: dict[str, pint.Quantity] = {}
    for arm in arms:
        rec = records.get(arm.record_key)
        if rec is None:
            raise KeyError(f"{arm.arm_id}: no KB record {arm.record_key!r} in {bundle.name}")
        out[arm.arm_id] = quantity(float(rec["value"]), rec["unit"])
    return out
