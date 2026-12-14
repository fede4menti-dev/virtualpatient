"""Design tokens (UI brief §3): generated CSS, WCAG contrast check and the token lint.

Covers: REQ-098, REQ-095
"""

from pathlib import Path

import pytest

from vp_tools import design_tokens, lint_web_tokens


def write(tmp: Path, name: str, body: str) -> Path:
    p = tmp / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body, encoding="utf-8")
    return p


# --- contrast maths: WCAG 2.x reference values ---------------------------------------------


def test_contrast_black_on_white_is_21() -> None:
    assert design_tokens.contrast("#000000", "#ffffff") == pytest.approx(21.0)


def test_contrast_is_symmetric_and_one_for_equal_colours() -> None:
    assert design_tokens.contrast("#767676", "#ffffff") == pytest.approx(
        design_tokens.contrast("#ffffff", "#767676")
    )
    assert design_tokens.contrast("#123456", "#123456") == pytest.approx(1.0)


def test_contrast_grey_767676_on_white_is_the_aa_edge() -> None:
    # #767676 is the commonly cited lightest grey that passes 4.5:1 on white (4.54:1).
    assert design_tokens.contrast("#767676", "#ffffff") == pytest.approx(4.54, abs=0.01)


def test_bad_hex_raises() -> None:
    with pytest.raises(ValueError, match="rrggbb"):
        design_tokens.luminance("#fff")


def test_a_failing_pair_is_reported_for_its_theme() -> None:
    tokens = {
        "roles": {
            "light": {"a": "#777777", "b": "#ffffff"},
            "dark": {"a": "#ffffff", "b": "#000000"},
        },
        "contrast": {"text": [["a", "b"]], "ui": []},
    }
    problems = design_tokens.check_contrast(tokens)
    assert len(problems) == 1
    assert problems[0].startswith("light: a on b")


def test_the_real_tokens_pass_and_the_css_is_current() -> None:
    root = Path(__file__).resolve().parents[2]
    tokens = design_tokens.load(root)
    assert design_tokens.check_contrast(tokens) == []
    css = (root / design_tokens.TOKENS_DIR / "tokens.css").read_text("utf-8")
    assert css == design_tokens.render_css(tokens)


def test_generated_css_resets_tailwind_scales_to_the_tokens() -> None:
    root = Path(__file__).resolve().parents[2]
    css = design_tokens.render_css(design_tokens.load(root))
    for reset in ("--color-*: initial", "--text-*: initial", "--radius-*: initial"):
        assert reset in css
    assert "--text-sm: 0.875rem" in css
    assert "--radius-md: 6px" in css
    assert ':root[data-density="compact"]' in css


# --- the lint -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        'const a = "#5b7d86";',
        'const b = "rgb(1, 2, 3)";',
        '<p className="text-3xl">',
        '<p className="font-bold">',
        '<div className="rounded-xl p-4">',
        '<div className="rounded">',
        '<div className="p-5">',
        '<div className="gap-x-1.5">',
        '<div className="md:px-10">',
        '<div className="text-[13px]">',
        '<div className="bg-[var(--vp-surface)]">',
        '<div className="shadow-lg">',
        "<div style={{ fontSize: 13 }}>",
        "<div style={{ padding: '4px' }}>",
    ],
)
def test_off_token_values_are_flagged(tmp_path: Path, line: str) -> None:
    assert lint_web_tokens.scan_file(write(tmp_path, "a.tsx", line + "\n")), line


@pytest.mark.parametrize(
    "line",
    [
        '<div className="rounded-md rounded-sm rounded-full p-4 px-3 gap-2 mt-12 -mb-1">',
        '<p className="text-sm text-ink-2 font-semibold bg-surface border-line">',
        '<div className="grid-cols-[max-content_1fr] min-w-[36rem] w-11 h-7">',
        'const id = "#section";',
        "<div style={{ width: `${p}%` }}>",
        '<div className="p-5"> {/* tokens-ok: legacy, removed in step 5 */}',
    ],
)
def test_token_values_pass(tmp_path: Path, line: str) -> None:
    assert lint_web_tokens.scan_file(write(tmp_path, "b.tsx", line + "\n")) == [], line


@pytest.mark.parametrize(
    ("line", "bad"),
    [
        (".a { padding: 12px; }", True),
        (".a { font-size: 0.8125rem; }", True),
        (".a { border-radius: 0.5rem; }", True),
        (".a { font-weight: 700; }", True),
        (".a { color: #fff; }", True),
        (".a { padding: 0 calc(var(--spacing) * 3); }", False),
        (".a { font-size: var(--text-xs); }", False),
        (".a { margin-left: -1px; }", False),
        (".a { width: 40%; }", False),
    ],
)
def test_css_declarations(tmp_path: Path, line: str, bad: bool) -> None:
    assert bool(lint_web_tokens.scan_file(write(tmp_path, "c.css", line + "\n"))) is bad, line


def test_comments_are_prose_not_classes(tmp_path: Path) -> None:
    src = "/** A number rounded to 3 figures. */\n// rounded text-4xl in a comment\n"
    assert lint_web_tokens.scan_file(write(tmp_path, "c.tsx", src)) == []
    assert lint_web_tokens.scan_file(write(tmp_path, "d.tsx", 'x = "rounded";\n'))


def test_the_token_folder_is_skipped(tmp_path: Path) -> None:
    write(tmp_path, "design/tokens.css", ":root { --x: #ffffff; }\n")
    write(tmp_path, "c.css", ".y { color: var(--x); }\n")
    assert [p.name for p in lint_web_tokens.web_sources(tmp_path)] == ["c.css"]


def test_the_web_app_is_clean() -> None:
    root = Path(__file__).resolve().parents[2]
    assert lint_web_tokens.main([str(root / "apps" / "web" / "src")]) == 0
