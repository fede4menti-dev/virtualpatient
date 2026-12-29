"""Terminal slope and AUC extrapolated to infinity.

Covers: REQ-060, REQ-062

Observed AUC in the literature is nearly always AUC(0-inf), so a prediction cannot be
compared with one until the engine can produce the same quantity. These check the two new
pieces against curves whose exact area is known in closed form, and against a real published
two-compartment fit.
"""

import numpy as np
import pytest

from vp_pk.nca import AucMethod, auc_inf, terminal_phase
from vp_units import Dimension, quantity_array


def _curve(times_h: np.ndarray, conc_mg_l: np.ndarray):
    return (
        quantity_array(times_h, "h", Dimension.TIME),
        quantity_array(conc_mg_l, "mg/L", Dimension.MASS_CONCENTRATION),
    )


def test_terminal_slope_recovers_a_known_rate_constant() -> None:
    """For C = C0 exp(-k t) the terminal slope is k and the fit is exact."""
    k, c0 = 0.35, 12.0
    t = np.linspace(0.0, 24.0, 97)
    tp = terminal_phase(*_curve(t, c0 * np.exp(-k * t)))
    assert tp.lambda_z.to("1/h").magnitude == pytest.approx(k, rel=1e-9)
    assert tp.r_squared == pytest.approx(1.0, abs=1e-12)


def test_auc_inf_matches_the_closed_form_for_one_exponential() -> None:
    """The exact area of C0 exp(-k t) from zero to infinity is C0 / k."""
    k, c0 = 0.35, 12.0
    t = np.linspace(0.0, 24.0, 481)
    got = auc_inf(*_curve(t, c0 * np.exp(-k * t)), method=AucMethod.LINEAR_UP_LOG_DOWN)
    assert got.auc_inf.to("mg*h/L").magnitude == pytest.approx(c0 / k, rel=1e-6)
    # Sampled to 24 h, which is twelve terminal half-lives, almost nothing is left to add on.
    assert got.extrapolated_fraction < 1e-3


def test_auc_inf_matches_the_closed_form_for_two_exponentials() -> None:
    """For A exp(-a t) + B exp(-b t) the exact area is A / a + B / b.

    The terminal slope must find b, the smaller rate, not some average of the two.
    """
    a_amp, alpha, b_amp, beta = 206.0e-3, 1.35, 119.0e-3, 0.313
    t = np.linspace(0.0, 36.0, 1441)
    c = a_amp * np.exp(-alpha * t) + b_amp * np.exp(-beta * t)
    got = auc_inf(*_curve(t, c), method=AucMethod.LINEAR_UP_LOG_DOWN)
    assert got.terminal.lambda_z.to("1/h").magnitude == pytest.approx(beta, rel=1e-3)
    exact = a_amp / alpha + b_amp / beta
    assert got.auc_inf.to("mg*h/L").magnitude == pytest.approx(exact, rel=1e-5)


def test_against_the_published_heizmann_fit() -> None:
    """The mean two-compartment fit in Heizmann 1983 reproduces that paper's mean AUC.

    Heizmann, Eckert & Ziegler, Br J Clin Pharmacol 1983;16 Suppl 1:43S-49S, PMID 6138080,
    doi:10.1111/j.1365-2125.1983.tb02270.x, Table 3, page 48S, gives the mean coefficients of
    Cp = A exp(-alpha t) + B exp(-beta t) after 0.15 mg/kg intravenously as A 206 ng/ml,
    alpha 1.35 /h, B 119 ng/ml, beta 0.313 /h, and separately a mean AUC of 550 ng/ml h.

    The two are not required to agree exactly: the paper's AUC is the mean of six per-subject
    areas, while this is the area of the curve built from the mean coefficients, and a mean of
    ratios is not the ratio of means. Agreement to a few per cent is the real check, and it is
    what a reader of that table would expect to find.
    """
    t = np.linspace(0.0, 48.0, 1921)
    c = (206.0 * np.exp(-1.35 * t) + 119.0 * np.exp(-0.313 * t)) / 1000.0
    got = auc_inf(*_curve(t, c), method=AucMethod.LINEAR_UP_LOG_DOWN)
    auc_ng_ml_h = got.auc_inf.to("mg*h/L").magnitude * 1000.0
    assert auc_ng_ml_h == pytest.approx(550.0, rel=0.05)
    assert got.terminal.lambda_z.to("1/h").magnitude == pytest.approx(0.313, rel=1e-3)
    # The half-life of the mean beta is 2.2157 h. Table 3 prints a mean half-life of 2.29,
    # which is not the same quantity and is not meant to be: it is the mean of the six
    # subjects' own half-lives, and a mean of reciprocals is not the reciprocal of a mean.
    # Their betas, 0.435, 0.347, 0.266, 0.270, 0.300 and 0.259 /h, give half-lives of 1.59,
    # 2.00, 2.61, 2.57, 2.31 and 2.68 h, matching that table's own column, and those average
    # 2.2918. Both numbers are right; asserting the wrong one of the two is the trap here.
    half_life = np.log(2.0) / got.terminal.lambda_z.to("1/h").magnitude
    assert half_life == pytest.approx(2.2157, abs=0.005)


def test_a_longer_horizon_leaves_less_to_extrapolate() -> None:
    k, c0 = 0.2, 5.0
    fractions = []
    for end in (6.0, 12.0, 24.0, 48.0):
        t = np.linspace(0.0, end, 241)
        fractions.append(
            auc_inf(*_curve(t, c0 * np.exp(-k * t)), method=AucMethod.LINEAR).extrapolated_fraction
        )
    assert fractions == sorted(fractions, reverse=True)
    assert fractions[0] > fractions[-1]


def test_a_curve_that_is_not_declining_is_refused_not_guessed() -> None:
    """No terminal phase means no AUC(0-inf); SPEC 14 forbids inventing one."""
    t = np.linspace(0.0, 10.0, 51)
    with pytest.raises(ValueError, match="terminal"):
        terminal_phase(*_curve(t, 1.0 + 0.5 * t))


def test_too_few_usable_points_is_refused() -> None:
    t = np.array([0.0, 1.0, 2.0])
    c = np.array([5.0, 4.0, 3.0])
    with pytest.raises(ValueError, match="at least"):
        terminal_phase(*_curve(t, c), min_points=4)


def test_the_window_is_chosen_from_the_terminal_points_only() -> None:
    """A fast early phase must not be allowed to drag the slope steeper.

    With a 30-fold separation between the two rates, a fit over the whole curve would give a
    slope well above beta. Only a fit confined to the tail returns beta.
    """
    t = np.linspace(0.0, 40.0, 801)
    c = 50.0 * np.exp(-3.0 * t) + 1.0 * np.exp(-0.1 * t)
    tp = terminal_phase(*_curve(t, c))
    assert tp.lambda_z.to("1/h").magnitude == pytest.approx(0.1, rel=1e-3)
    assert tp.first_time.to("h").magnitude > 2.0


def test_extrapolated_fraction_is_reported_so_a_caller_can_refuse_it() -> None:
    """Regulators treat a large extrapolated share as a reason to distrust an AUC(0-inf)."""
    k, c0 = 0.1, 8.0
    t = np.linspace(0.0, 2.0, 21)
    got = auc_inf(*_curve(t, c0 * np.exp(-k * t)), method=AucMethod.LINEAR)
    assert got.extrapolated_fraction > 0.5
    assert got.auc_inf > got.auc_last
