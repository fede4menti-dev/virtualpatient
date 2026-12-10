"""Each guard must catch a deliberate violation (PHASE0_PLAN P0-03/P0-04 acceptance).

Covers: REQ-001, REQ-002, REQ-010
"""

from pathlib import Path

import pytest

from vp_tools import check_placeholders, lint_no_literals, lint_units_boundary


def write(tmp: Path, name: str, body: str) -> Path:
    p = tmp / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body, encoding="utf-8")
    return p


# ---- no-literals ----


def test_literal_flagged(tmp_path: Path) -> None:
    f = write(tmp_path, "m.py", "def gfr(scr):\n    return 142 * scr\n")
    hits = lint_no_literals.scan_file(f)
    assert len(hits) == 1
    assert "142" in hits[0].message


def test_structural_literals_allowed(tmp_path: Path) -> None:
    f = write(tmp_path, "m.py", "x = 0\ny = 1\nz = -1\nflag = True\n")
    assert lint_no_literals.scan_file(f) == []


def test_literal_ok_needs_reason(tmp_path: Path) -> None:
    ok = write(tmp_path, "a.py", "sq = x ** 2  # literal-ok: squared error\n")
    bare = write(tmp_path, "b.py", "sq = x ** 2  # literal-ok:\n")
    assert lint_no_literals.scan_file(ok) == []
    assert len(lint_no_literals.scan_file(bare)) == 1


def test_float_literal_in_engine_flagged(tmp_path: Path) -> None:
    f = write(tmp_path, "m.py", "def f():\n    return 0.9938\n")
    assert len(lint_no_literals.scan_file(f)) == 1


# ---- units boundary ----


def test_public_float_param_flagged(tmp_path: Path) -> None:
    f = write(tmp_path, "api.py", "def dose(mg: float) -> None: ...\n")
    hits = lint_units_boundary.scan_file(f)
    assert len(hits) == 1
    assert "mg" in hits[0].message


def test_public_float_return_and_containers_flagged(tmp_path: Path) -> None:
    f = write(
        tmp_path,
        "api.py",
        "import numpy as np\n"
        "def a() -> float: ...\n"
        "def b() -> list[float]: ...\n"
        "def c(x: np.ndarray) -> None: ...\n"
        "def d(x: 'float') -> None: ...\n",
    )
    assert len(lint_units_boundary.scan_file(f)) == 4


def test_class_attribute_and_method_flagged(tmp_path: Path) -> None:
    f = write(
        tmp_path,
        "models.py",
        "class Drug:\n    mw: float\n    def cl(self) -> float: ...\n    _priv: float\n",
    )
    assert len(lint_units_boundary.scan_file(f)) == 2


def test_private_and_int_allowed(tmp_path: Path) -> None:
    f = write(
        tmp_path,
        "api.py",
        "def _helper(x: float) -> float: ...\ndef count(n: int) -> int: ...\n",
    )
    assert lint_units_boundary.scan_file(f) == []
    priv = write(tmp_path, "_internal.py", "def f(x: float) -> float: ...\n")
    assert lint_units_boundary.scan_file(priv) == []


def test_units_ok_marker(tmp_path: Path) -> None:
    f = write(
        tmp_path,
        "api.py",
        "# units-ok: constructor attaching units\ndef q(v: float) -> None: ...\n"
        "def r(v: float) -> None: ...  # units-ok: also fine on the line\n",
    )
    assert lint_units_boundary.scan_file(f) == []


# ---- placeholders ----


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    write(tmp_path, "SPEC.md", "spec")
    (tmp_path / "docs").mkdir()
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_unsourced_fails(repo: Path) -> None:
    write(
        repo,
        "packages/pk/src/vp_pk/x.py",
        "k = UNSOURCED_PLACEHOLDER('hepatic_flow', 'no source yet')\n",
    )
    hits = check_placeholders.scan(repo)
    assert [h.name for h in hits] == ["hepatic_flow"]
    assert check_placeholders.main(["--write"]) == 1
    assert "hepatic_flow" in (repo / "docs/PLACEHOLDERS.md").read_text()


def test_unsourced_in_kb_yaml_fails(repo: Path) -> None:
    write(repo, "kb/records/x.yaml", "value: UNSOURCED_PLACEHOLDER\n")
    assert check_placeholders.main([]) == 1


def test_pending_listed_but_passes(repo: Path) -> None:
    write(repo, "packages/evidence/src/vp_evidence/c.py", "Q = PendingDecision('Q4', 'fold')\n")
    assert check_placeholders.main(["--write"]) == 0
    assert "Q4" in (repo / "docs/PLACEHOLDERS.md").read_text()
    assert check_placeholders.main(["--check"]) == 0


def test_pending_fails_release_build(repo: Path) -> None:
    """W-6: pending decisions are fine in development, never in a release."""
    write(repo, "packages/evidence/src/vp_evidence/c.py", "Q = PendingDecision('Q4', 'fold')\n")
    check_placeholders.main(["--write"])
    assert check_placeholders.main(["--check"]) == 0
    assert check_placeholders.main(["--check", "--release"]) == 1


def test_release_passes_when_nothing_pending(repo: Path) -> None:
    assert check_placeholders.main(["--write", "--release"]) == 0


def test_stale_doc_fails_check(repo: Path) -> None:
    write(repo, "docs/PLACEHOLDERS.md", "old\n")
    assert check_placeholders.main(["--check"]) == 1


def test_tests_dirs_ignored(repo: Path) -> None:
    write(repo, "packages/pk/tests/test_x.py", "UNSOURCED_PLACEHOLDER('t', 'test')\n")
    assert check_placeholders.scan(repo) == []


def test_multiline_calls_detected(repo: Path) -> None:
    write(
        repo,
        "packages/pk/src/vp_pk/y.py",
        "X = PendingDecision(\n    'Q9', 'x'\n)\n"
        "Y = UNSOURCED_PLACEHOLDER(\n    'kp_liver', 'r'\n)\n",
    )
    hits = check_placeholders.scan(repo)
    assert [(h.kind, h.name, h.line) for h in hits] == [
        ("PENDING", "Q9", 1),
        ("UNSOURCED", "kp_liver", 4),
    ]
