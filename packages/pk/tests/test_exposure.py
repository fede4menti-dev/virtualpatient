"""Exposure measures: AUC in a window, time above a threshold, interpolation at the edges.

The curves here are built by hand so the right answer is known exactly. The numbers are
arbitrary and are not pharmacology.

Covers: REQ-101
"""

import math

import numpy as np
import pytest

from vp_pk.exposure import auc_between, concentration_at, fraction_above, highest_between
from vp_units import quantity as q
from vp_units import quantity_array as qa


def line(times: list[float], values: list[float]):
    return qa(np.array(times), "h"), qa(np.array(values), "mg/L")


def test_auc_of_a_flat_curve_is_height_times_width() -> None:
    t, c = line([0.0, 1.0, 2.0, 3.0], [5.0, 5.0, 5.0, 5.0])
    got = auc_between(t, c, start=q(0, "h"), end=q(3, "h"))
    assert got.to("mg*h/L").magnitude == pytest.approx(15.0)


def test_a_window_inside_the_grid_interpolates_both_edges() -> None:
    # A straight line from 0 to 10 mg/L over 10 h: the area from 2 h to 4 h is a trapezoid
    # with parallel sides 2 and 4 mg/L, so (2 + 4) / 2 * 2 h = 6 mg*h/L.
    t, c = line([0.0, 10.0], [0.0, 10.0])
    got = auc_between(t, c, start=q(2, "h"), end=q(4, "h"))
    assert got.to("mg*h/L").magnitude == pytest.approx(6.0)


def test_a_window_outside_the_simulation_is_refused_rather_than_clipped() -> None:
    t, c = line([0.0, 1.0], [1.0, 1.0])
    with pytest.raises(ValueError, match="not inside the simulated"):
        auc_between(t, c, start=q(0, "h"), end=q(5, "h"))


def test_a_backwards_window_is_refused() -> None:
    t, c = line([0.0, 1.0], [1.0, 1.0])
    with pytest.raises(ValueError, match="must end after it starts"):
        auc_between(t, c, start=q(1, "h"), end=q(1, "h"))


def test_fraction_above_finds_the_crossing_between_samples() -> None:
    # Straight line 10 -> 0 mg/L over 10 h crosses 6 mg/L at 4 h, so 4 of 10 hours are above.
    t, c = line([0.0, 10.0], [10.0, 0.0])
    got = fraction_above(t, c, threshold=q(6, "mg/L"), start=q(0, "h"), end=q(10, "h"))
    assert got.to("dimensionless").magnitude == pytest.approx(0.4)


def test_fraction_above_counts_a_curve_that_crosses_twice() -> None:
    # Up from 0 to 10 then back to 0 over 4 h; above 5 mg/L from 1 h to 3 h, so half the window.
    t, c = line([0.0, 2.0, 4.0], [0.0, 10.0, 0.0])
    got = fraction_above(t, c, threshold=q(5, "mg/L"), start=q(0, "h"), end=q(4, "h"))
    assert got.to("dimensionless").magnitude == pytest.approx(0.5)


def test_fraction_above_is_zero_and_one_at_the_extremes() -> None:
    t, c = line([0.0, 1.0, 2.0], [4.0, 4.0, 4.0])
    never = fraction_above(t, c, threshold=q(9, "mg/L"), start=q(0, "h"), end=q(2, "h"))
    always = fraction_above(t, c, threshold=q(1, "mg/L"), start=q(0, "h"), end=q(2, "h"))
    assert never.to("dimensionless").magnitude == pytest.approx(0.0)
    assert always.to("dimensionless").magnitude == pytest.approx(1.0)


def test_concentration_at_interpolates() -> None:
    t, c = line([0.0, 2.0], [0.0, 8.0])
    assert concentration_at(t, c, q(0.5, "h")).to("mg/L").magnitude == pytest.approx(2.0)


def test_concentration_outside_the_simulation_is_refused() -> None:
    t, c = line([0.0, 2.0], [0.0, 8.0])
    with pytest.raises(ValueError, match="outside the simulated"):
        concentration_at(t, c, q(3, "h"))


def test_highest_between_reports_value_and_time() -> None:
    t, c = line([0.0, 1.0, 2.0, 3.0], [1.0, 7.0, 3.0, 2.0])
    value, when = highest_between(t, c, start=q(0, "h"), end=q(3, "h"))
    assert value.to("mg/L").magnitude == pytest.approx(7.0)
    assert when.to("h").magnitude == pytest.approx(1.0)


def test_highest_between_respects_the_window() -> None:
    t, c = line([0.0, 1.0, 2.0, 3.0], [1.0, 7.0, 3.0, 2.0])
    value, _ = highest_between(t, c, start=q(2, "h"), end=q(3, "h"))
    assert value.to("mg/L").magnitude == pytest.approx(3.0)


def test_auc_of_an_exponential_approaches_the_closed_form_as_the_grid_tightens() -> None:
    """A decaying exponential: AUC(0, T) = (C0 / k) * (1 - e^(-k T)); the trapezoid converges."""
    c0, k, horizon = 10.0, 0.3, 12.0
    exact = c0 / k * (1 - math.exp(-k * horizon))
    errors = []
    for n in (25, 200):
        tt = np.linspace(0.0, horizon, n)
        t, c = qa(tt, "h"), qa(c0 * np.exp(-k * tt), "mg/L")
        got = auc_between(t, c, start=q(0, "h"), end=q(horizon, "h"))
        errors.append(abs(got.to("mg*h/L").magnitude - exact))
    assert errors[1] < errors[0] / 10
    assert errors[1] / exact < 1e-4


def test_mismatched_lengths_are_refused() -> None:
    t = qa(np.array([0.0, 1.0, 2.0]), "h")
    c = qa(np.array([1.0, 2.0]), "mg/L")
    with pytest.raises(ValueError, match="differ in length"):
        auc_between(t, c, start=q(0, "h"), end=q(1, "h"))


def test_unsorted_times_are_refused() -> None:
    t, c = line([0.0, 2.0, 1.0], [1.0, 2.0, 3.0])
    with pytest.raises(ValueError, match="strictly increasing"):
        auc_between(t, c, start=q(0, "h"), end=q(1, "h"))
