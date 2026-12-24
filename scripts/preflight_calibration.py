#!/usr/bin/env python3
"""Print the preflight_budget calibration table: the estimate against the provider's prompt tokens, by family.

Input: one saved `GET /api/v1/layers` JSON file. Reads that file only: no network, no token, no transcript,
and writes nothing. It prints counts and ratios. `mean` is sum(estimate) / sum(actual), and the other columns
count requests by estimate / actual in percent.
Docs: docs/infra-savings/2026-12-21-preflight-budget.md. Usage: preflight_calibration.py <layers.json>
"""

from __future__ import annotations

import json
import sys

PREFIX = "preflight_budget.sum."
BUCKETS = ("lt50", "50_80", "80_95", "95_105", "105_125", "ge125")


def table(saved: dict) -> list:
    """Rows `[family, n, mean, *bucket counts]` from the saved endpoint answer."""
    fams: dict = {}
    for key, value in ((saved.get("counters") or {}).get("more") or {}).items():
        if key.startswith(PREFIX):
            family, _, name = key[len(PREFIX):].partition(".")
            fams.setdefault(family, {})[name] = value
    return [[f, v.get("n", 0), "%.3f" % (v.get("est", 0) / v["actual"])]
            + [v.get("ratio_" + b, 0) for b in BUCKETS]
            for f, v in sorted(fams.items()) if v.get("actual")]


def main(argv: list) -> int:
    if len(argv) != 2:
        print("usage: preflight_calibration.py <layers.json>", file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8") as fh:
        rows = table(json.load(fh))
    if not rows:
        print("no calibration samples (the layer must run in shadow or on with provider usage)")
        return 0
    for row in [["family", "n", "mean", *BUCKETS]] + rows:
        print(" ".join("%-8s" % c for c in row).rstrip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
