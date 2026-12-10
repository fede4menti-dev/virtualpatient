"""Summarise numerical_campaign.py output. Usage: python studies/analyse_campaign.py results.json"""

import json
import sys
from collections import defaultdict

import numpy as np


def pct(xs: list[float], p: float) -> float:
    return float(np.percentile(xs, p)) if xs else float("nan")


def main(path: str) -> None:
    d = json.load(open(path))
    rnd = d["random"]
    hangs = [r["seed"] for r in rnd if r.get("hang")]
    crashes = [r for r in rnd if "crash" in r]
    print(f"random cases: {len(rnd)}  hangs: {len(hangs)} {hangs[:10]}  crashes: {len(crashes)}")
    for c in crashes[:3]:
        print("CRASH seed", c["seed"], c["crash"][-300:])
    groups: dict[tuple[str, float, bool], list[dict]] = defaultdict(list)
    for r in rnd:
        for run in r.get("runs", []):
            groups[(run["method"], run["rtol"], r["stiff"])].append(
                {**run, "spread": r.get("spread", 1)}
            )
    print(
        "\nmethod rtol stiff | n  fails | true err p50 p95 max | >1e-6 | est/true p5 p50 | mass max | bit-identical | sec p50 p95 max | exact segs"
    )
    for key in sorted(groups):
        rows = groups[key]
        ok = [x for x in rows if "error" not in x]
        fails = [x for x in rows if "error" in x]
        te = [x["true_err"] for x in ok]
        ratio = [
            x["est"] / x["true_err"] for x in ok if x["true_err"] > 1e-13 and x["est"] is not None
        ]
        sec = [x["seconds"] for x in ok]
        print(
            f"{key[0]:6} {key[1]:.0e} {key[2]!s:5} | {len(rows):4} {len(fails):3} | "
            f"{pct(te, 50):.1e} {pct(te, 95):.1e} {max(te or [np.nan]):.1e} | {sum(t > 1e-6 for t in te):4} | "
            f"{pct(ratio, 5):.2f} {pct(ratio, 50):.2f} | {max([x['mass_bal'] for x in ok] or [0]):.1e} | "
            f"{all(x['identical_rerun'] for x in ok)} | {pct(sec, 50):.2f} {pct(sec, 95):.2f} {max(sec or [0]):.1f} | "
            f"{sum(x['exact_segments'] for x in ok)}"
        )
        for f in fails[:2]:
            print("   FAIL:", f["error"][:150])
    # worst cases
    worst = sorted(
        (
            (run["true_err"], r["seed"], run["method"], run["rtol"], r.get("spread"))
            for r in rnd
            for run in r.get("runs", [])
            if "true_err" in run
        ),
        reverse=True,
    )[:8]
    print("\nworst true errors (err, seed, method, rtol, stiffness ratio):")
    for w in worst:
        print("  %.2e seed=%d %s rtol=%.0e spread=%.1e" % w)
    under = sorted(
        (run["est"] / run["true_err"], r["seed"], run["method"], run["rtol"], run["true_err"])
        for r in rnd
        for run in r.get("runs", [])
        if run.get("true_err", 0) > 1e-10 and run.get("est") is not None
    )[:8]
    print("\nworst under-estimates (est/true, seed, method, rtol, true err):")
    for u in under:
        print("  %.3f seed=%d %s rtol=%.0e true=%.1e" % u)
    sp = [r["spread"] for r in rnd if "spread" in r]
    print(f"\nstiffness ratio |λmax/λmin|: p50 {pct(sp, 50):.1e}  max {max(sp or [0]):.1e}")


if __name__ == "__main__":
    main(sys.argv[1])
