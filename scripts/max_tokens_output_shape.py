#!/usr/bin/env python3
"""Output-token shape of the local event store, for the `max_tokens_adapt` step zero.

READ-ONLY. Reads ``~/.cheaper/events`` through the same loader and fold as
``scripts/traffic_analysis.py`` and prints aggregates only: counts, shares and percentiles.
It never prints an id, a path, a prompt or a response, and it writes nothing.

THE QUESTION. A cap at the rolling 90th percentile plus a buffer (the estimator in
``cli/assets/gateway/app/max_tokens_adapt.py``, used here so there is one definition) cuts a
turn whenever the turn is longer than the cap. For the recorded calls, how many turns would
that be, and how much of the output would it have cut?

  share_calls_over_cap            the harm rate: turns a cap would have truncated
  share_output_tokens_over_cap    the saving ceiling: the cut tails, as a share of all output
  ceiling_saving_share_of_spend   the same tails in catalog dollars, over ALL spend
  wasted_if_redone_share_of_spend what the cut turns spent up to the cap: lost if each is redone

The saving ceiling and the harm are the same tokens: a cap saves exactly what it cuts off.

WHAT IT CANNOT SAY. The store keeps tokens, not content, so there is no task class here: the
split is the whole population, main thread versus sub-agent, and month. The store has no
``stop_reason`` and no request ``max_tokens``, so a call a client's own cap already cut is not
visible. ``out`` is the provider's output count, thinking included.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))
sys.path.insert(0, HERE)

import max_tokens_adapt as mta  # noqa: E402
import store  # noqa: E402
import traffic_analysis as ta  # noqa: E402

THRESHOLDS = (64, 256, 1024, 4096, 16384, 32000, 64000)


def cap_for(values):
    """(cap, raw percentile) by the estimator's own arithmetic, over every value given."""
    est = mta.Estimator(window=max(1, len(values)), min_samples=1)
    for v in values:
        if not est.observe("summarize", v):          # never let a value vanish from the percentile
            raise ValueError("not a non-negative integer output count: %r" % (v,))
    return est.estimate("summarize"), est.percentile_value("summarize")


def _r(n, d):
    return None if not d else round(n / d, 4)


def shape(calls, cap=None):
    """The distribution of `out` for these calls and what `cap` would do to them. With no cap
    given, the cap is this population's own p90 plus buffer."""
    outs = [c.out for c in calls]
    if not outs:
        return None
    own_cap, p90 = cap_for(outs)
    cap = own_cap if cap is None else cap
    over = [c for c in calls if c.out > cap]
    total = sum(outs)
    cut = sum(c.out - cap for c in over)
    priced = [c for c in calls if c.cost is not None]
    spend = sum(sum(c.cost[:4]) for c in priced)
    out_usd = sum(c.cost[3] for c in priced)
    cut_usd = sum(c.cost[3] * (c.out - cap) / c.out for c in over if c.cost is not None)
    kept_usd = sum(c.cost[3] * cap / c.out for c in over if c.cost is not None)
    return {
        "calls": len(calls), "mean_out": round(total / len(calls), 1),
        "p50": ta._pct(outs, 50), "p75": ta._pct(outs, 75), "p90": p90,
        "p95": ta._pct(outs, 95), "p99": ta._pct(outs, 99), "max": max(outs),
        "cap": cap, "calls_over_cap": len(over),
        "share_calls_over_cap": _r(len(over), len(calls)),
        "share_output_tokens_over_cap": _r(cut, total),
        "output_share_of_spend": _r(out_usd, spend),
        "ceiling_saving_share_of_spend": _r(cut_usd, spend),
        "wasted_if_redone_share_of_spend": _r(kept_usd, spend),
        "unpriced_calls": len(calls) - len(priced),
    }


def analyze(events_dir=None, since=None):
    directory = events_dir or store.events_dir()
    stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
             "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(directory, stats))
    excluded = collections.Counter()
    calls = ta._build_calls(folded["rows"], since, excluded)
    whole = [c for c in calls if isinstance(c.out, int) and not isinstance(c.out, bool) and c.out >= 0]
    if len(whole) != len(calls):
        excluded["non_integer_output"] += len(calls) - len(whole)      # counted, never dropped silently
    calls = whole
    months = sorted({c.month for c in calls})
    outs = [c.out for c in calls]
    oos = {}
    for i, m in enumerate(months[1:], 1):
        prior = [c.out for c in calls if c.month in months[:i]]
        cur = [c for c in calls if c.month == m]
        if prior and cur:
            oos[m] = dict(shape(cur, cap_for(prior)[0]), cap_learned_from=months[:i])
    return {
        "population": {"definition": "claude-code rows with provider-reported usage, 2xx",
                       "calls": len(calls), "excluded": dict(excluded),
                       "read": stats, "folded_rows": len(folded["rows"])},
        "estimator": {"percentile": mta.PERCENTILE, "buffer_pct": mta.BUFFER_PCT, "floor": mta.FLOOR},
        "all": shape(calls),
        "main_thread": shape([c for c in calls if not c.sub]),
        "sub_agent": shape([c for c in calls if c.sub]),
        "by_month": {m: shape([c for c in calls if c.month == m]) for m in months},
        "next_month_with_a_cap_learned_from_earlier_months": oos,
        "share_of_calls_longer_than": {str(t): _r(sum(1 for o in outs if o > t), len(outs))
                                       for t in THRESHOLDS},
        "share_of_calls_with_zero_output": _r(sum(1 for o in outs if o == 0), len(outs)),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=None, help="only calls on or after YYYY-MM-DD")
    a = ap.parse_args(argv)
    print(json.dumps(analyze(a.events_dir, a.since), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
