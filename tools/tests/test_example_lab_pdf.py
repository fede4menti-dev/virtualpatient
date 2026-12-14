"""The committed example lab report PDF matches its generator (no hand edits, no drift).

Covers: REQ-070
"""

from pathlib import Path

from vp_tools.example_lab_pdf import OUT, write


def test_example_pdf_is_up_to_date(tmp_path: Path) -> None:
    fresh = tmp_path / "x.pdf"
    write(fresh)
    assert fresh.read_bytes() == OUT.read_bytes(), "run: uv run python -m vp_tools.example_lab_pdf"
