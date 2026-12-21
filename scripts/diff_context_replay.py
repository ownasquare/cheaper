#!/usr/bin/env python3
"""Ceiling measurement for the diff_context layer, over this repository's own git history.

READ-ONLY. Runs `git log` and `git show` on the repository it is pointed at and prints counts, ratios
and a verdict table. It never writes, never calls a provider, and reads no session transcript or
harness history: the realistic "before and after of one file" pairs come from consecutive commits
that touched the same path (the survey's rule, `docs/infra-savings/2026-12-21-import-prune-set-survey.md`
section 5).

WHAT IT MEASURES
    For each consecutive pair of versions of a file, the file is rendered the way Claude Code prints a
    `Read` (each line numbered, `     12->text`), and `diff_context.decide` is asked whether the later
    version would go out as a diff against the earlier one. Per pair: the reason (`ok`, or the skip
    reason), the characters of the later block and the characters of the diff.

WHAT IT CANNOT SAY
    * How often a session re-reads a file. The event store keeps no tool name or path, so the re-read
      RATE is unknown here; `shadow` counters on real traffic are the way to learn it.
    * That a pair of commits is one edit. A commit often bundles several, so its change is LARGER than
      one model edit: the saving per re-read is, if anything, understated.
    * Tokens. Sizes are characters; the layer's own estimate divides by four and is gross of cache effects.

Usage:
    python3 scripts/diff_context_replay.py [--repo DIR] [--ref origin/dev] [--glob PATTERN ...]
                                           [--max-files N] [--max-pairs N] [--json-out FILE]
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import statistics
import subprocess
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))

import diff_context as dc  # noqa: E402

DEFAULT_GLOBS = ("cli/assets/gateway/app/*.py", "cli/assets/gateway/tests/*.py",
                 "cli/src/*.js", "cli/test/*.js")


def read_format(text: str) -> str:
    """The text as a `Read` result prints it: every line numbered, no line for the final newline."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    return "\n".join(f"{n:>6}\u2192{ln}" for n, ln in enumerate(lines, 1))


def measure(pairs) -> dict:
    """Aggregate `diff_context.decide` over (old_text, new_text) pairs. Pure."""
    reasons: Counter = Counter()
    chars_all = chars_saved = 0
    ratios: list = []
    n = 0
    for old, new in pairs:
        dc.clear_memo()
        ta, tb = read_format(old), read_format(new)
        v = dc.decide("toolu_replay", ta, tb)
        n += 1
        reasons[v.reason] += 1
        chars_all += len(tb)
        if v.rendered is not None:
            chars_saved += len(tb) - len(v.rendered)
            ratios.append(len(v.rendered) / len(tb))
    ok = reasons.get("ok", 0)
    return {
        "pairs": n,
        "reasons": dict(reasons),
        "diffable": ok,
        "diffable_share": (ok / n) if n else None,
        "chars_later_blocks": chars_all,
        "chars_saved": chars_saved,
        "saved_share_of_all_rereads": (chars_saved / chars_all) if chars_all else None,
        "median_diff_to_block_ratio_when_diffable": statistics.median(ratios) if ratios else None,
        "est_tokens_saved_chars_div_4": chars_saved // dc.CHARS_PER_TOKEN,
    }


def _git(repo: str, *args: str) -> str:
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, check=True)
    return r.stdout.decode("utf-8", "replace")


def git_pairs(repo: str, ref: str, globs, max_files: int, max_pairs: int):
    """Yield (path, old_text, new_text) for consecutive versions of each tracked path matching `globs`."""
    paths = [p for p in _git(repo, "ls-tree", "-r", "--name-only", ref).splitlines()
             if any(fnmatch.fnmatch(p, g) for g in globs)][:max_files]
    emitted = 0
    for path in paths:
        shas = _git(repo, "log", "--format=%H", "--reverse", ref, "--", path).split()
        prev = None
        for sha in shas:
            try:
                cur = _git(repo, "show", sha + ":" + path)
            except subprocess.CalledProcessError:
                prev = None
                continue
            if prev is not None and prev != cur:
                yield path, prev, cur
                emitted += 1
                if emitted >= max_pairs:
                    return
            prev = cur


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=os.path.join(HERE, ".."))
    ap.add_argument("--ref", default="origin/dev")
    ap.add_argument("--glob", action="append", dest="globs")
    ap.add_argument("--max-files", type=int, default=80)
    ap.add_argument("--max-pairs", type=int, default=500)
    ap.add_argument("--json-out")
    a = ap.parse_args(argv)
    pairs = [(old, new) for _p, old, new in
             git_pairs(a.repo, a.ref, a.globs or DEFAULT_GLOBS, a.max_files, a.max_pairs)]
    out = measure(pairs)
    out["ref"] = a.ref
    out["globs"] = list(a.globs or DEFAULT_GLOBS)
    out["limits"] = {"max_files": a.max_files, "max_pairs": a.max_pairs}
    print(json.dumps(out, indent=2, sort_keys=True))
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=2, sort_keys=True)
    return 0 if out["pairs"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
