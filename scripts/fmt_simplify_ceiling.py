#!/usr/bin/env python3
"""Read-only ceiling for local format-string folding (constant-propagation set, layer 6).

Counts, with stdlib `ast` and `tokenize` only, the string-building sites whose inputs are all
literals, and the estimated tokens that replacing each with its one literal result would save.
A site counts as a saving only when the result is shorter by `layer_kit.est_tokens`, the same
gate the layer would apply. Reads source files, writes nothing, sends nothing, executes none of
the code it reads (the only thing evaluated is `str.format`, `%`, `+` and `*` on literals).

    python3 scripts/fmt_simplify_ceiling.py [--repo] [--stdlib] [--site-packages] [--json]

Shapes: `format_call` ("..".format(literals)), `percent` ("..%s" % literals), `fstring`
(f"{1}"), `fstring_noph` (an f prefix with no placeholder), `concat_add` ("a" + "b"),
`concat_mul` ("ab" * 50) and `implicit` (adjacent literals, "a" "b"). `partial_*` rows count
sites with SOME literal arguments; their figure is an upper bound before renumbering.
"""

import argparse
import ast
import io
import json
import os
import string
import subprocess
import sys
import sysconfig
import tokenize

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))
import layer_kit  # noqa: E402  (est_tokens is the layer's own size gate)

est_tokens = layer_kit.est_tokens
SHAPES = ("format_call", "percent", "fstring", "fstring_noph", "concat_add", "concat_mul", "implicit")
_SCALARS = (str, int, float, bool, type(None))
_MAX_RESULT = 10_000  # a literal longer than this is not a candidate (and "x" * 10**9 must not run)


def const(node):
    """(True, value) for a literal scalar (a signed number included), else (False, None)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, _SCALARS):
        return True, node.value
    if (isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd))
            and isinstance(node.operand, ast.Constant) and type(node.operand.value) in (int, float)):
        v = node.operand.value
        return True, (-v if isinstance(node.op, ast.USub) else v)
    return False, None


def strval(node):
    """The str a node evaluates to when it is built only from str literals, `+` and `* int`, else None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = strval(node.left), strval(node.right)
        return a + b if a is not None and b is not None else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        for s_node, n_node in ((node.left, node.right), (node.right, node.left)):
            s = strval(s_node)
            ok, n = const(n_node)
            if s is not None and ok and type(n) is int and 0 <= n and len(s) * n <= _MAX_RESULT:
                return s * n
    return None


def _simple_fields(tmpl):
    """[(field_name, spec, conversion)] when every field is a plain name or index, else None."""
    try:
        parsed = list(string.Formatter().parse(tmpl))
    except ValueError:
        return None
    out = []
    for _lit, name, spec, conv in parsed:
        if name is None:
            continue
        if "." in name or "[" in name:
            return None
        out.append((name, spec or "", conv))
    return out


def eval_joined(node):
    """The str of an f-string whose placeholders are all literal, else None."""
    parts = []
    for v in node.values:
        if isinstance(v, ast.Constant):
            parts.append(v.value)
            continue
        ok, val = const(v.value)
        if not ok:
            return None
        if v.conversion != -1:
            val = {115: str, 114: repr, 97: ascii}[v.conversion](val)
        spec = ""
        if v.format_spec is not None:
            spec = eval_joined(v.format_spec)
            if spec is None:
                return None
        try:
            parts.append(format(val, spec))
        except (ValueError, TypeError):
            return None
    return "".join(parts)


def _fstring_partial(node):
    """(literal placeholders, other placeholders, chars gained by inlining the literal ones)."""
    lit, other, gain = 0, 0, 0
    for v in node.values:
        if not isinstance(v, ast.FormattedValue):
            continue
        ok, val = const(v.value)
        spec = ""
        if ok and v.format_spec is not None:
            spec = eval_joined(v.format_spec)
            ok = spec is not None
        if not ok:
            other += 1
            continue
        try:
            if v.conversion != -1:
                val = {115: str, 114: repr, 97: ascii}[v.conversion](val)
            shown = format(val, spec)
        except (ValueError, TypeError):
            other += 1
            continue
        field = ("{" + ast.unparse(v.value) + ("!" + chr(v.conversion) if v.conversion != -1 else "")
                 + (":" + spec if spec else "") + "}")
        lit += 1
        gain += max(0, len(field) - len(shown))
    return lit, other, gain


def _right_values(node):
    """(literal?, partial?, value) for the right operand of `%`."""
    ok, val = const(node)
    if ok:
        return True, False, val
    if isinstance(node, ast.Tuple):
        flags = [const(e) for e in node.elts]
        if flags and all(f[0] for f in flags):
            return True, False, tuple(f[1] for f in flags)
        return False, any(f[0] for f in flags), None
    if isinstance(node, ast.Dict) and node.keys and all(k is not None for k in node.keys):
        kf = [const(k) for k in node.keys]
        vf = [const(v) for v in node.values]
        if all(f[0] for f in kf) and all(f[0] for f in vf):
            return True, False, {k[1]: v[1] for k, v in zip(kf, vf)}
        return False, any(f[0] for f in vf), None
    return False, False, None


def _segment(lines, node):
    l1, l2 = node.lineno - 1, node.end_lineno - 1
    if l1 == l2:
        raw = lines[l1][node.col_offset:node.end_col_offset]
    else:
        raw = lines[l1][node.col_offset:] + b"".join(lines[l1 + 1:l2]) + lines[l2][:node.end_col_offset]
    return raw.decode("utf-8", "replace")


def _string_tokens(segment):
    """([STRING token texts], True when the run holds a comment or an f/b prefix) for a literal's source."""
    toks, odd = [], False
    try:
        for t in tokenize.generate_tokens(io.StringIO("(" + segment + ")").readline):
            if t.type == tokenize.STRING:
                toks.append(t.string)
                prefix = t.string[: len(t.string) - len(t.string.lstrip("rRuUfFbB"))].lower()
                odd = odd or "f" in prefix or "b" in prefix
            elif t.type == tokenize.COMMENT:
                odd = True
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return [], True
    return toks, odd


def _split_literal(tok):
    i = 0
    while tok[i] not in "'\"":
        i += 1
    prefix, rest = tok[:i], tok[i:]
    quote = rest[:3] if rest[:3] in ("'''", '"""') else rest[0]
    return prefix, quote, rest[len(quote):-len(quote)]


def join_literals(toks, value):
    """The one literal that replaces adjacent literals: same prefix and quote join as text (a raw
    regex stays raw), anything else is `repr(value)`. Falls back to `repr(value)` unless the
    joined text evaluates to the original value (an octal escape can swallow the next digit)."""
    parts = [_split_literal(t) for t in toks]
    if len({(p, q) for p, q, _ in parts}) == 1:
        p, q, _ = parts[0]
        new = p + q + "".join(b for _, _, b in parts) + q
        try:
            if ast.literal_eval(new) == value:
                return new
        except (SyntaxError, ValueError):
            pass
    return repr(value)


def _partial_saving(old_src, args, kwargs, tmpl):
    """Upper bound, in chars, of inlining the literal arguments of a `.format` call (before renumbering)."""
    fields = _simple_fields(tmpl)
    if fields is None:
        return 0
    saved, used, auto = 0, {}, 0
    for name, spec, conv in fields:
        if name == "":
            key, auto = auto, auto + 1
        elif name.isdigit():
            key = int(name)
        else:
            key = name
        used.setdefault(key, []).append((name, spec, conv))
    for key, occ in used.items():
        arg = args.get(key) if isinstance(key, int) else kwargs.get(key)
        if arg is None:
            continue
        ok, val = const(arg[0])
        if not ok:
            continue
        gain = len(arg[1]) + 2  # the argument's own text and its ", "
        for name, spec, conv in occ:
            field = "{" + name + ("!" + conv if conv else "") + (":" + spec if spec else "") + "}"
            try:
                shown = format({"s": str, "r": repr, "a": ascii}.get(conv, lambda x: x)(val), spec)
            except (ValueError, TypeError):
                gain = None
                break
            gain += len(field) - len(shown)
        if gain is not None and gain > 0:
            saved += gain
    return saved


def analyze_source(src):
    """Every site in `src`: dicts with shape, literal (all inputs literal), old and new text."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    lines = src.encode("utf-8").splitlines(keepends=True)
    inside, skip = set(), set()  # parts of an f-string, and nodes under an already-folded site
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            for v in n.values:
                inside.add(id(v))
                if isinstance(v, ast.FormattedValue) and v.format_spec is not None:
                    inside.add(id(v.format_spec))
    sites = []

    def add(shape, node, literal, result, partial_gain=0, new=None, joins=0):
        old = _segment(lines, node)
        if new is None and result is not None:
            new = repr(result)
        sites.append({"shape": shape, "literal": literal, "partial_chars": partial_gain,
                      "old": old, "new": new, "line": node.lineno, "joins": joins})

    for node in ast.walk(tree):
        if id(node) in skip or id(node) in inside:
            continue
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format" \
                and isinstance(node.func.value, ast.Constant) and isinstance(node.func.value.value, str):
            tmpl = node.func.value.value
            if any(isinstance(a, ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords):
                add("format_call", node, False, None)
                continue
            flags = [const(a) for a in node.args] + [const(k.value) for k in node.keywords]
            if all(f[0] for f in flags) and _simple_fields(tmpl) is not None:
                try:
                    res = tmpl.format(*[f[1] for f in flags[:len(node.args)]],
                                      **{k.arg: f[1] for k, f in zip(node.keywords, flags[len(node.args):])})
                except (ValueError, TypeError, KeyError, IndexError, AttributeError):
                    res = None
                add("format_call", node, res is not None, res)
            else:
                gain = 0
                if any(f[0] for f in flags):
                    gain = _partial_saving(
                        None, {i: (a, ast.unparse(a)) for i, a in enumerate(node.args)},
                        {k.arg: (k.value, ast.unparse(k.value)) for k in node.keywords}, tmpl)
                add("format_call", node, False, None, gain)
            skip.update(id(c) for c in ast.walk(node) if c is not node)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) \
                and isinstance(node.left, ast.Constant) and isinstance(node.left.value, str):
            literal, partial, rhs = _right_values(node.right)
            res = None
            if literal:
                try:
                    res = node.left.value % rhs
                except (ValueError, TypeError, KeyError):
                    res = None
            gain = 0
            if partial and isinstance(node.right, ast.Tuple):
                gain = sum(len(ast.unparse(e)) + 2 for e in node.right.elts if const(e)[0])
            elif partial and isinstance(node.right, ast.Dict):
                gain = sum(len(ast.unparse(k)) + len(ast.unparse(v)) + 4
                           for k, v in zip(node.right.keys, node.right.values)
                           if k is not None and const(k)[0] and const(v)[0])
            add("percent", node, res is not None, res, gain)
            skip.update(id(c) for c in ast.walk(node) if c is not node)
        elif isinstance(node, ast.JoinedStr):
            holders = [v for v in node.values if isinstance(v, ast.FormattedValue)]
            if not holders:
                add("fstring_noph", node, True, "".join(v.value for v in node.values))
            else:
                res = eval_joined(node)
                gain = 0
                if res is None:
                    lit, other, g = _fstring_partial(node)
                    gain = g if lit and other else 0
                add("fstring", node, res is not None, res, gain)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mult)):
            res = strval(node)
            if res is not None:
                add("concat_add" if isinstance(node.op, ast.Add) else "concat_mul", node, True, res)
                skip.update(id(c) for c in ast.walk(node) if c is not node)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and hasattr(node, "end_lineno"):
            seg = _segment(lines, node)
            if seg[:1] in "'\"rRuU" and len(seg) > 2:
                toks, odd = _string_tokens(seg)
                if len(toks) >= 2 and not odd:
                    add("implicit", node, True, node.value, new=join_literals(toks, node.value),
                        joins=len(toks) - 1)
    return sites


def gated(site):
    """Estimated tokens saved when this site is folded, 0 when the fold would not be shorter."""
    if not site["literal"] or site["new"] is None:
        return 0
    return max(0, est_tokens(len(site["old"])) - est_tokens(len(site["new"])))


def measure(paths):
    """Aggregate over files: per-shape counts and gated savings, corpus size, files affected."""
    out = {"files": 0, "unparsed": 0, "chars": 0, "tokens": 0,
           "shapes": {s: {"sites": 0, "literal": 0, "net_positive": 0, "tokens_saved": 0,
                          "partial_sites": 0, "partial_tokens_ub": 0, "files": 0, "joins": 0} for s in SHAPES},
           "files_with_saving": 0}
    for path in paths:
        try:
            with open(path, "rb") as fh:
                src = fh.read().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            out["unparsed"] += 1
            continue
        sites = analyze_source(src)
        if sites is None:
            out["unparsed"] += 1
            continue
        out["files"] += 1
        out["chars"] += len(src)
        out["tokens"] += est_tokens(len(src))
        seen, saved_here = set(), 0
        for s in sites:
            row = out["shapes"][s["shape"]]
            row["sites"] += 1
            if s["literal"]:
                row["literal"] += 1
            g = gated(s)
            if g:
                row["net_positive"] += 1
                row["tokens_saved"] += g
                row["joins"] += s["joins"]
                saved_here += g
                seen.add(s["shape"])
            if s["partial_chars"]:
                row["partial_sites"] += 1
                row["partial_tokens_ub"] += int(s["partial_chars"] / 3.5)
        for shape in seen:
            out["shapes"][shape]["files"] += 1
        if saved_here:
            out["files_with_saving"] += 1
    return out


def repo_files():
    top = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=HERE, text=True).strip()
    names = subprocess.check_output(["git", "ls-files", "*.py"], cwd=top, text=True).split()
    return [os.path.join(top, n) for n in names]


def tree_files(root, skip_dirs=("site-packages", "test", "tests", "__pycache__", "idlelib")):
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for f in files:
            if f.endswith(".py"):
                yield os.path.join(base, f)


def filter_paths(paths, excludes):
    """The paths whose text contains none of `excludes`."""
    return [p for p in paths if not any(x in p for x in excludes)]


def render(name, m):
    lines = [f"{name}: {m['files']} files ({m['unparsed']} unparsed), {m['chars']:,} chars, "
             f"~{m['tokens']:,} est tokens, {m['files_with_saving']} files with a net-positive site"]
    total = 0
    for s in SHAPES:
        r = m["shapes"][s]
        total += r["tokens_saved"]
        lines.append(f"  {s:13} sites {r['sites']:6}  literal-only {r['literal']:5}  net-positive {r['net_positive']:5}"
                     f"  tokens saved {r['tokens_saved']:6}  partial sites {r['partial_sites']:5}"
                     f" (<= {r['partial_tokens_ub']} tokens)"
                     + (f"  joins {r['joins']} (~{3 * r['joins']} tokens at 3 per join)" if r["joins"] else ""))
    share = 100.0 * total / m["tokens"] if m["tokens"] else 0.0
    lines.append(f"  TOTAL tokens saved {total} = {share:.4f}% of the corpus")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", action="store_true", help="this repo's tracked .py files")
    ap.add_argument("--stdlib", action="store_true", help="the running interpreter's standard library (outside this repo)")
    ap.add_argument("--site-packages", action="store_true", help="installed third-party packages (outside this repo)")
    ap.add_argument("--exclude", action="append", default=[], metavar="TEXT",
                    help="skip files whose path contains TEXT (repeatable; e.g. a data file that dominates a corpus)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not (a.repo or a.stdlib or a.site_packages):
        a.repo = True

    result = {}
    if a.repo:
        result["repo"] = measure(filter_paths(repo_files(), a.exclude))
    if a.stdlib:
        result["stdlib"] = measure(filter_paths(tree_files(sysconfig.get_paths()["stdlib"]), a.exclude))
    if a.site_packages:
        result["site-packages"] = measure(filter_paths(
            tree_files(sysconfig.get_paths()["purelib"], skip_dirs=("__pycache__",)), a.exclude))
    if a.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for name, m in result.items():
            print(render(name, m))
    return 0


if __name__ == "__main__":
    sys.exit(main())
