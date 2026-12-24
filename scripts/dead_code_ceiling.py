#!/usr/bin/env python3
"""Ceiling for the dead_code layer, measured on this repository's own Python files and their git history.

Each file version is treated as a whole-file `Read` listing (`N<TAB>text`, the form the layer accepts) and run
through the SAME `strip_listing` the gateway uses, so every gate (size, net-of-marker, parse) applies. Nothing
here reads a session transcript or harness history: the corpus is `git ls-files` and `git log`/`git show`.

    python3 scripts/dead_code_ceiling.py [--history-files 12] [--versions 6] [--json]

Honest limits, printed with the result: one repository, written by one team, linted; real code from other
projects has more unused imports. The numbers are a LOWER bound on tokens (4 characters per token, the marker
counted at 3) and say nothing about cache effects or about answers that turn on an omitted import.
"""

import argparse
import json
import os
import subprocess
import sys
from collections import Counter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "cli", "assets", "gateway", "app"))

import dead_code as dc  # noqa: E402


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=True, check=True).stdout


def as_listing(src):
    lines = src.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    return "\n".join(f"{i:6d}\t{ln}" for i, ln in enumerate(lines, 1))


def measure(versions):
    """versions: iterable of (label, source). Returns the totals dict."""
    t = Counter()
    reasons = Counter()
    for _label, src in versions:
        text = as_listing(src)
        t["versions"] += 1
        t["chars"] += len(text)
        if len(src) < dc.MIN_BLOCK_CHARS:
            reasons["too_small"] += 1
            continue
        t["sized"] += 1
        lines = text.split("\n")
        res = dc.strip_source("\n".join(ln.split("\t", 1)[1] if "\t" in ln else "" for ln in lines))
        t["raw_removable_chars"] += sum(len(lines[k - 1]) + 1 for a, b in res.ranges
                                        for k in range(a, b + 1) if k <= len(lines))
        t["partial_imports"] += res.partial
        t["hub"] += int(res.hub)
        got, why = dc.strip_listing(text)
        if got is None:
            reasons[why] += 1
            continue
        t["applied"] += 1
        t["imports"] += got.imports
        t["unreachable"] += got.unreachable
        t["lines"] += got.lines
        t["net_tokens"] += got.net_tokens
        t["applied_chars"] += len(text)
    out = dict(t)
    for k in ("versions", "sized", "applied", "imports", "unreachable", "lines", "net_tokens",
              "partial_imports", "hub", "raw_removable_chars", "applied_chars", "chars"):
        out.setdefault(k, 0)
    out["skips"] = dict(sorted(reasons.items()))
    out["est_tokens_total_lower_bound"] = int(t["chars"] / 4.0)
    out["net_share_of_all_tokens"] = round(t["net_tokens"] / max(1, t["chars"] / 4.0), 5)
    out["net_share_of_applied_files"] = round(t["net_tokens"] / max(1, t["applied_chars"] / 4.0), 5)
    out["applied_share_of_sized_versions"] = round(t["applied"] / max(1, t["sized"]), 4)
    return out


def head_versions():
    for path in git("ls-files", "*.py").split():
        try:
            with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
                yield path, fh.read()
        except (OSError, UnicodeDecodeError):
            continue


def history_versions(files, versions):
    counts = Counter()
    for path in git("ls-files", "*.py").split():
        counts[path] = len(git("log", "--format=%h", "--", path).split())
    for path, _n in counts.most_common(files):
        for rev in git("log", "--format=%H", "-n", str(versions), "--", path).split():
            try:
                yield f"{path}@{rev[:8]}", git("show", f"{rev}:{path}")
            except subprocess.CalledProcessError:
                continue


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--history-files", type=int, default=12)
    ap.add_argument("--versions", type=int, default=6)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    result = {"head": measure(head_versions()),
              "history": measure(history_versions(a.history_files, a.versions))}
    if a.json:
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    for name, r in result.items():
        print(f"== {name}: {r['versions']} versions, {r['sized']} over the size gate, "
              f"{r['applied']} ({r['applied_share_of_sized_versions']:.1%}) pass every gate")
        print(f"   removable before gates: {r['raw_removable_chars']} chars; applied net tokens "
              f"{r['net_tokens']} of ~{r['est_tokens_total_lower_bound']} "
              f"({r['net_share_of_all_tokens']:.3%} of all, "
              f"{r['net_share_of_applied_files']:.3%} of the files it touches)")
        print(f"   imports removed {r['imports']}, unreachable statements {r['unreachable']}, "
              f"partly-used imports left alone {r['partial_imports']}, re-export modules {r['hub']}")
        print(f"   skipped: {r['skips']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
