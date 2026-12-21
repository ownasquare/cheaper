#!/usr/bin/env python3
"""Shrink and latency for `ast_diff`, measured on this repository's own Python history.

READ-ONLY. It reads `git log` and `git show` for the repository's `.py` files, builds the two
requests a model would have sent (an earlier read of a file and a later read of its next version),
runs the real `ast_diff.pre_forward` on them and prints counts, sizes and milliseconds. It prints no
path, no line of code and no commit message, and it never reads a session transcript or harness
history.

WHAT IT MEASURES: the SHRINK of one re-read, in characters and in tokens (chars / 4, the layer's own
conservative estimate), and the added latency of `pre_forward` measured with the `layer_kit` timer.

WHAT IT CANNOT MEASURE, AND SAYS SO. How OFTEN a model re-reads a file inside one request. That needs
content, the store holds none (step-one traffic measurement, question 3), and live traffic can only
answer it as counts from `shadow`. Consecutive commits are also a proxy for "a read, some edits, a
re-read": a commit can carry several edits, so a real re-read after one edit would usually shrink MORE
than the figures here. Treat the two numbers as separate: this is the first, never the product.

    python3 scripts/ast_diff_ceiling.py [--max-versions 6] [--json]
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "cli" / "assets" / "gateway" / "app"
sys.path.insert(0, str(APP))

import ast_diff as A  # noqa: E402
import layer_kit as lk  # noqa: E402

if "ast_diff" not in lk.LAYERS:                       # until the name is in `layer_kit.LAYERS` (the last commit)
    lk.LAYERS = tuple(lk.LAYERS) + ("ast_diff",)

ARROW = "\u2192"
ENV = {"CHEAPER_LAYER_AST_DIFF": "on"}


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, timeout=120)


def numbered(text: str) -> str:
    return "\n".join(f"{i + 1:>6}{ARROW}{ln}" for i, ln in enumerate(text.split("\n")))


def request(older: str, newer: str) -> dict:
    def pair(tid, text):
        return [{"role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": "Read",
                                                     "input": {"file_path": "/w/f.py"}}]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text}]}]
    msgs = [{"role": "user", "content": "look at the file"}] + pair("t1", numbered(older)) + pair("t2", numbered(newer))
    return {"model": "claude-opus-4-8", "max_tokens": 1024, "messages": msgs}


def versions_of(rel: str, limit: int) -> list:
    out = []
    for sha in git("log", "--format=%H", "-n", str(limit), "--", rel).stdout.split():
        shown = git("show", f"{sha}:{rel}")
        if shown.returncode == 0 and shown.stdout:
            out.append(shown.stdout)
    return out                                        # newest first


def pct(vals: list, q: float):
    s = sorted(vals)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))] if s else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-versions", type=int, default=6)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    files = sorted(set(git("ls-files", "*.py").stdout.split()))
    total = eligible = reduced = 0
    before = after = 0
    ratios, saved_tokens, ms = [], [], []
    reasons: dict = {}
    for rel in files:
        v = versions_of(rel, a.max_versions)
        for newer, older in zip(v[:-1], v[1:]):
            total += 1
            if len(numbered(newer)) < A.MIN_BLOCK_CHARS:
                reasons["under_300_tokens"] = reasons.get("under_300_tokens", 0) + 1
                continue
            eligible += 1
            A.reset_state()                            # cold: the worst case for latency
            body = request(older, newer)
            out, ctx = A.pre_forward(body, env=ENV, session="m")
            if ctx is None or not ctx.applied:
                res = A.reduce_text(numbered(older), numbered(newer), path="p", anchor="t1")
                key = res if isinstance(res, str) else "other"
                reasons[key] = reasons.get(key, 0) + 1
                continue
            reduced += 1
            before += ctx.chars_before
            after += ctx.chars_after
            ratios.append(ctx.chars_after / ctx.chars_before)
            saved_tokens.append(ctx.saved_tokens)
            ms.append(ctx.overhead_ms)
    res = {
        "files_with_history": len(files), "pairs": total, "eligible_pairs": eligible, "reduced_pairs": reduced,
        "not_reduced_by_reason": dict(sorted(reasons.items())),
        "chars_before": before, "chars_after": after,
        "aggregate_shrink": round(1 - after / before, 4) if before else None,
        "per_pair_remaining_ratio": {"p25": pct(ratios, .25), "median": pct(ratios, .5), "p75": pct(ratios, .75)},
        "tokens_saved_per_reduced_pair": {"median": pct(saved_tokens, .5), "p95": pct(saved_tokens, .95),
                                          "mean": round(statistics.mean(saved_tokens), 1) if saved_tokens else None},
        "added_latency_ms_cold": {"p50": pct(ms, .5), "p95": lk.p95(ms), "max": max(ms) if ms else None,
                                  "budget": lk.LATENCY_BUDGET_MS},
        "reread_frequency": "UNMEASURED: needs content; shadow counts on live traffic are the only source",
    }
    print(json.dumps(res, indent=2) if a.json else "\n".join(f"{k}: {v}" for k, v in res.items()))
    return 0 if ms and lk.p95(ms) < lk.LATENCY_BUDGET_MS else 1


if __name__ == "__main__":
    sys.exit(main())
