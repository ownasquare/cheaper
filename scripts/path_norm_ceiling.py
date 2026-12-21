#!/usr/bin/env python3
"""Ceiling for ``path_norm``: what stripping a leading ``./`` could remove from real tool output.

READ-ONLY and local. It runs ``git``, ``find`` and ``grep`` over a checkout, builds the text
those commands print, and measures the library's own rewrite (``path_norm.rewrite_listing``,
so there is one copy of the rule) on it. It reads no transcript or harness history, calls no
provider and prints no path.

TOKENS. No tokenizer is available, so a saving is a RANGE: CENTRAL counts one token per
stripped ``./`` (a proxy), UPPER counts one per removed character (no tokenizer can beat it).
Totals use 4 characters per token, also a proxy. Nothing here is a token measurement.

CENSUS. Every fixture is also counted for the rules the library does NOT implement: runs of
``/``, ``/./``, trailing ``/.``, ``..`` and backslashes. A rule that never fires on real output
is not worth code, and a rule that does not save characters (backslash) is not a saving.

FIXTURES. Real commands over the checkout (a moving tree, so the doc names the SHA and uses
the derived fixtures, which depend only on the SHA), plus control commands whose output has no
``./`` at all (``git ls-files``, ``git status``, diff headers, absolute-path ``find``).

Usage: python3 scripts/path_norm_ceiling.py [--repo DIR] [--sha SHA] [--json-out FILE]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli", "assets", "gateway", "app"))
import path_norm as pn  # noqa: E402

CHARS_PER_TOKEN = 4.0
IMP = r"^(import|from) "
SKIP = ["--exclude-dir=node_modules", "--exclude-dir=.git", "--exclude-dir=.claude"]
HIT = re.compile(r"^(?P<path>[^\s:][^:]*):(?P<n>\d+):(?P<rest>.*)$")


def _run(argv: list, cwd: str) -> str:
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, errors="replace").stdout


def census(text: str) -> dict:
    """Counts of the dot-segment and separator shapes in the path field of path lines."""
    c = dict(path_lines=0, lead=0, sep=0, mid=0, tail=0, dotdot=0, backslash=0)
    for ln in text.splitlines():
        pf = pn.path_field(ln)
        if not pf:
            continue
        p = pf[0]
        c["path_lines"] += 1
        c["lead"] += p.startswith("./")
        c["sep"] += "//" in p
        c["mid"] += "/./" in p
        c["tail"] += p.endswith("/.")
        c["dotdot"] += "/../" in p or p.endswith("/..")
        c["backslash"] += "\\" in p
    return c


def naive_rewrite(text: str) -> str:
    """The strawman: strip ``./`` and collapse ``//`` anywhere, content included."""
    return re.sub(r"/{2,}", "/", re.sub(r"(?<![\w.])\./", "", text))


def build_fixtures(repo: str, sha: str) -> dict:
    """name -> (text, command it stands for, wanted kind). Derived ones depend on ``sha`` only."""
    app = "cli/assets/gateway/app"
    tree = _run(["git", "ls-tree", "-r", "--name-only", sha], repo)
    hits = _run(["git", "grep", "-n", "-E", IMP, sha, "--", "*.py"], repo)
    hits = "".join(ln.split(":", 1)[1] + "\n" for ln in hits.splitlines() if ":" in ln)
    return {
        "derived: find . over the tree at SHA": ("".join("./" + p + "\n" for p in tree.splitlines()),
                                                  "find . -type f", "listing"),
        "derived: grep -rn . (hits) at SHA": ("".join("./" + h + "\n" for h in hits.splitlines()),
                                               "grep -rn 'import' .", "hit"),
        "find . -type f": (_run(["find", ".", "-type", "f", "-not", "-path", "./.git/*", "-not", "-path",
                                 "./node_modules/*", "-not", "-path", "./.claude/*"], repo),
                           "find . -type f", "listing"),
        "grep -rn . (hits)": (_run(["grep", "-rn", "-E", IMP, ".", "--include=*.py"] + SKIP, repo),
                              "grep -rn 'import' .", "hit"),
        "grep -rn . for './' or '//' in content": (
            _run(["grep", "-rn", "-E", r"\./|//", ".", "--include=*.js", "--include=*.py", "--include=*.md"] + SKIP,
                 repo), "grep -rn './' .", "hit"),
        "find <dir>/ -type f (trailing slash)": (_run(["find", app + "/", "-type", "f"], repo),
                                                 "find cli/ -type f", "listing"),
        "control: find <abs dir> -type f": (_run(["find", os.path.join(repo, app), "-type", "f"], repo),
                                            "find /abs -type f", "listing"),
        "control: git ls-files": (_run(["git", "ls-files"], repo), "git ls-files", "listing"),
        "control: git grep -n": (_run(["git", "grep", "-n", "-E", IMP, "--", "*.py"], repo),
                                 "git grep -n import", "hit"),
        "control: git status --short": (_run(["git", "status", "--short"], repo), "git status --short", "listing"),
        "control: git diff headers": (_run(["git", "diff", "--stat", sha + "~5", sha], repo),
                                      "git diff --stat", "listing"),
        "control: git log --stat -n 20": (_run(["git", "log", "--stat", "--format=%h %s", "-n", "20", sha], repo),
                                          "git log --stat", "listing"),
        "control: cat of a file of ./ paths": ("".join("./" + p + "\n" for p in tree.splitlines()[:50]),
                                               "cat paths.txt", "listing"),
    }


def _hit_rest(line: str):
    m = HIT.match(line.rstrip("\r\n"))
    return (m.group("rest"), int(m.group("n"))) if m else None


def measure(text: str, cmd: str, want: str, repo: str, sample: int = 500) -> dict:
    prov = pn.producer_kind(cmd)
    ung = pn.rewrite_listing(text, want)                     # what the block rewrite does, ignoring provenance
    gated = ung if prov == want else None                    # what the layer would really do
    tot = max(1, round(len(text) / CHARS_PER_TOKEN))
    central, upper = (gated[1], gated[3]) if gated else (0, 0)
    r = dict(provenance=prov, eligible=gated is not None, lines=text.count("\n"), chars=len(text),
             tokens_total_proxy=tot, paths_changed=gated[2] if gated else 0, central=central, upper=upper,
             share_central=round(central / tot, 4), share_upper=round(upper / tot, 4),
             ungated_central=ung[1] if ung else 0, census=census(text), same_file=0, not_same_file=0,
             unresolved=0, edit_ok=0, edit_bad=0, naive_edit_bad=0)
    if not ung:
        return r
    nai, checked = naive_rewrite(text).splitlines(), 0
    for old, nw, nv in zip(text.splitlines(), ung[0].splitlines(), nai):
        po = pn.path_field(old)
        if old == nw or not po or not nw.endswith(po[1]):
            continue
        a, b = os.path.join(repo, po[0]), os.path.join(repo, nw[: len(nw) - len(po[1])])
        if os.path.exists(a) and os.path.exists(b):
            r["same_file" if os.path.samefile(a, b) else "not_same_file"] += 1
        else:
            r["unresolved"] += 1
        ho, hn, hv = _hit_rest(old), _hit_rest(nw), _hit_rest(nv)
        if ho and hn and hv and checked < sample and os.path.isfile(a):
            checked += 1
            try:
                with open(a, errors="replace") as fh:
                    actual = fh.read().splitlines()[ho[1] - 1]
            except (OSError, IndexError):
                continue
            r["edit_ok" if hn[0] == actual else "edit_bad"] += 1
            r["naive_edit_bad"] += hv[0] != actual
    return r


def find_probe(repo: str) -> dict:
    """Does any installed ``find`` print ``//`` for a single trailing slash? (control: one typed ``//``)"""
    out = {}
    for name in ("/usr/bin/find", "bfs", "gfind"):
        exe = shutil.which(name)
        if not exe:
            continue
        single = _run([exe, "cli/assets/gateway/app/", "-maxdepth", "1", "-type", "f"], repo).splitlines()
        typed = _run([exe, "cli/assets/gateway/app//", "-maxdepth", "1", "-type", "f"], repo).splitlines()
        out[name] = {"lines": len(single), "double_slash_for_one_trailing_slash": sum("//" in x for x in single),
                     "double_slash_when_typed": sum("//" in x for x in typed)}
    return out


def hazards() -> dict:
    """The rules left out of the library, shown to be wrong or worthless."""
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "real", "sub"))
        for rel, body in (("real/x", "inside real"), ("x", "outside")):
            with open(os.path.join(d, rel), "w") as fh:
                fh.write(body)
        os.symlink(os.path.join(d, "real", "sub"), os.path.join(d, "link"))
        with open(os.path.join(d, "a\\b"), "w") as fh:
            fh.write("a file whose name holds a backslash")
        return {"dotdot_collapse_is_same_file": os.path.samefile(os.path.join(d, "link", "..", "x"), os.path.join(d, "x")),
                "backslash_name_exists_as_written": os.path.exists(os.path.join(d, "a\\b")),
                "backslash_name_exists_with_slash": os.path.exists(os.path.join(d, "a/b")),
                "backslash_chars_saved_by_conversion": 0}


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", default=os.getcwd())
    ap.add_argument("--sha", default="HEAD")
    ap.add_argument("--json-out")
    args = ap.parse_args(argv)
    repo = os.path.realpath(args.repo)
    sha = _run(["git", "rev-parse", args.sha], repo).strip()
    res = {"sha": sha, "fixtures": {k: measure(*v, repo) for k, v in build_fixtures(repo, sha).items()},
           "find_probe": find_probe(repo), "hazards": hazards()}
    print("sha", sha)
    for name, r in res["fixtures"].items():
        c = r["census"]
        print(f"{name:44} prov={r['provenance'] or '-':7} elig={r['eligible']!s:5} lines={r['lines']:6} "
              f"central={r['central']:5} upper={r['upper']:5} of~{r['tokens_total_proxy']:7} "
              f"({100 * r['share_central']:.1f}%..{100 * r['share_upper']:.1f}%) ungated={r['ungated_central']:5} "
              f"| same={r['same_file']} notsame={r['not_same_file']} unres={r['unresolved']} edit={r['edit_ok']}/{r['edit_bad']} "
              f"naive_bad={r['naive_edit_bad']} | lead={c['lead']} sep={c['sep']} mid={c['mid']} tail={c['tail']} "
              f"dotdot={c['dotdot']} bs={c['backslash']}")
    print("find_probe:", json.dumps(res["find_probe"]))
    print("hazards:", json.dumps(res["hazards"]))
    if args.json_out:
        with open(args.json_out, "w") as fh:
            json.dump(res, fh, indent=1, sort_keys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
