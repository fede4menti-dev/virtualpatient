"""Interactions (expert) screen: dynamic enzyme interaction on the doctor-screen victim.

Covers: REQ-042, REQ-097, REQ-003, REQ-004

SPEC §8.3, Phase 2. The other medicine's numbers are arbitrary test inputs, not clinical. What is
checked is what the mathematics guarantees whatever the inputs:

* with one medicine and one enzyme, the run gives the same AUC ratios as the single-pair engine
  it replaced (values stored 2026-12-13 before the change; bit-identical then);
* with an inhibitor only, every patient's AUC ratio is above 1 and the median is at most the
  static ratio at the inhibitor's peak (the concentration never exceeds its peak, and the
  enzyme never falls below its steady state at that peak);
* several medicines: reversible inhibitors add as [I]/Ki, so two medicines with the same
  pharmacokinetics at half the dose give the same answer as one at the full dose (linear
  pharmacokinetics); with inhibitors only, all together is at least each one alone at every
  percentile; a medicine with no effect gives 1 on its own;
* an inducer gives a ratio below 1;
* a perpetrator with a negligible effect gives a ratio of 1 for EVERY simulated patient, which
  only holds if the two runs are paired (same patient with and without);
* every result is grade D and every unsupported case is refused.
"""

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.interaction import exposure_with_tail
from vp_api.settings import Settings
from vp_routes import ROUTES

DRAFTS = Path(__file__).resolve().parents[3] / "kb" / "drafts"
URL = "/api/v1/demo/clinician/interaction"
CLIENT = TestClient(
    create_app(
        Settings(
            oidc_issuer="i",
            oidc_audience="a",
            oidc_jwks_url="http://x/jwks",
            demo_mode=True,
            draft_bundle=str(DRAFTS / "patient_equations.json"),
            physiology_bundle=str(DRAFTS / "physiology_adult_reference.json"),
            drug_bundle=str(DRAFTS / "drug_midazolam.json"),
        ),
        resolve_key=lambda _t: None,  # type: ignore[arg-type,return-value]
    )
)


def q(v: float, u: str) -> dict[str, object]:
    return {"value": v, "unit": u}


def victim(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "sex": "female",
        "age": q(45, "year"),
        "creatinine": q(70, "umol/L"),
        "exclusions": [],
        "confirmed_none": True,
        "drug": "midazolam",
        "route": "iv_bolus",
        "dose": q(2, "mg"),
        "number_of_doses": 1,
    }
    body.update(over)
    return body


MECHANISMS = ("ki", "kinact", "ki_inact", "emax", "ec50")


def perpetrator(enzyme: str = "CYP3A", **over: Any) -> dict[str, Any]:
    """An other medicine. Mechanism keywords (ki, kinact, ...) go into its one effect."""
    effect: dict[str, Any] = {"enzyme": enzyme}
    effect.update({k: over.pop(k) for k in MECHANISMS if k in over})
    body: dict[str, Any] = {
        "name": "Example medicine",
        "start": q(0, "h"),
        "effects": [effect],
        "dose": q(200, "mg"),
        "number_of_doses": 10,
        "interval": q(12, "h"),
        "clearance_over_f": q(10, "L/h"),
        "volume_over_f": q(100, "L"),
        "absorption_rate": q(1, "1/h"),
        "fu": q(0.1, "dimensionless"),
    }
    body.update(over)
    return body


def enzyme(name: str = "CYP3A", fm: float = 0.9) -> dict[str, Any]:
    return {"name": name, "kdeg": q(0.03, "1/h"), "fm": q(fm, "dimensionless")}


def request(perp: dict[str, Any], **over: Any) -> dict[str, Any]:
    """One other medicine; ``enzyme=`` replaces the one enzyme, ``medicines=`` the list."""
    body: dict[str, Any] = {
        "victim": victim(),
        "victim_start": q(96, "h"),
        "medicines": [perp],
        "enzymes": [enzyme()],
    }
    if "enzyme" in over:
        body["enzymes"] = [over.pop("enzyme")]
    body.update(over)
    return body


INHIBITOR = perpetrator(ki=q(0.01, "mg/L"), kinact=q(1, "1/h"), ki_inact=q(0.05, "mg/L"))


@pytest.fixture(scope="module")
def inhibited() -> dict[str, Any]:
    r = CLIENT.post(URL, json=request(INHIBITOR))
    assert r.status_code == 200, r.text
    return dict(r.json())


def test_inhibitor_raises_exposure_up_to_the_static_peak_value(inhibited: dict[str, Any]) -> None:
    ratio, static = inhibited["auc_ratio"], inhibited["static_check"]
    assert 1 < ratio["p05"] <= ratio["p50"] <= ratio["p95"]
    assert ratio["p50"] <= static["ratio_at_peak"]
    assert static["same_direction"] is True
    assert 0 < static["activity_at_peak"]["CYP3A"] < 1


# AUC ratio quantiles from the single-pair engine before it was generalised (stored 2026-12-13,
# and reproduced bit for bit by the new engine on that day). Seeded Monte Carlo, so a change
# beyond solver round-off means the single-medicine answer moved.
STORED = {
    "inhibitor": (4.337989619175986, 5.698986189235116, 6.045882709560964),
    "inducer": (0.9117042136070869, 0.9269018022910354, 0.9505294446728877),
}


def test_one_medicine_gives_the_answer_of_the_single_pair_engine(
    inhibited: dict[str, Any],
) -> None:
    got = tuple(inhibited["auc_ratio"][k] for k in ("p05", "p50", "p95"))
    assert got == pytest.approx(STORED["inhibitor"], rel=1e-6)
    alone = inhibited["medicines"][0]["alone"]
    assert tuple(alone[k] for k in ("p05", "p50", "p95")) == got
    assert inhibited["medicines"][0]["static_alone"] == inhibited["static_check"]["ratio_at_peak"]
    assert inhibited["combination_note"] is None


def test_the_window_holds_the_exposure_of_a_slow_patient(inhibited: dict[str, Any]) -> None:
    # Found 2026-12-11: a fixed 24 h window cut the median ratio from about 6 to 4.4.
    assert not any("window holds only" in w for w in inhibited["warnings"])
    assert inhibited["times"][-1] > inhibited["victim_start"] + 24  # literal-ok: old window


def test_with_the_inhibitor_the_victim_level_is_never_lower(inhibited: dict[str, Any]) -> None:
    times, start = inhibited["times"], inhibited["victim_start"]
    without, with_ = inhibited["without"]["p50"], inhibited["with_interaction"]["p50"]
    after = [i for i, t in enumerate(times) if t > start]
    assert all(with_[i] >= without[i] * (1 - 1e-6) for i in after)


def test_curves_line_up_and_activity_stays_in_range(inhibited: dict[str, Any]) -> None:
    n = len(inhibited["times"])
    for key in ("without", "with_interaction"):
        assert len(inhibited[key]["p50"]) == n
    assert len(inhibited["medicines"][0]["unbound"]) == n
    (curve,) = inhibited["enzymes"]
    assert all(0 < a <= 1 + 1e-9 for a in curve["activity"])
    assert curve["activity"][0] == pytest.approx(1)


def test_result_is_grade_d_with_every_reason(inhibited: dict[str, Any]) -> None:
    assert inhibited["grade"] == "D"
    codes = {r["code"] for r in inhibited["grade_reasons"]}
    assert {"PERPETRATOR_TYPED", "FM_TYPED", "DRUG_MODEL_UNVERIFIED"} <= codes
    assert "INTERACTION_NOT_VALIDATED" in codes
    assert {"A-0031", "A-0032", "A-0033", "A-0042"} <= set(inhibited["assumptions"])
    assert inhibited["samples"] >= 1000  # literal-ok: SPEC §9 minimum runs


def test_still_changing_enzyme_is_flagged(inhibited: dict[str, Any]) -> None:
    # kdeg 0.03 /h is a half-life of about 23 h, so 96 h is not long enough to settle.
    assert any("still changing" in w for w in inhibited["warnings"])


def test_negligible_effect_gives_one_for_every_paired_patient() -> None:
    weak = perpetrator(ki=q(1e9, "mg/L"))
    r = CLIENT.post(URL, json=request(weak))
    assert r.status_code == 200, r.text
    ratio = r.json()["auc_ratio"]
    for k in ("p05", "p50", "p95"):
        assert ratio[k] == pytest.approx(1, abs=1e-6)


def test_inducer_lowers_exposure() -> None:
    inducer = perpetrator(emax=q(5, "dimensionless"), ec50=q(0.05, "mg/L"))
    r = CLIENT.post(URL, json=request(inducer, victim_start=q(240, "h")))
    assert r.status_code == 200, r.text
    j = r.json()
    got = tuple(j["auc_ratio"][k] for k in ("p05", "p50", "p95"))
    assert got == pytest.approx(STORED["inducer"], rel=1e-6)
    assert j["auc_ratio"]["p95"] < 1
    assert j["static_check"]["ratio_at_peak"] < 1
    assert j["static_check"]["same_direction"] is True


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        (request(INHIBITOR, victim=victim(exclusions=["interacting_medicine"])), "BLOCKED"),
        (
            request(
                INHIBITOR,
                enzyme={"name": "CYP3A", "kdeg": q(0.03, "1/h"), "fm": q(0, "dimensionless")},
            ),
            "must be above 0% and at most 100%",
        ),
        (
            request(
                INHIBITOR,
                enzyme={"name": "CYP3A", "kdeg": q(0.03, "1/h"), "fm": q(1.5, "dimensionless")},
            ),
            "must be above 0% and at most 100%",
        ),
        (request(perpetrator()), "at least one mechanism"),
        (request(INHIBITOR, victim_start=q(-1, "h")), "before time 0"),
        (request(perpetrator(ki=q(1, "umol/L"))), ""),
        (request(perpetrator(fu=q(0, "dimensionless"), ki=q(1, "mg/L"))), "fu must be above 0"),
        (request(perpetrator(number_of_doses=2, interval=None, ki=q(1, "mg/L"))), "time between"),
        (
            request(
                INHIBITOR,
                victim=victim(
                    tdm={
                        "levels": [{"time_after_first_dose": q(2, "h"), "level": q(5, "ug/L")}],
                        "assay_error": {"cv": q(10, "percent"), "sd": q(0.1, "ug/L")},
                    }
                ),
            ),
            "measured levels",
        ),
    ],
)
def test_unsupported_cases_are_refused(body: dict[str, Any], fragment: str) -> None:
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 422
    assert fragment in r.text


# --- Several medicines and enzymes ---

REVERSIBLE = q(0.01, "mg/L")


def post(body: dict[str, Any]) -> dict[str, Any]:
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 200, r.text
    return dict(r.json())


def quantiles(ratio: dict[str, float]) -> tuple[float, float, float]:
    return ratio["p05"], ratio["p50"], ratio["p95"]


def test_two_half_doses_act_like_one_full_dose() -> None:
    """Reversible inhibitors add as [I]/Ki and these pharmacokinetics are linear, so splitting
    one medicine into two with the same pharmacokinetics and Ki changes nothing."""
    whole = post(request(perpetrator(ki=REVERSIBLE)))
    half = {"dose": q(100, "mg"), "ki": REVERSIBLE}
    split = post(
        request(
            perpetrator(),
            medicines=[perpetrator(name="Half A", **half), perpetrator(name="Half B", **half)],
        )
    )
    assert quantiles(split["auc_ratio"]) == pytest.approx(quantiles(whole["auc_ratio"]), rel=1e-6)
    assert split["static_check"]["ratio_at_peak"] == pytest.approx(
        whole["static_check"]["ratio_at_peak"], rel=1e-9
    )
    for m in split["medicines"]:
        assert 1 < m["alone"]["p50"] < split["auc_ratio"]["p50"]
    assert split["combination_note"] is not None


@pytest.fixture(scope="module")
def three() -> dict[str, Any]:
    """A on CYP3A from time 0, B on CYP2C from 24 h, C with no real effect, on CYP3A."""
    return post(
        request(
            perpetrator(),
            medicines=[
                perpetrator(name="A", ki=REVERSIBLE),
                perpetrator(
                    name="B",
                    enzyme="CYP2C",
                    start=q(24, "h"),
                    number_of_doses=6,
                    ki=REVERSIBLE,
                ),
                perpetrator(name="C", ki=q(1e9, "mg/L")),
            ],
            enzymes=[enzyme("CYP3A", 0.6), enzyme("CYP2C", 0.3)],
        )
    )


def test_all_together_is_at_least_each_alone_and_at_most_the_static_value(
    three: dict[str, Any],
) -> None:
    together = quantiles(three["auc_ratio"])
    a, b, c = (quantiles(m["alone"]) for m in three["medicines"])
    # Inhibitors only: the clearance factor with all of them is at most that with any one, at
    # every moment, for every patient, so every percentile is at least as high.
    for alone in (a, b):
        assert all(t >= x * (1 - 1e-9) for t, x in zip(together, alone, strict=True))
        assert alone[1] > 1
    assert together[1] > max(a[1], b[1])
    assert c == pytest.approx((1, 1, 1), abs=1e-6)
    assert together[1] <= three["static_check"]["ratio_at_peak"]
    assert three["static_check"]["same_direction"] is True
    assert set(three["static_check"]["activity_at_peak"]) == {"CYP3A", "CYP2C"}


def test_schedule_curves_and_text_follow_every_medicine(three: dict[str, Any]) -> None:
    sched = three["schedule"]
    assert [(d["name"], d["role"]) for d in sched] == [
        ("Midazolam", "victim"),
        ("A", "other"),
        ("B", "other"),
        ("C", "other"),
    ]
    assert sched[0]["times"] == [96.0]
    assert sched[2]["times"] == [24.0 + 12 * k for k in range(6)]
    times = three["times"]
    b = three["medicines"][1]
    assert all(c == 0 for t, c in zip(times, b["unbound"], strict=True) if t <= 24)
    assert max(b["unbound"]) == pytest.approx(b["peak_unbound_ug_l"])
    assert [e["name"] for e in three["enzymes"]] == ["CYP3A", "CYP2C"]
    assert b["effects"] == ["CYP2C: reversible inhibition (Ki 10 µg/L)"]
    assert "A, B, C" in next(
        r["message"] for r in three["grade_reasons"] if r["code"] == "PERPETRATOR_TYPED"
    )


def _two(**over: Any) -> dict[str, Any]:
    return request(
        perpetrator(),
        medicines=[perpetrator(name="A", ki=REVERSIBLE), perpetrator(name="B", ki=REVERSIBLE)],
        **over,
    )


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        (_two(enzymes=[enzyme(), enzyme("cyp3a", 0.05)]), "listed once"),
        (
            _two(enzymes=[enzyme("CYP3A", 0.7), enzyme("CYP2C", 0.5)]),
            "cannot be more than 1",
        ),
        (_two(enzymes=[enzyme("CYP2D6")]), "not in the enzyme list"),
        (_two(enzymes=[enzyme("CYP3A", 0.6), enzyme("CYP2C", 0.3)]), "no other medicine acts"),
        (
            request(perpetrator(), medicines=[perpetrator(ki=REVERSIBLE)] * 2),
            "different name",
        ),
        (request(perpetrator(name="Midazolam", ki=REVERSIBLE)), "is the victim drug"),
        (request(perpetrator(start=q(10, "h"), ki=REVERSIBLE)), "must be at 0 h"),
        (request(perpetrator(start=q(-2, "h"), ki=REVERSIBLE)), "before time 0"),
        (
            request(
                perpetrator(),
                medicines=[perpetrator(name=f"M{i}", ki=REVERSIBLE) for i in range(5)],
            ),
            "",
        ),
        (
            request(
                {
                    **perpetrator(ki=REVERSIBLE),
                    "effects": [
                        {"enzyme": "CYP3A", "ki": REVERSIBLE},
                        {"enzyme": "CYP3A", "emax": q(2, "dimensionless"), "ec50": REVERSIBLE},
                    ],
                }
            ),
            "listed once",
        ),
    ],
)
def test_unsupported_combinations_are_refused(body: dict[str, Any], fragment: str) -> None:
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 422
    assert fragment in r.text


# --- Exposure after the window (deterministic; the live case depends on round-off sign) ---

T = np.array([0.0, 1.0, 2.0, 3.0])
NOISE = 1e-9


def test_tail_at_the_noise_floor_counts_as_zero_whatever_its_sign() -> None:
    # Found 2026-12-11: the end of a curve sat at +1e-12 mg/L, not falling, on one machine and
    # at -1e-12 on another; the positive case was read as "tail unknown" and warned 0% held.
    for last in (1e-12, -1e-12, 0.0, NOISE):
        cum, total = exposure_with_tail(T, np.array([4.0, 2.0, 1e-12, last]), NOISE)
        assert total == pytest.approx(cum[-1])


def test_falling_tail_is_log_linear() -> None:
    k = 0.5
    c = 8 * np.exp(-k * T)
    cum, total = exposure_with_tail(T, c, NOISE)
    assert total - cum[-1] == pytest.approx(c[-1] / k, rel=1e-12)


def test_flat_tail_above_noise_is_unknown() -> None:
    _, total = exposure_with_tail(T, np.array([4.0, 2.0, 1.0, 1.0]), NOISE)
    assert np.isinf(total)


# --- The victim's route changes which bound is the worst case -----------------------------
#
# For an intravenous dose the AUC ratio is the clearance ratio, so the well-stirred CL(CL_int)
# / CL(CL_int . f) is the right screening bound. For an oral dose it is not: an oral dose
# passes the liver before it reaches the circulation, and for a linear well-stirred model
#
#     AUC_oral = F_gut . f_abs . Dose / (fu_b . CL_int)
#
# which depends on intrinsic clearance alone, not on liver blood flow. So the oral bound is
# 1 / f, and it is always the larger of the two: the clearance ratio is held down by flow,
# which first pass cancels. Quoting the clearance ratio on an oral result gave a "worst case"
# that the model's own answer walked straight past (F-216).

ORAL_VICTIM = victim(route="oral", dose=q(5, "mg"))
STRONG = perpetrator(ki=q(0.005, "mg/L"))
"""A reversible inhibitor alone, so every mechanism pushes one way and the bound must hold."""


def _static_and_dynamic(route: str) -> tuple[dict[str, Any], dict[str, Any]]:
    body = request(STRONG, victim=victim(route=route, dose=q(5, "mg")), victim_start=q(96, "h"))
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 200, r.text
    got = r.json()
    return got["static_check"], got["auc_ratio"]


@pytest.fixture(scope="module")
def by_route() -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    return {route: _static_and_dynamic(route) for route in ("iv_bolus", "oral")}


def test_the_oral_bound_is_not_the_clearance_ratio(by_route: dict[str, Any]) -> None:
    """The two routes must not be handed the same number; oral is the larger bound."""
    iv_static, _ = by_route["iv_bolus"]
    oral_static, _ = by_route["oral"]
    assert oral_static["ratio_at_peak"] > iv_static["ratio_at_peak"], (
        "the oral victim was given the intravenous bound"
    )


def test_the_oral_bound_is_one_over_the_enzyme_activity(by_route: dict[str, Any]) -> None:
    """Recomputed from what the screen itself shows, so the formula is the stated one."""
    static, _ = by_route["oral"]
    a = static["activity_at_peak"]["CYP3A"]
    fm = 0.9  # the one enzyme in `enzyme()`
    f = fm * a + (1 - fm)
    assert static["ratio_at_peak"] == pytest.approx(1 / f, rel=1e-9)


@pytest.mark.parametrize("route", ["iv_bolus", "oral"])
def test_the_dynamic_answer_stays_under_the_bound_it_is_shown_beside(
    by_route: dict[str, Any], route: str
) -> None:
    """The note promises this for a one-direction interaction. It must be true on both routes."""
    static, dynamic = by_route[route]
    assert static["same_direction"] is True
    assert dynamic["p95"] <= static["ratio_at_peak"], (
        f"{route}: every simulated patient should sit under the screening worst case"
    )


def test_the_formula_shown_is_the_one_used(by_route: dict[str, Any]) -> None:
    iv_static, _ = by_route["iv_bolus"]
    oral_static, _ = by_route["oral"]
    assert "CL(CL_int)" in iv_static["formula"]
    assert "AUC" in oral_static["formula"]
    assert "1 / (sum of fm x a + 1 - sum of fm)" in oral_static["formula"]


def test_an_oral_victim_is_told_the_gut_wall_is_not_in_the_model(by_route: dict[str, Any]) -> None:
    """The remaining under-prediction is named, not left for the reader to discover."""
    oral_static, _ = by_route["oral"]
    assert "gut" in oral_static["note"].casefold()
    iv_static, _ = by_route["iv_bolus"]
    assert "gut" not in iv_static["note"].casefold(), "the gut caveat is only about an oral dose"


@pytest.mark.parametrize(
    ("route", "expected"),
    [("iv_bolus", ("A-0028",)), ("oral", ("A-0050", "A-0051", "A-0053"))],
)
def test_the_assumptions_listed_follow_the_victims_route(
    route: str, expected: tuple[str, ...]
) -> None:
    """A result built on the oral absorption values must say so, as the doctor screen does."""
    body = request(STRONG, victim=victim(route=route, dose=q(5, "mg")), victim_start=q(96, "h"))
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 200, r.text
    listed = r.json()["assumptions"]
    assert set(expected) <= set(listed), f"{route}: missing {sorted(set(expected) - set(listed))}"
    if route == "iv_bolus":
        assert "A-0053" not in listed, "the gut caveat does not belong on an intravenous dose"


@pytest.mark.parametrize("route", ["iv_bolus", "oral"])
def test_an_oral_victim_is_warned_where_a_reader_will_see_it(route: str) -> None:
    """Small grey print under a formula is the wrong place for "this may be too low"."""
    body = request(STRONG, victim=victim(route=route, dose=q(5, "mg")), victim_start=q(96, "h"))
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 200, r.text
    warned = [w for w in r.json()["warnings"] if "gut wall" in w]
    if route == "oral":
        assert warned, "an oral victim gets no warning that the answer can be too low"
        assert "larger" in warned[0], "the warning must say which way the error runs"
    else:
        assert not warned, "the gut wall has nothing to do with a dose given into the blood"


def test_an_oral_victim_of_an_inducer_only_is_not_warned_about_under_prediction() -> None:
    """Induction of a gut enzyme pushes an oral dose the other way, so the caveat is wrong."""
    inducer = perpetrator(emax=q(5, "dimensionless"), ec50=q(0.05, "mg/L"))
    body = request(inducer, victim=victim(route="oral", dose=q(5, "mg")), victim_start=q(96, "h"))
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 200, r.text
    assert r.json()["auc_ratio"]["p50"] < 1, "an inducer should lower exposure"
    assert not [w for w in r.json()["warnings"] if "larger" in w]


# --- One set of route names across the whole app ------------------------------------------
#
# The timeline named routes with its own words ("IV bolus", "by mouth") while the doctor screen
# used the registry's ("Intravenous bolus", "Oral"), so the same route read differently on two
# screens of one app (F-220). The registry is the only place a route is named.


@pytest.mark.parametrize(
    ("route", "shown"),
    [
        ("iv_bolus", "Intravenous bolus"),
        ("iv_infusion", "Intravenous infusion (constant rate)"),
        ("oral", "Oral"),
    ],
)
def test_the_timeline_names_a_route_the_way_the_registry_does(route: str, shown: str) -> None:
    v = victim(route=route, dose=q(5, "mg"))
    if route == "iv_infusion":
        v["infusion_duration"] = q(30, "min")
    r = CLIENT.post(URL, json=request(STRONG, victim=v, victim_start=q(96, "h")))
    assert r.status_code == 200, r.text
    lines = r.json()["schedule"]
    assert [x["route"] for x in lines if x["role"] == "victim"] == [shown]


def test_the_other_medicines_are_named_from_the_registry_too() -> None:
    """They are modelled as oral population pharmacokinetics, so they read as the registry's."""
    r = CLIENT.post(URL, json=request(STRONG))
    assert r.status_code == 200, r.text
    others = [x["route"] for x in r.json()["schedule"] if x["role"] == "other"]
    assert others == ["Oral"], others


def test_no_route_is_named_by_hand_anywhere_in_the_answer() -> None:
    """The old words must not survive anywhere a reader can see them."""
    r = CLIENT.post(URL, json=request(STRONG, victim=ORAL_VICTIM, victim_start=q(96, "h")))
    assert r.status_code == 200, r.text
    for line in r.json()["schedule"]:
        assert line["route"] in {x.name for x in ROUTES}


# --- A victim dosed long after the enzymes have recovered ------------------------------------
#
# Five thousand hours after a ten-dose course the enzyme is back to baseline, so the simulated
# AUC ratio is 1.00 exactly. The screening cross-check beside it still read 7.28, because it is
# the worst case at the perpetrator's peak, and that peak was 5,000 hours earlier. Two figures
# that contradict each other, side by side, with nothing saying they describe different
# moments (docs/FAULT_LIST.md F-223).


def test_a_victim_dosed_after_the_enzymes_recover_is_told_why_the_two_figures_differ() -> None:
    d = post(request(perpetrator(ki=REVERSIBLE), victim_start=q(5000, "h")))
    assert d["auc_ratio"]["p50"] == pytest.approx(1.0, abs=1e-6)
    assert d["static_check"]["ratio_at_peak"] > 2
    said = " ".join(d["warnings"])
    assert "back to normal" in said, said
    # The gap is named, so the reader can see which timing produced which figure.
    assert "4,892" in said or "4892" in said, said


def test_a_victim_dosed_while_the_enzymes_are_still_down_is_not_told_that() -> None:
    d = post(request(perpetrator(ki=REVERSIBLE)))
    assert d["auc_ratio"]["p50"] > 1.5
    assert not any("back to normal" in w for w in d["warnings"]), d["warnings"]


def test_recovery_is_judged_against_baseline_not_against_the_hour_before() -> None:
    # The screen already warned when an enzyme was *still changing* in the hour before the
    # victim's dose. At 5,000 hours it is not changing, which is exactly why that warning is
    # silent and a second one is needed: settled and suppressed are not the same state.
    said = post(request(perpetrator(ki=REVERSIBLE), victim_start=q(5000, "h")))["warnings"]
    assert not any("still changing" in w for w in said), said
    assert any("back to normal" in w for w in said), said
