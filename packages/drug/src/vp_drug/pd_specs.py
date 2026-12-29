"""Which published pharmacodynamic models this app ships, and what each may be used for.

A spec here names the evidence records that build one drug's effect model, the records that
say which patients it was fitted to, and the words a screen must print beside the result.
As with :mod:`vp_drug.poppk_specs`, a model ships only when three things are true of its
source: the parameters are printed in the paper rather than left in a figure or a
supplement that cannot be read, the paper states the covariate ranges of its population,
and its licence allows the numbers to be redistributed with attribution.

Candidates that fail one of those tests are in ``BLOCKED`` with the reason, so a screen can
say why a drug a reader expects is not here rather than going quiet. Nothing is
approximated to get a drug onto the list (SPEC rule 1).

This module names record keys and ranges; it does no arithmetic and builds no model, so it
stays below the pharmacodynamics layer it describes (docs/ARCHITECTURE.md §2.1).
"""

from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict

from vp_drug.population import Covariate, ValidityRange


class TwoCompartmentRateKeys(BaseModel):
    """The records of a two-compartment model written with rate constants, not clearances.

    Papers write this model both ways. When the paper prints Kcp and Kpc, those are what the
    records hold: the intercompartmental clearance Q = Kcp x Vc is worked out where the model
    is built, in the open, rather than stored as a number no table contains.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    clearance_key: str
    central_volume_key: str
    peripheral_volume_key: str
    central_to_peripheral_key: str
    peripheral_to_central_key: str
    clearance_cv_key: str | None = None
    central_volume_cv_key: str | None = None


class IndirectResponseKeys(BaseModel):
    """The records of one Dayneka/Garg/Jusko indirect response model."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    #: Which of the four the paper fitted, in this project's own words.
    kind: Literal["inhibit_production", "inhibit_loss", "stimulate_production", "stimulate_loss"]
    baseline_key: str
    loss_rate_key: str
    half_effect_key: str
    max_effect_key: str
    hill_key: str
    baseline_cv_key: str | None = None
    #: What the response is, in the reader's words, and the unit the records carry.
    response_label: str
    response_unit: str


class PublishedPdSpec(BaseModel):
    """One published PK/PD model, named by the records that build it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    model_id: str
    name: str
    #: Routes the fitted data covers. A route not listed is refused, with ``blocked_routes``.
    routes: tuple[str, ...]
    blocked_routes: Mapping[str, str]
    dose_unit: str
    pk: TwoCompartmentRateKeys
    pd: IndirectResponseKeys
    validity: tuple[ValidityRange, ...]
    population_note: str
    model_note: str


MEPOLIZUMAB_EOSINOPHILS = PublishedPdSpec(
    model_id="mepolizumab_eosinophils",
    name="Mepolizumab, blood eosinophil count",
    routes=("iv_bolus",),
    blocked_routes={
        "subcutaneous": (
            "The study did give mepolizumab under the skin, and found the same effect model "
            "fitted both routes, but its subcutaneous clearance and volume are printed as "
            "CL/F and Vc/F: the real clearance divided by a bioavailability the study did not "
            "measure. It says only that it assumed 'an a priori value of 75% for the SC route "
            "absolute bioavailability' when converting doses, which is an assumption rather "
            "than a result. Running the subcutaneous route here would mean picking a "
            "bioavailability, so it is refused."
        ),
        "oral": (
            "Mepolizumab is an antibody. The study gave it into a vein or under the skin and "
            "says nothing about swallowing it, which would digest it."
        ),
        "iv_infusion": (
            "The intravenous arm of the study is modelled from its own data, but the paper "
            "does not print an infusion duration for it, so an infusion cannot be reproduced "
            "as the study gave it. A bolus into the central compartment is what the two "
            "compartment model describes."
        ),
    },
    dose_unit="mg",
    pk=TwoCompartmentRateKeys(
        clearance_key="mepolizumab.cl_iv",
        central_volume_key="mepolizumab.vc_iv",
        peripheral_volume_key="mepolizumab.vp_iv",
        central_to_peripheral_key="mepolizumab.kcp_iv",
        peripheral_to_central_key="mepolizumab.kpc_iv",
        clearance_cv_key="mepolizumab.cl_iv_bsv",
        central_volume_cv_key="mepolizumab.vc_iv_bsv",
    ),
    pd=IndirectResponseKeys(
        kind="inhibit_production",
        baseline_key="mepolizumab.pd_baseline",
        loss_rate_key="mepolizumab.pd_kout",
        half_effect_key="mepolizumab.pd_ic50",
        max_effect_key="mepolizumab.pd_imax",
        hill_key="mepolizumab.pd_hill",
        baseline_cv_key="mepolizumab.pd_baseline_bsv",
        response_label="Blood eosinophil count",
        response_unit="1/nL",
    ),
    validity=(
        ValidityRange(
            covariate=Covariate.AGE,
            minimum_key="mepolizumab.population_age_low",
            maximum_key="mepolizumab.population_age_high",
        ),
        ValidityRange(
            covariate=Covariate.WEIGHT,
            minimum_key="mepolizumab.population_weight_low",
            maximum_key="mepolizumab.population_weight_high",
        ),
    ),
    population_note=(
        "70 adults with mild asthma and raised blood eosinophils, 18 to 63 years old and 42.0 "
        "to 160.0 kg, 94% of them White, given 12.5, 125 or 250 mg under the skin or 75 mg "
        "into a vein every 4 weeks for three doses. Everyone was an adult, so the model says "
        "nothing about children. Their baseline counts ran from 0.15 to 2.42 per nanolitre, "
        "which is above the usual range: this is what mepolizumab does to a raised count, not "
        "to a normal one. Weight was looked at as a covariate and not kept, so the model "
        "predicts the same for a 42 kg and a 160 kg adult, which is a limit of the study and "
        "not a finding that weight does not matter."
    ),
    model_note=(
        "Blood eosinophils are made at a steady rate and lost at a rate proportional to how "
        "many there are; mepolizumab blocks part of the making, which is model I of Dayneka, "
        "Garg and Jusko. The paper fixed the Hill slope to 1, so the effect is a plain Emax "
        "curve. The peripheral volume is the authors' own post-hoc derivation from the rate "
        "constants rather than a fitted number, and carries no interval. The governing "
        "equation itself is published only as an image in the supplemental material, so where "
        "the maximum effect sits is read off the paper's own definitions rather than quoted "
        "(A-0048)."
    ),
)

PD_SPECS: dict[str, PublishedPdSpec] = {MEPOLIZUMAB_EOSINOPHILS.model_id: MEPOLIZUMAB_EOSINOPHILS}

BLOCKED: Mapping[str, str] = {
    "propofol, remimazolam, ciprofol (depth of anaesthesia)": (
        "Three open-licensed BIS models were read and all three are outside what this engine "
        "can reproduce. The propofol model needs a two-compartment effect site (a central and "
        "a peripheral biophase), and its own paper says the single effect compartment fitted "
        "significantly worse; it also fixed both the baseline and the maximum effect to 100 "
        "rather than estimating them, so shipping it would assert that propofol can drive the "
        "index to zero. Ciprofol and remimazolam are both three-compartment models, and the "
        "remimazolam one adds a transit compartment for its metabolite."
    ),
    "warfarin (clotting factors, INR)": (
        "The best-licensed warfarin model fits the structure exactly: one compartment, "
        "first-order absorption, and inhibition of clotting-factor production. It is blocked "
        "on one unresolved ambiguity. Only S-warfarin is modelled, but the paper's equation "
        "writes 'Dose' without saying whether that is the racemic dose a patient swallows or "
        "the S-enantiomer half of it, and the two differ by a factor of two in every "
        "concentration the model predicts. Nothing in the paper settles it, and filling it in "
        "from another paper or from memory is exactly what this project does not do."
    ),
    "depemokimab (blood eosinophils)": (
        "Same structure and a better-measured population than the mepolizumab model, and "
        "licensed CC BY 4.0, but every parameter is in the supplementary tables rather than "
        "the article, and the governing equation is a figure image. The supplement has not "
        "been read against the article, so the numbers are not yet verified."
    ),
    "erythropoiesis and neutrophil models (peginesatide, darbepoetin, pegfilgrastim)": (
        "Every model read uses a chain of lifespan or transit compartments for cell ageing, "
        "and two add a feedback loop. The engine has the four indirect response models, not "
        "transit chains, so these cannot be reproduced rather than approximated."
    ),
    "rivaroxaban, edoxaban (anti-Xa activity)": (
        "The rivaroxaban model's effect is a linear slope with a shape factor, not an Emax "
        "curve: its authors tried Emax and rejected it. The edoxaban model is licensed "
        "CC BY-NC-ND, which does not allow this project to redistribute its numbers."
    ),
    "benralizumab (blood eosinophils)": (
        "Licensed CC BY-NC, which does not allow redistribution here, and its effect model is "
        "a transit chain over cell age rather than one of the four indirect response models."
    ),
    "rituximab (CD19+ lymphocytes)": (
        "The loss rate's bootstrap interval runs from 0.026 to 20.3 per day, a factor of 800, "
        "so it is not an estimate. The paper also states no age or weight range for its 14 "
        "patients, so a model built from it could not say when it is extrapolating."
    ),
    "bempedoic acid, dapagliflozin, empagliflozin, sodium nitroprusside": (
        "One needs a transit absorption compartment; two publish the equations that place the "
        "drug effect only as figure images; and the nitroprusside model's disease-progression "
        "slope is printed as '12.3 mm Hg' with no time unit, which cannot be implemented "
        "without guessing whether it is per minute or per hour."
    ),
}
