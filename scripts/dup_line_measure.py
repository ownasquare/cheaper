#!/usr/bin/env python3
"""Step-zero measurement for the `dup_line` layer: how much of which block type is a run of
identical consecutive lines?

Reads ONLY this repository's own tracked files, `git log -p`, tracebacks generated here, and
files the caller names with `--file LABEL=PATH`. It never reads a transcript, a harness history
or `~/.cheaper`. Token figures are a proxy (chars / 3.5, the `layer_kit.est_tokens` rate) and
are printed as such; they are not a tokenizer count.

The counter below is deliberately independent of `app/dup_line.py` (it uses itertools.groupby):
it is the oracle `tests/test_dup_line.py` checks `find_runs` against.

    python3 scripts/dup_line_measure.py [--root .] [--file LABEL=PATH ...] [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from itertools import groupby

MIN_RUN, MIN_LEN = 3, 10
CHARS_PER_TOKEN = 3.5
_NUM = re.compile(r"^\s*\d+(?:→|\t)(.*)$")
_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})\s*([\w+.-]*)")


def marker(n_more: int) -> str:
    return f"[previous line repeated {n_more} more times]"


def runs(lines, key=lambda s: s, min_len=MIN_LEN, min_run=MIN_RUN, transparent=False):
    """[(start, count, content)] by groupby. `transparent` drops short lines first, which
    would let a short line sit inside a run: the rejected reading, kept to count what it adds."""
    items = list(enumerate(lines))
    if transparent:
        items = [t for t in items if len(key(t[1]).strip()) >= min_len]
    out = []
    for k, g in groupby(items, key=lambda t: key(t[1])):
        grp = list(g)
        if len(grp) >= min_run and len(k.strip()) >= min_len:
            out.append((grp[0][0], len(grp), k))
    return out


def net_chars(count: int, content: str) -> int:
    """Characters a collapse of one run removes, net of its marker line (each with one newline)."""
    return (count - 1) * (len(content) + 1) - (len(marker(count - 1)) + 1)


def strip_number(line: str) -> str:
    m = _NUM.match(line)
    return m.group(1) if m else line


def numbered(text: str) -> str:
    return "\n".join(f"{i + 1:>6}→{ln}" for i, ln in enumerate(text.split("\n")))


def fences(md: str):
    """[(label, text)] for prose ('prose') and every fenced block (its info word, or 'none')."""
    out, cur, label, mark = [], [], "prose", None
    for ln in md.split("\n"):
        m = _FENCE.match(ln)
        if mark is None and m:
            out.append((label, "\n".join(cur)))
            cur, label, mark = [], (m.group(2).lower() or "none"), m.group(1)
        elif mark is not None and m and m.group(1)[0] == mark[0] and len(m.group(1)) >= len(mark) \
                and not m.group(2):
            out.append((label, "\n".join(cur)))
            cur, label, mark = [], "prose", None
        else:
            cur.append(ln)
    out.append((label, "\n".join(cur)))
    return out


class Bucket:
    def __init__(self):
        self.blocks = self.lines = self.chars = 0
        self.runs = self.pos_runs = self.run_lines = self.removed = 0
        self.nonmin = self.transparent = 0
        self.longest, self.examples = 0, {}

    def add(self, text: str, key=lambda s: s):
        lines = text.split("\n")
        self.blocks += 1
        self.lines += len(lines)
        self.chars += len(text)
        rs = runs(lines, key)
        self.nonmin += len(runs(lines, key, min_len=1))
        self.transparent += len(runs(lines, key, transparent=True))
        for _, n, content in rs:
            self.runs += 1
            self.run_lines += n
            self.longest = max(self.longest, n)
            net = net_chars(n, content)
            if net > 0:
                self.pos_runs += 1
                self.removed += net
            self.examples[content.strip()[:40]] = n

    def row(self, label: str) -> dict:
        total_tok = self.chars / CHARS_PER_TOKEN
        saved_tok = self.removed / CHARS_PER_TOKEN
        return {"type": label, "blocks": self.blocks, "lines": self.lines, "chars": self.chars,
                "runs": self.runs, "runs_net_positive": self.pos_runs, "run_lines": self.run_lines,
                "longest_run": self.longest, "runs_without_10_char_floor": self.nonmin,
                "runs_if_short_lines_were_transparent": self.transparent,
                "net_tokens_proxy": round(saved_tok, 1),
                "share_of_type_pct": round(100 * saved_tok / total_tok, 4) if total_tok else 0.0,
                "top_repeated": sorted(self.examples, key=self.examples.get, reverse=True)[:3]}


def sh(*cmd, cwd=None) -> str:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace").stdout


def collect(root: str, extra: list) -> dict:
    B: dict = {}
    bucket = lambda k: B.setdefault(k, Bucket())  # noqa: E731
    for rel in sh("git", "ls-files", "-z", cwd=root).split("\0"):
        if not rel or rel.rsplit(".", 1)[-1].lower() in ("png", "jpg", "gif", "ico", "pdf"):
            continue
        try:
            text = open(f"{root}/{rel}", encoding="utf-8").read()
        except (OSError, UnicodeDecodeError):
            continue
        ext = rel.rsplit(".", 1)[-1] if "." in rel.rsplit("/", 1)[-1] else "noext"
        if ext == "md":
            for label, seg in fences(text):
                bucket("md prose" if label == "prose" else f"md fence:{label}").add(seg)
            continue
        bucket(f"source:{ext}").add(text)
        if ext in ("py", "js"):
            n = numbered(text)
            bucket("read-format (numbers kept)").add(n)
            bucket("read-format (numbers stripped)").add(n, key=strip_number)
    bucket("git log -p (diff output)").add(sh("git", "log", "-p", "--no-merges", "-n", "150", cwd=root))
    for label, cmd in (("traceback:python recursion", ["python3", "-c", "def f(): f()\nf()"]),
                       ("traceback:node recursion", ["node", "-e", "function f(){f()};f()"])):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
            bucket(label).add(r.stderr)
            if "node" in label:     # the same known-positive, in Read format: what the prefix does
                bucket("control: node trace, read-format numbers kept").add(numbered(r.stderr))
                bucket("control: node trace, read-format numbers stripped").add(
                    numbered(r.stderr), key=strip_number)
        except OSError:
            pass
    for spec in extra:
        label, _, path = spec.partition("=")
        bucket(f"file:{label}").add(open(path, encoding="utf-8", errors="replace").read())
    return B


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=".")
    ap.add_argument("--file", action="append", default=[], metavar="LABEL=PATH")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = [b.row(k) for k, b in sorted(collect(a.root, a.file).items())]
    if a.json:
        json.dump(rows, sys.stdout, indent=1)
        return 0
    print("| block type | blocks | chars | runs >=3 (>=10ch) | net-positive | longest | net tokens (proxy) | share % |")
    print("|---|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['type']} | {r['blocks']} | {r['chars']} | {r['runs']} | {r['runs_net_positive']} | "
              f"{r['longest_run']} | {r['net_tokens_proxy']} | {r['share_of_type_pct']} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
