#!/usr/bin/env python3
"""Yield of the `partial_eval` folder on real source: how many characters fold at all.

READ-ONLY. Walks directories you name, runs `partial_eval.fold` on each Python file (or on each
python-tagged fenced block in each Markdown file) and prints counts, sizes and ratios. It never writes
a file, never calls a provider, and never prints a path, a line of code or a block: only numbers.

WHAT THE NUMBER MEANS, AND WHAT IT DOES NOT
    yield = characters saved / characters of the blocks that were eligible to fold
    An UPPER BOUND on the layer's saving as a share of Python source tokens, whatever the reach: if every
    input token of a request were eligible Python, the layer could save at most `yield` of them. The real
    ceiling is `yield x reach`, and REACH (how many real input tokens are user-typed, tagged-Python fences
    in an explain / summarize / review message) cannot be read from the event store, which holds no
    content. The layer's own shadow counters (`reach.*`, `would_save_chars.*`) measure it on live traffic.

    A Markdown corpus is a proxy for fenced blocks (repo docs are written by agents and humans, not by
    users pasting into a prompt); a source corpus is a proxy for "a whole file pasted". Both are labelled
    so in the output. Neither is real gateway traffic.

Usage:
    python3 -I scripts/partial_eval_ceiling.py --py repo=cli --py stdlib=/path/to/Lib --md docs=docs
        [--exclude-dir NAME ...] [--json-out FILE]
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))

import layer_kit as lk  # noqa: E402
import partial_eval as pe  # noqa: E402

DEFAULT_EXCLUDE = ("__pycache__", "node_modules", ".git", "test", "tests", "site-packages", "lib2to3")


def walk(root: str, suffix: str, exclude: tuple):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in exclude]
        for name in filenames:
            if name.endswith(suffix):
                yield os.path.join(dirpath, name)


def read(path: str):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError):
        return None


class Tally:
    def __init__(self) -> None:
        self.units = self.eligible = self.chars_all = self.chars_eligible = 0
        self.saved = self.folds = self.units_with_fold = self.unreadable = 0
        self.reasons: collections.Counter = collections.Counter()
        self.ms: list = []
        self.sizes: list = []

    def add(self, text: str) -> None:
        self.units += 1
        self.chars_all += len(text)
        self.sizes.append(len(text))
        t0 = time.perf_counter()
        new, st = pe.fold(text)
        self.ms.append((time.perf_counter() - t0) * 1000.0)
        self.reasons[st["reason"]] += 1
        if st["reason"] not in ("short", "too_large", "literal_marker", "parse", "error", "recursion"):
            self.eligible += 1
            self.chars_eligible += len(text)
            if st["reason"] == "ok":
                self.saved += st["chars_saved"]
                self.folds += st["folded"]
                self.units_with_fold += 1

    def report(self) -> dict:
        e = self.chars_eligible
        sizes = sorted(self.sizes)
        pct = lambda p: sizes[min(len(sizes) - 1, int(p * (len(sizes) - 1)))] if sizes else 0  # noqa: E731
        return {
            "units": self.units, "unreadable": self.unreadable, "chars_all": self.chars_all,
            "units_clearing_the_gate": sum(1 for s in self.sizes if pe.MIN_BLOCK_CHARS <= s <= pe.MAX_BLOCK_CHARS),
            "eligible_units": self.eligible, "chars_eligible": e, "chars_saved": self.saved,
            "folds": self.folds, "units_with_a_fold": self.units_with_fold,
            "yield_pct": round(100.0 * self.saved / e, 4) if e else None,
            "tokens_saved_per_million_eligible_tokens": round(1e6 * self.saved / e) if e else None,
            "units_with_a_fold_pct": round(100.0 * self.units_with_fold / self.eligible, 2) if self.eligible else None,
            "size_chars_p50_p90_max": [pct(0.5), pct(0.9), sizes[-1] if sizes else 0],
            "reasons": dict(self.reasons),
            "fold_ms_p95": round(lk.p95(self.ms), 3) if self.ms else None,
        }


def measure_py(root: str, exclude: tuple) -> dict:
    t = Tally()
    for path in walk(root, ".py", exclude):
        text = read(path)
        if text is None:
            t.unreadable += 1
            continue
        t.add(text)
    return t.report()


def measure_md(root: str, exclude: tuple) -> dict:
    t = Tally()
    for path in walk(root, ".md", exclude):
        text = read(path)
        if text is None:
            t.unreadable += 1
            continue
        lines, fences = pe.split_fences(text)
        for a, z, tag in fences:
            if tag in pe.PY_TAGS:
                t.add("".join(lines[a + 1:z]))
    return t.report()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--py", action="append", default=[], metavar="LABEL=DIR")
    ap.add_argument("--md", action="append", default=[], metavar="LABEL=DIR")
    ap.add_argument("--exclude-dir", action="append", default=[])
    ap.add_argument("--json-out")
    a = ap.parse_args()
    exclude = tuple(DEFAULT_EXCLUDE) + tuple(a.exclude_dir)
    out: dict = {"min_block_chars": pe.MIN_BLOCK_CHARS, "min_gain_chars": pe.MIN_GAIN_CHARS,
                 "python": sys.version.split()[0], "py": {}, "md_fences": {}}
    for kind, specs, fn in (("py", a.py, measure_py), ("md_fences", a.md, measure_md)):
        for spec in specs:
            label, _, root = spec.partition("=")
            if not root or not os.path.isdir(root):
                print(f"skipped {kind} {label!r}: not a directory", file=sys.stderr)
                continue
            out[kind][label] = fn(root, exclude)
    print(json.dumps(out, indent=2, sort_keys=True))
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=2, sort_keys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
