#!/usr/bin/env python3
"""Measure the ceiling of the `regex_simplify` layer on a body of Python source.

WHY THIS EXISTS
---------------
A regex rewrite saves a few characters per pattern, so before anything is wired the only honest
question is how many tokens sit in regex literals at all and how many of those the proof gate
accepts a shorter form for. This script answers both on source you point it at, and prints COUNTS
ONLY: no pattern, no file name, no line of code ever reaches its output.

WHAT IT COUNTS (per run)
  files, chars                 the sources read, and their size
  literals, literal_chars      patterns written as a string literal in a `re.*` call, and their size
  literals_ge20                those at least 20 characters long (the spec's floor)
  edits, saved_chars           patterns the parse-tree gate shortened, and the characters removed
  saved_pct_of_chars           saved_chars over all source characters (the ceiling if every input
                               token were Python of this kind)
  saved_pct_of_regex_chars     saved_chars over literal_chars
  est_tokens_saved             saved_chars / 3.5, rounded down (the layer's own estimate)
  proposed / accepted / refused  per rule: what the lexer proposed, what the gate kept, what it refused
  skipped                      why a literal was left alone

SOURCES
  --root PATH          the `*.py` files git tracks in the checkout at PATH (default: the working tree)
  --history REF        every distinct `*.py` blob reachable from REF (git rev-list --objects)
  --dir PATH           every `*.py` under a directory (a corpus such as a stdlib; skips `test` and
                       `site-packages`)

It reads source files and git objects only. It never reads a transcript, a log or a harness
history, and it writes nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections import Counter
from typing import Iterable, Iterator, Tuple

_APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli", "assets", "gateway", "app")
sys.path.insert(0, _APP)

import regex_simplify as rs  # noqa: E402

Source = Tuple[str, str]


def measure(sources: Iterable[Source]) -> dict:
    """Counts for a stream of `(name, text)`. `name` is used only to skip nothing: it is never
    printed or kept."""
    files = chars = lit = edits = saved = 0
    stats: Counter = Counter()
    skipped: Counter = Counter()
    rules: Counter = Counter()
    for _name, text in sources:
        if not isinstance(text, str):
            continue
        files += 1
        chars += len(text)
        r = rs.simplify_source(text, max_chars=10 ** 9, stats=stats)
        lit += r.literals
        edits += len(r.edits)
        saved += r.saved_chars
        for e in r.edits:
            rules.update(e.rules)
        for k, v in r.skipped:
            skipped[k] += v
    lit_chars = stats.pop("literal_chars", 0)
    ge20 = stats.pop("literals_ge20", 0)
    read = stats.pop("literals_read", 0)
    return {
        "files": files, "chars": chars,
        "literals_seen": lit, "literals_read": read, "literal_chars": lit_chars, "literals_ge20": ge20,
        "literal_pct_of_chars": round(100.0 * lit_chars / chars, 6) if chars else 0.0,
        "edits": edits, "saved_chars": saved,
        "saved_pct_of_chars": round(100.0 * saved / chars, 6) if chars else 0.0,
        "saved_pct_of_regex_chars": round(100.0 * saved / lit_chars, 4) if lit_chars else 0.0,
        "est_tokens_saved": int(saved / 3.5),
        "rules_accepted": dict(sorted(rules.items())),
        "gate": dict(sorted(stats.items())),
        "skipped": dict(sorted(skipped.items())),
    }


def tracked_sources(root: str) -> Iterator[Source]:
    out = subprocess.run(["git", "-C", root, "ls-files", "*.py"], capture_output=True, text=True, check=True)
    for rel in out.stdout.split("\n"):
        if not rel:
            continue
        try:
            with open(os.path.join(root, rel), encoding="utf-8") as fh:
                yield rel, fh.read()
        except (OSError, UnicodeDecodeError):
            continue


def history_sources(root: str, ref: str) -> Iterator[Source]:
    """Every distinct `*.py` blob reachable from `ref`."""
    lst = subprocess.run(["git", "-C", root, "rev-list", "--objects", ref], capture_output=True,
                         text=True, check=True).stdout
    shas = []
    for line in lst.split("\n"):
        sha, _, path = line.partition(" ")
        if path.endswith(".py"):
            shas.append(sha)
    if not shas:
        return
    proc = subprocess.run(["git", "-C", root, "cat-file", "--batch"], input=("\n".join(shas) + "\n").encode(),
                          capture_output=True, check=True)
    data, pos = proc.stdout, 0
    while pos < len(data):
        nl = data.index(b"\n", pos)
        head = data[pos:nl].split()
        if len(head) < 3 or head[1] != b"blob":
            pos = nl + 1
            continue
        size = int(head[2])
        body = data[nl + 1:nl + 1 + size]
        pos = nl + 1 + size + 1
        try:
            yield head[0].decode(), body.decode("utf-8")
        except UnicodeDecodeError:
            continue


def dir_sources(path: str) -> Iterator[Source]:
    for dp, dn, fn in os.walk(path):
        parts = set(dp.split(os.sep))
        if "site-packages" in parts or "test" in parts or "tests" in parts:
            dn[:] = []
            continue
        for f in sorted(fn):
            if f.endswith(".py"):
                fp = os.path.join(dp, f)
                try:
                    with open(fp, encoding="utf-8") as fh:
                        yield f, fh.read()
                except (OSError, UnicodeDecodeError):
                    continue


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=None, help="git checkout whose tracked *.py files are read")
    ap.add_argument("--history", default=None, metavar="REF", help="all distinct *.py blobs reachable from REF")
    ap.add_argument("--dir", default=None, help="a directory of Python source (a corpus)")
    a = ap.parse_args(argv)
    if a.dir:
        src = dir_sources(a.dir)
    elif a.history:
        src = history_sources(a.root or ".", a.history)
    else:
        src = tracked_sources(a.root or ".")
    print(json.dumps(measure(src), sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
