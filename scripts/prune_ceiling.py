#!/usr/bin/env python3
"""Ceiling for importance-weighted history pruning, read from the real per-call ledger.

READ-ONLY. Reads the local event store (``~/.cheaper/events``) through the same reader the
traffic analyzer uses, prints counts, ratios and rounded dollars, and never prints a session
id, a path or any text (the store holds none).

THE QUESTION. A relevance pruner drops or digests old turns. Doing that on a request whose
prompt cache is WARM moves the cached prefix: everything after the first changed message is
written again at 1.25x instead of read at 0.1x, which costs more than a pruned turn saves
for as long as the session keeps going (docs/infra-savings/2026-12-20-importance-prune-
feasibility.md, section 4). So the layer may act only when the cache is already COLD, meaning
the gap since the session's previous call is past the cache lifetime, and must then repeat
the same prune on every later request so the new prefix stays stable. The ledger can measure
exactly two things about that:

  * the POOL: how many calls, how many input tokens and how many dollars sit on a cold call;
  * a MODEL of the saving at an assumed removable share ``f`` of the history, applied on the
    cold call (billed at the write rate) and carried to every warm call after it, until the
    next cold call re-decides (billed at the read rate).

WHAT IT CANNOT MEASURE, AND SAYS SO. ``f`` itself. The ledger holds tokens, not content, so
it cannot say how much of a history is irrelevant to the next turn. That depends on the
text, and reading harness transcripts to find out is not done here. The table is therefore
a SENSITIVITY over f, not a forecast: it shows how much f would have to be, and the
shadow mode of the layer measures the real f (counts only) on live traffic. The history
size is also a proxy: a call's prompt minus the session's first-call prompt (the stable head:
system, tools and the first turn). The recent turns the layer must keep are not subtracted,
so every figure is an upper bound for its f.

Scope: claude-code rows with provider-reported usage and a catalog price; the main thread
only for the model, because a sub-agent shares the session id and interleaves, so its gaps
say nothing about its own cache. Sub-agent calls stay in the spend denominator.

Usage:
    python3 scripts/prune_ceiling.py [--events-dir DIR] [--since YYYY-MM-DD]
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

import traffic_analysis as ta  # noqa: E402  (also puts the gateway app on sys.path)
import pricing  # noqa: E402
import store  # noqa: E402

TTL_5M = 300
TTL_1H = 3600
FRACTIONS = (0.05, 0.10, 0.20, 0.30, 0.50, 1.00)
MISS_SHARE = 0.10        # a call "missed" when the provider read under this share of its prompt
MISS_MIN_TOKENS = 1000   # and the prompt was big enough for a cache to matter


class Rec:
    """One priced, folded call. Rates are dollars per token."""

    __slots__ = ("sess", "ts", "month", "sub", "tin", "inn", "cr", "w5", "w1", "out", "rt",
                 "gap", "cold", "missed", "head", "ttl")

    def __init__(self):
        self.gap = None
        self.cold = False
        self.missed = False
        self.head = 0
        self.ttl = TTL_5M


def build_recs(rows, since, excluded):
    """Population: claude-code, provider-reported usage, 2xx, priceable. Same filters as
    ``traffic_analysis._build_calls``, with the per-token rates kept for the model."""
    out = []
    for r in rows:
        if r.get("harness") != "claude-code":
            excluded["other_harness"] += 1
            continue
        if r.get("usrc") != "body":
            excluded["estimated_usage"] += 1
            continue
        st = store._js_number(r.get("status"))
        if st is not None and st != 0 and not (200 <= st < 300):
            excluded["non_2xx"] += 1
            continue
        pday = r.get("pday") if isinstance(r.get("pday"), str) else None
        if since and (not pday or pday < since):
            excluded["before_since"] += 1
            continue
        if store.iso_day_ms(pday) is None:
            excluded["undated"] += 1
            continue
        entry = pricing.resolve_model(r.get("served"), pday)
        if entry is None:
            excluded["unpriced"] += 1
            continue
        c = Rec()
        c.sess = r.get("sess") or ""
        c.ts = store._num0(r.get("ts"))
        c.month = pday[:7]
        c.sub = bool(r.get("sub"))
        c.inn = store._num0(r.get("in"))
        c.cr = store._num0(r.get("cr"))
        c.w5 = store._num0(r.get("c5")) + store._num0(r.get("cu"))
        c.w1 = store._num0(r.get("c1"))
        c.out = store._num0(r.get("out"))
        c.tin = c.inn + c.cr + c.w5 + c.w1
        rt = pricing.rates_for(entry, input_tokens=c.tin, speed=r.get("speed") or None,
                               service_tier=r.get("svc") or None)
        if rt is None or any(rt.get(k) is None for k in ("in", "out", "cacheRead", "cacheWrite")):
            excluded["unpriced"] += 1
            continue
        w1 = rt.get("cacheWrite1h")
        c.rt = (rt["in"] / 1e6, rt["cacheRead"] / 1e6, rt["cacheWrite"] / 1e6,
                (rt["cacheWrite"] if w1 is None else w1) / 1e6, rt["out"] / 1e6)
        out.append(c)
    return out


def spend(c):
    rin, rread, rw5, rw1, rout = c.rt
    return c.inn * rin + c.cr * rread + c.w5 * rw5 + c.w1 * rw1 + c.out * rout


def annotate(recs):
    """Per-session main-thread order, the gap to the previous main-thread call, and whether
    that call was COLD (gap past the lifetime that call's cache had) and whether the provider
    reported a miss. Returns {session: [main-thread Rec in time order]}."""
    by = collections.defaultdict(list)
    for c in recs:
        if c.sess and c.ts and not c.sub:
            by[c.sess].append(c)
    for lst in by.values():
        lst.sort(key=lambda c: c.ts)
        seen_1h = lst[0].w1 > 0
        for prev, c in zip(lst, lst[1:]):
            seen_1h = seen_1h or prev.w1 > 0
            c.gap = (c.ts - prev.ts) / 1000.0
            # The longest lifetime any earlier call of the session asked for: a request may mix
            # 1-hour and 5-minute entries (the 1-hour ones come first in the prompt), and the
            # ledger cannot say which part of the history sits behind which. Longer is safer.
            c.ttl = TTL_1H if seen_1h else TTL_5M
            c.head = lst[0].tin
            c.cold = c.gap > c.ttl
            c.missed = c.tin >= MISS_MIN_TOKENS and c.cr < MISS_SHARE * c.tin
    return by


def _alive(c):
    """The provider read more than the head plus a tenth of the history: the history was cached."""
    return c.cr > c.head + MISS_SHARE * max(0, c.tin - c.head)


def _write_rate(c):
    """The rate this call's own cache writes were billed at: the 1-hour rate when it wrote
    mostly 1-hour entries, the 5-minute rate when it wrote any, else fresh input."""
    if c.w1 > 0 and c.w1 >= c.w5:
        return c.rt[3]
    if c.w5 > 0:
        return c.rt[2]
    return c.rt[0]


def model_savings(by_sess, fractions=FRACTIONS, base_kind="full"):
    """Dollars a pruner removing share ``f`` of the history would have saved, acting only on
    cold calls and repeating the same prune on every warm call after them.

    ``base_kind`` is what ``f`` applies to:
      full         the whole history (the prompt minus the session's first prompt): the layer
                   with the provider's own tool-result clearing OFF.
      beyond_trim  only what clearing leaves: at most the assistant output the session has
                   produced so far (tool results, which clearing removes, are the rest). An
                   UPPER bound on the non-tool-result history, since the output counter also
                   holds thinking that never goes back into the history, and the human turns
                   (unmeasured) are not added.

    COLD CALL, the cache really was cold (the provider read at most the head): the whole prompt
    is written anyway, so removing R tokens saves R at the write rate.
    COLD CALL, the cache was in fact ALIVE (the provider read more than the head plus a tenth of
    the history): the prune MOVES the prefix. The history that would have been read at the read
    rate is written instead, so the saving is (read history) x read rate less (what is left of
    it) x write rate, which is negative unless R is most of the history. That is the miss the
    layer is charged for; it is reported on its own line.
    WARM CALL after a cold one: the carried prune removes the same R at the read rate, until the
    next cold call decides again.
    The head is never removed, and a removed amount never exceeds the call's own history.
    """
    res = {f: {"write_side_usd": 0.0, "read_side_usd": 0.0, "false_cold_usd": 0.0,
               "removed_tokens": 0, "false_cold_calls": 0, "true_cold_calls_pruned": 0}
           for f in fractions}
    for lst in by_sess.values():
        if len(lst) < 2:
            continue
        head = lst[0].tin
        cum_out = lst[0].out
        base = 0                      # history the last cold call saw
        for prev, c in zip(lst, lst[1:]):
            hist = max(0, c.tin - head)
            avail = hist if base_kind == "full" else min(hist, cum_out)
            if c.cold:
                base = avail
            alive = c.cold and _alive(c)
            for f in fractions:
                removed = min(int(f * base), hist)
                if removed:
                    r = res[f]
                    r["removed_tokens"] += removed
                    if c.cold and alive:
                        read_hist = max(0, c.cr - head)
                        delta = read_hist * c.rt[1] - max(0, read_hist - removed) * _write_rate(c)
                        r["false_cold_usd"] += delta
                        r["false_cold_calls"] += 1
                    elif c.cold:
                        r["write_side_usd"] += removed * _write_rate(c)
                        r["true_cold_calls_pruned"] += 1
                    else:
                        r["read_side_usd"] += removed * c.rt[1]
            cum_out += c.out
    return res


def _ratio(n, d):
    return None if not d else round(n / d, 4)


def summarize(recs):
    by_sess = annotate(recs)
    total_spend = sum(spend(c) for c in recs)
    total_in = sum(c.tin for c in recs)
    later = [c for lst in by_sess.values() for c in lst[1:]]
    cold = [c for c in later if c.cold]
    warm = [c for c in later if not c.cold]
    cold_hist = [max(0, c.tin - lst[0].tin) for lst in by_sess.values() for c in lst[1:] if c.cold]
    one_h = [c for c in later if c.gap is not None]

    def table(kind):
        out = {}
        for f, v in model_savings(by_sess, base_kind=kind).items():
            gross = v["write_side_usd"] + v["read_side_usd"]
            net = gross + v["false_cold_usd"]
            out["%g" % f] = {
                "removed_tokens": v["removed_tokens"],
                "gross_saving_usd": round(gross, 2),
                "false_cold_charge_usd": round(v["false_cold_usd"], 2),
                "net_saving_usd": round(net, 2),
                "net_saving_share_of_all_spend": _ratio(net, total_spend),
                "read_side_share_of_gross": _ratio(v["read_side_usd"], gross),
                "cold_calls_pruned_true_cold": v["true_cold_calls_pruned"],
                "cold_calls_pruned_cache_was_alive": v["false_cold_calls"],
            }
        return out

    bands = ((TTL_5M, 1800), (1800, TTL_1H), (TTL_1H, 7200), (7200, 10 ** 9))
    by_band = {}
    for lo, hi in bands:
        sel = [c for c in later if c.gap is not None and lo < c.gap <= hi]
        by_band["%d-%ds" % (lo, hi if hi < 10 ** 9 else 0)] = {
            "calls": len(sel),
            "history_cache_alive": _ratio(sum(1 for c in sel if _alive(c)), len(sel)),
            "session_had_written_1h": _ratio(sum(1 for c in sel if c.ttl == TTL_1H), len(sel))}

    # How the share of cold calls whose history the provider still had cached falls as the gap
    # threshold is stretched (a margin the layer can add to cut false cold calls).
    alive_by_gap = {}
    for mult in (1, 1.5, 2, 4):
        sel = [c for c in later if c.gap is not None and c.gap > mult * c.ttl]
        alive_by_gap["%gx_ttl" % mult] = {
            "calls": len(sel),
            "history_cache_alive": _ratio(sum(1 for c in sel if _alive(c)), len(sel))}
    return {
        "population": {
            "calls": len(recs),
            "main_thread_calls_in_sessions": sum(len(l) for l in by_sess.values()),
            "main_thread_later_calls": len(later),
            "sessions_with_a_later_call": sum(1 for l in by_sess.values() if len(l) > 1),
            "spend_usd": round(total_spend, 2),
            "input_tokens": total_in,
        },
        "pool": {
            "definition": ("a main-thread call whose gap to the session's previous main-thread "
                           "call is past the longest cache lifetime the session has used (300 s, or 3600 s "
                           "once any earlier call of the session wrote a 1-hour entry)"),
            "cold_calls": len(cold),
            "cold_share_of_later_calls": _ratio(len(cold), len(later)),
            "cold_input_tokens_share_of_all_input": _ratio(sum(c.tin for c in cold), total_in),
            "cold_spend_share_of_all_spend": _ratio(sum(spend(c) for c in cold), total_spend),
            "median_history_tokens_on_a_cold_call": _median(cold_hist),
            "warm_calls_after_a_cold_call_in_their_session": _warm_run_total(by_sess),
        },
        "cold_gap_versus_provider_miss": {
            "later_calls_gap_cold": {"calls": len(cold),
                                     "provider_reported_miss": _ratio(sum(1 for c in cold if c.missed), len(cold))},
            "later_calls_gap_warm": {"calls": len(warm),
                                     "provider_reported_miss": _ratio(sum(1 for c in warm if c.missed), len(warm))},
        },
        "one_hour_writes": {
            "share_of_calls_followed_by_a_call_whose_previous_wrote_1h": _ratio(
                sum(1 for lst in by_sess.values() for p in lst[:-1] if p.w1 > 0),
                sum(1 for lst in by_sess.values() for _ in lst[:-1])),
        },
        "gaps_seconds": {"p50": _pct([c.gap for c in one_h], 50), "p90": _pct([c.gap for c in one_h], 90),
                         "p99": _pct([c.gap for c in one_h], 99)},
        "history_cache_alive_by_gap_threshold": alive_by_gap,
        "history_cache_alive_by_gap_band": by_band,
        "sensitivity_to_removable_share_f": {"full_history": table("full"),
                                             "beyond_provider_clearing": table("beyond_trim")},
        "note": ("f is NOT measured here: the ledger has no content. Each row is an upper bound "
                 "for its f (recent turns the layer must keep are not subtracted; history is the "
                 "prompt minus the session's first prompt). Digest tokens and the cost of the "
                 "gateway's own work are not charged."),
    }


def _pct(vals, p):
    return ta._pct(vals, p)


def _median(vals):
    return ta._pct(vals, 50)


def _warm_run_total(by_sess):
    """Warm calls that sit after at least one cold call in their session (the calls on which a
    carried prune would be read back at the cache-read rate)."""
    n = 0
    for lst in by_sess.values():
        seen_cold = False
        for c in lst[1:]:
            if c.cold:
                seen_cold = True
            elif seen_cold:
                n += 1
    return n


def analyze(events_dir=None, since=None):
    directory = events_dir or store.events_dir()
    read_stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
                  "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(directory, read_stats))
    excluded = collections.Counter()
    recs = build_recs(folded["rows"], since, excluded)
    out = summarize(recs)
    out["source"] = {"raw_log_lines_read": read_stats["rows"], "folded_rows": len(folded["rows"]),
                     "excluded": dict(excluded)}
    months = {}
    for m in sorted({c.month for c in recs}):
        sub = summarize([c for c in recs if c.month == m])
        months[m] = {"calls": sub["population"]["calls"],
                     "cold_share_of_later_calls": sub["pool"]["cold_share_of_later_calls"],
                     "cold_spend_share_of_all_spend": sub["pool"]["cold_spend_share_of_all_spend"],
                     "net_saving_share_at_f_0.2": sub["sensitivity_to_removable_share_f"]["full_history"]["0.2"]["net_saving_share_of_all_spend"]}
    out["by_month"] = months
    return out


def render_summary(r):
    p, pool = r["population"], r["pool"]
    lines = ["calls %s, spend $%s over %s main-thread later calls" % (
        p["calls"], p["spend_usd"], p["main_thread_later_calls"]),
        "cold calls %s = %s of later calls; %s of input tokens; %s of spend" % (
            pool["cold_calls"], pool["cold_share_of_later_calls"],
            pool["cold_input_tokens_share_of_all_input"], pool["cold_spend_share_of_all_spend"]),
        "median history on a cold call: %s tokens" % pool["median_history_tokens_on_a_cold_call"]]
    for kind, tab in r["sensitivity_to_removable_share_f"].items():
        for f, v in tab.items():
            lines.append("%s f=%s: gross $%s, false-cold charge $%s, net $%s = %s of all spend" % (
                kind, f, v["gross_saving_usd"], v["false_cold_charge_usd"], v["net_saving_usd"],
                v["net_saving_share_of_all_spend"]))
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
