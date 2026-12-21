#!/usr/bin/env python3
"""How many tokens could class-method extraction save?  (`method_extract`, split-collapse set layer 2)

A measurement, not a layer. It reads this repository's own Python at one git ref (`git ls-tree`, `git show`) and its
own history (`git log --name-only`, `git show -U0` for the added line ranges). It never reads a session transcript
or harness history, makes no network call and writes nothing but an optional `--json` file. The tiers, the cost of
a short application and the break-even arithmetic are in `method_extract_core.py`.

WINDOWS (one window is a guess at what a single request could hold; none is a traffic measurement)
  file    one file's methods: the smallest plausible request.
  commit  the post-image of every `.py` file one commit touched (two or more files). Windows share files with the
          current tree and with each other, so they are correlated, not independent samples.
  dir     every `.py` file of one directory (two or more files).
  repo    every `.py` file at the ref: an UPPER BOUND, never one request.
  added   only methods that overlap a line a commit added (`git show -U0`): copy-paste at authoring time.

Run:  python3 scripts/method_extract_ceiling.py --repo <GIT-DIR> --ref origin/dev [--max-commits 400] [--json OUT]
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import method_extract_core as core  # noqa: E402

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.M)


def git(repo: str, *args: str):
    """Stdout of one git call, or None when git exits non-zero (a path absent at that commit, say)."""
    p = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.stdout if p.returncode == 0 else None


def added_ranges(diff: str) -> list:
    """`(first, last)` new-side line numbers of every added run in a `-U0` diff; a pure deletion adds none."""
    out = []
    for m in _HUNK.finditer(diff):
        n = int(m.group(2)) if m.group(2) is not None else 1
        if n > 0:
            out.append((int(m.group(1)), int(m.group(1)) + n - 1))
    return out


def overlapping(methods: list, ranges: list) -> list:
    return [m for m in methods if any(a <= m.end and m.start <= b for a, b in ranges)]


def commit_files(repo: str, ref: str, limit: int) -> list:
    """`[(sha, [paths])]` for the newest `limit` non-merge commits, added or modified `.py` paths only."""
    raw = git(repo, "log", "--no-merges", "--name-only", "--diff-filter=AM", "--format=%x00%H", "-n", str(limit), ref)
    if raw is None:
        raise SystemExit("git log failed for ref " + ref)
    out = []
    for chunk in raw.split("\x00")[1:]:
        lines = [x for x in chunk.split("\n") if x]
        paths = [p for p in lines[1:] if p.endswith(".py")]
        if paths:
            out.append((lines[0], paths))
    return out


class Corpus:
    """Parsed methods per (ref, path), cached, with the denominators every claim needs."""

    def __init__(self, repo: str) -> None:
        self.repo, self.cache = repo, {}
        self.stats = collections.Counter()

    def at(self, ref: str, path: str):
        key = (ref, path)
        if key not in self.cache:
            src = git(self.repo, "show", ref + ":" + path)
            self.cache[key] = None if src is None else (core.extract_methods(src, path), len(src))
        return self.cache[key]


def window(corpus: Corpus, refs_paths: list, count: bool = False):
    """`(methods, chars, files)` for a list of `(ref, path)`; paths absent at their ref are skipped."""
    methods, chars, files = [], 0, 0
    for ref, path in refs_paths:
        got = corpus.at(ref, path)
        if got is None:
            continue
        (ms, st), n = got
        methods += ms
        chars += n
        files += 1
        if count:
            corpus.stats.update({k: v for k, v in st.items() if k != "class_names"})
    return methods, chars, files


def evaluate(wins: list, skip_copies: bool = False) -> list:
    """Rows per (tier, nmin, cost) over `[(methods, chars)]`. `share` is net tokens over window tokens, summed.
    `skip_copies` drops file-copy groups (the same file at two paths), leaving class-method duplication proper."""
    rows = []
    for tier in core.TIERS:
        for nmin in (2, 3):
            gs = [core.group(ms, tier, nmin, skip_copies) for ms, _ in wins]
            for cost in core.COSTS:
                nets = [core.window_net(g, tier, cost) if g else 0 for g in gs]
                toks = [core.tokens(c, cost) for _, c in wins]
                share = [n / t if t else 0.0 for n, t in zip(nets, toks)]
                rows.append({"tier": tier, "nmin": nmin, "cost": cost.name, "skip_copies": skip_copies,
                             "windows": len(wins),
                             "with_group": sum(1 for g in gs if g), "net_positive": sum(1 for n in nets if n > 0),
                             "net_tokens": sum(nets), "window_tokens": sum(toks),
                             "share": (sum(nets) / sum(toks)) if sum(toks) else 0.0,
                             "best_net": max(nets, default=0), "best_share": max(share, default=0.0)})
    return rows


def categories(methods: list, tier: str, nmin: int, defined: set) -> dict:
    """Groups, member tokens after the first, and how many of those members are by their own text a paragraph
    unit of `substring_hoist`, by `core.classify`, at the hoist ratio. `defined` is every class name."""
    out = collections.defaultdict(lambda: [0, 0, 0])
    for g in core.group(methods, tier, nmin):
        c = out[core.classify(g, defined)]
        c[0] += 1
        c[1] += sum(core.tokens(len(m.text), core.HOIST) for m in g[1:])
        c[2] += sum(1 for m in g[1:] if core.hoist_paragraph(m))
    return {k: {"groups": v[0], "member_tokens": v[1], "hoist_paragraph_members": v[2]}
            for k, v in sorted(out.items())}


def run(repo: str, ref: str, max_commits: int) -> dict:
    corpus = Corpus(repo)
    listing = git(repo, "ls-tree", "-r", "--name-only", ref)
    if listing is None:
        raise SystemExit("git ls-tree failed for ref " + ref)
    files = sorted(p for p in listing.splitlines() if p.endswith(".py"))
    allm, allc, _ = window(corpus, [(ref, p) for p in files], count=True)
    defined = {n for p in files if corpus.at(ref, p) for n in corpus.at(ref, p)[0][1]["class_names"]}
    wins = {"file": [], "commit": [], "dir": [], "repo": [(allm, allc)], "added": []}
    for p in files:
        ms, c, _ = window(corpus, [(ref, p)])
        wins["file"].append((ms, c))
    bydir = collections.defaultdict(list)
    for p in files:
        bydir[os.path.dirname(p)].append((ref, p))
    wins["dir"] = [window(corpus, v)[:2] for v in bydir.values() if len(v) >= 2]
    for sha, paths in commit_files(repo, ref, max_commits):
        ms, c, n = window(corpus, [(sha, p) for p in sorted(paths)])
        if n >= 2:
            wins["commit"].append((ms, c))
        add = []
        for p in paths:
            got, diff = corpus.at(sha, p), git(repo, "show", "--format=", "-U0", sha, "--", p)
            if got is not None and diff:
                add += overlapping(got[0][0], added_ranges(diff))
        wins["added"].append((add, c))      # denominator: the touched files' post-images, as for `commit`
    return summarise(ref, len(files), dict(corpus.stats), wins, allm, defined)


def summarise(label: str, nfiles: int, stats: dict, wins: dict, allm: list, defined: set) -> dict:
    return {"ref": label, "files": nfiles, "stats": stats, "windows": {k: len(v) for k, v in wins.items()},
            "rows": {k: evaluate(v) for k, v in wins.items()},
            "rows_no_file_copy": {k: evaluate(v, True) for k, v in wins.items()},
            "repo_categories": {str(n): {t: categories(allm, t, n, defined) for t in core.TIERS} for n in (2, 3)}}


def run_tree(root: str, skip: tuple = ()) -> dict:
    """The same measurement over a directory of `.py` files on disk (no history): file, dir and tree windows.
    Used as a sensitivity check on a class-heavy corpus (the Python standard library), never as this repo's."""
    parsed, stats, defined = [], collections.Counter(), set()
    for dp, dn, fn in os.walk(root):
        dn[:] = sorted(d for d in dn if d not in skip and d != "__pycache__")
        for f in sorted(x for x in fn if x.endswith(".py")):
            path = os.path.join(dp, f)
            with open(path, encoding="utf-8", errors="replace") as fh:
                src = fh.read()
            ms, st = core.extract_methods(src, os.path.relpath(path, root))
            stats.update({k: v for k, v in st.items() if k != "class_names"})
            defined.update(st["class_names"])
            parsed.append((os.path.dirname(path), ms, len(src)))
    bydir = collections.defaultdict(list)
    for d, ms, n in parsed:
        bydir[d].append((ms, n))
    allm = [m for _, ms, _ in parsed for m in ms]
    wins = {"file": [(ms, n) for _, ms, n in parsed],
            "dir": [([m for ms, _ in v for m in ms], sum(n for _, n in v)) for v in bydir.values() if len(v) >= 2],
            "repo": [(allm, sum(n for _, _, n in parsed))]}
    return summarise(root, len(parsed), dict(stats), wins, allm, defined)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", help="a git directory; with --ref and --max-commits")
    ap.add_argument("--ref", default="origin/dev")
    ap.add_argument("--max-commits", type=int, default=400)
    ap.add_argument("--tree", help="instead of a repo: a directory of .py files (file, dir and tree windows only)")
    ap.add_argument("--skip-dir", action="append", default=[], help="a directory name to skip under --tree")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    if bool(a.repo) == bool(a.tree):
        ap.error("give exactly one of --repo and --tree")
    res = run_tree(a.tree, tuple(a.skip_dir)) if a.tree else run(a.repo, a.ref, a.max_commits)
    print("ref %s  files %d  stats %s" % (res["ref"], res["files"], res["stats"]))
    print("windows", res["windows"])
    print("net tokens over all windows of a kind (windows with a group / windows); H = hoist constants, O = optimistic")
    for key, label in (("rows", "all     "), ("rows_no_file_copy", "no-copy ")):
        for kind, rows in res[key].items():
            for tier in core.TIERS:
                cells = []
                for nmin, cname in ((3, "hoist_constants"), (3, "optimistic"), (2, "hoist_constants"), (2, "optimistic")):
                    r = next(x for x in rows if x["tier"] == tier and x["nmin"] == nmin and x["cost"] == cname)
                    cells.append("%s%d %5d (%d/%d) %.3f%%" % (cname[0].upper(), nmin, r["net_tokens"], r["with_group"],
                                                              r["windows"], 100 * r["share"]))
                print("%s %-7s %-9s %s" % (label, kind, tier, " | ".join(cells)))
    print("repo categories (n>=2 and n>=3):", json.dumps(res["repo_categories"]))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1, sort_keys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
