#!/usr/bin/env python3
"""How many tokens could interning repeated string literals save?  (`string_intern`, intern set layer 1)

This is a measurement, not a layer. Spec section 1 replaces the second and later copies of an identical
string literal (16 characters or more) in one block by a short reference. The provider bills what it
receives, so a reference the gateway expands before the call saves nothing; the only wire-honest form is a
pointer the model reads in the same request, which needs a tag on the first copy and a one-line legend.
That makes the saving, per literal of L tokens seen n times, `(n-1)*(L-pointer) - tag`, and the request pays
the legend once. This script counts real repeats and applies that arithmetic under two cost sets.

WHAT IT READS: this repository's own sources (`--root`) and its own `git log -p` (`--repo`). It never reads a
session transcript or harness history, makes no network call and writes nothing but an optional `--json` file.

THE TWO COST SETS (the doc `docs/infra-savings/2026-12-21-intern-set-string-intern.md` explains each)
  optimistic       3.5 chars/token (the over-counting `layer_kit.est_tokens` ratio), pointer 2, tag 2, legend 20.
                   An UPPER BOUND: it credits every saved token generously and charges the cheapest wire form.
  hoist_constants  4.5 chars/token, pointer 4, tag 5, legend 60: the constants the sibling `substring_hoist`
                   library uses for the same kind of pointer (read from its branch; not on origin/dev, so they
                   are repeated here by value and not imported).
No tokenizer is in the tree, so every figure is `chars_estimate`: a character count divided by a ratio.

Run:  python3 scripts/string_intern_ceiling.py --root <DIR> --repo <GIT-DIR> --ref origin/dev [--json OUT]
"""

from __future__ import annotations

import argparse
import ast
import collections
import io
import json
import math
import os
import re
import subprocess
import sys
import tokenize
from typing import Iterable, NamedTuple

MIN_LEN = 16        # spec 1.3: a literal shorter than this is never interned
GE_LEN = 32         # a use must net tokens; under `hoist_constants` nothing below ~32 chars does
CHUNK_LINES = 80    # snippet-sized block: the nearest proxy for code pasted into user text
BLOCK_BASIS = 3.5   # chars/token used only to size a block, the same ratio as layer_kit.est_tokens


class Cost(NamedTuple):
    name: str
    chars_per_token: float
    pointer: int    # tokens a pointer costs where a literal stood
    tag: int        # tokens added to the first copy so the model can bind the pointer to it
    legend: int     # tokens of the one-line explanation, paid once per request


OPTIMISTIC = Cost("optimistic", 3.5, 2, 2, 20)
HOIST = Cost("hoist_constants", 4.5, 4, 5, 60)
COSTS = (OPTIMISTIC, HOIST)


def tokens(chars: int, cost: Cost) -> int:
    """Estimated tokens for `chars` characters: ceil(chars / ratio). Never a measurement."""
    return int(math.ceil(max(0, chars) / cost.chars_per_token))


# --------------------------------------------------------------------------- literal extractors
# Each returns [(value, span_chars)]: the string's content, and the source characters a pointer would
# replace (quotes and prefix included). An f-string, a bytes literal and a template with `${` are skipped:
# their text is not a fixed literal. A scan that fails returns what it has; it never raises.


def py_literals(src: str) -> list:
    out = []
    try:
        for t in tokenize.generate_tokens(io.StringIO(src).readline):
            if t.type != tokenize.STRING:
                continue
            prefix = re.match(r"[A-Za-z]*", t.string).group(0).lower()
            if "f" in prefix or "b" in prefix:
                continue
            try:
                value = ast.literal_eval(t.string)
            except (ValueError, SyntaxError):
                continue
            if isinstance(value, str):
                out.append((value, len(t.string)))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    return out


def js_literals(src: str) -> list:
    """A string-aware scan: comments are skipped, a quote that does not close on its line is dropped.
    It does not parse regex literals, so one that holds a quote can mislead it; the doc says so."""
    out, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        two = src[i:i + 2]
        if two == "//":
            j = src.find("\n", i)
            i = n if j < 0 else j
        elif two == "/*":
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
        elif c in "\"'" or c == "`":
            j, closed = i + 1, False
            while j < n and (c == "`" or src[j] != "\n"):
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == c:
                    closed = True
                    break
                j += 1
            body = src[i + 1:j] if closed else ""
            if closed and not (c == "`" and "${" in body):
                out.append((body, j - i + 1))
            i = j + 1 if closed else i + 1
        else:
            i += 1
    return out


_QUOTED = re.compile(r"""(?<![\w])("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')""")


def quoted_literals(src: str) -> list:
    """Quoted strings in any text (a diff, prose, markdown, JSON): a lossy regex, used where no lexer fits."""
    return [(m.group(1)[1:-1], len(m.group(1))) for m in _QUOTED.finditer(src)]


# ------------------------------------------------------------------------------------ arithmetic


def repeats(literals: Iterable, min_len: int = MIN_LEN) -> dict:
    """value -> [span_chars, ...] in reading order, for every literal of `min_len`+ characters that
    occurs at least twice. A unique literal and a short one are left out (spec 1.3)."""
    seen = collections.defaultdict(list)
    for value, span in literals:
        if len(value) >= min_len:
            seen[value].append(span)
    return {v: s for v, s in seen.items() if len(s) >= 2}


def group_saving(spans: list, cost: Cost) -> int:
    """Tokens saved by interning one literal: each later copy shrinks to a pointer, the first gains a tag."""
    return sum(tokens(s, cost) - cost.pointer for s in spans[1:]) - cost.tag


def block_net(groups: dict, cost: Cost, min_value_len: int = 0) -> int:
    """Net tokens for one block: the groups that pay, less the legend (paid once), never below zero."""
    gross = sum(g for v, s in groups.items() if len(v) >= min_value_len
                for g in [group_saving(s, cost)] if g > 0)
    return max(0, gross - cost.legend)


def break_even(length: int, cost: Cost, with_legend: bool = False):
    """The fewest copies n at which ONE literal of `length` characters nets a token, or None if never.
    The span is length + 2 (the quotes). `with_legend` charges the whole legend to this one literal."""
    gain = tokens(length + 2, cost) - cost.pointer
    if gain <= 0:
        return None
    need = cost.tag + (cost.legend if with_legend else 0)
    n = 2
    while (n - 1) * gain - need <= 0:
        n += 1
    return n


def analyse(literals: list, chars: int) -> dict:
    """One block's result. `net_ge32` counts only literals of 32+ characters; the difference to `net` is what
    the 16-31 character slice adds."""
    groups = repeats(literals)
    res = {"tokens": int(math.ceil(chars / BLOCK_BASIS)), "groups": len(groups),
           "occurrences": sum(len(s) for s in groups.values())}
    for c in COSTS:
        res[c.name] = {"net": block_net(groups, c), "net_ge32": block_net(groups, c, GE_LEN)}
    return res


def new_side(patch: str) -> str:
    """A unified diff as the file looks after the change: context and added lines, no headers, no removed lines.
    A changed line shows both copies in a patch, which would count one literal twice."""
    keep = []
    for ln in patch.split("\n"):
        if ln.startswith(("+++", "---", "diff --git", "index ", "@@", "-")):
            continue
        keep.append(ln[1:] if ln.startswith(("+", " ")) else ln)
    return "\n".join(keep)


# ----------------------------------------------------------------------------------- the corpus
SKIP_DIRS = {".git", "node_modules", "__pycache__"}
MAX_BYTES = 2_000_000


def tree_blocks(root: str) -> dict:
    """label -> [analysis] for every .py and .js/.mjs file under `root`, whole and in 80-line chunks."""
    out = collections.defaultdict(list)
    kinds = ((".py", "py", py_literals), (".js", "js", js_literals), (".mjs", "js", js_literals))
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            for ext, kind, fn in kinds:
                path = os.path.join(dirpath, name)
                if not name.endswith(ext) or os.path.getsize(path) > MAX_BYTES:
                    continue
                try:
                    with open(path, encoding="utf-8") as fh:
                        src = fh.read()
                except (OSError, UnicodeDecodeError):
                    continue
                out[f"{kind} whole file"].append(analyse(fn(src), len(src)))
                lines = src.split("\n")
                for i in range(0, len(lines), CHUNK_LINES):
                    chunk = "\n".join(lines[i:i + CHUNK_LINES])
                    out[f"{kind} {CHUNK_LINES}-line chunk"].append(analyse(fn(chunk), len(chunk)))
    return out


def patch_blocks(repo: str, ref: str) -> dict:
    """label -> [analysis] for each non-merge commit's `git log -p` patch, read as the file looks afterwards."""
    cmd = ["git", "-C", repo, "log", "-p", "--no-merges", "--format=@@COMMIT@@ %H", ref]
    text = subprocess.run(cmd, capture_output=True, text=True, errors="replace", check=True).stdout
    return {"commit patch, new side": [analyse(quoted_literals(new_side(c)), len(new_side(c)))
                                       for c in text.split("@@COMMIT@@ ")[1:]]}


# ------------------------------------------------------------------------------------ report


def summarize(label: str, blocks: list) -> dict:
    total = sum(b["tokens"] for b in blocks)
    row = {"label": label, "blocks": len(blocks), "block_tokens": total,
           "blocks_with_repeat": sum(1 for b in blocks if b["groups"]),
           "groups": sum(b["groups"] for b in blocks), "occurrences": sum(b["occurrences"] for b in blocks)}
    for c in COSTS:
        net = sum(b[c.name]["net"] for b in blocks)
        ge = sum(b[c.name]["net_ge32"] for b in blocks)
        row[c.name] = {"net_tokens": net, "share_pct": round(100 * net / max(total, 1), 3),
                       "blocks_net_positive": sum(1 for b in blocks if b[c.name]["net"] > 0),
                       "net_ge32": ge, "added_by_16_to_31": net - ge}
    return row


def render(rows: list) -> str:
    lines = []
    for r in rows:
        lines.append(f"{r['label']}: {r['blocks']} blocks, ~{r['block_tokens']} tokens, "
                     f"{r['blocks_with_repeat']} with a repeated literal, {r['groups']} groups")
        for c in COSTS:
            x = r[c.name]
            lines.append(f"    {c.name:<16} net {x['net_tokens']:>6} tokens ({x['share_pct']}%), "
                         f"{x['blocks_net_positive']} blocks net>0, 32+ chars {x['net_ge32']}, "
                         f"added by 16-31 chars {x['added_by_16_to_31']}")
    return "\n".join(lines)


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", help="directory of sources to walk (.py, .js, .mjs)")
    ap.add_argument("--repo", help="git directory whose `git log -p` to read")
    ap.add_argument("--ref", default="origin/dev")
    ap.add_argument("--json", dest="json_out", help="also write the rows here")
    args = ap.parse_args(argv)
    if not args.root and not args.repo:
        ap.error("give --root, --repo or both")
    corpus = {}
    if args.root:
        corpus.update(tree_blocks(args.root))
    if args.repo:
        corpus.update(patch_blocks(args.repo, args.ref))
    rows = [summarize(label, blocks) for label, blocks in sorted(corpus.items())]
    print(render(rows))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(rows, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
