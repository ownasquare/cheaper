#!/usr/bin/env python3
"""The sign of the saving from a SHORTER harness head (system + tools), on the local event store.

READ-ONLY. Prints aggregates (counts, shares, dollars as shares of spend), never an id, a path or
text. It reuses the product's own reader (`store.fold`) and rates (`pricing.rates_for`) through
`scripts/traffic_analysis.py`, so the population is the one that report uses.

THE MODEL. A prompt is tools, then system, then messages. The provider's usage splits it front to
back: the first `cache_read` tokens matched a cached prefix, the next `cache_create` tokens were
written, the rest is fresh. A head `D` tokens shorter therefore removes D tokens from the FRONT of
that split, at the rate each call really paid for them (read, write or fresh).

    sticky      every call runs with the shorter head: the saving, as a share of spend. An UPPER bound
                (same output, same success, every call shortened).
    full_price  what a count at the fresh input rate would claim for the same removal.
    switch      the head changes at call k of a session: the whole cached prefix at k is re-billed from
                read to write (`exposure`), and the later calls each save `D` tokens. Break-even is
                exposure / saving per call; `net_positive` is the share of switch points that pay back
                before the session ends. A call with cache_read == 0 has no exposure: switching there
                costs nothing extra. No time gap is used as a proxy for that: 95% of calls after a
                five-minute gap still read cache, and 43% of cache-write tokens are 1-hour writes.

WHAT IT CANNOT SAY: how long the head really is (the store holds no content, and no session's first
logged call is small), whether any variant keeps its success rate, or what harnesses will accept.

Usage:  python3 scripts/template_select_sign.py [--events-dir DIR] [--since YYYY-MM-DD] [--json]
"""

from __future__ import annotations

import argparse
import collections
import contextlib
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import traffic_analysis as ta  # noqa: E402

DEPTHS = (1000, 2000, 5000, 10000)       # head tokens removed


@contextlib.contextmanager
def capturing_rates():
    """`traffic_analysis._build_calls` computes each call's catalog rates and keeps only the dollars.
    For the duration of one build, keep the rates on the call as `.rt`. Restored on exit."""
    current = [None]
    orig_rates, orig_call = ta.pricing.rates_for, ta.Call

    class RatedCall(orig_call):                      # no __slots__, so it can carry `rt`
        def __init__(self):
            super().__init__()
            self.rt = None
            current[0] = self

    def spy(entry, **kw):
        rt = orig_rates(entry, **kw)
        if current[0] is not None:
            current[0].rt = rt
        return rt

    ta.pricing.rates_for, ta.Call = spy, RatedCall
    try:
        yield
    finally:
        ta.pricing.rates_for, ta.Call = orig_rates, orig_call


def load(events_dir=None, since=None):
    directory = events_dir or ta.store.events_dir()
    stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0, "future_schema": 0,
             "unreadable": 0, "corrupt": 0}
    folded = ta.store.fold(ta._iter_rows(directory, stats))
    excluded = collections.Counter()
    with capturing_rates():
        calls = ta._build_calls(folded["rows"], since, excluded)
    return calls, ta._annotate(calls), dict(excluded)


def head_cost(c, d):
    """Dollars the first `d` prompt tokens of call `c` were billed at: reads first, then writes, then fresh."""
    d = min(d, c.tin)
    r = min(d, c.cr)
    rest = d - r
    w = min(rest, c.w5 + c.w1)
    f = rest - w
    wsum = c.w5 + c.w1
    wrate = (c.w5 * c.rt["cacheWrite"] + c.w1 * c.rt["cacheWrite1h"]) / wsum if wsum else c.rt["cacheWrite"]
    return (r * c.rt["cacheRead"] + w * wrate + f * c.rt["in"]) / 1e6


def _spend(c):
    return c.cost[0] + c.cost[1] + c.cost[2] + c.cost[3]


def _q(sorted_vals, p):
    if not sorted_vals:
        return None
    return sorted_vals[max(0, min(len(sorted_vals) - 1, int(round(p / 100 * (len(sorted_vals) - 1)))))]


def sign_report(calls, by_sess, depths=DEPTHS):
    priced = [c for c in calls if c.cost is not None and getattr(c, "rt", None) is not None]
    total = sum(_spend(c) for c in priced)
    out = {"calls": len(calls), "priced_calls": len(priced), "sessions": len(by_sess)}
    if not priced or not total:
        return out
    firsts = sorted(s[0].tin for s in by_sess.values() if s and s[0].tin)
    out["first_logged_call_prompt_tokens"] = {f"p{p}": _q(firsts, p) for p in (1, 5, 25, 50)}
    out["sessions_whose_first_call_read_nothing"] = sum(1 for s in by_sess.values() if s and s[0].cr == 0)
    lengths = sorted(len(s) for s in by_sess.values())
    out["session_length_calls"] = {f"p{p}": _q(lengths, p) for p in (50, 75, 90, 99)}
    switch_pts = [(i, c, s) for s in by_sess.values() for i, c in enumerate(s)
                  if i >= 1 and c.cost is not None and getattr(c, "rt", None) is not None]
    out["switch_points"] = len(switch_pts)
    out["free_switch_share"] = (round(sum(1 for _, c, _ in switch_pts if c.cr == 0) / len(switch_pts), 4)
                                if switch_pts else None)
    mean_exposure = sum(c.cost[4] for _, c, _ in switch_pts) / len(switch_pts) if switch_pts else None
    mean_spend = sum(_spend(c) for _, c, _ in switch_pts) / len(switch_pts) if switch_pts else None
    out["mean_switch_exposure_in_calls_of_spend"] = (round(mean_exposure / mean_spend, 2)
                                                     if mean_spend else None)
    per_depth = {}
    for d in depths:
        sticky = sum(head_cost(c, d) for c in priced) / total
        naive = sum(min(d, c.tin) * c.rt["in"] / 1e6 for c in priced) / total
        entry = {"sticky_share_of_spend": round(sticky, 5), "full_price_share_of_spend": round(naive, 4),
                 "full_price_overstates_by": round(naive / sticky, 2) if sticky else None}
        if switch_pts:
            saving = sum(head_cost(c, d) for _, c, _ in switch_pts) / len(switch_pts)
            entry["break_even_calls"] = round(mean_exposure / saving) if saving else None
            pos = tot = 0
            for s in by_sess.values():
                ps = [c for c in s if c.cost is not None and getattr(c, "rt", None) is not None]
                suffix = [0.0] * (len(ps) + 1)
                for i in range(len(ps) - 1, -1, -1):
                    suffix[i] = suffix[i + 1] + head_cost(ps[i], d)
                for i in range(1, len(ps)):
                    tot += 1
                    pos += (suffix[i + 1] - ps[i].cost[4]) > 0
            entry["net_positive_share_of_switch_points"] = round(pos / tot, 4) if tot else None
        per_depth[str(d)] = entry
    out["by_head_tokens_removed"] = per_depth
    return out


def render(r):
    lines = [f"calls {r['calls']} (priced {r['priced_calls']}), sessions {r['sessions']}"]
    if "by_head_tokens_removed" not in r:
        return "\n".join(lines + ["nothing priced: no report"])
    lines.append(f"first logged call, prompt tokens: {r['first_logged_call_prompt_tokens']}")
    lines.append(f"session length (calls): {r['session_length_calls']}")
    lines.append(f"free switch points (cache_read == 0): {r['free_switch_share']}; mean switch exposure "
                 f"= {r['mean_switch_exposure_in_calls_of_spend']} calls of spend")
    for d, e in r["by_head_tokens_removed"].items():
        lines.append(f"remove {d:>6}: sticky {e['sticky_share_of_spend']:.3%} of spend, full-price view "
                     f"{e['full_price_share_of_spend']:.2%} ({e['full_price_overstates_by']}x), break-even "
                     f"{e.get('break_even_calls')} calls, net positive {e.get('net_positive_share_of_switch_points')}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir")
    ap.add_argument("--since", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    calls, by_sess, excluded = load(a.events_dir, a.since)
    r = sign_report(calls, by_sess)
    r["excluded"] = excluded
    print(json.dumps(r, indent=1) if a.json else render(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
