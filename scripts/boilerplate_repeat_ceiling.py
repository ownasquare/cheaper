#!/usr/bin/env python3
"""How often does a block of 80+ estimated tokens repeat more than twice in ONE request, net of its label?

This is the measurement behind the `boilerplate_extract` boundary doc
(docs/infra-savings/2026-12-21-fragment-set-boilerplate-extract.md). It builds NO layer and changes nothing: it reads
this repository's own text (docs, source, `git log -p` patches), groups K consecutive items into one pretend request,
and counts, per request, the paragraph blocks that appear 3 or more times. It prints counts and sizes only, never a
block's text. It reads no transcript and no harness history.

A block is a paragraph (text between blank lines) of at least MIN_BLOCK_TOK estimated tokens. In one request the first
copy stays literal and every later copy becomes a pointer; the first replaced copy also carries the definition and the
request carries one legend line. The label costs below are the ones `substring_hoist` (PR #54) charges, so the two
layers are compared on the same arithmetic:

    net = sum over repeated blocks of ((copies - 1) * (T - POINTER) - DEFINITION)  -  LEGEND   (one legend per request)

A request counts as a hit only if net >= MIN_NET (the spec's "skip when under 80 tokens"). The estimate is chars per
token: 3.5 reproduces `layer_kit.est_tokens` (the gateway's only estimator, deliberately high), 4.5 is the
pessimistic basis `substring_hoist` credits savings at. Every figure is an ESTIMATE; no tokenizer exists in the gateway.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from collections import Counter

POINTER, DEFINITION, LEGEND = 4, 5, 60  # tokens, as charged by substring_hoist
MIN_BLOCK_TOK, MIN_NET, MIN_COPIES = 80, 80, 3
BASES = {"est35": 3.5, "est45": 4.5}


def est(chars: int, cpt: float) -> int:
    """Same shape as layer_kit.est_tokens at cpt=3.5: int(chars / cpt) + 1."""
    return int(max(0, chars) / cpt) + 1


def blocks(text: str) -> list[str]:
    """Paragraphs: runs of text separated by a blank line. Whitespace at the ends of a block is ignored."""
    return [b.strip() for b in re.split(r"\n[ \t]*\n", text) if b.strip()]


def analyze(texts: list[str], cpt: float, *, min_net: int = MIN_NET) -> dict:
    """One request = the rewritable text pieces `texts`. Returns counts and sizes, never text."""
    seen: Counter[str] = Counter()
    for t in texts:
        for b in blocks(t):
            if est(len(b), cpt) >= MIN_BLOCK_TOK:
                seen[b] += 1
    total = sum(est(len(t), cpt) for t in texts)
    rep = {b: n for b, n in seen.items() if n >= MIN_COPIES}
    twice = sum(1 for n in seen.values() if n == 2)
    gross = net = 0
    for b, n in rep.items():
        t = est(len(b), cpt)
        gross += (n - 1) * t
        net += (n - 1) * (t - POINTER) - DEFINITION
    if rep:
        net -= LEGEND
    hit = bool(rep) and net >= min_net
    sizes = sorted(((est(len(b), cpt), n) for b, n in rep.items()), reverse=True)
    return {"tokens": total, "repeated_blocks": len(rep), "twice_only_blocks": twice, "gross": gross,
            "net": net if hit else 0, "hit": hit, "sizes": sizes[:3]}


def summarize(label: str, requests: list[list[str]], cpt: float) -> dict:
    rows = [analyze(r, cpt) for r in requests]
    tokens = sum(r["tokens"] for r in rows)
    net = sum(r["net"] for r in rows)
    best = max(rows, key=lambda r: r["net"], default=None)
    return {"population": label, "requests": len(rows), "with_repeat": sum(1 for r in rows if r["repeated_blocks"]),
            "hits": sum(1 for r in rows if r["hit"]), "twice_only": sum(r["twice_only_blocks"] for r in rows),
            "tokens": tokens, "net": net, "net_share": round(net / tokens, 5) if tokens else 0.0,
            "max_net": best["net"] if best else 0, "best_sizes_tokens_x_copies": best["sizes"] if best else []}


def windows(items: list[str], k: int) -> list[list[str]]:
    return [items[i:i + k] for i in range(0, len(items), k)] if k > 0 else [items]


def git(repo: str, *args: str, data: str | None = None) -> str:
    return subprocess.run(["git", "-C", repo, *args], input=data, capture_output=True, text=True, check=True).stdout


def read_files(repo: str, ref: str, globs: list[str]) -> list[str]:
    """Blobs at `ref` (never the working tree, so a figure is reproducible from a commit), sorted by path."""
    paths = sorted(p for p in git(repo, "ls-tree", "-r", "--name-only", ref).split("\n")
                   if p and any(fnmatch.fnmatchcase(p, g) for g in globs))
    out = []
    for p in paths:
        try:
            out.append(git(repo, "show", f"{ref}:{p}"))
        except (subprocess.CalledProcessError, UnicodeDecodeError):
            pass
    return out


def read_patches(repo: str, ref: str, n: int) -> list[str]:
    """New side of the last `n` non-merge patches up to `ref`: added lines only, one string per patch."""
    log = git(repo, "log", "-p", "--no-merges", "-U0", f"-n{n}", "--pretty=format:@@COMMIT@@", ref)
    return ["\n".join(ln[1:] for ln in c.split("\n") if ln.startswith("+") and not ln.startswith("+++"))
            for c in log.split("@@COMMIT@@") if c.strip()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--ref", default="origin/dev", help="commit to read blobs and history from")
    ap.add_argument("--patches", type=int, default=400)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    pops = {"docs/infra-savings": read_files(a.repo, a.ref, ["docs/infra-savings/*.md"]),
            "all docs": read_files(a.repo, a.ref, ["docs/*.md"]),
            "gateway+cli source": read_files(a.repo, a.ref, ["cli/assets/gateway/app/*.py", "cli/src/*.js"]),
            "git patches (new side)": read_patches(a.repo, a.ref, a.patches)}
    out = []
    for basis, cpt in BASES.items():
        for name, items in pops.items():
            for k in (1, 4, 8, len(items) or 1):
                row = summarize(f"{name} x{k}", windows(items, k), cpt)
                row.update(basis=basis, items=len(items))
                out.append(row)
    if a.json:
        print(json.dumps(out, indent=1))
    else:
        for r in out:
            print(f"{r['basis']} {r['population']:<34} items={r['items']:<4} req={r['requests']:<4} "
                  f"repeat={r['with_repeat']:<3} hit={r['hits']:<3} twice_only={r['twice_only']:<4} "
                  f"tok={r['tokens']:<9} net={r['net']:<7} share={r['net_share']:.5f} max_net={r['max_net']} "
                  f"best={r['best_sizes_tokens_x_copies']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
