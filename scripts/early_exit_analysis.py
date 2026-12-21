#!/usr/bin/env python3
"""Early-exit ceiling: how often do two consecutive agent-loop steps bring almost nothing new?

READ-ONLY. Reads the local per-call event store (``~/.cheaper/events``) through the same
reader and fold as ``scripts/traffic_analysis.py`` and prints aggregates. It never writes,
never calls a provider and never prints a session id, a path or a prompt: the store holds no
content, and this file prints counts, ratios and rounded dollar totals only.

WHY IT EXISTS. Layer 6 of batch C (``cli/assets/gateway/app/early_exit.py``) would advise a
client to stop an agent loop after TWO consecutive steps that were low-value for their cost.
Before anyone reads that advice, this measures the only part of the idea the event store can
answer, and says plainly what it cannot.

WHAT THE STORE CAN SEE, AND WHAT IT CANNOT
    can      each call's prompt size (``tin``), output tokens, and provider-reported cost, and
             when it happened. So it can see how much the context GREW between two consecutive
             calls of one stream. In an agent loop that growth is the model's own reply plus
             the new tool result, so a step whose growth is tiny brought almost nothing in.
    cannot   what a tool result SAID. There is no content, no hash, no open-item count and no
             completion phrase in the store. So "the same file was read twice" and "the model
             said it was done" are NOT measurable here, and neither is whether a step's
             information was useful. Size is the weakest of the three signals the library
             reads (novelty by hash, open items, explicit completion), and the only one this
             file can measure.
    cannot   where a loop ends. There is no human-turn marker. A RUN is a stretch of calls of
             one (session, sub-agent flag) stream with no gap over ``--gap-s`` seconds and no
             shrinking prompt (a shrink means a compaction, a clear, or two sub-agents
             interleaving). It is a stand-in for "one loop", chosen a priori, and the output
             repeats the gap so the reader can see it.

WHAT IT REPORTS, PER FLOOR (a step is LOW when the new context it added is under the floor)
    would-exit points      runs where two consecutive steps were low (the library's rule)
    ceiling                the dollars of every step AFTER the would-exit point, as a share of
                           all priced spend. An UPPER BOUND: it assumes every later step was
                           worthless, which the next two numbers test.
    persistence            P(next step low | previous low) and P(next low | two lows) against
                           P(low). If the rule predicts nothing, they are all about equal.
    regret proxy           how often a step with at least ``--big`` tokens of new context
                           followed a would-exit point within ``--lookahead`` steps, or later
                           in the run. A would-exit that is followed by a large new result
                           would have cut off real work.

Two size signals are reported because the store cannot tell them apart: ``growth`` (the whole
growth of the prompt) and ``net`` (growth minus the previous step's output tokens, floored at
zero). ``net`` is closer to "tool result size" but over-subtracts when thinking tokens are
counted in ``out`` and not re-sent, so neither is the true size.

Usage:
    python3 scripts/early_exit_analysis.py [--events-dir DIR] [--since YYYY-MM-DD]
                                           [--gap-s 60] [--big 3000] [--lookahead 3]
                                           [--json-out FILE] [--summary]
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

import traffic_analysis as ta  # noqa: E402  (also puts the gateway app dir on sys.path)

GAP_S = 60.0                          # a gap past this ends a run: a human, not the loop, was next
FLOORS = (100, 300, 1000, 3000)       # tokens of new context under which a step is LOW; fixed a priori
BIG = 3000                            # tokens of new context that count as real new information
LOOKAHEAD = 3                         # steps after a would-exit point in which a BIG step is a regret
SIGNALS = ("growth", "net")


def _ratio(n, d):
    return None if not d else round(n / d, 4)


def _pct(vals, p):
    if not vals:
        return None
    s = sorted(vals)
    return s[max(0, min(len(s) - 1, math.ceil(p / 100.0 * len(s)) - 1))]


# ---------------------------------------------------------------------------
# runs: stretches of one stream with no human-sized gap and no shrinking prompt
# ---------------------------------------------------------------------------

def build_runs(calls, gap_s=GAP_S, sub=None):
    """``(runs, stats)``. Each run is a list of ``(tin, out, cost_usd_or_None)`` in time order.

    A stream is one (session, sub-agent flag). ``sub`` keeps only the main thread (False) or
    only the sub-agent calls (True); None keeps both. The sub-agent stream POOLS every sub-agent
    of a session, so growth between two different sub-agents' calls is not a step: the main
    thread is the headline and the sub-agent stream is reported apart, with that caveat.
    A new run starts at a gap over ``gap_s`` or at a prompt that SHRANK (a compaction, a clear,
    or interleaved sub-agents): in both the growth between the two calls is not "what the step
    brought in", so it is not measured.
    """
    by = collections.defaultdict(list)
    for c in calls:
        if c.sess and c.ts and (sub is None or bool(c.sub) == sub):
            by[(c.sess, bool(c.sub))].append(c)
    runs, stats = [], collections.Counter()
    for lst in by.values():
        lst.sort(key=lambda c: (c.ts, c.id))
        cur, prev = [], None
        for c in lst:
            if prev is not None:
                if (c.ts - prev.ts) / 1000.0 > gap_s:
                    stats["run_ended_by_gap"] += 1
                    runs.append(cur)
                    cur = []
                elif c.tin < prev.tin:
                    stats["run_ended_by_shrinking_prompt"] += 1
                    runs.append(cur)
                    cur = []
            cur.append((c.tin, c.out, None if c.cost is None else sum(c.cost[:4])))
            prev = c
        if cur:
            runs.append(cur)
    stats["streams"] = len(by)
    return runs, stats


def _values(run, signal):
    """The new-context value of each step after the first (index 0 has no predecessor)."""
    out = [None]
    for k in range(1, len(run)):
        growth = run[k][0] - run[k - 1][0]
        out.append(growth if signal == "growth" else max(0, growth - run[k - 1][1]))
    return out


def analyze_runs(runs, *, floors=FLOORS, big=BIG, lookahead=LOOKAHEAD, total_cost=None):
    """The would-exit statistics over ``runs`` for every signal and floor. Pure.

    ``total_cost`` is the priced spend of the whole population (the ceiling's denominator);
    when None it is the spend of the steps inside ``runs``.
    """
    if total_cost is None:
        total_cost = sum(s[2] for r in runs for s in r if s[2] is not None)
    lens = [len(r) for r in runs]
    result = {
        "runs": len(runs),
        "steps_in_runs": sum(lens),
        "runs_of_3_or_more_steps": sum(1 for n in lens if n >= 3),
        "run_length": {"p50": _pct(lens, 50), "p90": _pct(lens, 90), "max": max(lens, default=None)},
        "total_priced_spend_usd": round(total_cost, 6),
        "unpriced_steps": sum(1 for r in runs for s in r if s[2] is None),
    }
    for signal in SIGNALS:
        vals = [_values(r, signal) for r in runs]
        flat = [v for vs in vals for v in vs if v is not None]
        sig = {"step_value_tokens": {"p10": _pct(flat, 10), "p25": _pct(flat, 25),
                                     "p50": _pct(flat, 50), "p75": _pct(flat, 75),
                                     "p90": _pct(flat, 90)},
               "floors": {}}
        for floor in floors:
            sig["floors"][str(floor)] = _at_floor(runs, vals, floor, big, lookahead, total_cost)
        result[signal] = sig
    return result


def _at_floor(runs, vals, floor, big, lookahead, total_cost):
    defined = low = 0
    pairs = pairs_low = triples = triples_low = 0
    exits = exits_at_end = regret_soon = regret_later = 0
    after_steps = 0
    after_cost = 0.0
    for run, vs in zip(runs, vals):
        low_flags = [None if v is None else v < floor for v in vs]
        exit_at = None
        for k in range(1, len(run)):
            defined += 1
            if low_flags[k]:
                low += 1
            if k >= 2 and low_flags[k - 1]:
                pairs += 1
                if low_flags[k]:
                    pairs_low += 1
            if k >= 3 and low_flags[k - 2] and low_flags[k - 1]:
                triples += 1
                if low_flags[k]:
                    triples_low += 1
            if exit_at is None and k >= 2 and low_flags[k - 1] and low_flags[k]:
                exit_at = k
        if exit_at is None:
            continue
        exits += 1
        later = list(range(exit_at + 1, len(run)))
        if not later:
            exits_at_end += 1
            continue
        after_steps += len(later)
        after_cost += sum(run[i][2] for i in later if run[i][2] is not None)
        if any(vs[i] >= big for i in later[:lookahead]):
            regret_soon += 1
        if any(vs[i] >= big for i in later):
            regret_later += 1
    return {
        "low_step_share": _ratio(low, defined),
        "persistence": {
            "p_low": _ratio(low, defined),
            "p_low_given_previous_low": _ratio(pairs_low, pairs),
            "p_low_given_two_previous_low": _ratio(triples_low, triples),
            "pairs": pairs, "triples": triples,
        },
        "would_exit_points": exits,
        "would_exit_at_the_end_of_the_run": exits_at_end,
        "steps_after_would_exit": after_steps,
        "ceiling_usd": round(after_cost, 6),
        "ceiling_share_of_priced_spend": _ratio(after_cost, total_cost),
        "regret": {
            "exits_with_a_later_step": exits - exits_at_end,
            "big_step_within_lookahead": regret_soon,
            "big_step_anywhere_later": regret_later,
            "share_within_lookahead": _ratio(regret_soon, exits - exits_at_end),
            "share_anywhere_later": _ratio(regret_later, exits - exits_at_end),
        },
    }


# ---------------------------------------------------------------------------
# the real store
# ---------------------------------------------------------------------------

def analyze(events_dir=None, since=None, gap_s=GAP_S, floors=FLOORS, big=BIG, lookahead=LOOKAHEAD):
    directory = events_dir or ta.store.events_dir()
    read_stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
                  "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = ta.store.fold(ta._iter_rows(directory, read_stats))
    excluded = collections.Counter()
    calls = ta._build_calls(folded["rows"], since, excluded)
    priced = [sum(c.cost[:4]) for c in calls if c.cost is not None]
    # One fold, several gaps: the gap is the least certain parameter (it stands in for "the
    # human spoke"), so the answer is shown at three of them and the reader sees the spread.
    by_gap = {}
    for g in sorted({gap_s, 300.0, 1800.0}):
        entry = {}
        for name, sub in (("main_thread", False), ("sub_agent", True)):
            runs, st = build_runs(calls, g, sub)
            entry[name] = dict(analyze_runs(runs, floors=floors, big=big, lookahead=lookahead,
                                            total_cost=sum(priced)), run_stats=dict(st))
        by_gap[str(g)] = entry
    result = {
        "source": {"raw_log_lines_read": read_stats["rows"], "read_stats": read_stats,
                   "folded_rows": len(folded["rows"])},
        "population": {
            "definition": "claude-code rows with provider-reported usage, 2xx",
            "calls": len(calls), "excluded": dict(excluded),
            "priced_calls": len(priced),
            "sub_agent_call_share": _ratio(sum(1 for c in calls if c.sub), len(calls)),
        },
        "parameters": {"gap_s": gap_s, "floors": list(floors), "big_tokens": big,
                       "lookahead_steps": lookahead},
        "by_gap": by_gap,
    }
    result["not_measured"] = [
        "the sub-agent stream pools every sub-agent of a session, so its steps may mix contexts",
        "novelty by content hash (the store holds no content)",
        "open items and explicit completion phrases (no content)",
        "whether a low-growth step was useful (a one-line 'tests pass' result is tiny and valuable)",
        "where a loop really ends (no human-turn marker); runs are a gap-based stand-in",
    ]
    return result


def render_summary(r):
    lines = ["calls %s ; sub-agent share of calls %s" % (
        r["population"]["calls"], r["population"]["sub_agent_call_share"])]
    for gap, entry in r["by_gap"].items():
        for name in ("main_thread", "sub_agent"):
            a = entry[name]
            lines.append("gap %ss %s: runs %s (>=3 steps: %s), median run %s steps" % (
                gap, name, a["runs"], a["runs_of_3_or_more_steps"], a["run_length"]["p50"]))
            for signal in SIGNALS:
                for floor, f in a[signal]["floors"].items():
                    p = f["persistence"]
                    lines.append(
                        "  %s floor %5s: low %s ; P(low|prev low) %s ; P(low|two low) %s ; exits %s ; "
                        "ceiling %s of spend ; big step within lookahead %s" % (
                            signal, floor, f["low_step_share"], p["p_low_given_previous_low"],
                            p["p_low_given_two_previous_low"], f["would_exit_points"],
                            f["ceiling_share_of_priced_spend"], f["regret"]["share_within_lookahead"]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=None, help="only calls on or after YYYY-MM-DD")
    ap.add_argument("--gap-s", type=float, default=GAP_S)
    ap.add_argument("--big", type=int, default=BIG)
    ap.add_argument("--lookahead", type=int, default=LOOKAHEAD)
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args(argv)
    result = analyze(a.events_dir, a.since, a.gap_s, FLOORS, a.big, a.lookahead)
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
