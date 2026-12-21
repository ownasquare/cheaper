#!/usr/bin/env python3
"""Latency of prompt_compress.pre_forward on a body the size of real traffic.

The body is the one the test uses (`test_prompt_compress._big_body`): about 1 MB of JSON, 40 tools, 6 system blocks and
301 messages, with a head over 67,000 `est_tokens`. Prints p50, p95 and max overhead in milliseconds, as
`layer_kit.timed` measures it, for two paths: nothing declared compressible (today's traffic) and three blocks
declared (the judged path). The budget is `layer_kit.LATENCY_BUDGET_MS` (200). Needs pytest importable, because it
imports the test module for the body builder. Read-only: touches no file and no network.

  python3 scripts/prompt_compress_latency.py
"""
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1] / "cli" / "assets" / "gateway"
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "tests")]
os.environ["CHEAPER_FEATURES_FILE"] = os.devnull                # no operator overlay
os.environ["CHEAPER_LAYER_PROMPT_COMPRESS"] = "shadow"

import layer_kit as lk                                          # noqa: E402
import prompt_compress as pc                                    # noqa: E402
from test_prompt_compress import _big_body                      # noqa: E402


def measure(body, label, **kw):
    tracker, sink = pc.Tracker(), lk.MemorySink()
    for _ in range(120):
        _, ctx = pc.pre_forward(body, session="latency", sink=sink, tracker=tracker, **kw)
    ms = sorted(e.overhead_ms for e in sink.events)
    print("%-34s n=%d p50=%.1f ms p95=%.1f ms max=%.1f ms | would_compress=%d reason=%s"
          % (label, len(ms), ms[len(ms) // 2], lk.p95(ms), ms[-1], len(ctx.plan.would_compress), ctx.plan.reason))
    return lk.p95(ms)


if __name__ == "__main__":
    b, declared = _big_body()
    print("body json chars: %d | system blocks: %d | tools: %d | messages: %d"
          % (len(json.dumps(b)), len(b["system"]), len(b["tools"]), len(b["messages"])))
    worst = max(measure(b, "nothing declared (today's traffic)"),
                measure(b, "3 blocks declared (judged path)", compressible=declared))
    print("budget %.0f ms: %s" % (lk.LATENCY_BUDGET_MS, "within" if worst < lk.LATENCY_BUDGET_MS else "EXCEEDED"))
    sys.exit(0 if worst < lk.LATENCY_BUDGET_MS else 1)
