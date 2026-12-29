"""Pair predictions with observations and judge them against the acceptance rules.

This module does no predicting. It is given the predictions, because the engine that makes
them sits above this layer, and it stays pure so that the screen, the API and the tests all
judge a comparison the same way instead of each doing its own arithmetic.

The one piece of real work here is refusing a comparison that looks fine and is not: an
observation taken in whole blood against a prediction of plasma. That is the error
`Matrix` exists to catch, so it is caught here rather than left to each caller to remember.
"""

from dataclasses import dataclass

import numpy as np
import pint

from vp_units import Dimension, quantity, quantity_array
from vp_units.registry import check_quantity

from .acceptance import REPORTED_BANDS, TWO_FOLD, passes
from .metrics import fold_errors, fraction_within_fold, gmfe
from .observed import Matrix, ObservedArm


@dataclass(frozen=True)
class Pair:
    """One prediction beside one observation, in the matrix the study sampled."""

    arm: ObservedArm
    predicted: pint.Quantity
    observed: pint.Quantity

    @property
    def ratio(self) -> float:  # units-ok: predicted over observed is a pure ratio
        return float((self.predicted / self.observed).to("dimensionless").magnitude)

    @property
    def fold(self) -> float:  # units-ok: a fold error is a pure ratio
        """How far out, whichever way: 1.5 means out by half, over or under."""
        r = self.ratio
        return max(r, 1.0 / r)


@dataclass(frozen=True)
class Comparison:
    pairs: tuple[Pair, ...]
    gmfe: pint.Quantity
    fraction_within_two_fold: pint.Quantity
    bands: tuple[tuple[float, float], ...]  # units-ok: (fold, share), both pure ratios
    """(fold, share within it) for each band SPEC §1 asks to be reported."""

    @property
    def accepted(self) -> bool:
        return passes(float(self.fraction_within_two_fold.to("dimensionless").magnitude))

    @property
    def worst(self) -> Pair:
        return max(self.pairs, key=lambda p: p.fold)

    @property
    def all_low(self) -> bool:
        """Every prediction under its observation, which a GMFE on its own would hide."""
        return all(p.ratio < 1.0 for p in self.pairs)

    @property
    def all_high(self) -> bool:
        return all(p.ratio > 1.0 for p in self.pairs)

    @property
    def bias(self) -> str:
        """'low', 'high' or 'mixed': the direction of the error, which GMFE throws away.

        Worth its own word on a screen. Three predictions all a third low score exactly what
        three scattered either side score, and for a drug where exposure decides whether a
        dose is safe those are not the same result.
        """
        if self.all_low:
            return "low"
        if self.all_high:
            return "high"
        return "mixed"


def compare(
    predicted: dict[str, pint.Quantity],
    observed: dict[str, pint.Quantity],
    arms: list[ObservedArm] | tuple[ObservedArm, ...],
    blood_plasma_ratio: pint.Quantity | None = None,
) -> Comparison:
    """Judge predictions against observations, one arm at a time.

    `predicted` is keyed by arm id and must be in plasma, which is what the engine models.
    An arm that sampled whole blood needs `blood_plasma_ratio` so the prediction can be
    converted to the matrix the study actually measured; without it that arm is refused
    rather than quietly compared across matrices.

    Raises on a missing prediction or observation instead of dropping the arm, because an
    arm silently absent from a validation set is how a validation set flatters itself.
    """
    if not arms:
        raise ValueError("no arms to compare")
    bp = (
        None
        if blood_plasma_ratio is None
        else check_quantity(blood_plasma_ratio, Dimension.DIMENSIONLESS)
    )
    pairs: list[Pair] = []
    for arm in arms:
        if arm.arm_id not in predicted:
            raise KeyError(f"{arm.arm_id}: no prediction given")
        if arm.arm_id not in observed:
            raise KeyError(f"{arm.arm_id}: no observed value given")
        p = predicted[arm.arm_id]
        if arm.matrix is Matrix.WHOLE_BLOOD:
            if bp is None:
                raise ValueError(
                    f"{arm.arm_id} was measured in whole blood and the prediction is plasma: "
                    "pass blood_plasma_ratio, or leave the arm out. Comparing the two as they "
                    "stand is wrong by exactly that ratio."
                )
            p = p * bp
        pairs.append(Pair(arm=arm, predicted=p, observed=observed[arm.arm_id]))

    units = str(pairs[0].observed.units)
    pred = quantity_array(
        np.array([p.predicted.to(units).magnitude for p in pairs], dtype=float),
        units,
        Dimension.MASS_CONCENTRATION_TIME,
    )
    obs = quantity_array(
        np.array([p.observed.to(units).magnitude for p in pairs], dtype=float),
        units,
        Dimension.MASS_CONCENTRATION_TIME,
    )
    two_fold = quantity(TWO_FOLD, "dimensionless", Dimension.DIMENSIONLESS)
    bands = tuple(
        (
            band,
            float(
                fraction_within_fold(
                    pred, obs, quantity(band, "dimensionless", Dimension.DIMENSIONLESS)
                )
                .to("dimensionless")
                .magnitude
            ),
        )
        for band in REPORTED_BANDS
    )
    # fold_errors is computed for its validation of the pairing, and each Pair carries its own.
    fold_errors(pred, obs)
    return Comparison(
        pairs=tuple(pairs),
        gmfe=gmfe(pred, obs),
        fraction_within_two_fold=fraction_within_fold(pred, obs, two_fold),
        bands=bands,
    )
