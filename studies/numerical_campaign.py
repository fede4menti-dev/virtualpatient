"""Numerical accuracy and precision campaign for the linear PK engine.

Not a unit test: a time-boxed study that hammers the engine with random and adversarial
inputs and records every result. Arbitrary parameters, not clinical values.

Run:  uv run --with mpmath python studies/numerical_campaign.py --minutes 25 --out results.json
"""

import argparse
import json
import multiprocessing as mp
import time
import traceback
from typing import Any

import numpy as np

from vp_audit.sim_snapshot import SolverMethod, SolverSettings
from vp_pk import (
    Bolus,
    Compartment,
    Depot,
    DepotDose,
    Elimination,
    Exchange,
    Infusion,
    LinearPKModel,
    Regimen,
    simulate,
    simulate_reference,
)
from vp_pk.nca import AucMethod, auc
from vp_units import quantity as q
from vp_units import quantity_array as qa

TOLS = [(1e-4, 1e-6), (1e-6, 1e-8), (1e-8, 1e-10)]


def logu(rng: np.random.Generator, lo: float, hi: float) -> float:
    return float(10 ** rng.uniform(np.log10(lo), np.log10(hi)))


def random_case(rng: np.random.Generator, stiff: bool) -> tuple[LinearPKModel, Regimen, float]:
    n = int(rng.integers(1, 8))
    names = [f"c{i}" for i in range(n)]
    span = (0.01, 5000.0) if stiff else (1.0, 500.0)
    comps = tuple(Compartment(name=m, volume=q(logu(rng, *span), "L")) for m in names)
    elim = tuple(
        Elimination(compartment=m, clearance=q(logu(rng, 0.01, 500 if stiff else 50), "L/h"))
        for m in names
        if rng.random() < 0.5
    ) or (Elimination(compartment=names[0], clearance=q(logu(rng, 0.1, 50), "L/h")),)
    exch = tuple(
        Exchange(a=names[i], b=names[j], flow=q(logu(rng, 0.1, 5000 if stiff else 100), "L/h"))
        for i in range(n)
        for j in range(i + 1, n)
        if rng.random() < 0.6
    )
    depots = tuple(
        Depot(
            name=f"d{i}",
            target=str(rng.choice(names)),
            ka=q(logu(rng, 0.01, 1000 if stiff else 10), "1/h"),
        )
        for i in range(int(rng.integers(0, 3)))
    )
    model = LinearPKModel(compartments=comps, eliminations=elim, exchanges=exch, depots=depots)
    horizon = float(rng.choice([24, 72, 168]))
    doses: list[Any] = []
    for _ in range(int(rng.integers(1, 9))):
        t0 = q(float(rng.uniform(0, horizon)), "h")
        amt = q(logu(rng, 0.01, 2000), "mg")
        kinds = ["bolus", "infusion"] + (["depot"] if depots else [])
        k = rng.choice(kinds)
        if k == "bolus":
            doses.append(Bolus(time=t0, amount=amt, compartment=str(rng.choice(names))))
        elif k == "infusion":
            doses.append(
                Infusion(
                    start=t0,
                    duration=q(logu(rng, 0.01, 24), "h"),
                    amount=amt,
                    compartment=str(rng.choice(names)),
                )
            )
        else:
            doses.append(
                DepotDose(
                    time=t0,
                    amount=amt,
                    depot=depots[int(rng.integers(len(depots)))].name,
                    bioavailability=q(float(rng.uniform(0, 1)), "dimensionless"),
                )
            )
    return model, Regimen(doses=tuple(doses)), horizon


def eig_spread(model: LinearPKModel) -> float:
    from vp_pk.engine import _build

    k = _build(model).k
    ev = np.abs(np.linalg.eigvals(k))
    ev = ev[ev > 1e-12]
    return float(ev.max() / ev.min()) if ev.size else 1.0


def one_random(seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    stiff = bool(rng.random() < 0.5)
    model, reg, horizon = random_case(rng, stiff)
    t = qa(np.linspace(0, horizon, 241), "h")
    out: dict[str, Any] = {
        "seed": seed,
        "stiff": stiff,
        "n": len(model.compartments),
        "doses": len(reg.doses),
    }
    try:
        out["spread"] = eig_spread(model)
        ref = simulate_reference(model, reg, t)
        scale = float(ref.dosed.to("mg").magnitude.max()) or 1.0
        out["runs"] = []
        for method in SolverMethod:
            for rtol, atol in TOLS:
                s = SolverSettings(method=method, rtol=rtol, atol=atol, solver_units="mg_L_h")
                t0 = time.perf_counter()
                try:
                    r = simulate(model, reg, t, s)
                except Exception as e:
                    out["runs"].append(
                        {
                            "method": method.value,
                            "rtol": rtol,
                            "error": f"{type(e).__name__}: {e}"[:200],
                        }
                    )
                    continue
                dt = time.perf_counter() - t0
                true = (
                    max(
                        float(np.max(np.abs(r.amounts[m].magnitude - ref.amounts[m].magnitude)))
                        for m in model.compartment_names
                    )
                    / scale
                )
                est = (
                    float(r.numerical_error_estimate.magnitude)
                    if r.numerical_error_estimate is not None
                    else None
                )
                again = simulate(model, reg, t, s)
                identical = all(
                    np.array_equal(r.amounts[m].magnitude, again.amounts[m].magnitude)
                    for m in model.compartment_names
                )
                out["runs"].append(
                    {
                        "method": method.value,
                        "rtol": rtol,
                        "true_err": true,
                        "est": est,
                        "mass_bal": float(r.max_mass_balance_error.magnitude),
                        "seconds": dt,
                        "identical_rerun": identical,
                        "exact_segments": r.exact_segments,
                    }
                )
    except Exception:
        out["crash"] = traceback.format_exc()[-600:]
    return out


def steady_state_study() -> list[dict[str, Any]]:
    """q12h bolus for 28 days. Exact trough before dose N+1 (one compartment):
    C_trough,N = (D/V) · e^(−kτ) · (1 − e^(−N k τ)) / (1 − e^(−k τ))"""
    rows = []
    for v, cl in [(10.0, 1.0), (50.0, 10.0), (100.0, 0.5), (5.0, 20.0)]:
        k = cl / v
        tau, n_doses, d = 12.0, 56, 100.0
        model = LinearPKModel(
            compartments=(Compartment(name="c", volume=q(v, "L")),),
            eliminations=(Elimination(compartment="c", clearance=q(cl, "L/h")),),
        )
        reg = Regimen(
            doses=tuple(
                Bolus(time=q(i * tau, "h"), amount=q(d, "mg"), compartment="c")
                for i in range(n_doses)
            )
        )
        trough_times = np.array([(i + 1) * tau - 1e-9 for i in range(n_doses)])
        t = qa(trough_times, "h")
        for method in SolverMethod:
            s = SolverSettings(method=method, rtol=1e-8, atol=1e-10, solver_units="mg_L_h")
            r = simulate(model, reg, t, s)
            nn = np.arange(1, n_doses + 1)
            exact = (
                (d / v)
                * np.exp(-k * (tau - 1e-9))
                * (1 - np.exp(-nn * k * tau))
                / (1 - np.exp(-k * tau))
            )
            got = r.concentrations["c"].to("mg/L").magnitude
            rows.append(
                {
                    "V": v,
                    "CL": cl,
                    "method": method.value,
                    "max_rel_err_trough": float(np.max(np.abs(got - exact) / exact)),
                    "est": float(r.numerical_error_estimate.magnitude),
                }
            )
    return rows


def reference_vs_mpmath() -> list[dict[str, Any]]:
    """Check the exact (expm) reference against 50-digit arithmetic on stiff random systems."""
    import mpmath as mpm

    from vp_pk.engine import _build

    mpm.mp.dps = 50
    rows = []
    rng = np.random.default_rng(12345)
    for i in range(30):
        model, _, _ = random_case(rng, stiff=True)
        k = _build(model).k
        y0 = np.zeros(k.shape[0])
        y0[0] = 100.0
        for h in (0.1, 10.0, 100.0):
            from scipy.linalg import expm

            fast = expm(k * h) @ y0
            km = mpm.matrix(k.tolist())
            exact = mpm.expm(km * h) * mpm.matrix(y0.tolist())
            ex = np.array([float(exact[j]) for j in range(k.shape[0])])
            rows.append(
                {
                    "case": i,
                    "h": h,
                    "spread": eig_spread(model),
                    "max_abs_err_mg": float(np.max(np.abs(fast - ex))),
                }
            )
    return rows


def sampling_study() -> list[dict[str, Any]]:
    """AUC error from sparse sampling vs solver error (oral one-compartment, exact Bateman AUC)."""
    rows = []
    v, cl, ka, d, end = 40.0, 5.0, 1.2, 500.0, 48.0
    k = cl / v
    exact = d * ka / (v * (ka - k)) * ((1 - np.exp(-k * end)) / k - (1 - np.exp(-ka * end)) / ka)
    model = LinearPKModel(
        compartments=(Compartment(name="c", volume=q(v, "L")),),
        eliminations=(Elimination(compartment="c", clearance=q(cl, "L/h")),),
        depots=(Depot(name="g", target="c", ka=q(ka, "1/h")),),
    )
    reg = Regimen(
        doses=(
            DepotDose(
                time=q(0, "h"), amount=q(d, "mg"), depot="g", bioavailability=q(1, "dimensionless")
            ),
        )
    )
    designs = {
        "dense_481": np.linspace(0, end, 481),
        "typical_12": np.array([0, 0.25, 0.5, 1, 1.5, 2, 3, 4, 6, 8, 12, 24, 48.0]),
        "sparse_6": np.array([0, 1, 2, 4, 8, 24, 48.0]),
        "very_sparse_4": np.array([0, 2, 12, 48.0]),
    }
    s = SolverSettings(method=SolverMethod.BDF, rtol=1e-8, atol=1e-10, solver_units="mg_L_h")
    for name, tt in designs.items():
        r = simulate(model, reg, qa(tt, "h"), s)
        c = np.clip(
            r.concentrations["c"].to("mg/L").magnitude, 0, None
        )  # study only: noise is ~1e-14
        for m in AucMethod:
            a = auc(qa(tt, "h"), qa(c, "mg/L"), m).to("mg*h/L").magnitude
            rows.append(
                {
                    "design": name,
                    "samples": len(tt),
                    "method": m.value,
                    "rel_err": float((a - exact) / exact),
                }
            )
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=25)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    deadline = time.time() + args.minutes * 60
    res: dict[str, Any] = {}
    t0 = time.time()
    res["steady_state"] = steady_state_study()
    res["sampling"] = sampling_study()
    res["reference_vs_mpmath"] = reference_vs_mpmath()
    print(f"fixed studies done in {time.time() - t0:.0f}s", flush=True)
    random_rows: list[dict[str, Any]] = []
    seed = 0
    with mp.get_context("spawn").Pool(4, maxtasksperchild=50) as pool:
        while time.time() < deadline:
            batch = list(range(seed, seed + 16))
            seed += 16
            # per-case hard timeout: a hang is a finding, not a stall
            asyncs = [pool.apply_async(one_random, (s,)) for s in batch]
            for s, a in zip(batch, asyncs, strict=True):
                try:
                    random_rows.append(a.get(timeout=120))
                except mp.TimeoutError:
                    random_rows.append({"seed": s, "hang": True})
            with open(args.out, "w") as f:
                json.dump({**res, "random": random_rows}, f)
            print(
                f"{len(random_rows)} random cases, {(deadline - time.time()) / 60:.1f} min left",
                flush=True,
            )
    res["random"] = random_rows
    with open(args.out, "w") as f:
        json.dump(res, f)


if __name__ == "__main__":
    main()
