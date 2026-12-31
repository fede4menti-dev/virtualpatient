"""Bayesian update of a doctor-screen run with the patient's measured levels (SPEC §8.2).

Only liver intrinsic clearance is updated: it carries all the between-person spread in the
model (A-0027), so it is the only parameter with a prior to update (A-0030). The prior is
the same log-normal the forward simulation samples; the assay error is the laboratory's,
entered by the user. The engine is vp_uncertainty.bayes (MAP, Laplace, SIR).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pint
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from vp_api.demo import DEMO_SOLVER, DEMO_WORKERS
from vp_api.pbpk_demo import PbpkRequest, PbpkRun, interval_h, pbpk_builder
from vp_drug.small_molecule import DrugModel
from vp_patient.reference_body import ReferenceBody
from vp_pk.clearance import unbound_fraction_in_blood, well_stirred_hepatic_clearance
from vp_pk.pbpk import VENOUS, Physiology
from vp_uncertainty import (
    BayesError,
    LogNormal,
    MapResult,
    Measurements,
    ObservationModel,
    ResidualError,
    TdmProblem,
    map_estimate,
    posterior_samples,
    simulate_samples,
    weighted_residuals,
)
from vp_units import Dimension, quantity, quantity_array
from vp_units.pydantic_types import Dimensionless, MassConcentration, Time

MAX_LEVELS = 20  # literal-ok: input cap for the demo form, not clinical
RESIDUAL_FLAG = (
    3  # literal-ok: |weighted residual| above 3 SD is flagged for a look (statistical convention)
)
LOW_ESS_SHARE = 0.1  # literal-ok: flag the full posterior if ESS < 10% of proposals (numerical)
EARLY_AFTER_DOSE_H = 1  # literal-ok: same 1 h as the doctor screen's first headline (W-44, A-0028)


class MeasuredLevel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    time_after_first_dose: Time
    level: MassConcentration


class AssayError(BaseModel):
    """The laboratory's assay error: sigma^2 = sd^2 + (cv · level)^2."""

    model_config = ConfigDict(extra="forbid")

    cv: Dimensionless
    sd: MassConcentration


class TdmInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    levels: list[MeasuredLevel] = Field(min_length=1, max_length=MAX_LEVELS)
    assay_error: AssayError


@dataclass(frozen=True)
class TdmUpdate:
    fit: MapResult
    posterior_run: PbpkRun
    cl_int_before: LogNormal
    # units-ok: a count (importance-sampling effective sample size), no unit
    effective_sample_size: float
    n_proposals: int
    weighted_residuals: pint.Quantity
    warnings: list[str]


def plasma_clearance(drug: DrugModel, phys: Physiology, cl_int: pint.Quantity) -> pint.Quantity:
    """Plasma CL = (B:P) · (CL_H + CL_R,blood) for each CL_int value (1-D, A-0017)."""
    q_h = phys.hepatic_blood_flow()
    fu_b = unbound_fraction_in_blood(drug.fu, drug.blood_plasma_ratio)
    bp = float(drug.blood_plasma_ratio.to("").magnitude)
    k = phys.tissue("kidney").flow().to("L/h").magnitude
    x = float((drug.fu * phys.gfr).to("L/h").magnitude) / bp
    renal_blood = k * x / (k + x)
    values = np.array(
        [
            bp
            * (
                well_stirred_hepatic_clearance(q_h, fu_b, quantity(float(v), "L/h"))
                .to("L/h")
                .magnitude
                + renal_blood
            )
            for v in np.atleast_1d(cl_int.to("L/h").magnitude)
        ]
    )
    return quantity_array(values, "L/h", Dimension.VOLUMETRIC_FLOW)


def _checks(
    levels: Sequence[MeasuredLevel],
    dose_times_h: Sequence[float],
    end_h: float,
    infusion_h: float = 0.0,  # units-ok: hours, 0 for a bolus
) -> list[str]:
    times = [lv.time_after_first_dose.to("h").magnitude for lv in levels]
    if any(lv.level.magnitude <= 0 for lv in levels):
        raise HTTPException(
            422,
            "measured levels must be above zero; a result below the assay limit cannot be "
            "used yet and must not be entered as zero",
        )
    if any(t <= 0 for t in times):
        raise HTTPException(422, "a measured level must be taken after the first dose")
    if any(t > end_h for t in times):
        raise HTTPException(
            422,
            f"a measured level is after the simulated period ({end_h:g} h after the first dose)",
        )
    if len(set(times)) != len(times):
        raise HTTPException(422, "two measured levels have the same time")
    if any(t in dose_times_h for t in times):
        raise HTTPException(
            422,
            "a level is timed exactly at a dose: enter when the sample was actually drawn, "
            "before or after that dose",
        )
    warnings = []
    for t in times:
        since = min(t - d for d in dose_times_h if d < t)
        if infusion_h > 0:
            if since < infusion_h:
                warnings.append(
                    f"The level at {t:g} h was drawn while an infusion was running. Check it "
                    "was taken from the other arm: a sample from the infusion line is not "
                    "the patient's plasma level."
                )
            continue
        if since < EARLY_AFTER_DOSE_H:
            warnings.append(
                f"The level at {t:g} h was drawn {quantity(since, 'h').to('min').magnitude:.0f} "
                "min after a dose. The model "
                "mixes an IV bolus instantly (A-0028), so early levels fit it least well."
            )
    return warnings


ABSORPTION_INCOMPLETE = 0.01  # literal-ok: 1%, the point at which the caveat starts to matter


def _absorption_warnings(
    levels: Sequence["MeasuredLevel"], dose_times: Sequence[float], req: PbpkRequest
) -> list[str]:
    """Say so when a level was drawn before the dose had finished being absorbed.

    Only clearance is fitted; absorption is held at the population median, whose own spread is
    19.1% between people (van Rongen 2015). So any difference in THIS patient's absorption has
    nowhere to go but into the clearance estimate. While the gut still holds drug, the measured
    level is partly an absorption measurement, and a clearance read off it is not trustworthy.

    The fraction still in the gut is exact for this model, so it is reported rather than
    compared against an invented cut-off:

        unabsorbed(t) = (1 / n) . sum over doses already given of exp(-ka . (t - t_i))

    A trough drawn several half-lives later has essentially none of this, which is why the
    usual clinical practice of sampling at a trough is also the right one here.
    """
    if req.route != "oral" or req.oral is None or not dose_times:
        return []
    ka = float(req.oral.absorption_rate.median.to("1/h").magnitude)
    worst = 0.0
    worst_t = 0.0
    for lv in levels:
        t = lv.time_after_first_dose.to("h").magnitude
        given = [d for d in dose_times if d <= t]
        if not given:
            continue
        left = sum(math.exp(-ka * (t - d)) for d in given) / len(dose_times)
        if left > worst:
            worst, worst_t = left, float(t)
    if worst <= ABSORPTION_INCOMPLETE:
        return []
    return [
        f"At {worst_t:g} h, {worst:.0%} of the dose given by then had not yet been absorbed. "
        "Only clearance is fitted here, so absorption is held at its typical value and any "
        "difference in this patient's absorption is pushed into the clearance estimate "
        "instead. Treat this fit as indicative, and prefer a level drawn at a trough "
        "(A-0052)."
    ]


def bayes_update(  # noqa: PLR0913
    tdm: TdmInput,
    pbpk_req: PbpkRequest,
    body: ReferenceBody,
    drug: DrugModel,
    run: PbpkRun,
    *,
    samples: int,
    seed: int,
) -> TdmUpdate:
    """MAP + posterior predictive for the doctor screen. Raises HTTPException on bad input."""
    tau_h = interval_h(pbpk_req)
    dose_times = [tau_h * i for i in range(pbpk_req.number_of_doses)]
    end_h = float(run.grid.to("h").magnitude[-1])
    dur = pbpk_req.infusion_duration
    warnings = _checks(tdm.levels, dose_times, end_h, 0.0 if dur is None else dur.to("h").magnitude)
    warnings.extend(_absorption_warnings(tdm.levels, dose_times, pbpk_req))
    ordered = sorted(tdm.levels, key=lambda lv: lv.time_after_first_dose.to("h").magnitude)
    data = Measurements(
        times=quantity_array(
            np.array([lv.time_after_first_dose.to("h").magnitude for lv in ordered]), "h"
        ),
        values=quantity_array(np.array([lv.level.to("mg/L").magnitude for lv in ordered]), "mg/L"),
    )
    cv = tdm.assay_error.cv.to("dimensionless").magnitude
    if not 0 <= cv < 1:
        raise HTTPException(422, "assay CV must be between 0% and 100%")
    try:
        residual = ResidualError(additive=tdm.assay_error.sd, proportional=tdm.assay_error.cv)
    except ValueError as e:
        raise HTTPException(422, f"assay error: {e}") from e
    prior = pbpk_req.drug.hepatic_intrinsic_clearance
    before = LogNormal(median=prior.median, cv=prior.cv)
    builder = pbpk_builder(pbpk_req, body)
    bp = drug.blood_plasma_ratio
    problem = TdmProblem(
        build=builder,
        priors={"cl_int": before},
        data=data,
        obs=ObservationModel(compartment=VENOUS, factor=(1 / bp).to("dimensionless")),
        residual=residual,
        settings=DEMO_SOLVER,
    )
    try:
        fit = map_estimate(problem)
        post = posterior_samples(problem, fit, n=samples, seed=seed, workers=DEMO_WORKERS)
    except BayesError as e:
        raise HTTPException(422, f"the measured levels could not be used: {e}") from e
    mc = simulate_samples(
        builder, post.columns, run.grid, DEMO_SOLVER, seed=seed, workers=DEMO_WORKERS
    )
    plasma = quantity_array(
        mc.concentrations[VENOUS].to("mg/L").magnitude / float(bp.to("").magnitude),
        "mg/L",
        Dimension.MASS_CONCENTRATION,
        ndim=2,
    )
    post_run = PbpkRun(
        grid=run.grid, last=run.last, tau=run.tau, plasma=plasma, mc=mc, phys=run.phys
    )
    wres = weighted_residuals(fit, data, residual)
    if not fit.starts_agree:
        warnings.append(
            "The optimiser found different answers from different starting points: the "
            "levels may not fit this model. Check times, units and the dosing record."
        )
    for t, w in zip(data.times.to("h").magnitude, wres.magnitude, strict=True):
        if abs(w) > RESIDUAL_FLAG:
            warnings.append(
                f"The level at {t:g} h is {abs(w):.1f} assay SDs from the updated curve: check "
                "its timing, its units and the doses actually given."
            )
    if post.effective_sample_size < LOW_ESS_SHARE * post.n_proposals:
        warnings.append(
            "The full-posterior band rests on few effective samples "
            f"({post.effective_sample_size:.0f} of {post.n_proposals}); treat it as approximate."
        )
    return TdmUpdate(
        fit=fit,
        posterior_run=post_run,
        cl_int_before=before,
        effective_sample_size=post.effective_sample_size,
        n_proposals=post.n_proposals,
        weighted_residuals=wres,
        warnings=warnings,
    )
