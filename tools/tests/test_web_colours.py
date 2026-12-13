"""The design-token guard catches raw colours outside the token file (DESIGN_SYSTEM.md P10).

Covers: REQ-095
"""

from pathlib import Path

from vp_tools import lint_web_colours


def write(tmp: Path, name: str, body: str) -> Path:
    p = tmp / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body, encoding="utf-8")
    return p


def test_raw_hex_and_functions_flagged(tmp_path: Path) -> None:
    f = write(
        tmp_path,
        "a.tsx",
        'const a = "#5b7d86";\nconst b = "rgb(1, 2, 3)";\nconst c = "oklch(0.5 0.1 218)";\n',
    )
    assert [h.line for h in lint_web_colours.scan_file(f)] == [1, 2, 3]


def test_tokens_allowed(tmp_path: Path) -> None:
    f = write(
        tmp_path,
        "b.tsx",
        'const a = "bg-[var(--vp-surface)] text-danger";\nconst id = "#section";\n',
    )
    assert lint_web_colours.scan_file(f) == []


def test_token_file_is_skipped(tmp_path: Path) -> None:
    write(tmp_path, "index.css", ":root { --x: #ffffff; }\n")
    write(tmp_path, "c.css", ".y { color: #fff; }\n")
    assert [p.name for p in lint_web_colours.web_sources(tmp_path)] == ["c.css"]


def test_the_web_app_is_clean() -> None:
    root = Path(__file__).resolve().parents[2]
    assert lint_web_colours.main([str(root / "apps" / "web" / "src")]) == 0
