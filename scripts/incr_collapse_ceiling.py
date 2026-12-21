#!/usr/bin/env python3
"""Read-only ceiling for local increment-run collapsing (format-collapse set, layer 4: incr_collapse).

Counts, with stdlib `ast` only, runs of three or more consecutive statements that add or subtract
integer literals on ONE name (`n += 1; n += 1; n += 1`, or `n = n + 1` three times) with nothing but
whitespace between them, and the estimated tokens that the one replacement (`n += 3`) would save. A
run is a saving only when the replacement is shorter by `layer_kit.est_tokens`, the gate the layer
would apply. Reads source, writes nothing, executes none of it, never calls `ast.unparse`. `--js` is
a line-regex SHADOW count: no JavaScript parser is in the tree.

    python3 scripts/incr_collapse_ceiling.py [--repo] [--stdlib] [--site-packages] [--history] [--js] [--json]

Excluded from the ceiling, and counted by name: pairs (the three-statement guardrail), attribute and
subscript targets (a property or `__getitem__` runs once per statement), float literals (float addition is
not associative), a run that mixes `+=` with `x = x + n`, and a run with a comment inside it.
"""

import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import sysconfig

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))
import fmt_simplify_ceiling as fc  # noqa: E402  (the shared corpora: repo_files, tree_files, filter_paths)
import layer_kit  # noqa: E402  (est_tokens is the layer's own size gate)

est_tokens = layer_kit.est_tokens
MIN_RUN = 3
CATEGORIES = ("eligible", "pair", "attr_sub", "float", "mixed_form", "commented")
_CTX = re.compile(r"ctx=(?:Load|Store)\(\)")


def _sign(node):
    return 1 if isinstance(node, (ast.Add, ast.UAdd)) else -1


def _num(node):
    """("int", value) for an int literal (a signed one too), ("float", None) for float/complex, else (None, None)."""
    sign = 1
    while isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        sign *= _sign(node.op)
        node = node.operand
    if isinstance(node, ast.Constant) and type(node.value) is int:  # a bool is not an int here
        return "int", sign * node.value
    if isinstance(node, ast.Constant) and type(node.value) in (float, complex):
        return "float", None
    return None, None


def _target(node):
    """(kind, key) for a target a run can be keyed on, else None. The key ignores Load/Store."""
    if isinstance(node, ast.Name):
        return "name", node.id
    if isinstance(node, (ast.Attribute, ast.Subscript)):
        return ("attr" if isinstance(node, ast.Attribute) else "sub"), _CTX.sub("", ast.dump(node))
    return None


def classify(stmt):
    """(kind, key, form, num, delta) when `stmt` adds or subtracts a literal to one target, else None."""
    if isinstance(stmt, ast.AugAssign) and isinstance(stmt.op, (ast.Add, ast.Sub)):
        tgt, (num, v) = _target(stmt.target), _num(stmt.value)
        if tgt and num:
            return tgt[0], tgt[1], "aug", num, None if v is None else _sign(stmt.op) * v
    if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name)
            and isinstance(stmt.value, ast.BinOp) and isinstance(stmt.value.op, (ast.Add, ast.Sub))):
        name, b = stmt.targets[0].id, stmt.value
        if isinstance(b.left, ast.Name) and b.left.id == name:
            lit, sign = b.right, _sign(b.op)
        elif isinstance(b.right, ast.Name) and b.right.id == name and isinstance(b.op, ast.Add):
            lit, sign = b.left, 1  # `n = 1 + n`; `n = 1 - n` negates the counter and is not an increment
        else:
            return None
        num, v = _num(lit)
        if num:
            return "name", name, "assign", num, None if v is None else sign * v
    return None


def _start(n):
    return (n.lineno, n.col_offset)


def _end(n):
    return (n.end_lineno, n.end_col_offset)


def _span(lines, a, b):
    """Source text between (line, utf-8 byte column) a and b, taken from the original bytes."""
    (l1, c1), (l2, c2) = a, b
    if l1 == l2:
        raw = lines[l1 - 1][c1:c2]
    else:
        raw = lines[l1 - 1][c1:] + b"".join(lines[l1:l2 - 1]) + lines[l2 - 1][:c2]
    return raw.decode("utf-8", "replace")


def _gap(lines, prev, nxt):
    """"clean" when only whitespace, `;` or a line continuation lies between two statements."""
    between = _span(lines, _end(prev), _start(nxt))
    return "clean" if not between.strip(" \t\r\n\f;\\") else "comment"


def _build(lines, stmts, info):
    forms = {i[2] for i in info}
    form = forms.pop() if len(forms) == 1 else "mixed"
    num = "int" if all(i[3] == "int" for i in info) else "float"
    comment = any(_gap(lines, a, b) != "clean" for a, b in zip(stmts, stmts[1:]))
    first = stmts[0]
    tnode = first.target if isinstance(first, ast.AugAssign) else first.targets[0]
    t = _span(lines, _start(tnode), _end(tnode))
    total = sum(i[4] for i in info) if num == "int" else None
    new = None
    if total is not None:
        op, mag = ("+", total) if total >= 0 else ("-", -total)
        new = f"{t} = {t} {op} {mag}" if form == "assign" else f"{t} {op}= {mag}"
    return {"kind": info[0][0], "form": form, "num": num, "len": len(stmts), "comment": comment,
            "old": _span(lines, _start(first), _end(stmts[-1])), "new": new, "line": first.lineno,
            "net_zero": total == 0}


def _runs_in(lines, stmts):
    """Every maximal run of two or more consecutive statements that step one target by a literal."""
    info = [classify(s) for s in stmts]
    out, i = [], 0
    while i < len(stmts):
        if info[i] is None:
            i += 1
            continue
        j = i + 1
        while j < len(stmts) and info[j] is not None and info[j][:2] == info[i][:2]:
            j += 1
        if j - i >= 2:
            out.append(_build(lines, stmts[i:j], info[i:j]))
        i = j
    return out


def _gapped_in(stmts):
    """[(line, name, n)] for each name stepped by an int literal three or more times in ONE statement list,
    whatever lies between the statements. An upper bound on any merge, reads and branches ignored."""
    seen = {}
    for s in stmts:
        c = classify(s)
        if c and c[0] == "name" and c[3] == "int":
            seen.setdefault(c[1], []).append(s.lineno)
    return [(v[0], k, len(v)) for k, v in seen.items() if len(v) >= MIN_RUN]


def analyze_source(src, gapped=None):
    """Every run of two or more in `src` (a dict each), or None when the source does not parse.
    A list passed as `gapped` is filled with `_gapped_in` results."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    lines = src.encode("utf-8").splitlines(keepends=True)
    out = []
    for node in ast.walk(tree):
        for field in ("body", "orelse", "finalbody"):
            stmts = getattr(node, field, None)
            if isinstance(stmts, list) and len(stmts) >= 2 and isinstance(stmts[0], ast.stmt):
                out.extend(_runs_in(lines, stmts))
                if gapped is not None:
                    gapped.extend(_gapped_in(stmts))
    return out


def category(r):
    """Why a run is or is not a candidate. Only "eligible" runs are in the ceiling."""
    if r["len"] < MIN_RUN:
        return "pair"
    if r["kind"] != "name":
        return "attr_sub"
    if r["num"] == "float":
        return "float"
    if r["form"] == "mixed":
        return "mixed_form"
    return "commented" if r["comment"] else "eligible"


def gated(r):
    """Estimated tokens saved by the one replacement, 0 when it is not shorter by `est_tokens`."""
    if category(r) != "eligible":
        return 0
    return max(0, est_tokens(len(r["old"])) - est_tokens(len(r["new"])))


def file_sources(paths):
    for p in paths:
        try:
            with open(p, "rb") as fh:
                yield p, fh.read()
        except OSError:
            yield p, None


def history_sources():
    """(path, bytes) for every distinct .py blob reachable from any ref: each version of each file ever committed."""
    top = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=HERE, text=True).strip()
    objs = subprocess.check_output(["git", "rev-list", "--objects", "--all"], cwd=top, text=True).splitlines()
    blobs = {}
    for line in objs:
        sha, _, path = line.partition(" ")
        if path.endswith(".py"):
            blobs.setdefault(sha, path)
    proc = subprocess.Popen(["git", "cat-file", "--batch"], cwd=top, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        for sha, path in blobs.items():
            proc.stdin.write((sha + "\n").encode())
            proc.stdin.flush()
            head = proc.stdout.readline().split()
            if len(head) < 3 or head[1] != b"blob":
                continue
            data = proc.stdout.read(int(head[2]))
            proc.stdout.readline()
            yield path, data
    finally:
        proc.stdin.close()
        proc.wait()


def measure(sources, distinct=False):
    """Aggregate over (path, bytes) sources. `distinct` counts a run once however many file versions hold it."""
    out = {"files": 0, "unparsed": 0, "chars": 0, "tokens": 0, "files_with_eligible": 0,
           "cats": {c: 0 for c in CATEGORIES}, "net_positive": 0, "tokens_saved": 0, "chars_saved": 0,
           "net_zero": 0, "eligible_stmts": 0, "lens": {}, "examples": [], "gapped_lists": 0}
    seen = set()
    for path, raw in sources:
        try:
            src = raw.decode("utf-8")
        except (AttributeError, UnicodeDecodeError):
            out["unparsed"] += 1
            continue
        gapped = []
        runs = analyze_source(src, gapped)
        if runs is None:
            out["unparsed"] += 1
            continue
        out["gapped_lists"] += len(gapped)
        out["files"] += 1
        out["chars"] += len(src)
        out["tokens"] += est_tokens(len(src))
        hit = False
        for r in runs:
            c = category(r)
            key = hashlib.sha1((c + "\0" + r["old"]).encode()).hexdigest()
            if distinct and key in seen:
                continue
            seen.add(key)
            out["cats"][c] += 1
            if c == "eligible":
                hit = True
                _tally(out, path, r)
        out["files_with_eligible"] += hit
    return out


def _tally(out, path, r):
    g = gated(r)
    out["lens"][r["len"]] = out["lens"].get(r["len"], 0) + 1
    out["eligible_stmts"] += r["len"]
    out["net_zero"] += bool(r["net_zero"])
    out["chars_saved"] += max(0, len(r["old"]) - len(r["new"]))
    if g:
        out["net_positive"] += 1
        out["tokens_saved"] += g
    if len(out["examples"]) < 8:
        out["examples"].append({"path": path, "line": r["line"], "len": r["len"], "old": r["old"][:120]})


_JS = re.compile(r"^\s*(?:(?P<t1>[A-Za-z_$][\w$.]*)(?P<p1>\+\+|--)|(?P<p2>\+\+|--)(?P<t2>[A-Za-z_$][\w$.]*)"
                 r"|(?P<t3>[A-Za-z_$][\w$.]*)\s*(?P<o3>[+-])=\s*(?P<n3>\d+))\s*;?\s*$")


def js_step(line):
    """(target, signed step) for a line that is only `x++`, `--x` or `x += 3`, else None. A SHADOW test, not a parser."""
    m = _JS.match(line)
    if not m:
        return None
    if m.group("t1") or m.group("t2"):
        mark = m.group("p1") or m.group("p2")
        return (m.group("t1") or m.group("t2")), (1 if mark == "++" else -1)
    return m.group("t3"), int(m.group("n3")) * (1 if m.group("o3") == "+" else -1)


def js_runs(text):
    """[(old, new)] for each run of three or more adjacent lines that step one target by an integer."""
    lines, out, i = text.split("\n"), [], 0
    while i < len(lines):
        s = js_step(lines[i])
        if s is None:
            i += 1
            continue
        j = i + 1
        while j < len(lines) and (n := js_step(lines[j])) is not None and n[0] == s[0]:
            j += 1
        if j - i >= MIN_RUN:
            total = sum(js_step(x)[1] for x in lines[i:j])
            op, mag = ("+", total) if total >= 0 else ("-", -total)
            out.append(("\n".join(lines[i:j]), f"{s[0]} {op}= {mag};"))
        i = j
    return out


def measure_js(paths):
    out = {"files": 0, "chars": 0, "tokens": 0, "runs": 0, "tokens_saved": 0, "examples": []}
    for path, raw in file_sources(paths):
        try:
            text = raw.decode("utf-8")
        except (AttributeError, UnicodeDecodeError):
            continue
        out["files"] += 1
        out["chars"] += len(text)
        out["tokens"] += est_tokens(len(text))
        for old, new in js_runs(text):
            out["runs"] += 1
            out["tokens_saved"] += max(0, est_tokens(len(old)) - est_tokens(len(new)))
            out["examples"].append({"path": path, "old": old[:120]})
    return out


def render(name, m):
    c = m["cats"]
    share = 100.0 * m["tokens_saved"] / m["tokens"] if m["tokens"] else 0.0
    lines = [f"{name}: {m['files']} files ({m['unparsed']} unparsed), {m['chars']:,} chars, ~{m['tokens']:,} est tokens",
             f"  runs of 2 (below the guardrail) {c['pair']:5}",
             f"  upper bound, adjacency ignored: {m['gapped_lists']} statement lists step one name 3+ times by an int literal",
             f"  runs of 3+ excluded: attr/subscript {c['attr_sub']}, float {c['float']}, "
             f"mixed form {c['mixed_form']}, commented {c['commented']}",
             f"  ELIGIBLE runs of 3+ {c['eligible']:5} in {m['files_with_eligible']} files, {m['eligible_stmts']} statements, "
             f"lengths {dict(sorted(m['lens'].items()))}",
             f"  net-positive {m['net_positive']}, net-zero {m['net_zero']}, tokens saved {m['tokens_saved']} "
             f"({m['chars_saved']} chars) = {share:.5f}% of the corpus"]
    lines += [f"    {e['path']}:{e['line']} x{e['len']}: {e['old']!r}" for e in m["examples"]]
    return "\n".join(lines)


def render_js(m):
    share = 100.0 * m["tokens_saved"] / m["tokens"] if m["tokens"] else 0.0
    lines = [f"js shadow (line regex, not a parser): {m['files']} files, ~{m['tokens']:,} est tokens, "
             f"runs of 3+ {m['runs']}, tokens saved {m['tokens_saved']} = {share:.5f}%"]
    return "\n".join(lines + [f"    {e['path']}: {e['old']!r}" for e in m["examples"][:8]])


def _top():
    return subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=HERE, text=True).strip()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", action="store_true", help="this repo's tracked .py files")
    ap.add_argument("--stdlib", action="store_true", help="the interpreter's standard library (outside this repo)")
    ap.add_argument("--site-packages", action="store_true", help="installed third-party packages (outside this repo)")
    ap.add_argument("--stdlib-tests", action="store_true", help="the standard library WITH its test directories")
    ap.add_argument("--history", action="store_true", help="every distinct .py blob reachable from any ref")
    ap.add_argument("--js", action="store_true", help="shadow count over this repo's tracked .js, .mjs and .html")
    ap.add_argument("--exclude", action="append", default=[], metavar="TEXT", help="skip paths containing TEXT")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not (a.repo or a.stdlib or a.stdlib_tests or a.site_packages or a.history or a.js):
        a.repo = True
    res, paths = {}, sysconfig.get_paths()
    if a.repo:
        res["repo"] = measure(file_sources(fc.filter_paths(fc.repo_files(), a.exclude)))
    if a.history:
        res["history"] = measure(history_sources(), distinct=True)
    if a.stdlib:
        res["stdlib"] = measure(file_sources(fc.filter_paths(fc.tree_files(paths["stdlib"]), a.exclude)))
    if a.stdlib_tests:
        everything = fc.tree_files(paths["stdlib"], skip_dirs=("site-packages", "__pycache__"))
        res["stdlib+tests"] = measure(file_sources(fc.filter_paths(everything, a.exclude)))
    if a.site_packages:
        sp = fc.tree_files(paths["purelib"], skip_dirs=("__pycache__",))
        res["site-packages"] = measure(file_sources(fc.filter_paths(sp, a.exclude)))
    if a.js:
        names = subprocess.check_output(["git", "ls-files", "*.js", "*.mjs", "*.html"], cwd=_top(), text=True).split()
        res["js"] = measure_js([os.path.join(_top(), n) for n in names])
    if a.json:
        print(json.dumps(res, indent=2, sort_keys=True))
    else:
        for name, m in res.items():
            print(render_js(m) if name == "js" else render(name, m))
    return 0


if __name__ == "__main__":
    sys.exit(main())
