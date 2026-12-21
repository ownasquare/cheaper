#!/usr/bin/env python3
"""Ceiling for the `num_compress` step zero (intern set, layer 3). READ-ONLY.

It reads the Python files it is given and prints aggregates only (counts and character
totals). It writes nothing and never prints a path or a line of source.

THE QUESTION. How many Python numeric literals have a shorter form with the exact same value
AND type (an int stays an int, a float stays a float), and how many characters would the swap
save? The forms:
  separator  1_000_000 -> 1000000         (PEP 515 underscores removed)
  pow10      1000000 -> 10**6             prod10  50000000 -> 5*10**7
  pow2       1048576 -> 2**20             pow2m1  0xFFFFFFFFFFFFFFFF -> 2**64-1
  float_sci  1000000.0 -> 1e6, 0.000001 -> 1e-6   (the same exact decimal value)
A named form must be shorter than the separator-free literal, never equal, so it cannot
ping-pong with `const_fold`, which folds an expression only to a shorter literal.

NOT COVERED, on purpose: JSON (json.loads("1e6") is a float, json.loads("1000000") an int),
strings, f-strings, comments, tool arguments. An int literal cannot be told from an epoch
time or an id by syntax, and this script does not try. Token figures are CHARACTER counts
(the `layer_kit.est_tokens` basis, chars/3.5); there is no tokenizer in the tree. The
`digit3` figure is an illustrative model, not a measurement: digit and letter runs cost one
token per 3 characters, a symbol run costs one.
"""

from __future__ import annotations

import argparse
import ast
import collections
import json
import os
import io
import re
import subprocess
import sys
import tokenize
from decimal import Decimal, InvalidOperation

MIN_INT = 10 ** 4          # the spec's "size threshold" for the named int forms
MAX_INT = 10 ** 40         # a bound, so a pathological literal cannot cost time
_RUN = re.compile(r"\d+|[A-Za-z]+|_+|[^\w\s]+")


def digit3(s: str) -> int:
    """Illustrative token model (NOT a measurement): digit/letter runs cost ceil(len/3)."""
    return sum(-(-len(m) // 3) if m[0].isalnum() else 1 for m in _RUN.findall(s))


def _int_forms(base: str) -> list[tuple[str, str]]:
    try:
        n = int(base, 0)
    except ValueError:
        return []
    if not MIN_INT <= n <= MAX_INT:
        return []
    out = []
    t = str(n).rstrip("0")
    k = len(str(n)) - len(t)
    if len(t) == 1 and k >= 3:
        out.append(("pow10", f"10**{k}") if t == "1" else ("prod10", f"{t}*10**{k}"))
    if n & (n - 1) == 0:
        out.append(("pow2", f"2**{n.bit_length() - 1}"))
    if (n + 1) & n == 0:
        out.append(("pow2m1", f"2**{(n + 1).bit_length() - 1}-1"))
    return out


def _float_form(base: str) -> list[tuple[str, str]]:
    try:
        d = Decimal(base)
    except InvalidOperation:
        return []
    if not d.is_finite() or d == 0:
        return []
    _, digs, exp = d.normalize().as_tuple()
    ds = "".join(map(str, digs))
    e = exp + len(ds) - 1
    forms = [f"{ds[0]}e{e}" if len(ds) == 1 else f"{ds[0]}.{ds[1:]}e{e}"]
    if exp >= 0:
        forms.append(f"{ds}e{exp}")
    ok = [f for f in forms if Decimal(f) == d]
    return [("float_sci", min(ok, key=len))] if ok else []


def shorter_form(text: str, is_int: bool) -> tuple[str, str] | None:
    """The shortest (kind, form) that is strictly shorter than `text`, else None."""
    base = text.replace("_", "")
    forms = [f for f in (_int_forms(base) if is_int else _float_form(base)) if len(f[1]) < len(base)]
    if forms:
        return min(forms, key=lambda f: len(f[1]))
    return ("separator", base) if base != text else None


def _unsafe(kind: str, node: ast.AST, parent: ast.AST | None) -> bool:
    """True when swapping in `kind`'s form could change how the expression parses."""
    if kind in ("separator", "float_sci") or parent is None:
        return False
    if isinstance(parent, (ast.Attribute, ast.Subscript)) and parent.value is node:
        return True
    if isinstance(parent, ast.Call) and parent.func is node:
        return True
    if isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.Pow) and parent.left is node:
        return True
    return kind in ("prod10", "pow2m1") and isinstance(parent, (ast.BinOp, ast.UnaryOp))


def _tally(c: collections.Counter, text: str, kind: str, form: str) -> None:
    base = text.replace("_", "")
    c["candidates"] += 1
    c["kind:" + kind] += 1
    c["separator_chars"] += len(text) - len(base)
    c["named_chars"] += 0 if kind == "separator" else len(base) - len(form)
    c["digit3_net"] += digit3(text) - digit3(form)
    c["digit3_from_separators"] += digit3(text) - digit3(base)


def scan_source(src: str, min_save: int = 1) -> collections.Counter:
    """Counts for one source text. Never raises: a file that does not parse is counted.
    A swap must save at least `min_save` characters to count (the spec's size threshold)."""
    c: collections.Counter = collections.Counter()
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        c["unparsable_files"] += 1
        return c
    c["files"] += 1
    c["source_chars"] += len(src)
    parent = {ch: n for n in ast.walk(tree) for ch in ast.iter_child_nodes(n)}
    lines = src.encode().split(b"\n")
    for n in ast.walk(tree):
        if not isinstance(n, ast.Constant) or type(n.value) not in (int, float):
            continue
        a = parent.get(n)
        while a is not None and not isinstance(a, ast.JoinedStr):
            a = parent.get(a)
        if a is not None or n.lineno != n.end_lineno:
            c["skipped_fstring_or_multiline"] += 1
            continue
        text = lines[n.lineno - 1][n.col_offset:n.end_col_offset].decode()
        try:
            back = ast.literal_eval(text)
            same = type(back) is type(n.value) and back == n.value
        except Exception:
            same = False
        if not same:
            c["segment_mismatch"] += 1
            continue
        c["literals"] += 1
        hit = shorter_form(text, type(n.value) is int)
        if hit is None:
            continue
        kind, form = hit
        if len(text) - len(form) < min_save:
            c["below_threshold"] += 1
            continue
        if _unsafe(kind, n, parent.get(n)):
            c["unsafe_context"] += 1
            continue
        _tally(c, text, kind, form)
    return c


def scan_added(lines, min_save: int = 1) -> collections.Counter:
    """Counts for added source lines (a diff's `+` lines). An UPPER BOUND: each line is
    tokenized alone, so a number inside a multi-line string can count, a line added again
    counts again, and there is no AST, so `unsafe_context` is not computed."""
    c: collections.Counter = collections.Counter()
    for ln in lines:
        c["added_lines"] += 1
        c["source_chars"] += len(ln)
        try:
            for t in tokenize.generate_tokens(io.StringIO(ln.lstrip() + "\n").readline):
                s = t.string
                if t.type != tokenize.NUMBER or s[-1] in "jJ":
                    continue
                c["literals"] += 1
                is_int = s.lower().startswith(("0x", "0o", "0b")) or not any(ch in s for ch in ".eE")
                hit = shorter_form(s, is_int)
                if hit and len(s) - len(hit[1]) >= min_save:
                    _tally(c, s, *hit)
        except (tokenize.TokenError, IndentationError, SyntaxError):
            c["untokenizable_lines"] += 1
    return c


def scan_history(ref: str, min_save: int = 1) -> collections.Counter:
    """`git log -p -U0 <ref> -- '*.py'`, the added lines only, in the current directory's repo."""
    out = subprocess.run(["git", "log", "-p", "-U0", "--no-color", ref, "--", "*.py"],
                         capture_output=True, text=True, errors="replace", check=True).stdout
    return scan_added((ln[1:] for ln in out.splitlines() if ln.startswith("+") and not ln.startswith("+++")),
                      min_save)


def iter_files(paths, skip=()):
    skip = set(skip) | {"__pycache__", ".git", "node_modules", "site-packages"}
    for p in paths:
        if os.path.isfile(p):
            yield p
            continue
        for root, dirs, files in os.walk(p):
            dirs[:] = sorted(d for d in dirs if d not in skip)
            for f in sorted(files):
                if f.endswith(".py"):
                    yield os.path.join(root, f)


def report(c: collections.Counter) -> dict:
    saved = c["separator_chars"] + c["named_chars"]
    src = c["source_chars"]
    return {**dict(sorted(c.items())), "chars_saved": saved, "basis": "chars_estimate",
            "est_tokens_saved": round(saved / 3.5, 1),
            "chars_saved_share_of_source": round(saved / src, 6) if src else None}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Read-only ceiling of Python numeric-literal compression.")
    ap.add_argument("paths", nargs="*", help="files or directories of .py files")
    ap.add_argument("--git-log", metavar="REF", help="scan the added .py lines of `git log -p REF` instead")
    ap.add_argument("--exclude-dir", action="append", default=[], help="directory name to skip")
    ap.add_argument("--min-save", type=int, default=1, help="characters a swap must save to count")
    args = ap.parse_args(argv)
    if not args.paths and not args.git_log:
        ap.error("give paths or --git-log REF")
    total: collections.Counter = scan_history(args.git_log, args.min_save) if args.git_log else collections.Counter()
    for f in iter_files(args.paths, args.exclude_dir):
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                total.update(scan_source(fh.read(), args.min_save))
        except OSError:
            total["unreadable_files"] += 1
    print(json.dumps(report(total), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
