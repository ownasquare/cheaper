#!/usr/bin/env python3
"""Ceiling of dead-branch elimination on real Python source. READ-ONLY, counts only.

WHAT IT ANSWERS. Spec section 1 of docs/infra-savings/2026-12-21-dead-branch-set-spec.md strips branches
that cannot run. Two siblings already own most of that on paper: `dead_code` (statements after a
return/raise/continue/break, and `if False:`/`if 0:` with no else; ast-diff spec 4) and `partial_eval`
(dead branches, layers-c spec 1.2). This tool counts, over real files, what is LEFT for `dead_branch`:

    const_if_else   `if <literal>:` WITH an else/elif: the arm that cannot run      (the residual)
    while_false     the body of `while <false literal>:`                              (the residual)

and, for contrast, what the siblings own (`after_terminator`, `false_if_no_else`), what needs constant
propagation (`name_bound_once`: `if FLAG:` where FLAG is assigned one literal in the module), and what a
naive "constant" would wrongly remove (`type_checking`, `version_or_platform`, `debug_flag`, survey 5.1).

WHAT IT DOES NOT SAY. How much of that code reaches a model, and in which block (a `tool_result` or user
text). The ledger holds no text and harness transcripts are not read here (secret-safe rule), so that part
is measured only by the layer's own shadow mode on live requests. This is the ceiling if EVERY file were seen.

It reads `*.py` source files only, prints counts, never a path or a line of text. Tokens are chars / 4, a low
estimate on purpose (the saving is under-claimed). A file under MIN_NET_TOKENS of net saving after one
marker line is not counted as a hit.

Usage: python3 scripts/dead_branch_ceiling.py --corpus repo=. --corpus stdlib=/path [--limit N] [--json-out F]
       python3 scripts/dead_branch_ceiling.py --selftest
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import sys
from collections import Counter

CHARS_PER_TOKEN = 4.0
MARKER_TOKENS = 20
MIN_NET_TOKENS = 25
MAX_FILE_CHARS = 200_000
OWNED = ("after_terminator", "false_if_no_else")
RESIDUAL = ("const_if_else", "while_false")
OTHER = ("name_bound_once", "type_checking", "version_or_platform", "debug_flag")
SKIP_DIRS = {"node_modules", ".git", ".claude", "__pycache__", "site-packages", "venv", ".venv", "test", "tests",
             "idle_test", "lib2to3", "config-3.11-darwin", "_bundled"}
_TERMINATORS = (ast.Return, ast.Raise, ast.Continue, ast.Break)


def _truth(test):
    """True/False for a plain literal test (bool, int, float, None, or `not` of one); None otherwise."""
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        v = _truth(test.operand)
        return None if v is None else (not v)
    if isinstance(test, ast.Constant) and (test.value is None or isinstance(test.value, (bool, int, float))):
        return bool(test.value)
    return None


def _guard(test):
    """The excluded kind of a test that is NOT constant for every reader, or None."""
    for n in ast.walk(test):
        if isinstance(n, ast.Name) and n.id == "TYPE_CHECKING" or isinstance(n, ast.Attribute) and n.attr == "TYPE_CHECKING":
            return "type_checking"
        if isinstance(n, ast.Name) and n.id == "__debug__":
            return "debug_flag"
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and (
                (n.value.id == "sys" and n.attr in ("version_info", "platform", "version", "maxsize"))
                or (n.value.id == "os" and n.attr == "name")):
            return "version_or_platform"
    return None


def _start(st):
    return min([st.lineno] + [d.lineno for d in getattr(st, "decorator_list", ())])


def _lists(st):
    """Every statement list directly under one statement."""
    out = [getattr(st, f) for f in ("body", "orelse", "finalbody") if isinstance(getattr(st, f, None), list)]
    out += [h.body for h in getattr(st, "handlers", ())] + [c.body for c in getattr(st, "cases", ())]
    return [x for x in out if x and isinstance(x[0], ast.stmt)]


def _flags(tree):
    """Names assigned exactly once in the whole module, at its top level, to a literal: {name: truth}."""
    stores, lit = Counter(), {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            stores[n.id] += 1
        elif isinstance(n, ast.arg):
            stores[n.arg] += 1
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            for x in n.names:
                stores[x] += 5                      # rebindable from another scope: never a constant
    for st in tree.body:
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
            t = _truth(st.value)
            if t is not None:
                lit[st.targets[0].id] = t
    return {k: v for k, v in lit.items() if stores[k] == 1}


def _flag_truth(test, flags):
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        v = _flag_truth(test.operand, flags)
        return None if v is None else (not v)
    return flags.get(test.id) if isinstance(test, ast.Name) else None


def classify(source):
    """Counter of `<category>.n` and `<category>.chars` for one module, or None when it does not parse.
    A dead region is never searched again, so categories never double count."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    lines = source.split("\n")
    out = Counter()

    def add(cat, a, b):
        out[cat + ".n"] += 1
        out[cat + ".chars"] += sum(len(lines[k - 1]) + 1 for k in range(a, b + 1))

    flags = _flags(tree)
    work = [tree.body]
    while work:
        stmts = work.pop()
        cut = next((i + 1 for i, s in enumerate(stmts) if isinstance(s, _TERMINATORS)), len(stmts))
        if cut < len(stmts):
            add("after_terminator", _start(stmts[cut]), stmts[-1].end_lineno)
        for st in stmts[:cut]:
            if isinstance(st, ast.If):
                t = _truth(st.test)
                literal = t is not None
                if not literal:
                    t = _flag_truth(st.test, flags)
                if t is not None:
                    dead, live = (st.body, st.orelse) if t is False else (st.orelse, st.body)
                    if dead:
                        whole = dead is st.body and not st.orelse
                        cat = ("false_if_no_else" if whole else "const_if_else") if literal else "name_bound_once"
                        add(cat, _start(st) if whole else _start(dead[0]), st.end_lineno if whole else dead[-1].end_lineno)
                    if live:
                        work.append(live)
                    continue
                g = _guard(st.test)
                if g:
                    add(g, _start(st), st.end_lineno)
            elif isinstance(st, ast.While) and _truth(st.test) is False:
                add("while_false", _start(st.body[0]), st.body[-1].end_lineno)
                if st.orelse:
                    work.append(st.orelse)
                continue
            work.extend(_lists(st))
    return out


def iter_files(root, limit=0):
    n = 0
    for dp, dn, fn in os.walk(root):
        dn[:] = sorted(d for d in dn if d not in SKIP_DIRS)
        for f in sorted(fn):
            if f.endswith(".py"):
                yield os.path.join(dp, f)
                n += 1
                if limit and n >= limit:
                    return


def summarize(paths):
    """Counter over many files. A file that cannot be read or parsed is counted, never skipped silently."""
    s = Counter()
    for p in paths:
        try:
            with open(p, encoding="utf-8") as fh:
                src = fh.read()
        except (OSError, UnicodeDecodeError):
            s["unreadable"] += 1
            continue
        if len(src) > MAX_FILE_CHARS:
            s["too_large"] += 1
            continue
        c = classify(src)
        if c is None:
            s["syntax"] += 1
            continue
        s["files"] += 1
        s["chars"] += len(src)
        for k, v in c.items():
            s[k] += v
        for cat in OWNED + RESIDUAL + OTHER:
            if c[cat + ".n"]:
                s[cat + ".files"] += 1
        res = sum(c[k + ".chars"] for k in RESIDUAL)
        if res / CHARS_PER_TOKEN - MARKER_TOKENS >= MIN_NET_TOKENS:
            s["residual_hit_files"] += 1
            s["residual_hit_chars"] += res
        # The survey also counts a name bound once to a literal as constant: the same gate, names included.
        if (res + c["name_bound_once.chars"]) / CHARS_PER_TOKEN - MARKER_TOKENS >= MIN_NET_TOKENS:
            s["with_names_hit_files"] += 1
    return s


def report(label, s):
    tok = lambda ch: int(ch / CHARS_PER_TOKEN)
    total = max(1, tok(s["chars"]))
    print(f"[{label}] files={s['files']} syntax={s['syntax']} too_large={s['too_large']} "
          f"unreadable={s['unreadable']} tokens={tok(s['chars'])}")
    for cat in OWNED + RESIDUAL + OTHER:
        t = tok(s[cat + ".chars"])
        print(f"  {cat:20s} constructs={s[cat + '.n']:6d} files={s[cat + '.files']:5d} "
              f"tokens={t:8d} share={100.0 * t / total:7.4f}%")
    print(f"  residual files that clear the net gate: {s['residual_hit_files']} of {s['files']} "
          f"({tok(s['residual_hit_chars'])} tokens); with names bound once: {s['with_names_hit_files']}")


FIXTURE = '''\
import sys
from typing import TYPE_CHECKING
DEBUG = False
STATE = 1
def a(x):
    STATE = 2
    return x
    print("after")
def b(x):
    if False:
        x = 1
    if 0:
        x = 2
    else:
        x = 3
    if True:
        x = 4
    else:
        x = 5
    while False:
        x = 6
    if DEBUG:
        x = 7
    if STATE:
        x = 8
    if TYPE_CHECKING:
        pass
    if sys.version_info >= (3,):
        pass
    if __debug__:
        pass
    return x
'''
EXPECT = {"after_terminator": 1, "false_if_no_else": 1, "const_if_else": 2, "while_false": 1,
          "name_bound_once": 1, "type_checking": 1, "version_or_platform": 1, "debug_flag": 1}


def selftest():
    """Failures of the planted positive control and a clean negative control; [] when it passes."""
    bad = []
    c = classify(FIXTURE)
    for cat, n in EXPECT.items():
        if c is None or c[cat + ".n"] != n:
            bad.append(f"{cat}: want {n}, got {None if c is None else c[cat + '.n']}")
    clean = classify("def f(x):\n    if x:\n        return 1\n    return 2\n")
    if clean is None or any(v for v in clean.values()):
        bad.append("clean source reported a construct")
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--corpus", action="append", default=[], metavar="LABEL=DIR")
    ap.add_argument("--limit", type=int, default=0, help="max files per corpus (0 = all)")
    ap.add_argument("--json-out")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    bad = selftest()
    if bad or a.selftest:
        print("selftest:", "FAIL " + "; ".join(bad) if bad else "PASS")
        return 1 if bad else 0
    res = {}
    for spec in a.corpus:
        label, _, root = spec.partition("=")
        res[label] = summarize(iter_files(root, a.limit))
        if not res[label]["files"]:
            print(f"[{label}] inspected 0 files: wrong root?", file=sys.stderr)
            return 2
        report(label, res[label])
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            json.dump({k: dict(v) for k, v in res.items()}, fh, indent=1, sort_keys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
