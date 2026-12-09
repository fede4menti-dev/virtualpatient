"""Shared helpers for the guard tools."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, order=True)
class Finding:
    path: str
    line: int
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.message}"


def repo_root() -> Path:
    """Nearest parent directory that contains SPEC.md."""
    here = Path.cwd().resolve()
    for p in (here, *here.parents):
        if (p / "SPEC.md").is_file():
            return p
    raise SystemExit("could not find repository root (no SPEC.md above the current directory)")


def python_files(dirs: list[Path]) -> list[Path]:
    out: list[Path] = []
    for d in dirs:
        if d.is_file() and d.suffix == ".py":
            out.append(d)
        elif d.is_dir():
            out.extend(sorted(p for p in d.rglob("*.py") if "tests" not in p.parts))
    return out


def has_marker(lines: list[str], first: int, last: int, marker: str) -> bool:
    """True if any 1-based line in [first, last] carries ``marker`` followed by a reason."""
    for i in range(max(first, 1), min(last, len(lines)) + 1):
        text = lines[i - 1]
        idx = text.find(marker)
        if idx != -1 and text[idx + len(marker) :].strip():
            return True
    return False


def report(findings: list[Finding], what: str) -> int:
    for f in sorted(findings):
        print(f)
    if findings:
        print(f"\n{len(findings)} {what} finding(s).")
        return 1
    print(f"{what}: OK")
    return 0
