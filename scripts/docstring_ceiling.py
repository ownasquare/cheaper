#!/usr/bin/env python3
"""Ceiling for the docstring_compress layer on a PROXY corpus: this repository's own Python.

READ-ONLY. It reads source files and prints counts. It never reads a transcript, an event store
or a prompt, and it never writes. The corpus is atypical (this repo documents heavily), so the
numbers are an upper bound on documentation share and say nothing about real traffic: how much
of what the gateway forwards is Python read from disk is NOT measured here (see the doc).

For each group of files and each protect-list configuration it reports, with nothing in the
conversation window (so nothing is "recently referenced", the best case for compression):
  files, docstrings, source chars, docstring chars, chars the layer would remove, and the share
  of source chars that is. It also splits docstring chars by outcome and by the protect rule that
  fired, so the owner can see what each rule costs.

    python3 scripts/docstring_ceiling.py [--root PATH] [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "cli" / "assets" / "gateway" / "app"))
import docstring_compress as dc  # noqa: E402

GROUPS = {"gateway app": "cli/assets/gateway/app/*.py", "gateway tests": "cli/assets/gateway/tests/*.py",
          "scripts": "scripts/*.py"}
_RULES = dict(dc.PROTECT_RULES)
CONFIGS = {
    "shipped (all rules)": dc.PROTECT_RULES,
    "without error and directive": tuple((n, r) for n, r in dc.PROTECT_RULES if n not in ("error", "directive")),
    "structural only": tuple((n, _RULES[n]) for n in ("section", "numpy_section", "field", "doctest", "url", "keep")),
}


def measure(files, rules):
    n_docs = src = doc = removed = over = over_chars = 0
    outcome, chars, by_rule, sole = Counter(), Counter(), Counter(), Counter()
    for p in files:
        text = p.read_text(encoding="utf-8", errors="replace")
        r = dc.compress_text(text, frozenset(), p.stem + "_not_in_any_window", rules)
        src += len(text)
        if r.skip == "size" and len(text) > dc.MAX_BLOCK_CHARS:
            over, over_chars = over + 1, over_chars + len(text)
        for o, _q, c in r.outcomes:
            n_docs += 1
            doc += c
            key = o.split(":")[0]
            outcome[key] += 1
            chars[key] += c
            if key == "protected":
                names = o.split(":", 1)[1].split("+")
                for nm in names:
                    by_rule[nm] += c
                if len(names) == 1:
                    sole[names[0]] += c
        removed += r.chars_removed
    return {"docstrings": n_docs, "source_chars": src, "docstring_chars": doc, "removed_chars": removed,
            "files_over_size_cap": over, "chars_over_size_cap": over_chars,
            "removed_share_of_source": round(removed / src, 4) if src else 0.0,
            "outcome_count": dict(outcome), "outcome_chars": dict(chars),
            "protected_chars_by_rule_any": dict(by_rule), "protected_chars_by_rule_sole": dict(sole)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=str(HERE.parent))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-size-cap", action="store_true",
                    help="lift MAX_BLOCK_CHARS, to see the share the cap gives up")
    a = ap.parse_args()
    if a.no_size_cap:
        dc.MAX_BLOCK_CHARS = 10 ** 9
    root, out = Path(a.root), {}
    for g, pat in GROUPS.items():
        files = sorted(root.glob(pat))
        if not files:
            continue
        out[g] = {"files": len(files), **{c: measure(files, rules) for c, rules in CONFIGS.items()}}
    if a.json:
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    for g, d in out.items():
        print(f"\n== {g}: {d['files']} files")
        for c in CONFIGS:
            m = d[c]
            print(f"  {c:30s} docstrings={m['docstrings']:4d} source={m['source_chars']:8d} "
                  f"doc={m['docstring_chars']:7d} removed={m['removed_chars']:6d} "
                  f"({m['removed_share_of_source']:.1%} of source)")
        m = d["shipped (all rules)"]
        print(f"  files over the {dc.MAX_BLOCK_CHARS}-char size cap (left whole): {m['files_over_size_cap']} "
              f"({m['chars_over_size_cap']} chars)")
        print("  outcomes (shipped), chars:", {k: v for k, v in sorted(m["outcome_chars"].items(), key=lambda kv: -kv[1])})
        print("  protected chars by rule, any:", m["protected_chars_by_rule_any"])
        print("  protected chars by rule, sole:", m["protected_chars_by_rule_sole"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
