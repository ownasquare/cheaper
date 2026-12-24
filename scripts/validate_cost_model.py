#!/usr/bin/env python3
"""Layer 3 (`validate`) cost model: the tables in docs/infra-savings/2026-12-21-validate-step-zero.md.

READ-ONLY. Reads the gateway's price catalog through `pricing` and prints tables. It calls no
provider, reads no event store and prints no prompt, path or session id.

Every formula is `cheap_validate`'s own pure function, so the doc, this script and the tests
(`tests/test_cheap_validate_cost.py`) cannot drift apart: the test pins the doc's numbers.

Inputs that are ASSUMED, not measured, are flags with their defaults named in the doc:
  --confirm 0.7     share of sentinel fires the judge confirms
  --speed 50        main-model output tokens per second
  --latency 0.6     judge latency, seconds (so speed x latency tokens are generated meanwhile)
  --context 342843  mean input tokens per Claude Code call (feasibility doc, section 3)

Usage:
    python3 scripts/validate_cost_model.py [--at YYYY-MM-DD] [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))

import cheap_validate as cv  # noqa: E402

JUDGE_MODEL = "claude-haiku-5-5"
MAIN_MODELS = ("claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2")
ANSWER_TOKENS = (300, 1000, 2000, 4000, 6000)
PREMATURE = (0.0, 0.01, 0.02, 0.05)
LATENCIES = (0.3, 0.6, 1.0, 2.0)
SPEEDS = (30, 50, 80, 120)
ELIGIBLE = (0.005, 0.05, 0.25, 1.0)
AFTER_FIRE = (0.05, 0.15, 0.30)
OUTPUT_SHARE = (0.08, 0.10)
REPEAT_EVERY = 250
REPEAT_N = (500, 1000, 2000, 4000)


def tables(judge: cv.Rates, mains: dict, *, context=342_843, confirm=0.7, speed=50.0, latency=0.6,
           answer_tokens=2000) -> dict:
    """`mains` maps a model name to {"out": $/Mtok, "cache_read": $/Mtok}. Pure."""
    g = speed * latency
    cj = cv.judge_cost_usd(answer_tokens, judge)
    out = {"assumptions": {"confirm": confirm, "speed": speed, "latency": latency, "tokens_during_judge": g,
                           "context": context, "answer_tokens": answer_tokens},
           "judge_cost": {a: cv.judge_cost_usd(a, judge) for a in ANSWER_TOKENS}, "rstar": {}, "sensitivity": {},
           "ceiling": {}, "repeat": {}}
    for name, m in mains.items():
        retry = cv.retry_cost_usd(context, m["cache_read"])
        out["rstar"][name] = {"out": m["out"], "retry_usd": retry, "by_premature": {
            p: cv.break_even_remaining_tokens(judge_usd=cj, main_out_per_mtok=m["out"], confirm_rate=confirm,
                                              tokens_during_judge=g, premature_rate=p, retry_usd=retry)
            for p in PREMATURE}}
    opus = mains.get("claude-opus-5-5")
    if opus:
        out["sensitivity"] = {t: {s: cv.break_even_remaining_tokens(
            judge_usd=cj, main_out_per_mtok=opus["out"], confirm_rate=confirm, tokens_during_judge=s * t)
            for s in SPEEDS} for t in LATENCIES}
    out["ceiling"] = {so: {e: {f: cv.ceiling_share_of_spend(so, e, f) for f in AFTER_FIRE} for e in ELIGIBLE}
                      for so in OUTPUT_SHARE}
    for n in REPEAT_N:
        checks = n // REPEAT_EVERY
        tin = sum(cv.JUDGE_SCAFFOLD_TOKENS + cv.JUDGE_QUESTION_TOKENS + REPEAT_EVERY * i
                  for i in range(1, checks + 1))
        cost = tin * judge.in_per_mtok / 1e6 + checks * cv.JUDGE_OUT_TOKENS * judge.out_per_mtok / 1e6
        out["repeat"][n] = {"checks": checks, "judge_input_tokens": tin, "usd": cost,
                            "times_one_check": cost / cv.judge_cost_usd(n, judge)}
    return out


def catalog_rates(at: str):
    import pricing

    def r(model):
        e = pricing.resolve_model(model, at)
        if e is None:
            raise SystemExit("model not in the catalog: %s" % model)
        return pricing.rates_for(e, input_tokens=1000)
    j = r(JUDGE_MODEL)
    return (cv.Rates(j["in"], j["out"]),
            {m: {"out": r(m)["out"], "cache_read": r(m)["cacheRead"]} for m in MAIN_MODELS})


def render(t: dict) -> str:
    L = ["assumptions: " + json.dumps(t["assumptions"]), "", "judge cost per call (USD) by answer tokens:"]
    L += ["  A=%5d  $%.6f" % (a, c) for a, c in t["judge_cost"].items()]
    L += ["", "R* (tokens that must remain at the fire point) by main model and premature rate:"]
    for name, row in t["rstar"].items():
        L.append("  %-18s out $%g/M retry $%.4f  " % (name, row["out"], row["retry_usd"]) + "  ".join(
            "pi=%g%%: %d" % (p * 100, round(v)) for p, v in row["by_premature"].items()))
    L += ["", "R* on opus-5-5, pi=0, by judge latency (rows) and speed tok/s (cols %s):" % (SPEEDS,)]
    L += ["  %.1fs  " % lat + "  ".join("%4d" % round(v) for v in row.values())
          for lat, row in t["sensitivity"].items()]
    L += ["", "gross ceiling, share of spend, by output share, eligible share e and after-fire share f:"]
    for so, rows in t["ceiling"].items():
        L.append(" output share %d%%" % round(so * 100))
        for e, cols in rows.items():
            L.append("   e=%5.1f%%  " % (e * 100) + "  ".join(
                "f=%2d%%: %.3f%%" % (f * 100, v * 100) for f, v in cols.items()))
    L += ["", "judge re-reading the answer every %d tokens (multiple of one check at that length):" % REPEAT_EVERY]
    L += ["  N=%5d  checks=%2d  input=%6d tok  $%.5f  %.1fx" % (
        n, r["checks"], r["judge_input_tokens"], r["usd"], r["times_one_check"]) for n, r in t["repeat"].items()]
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--at", default="2026-12-21", help="price date (YYYY-MM-DD)")
    ap.add_argument("--confirm", type=float, default=0.7)
    ap.add_argument("--speed", type=float, default=50.0)
    ap.add_argument("--latency", type=float, default=0.6)
    ap.add_argument("--context", type=float, default=342_843)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    judge, mains = catalog_rates(a.at)
    t = tables(judge, mains, context=a.context, confirm=a.confirm, speed=a.speed, latency=a.latency)
    print(json.dumps(t, indent=1, default=str) if a.json else render(t))
    return 0


if __name__ == "__main__":
    sys.exit(main())
