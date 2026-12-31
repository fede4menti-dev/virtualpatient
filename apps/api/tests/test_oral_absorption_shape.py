"""The oral route's exposure must not depend on the one parameter that is structurally wrong.

Covers: REQ-060, REQ-047

van Rongen 2015 fitted midazolam's absorption rate inside a ONE-TRANSIT-COMPARTMENT model
with Ka forced equal to Ktr. This engine absorbs from a plain first-order depot. The same
number means different things in those two structures, and the knowledge-base record says so
rather than hiding it.

That mismatch would sink the oral validation if exposure depended on it. It does not, because

    AUC(0-inf) = F . dose / CL

holds for any first-order input: absorption rate decides WHEN drug arrives, not HOW MUCH. So
these pin two things. First, that the engine really does behave that way, by running it with
a deliberately wrong absorption rate. Second, that the analytic F the validation endpoint uses
agrees with what the simulation actually produces, so the shortcut cannot drift from the ODE.

What is NOT claimed anywhere: predicted Cmax and Tmax after an oral dose. Those do depend on
the absorption shape, and the second test below measures exactly how much.
"""

import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.clinician import build_engine

from .test_validation_api import KB, demo_settings

CLINICIAN = "/api/v1/demo/clinician/simulate"
DOSE_MG = 10.0  # literal-ok: Smith 1981 and Heizmann 1983 both used a 10 mg oral dose
WRONG_KA_FACTOR = 8.0  # literal-ok: far outside any published estimate, to make the point
AUC_TOLERANCE = 0.02  # literal-ok: 2%, the truncation left by a finite simulation horizon


def _request(route: str) -> dict:
    return {
        "sex": "female",
        "age": {"value": 30, "unit": "year"},
        "creatinine": {"value": 70, "unit": "umol/L"},
        "exclusions": [],
        "confirmed_none": True,
        "drug": "midazolam",
        "route": route,
        "dose": {"value": DOSE_MG, "unit": "mg"},
        "number_of_doses": 1,
    }


def _auc_and_peak(client: TestClient, route: str) -> tuple[float, float, float]:
    """Trapezoidal AUC over the simulated window, the peak, and the time of the peak."""
    body = client.post(CLINICIAN, json=_request(route)).json()
    times = np.array(body["times"], dtype=float)
    mid = np.array(body["plasma"]["p50"], dtype=float)
    return float(np.trapezoid(mid, times)), float(mid.max()), float(times[int(mid.argmax())])


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app(demo_settings(KB)))


@pytest.fixture(scope="module")
def slowed_client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    """A second engine whose only difference is a deliberately wrong absorption rate."""
    out = tmp_path_factory.mktemp("slow-absorption")
    for path in KB.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        if path.name == "drug_midazolam.json":
            bundle = json.loads(text)
            for record in bundle["records"]:
                if record["key"] == "midazolam.oral_absorption_rate":
                    record["value"] = str(float(record["value"]) / WRONG_KA_FACTOR)
            text = json.dumps(bundle)
        (out / path.name).write_text(text, encoding="utf-8")
    return TestClient(create_app(demo_settings(out)))


def test_the_absorption_rate_really_was_changed(slowed_client: TestClient) -> None:
    """Guards the whole file: a fixture that silently changed nothing would make it vacuous."""
    _, _, fast_tmax = _auc_and_peak(TestClient(create_app(demo_settings(KB))), "oral")
    _, _, slow_tmax = _auc_and_peak(slowed_client, "oral")
    assert slow_tmax > fast_tmax, (
        f"slowing absorption {WRONG_KA_FACTOR}-fold did not move Tmax ({fast_tmax} then "
        f"{slow_tmax} h), so the fixture is not doing what it claims"
    )


def test_exposure_does_not_depend_on_the_absorption_rate(
    client: TestClient, slowed_client: TestClient
) -> None:
    """The point of the file: AUC is ka-free, so the structural mismatch cannot reach it.

    If this ever fails, the oral validation in docs/VALIDATION.md section 2.7 stops being
    sound, because its predictions come from F . dose / CL and that identity would no longer
    describe the engine.
    """
    fast, _, _ = _auc_and_peak(client, "oral")
    slow, _, _ = _auc_and_peak(slowed_client, "oral")
    assert slow == pytest.approx(fast, rel=AUC_TOLERANCE), (
        f"AUC moved from {fast:.1f} to {slow:.1f} when only the absorption rate changed. "
        "Exposure must come from bioavailability and clearance alone."
    )


def test_the_peak_does_depend_on_it_which_is_why_cmax_is_not_claimed(
    client: TestClient, slowed_client: TestClient
) -> None:
    """The other half of the same fact, and the reason Cmax stays out of the validation set.

    Slowing absorption leaves exposure alone and lowers the peak. That is not a defect, it is
    what a first-order input does, and it is precisely why a Cmax predicted with an absorption
    rate borrowed from a different absorption structure is not reported as validated.
    """
    _, fast_peak, _ = _auc_and_peak(client, "oral")
    _, slow_peak, _ = _auc_and_peak(slowed_client, "oral")
    assert slow_peak < fast_peak, "a slower input should spread the same exposure over longer"
    moved = fast_peak / slow_peak
    assert moved > 1.0 + AUC_TOLERANCE, (
        "the peak barely moved, so either the absorption model is not doing its job or the "
        "caveat about Cmax is stronger than it needs to be; both are worth looking at"
    )


def test_the_analytic_bioavailability_matches_what_the_simulation_produces(
    client: TestClient,
) -> None:
    """The validation endpoint's shortcut against the engine's own ODE.

    AUC_oral / AUC_iv = F exactly, for a linear model. The endpoint uses that identity to
    predict oral exposure instead of integrating, which is faster and exact; this is what
    stops the identity from being asserted rather than checked.
    """
    from vp_api.validation_api import _reference_bioavailability  # noqa: PLC0415

    oral, _, _ = _auc_and_peak(client, "oral")
    intravenous, _, _ = _auc_and_peak(client, "iv_bolus")
    simulated = oral / intravenous
    clearance = client.post(CLINICIAN, json=_request("iv_bolus")).json()["clearance_check"]
    engine = build_engine(
        KB / "physiology_adult_reference.json",
        KB / "patient_equations.json",
        KB / "drug_midazolam.json",
    )
    analytic = _reference_bioavailability(engine, clearance["predicted_p50"])
    assert simulated == pytest.approx(analytic, rel=AUC_TOLERANCE), (
        f"the simulation gives F = {simulated:.4f} and the endpoint assumes {analytic:.4f}. "
        "One of them is wrong, and the validation screen is reporting the second."
    )
