"""Tier definitions and the feature ranking, from the offline replay (no network, no spend).

A feature is carried forward only when its designed fixture passes the positive control (it fires) and shadow changes no
byte. The ranking is an ESTIMATE of dollars saved per pass over the fixtures at the manifest model's catalog rates:
  rewriting layers   chars removed / 3.5 per token, at the fresh input rate (3.5 is the repo's deliberately high chars-per-token);
  cache layers       prefix tokens x (calls - 1) x (input - cache-read rate), less the one write premium.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import baseline_plan as P  # noqa: E402

CPT = 3.5
NEGATIVE_CONTROL = "prefetch"          # an observer: records what it would predict, claims no saving, changes no byte


def passing(report: dict) -> set:
    """Designed features that fire AND whose shadow is byte-equal on every fixture that designed them."""
    ok, bad = set(), set()
    for rec in report["fixtures"].values():
        for fid, d in rec["designed"].items():
            (ok if d.get("fires") and d.get("shadow_byte_equal") else bad).add(fid)
    return ok - bad


def rank_features(report: dict, fixtures, pricing, model_id: str) -> list:
    r = pricing.rates_for(pricing.resolve_model(model_id))
    r_in, r_read, r_write = r["in"] / 1e6, r["cacheRead"] / 1e6, r["cacheWrite"] / 1e6
    est = {}
    by_id = {f.task_id: f for f in fixtures}
    for tid, rec in report["fixtures"].items():
        for fid, d in rec["designed"].items():
            if not (d.get("fires") and d.get("shadow_byte_equal")):
                continue
            if d["chars_removed"] > 0:
                usd = d["chars_removed"] / CPT * r_in
            else:
                prefix = len(by_id[tid].system) / CPT
                usd = prefix * (rec["n_bodies"] - 1) * (r_in - r_read) - prefix * (r_write - r_in)
            est[fid] = est.get(fid, 0.0) + usd
    return sorted(((f, round(u, 6)) for f, u in est.items() if f in passing(report)), key=lambda x: (-x[1], x[0]))


def tier_spec(tier: str, fixtures, report: dict, ranking: list, seed: int, sd_d=0.15, delta=0.10, m=8) -> dict:
    """{tasks, reps, arms, features, sizing} for smoke | pilot | paired."""
    top = [f for f, _ in ranking]
    if tier == "smoke":
        task = next(f for f in fixtures if f.task_id == "qa-json-01")
        feat = "schema_delta"
        arms = P.make_arms([feat], [feat], NEGATIVE_CONTROL, [feat])
        return {"tasks": [task], "reps": 1, "arms": arms, "features": [feat], "sizing": None}
    if tier == "pilot":
        tasks = P.pick_pilot_tasks(fixtures, top[0])
        arms = P.make_arms([top[0]], [], None, [], harm=False)
        return {"tasks": tasks, "reps": 3, "arms": arms, "features": [top[0]], "sizing": None}
    ok = [f for f in fixtures if all(e in set(top) for e in f.expected_features)]
    feats = top[:m]
    arms = P.make_arms(feats, feats[:2], NEGATIVE_CONTROL, feats[:3])
    sizing = P.pairs_needed(sd_d=sd_d, delta=delta, m=len(feats) or m)
    reps = -(-sizing["n_pairs"] // len(ok))
    return {"tasks": ok, "reps": reps, "arms": arms, "features": feats, "sizing": sizing}
