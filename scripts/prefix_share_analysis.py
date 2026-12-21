#!/usr/bin/env python3
"""Prefix-sharing probe for the `prefix_fork` feasibility doc.

READ-ONLY. Reads the local per-call event store (``~/.cheaper/events``) through the same
reader as ``scripts/traffic_analysis.py`` and prints aggregates. It never writes, never calls
a provider and never prints a session id, a path or any prompt text (the store holds none).

THE QUESTION. Provider prompt caching is keyed by a cumulative hash of the prefix, not by
session, so two sessions that send a byte-identical prefix already share one cache entry
inside an organisation and workspace (platform.claude.com, "Prompt caching", "Cache storage
and sharing"). A layer that "forks a shared prefix" can therefore only save what the provider
does NOT already share. This script bounds that residue from the provider's own counters:

  * A call whose ``cr`` (cache_read) is under 1,000 tokens matched no cached prefix: it is COLD.
  * A cold call that wrote 1,000 or more tokens paid the write premium (1.25x or 2x of the input
    rate) where a read would have cost 0.1x. That premium is the most any lever could recover.
  * It is recoverable at all only when SOMEBODY ELSE wrote the same prefix recently enough that
    it was still alive: a different session (cross-session) or a sibling sub-agent of the same
    session, on the same model, inside the cache lifetime (300 s, or 3,600 s for a 1-hour write).
    Otherwise nothing was there to read, and the only lever is a keep-alive, which is a different
    layer with a different cost.

WHAT IT CANNOT KNOW. The store has no prefix hash, so it cannot tell that two calls sent the
same bytes. "A peer was alive" is therefore a NECESSARY condition for a recoverable write, never
a sufficient one, and every figure here is a CEILING. The control table shows how much of the
sharing the provider already does: the warm rate of a first call with a live peer versus
without one.

Rows are folded through ``store.fold`` (the product's own reader) before anything is counted.

Usage:
    python3 scripts/prefix_share_analysis.py [--events-dir DIR] [--since YYYY-MM-DD]
                                             [--json-out FILE] [--summary]
"""

from __future__ import annotations

import argparse
import bisect
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))

import pricing  # noqa: E402
import store  # noqa: E402
import traffic_analysis as ta  # noqa: E402

COLD_BELOW = 1000            # cr under this = the provider matched no usable cached prefix
WROTE_AT_LEAST = 1000        # a call that wrote less than this left no head to share
WINDOW_5M_MS = 300 * 1000    # the default cache lifetime
WINDOW_1H_MS = 3600 * 1000   # the 1-hour write lifetime
GAP_BINS_S = (2, 10, 60, 300)


class C:
    """One population call. Mirrors ``traffic_analysis.Call`` and adds the per-token write
    premium (write price minus read price) the saving ceiling needs."""

    __slots__ = ("sess", "ts", "sub", "served", "cr", "w5", "w1", "inn", "out",
                 "p5", "p1", "usd", "idx")

    def __init__(self):
        self.idx = None


def build_calls(rows, since):
    """Same population rule as ``traffic_analysis._build_calls``: Claude Code rows with
    provider-reported usage and a 2xx status, from ``since``. Kept in step by a test."""
    out = []
    for r in rows:
        if r.get("harness") != "claude-code" or r.get("usrc") != "body":
            continue
        st = store._js_number(r.get("status"))
        if st is not None and st != 0 and not (200 <= st < 300):
            continue
        pday = r.get("pday") if isinstance(r.get("pday"), str) else None
        if since and (not pday or pday < since):
            continue
        c = C()
        c.sess = r.get("sess") or ""
        c.ts = store._num0(r.get("ts"))
        c.sub = bool(r.get("sub"))
        c.served = r.get("served")
        c.inn = store._num0(r.get("in"))
        c.cr = store._num0(r.get("cr"))
        c.w5 = store._num0(r.get("c5")) + store._num0(r.get("cu"))
        c.w1 = store._num0(r.get("c1"))
        c.out = store._num0(r.get("out"))
        c.p5 = c.p1 = c.usd = None
        if store.iso_day_ms(pday) is not None:
            entry = pricing.resolve_model(c.served, pday)
            if entry is not None:
                tin = c.inn + c.cr + c.w5 + c.w1
                rt = pricing.rates_for(entry, input_tokens=tin, speed=r.get("speed") or None,
                                       service_tier=r.get("svc") or None)
                c.p5 = (rt["cacheWrite"] - rt["cacheRead"]) / 1e6
                c.p1 = (rt["cacheWrite1h"] - rt["cacheRead"]) / 1e6
                c.usd = (c.inn * rt["in"] + c.cr * rt["cacheRead"] + c.w5 * rt["cacheWrite"]
                         + c.w1 * rt["cacheWrite1h"] + c.out * rt["out"]) / 1e6
        out.append(c)
    return out


def order_sessions(calls):
    """Sort by time and number each session's calls. Returns the sorted list of calls that
    have a session and a timestamp (the only ones that can be ordered)."""
    ok = sorted((c for c in calls if c.sess and c.ts), key=lambda c: (c.ts, c.sess))
    seen = collections.Counter()
    for c in ok:
        c.idx = seen[c.sess]
        seen[c.sess] += 1
    return ok


def _ratio(n, d):
    return None if not d else round(n / d, 4)


def _median(vals):
    if not vals:
        return None
    s = sorted(vals)
    return s[len(s) // 2]


class Timeline:
    """Per-model time-ordered calls, so "was a peer alive just before this call" is a bisect
    and a short backward scan, not a pass over the whole store."""

    def __init__(self, ordered):
        self._ts = collections.defaultdict(list)
        self._rows = collections.defaultdict(list)
        for c in ordered:
            self._ts[c.served].append(c.ts)
            self._rows[c.served].append(c)

    def peer(self, c, window_ms, *, same_session):
        """The nearest earlier call on the same model, inside the window, that is a PEER of
        `c`: a call of another session (same_session False) or another sub-agent call of
        this session (same_session True). Returns its gap in ms, or None. A call is never its
        own peer. The store carries no agent id, so a sub-agent's own earlier call also
        counts as a sibling: that can only overstate the ceiling, never understate it."""
        ts, rows = self._ts[c.served], self._rows[c.served]
        i = bisect.bisect_left(ts, c.ts) - 1
        while i >= 0 and c.ts - ts[i] <= window_ms:
            p = rows[i]
            if p is not c:
                if same_session:
                    if p.sess == c.sess and p.sub:
                        return c.ts - p.ts
                elif p.sess != c.sess:
                    return c.ts - p.ts
            i -= 1
        return None


def _write(c):
    return c.w5 + c.w1


def _premium(c, tokens):
    """Dollars the write premium costs on `tokens` of this call's write, at the call's own
    mix of 5-minute and 1-hour writes. None when the call cannot be priced."""
    if c.p5 is None:
        return None
    w = _write(c)
    if not w:
        return 0.0
    return tokens * (c.w5 * c.p5 + c.w1 * c.p1) / w


def _bucket(calls, head_tokens, total_usd):
    n = len(calls)
    wt = sum(_write(c) for c in calls)
    ceiling = head = 0.0
    priced = 0
    for c in calls:
        full = _premium(c, _write(c))
        if full is None:
            continue
        priced += 1
        ceiling += full
        head += _premium(c, min(_write(c), head_tokens)) or 0.0
    return {
        "calls": n, "priced_calls": priced, "write_tokens": wt,
        "premium_ceiling_usd": round(ceiling, 6),
        "premium_head_only_usd": round(head, 6),
        "ceiling_share_of_total_spend": _ratio(ceiling, total_usd),
        "head_only_share_of_total_spend": _ratio(head, total_usd),
    }


def _gap_bins(gaps_ms):
    """Counts of gaps by upper bound: `<=2s`, `2-10s`, ... The first bin is closed at 0."""
    s = [g / 1000.0 for g in gaps_ms]
    out, lo = {}, None
    for hi in GAP_BINS_S:
        label = "<=%gs" % hi if lo is None else "%g-%gs" % (lo, hi)
        out[label] = sum(1 for g in s if (lo is None or g > lo) and g <= hi)
        lo = hi
    return out


def analyze(events_dir=None, since=None):
    directory = events_dir or store.events_dir()
    stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0, "future_schema": 0,
             "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(directory, stats))
    calls = build_calls(folded["rows"], since)
    ordered = order_sessions(calls)
    tl = Timeline(ordered)
    total_usd = sum(c.usd for c in calls if c.usd is not None)
    sessions = {c.sess for c in ordered}

    firsts = [c for c in ordered if c.idx == 0]
    warm_firsts = [c for c in firsts if c.cr >= COLD_BELOW]
    head = _median([c.cr for c in warm_firsts]) or 0

    # ---- control: does a live peer change whether a first call is warm? -----------------
    rows = {"peer_within_5m": [], "peer_5m_to_1h_only": [], "no_peer_within_1h": []}
    for c in firsts:
        if tl.peer(c, WINDOW_5M_MS, same_session=False) is not None:
            rows["peer_within_5m"].append(c)
        elif tl.peer(c, WINDOW_1H_MS, same_session=False) is not None:
            rows["peer_5m_to_1h_only"].append(c)
        else:
            rows["no_peer_within_1h"].append(c)
    control = {k: {"first_calls": len(v),
                   "warm": sum(1 for c in v if c.cr >= COLD_BELOW),
                   "warm_share": _ratio(sum(1 for c in v if c.cr >= COLD_BELOW), len(v))}
               for k, v in rows.items()}

    # ---- A: cold first calls with a live peer session = the cross-session residue -------
    cold_firsts = [c for c in firsts if c.cr < COLD_BELOW and _write(c) >= WROTE_AT_LEAST]
    a5 = [c for c in cold_firsts if tl.peer(c, WINDOW_5M_MS, same_session=False) is not None]
    a1 = [c for c in cold_firsts if tl.peer(c, WINDOW_1H_MS, same_session=False) is not None]
    in_a1 = {id(c) for c in a1}
    a_none = [c for c in cold_firsts if id(c) not in in_a1]

    # ---- B: cold sub-agent calls with a live sibling sub-agent call ----------------------
    cold_subs = [c for c in ordered if c.sub and c.cr < COLD_BELOW and _write(c) >= WROTE_AT_LEAST]
    b_gaps, b5 = [], []
    for c in cold_subs:
        g = tl.peer(c, WINDOW_5M_MS, same_session=True)
        if g is not None:
            b5.append(c)
            b_gaps.append(g)
    subs = [c for c in ordered if c.sub]

    return {
        "source": {"read_stats": stats, "folded_rows": len(folded["rows"])},
        "population": {
            "calls": len(calls), "calls_in_session_order": len(ordered),
            "sessions": len(sessions), "sub_agent_calls": len(subs),
            "total_spend_usd": round(total_usd, 6),
            "unpriced_calls": sum(1 for c in calls if c.usd is None),
        },
        "shared_head_estimate": {
            "basis": "median cache_read of first calls that read >= 1000 tokens (the head the "
                     "provider already shared across sessions)",
            "tokens": head, "warm_first_calls": len(warm_firsts), "first_calls": len(firsts),
            "warm_first_share": _ratio(len(warm_firsts), len(firsts)),
        },
        "control_first_call_warm_rate_by_live_peer": control,
        "A_cold_first_calls": {
            "definition": "first call of a session, cr < 1000, wrote >= 1000 tokens",
            "all": _bucket(cold_firsts, head, total_usd),
            "with_peer_session_within_5m": _bucket(a5, head, total_usd),
            "with_peer_session_within_1h": _bucket(a1, head, total_usd),
            "no_peer_session_within_1h": _bucket(a_none, head, total_usd),
        },
        "B_cold_sub_agent_calls": {
            "definition": "sub-agent call, cr < 1000, wrote >= 1000 tokens",
            "all": _bucket(cold_subs, head, total_usd),
            "with_sibling_sub_agent_call_within_5m": _bucket(b5, head, total_usd),
            "gap_to_nearest_sibling_s": _gap_bins(b_gaps),
        },
        "note": ("Every dollar figure is a CEILING: it assumes the cold write would have been "
                 "a read of the shared head had the prefix and breakpoint matched. The store "
                 "has no prefix hash, so a live peer is necessary, never sufficient."),
    }


def render_summary(r):
    p, h, c = r["population"], r["shared_head_estimate"], r["control_first_call_warm_rate_by_live_peer"]
    a, b = r["A_cold_first_calls"], r["B_cold_sub_agent_calls"]
    lines = [
        "calls %s in %s sessions (%s sub-agent); total spend $%.2f" % (
            p["calls"], p["sessions"], p["sub_agent_calls"], p["total_spend_usd"]),
        "first calls warm: %s of %s = %s ; shared head ~%s tokens" % (
            h["warm_first_calls"], h["first_calls"], h["warm_first_share"], h["tokens"]),
    ]
    for k, v in c.items():
        lines.append("  warm rate, %s: %s of %s = %s" % (k, v["warm"], v["first_calls"], v["warm_share"]))
    for name, blk in (("A cold first calls", a["all"]),
                      ("A ... with peer session within 5m", a["with_peer_session_within_5m"]),
                      ("A ... with peer session within 1h", a["with_peer_session_within_1h"]),
                      ("B cold sub-agent calls", b["all"]),
                      ("B ... with sibling within 5m", b["with_sibling_sub_agent_call_within_5m"])):
        lines.append("%s: %s calls, %s written tokens, ceiling $%.2f (%s of spend), head-only $%.2f (%s)" % (
            name, blk["calls"], blk["write_tokens"], blk["premium_ceiling_usd"],
            blk["ceiling_share_of_total_spend"], blk["premium_head_only_usd"],
            blk["head_only_share_of_total_spend"]))
    lines.append("B sibling gaps: %s" % json.dumps(b["gap_to_nearest_sibling_s"]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=None, help="only calls on or after YYYY-MM-DD")
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args(argv)
    result = analyze(a.events_dir, a.since)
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
