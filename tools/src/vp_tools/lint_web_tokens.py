"""Design-token guard for the web app (UI brief §3: "a lint rule that bans hard-coded colours,
font sizes, spacing and radii in components").

Tokens live only in ``apps/web/src/design/`` (``tokens.json`` and the generated ``tokens.css``).
Every other ``.ts``, ``.tsx`` and ``.css`` file under ``apps/web/src`` is checked for:

* raw colours: ``#rgb``/``#rrggbb``, ``rgb()``, ``hsl()``, ``oklch()``;
* Tailwind classes off the token scales: text sizes other than xs/sm/base/lg/xl/2xl, radii
  other than sm/md/full/none, font weights other than normal/medium/semibold, shadows other
  than popover/none, padding/margin/gap/space steps off the 4 px grid (0, 1, 2, 3, 4, 6, 8, 12),
  and arbitrary ``-[...]`` values for colour, size, spacing or radius;
* inline styles that set font size, weight, radius, padding, margin or gap to a number;
* CSS declarations of those properties with a length that is not a token (``var(...)``),
  ``0`` or a 1 px hairline.

A line can opt out with a ``tokens-ok:`` comment that gives the reason.
"""

import re
import sys
from pathlib import Path

from vp_tools.common import Finding, repo_root, report

TOKENS_DIR = "design"
SUFFIXES = frozenset({".ts", ".tsx", ".css"})
OPT_OUT = "tokens-ok:"

RAW_COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab|lab|lch)\(")
# Class-name boundaries: start of string, whitespace, quote, backtick, or a variant colon.
B = r"(?:(?<=[\s\"'`:{])|^)"
BAD_CLASSES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(B + r"text-(?:[3-9]xl)\b"), "text size off the type scale (xs to 2xl)"),
    (
        re.compile(B + r"rounded(?:-[trblse]{1,2})?(?:-(?:xs|lg|xl|2xl|3xl|4xl)\b|(?=[\s\"'`]|$))"),
        "radius off the token scale (rounded-sm, rounded-md, rounded-full)",
    ),
    (
        re.compile(B + r"font-(?:thin|extralight|light|bold|extrabold|black)\b"),
        "font weight not 400/500/600",
    ),
    (
        re.compile(B + r"shadow-(?:2xs|xs|sm|md|lg|xl|2xl|inner)\b"),
        "shadow other than shadow-popover",
    ),
    (
        re.compile(
            B + r"-?(?:p[xytrblse]?|m[xytrblse]?|gap(?:-[xy])?|space-[xy])-"
            r"(?!(?:0|1|2|3|4|6|8|12)(?![\d.]))"
            r"(?:\d+(?:\.\d+)?)\b"
        ),
        "spacing off the 4 px grid (0, 1, 2, 3, 4, 6, 8, 12)",
    ),
    (
        re.compile(
            B + r"-?(?:text|bg|border(?:-[trblxyse])?|fill|stroke|ring|outline|decoration|divide|"
            r"from|via|to|shadow|accent|caret|placeholder|rounded(?:-[trblse]{1,2})?|"
            r"p[xytrblse]?|m[xytrblse]?|gap(?:-[xy])?|space-[xy]|leading|tracking|font)-\["
        ),
        "arbitrary value: use a named token",
    ),
)
INLINE_STYLE = re.compile(
    r"\b(?:fontSize|fontWeight|borderRadius|padding\w*|margin\w*|gap|rowGap|columnGap)\s*:\s*[\"'`]?-?\d"
)
CSS_PROP = re.compile(
    r"(?:^|[{;\s])(font-size|font-weight|border-radius|padding[-a-z]*|margin[-a-z]*|gap|row-gap|"
    r"column-gap)\s*:\s*([^;}]+)"
)
CSS_LENGTH = re.compile(r"(?<![\w-])-?\d*\.?\d+(?:px|rem|em)\b")
CSS_WEIGHT = re.compile(r"^\s*\d{3}\s*$")


def _css_problems(line: str) -> list[str]:
    out: list[str] = []
    for m in CSS_PROP.finditer(line):
        prop, value = m.group(1), m.group(2)
        bare = re.sub(r"var\([^)]*\)", "", value)
        if prop == "font-weight":
            if CSS_WEIGHT.match(bare):
                out.append("font weight must be a token (var(--font-weight-...))")
            continue
        lengths = [x for x in CSS_LENGTH.findall(bare) if x not in {"1px", "-1px"}]
        if lengths:
            out.append(
                f"{prop} {lengths[0]!r} is not a token: use var(--spacing), --text-*, --radius-*"
            )
    return out


COMMENT_STARTS = ("//", "/*", "*")


def scan_file(path: Path, display: str | None = None) -> list[Finding]:
    disp = display or str(path)
    out: list[Finding] = []
    is_css = path.suffix == ".css"
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if OPT_OUT in line:
            continue
        m = RAW_COLOUR.search(line)
        if m:
            out.append(Finding(disp, i, f"raw colour {m.group(0)!r}: use a design token"))
        if is_css:
            out.extend(Finding(disp, i, p) for p in _css_problems(line))
            continue
        if line.lstrip().startswith(COMMENT_STARTS):
            continue  # prose in a comment, not a class list
        for pattern, message in BAD_CLASSES:
            hit = pattern.search(line)
            if hit:
                out.append(Finding(disp, i, f"{hit.group(0).strip()!r}: {message}"))
        hit = INLINE_STYLE.search(line)
        if hit:
            out.append(Finding(disp, i, f"inline {hit.group(0)!r}: use a token class"))
    return out


# Generated data files hold prose, not class names: an assumption that says "rounded down to
# whole years" is not a radius off the token scale.
GENERATED = ("ui/assumptions.ts",)


def web_sources(src: Path) -> list[Path]:
    return sorted(
        p
        for p in src.rglob("*")
        if p.suffix in SUFFIXES
        and p.is_file()
        and TOKENS_DIR not in p.relative_to(src).parts[:-1]
        and p.relative_to(src).as_posix() not in GENERATED
    )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = repo_root()
    src = Path(args[0]) if args else root / "apps" / "web" / "src"
    findings: list[Finding] = []
    for f in web_sources(src):
        findings.extend(scan_file(f, str(f.relative_to(root)) if f.is_relative_to(root) else None))
    return report(findings, "web-tokens")


if __name__ == "__main__":
    raise SystemExit(main())
