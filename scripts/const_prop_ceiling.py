#!/usr/bin/env python3
"""The ceiling of const_prop: what it would replace if every tracked Python file were ONE block.

Read-only. It uses the layer's own analysis (`const_prop._candidates`, `_uses`, `_site_ok`, `_risky`), so the
number cannot drift from the code. Each file is a whole block with the full scope visible, which is the best case:
the gateway sees fragments, and v1 never touches a `tool_result`. Figures use `layer_kit.est_tokens`
(chars / 3.5 + 1, deliberately high), so they are an upper bound on an estimate, not a token count.

    python3 scripts/const_prop_ceiling.py            # this repo's tracked *.py
    python3 scripts/const_prop_ceiling.py --stdlib   # also the interpreter's top-level stdlib
"""
import ast
import os
import subprocess
import sys
import sysconfig
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "cli", "assets", "gateway", "app"))
import const_prop as cp  # noqa: E402
import layer_kit as lk  # noqa: E402


def measure(paths):
    tot = Counter()
    for p in paths:
        try:
            text = open(p, encoding="utf-8").read()
            tree = ast.parse(text)
        except (OSError, SyntaxError, ValueError):
            tot["unreadable"] += 1
            continue
        tot["files"] += 1
        tot["src_tokens"] += lk.est_tokens(len(text))
        if cp._risky(tree):
            tot["risky_files"] += 1
            continue
        src = text.encode("utf-8")
        for c in cp._candidates(tree, src, cp._line_starts(src)):
            kind = "module" if isinstance(c.scope, ast.Module) else "function"
            tot[kind + ".candidates"] += 1
            if not c.pays:
                tot[kind + ".unprofitable"] += 1
                continue
            uses = [(n, p2) for n, p2 in cp._uses(c) if cp._site_ok(n, p2, c)]
            tot[kind + ".uses"] += len(uses)
            tot[kind + ".est_saved"] += len(uses) * (lk.est_tokens(len(c.name)) - lk.est_tokens(len(c.seg)))
    return tot


def show(label, tot):
    print("%s: %d files, %d est tokens of source (%d risky files skipped)"
          % (label, tot["files"], tot["src_tokens"], tot["risky_files"]))
    for kind in ("module", "function"):
        s = tot[kind + ".est_saved"]
        print("  %-8s candidates %4d, unprofitable %4d, shrinking uses %5d, est tokens saved %5d (%.4f%%)"
              % (kind, tot[kind + ".candidates"], tot[kind + ".unprofitable"], tot[kind + ".uses"], s,
                 100.0 * s / max(1, tot["src_tokens"])))


if __name__ == "__main__":
    tracked = subprocess.check_output(["git", "-C", ROOT, "ls-files", "*.py"], text=True).split()
    tracked = [os.path.join(ROOT, p) for p in tracked]
    show("repo (all tracked)", measure(tracked))
    show("repo app/ only", measure([p for p in tracked if "/app/" in p]))
    if "--stdlib" in sys.argv:
        lib = sysconfig.get_paths()["stdlib"]
        show("stdlib top-level", measure(sorted(os.path.join(lib, f) for f in os.listdir(lib) if f.endswith(".py"))))
