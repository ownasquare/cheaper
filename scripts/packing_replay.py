#!/usr/bin/env python3
"""Replay of provider-specific prompt packing over the local per-call event store.

READ-ONLY. Reads the per-call event store (``~/.cheaper/events``) through the product's own fold,
runs the packing selector over it chronologically, and prints counts, ratios and rounded dollars.
It never writes to the store, never calls a provider, and prints no session id, path or prompt (the
store holds no prompt text).

WHAT IT REPORTS
  census        rows per vendor family, harness and usage source: what a vendor-by-vendor selector
                could ever read. Only provider-reported (``usrc == body``) rows count.
  ttl census    what TTL the client already uses (write_1h share), and the gaps between calls.
  calibration   the simulator run on the TTL the client really used, against what the provider
                reported. If it does not reproduce the reads, its other numbers mean nothing.
  estimate      for each template, the simulated input dollars against the simulated as-sent
                dollars, with the exposure bound (the most the 1h premium could cost if nothing
                more were ever read). BASIS: a model of prefix residency, not a measurement.
  selection     the rolling-window selector run week by week. ``select`` reads OBSERVED outcomes,
                and every historical row is one arm ("as sent"), so it can only answer
                "fallback" (thin metrics). ``recommend`` reads the ESTIMATED outcomes and is a
                report, never an instruction.

Usage:
    python3 scripts/packing_replay.py [--events-dir DIR] [--since YYYY-MM-DD]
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
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))
sys.path.insert(0, HERE)

import packing as pk  # noqa: E402
import pricing  # noqa: E402
import store  # noqa: E402

GAP_EDGES = (60.0, 240.0, 300.0, 3600.0)
GAP_LABELS = ("le_60s", "60_240s", "240_300s", "300s_1h", "over_1h")
TEMPLATES = (pk.FALLBACK, "ttl_1h_slow", "ttl_1h")
WEEK_S = 7 * 86400.0


def load(events_dir=None):
    """Folded rows plus the read and fold counters."""
    import traffic_analysis as ta
    directory = events_dir or store.events_dir()
    stats = collections.Counter()
    folded = store.fold(ta._iter_rows(directory, stats))
    return folded["rows"], dict(stats), dict(folded["stats"])


def _ok(r):
    st = store._js_number(r.get("status"))
    return st is None or st == 0 or 200 <= st < 300


def census(rows):
    """Rows per family|harness|usage-source, and how many are usable (provider-reported, 2xx)."""
    c = collections.defaultdict(collections.Counter)
    for r in rows:
        fam = pricing.detect_family(r.get("served")) or "unknown"
        k = "%s|%s|%s" % (fam, r.get("harness") or "unknown", r.get("usrc") or "none")
        c[k]["rows"] += 1
        if r.get("usrc") == "body" and _ok(r):
            c[k]["usable"] += 1
            c[k]["cache_read_gt0"] += 1 if store._num0(r.get("cr")) > 0 else 0
            c[k]["written_gt0"] += 1 if (store._num0(r.get("c5")) + store._num0(r.get("c1"))
                                         + store._num0(r.get("cu"))) > 0 else 0
    return {k: dict(v) for k, v in sorted(c.items())}


def build_streams(rows, since=None):
    """{(session, is_subagent, model): [Obs sorted by time]} for Anthropic-named models with
    provider-reported usage and a 2xx status. Returns (streams, skipped-reason counts)."""
    streams = collections.defaultdict(list)
    skipped = collections.Counter()
    for r in rows:
        if pricing.detect_family(r.get("served")) != "anthropic":
            skipped["not_anthropic_named"] += 1
            continue
        if r.get("usrc") != "body":
            skipped["estimated_usage"] += 1
            continue
        if not _ok(r):
            skipped["non_2xx"] += 1
            continue
        pday = r.get("pday") if isinstance(r.get("pday"), str) else None
        if since and (not pday or pday < since):
            skipped["before_since"] += 1
            continue
        ts = store._num0(r.get("ts")) / 1000.0
        sess = r.get("sess") or ""
        if ts <= 0 or not sess:
            skipped["no_time_or_session"] += 1
            continue
        o = pk.Obs(ts, str(r.get("served")), int(store._num0(r.get("in"))),
                   int(store._num0(r.get("cr"))),
                   int(store._num0(r.get("c5")) + store._num0(r.get("cu"))),   # cu is billed as 5m
                   int(store._num0(r.get("c1"))), int(store._num0(r.get("out"))),
                   r.get("speed") or None, r.get("svc") or None)
        streams[(sess, bool(r.get("sub")), str(r.get("served")))].append(o)
    for v in streams.values():
        v.sort(key=lambda o: o.ts)
    return streams, dict(skipped)


def _gap_label(g):
    for i, edge in enumerate(GAP_EDGES):
        if g <= edge:
            return GAP_LABELS[i]
    return GAP_LABELS[-1]


def ttl_and_gaps(streams):
    """The TTL the client already uses, and the gaps between consecutive calls of a stream."""
    t = collections.Counter()
    gaps, cold = collections.Counter(), collections.Counter()
    for calls in streams.values():
        for i, c in enumerate(calls):
            t["calls"] += 1
            t["calls_writing_1h"] += 1 if c.write_1h > 0 else 0
            t["calls_writing_5m"] += 1 if c.write_5m > 0 else 0
            t["tokens_written_5m"] += c.write_5m
            t["tokens_written_1h"] += c.write_1h
            t["tokens_read"] += c.cache_read
            if i:
                k = _gap_label(c.ts - calls[i - 1].ts)
                gaps[k] += 1
                if c.cache_read == 0 and (c.write_5m + c.write_1h) > 0:
                    cold[k] += 1
    return {"calls": dict(t), "gaps": {k: gaps.get(k, 0) for k in GAP_LABELS},
            "cold_restarts_by_gap": {k: cold.get(k, 0) for k in GAP_LABELS}}


def calibrate(streams, subset=None):
    """The simulator on the TTL the client really used, against what the provider reported."""
    n = obs = sim = absd = near = 0
    cold_obs = cold_agree = warm_obs = warm_agree = 0
    for key, calls in streams.items():
        if len(calls) < 2 or (subset is not None and not subset(key)):
            continue
        got = pk.simulate(calls, pk.FALLBACK)
        for i in range(1, len(calls)):
            c, (r, _w5, _w1) = calls[i], got[i]
            gap = c.ts - calls[i - 1].ts
            n += 1
            obs += c.cache_read
            sim += r
            absd += abs(r - c.cache_read)
            near += 1 if abs(r - c.cache_read) <= 0.02 * max(1, c.extent) else 0
            if c.cache_read == 0 and (c.write_5m + c.write_1h) > 0 and gap > pk.TTL_5M_S:
                cold_obs += 1
                cold_agree += 1 if r == 0 else 0
            if c.cache_read > 0 and gap <= pk.TTL_5M_S:
                warm_obs += 1
                warm_agree += 1 if r > 0 else 0

    def share(a, b):
        return None if not b else round(a / b, 4)

    return {"calls_compared": n, "observed_read_tokens": obs, "simulated_read_tokens": sim,
            "sim_over_observed_reads": share(sim, obs),
            "mean_abs_error_over_observed_reads": share(absd, obs),
            "calls_within_2pct_of_extent": share(near, n),
            "cold_restarts_also_cold_in_sim": share(cold_agree, cold_obs), "cold_restarts": cold_obs,
            "warm_calls_also_warm_in_sim": share(warm_agree, warm_obs), "warm_calls": warm_obs}


def spend(streams, subset=None):
    """Simulated input dollars per template over the streams in `subset` (a predicate on the key).
    Calls on a model with no published 1h rate keep the as-sent split, as the layer would."""
    tot = {t: collections.Counter() for t in TEMPLATES}
    obs_in = out_usd = exposure = rescue = 0.0
    priced = unpriced = no1h = cold_rescuable = 0
    obs_tok = collections.Counter()
    for key, calls in streams.items():
        if subset is not None and not subset(key):
            continue
        sims = {t: pk.simulate(calls, t) for t in TEMPLATES}
        for i, c in enumerate(calls):
            r = pk._rates(c.model, c.in_fresh + c.extent, c.ts, c.speed, c.svc)
            if r is None:
                unpriced += 1
                continue
            priced += 1
            has1h = pk._has_1h_rate(c.model)
            no1h += 0 if has1h else 1
            obs_in += pk.input_cost(r, c.in_fresh, c.cache_read, c.write_5m, c.write_1h)
            obs_tok["read"] += c.cache_read
            obs_tok["written_5m"] += c.write_5m
            obs_tok["written_1h"] += c.write_1h
            gap = None if i == 0 else c.ts - calls[i - 1].ts
            if (c.cache_read == 0 and (c.write_5m + c.write_1h) > 0 and gap is not None
                    and pk.TTL_5M_S < gap <= pk.TTL_1H_S):
                # A cold rewrite after a gap a 1h entry would have survived. The most a 1h TTL
                # could ever rescue is the whole write turning into a read: no simulator involved.
                cold_rescuable += 1
                rescue += (c.write_5m * (r["cacheWrite"] - r["cacheRead"])
                           + c.write_1h * (r["cacheWrite1h"] - r["cacheRead"])) / 1e6
            out_usd += c.out * r["out"] / 1e6
            if has1h:
                exposure += c.write_5m * (r["cacheWrite1h"] - r["cacheWrite"]) / 1e6
            for t in TEMPLATES:
                rd, w5, w1 = sims[t][i] if has1h else sims[pk.FALLBACK][i]
                tot[t]["input_usd"] += pk.input_cost(r, c.in_fresh, rd, w5, w1)
                tot[t]["read_tokens"] += rd
                tot[t]["written_5m"] += w5
                tot[t]["written_1h"] += w1
    base = tot[pk.FALLBACK]["input_usd"]
    total = obs_in + out_usd
    per = {}
    for t in TEMPLATES:
        d = tot[t]["input_usd"] - base
        per[t] = {"sim_input_usd": round(tot[t]["input_usd"], 6), "delta_vs_as_sent_usd": round(d, 6),
                  "delta_share_of_input_spend": None if not obs_in else round(d / obs_in, 5),
                  "delta_share_of_total_spend": None if not total else round(d / total, 5),
                  "read_tokens": tot[t]["read_tokens"], "written_5m": tot[t]["written_5m"],
                  "written_1h": tot[t]["written_1h"]}
    return {"calls_priced": priced, "calls_unpriced": unpriced, "calls_without_1h_rate": no1h,
            "observed_input_usd": round(obs_in, 6), "observed_output_usd": round(out_usd, 6),
            "sim_as_sent_vs_observed_input": None if not obs_in else round(base / obs_in, 4),
            "worst_case_exposure_usd": round(exposure, 6),
            "observed_tokens": dict(read=obs_tok["read"], written_5m=obs_tok["written_5m"],
                                    written_1h=obs_tok["written_1h"]),
            "cold_calls_5m_to_1h_gap": cold_rescuable,
            "rescue_upper_bound_usd": round(rescue, 6),
            "worst_case_exposure_share_of_total_spend": None if not total else round(exposure / total, 5),
            "templates": per}


def _arm_dict(a):
    return {"calls": a.calls, "sessions": a.sessions,
            "eipr": None if a.mean is None else round(a.mean, 4),
            "hit_rate": None if a.hit_rate is None else round(a.hit_rate, 4)}


def chronological(streams, policy, step_s=WEEK_S):
    """Feed the window in time order and ask the selector, week by week, what it would do.
    OBSERVED outcomes are the as-sent calls (the only arm the store holds); ESTIMATED outcomes are
    the simulator's, per template. Nothing from the future is visible at a checkpoint."""
    sims = {k: {t: pk.simulate(c, t) for t in TEMPLATES} for k, c in streams.items()}
    events = sorted((c.ts, k, i) for k, calls in streams.items() for i, c in enumerate(calls))
    if not events:
        return [], pk.Window()
    win, out = pk.Window(), []
    fam = "anthropic"

    def checkpoint(at):
        sel = pk.select(win, fam, policy, at, "")
        rec = pk.recommend(win, fam, policy, at)
        arms = {"observed:" + pk.FALLBACK: _arm_dict(win.arm(fam, pk.FALLBACK, at, policy.window_s))}
        for t in TEMPLATES:
            arms["estimated:" + t] = _arm_dict(win.arm(fam, t, at, policy.window_s, "estimated"))
        return {"at": int(at), "select": {"template": sel.template, "policy": sel.policy,
                                          "reason": sel.reason},
                "recommend": {"template": rec.template, "reason": rec.reason,
                              "verdicts": {t: {k: v.get(k) for k in ("kind", "diff", "ci")}
                                           for t, v in rec.detail.get("verdicts", {}).items()}},
                "arms": arms}

    nxt = events[0][0] + step_s
    for ts, key, i in events:
        while ts >= nxt:
            out.append(checkpoint(nxt))
            nxt += step_s
        c, sess = streams[key][i], key[0]
        win.add(pk.Outcome(fam, pk.FALLBACK, sess, c.ts, c.model, c.in_fresh, c.cache_read,
                           c.write_5m, c.write_1h, "observed", c.speed, c.svc))
        has1h = pk._has_1h_rate(c.model)
        for t in TEMPLATES:
            rd, w5, w1 = sims[key][t][i] if has1h else sims[key][pk.FALLBACK][i]
            win.add(pk.Outcome(fam, t, sess, c.ts, c.model, c.in_fresh, rd, w5, w1, "estimated",
                               c.speed, c.svc))
    out.append(checkpoint(events[-1][0]))
    return out, win


def analyze(rows, since=None, policy=None):
    policy = policy or pk.Policy()
    streams, skipped = build_streams(rows, since)
    usable = [k for k, v in streams.items() if len(v) >= 2]
    cps, win = chronological(streams, policy)
    whole = pk.Policy(min_calls=policy.min_calls, min_sessions=policy.min_sessions, window_s=1e12)
    last = events_end = max((c[-1].ts for c in streams.values()), default=0.0)
    ctrl = win.arm("anthropic", pk.FALLBACK, last, 1e12, "estimated")
    whole_hist = {t: pk.compare(ctrl, win.arm("anthropic", t, last, 1e12, "estimated"), whole)
                  for t in TEMPLATES if t != pk.FALLBACK}
    sel_reasons = collections.Counter("%s:%s" % (c["select"]["template"], c["select"]["reason"])
                                      for c in cps)
    rec = collections.Counter("%s:%s" % (c["recommend"]["template"], c["recommend"]["reason"])
                              for c in cps)
    def is_main(k):                                    # the main thread, not sub-agents
        return not k[1]
    return {
        "census": census(rows), "population": {
            "streams": len(streams), "streams_with_2_or_more_calls": len(usable),
            "calls": sum(len(v) for v in streams.values()), "skipped": skipped,
            "sessions": len({k[0] for k in streams})},
        "ttl_and_gaps": ttl_and_gaps(streams), "calibration": calibrate(streams),
        "calibration_main_thread_only": calibrate(streams, is_main),
        "estimate_all_streams": spend(streams), "estimate_main_thread_only": spend(streams, is_main),
        "policy": {"min_calls": policy.min_calls, "min_sessions": policy.min_sessions,
                   "window_days": policy.window_s / 86400.0, "explore_fraction": policy.explore_fraction},
        "weekly_checkpoints": len(cps), "select_outcomes": dict(sel_reasons),
        "recommend_outcomes": dict(rec), "whole_history_estimated_verdicts": whole_hist,
        "observed_arms_by_template": {t: _arm_dict(win.arm("anthropic", t, last, 1e12))
                                      for t in TEMPLATES},
        "last_checkpoint": cps[-1] if cps else None, "events_end_ts": int(events_end)}


def _print_summary(rep):
    p = rep["population"]
    print("packing replay (READ-ONLY): %d calls, %d streams (%d with 2+ calls), %d sessions"
          % (p["calls"], p["streams"], p["streams_with_2_or_more_calls"], p["sessions"]))
    print("census (family|harness|usage source: rows / usable):")
    for k, v in rep["census"].items():
        print("  %-34s %7d / %d" % (k, v["rows"], v.get("usable", 0)))
    c = rep["calibration"]
    print("calibration: sim reads / observed reads = %s, calls within 2%% of extent = %s, "
          "cold restarts also cold = %s (of %d), warm also warm = %s (of %d)"
          % (c["sim_over_observed_reads"], c["calls_within_2pct_of_extent"],
             c["cold_restarts_also_cold_in_sim"], c["cold_restarts"],
             c["warm_calls_also_warm_in_sim"], c["warm_calls"]))
    m = rep["calibration_main_thread_only"]
    print("calibration, main thread only: sim reads / observed reads = %s, within 2%% = %s (of %d calls)"
          % (m["sim_over_observed_reads"], m["calls_within_2pct_of_extent"], m["calls_compared"]))
    for label in ("estimate_main_thread_only", "estimate_all_streams"):
        e = rep[label]
        print("%s: observed input $%s, worst-case exposure $%s (%s of total spend), "
              "rescue upper bound $%s over %d cold calls"
              % (label, e["observed_input_usd"], e["worst_case_exposure_usd"],
                 e["worst_case_exposure_share_of_total_spend"], e["rescue_upper_bound_usd"],
                 e["cold_calls_5m_to_1h_gap"]))
        for t, v in e["templates"].items():
            print("  %-12s delta vs as-sent $%s (%s of input, %s of total)"
                  % (t, v["delta_vs_as_sent_usd"], v["delta_share_of_input_spend"],
                     v["delta_share_of_total_spend"]))
    print("select (observed only):", rep["select_outcomes"])
    print("recommend (estimated, report only):", rep["recommend_outcomes"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir")
    ap.add_argument("--since")
    ap.add_argument("--json-out")
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args(argv)
    rows, read_stats, fold_stats = load(a.events_dir)
    rep = analyze(rows, a.since)
    rep["store"] = {"raw_lines": read_stats.get("rows"), "folded_rows": len(rows),
                    "read": read_stats, "fold": fold_stats}
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, indent=1, sort_keys=True, default=str)
    _print_summary(rep)
    if not a.summary:
        print(json.dumps(rep, indent=1, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
