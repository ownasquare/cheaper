#!/usr/bin/env python3
"""Read-only ceiling for finally-block simplification (format-collapse set, layer 6).

Counts, with stdlib `ast` only, the `try` statements whose `finally` does nothing (only `pass` and bare
constants), and the net estimated tokens that removing the `finally` would save, by `layer_kit.est_tokens`
over the REAL rewritten text. It reads source, writes nothing, sends nothing and runs none of the code it reads.

    python3 scripts/finally_simplify_ceiling.py [--repo] [--history] [--stdlib] [--stdlib-tests]
                                                [--site-packages]
                                                [--ref REF] [--max-commits N] [--json] [--examples]

--repo          this repository's tracked .py files at --ref (default HEAD)
--history       every distinct .py blob any non-merge commit up to --ref added or changed (`git log --raw`,
                then `git cat-file`), each distinct finally statement counted once; this is the post-image
                of `git log -p`, so a site that was later deleted still counts
--stdlib        the running interpreter's standard library (outside this repo), tests and idlelib skipped
--stdlib-tests  the same standard library WITH its own test suite and idlelib, where `finally: pass` is often the
                thing under test
--site-packages installed third-party packages (outside this repo)

Tiers are those of `finally_simplify_core`: noop (eligible), flow, const_assign, other. The spec's 50-token
floor is applied three ways: to the whole `try` statement, to the `finally` clause alone (the literal
reading), and not at all (`saved_all`).
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
import sysconfig

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import finally_simplify_core as core  # noqa: E402
import method_extract_ceiling as mx  # noqa: E402  (its `git` helper: stdout, or None on a non-zero exit)

TIERS = ("noop", "flow", "const_assign", "other")
SKIPS = ("inline_body", "odd_indent", "irregular_indent", "multiline_string", "unlocated")
_RAW = re.compile(r"^:\d+ \d+ [0-9a-f]+ ([0-9a-f]+) [AM]\t(.+)$")
_BIG = 10_000_000  # a measurement, not a request path: no size cap beyond sanity


def new_stats() -> dict:
    return {"files": 0, "unparsed": 0, "chars": 0, "tokens": 0, "tries": 0, "finally": 0,
            "tiers": {t: 0 for t in TIERS}, "noop_with_handler": 0, "noop_no_handler": 0, "eligible": 0,
            "skipped": {s: 0 for s in SKIPS}, "ge50_stmt": 0, "ge50_clause": 0,
            "saved_all": 0, "saved_floor_stmt": 0, "saved_floor_clause": 0, "skipped_stmt_tokens": 0, "examples": []}


def add(stats: dict, path: str, text: str, seen=None) -> None:
    """Fold one file's finally sites into `stats`. `seen` dedupes identical statements across versions."""
    got = core.find_sites(text, max_chars=_BIG)
    if got is None:
        stats["unparsed"] += 1
        return
    tries, sites = got
    stats["files"] += 1
    stats["chars"] += len(text)
    stats["tokens"] += core.est_tokens(len(text))
    stats["tries"] += tries
    if seen is not None:
        fresh = [s for s in sites if s.key not in seen]
        seen.update(s.key for s in fresh)
        sites = fresh
    stats["finally"] += len(sites)
    for s in sites:
        stats["tiers"][s.tier] += 1
        if s.tier != "noop":
            continue
        stats["noop_with_handler" if s.handlers else "noop_no_handler"] += 1
        stats["ge50_stmt"] += s.stmt_tokens >= core.FLOOR_TOKENS
        stats["ge50_clause"] += s.clause_tokens >= core.FLOOR_TOKENS
        if s.skip:
            stats["skipped"][s.skip] += 1
            stats["skipped_stmt_tokens"] += s.stmt_tokens
        if len(stats["examples"]) < 12:
            stats["examples"].append({"path": path, "line": s.line, "handlers": s.handlers, "form": s.form,
                                      "skip": s.skip, "stmt_tokens": s.stmt_tokens,
                                      "clause_tokens": s.clause_tokens, "saved": s.saved})
    for s in core.chosen(sites):
        stats["eligible"] += 1
        stats["saved_all"] += s.saved
        if s.stmt_tokens >= core.FLOOR_TOKENS:
            stats["saved_floor_stmt"] += s.saved
        if s.clause_tokens >= core.FLOOR_TOKENS:
            stats["saved_floor_clause"] += s.saved


def measure_texts(items, dedupe: bool = False) -> dict:
    stats, seen = new_stats(), (set() if dedupe else None)
    for path, text in items:
        add(stats, path, text, seen)
    return stats


def read(path: str):
    try:
        with open(path, "rb") as fh:
            return fh.read().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def tree_texts(root: str, skip=("site-packages", "test", "tests", "__pycache__", "idlelib")):
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in skip]
        for f in files:
            if f.endswith(".py"):
                p = os.path.join(base, f)
                yield p, read(p) or ""


def repo_texts(repo: str, ref: str):
    listing = mx.git(repo, "ls-tree", "-r", "--name-only", ref)
    if listing is None:
        raise SystemExit("git ls-tree failed for ref " + ref)
    for p in listing.split("\n"):
        if p.endswith(".py"):
            yield p, mx.git(repo, "show", ref + ":" + p) or ""


def history_blobs(repo: str, ref: str, limit: int) -> list:
    """`[(blob sha, path)]`, one per distinct blob any non-merge commit added or modified."""
    raw = mx.git(repo, "log", "--no-merges", "--no-renames", "--raw", "--no-abbrev", "--diff-filter=AM",
                 "--format=", "-n", str(limit), ref, "--", "*.py")
    if raw is None:
        raise SystemExit("git log failed for ref " + ref)
    out, seen = [], set()
    for line in raw.split("\n"):
        m = _RAW.match(line)
        if m and m.group(1) not in seen:
            seen.add(m.group(1))
            out.append((m.group(1), m.group(2)))
    return out


def history_texts(repo: str, ref: str, limit: int):
    for sha, path in history_blobs(repo, ref, limit):
        yield path, mx.git(repo, "cat-file", "blob", sha) or ""


def render(name: str, m: dict, examples: bool = False) -> str:
    t, sk = m["tiers"], {k: v for k, v in m["skipped"].items() if v}
    share = 100.0 * m["saved_all"] / m["tokens"] if m["tokens"] else 0.0
    out = [f"{name}: {m['files']} files ({m['unparsed']} unparsed), ~{m['tokens']:,} est tokens, "
           f"{m['tries']} try statements, {m['finally']} with a finally",
           f"  finally tiers: noop {t['noop']}  flow {t['flow']}  const_assign {t['const_assign']} (not eligible)"
           f"  other {t['other']}",
           f"  noop: with handler {m['noop_with_handler']}, no handler {m['noop_no_handler']}; "
           f"rewritable {m['eligible']}; skipped {sum(m['skipped'].values())} {sk or ''}".rstrip(),
           f"  50-token floor, noop sites reaching it: whole try {m['ge50_stmt']}, finally clause alone {m['ge50_clause']}",
           f"  net est tokens saved: no floor {m['saved_all']} ({share:.5f}% of the corpus), floor on the try "
           f"{m['saved_floor_stmt']}, floor on the clause {m['saved_floor_clause']}; the {sum(m['skipped'].values())} "
           f"skipped sites hold {m['skipped_stmt_tokens']} tokens in all, the most they could ever save"]
    if examples:
        out += ["  noop site: " + json.dumps(e, sort_keys=True) for e in m["examples"]]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", action="store_true")
    ap.add_argument("--history", action="store_true")
    ap.add_argument("--stdlib", action="store_true")
    ap.add_argument("--stdlib-tests", action="store_true", help="the stdlib including its tests and idlelib")
    ap.add_argument("--site-packages", action="store_true")
    ap.add_argument("--ref", default="HEAD", help="git ref for --repo and --history")
    ap.add_argument("--max-commits", type=int, default=100000)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--examples", action="store_true", help="print the noop sites found (up to 12 per corpus)")
    a = ap.parse_args(argv)
    if not (a.repo or a.history or a.stdlib or a.stdlib_tests or a.site_packages):
        a.repo = True
    top = (mx.git(HERE, "rev-parse", "--show-toplevel") or "").strip()
    sha = (mx.git(top, "rev-parse", a.ref) or "").strip() if top else ""
    result = {"ref": a.ref, "sha": sha, "python": sys.version.split()[0]}
    if a.repo:
        result["repo"] = measure_texts(repo_texts(top, a.ref))
    if a.history:
        result["history"] = measure_texts(history_texts(top, a.ref, a.max_commits), dedupe=True)
    if a.stdlib:
        result["stdlib"] = measure_texts(tree_texts(sysconfig.get_paths()["stdlib"]))
    if a.stdlib_tests:
        result["stdlib+tests"] = measure_texts(tree_texts(sysconfig.get_paths()["stdlib"], skip=("site-packages", "__pycache__")))
    if a.site_packages:
        result["site-packages"] = measure_texts(tree_texts(sysconfig.get_paths()["purelib"], skip=("__pycache__",)))
    if a.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(f"ref {a.ref} = {sha[:12]}, python {result['python']}")
        for name in ("repo", "history", "stdlib", "stdlib+tests", "site-packages"):
            if name in result:
                print(render(name, result[name], a.examples))
    return 0


if __name__ == "__main__":
    sys.exit(main())
