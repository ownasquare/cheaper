#!/usr/bin/env python3
"""``alias_control`` step zero: can an import alias save tokens? (READ-ONLY)

Spec: ``docs/infra-savings/2026-12-21-dict-norm-set-spec.md`` section 6 ("keep a unique alias short, expand a
colliding one"). Before a layer is written this script measures, over a git ref of this repo's own Python, what that
policy and its only possible converse could save. It reads blobs with ``git`` and parses them with stdlib ``ast``.
It prints COUNTS only: never a name, a path or a line of source.

Three readings of the spec, all measured:

  A  keep a unique alias    a no-op by construction (``spec_decision``: nothing changes, 0 added)
  B  expand a colliding one ADDS tokens by construction (``spec_decision``); counted here: collisions inside one
                            file, and alias names bound to different targets in different files
  C  the converse           the only reading that can save: introduce a SHORTER alias and rewrite every use site.
                            Classes, chosen greedily one fresh alias at a time (a name no identifier in the file uses):
       R_plain    ``import json``        -> ``import json as a``    (rename every use of the root)
       R_from     ``from m import n``    -> ``... import n as a``
       R_realias  ``import x as long``   -> ``import x as a``
       Q_module   ``os.path.join(..)``   -> a new line ``import os.path as a``; uses become ``a.join(..)``
                  (the prefix must be a real stdlib module: ``importlib.util.find_spec``)
       Q_any      ``a = <prefix>``       -> a new binding for any ``root.attr`` prefix. NOT SOUND (a binding made once
                  can go stale), so it lives only in the "upper" plan and never in the "sound" figure.
     plus ``expand``: an alias LONGER than the name it binds, expanded (reading B's one saving case).

A rewrite is skipped, and counted by reason (first match wins), when the bound name: is bound to two different targets
(``multi_target``), lives in an ``__init__.py`` (``init_file``), is imported under ``try``/``if`` (``guarded``), is
shadowed in the file by a parameter, def, class, ``except ... as``, global or store (``shadowed``), or appears in a
short reference-like string such as ``getattr(m, "json")``, ``patch("a.b")`` or ``__all__`` (``string_ref``).

There is no tokenizer in the tree, so every token figure is a PROXY and three are printed, a bracket and not a
measurement: ``chars`` (len / 3.5, ``layer_kit.est_tokens``, the optimistic one), ``pieces`` (a 5-letter run is one
token, each punctuation mark one) and ``words`` (an identifier word is one token, so ``json`` -> ``a`` saves nothing).
Each estimator gets its own best plan, so none of the three is ever negative.

    python3 scripts/alias_ceiling.py --repo . --ref origin/dev
    python3 scripts/alias_ceiling.py --repo . --ref origin/dev --history
"""
from __future__ import annotations

import argparse
import ast
import builtins
import functools
import importlib.util
import itertools
import json
import keyword
import math
import re
import subprocess
import sys
from collections import Counter, defaultdict

CHARS_PER_TOKEN = 3.5  # layer_kit.est_tokens: "deliberately high", i.e. the optimistic direction for savings
ESTIMATORS = ("chars", "pieces", "words")
STDLIB = frozenset(getattr(sys, "stdlib_module_names", ()))  # Python 3.10+; empty before, so no Q_module is found
NO_FIND_SPEC = frozenset({"antigravity", "this"})  # importing these runs code with side effects
RESERVED = frozenset(keyword.kwlist) | frozenset(dir(builtins)) | {"self", "cls"}
CLASSES = ("R_plain", "R_from", "R_realias", "Q_module", "Q_any")
SOUND = frozenset({"R_plain", "R_from", "R_realias", "Q_module"})
REF_STRING = re.compile(r"[A-Za-z_][A-Za-z0-9_.:\[\], ]{0,79}")
GUARDS = tuple(t for t in (ast.Try, getattr(ast, "TryStar", None), ast.If) if t is not None)
WINDOWS = (50, 100, 200, 0)  # lines of a file, counted in whole top-level statements; 0 = the whole file


@functools.lru_cache(maxsize=1 << 16)
def tokens(s: str, how: str) -> float:
    """A token PROXY for ``s``: ``chars``, ``pieces`` or ``words`` (see the module docstring)."""
    if how == "chars":
        return len(s) / CHARS_PER_TOKEN
    newlines = s.count("\n")
    if how == "pieces":
        n = 0
        for m in re.finditer(r"[A-Za-z]+|\d+|[^\sA-Za-z\d]", s):
            t = m.group(0)
            n += math.ceil(len(t) / 5) if t[0].isalnum() else 1
        return n + newlines
    if how == "words":
        return len(re.findall(r"[A-Za-z0-9]+|[^\sA-Za-z0-9]", s)) + newlines
    raise ValueError(f"unknown estimator {how!r}")


def spec_decision(alias: str, target: str, uses: int, colliding: bool) -> dict:
    """Spec 6.2 as code. ``added_*`` is what the choice ADDS to the request (positive = costs tokens): nothing for
    keeping a unique alias, and ``uses * (cost(target) - cost(alias))`` for expanding a colliding one, which is
    positive whenever the alias is shorter than the name it stands for."""
    d = {"action": "expand" if colliding else "keep"}
    if not colliding:
        d["added_characters"] = 0
        d.update({f"added_{h}": 0.0 for h in ESTIMATORS})
        return d
    d["added_characters"] = uses * (len(target) - len(alias))
    for h in ESTIMATORS:
        d[f"added_{h}"] = uses * (tokens(target, h) - tokens(alias, h))
    return d


def p_edit_touched(frac: float, k: int) -> float:
    """Chance that a ``k``-line exact-match string holds at least one rewritten line, if rewritten lines were spread
    independently. An INFERENCE: real edits cluster near the code that uses the imports."""
    return 1.0 - (1.0 - frac) ** k


def alias_name_conflicts(defs) -> tuple[int, int]:
    """``defs`` is (alias, target) pairs from many files. -> (alias names, names bound to 2+ different targets)."""
    m = defaultdict(set)
    for alias, target in defs:
        m[alias].add(target)
    return len(m), sum(1 for t in m.values() if len(t) > 1)


@functools.lru_cache(maxsize=4096)
def stdlib_module(dotted: str) -> bool:
    root = dotted.split(".")[0]
    if root not in STDLIB or root in NO_FIND_SPEC:
        return False
    try:
        return importlib.util.find_spec(dotted) is not None
    except (ImportError, ValueError, AttributeError):
        return False


def _guarded(node, parents) -> bool:
    cur = parents.get(node)
    while cur is not None:
        if isinstance(cur, GUARDS):
            return True
        cur = parents.get(cur)
    return False


def _scan(tree):
    """-> (used, shadow, refs): every identifier the file uses, the ones a rename could be shadowed by, and the
    words of short reference-like string constants."""
    used, shadow, refs = set(), set(), set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            used.add(n.id)
            if not isinstance(n.ctx, ast.Load):
                shadow.add(n.id)
        elif isinstance(n, ast.arg):
            used.add(n.arg)
            shadow.add(n.arg)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            used.add(n.name)
            shadow.add(n.name)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            used.add(n.name)
            shadow.add(n.name)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            used.update(n.names)
            shadow.update(n.names)
        elif isinstance(n, ast.alias):
            used.add((n.asname or n.name).split(".")[0])
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and REF_STRING.fullmatch(n.value):
            refs.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", n.value))
    used |= refs
    return used, shadow, refs


def _free_aliases(used):
    for n in (1, 2):
        for t in itertools.product("abcdefghijklmnopqrstuvwxyz", repeat=n):
            a = "".join(t)
            if a not in used and a not in RESERVED:
                yield a


def _edit_text(c: dict, alias: str) -> tuple[str, str]:
    """(old, new): the text an alias adds to or changes on the import side. Its token cost is new minus old."""
    if c["cls"] in ("R_plain", "R_from"):
        return "", " as " + alias
    if c["cls"] == "R_realias":
        return c["written"], alias
    if c["cls"] == "Q_module":
        return "", f"import {c['real']} as {alias}\n"
    return "", f"{alias} = {c['written']}\n"


def _plan(cands, used, allow, how):
    """Greedy: each round give the best positive-gain candidate the next fresh alias."""
    free = _free_aliases(used)
    consumed, by_class, touched = set(), defaultdict(lambda: [0, 0, 0.0]), set()
    remaining = [c for c in cands if c["cls"] in allow]
    while remaining:
        alias = next(free, None)
        if alias is None:
            break
        best = None
        for c in remaining:
            live = [sid for sid in c["sites"] if sid not in consumed]
            if not live:
                continue
            old, new = _edit_text(c, alias)
            gain = (len(live) * (tokens(c["written"], how) - tokens(alias, how))
                    - (tokens(new, how) - tokens(old, how)))
            if gain > 1e-9 and (best is None or gain > best[0]):
                best = (gain, c, live)
        if best is None:
            break
        gain, c, live = best
        consumed.update(live)
        remaining = [x for x in remaining if x is not c]
        row = by_class[c["cls"]]
        row[0] += 1
        row[1] += len(live)
        row[2] += gain
        touched.update(c["sites"][sid] for sid in live)
        if c["cls"].startswith("R_"):
            touched.update(c["imp_lines"])
    return {"by_class": {k: list(v) for k, v in by_class.items()}, "touched": touched}


def analyse(src: str, *, is_init: bool = False):
    """One Python source -> raw counts and the best plans, or None when it does not parse."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        return None
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    used, shadow, refs = _scan(tree)

    stmts = names = dotted = 0
    kinds = Counter()
    binds = defaultdict(list)  # bound name -> [(kind, target, guarded, lineno)]
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        stmts += 1
        guarded = _guarded(node, parents)
        if isinstance(node, ast.Import):
            for a in node.names:
                names += 1
                dot = "." in a.name
                dotted += dot
                if a.asname:
                    kind, bound, target = ("import_dotted_as" if dot else "import_as"), a.asname, a.name
                else:
                    kind, bound, target = ("import_dotted" if dot else "import_plain"), a.name.split(".")[0], a.name.split(".")[0]
                binds[bound].append((kind, target, guarded, node.lineno))
                kinds[kind] += 1
        else:
            mod = "." * node.level + (node.module or "")
            for a in node.names:
                names += 1
                if a.name == "*":
                    kinds["from_star"] += 1
                    continue
                kind = "from_as" if a.asname else "from_plain"
                binds[a.asname or a.name].append((kind, mod + "." + a.name, guarded, node.lineno))
                kinds[kind] += 1

    sites, chains, chain_chars = [], 0, 0  # sites: (sid, root, parts-or-None, lineno)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in binds and isinstance(node.ctx, ast.Load):
            par = parents.get(node)
            if not (isinstance(par, ast.Attribute) and par.value is node):
                sites.append((len(sites), node.id, None, node.lineno))
        elif isinstance(node, ast.Attribute):
            par = parents.get(node)
            if isinstance(par, ast.Attribute) and par.value is node:
                continue
            parts, cur = [], node
            while isinstance(cur, ast.Attribute):
                parts.append(cur.attr)
                cur = cur.value
            if isinstance(cur, ast.Name) and cur.id in binds and isinstance(cur.ctx, ast.Load):
                parts.append(cur.id)
                parts.reverse()
                sites.append((len(sites), cur.id, tuple(parts), cur.lineno))
                chains += 1
                chain_chars += len(".".join(parts))

    coll = [e for e in binds.values() if len({x[1] for x in e}) > 1]
    skipped, cands, expand_n, expand_chars = Counter(), [], 0, 0
    for b, entries in binds.items():
        mine = [s for s in sites if s[1] == b]
        if not mine:
            continue
        kinds_b, targets = {e[0] for e in entries}, {e[1] for e in entries}
        reason = ("multi_target" if len(targets) > 1 else "init_file" if is_init
                  else "guarded" if any(e[2] for e in entries) else "shadowed" if b in shadow
                  else "string_ref" if b in refs else None)
        if reason:
            skipped[reason] += 1
            continue
        target = next(iter(targets))
        if not kinds_b & {"import_dotted", "import_dotted_as"}:
            cls = ("R_plain" if kinds_b <= {"import_plain"} else "R_from" if kinds_b <= {"from_plain"}
                   else "R_realias" if kinds_b <= {"import_as", "from_as"} else None)
            if cls:
                cands.append(dict(cls=cls, written=b, real=target, sites={s[0]: s[3] for s in mine},
                                  imp_lines={e[3] for e in entries}))
        if kinds_b <= {"import_as", "from_as", "import_dotted_as"}:  # reading B's one saving case
            exp = target.rsplit(".", 1)[-1] if kinds_b <= {"from_as"} else target
            if len(b) > len(exp) and exp.split(".")[0] not in used:
                expand_n += 1
                expand_chars += len(mine) * (len(b) - len(exp)) + len(" as ") + len(b)
        modlike = kinds_b <= {"import_plain", "import_dotted", "import_as", "import_dotted_as"}
        by_prefix = defaultdict(dict)
        for sid, _root, parts, ln in mine:
            for d in range(2, len(parts or ())):
                by_prefix[parts[:d]][sid] = ln
        for pre, ss in by_prefix.items():
            real = ".".join([target] + list(pre[1:])) if modlike else None
            cls = "Q_module" if real and stdlib_module(real) else "Q_any"
            cands.append(dict(cls=cls, written=".".join(pre), real=real, sites=ss, imp_lines=set()))

    plans = {(how, mode): _plan(cands, used, allow, how)
             for how in ESTIMATORS for mode, allow in (("sound", SOUND), ("upper", set(CLASSES)))}
    return dict(
        chars=len(src), nonblank=sum(1 for ln in src.splitlines() if ln.strip()),
        toks={h: tokens(src, h) for h in ESTIMATORS}, stmts=stmts, names=names, dotted=dotted, kinds=kinds,
        chains=chains, chain_chars=chain_chars, skipped=skipped, plans=plans, collisions=len(coll),
        collisions_unguarded=sum(1 for e in coll if not any(x[2] for x in e)),
        expand_n=expand_n, expand_chars=expand_chars,
        alias_defs=[(b, e[1]) for b, es in binds.items() for e in es
                    if e[0] in ("import_as", "from_as", "import_dotted_as")],
    )


def prefix_window(src: str, n: int) -> str:
    """The longest prefix of ``src`` made of whole top-level statements that end on or before line ``n``. It is the
    BEST case for a fragment, because it still carries the imports. ``n <= 0`` returns the whole source."""
    if n <= 0:
        return src
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        return ""
    end = 0
    for node in tree.body:
        if node.end_lineno is None or node.end_lineno > n:
            break
        end = node.end_lineno
    return "".join(src.splitlines(keepends=True)[:end])


def git(repo: str, *args: str, raw: bool = False):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, check=True)
    return r.stdout if raw else r.stdout.decode("utf-8", "replace")


def sources(repo: str, ref: str, history: bool):
    """[(path, text)]: every tracked ``.py`` at ``ref``, or every distinct ``.py`` blob in its history."""
    if not history:
        paths = [p for p in git(repo, "ls-tree", "-r", "--name-only", ref).splitlines() if p.endswith(".py")]
        return [(p, git(repo, "show", f"{ref}:{p}", raw=True).decode("utf-8", "replace")) for p in paths]
    blobs = {}
    for line in git(repo, "rev-list", "--objects", ref).splitlines():
        sha, _, path = line.partition(" ")
        if path.endswith(".py"):
            blobs[sha] = path
    return [(p, git(repo, "cat-file", "blob", sha, raw=True).decode("utf-8", "replace")) for sha, p in blobs.items()]


_SUMS = ("chars", "nonblank", "stmts", "names", "dotted", "chains", "chain_chars", "collisions",
         "collisions_unguarded", "expand_n", "expand_chars")


def aggregate(rows, total: int) -> dict:
    a = {"files": total, "parsed": len(rows), **{k: sum(r[k] for r in rows) for k in _SUMS}}
    a["kinds"] = dict(sum((r["kinds"] for r in rows), Counter()))
    a["skipped"] = dict(sum((r["skipped"] for r in rows), Counter()))
    a["toks"] = {h: sum(r["toks"][h] for r in rows) for h in ESTIMATORS}
    a["alias_names"], a["alias_names_conflicted"] = alias_name_conflicts(d for r in rows for d in r["alias_defs"])
    a["plans"] = {}
    for how in ESTIMATORS:
        a["plans"][how] = {}
        for mode in ("sound", "upper"):
            classes, net, touched, positive = {}, 0.0, 0, 0
            for r in rows:
                p = r["plans"][(how, mode)]
                file_net = sum(v[2] for v in p["by_class"].values())
                net += file_net
                touched += len(p["touched"])
                positive += file_net > 1e-9
                for cls, v in p["by_class"].items():
                    c = classes.setdefault(cls, [0, 0, 0.0])
                    c[0] += v[0]
                    c[1] += v[1]
                    c[2] += v[2]
            toks, nonblank = a["toks"][how], a["nonblank"]
            a["plans"][how][mode] = {
                "classes": classes, "net_tokens": net, "share": net / toks if toks else 0.0,
                "touched_lines": touched, "touched_frac": touched / nonblank if nonblank else 0.0,
                "files_positive": positive}
    return a


def measure(repo: str, ref: str, history: bool = False, windows=WINDOWS) -> dict:
    sha = git(repo, "rev-parse", ref).strip()
    srcs = sources(repo, sha, history)
    out = {"ref": sha[:12], "history": history, "sources": len(srcs), "windows": {}}
    for w in windows:
        rows = []
        for path, text in srcs:
            src = prefix_window(text, w)
            r = analyse(src, is_init=path.endswith("__init__.py")) if src.strip() else None
            if r:
                rows.append(r)
        out["windows"][str(w)] = aggregate(rows, len(srcs))
    return out


def format_text(res: dict) -> str:
    lines = [f"ref={res['ref']} history={res['history']} sources={res['sources']}"]
    for w, a in res["windows"].items():
        label = "whole file" if w == "0" else f"first {w} lines (whole statements)"
        lines += [
            f"[{label}] files={a['files']} parsed={a['parsed']} chars={a['chars']}",
            f"  import statements={a['stmts']} bound names={a['names']} dotted-name imports={a['dotted']} "
            f"kinds={dict(sorted(a['kinds'].items()))}",
            f"  qualified-name uses={a['chains']} ({a['chain_chars']} chars)",
            f"  reading B: collisions in one file={a['collisions']} (not guarded {a['collisions_unguarded']}); "
            f"alias names={a['alias_names']}, bound to different targets in different files={a['alias_names_conflicted']}",
            f"  aliases longer than their name, expanded: {a['expand_n']} saving {a['expand_chars']} chars",
            f"  rename skipped, by reason: {dict(sorted(a['skipped'].items()))}"]
        for how in ESTIMATORS:
            for mode in ("sound", "upper"):
                p = a["plans"][how][mode]
                cl = ", ".join(f"{c}={v[0]}a/{v[1]}u/{v[2]:.1f}" for c, v in sorted(p["classes"].items()))
                lines.append(
                    f"  {how:6s} {mode:5s} net={p['net_tokens']:.1f} tokens = {100 * p['share']:.3f}% of "
                    f"{a['toks'][how]:.0f}; files>0={p['files_positive']}; lines touched={p['touched_lines']} "
                    f"({100 * p['touched_frac']:.1f}%) [{cl}]  (a=aliases u=uses, then tokens)")
        if w == "0":
            f = a["plans"]["chars"]["sound"]["touched_frac"]
            lines.append("  chance a k-line exact-match string holds a rewritten line, if independent: "
                         + ", ".join(f"k={k}: {100 * p_edit_touched(f, k):.0f}%" for k in (1, 3, 5)))
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--ref", default="HEAD")
    ap.add_argument("--history", action="store_true", help="every distinct .py blob in the ref's history")
    ap.add_argument("--windows", default=",".join(map(str, WINDOWS)), help="comma list of line counts, 0 = whole file")
    ap.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    a = ap.parse_args(argv)
    res = measure(a.repo, a.ref, a.history, tuple(int(x) for x in a.windows.split(",")))
    print(json.dumps(res, sort_keys=True) if a.json else format_text(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
