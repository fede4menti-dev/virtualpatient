"""Validation acceptance criteria (Q10, decided 2026-12-10; recheck against current FDA/EMA
guidance in P0-16).

These are policy thresholds, not physiological values:

* Exposure (AUC, Cmax): at least FRACTION_WITHIN_2_FOLD of predictions within 2-fold of
  observed. SPEC §1 gives a range of 80 to 90%; the stricter end was chosen because the app
  informs individual patients, not population averages.
* Tighter bands (1.25-fold, 1.5-fold) are reported for every drug but do not gate.
* CI regression: the build fails if any drug's GMFE rises by more than
  GMFE_REGRESSION_TOLERANCE (relative) against its stored baseline, or if the overall
  fraction within 2-fold falls below FRACTION_WITHIN_2_FOLD.
* DDI ratios use the Guest et al. (2011) limits (implemented with the DDI engine, Phase 2).
"""

import json
import pathlib
from dataclasses import dataclass

TWO_FOLD = 2.0  # literal-ok: SPEC §1 acceptance band
FRACTION_WITHIN_2_FOLD = 0.9  # literal-ok: Q10 decision, stricter end of SPEC §1 range
GMFE_REGRESSION_TOLERANCE = 0.1  # literal-ok: Q10 decision, 10% relative GMFE worsening fails CI
REPORTED_BANDS = (1.25, 1.5, 2.0)  # literal-ok: SPEC §1 bands, reported only


@dataclass(frozen=True)
class RegressionCheck:
    drug: str
    baseline_gmfe: float  # units-ok: dimensionless ratio
    current_gmfe: float  # units-ok: dimensionless ratio

    @property
    def regressed(self) -> bool:
        return self.current_gmfe > self.baseline_gmfe * (1 + GMFE_REGRESSION_TOLERANCE)


def passes(fraction_within_two_fold: float) -> bool:  # units-ok: dimensionless fraction
    return fraction_within_two_fold >= FRACTION_WITHIN_2_FOLD


BASELINES = pathlib.Path(__file__).parent / "baselines"
"""Stored GMFE figures, one file per drug, that CI compares each build against (Q10).

These live with the package rather than beside a test, because the screen reports them and
the build is held to them: two readers of one number should not be able to read two files.
"""


def baseline_gmfe(drug: str, route_group: str) -> float:  # units-ok: dimensionless ratio
    """The stored GMFE for one drug and one route group, or an error naming what is missing.

    Per route group, because SPEC paragraph 7.3 and paragraph 10 both say validation is per
    drug, per population and per route. One figure blended over routes would let a strong
    intravenous result carry a weak oral one, which is the opposite of what a prescriber
    needs to know.

    Raising beats returning a default. A validation page that quietly treats a missing
    baseline as "nothing to beat" is worse than one that does not load.
    """
    path = BASELINES / f"{drug}.json"
    if not path.is_file():
        raise FileNotFoundError(
            f"no stored GMFE baseline for {drug!r}; expected {path}. Record one from a run that "
            "was checked by hand, with a note in docs/VALIDATION.md saying what it came from."
        )
    gmfe = _group_record(path, route_group)["gmfe"]
    return float(str(gmfe))


def _group_record(path: pathlib.Path, route_group: str) -> dict[str, object]:
    groups = json.loads(path.read_text(encoding="utf-8"))["groups"]
    if route_group not in groups:
        raise FileNotFoundError(
            f"{path} has no baseline for the {route_group!r} route group; it holds "
            f"{sorted(groups)}. A new route group gets its own baseline and its own line in "
            "docs/VALIDATION.md, not a share of another route's."
        )
    record: dict[str, object] = groups[route_group]
    return record


def route_group_status(drug: str, route_group: str) -> tuple[bool, int, str]:
    """Whether a drug's route group met acceptance, how many arms, and the recorded note.

    The screens read this so that what a prescriber is told and what CI enforces come from one
    file. A route whose group is not in the record raises rather than defaulting to accepted:
    silence must never read as a pass.
    """
    path = BASELINES / f"{drug}.json"
    if not path.is_file():
        raise FileNotFoundError(
            f"no stored validation record for {drug!r}; expected {path}. A drug the screens "
            "will simulate needs one, even if it only records that nothing is validated yet."
        )
    record = _group_record(path, route_group)
    return (
        bool(record["accepted"]),
        int(str(record["n_arms"])),
        str(record["note"]),
    )
