#!/usr/bin/env python3
"""Calibration facts for the preflight_budget layer, read from the local per-call event store.

READ-ONLY. Prints counts and ratios only: no session id, path, prompt or response is read or printed
(the store holds none; see ``traffic_analysis.py``). It reuses that script's reader and population
(claude-code rows, provider-reported usage, 2xx), folded through ``store.fold``.

WHAT IT ANSWERS (per model family)
  headroom     how close returned calls came to the model's DOCUMENTED context window
  landed gate  whether the landed layer's soft threshold (``context_advice.soft_limit``, which is
               ``longContext.over`` from model_prices.json) exists for the served model, and how often
               real prompts are over it
  sensitivity  how both shares move if the chars/3.5 estimate runs at 0.71x or 1.00x of the real
               figure. 0.71 is the provider's own rough conversion on the current tokenizer
               (1M tokens ~ 2.5M characters, so 2.5 chars per token against the 3.5 the code assumes).

NOT THE PAIRED TABLE. `scripts/preflight_calibration.py` (spec 003 T4) prints the estimate against the
provider's prompt tokens from a saved `GET /api/v1/layers` file, once the layer runs. This script reads the
ledger instead, which exists today. Doc: docs/infra-savings/2026-12-21-dead-branch-set-preflight-budget.md.

WHAT IT CANNOT ANSWER, AND SAYS SO IN ITS OUTPUT
  estimate error  a ledger row carries tokens, never a request size, so (estimate / real) is not
                  computable here. The layer's own event would have to record both.
  rejections      ``cli/src/peek/emit.js`` writes ``status: 200`` for every transcript row, and a
                  rejected request leaves no usage row, so "how many times was a prompt too long" is
                  not observable from this store.

    python3 scripts/preflight_ledger_headroom.py [--events-dir DIR] [--since YYYY-MM-DD] [--summary]
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import sys

import traffic_analysis as ta  # noqa: E402  (also puts the gateway app on sys.path)
import context_advice as ca  # noqa: E402
import store  # noqa: E402

WINDOWS_SOURCE = ("Anthropic Models overview, 'All models' table, read by the preflight_budget lane session; the "
                  "docs server was unreachable afterwards, so it was not re-read. This repo's catalog "
                  "(model_prices.json, fingerprints_claude.py) carries no Claude context window.")
W_1M = frozenset("""claude-opus-4-6 claude-opus-4-7 claude-opus-4-8 claude-opus-5 claude-opus-5-5
    claude-sonnet-4-6 claude-sonnet-5 claude-sonnet-5-5 claude-haiku-5-5 claude-fable-5 claude-fable-5-1
    claude-fable-5-2 claude-mythos-5 claude-mythos-5-1 claude-mythos-5-2 claude-mythos-preview""".split())
W_200K = frozenset("claude-opus-4 claude-opus-4-1 claude-opus-4-5 claude-sonnet-4 claude-sonnet-4-5 "
                   "claude-haiku-4-5".split())
FIT_FRACTIONS = (0.75, 0.90, 0.95)
FACTORS = (0.71, 1.00)          # estimate / real: the provider's conversion, then the code's own premise
_SUFFIX = re.compile(r"(\[[^\]]*\]|-20\d{6}|-latest)$")


def canonical(model):
    m = str(model or "").strip().lower().replace(".", "-")
    while True:
        n = _SUFFIX.sub("", m)
        if n == m:
            return m
        m = n


def documented_window(model):
    """Context tokens for a model the overview table names, else None (never a family guess)."""
    m = canonical(model)
    return 1_000_000 if m in W_1M else 200_000 if m in W_200K else None


def family(model):
    m = re.search(r"(opus|sonnet|haiku|fable|mythos)", str(model or "").lower())
    return m.group(1) if m else "other"


def _fam_stats(calls, limit_of):
    tins = [c.tin for c in calls if c.tin > 0]
    st = {"calls": len(tins), "input_tokens": {"p%d" % p: ta._pct(tins, p) for p in (50, 90, 99)}}
    st["input_tokens"]["max"] = max(tins) if tins else None
    win = [(c.tin, documented_window(c.served)) for c in calls if c.tin > 0]
    win = [(t, w) for t, w in win if w]
    st["window_known"] = len(win)
    st["over_documented_window"] = sum(1 for t, w in win if t > w)
    st["at_or_over_window_fraction"] = {str(f): sum(1 for t, w in win if t >= f * w) for f in FIT_FRACTIONS}
    lim = [(c.tin, limit_of(c.served)) for c in calls if c.tin > 0]
    lim = [(t, lm) for t, lm in lim if lm]
    st["soft_limit_known"] = len(lim)
    st["over_soft_limit"] = sum(1 for t, lm in lim if t > lm)
    st["sensitivity"] = {
        str(f): {"soft_limit_fires": sum(1 for t, lm in lim if f * t > lm),
                 "fit_gate_fires_at_90pct": sum(1 for t, w in win if f * t >= 0.9 * w)}
        for f in FACTORS}
    return st


def analyze(events_dir=None, since=None):
    directory = events_dir or store.events_dir()
    read_stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0, "future_schema": 0,
                  "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(directory, read_stats))
    excluded = collections.Counter()
    calls = ta._build_calls(folded["rows"], since, excluded)
    memo = {}

    def limit_of(model):
        if model not in memo:
            memo[model] = ca.soft_limit(model)
        return memo[model]

    groups = collections.defaultdict(list)
    for c in calls:
        groups[family(c.served)].append(c)
    unmapped = collections.Counter(canonical(c.served) for c in calls if documented_window(c.served) is None)
    return {
        "population": {"definition": "claude-code rows with provider-reported usage, 2xx",
                       "calls": len(calls), "excluded": dict(excluded), "folded_rows": len(folded["rows"]),
                       "non_2xx_rows_seen": excluded.get("non_2xx", 0)},
        "windows_source": WINDOWS_SOURCE,
        "by_family": {f: _fam_stats(groups[f], limit_of) for f in sorted(groups)},
        "models_without_documented_window": dict(unmapped.most_common(10)),
        "models_with_soft_limit": sorted({canonical(c.served) for c in calls if limit_of(c.served)}),
        "not_computable": {
            "estimate_error": "ledger rows hold tokens, never a request size; estimate/real needs both in one record",
            "rejections": "emit.js writes status 200 for every transcript row; a rejected request leaves no row"},
    }


def render_summary(r):
    out = ["population: %d calls (%s)" % (r["population"]["calls"], r["population"]["definition"])]
    for f, s in r["by_family"].items():
        i = s["input_tokens"]
        out.append("%-7s n=%-7d tin p50=%s p90=%s p99=%s max=%s | window known %d, >=75/90/95%%: %s, over: %d | "
                   "soft limit known %d, over: %d | fires@0.71x %d, @1.00x %d" % (
                       f, s["calls"], i["p50"], i["p90"], i["p99"], i["max"], s["window_known"],
                       "/".join(str(s["at_or_over_window_fraction"][str(x)]) for x in FIT_FRACTIONS),
                       s["over_documented_window"], s["soft_limit_known"], s["over_soft_limit"],
                       s["sensitivity"]["0.71"]["soft_limit_fires"], s["sensitivity"]["1.0"]["soft_limit_fires"]))
    out.append("models with a soft limit: %s" % (", ".join(r["models_with_soft_limit"]) or "none"))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=None, help="only calls on or after YYYY-MM-DD")
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args(argv)
    result = analyze(a.events_dir, a.since)
    print(render_summary(result) if a.summary else json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
