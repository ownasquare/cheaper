#!/usr/bin/env python3
"""Cost model for layer 4 of the net-new set: speculative multi-model racing. READ-ONLY.

It answers one question with the catalog's own prices and the real per-call token profile:
"if the gateway had raced the cheapest viable model against the next tier up, instead of
making the single call the router would have made, would that have cost less?" Nothing here
calls a provider, writes to the store, or prints a session id, a path or any text. The event
store holds counts only (cli/src/peek/emit.js, assertPrivacySafe); this prints counts,
ratios and dollar totals.

THE MODEL
---------
Two calls start together: C, the cheap model, and U, the next tier up. Both bill the FULL
prompt, and each model keeps its own prompt cache (provider doc "Fallback credit": "Each
model has its own prompt cache. A retry on another model writes the conversation to that
model's cache, and writes cost more than reads."). The quality check needs C's whole
answer, so C always runs to the end. When C passes, U is cancelled, but only after it has
generated a share `f` of its answer. When C fails, U runs on.

    c_full   everything C bills (input, in the cache state `cstate`, plus all its output)
    u_in     what U bills for input
    u_out    what U bills for its whole answer
    u_full   u_in + u_out

    race(p, f)       = c_full + p * (u_in + f * u_out) + (1 - p) * u_full
    net_vs_up(p, f)  = u_full - race(p, f)  = p * (1 - f) * u_out - c_full
        (the baseline is the single call on U with U's cache warm: the router chose U)
    break_even_p(f)  = c_full / ((1 - f) * u_out)        > 1 means no pass rate can pay
    cascade(p)       = c_full + (1 - p) * u_full         C first, U only on a failure
    race - cascade   = p * (u_in + f * u_out)            always >= 0

When the router would have picked C anyway (race as insurance against a retry), the fail
branch is identical on both sides and the race only adds p * (u_in + f * u_out): it can
never save money there (`s1_premium`).

U is priced warm because the router's own pick keeps its session cache. C is priced `warm`
(its cache holds the same prefix: the best case for the race, reachable only if the race
ran from the first turn of the session) or `cold` (the prefix is written, not read).

WHAT IT CANNOT KNOW
-------------------
The store carries no task class, no stream flag, no stop reason, no latency and no
quality label, so `p` and `f` are inputs, never measurements, and the eligible share of
traffic cannot be read from it. The output of C is assumed to equal the real call's.

Usage:
    python3 scripts/race_cost_model.py [--events-dir DIR] [--since YYYY-MM-DD] [--json-out FILE]
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import os
import sys
from typing import Callable, Iterable, NamedTuple, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))
sys.path.insert(0, HERE)

import pricing  # noqa: E402

CHEAP, MID, TOP = "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"
PAIRS = {"haiku+sonnet": (CHEAP, MID), "sonnet+opus": (MID, TOP)}
CSTATES = ("warm", "cold")
PS = (0.8, 0.95, 1.0)
FS = (0.0, 0.3, 0.6, 1.0)
# Prompt-size buckets, lower bound inclusive, upper exclusive. 100,000 is Haiku 5.5's
# long-context line: a prompt over it bills at 5x the base rates.
BUCKETS = ((0, 2000), (2000, 10000), (10000, 50000), (50000, 100000),
           (100000, 250000), (250000, 500000), (500000, 10 ** 12))


class Profile(NamedTuple):
    """One call's token usage, as the provider reported it."""
    inn: float     # fresh (uncached) input tokens
    cr: float      # cache-read tokens
    w5: float      # 5-minute cache-write tokens
    w1: float      # 1-hour cache-write tokens
    out: float     # output tokens

    @property
    def tin(self) -> float:
        return self.inn + self.cr + self.w5 + self.w1


class Terms(NamedTuple):
    c_full: float
    u_in: float
    u_out: float

    @property
    def u_full(self) -> float:
        return self.u_in + self.u_out


PriceFn = Callable[[str, float, float, float, float, float], Optional[float]]


def default_price(model: str, in_tok: float, out_tok: float, cache_read: float,
                  c5: float, c1: float) -> Optional[float]:
    """Dollars for one call on `model`, from the catalog the product prices with."""
    return pricing.cost_of_model(model, in_tok=in_tok, out_tok=out_tok, cache_read=cache_read,
                                 cache_create_5m=c5, cache_create_1h=c1)


def price(profile: Profile, model: str, state: str, *, with_out: bool = True,
          price_fn: PriceFn = default_price) -> Optional[float]:
    """The call on `model` in cache state `warm` (the prefix is read) or `cold` (it is written)."""
    if state == "warm":
        args = (profile.inn, profile.cr, profile.w5, profile.w1)
    elif state == "cold":
        args = (profile.inn, 0.0, profile.w5 + profile.cr, profile.w1)
    else:
        raise ValueError("cache state must be 'warm' or 'cold', got %r" % (state,))
    inn, cr, c5, c1 = args
    return price_fn(model, inn, profile.out if with_out else 0.0, cr, c5, c1)


def terms(profile: Profile, cheap: str, up: str, cstate: str,
          price_fn: PriceFn = default_price) -> Optional[Terms]:
    """The three dollar figures the race formulas need, or None when a model is unpriceable."""
    c_full = price(profile, cheap, cstate, price_fn=price_fn)
    u_full = price(profile, up, "warm", price_fn=price_fn)
    u_in = price(profile, up, "warm", with_out=False, price_fn=price_fn)
    if c_full is None or u_full is None or u_in is None:
        return None
    return Terms(c_full, u_in, u_full - u_in)


def race_cost(t: Terms, p: float, f: float) -> float:
    return t.c_full + p * (t.u_in + f * t.u_out) + (1.0 - p) * t.u_full


def net_vs_up(t: Terms, p: float, f: float) -> float:
    """Saving of the race against the single call on the up tier (negative is a loss)."""
    return t.u_full - race_cost(t, p, f)


def break_even_p(t: Terms, f: float) -> float:
    """The pass rate at which the race breaks even against the up tier. Above 1: never."""
    gain_if_pass = (1.0 - f) * t.u_out
    if gain_if_pass <= 0.0:
        return math.inf
    return t.c_full / gain_if_pass


def cascade_cost(t: Terms, p: float) -> float:
    return t.c_full + (1.0 - p) * t.u_full


def s1_premium(profile: Profile, up: str, p: float, f: float,
               price_fn: PriceFn = default_price) -> Optional[float]:
    """What a race adds over 'router picks the cheap tier and retries up on a failure'.

    In that case the session was on the cheap tier, so U is cold. The fail branch is the same
    with and without the race, so the whole difference is this premium."""
    u_full = price(profile, up, "cold", price_fn=price_fn)
    u_in = price(profile, up, "cold", with_out=False, price_fn=price_fn)
    if u_full is None or u_in is None:
        return None
    return p * (u_in + f * (u_full - u_in))


def _pct(vals, q):
    s = sorted(vals)
    if not s:
        return None
    return s[max(0, min(len(s) - 1, int(round(q / 100.0 * (len(s) - 1)))))]


def _share(n, d):
    return None if not d else n / d


def population(profiles: list) -> dict:
    n = len(profiles)
    tins = [p.tin for p in profiles]
    outs = [p.out for p in profiles]
    cr = sum(p.cr for p in profiles)
    tot_in = sum(tins)
    return {
        "calls": n,
        "prompt_tokens_pct": {str(q): _pct(tins, q) for q in (1, 5, 25, 50, 75, 95)},
        "output_tokens_pct": {str(q): _pct(outs, q) for q in (5, 25, 50, 75, 95)},
        "mean_output_tokens": _share(sum(outs), n),
        "calls_under_2000_prompt_tokens": sum(1 for t in tins if t < 2000),
        "share_prompt_over_100k": _share(sum(1 for t in tins if t > 100000), n),
        "cache_read_share_of_input_tokens": _share(cr, tot_in),
    }


def summarize(profiles: Iterable[Profile], pairs: dict = PAIRS,
              price_fn: PriceFn = default_price, ps=PS, fs=FS) -> dict:
    """Aggregate the race economics over `profiles`. Pure; no I/O."""
    profiles = list(profiles)
    out: dict = {"population": population(profiles), "pairs": {}}
    for pname, (cheap, up) in pairs.items():
        block: dict = {"cheap": cheap, "up": up}
        by_state: dict = {}
        for cstate in CSTATES:
            rows, unpriced = [], 0
            for pr in profiles:
                t = terms(pr, cheap, up, cstate, price_fn)
                if t is None:
                    unpriced += 1
                else:
                    rows.append(t)
            n = len(rows)
            base = sum(t.u_full for t in rows)
            u_out_total = sum(t.u_out for t in rows)
            s: dict = {"calls_priced": n, "calls_unpriced": unpriced,
                       "baseline_up_total": base,
                       "c_full_total": sum(t.c_full for t in rows),
                       "u_in_total": sum(t.u_in for t in rows),
                       "u_out_total": u_out_total,
                       "u_out_share_of_baseline": _share(u_out_total, base),
                       "net": {}, "oracle_gate": {}, "break_even": {}, "race_minus_cascade": {}}
            for p in ps:
                for f in fs:
                    key = "p=%s,f=%s" % (p, f)
                    nets = [net_vs_up(t, p, f) for t in rows]
                    s["net"][key] = {"dollars": sum(nets), "share_of_baseline": _share(sum(nets), base)}
                    # A gate with perfect foresight races only the calls where it pays.
                    pos = [g for g in nets if g > 0.0]
                    s["oracle_gate"][key] = {"gain": sum(pos), "share_of_baseline": _share(sum(pos), base),
                                             "calls": len(pos), "share_of_calls": _share(len(pos), n)}
            for f in (0.0, 0.3, 0.6):
                pst = [break_even_p(t, f) for t in rows]
                s["break_even"]["f=%s" % f] = {
                    "median_p_star": _pct(pst, 50), "p10_p_star": _pct(pst, 10),
                    "share_calls_p_star_le_1": _share(sum(1 for x in pst if x <= 1.0), n),
                    "share_calls_p_star_le_0.95": _share(sum(1 for x in pst if x <= 0.95), n)}
            for f in (0.3, 0.6):
                s["race_minus_cascade"]["p=1,f=%s" % f] = sum(t.u_in + f * t.u_out for t in rows)
            by_state[cstate] = s
        block["by_cheap_cache_state"] = by_state
        # S1: the router picks the cheap tier anyway; the race is insurance.
        cheap_base = 0.0
        prem = {0.3: 0.0, 0.6: 0.0}
        for pr in profiles:
            cw = price(pr, cheap, "warm", price_fn=price_fn)
            if cw is None:
                continue
            cheap_base += cw
            for f in prem:
                prem[f] += s1_premium(pr, up, 1.0, f, price_fn) or 0.0
        block["s1_insurance"] = {"cheap_single_call_total": cheap_base}
        for f in prem:
            block["s1_insurance"]["premium_p=1,f=%s" % f] = {
                "dollars": prem[f], "share_of_cheap_total": _share(prem[f], cheap_base)}
        # Prompt-size buckets, C cold and warm, p=1, f=0.5 (generous to the race).
        buckets = []
        for lo, hi in BUCKETS:
            sel = [pr for pr in profiles if lo <= pr.tin < hi]
            row = {"range": [lo, hi if hi < 10 ** 12 else None], "calls": len(sel),
                   "share_of_calls": _share(len(sel), len(profiles))}
            for cstate in CSTATES:
                ts = [terms(pr, cheap, up, cstate, price_fn) for pr in sel]
                ts = [t for t in ts if t is not None]
                row["net_share_p1_f0.5_C_%s" % cstate] = _share(
                    sum(net_vs_up(t, 1.0, 0.5) for t in ts), sum(t.u_full for t in ts))
            buckets.append(row)
        block["buckets"] = buckets
        out["pairs"][pname] = block
    return out


def load_profiles(events_dir: Optional[str], since: Optional[str]) -> tuple:
    """(profiles, read_stats): every Claude Code call with provider-reported usage."""
    import store
    import traffic_analysis as ta
    stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
             "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(events_dir or store.events_dir(), stats))
    calls = ta._build_calls(folded["rows"], since, collections.Counter())
    profiles = [Profile(c.inn, c.cr, c.w5, c.w1, c.out) for c in calls if c.cost is not None]
    return profiles, stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default="2026-08-01", help="only calls on or after YYYY-MM-DD")
    ap.add_argument("--json-out", default=None)
    a = ap.parse_args(argv)
    profiles, stats = load_profiles(a.events_dir, a.since)
    result = summarize(profiles)
    result["source"] = {"read_stats": stats, "since": a.since}
    text = json.dumps(result, indent=1, sort_keys=True, default=float)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
