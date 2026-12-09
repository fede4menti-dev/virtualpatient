"""SPEC rule 1 guard: no numeric literals in engine packages (DES-011).

Physiological, pharmacological and clinical numbers must come from the Evidence KB.
Allowed without comment: 0 and 1 (structural). Anything else needs an inline
``# literal-ok: <reason>`` that a reviewer checks.
"""

import ast
import sys
from pathlib import Path

from vp_tools.common import Finding, has_marker, python_files, repo_root, report

ENGINE_PACKAGES = (
    "patient",
    "drug",
    "routes",
    "pk",
    "pd",
    "immune",
    "ddi",
    "safety",
    "uncertainty",
    "validation",
)
ALLOWED = frozenset({0, 1})
MARKER = "# literal-ok:"


def scan_file(path: Path, display: str | None = None) -> list[Finding]:
    src = path.read_text(encoding="utf-8")
    lines = src.splitlines()
    tree = ast.parse(src, filename=str(path))
    out: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or isinstance(node.value, bool):
            continue
        if not isinstance(node.value, int | float | complex):
            continue
        if node.value in ALLOWED:
            continue
        end = node.end_lineno or node.lineno
        if has_marker(lines, node.lineno, end, MARKER):
            continue
        out.append(
            Finding(
                display or str(path),
                node.lineno,
                f"numeric literal {node.value!r} in engine code: source it from the Evidence KB "
                f"or justify with '{MARKER} <reason>'",
            )
        )
    return out


def default_targets(root: Path) -> list[Path]:
    return [root / "packages" / p / "src" for p in ENGINE_PACKAGES]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = repo_root()
    targets = [Path(a) for a in args] if args else default_targets(root)
    findings: list[Finding] = []
    for f in python_files(targets):
        findings.extend(scan_file(f, str(f.relative_to(root)) if f.is_relative_to(root) else None))
    return report(findings, "no-literals")


if __name__ == "__main__":
    raise SystemExit(main())
