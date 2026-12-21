#!/usr/bin/env python3
"""Step-one traffic analysis for the token-saving infrastructure spec.

READ-ONLY. Reads the local per-call event store (``~/.cheaper/events``) and prints
aggregates. It never writes to the store, never calls a provider, and never prints a
session id, a path, a model response or a prompt: the store holds none of the last two
(see ``cli/src/peek/emit.js``, ``assertPrivacySafe``), and this file prints only counts,
ratios and rounded dollar totals.

WHY IT EXISTS. The spec asks three questions before any cache, retrieval or index is
built: how much of the traffic repeats a prefix, how much of the input is repeated
boilerplate, and how many times the same context is re-sent. The event store records
tokens, not content (``store.py``: "There is no prefix hash, no cache lineage, no
per-block provenance"), so it cannot answer them directly. It does carry the provider's
OWN cache counters, which are a measurement of exactly the repeated-prefix question:

    cr   cache_read_input_tokens   a prefix that matched an earlier request, by the
                                   provider's count
    c5   cache write, 5-minute TTL
    c1   cache write, 1-hour TTL
    cu   cache write, unknown TTL (billed as 5m; ``store._cost`` folds it exactly)
    in   fresh (uncached) input

so ``tin = in + cr + c5 + c1 + cu`` is one call's whole prompt size.

WHAT IT REPORTS, AND WHAT IT CANNOT
    q1  prefix sharing      measured (provider-reported cr), a LOWER bound
    q2  repeated-input share measured, in tokens AND in catalog dollars
    q3  resend factor       a PROXY (how many times a context is re-sent); the question
                            "which files were re-read" needs content and is NOT answered
    exact-duplicate ceiling an upper bound on the layer-one cache hit rate: equal prompt
                            size is necessary for equal prompt, never sufficient; calls
                            too small to test are added as a worst case
    chance control          how many of the equal-size matches chance alone produces

Q1 is NOT the layer-one hit rate. In an agent loop every request extends the previous
one, so the prefix matches while the whole request does not. Keep them apart.

Rows are folded through ``store.fold`` (the product's own reader) before anything is
counted: 645k log lines are not 645k calls. Dollars use ``pricing.rates_for``, so the
long-context tier, speed and service-tier rules are the catalog's, not an assumption.

Usage:
    python3 scripts/traffic_analysis.py [--events-dir DIR] [--since YYYY-MM-DD]
                                        [--json-out FILE] [--summary]
"""

from __future__ import annotations

import argparse
import collections
import gzip
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))

import pricing  # noqa: E402
import store  # noqa: E402

PREFIX_MIN = 1000   # the spec: "a prefix longer than one thousand tokens"
TTL_S = 300         # the provider's default prompt-cache lifetime (5 minutes)
DUP_MIN = 1000      # below this an equal prompt size is too easy to hit by chance
GATE_RESPONSE_CACHE = 0.10   # spec 2.4 / 5: layer one earns priority above this hit rate
GATE_BOILERPLATE = 0.40      # spec 1: retrieval is "highest-leverage" above this share

# Only what the fold and this report read. Projecting before the fold keeps the
# resident set small; fields dropped here are None on BOTH sides of a merge, so they
# can neither win a precedence contest nor raise a conflict.
KEEP = ("id", "rev", "w", "prov", "usrc", "sess", "sessions", "ts", "pday", "harness",
        "sub", "served", "in", "out", "cr", "c5", "c1", "cu", "speed", "svc", "status")


class Call:
    """One folded, population-eligible call. Slots keep 600k of these cheap."""

    __slots__ = ("sess", "ts", "id", "month", "sub", "served", "tin", "inn", "cr", "w5",
                 "w1", "out", "cost", "idx", "gap", "dup_sess", "dup_glob")

    def __init__(self):
        self.idx = None
        self.gap = None
        self.dup_sess = False
        self.dup_glob = False


# ---------------------------------------------------------------------------
# reading: stream, never slurp (``store.read_segment`` reads a whole 200 MB file)
# ---------------------------------------------------------------------------

def _iter_rows(directory, stats):
    """Yield slim rows from every segment, with ``store.read_segment``'s tolerances:
    a partial trailing line, a non-JSON line, and a future-schema row are COUNTED, not
    silently dropped."""
    for seg in store.list_segments(directory):
        try:
            fh = gzip.open(seg["file"], "rb") if seg["gz"] else open(seg["file"], "rb")
        except OSError:
            stats["unreadable"] += 1
            continue
        stats["segments"] += 1
        try:
            with fh:
                for raw in fh:
                    if not raw.endswith(b"\n"):
                        stats["partial_tail"] += 1      # only the last line can lack it
                        continue
                    s = raw.strip()
                    if not s:
                        continue
                    if s[:1] != b"{":
                        stats["bad"] += 1
                        continue
                    try:
                        o = json.loads(s.decode("utf-8", "replace"))
                    except ValueError:
                        stats["bad"] += 1
                        continue
                    if not isinstance(o, dict):
                        stats["bad"] += 1
                        continue
                    v = store._js_number(o.get("v"))
                    if v is not None and v > store.SCHEMA_V:
                        stats["future_schema"] += 1
                        continue
                    stats["rows"] += 1
                    row = {k: o[k] for k in KEEP if k in o}
                    row["w"] = o.get("w") or seg["writer"]
                    # No `source_mask` here on purpose: `store.fold` reads an absent one as
                    # 0, as its JS twin does, so a restated weak-key row folds without it
                    # (docs/parity-gates/2026-12-21-weak-key-restatement-fold.md).
                    yield row
        except (OSError, EOFError):
            stats["corrupt"] += 1


# ---------------------------------------------------------------------------
# building the population
# ---------------------------------------------------------------------------

def _build_calls(rows, since, excluded):
    calls = []
    for r in rows:
        if r.get("harness") != "claude-code":
            excluded["other_harness"] += 1       # codex et al.: tokens are ESTIMATED
            continue
        if r.get("usrc") != "body":
            excluded["estimated_usage"] += 1     # not provider-reported
            continue
        st = store._js_number(r.get("status"))
        if st is not None and st != 0 and not (200 <= st < 300):
            excluded["non_2xx"] += 1
            continue
        pday = r.get("pday") if isinstance(r.get("pday"), str) else None
        if since and (not pday or pday < since):
            excluded["before_since"] += 1
            continue

        c = Call()
        c.sess = r.get("sess") or ""
        c.ts = store._num0(r.get("ts"))
        c.id = str(r.get("id") or "")
        c.month = pday[:7] if pday else "undated"
        c.sub = bool(r.get("sub"))
        c.served = r.get("served")
        c.inn = store._num0(r.get("in"))
        c.cr = store._num0(r.get("cr"))
        # `cu` is an unknown-TTL write billed at the 5-minute rate: folding it into the
        # 5m bucket is exact (store._cost says so), and the three writes are disjoint.
        c.w5 = store._num0(r.get("c5")) + store._num0(r.get("cu"))
        c.w1 = store._num0(r.get("c1"))
        c.out = store._num0(r.get("out"))
        c.tin = c.inn + c.cr + c.w5 + c.w1
        c.cost = None
        if store.iso_day_ms(pday) is not None:
            entry = pricing.resolve_model(c.served, pday)
            if entry is not None:
                rt = pricing.rates_for(entry, input_tokens=c.tin,
                                       speed=r.get("speed") or None,
                                       service_tier=r.get("svc") or None)
                # (fresh, cache-read, cache-write, output, rewrite-exposure), dollars.
                # Exposure = what the cache-read tokens WOULD have cost as 5m writes.
                c.cost = (
                    c.inn / 1e6 * rt["in"],
                    c.cr / 1e6 * rt["cacheRead"],
                    c.w5 / 1e6 * rt["cacheWrite"] + c.w1 / 1e6 * rt["cacheWrite1h"],
                    c.out / 1e6 * rt["out"],
                    c.cr / 1e6 * (rt["cacheWrite"] - rt["cacheRead"]),
                )
        calls.append(c)
    return calls


def _annotate(calls):
    """Per-session order, gaps, and the exact-duplicate candidate flags."""
    by_sess = collections.defaultdict(list)
    for c in calls:
        if c.sess and c.ts:
            by_sess[c.sess].append(c)
    for lst in by_sess.values():
        lst.sort(key=lambda c: (c.ts, c.id))
        seen = set()
        prev = None
        for i, c in enumerate(lst):
            c.idx = i
            if prev is not None:
                c.gap = (c.ts - prev.ts) / 1000.0
            prev = c
            if c.tin >= DUP_MIN:
                k = (c.served, c.tin)
                if k in seen:
                    c.dup_sess = True
                seen.add(k)
    # Cross-session: a later call whose (model, prompt size) was already seen ANYWHERE.
    seen = set()
    for c in sorted((c for c in calls if c.ts), key=lambda c: (c.ts, c.id)):
        if c.tin >= DUP_MIN:
            k = (c.served, c.tin)
            if k in seen:
                c.dup_glob = True
            seen.add(k)
    return by_sess


# ---------------------------------------------------------------------------
# metrics
# ---------------------------------------------------------------------------

def _ratio(n, d):
    return None if not d else round(n / d, 4)


def _pct(vals, p):
    if not vals:
        return None
    s = sorted(vals)
    return s[max(0, min(len(s) - 1, math.ceil(p / 100.0 * len(s)) - 1))]


def _tokens(calls):
    t = {"in": 0, "cr": 0, "w5": 0, "w1": 0, "out": 0, "tin": 0}
    for c in calls:
        t["in"] += c.inn
        t["cr"] += c.cr
        t["w5"] += c.w5
        t["w1"] += c.w1
        t["out"] += c.out
        t["tin"] += c.tin
    return t


def _spend(calls):
    s = {"fresh": 0.0, "read": 0.0, "write": 0.0, "out": 0.0, "exposure": 0.0}
    priced = 0
    for c in calls:
        if c.cost is None:
            continue
        priced += 1
        s["fresh"] += c.cost[0]
        s["read"] += c.cost[1]
        s["write"] += c.cost[2]
        s["out"] += c.cost[3]
        s["exposure"] += c.cost[4]
    return s, priced


def _q2(calls):
    t = _tokens(calls)
    s, priced = _spend(calls)
    inp = s["fresh"] + s["read"] + s["write"]
    total = inp + s["out"]
    n = len(calls)
    return {
        "calls": n,
        "input_tokens": t["tin"],
        "mean_input_tokens_per_call": None if not n else round(t["tin"] / n),
        "mean_output_tokens_per_call": None if not n else round(t["out"] / n),
        "token_share": {
            "cache_read": _ratio(t["cr"], t["tin"]),
            "fresh": _ratio(t["in"], t["tin"]),
            "cache_write": _ratio(t["w5"] + t["w1"], t["tin"]),
        },
        "priced_calls": priced,
        "spend_usd": {k: round(v, 6) for k, v in s.items()},
        "spend_total_usd": round(total, 6),
        "input_spend_share": {
            "cache_read": _ratio(s["read"], inp),
            "fresh": _ratio(s["fresh"], inp),
            "cache_write": _ratio(s["write"], inp),
        },
        "total_spend_share": {
            "cache_read": _ratio(s["read"], total),
            "fresh": _ratio(s["fresh"], total),
            "cache_write": _ratio(s["write"], total),
            "output": _ratio(s["out"], total),
        },
        # What the traffic would add if every cache read were rewritten as a 5m write:
        # the cost of a layer that breaks the stable prefix. A bound, not a forecast.
        "rewrite_exposure_share_of_spend": _ratio(s["exposure"], total),
    }


def _q1(calls):
    later = [c for c in calls if c.idx is not None and c.idx >= 1]
    first = [c for c in calls if c.idx == 0]

    def hit(c):
        return c.cr >= PREFIX_MIN

    def block(lst):
        n = len(lst)
        h = sum(1 for c in lst if hit(c))
        return {"calls": n, "cache_read_ge_1000": h, "share": _ratio(h, n)}

    within = [c for c in later if c.gap is not None and c.gap <= TTL_S]
    beyond = [c for c in later if c.gap is not None and c.gap > TTL_S]
    return {
        "threshold_tokens": PREFIX_MIN,
        "calls_with_earlier_call_in_session": block(later),
        "gap_within_5m_of_previous_call": block(within),
        "gap_over_5m_of_previous_call": block(beyond),
        "main_thread_later_calls": block([c for c in later if not c.sub]),
        "sub_agent_later_calls": block([c for c in later if c.sub]),
        "first_call_of_session": block(first),
    }


def _dup(calls):
    n = len(calls)

    def spend(sel):
        return sum(c.cost[0] + c.cost[1] + c.cost[2] + c.cost[3]
                   for c in sel if c.cost is not None)

    total_spend = spend(calls)
    # A call under the floor can never be FLAGGED (equal size is too easy to hit by
    # chance there), yet a small identical request is the likeliest real cache hit. So
    # the CEILING adds every one of them as a worst case.
    below = [c for c in calls if c.tin < DUP_MIN]
    below_spend = spend(below)

    def block(flag):
        sel = [c for c in calls if getattr(c, flag)]
        sp = spend(sel)
        return {
            "candidate_calls": len(sel),
            "rate": _ratio(len(sel), n),
            "spend_share": _ratio(sp, total_spend),
            "ceiling_rate": _ratio(len(sel) + len(below), n),
            "ceiling_spend_share": _ratio(sp + below_spend, total_spend),
        }

    return {
        "definition": ("a call whose (served model, total prompt size >= %d tokens) "
                       "was already seen earlier. Equal size is necessary for "
                       "byte-identical tokenized content, so the flagged count bounds "
                       "exact repeats from above ASSUMING volatile fields (timestamps, "
                       "request ids) are not tokenized into the prompt. The ceiling "
                       "also counts every call under the floor as a possible repeat."
                       % DUP_MIN),
        "below_floor": {"calls": len(below), "rate": _ratio(len(below), n),
                        "spend_share": _ratio(below_spend, total_spend)},
        "within_session": block("dup_sess"),
        "across_sessions": block("dup_glob"),
    }


# Offsets (in tokens) for the shifted-size control. Away from zero but small enough that
# the local density of prompt sizes is about what it is at zero.
CONTROL_OFFSETS = (-61, -29, -13, -7, 7, 13, 29, 61)


def _chance_control(calls):
    """How many cross-session equal-size matches would chance alone produce?

    With ~100k calls spread over prompt sizes up to ~1M tokens, two unrelated prompts
    share an exact size by coincidence often enough to matter: the flagged count above
    is not an estimate of real repeats, it is a bound that includes that coincidence.

    For each call (in time order) count an earlier call of the SAME model in a DIFFERENT
    session whose size equals this call's size plus an offset. Offset 0 is the repeat
    test; the other offsets are copies of the same test that real repeats cannot
    satisfy, so their mean is the coincidence baseline. The excess at 0 over that
    baseline estimates real cross-session repeats. Only cross-session pairs are used, so
    a session's own growth (consecutive prompts a few tokens apart) cannot inflate the
    baseline.
    """
    elig = sorted((c for c in calls if c.ts and c.tin >= DUP_MIN),
                  key=lambda c: (c.ts, c.id))
    seen = {}                     # (model, size) -> [first session, seen in a 2nd session]
    hits = collections.Counter()
    for c in elig:
        for d in (0,) + CONTROL_OFFSETS:
            e = seen.get((c.served, c.tin + d))
            if e is not None and (e[1] or e[0] != c.sess):
                hits[d] += 1
        key = (c.served, c.tin)
        e = seen.get(key)
        if e is None:
            seen[key] = [c.sess, False]
        elif e[0] != c.sess:
            e[1] = True
    n = len(elig)
    n0 = hits[0]
    base = sum(hits[d] for d in CONTROL_OFFSETS) / float(len(CONTROL_OFFSETS))
    return {
        "definition": ("earlier same-model calls in a DIFFERENT session whose prompt size "
                       "equals this call's size plus an offset; offset 0 is the repeat "
                       "test, the others estimate the coincidence baseline"),
        "eligible_calls": n,
        "offsets": list(CONTROL_OFFSETS),
        "cross_session_matches_at_zero": n0,
        "cross_session_matches_by_offset": {str(d): hits[d] for d in CONTROL_OFFSETS},
        "baseline_mean_at_nonzero_offsets": round(base, 2),
        "excess_over_baseline": round(n0 - base, 2),
        "excess_rate": None if not n else round((n0 - base) / n, 4),
    }


def _q3(by_sess):
    stats = []
    for lst in by_sess.values():
        tins = [c.tin for c in lst]
        stats.append({"n": len(lst), "sum": sum(tins), "max": max(tins),
                      "sub": sum(1 for c in lst if c.sub)})
    n = len(stats)
    sum_all = sum(s["sum"] for s in stats)
    max_all = sum(s["max"] for s in stats)
    per_session_r = [s["sum"] / s["max"] for s in stats if s["max"]]
    calls_all = sum(s["n"] for s in stats)
    ge12 = [s for s in stats if s["n"] >= 12]
    ge50 = [s for s in stats if s["n"] >= 50]
    sizes = [c.tin for lst in by_sess.values() for c in lst]
    return {
        "sessions": n,
        "calls_per_session": {"p50": _pct([s["n"] for s in stats], 50),
                              "p90": _pct([s["n"] for s in stats], 90),
                              "p99": _pct([s["n"] for s in stats], 99),
                              "max": max([s["n"] for s in stats]) if stats else None},
        # sum(prompt size over calls) / sum(largest prompt per session): how many times
        # the average context token is sent. A PROXY for the indexing layer's sizing.
        "resend_factor_overall": None if not max_all else round(sum_all / max_all, 2),
        "resend_factor_per_session": {
            "p50": None if not per_session_r else round(_pct(per_session_r, 50), 2),
            "p90": None if not per_session_r else round(_pct(per_session_r, 90), 2)},
        "sessions_with_12_or_more_calls": _ratio(len(ge12), n),
        "calls_in_sessions_with_12_or_more_calls": _ratio(sum(s["n"] for s in ge12),
                                                          calls_all),
        "sessions_with_50_or_more_calls": _ratio(len(ge50), n),
        "calls_in_sessions_with_50_or_more_calls": _ratio(sum(s["n"] for s in ge50),
                                                          calls_all),
        "input_tokens_in_sessions_with_50_or_more_calls": _ratio(
            sum(s["sum"] for s in ge50), sum_all),
        "sub_agent_call_share": _ratio(sum(s["sub"] for s in stats), calls_all),
        "prompt_size_per_call": {"p50": _pct(sizes, 50), "p90": _pct(sizes, 90),
                                 "p99": _pct(sizes, 99)},
        "answered": False,
        "note": ("distinct files touched and repo re-read across steps need content; "
                 "the store has none. Not measured."),
    }


def _fold_stats(stats):
    """The fold's counters, with `field_conflicts` renamed to say what it measures here.

    `store.fold` counts a merge as a field conflict when two rows with one id disagree on
    a field. This tool drops every field it does not read before folding (see KEEP), and a
    dropped field cannot disagree, so its count is a LOWER BOUND on what the product's own
    fold reports over full rows (on the real store the product reports several times as
    many; the rest are conflicts only in fields this tool never reads). Printed as plain
    `field_conflicts` it read as the total, and an earlier report quoted it as one.
    """
    out = dict(stats)
    out["field_conflicts_in_fields_read"] = out.pop("field_conflicts", 0)
    return out


def analyze(events_dir=None, since=None):
    directory = events_dir or store.events_dir()
    read_stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
                  "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = store.fold(_iter_rows(directory, read_stats))
    excluded = collections.Counter()
    calls = _build_calls(folded["rows"], since, excluded)
    by_sess = _annotate(calls)
    in_session = sum(1 for c in calls if c.idx is not None)

    by_month = {}
    for m in sorted({c.month for c in calls}):
        sub = [c for c in calls if c.month == m]
        q1m = _q1(sub)["calls_with_earlier_call_in_session"]
        q2m = _q2(sub)
        by_month[m] = {
            "calls": len(sub),
            "token_share": q2m["token_share"],
            "mean_input_tokens_per_call": q2m["mean_input_tokens_per_call"],
            "mean_output_tokens_per_call": q2m["mean_output_tokens_per_call"],
            "input_spend_share": q2m["input_spend_share"],
            "total_spend_share": q2m["total_spend_share"],
            "q1_later_calls_cr_ge_1000": q1m["share"],
            "dup_within_session_rate": _dup(sub)["within_session"]["rate"],
        }

    q1 = _q1(calls)
    q2 = _q2(calls)
    dup = _dup(calls)
    wr = dup["within_session"]["ceiling_rate"]
    ar = dup["across_sessions"]["ceiling_rate"]
    q2share = q2["token_share"]["cache_read"]
    return {
        "source": {
            "raw_log_lines_read": read_stats["rows"],
            "read_stats": read_stats,
            "fold": _fold_stats(folded["stats"]),
            "folded_rows": len(folded["rows"]),
        },
        "population": {
            "definition": "claude-code rows with provider-reported usage, 2xx",
            "calls": len(calls),
            "calls_in_session_order": in_session,
            "excluded": dict(excluded),
            "unpriced_calls": sum(1 for c in calls if c.cost is None),
            "window": {"first": min((c.month for c in calls), default=None),
                       "last": max((c.month for c in calls), default=None)},
        },
        "q1_prefix_sharing": q1,
        "q2_repeated_input": q2,
        "q3_resend": _q3(by_sess),
        "exact_duplicate_upper_bound": dup,
        "chance_control": _chance_control(calls),
        "by_month": by_month,
        "gates": {
            "layer1_response_cache_ge_10pct": {
                "upper_bound_within_session": wr, "upper_bound_across_sessions": ar,
                "cleared": None if wr is None else (
                    "cannot rule out" if (ar or 0) >= GATE_RESPONSE_CACHE else "no"),
                "reading": ("a CEILING: equal-size repeats plus every call too small to "
                            "be tested; 'no' means even that stays under the gate"),
            },
            "retrieval_boilerplate_ge_40pct": {
                "repeated_token_share": q2share,
                "fires": None if q2share is None else q2share >= GATE_BOILERPLATE,
                "reading": ("fires on TOKENS; see input_spend_share for what those "
                            "tokens cost, they bill at the cache-read rate"),
            },
        },
    }


def render_summary(r):
    q1 = r["q1_prefix_sharing"]["calls_with_earlier_call_in_session"]
    q2 = r["q2_repeated_input"]
    d = r["exact_duplicate_upper_bound"]
    p = r["population"]
    lines = [
        "calls %s (%s..%s); raw lines %s -> folded %s" % (
            p["calls"], p["window"]["first"], p["window"]["last"],
            r["source"]["raw_log_lines_read"], r["source"]["folded_rows"]),
        "Q1 later calls with cr>=1000: %s of %s = %s" % (
            q1["cache_read_ge_1000"], q1["calls"], q1["share"]),
        "Q2 cache-read share of input tokens: %s ; of input spend: %s" % (
            q2["token_share"]["cache_read"], q2["input_spend_share"]["cache_read"]),
        "dup ceiling within session %s (flagged %s), across sessions %s (flagged %s)" % (
            d["within_session"]["ceiling_rate"], d["within_session"]["rate"],
            d["across_sessions"]["ceiling_rate"], d["across_sessions"]["rate"]),
        "chance control: %s cross-session size matches at offset 0, %s expected by chance" % (
            r["chance_control"]["cross_session_matches_at_zero"],
            r["chance_control"]["baseline_mean_at_nonzero_offsets"]),
        "Q3 resend factor %s over %s sessions" % (
            r["q3_resend"]["resend_factor_overall"], r["q3_resend"]["sessions"]),
    ]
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
