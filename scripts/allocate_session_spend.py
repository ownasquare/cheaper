#!/usr/bin/env python3
"""Step zero for the session token-budget allocator (layer `allocate`): how is session spend
distributed, and how much could a per-turn ceiling ever add?

READ-ONLY. Reads the per-call event store (``~/.cheaper/events``) through ``traffic_analysis``
(same fold, exclusions and catalog pricing) and prints counts, ratios and rounded dollars, never
a session id or any text. The gateway ledger cannot answer this: ``app.py`` reads the session
from ``x-session-id`` (default ``""``) and every row of the ledger on this machine has an empty
session. The event store carries the transcript's own ``sessionId``, so it is the only real
per-session population.

UNITS. Budgets are DOLLARS (catalog prices, priced rows only). The ceiling the layer produces is
OUTPUT TOKENS. The bridge is each call's own dollars per output token.

WHAT "REACH" MEANS HERE. A call is TIGHTENED when the spend before it is already at or past 70 %
of the budget. Two different upper bounds are reported for the tightened calls, and they answer
different questions:

  budget_layer_reach   0.39 x the output dollars in the tightened calls: what the SHIPPED budget
                       layer could remove there at the provider's measured cut, with or without
                       an allocator. It is not this layer's value.
  allocator_increment  what the allocator adds on top of the budget layer's static hint. The hint
                       already asks for T tokens (T = the class target); the allocator can move
                       that to the floor F = ceil(0.61 T) at most, so per tightened call it is
                       out_price x max(0, min(out, T) - F). Computed for each hinted class's T.

Both assume every tightened call is a hintable call of that class. The store holds no tool,
task-class or request-shape field, and the budget layer stands down on any request with
``tools``, so both are ceilings on a ceiling. The derived default uses only sessions that had
ENDED before the session started (a session still running leaks future spend), and about a tenth
of sessions exceed a p90 default by construction: that count is not a finding.

Usage: python3 scripts/allocate_session_spend.py [--events-dir DIR] [--since YYYY-MM-DD]
                                                 [--json-out FILE] [--summary]
"""

from __future__ import annotations

import argparse
import bisect
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))

import budget_allocator as ba  # noqa: E402
import store  # noqa: E402
import traffic_analysis as ta  # noqa: E402

# Dollars; plausible user-set session budgets. The real sessions are long (median 203 calls in the
# step-one doc), so the list runs well past what a casual cap would be.
BUDGETS = (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000)
TIGHTEN_FROM = 0.70                      # the ceiling starts to tighten at this depletion
HINT_OUT_CUT = 0.39                      # provider-measured output-token cut for "be concise"
TARGETS = {"summarize": 400, "review": 600, "explain": 800}   # output_budgets.json, hinted classes
FLOORS = ba.class_floors(TARGETS, tuple(TARGETS))              # the allocator's own floors


def call_dollars(c) -> float:
    """What the provider billed for one call: fresh input, cache read, cache write, output.
    (``Call.cost[4]`` is a what-if exposure figure and is not billed.)"""
    return float(c.cost[0] + c.cost[1] + c.cost[2] + c.cost[3])


def increment_dollars(c, cls: str) -> float:
    """Dollars the allocator could add on one call: the output between the floor and the static
    target, priced at this call's own rate per output token."""
    if not c.out:
        return 0.0
    band = max(0, min(int(c.out), TARGETS[cls]) - FLOORS[cls])
    return float(c.cost[3]) / c.out * band


def split_sessions(calls):
    """(by_session, counts). `by_session` holds only priced calls with a session and a
    timestamp, each list in time order. Everything else is counted, never silently dropped."""
    by = collections.defaultdict(list)
    counts = {"calls": 0, "priced": 0, "unpriced": 0, "no_session_or_time": 0, "in_sessions": 0}
    for c in calls:
        counts["calls"] += 1
        if c.cost is None:
            counts["unpriced"] += 1
            continue
        counts["priced"] += 1
        if not c.sess or not c.ts:
            counts["no_session_or_time"] += 1
            continue
        counts["in_sessions"] += 1
        by[c.sess].append(c)
    for lst in by.values():
        lst.sort(key=lambda c: (c.ts, c.id))
    return by, counts


def walk(lst, budget: float) -> dict:
    """One session against one budget. A call is TIGHTENED when the spend BEFORE it is at or past
    TIGHTEN_FROM of the budget; the call that crosses the line is not, because the allocator could
    not have known."""
    cum = 0.0
    z = {"reached": False, "calls": 0, "spend": 0.0, "out_spend": 0.0,
         "inc": {k: 0.0 for k in TARGETS}}
    for c in lst:
        if cum >= TIGHTEN_FROM * budget:
            z["reached"] = True
            z["calls"] += 1
            z["spend"] += call_dollars(c)
            z["out_spend"] += float(c.cost[3])
            for k in TARGETS:
                z["inc"][k] += increment_dollars(c, k)
        cum += call_dollars(c)
    z["exhausted"] = cum >= budget
    return z


def fold(zones, total_spend, total_calls) -> dict:
    n = len(zones)
    a = {"reach": sum(1 for z in zones if z["reached"]),
         "exhausted": sum(1 for z in zones if z["exhausted"]),
         "calls": sum(z["calls"] for z in zones), "spend": sum(z["spend"] for z in zones),
         "out": sum(z["out_spend"] for z in zones)}
    out = {
        "sessions": n,
        "sessions_reaching_tighten_point": a["reach"],
        "share_of_sessions_reaching_tighten_point": ta._ratio(a["reach"], n),
        "sessions_exhausting_budget": a["exhausted"],
        "tightened_calls": a["calls"],
        "share_of_calls_tightened": ta._ratio(a["calls"], total_calls),
        "tightened_spend": round(a["spend"], 4),
        "share_of_spend_tightened": ta._ratio(a["spend"], total_spend),
        "tightened_output_spend": round(a["out"], 4),
        "budget_layer_reach_upper_bound": {
            "dollars": round(HINT_OUT_CUT * a["out"], 4),
            "share_of_all_spend": ta._ratio(HINT_OUT_CUT * a["out"], total_spend)},
        "allocator_increment_upper_bound": {},
    }
    for k in TARGETS:
        d = sum(z["inc"][k] for z in zones)
        out["allocator_increment_upper_bound"][k] = {
            "target": TARGETS[k], "floor": FLOORS[k], "dollars": round(d, 4),
            "share_of_all_spend": ta._ratio(d, total_spend)}
    return out


def derived_zones(sessions):
    """Per session, the derived default from sessions that had ENDED before it started."""
    ended = sorted((s["last"], s["spend"]) for s in sessions)
    ends = [e[0] for e in ended]
    zones, covered = [], []
    for s in sessions:
        k = bisect.bisect_left(ends, s["first"])
        b = ba.derive_budget([sp for _, sp in ended[:k]])
        if b is not None and b > 0:
            zones.append(walk(s["lst"], b))
            covered.append(s)
    return zones, covered


def analyze_sessions(by, counts) -> dict:
    sessions = [{"first": lst[0].ts, "last": lst[-1].ts, "n": len(lst), "lst": lst,
                 "spend": sum(call_dollars(c) for c in lst)} for lst in by.values()]
    sessions.sort(key=lambda s: s["first"])
    total_spend = sum(s["spend"] for s in sessions)
    total_calls = sum(s["n"] for s in sessions)
    spends = [s["spend"] for s in sessions]
    out_all = [c.out for s in sessions for c in s["lst"]]
    out_spend_all = sum(float(c.cost[3]) for s in sessions for c in s["lst"])
    ranked = sorted(spends, reverse=True)

    def top_share(frac):
        k = max(1, int(round(len(ranked) * frac))) if ranked else 0
        return ta._ratio(sum(ranked[:k]), total_spend)

    result = {
        "population": dict(counts, sessions=len(sessions)),
        "spend": {
            "total_dollars": round(total_spend, 2),
            "output_share_of_spend": ta._ratio(out_spend_all, total_spend),
            "per_session_dollars": {p: (None if not spends else round(ta._pct(spends, p), 4))
                                    for p in (50, 75, 90, 95, 99)},
            "per_session_max_dollars": None if not spends else round(max(spends), 2),
            "per_session_calls": {p: ta._pct([s["n"] for s in sessions], p)
                                  for p in (50, 75, 90, 99)},
            "share_of_spend_in_top_1pct_sessions": top_share(0.01),
            "share_of_spend_in_top_10pct_sessions": top_share(0.10),
            "sessions_under_1_dollar": ta._ratio(sum(1 for v in spends if v < 1.0), len(spends)),
        },
        "output_tokens_per_call": {
            "p50": ta._pct(out_all, 50), "p90": ta._pct(out_all, 90), "p99": ta._pct(out_all, 99),
            "share_above_target": {k: ta._ratio(sum(1 for v in out_all if v > t), len(out_all))
                                   for k, t in TARGETS.items()}},
        "assumptions": {"tighten_from": TIGHTEN_FROM, "hint_output_cut": HINT_OUT_CUT,
                        "floor_fraction": ba.FLOOR_FRACTION, "targets": TARGETS,
                        "units": "budgets in dollars; ceiling in output tokens"},
        "user_set_budget": {},
    }
    for b in BUDGETS:
        zones = [walk(s["lst"], float(b)) for s in sessions]
        result["user_set_budget"][str(b)] = fold(zones, total_spend, total_calls)
    zones, covered = derived_zones(sessions)
    d = fold(zones, total_spend, total_calls)
    d["rule"] = "p%d of the previous %d sessions that had ended, needing %d" % (
        ba.DERIVE_PCT, ba.DERIVE_WINDOW, ba.DERIVE_MIN)
    d["sessions_with_a_derived_default"] = len(covered)
    d["covered_share_of_spend"] = ta._ratio(sum(s["spend"] for s in covered), total_spend)
    d["note"] = "about a tenth exceed a p90 default by construction; not a finding"
    result["derived_default"] = d
    return result


def analyze(events_dir=None, since=None) -> dict:
    directory = events_dir or store.events_dir()
    read_stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
                  "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(directory, read_stats))
    excluded = collections.Counter()
    calls = ta._build_calls(folded["rows"], since, excluded)
    by, counts = split_sessions(calls)
    r = analyze_sessions(by, counts)
    r["source"] = {"raw_log_lines_read": read_stats["rows"], "folded_rows": len(folded["rows"]),
                   "read_stats": read_stats, "excluded": dict(excluded)}
    return r


def render_summary(r) -> str:
    p, s = r["population"], r["spend"]
    lines = [
        "sessions %s; priced calls in them %s of %s priced (%s unpriced, %s with no session)" % (
            p["sessions"], p["in_sessions"], p["priced"], p["unpriced"], p["no_session_or_time"]),
        "total $%s; output share of spend %s; per-session $ p50 %s p90 %s p99 %s max %s" % (
            s["total_dollars"], s["output_share_of_spend"], s["per_session_dollars"][50],
            s["per_session_dollars"][90], s["per_session_dollars"][99],
            s["per_session_max_dollars"]),
        "top 1%% of sessions hold %s of spend; top 10%% hold %s" % (
            s["share_of_spend_in_top_1pct_sessions"], s["share_of_spend_in_top_10pct_sessions"]),
        "output tokens per call p50 %s p90 %s p99 %s" % (
            r["output_tokens_per_call"]["p50"], r["output_tokens_per_call"]["p90"],
            r["output_tokens_per_call"]["p99"]),
    ]
    fmt = ("%s: %s sessions reach 70%% (%s); %s of spend tightened; budget-layer reach <= %s of "
           "all spend; allocator increment <= %s (summarize) %s (review) %s (explain)")

    def line(name, z):
        inc = z["allocator_increment_upper_bound"]
        return fmt % (name, z["sessions_reaching_tighten_point"],
                      z["share_of_sessions_reaching_tighten_point"], z["share_of_spend_tightened"],
                      z["budget_layer_reach_upper_bound"]["share_of_all_spend"],
                      inc["summarize"]["share_of_all_spend"], inc["review"]["share_of_all_spend"],
                      inc["explain"]["share_of_all_spend"])
    for b, z in r["user_set_budget"].items():
        lines.append(line("budget $" + b, z))
    d = r["derived_default"]
    lines.append(line("derived (%s sessions)" % d["sessions_with_a_derived_default"], d))
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=None, help="only calls on or after YYYY-MM-DD")
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args(argv)
    result = analyze(a.events_dir, a.since)
    text = json.dumps(result, indent=2, sort_keys=True)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    if a.summary:
        print(render_summary(result))
    elif not a.json_out:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
