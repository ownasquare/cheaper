#!/usr/bin/env python3
"""How concentrated are recurring structural clusters in the real ledger, and what could a
one-line skeleton have replaced, against a chance control? A READ-ONLY measurement for layer 6
(`cluster`, docs/infra-savings/2026-12-21-cluster.md).

Reads ``~/.cheaper/events`` (or --events-dir) through the step-one analyzer's own streaming
reader and ``store.fold``, builds one observation per Claude Code call, and hands them to
``cluster_reuse.analyze``. It prints counts, ratios and rounded dollars and never a session id,
a path, a prompt or a response. The store holds no text, so it could not print one.

WHAT THE LEDGER CAN AND CANNOT SAY. Each call carries its complexity tier (`ctier`), whether it
is a sub-agent call, and its token counts. It carries NO task class and NO tool-call shape (the
event allowlist in cli/src/peek/emit.js has neither), and it cannot tell a human-typed turn from
a tool hop. So the signature here is (tier, sub-agent, bucket of new input tokens, bucket of
output tokens), a different and coarser vector than the live one in `cluster_reuse`, and the
replaceable tokens are ALL the call's non-cached input tokens: a ceiling that includes tool
results no skeleton could replace. The live library measures the human turn itself; this script
bounds the question from above on traffic that already happened.

Usage:  python3 scripts/cluster_measure.py [--events-dir DIR] [--since YYYY-MM-DD]
                                           [--skeleton-tokens N] [--json-out FILE]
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

import cluster_reuse as cr  # noqa: E402
import store  # noqa: E402
import traffic_analysis as ta  # noqa: E402

DEFAULT_SINCE = "2026-08-01"      # the step-one window: earlier rows look like seed data
LEDGER_SIGNALS = ("ctier", "sub_agent", "new_tokens_bucket", "output_tokens_bucket")


def build_observations(folded_rows, since, excluded=None):
    """One Observation per eligible call. Eligibility is `traffic_analysis._build_calls`'s own
    (Claude Code, provider-reported usage, 2xx, on or after `since`), called per row so the two
    populations cannot drift apart."""
    excluded = collections.Counter() if excluded is None else excluded
    obs = []
    tot = {"calls": 0, "tokens": 0, "new_tokens": 0, "usd": 0.0, "new_usd": 0.0, "unpriced": 0}
    for r in folded_rows:
        calls = ta._build_calls([r], since, excluded)
        if not calls:
            continue
        c = calls[0]
        n_new = c.inn + c.w5 + c.w1
        tot["calls"] += 1
        tot["tokens"] += c.tin
        tot["new_tokens"] += n_new
        new_usd = rewrite = None
        if c.cost is not None:
            fresh, _read, write, out, exposure = c.cost
            new_usd = fresh + write
            tot["usd"] += fresh + _read + write + out
            tot["new_usd"] += new_usd
            if c.cr > 0:
                rewrite = n_new * exposure / c.cr       # (write - read) rate per token, on the new tokens
        else:
            tot["unpriced"] += 1
        if not c.sess or not c.ts:
            continue                                     # no session or time: cannot be ordered
        obs.append(cr.Observation(
            sess=c.sess, order=float(c.ts),
            signals=(str(r.get("ctier") or "?"), "sub" if c.sub else "main",
                     cr.bucket(n_new), cr.bucket(c.out)),
            size=n_new, new_tokens=n_new, new_usd=new_usd, rewrite_usd=rewrite))
    return obs, tot


def measure(events_dir=None, since=DEFAULT_SINCE, skeleton_tokens=cr.SKELETON_TOKENS):
    directory = events_dir or store.events_dir()
    read_stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
                  "future_schema": 0, "unreadable": 0, "corrupt": 0}
    keep = ta.KEEP
    ta.KEEP = keep + ("ctier",)          # the one extra field this report reads
    try:
        folded = store.fold(ta._iter_rows(directory, read_stats))
    finally:
        ta.KEEP = keep
    excluded = collections.Counter()
    obs, tot = build_observations(folded["rows"], since, excluded)
    result = cr.analyze(obs, skeleton_tokens=skeleton_tokens)
    result["source"] = {"raw_log_lines_read": read_stats["rows"], "folded_rows": len(folded["rows"]),
                        "excluded": dict(excluded), "signals": list(LEDGER_SIGNALS), "since": since}
    result["population_totals"] = {
        "calls": tot["calls"], "unpriced_calls": tot["unpriced"],
        "new_token_share_of_input_tokens": round(tot["new_tokens"] / tot["tokens"], 4) if tot["tokens"] else None,
        "new_token_share_of_spend": round(tot["new_usd"] / tot["usd"], 4) if tot["usd"] else None,
        "reading": ("new tokens are fresh input plus cache writes: the most any layer that replaces "
                    "request text could ever touch, and mostly tool results and generated text, "
                    "which a skeleton cannot replace"),
    }
    # The ceiling as SHARES, the convention of the step-one report (absolute spend is not published).
    c = (result.get("gross") or {}).get("if_every_recurrence_were_real") or {}
    saved, penalty, net = c.get("dollars_saved_on_the_turn"), c.get("rewrite_penalty_dollars"), c.get("net_dollars")
    spend = tot["usd"]
    result["population_totals"].update(
        ceiling_saving_share_of_spend=round(saved / spend, 4) if saved is not None and spend else None,
        ceiling_cache_miss_share_of_saving=round(penalty / saved, 4) if penalty is not None and saved else None,
        ceiling_net_share_of_spend=round(net / spend, 4) if net is not None and spend else None,
        ceiling_reading=("if EVERY recurrence were real and EVERY non-cached token were typed prompt "
                         "text, neither of which holds; the cache-miss cost is priced at the 5-minute "
                         "write rate, so the net is an upper bound"))
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=DEFAULT_SINCE)
    ap.add_argument("--skeleton-tokens", type=int, default=cr.SKELETON_TOKENS)
    ap.add_argument("--json-out", default=None)
    a = ap.parse_args(argv)
    result = measure(a.events_dir, a.since, a.skeleton_tokens)
    text = json.dumps(result, indent=2, sort_keys=True)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
