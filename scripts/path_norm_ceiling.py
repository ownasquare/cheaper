#!/usr/bin/env python3
"""Ceiling for the one slice of ``path_norm`` that no earlier layer covers.

READ-ONLY and local: it runs ``git``, ``find`` and ``grep`` over a checkout, builds the
text those commands print, and measures what a path canonicaliser could remove from it.
It reads no transcript and no harness history, calls no provider and prints no path.

THE SLICE. Spec section 4 asks for forward slashes, collapsed segments and a
session-relative prefix. The prefix is ``substring_hoist``'s mechanism and whitespace and
punctuation are ``tokenizer_norm``'s (see docs/infra-savings/2026-12-21-multiline-set-path-norm.md).
What is left is dot segments and duplicate separators in the path FIELD of a listing line:

    R1  leading ``./``      R2  a run of ``/``      R3  ``/./``      R4  trailing ``/.``

all exact (the same file) on any filesystem. Two more rules are measured to show they
are NOT in the slice: R5 ``a/b/..`` (wrong behind a symlink) and R6 backslash to slash
(a legal POSIX file name, and no characters saved).

WHY STRUCTURE. A path is only a path where the output says so. ``./x`` inside a grep
hit's CONTENT is source text (an ``import "./x"`` is a different module from ``x``), and
the model copies content into an ``Edit`` ``old_string``. So the rewrite touches the path
field of a line that is ENTIRELY a path, or of ``path:LINE:`` hits, in a block where
nearly every line is one of those, and never anything else. ``naive_rewrite`` is the
strawman that does not, kept so the damage can be counted.

TOKENS. No tokenizer is available here, so a saving is a range, not a point: the
CENTRAL figure counts one token per rule firing (``./`` is usually one BPE token); the
UPPER figure counts one per removed character, which no tokenizer can beat. Neither is
a measurement. Totals use 4 characters per token, a proxy.

Usage: python3 scripts/path_norm_ceiling.py [--repo DIR] [--json-out FILE]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

CHARS_PER_TOKEN = 4.0  # proxy only; the real tokenizer is not public
MIN_LINES = 2          # a block of one line is not a listing
MIN_SHARE = 0.9        # share of non-empty lines that must be path lines
GREP_N = re.compile(r"^(?P<path>[^\s:][^:]*):(?P<n>\d+):(?P<rest>.*)$")


def canon_dots(path: str) -> tuple[str, dict]:
    """R2, R3, R1, R4 on ONE path token. Returns (new, firings). Never touches ``..``,
    a backslash or a URL. Order matters: ``.//a`` must become ``a``, not ``/a``."""
    fire = {"sep": 0, "mid": 0, "lead": 0, "tail": 0}
    if "://" in path or path in ("", ".", "./") or (path.startswith("//") and not path.startswith("///")):
        return path, fire  # URL, bare dot, or an implementation-defined '//' root
    q = path
    runs = re.findall(r"/{2,}", q)
    fire["sep"] = len(runs)
    q = re.sub(r"/{2,}", "/", q)
    while "/./" in q:
        fire["mid"] += 1
        q = q.replace("/./", "/", 1)
    while q.startswith("./") and len(q) > 2:
        q, fire["lead"] = q[2:], fire["lead"] + 1
    if q.endswith("/.") and len(q) > 2:
        q, fire["tail"] = q[:-2], 1
    return q, fire


def path_field(line: str) -> tuple[str, str, str] | None:
    """Split one output line into (path, path_end_suffix, kind) or None. A listing line
    is one token with a slash; a hit line is ``path:LINE:content``."""
    body = line.rstrip("\r\n")
    m = GREP_N.match(body)
    if m:
        return m.group("path"), body[len(m.group("path")):], "hit"
    if body and not re.search(r"\s", body) and "/" in body and ":" not in body:
        return body, "", "listing"
    return None


def looks_like_listing(text: str) -> bool:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < MIN_LINES:
        return False
    return sum(path_field(ln) is not None for ln in lines) / len(lines) >= MIN_SHARE


def rewrite_block(text: str) -> tuple[str, dict]:
    """The structure-aware rewrite: only the path field of a path line, only in a block
    that is a listing. Pure function of ``text``. Returns (new_text, stats)."""
    stats = {"paths": 0, "changed": 0, "firings": 0, "chars_removed": 0, "eligible": False}
    if not looks_like_listing(text):
        return text, stats
    stats["eligible"] = True
    out = []
    for ln in text.splitlines(keepends=True):
        pf = path_field(ln)
        if pf is None:
            out.append(ln)
            continue
        path, suffix, _ = pf
        new, fire = canon_dots(path)
        stats["paths"] += 1
        if new != path:
            stats["changed"] += 1
            stats["firings"] += sum(fire.values())
            stats["chars_removed"] += len(path) - len(new)
        out.append(new + suffix + ln[len(path) + len(suffix):])
    return "".join(out), stats


def naive_rewrite(text: str) -> str:
    """The strawman: strip ``./`` and collapse ``//`` anywhere, content included."""
    return re.sub(r"/{2,}", "/", re.sub(r"(?<![\w.])\./", "", text))


def _run(argv: list, cwd: str) -> str:
    r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, errors="replace")
    return r.stdout


def build_fixtures(repo: str) -> dict:
    """Text that real commands print over this checkout. No transcript is read."""
    skip = ["--exclude-dir=node_modules", "--exclude-dir=.git", "--exclude-dir=.claude"]
    app = "cli/assets/gateway/app"
    imp = r"^(import|from) "
    return {
        "git ls-files (control)": _run(["git", "ls-files"], repo),
        "find . -type f": _run(["find", ".", "-type", "f", "-not", "-path", "./.git/*",
                                 "-not", "-path", "./node_modules/*", "-not", "-path", "./.claude/*"], repo),
        "find <dir>/ -type f (trailing slash)": _run(["find", app + "/", "-type", "f"], repo),
        "find <abs dir> -type f (control)": _run(["find", os.path.join(repo, app), "-type", "f"], repo),
        "grep -rn . (hits)": _run(["grep", "-rn", "-E", imp, ".", "--include=*.py"] + skip, repo),
        "grep -rn . for './' or '//' (hits)": _run(["grep", "-rn", "-E", r"\./|//", ".", "--include=*.js",
                                                    "--include=*.py", "--include=*.md"] + skip, repo),
        "git grep -n (control)": _run(["git", "grep", "-n", "-E", imp, "--", "*.py"], repo),
        "git log --stat -n 20 (control)": _run(["git", "log", "--stat", "--format=%h %s", "-n", "20"], repo),
    }


def _hit_rest(line: str) -> tuple[str, int] | None:
    m = GREP_N.match(line.rstrip("\r\n"))
    return (m.group("rest"), int(m.group("n"))) if m else None


def measure(text: str, repo: str, sample: int = 500) -> dict:
    new, st = rewrite_block(text)
    nai = naive_rewrite(text)
    total = max(1, round(len(text) / CHARS_PER_TOKEN))
    r = dict(st, lines=text.count("\n"), chars=len(text), tokens_total_proxy=total,
             tokens_central=st["firings"], tokens_upper=st["chars_removed"],
             same_file=0, not_same_file=0, unresolved=0, content_changed=0,
             edit_match_ok=0, edit_match_bad=0, naive_edit_bad=0, naive_lines_touched=0)
    old_l, new_l, nai_l = text.splitlines(), new.splitlines(), nai.splitlines()
    checked = 0
    for old, nw, nv in zip(old_l, new_l, nai_l):
        if nv != old:
            r["naive_lines_touched"] += 1
        po = path_field(old)
        if old != nw and po:
            # The new field is the new line minus the old suffix: a root-level file loses
            # its only slash ("./a.md" -> "a.md"), so path_field() cannot re-read it.
            if not nw.endswith(po[1]):
                r["content_changed"] += 1
                continue
            a = os.path.join(repo, po[0])
            b = os.path.join(repo, nw[: len(nw) - len(po[1])])
            if os.path.exists(a) and os.path.exists(b):
                r["same_file" if os.path.samefile(a, b) else "not_same_file"] += 1
            else:
                r["unresolved"] += 1
        ho, hn, hv = _hit_rest(old), _hit_rest(nw), _hit_rest(nv)
        if ho and hn and hv and checked < sample and po and os.path.isfile(os.path.join(repo, po[0])):
            checked += 1
            try:
                with open(os.path.join(repo, po[0]), errors="replace") as fh:
                    lines = fh.read().splitlines()
                actual = lines[ho[1] - 1]
            except (OSError, IndexError):
                continue
            r["edit_match_ok" if hn[0] == actual else "edit_match_bad"] += 1
            r["naive_edit_bad"] += hv[0] != actual
    for k in ("tokens_central", "tokens_upper"):
        r["share_" + k.split("_")[1]] = round(r[k] / total, 5)
    return r


def hazards() -> dict:
    """R5 and R6 are measured to show they are outside the slice."""
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "real", "sub"))
        for rel, body in (("real/x", "inside real"), ("x", "outside")):
            with open(os.path.join(d, rel), "w") as fh:
                fh.write(body)
        os.symlink(os.path.join(d, "real", "sub"), os.path.join(d, "link"))
        dotdot_exact = os.path.samefile(os.path.join(d, "link", "..", "x"), os.path.join(d, "x"))
        with open(os.path.join(d, "a\\b"), "w") as fh:
            fh.write("a file whose name holds a backslash")
        return {"dotdot_textual_collapse_is_same_file": dotdot_exact,
                "backslash_name_exists_as_written": os.path.exists(os.path.join(d, "a\\b")),
                "backslash_name_exists_with_slash": os.path.exists(os.path.join(d, "a/b")),
                "backslash_chars_saved_by_conversion": 0}


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", default=os.getcwd())
    ap.add_argument("--json-out")
    args = ap.parse_args(argv)
    repo = os.path.realpath(args.repo)
    res = {"fixtures": {k: measure(v, repo) for k, v in build_fixtures(repo).items()}, "hazards": hazards()}
    for name, r in res["fixtures"].items():
        print(f"{name:42} eligible={r['eligible']!s:5} lines={r['lines']:6} changed={r['changed']:5} "
              f"central={r['tokens_central']:5} upper={r['tokens_upper']:5} of~{r['tokens_total_proxy']:7} tokens "
              f"| same={r['same_file']} notsame={r['not_same_file']} unres={r['unresolved']} "
              f"edit ok/bad={r['edit_match_ok']}/{r['edit_match_bad']} naive_bad={r['naive_edit_bad']}")
    print("hazards:", json.dumps(res["hazards"]))
    if args.json_out:
        with open(args.json_out, "w") as fh:
            json.dump(res, fh, indent=1, sort_keys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
