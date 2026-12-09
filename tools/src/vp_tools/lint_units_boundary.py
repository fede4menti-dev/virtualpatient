"""Units boundary guard (DES-002): raw floats are banned at public module boundaries.

Flags, in public functions/methods and public class attributes of every runtime package:
``float``, ``complex``, ``Decimal``, numpy ``ndarray``/``NDArray`` and containers of them,
in parameter, return or attribute annotations. ``int`` is allowed (counts, versions, indices).

A deliberate exception needs ``# units-ok: <reason>`` on the def/attribute line or on the
lines just above it (decorators included).
"""

import ast
import sys
from pathlib import Path

from vp_tools.common import Finding, has_marker, python_files, repo_root, report

BANNED_NAMES = frozenset({"float", "complex", "Decimal", "ndarray", "NDArray"})
MARKER = "# units-ok:"
EXCLUDED_PACKAGES = frozenset({"vp_tools"})


def _banned_in(annotation: ast.expr | None) -> str | None:
    if annotation is None:
        return None
    for node in ast.walk(annotation):
        if isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            return node.id
        if isinstance(node, ast.Attribute) and node.attr in BANNED_NAMES:
            return node.attr
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and any(b in node.value for b in BANNED_NAMES)
        ):
            return node.value
    return None


def _is_public(name: str) -> bool:
    return not name.startswith("_")


def _first_line(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> int:
    lines = [d.lineno for d in node.decorator_list] + [node.lineno]
    return min(lines) - 1  # allow the marker on the line just above


def _check_function(
    fn: ast.FunctionDef | ast.AsyncFunctionDef, lines: list[str], disp: str, owner: str
) -> list[Finding]:
    if has_marker(lines, _first_line(fn), fn.lineno, MARKER):
        return []
    out: list[Finding] = []
    a = fn.args
    params = [*a.posonlyargs, *a.args, *a.kwonlyargs]
    params += [p for p in (a.vararg, a.kwarg) if p is not None]
    for p in params:
        bad = _banned_in(p.annotation)
        if bad:
            out.append(Finding(disp, fn.lineno, f"{owner}{fn.name}: parameter '{p.arg}' is {bad}"))
    bad = _banned_in(fn.returns)
    if bad:
        out.append(Finding(disp, fn.lineno, f"{owner}{fn.name}: returns {bad}"))
    return out


def scan_file(path: Path, display: str | None = None) -> list[Finding]:
    disp = display or str(path)
    if not _is_public(path.stem) and path.stem != "__init__":
        return []
    src = path.read_text(encoding="utf-8")
    lines = src.splitlines()
    tree = ast.parse(src, filename=str(path))
    out: list[Finding] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and _is_public(node.name):
            out.extend(_check_function(node, lines, disp, ""))
        elif isinstance(node, ast.ClassDef) and _is_public(node.name):
            for item in node.body:
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                    if _is_public(item.name) or item.name == "__init__":
                        out.extend(_check_function(item, lines, disp, f"{node.name}."))
                elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                    if not _is_public(item.target.id):
                        continue
                    bad = _banned_in(item.annotation)
                    if bad and not has_marker(lines, item.lineno - 1, item.lineno, MARKER):
                        msg = f"{node.name}.{item.target.id}: attribute is {bad}"
                        out.append(Finding(disp, item.lineno, msg))
    return out


def default_targets(root: Path) -> list[Path]:
    dirs = sorted((root / "packages").glob("*/src")) + sorted((root / "apps").glob("*/src"))
    return [d for d in dirs if not any((d / p).exists() for p in EXCLUDED_PACKAGES)]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = repo_root()
    targets = [Path(a) for a in args] if args else default_targets(root)
    findings: list[Finding] = []
    for f in python_files(targets):
        findings.extend(scan_file(f, str(f.relative_to(root)) if f.is_relative_to(root) else None))
    return report(findings, "units-boundary")


if __name__ == "__main__":
    raise SystemExit(main())
