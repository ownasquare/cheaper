#!/usr/bin/env python3
"""Size the stable prompt head the clients already keep cached, and what a fragment lever could still reach.

Step zero of the fragment_cache layer (docs/infra-savings/2026-12-21-fragment-set-fragment-cache.md). Read-only,
over the same folded ledger as scripts/traffic_analysis.py (same population, same fold, same prices). Prints counts,
token totals and shares; never an id, a path or any text.

Definitions (the ledger holds no request bodies, so every one of these is a PROXY, and the doc says so):
  head        the median `cache_read` of session-first calls that read 1,000 tokens or more. A first call has no
              earlier call of its own, so what it read was written by another session: tools plus system prompt,
              and anything else two sessions happened to share. Its p10 is the closest to head-only.
  full miss   a later call that read under 1,000 tokens: its whole prompt, head included, was written again.
  ceiling     what would be saved if the head could be read at the cache-read rate on every full miss within the
              5-minute lifetime. An upper bound, not a forecast: it assumes the head was unchanged and readable.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import traffic_analysis as ta  # noqa: E402


def load_calls(events_dir=None, since=None):
    """The analyzer's own population, folded through the product's `store.fold`."""
    stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
             "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = ta.store.fold(ta._iter_rows(events_dir or ta.store.events_dir(), stats))
    calls = ta._build_calls(folded["rows"], since, collections.Counter())
    ta._annotate(calls)
    return calls


def _pct(vals, p):
    vals = sorted(vals)
    return vals[min(len(vals) - 1, int(p * len(vals)))] if vals else None


def _writes(c):
    return c.w5 + c.w1


def measure(calls):
    """Aggregates over folded, annotated calls. Every denominator is returned beside its ratio."""
    firsts = [c for c in calls if c.idx == 0]
    later = [c for c in calls if c.idx is not None and c.idx > 0]
    hit = [c.cr for c in firsts if c.cr >= ta.PREFIX_MIN]
    priced = [c for c in calls if c.cost]
    out = {"calls": len(calls), "sessions": len(firsts), "later_calls": len(later),
           "first_calls_reading_a_shared_head": len(hit)}
    if not (hit and later and priced):
        return {**out, "head": None, "full_miss": None, "ceiling": None}
    head = statistics.median(hit)
    tot_tin = sum(c.tin for c in calls)
    spend = sum(sum(c.cost[:4]) for c in priced)
    rd_tok, rd_usd = sum(c.cr for c in priced), sum(c.cost[1] for c in priced)
    wr_tok, wr_usd = sum(_writes(c) for c in priced), sum(c.cost[2] for c in priced)
    miss = [c for c in later if c.cr < ta.PREFIX_MIN]
    within = [c for c in miss if c.gap is not None and c.gap <= ta.TTL_S]
    head_read_usd = sum(min(c.cr, head) * c.cost[1] / c.cr for c in priced if c.cr)
    prem = (wr_usd / wr_tok - rd_usd / rd_tok) if (wr_tok and rd_tok) else None
    out["head"] = {
        "tokens_median": round(head), "tokens_p10": _pct(hit, 0.1), "tokens_p90": _pct(hit, 0.9),
        "mean_prompt_tokens": round(tot_tin / len(calls)), "share_of_mean_prompt": round(head / (tot_tin / len(calls)), 4),
        "later_calls_reading_at_least_1000": len(later) - len(miss)}
    out["full_miss"] = {
        "calls": len(miss), "share_of_later_calls": round(len(miss) / len(later), 5),
        "within_5_min_of_previous_call": len(within), "sub_agent_calls": sum(1 for c in miss if c.sub),
        "write_tokens": sum(_writes(c) for c in miss), "write_tokens_all_calls": sum(_writes(c) for c in calls)}
    out["ceiling"] = {
        "head_read_share_of_total_spend": round(head_read_usd / spend, 4),
        "head_rewrite_premium_share_of_total_spend_within_5_min": (
            None if prem is None else round(len(within) * head * prem / spend, 5)),
        "write_to_read_price_ratio_population_mean": None if prem is None else round(
            (wr_usd / wr_tok) / (rd_usd / rd_tok), 2)}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=None, help="only calls on or after YYYY-MM-DD")
    args = ap.parse_args(argv)
    json.dump(measure(load_calls(args.events_dir, args.since)), sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
