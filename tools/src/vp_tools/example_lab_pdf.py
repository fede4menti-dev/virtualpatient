"""Write the made-up example lab report PDF used by the import screen and its tests.

Every name, date and number in it is made up for the demo (no real person or laboratory). The
values exist only so the reader has something to read: none of them feeds a calculation.

Run: uv run python -m vp_tools.example_lab_pdf
"""

from pathlib import Path

from reportlab.lib.pagesizes import A4  # type: ignore[import-untyped]
from reportlab.pdfgen import canvas  # type: ignore[import-untyped]

OUT = (
    Path(__file__).resolve().parents[3]
    / "apps"
    / "web"
    / "public"
    / "examples"
    / "made-up-lab-report.pdf"
)

COLUMNS = (72, 250, 310, 390)  # literal-ok: page layout in PDF points (example document only)
ROWS: tuple[tuple[str, ...], ...] = (
    ("Test", "Result", "Units", "Reference range"),
    ("Sodium", "139", "mmol/L", "(133 - 146)"),
    ("Potassium", "4.2", "mmol/L", "(3.5 - 5.3)"),
    ("Serum creatinine", "80", "umol/L", "(45 - 84)"),
    ("eGFR (creatinine based)", "78", "mL/min/1.73m2", ""),
    ("Urine creatinine", "9.1", "mmol/L", ""),
    ("Previous creatinine (15/06/2025)", "92", "umol/L", ""),
)


def write(path: Path = OUT) -> None:
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    c.setTitle("Made-up lab report (example only)")
    _, h = A4
    y = h - 72
    c.setFont("Helvetica-Bold", 13)
    c.drawString(72, y, "MADE-UP PATHOLOGY (example document: not a real person or laboratory)")
    c.setFont("Helvetica", 10)
    for text in (
        "Name: Example Patient",
        "Sex: Female   DOB: 25/03/1980",
        "Specimen collected: 01/12/2026   Reported: 02/12/2026",
        "Weight 68 kg   Height 165 cm",
    ):
        y -= 18
        c.drawString(72, y, text)
    y -= 12
    for i, row in enumerate(ROWS):
        y -= 18
        c.setFont("Helvetica-Bold" if i == 0 else "Helvetica", 10)
        for x, cell in zip(COLUMNS, row, strict=True):
            c.drawString(x, y, cell)
    c.showPage()
    c.save()


if __name__ == "__main__":
    write()
    print(f"wrote {OUT}")
