#!/usr/bin/env python3
"""How much traffic could a skeleton layer even reach? A read-only measurement.

QUESTION (docs/infra-savings/2026-12-20-skeleton-reuse-feasibility.md, section 5): hoist and
delta place `cache_control` breakpoints on the stable head and prefix, but only when the client
set none. So the calls where a breakpoint layer's WHOLE saving is still open are those with a
large prompt and NO cache usage at all. The event store records the provider's own cache counters
(``cr`` read, ``c5``/``c1``/``cu`` writes), not bodies, so "no cache usage" is the closest
observable stand-in for "no client breakpoint". It is a stand-in, not the thing: a client whose
only breakpoint sits under the model's minimum length also reads zero, and a call with a little
cache usage can still carry a large uncached remainder (the step-one report puts fresh input at
0.04% of the tokens in this store, which is why that does not change the answer here). So every
figure is a bound, and `LABEL` says so.

Reads ``~/.cheaper/events`` (or --events-dir) through the step-one analyzer's own streaming
reader and ``store.fold``. Writes nothing. Prints counts and ratios only: never a session id, a
path, a prompt or a response. A missing events directory exits 2 instead of printing an empty
answer, as does a ``--since`` that is not YYYY-MM-DD. ``--since`` drops rows before a day (the store's January segment is seed data).

Usage:  python3 scripts/skeleton_measure.py [--events-dir DIR] [--min-tokens N] [--since YYYY-MM-DD]
                                            [--json-out FILE]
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

import store  # noqa: E402
import traffic_analysis as ta  # noqa: E402

DEFAULT_MIN = 1024   # a prompt below the floor given here is `small`; 512-token models exist
LABEL = ("a BOUND: zero provider-reported cache usage is the stand-in for 'no client "
         "breakpoint'; a breakpoint under the model minimum also reads zero")
_CLASSES = ("small", "cached", "uncached_large")


def classify(tin, cr, writes, min_tokens):
    """'small' (below the floor), 'cached' (any cache read or write) or 'uncached_large'
    (at or above the floor with no cache usage at all)."""
    if tin < min_tokens:
        return "small"
    return "cached" if (cr + writes) > 0 else "uncached_large"


def _call(r):
    n = store._num0
    inn, cr = n(r.get("in")), n(r.get("cr"))
    wr = n(r.get("c5")) + n(r.get("c1")) + n(r.get("cu"))
    return inn, cr, wr, inn + cr + wr


def measure(rows, min_tokens=DEFAULT_MIN, since=None):
    """`rows` are folded store rows. Provider-reported usage and 2xx only, as the analyzer;
    with `since`, only rows whose `pday` is on or after it."""
    # Every class key exists from the first row, so a group with no call in a class reads 0
    # (a missing key would read as `None` and look like "not measured").
    groups = collections.defaultdict(lambda: collections.Counter(
        {k: 0 for k in ["calls", "tin_total"] + [c + s for c in _CLASSES
                                                for s in ("_calls", "_tin")]}))
    sessions = collections.defaultdict(list)
    skipped = collections.Counter()
    for r in rows:
        if r.get("usrc") != "body":
            skipped["estimated_usage"] += 1
            continue
        st = store._js_number(r.get("status"))
        if st is not None and st != 0 and not (200 <= st < 300):
            skipped["non_2xx"] += 1
            continue
        pday = r.get("pday") if isinstance(r.get("pday"), str) else None
        if since and (not pday or pday < since):
            skipped["before_since"] += 1
            continue
        _inn, cr, wr, tin = _call(r)
        k = classify(tin, cr, wr, min_tokens)
        g = groups["%s|%s" % (r.get("prov") or "?", r.get("harness") or "?")]
        g["calls"] += 1
        g[k + "_calls"] += 1
        g["tin_total"] += tin
        g[k + "_tin"] += tin
        sess = r.get("sess")
        if sess and r.get("ts"):
            sessions[(r.get("prov"), r.get("harness"), sess)].append((store._num0(r.get("ts")), k))
    out = {"min_tokens": min_tokens, "since": since, "label": LABEL, "skipped": dict(skipped),
           "groups": {}}
    for name, g in sorted(groups.items()):
        out["groups"][name] = dict(g, uncached_large_call_share=(
            round(g["uncached_large_calls"] / g["calls"], 4) if g["calls"] else None))
    # Sessions in which EVERY large call is uncached: the only ones a per-session layer waits on.
    n_sess = later = 0
    for lst in sessions.values():
        lst.sort()
        large = [k for _t, k in lst if k != "small"]
        if large and all(k == "uncached_large" for k in large):
            n_sess += 1
            later += len(large) - 1         # the first large call is the one no session layer reaches
    out["sessions_all_large_uncached"] = {"sessions": n_sess, "later_large_calls": later}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--min-tokens", type=int, default=DEFAULT_MIN)
    ap.add_argument("--since", default=None, help="only calls on or after YYYY-MM-DD")
    ap.add_argument("--json-out", default=None)
    a = ap.parse_args(argv)
    if a.since and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.since):
        # a string compare: "2026-8-1" would silently drop every August row
        print("skeleton_measure: --since must be YYYY-MM-DD", file=sys.stderr)
        return 2
    directory = a.events_dir or store.events_dir()
    if not os.path.isdir(directory):
        print("skeleton_measure: events directory not found", file=sys.stderr)
        return 2
    stats = collections.Counter()           # a Counter: a key the reader adds later cannot KeyError
    folded = store.fold(ta._iter_rows(directory, stats))
    res = measure(folded["rows"], a.min_tokens, a.since)
    res["source"] = {"reader": dict(stats), "folded_rows": len(folded["rows"])}
    text = json.dumps(res, indent=2, sort_keys=True)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
