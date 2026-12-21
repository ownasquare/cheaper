#!/usr/bin/env python3
"""Latency of `prompt_drop.shadow` on a large body, measured with `layer_kit.timed`. Stdlib only, no network.

The body: a 60-section `system` of about 100 KB, a conversation of up to 301 messages, four sessions. The spec's budget is
`layer_kit.LATENCY_BUDGET_MS` (200 ms at p95). One machine, one run, a synthetic body: a measurement of the code, not of traffic.

Usage: python3 scripts/prompt_drop_latency.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))
import layer_kit as lk  # noqa: E402
import prompt_drop as pd  # noqa: E402

THEMES = ("invoice ledger reconcile remittance", "rebase upstream cherrypick bisect",
          "irreversible destructive confirm backup", "markdown bullets heading tables")
SYSTEM = [{"type": "text", "text": "".join(
    "# Section %d\n%s\n" % (i, ("always should before after never " + THEMES[i % 4] + ". ") * 24) for i in range(60))}]
ON = {"CHEAPER_LAYER_PROMPT_DROP": "shadow"}


def conv(n):
    return [{"role": "user", "content": "Explain the overview"} if i % 2 == 0
            else {"role": "assistant", "content": [{"type": "text", "text": "ok"}]} for i in range(n)]


def measure(label, n, declared, cold=False):
    tr, times = pd.Tracker(), []
    for i in range(n):
        body = {"model": "claude-sonnet-5-5", "max_tokens": 1024, "system": SYSTEM, "messages": conv(2 * (i % 150) + 1)}
        if cold:
            pd._MEMO.clear()
        with lk.timed() as t:
            pd.shadow(body, None, ON, session="s%d" % (i % 4), tracker=tr, droppable=declared)
        times.append(t.ms)
    times.sort()
    print("%-42s n=%-4d p50 %6.2f ms  p95 %6.2f ms  max %6.2f ms" % (label, n, times[n // 2], lk.p95(times), times[-1]))
    return lk.p95(times)


if __name__ == "__main__":
    segs = pd.segment_system(SYSTEM)
    print("system: %d segments, %d characters" % (len(segs), sum(s.chars for s in segs)))
    declared = [s.d12 for s in segs][:5]
    worst = max(measure("nothing declared (today's traffic)", 400, []),
                measure("5 declared, judged and recorded", 400, declared),
                measure("cold memo: a first sight of the system", 120, declared, cold=True))
    print("budget %.0f ms: %s" % (lk.LATENCY_BUDGET_MS, "inside" if worst < lk.LATENCY_BUDGET_MS else "OVER"))
    sys.exit(0 if worst < lk.LATENCY_BUDGET_MS else 1)
