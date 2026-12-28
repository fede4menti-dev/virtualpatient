"""The report's assumption text is the document's assumption text.

Covers: REQ-106
"""

from pathlib import Path

from vp_core.assumptions import ASSUMPTIONS, sentence
from vp_tools.assumptions import PY_OUT, TS_OUT, parse
from vp_tools.common import repo_root

ROOT = repo_root()


def _doc() -> dict[str, str]:
    return parse((ROOT / Path("docs") / "MODEL_ASSUMPTIONS.md").read_text(encoding="utf-8"))


def test_every_documented_assumption_reaches_both_generated_files() -> None:
    items = _doc()
    assert items, "the document lists assumptions"
    py = (ROOT / PY_OUT).read_text(encoding="utf-8")
    ts = (ROOT / TS_OUT).read_text(encoding="utf-8")
    for code in items:
        assert f'"{code}"' in py, f"{code} missing from {PY_OUT}"
        assert f'"{code}"' in ts, f"{code} missing from {TS_OUT}"


def test_the_sentence_a_report_prints_is_the_documented_one() -> None:
    items = _doc()
    assert dict(ASSUMPTIONS) == items, "generated text has drifted from the document"
    code = next(iter(items))
    assert sentence(code).startswith(f"{code}: ")
    assert items[code] in sentence(code)
    # An unknown code is passed through rather than guessed at.
    assert sentence("A-9999") == "A-9999"
