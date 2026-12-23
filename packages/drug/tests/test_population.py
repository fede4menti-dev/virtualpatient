"""Population-PK models: covariate scaling, refusal outside the study population, sourcing.

The bundle built here is synthetic. Its numbers are arbitrary and must never be read as
pharmacology; the real drug bundles live in kb/drafts.

Covers: REQ-101
"""

import pytest

from vp_drug.population import (
    Covariate,
    CovariateTermSpec,
    OutsidePopulationError,
    PatientCovariates,
    PopulationPkSpec,
    ScaledParameterSpec,
    TargetSpec,
    ValidityRange,
    load_population_model,
)
from vp_drug.small_molecule import DrugModelError
from vp_evidence.drafts import CheckBasis, DraftBundle, DraftRecord, DraftSource
from vp_units import Dimension
from vp_units import quantity as q

SOURCE = DraftSource(
    key="made_up_2020",
    kind="doi",
    identifier="10.0000/made-up",
    title="A made-up population analysis",
    year=2020,
    full_text_access="not a real paper: test fixture",
)

NUMBERS: dict[str, tuple[str, str, Dimension]] = {
    "testdrug.cl_typical": ("4", "L/h", Dimension.VOLUMETRIC_FLOW),
    "testdrug.cl_crcl_reference": ("100", "mL/min", Dimension.VOLUMETRIC_FLOW),
    "testdrug.cl_crcl_exponent": ("0.8", "dimensionless", Dimension.DIMENSIONLESS),
    "testdrug.cl_weight_reference": ("70", "kg", Dimension.MASS),
    "testdrug.cl_weight_exponent": ("0.75", "dimensionless", Dimension.DIMENSIONLESS),
    "testdrug.v1_typical": ("40", "L", Dimension.VOLUME),
    "testdrug.v1_weight_reference": ("70", "kg", Dimension.MASS),
    "testdrug.v1_weight_exponent": ("1", "dimensionless", Dimension.DIMENSIONLESS),
    "testdrug.q_typical": ("6", "L/h", Dimension.VOLUMETRIC_FLOW),
    "testdrug.v2_typical": ("30", "L", Dimension.VOLUME),
    "testdrug.cl_iiv_cv": ("0.3", "dimensionless", Dimension.DIMENSIONLESS),
    "testdrug.weight_minimum": ("40", "kg", Dimension.MASS),
    "testdrug.weight_maximum": ("150", "kg", Dimension.MASS),
    "testdrug.auc_target_low": ("400", "mg*h/L", Dimension.MASS_CONCENTRATION_TIME),
    "testdrug.auc_target_high": ("600", "mg*h/L", Dimension.MASS_CONCENTRATION_TIME),
}


def _record(key: str, value: str, unit: str, dimension: Dimension) -> DraftRecord:
    return DraftRecord(
        key=key,
        entity_type="drug",
        value=value,
        unit=unit,
        dimension=dimension,
        population={"description": "made-up adults"},
        source="made_up_2020",
        source_locator="Table 1 of a paper that does not exist",
        check=CheckBasis.PRIMARY_TEXT,
        dosing_critical=True,
    )


def bundle(skip: str | None = None, **override: tuple[str, str, Dimension]) -> DraftBundle:
    numbers = {**NUMBERS, **override}
    return DraftBundle(
        bundle_id="test_population",
        extracted_by="test fixture",
        extraction_method="manual",
        sources=(SOURCE,),
        records=tuple(_record(k, *v) for k, v in numbers.items() if k != skip),
    )


SPEC = PopulationPkSpec(
    drug_id="testdrug",
    name="Testdrug",
    routes=("iv_infusion",),
    blocked_routes={"oral": "no absorption model"},
    clearance=ScaledParameterSpec(
        base_key="testdrug.cl_typical",
        terms=(
            CovariateTermSpec(
                covariate=Covariate.CREATININE_CLEARANCE,
                reference_key="testdrug.cl_crcl_reference",
                exponent_key="testdrug.cl_crcl_exponent",
            ),
            CovariateTermSpec(
                covariate=Covariate.WEIGHT,
                reference_key="testdrug.cl_weight_reference",
                exponent_key="testdrug.cl_weight_exponent",
            ),
        ),
    ),
    central_volume=ScaledParameterSpec(
        base_key="testdrug.v1_typical",
        terms=(
            CovariateTermSpec(
                covariate=Covariate.WEIGHT,
                reference_key="testdrug.v1_weight_reference",
                exponent_key="testdrug.v1_weight_exponent",
            ),
        ),
    ),
    intercompartmental_clearance=ScaledParameterSpec(base_key="testdrug.q_typical"),
    peripheral_volume=ScaledParameterSpec(base_key="testdrug.v2_typical"),
    iiv_keys={"clearance": "testdrug.cl_iiv_cv"},
    validity=(
        ValidityRange(
            covariate=Covariate.WEIGHT,
            minimum_key="testdrug.weight_minimum",
            maximum_key="testdrug.weight_maximum",
        ),
    ),
    targets=(
        TargetSpec(
            target_id="auc24",
            label="24-hour exposure",
            metric="auc_24",
            unit="mg*h/L",
            low_key="testdrug.auc_target_low",
            high_key="testdrug.auc_target_high",
            population="made-up adults",
        ),
    ),
    population_note="made-up adults",
)

TYPICAL = PatientCovariates(
    weight=q(70, "kg"), creatinine_clearance=q(100, "mL/min"), age=q(50, "year")
)


def test_typical_patient_gets_the_published_typical_values() -> None:
    p = load_population_model(bundle(), SPEC).parameters(TYPICAL)
    assert p.clearance.to("L/h").magnitude == pytest.approx(4.0)
    assert p.central_volume.to("L").magnitude == pytest.approx(40.0)
    assert p.intercompartmental_clearance.to("L/h").magnitude == pytest.approx(6.0)
    assert p.peripheral_volume.to("L").magnitude == pytest.approx(30.0)


def test_covariates_scale_by_the_published_power_model() -> None:
    patient = PatientCovariates(
        weight=q(100, "kg"), creatinine_clearance=q(50, "mL/min"), age=q(50, "year")
    )
    p = load_population_model(bundle(), SPEC).parameters(patient)
    expected_cl = 4.0 * (50 / 100) ** 0.8 * (100 / 70) ** 0.75
    assert p.clearance.to("L/h").magnitude == pytest.approx(expected_cl)
    assert p.central_volume.to("L").magnitude == pytest.approx(40.0 * (100 / 70) ** 1)


def test_a_patient_outside_the_study_weight_range_is_refused() -> None:
    model = load_population_model(bundle(), SPEC)
    heavy = PatientCovariates(
        weight=q(200, "kg"), creatinine_clearance=q(100, "mL/min"), age=q(50, "year")
    )
    with pytest.raises(OutsidePopulationError, match="body weight"):
        model.parameters(heavy)


def test_a_missing_record_names_itself() -> None:
    with pytest.raises(DrugModelError, match=r"testdrug\.cl_crcl_exponent is missing"):
        load_population_model(bundle(skip="testdrug.cl_crcl_exponent"), SPEC)


def test_a_record_in_the_wrong_dimension_is_refused() -> None:
    with pytest.raises(Exception, match=r"dimension|unit|L / hour|mass"):
        load_population_model(bundle(**{"testdrug.cl_typical": ("4", "kg", Dimension.MASS)}), SPEC)


def test_targets_keep_their_source_and_unit() -> None:
    model = load_population_model(bundle(), SPEC)
    (target,) = model.targets
    assert target.low.value.to("mg*h/L").magnitude == pytest.approx(400)
    assert target.high.value.to("mg*h/L").magnitude == pytest.approx(600)
    assert "made-up population analysis" in target.low.source


def test_every_value_used_is_sourced_and_unverified() -> None:
    model = load_population_model(bundle(), SPEC)
    assert len(model.values) == len(NUMBERS)
    assert all(v.source_locator for v in model.values)
    assert not any(v.verified for v in model.values)
    assert model.sources == ("A made-up population analysis (2020), doi:10.0000/made-up",)


def test_the_working_is_shown_in_words() -> None:
    model = load_population_model(bundle(), SPEC)
    text = model.clearance.explain(TYPICAL)
    assert "4" in text
    assert "^0.8" in text


def test_between_subject_variability_is_read_from_the_bundle() -> None:
    model = load_population_model(bundle(), SPEC)
    assert model.variability("clearance").to("dimensionless").magnitude == pytest.approx(0.3)
    assert model.variability("central_volume") is None


def test_a_missing_covariate_is_named_rather_than_guessed() -> None:
    spec = PopulationPkSpec(
        drug_id="testdrug",
        name="Testdrug",
        routes=("iv_infusion",),
        blocked_routes={},
        clearance=ScaledParameterSpec(
            base_key="testdrug.cl_typical",
            terms=(
                CovariateTermSpec(
                    covariate=Covariate.FAT_FREE_MASS,
                    reference_key="testdrug.cl_weight_reference",
                    exponent_key="testdrug.cl_weight_exponent",
                ),
            ),
        ),
        central_volume=ScaledParameterSpec(base_key="testdrug.v1_typical"),
    )
    model = load_population_model(bundle(), spec)
    with pytest.raises(DrugModelError, match="fat-free mass"):
        model.parameters(TYPICAL)
