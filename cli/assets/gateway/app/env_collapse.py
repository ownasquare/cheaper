"""env_collapse: repeated lookups of ONE environment variable inside ONE Python function body.

A SHADOW MEASUREMENT AND AN EXACT-SPAN PLANNER, NOT A WIRED LAYER. Nothing calls this module, nothing here
defaults on, and the name is not in `layer_kit.LAYERS`. Read docs/infra-savings/2026-12-21-setnorm-set-env-collapse.md
first: it holds the break-even, the counts that decide whether a layer is worth building, and why v1 stays off.

What it reads (stdlib `ast`, Python only): `os.environ["K"]`, `os.environ.get("K"[, d])` and `os.getenv("K"[, d])`
with a string-literal key, three or more times with the identical call shape, directly in one function scope.
For each group it reports one verdict and, when the group is collapsible, the edits as exact character spans on
the ORIGINAL text. `ast.unparse` is never used: it reformats the block and drops comments. `ast` columns are
UTF-8 byte offsets, so a span is converted through the encoded line before it is sliced.

Two collapsible shapes, and nothing else:
  ok_bound     the first use is already `x = <lookup>` as a top-level statement and `x` is bound nowhere else:
               later lookups become `x`. No line is added.
  ok_new_line  one new line `name = <lookup>` goes before the top-level statement that holds the first use, and
               every use becomes `name`. The line is not in the file, so it must dominate every use: the first
               use has to be evaluated unconditionally by that statement.

Everything else is a named reason (`VERDICTS`) and is counted, never rewritten. No prompt text is stored: a
`Measure` holds counts, a hash and sizes. Never raises: a fault or a bound exceeded returns an empty result.
"""

from __future__ import annotations

import ast
import bisect
import builtins
import hashlib
import keyword
import re
from dataclasses import dataclass, field
from typing import Optional

import layer_kit as lk

NAME = "env_collapse"
MIN_USES = 3                          # the spec's threshold; docs/.../env-collapse.md checks it against the arithmetic
MAX_SOURCE_CHARS = 200_000            # past this the block is not analysed (bounded latency, fail closed)
CHARS_PER_TOKEN = (3.0, 3.5, 4.5)     # low, mid, high: no tokenizer exists on this Mac, so tokens are an estimate band
VERDICTS = ("ok_bound", "ok_new_line", "alias_form", "multi_scope", "fstring_use", "mutation_or_escape",
            "non_literal_default", "conditional_first_use", "inline_statement", "multiline_lookup",
            "name_collision")

_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef,
           ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
_WRITERS = {"putenv", "unsetenv", "setenv", "delenv"}
_READERS = {"get", "keys", "values", "items", "copy"}          # attributes of os.environ that only read
_LINE = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")      # the three newlines `ast` counts, and no others


def _is_os(n) -> bool:
    return isinstance(n, ast.Name) and n.id == "os"


def _is_environ(n) -> bool:
    return isinstance(n, ast.Attribute) and n.attr == "environ" and _is_os(n.value)


def _lit(n) -> Optional[str]:
    return n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else None


def lookup_of(node) -> Optional[tuple]:
    """(form, key) for a READ of the process environment, else None. form is `sub`, `get`, `getenv`, or `alias`
    (a bare `environ[...]` or `getenv(...)` after `from os import ...`). key is None unless it is a string literal.
    A subscript in a Store or Del context is a write, so it is not a lookup."""
    if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
        if _is_environ(node.value):
            return "sub", _lit(node.slice)
        if isinstance(node.value, ast.Name) and node.value.id == "environ":
            return "alias", _lit(node.slice)
    if isinstance(node, ast.Call):
        f, form = node.func, None
        if isinstance(f, ast.Attribute) and f.attr == "get" and _is_environ(f.value):
            form = "get"
        elif isinstance(f, ast.Attribute) and f.attr == "getenv" and _is_os(f.value):
            form = "getenv"
        elif isinstance(f, ast.Name) and f.id == "getenv":
            form = "alias"
        elif isinstance(f, ast.Attribute) and f.attr == "get" and isinstance(f.value, ast.Name) \
                and f.value.id == "environ":
            form = "alias"
        if form:
            ok = node.args and len(node.args) <= 2 and not node.keywords \
                and not any(isinstance(a, ast.Starred) for a in node.args)
            return form, (_lit(node.args[0]) if ok else None)
    return None


@dataclass
class Use:
    node: ast.AST
    form: str
    key: Optional[str]
    stmt: int                 # index of the top-level statement of the function body that holds it
    scope: Optional[int]      # None when directly in the function's own scope, else id() of the inner scope
    scope_is_def: bool
    in_fstring: bool          # `ast` positions inside an f-string are unreliable before Python 3.12


def _uses(fn) -> list:
    out: list = []

    def walk(node, idx, scope, is_def, fstr):
        for child in ast.iter_child_nodes(node):
            s, d, f = scope, is_def, fstr
            if isinstance(child, _SCOPES):
                s, d = id(child), isinstance(child, _DEFS)
            if isinstance(child, ast.JoinedStr):
                f = True
            lk = lookup_of(child)
            if lk is not None:
                out.append(Use(child, lk[0], lk[1], idx, s, d, f))
            walk(child, idx, s, d, f)

    for i, st in enumerate(fn.body):
        s = id(st) if isinstance(st, _SCOPES) else None
        walk(st, i, s, isinstance(st, _DEFS), False)
    return out


def _unsafe(fn) -> bool:
    """True when the function writes the process environment, or lets `os.environ` escape where it could be
    written (passed to a call, copied, aliased). The only accepted contexts for `os.environ` are a read
    subscript, `in` and `not in`, and `.get .keys .values .items .copy`. A string that names it
    (`patch.dict("os.environ", ...)`) counts as an escape."""
    parent = {c: p for p in ast.walk(fn) for c in ast.iter_child_nodes(p)}
    for n in ast.walk(fn):
        if _is_environ(n):
            p = parent.get(n)
            read = isinstance(p, ast.Subscript) and p.value is n and isinstance(p.ctx, ast.Load)
            view = isinstance(p, ast.Attribute) and p.attr in _READERS
            member = isinstance(p, ast.Compare) and any(n is c for c in p.comparators) \
                and all(isinstance(o, (ast.In, ast.NotIn)) for o in p.ops)
            if not (read or view or member):
                return True
        elif isinstance(n, ast.Attribute) and n.attr in _WRITERS:
            return True
        elif isinstance(n, ast.Name) and n.id in ("putenv", "unsetenv"):
            return True
        elif isinstance(n, ast.Constant) and n.value == "os.environ":
            return True
    return False


class _Src:
    """The original text, with the line table `ast` positions refer to."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.lines = _LINE.findall(text)
        self.starts, n = [], 0
        for ln in self.lines:
            self.starts.append(n)
            n += len(ln)

    def off(self, lineno: int, col_bytes: int) -> int:
        line = self.lines[lineno - 1]
        return self.starts[lineno - 1] + len(line.encode("utf-8")[:col_bytes].decode("utf-8", "ignore"))

    def span(self, node) -> Optional[tuple]:
        """(start, end) character offsets of an expression, or None when it spans lines."""
        if node.lineno != node.end_lineno:
            return None
        return self.off(node.lineno, node.col_offset), self.off(node.end_lineno, node.end_col_offset)


def _bindings(fn) -> dict:
    """How many times each identifier is bound anywhere under `fn` (parameters, targets, imports, inner defs,
    `except ... as`, match captures, and `global` or `nonlocal` declarations count double so they never read as once)."""
    c: dict = {}

    def add(name, k=1):
        if name:
            c[name] = c.get(name, 0) + k

    for n in ast.walk(fn):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            add(n.id)
        elif isinstance(n, ast.arg):
            add(n.arg)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n is not fn:
            add(n.name)
        elif isinstance(n, ast.ExceptHandler):
            add(n.name)
        elif isinstance(n, ast.alias):
            add((n.asname or n.name).split(".")[0])
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            for nm in n.names:
                add(nm, 2)
        elif isinstance(n, (ast.MatchAs, ast.MatchStar)):
            add(n.name)
        elif isinstance(n, ast.MatchMapping):
            add(n.rest)
    return c


def _unconditional(stmt, node) -> bool:
    """True when `stmt` evaluates `node` every time it runs, before anything it guards: a simple statement's
    own expression, an `if` or `while` test, a `for` iterable, a `with` item. A use inside a branch body, a
    conditional expression arm, a short-circuited operand, a chained comparison tail or a lambda is conditional."""
    if isinstance(stmt, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.Expr, ast.Return, ast.Raise, ast.Delete)):
        roots = [stmt]
    elif isinstance(stmt, ast.Assert):
        roots = [stmt.test]
    elif isinstance(stmt, (ast.If, ast.While)):
        roots = [stmt.test]
    elif isinstance(stmt, (ast.For, ast.AsyncFor)):
        roots = [stmt.iter]
    elif isinstance(stmt, (ast.With, ast.AsyncWith)):
        roots = [i.context_expr for i in stmt.items]
    else:
        return False
    parent = {c: p for p in ast.walk(stmt) for c in ast.iter_child_nodes(p)}
    n, inside = node, False
    while True:
        inside = inside or any(n is r for r in roots)
        p = parent.get(n)
        if p is None:
            return inside
        if (isinstance(p, ast.IfExp) and n is not p.test) or (isinstance(p, ast.BoolOp) and n is not p.values[0]) \
                or (isinstance(p, ast.Compare) and any(n is c for c in p.comparators[1:])) \
                or isinstance(p, (ast.Lambda, ast.comprehension)):
            return False
        n = p


def _const(n) -> bool:
    return isinstance(n, ast.Constant) or (isinstance(n, ast.UnaryOp) and isinstance(n.operand, ast.Constant))


def _free_name(key: str, taken: set) -> Optional[str]:
    base = re.sub(r"\W", "_", key).lower()
    if not base or base[0].isdigit():
        base = "v_" + base
    for cand in (base, base + "_"):
        if cand not in taken and not keyword.iskeyword(cand) and not hasattr(builtins, cand):
            return cand
    return None


@dataclass
class Group:
    func: str
    key: str
    form: str
    uses: list
    verdict: str = ""
    name: str = ""
    edits: list = field(default_factory=list)      # (start, end, new_text) on the original text
    fn_digest: str = ""                            # sha1 of the function's own text: one function, one count, across versions
    shape: str = ""                                # ast.dump of the lookup: form, literal key and default together

    @property
    def n(self) -> int:
        return len(self.uses)

    @property
    def saved(self) -> int:
        """Net characters this group's edits remove (negative when they add)."""
        return -sum(len(t) - (b - a) for a, b, t in self.edits)


def _verdict(src: _Src, fn, g: Group, taken: set) -> str:
    us = sorted(g.uses, key=lambda u: (u.node.lineno, u.node.col_offset))
    first = us[0]
    if first.form == "alias":
        return "alias_form"
    if any(u.scope is not None for u in us):
        return "multi_scope"
    if any(u.in_fstring for u in us):
        return "fstring_use"
    if _unsafe(fn):
        return "mutation_or_escape"
    if isinstance(first.node, ast.Call) and len(first.node.args) == 2 and not _const(first.node.args[1]):
        return "non_literal_default"
    spans = [src.span(u.node) for u in us]
    if None in spans:
        return "multiline_lookup"
    st = fn.body[first.stmt]
    if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name) \
            and st.value is first.node and _bindings(fn).get(st.targets[0].id) == 1:
        g.name = st.targets[0].id
        g.edits = [(a, b, g.name) for a, b in spans[1:]]
        return "ok_bound"
    if not _unconditional(st, first.node):
        return "conditional_first_use"
    line = src.lines[st.lineno - 1]
    indent = line.encode("utf-8")[:st.col_offset].decode("utf-8", "ignore")
    if indent.strip():
        return "inline_statement"
    g.name = _free_name(g.key, taken) or ""
    if not g.name:
        return "name_collision"
    nl = "\r\n" if line.endswith("\r\n") else "\r" if line.endswith("\r") else "\n"
    a, b = spans[0]
    g.edits = [(src.starts[st.lineno - 1], src.starts[st.lineno - 1], f"{indent}{g.name} = {src.text[a:b]}{nl}")]
    g.edits += [(a, b, g.name) for a, b in spans]
    return "ok_new_line"


def _functions(tree):
    def rec(node, prefix):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, _DEFS + (ast.ClassDef,)):
                q = f"{prefix}{ch.name}"
                if isinstance(ch, _DEFS):
                    yield q, ch
                yield from rec(ch, q + ".")
            else:
                yield from rec(ch, prefix)
    yield from rec(tree, "")


def _taken(tree) -> set:
    t = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            t.add(n.id)
        elif isinstance(n, ast.arg):
            t.add(n.arg)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            t.add(n.name)
        elif isinstance(n, ast.alias):
            t.add((n.asname or n.name).split(".")[0])
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            t.update(n.names)
    return t


@dataclass
class Measure:
    """Counts, a hash and sizes: never any text."""
    chars: int = 0
    digest: str = ""
    parse_failed: bool = False
    too_big: bool = False
    functions: int = 0
    lookups: int = 0                  # every recognised read of the environment, any key, once each
    dynamic: int = 0                  # reads whose key is not a string literal (cannot be grouped)
    groups: int = 0                   # shape groups with >= MIN_USES uses in one function: the raw repeat count
    by_verdict: dict = field(default_factory=dict)
    saved_chars: int = 0              # net characters removed if every collapsible group were collapsed
    lines_changed: int = 0            # existing lines an edit would touch (the quote-back surface)
    lines_added: int = 0              # new lines (each one shifts every line number below it)

    @property
    def collapsible(self) -> int:
        return self.by_verdict.get("ok_bound", 0) + self.by_verdict.get("ok_new_line", 0)

    def tokens_band(self) -> tuple:
        """(low, mid, high) token estimate of `saved_chars`: no tokenizer exists here, so a band, not a count."""
        return tuple(round(self.saved_chars / c, 1) for c in sorted(CHARS_PER_TOKEN, reverse=True))


def analyze(text, min_uses: int = MIN_USES) -> tuple:
    """(Measure, [Group]) for one block of Python source. Never raises; a fault gives an empty result.
    `min_uses` below the spec's three is for the break-even study only (a two-use group is reported, never planned)."""
    m = Measure()
    try:
        if not isinstance(text, str):
            return m, []
        m.chars = len(text)
        m.digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()
        if len(text) > MAX_SOURCE_CHARS:
            m.too_big = True
            return m, []
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            m.parse_failed = True
            return m, []
        reads = [lookup_of(n) for n in ast.walk(tree)]
        m.lookups = sum(1 for r in reads if r)
        m.dynamic = sum(1 for r in reads if r and r[1] is None)
        src, taken, groups = _Src(text), _taken(tree), []
        for qual, fn in _functions(tree):
            m.functions += 1
            by: dict = {}
            for u in _uses(fn):
                if u.key is not None:
                    by.setdefault((u.form, u.key, ast.dump(u.node)), []).append(u)
            for (form, key, shape), us in by.items():
                if len(us) < min_uses:
                    continue
                inner = {u.scope for u in us if u.scope is not None}
                if len(inner) == 1 and all(u.scope is not None for u in us) and us[0].scope_is_def:
                    continue                      # all inside one inner def: that def is analysed in its own right
                g = Group(qual, key, form, us, shape=shape)
                g.fn_digest = hashlib.sha1((ast.get_source_segment(text, fn) or qual).encode("utf-8", "replace")).hexdigest()
                g.verdict = _verdict(src, fn, g, taken)
                groups.append(g)
        m.groups = len(groups)
        for g in groups:
            m.by_verdict[g.verdict] = m.by_verdict.get(g.verdict, 0) + 1
        ok = [g for g in groups if g.verdict in ("ok_bound", "ok_new_line")]
        edits = [e for g in ok for e in g.edits]
        m.saved_chars = -sum(len(t) - (b - a) for a, b, t in edits)
        m.lines_added = sum(1 for a, b, _t in edits if a == b)
        m.lines_changed = len({bisect.bisect_right(src.starts, a) for a, b, _t in edits if a != b})
        return m, groups
    except Exception:                             # fail closed: a fault must never reach the request
        return Measure(chars=m.chars, digest=m.digest), []


def collapse(text) -> tuple:
    """(new_text, Measure): the collapsible groups applied as exact-span edits on the original text, or the
    original unchanged. The result must parse and must hold exactly the lookups it should, or nothing changes."""
    m, groups = analyze(text)
    ok = [g for g in groups if g.verdict in ("ok_bound", "ok_new_line")]
    edits = [e for g in ok for e in g.edits]
    if not edits:
        return text, m
    try:
        out = text
        for a, b, t in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
            out = out[:a] + t + out[b:]
        after, _ = analyze(out)
        if after.parse_failed or after.lookups != m.lookups - sum(len(g.uses) - 1 for g in ok):
            return text, m
        return out, m
    except Exception:
        return text, m


# ---------------------------------------------------------------------------- shadow measurement

_FENCE = re.compile(r"```[ \t]*(?:python3?|py)?[ \t]*\r?\n(.*?)```", re.S | re.I)
_NUMBERED = re.compile(r"^\s*\d+(?:\t|\u2192)")        # a file-read result: `    12<TAB>code`


def numbered(text: str) -> bool:
    """True for a file-read result whose lines carry `N<TAB>` prefixes. An inserted line would shift every number
    below it and break an exact-match edit, so the layer is inert on such text (and on `tool_result`, which it never reads)."""
    lines = [ln for ln in text.splitlines() if ln.strip()][:20]
    return len(lines) >= 2 and 2 * sum(1 for ln in lines if _NUMBERED.match(ln)) >= len(lines)


def mode_for(headers=None, env=None) -> str:
    """off, shadow or on, in the order `layer_kit.layer_mode` reads them (`CHEAPER_LAYERS_DISABLE`, the
    `x-cheaper-layers-off` header, then `CHEAPER_LAYER_ENV_COLLAPSE`). The name is not in `layer_kit.LAYERS`, so
    that function would answer `off` for it: this one reads the same switches without registering the name."""
    try:
        e = lk._default_env() if env is None else env
        if str(e.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in lk._TRUTHY:
            return "off"
        kill = lk.header(headers, lk.KILL_HEADER)
        if kill is not None and {p.strip().lower() for p in kill.split(",") if p.strip()} & {
                "all", "1", "true", "yes", NAME}:
            return "off"
        raw = str(e.get(lk.ENV_PREFIX + NAME.upper(), "off")).strip().lower()
        return raw if raw in lk.MODES else "off"
    except Exception:
        return "off"


def shadow(body, headers=None, env=None, sink=None) -> Optional[dict]:
    """Count what the layer would find in the fenced Python of the LAST user turn. Returns counts only (never any
    text) or None when the layer is off. It never edits `body`: `on` is accepted and behaves as `shadow`, because
    nothing in this module changes a request. `tool_result` is never read (`layer_kit.content_text` skips it) and
    line-numbered text is skipped, so the model's own edit anchors cannot be moved."""
    if mode_for(headers, env) == "off":
        return None
    try:
        with lk.timed() as t:
            agg = dict(blocks=0, line_numbered=0, parse_failed=0, groups=0, collapsible=0, saved_chars=0,
                       lines_added=0, lines_changed=0, by_verdict={})
            for code in _FENCE.findall(lk.last_user_text(body) if isinstance(body, dict) else ""):
                if numbered(code):
                    agg["line_numbered"] += 1
                    continue
                m, _groups = analyze(code)
                agg["blocks"] += 1
                agg["parse_failed"] += m.parse_failed
                agg["groups"] += m.groups
                agg["collapsible"] += m.collapsible
                agg["saved_chars"] += m.saved_chars
                agg["lines_added"] += m.lines_added
                agg["lines_changed"] += m.lines_changed
                for k, v in m.by_verdict.items():
                    agg["by_verdict"][k] = agg["by_verdict"].get(k, 0) + v
        agg["overhead_ms"] = round(t.ms, 3)
        mid = agg["saved_chars"] / CHARS_PER_TOKEN[1]
        lk.emit(sink, lk.LayerEvent(
            layer=NAME, mode="shadow", action="shadow", applied=False, overhead_ms=t.ms, detail=dict(agg),
            est_tokens_avoided=int(mid) if mid >= 1 else None,
            est_basis="net chars / 3.5; no tokenizer is available, and a rewrite adds a line the model must also read"))
        return agg
    except Exception:
        return None
