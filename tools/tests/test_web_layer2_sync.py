"""The one published comparison shown on the Validation page must match the test's numbers.

Covers: REQ-060

The page states a predicted value, an observed value, a fold error and the criterion. All
four also exist in apps/api/tests/test_published_pd_validation.py, which is the thing that
actually runs the model. Two copies of a number drift; this fails when they do, so the page
cannot go on quoting a figure the test no longer produces.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY_TEST = ROOT / "apps/api/tests/test_published_pd_validation.py"
TS = ROOT / "apps/web/src/pages/Validation.tsx"


def _py(name: str) -> float:
    m = re.search(rf"^{name} = ([0-9.]+)", PY_TEST.read_text(), re.M)
    assert m, f"{name} not found in {PY_TEST.name}"
    return float(m.group(1))


def _ts(key: str) -> float:
    block = re.search(r"export const ONE_COMPARISON = \{(.*?)\} as const;", TS.read_text(), re.S)
    assert block, "ONE_COMPARISON block not found in Validation.tsx"
    m = re.search(rf"\b{key}: ([0-9.]+)", block.group(1))
    assert m, f"{key} not found in ONE_COMPARISON"
    return float(m.group(1))


def test_observed_value_matches_the_test_that_uses_it() -> None:
    assert _ts("observed") == _py("OBSERVED_75_MG_IV")


def test_criterion_matches_the_test_that_applies_it() -> None:
    assert _ts("criterion") == _py("TWO_FOLD")


def test_quoted_fold_error_is_what_the_two_numbers_give() -> None:
    predicted, observed = _ts("predicted"), _ts("observed")
    worked_out = max(predicted / observed, observed / predicted)
    # The page prints the fold to two figures, so it may round; it may not be wrong.
    assert abs(_ts("fold") - worked_out) < 0.01, (
        f"the page says the fold error is {_ts('fold')}, "
        f"but {predicted} against {observed} gives {worked_out:.2f}"
    )


def test_quoted_fold_error_is_inside_the_criterion_the_page_states() -> None:
    assert _ts("fold") <= _ts("criterion")
