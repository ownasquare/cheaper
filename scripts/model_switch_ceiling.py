#!/usr/bin/env python3
"""Ceiling for a cache-correct downward model switch, read from the real per-call ledger.

READ-ONLY. Reads the local event store (``~/.cheaper/events``) through the reader the traffic analyzer
uses, prints counts, ratios and rounded dollars, and never prints a session id, a path or any text.

THE QUESTION (fragment set, layer 6, ``model_switch``). Spec 6.2 would move a session to a cheaper model
when the projected next-turn cost on the current one exceeds a multiple of the cheaper model's. Each model
has its own prompt cache, so the switch turn re-writes the whole conversation at the new model's cache-write
rate. This script replays the real main-thread calls and prices, per session, what a downward switch to the
router's sonnet or haiku target would have saved IF it had been free of quality loss:

  * ``oracle``: the best switch point per session, with perfect foresight (an upper bound, never a forecast);
  * ``online H``: a rule that sees only the calls before the switch and expects ``H`` more turns;
  * ``literal``: the spec's trigger as written, a cache-blind price ratio at or above a multiple;
  * the model changes the harness itself made inside a session (this ledger is the harness history, not the gateway's).

WHAT IT CANNOT MEASURE, AND SAYS SO. Whether the cheaper model would have done the same work: the ledger
holds tokens, not content or outcomes, and no learning.db exists. Every saving here assumes the same
output tokens (``--out-mult`` scales them) and the same outcome, so it is a price ceiling only. Dollars use
``pricing.rates_for`` on today's catalog for both legs; speed and service tier are ignored (``baseline_check``
compares the re-priced baseline with the analyzer's own cost).

Usage:
    python3 scripts/model_switch_ceiling.py [--events-dir DIR] [--since YYYY-MM-DD] [--out-mult X]
                                            [--multiple M] [--json-out FILE]
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import traffic_analysis as ta  # noqa: E402  (also puts the gateway app on sys.path)
import pricing  # noqa: E402
import store  # noqa: E402

TTL_S = 300.0          # the provider's default cache lifetime; a longer gap means the cache is already cold
HORIZONS = (3, 10, 30)  # turns an online rule expects to remain
TARGET_TIERS = ("sonnet", "haiku")


def bill(entry, inn, cr, w5, w1, out, as_write=0.0, out_mult=1.0):
    """One call's dollars on `entry`: the five terms ``pricing.cost_of_model`` uses. `as_write` of the
    cache-read tokens are billed at the 5-minute write rate instead (the switch turn on a cold new cache)."""
    r = pricing.rates_for(entry, input_tokens=inn + cr + w5 + w1)
    return (inn * r["in"] + (cr - as_write) * r["cacheRead"] + (w5 + as_write) * r["cacheWrite"]
            + w1 * r["cacheWrite1h"] + out * out_mult * r["out"]) / 1e6


class Row:
    """One main-thread call with its price on the served model and on a downward target."""
    __slots__ = ("served", "tin", "gap", "inn", "cr", "w5", "w1", "out", "base", "cf", "sw", "down")


def build_rows(calls, target, out_mult):
    """Rows for one session, oldest first. ``down`` is True for a call the target would have replaced:
    a priced call served by a higher tier. ``cf`` is that call on the target when its cache is warm,
    ``sw`` when it is the switch turn (its cache-read tokens re-written at the target's write rate)."""
    ent_t = pricing.resolve_model(target)
    t_rank = pricing.rank(pricing.model_tier(target))
    rows = []
    for c in calls:
        ent = pricing.resolve_model(c.served)
        if ent is None:
            continue
        r = Row()
        r.served, r.tin, r.gap = c.served, c.tin, c.gap
        r.inn, r.cr, r.w5, r.w1, r.out = c.inn, c.cr, c.w5, c.w1, c.out
        r.base = bill(ent, c.inn, c.cr, c.w5, c.w1, c.out)
        r.down = ent_t is not None and pricing.rank(pricing.model_tier(c.served)) > t_rank
        if r.down:
            r.cf = bill(ent_t, c.inn, c.cr, c.w5, c.w1, c.out, 0.0, out_mult)
            r.sw = bill(ent_t, c.inn, c.cr, c.w5, c.w1, c.out, c.cr, out_mult)
        else:
            r.cf = r.sw = r.base
        rows.append(r)
    return rows


def suffix_tables(rows):
    """saving(k) for every switch start k in O(n): the saving over the converted calls from k on, minus the
    one-time penalty of the first converted call. Also next_down[k], the first converted call at or after k."""
    n = len(rows)
    suf = [0.0] * (n + 1)
    nxt = [None] * (n + 1)
    for j in range(n - 1, -1, -1):
        suf[j] = suf[j + 1] + (rows[j].base - rows[j].cf if rows[j].down else 0.0)
        nxt[j] = j if rows[j].down else nxt[j + 1]
    return suf, nxt


def saving_from(rows, tables, k):
    suf, nxt = tables
    first = nxt[k] if k < len(rows) else None
    if first is None:
        return 0.0
    return suf[k] - (rows[first].sw - rows[first].cf)


def blind_ratio(prev, target):
    """The spec's trigger as written: next-turn cost on the current model over the same turn on the target,
    list input and output rates only, no cache term (what ``router._unit_cost`` also does)."""
    a, b = pricing.resolve_model(prev.served), pricing.resolve_model(target)
    ra = pricing.rates_for(a, input_tokens=prev.tin)
    rb = pricing.rates_for(b, input_tokens=prev.tin)
    ca = prev.tin * ra["in"] + prev.out * ra["out"]
    cb = prev.tin * rb["in"] + prev.out * rb["out"]
    return ca / cb if cb else 0.0


def first_fire(rows, rule):
    """The first call index at which `rule(rows, k)` says switch, deciding on the calls before k only."""
    for k in range(1, len(rows)):
        if rows[k].down and rows[k - 1].down and rule(rows, k):
            return k
    return None


def online_rule(horizon, cold_only):
    def rule(rows, k):
        prev, cold = rows[k - 1], rows[k].gap is not None and rows[k].gap > TTL_S
        if cold_only and not cold:
            return False
        penalty = 0.0 if cold else prev.sw - prev.cf
        return horizon * (prev.base - prev.cf) - penalty > 0
    return rule


def literal_rule(target, multiple):
    return lambda rows, k: blind_ratio(rows[k - 1], target) >= multiple


def evaluate_session(rows, target, multiple):
    """Per-session results: the oracle ceiling and each rule's realized saving (None when it never fires)."""
    tables = suffix_tables(rows)
    best = max((saving_from(rows, tables, k) for k in range(len(rows))), default=0.0)
    rules = {"literal": literal_rule(target, multiple)}
    for h in HORIZONS:
        rules["online_%d" % h] = online_rule(h, False)
        rules["online_%d_cold" % h] = online_rule(h, True)
    out = {"oracle": max(0.0, best), "spend": sum(r.base for r in rows)}
    for name, rule in rules.items():
        k = first_fire(rows, rule)
        out[name] = None if k is None else saving_from(rows, tables, k)
    return out


def fold(per_session, names):
    """Totals over sessions: dollars, how many sessions fired, how many of those lost money."""
    spend = sum(s["spend"] for s in per_session)
    res = {"spend": round(spend, 2), "sessions": len(per_session),
           "oracle": {"saving": round(sum(s["oracle"] for s in per_session), 2),
                      "sessions_positive": sum(1 for s in per_session if s["oracle"] > 0.005)}}
    for n in names:
        got = [s[n] for s in per_session if s[n] is not None]
        res[n] = {"fired": len(got), "net": round(sum(got), 2),
                  "lost_money": sum(1 for g in got if g < 0),
                  "lost": round(sum(g for g in got if g < 0), 2)}
    return res


def write_dollars(c):
    ent = pricing.resolve_model(c.served)
    r = pricing.rates_for(ent, input_tokens=c.tin)
    return (c.w5 * r["cacheWrite"] + c.w1 * r["cacheWrite1h"]) / 1e6


def model_changes(sessions):
    """Model changes inside a session: a call whose served model differs from the session's previous
    call. Compares the cache-write dollars on warm switch calls with warm non-switch calls (gap within the TTL)."""
    n = nsw = 0
    sw_w, ot_w = [], []
    for calls in sessions:
        prev = None
        for c in calls:
            if pricing.resolve_model(c.served) is None:
                continue
            n += 1
            if prev is not None and prev.served != c.served:
                nsw += 1
                if c.gap is not None and c.gap <= TTL_S:
                    sw_w.append(write_dollars(c))
            elif prev is not None and c.gap is not None and c.gap <= TTL_S:
                ot_w.append(write_dollars(c))
            prev = c
    m_sw = statistics.fmean(sw_w) if sw_w else None
    m_ot = statistics.fmean(ot_w) if ot_w else None
    excess = None if m_sw is None or m_ot is None else round((m_sw - m_ot) * len(sw_w), 2)
    return {"priced_calls": n, "switch_calls": nsw, "switch_share": round(nsw / n, 4) if n else None,
            "warm_switch_calls": len(sw_w), "mean_write_usd_warm_switch": None if m_sw is None else round(m_sw, 5),
            "mean_write_usd_warm_other": None if m_ot is None else round(m_ot, 5),
            "excess_rewrite_usd_estimate": excess}


def spend_by_model(sessions):
    out = collections.Counter()
    for calls in sessions:
        for c in calls:
            ent = pricing.resolve_model(c.served)
            if ent is not None:
                out[ent["id"]] += bill(ent, c.inn, c.cr, c.w5, c.w1, c.out)
    return {k: round(v, 2) for k, v in out.most_common(8)}


def analyze(events_dir=None, since=None, out_mult=1.0, multiple=1.5):
    directory = events_dir or store.events_dir()
    stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0, "future_schema": 0,
             "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(directory, stats))
    excluded = collections.Counter()
    calls = ta._build_calls(folded["rows"], since, excluded)
    by_sess = ta._annotate(calls)
    sessions = [[c for c in lst if not c.sub] for lst in by_sess.values()]
    sessions = [s for s in sessions if len(s) >= 2]
    names = ["literal"] + ["online_%d%s" % (h, sfx) for h in HORIZONS for sfx in ("", "_cold")]
    out = {"population": {"definition": "claude-code main-thread rows, provider-reported usage, 2xx, in a session "
                                        "with 2 or more calls", "calls": sum(len(s) for s in sessions),
                          "sessions": len(sessions), "sub_agent_calls_excluded": sum(1 for c in calls if c.sub),
                          "excluded": dict(excluded)},
           "out_mult": out_mult, "literal_multiple": multiple,
           "spend_by_served_model": spend_by_model(sessions), "model_changes_in_session": model_changes(sessions),
           "targets": {}}
    mine = sum(bill(pricing.resolve_model(c.served), c.inn, c.cr, c.w5, c.w1, c.out)
               for s in sessions for c in s if pricing.resolve_model(c.served) is not None)
    theirs = sum(sum(c.cost[:4]) for s in sessions for c in s
                 if c.cost is not None and pricing.resolve_model(c.served) is not None)
    out["baseline_check"] = {"repriced_usd": round(mine, 2), "analyzer_usd_without_rewrite_exposure": round(theirs, 2),
                             "ratio": None if not theirs else round(mine / theirs, 4)}
    for tier in TARGET_TIERS:
        target = pricing.representative_for("anthropic", tier)
        per = [evaluate_session(build_rows(s, target, out_mult), target, multiple) for s in sessions]
        out["targets"][target] = fold(per, names)
    return out


def render_summary(r):
    p = r["population"]
    lines = ["main-thread calls %s in %s sessions (sub-agent calls excluded: %s); out_mult %s"
             % (p["calls"], p["sessions"], p["sub_agent_calls_excluded"], r["out_mult"]),
             "model changes inside a session: %s" % json.dumps(r["model_changes_in_session"], sort_keys=True),
             "spend by served model: %s" % json.dumps(r["spend_by_served_model"]),
             "baseline check: %s" % json.dumps(r["baseline_check"])]
    for target, t in r["targets"].items():
        lines.append("target %s: spend $%s, oracle $%s (%s sessions positive)"
                     % (target, t["spend"], t["oracle"]["saving"], t["oracle"]["sessions_positive"]))
        for k, v in t.items():
            if k not in ("spend", "sessions", "oracle"):
                lines.append("    %-16s fired %-4s net $%-10s lost-money sessions %-4s ($%s)"
                             % (k, v["fired"], v["net"], v["lost_money"], v["lost"]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=None)
    ap.add_argument("--out-mult", type=float, default=1.0)
    ap.add_argument("--multiple", type=float, default=1.5)
    ap.add_argument("--json-out", default=None)
    a = ap.parse_args(argv)
    result = analyze(a.events_dir, a.since, a.out_mult, a.multiple)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=1, sort_keys=True)
    print(render_summary(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
