#!/usr/bin/env python3
"""Prints the cost model behind docs/infra-savings/2026-12-21-multi-probe-feasibility.md.

READ-ONLY and LOCAL: it reads `model_prices.json` through `pricing` and the provider quotes in
`fingerprints_meta`, runs `multi_probe`'s cost functions over fixed request shapes and prints markdown
tables. It opens no database and no network connection and prints no prompt text, id or path.

The request shapes are fixed here so the doc's numbers can be reproduced with one command:

    python3 scripts/multi_probe_cost_model.py

`harness` is the measured mean Claude Code call from docs/infra-savings/2026-12-21-step-one-traffic-measurement.md
(prompt 339,466 tokens, output 876, 98 to 99 % of input read from the provider cache). The others are round
figures chosen to span the range, not measurements.
"""

from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "cli", "assets", "gateway", "app")
sys.path.insert(0, APP)

import fingerprints_meta as FM  # noqa: E402
import multi_probe as mp  # noqa: E402
import pricing  # noqa: E402

_PROMPT = 339_466
PROFILES = (
    ("harness turn (observed mean, 98% cached)",
     mp.Usage(input_tokens=int(_PROMPT * 0.02), cache_read=_PROMPT - int(_PROMPT * 0.02), output_tokens=876)),
    ("small question", mp.Usage(input_tokens=3_000, output_tokens=600)),
    ("document summary", mp.Usage(input_tokens=20_000, output_tokens=800)),
    ("long answer", mp.Usage(input_tokens=1_000, output_tokens=4_000)),
    ("output-heavy", mp.Usage(input_tokens=200, output_tokens=8_000)),
)
LOSER_FRACTIONS = (0.0, 0.05, 0.5, 1.0)


def _live_scout():
    """The one fully priced scout quote in the table; the 2026-12-20 figures if the table has moved."""
    try:
        return mp.legs_from_quotes(FM.MODEL_FINGERPRINTS["meta/llama-4-scout"].providers[:1])[0]
    except Exception:
        return mp.Leg("openrouter", 0.10, 0.30)


SCOUT = _live_scout()
P_HEDGE = (0.01, 0.05, 0.10)
PHI = (1.0, 0.5, 0.1)


def pct(x):
    return "n/a" if x is None else f"{x * 100:.1f}%"


def equal_price_legs(k, leg=None):
    leg = leg or SCOUT
    return tuple(mp.Leg(f"{leg.provider}-{i}", leg.in_price, leg.out_price) for i in range(k))


def catalog_legs():
    """The catalog's haiku-class route target per family, priced with its own cache rate. Hypothetical: the
    gateway holds no key for any of them but the caller's own and has no wire translation."""
    doc = json.load(open(os.path.join(APP, "model_prices.json"), encoding="utf-8"))
    out = []
    for fam, tiers in sorted(doc["route_targets"].items()):
        r = pricing.rates_for(pricing.resolve_model(tiers["haiku"]))
        out.append(mp.Leg(tiers["haiku"], r["in"], r["out"], r["cacheRead"]))
    return mp.select_legs(out, k=3).legs


def input_share(usage, leg):
    i = usage.total_input * leg.in_price
    return i / (i + usage.output_tokens * leg.out_price)


def build(scout=None):
    """Every table as plain lists, so a test can read a cell without parsing markdown. `scout` is the
    one leg the equal-price rows use (a test injects its own, so no cell depends on live quotes)."""
    scout = scout or SCOUT
    t = {"equal": [], "catalog": [], "breakeven": [], "hedge": [], "quotes": []}
    for name, u in PROFILES:
        for k in (2, 3):
            row = [name, k, input_share(u, scout)]
            row += [mp.probe_cost(equal_price_legs(k, scout), u, loser_fraction=g).overhead
                    for g in LOSER_FRACTIONS]
            t["equal"].append(row)
    legs = catalog_legs()
    t["catalog_legs"] = [(g.provider, g.in_price, g.out_price, g.cache_read_price) for g in legs]
    for name, u in PROFILES:
        for k in (2, 3):
            ls = legs[:k]
            lo, hi = mp.overhead_range(ls, u, loser_fraction=0.05)
            t["catalog"].append([name, k, lo, hi, mp.probe_cost(ls, u, loser_fraction=1.0).overhead])
    for ov in (0.05, 0.15, 1.0, 2.0):
        t["breakeven"].append([ov] + [mp.break_even_failure_rate(ov, p) for p in PHI])
    for s in (0.99, 0.5):
        t["hedge"].append([s] + [mp.hedged_overhead(p, s, None, 2) for p in P_HEDGE])
    for mid, fp in FM.MODEL_FINGERPRINTS.items():
        sel = mp.select_legs(mp.legs_from_quotes(fp.providers))
        t["quotes"].append([mid, len(fp.providers), sum(q.output_price is not None for q in fp.providers),
                            len(sel.legs) >= 2])
    return t


def _md(head, rows, fmt):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(f(c) for f, c in zip(fmt, r)) + " |" for r in rows]
    return "\n".join(out)


def render(t):
    s, p, n = str, pct, lambda x: f"{x:g}"
    g = [f"g={x:g}" for x in LOSER_FRACTIONS]
    parts = [
        "### Equal prices (the best case for a probe), overhead over the single call\n",
        _md(["request", "k", "input share"] + g, t["equal"], [s, s, p] + [p] * 4),
        "\n### Catalog haiku-class legs (hypothetical: no keys, no translation)\n",
        _md(["leg", "in", "out", "cache read"], t["catalog_legs"], [s, n, n, n]),
        "\n" + _md(["request", "k", "g=0.05 best winner", "g=0.05 worst winner", "g=1 (any winner)"], t["catalog"],
                   [s, s, p, p, p]),
        "\n### Baseline failure rate above which a probe repays its overhead\n",
        _md(["overhead"] + [f"billed fraction {x:g}" for x in PHI], t["breakeven"], [p] * 4),
        "\n### Sequential hedge overhead (k=2, loser output unknown)\n",
        _md(["input share"] + [f"{x:.0%} hedged" for x in P_HEDGE], t["hedge"], [n] + [p] * 3),
        "\n### Meta provider quotes\n",
        _md(["model", "providers", "with output price", "priceable pair"], t["quotes"], [s, s, s, s]),
    ]
    return "\n".join(parts) + "\n"


def main(argv=None):
    sys.stdout.write(render(build()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
