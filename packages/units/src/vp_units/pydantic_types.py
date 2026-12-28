"""Pydantic v2 types for dimension-checked quantities.

Wire format is always ``{"value": <number>, "unit": "<unit string>"}``. A bare number is
rejected, never assumed to be in some default unit.
"""

import math
from dataclasses import dataclass
from typing import Annotated, Any

import pint
from pydantic import GetCoreSchemaHandler, GetJsonSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import core_schema

from vp_units.dimensions import Dimension
from vp_units.errors import DimensionError
from vp_units.registry import check_quantity, quantity


def _serialise(q: pint.Quantity) -> dict[str, Any]:
    return {"value": float(q.magnitude), "unit": str(q.units)}


@dataclass(frozen=True)
class QuantityField:
    """Annotation marker: ``Annotated[pint.Quantity, QuantityField(Dimension.MASS)]``."""

    dimension: Dimension

    def _validate(self, v: object) -> pint.Quantity:
        if isinstance(v, dict):
            if set(v) != {"value", "unit"}:
                keys = sorted(str(k) for k in v)
                raise DimensionError(
                    f"quantity object must have exactly the keys 'value' and 'unit', got {keys}"
                )
            # Python's JSON reader accepts the tokens NaN, Infinity and -Infinity, so a request
            # could carry one into the engine, where it became a bare 500 with no field named
            # (docs/FAULT_LIST.md F-114). No measurement is one of those.
            value = v["value"]
            if isinstance(value, float) and not math.isfinite(value):
                raise DimensionError(
                    f"{value} is not a measurable value for a {self.dimension.name} quantity"
                )
            return quantity(value, v["unit"], self.dimension)
        if isinstance(v, bool | int | float | str):
            raise DimensionError(
                f"bare value {v!r} is not allowed for a {self.dimension.name} quantity; "
                "send {'value': ..., 'unit': ...}"
            )
        return check_quantity(v, self.dimension)

    def __get_pydantic_core_schema__(
        self,
        source: Any,  # noqa: ANN401  (pydantic hook signature)
        handler: GetCoreSchemaHandler,
    ) -> core_schema.CoreSchema:
        return core_schema.no_info_plain_validator_function(
            self._validate,
            serialization=core_schema.plain_serializer_function_ser_schema(_serialise),
        )

    def __get_pydantic_json_schema__(
        self, schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        return {
            "type": "object",
            "properties": {"value": {"type": "number"}, "unit": {"type": "string"}},
            "required": ["value", "unit"],
            "additionalProperties": False,
            "description": f"Physical quantity with dimension {self.dimension.value}",
        }


Dimensionless = Annotated[pint.Quantity, QuantityField(Dimension.DIMENSIONLESS)]
Length = Annotated[pint.Quantity, QuantityField(Dimension.LENGTH)]
Area = Annotated[pint.Quantity, QuantityField(Dimension.AREA)]
Mass = Annotated[pint.Quantity, QuantityField(Dimension.MASS)]
Time = Annotated[pint.Quantity, QuantityField(Dimension.TIME)]
Amount = Annotated[pint.Quantity, QuantityField(Dimension.AMOUNT)]
BiologicalActivity = Annotated[pint.Quantity, QuantityField(Dimension.BIOLOGICAL_ACTIVITY)]
Volume = Annotated[pint.Quantity, QuantityField(Dimension.VOLUME)]
MassConcentration = Annotated[pint.Quantity, QuantityField(Dimension.MASS_CONCENTRATION)]
MolarConcentration = Annotated[pint.Quantity, QuantityField(Dimension.MOLAR_CONCENTRATION)]
VolumetricFlow = Annotated[pint.Quantity, QuantityField(Dimension.VOLUMETRIC_FLOW)]
MassRate = Annotated[pint.Quantity, QuantityField(Dimension.MASS_RATE)]
AmountRate = Annotated[pint.Quantity, QuantityField(Dimension.AMOUNT_RATE)]
Rate = Annotated[pint.Quantity, QuantityField(Dimension.RATE)]
MolecularWeight = Annotated[pint.Quantity, QuantityField(Dimension.MOLECULAR_WEIGHT)]
