"""repeat_pydetect: detectors and layer table of const_expr, const_table, fmt_spec, type_cache, sig_cache, comment_promote.

They run on the repeat_hoist engine (python-fenced blocks of the WHOLE request, in order, first copies in full, a later
copy depends only on earlier text). Thresholds are the owner's: const_expr, const_table, fmt_spec act from the FOURTH
occurrence; comment_promote only for a comment repeated MORE THAN TWICE; type_cache and sig_cache only after the first
full send (second occurrence on).

WIRE FORM: a later copy becomes `...  # same value as NAME above` (or `same type as`, `same signature as`, `repeat of "..."`)
naming the first occurrence. A signature becomes `(*_, **__):  # same signature as Cls.f above`, which stays valid Python.
fmt_spec is MEASURE-ONLY: a format spec lives inside an f-string where no reference form exists.

UNIQUE LABELS: a reference is only sound when it names ONE earlier thing. UniqueRepeatLayer never rewrites (or counts) a
copy once a DIFFERENT pattern with the same first-occurrence label has appeared above it (two variables called `x`
holding different values). It looks only at text above the copy, so later blocks never change an earlier result.
"""
from __future__ import annotations

import ast
import io
import re
import threading
import tokenize

import repeat_detect as rd
import repeat_hoist as rh
import text_edit as te

_FN = (ast.FunctionDef, ast.AsyncFunctionDef)
_SKIP_ANC = (ast.JoinedStr, ast.FormattedValue)


def _in_fstring(n, par) -> bool:
    while id(n) in par:
        n = par[id(n)]
        if isinstance(n, _SKIP_ANC):
            return True
    return False


def _is_num(n) -> bool:
    return isinstance(n, ast.Constant) and isinstance(n.value, (int, float, complex)) and not isinstance(n.value, bool)


def _const_tree(n) -> bool:
    if _is_num(n):
        return True
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
        return _const_tree(n.operand)
    return isinstance(n, ast.BinOp) and _const_tree(n.left) and _const_tree(n.right)


def _lit(n) -> bool:
    if isinstance(n, ast.Constant):
        return True
    if isinstance(n, (ast.Tuple, ast.List, ast.Set)):
        return all(_lit(e) for e in n.elts)
    if isinstance(n, ast.Dict):
        return all(k is not None and _lit(k) and _lit(v) for k, v in zip(n.keys, n.values))
    return isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub) and _lit(n.operand)


def _vlabel(n, par, data, starts) -> str:
    p = par.get(id(n))
    if isinstance(p, ast.Assign) and p.value is n and len(p.targets) == 1 and isinstance(p.targets[0], ast.Name):
        return p.targets[0].id
    if isinstance(p, ast.AnnAssign) and p.value is n and isinstance(p.target, ast.Name):
        return p.target.id
    return rd._short(rd._text(data, starts, n), 24)


def _value_render(ref: str) -> str:
    return "...  # same value as %s above" % ref


def const_expr(tree, data, starts):
    """A numeric constant expression such as `60 * 60 * 24`, the maximal one only."""
    par, out = te.parents(tree), []
    for n in ast.walk(tree):
        if isinstance(n, ast.BinOp) and _const_tree(n):
            p = par.get(id(n))
            if isinstance(p, (ast.BinOp, ast.UnaryOp)) and _const_tree(p) or _in_fstring(n, par):
                continue
            lo, hi = te.span(starts, n)
            if hi - lo >= 12:
                out.append(rh.Cand(("ce", ast.dump(n)), lo, hi, _vlabel(n, par, data, starts), _value_render))
    return out


def const_table(tree, data, starts):
    """A literal dict/list/tuple/set of constants (24+ chars) or a long string constant (30+ chars), maximal only."""
    par, out = te.parents(tree), []
    for n in ast.walk(tree):
        box = isinstance(n, (ast.Dict, ast.List, ast.Tuple, ast.Set)) and _lit(n)
        txt = isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) >= 30
        if not (box or txt) or _in_fstring(n, par):
            continue
        p = par.get(id(n))
        if isinstance(p, ast.Expr) or (isinstance(p, (ast.Dict, ast.List, ast.Tuple, ast.Set)) and _lit(p)):
            continue
        lo, hi = te.span(starts, n)
        if hi - lo >= (24 if box else 30):
            out.append(rh.Cand(("ct", ast.dump(n)), lo, hi, _vlabel(n, par, data, starts), _value_render))
    return out


def fmt_spec(tree, data, starts):
    """MEASURE-ONLY: an f-string format spec (`{x:>10.2f}`) or `format(x, "spec")`. No reference form is sound inside a
    replacement field, so repeats beyond the third are counted in skipped["measured_repeat"] and nothing is rewritten."""
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.FormattedValue) and n.format_spec is not None and hasattr(n, "lineno"):
            lo, hi = te.span(starts, n)
            out.append(rh.Cand(("fs", ast.dump(n.format_spec)), lo, hi, "spec", None))
        elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "format" and len(n.args) == 2
              and isinstance(n.args[1], ast.Constant) and isinstance(n.args[1].value, str)):
            lo, hi = te.span(starts, n)
            out.append(rh.Cand(("fs", "s:" + n.args[1].value), lo, hi, "spec", None))
    return out


def _scope_label(n, par, name: str) -> str:
    p = par.get(id(n))
    return "%s.%s" % (p.name, name) if isinstance(p, ast.ClassDef) else name


def type_cache(tree, data, starts):
    """A type annotation of 18+ chars seen before. Only a value-less field annotation (`name: Dict[str, int]`) is
    rewritten (`name: ...  # same type as Cls.other above`); parameter and return annotations are counted only."""
    par, out = te.parents(tree), []
    for n in ast.walk(tree):
        if isinstance(n, ast.AnnAssign):
            lo, hi = te.span(starts, n.annotation)
            if hi - lo < 18:
                continue
            nm = n.target.id if isinstance(n.target, ast.Name) else ""
            ok = n.value is None and nm
            out.append(rh.Cand(("ty", ast.dump(n.annotation)), lo, hi, _scope_label(n, par, nm or "field"),
                               (lambda ref: "...  # same type as %s above" % ref) if ok else None))
        elif isinstance(n, _FN):
            a = n.args
            for arg in list(a.posonlyargs) + list(a.args) + list(a.kwonlyargs) + [a.vararg, a.kwarg]:
                if arg is not None and arg.annotation is not None:
                    lo, hi = te.span(starts, arg.annotation)
                    if hi - lo >= 18:
                        out.append(rh.Cand(("ty", ast.dump(arg.annotation)), lo, hi, "%s(%s)" % (n.name, arg.arg), None))
            if n.returns is not None:
                lo, hi = te.span(starts, n.returns)
                if hi - lo >= 18:
                    out.append(rh.Cand(("ty", ast.dump(n.returns)), lo, hi, "%s() return" % n.name, None))
    return out


def _sig_span(fn, data, starts):
    """`(lparen, end of the header colon)` byte offsets of a def header, or None for anything unusual."""
    lo = te.off(starts, fn.lineno, fn.col_offset)
    i = data.find(fn.name.encode("utf-8"), lo)
    if i < 0:
        return None
    j = i + len(fn.name.encode("utf-8"))
    while data[j:j + 1] in (b" ", b"\t"):
        j += 1
    if data[j:j + 1] != b"(":
        return None
    region = data[j:te.off(starts, fn.body[0].lineno, fn.body[0].col_offset)].decode("utf-8")
    depth = 0
    try:
        for t in tokenize.generate_tokens(io.StringIO(region).readline):
            if t.type != tokenize.OP:
                continue
            if t.string in ("(", "[", "{"):
                depth += 1
            elif t.string in (")", "]", "}"):
                depth -= 1
            elif t.string == ":" and depth == 0:
                lines = region.splitlines(keepends=True)
                row, col = t.end
                return j, j + sum(len(x.encode("utf-8")) for x in lines[:row - 1]) + len(lines[row - 1][:col].encode("utf-8"))
    except (tokenize.TokenError, IndentationError, SyntaxError, IndexError):
        return None
    return None


def sig_cache(tree, data, starts):
    """A function whose parameters (names, annotations, defaults) and return annotation equal an earlier one: the header
    from `(` to the colon becomes `(*_, **__):  # same signature as Cls.f above`."""
    par, out = te.parents(tree), []
    for n in ast.walk(tree):
        if isinstance(n, _FN) and (n.args.args or n.args.kwonlyargs or n.args.posonlyargs):
            sp = _sig_span(n, data, starts)
            if sp is not None:
                key = ("sg", ast.dump(n.args), ast.dump(n.returns) if n.returns is not None else "", type(n).__name__)
                out.append(rh.Cand(key, sp[0], sp[1], _scope_label(n, par, n.name),
                                   lambda ref: "(*_, **__):  # same signature as %s above" % ref))
    return out


_CRIT = re.compile(r"\b(?:IMPORTANT|WARNING|CRITICAL)\b|\bNOTE:")


def comment_promote(tree, data, starts):
    """A comment carrying IMPORTANT / NOTE: / WARNING / CRITICAL. From the third identical copy on it becomes
    `# repeat of "<first 24 chars>..." above`; comments without a marker are never read."""
    src, out = data.decode("utf-8"), []
    try:
        for t in tokenize.generate_tokens(io.StringIO(src).readline):
            if t.type != tokenize.COMMENT or not _CRIT.search(t.string):
                continue
            norm = " ".join(t.string.lstrip("#").split())
            row, col = t.start
            line = data[starts[row - 1]:starts[row] if row < len(starts) else len(data)].decode("utf-8", "replace")
            lo = starts[row - 1] + len(line[:col].encode("utf-8"))
            hi = lo + len(t.string.encode("utf-8"))
            out.append(rh.Cand(("cm", norm), lo, hi, norm[:24],
                               lambda ref: '# repeat of "%s..." above' % ref))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return []
    return out


class UniqueRepeatLayer(rh.RepeatLayer):
    """A RepeatLayer that never rewrites a copy of a pattern once a DIFFERENT pattern with the same first-occurrence label
    has appeared above it. The rule looks only at text before the copy, so adding later blocks never changes an earlier
    result (prefix-stable); a reference "same as NAME above" then names one thing."""

    def __init__(self, name, detect, **kw) -> None:
        self.base = detect
        self._tl = threading.local()
        super().__init__(name, self._detect, **kw)

    @staticmethod
    def _clash(base, codes) -> dict:
        """key -> position `(block, byte)` of the earliest first occurrence of a different pattern with the same label."""
        first: dict = {}
        for bi, src in enumerate(codes):
            try:
                tree = ast.parse(src)
                data = src.encode("utf-8")
                cs = sorted(base(tree, data, te.line_starts(data)), key=lambda c: (c.start, -c.end))
            except Exception:
                continue
            for c in cs:
                first.setdefault(c.key, (c.label, (bi, c.start)))
        by_label: dict = {}
        for k, (lab, pos) in first.items():
            by_label.setdefault(lab, []).append((pos, k))
        out = {}
        for lab, rows in by_label.items():
            for pos, k in rows:
                others = [p for p, k2 in rows if k2 != k]
                if others:
                    out[k] = min(others)
        return out

    def _detect(self, tree, data, starts):
        tl = self._tl
        codes = getattr(tl, "codes", None)
        if codes is None:
            codes = [data.decode("utf-8")]
        if getattr(tl, "clash", None) is None:
            tl.clash, tl.next = self._clash(self.base, codes), 0
        bi = tl.next
        for i in range(tl.next, len(codes)):
            if codes[i].encode("utf-8") == data:
                bi = i
                break
        tl.next = bi + 1
        clash = tl.clash
        return [c for c in self.base(tree, data, starts) if c.key not in clash or not clash[c.key] < (bi, c.start)]

    def _plan(self, codes):
        self._tl.codes, self._tl.clash = codes, None
        try:
            return super()._plan(codes)
        finally:
            self._tl.codes = self._tl.clash = None

    def _single(self, src):
        self._tl.codes, self._tl.clash = None, None
        try:
            return super()._single(src)
        finally:
            self._tl.clash = None


# id -> (detector, threshold, measure_only, needles)
SPECS = {
    "const_expr": (const_expr, 3, False, ("+", "-", "*", "/", "<<", "%")),
    "const_table": (const_table, 3, False, ("{", "[", "(", '"', "'")),
    "fmt_spec": (fmt_spec, 3, True, ("{", "format(")),
    "type_cache": (type_cache, 1, False, (":", "->")),
    "sig_cache": (sig_cache, 1, False, ("def ",)),
    "comment_promote": (comment_promote, 2, False, ("IMPORTANT", "WARNING", "CRITICAL", "NOTE:")),
}


def build(name: str) -> rh.RepeatLayer:
    detect, threshold, measure_only, needles = SPECS[name]
    return UniqueRepeatLayer(name, detect, threshold=threshold, measure_only=measure_only, needles=needles)
