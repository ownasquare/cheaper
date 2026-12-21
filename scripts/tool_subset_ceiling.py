#!/usr/bin/env python3
"""Ceiling of the dynamic tool-schema subsetting layer, measured on the real event ledger.

READ-ONLY. Reads the same local per-call store as ``scripts/traffic_analysis.py`` and prints
aggregates only: counts, ratios and rounded dollar shares. It never prints a session id, a
path, a prompt or a tool name.

WHAT THE LEDGER CAN AND CANNOT SAY
    The store holds provider-reported token counts per call (``store.py``: no request body, no
    ``tools`` array). It therefore cannot say how big the tool schemas are, or how often the
    tool set changes. It CAN say what dropping D tokens from the front of every request is worth
    on this traffic, and what one cache break costs, because both are priced from the call's own
    cache counters. So this tool takes the tool-schema size D as an input, sweeps it, and reports
    the answer for each value. The size itself is measured by the layer's shadow mode on live
    requests (``tool_subset.py``), not here.

THE MODEL (every number comes from a real call row)
    Tool definitions are the FIRST block of the cached prefix, so removing D tokens of them is
    worth, on each later call, D tokens at that call's own rate:
        the call read its prefix from cache  -> D at the cache-read rate (0.1x input)
        the call wrote its prefix            -> D at the cache-write rate (1.25x or 2x)
        the call used no cache               -> D at the fresh input rate
    A subset that CHANGES between turns edits the first block, so everything after it is read as
    a miss. That turn's loss is the call's own rewrite exposure: its cache-read tokens re-priced as
    5-minute writes (``traffic_analysis`` ``cost[4]``). The thing being asked is how many calls a
    session must run, after the subset is chosen, for the saving to repay one such break.

    ``ideal``      the subset is chosen on call 1 and never changes (no break, no capability loss).
    ``widen_at_k`` the subset is widened to the full set once, on call k: calls before k save D,
                   call k pays its exposure, calls after k save nothing. Sessions with k or fewer
                   calls never widen.

Usage:
    python3 scripts/tool_subset_ceiling.py [--events-dir DIR] [--since YYYY-MM-DD]
                                           [--dropped 2000,4000,8000] [--widen-at 2,10,40]
                                           [--summary] [--json-out FILE]
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))

import store  # noqa: E402
import traffic_analysis as ta  # noqa: E402

DEFAULT_DROPPED = (2000, 4000, 8000)
DEFAULT_WIDEN_AT = (2, 10, 40)
COLD_AFTER_S = 3600.0        # the longest prompt-cache lifetime: a longer gap means a cold cache


def _base_rate(c):
    """Dollars per fresh input token for this call, from its own priced cost.

    The cost tuple is (fresh, cache-read, cache-write, output, exposure). The catalog's
    multipliers are read 0.1x, 5-minute write 1.25x, 1-hour write 2x (``pricing.py``), so the
    weighted token count below prices to the same dollars and gives the per-token base back.
    None when the call is unpriced or carries no input at all."""
    if c.cost is None:
        return None
    weighted = c.inn + 0.1 * c.cr + 1.25 * c.w5 + 2.0 * c.w1
    if weighted <= 0:
        return None
    return (c.cost[0] + c.cost[1] + c.cost[2]) / weighted


def saving_of_dropping(c, dropped):
    """Dollars saved on this ONE call by sending ``dropped`` fewer tool-schema tokens. None when
    the call is unpriced. The class of the call decides the rate (see the module docstring)."""
    b = _base_rate(c)
    if b is None:
        return None
    if c.cr > 0:
        return min(dropped, c.cr) * 0.1 * b
    if c.w5 + c.w1 > 0:
        rate = 2.0 * b if c.w1 > c.w5 else 1.25 * b
        return min(dropped, c.w5 + c.w1) * rate
    return min(dropped, c.inn) * b


def _total_spend(c):
    return None if c.cost is None else c.cost[0] + c.cost[1] + c.cost[2] + c.cost[3]


def _share(n, d):
    return None if not d else round(n / d, 6)


def ceiling(calls, dropped_list=DEFAULT_DROPPED, widen_at=DEFAULT_WIDEN_AT):
    """The ceiling table over priced, in-session calls. ``calls`` are ``traffic_analysis.Call``
    objects after ``_annotate`` (so ``idx`` and ``gap`` are set)."""
    by_sess = collections.defaultdict(list)
    for c in calls:
        if c.idx is not None and c.cost is not None:
            by_sess[c.sess].append(c)
    for lst in by_sess.values():
        lst.sort(key=lambda c: c.idx)
    priced = [c for lst in by_sess.values() for c in lst]
    total = sum(_total_spend(c) for c in priced)
    inp = sum(c.cost[0] + c.cost[1] + c.cost[2] for c in priced)
    cold = sum(1 for c in priced if c.gap is not None and c.gap > COLD_AFTER_S)
    firsts = sorted(lst[0].tin for lst in by_sess.values() if lst and not lst[0].sub)
    lens = sorted(len(lst) for lst in by_sess.values())
    exposure_mean = sum(c.cost[4] for c in priced) / len(priced) if priced else 0.0

    out = {
        "population": {
            "priced_in_session_calls": len(priced), "sessions": len(by_sess),
            "total_spend_usd": round(total, 4), "input_spend_usd": round(inp, 4),
            "calls_per_session_p50": ta._pct(lens, 50), "calls_per_session_p90": ta._pct(lens, 90),
            "calls_after_a_gap_over_1h": cold,
            "first_call_prompt_tokens_p05": ta._pct(firsts, 5),
            "first_call_prompt_tokens_p50": ta._pct(firsts, 50),
            "mean_rewrite_exposure_per_call_usd": round(exposure_mean, 6),
        },
        "by_dropped_tokens": {},
    }
    for d in dropped_list:
        per_call = [(c, saving_of_dropping(c, d)) for c in priced]
        ideal = sum(s for _c, s in per_call)
        mean_saving = ideal / len(priced) if priced else 0.0
        row = {
            "ideal_saving_usd": round(ideal, 4),
            "ideal_share_of_total_spend": _share(ideal, total),
            "ideal_share_of_input_spend": _share(ideal, inp),
            "mean_saving_per_call_usd": round(mean_saving, 6),
            # How many calls one cache break costs, at the mean: the sticky policy must run
            # this long after each change to repay it.
            "calls_to_repay_one_break": None if mean_saving <= 0 else round(
                exposure_mean / mean_saving, 1),
            "widen_once_at_call_k": {},
        }
        for k in widen_at:
            net = 0.0
            widened = 0
            for lst in by_sess.values():
                sv = [saving_of_dropping(c, d) for c in lst]
                if len(lst) > k:
                    widened += 1
                    net += sum(sv[:k]) - lst[k].cost[4]
                else:
                    net += sum(sv)
            row["widen_once_at_call_k"][str(k)] = {
                "sessions_that_widen": widened,
                "net_saving_usd": round(net, 4),
                "net_share_of_total_spend": _share(net, total),
            }
        out["by_dropped_tokens"][str(d)] = row
    return out


def analyze(events_dir=None, since=None, dropped_list=DEFAULT_DROPPED, widen_at=DEFAULT_WIDEN_AT):
    directory = events_dir or store.events_dir()
    read_stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
                  "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(directory, read_stats))
    excluded = collections.Counter()
    calls = ta._build_calls(folded["rows"], since, excluded)
    ta._annotate(calls)
    res = ceiling(calls, dropped_list, widen_at)
    res["source"] = {"segments": read_stats["segments"], "folded_rows": len(folded["rows"]),
                     "calls": len(calls), "excluded": dict(excluded)}
    return res


def render_summary(r):
    p = r["population"]
    lines = ["priced in-session calls %s over %s sessions; total spend $%s (input $%s)" % (
        p["priced_in_session_calls"], p["sessions"], p["total_spend_usd"], p["input_spend_usd"]),
        "calls per session p50 %s p90 %s; calls after a gap over 1h: %s" % (
            p["calls_per_session_p50"], p["calls_per_session_p90"], p["calls_after_a_gap_over_1h"]),
        "first-call prompt tokens p05 %s p50 %s (an upper bound on tool-schema tokens)" % (
            p["first_call_prompt_tokens_p05"], p["first_call_prompt_tokens_p50"])]
    for d, row in r["by_dropped_tokens"].items():
        lines.append("drop %s tokens: ideal %s of total spend (%s of input spend); one break "
                     "repaid after %s calls" % (
                         d, row["ideal_share_of_total_spend"], row["ideal_share_of_input_spend"],
                         row["calls_to_repay_one_break"]))
        for k, w in row["widen_once_at_call_k"].items():
            lines.append("    widen once at call %s: %s sessions, net %s of total spend" % (
                k, w["sessions_that_widen"], w["net_share_of_total_spend"]))
    return "\n".join(lines)


def _ints(text):
    return tuple(int(x) for x in text.split(",") if x.strip())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=None, help="only calls on or after YYYY-MM-DD")
    ap.add_argument("--dropped", default=",".join(map(str, DEFAULT_DROPPED)))
    ap.add_argument("--widen-at", default=",".join(map(str, DEFAULT_WIDEN_AT)))
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args(argv)
    result = analyze(a.events_dir, a.since, _ints(a.dropped), _ints(a.widen_at))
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
