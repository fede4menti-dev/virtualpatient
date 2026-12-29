"""The regimen and model structure every compartmental screen sends, and the builder for it.

One builder, not one per screen: the simple-model screen and the effect screen describe the
same thing (a one- or two-compartment model, dosed IV or by mouth), and two copies of that
arithmetic would drift. The screens' own request models keep their own wire shapes and hand
their regimen fields to :class:`RegimenInputs`.

The builder is a frozen dataclass holding JSON, not a closure: a worker process rebuilds the
model from the text, and pickle cannot send a closure (docs/WORKLOG.md M-38).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Literal

import pint
from pydantic import BaseModel, ConfigDict, Field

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
from vp_units.pydantic_types import Dimensionless, Mass, Time, Volume, VolumetricFlow

MAX_DOSES = 200  # literal-ok: request-size limit, not a clinical value


class RegimenInputs(BaseModel):
    """What is given, how often, and how many compartments the drug is spread through."""

    model_config = ConfigDict(extra="forbid")

    route: Literal["iv_bolus", "oral"]
    dose: Mass
    interval: Time
    number_of_doses: Annotated[int, Field(ge=1, le=MAX_DOSES)]
    bioavailability: Dimensionless | None = None
    peripheral_volume: Volume | None = None
    intercompartmental_flow: VolumetricFlow | None = None


@dataclass(frozen=True)
class CompartmentalBuilder:
    """Builds the model and the regimen from sampled parameters, inside a worker process."""

    inputs_json: str

    def __call__(self, p: Mapping[str, pint.Quantity]) -> tuple[LinearPKModel, Regimen]:
        req = RegimenInputs.model_validate_json(self.inputs_json)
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
