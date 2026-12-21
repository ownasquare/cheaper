#!/usr/bin/env python3
"""Read-only ceiling for format-CHAIN collapsing (format-collapse set, layer 1).

Counts chains of three or more `.format()` calls, repeated `%`, and one name reassigned from itself
(`s = s.format(..)`, `s = s % ..`, `s %= ..`) three or more times, and the estimated tokens that folding a
literal-argument chain into its one literal would save. A site counts as a saving only when the result is
shorter by `layer_kit.est_tokens`; a longer result is reported as `spent`, never as 0 saved. Stdlib `ast`,
reads source, writes nothing, executes none of the code it reads (it evaluates only `str.format` and `%`
on literals). Never calls `ast.unparse`. Reuses `fmt_simplify_ceiling` (size gate, literal test, corpora).

    python3 scripts/format_collapse_ceiling.py [--repo] [--stdlib] [--site-packages] [--history REF] [--json]
"""

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import sysconfig
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fmt_simplify_ceiling as fs  # noqa: E402  (est_tokens, const, corpus walkers)

est_tokens = fs.est_tokens
KINDS = ("call_chain", "percent_chain", "mixed_chain", "reassign_run", "reassign_run_gapped")
MIN_CHAIN = 3  # spec 1.3: a chain shorter than three formats is left intact
MAX_RESULT = 10_000
_WIDE = re.compile(r"\d{5,}")  # a width like %99999999d would build a huge string while we evaluate


def _links(node):
    """([(kind, node)] outermost first, base) for a run of `.format` calls and `%` operators."""
    out, cur = [], node
    while True:
        if isinstance(cur, ast.Call) and isinstance(cur.func, ast.Attribute) and cur.func.attr == "format":
            out.append(("format", cur))
            cur = cur.func.value
        elif isinstance(cur, ast.BinOp) and isinstance(cur.op, ast.Mod):
            out.append(("percent", cur))
            cur = cur.left
        else:
            return out, cur


def _payload(kind, nd):
    """What a link applies: (args, keywords) for `.format`, the right operand for `%` (or `%=`)."""
    if kind == "format":
        return nd.args, nd.keywords
    return nd.right if isinstance(nd, ast.BinOp) else nd.value


def _step(val, kind, nd):
    """One link applied to the str `val`, or None when it is not literal or cannot be evaluated."""
    if _WIDE.search(val):
        return None
    pay = _payload(kind, nd)
    try:
        if kind == "format":
            args, kws = pay
            if any(isinstance(a, ast.Starred) for a in args) or any(k.arg is None for k in kws):
                return None
            flags = [fs.const(a) for a in args] + [fs.const(k.value) for k in kws]
            if not all(f[0] for f in flags) or fs._simple_fields(val) is None:
                return None
            pos = [f[1] for f in flags[:len(args)]]
            return val.format(*pos, **{k.arg: f[1] for k, f in zip(kws, flags[len(args):])})
        lit, _partial, rhs = fs._right_values(pay)
        return val % rhs if lit else None
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        return None


def _fold(links, base):
    """The str a chain of literal-argument links evaluates to (links outermost first), else None."""
    if not (isinstance(base, ast.Constant) and isinstance(base.value, str)):
        return None
    val = base.value
    for kind, nd in reversed(links):
        val = _step(val, kind, nd)
        if not isinstance(val, str) or len(val) > MAX_RESULT:
            return None
    return val


def _names(*nodes):
    return {x.id for n in nodes for x in ast.walk(n) if isinstance(x, ast.Name)}


def _reassign(stmt):
    """(name, links outermost first) for `n = n.format(..)`, `n = n % ..` or `n %= ..`, else None.
    The arguments must not mention `n`: `s = s.format(s)` reads the counter being rewritten."""
    if isinstance(stmt, ast.AugAssign) and isinstance(stmt.op, ast.Mod) and isinstance(stmt.target, ast.Name):
        links, name = [("percent", stmt)], stmt.target.id
    elif isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
        links, base = _links(stmt.value)
        name = stmt.targets[0].id
        if not links or not (isinstance(base, ast.Name) and base.id == name):
            return None
    else:
        return None
    for kind, nd in links:
        pay = _payload(kind, nd)
        parts = list(pay[0]) + [k.value for k in pay[1]] if kind == "format" else [pay]
        if name in _names(*parts):
            return None
    return name, links


def _stmt_lists(tree):
    for n in ast.walk(tree):
        for field in ("body", "orelse", "finalbody"):
            v = getattr(n, field, None)
            if isinstance(v, list) and v and isinstance(v[0], ast.stmt):
                yield v


def runs_in(stmts):
    """(strict, gapped) runs of three or more reassignments of one name, as [(name, [indices])].
    Strict: directly consecutive statements. Gapped: other statements between, none of which mention the
    name (an upper bound; those gap statements may still return or raise)."""
    strict, gapped, cur, open_ = [], [], None, {}
    for i, s in enumerate(stmts):
        r = _reassign(s)
        name = r[0] if r else None
        if cur and cur[0] == name:
            cur[1].append(i)
        else:
            if cur and len(cur[1]) >= MIN_CHAIN:
                strict.append(cur)
            cur = (name, [i]) if name else None
        used = _names(s)
        for n in list(open_):
            if n != name and n in used:
                if len(open_[n]) >= MIN_CHAIN:
                    gapped.append((n, open_[n]))
                del open_[n]
        if name:
            open_.setdefault(name, []).append(i)
    if cur and len(cur[1]) >= MIN_CHAIN:
        strict.append(cur)
    gapped += [(n, ix) for n, ix in open_.items() if len(ix) >= MIN_CHAIN]
    return strict, gapped


def _span(lines, first, last):
    """The source text from the start of `first` to the end of `last` (both nodes)."""
    return fs._segment(lines, types.SimpleNamespace(
        lineno=first.lineno, end_lineno=last.end_lineno,
        col_offset=first.col_offset, end_col_offset=last.end_col_offset))


def _site(kind, length, str_base, res, old, line, new=None):
    return {"kind": kind, "length": length, "str_base": str_base, "literal": res is not None, "old": old,
            "new": new if new is not None else (repr(res) if res is not None else None), "line": line}


def _run_site(lines, stmts, name, ix):
    """A strict run as one site. It folds only when the statement just before the run is `name = "literal"`
    and every link of every statement evaluates; then the preceding assignment and the run become one."""
    first, last, res, old, lit = stmts[ix[0]], stmts[ix[-1]], None, None, False
    prev = stmts[ix[0] - 1] if ix[0] > 0 else None
    if (isinstance(prev, ast.Assign) and len(prev.targets) == 1 and isinstance(prev.targets[0], ast.Name)
            and prev.targets[0].id == name and isinstance(prev.value, ast.Constant)
            and isinstance(prev.value.value, str)):
        lit, val = True, prev.value.value
        for i in ix:
            for kind, nd in reversed(_reassign(stmts[i])[1]):
                val = _step(val, kind, nd)
                if not isinstance(val, str) or len(val) > MAX_RESULT:
                    val = None
                    break
            if val is None:
                break
        if val is not None:
            res, old = val, _span(lines, prev, last)
    old = old if old is not None else _span(lines, first, last)
    return _site("reassign_run", len(ix), lit, res, old, first.lineno,
                 new=f"{name} = {res!r}" if res is not None else None)


def analyze_source(src):
    """Every chain and run in `src` as dicts (kind, length, str_base, literal, old, new, line), or None."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    lines, sites, skip = src.encode("utf-8").splitlines(keepends=True), [], set()
    for node in ast.walk(tree):
        links, base = _links(node) if id(node) not in skip else ([], None)
        if not links:
            continue
        skip.update(id(n) for _k, n in links)
        kinds = {k for k, _ in links}
        kind = "call_chain" if kinds == {"format"} else "percent_chain" if kinds == {"percent"} else "mixed_chain"
        sites.append(_site(kind, len(links), isinstance(base, ast.Constant) and isinstance(base.value, str),
                           _fold(links, base), fs._segment(lines, node), node.lineno))
    for stmts in _stmt_lists(tree):
        strict, gapped = runs_in(stmts)
        sites += [_run_site(lines, stmts, n, ix) for n, ix in strict]
        sites += [_site("reassign_run_gapped", len(ix), False, None, _span(lines, stmts[ix[0]], stmts[ix[-1]]),
                        stmts[ix[0]].lineno) for _n, ix in gapped]
    return sites


def gain(site):
    """Estimated tokens saved by folding this site (negative when the fold is longer), None if not literal."""
    if not site["literal"] or site["new"] is None:
        return None
    return est_tokens(len(site["old"])) - est_tokens(len(site["new"]))


def _row():
    return {"sites": 0, "len1": 0, "len2": 0, "len3p": 0, "str_base_3p": 0, "literal_3p": 0, "net_3p": 0,
            "saved_3p": 0, "spent_3p": 0, "literal_2": 0, "net_2": 0, "saved_2": 0}


def _count(r, s):
    n, g = s["length"], gain(s)
    r["sites"] += 1
    r["len1"] += n == 1
    r["len2"] += n == 2
    if n == 2 and g is not None:
        r["literal_2"] += 1
        r["net_2"] += g > 0
        r["saved_2"] += max(0, g)
    if n >= MIN_CHAIN:
        r["len3p"] += 1
        r["str_base_3p"] += bool(s["str_base"])
        if g is not None:
            r["literal_3p"] += 1
            r["net_3p"] += g > 0
            r["saved_3p"] += max(0, g)
            r["spent_3p"] += max(0, -g)


def measure(sources, dedupe=False, examples=5):
    """Aggregate over (label, text) pairs. `dedupe` counts one site per (kind, source text): successive
    versions of a file repeat their chains, and the history corpus holds every version."""
    out = {"files": 0, "unparsed": 0, "chars": 0, "tokens": 0, "kinds": {k: _row() for k in KINDS}, "examples": []}
    seen, shown = set(), {}
    for label, src in sources:
        sites = analyze_source(src) if src is not None else None
        if sites is None:
            out["unparsed"] += 1
            continue
        out["files"] += 1
        out["chars"] += len(src)
        out["tokens"] += est_tokens(len(src))
        for s in sites:
            if dedupe and (s["kind"], s["old"]) in seen:
                continue
            seen.add((s["kind"], s["old"]))
            _count(out["kinds"][s["kind"]], s)
            if s["length"] >= MIN_CHAIN and shown.get(s["kind"], 0) < examples:
                shown[s["kind"]] = shown.get(s["kind"], 0) + 1
                out["examples"].append({"where": label, "line": s["line"], "kind": s["kind"], "length": s["length"],
                                        "literal": s["literal"], "old": s["old"][:120]})
    return out


def file_sources(paths):
    for p in paths:
        try:
            with open(p, "rb") as fh:
                yield p, fh.read().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            yield p, None


def history_sources(ref, cwd=HERE):
    """(label, text) for every distinct `.py` blob reachable from `ref`: one per blob id, label `sha8:path`."""
    objs = subprocess.check_output(["git", "rev-list", "--objects", ref], cwd=cwd, text=True)
    names = {}
    for ln in objs.splitlines():
        sha, _, path = ln.partition(" ")
        if path.endswith(".py"):
            names.setdefault(sha, path)
    if not names:
        return
    data = subprocess.run(["git", "cat-file", "--batch"], cwd=cwd, check=True, capture_output=True,
                          input=("\n".join(names) + "\n").encode()).stdout
    pos = 0
    while pos < len(data):
        eol = data.index(b"\n", pos)
        head = data[pos:eol].decode().split()
        if len(head) != 3:
            pos = eol + 1
            continue
        size = int(head[2])
        body, pos = data[eol + 1:eol + 1 + size], eol + size + 2
        try:
            yield f"{head[0][:8]}:{names[head[0]]}", body.decode("utf-8")
        except UnicodeDecodeError:
            yield f"{head[0][:8]}:{names[head[0]]}", None


def _rev(ref):
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", ref], cwd=HERE, text=True).strip()
    except (subprocess.CalledProcessError, OSError):
        return "unknown"


def totals(m):
    ks = m["kinds"].values()
    return {f: sum(r[f] for r in ks) for f in ("len3p", "literal_3p", "net_3p", "saved_3p", "spent_3p")}


def meets_threshold(name, m):
    """The build threshold from the doc: 10 net-positive literal chains of 3+ in the repo, else 0.01% of tokens."""
    t = totals(m)
    if name == "repo":
        return t["net_3p"] >= 10
    return m["tokens"] > 0 and 100.0 * t["saved_3p"] / m["tokens"] >= 0.01


def render(name, m):
    t = totals(m)
    share = 100.0 * t["saved_3p"] / m["tokens"] if m["tokens"] else 0.0
    lines = [f"{name} ({m.get('pin', '')}): {m['files']} files ({m['unparsed']} unparsed), {m['chars']:,} chars, "
             f"~{m['tokens']:,} est tokens"]
    for k in KINDS:
        r = m["kinds"][k]
        lines.append(f"  {k:19} sites {r['sites']:6}  len1 {r['len1']:6} len2 {r['len2']:5} len3+ {r['len3p']:4}"
                     f"  str-base3+ {r['str_base_3p']:4}  literal3+ {r['literal_3p']:3}  net+3+ {r['net_3p']:3}"
                     f"  saved {r['saved_3p']:4} spent {r['spent_3p']:4}  | len2 literal {r['literal_2']:3}"
                     f" net+ {r['net_2']:3} saved {r['saved_2']:4}")
    lines.append(f"  TOTAL 3+: {t['len3p']} chains, {t['literal_3p']} literal-only, {t['net_3p']} net-positive, "
                 f"{t['saved_3p']} est tokens saved ({share:.4f}% of the corpus), {t['spent_3p']} spent on longer folds;"
                 f" build threshold {'MET' if meets_threshold(name, m) else 'not met'}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", action="store_true", help="this repo's tracked .py files (working tree)")
    ap.add_argument("--stdlib", action="store_true", help="the running interpreter's standard library")
    ap.add_argument("--site-packages", action="store_true", help="installed third-party packages")
    ap.add_argument("--history", nargs="?", const="origin/dev", metavar="REF",
                    help="every distinct .py blob reachable from REF (default origin/dev), sites deduplicated")
    ap.add_argument("--exclude", action="append", default=[], metavar="TEXT", help="skip paths containing TEXT")
    ap.add_argument("--examples", action="store_true", help="print the first sites of three or more links")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not (a.repo or a.stdlib or a.site_packages or a.history):
        a.repo = True
    out = {}
    if a.repo:
        out["repo"] = measure(file_sources(fs.filter_paths(fs.repo_files(), a.exclude)))
        out["repo"]["pin"] = "HEAD " + _rev("HEAD")
    if a.history:
        out["history"] = measure(history_sources(a.history), dedupe=True)
        out["history"]["pin"] = f"{a.history} {_rev(a.history)}, distinct blobs"
    if a.stdlib:
        out["stdlib"] = measure(file_sources(fs.filter_paths(fs.tree_files(sysconfig.get_paths()["stdlib"]), a.exclude)))
        out["stdlib"]["pin"] = "Python " + sys.version.split()[0]
    if a.site_packages:
        out["site-packages"] = measure(file_sources(fs.filter_paths(
            fs.tree_files(sysconfig.get_paths()["purelib"], skip_dirs=("__pycache__",)), a.exclude)))
        out["site-packages"]["pin"] = "Python " + sys.version.split()[0]
    if a.json:
        print(json.dumps(out, indent=2, sort_keys=True))
    else:
        for name, m in out.items():
            print(render(name, m))
            if a.examples:
                for e in m["examples"]:
                    print(f"    {e['kind']} len {e['length']} literal={e['literal']} {e['where']}:{e['line']}  {e['old']!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
