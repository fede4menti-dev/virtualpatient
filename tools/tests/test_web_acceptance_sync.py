"""The Validation page shows the acceptance rules; they must match the Python ones (Q10).

Covers: REQ-060, REQ-061
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / "packages/validation/src/vp_validation/acceptance.py"
TS = ROOT / "apps/web/src/pages/Validation.tsx"


def py_value(name: str) -> str:
    m = re.search(rf"^{name} = ([^#\n]+)", PY.read_text(), re.M)
    assert m, name
    return m.group(1).strip()


def ts_block() -> str:
    m = re.search(r"export const ACCEPTANCE = \{(.*?)\} as const;", TS.read_text(), re.S)
    assert m, "ACCEPTANCE block not found in Validation.tsx"
    return m.group(1)


def ts_value(key: str) -> str:
    m = re.search(rf"\b{key}: (\[[^\]]*\]|[^,\n]+)", ts_block())
    assert m, key
    return m.group(1).strip()


def nums(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]


def test_two_fold_matches() -> None:
    assert nums(ts_value("twoFold")) == nums(py_value("TWO_FOLD"))


def test_fraction_within_two_fold_matches() -> None:
    assert nums(ts_value("fractionWithinTwoFold")) == nums(py_value("FRACTION_WITHIN_2_FOLD"))


def test_regression_tolerance_matches() -> None:
    assert nums(ts_value("gmfeRegressionTolerance")) == nums(py_value("GMFE_REGRESSION_TOLERANCE"))


def test_reported_bands_match() -> None:
    assert nums(ts_value("reportedBands")) == nums(py_value("REPORTED_BANDS"))


def test_mismatch_is_caught(tmp_path: Path) -> None:
    """The parser reads the numbers, so a changed value would not match."""
    assert nums("0.8") != nums(py_value("FRACTION_WITHIN_2_FOLD"))
