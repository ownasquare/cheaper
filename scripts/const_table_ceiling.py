#!/usr/bin/env python3
"""Ceiling for a session constant table (dict-norm set, layer `const_table`).

READ-ONLY and stdlib-only. It reads blobs of one git ref, counts verbatim literals that repeat, and prints
aggregates. It never prints a literal unless `--show-top N` is given, never calls a provider and reads no prompt,
transcript or harness history: the population is this repo's own sources (docs/infra-savings step-zero doc).

WHAT IS COUNTED. A "constant" is a verbatim atom: a quoted string literal (`str`), a URL (`url`) or a path token
(`path`). The inline-dictionary form is assumed, because it is the only form that puts the definition where the model
can read it in the SAME request (a table at the front moves the cached prefix): the first use defines it, every later
use is a pointer. For a literal of t tokens seen n times:

    saving = (n - 1) * (t - ptr) - defn          ptr = 4 (pointer), defn = 5 (definition wrapper)
    window = sum of positive savings - legend    legend = 60, charged once per request, and only if the sum exceeds it

ptr, defn and legend are the fixed charges the `substring_hoist` step-zero doc publishes (an unmerged sibling,
claude/layer-substring-hoist-850bc5, read only); this script takes the numbers, not its code. Tokens are ESTIMATES:
there is no tokenizer in the tree. `CPT_LOW` 4.5 chars/token credits fewer tokens as saved (conservative);
`CPT_HIGH` 3.5 is `layer_kit.est_tokens` (deliberately high, so an upper bound).

THREE VIEWS
  total_all   every occurrence of every kind. The kinds overlap (a quoted URL is a `str`, a `url` and part of a
              `path`), so one span can be credited twice: an UPPER bound, not a figure.
  total_str   quoted literals only. Spans cannot nest, so nothing is credited twice.
  residual    what no earlier layer takes. `string_intern` (spec 1, same block, 16+ chars) takes a repeat inside one
              block, so each block keeps one copy and n becomes the number of BLOCKS that hold the literal.
              `substring_hoist` takes a whole line of 48+ chars and a directory prefix of a path, so a literal that
              fills its line is not counted in the block that has it that way, and `path` is left out entirely.
              Kinds: str and url (a url that is also a quoted literal is counted once).

WHAT IT CANNOT SAY. Every window here is code and data FILES, which reach the gateway as `tool_result` text: the zone
the model copies into its next `old_string` or path, so a rewrite there breaks an exact-match edit. The zone a rewrite
may touch (user text) is not measured. This is the ceiling of the forbidden zone, not of the permitted one.

COMMIT WINDOWS (`--commit-windows 5,15,40`). A window is K consecutive commits. `versions` counts every distinct
blob, so a file edited three times is three blocks (a re-read, `diff_context`'s ground); `latest` keeps the newest blob
per path. If a window's figure collapses from `versions` to `latest`, it was re-reads and not distinct files.

Usage: python3 scripts/const_table_ceiling.py --ref <sha> [--repo .] [--prefix cli/assets/gateway/]
                                               [--random 5,10,25,50 --samples 150 --seed 0]
                                               [--cpt 4.5,3.5] [--commit-windows 5,15,40 --commits 400]
                                               [--ptr 4 --defn 5 --legend 60 --min-n 4] [--show-top 0]
"""

from __future__ import annotations

import argparse
import collections
import io
import math
import random
import re
import subprocess
import sys
import tokenize
from typing import Iterable, NamedTuple, Optional

PTR, DEFN, LEGEND, MIN_N = 4, 5, 60, 4
CPT_LOW, CPT_HIGH = 4.5, 3.5
VIEWS = ("total_all", "total_str", "residual")
WHOLE_LINE_MIN = 48                      # substring_hoist's line unit (its step-zero doc, section 1 of its module)
CODE_EXT = (".py", ".js", ".json", ".html")

_STR = (re.compile(r'"(?:[^"\\\n]|\\.)*"'), re.compile(r"'(?:[^'\\\n]|\\.)*'"), re.compile(r"`[^`\n]*`"))
_URL = re.compile(r"https?://[^\s\"'`)\]>,;]+")
_PATH = re.compile(r"(?<![\w./-])(?:\.{0,2}/)?[\w.-]+(?:/[\w.-]+){1,}/?(?![\w./-])")


class Lit(NamedTuple):
    kind: str          # str | url | path
    raw: str           # the text exactly as the model would see it
    whole_line: bool   # the literal fills its line (ignoring a trailing comma or semicolon)


# --------------------------------------------------------------------------- arithmetic

def tok(chars: int, cpt: float) -> int:
    return max(1, math.ceil(chars / cpt))


def gain(n: int, t: int, ptr: int = PTR, defn: int = DEFN) -> int:
    """Net tokens one literal of t tokens saves when it appears n times (inline definition, n-1 pointers)."""
    return (n - 1) * (t - ptr) - defn


def break_even_n(t: int, ptr: int = PTR, defn: int = DEFN, cap: int = 100000) -> Optional[int]:
    """Smallest n at which the literal pays for itself, or None (a pointer as long as the text never pays)."""
    if t <= ptr:
        return None
    n = 2
    while gain(n, t, ptr, defn) <= 0:
        n += 1
        if n > cap:
            return None
    return n


def min_chars(n: int, cpt: float, ptr: int = PTR, defn: int = DEFN) -> int:
    """Shortest literal, in characters, that nets a positive saving at n repeats."""
    chars = 1
    while gain(n, tok(chars, cpt), ptr, defn) <= 0:
        chars += 1
    return chars


# --------------------------------------------------------------------------- extraction

def _whole(line: str, raw: str) -> bool:
    return line.strip().rstrip(",;") == raw


def literals(path: str, text: str) -> list:
    out: list = []
    lines = text.splitlines()
    py_done = False
    if path.endswith(".py"):
        try:
            for t in tokenize.generate_tokens(io.StringIO(text).readline):
                if t.type == tokenize.STRING and t.start[0] == t.end[0]:
                    out.append(Lit("str", t.string, _whole(t.line, t.string)))
            py_done = True
        except (tokenize.TokenError, IndentationError, SyntaxError):
            out = []                                   # a half-read file falls back to the regexes below
    for line in lines:
        if not py_done:
            for rx in _STR:
                out += [Lit("str", m.group(0), _whole(line, m.group(0))) for m in rx.finditer(line)]
        out += [Lit("url", m.group(0), _whole(line, m.group(0))) for m in _URL.finditer(line)]
        out += [Lit("path", m.group(0), _whole(line, m.group(0)))
                for m in _PATH.finditer(line) if m.group(0).count("/") >= 2]
    return out


# --------------------------------------------------------------------------- one window

def analyse(blocks: list, cpt: float, view: str, *, ptr: int = PTR, defn: int = DEFN, legend: int = LEGEND,
            min_n: int = MIN_N, top: int = 0) -> dict:
    """blocks: [(nchars, [Lit, ...]), ...], one entry per DISTINCT block. -> counts and net tokens for the view."""
    total = collections.Counter()
    present = collections.Counter()
    kinds: dict = {}
    for _, lits in blocks:
        seen_embedded: set = set()
        for lit in lits:
            if view == "total_str" and lit.kind != "str":
                continue
            if view == "residual" and (lit.kind == "path" or (lit.whole_line and len(lit.raw) >= WHOLE_LINE_MIN)):
                continue
            total[lit.raw] += 1
            kinds.setdefault(lit.raw, lit.kind)
            if lit.raw not in seen_embedded:
                seen_embedded.add(lit.raw)
                present[lit.raw] += 1
    counts = present if view == "residual" else total
    pos = []
    for raw, n in counts.items():
        if n < min_n:
            continue
        if view == "residual" and kinds[raw] == "url" and any(q + raw + q in counts for q in "\"'`"):
            continue                                   # the quoted form is counted as a str already
        g = gain(n, tok(len(raw), cpt), ptr, defn)
        if g > 0:
            pos.append((g, n, len(raw), kinds[raw], raw))
    gross = sum(p[0] for p in pos)
    net = gross - legend if gross > legend else 0
    window_tokens = sum(tok(n, cpt) for n, _ in blocks)
    pos.sort(reverse=True)
    return {"window_tokens": window_tokens, "candidates": sum(1 for n in counts.values() if n >= min_n),
            "net_positive": len(pos), "gross": gross, "net": net,
            "share_pct": round(100.0 * net / max(1, window_tokens), 3), "top": pos[:top]}


# --------------------------------------------------------------------------- git and report

def _git(repo: str, *args: str) -> bytes:
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, check=True).stdout


def load_blocks(repo: str, ref: str, prefix: str = "") -> dict:
    names = _git(repo, "ls-tree", "-r", "--name-only", ref).decode("utf-8", "replace").splitlines()
    blocks = {}
    for p in names:
        if p.endswith(CODE_EXT) and p.startswith(prefix):
            text = _git(repo, "show", f"{ref}:{p}").decode("utf-8", "replace")
            blocks[p] = (len(text), literals(p, text))
    return blocks


def load_commit_windows(repo: str, ref: str, k: int, limit: int = 400) -> list:
    """Windows of k consecutive non-merge commits, newest first: [{"latest": blocks, "versions": blocks}, ...].

    `versions` holds every DISTINCT blob the window touched, so a file edited three times is three blocks: a re-read
    of the same file, which is `diff_context`'s ground and not this layer's. `latest` keeps the newest blob per path
    (distinct files only). The gap between the two shows how much of a commit-window figure is re-reads."""
    raw = _git(repo, "log", "--raw", "--no-abbrev", "--no-merges", "--no-renames", "--format=%x00%H",
               "-n", str(limit), ref).decode("utf-8", "replace")
    commits = []
    for chunk in raw.split("\x00")[1:]:
        files = []
        for line in chunk.splitlines()[1:]:
            if not line.startswith(":"):
                continue
            meta, _, path = line.partition("\t")
            parts = meta.split()                       # [':100644', '100644', old blob, new blob, status]
            if parts[4][0] != "D" and path.endswith(CODE_EXT):
                files.append((path, parts[3]))
        commits.append(files)
    cache: dict = {}

    def block(path: str, blob: str):
        if blob not in cache:
            text = _git(repo, "cat-file", "blob", blob).decode("utf-8", "replace")
            cache[blob] = (len(text), literals(path, text))
        return cache[blob]

    windows = []
    for i in range(0, len(commits), k):
        latest: dict = {}
        versions: dict = {}
        for files in commits[i:i + k]:
            for path, blob in files:
                if path not in latest:                 # newest first, so the first sighting is the newest
                    latest[path] = blob
                versions.setdefault(blob, path)
        if versions:
            windows.append({"latest": [block(p, b) for p, b in latest.items()],
                            "versions": [block(p, b) for b, p in versions.items()]})
    return windows


def _pct(sorted_vals: list, q: float) -> float:
    return sorted_vals[int(q * (len(sorted_vals) - 1))] if sorted_vals else 0.0


def report(blocks: dict, args: argparse.Namespace, out=None) -> None:
    if out is None:
        out = sys.stdout                    # read at call time: a default of sys.stdout is bound at import
    kw = dict(ptr=args.ptr, defn=args.defn, legend=args.legend, min_n=args.min_n)
    paths = sorted(blocks)
    allb = [blocks[p] for p in paths]
    print(f"ref={args.ref} files={len(paths)} ptr={args.ptr} defn={args.defn} legend={args.legend} "
          f"min_n={args.min_n} prefix={args.prefix!r}", file=out)
    for view in VIEWS:
        for cpt in args.cpt:
            s = [analyse([b], cpt, view, **kw) for b in allb]
            tokens, net = sum(r["window_tokens"] for r in s), sum(r["net"] for r in s)
            print(f"{view:9s} cpt={cpt} single-file    files_with_gain={sum(1 for r in s if r['net'] > 0):>3} "
                  f"net={net:>6} of {tokens:>8} tok = {100.0 * net / max(1, tokens):.3f}%", file=out)
            pre = [blocks[p] for p in paths if p.startswith(args.prefix)]
            for label, win in ((f"under {args.prefix}", pre), ("all code files", allb)):
                r = analyse(win, cpt, view, top=args.show_top, **kw)
                print(f"{view:9s} cpt={cpt} {label:<22s} files={len(win):>3} win_tok={r['window_tokens']:>8} "
                      f"cand={r['candidates']:>5} net+={r['net_positive']:>4} net={r['net']:>6} "
                      f"share={r['share_pct']:.3f}%", file=out)
                for g, n, ln, kind, raw in r["top"]:
                    print(f"    top {kind} n={n} len={ln} gain={g} {raw[:70]!r}", file=out)
            rng = random.Random(args.seed)
            for k in args.random:
                if k > len(allb):
                    continue
                shares = sorted(analyse(rng.sample(allb, k), cpt, view, **kw)["share_pct"]
                                for _ in range(args.samples))
                print(f"{view:9s} cpt={cpt} random {k:>2} files x{args.samples}: median={_pct(shares, .5):.3f}% "
                      f"p90={_pct(shares, .9):.3f}% max={shares[-1]:.3f}% "
                      f"zero={sum(1 for x in shares if x == 0)}/{args.samples}", file=out)
    for k in args.commit_windows:
        wins = load_commit_windows(args.repo, args.ref, k, args.commits)
        for view in VIEWS:
            for cpt in args.cpt:
                for mode in ("latest", "versions"):
                    shares = sorted(analyse(w[mode], cpt, view, **kw)["share_pct"] for w in wins)
                    print(f"{view:9s} cpt={cpt} commits {k:>2} [{mode:8s}]: windows={len(shares)} "
                          f"median={_pct(shares, .5):.3f}% p90={_pct(shares, .9):.3f}% max={(shares or [0])[-1]:.3f}% "
                          f"zero={sum(1 for x in shares if x == 0)}/{len(shares)}", file=out)


def main(argv: Optional[Iterable[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--ref", required=True, help="a commit SHA: pin it, a branch name moves between runs")
    ap.add_argument("--prefix", default="cli/assets/gateway/")
    ap.add_argument("--random", default="5,10,25,50", type=lambda s: [int(x) for x in s.split(",") if x])
    ap.add_argument("--cpt", default=[CPT_LOW, CPT_HIGH], type=lambda s: [float(x) for x in s.split(",") if x],
                    help="characters per token, comma separated; 4.5 credits fewer tokens, 2.5 is token-dense text")
    ap.add_argument("--commit-windows", default=[], dest="commit_windows",
                    type=lambda s: [int(x) for x in s.split(",") if x],
                    help="also measure windows of K consecutive commits, with and without re-read versions")
    ap.add_argument("--commits", type=int, default=400, help="newest commits the commit windows may read")
    ap.add_argument("--samples", type=int, default=150)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--ptr", type=int, default=PTR)
    ap.add_argument("--defn", type=int, default=DEFN)
    ap.add_argument("--legend", type=int, default=LEGEND)
    ap.add_argument("--min-n", type=int, default=MIN_N, dest="min_n")
    ap.add_argument("--show-top", type=int, default=0, dest="show_top",
                    help="print this many top literals per window (off by default: counts only)")
    args = ap.parse_args(list(argv) if argv is not None else None)
    report(load_blocks(args.repo, args.ref), args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
