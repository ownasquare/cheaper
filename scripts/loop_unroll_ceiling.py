#!/usr/bin/env python3
"""Ceiling of the loop_unroll layer: how much text could unrolling ever remove? READ-ONLY.

Runs the SHIPPED `loop_unroll.unroll` (the same function the gateway seam calls, so the instrument is
the layer) over a corpus and prints counts and sizes only: never a line of source, never a prompt.

    corpora   --git-ref REF   every *.py blob of this repo at REF (read with `git cat-file`, so the
                              sparse worktree does not hide anything)
              --dir LABEL DIR every *.py under DIR (the stdlib, site-packages), `test` dirs skipped
    controls  a known-positive and a known-negative fixture run FIRST; exit 1 if either misbehaves

`yield` is characters removed / characters of the corpus, and, with the layer's 3.5 chars per token,
the share of tokens. `bound` is the same sum if EVERY loop that would shrink were rewritten, ignoring
all soundness skips: an upper bound on the layer that does not depend on any rule of mine.
"""
import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))
import layer_kit as lk          # noqa: E402
import loop_unroll as lu        # noqa: E402

POSITIVE = "x = 0\nfor i in range(4):\n    x+=i\nprint(x)\n"
NEGATIVE = "for i in range(4):\n    log_line = 'row %d of the report is ready' % i\n"
NOT_BOUNDED = ("not_literal", "empty", "too_many", "non_constant_items", "multiline_item", "item_too_long")


def controls() -> bool:
    pos, neg = lu.unroll(POSITIVE), lu.unroll(NEGATIVE)
    ok = (pos.applied == 1 and pos.tokens_avoided >= 1 and "range" not in pos.text
          and neg.applied == 0 and neg.text == NEGATIVE and neg.loops[0].skip == "grows")
    print("controls: positive applied=%d saved=%d | negative applied=%d skip=%s -> %s" % (
        pos.applied, pos.tokens_avoided, neg.applied, neg.loops[0].skip if neg.loops else None,
        "ok" if ok else "FAILED"))
    return ok


def git_blobs(ref: str):
    sha = subprocess.check_output(["git", "rev-parse", ref], text=True).strip()
    names = [n for n in subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", sha], text=True).splitlines() if n.endswith(".py")]
    p = subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    for n in names:
        p.stdin.write(("%s:%s\n" % (sha, n)).encode())
        p.stdin.flush()
        head = p.stdout.readline().split()
        size = int(head[2]) if len(head) == 3 else 0
        data = p.stdout.read(size)
        p.stdout.read(1)
        yield data
    p.stdin.close()
    p.wait()


def dir_files(root: str):
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ("test", "tests", "__pycache__", "idlelib", "lib2to3")]
        for f in files:
            if f.endswith(".py"):
                try:
                    with open(os.path.join(base, f), "rb") as fh:
                        yield fh.read()
                except OSError:
                    pass


def measure(label: str, blobs, max_iter: int) -> None:
    lu.MAX_TEXT_CHARS = 5_000_000          # whole files; a real fence is far smaller than a file
    a = dict(files=0, parsed=0, parse_fail=0, unsafe=0, chars=0, loops=0, bounded=0, built=0,
             shrinking=0, unrolled=0, files_changed=0, saved_chars=0, saved_tokens=0,
             bound_saved=0, net_growth=0)
    reasons, by_n, times, small, shrank = {}, {}, [], [], {}
    for data in blobs:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        a["files"] += 1
        a["chars"] += len(text)
        t0 = time.perf_counter()
        res = lu.unroll(text, max_iter=max_iter)
        ms = (time.perf_counter() - t0) * 1000.0
        times.append(ms)
        if len(text) <= 100_000:
            small.append(ms)
        if res.parse_fail or res.unsafe_text:
            a["parse_fail" if res.parse_fail else "unsafe"] += 1
            continue
        a["parsed"] += 1
        for lp in res.loops:
            a["loops"] += 1
            reasons[lp.skip or "unrolled"] = reasons.get(lp.skip or "unrolled", 0) + 1
            if lp.skip in NOT_BOUNDED:
                continue
            a["bounded"] += 1
            row = by_n.setdefault(lp.n, [0, 0])
            row[0] += 1
            if lp.after:
                a["built"] += 1
                a["net_growth"] += lp.after - lp.before
            if lp.shrinks:
                a["shrinking"] += 1
                row[1] += 1
                a["bound_saved"] += lp.before - lp.after
                shrank[lp.skip or "unrolled"] = shrank.get(lp.skip or "unrolled", 0) + 1
        if res.applied:
            a["files_changed"] += 1
            a["unrolled"] += res.applied
            a["saved_chars"] += len(text) - len(res.text)
            a["saved_tokens"] += res.tokens_avoided
    c = max(a["chars"], 1)
    print("== %s (max_iter=%d)" % (label, max_iter))
    print("files %(files)d  parsed %(parsed)d  parse_fail %(parse_fail)d  unsafe_text %(unsafe)d  "
          "chars %(chars)d" % a)
    print("for-loops %(loops)d  literal-bound(<=max) %(bounded)d  built %(built)d  "
          "would-shrink %(shrinking)d  unrolled %(unrolled)d in %(files_changed)d files" % a)
    print("chars removed %d  yield %.5f%%  tokens per million source tokens %.1f" % (
        a["saved_chars"], 100.0 * a["saved_chars"] / c, 1e6 * a["saved_chars"] / c))
    print("bound (every shrinking loop, soundness ignored): chars %d  yield %.5f%%" % (
        a["bound_saved"], 100.0 * a["bound_saved"] / c))
    print("net text change if every literal-bound loop were unrolled: %+d chars (%+.4f%% of corpus)" % (
        a["net_growth"], 100.0 * a["net_growth"] / c))
    print("by iteration count n: loops / would-shrink  " + "  ".join(
        "n=%d:%d/%d" % (n, r[0], r[1]) for n, r in sorted(by_n.items())))
    print("loops that would shrink, by outcome: " + (
        "  ".join("%s=%d" % kv for kv in sorted(shrank.items())) or "none"))
    print("loops by outcome: " + "  ".join("%s=%d" % kv for kv in sorted(
        reasons.items(), key=lambda kv: -kv[1])))
    print("latency per file ms: p95 %.2f  max %.2f   (files <= 100k chars: p95 %.2f  max %.2f)" % (
        lk.p95(times) or 0, max(times or [0]), lk.p95(small) or 0, max(small or [0])))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--git-ref", help="measure every *.py blob of this repo at REF")
    ap.add_argument("--dir", nargs=2, action="append", default=[], metavar=("LABEL", "DIR"))
    ap.add_argument("--max-iter", type=int, default=lu.MAX_ITER)
    ns = ap.parse_args()
    if not controls():
        return 1
    if ns.git_ref:
        measure("git " + ns.git_ref, git_blobs(ns.git_ref), ns.max_iter)
    for label, root in ns.dir:
        measure(label, dir_files(root), ns.max_iter)
    return 0


if __name__ == "__main__":
    sys.exit(main())
