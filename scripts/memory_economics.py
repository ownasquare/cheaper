#!/usr/bin/env python3
"""Does clearing old context, with or without a memory block, save money after cache pricing?

READ-ONLY; prints aggregates from the local event store (counts, shares, rounded dollars), never an
id, path or text. Model, per session, at each call's own catalog rates: from the first call whose
prompt reaches the trim trigger (100,000 tokens) the provider clears C tokens, so each later call
saves C * cacheRead and pays M * input for the memory block; the first call after the clear writes
the T tokens that follow the cleared region instead of reading them: T * (cacheWrite - cacheRead).
C, M and T are SCENARIO inputs (the store holds tokens, never content). Every call is priced as a
cache hit, which flatters the clear. Dollars are list-price equivalents, not what was billed.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))

import pricing  # noqa: E402
import store  # noqa: E402
import traffic_analysis as ta  # noqa: E402

TRIGGER = 100_000
GRID_C = (10_000, 20_000, 50_000)
GRID_M = (0, 500, 1_000, 2_000)
TAIL = 40_000
EXTRACT_OUT_TOKENS = 250
EXTRACTOR_MODEL = "claude-haiku-5-5"


def _day(call):
    return call.month + "-15" if re.fullmatch(r"\d{4}-\d{2}", call.month or "") else None


def rates_of(call, model=None):
    entry = pricing.resolve_model(model or call.served, _day(call))
    return pricing.rates_for(entry, input_tokens=call.tin) if entry else None


def simulate_session(calls, C, M, T, rates=rates_of, trigger=TRIGGER):
    """Net dollars for one session, or None when it never reaches the trigger or a call is unpriced."""
    start = next((i for i, c in enumerate(calls) if c.tin >= trigger), None)
    if start is None:
        return None
    gross = memory = 0.0
    for c in calls[start:]:
        r = rates(c)
        if r is None:
            return None
        gross += min(C, c.tin // 2) * r["cacheRead"] / 1e6
        memory += M * r["in"] / 1e6
    r0 = rates(calls[start])
    rewrite = T * (r0["cacheWrite"] - r0["cacheRead"]) / 1e6
    return {"gross": gross, "memory": memory, "rewrite": rewrite, "net": gross - memory - rewrite}


def scenario_row(by_sess, C, M, T=TAIL, rates=rates_of, trigger=TRIGGER):
    sims = [simulate_session(v, C, M, T, rates, trigger) for v in by_sess.values()]
    elig = [s for s in sims if s is not None]
    return {"C": C, "M": M, "T": T, "sessions": len(elig),
            "net_positive": sum(1 for s in elig if s["net"] > 0),
            **{k: sum(s[k] for s in elig) for k in ("net", "gross", "memory", "rewrite")}}


def extractor_cost(calls, out_tokens=EXTRACT_OUT_TOKENS, model=EXTRACTOR_MODEL):
    """A Haiku extractor reading every call's NEW tokens (fresh plus cache writes), phase two."""
    total = 0.0
    for c in calls:
        new = c.inn + c.w5 + c.w1
        entry = pricing.resolve_model(model, _day(c))
        r = pricing.rates_for(entry, input_tokens=new) if entry else None
        if r is not None:
            total += (new * r["in"] + out_tokens * r["out"]) / 1e6
    return total


def analyze(events_dir=None, since=None):
    stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0, "future_schema": 0,
             "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(events_dir or store.events_dir(), stats))
    calls = ta._build_calls(folded["rows"], since, collections.Counter())
    by_sess = ta._annotate(calls)
    spend = sum(sum(c.cost[:4]) for c in calls if c.cost is not None)
    rows = [scenario_row(by_sess, C, M) for C in GRID_C for M in GRID_M]
    for r in rows:
        r["net_share_of_spend"] = round(r["net"] / spend, 5) if spend else None
    ex = extractor_cost(calls)
    return {"calls": len(calls), "sessions": len(by_sess), "priced_spend": round(spend, 2),
            "scenarios": rows, "extractor_cost": round(ex, 2),
            "extractor_share_of_spend": round(ex / spend, 5) if spend else None}


def render(r):
    out = ["calls %d, sessions %d, priced spend %.2f (list price)" % (r["calls"], r["sessions"], r["priced_spend"])]
    for s in r["scenarios"]:
        out.append("C=%6d M=%5d T=%d sessions %d/%d positive net %9.2f (%s of spend) gross %9.2f memory %8.2f "
                   "rewrite %8.2f" % (s["C"], s["M"], s["T"], s["net_positive"], s["sessions"], s["net"],
                                      s["net_share_of_spend"], s["gross"], s["memory"], s["rewrite"]))
    out.append("Haiku extractor on every call: %.2f = %s of spend" % (
        r["extractor_cost"], r["extractor_share_of_spend"]))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default="2026-08-01", help="only calls on or after YYYY-MM-DD")
    ap.add_argument("--json-out", default=None)
    a = ap.parse_args(argv)
    r = analyze(a.events_dir, a.since)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(r, indent=2, sort_keys=True) + "\n")
    print(render(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
