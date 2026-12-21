#!/usr/bin/env python3
"""Ceiling for marginal-cost context resizing, read from the real per-call ledger.

READ-ONLY. Reads the local event store (``~/.cheaper/events``) through the reader the traffic
analyzer uses, prints counts, ratios and rounded dollars, and never prints a session id, a path
or any text (the store holds none).

THE QUESTION. The catalog gives some models a ``longContext`` tier: once a call's whole prompt
(fresh input + cache reads + cache writes) is over ``over`` tokens, ``pricing.rates_for``
reprices EVERY rate of the call (input, output, cache read, both cache writes) at the long-context
sheet, not only the tokens above ``over``. So the saving from shrinking a prompt is a CLIFF:
it is large when the shrink brings the call back under ``over`` and ordinary (the slope, the
same arithmetic as pruning) when it does not. The layer can only earn the cliff on calls that
are over ``over`` by a small enough share of their prompt. This script measures:

  * how many real calls were served by a model that has a long-context tier at all;
  * how many of those crossed ``over``;
  * the premium those calls paid for crossing (the same call at the base sheet vs the long
    sheet, the real tokens each time);
  * a SENSITIVITY: the premium, and a gross saving ceiling, for calls that would need to shed at
    most ``f`` of their prompt to get back under ``over``, for several ``f``.

WHAT IT CANNOT MEASURE, AND SAYS SO. Whether a given share ``f`` of a real prompt is removable
without hurting the answer: the ledger holds tokens, not content, and reading harness
transcripts to find out is not done here. The table is a sensitivity over ``f``, not a forecast.
It also cannot see the cache write the drop causes on the call that makes it (the gross
ceiling ignores it); ``net_of_rewrite`` subtracts it under a stated assumption (the removed
tokens came out of the cached prefix and every token after them is written once at the base
write rate instead of read).

Scope: claude-code rows with provider-reported usage and a catalog price, exactly the
population ``traffic_analysis`` uses. Dollars use ``pricing.rates_for``, so the long-context,
speed and service-tier rules are the catalog's, not an assumption.

Usage:
    python3 scripts/resize_ceiling.py [--events-dir DIR] [--since YYYY-MM-DD]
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

FRACTIONS = (0.02, 0.05, 0.10, 0.20, 0.30, 0.50, 1.00)
# The distinct `longContext.over` values in the catalog on 2026-12-21 (100,000 for the one Claude
# model that has a tier, 200,000 for Gemini and Grok, 272,000 for GPT), used for the exposure table.
OVER_VALUES = (100_000, 200_000, 272_000)
# The Claude model the router sends the haiku tier to (`model_prices.json` route_targets.anthropic.haiku)
# and the only Claude model with a tier. The "what if" prices the SAME tokens as if it had served them.
WHAT_IF_MODEL = "claude-haiku-5-5"


def _bill(rt, inn, cr, w5, w1, out):
    """One call's dollars at a rate sheet, the same five terms ``pricing.cost_of_model`` uses."""
    return (inn / 1e6 * rt["in"] + cr / 1e6 * rt["cacheRead"] + w5 / 1e6 * rt["cacheWrite"]
            + w1 / 1e6 * rt["cacheWrite1h"] + out / 1e6 * rt["out"])


def call_numbers(entry, row, c):
    """For one call on a model with a long-context tier: the dollars at the long sheet when it
    crossed ``over``, the dollars the same tokens would have cost at the base sheet, and the
    share of the prompt that would have to go to fall back to ``over``. None when the model
    has no tier or the call did not cross it."""
    lc = entry.get("longContext") if entry else None
    if not lc or not (c.tin > lc["over"]):
        return None
    sp, sv = row.get("speed") or None, row.get("svc") or None
    long_rt = pricing.rates_for(entry, input_tokens=c.tin, speed=sp, service_tier=sv)
    base_rt = pricing.rates_for(entry, input_tokens=0.0, speed=sp, service_tier=sv)
    paid = _bill(long_rt, c.inn, c.cr, c.w5, c.w1, c.out)
    at_base = _bill(base_rt, c.inn, c.cr, c.w5, c.w1, c.out)
    need = (c.tin - lc["over"]) / c.tin          # share of the prompt that must go
    shed = c.tin - lc["over"]                    # tokens that must go to reach `over`
    # After the shed the call is billed at the BASE sheet on `over` tokens. Assume the shed
    # tokens come out of the cache-read part first (the stable history is what is re-read).
    cr_after = max(c.cr - shed, 0.0)
    rest = shed - (c.cr - cr_after)              # shed beyond the cache-read tokens, from fresh/writes
    inn_after = max(c.inn - rest, 0.0)
    after = _bill(base_rt, inn_after, cr_after, c.w5, c.w1, c.out)
    # Rewrite assumption: the dropped block sits in the cached prefix, so the cr tokens after it
    # are written once (base write rate) instead of read. Upper bound: all remaining cr tokens.
    rewrite = cr_after / 1e6 * (base_rt["cacheWrite"] - base_rt["cacheRead"])
    return {"paid": paid, "at_base": at_base, "premium": paid - at_base,
            "gross_saving": paid - after, "rewrite": rewrite, "need": need, "shed": shed,
            "over": lc["over"]}


def what_if(priced, model_id, total_spend):
    """The same tokens, priced as if `model_id` had served every call. Answers: if the router sent
    these requests to the one Claude model that has a tier, how often would the cliff apply, how
    much would it cost, and how much of the prompt would have to go to get back under it."""
    out = {"model": model_id, "over": None, "calls_over": 0, "premium_usd": 0.0,
           "share_of_priced_calls_over": None, "median_need": None, "sensitivity": []}
    rows = []
    for c, r, _ in priced:
        pday = r.get("pday") if isinstance(r.get("pday"), str) else None
        ent = pricing.resolve_model(model_id, pday)
        if ent is None or not ent.get("longContext"):
            out["note"] = "the model is not in the catalog or has no long-context tier"
            return out
        out["over"] = ent["longContext"]["over"]
        n = call_numbers(ent, r, c)
        if n is not None:
            rows.append(n)
    out["calls_over"] = len(rows)
    out["share_of_priced_calls_over"] = (len(rows) / len(priced)) if priced else None
    out["premium_usd"] = round(sum(n["premium"] for n in rows), 4)
    out["median_need"] = _median([n["need"] for n in rows])
    for f in FRACTIONS:
        sel = [n for n in rows if n["need"] <= f]
        out["sensitivity"].append({
            "removable_share": f, "calls": len(sel),
            "premium_usd": round(sum(n["premium"] for n in sel), 4),
            "gross_saving_usd": round(sum(n["gross_saving"] for n in sel), 4),
            "net_of_rewrite_usd": round(sum(n["gross_saving"] - n["rewrite"] for n in sel), 4)})
    return out


def analyze(events_dir=None, since=None, what_if_model=WHAT_IF_MODEL):
    directory = events_dir or store.events_dir()
    read_stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
                  "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(directory, read_stats))
    excluded = collections.Counter()
    pop = []                       # (Call, row, entry)
    for r in folded["rows"]:
        got = ta._build_calls([r], since, excluded)
        if not got:
            continue
        c = got[0]
        pday = r.get("pday") if isinstance(r.get("pday"), str) else None
        entry = (pricing.resolve_model(c.served, pday)
                 if (c.cost is not None and store.iso_day_ms(pday) is not None) else None)
        pop.append((c, r, entry))

    priced = [(c, r, e) for c, r, e in pop if c.cost is not None]
    total_spend = sum(sum(c.cost[:4]) for c, _, _ in priced)
    tiered = [(c, r, e) for c, r, e in priced if e and e.get("longContext")]
    crossed = []
    for c, r, e in tiered:
        n = call_numbers(e, r, c)
        if n is not None:
            crossed.append((c, r, e, n))

    by_model = collections.OrderedDict()
    for c, r, e in sorted(tiered, key=lambda t: str(t[0].served)):
        m = by_model.setdefault(str(c.served), {"calls": 0, "crossed": 0, "over": e["longContext"]["over"],
                                                "max_tin": 0})
        m["calls"] += 1
        m["max_tin"] = max(m["max_tin"], int(c.tin))
    for c, r, e, n in crossed:
        by_model[str(c.served)]["crossed"] += 1

    sens = []
    for f in FRACTIONS:
        sel = [x for x in crossed if x[3]["need"] <= f]
        sens.append({
            "removable_share": f,
            "calls": len(sel),
            "premium_usd": round(sum(x[3]["premium"] for x in sel), 4),
            "gross_saving_usd": round(sum(x[3]["gross_saving"] for x in sel), 4),
            "net_of_rewrite_usd": round(sum(x[3]["gross_saving"] - x[3]["rewrite"] for x in sel), 4),
        })
    # Sessions that crossed at all, and consecutive-crossing length (how long a drop must hold).
    sessions = collections.defaultdict(list)
    for c, r, e, n in crossed:
        sessions[c.sess].append(c)
    # Exposure: how big the prompts are, whichever model served them. If a router ever sent such a
    # call to a model with a tier at that size, the cliff would apply. The ceiling above is what
    # happened; this is what could.
    exposure = []
    for thr in OVER_VALUES:
        sel = [c for c, _, _ in priced if c.tin > thr]
        spend = sum(sum(c.cost[:4]) for c in sel)
        exposure.append({
            "over": thr, "calls": len(sel),
            "share_of_priced_calls": (len(sel) / len(priced)) if priced else None,
            "spend_usd": round(spend, 4),
            "share_of_spend": (spend / total_spend) if total_spend else None,
            "top_served": collections.Counter(str(c.served) for c in sel).most_common(5),
        })
    return {
        "source": {"raw_log_lines_read": read_stats["rows"], "read_stats": read_stats,
                   "folded_rows": len(folded["rows"])},
        "population": {
            "definition": "claude-code rows with provider-reported usage, 2xx, catalog-priced",
            "calls": len(pop), "priced_calls": len(priced),
            "excluded": dict(excluded),
            "total_spend_usd": round(total_spend, 4),
        },
        "tiered": {
            "calls_on_a_model_with_long_context_tier": len(tiered),
            "share_of_priced_calls": (len(tiered) / len(priced)) if priced else None,
            "calls_over_the_threshold": len(crossed),
            "share_of_priced_calls_over": (len(crossed) / len(priced)) if priced else None,
            "sessions_with_a_crossing": len(sessions),
            "by_model": by_model,
        },
        "crossed": {
            "premium_paid_usd": round(sum(x[3]["premium"] for x in crossed), 4),
            "share_of_total_spend": (sum(x[3]["premium"] for x in crossed) / total_spend)
                                    if total_spend else None,
            "median_need": _median([x[3]["need"] for x in crossed]),
        },
        "sensitivity": sens,
        "prompt_size_exposure": exposure,
        "served": {"top": collections.Counter(str(c.served) for c, _, _ in priced).most_common(8),
                   "calls_on_a_haiku_id": sum(1 for c, _, _ in priced if "haiku" in str(c.served).lower())},
        "what_if": what_if(priced, what_if_model, total_spend),
        "cannot_measure": [
            "what share of a real prompt is removable without changing the answer (no content in the store)",
            "the saving on a call below `over`: that is the slope, the same arithmetic as pruning",
            "traffic that did not pass through the harness event store (other harnesses carry estimated usage)",
        ],
    }


def _median(v):
    v = sorted(v)
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def render_summary(res):
    t, c, p = res["tiered"], res["crossed"], res["population"]
    lines = [
        "resize ceiling (read-only; counts and dollars only)",
        "  population: %d priced calls, $%.2f total spend" % (p["priced_calls"], p["total_spend_usd"]),
        "  on a model with a long-context tier: %d calls (%s of priced)" % (
            t["calls_on_a_model_with_long_context_tier"], _pct(t["share_of_priced_calls"])),
        "  over the threshold: %d calls (%s), %d sessions" % (
            t["calls_over_the_threshold"], _pct(t["share_of_priced_calls_over"]),
            t["sessions_with_a_crossing"]),
        "  premium paid for crossing: $%.2f (%s of spend), median share to shed %s" % (
            c["premium_paid_usd"], _pct(c["share_of_total_spend"]), _pct(c["median_need"])),
    ]
    for name, m in t["by_model"].items():
        lines.append("    %-28s calls %6d  crossed %5d  over %7d  max prompt %8d" % (
            name, m["calls"], m["crossed"], m["over"], m["max_tin"]))
    lines.append("  prompt-size exposure (any served model; what COULD hit a tier at that size):")
    for x in res["prompt_size_exposure"]:
        lines.append("    prompt > %7d: %6d calls (%s), $%.2f (%s of spend); top served: %s" % (
            x["over"], x["calls"], _pct(x["share_of_priced_calls"]), x["spend_usd"],
            _pct(x["share_of_spend"]), ", ".join("%s x%d" % t for t in x["top_served"]) or "none"))
    lines.append("  served: calls on a haiku id %d; top: %s" % (
        res["served"]["calls_on_a_haiku_id"], ", ".join("%s x%d" % t for t in res["served"]["top"])))
    w = res["what_if"]
    lines.append("  WHAT IF every call had been served by %s (tier at %s): %d calls over (%s), premium $%.2f, "
                 "median share to shed %s" % (w["model"], w["over"], w["calls_over"],
                                              _pct(w["share_of_priced_calls_over"]), w["premium_usd"],
                                              _pct(w["median_need"])))
    for s in w["sensitivity"]:
        lines.append("    what-if f<=%-5s calls %6d  premium $%9.2f  gross $%9.2f  net of rewrite $%9.2f" % (
            s["removable_share"], s["calls"], s["premium_usd"], s["gross_saving_usd"],
            s["net_of_rewrite_usd"]))
    lines.append("  sensitivity (calls that must shed at most f of the prompt to get back under):")
    for s in res["sensitivity"]:
        lines.append("    f<=%-5s calls %5d  premium $%9.2f  gross $%9.2f  net of rewrite $%9.2f" % (
            s["removable_share"], s["calls"], s["premium_usd"], s["gross_saving_usd"],
            s["net_of_rewrite_usd"]))
    return "\n".join(lines)


def _pct(x):
    return "n/a" if x is None else "%.2f%%" % (100.0 * x)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events-dir", default=None)
    ap.add_argument("--since", default=None, help="only calls on or after YYYY-MM-DD")
    ap.add_argument("--what-if-model", default=WHAT_IF_MODEL,
                    help="price every call as if this catalog model had served it")
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args(argv)
    result = analyze(a.events_dir, a.since, a.what_if_model)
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
