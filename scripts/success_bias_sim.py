#!/usr/bin/env python3
"""Price the success-bias trigger by simulation (docs/infra-savings/<date>-success-bias.md).

Question: how often does a rule PROMOTE a cheaper tier that is in fact worse? Two rules, both run
from `cli/assets/gateway/app/success_bias.py` so the numbers come from the code under test:

  spec   the owner's rule, taken literally: the cheap tier's rolling 50-outcome success rate is
         within 3 points of the dear tier's for 50 consecutive steps (`success_bias.spec_trigger`).
  shipped  looks every 50 cheap-arm outcomes, one-sided Newcombe-Wilson bound on the difference,
         promote only when its lower end clears -3 points (`success_bias.fold_cell`).

Everything here is SIMULATED data with assumed success rates. Nothing is measured from any user's
traffic, and no figure from this script is a claim about the real gateway. Pure standard library,
seeded, read-only.

    python3 scripts/success_bias_sim.py [--reps 400] [--steps 2000] [--seed 7] [--json]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "cli", "assets", "gateway", "app"))
import success_bias as sb  # noqa: E402

GRID = ((0.90, 0.0), (0.90, -0.03), (0.90, -0.05), (0.90, -0.10), (0.90, -0.20),
        (0.70, 0.0), (0.70, -0.10))


def n_required(p: float, margin: float, z: float, power_z: float = 0.8416, true_diff: float = 0.0) -> int:
    """Outcomes PER ARM for a one-sided non-inferiority test at `margin` to have power
    `power_z` when the true difference is `true_diff` (>= -margin). Normal approximation."""
    gap = margin + true_diff
    if gap <= 0:
        return 0
    return int(math.ceil((z + power_z) ** 2 * 2.0 * p * (1.0 - p) / (gap * gap)))


def _obs(i: int, kind: str, ok: bool) -> sb.Obs:
    return sb.Obs(i, float(i), f"c{i}", ("a", "explain", "cheap", "dear"), kind, ok)


def run(p_dear: float, delta: float, *, reps: int, steps: int, seed: int,
        params: sb.Params) -> dict:
    """Fraction of `reps` runs of `steps` paired outcomes in which each rule fires."""
    rng = random.Random(seed)
    p_cheap = p_dear + delta
    spec = spec2 = ship = 0
    first = []
    for _ in range(reps):
        c = [1 if rng.random() < p_cheap else 0 for _ in range(steps)]
        d = [1 if rng.random() < p_dear else 0 for _ in range(steps)]
        spec += sb.spec_trigger(c, d, window=params.window, margin=params.margin) is not None
        spec2 += sb.spec_trigger(c, d, window=params.window, margin=params.margin,
                                 two_sided=True) is not None
        obs = []
        for i in range(steps):
            obs.append(_obs(2 * i, "bias", bool(c[i])))
            obs.append(_obs(2 * i + 1, "ctrl", bool(d[i])))
        _, _, looks = sb.fold_cell(obs, ("a", "explain", "cheap", "dear"), params)
        hit = next((k for k, lk in enumerate(looks) if lk.verdict == "pass"), None)
        if hit is not None:
            ship += 1
            first.append((hit + 1) * params.window)
    first.sort()
    return {"p_dear": p_dear, "delta": delta, "reps": reps, "steps": steps,
            "spec_one_sided": spec / reps, "spec_two_sided": spec2 / reps,
            "shipped": ship / reps,
            "shipped_median_n_per_arm": first[len(first) // 2] if first else None}


def confounded(params: sb.Params, *, reps: int = 400, steps: int = 2000, seed: int = 7) -> dict:
    """A stylised selection effect (ASSUMED numbers): the cascade sends 90 % easy work to the
    cheap tier and 50 % to the dear one. On identical work the cheap tier is 8 points worse in
    both strata, yet the observed gap is small, so the literal rule fires. Randomisation removes it."""
    easy_d, hard_d, worse = 0.97, 0.80, 0.08
    obs_cheap = 0.9 * (easy_d - worse) + 0.1 * (hard_d - worse)
    obs_dear = 0.5 * easy_d + 0.5 * hard_d
    r = run(obs_dear, obs_cheap - obs_dear, reps=reps, steps=steps, seed=seed, params=params)
    return {"true_diff_on_identical_work": -worse, "observed_cheap": obs_cheap,
            "observed_dear": obs_dear, "observed_diff": obs_cheap - obs_dear,
            "spec_one_sided_fires": r["spec_one_sided"]}


def report(reps: int, steps: int, seed: int, params: "sb.Params | None" = None) -> dict:
    p = params or sb.Params()
    half = sb.newcombe_diff(45, 50, 45, 50, 1.96)[2]
    return {
        "assumed": "simulated success rates; not measured from any traffic",
        "params": {"margin": p.margin, "window": p.window, "z": p.z, "horizon": p.horizon},
        "ci95_halfwidth_at_n50_p0.9": round(half, 4),
        "n_per_arm_for_80pct_power_at_equal_rates": {
            str(m): n_required(0.9, m, p.z) for m in (0.03, 0.05, 0.10)},
        "grid": [run(pd, dl, reps=reps, steps=steps, seed=seed, params=p) for pd, dl in GRID],
        "confounded": confounded(p, reps=reps, steps=steps, seed=seed),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--reps", type=int, default=400)
    ap.add_argument("--steps", type=int, default=2000, help="paired outcomes per run")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--z", type=float, default=None, help="one-sided z per look (default: shipped)")
    ap.add_argument("--margin", type=float, default=None, help="non-inferiority margin (default 0.03)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    over = {k: v for k, v in (("z", a.z), ("margin", a.margin)) if v is not None}
    rep = report(a.reps, a.steps, a.seed, sb.Params(**{**sb.Params().__dict__, **over}))
    if a.json:
        print(json.dumps(rep, indent=2))
        return 0
    print(f"SIMULATED ({rep['assumed']}); {a.reps} runs x {a.steps} paired outcomes, seed {a.seed}")
    print(f"95% half-width of the difference at n=50 per arm, p=0.9: {rep['ci95_halfwidth_at_n50_p0.9']}")
    print("n per arm for 80% power when the rates are equal:", rep["n_per_arm_for_80pct_power_at_equal_rates"])
    print(f"{'p_dear':>7} {'true diff':>9} {'spec 1-sided':>13} {'spec 2-sided':>13} {'shipped':>8} {'median n':>9}")
    for g in rep["grid"]:
        print(f"{g['p_dear']:7.2f} {g['delta']:9.2f} {g['spec_one_sided']:13.3f} "
              f"{g['spec_two_sided']:13.3f} {g['shipped']:8.3f} {str(g['shipped_median_n_per_arm']):>9}")
    c = rep["confounded"]
    print(f"confounded (assumed strata): observed gap {c['observed_diff']:+.3f} on a true "
          f"{c['true_diff_on_identical_work']:+.2f}; spec rule fires in {c['spec_one_sided_fires']:.3f} of runs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
