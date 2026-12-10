"""vp-trace: requirement to test traceability and its CI failures.

Covers: REQ-093
"""

from pathlib import Path

import pytest

from vp_tools.traceability import build, parse_requirements

REQS = """# R
<!-- vp-trace:requirements:start -->
| ID | Requirement | SPEC | Phase | Status | Note |
|---|---|---|---|---|---|
| REQ-001 | done thing | §1 | 0 | Done | |
| REQ-002 | later thing | §2 | 3 | Planned | |
<!-- vp-trace:requirements:end -->
"""


def repo(tmp: Path, reqs: str = REQS, tests: dict[str, str] | None = None) -> Path:
    (tmp / "SPEC.md").write_text("spec")
    (tmp / "docs").mkdir()
    (tmp / "docs" / "REQUIREMENTS.md").write_text(reqs)
    for rel, body in (tests or {}).items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
    return tmp


def test_covered_requirement_is_clean(tmp_path: Path) -> None:
    root = repo(tmp_path, tests={"pkg/tests/test_a.py": '"""A.\n\nCovers: REQ-001\n"""\n'})
    matrix, problems = build(root)
    assert problems == []
    assert "`pkg/tests/test_a.py`" in matrix
    assert "Requirements with no test yet (1): REQ-002." in matrix


def test_done_without_test_fails(tmp_path: Path) -> None:
    _, problems = build(repo(tmp_path))
    assert problems == ["REQ-001 is Done but no test covers it"]


def test_unknown_requirement_fails(tmp_path: Path) -> None:
    root = repo(
        tmp_path,
        tests={"pkg/tests/test_a.py": '"""A.\n\nCovers: REQ-001, REQ-999\n"""\n'},
    )
    _, problems = build(root)
    assert problems == ["pkg/tests/test_a.py: cites unknown requirement REQ-999"]


def test_missing_covers_fails_but_import_smoke_tests_are_exempt(tmp_path: Path) -> None:
    root = repo(
        tmp_path,
        tests={
            "pkg/tests/test_a.py": '"""Covers: REQ-001 on one line does not count."""\n',
            "pkg/tests/test_pkg_import.py": "import pkg\n",
            "pkg/tests/test_b.py": '"""B.\n\nCovers: REQ-001\n"""\n',
        },
    )
    _, problems = build(root)
    assert problems == ["pkg/tests/test_a.py: no 'Covers:' line in the first 15 lines"]


def test_typescript_specs_are_read(tmp_path: Path) -> None:
    root = repo(tmp_path, tests={"apps/web/e2e/x.spec.ts": "// Covers: REQ-001\nimport x;\n"})
    matrix, problems = build(root)
    assert problems == []
    assert "`apps/web/e2e/x.spec.ts`" in matrix


def test_bad_status_and_duplicates_rejected() -> None:
    with pytest.raises(ValueError, match="unknown status"):
        parse_requirements(REQS.replace("| Planned |", "| Maybe |"))
    with pytest.raises(ValueError, match="duplicate"):
        parse_requirements(REQS.replace("REQ-002", "REQ-001"))
    with pytest.raises(ValueError, match="markers"):
        parse_requirements("| REQ-001 | x | y | 0 | Done | |")
