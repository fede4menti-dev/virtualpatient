"""Derived physiology preview: POST /api/v1/demo/derive (demo mode only).

Takes body measurements and labs typed into the Patient Builder, stores nothing, holds no
identifiers, and returns each derived value with how it was calculated. Coefficients come from
the draft evidence bundle, so every value is at best grade C until the records are verified.

Each item is one of: ``ok`` (value shown, with its domain verdict and grade), ``blocked``
(outside the equation's validated domain: no number, the reasons instead) or ``missing``
(an input it needs was not given: nothing is imputed).
"""

from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from vp_api import ranges
from vp_core import Grade, GradeReason
from vp_evidence.drafts import DraftBundle, load_bundle
from vp_patient.coefficients import DraftBundleSource
from vp_patient.equations import (
    Derived,
    OutsideValidityError,
    bmi,
    bsa_mosteller,
    egfr_ckd_epi_2021_cr,
    ffm_janmahasatian,
    qtc_fridericia,
)
from vp_reporting import display
from vp_units.pydantic_types import Length, Mass, MassConcentration, MolarConcentration, Time


class DeriveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sex: Literal["female", "male"] | None = None
    age: Time | None = None
    height: Length | None = None
    weight: Mass | None = None
    creatinine: Annotated[MassConcentration | MolarConcentration | None, Field()] = None
    acute_care: bool | None = None
    qt: Time | None = None
    rr: Time | None = None


class RecordUsed(BaseModel):
    key: str
    check: str
    source_locator: str
    citation_doi: str


class DerivedItem(BaseModel):
    key: str
    label: str
    status: Literal["ok", "blocked", "missing"]
    value: str | None = None
    """Formatted value with its unit, e.g. '1.82 m²'. Never a bare number."""
    per: str | None = None
    """Normalisation, e.g. 'per 1.73 m²' for eGFR."""
    grade: Grade | None = None
    grade_reasons: list[GradeReason] = []
    domain: str | None = None
    domain_reasons: list[str] = []
    missing: list[str] = []
    formula: str | None = None
    citation: str | None = None
    inputs: dict[str, str] = {}
    records: list[RecordUsed] = []


class DeriveResponse(BaseModel):
    items: list[DerivedItem]
    bundle_id: str
    bundle_hash: str
    notice: str


def _fmt(d: Derived, unit: str, digits: int) -> str:
    return f"{d.value.to(unit).magnitude:.{digits}f} {unit_label(unit)}"


def unit_label(unit: str) -> str:
    return {"m**2": "m²", "kg/m**2": "kg/m²"}.get(unit, unit)


def _records(bundle: DraftBundle, d: Derived) -> list[RecordUsed]:
    by_id = {r.record_id: r for r in bundle.records}
    out = []
    for ref in d.records:
        r = by_id[ref.record_id]
        out.append(
            RecordUsed(
                key=r.key,
                check=r.check.value,
                source_locator=r.source_locator,
                citation_doi=bundle.source(r.source).identifier,
            )
        )
    return out


def _item(
    key: str,
    label: str,
    needs: dict[str, object],
    compute: Callable[[], tuple[Derived, str, int, str | None]],
    bundle: DraftBundle,
) -> DerivedItem:
    missing = [name for name, v in needs.items() if v is None]
    if missing:
        return DerivedItem(key=key, label=label, status="missing", missing=missing)
    try:
        d, unit, digits, per = compute()
    except OutsideValidityError as e:
        return DerivedItem(
            key=key,
            label=label,
            status="blocked",
            domain=e.verdict.status.value,
            domain_reasons=list(e.verdict.reasons),
        )
    return DerivedItem(
        key=key,
        label=label,
        status="ok",
        value=_fmt(d, unit, digits),
        per=per,
        grade=d.ceiling.grade,
        grade_reasons=list(d.ceiling.reasons),
        domain=d.verdict.status.value,
        domain_reasons=list(d.verdict.reasons),
        formula=d.formula,
        citation=d.citation,
        inputs=d.inputs,
        records=_records(bundle, d),
    )


def router(bundle_path: Path) -> APIRouter:
    bundle = load_bundle(bundle_path)
    src = DraftBundleSource(bundle)
    r = APIRouter(prefix="/api/v1/demo", tags=["demo"])

    @r.post("/derive")
    def derive(req: DeriveRequest) -> DeriveResponse:
        h, w, a, s = req.height, req.weight, req.age, req.sex
        items = [
            _item(
                "bsa",
                "Body-surface area (Mosteller)",
                {"height": h, "weight": w},
                lambda: (bsa_mosteller(h, w, src), "m**2", 2, None),  # type: ignore[arg-type]
                bundle,
            ),
            _bmi_item(req),
            _item(
                "ffm",
                "Lean body weight (fat-free mass, Janmahasatian)",
                {"height": h, "weight": w, "age": a, "sex": s},
                lambda: (ffm_janmahasatian(h, w, a, s, src), "kg", 1, None),  # type: ignore[arg-type]
                bundle,
            ),
            _item(
                "egfr",
                "eGFR (CKD-EPI 2021, creatinine, race-free)",
                {"creatinine": req.creatinine, "age": a, "sex": s, "acute care": req.acute_care},
                lambda: (
                    egfr_ckd_epi_2021_cr(
                        req.creatinine,  # type: ignore[arg-type]
                        a,  # type: ignore[arg-type]
                        s,  # type: ignore[arg-type]
                        src,
                        acute_care=bool(req.acute_care),
                    ),
                    "mL/min",
                    0,
                    "per 1.73 m²",
                ),
                bundle,
            ),
            _item(
                "qtc",
                "QTc (Fridericia)",
                {"QT": req.qt, "RR": req.rr},
                lambda: (qtc_fridericia(req.qt, req.rr, src), "ms", 0, None),  # type: ignore[arg-type]
                bundle,
            ),
        ]
        return DeriveResponse(
            items=items,
            bundle_id=bundle.bundle_id,
            bundle_hash=bundle.hash,
            notice=(
                "Coefficients are unverified drafts: every value is at best grade C until two "
                "people verify the records."
            ),
        )

    return r


def _bmi_item(req: DeriveRequest) -> DerivedItem:
    # Narrowed to locals rather than left on req: the checker cannot see through a dict
    # comprehension, so this used to carry a type: ignore that also hid req.height being
    # printable as the word "None" further down (F-231).
    height, weight = req.height, req.weight
    missing = [n for n, v in (("height", height), ("weight", weight)) if v is None]
    if missing or height is None or weight is None:
        return DerivedItem(key="bmi", label="Body-mass index", status="missing", missing=missing)
    b = bmi(height, weight)
    # The widest BMI the accepted input ranges can produce: the heaviest body this app will
    # take over the shortest it will take. Above it the number cannot have come from values
    # this app checked, and it was being printed as "Exact (definition)" with no flag at all
    # (docs/FAULT_LIST.md F-117).
    w_low, w_high, _w_unit = ranges.ACCEPTED["weight"]
    h_low, _h_high, _h_unit = ranges.ACCEPTED["height"]
    widest = w_high / (h_low / 100.0) ** 2
    narrowest = w_low / (_h_high / 100.0) ** 2
    value = b.to("kg/m**2").magnitude
    outside = not narrowest <= value <= widest
    return DerivedItem(
        key="bmi",
        label="Body-mass index",
        status="ok",
        # The shared formatter, so a thousands separator is there and a trailing zero is not
        # (REQ-099). Raw pint formatting printed "6800000.0 kg/m²".
        value=display.quantity(value, "kg/m**2"),
        domain="outside" if outside else None,
        domain_reasons=(
            [
                "This value cannot come from a height and a weight this app accepts "
                f"({display.span(narrowest, widest, 'kg/m**2')} is the whole range they can "
                "produce), so it is not a measurement of a body. BMI itself is a definition, "
                "so nothing above is wrong with the arithmetic."
            ]
            if outside
            else []
        ),
        formula="BMI = weight / height²",
        citation="Definition (no coefficients)",
        # pint_quantity, not f"{q:~P}": see its docstring. A weight of 70 kg printed as
        # "70.0 kg" here and "70 kg" on the screen beside it (F-231).
        inputs={
            "height": display.pint_quantity(height),
            "weight": display.pint_quantity(weight),
        },
    )
