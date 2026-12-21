#!/usr/bin/env python3
"""Census of Python set literals: how many hold a duplicate, and what removing it would save.

    python3 scripts/set_norm_census.py [--ref origin/dev] [--no-history] [--stdlib] [--site-packages]
                                       [--roundtrip] [--min-elements N] [--json]

Reads this repository's own Python (the tree at --ref, then every committed version of every .py file in
every ref of this clone) and, with --stdlib, the interpreter's standard library (site-packages excluded) as a
second, public corpus; --site-packages reads this machine's installed packages, which differ per machine.
--roundtrip plants a second copy of the first element in every real set literal of the tree at --ref, runs the
library, and requires the original text back byte for byte (exit 1 on any failure).
Counts, sizes and hashes only: no source text is printed or stored. A literal that repeats across file
versions is counted once (by the hash of its AST). Sizes are UTF-8 bytes; tokens are bytes / 3.5, an
estimate with no tokenizer behind it.
"""
from __future__ import annotations

import argparse
import ast
import collections
import json
import os
import subprocess
import sys
import sysconfig

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))
import set_norm as sn  # noqa: E402


def git(*args: str, data: bytes = b"") -> bytes:
    return subprocess.run(["git", *args], input=data, capture_output=True, check=True).stdout


def blobs(shas: list):
    """(sha, text) for each blob, through one `git cat-file --batch`."""
    out = git("cat-file", "--batch", data=("\n".join(shas) + "\n").encode())
    i = 0
    while i < len(out):
        j = out.index(b"\n", i)
        head = out[i:j].split()
        if len(head) < 3 or head[1] != b"blob":
            i = j + 1
            continue
        size = int(head[2])
        yield head[0].decode(), out[j + 1:j + 1 + size].decode("utf-8", "replace")
        i = j + 1 + size + 1


def tree_py(ref: str) -> list:
    rows = git("ls-tree", "-r", ref).decode().splitlines()
    return sorted({r.split()[2] for r in rows if r.split("\t", 1)[1].endswith(".py")})


def history_py() -> list:
    rows = git("rev-list", "--objects", "--all").decode().splitlines()
    return sorted({r.split(" ", 1)[0] for r in rows if " " in r and r.rstrip().endswith(".py")})


def dir_py(root: str, skip: tuple = ()):
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in skip]
        for n in names:
            if n.endswith(".py"):
                try:
                    with open(os.path.join(base, n), encoding="utf-8", errors="replace") as fh:
                        yield n, fh.read()
                except OSError:
                    continue


def bucket(n: int) -> str:
    return str(n) if n < 5 else ("5-9" if n < 10 else ("10-19" if n < 20 else "20+"))


def value_equal(text: str) -> int:
    """Sets of 5+ literal elements holding two that are equal as values but not as text (1 and 1.0)."""
    try:
        tree = ast.parse(text)
    except Exception:
        return 0
    hits = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Set) and len(node.elts) >= sn.MIN_ELEMENTS:
            consts = [e for e in node.elts if isinstance(e, ast.Constant)]
            if len({c.value for c in consts}) < len({ast.dump(c) for c in consts}):
                hits += 1
    return hits


def measure(items, min_elements: int) -> dict:
    m, seen, sizes, dup_sizes = collections.Counter(), set(), collections.Counter(), collections.Counter()
    for _name, text in items:
        m["files"] += 1
        m["bytes"] += len(text.encode("utf-8", "replace"))
        if "{" not in text:
            continue
        try:
            infos = sn.inspect_source(text, min_elements)
        except Exception:
            m["unparsed"] += 1
            continue
        m["value_equal_text_different"] += value_equal(text)
        for i in infos:
            m["set_occurrences"] += 1
            if i.key in seen:
                continue
            seen.add(i.key)
            m["sets_unique"] += 1
            sizes[bucket(i.n)] += 1
            if i.dups:
                dup_sizes[bucket(i.n)] += 1
            if i.n < min_elements:
                continue
            m["unique_eligible"] += 1
            m["eligible_set_bytes"] += i.bytes
            m["unique_eligible_any_identical_pair"] += 1 if (i.dups or i.dups_other) else 0
            m["unique_eligible_removable"] += 1 if i.dups else 0
            m["dups_const"] += i.dups_const
            m["dups_ref"] += i.dups_ref
            m["dups_never_removed"] += i.dups_other
            if i.skip:
                m["skipped_" + i.skip] += 1
            elif i.edits:
                m["sets_edited"] += 1
                m["dups_removed"] += len(i.edits)
                m["bytes_removed"] += sum(b - a for a, b in i.edits)
    m["est_tokens_removed"] = sn.est_tokens_saved(m["bytes_removed"])
    out = dict(m)
    out["set_size_histogram"] = dict(sizes)
    out["sets_holding_a_removable_duplicate_by_size"] = dict(dup_sizes)
    out["share_of_bytes_removed"] = (m["bytes_removed"] / m["bytes"]) if m["bytes"] else 0.0
    out["share_of_bytes_in_eligible_sets"] = (m["eligible_set_bytes"] / m["bytes"]) if m["bytes"] else 0.0
    return out


def roundtrip(items, min_elements: int) -> dict:
    m = collections.Counter()
    for _name, src in items:
        if "{" not in src or len(src) > sn.MAX_SOURCE_CHARS:
            m["files_skipped"] += 1
            continue
        try:
            tree = ast.parse(src)
        except Exception:
            m["unparsed"] += 1
            continue
        data = src.encode("utf-8")
        starts = sn._starts(data)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Set) or len(node.elts) < min_elements:
                continue
            m["sets"] += 1
            first, last = node.elts[0], node.elts[-1]
            a = sn._off(starts, first.lineno, first.col_offset)
            b = sn._off(starts, first.end_lineno, first.end_col_offset)
            end = sn._off(starts, last.end_lineno, last.end_col_offset)
            if (sn._inspect(node, data, starts, min_elements).dups or sn.elt_class(first) != "const"
                    or data[end:].lstrip(b" \t\r\n")[:1] not in (b",", b"}")):
                m["not_plantable"] += 1
                continue
            r = sn.dedupe_source((data[:end] + b", " + data[a:b] + data[end:]).decode("utf-8"), min_elements)
            if r.skipped.get("comment") or r.skipped.get("gap"):
                m["skipped_by_design"] += 1
                continue
            m["planted"] += 1
            m["restored" if r.text == src else "FAILED"] += 1
    return dict(m)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="origin/dev")
    ap.add_argument("--no-history", action="store_true")
    ap.add_argument("--stdlib", action="store_true")
    ap.add_argument("--site-packages", action="store_true")
    ap.add_argument("--roundtrip", action="store_true")
    ap.add_argument("--min-elements", type=int, default=sn.MIN_ELEMENTS)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    res = {"min_elements": a.min_elements, "ref": a.ref}
    res["tree"] = measure(blobs(tree_py(a.ref)), a.min_elements)
    if not a.no_history:
        res["history"] = measure(blobs(history_py()), a.min_elements)
    if a.stdlib:
        res["stdlib"] = measure(dir_py(sysconfig.get_paths()["stdlib"], skip=("site-packages",)), a.min_elements)
    if a.site_packages:
        res["site_packages"] = measure(dir_py(sysconfig.get_paths()["purelib"]), a.min_elements)
    if a.roundtrip:
        res["roundtrip"] = roundtrip(blobs(tree_py(a.ref)), a.min_elements)
    print(json.dumps(res, indent=None if a.json else 2, sort_keys=True))
    return 1 if res.get("roundtrip", {}).get("FAILED") else 0


if __name__ == "__main__":
    raise SystemExit(main())
