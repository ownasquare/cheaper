"""Arms, randomised Latin-square blocks and pilot sizing for the baseline (docs/attribution/baseline-protocol.md).

One BLOCK is one (task, repetition) pair; every arm runs once inside it, so arms are paired on the same task and spread
over time. Block order is shuffled from the recorded seed; the arm order inside block b is the cyclic Latin square
`base[(i + b) % n_arms]` of a seeded base permutation, so over any `n_arms` consecutive blocks every arm takes every
position exactly once. Everything here is a pure function of the seed.
"""
from __future__ import annotations

import math
import random
from statistics import NormalDist

PILOT_ARMS_NOTE = "A0, A1, A2 and the highest-estimate F_k"


def make_arms(feature_ids, shadow_ids, negative_id, bundle_ids, harm=True) -> list:
    arms = [{"arm": "A0", "kind": "direct", "features_on": [], "features_shadow": []},
            {"arm": "A1", "kind": "gateway_neutral", "features_on": [], "features_shadow": []},
            {"arm": "A2", "kind": "aa", "features_on": [], "features_shadow": []}]
    arms += [{"arm": "F_" + f, "kind": "feature_on", "features_on": [f], "features_shadow": []} for f in feature_ids]
    arms += [{"arm": "S_" + f, "kind": "shadow_check", "features_on": [], "features_shadow": [f]} for f in shadow_ids]
    if negative_id:
        arms.append({"arm": "N", "kind": "negative_control", "features_on": [negative_id], "features_shadow": []})
    if bundle_ids:
        arms.append({"arm": "B", "kind": "bundle", "features_on": list(bundle_ids), "features_shadow": []})
    if harm:
        arms.append({"arm": "H", "kind": "known_harm", "features_on": [], "features_shadow": []})
    return arms


def arm_orders(seed, arm_names, n_blocks) -> list:
    """The arm order of every block: a cyclic Latin square over a seeded base permutation."""
    base = list(arm_names)
    random.Random("%s:latin" % seed).shuffle(base)
    n = len(base)
    return [[base[(i + b) % n] for i in range(n)] for b in range(n_blocks)]


def schedule(seed, arms, task_ids, reps) -> list:
    """Run specs in execution order: blocks shuffled from the seed, arms in Latin-square order inside each block."""
    blocks = [(t, r) for r in range(1, reps + 1) for t in task_ids]
    random.Random("%s:blocks" % seed).shuffle(blocks)
    orders = arm_orders(seed, [a["arm"] for a in arms], len(blocks))
    out = []
    for b, ((task, rep), order) in enumerate(zip(blocks, orders)):
        for pos, arm in enumerate(order):
            out.append({"run_id": "b%03do%02d" % (b, pos), "block": b, "order": pos, "arm": arm, "task_id": task, "rep": rep})
    return out


def pairs_needed(sd_d=0.15, delta=0.10, m=8, alpha=0.05, power=0.8) -> dict:
    """Section 13.2 item 11: n_pairs = ceil((z_{1-alpha/(2m)} + z_{power})^2 * sd_d^2 / delta^2). Every input is an ASSUMPTION."""
    nd = NormalDist()
    za, zb = nd.inv_cdf(1 - alpha / (2 * m)), nd.inv_cdf(power)
    raw = (za + zb) ** 2 * sd_d ** 2 / delta ** 2
    return {"sd_d": sd_d, "delta": delta, "m": m, "alpha": alpha, "power": power, "z_alpha": round(za, 4), "z_power": round(zb, 4),
            "n_pairs_raw": round(raw, 2), "n_pairs": math.ceil(raw)}


def pick_pilot_tasks(fixtures, top_feature: str) -> list:
    """4 tasks: the top feature's designed task plus one from each other family (the control included)."""
    chosen = [next(f for f in fixtures if top_feature in f.expected_features)]
    for fam in ("edit_loop", "long_document", "control", "tool_result"):
        if len(chosen) == 4:
            break
        pick = next((f for f in fixtures if f.family == fam and f not in chosen), None)
        if pick:
            chosen.append(pick)
    return chosen[:4]
