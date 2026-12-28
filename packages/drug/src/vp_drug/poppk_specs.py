"""Which published population-PK models this app ships, and what each may be used for.

A spec here names the records that build one model (:mod:`vp_drug.population` reads the
numbers) and the covariate ranges outside which it refuses to answer. Shipping a model means
three things are true of its source: the parameters are printed in the paper rather than left
in a figure, the paper states the covariate ranges of the population it was fitted to, and
its licence allows the numbers to be redistributed with attribution.

Drug families that fail one of those tests are listed in ``BLOCKED`` with the reason, so the
screens can say why a drug a clinician expects is not here. Nothing is approximated to get a
drug onto the list (SPEC rule 1).
"""

from collections.abc import Mapping

from vp_drug.population import (
    CategoricalTermSpec,
    Covariate,
    CovariateTermSpec,
    PatientFact,
    PopulationPkSpec,
    ScaledParameterSpec,
    TargetSpec,
    ValidityRange,
)

VANCOMYCIN = PopulationPkSpec(
    drug_id="vancomycin",
    name="Vancomycin",
    routes=("iv_infusion",),
    blocked_routes={
        "oral": (
            "Vancomycin is almost not absorbed from the gut (Wei et al. 2022, Introduction), "
            "so an oral dose does not give the plasma levels this model describes. Oral "
            "vancomycin is given to act inside the gut itself, which this model says nothing "
            "about."
        ),
        "iv_bolus": (
            "The study's doses were infused, with 1 hour taken as the infusion time "
            "(Wei et al. 2022, Methods 2.1). A bolus is outside what it describes."
        ),
        "intraventricular": (
            "The paper mentions intraventricular dosing of 10 to 20 mg every 24 hours but "
            "publishes no pharmacokinetic model for it, and this model has no "
            "cerebrospinal-fluid compartment."
        ),
    },
    clearance=ScaledParameterSpec(
        base_key="vancomycin.cl_typical",
        terms=(
            CovariateTermSpec(
                covariate=Covariate.ESTIMATED_GFR,
                reference_key="vancomycin.cl_egfr_reference",
                exponent_key="vancomycin.cl_egfr_exponent",
            ),
            CovariateTermSpec(
                covariate=Covariate.WEIGHT,
                reference_key="vancomycin.cl_weight_reference",
                exponent_key="vancomycin.cl_weight_exponent",
            ),
        ),
        categorical=(
            CategoricalTermSpec(
                fact=PatientFact.MANNITOL_CO_ADMINISTERED,
                coefficient_key="vancomycin.cl_mannitol_coefficient",
            ),
        ),
    ),
    central_volume=ScaledParameterSpec(base_key="vancomycin.v1_typical"),
    iiv_keys={"clearance": "vancomycin.cl_iiv_cv"},
    validity=(
        ValidityRange(
            covariate=Covariate.AGE,
            minimum_key="vancomycin.age_minimum",
            maximum_key="vancomycin.age_maximum",
        ),
        ValidityRange(
            covariate=Covariate.WEIGHT,
            minimum_key="vancomycin.weight_minimum",
            maximum_key="vancomycin.weight_maximum",
        ),
        ValidityRange(
            covariate=Covariate.ESTIMATED_GFR,
            minimum_key="vancomycin.egfr_minimum",
            maximum_key="vancomycin.egfr_maximum",
        ),
    ),
    targets=(
        TargetSpec(
            target_id="auc24",
            label="AUC over 24 hours",
            metric="auc_24",
            unit="mg*h/L",
            low_key="vancomycin.auc24_target_low",
            high_key="vancomycin.auc24_target_high",
            population=(
                "adults with serious Gram-positive infection; cited by Wei et al. 2022 from "
                "the 2020 consensus guideline, not measured by them"
            ),
        ),
    ),
    population_note=(
        "560 Chinese adults given vancomycin after neurosurgery at one hospital in Beijing, "
        "497 of them postoperative neurosurgical patients, with 895 concentrations, most of "
        "them steady-state troughs. 68.2% had augmented renal clearance and 60.32% were given "
        "mannitol, so this population clears vancomycin faster than most: a typical clearance "
        "of 0.11 L/h/kg against 0.031 to 0.086 L/h/kg reported for other patient groups. "
        "Pregnant women and patients with cystic fibrosis were excluded."
    ),
    model_note=(
        "One compartment with first-order elimination. The volume was NOT estimated from this "
        "study's data: it is fixed at 60.2 L from an earlier model in a similar population, so "
        "a peak this model predicts rests on that other study. The study's own eGFR comes from "
        "a CKD-EPI equation printed with the coefficient 144 for both sexes; this app works "
        "the eGFR out as the paper prints it (A-0046) rather than from the 2021 equation, "
        "because the model's coefficients were fitted to that definition of eGFR."
    ),
    dose_unit="mg",
)

POPPK_SPECS: dict[str, PopulationPkSpec] = {VANCOMYCIN.drug_id: VANCOMYCIN}

BLOCKED: Mapping[str, str] = {
    "vancomycin (other models)": (
        "Two other vancomycin population models were read and left out: a Thai analysis and "
        "one in burns patients. Neither publishes the covariate ranges of its population, so "
        "a model built from them could not say when it is extrapolating."
    ),
    "gentamicin, amikacin, tobramycin": (
        "The aminoglycoside models read are licensed CC BY-NC, which does not allow this "
        "project to redistribute their numbers, and the age function in the one with the "
        "widest population is garbled in the published text."
    ),
    "meropenem, piperacillin-tazobactam": (
        "The models read are licensed CC BY-NC. Their targets are also stated against EUCAST "
        "breakpoints, which are not licensed for redistribution here."
    ),
    "digoxin, theophylline, lithium": (
        "No usable primary source yet: three of the six candidate records fetched were server "
        "error pages rather than articles, so nothing was read."
    ),
}
