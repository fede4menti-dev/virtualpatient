"""Demo simulation endpoint: shows the real engine and Monte Carlo on user-entered numbers.

Safety rules for this endpoint:
* Off unless VP_DEMO_MODE=1. Never enable it in a clinical deployment.
* Takes abstract model parameters typed by the user, never patient data.
* Every response is grade D with reason codes saying the numbers are not from the evidence
  base and no validated model is involved (SPEC rules 1 to 3).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Literal

import numpy as np
import pint
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from vp_api import messages
from vp_audit.sim_snapshot import SolverMethod, SolverSettings
from vp_core import Grade, GradeReason
from vp_pk import (
    Bolus,
    Compartment,
    Depot,
    DepotDose,
    Elimination,
    Exchange,
    LinearPKModel,
    Regimen,
)
from vp_pk.nca import AucMethod, auc
from vp_uncertainty import LogNormal, PkOutput, SobolDesign, run_monte_carlo, sobol_indices
from vp_uncertainty.monte_carlo import ModelBuilder
from vp_units import quantity, quantity_array
from vp_units.pydantic_types import (
    Dimensionless,
    Mass,
    MassConcentration,
    Rate,
    Time,
    Volume,
    VolumetricFlow,
)

MAX_SAMPLES = 2000  # literal-ok: request-size limit, not a clinical value
MAX_DOSES = 200  # literal-ok: request-size limit
OUTPUT_POINTS = 241  # literal-ok: plot resolution
WINDOW_POINTS = 121  # literal-ok: evaluation resolution over the last dosing interval
MIN_WINDOW_POINTS = 2  # literal-ok: need two points in the last dosing interval
# Monte Carlo spread from parameter CVs dwarfs solver error at rtol 1e-6 (worst 2.7e-6 relative
# for LSODA in the 2026-12-10 campaign, VALIDATION.md), so the demo uses it for speed.
DEMO_WORKERS = 4  # literal-ok: process count, not a clinical value
SENSITIVITY_N = 128  # literal-ok: Sobol rows per matrix (power of two), cost N·(d + 2) runs
SENSITIVITY_BOOTSTRAP = 200  # literal-ok: bootstrap resamples for the index intervals
LABELS = {"clearance": "Clearance", "volume": "Central volume", "ka": "Absorption rate (ka)"}
DEMO_SOLVER = SolverSettings(method=SolverMethod.LSODA, rtol=1e-6, atol=1e-8, solver_units="mg_L_h")


class Uncertain(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cv: Dimensionless


class UncertainVolume(Uncertain):
    median: Volume


class UncertainFlow(Uncertain):
    median: VolumetricFlow


class UncertainRate(Uncertain):
    median: Rate


class DemoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: Literal["iv_bolus", "oral"]
    dose: Mass
    interval: Time
    number_of_doses: Annotated[int, Field(ge=1, le=MAX_DOSES)]
    clearance: UncertainFlow
    volume: UncertainVolume
    absorption_rate: UncertainRate | None = None
    bioavailability: Dimensionless | None = None
    peripheral_volume: Volume | None = None
    intercompartmental_flow: VolumetricFlow | None = None
    target_lower: MassConcentration
    target_upper: MassConcentration
    horizon: Time
    samples: Annotated[int, Field(ge=50, le=MAX_SAMPLES)]
    seed: int


class Band(BaseModel):
    """Percentile curves on the JSON wire. The unit travels in ``unit``, never implied."""

    unit: Literal["mg/L"]
    # units-ok: JSON wire boundary, unit given in Band.unit
    p05: list[float]
    # units-ok: JSON wire boundary, unit given in Band.unit
    p50: list[float]
    # units-ok: JSON wire boundary, unit given in Band.unit
    p95: list[float]


class SensitivityItem(BaseModel):
    parameter: str
    # units-ok: dimensionless Sobol indices (fractions of output variance) on the JSON wire
    first_order: float
    # units-ok: dimensionless, bootstrap interval of first_order
    first_order_ci: tuple[float, float]
    # units-ok: dimensionless Sobol total index
    total: float
    # units-ok: dimensionless, bootstrap interval of total
    total_ci: tuple[float, float]


class Sensitivity(BaseModel):
    """Which uncertain parameters drive the spread of exposure (Sobol indices, SPEC §9)."""

    metric: str
    method: str
    rows_per_matrix: int
    evaluations: int
    items: list[SensitivityItem]


class DemoResponse(BaseModel):
    times_unit: Literal["h"]
    # units-ok: JSON wire boundary, unit given in times_unit
    times: list[float]
    concentration: Band
    # units-ok: JSON wire boundary, same unit as the band (mg/L)
    band_precision: float
    probability_in_window: str
    # units-ok: dimensionless fraction 0 to 1 on the JSON wire
    probability_in_window_value: float
    # units-ok: dimensionless fractions 0 to 1 on the JSON wire
    probability_ci: tuple[float, float]
    window_definition: str
    grade: Grade
    grade_reasons: list[GradeReason]
    samples: int
    seed: int
    solver: str
    # units-ok: dimensionless, relative to the peak amount in the body
    worst_numerical_error: float
    sensitivity: Sensitivity | None
    sensitivity_note: str | None


@dataclass(frozen=True)
class _DemoBuilder:
    """Picklable model builder: worker processes rebuild the request from its JSON.

    A closure cannot cross a process boundary (pickle needs an importable name), so the
    request travels as plain JSON text and is re-validated in the worker.
    """

    request_json: str

    def __call__(self, p: Mapping[str, pint.Quantity]) -> tuple[LinearPKModel, Regimen]:
        req = DemoRequest.model_validate_json(self.request_json)
        comps = [Compartment(name="central", volume=p["volume"])]
        exch: list[Exchange] = []
        if req.peripheral_volume is not None and req.intercompartmental_flow is not None:
            comps.append(Compartment(name="peripheral", volume=req.peripheral_volume))
            exch.append(Exchange(a="central", b="peripheral", flow=req.intercompartmental_flow))
        depots: list[Depot] = []
        if req.route == "oral":
            depots.append(Depot(name="gut", target="central", ka=p["ka"]))
        model = LinearPKModel(
            compartments=tuple(comps),
            eliminations=(Elimination(compartment="central", clearance=p["clearance"]),),
            exchanges=tuple(exch),
            depots=tuple(depots),
        )
        doses: list[Bolus | DepotDose] = []
        for i in range(req.number_of_doses):
            t = req.interval * i
            if req.route == "oral":
                if req.bioavailability is None:
                    raise ValueError("oral route needs bioavailability")
                doses.append(
                    DepotDose(
                        time=t, amount=req.dose, depot="gut", bioavailability=req.bioavailability
                    )
                )
            else:
                doses.append(Bolus(time=t, amount=req.dose, compartment="central"))
        return model, Regimen(doses=tuple(doses))


def _build(req: DemoRequest) -> ModelBuilder:
    return _DemoBuilder(request_json=req.model_dump_json())


@dataclass(frozen=True)
class _WindowAuc:
    """AUC over the last dosing interval (linear-up / log-down), the sensitivity metric."""

    start: pint.Quantity
    end: pint.Quantity

    def __call__(self, t: pint.Quantity, c: pint.Quantity) -> pint.Quantity:
        th = t.to("h").magnitude
        keep = (th >= self.start.to("h").magnitude) & (th <= self.end.to("h").magnitude)
        return auc(
            quantity_array(th[keep], "h"),
            quantity_array(c.to("mg/L").magnitude[keep], "mg/L"),
            AucMethod.LINEAR_UP_LOG_DOWN,
        )


def _sensitivity(
    req: DemoRequest, dists: Mapping[str, LogNormal], times: pint.Quantity, window: _WindowAuc
) -> tuple[Sensitivity | None, str | None]:
    out = PkOutput(
        build=_build(req),
        times=times,
        settings=DEMO_SOLVER,
        compartment="central",
        metric=window,
        workers=DEMO_WORKERS,
    )
    design = SobolDesign(
        n=SENSITIVITY_N,
        seed=req.seed,
        bootstrap=SENSITIVITY_BOOTSTRAP,
        confidence=quantity(0.95, "dimensionless"),  # literal-ok: CI level
    )
    try:
        r = sobol_indices(out, dists, design)
    except (ArithmeticError, ValueError) as e:
        return None, f"sensitivity analysis could not run: {e}"
    items = [
        SensitivityItem(
            parameter=LABELS.get(s.parameter, s.parameter),
            first_order=float(s.first_order.estimate.magnitude),
            first_order_ci=(
                float(s.first_order.lower.magnitude),
                float(s.first_order.upper.magnitude),
            ),
            total=float(s.total.estimate.magnitude),
            total_ci=(float(s.total.lower.magnitude), float(s.total.upper.magnitude)),
        )
        for s in r.ranked()
    ]
    return (
        Sensitivity(
            metric="AUC over the last dosing interval (linear-up / log-down trapezoid)",
            method=(
                "Sobol indices: Saltelli 2010 design and first-order estimator, Jansen 1999 "
                "total-order estimator, 95% bootstrap intervals"
            ),
            rows_per_matrix=SENSITIVITY_N,
            evaluations=r.evaluations,
            items=items,
        ),
        None,
    )


def router() -> APIRouter:
    r = APIRouter(prefix="/api/v1/demo", tags=["demo"])

    @r.post("/simulate")
    def simulate_demo(req: DemoRequest) -> DemoResponse:
        if req.route == "oral" and (req.absorption_rate is None or req.bioavailability is None):
            raise HTTPException(422, "oral route needs absorption_rate and bioavailability")
        if (req.peripheral_volume is None) != (req.intercompartmental_flow is None):
            raise HTTPException(422, "peripheral_volume and intercompartmental_flow go together")
        if req.target_lower.to("mg/L").magnitude >= req.target_upper.to("mg/L").magnitude:
            raise HTTPException(422, "target_lower must be below target_upper")
        dists = {
            "clearance": LogNormal(median=req.clearance.median, cv=req.clearance.cv),
            "volume": LogNormal(median=req.volume.median, cv=req.volume.cv),
        }
        if req.route == "oral" and req.absorption_rate is not None:
            dists["ka"] = LogNormal(median=req.absorption_rate.median, cv=req.absorption_rate.cv)
        end = float(req.horizon.to("h").magnitude)
        tau = float(req.interval.to("h").magnitude)
        last_start = tau * (req.number_of_doses - 1)
        if last_start + tau > end:
            raise HTTPException(422, "horizon must reach the end of the last dosing interval")
        # Plot grid plus every dose time plus a fine grid over the last interval, so the window
        # check sees the true IV peak and trough whatever the plot length (M-12).
        dose_times = tau * np.arange(req.number_of_doses)
        grid = np.unique(
            np.concatenate(
                [
                    np.linspace(0.0, end, OUTPUT_POINTS),
                    dose_times,
                    np.linspace(last_start, last_start + tau, WINDOW_POINTS),
                ]
            )
        )
        times = quantity_array(grid, "h")
        try:
            mc = run_monte_carlo(
                _build(req),
                dists,
                times,
                DEMO_SOLVER,
                n=req.samples,
                seed=req.seed,
                workers=DEMO_WORKERS,
            )
        except (ArithmeticError, ValueError) as e:
            raise HTTPException(422, messages.plain(f"simulation failed: {e}")) from e
        bands = mc.percentiles("central", [5, 50, 95])
        c = mc.concentrations["central"].to("mg/L").magnitude
        t = times.magnitude
        # Judge the last dosing interval only: after it the drug simply washes out, and
        # counting that tail would mark every patient as leaving the window (M-12).
        window = (t >= last_start) & (t <= last_start + tau)
        if window.sum() < MIN_WINDOW_POINTS:
            raise HTTPException(422, "the last dosing interval is too short")
        lo = req.target_lower.to("mg/L").magnitude
        hi = req.target_upper.to("mg/L").magnitude
        seg = c[:, window]
        inside = (seg.max(axis=1) <= hi) & (seg.min(axis=1) >= lo)
        sens, sens_note = _sensitivity(
            req,
            dists,
            times,
            _WindowAuc(quantity(last_start, "h"), quantity(last_start + tau, "h")),
        )
        prob = mc.probability(
            inside.tolist(), quantity(0.95, "dimensionless")
        )  # literal-ok: CI level
        return DemoResponse(
            times_unit="h",
            times=t.tolist(),
            concentration=Band(
                unit="mg/L",
                p05=bands[5].magnitude.tolist(),
                p50=bands[50].magnitude.tolist(),
                p95=bands[95].magnitude.tolist(),
            ),
            band_precision=float(mc.band_precision("central", 95).magnitude.max()),
            probability_in_window=prob.as_percent(),
            probability_in_window_value=float(prob.estimate.magnitude),
            probability_ci=(float(prob.lower.magnitude), float(prob.upper.magnitude)),
            window_definition=(
                "share of simulated patients whose concentration stays between the lower and "
                "upper target for the whole of the last dosing interval (checked at every dose "
                f"time and at {WINDOW_POINTS} evenly spaced points across that interval)"
            ),
            grade=Grade.D,
            grade_reasons=[
                GradeReason(
                    code="DEMO_USER_PARAMETERS",
                    message="parameters typed by the user, not from the evidence base",
                ),
                GradeReason(
                    code="MODEL_NOT_VALIDATED", message="no validated drug model is involved"
                ),
            ],
            samples=mc.n,
            seed=mc.seed,
            solver=f"{DEMO_SOLVER.method.value} rtol={DEMO_SOLVER.rtol} atol={DEMO_SOLVER.atol}",
            worst_numerical_error=float(mc.worst_numerical_error.magnitude),
            sensitivity=sens,
            sensitivity_note=sens_note,
        )

    return r
