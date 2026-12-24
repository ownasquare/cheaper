#!/usr/bin/env python3
"""Step-zero measurement for the `depth_limit` layer: how deep do real tool loops run?

READ-ONLY. It reads the local per-call event store the same way ``traffic_analysis.py`` does
(``store.fold`` first, then the same population: Claude Code, provider-reported usage, 2xx) and
prints counts and ratios only. It never prints a session id, a path, a prompt or a response, and
the store holds no text to print.

WHAT THE STORE CAN AND CANNOT SAY
    It records one row per model call: time, session, a sub-agent flag, and the token counters
    (fresh input, cache read, cache write, output). It has NO tool name, NO tool input, NO tool
    result and NO stop reason (``cli/src/peek/emit.js``). So the loop itself is not observable.
    Two PROXIES are, and both are labelled as proxies in the output:

    run depth      Within one (session, thread), a call that follows the previous one by no more
                   than GAP seconds is read as a loop round; a longer gap is read as a person
                   in the loop (a new run). It is wrong in both directions: a quick human reply
                   merges two runs (depth too high) and a tool that runs longer than GAP splits
                   one (depth too low). The result is therefore shown for several GAP values.
    new input      ``tin[i] - (tin[i-1] + out[i-1])``: the prompt grew by the previous answer plus
                   whatever the harness appended, which in a loop is the tool result. A small
                   number is a small result. It is the only novelty-like signal the store has, and
                   it measures SIZE, not novelty: a large repeated result looks big. A negative or
                   unknowable value (a compaction, a changed model) is counted as unknown.

    The `depth_limit` definition of a low-value late call needs the tool NAME, the result text
    and the assistant's words. None of those are in the store, so that definition cannot be
    evaluated here. What this script bounds is only the CEILING of any depth limit: the share of
    calls and of spend that sit beyond depth K, and the part of that share whose result was
    small. A saving is never claimed from it.

Usage:
    python3 scripts/depth_analysis.py [--events-dir DIR] [--since YYYY-MM-DD] [--summary]
                                      [--json-out FILE] [--gaps 30,60,120]
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))

import store  # noqa: E402
import traffic_analysis as ta  # noqa: E402

DEFAULT_GAPS = (30, 60, 120)     # seconds between two calls that still read as one loop
DEPTHS = (3, 5, 10, 20, 40)      # a candidate ceiling: the round index at which a limit bites
SMALL_NEW_INPUT = 200            # tokens: a result this small (about 800 characters) adds little


def _pct(values, p):
    if not values:
        return None
    s = sorted(values)
    return s[max(0, min(len(s) - 1, math.ceil(p / 100.0 * len(s)) - 1))]


def _ratio(n, d):
    return None if not d else round(n / d, 4)


def _spend(c):
    """All-in dollars of one call (fresh + cache read + cache write + output), or None."""
    return None if c.cost is None else c.cost[0] + c.cost[1] + c.cost[2] + c.cost[3]


def build_runs(calls, gap_s):
    """Group calls into runs: consecutive calls of one (session, thread) at most `gap_s` apart.

    Returns a list of runs, each a list of calls in time order. A call with no session or no
    timestamp cannot be placed in a run and is skipped (and counted by the caller)."""
    by = collections.defaultdict(list)
    for c in calls:
        if c.sess and c.ts:
            by[(c.sess, c.sub)].append(c)
    runs = []
    for lst in by.values():
        lst.sort(key=lambda c: (c.ts, c.id))
        cur, prev = [], None
        for c in lst:
            if prev is not None and (c.ts - prev.ts) / 1000.0 > gap_s:
                runs.append(cur)
                cur = []
            cur.append(c)
            prev = c
        if cur:
            runs.append(cur)
    return runs


def new_input(prev, cur):
    """Tokens the prompt grew by beyond the previous answer, or None when not knowable."""
    grown = cur.tin - (prev.tin + prev.out)
    return grown if grown >= 0 else None


def run_stats(calls, gap_s):
    runs = build_runs(calls, gap_s)
    placed = sum(len(r) for r in runs)
    lengths = [len(r) for r in runs]
    total_spend = sum(s for s in (_spend(c) for r in runs for c in r) if s is not None)
    out = {
        "gap_seconds": gap_s,
        "runs": len(runs),
        "calls_placed": placed,
        "run_length": {
            "p50": _pct(lengths, 50), "p90": _pct(lengths, 90), "p99": _pct(lengths, 99),
            "max": max(lengths) if lengths else None,
            "single_call_runs_share": _ratio(sum(1 for n in lengths if n == 1), len(lengths)),
        },
        "beyond_depth": {},
    }
    # depth = the call's index inside its run (0 = the call a person triggered).
    for k in DEPTHS:
        late = [(i, run[i - 1], run[i]) for run in runs for i in range(k, len(run))]
        spend = sum(s for s in (_spend(c) for _, _, c in late) if s is not None)
        known = [new_input(p, c) for _, p, c in late]
        known = [v for v in known if v is not None]
        small = [v for v in known if v < SMALL_NEW_INPUT]
        small_spend = sum(
            s for (_, p, c) in late
            for s in [_spend(c)]
            if s is not None and (new_input(p, c) is not None and new_input(p, c) < SMALL_NEW_INPUT))
        out["beyond_depth"][str(k)] = {
            "calls": len(late),
            "call_share": _ratio(len(late), placed),
            "spend_share": _ratio(spend, total_spend),
            "new_input_known": len(known),
            "new_input_median_tokens": _pct(known, 50),
            "small_result_calls": len(small),
            "small_result_call_share": _ratio(len(small), placed),
            "small_result_spend_share": _ratio(small_spend, total_spend),
        }
    return out


def analyze(events_dir=None, since=None, gaps=DEFAULT_GAPS):
    directory = events_dir or store.events_dir()
    read_stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
                  "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(directory, read_stats))
    excluded = collections.Counter()
    calls = ta._build_calls(folded["rows"], since, excluded)
    unplaced = sum(1 for c in calls if not (c.sess and c.ts))
    # Sub-agent calls share their session id with the main thread, so grouping both together
    # would interleave two loops into one. They are measured as two separate populations.
    # Even so, several sub-agents of one session still share the `sub` population: that part of
    # the distortion remains and is named in the notice.
    main = [c for c in calls if not c.sub]
    sub = [c for c in calls if c.sub]
    return {
        "proxy_notice": ("run depth and new input are PROXIES from timing and token counters; the "
                         "store has no tool name, result or stop reason, so the depth_limit "
                         "definition of a low-value call is NOT evaluated here. Concurrent "
                         "sub-agents of one session are merged inside the sub_agent population."),
        "population": {"definition": "claude-code rows with provider-reported usage, 2xx",
                       "calls": len(calls), "unplaced_calls": unplaced,
                       "excluded": dict(excluded),
                       "main_thread_calls": len(main), "sub_agent_calls": len(sub),
                       "raw_log_lines_read": read_stats["rows"], "folded_rows": len(folded["rows"])},
        "small_result_tokens": SMALL_NEW_INPUT,
        "by_gap": {"main": [run_stats(main, g) for g in gaps],
                   "sub_agent": [run_stats(sub, g) for g in gaps]},
    }


def render_summary(result):
    p = result["population"]
    lines = [result["proxy_notice"], "calls %d (main %d, sub-agent %d, unplaced %d) from %d log lines" % (
        p["calls"], p["main_thread_calls"], p["sub_agent_calls"], p["unplaced_calls"],
        p["raw_log_lines_read"])]
    for pop in ("main", "sub_agent"):
        for g in result["by_gap"][pop]:
            rl = g["run_length"]
            lines.append("[%s] gap %ds: runs %d, length p50 %s p90 %s p99 %s max %s, single-call %s" % (
                pop, g["gap_seconds"], g["runs"], rl["p50"], rl["p90"], rl["p99"], rl["max"],
                rl["single_call_runs_share"]))
            for k, b in g["beyond_depth"].items():
                lines.append("  beyond %s: calls %s spend %s | small-result calls %s spend %s" % (
                    k, b["call_share"], b["spend_share"], b["small_result_call_share"],
                    b["small_result_spend_share"]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=None, help="only calls on or after YYYY-MM-DD")
    ap.add_argument("--gaps", default=",".join(str(g) for g in DEFAULT_GAPS))
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args(argv)
    gaps = tuple(int(x) for x in a.gaps.split(",") if x.strip())
    result = analyze(a.events_dir, a.since, gaps)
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
