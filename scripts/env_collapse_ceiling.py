#!/usr/bin/env python3
"""Read-only ceiling for environment-variable lookup collapsing, measured on code and never on a request.

Corpora (no prompt, no transcript is read):
  history  every distinct `.py` blob reachable from any ref of this repository (`git rev-list --all --objects`),
           so each version of each function is seen once. `git log -p` hunks do not parse, blobs do.
  tree     any directory you name with --tree (the Python standard library, site-packages): a base rate for
           ordinary code, not for this repository.
  hunks    `git log --all -p` hunks, a regex cross-check of what a diff shown to the model carries.
  js       `.js .mjs .cjs .ts` blobs: `process.env.NAME` repeats per FILE. There is no JavaScript parser in the tree,
           so this is a count and never a collapse.
Every Python figure comes from `env_collapse.analyze` (stdlib `ast`), so the tests and this script share one reader.
A group is counted once per distinct (function text, call shape): an unchanged function in 200 commits is one function.
Run: python3 scripts/env_collapse_ceiling.py [--ref-all] [--tree DIR ...] [--no-js] [--no-hunks]
"""
import argparse
import collections
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli", "assets", "gateway", "app"))

import ast  # noqa: E402
import env_collapse as ec  # noqa: E402

JS_ENV = re.compile(r"process\.env\.([A-Za-z_][A-Za-z0-9_]*)|process\.env\[\s*['\"]([^'\"]+)['\"]\s*\]")
PY_LOOKUP = re.compile(r"""os\.(?:environ\[\s*["'][^"']+["']\s*\]|environ\.get\([^)\n]*\)|getenv\([^)\n]*\))""")


def git(*args, stdin=None, raw=False):
    p = subprocess.run(["git", *args], input=stdin, capture_output=True)
    if p.returncode:
        raise SystemExit(f"git {' '.join(args[:3])} failed ({p.returncode}): {p.stderr.decode()[:200]}")
    return p.stdout if raw else p.stdout.decode("utf-8", "replace")


def blobs(suffixes, required=True):
    """Text of every distinct blob whose path ends in one of `suffixes`, across every ref. With `required` (the default)
    an empty answer is a loud error, because a wrong repository must never read as a measured zero."""
    names = {}
    for line in git("rev-list", "--objects", "--all").splitlines():
        sha, _, path = line.partition(" ")
        if path.endswith(suffixes):
            names.setdefault(sha, path)
    if not names:
        if required:
            raise SystemExit(f"no blob ends in {suffixes}: wrong repository?")
        return []
    raw = git("cat-file", "--batch", stdin=("\n".join(names) + "\n").encode(), raw=True)
    out, i = [], 0
    while i < len(raw):
        j = raw.index(b"\n", i)
        _, _, size = raw[i:j].split()
        out.append(raw[j + 1:j + 1 + int(size)].decode("utf-8", "replace"))
        i = j + 1 + int(size) + 1
    if len(out) != len(names):
        raise SystemExit(f"cat-file returned {len(out)} blobs for {len(names)} names")
    return out


def tree_files(root, suffix=".py"):
    out = []
    for d, _dirs, files in os.walk(root):
        for f in sorted(files):
            if f.endswith(suffix):
                try:
                    with open(os.path.join(d, f), encoding="utf-8", errors="replace") as fh:
                        out.append(fh.read())
                except OSError:
                    pass
    if not out:
        raise SystemExit(f"no {suffix} file under {root}")
    return out


def sha(text):
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()


def _structure(text, r):
    """Unique function count, module-level lookups and the lookups that repeat ACROSS scopes (which v1 never touches)."""
    try:
        tree = ast.parse(text)
    except Exception:
        return
    uses = collections.defaultdict(collections.Counter)

    def walk(node, scope):
        for ch in ast.iter_child_nodes(node):
            s = scope
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)):
                r["functions"].add(sha(ast.get_source_segment(text, ch) or ch.name))
                s = scope + "." + ch.name
            lk = ec.lookup_of(ch)
            if lk and lk[1] is not None:
                uses[(lk[0], lk[1], ast.dump(ch))][s] += 1
                r["module_lookups"] += s == "<module>"
            walk(ch, s)

    walk(tree, "<module>")
    for k, c in uses.items():
        if sum(c.values()) >= ec.MIN_USES and len(c) >= 2:
            r["cross"].add((k, tuple(sorted(c.items()))))


def scan(texts):
    """Aggregate one Python corpus. Pure over `texts`, so a test can feed fixtures. Each distinct text counts once."""
    r = dict(blobs=0, dupes=0, parse_failed=0, too_big=0, chars=0, functions=set(), module_lookups=0,
             cross=set(), groups={})
    seen = set()
    for text in texts:
        h = sha(text)
        if h in seen:
            r["dupes"] += 1
            continue
        seen.add(h)
        r["blobs"] += 1
        r["chars"] += len(text)
        m, groups = ec.analyze(text, min_uses=1)
        r["parse_failed"] += m.parse_failed
        r["too_big"] += m.too_big
        if m.parse_failed or m.too_big:
            continue
        for g in groups:
            added = sum(1 for e in g.edits if e[0] == e[1])
            r["groups"].setdefault((g.fn_digest, g.form, g.key, g.shape),
                                   (g.n, g.verdict, g.saved, added, len(g.edits) - added))
        _structure(text, r)
    return r


def report(r, label):
    g = r["groups"]
    hist = collections.Counter(min(v[0], 5) for v in g.values())
    ok = ("ok_bound", "ok_new_line")
    lines = [f"== {label}: {r['blobs']} distinct blobs ({r['dupes']} duplicates skipped, {r['parse_failed']} did not parse, "
             f"{r['too_big']} too big), {r['chars']:,} chars, {len(r['functions']):,} distinct functions"]
    lines.append("   same-shape lookup groups per function, by size 1/2/3/4/5+: "
                 + "/".join(str(hist.get(i, 0)) for i in range(1, 6)))
    for floor in (2, 3):
        c = collections.Counter(v[1] for v in g.values() if v[0] >= floor)
        lines.append(f"   groups of {floor}+ by verdict: " + (", ".join(f"{k}={n}" for k, n in sorted(c.items())) or "none"))
    pick = [v for v in g.values() if v[0] >= ec.MIN_USES and v[1] in ok]
    saved, added, changed = sum(v[2] for v in pick), sum(v[3] for v in pick), sum(v[4] for v in pick)
    lo, mid, hi = (saved / c for c in sorted(ec.CHARS_PER_TOKEN, reverse=True))
    lines.append(f"   collapsible at {ec.MIN_USES}+: {len(pick)} groups; net {saved} chars = {lo:.1f}/{mid:.1f}/{hi:.1f} tokens "
                 f"(at {'/'.join(str(c) for c in sorted(ec.CHARS_PER_TOKEN, reverse=True))} chars per token); "
                 f"{added} lines added, {changed} existing spans edited")
    toks = r["chars"] / 3.5
    lines.append(f"   ceiling = {100 * saved / 3.5 / toks if toks else 0:.5f}% of this corpus's Python tokens (mid estimate)")
    by_fn = collections.defaultdict(list)
    for (fd, _form, key, _shape), v in g.items():
        by_fn[(fd, key)].append(v[0])
    mixed = sum(1 for ns in by_fn.values() if sum(ns) >= ec.MIN_USES and max(ns) < ec.MIN_USES)
    lines.append(f"   same variable {ec.MIN_USES}+ times in one function but in mixed call shapes: {mixed}")
    lines.append(f"   across scopes ({ec.MIN_USES}+ lookups of one shape in two or more scopes, never touched by v1): "
                 f"{len(r['cross'])}; lookups at module level: {r['module_lookups']}")
    return lines


def scan_hunks(log_text):
    """Hunks of a `git log -p` text (context and added lines only: what the model reads after the change). A regex
    cross-check, not a parse: it counts identical lookup text inside one hunk."""
    seen, out = set(), collections.Counter()
    for hunk in re.split(r"(?m)^@@.*$", log_text)[1:]:
        h = sha(hunk)
        if h in seen:
            continue
        seen.add(h)
        body = "\n".join(ln for ln in hunk.splitlines() if not ln.startswith("-"))
        found = collections.Counter(re.sub(r"\s+", "", m) for m in PY_LOOKUP.findall(body))
        out["hunks"] += 1
        top = max(found.values(), default=0)
        out["with_lookup"] += top >= 1
        out["repeat2"] += top >= 2
        out["repeat3"] += top >= 3
    return out


def scan_js(texts):
    """`process.env.NAME` repeats per file: a count only, since no JavaScript parser is in the tree."""
    out, seen = collections.Counter(), set()
    for t in texts:
        h = sha(t)
        if h in seen:
            continue
        seen.add(h)
        found = collections.Counter(a or b for a, b in JS_ENV.findall(t))
        out["files"] += 1
        top = max(found.values(), default=0)
        out["with_env"] += top >= 1
        out["name_x2"] += top >= 2
        out["name_x3"] += top >= 3
    return out


CAPS_KEY = re.compile(r"^[A-Z][A-Z0-9_]{2,}$")


def _mapping_read(n):
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args \
            and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str) and CAPS_KEY.match(n.args[0].value):
        return True
    return isinstance(n, ast.Subscript) and not isinstance(n.ctx, ast.Store) and isinstance(n.slice, ast.Constant) \
        and isinstance(n.slice.value, str) and bool(CAPS_KEY.match(n.slice.value))


def scan_mapping(texts):
    """The idiom this repository really uses: a mapping PARAMETER (`env.get("CHEAPER_X")`) rather than `os.environ`.
    Per distinct function, the most repeats of one ALL-CAPS literal key read from ANY mapping: an upper bound on what
    widening the reader to that idiom could find. Returns ({1..5: functions}, distinct functions)."""
    hist, seen = collections.Counter(), set()
    for text in texts:
        try:
            tree = ast.parse(text)
        except Exception:
            continue
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                h = sha(ast.get_source_segment(text, fn) or fn.name)
                if h in seen:
                    continue
                seen.add(h)
                c = collections.Counter(ast.dump(n) for n in ast.walk(fn) if _mapping_read(n))
                if c:
                    hist[min(max(c.values()), 5)] += 1
    return hist, len(seen)


JS_SCAN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "env_collapse_js_scan.js")


def scan_js_ast(texts):
    """Per distinct function reads of one `process.env` name, parsed by the acorn that ships inside Node (no package is
    added). Writes and a bare `process.env` are counted apart: a test that assigns `process.env.X` is not a lookup.
    Returns None when node or its bundled parser is missing, so a caller says "not measured" and never "zero"."""
    exe = shutil.which("node")
    if not exe:
        return None
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for i, t in enumerate(texts):
            paths.append(os.path.join(d, f"b{i:05d}.js"))
            with open(paths[-1], "w", encoding="utf-8") as fh:
                fh.write(t)
        p = subprocess.run([exe, "--expose-internals", JS_SCAN, *paths], capture_output=True, text=True)
    if p.returncode or not p.stdout.strip():
        return None
    return json.loads(p.stdout.strip().splitlines()[-1])


def lex_tokens(s):
    """A HIGH-side piece count of code text, since no tokenizer is available: every punctuation mark is a piece (a real
    BPE merges `("` and `")`), an identifier splits at its underscores and each `_word` is one piece. It over-counts the
    long lookup text, which favours the layer, so a break-even that survives it is not an artefact of a low estimate."""
    return len(re.findall(r"_?[A-Za-z]+|\d+|[^\sA-Za-z0-9_]", s))


def breakeven(lookup, name, indent=4, overhead=3):
    """Smallest number of lookups N that nets a saving, three ways.
    new line: `<indent><name> = <lookup>\\n` is added and N lookups become `name`.   N*(L-n) > line cost
    bound:    the first lookup is already `x = <lookup>` and N-1 later ones become `x`. (N-1)*(L-n) > 0
    Measured in characters (exact), in `lex_tokens` pieces (high-side) and in chars/3.5 (the gateway's own ratio, no +1)."""
    chars_line = indent + len(name) + 3 + len(lookup) + 1          # indent, name, " = ", lookup, newline
    rows = {"chars": (len(lookup), len(name), chars_line),
            "c35": (len(lookup) / 3.5, len(name) / 3.5, chars_line / 3.5),
            # one piece for newline plus indent, the name, one for "=", then the lookup
            "pieces": (lex_tokens(lookup), lex_tokens(name), 1 + lex_tokens(name) + 1 + lex_tokens(lookup))}
    out = {}
    for label, (L, n, cost) in rows.items():
        per = L - n
        out[label] = dict(L=round(L, 2), n=round(n, 2), line_cost=round(cost, 2), per_use=round(per, 2),
                          new_line=next((k for k in range(2, 99) if k * per > cost), None) if per > 0 else None,
                          bound=2 if per > 0 else None, net_at_3=round(3 * per - cost, 2))
    return out


BREAKEVEN_CASES = (
    ('os.environ.get("API_URL")', "api_url"),
    ('os.environ["API_URL"]', "api_url"),
    ('os.getenv("API_URL")', "api_url"),
    ('os.getenv("HOME")', "home"),
    ('os.environ.get("CHEAPER_GATEWAY_UPSTREAM_BASE_URL", "")', "cheaper_gateway_upstream_base_url"),
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", action="append", default=[], help="a directory of .py files (a base rate, not this repo)")
    ap.add_argument("--no-js", action="store_true")
    ap.add_argument("--no-hunks", action="store_true")
    args = ap.parse_args()
    head = git("rev-parse", "--verify", "HEAD^{commit}").strip()
    print(f"head {head} refs={len(git('for-each-ref', '--format=%(refname)').split())} min_uses={ec.MIN_USES}")
    for look, name in BREAKEVEN_CASES:
        print(f"break-even for {look} -> {name}: " + "; ".join(
            f"{k} per-use {v['per_use']} line {v['line_cost']} N={v['new_line']} (net at 3: {v['net_at_3']})"
            for k, v in breakeven(look, name).items()))
    py = blobs((".py",))
    print("\n".join(report(scan(py), "history (every distinct .py blob, all refs)")))
    mh, mn = scan_mapping(py)
    print(f"   widened to ANY mapping with an ALL-CAPS literal key (env.get(\"X\")): functions by most repeats 1/2/3/4/5+: "
          + "/".join(str(mh.get(i, 0)) for i in range(1, 6)) + f" of {mn} distinct functions")
    for t in args.tree:
        print("\n".join(report(scan(tree_files(t)), f"tree {t}")))
    if not args.no_hunks:
        h = scan_hunks(git("log", "--all", "--no-merges", "-p", "--format=%x00", "--", "*.py"))
        print(f"== hunks of `git log --all -p -- '*.py'`: {h['hunks']} distinct, {h['with_lookup']} carry a lookup, "
              f"{h['repeat2']} repeat an identical one twice, {h['repeat3']} three times")
    if not args.no_js:
        j = scan_js(blobs((".js", ".mjs", ".cjs", ".ts"), required=False))
        print(f"== javascript blobs: {j['files']} distinct, {j['with_env']} read process.env, "
              f"{j['name_x2']} read one name twice, {j['name_x3']} three times (a regex count per FILE, writes included)")
        a = scan_js_ast(blobs((".js", ".mjs", ".cjs"), required=False)) if j["files"] else None
        print("== javascript by acorn, per distinct function: "
              + ("not measured (no JavaScript blob, or node or its bundled parser is missing)" if a is None else
                 f"{a['files']} files ({a['failed']} did not parse), {a['functions']} functions; most reads of one name "
                 f"0/1/2/3/4/5+: " + "/".join(str(a['readsHist'].get(str(i), 0)) for i in range(6))
                 + f"; 3+ reads by whether the function also writes or lets process.env escape: {a['eligibleHist']}"))


if __name__ == "__main__":
    main()
