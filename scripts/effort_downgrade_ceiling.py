#!/usr/bin/env python3
"""Output-spend ceiling for a reasoning-effort downgrade, read from the real per-call ledger.

READ-ONLY. Reads the local event store (``~/.cheaper/events``) through the reader the traffic analyzer uses,
prints counts, ratios and rounded dollars, and never prints a session id, a path or any text.

WHAT IT CAN SAY. Effort changes the tokens the model WRITES (thinking, tool calls and text are all output), so
a lower effort level can never save more than the OUTPUT spend of the calls it touches. That spend is measured
here from provider-reported usage, per served model and in total, as a share of the call's whole bill.

WHAT IT CANNOT SAY, AND SAYS SO. The share of that output a lower level would remove (``q``) is not in the
ledger: the event store carries no effort field and ``metrics._THINK_TOKENS`` is an illustrative table. The
``ceiling_if_q`` rows are therefore HYPOTHETICAL bounds for the q written next to them, never a forecast, and
they assume every call is eligible (the ledger holds no text, so the task class is unknown). The layer's real
ceiling stays unmeasured until a shadow run with a success label exists.

Usage:
    python3 scripts/effort_downgrade_ceiling.py [--events-dir DIR] [--since YYYY-MM-DD] [--json-out FILE]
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
import model_switch_ceiling as msc  # noqa: E402  (landed: `bill` is the one repricing formula)
import pricing  # noqa: E402
import store  # noqa: E402

Q_ROWS = (0.10, 0.25, 0.50)     # hypothetical shares of output a lower level might remove


def shares(sessions, resolve=pricing.resolve_model, rates=pricing.rates_for):
    """{model id: [calls, output tokens, output dollars, total dollars]} over priced calls. The output dollars use
    the sheet that applies to the call's whole input size (a long-context sheet reprices the whole call)."""
    by = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    for calls in sessions:
        for c in calls:
            ent = resolve(c.served)
            if ent is None:
                continue
            r = rates(ent, input_tokens=c.tin)
            row = by[ent["id"]]
            row[0] += 1
            row[1] += c.out
            row[2] += c.out * r["out"] / 1e6
            row[3] += msc.bill(ent, c.inn, c.cr, c.w5, c.w1, c.out)
    return by


def summarize(by):
    """The per-model rows, the total row, and the hypothetical bound for each q."""
    def row(v):
        return {"calls": v[0], "output_tokens": int(v[1]), "output_usd": round(v[2], 2),
                "total_usd": round(v[3], 2), "output_share": round(v[2] / v[3], 4) if v[3] else None}
    total = [sum(v[i] for v in by.values()) for i in range(4)]
    return {"by_model": {k: row(v) for k, v in sorted(by.items(), key=lambda kv: -kv[1][3])},
            "all": row(total),
            "ceiling_if_q": {"%.2f" % q: {"usd": round(q * total[2], 2),
                                          "share_of_total": round(q * total[2] / total[3], 4) if total[3] else None}
                             for q in Q_ROWS}}



def analyze(events_dir=None, since=None):
    directory = events_dir or store.events_dir()
    stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0, "future_schema": 0,
             "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(directory, stats))
    excluded = collections.Counter()
    calls = ta._build_calls(folded["rows"], since, excluded)
    sessions = [[c for c in lst if not c.sub] for lst in ta._annotate(calls).values()]
    out = summarize(shares(sessions))
    out["population"] = {"definition": "claude-code main-thread rows, provider-reported usage, 2xx",
                         "calls": sum(len(s) for s in sessions), "sessions": len(sessions),
                         "sub_agent_calls_excluded": sum(1 for c in calls if c.sub), "excluded": dict(excluded)}
    return out


def render(r):
    a = r["all"]
    lines = ["effort_downgrade ceiling: %d main-thread calls, %d sessions (sub-agent calls excluded: %d)" % (
        r["population"]["calls"], r["population"]["sessions"], r["population"]["sub_agent_calls_excluded"]),
        "output spend is %s of the repriced total ($%s of $%s)" % (a["output_share"], a["output_usd"], a["total_usd"]),
        "per served model (calls, output share):"]
    lines += ["  %-22s %7d calls  output share %s" % (m, v["calls"], v["output_share"])
              for m, v in r["by_model"].items()]
    lines.append("HYPOTHETICAL bound if a lower level removed this share of output on EVERY call (not a forecast):")
    lines += ["  q=%s -> at most $%s (%s of total)" % (q, v["usd"], v["share_of_total"])
              for q, v in r["ceiling_if_q"].items()]
    lines.append("q is unmeasured: the ledger has no effort field. The real ceiling is unknown, not this table.")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=None)
    ap.add_argument("--json-out", default=None)
    a = ap.parse_args(argv)
    result = analyze(a.events_dir, a.since)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=1, sort_keys=True)
    print(render(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
