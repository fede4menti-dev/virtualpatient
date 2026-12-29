"""Every URL a browser test mocks must be a URL the app actually calls.

A `page.route("**/api/v1/demo/interaction", ...)` that nobody calls is silent: the test
goes on and reads whatever the real server, or the absence of one, produces. That is how
M-55 happened, and M-36 and M-53 before it in the other direction. The app's own URLs are
in the `fetch("...")` calls under apps/web/src, so a mocked path that is not among them is
a typo, not a choice.

Query strings and the `**` prefix are stripped before comparing. A path that is genuinely
not the app's own, such as a third-party URL or a deliberately wrong one used to prove a
failure path, says so in a `route-ok:` comment on the same line.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WEB = ROOT / "apps/web/src"
E2E = [ROOT / "apps/web/e2e", ROOT / "apps/web/e2e-storybook"]

# Not only `fetch("...")`: a path is often a `const BASE = "/api/v1/patients"` with the
# rest appended, so every API-shaped string literal in the app counts as a URL it may call.
_FETCH = re.compile(r"""[`"'](/(?:api|health)[A-Za-z0-9/_.-]*)""")
# Any API-shaped string in a spec, not only one sitting inside a `.route(` call: the mock
# that caused M-55 was a `api: "**/api/v1/demo/interaction"` field in a table of cases,
# which a `.route(`-anchored pattern cannot see.
_ROUTE = re.compile(r"""[`"'](\*{0,2}/(?:api|health)[A-Za-z0-9/_.*-]*)""")
# `const BASE = "/api/v1/patients"`, so a template built on it can be resolved.
_BINDING = re.compile(r"""\b(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=\s*["'`](/[^"'`]*)["'`]""")
# Any template literal, so `${BASE}/${id}/runs` can be turned into /api/v1/patients/*/runs.
_TEMPLATE = re.compile(r"`([^`]*)`")
_HOLE = re.compile(r"\$\{[^}]*\}")

#: Below this many, the scan has clearly looked in the wrong place.
LEAST_URLS = 10


def app_urls() -> set[str]:
    """Every API-shaped path the app has a literal for."""
    out: set[str] = set()
    for pattern in ("*.ts", "*.tsx"):
        for p in WEB.rglob(pattern):
            text = p.read_text()
            for m in _FETCH.finditer(text):
                out.add(m.group(1).split("?")[0].rstrip("/"))
            bound = {k: v for k, v in _BINDING.findall(text)}
            for raw in _TEMPLATE.findall(text):
                if "${" not in raw:
                    continue
                filled = raw
                for name, value in bound.items():
                    filled = filled.replace("${" + name + "}", value)
                filled = _HOLE.sub("*", filled)
                if filled.startswith("/api") or filled.startswith("/health"):
                    out.add(filled.split("?")[0].rstrip("/"))
    return out


def _same(app_path: str, mocked: str) -> bool:
    """Equal, treating a `*` on either side as standing for one whole segment."""
    a, b = app_path.split("/"), mocked.split("/")
    if len(a) != len(b):
        return False
    return all(x == y or "*" in x or "*" in y for x, y in zip(a, b, strict=True))


def _mocked(line: str) -> str | None:
    m = _ROUTE.search(line)
    if m is None or "route-ok:" in line:
        return None
    return m.group(1).split("?")[0].rstrip("/")


def findings() -> list[str]:
    urls = app_urls()
    bad: list[str] = []
    for folder in E2E:
        if not folder.exists():
            continue
        for p in sorted(folder.rglob("*.ts")):
            for n, line in enumerate(p.read_text().split("\n"), 1):
                pattern = _mocked(line)
                if pattern is None:
                    continue
                path = pattern.removeprefix("**")
                # A pattern may end in a wildcard to catch a path with an id on the end.
                stem = path.rstrip("*").rstrip("/")
                # The mock must name a path the app has a literal for, or a prefix of one.
                # A mock that merely EXTENDS a known path with a word of its own is the
                # failure this guard exists for: "/api/v1/demo/interaction" extends the
                # real "/api/v1/demo" and is still a URL nothing ever requests (M-55).
                # A path the app assembles from pieces says so with a route-ok: comment.
                if any(_same(u, stem) or u.startswith(stem + "/") for u in urls):
                    continue
                bad.append(
                    f"{p.relative_to(ROOT)}:{n}: mocks {pattern!r}, which the app never "
                    "calls. Copy the URL from the fetch( line in apps/web/src, or say why "
                    "with a `route-ok:` comment on this line."
                )
    return bad


def main() -> int:
    # Guards the guard: a wrong ROOT, or a renamed folder, would make every check vacuous
    # and print OK forever. That is the failure mode this whole file exists to stop.
    urls = app_urls()
    if len(urls) < LEAST_URLS:
        print(f"e2e-routes: only found {len(urls)} fetch URLs under {WEB}; check the path")
        return 1
    if not any(f.exists() for f in E2E):
        print(f"e2e-routes: no browser tests found at {E2E}")
        return 1
    bad = findings()
    if not bad:
        print("e2e-routes: OK")
        return 0
    for b in bad:
        print(b)
    print(f"\n{len(bad)} mocked URL(s) the app never calls.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
