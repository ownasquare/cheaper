#!/usr/bin/env python3
"""Layer 5 (request_collapse) step zero: do identical requests overlap in time?

READ-ONLY. Reads the local per-call event store through the step-one loader
(``scripts/traffic_analysis.py``) and prints aggregates. No id, path or prompt is printed.

THE QUESTION. A collapse layer serves a duplicate from a request already in flight. It can
only save something when two requests with the same body are alive at the same moment.
The store holds no body and no duration, so the test is a CEILING built from what it does
hold: two calls are CANDIDATES for the same request when they share (session, served model,
total prompt size >= 1,000 tokens). Equal size is necessary for equal content and never
sufficient, so every count here bounds the real number from above.

WHAT ``ts`` IS. The transcript timestamp of ONE line of the turn. Claude Code writes a turn
many times while it streams and the usage grows with each line, so the adapter keeps the
line with the most output tokens (``cli/src/peek/adapters.js``, the ``byId`` note and the
keep-max rule); that is normally the last line written. ``ts`` is therefore about when the
response FINISHED, not when the request started. Two requests sent together end seconds
apart whenever their outputs differ in length, so a gap in ``ts`` is NOT a gap in start
times. The 0.5 s row (the spec's collapse window) can undercount real concurrent starts and
is not a ceiling. What bounds "alive at the same moment" is the wide rows (60 s and 300 s):
if even those are about zero, no overlap exists at any plausible generation time. A wide
row also counts calls that merely ran one after the other, so it only ever overstates.

A call is counted at window W when an EARLIER candidate sits within W seconds of it. The
chance control repeats the test with the earlier call's size shifted by a few tokens, which
a real repeat cannot satisfy; a session's own growth makes the shifted counts an
overestimate of chance, so the excess is biased toward zero: read the raw candidate rate
first and the excess second.

Usage:  python3 scripts/request_overlap.py [--events-dir DIR] [--since YYYY-MM-DD]
                                            [--json-out FILE] [--summary]
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import traffic_analysis as ta  # noqa: E402  (also puts the gateway app dir on sys.path)

store = ta.store
WINDOWS_S = (0.5, 2.0, 10.0, 60.0, 300.0)       # 0.5 s is the spec's collapse window
OFFSETS = (-61, -29, -13, -7, 7, 13, 29, 61)


def _spend(c):
    return None if c.cost is None else c.cost[0] + c.cost[1] + c.cost[2] + c.cost[3]


def _scope_key(c, scope):
    return (c.sess, c.served, c.tin) if scope == "session" else (c.served, c.tin)


def _hits(calls, scope, offset):
    """For each window, the calls that have an earlier same-scope candidate whose size is
    this call's size plus ``offset`` and whose start is within the window. Offset 0 is the
    test; the others are the coincidence control."""
    elig = sorted((c for c in calls if c.ts and c.tin >= ta.DUP_MIN),
                  key=lambda c: (c.ts, c.id))
    seen = collections.defaultdict(list)       # key -> [(ts, session)] in time order
    out = {w: [] for w in WINDOWS_S}
    for c in elig:
        key = _scope_key(c, scope)
        probe = (key[0], key[1], key[2] + offset) if scope == "session" \
            else (key[0], key[1] + offset)
        prior = [(t, s) for t, s in seen.get(probe, ()) if scope == "session" or s != c.sess]
        if prior:
            gap = (c.ts - prior[-1][0]) / 1000.0          # nearest earlier candidate
            for w in WINDOWS_S:
                if gap <= w:
                    out[w].append(c)
        seen[key].append((c.ts, c.sess))
    return out, len(elig)


def overlap(calls):
    total_spend = sum(s for s in map(_spend, calls) if s is not None)
    res = {"population_calls": len(calls),
           "eligible_calls": sum(1 for c in calls if c.ts and c.tin >= ta.DUP_MIN)}
    for scope in ("session", "global"):
        zero, n = _hits(calls, scope, 0)
        ctrl = [_hits(calls, scope, d)[0] for d in OFFSETS]
        rows = {}
        for w in WINDOWS_S:
            sel = zero[w]
            base = sum(len(x[w]) for x in ctrl) / float(len(OFFSETS))
            sp = sum(s for s in map(_spend, sel) if s is not None)
            rows[str(w)] = {
                "candidate_calls": len(sel),
                "rate": ta._ratio(len(sel), n),
                "spend_share": ta._ratio(sp, total_spend),
                "sub_agent_calls": sum(1 for c in sel if c.sub),
                "control_mean": round(base, 2),
                "excess_over_control": round(len(sel) - base, 2),
            }
        res[scope] = rows
    return res


def analyze(events_dir=None, since=None):
    directory = events_dir or store.events_dir()
    stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
             "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(directory, stats))
    excluded = collections.Counter()
    calls = ta._build_calls(folded["rows"], since, excluded)
    r = overlap(calls)
    r["source"] = {"read_stats": stats, "folded_rows": len(folded["rows"]),
                   "excluded": dict(excluded)}
    r["definition"] = ("candidate = same (session, served model, prompt size >= %d tokens) "
                       "as an earlier call; a CEILING, equal size is not equal content"
                       % ta.DUP_MIN)
    return r


def render_summary(r):
    lines = ["calls %d, eligible %d" % (r["population_calls"], r["eligible_calls"])]
    for scope in ("session", "global"):
        lines.append("scope: " + scope)
        for w, v in r[scope].items():
            lines.append("  within %5ss: %6d calls (%s of calls, %s of spend), control %.1f, "
                         "excess %.1f" % (w, v["candidate_calls"], v["rate"], v["spend_share"],
                                          v["control_mean"], v["excess_over_control"]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=None)
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args(argv)
    result = analyze(a.events_dir, a.since)
    text = json.dumps(result, indent=2, sort_keys=True)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(render_summary(result) if a.summary else (text if not a.json_out else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
