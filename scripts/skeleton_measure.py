#!/usr/bin/env python3
"""How much traffic could a skeleton layer even reach? A read-only measurement.

QUESTION (docs/infra-savings/2026-12-20-skeleton-reuse-feasibility.md, section 5): hoist and
delta already place `cache_control` breakpoints on the stable head and prefix, but only when
the client set none. So the traffic a skeleton layer can add anything to is: calls with a large
prompt and NO cache usage at all. The event store records the provider's own cache counters
(``cr`` read, ``c5``/``c1``/``cu`` writes), not bodies, so "no cache usage" is the closest
observable stand-in for "no client breakpoint". It is a stand-in, not the thing: a client whose
only breakpoint sits under the model's minimum length also reads zero. That is why every figure
here is a bound, and `LABEL` says so.

Reads ``~/.cheaper/events`` (or --events-dir) through the step-one analyzer's own streaming
reader and ``store.fold``. Writes nothing. Prints counts, ratios and rounded dollars only: never
a session id, a path, a prompt or a response.

Usage:  python3 scripts/skeleton_measure.py [--events-dir DIR] [--min-tokens N] [--json-out F]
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

DEFAULT_MIN = 1024   # the smallest minimum cacheable prompt of any listed model but the 512 tier
LABEL = ("a BOUND: zero provider-reported cache usage is the stand-in for 'no client "
         "breakpoint'; a breakpoint under the model minimum also reads zero")


def classify(tin, cr, writes, min_tokens):
    """'small' (below the minimum, nothing can cache), 'cached' (any cache usage) or
    'uncached_large' (the only calls a breakpoint layer could add anything to)."""
    if tin < min_tokens:
        return "small"
    return "cached" if (cr + writes) > 0 else "uncached_large"


def _call(r):
    n = store._num0
    inn, cr = n(r.get("in")), n(r.get("cr"))
    wr = n(r.get("c5")) + n(r.get("c1")) + n(r.get("cu"))
    return inn, cr, wr, inn + cr + wr


def measure(rows, min_tokens=DEFAULT_MIN):
    """`rows` are folded store rows. Provider-reported usage and 2xx only, as the analyzer."""
    # Every class key exists from the first row, so a group with no call in a class reads 0
    # (a missing key would read as `None` and look like "not measured").
    groups = collections.defaultdict(lambda: collections.Counter({
        k: 0 for k in ("calls", "tin_total", "small_calls", "cached_calls", "uncached_large_calls",
                       "small_tin", "cached_tin", "uncached_large_tin")}))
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
    out = {"min_tokens": min_tokens, "label": LABEL, "skipped": dict(skipped), "groups": {}}
    for name, g in sorted(groups.items()):
        out["groups"][name] = dict(g, uncached_large_call_share=(
            round(g["uncached_large_calls"] / g["calls"], 4) if g["calls"] else None))
    # Sessions in which EVERY large call is uncached: the ones a per-session layer waits on.
    first_only = later = n_sess = 0
    for (_p, _h, _s), lst in sessions.items():
        lst.sort()
        large = [k for _t, k in lst if k != "small"]
        if large and all(k == "uncached_large" for k in large):
            n_sess += 1
            first_only += 1                 # the one call hoist cannot reach: the first
            later += len(large) - 1         # hoist's first marked call is the second; read on the third
    out["sessions_all_large_uncached"] = {"sessions": n_sess, "first_calls": first_only,
                                          "later_large_calls": later}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--min-tokens", type=int, default=DEFAULT_MIN)
    ap.add_argument("--json-out", default=None)
    a = ap.parse_args(argv)
    stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0, "future_schema": 0,
             "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(a.events_dir or store.events_dir(), stats))
    res = measure(folded["rows"], a.min_tokens)
    res["source"] = {"raw_lines": stats["rows"], "folded_rows": len(folded["rows"])}
    text = json.dumps(res, indent=2, sort_keys=True)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
