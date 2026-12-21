#!/usr/bin/env python3
"""Known-answer tables for `prefetch_elide` (intern set, layer 6): the break-even use rate, and what the
tracker's policy would do to a tool of a known true usage rate. Stdlib only, seeded, no traffic, no network.

The figures are ARITHMETIC AND SIMULATION, not measurements: the true usage rates are inputs I chose, a
"token-equivalent" is the cache-rate-weighted unit of `breakeven_use_rate` (write 1.25, read 0.1, output 5), and
nothing here says how often a real harness prefetches or how often a model uses what it was given.

    python3 scripts/prefetch_elide_sim.py
"""
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "cli", "assets", "gateway", "app"))
import prefetch_elide as pe  # noqa: E402

TURNS, OUT = 10, 100


def breakeven_table():
    print("Break-even use rate p* = W/(W+B), %d remaining turns, %d output tokens" % (TURNS, OUT))
    print("%10s | %9s | %9s" % ("result tok", "prefix 20k", "prefix 90k"))
    for r in (200, 500, 1000, 2000, 5000, 20000):
        a, b = (pe.breakeven_use_rate(r, p, TURNS, OUT) for p in (20000, 90000))
        print("%10d | %9.3f | %9.3f" % (r, a, b))


def waste_and_gain(result, prefix):
    return result * (1.25 + 0.1 * TURNS), 0.1 * prefix + OUT * 5.0


def run(u, threshold, probe_every, result, prefix, n=2000, seed=7):
    """Net token-equivalents per `n` opportunities versus always fetching (which is 0 by definition)."""
    rng = random.Random(seed)
    t = pe.UsageTracker(salt=b"sim", probe_every=probe_every)
    waste, gain = waste_and_gain(result, prefix)
    skips = saved = lost = 0
    for i in range(n):
        used = rng.random() < u
        a = t.advise("s", "x", mode="on", threshold=threshold)
        if a.action == "skip":
            skips += 1
            saved, lost = (saved, lost + gain) if used else (saved + waste, lost)
        else:
            t.record("s", "x", used)
    return skips / n, saved, lost, saved - lost


def policy_table(result, prefix):
    waste, gain = waste_and_gain(result, prefix)
    pstar = pe.breakeven_use_rate(result, prefix, TURNS, OUT)
    print("\nPolicy on 2000 opportunities, result %d tok, prefix %d tok: a skipped unused result saves %.0f, "
          "a skipped used result costs %.0f (token-equivalents); p* = %.3f" % (result, prefix, waste, gain, pstar))
    print("%5s | %-14s | %6s | %9s | %9s | %9s" % ("u", "threshold,probe", "skip", "saved", "lost", "net"))
    for u in (0.9, 0.5, 0.3, 0.2, 0.1, 0.0):
        for thr, probe in ((0.30, 5), (pstar, 5), (0.30, 0)):
            sk, s, l, n = run(u, thr, probe, result, prefix)
            print("%5.1f | %5.3f, probe %-2d | %6.3f | %9.0f | %9.0f | %9.0f" % (u, thr, probe, sk, s, l, n))


def recovery(probe_every):
    """Opportunities after ten unused outcomes until a model that now uses every result gets fetched again."""
    t = pe.UsageTracker(salt=b"sim", probe_every=probe_every)
    for _ in range(10):
        t.record("s", "x", False)
    for i in range(1, 501):
        a = t.advise("s", "x", mode="on")
        if a.action == "fetch":
            t.record("s", "x", True)
            if a.reason == "usage_ok":
                return i
    return None


if __name__ == "__main__":
    breakeven_table()
    policy_table(2000, 20000)
    policy_table(200, 20000)
    print("\nRecovery (usage jumps from 0 to 1): opportunities until the tool is fetched as usage_ok")
    for p in (0, 3, 5, 10):
        print("  probe_every=%-2d -> %s" % (p, recovery(p)))
