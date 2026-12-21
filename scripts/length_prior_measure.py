#!/usr/bin/env python3
"""How short are the model's answers on the local event store? (step zero for `length_prior`)

READ-ONLY. Reads ``~/.cheaper/events`` through the analyzer's own loader and the product's own
``store.fold``, and prints counts and ratios. It never writes, never calls a provider, and never
prints a session id, a path, a model response or a prompt (the store holds no text; see
``cli/src/peek/emit.js``).

WHY IT EXISTS. The spec for `length_prior` adds a length note only for a task class whose
historical median output is under 120 tokens. Two things have to be true before that can save
anything: such a class has to exist in the traffic, and it has to carry enough output spend to be
worth a note. The event store cannot answer the first directly, because it records no task class
(the class comes from ``task_class.classify`` on the request text, at request time, and is never
stored) and no ``tools`` field (the shipped ``budget`` layer refuses any request with tools).
What it does carry is the provider-reported ``out`` per call, which bounds the second.

WHAT IT REPORTS
    output_tokens          mean and nearest-rank percentiles of per-call output (the repo's
                           ``_pct`` convention: the ceil-rank element, no interpolation)
    short_calls[T]         calls with ``out < T``: their share of calls, of output tokens, of
                           output spend, and of TOTAL spend
    ceiling[T]             the share of total spend those calls could save. The only real ceiling is
                           `every_output_token_removed` (not reachable). `at_illustrative_reduction`
                           applies ILLUSTRATIVE_REDUCTION and is NOT a bound (see its comment)
    all_calls_*            the same two figures for a note on EVERY call, tools included: the
                           family-wide ceiling for any request-side output-shaping layer on this
                           traffic, `budget` included
    by_group, by_family    main thread vs sub-agent, and by served model family
    by_content_tier        the router's frozen content verdict on the request text (`ctier`:
                           haiku / sonnet / opus, or none). It is the only per-class field the
                           store has, and it is NOT the gateway's task-class vocabulary
                           (summarize / explain / review / code_*): it says how hard the router
                           judged the request, not what kind of work it was

WHAT IT CANNOT SAY (the doc says so too)
    * which calls are in a "short class": no class is stored. `short_calls` bounds the short CALLS,
      not the long calls that sit inside a class whose median is short.
    * which calls carry `tools`, so what share of calls a request-side note could ever reach.
    * anything about quality: a shorter answer is not shown to be as good.

Usage:
    python3 scripts/length_prior_measure.py [--events-dir DIR] [--since YYYY-MM-DD] [--json-out FILE]
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import traffic_analysis as ta  # noqa: E402  (FIRST: it puts the gateway app dir on sys.path)
import store  # noqa: E402

SHORT_GATE = 120            # the spec's gate: a class qualifies only when its median is under this
THRESHOLDS = (50, SHORT_GATE, 250)
# ILLUSTRATIVE, NOT A BOUND. The only published number near this question is "39 % fewer output
# tokens, about 13 % less cost" (platform.claude.com, "Optimizing for cost and intelligence",
# footnote 26, read 2026-12-21). It is ONE triage job going from a two-line final-answer format to
# a one-line format, three runs each, on one model, with thinking tokens in about half the
# responses. It is a format change, not a length note, and nothing here shows it carries over to a
# "typical length" sentence. It is printed beside the only real ceiling (every output token of the
# selected calls removed) so a reader can see how far apart they are, and for no other reason.
ILLUSTRATIVE_REDUCTION = 0.39
PCTS = (10, 25, 50, 75, 90, 99)
FAMILIES = ("haiku", "sonnet", "opus", "fable", "mythos")
CONTENT_TIERS = ("haiku", "sonnet", "opus")


def _fold_with_ctier(directory, read_stats):
    """`store.fold` over the analyzer's slim rows plus `ctier`, which the analyzer drops. The
    analyzer's KEEP tuple is restored afterwards, so this never changes what it does elsewhere."""
    saved = ta.KEEP
    ta.KEEP = saved + ("ctier",)
    try:
        return store.fold(ta._iter_rows(directory, read_stats))
    finally:
        ta.KEEP = saved


def tier_of(ctier):
    return ctier if ctier in CONTENT_TIERS else "none"


def family_of(served):
    s = str(served or "").lower()
    for f in FAMILIES:
        if f in s:
            return f
    return "other"


def _ratio(n, d):
    return None if not d else round(n / d, 6)


def _dist(vals):
    n = len(vals)
    return {
        "calls": n,
        "mean": None if not n else round(sum(vals) / n, 1),
        "pct": {("p%d" % p): ta._pct(vals, p) for p in PCTS},
        "max": max(vals) if vals else None,
    }


def _out_cost(c):
    return c.cost[3] if c.cost is not None else 0.0


def _total_cost(c):
    return sum(c.cost[:4]) if c.cost is not None else 0.0


def _short_block(calls, threshold, totals):
    sel = [c for c in calls if c.out < threshold]
    out_tok = sum(c.out for c in sel)
    out_usd = sum(_out_cost(c) for c in sel)
    share_total = _ratio(out_usd, totals["total_usd"])
    return {
        "calls": len(sel),
        "share_of_calls": _ratio(len(sel), totals["calls"]),
        "output_tokens": out_tok,
        "share_of_output_tokens": _ratio(out_tok, totals["out_tokens"]),
        "share_of_output_spend": _ratio(out_usd, totals["out_usd"]),
        "share_of_total_spend": share_total,
        "ceiling_share_of_total_spend": {
            "every_output_token_removed": share_total,
            "at_illustrative_reduction": None if share_total is None else round(share_total * ILLUSTRATIVE_REDUCTION, 6),
        },
    }


def _slice(calls, totals):
    outs = [c.out for c in calls]
    d = _dist(outs)
    d["share_under_gate"] = _ratio(sum(1 for v in outs if v < SHORT_GATE), len(outs))
    d["share_of_all_output_tokens"] = _ratio(sum(outs), totals["out_tokens"])
    return d


def analyze(events_dir=None, since=None):
    directory = events_dir or store.events_dir()
    read_stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
                  "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = _fold_with_ctier(directory, read_stats)
    ctier_by_id = {str(r.get("id") or ""): r.get("ctier") for r in folded["rows"]}
    excluded = collections.Counter()
    calls = ta._build_calls(folded["rows"], since, excluded)

    totals = {
        "calls": len(calls),
        "out_tokens": sum(c.out for c in calls),
        "out_usd": sum(_out_cost(c) for c in calls),
        "total_usd": sum(_total_cost(c) for c in calls),
    }
    out_share = _ratio(totals["out_usd"], totals["total_usd"])

    by_group = {
        "main_thread": _slice([c for c in calls if not c.sub], totals),
        "sub_agent": _slice([c for c in calls if c.sub], totals),
    }
    fam = collections.defaultdict(list)
    for c in calls:
        fam[family_of(c.served)].append(c)
    by_family = {name: _slice(fam[name], totals) for name in sorted(fam)}

    tier = collections.defaultdict(list)
    for c in calls:
        tier[tier_of(ctier_by_id.get(c.id))].append(c)
    by_content_tier = {name: _slice(tier[name], totals) for name in sorted(tier)}

    return {
        "source": {"raw_log_lines_read": read_stats["rows"], "read_stats": read_stats,
                   "folded_rows": len(folded["rows"])},
        "population": {
            "definition": "claude-code rows with provider-reported usage, 2xx (the analyzer's)",
            "calls": totals["calls"], "excluded": dict(excluded),
            "unpriced_calls": sum(1 for c in calls if c.cost is None),
            "window": {"first": min((c.month for c in calls), default=None),
                       "last": max((c.month for c in calls), default=None)},
        },
        "gate_tokens": SHORT_GATE,
        "illustrative_reduction": ILLUSTRATIVE_REDUCTION,
        "output_tokens": _dist([c.out for c in calls]),
        "output_share_of_total_spend": out_share,
        "short_calls": {str(t): _short_block(calls, t, totals) for t in THRESHOLDS},
        "all_calls_ceiling_share_of_total_spend": out_share,
        "all_calls_at_illustrative_reduction_share_of_total_spend": None if out_share is None
        else round(out_share * ILLUSTRATIVE_REDUCTION, 6),
        "by_group": by_group,
        "by_family": by_family,
        "by_content_tier": by_content_tier,
    }


def render_summary(r):
    d, g = r["output_tokens"], str(r["gate_tokens"])
    s = r["short_calls"][g]
    return "\n".join([
        "calls %s (%s..%s); output tokens mean %s, p50 %s, p90 %s, p99 %s" % (
            r["population"]["calls"], r["population"]["window"]["first"],
            r["population"]["window"]["last"], d["mean"], d["pct"]["p50"], d["pct"]["p90"],
            d["pct"]["p99"]),
        "output is %s of total spend (the ceiling for a note on EVERY call, tools included)" % (
            r["output_share_of_total_spend"],),
        "calls under %s output tokens: %s of calls, %s of output tokens, %s of total spend" % (
            g, s["share_of_calls"], s["share_of_output_tokens"], s["share_of_total_spend"]),
        "by content tier (router verdict, not the task-class vocabulary): " + "; ".join(
            "%s n=%s p50=%s under-gate=%s" % (k, v["calls"], v["pct"]["p50"], v["share_under_gate"])
            for k, v in r["by_content_tier"].items()),
        "ceiling for those calls: %s of total spend if every token went; %s at the illustrative reduction (not a bound)" % (
            s["ceiling_share_of_total_spend"]["every_output_token_removed"],
            s["ceiling_share_of_total_spend"]["at_illustrative_reduction"]),
    ])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=None, help="only calls on or after YYYY-MM-DD")
    ap.add_argument("--json-out", default=None)
    a = ap.parse_args(argv)
    result = analyze(a.events_dir, a.since)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(render_summary(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
