"""Design-token guard for the web app (docs/DESIGN_SYSTEM.md rule P10 "use my design system").

Colour values live only in ``apps/web/src/index.css`` (the token file). Any other source file
under ``apps/web/src`` that writes a raw colour (``#rgb``/``#rrggbb``, ``rgb()``, ``rgba()``,
``hsl()``, ``hsla()``, ``oklch()``) is reported. Components use the tokens instead
(``var(--vp-...)`` or the Tailwind colour names defined in the token file).
"""

import re
import sys
from pathlib import Path

from vp_tools.common import Finding, repo_root, report

RAW_COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch)\(")
TOKENS_CSS = "index.css"
SUFFIXES = frozenset({".ts", ".tsx", ".css"})


def scan_file(path: Path, display: str | None = None) -> list[Finding]:
    disp = display or str(path)
    out: list[Finding] = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        m = RAW_COLOUR.search(line)
        if m:
            out.append(
                Finding(disp, i, f"raw colour {m.group(0)!r}: use a design token from {TOKENS_CSS}")
            )
    return out


def web_sources(src: Path) -> list[Path]:
    return sorted(
        p for p in src.rglob("*") if p.suffix in SUFFIXES and p.name != TOKENS_CSS and p.is_file()
    )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = repo_root()
    src = Path(args[0]) if args else root / "apps" / "web" / "src"
    findings: list[Finding] = []
    for f in web_sources(src):
        findings.extend(scan_file(f, str(f.relative_to(root)) if f.is_relative_to(root) else None))
    return report(findings, "web-colours")


if __name__ == "__main__":
    raise SystemExit(main())
