"""Layer: local unrolling of small constant-bound Python loops (fragment set, layer 1).

WHAT IT DOES
------------
`unroll(text)` finds `for` loops over `range(<int literals>)` or a literal tuple or list of at most
MAX_ITER items and replaces the loop by its body repeated once per item, with the loop variable
replaced by the item's own source text. It edits the source TEXT by line, never through
`ast.unparse`, so comments and layout outside the loops survive.

WHY IT IS A MEASUREMENT FIRST
-----------------------------
Unrolling copies the body N times; the loop header it removes is about 19 characters. So the text
usually GROWS, and a loop is rewritten only when the layer's own estimator (`layer_kit.est_tokens`)
says the result is shorter. Every loop seen is recorded with its before and after size and the
reason it was left alone, so the ceiling is read from counts, not guessed (see
docs/infra-savings/2026-12-21-fragment-set-loop-unroll.md).

SOUNDNESS (each rule has a test that fails without it)
------------------------------------------------------
A loop is left alone when its body has a break, continue, return, yield, await, call, nested
function, lambda, comprehension, walrus, import-star, nested loop, a global or nonlocal, a rebinding
or `del` of the loop variable, or an `else`; when the loop variable is read anywhere else in the
scope (unrolling leaves it unbound or at another value); when `range` is shadowed; when a body
statement spans lines (a dedent would change a string or a continuation); when the text has any
line separator Python's tokenizer does not use. Every rewrite is then checked: the new text is parsed
and its `ast.dump` must equal the original tree with exactly the loops expanded, else nothing changes.

Python only, stdlib `ast`. Pure: the output depends on the text alone, so a client that re-sends its
history every turn sees the same bytes every turn and the provider's cached prefix does not move.
Kill switch: CHEAPER_LAYER_LOOP_UNROLL=off|shadow|on (default off), CHEAPER_LAYERS_DISABLE=1,
x-cheaper-layers-off: loop_unroll|all. Nothing here is wired into the gateway.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import Any, Mapping, Optional

import layer_kit as lk

LAYER = "loop_unroll"
BASIS = "est_tokens_chars_over_3_5"
MAX_ITER = 8                      # spec 1.2: default threshold
MAX_TEXT_CHARS = 100_000
MAX_ELEM_CHARS = 40
LITERAL_HEADER = "x-cheaper-literal"
_EXOTIC = frozenset("\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029")   # separators ast and split("\n") disagree on
_NO_UNROLL = tuple(t for t in (
    ast.Break, ast.Continue, ast.Return, ast.Yield, ast.YieldFrom, ast.Await, ast.Call,
    ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef, ast.ListComp, ast.SetComp,
    ast.DictComp, ast.GeneratorExp, ast.NamedExpr, ast.Global, ast.Nonlocal, ast.For, ast.AsyncFor,
    ast.While, getattr(ast, "Match", None)) if t is not None)


@dataclass(frozen=True)
class Loop:
    line: int                     # 1-based line of the `for`
    n: int                        # iteration count; 0 when the bound is not a literal
    kind: str                     # "range" | "tuple" | "list" | ""
    before: int                   # characters of the loop's lines
    after: int                    # characters of its unrolled form; 0 when it could not be built
    skip: Optional[str]           # None = unrolled; else the first reason it was left alone

    @property
    def shrinks(self) -> bool:
        return self.after > 0 and lk.est_tokens(self.after) < lk.est_tokens(self.before)


@dataclass(frozen=True)
class Result:
    text: str
    loops: tuple = ()
    applied: int = 0
    tokens_avoided: int = 0       # est_tokens(old) - est_tokens(new); > 0 only when something changed
    parse_fail: bool = False
    unsafe_text: bool = False
    verify_fail: bool = False
    fault: bool = False


# ---------------------------------------------------------------------------- the loop bound


def _int_lit(node: Any) -> Optional[int]:
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if (isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd))
            and isinstance(node.operand, ast.Constant) and type(node.operand.value) is int):
        return -node.operand.value if isinstance(node.op, ast.USub) else node.operand.value
    return None


def _elem_ok(node: Any) -> bool:
    if isinstance(node, ast.Constant):
        v = node.value
        return v is None or isinstance(v, (bool, int, float, complex, str, bytes))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        c = node.operand
        return isinstance(c, ast.Constant) and type(c.value) in (int, float, complex)
    return False


def _iterations(node: ast.For, text: str, max_iter: int) -> tuple:
    """(kind, n, element source texts, reason). reason is None when the loop has a literal bound
    of 1..max_iter items."""
    it = node.iter
    if (isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "range"
            and not it.keywords and 1 <= len(it.args) <= 3):
        vals = [_int_lit(a) for a in it.args]
        if any(v is None for v in vals) or (len(vals) == 3 and vals[2] == 0):
            return "range", 0, None, "not_literal"
        r = range(*vals)
        try:
            n = len(r)
        except OverflowError:
            n = max_iter + 1
        if n == 0:
            return "range", 0, None, "empty"
        if n > max_iter:
            return "range", n, None, "too_many"
        texts = [str(v) for v in r]
    elif isinstance(it, (ast.Tuple, ast.List)):
        kind = "tuple" if isinstance(it, ast.Tuple) else "list"
        n = len(it.elts)
        if n == 0:
            return kind, 0, None, "empty"
        if n > max_iter:
            return kind, n, None, "too_many"
        if not all(_elem_ok(e) for e in it.elts):
            return kind, n, None, "non_constant_items"
        texts = [ast.get_source_segment(text, e) for e in it.elts]
        if any(t is None or "\n" in t for t in texts):
            return kind, n, None, "multiline_item"
        return kind, n, texts, (None if all(len(t) <= MAX_ELEM_CHARS for t in texts) else "item_too_long")
    else:
        return "", 0, None, "not_literal"
    return "range", n, texts, (None if all(len(t) <= MAX_ELEM_CHARS for t in texts) else "item_too_long")


# ----------------------------------------------------------------------------- the rewrite


def _build(node: ast.For, lines: list, texts: list, var: str) -> Any:
    """(new lines, before chars, after chars) for one loop, or a skip-reason string."""
    first, last = node.lineno, node.end_lineno
    if node.body[0].lineno <= first:
        return "inline_body"
    head = lines[first - 1]
    indent = head[:len(head) - len(head.lstrip(" \t"))]
    if len(indent.encode()) != node.col_offset:
        return "not_line_start"
    if (node.iter.end_lineno != first or node.target.lineno != first
            or head.rstrip().endswith("\\")):
        return "multiline_header"
    b0 = lines[node.body[0].lineno - 1]
    bind = b0[:len(b0) - len(b0.lstrip(" \t"))]
    if not (bind.startswith(indent) and len(bind) > len(indent)):
        return "ragged_indent"
    body = lines[first:last]
    for ln in body:
        if ln.strip() and not ln.startswith(bind):
            return "ragged_indent"
        if ln.rstrip().endswith("\\"):
            return "continuation"
    for stmt in node.body:
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.expr) and sub.end_lineno != sub.lineno:
                return "multiline_expr"
    spans: dict = {}
    for stmt in node.body:
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.Name) and sub.id == var and isinstance(sub.ctx, ast.Load):
                spans.setdefault(sub.lineno, []).append((sub.col_offset, sub.end_col_offset))
    out: list = []
    for t in texts:
        tb = t.encode()
        for k, ln in enumerate(body):
            sp = spans.get(first + 1 + k)
            if sp:
                b = ln.encode()
                for c0, c1 in sorted(sp, reverse=True):
                    b = b[:c0] + tb + b[c1:]
                ln = b.decode()
            out.append(indent + ln[len(bind):] if ln.strip() else ln)
    before = len("\n".join(lines[first - 1:last])) + 1
    return out, before, len("\n".join(out)) + 1


# ----------------------------------------------------------------------------- soundness


def _body_reason(node: ast.For, var: str) -> Optional[str]:
    if node.orelse:
        return "has_else"
    for stmt in node.body:
        for n in ast.walk(stmt):
            if isinstance(n, _NO_UNROLL):
                return "body_" + type(n).__name__.lower()
            if isinstance(n, ast.Name) and n.id == var and not isinstance(n.ctx, ast.Load):
                return "rebinds_var"
            if isinstance(n, ast.alias) and (n.asname or n.name.split(".")[0]) == var:
                return "rebinds_var"
            if isinstance(n, ast.ExceptHandler) and n.name == var:
                return "rebinds_var"
    return None


def _range_shadowed(tree: ast.AST) -> bool:
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id == "range" and not isinstance(n.ctx, ast.Load):
            return True
        if isinstance(n, ast.alias):
            if (n.asname or n.name.split(".")[0]) in ("range", "*"):
                return True
        elif getattr(n, "name", None) == "range" or getattr(n, "arg", None) == "range":
            return True
        elif isinstance(n, (ast.Global, ast.Nonlocal)) and "range" in n.names:
            return True
    return False


def _scope_reason(node: ast.For, var: str, parents: dict) -> Optional[str]:
    """Unrolling leaves `var` unbound (or at an earlier value) after the loop: refuse when
    anything else in the same scope reads it, or when a global or nonlocal names it."""
    scope: Any = node
    while scope in parents and not isinstance(
            scope, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda, ast.Module)):
        scope = parents[scope]
    inside = {id(n) for n in ast.walk(node)}
    for n in ast.walk(scope):
        if isinstance(n, ast.Name) and n.id == var and id(n) not in inside \
                and not isinstance(n.ctx, ast.Store):
            return "var_used_outside"
        if isinstance(n, (ast.Global, ast.Nonlocal)) and var in n.names:
            return "var_declared_outer"
    return None


# ------------------------------------------------------------------------------ verifying


class _Sub(ast.NodeTransformer):
    def __init__(self, var: str, elem: ast.AST) -> None:
        self.var, self.elem = var, elem

    def visit_Name(self, node: ast.Name) -> Any:
        if node.id == self.var and isinstance(node.ctx, ast.Load):
            return copy.deepcopy(self.elem)
        return node


class _Expand(ast.NodeTransformer):
    """The original tree with exactly the planned loops expanded: what the edited text must parse to."""

    def __init__(self, plan: dict) -> None:
        self.plan = plan

    def visit_For(self, node: ast.For) -> Any:
        spec = self.plan.get((node.lineno, node.col_offset))
        if spec is None:
            return self.generic_visit(node)
        var, elems = spec
        return [_Sub(var, el).visit(copy.deepcopy(s)) for el in elems for s in node.body]


def _expected(tree: ast.AST, plan: dict) -> str:
    return ast.dump(_Expand(plan).visit(copy.deepcopy(tree)))


def _apply(lines: list, edits: list) -> str:
    out = list(lines)
    for (first, last), new in sorted(edits, key=lambda e: e[0][0], reverse=True):
        out[first - 1:last] = new
    return "\n".join(out)


# ------------------------------------------------------------------------------ the entry


def _matches(new_text: str, tree: ast.AST, plan: dict) -> bool:
    try:
        return ast.dump(ast.parse(new_text)) == _expected(tree, plan)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False


def _mark(recs: list, cands: list, reason: str) -> None:
    for c in cands:
        recs[c[0]] = replace(recs[c[0]], skip=reason)


def _plan_of(cands: list) -> tuple:
    plan = {(c[1].lineno, c[1].col_offset): (c[3], c[4]) for c in cands}
    return plan, [((c[1].lineno, c[1].end_lineno), c[2]) for c in cands]


def _unroll(text: str, max_iter: int, kinds: Optional[frozenset] = None) -> Result:
    if len(text) > MAX_TEXT_CHARS or _EXOTIC.intersection(text):
        return Result(text, unsafe_text=True)
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return Result(text, parse_fail=True)
    fors = sorted((n for n in ast.walk(tree) if isinstance(n, ast.For)),
                  key=lambda n: (n.lineno, n.col_offset))
    if not fors:
        return Result(text)
    lines = text.split("\n")
    parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
    shadow: Optional[bool] = None
    recs: list = []
    cands: list = []
    for node in fors:
        kind, n, texts, why = _iterations(node, text, max_iter)
        if why is None and kinds is not None and kind not in kinds:
            why = "kind_filtered"        # the caller asked for other kinds of loop only
        if why is None:
            why = ("target_not_name" if not isinstance(node.target, ast.Name)
                   else "has_else" if node.orelse else None)
        if why is not None:
            recs.append(Loop(node.lineno, n, kind, 0, 0, why))
            continue
        var = node.target.id
        built = _build(node, lines, texts, var)
        if isinstance(built, str):
            recs.append(Loop(node.lineno, n, kind, 0, 0, built))
            continue
        new_lines, before, after = built
        why = _body_reason(node, var)
        if why is None and kind == "range":
            shadow = _range_shadowed(tree) if shadow is None else shadow
            why = "range_shadowed" if shadow else None
        why = why or _scope_reason(node, var, parents)
        loop = Loop(node.lineno, n, kind, before, after, why)
        if why is None and not loop.shrinks:
            loop = replace(loop, skip="grows")
        if loop.skip is None:
            try:
                elems = [ast.parse(t, mode="eval").body for t in texts]
            except SyntaxError:
                loop = replace(loop, skip="item_parse")
        recs.append(loop)
        if loop.skip is None:
            cands.append((len(recs) - 1, node, new_lines, var, elems))
    if not cands:
        return Result(text, tuple(recs))
    plan, edits = _plan_of(cands)
    new_text = _apply(lines, edits)
    ok = _matches(new_text, tree, plan)
    if not ok and len(cands) > 1:
        keep = [c for c in cands if _matches(
            _apply(lines, _plan_of([c])[1]), tree, _plan_of([c])[0])]
        _mark(recs, [c for c in cands if c not in keep], "verify_fail")
        cands = keep
        if cands:
            plan, edits = _plan_of(cands)
            new_text = _apply(lines, edits)
            ok = _matches(new_text, tree, plan)
    if not ok:
        _mark(recs, cands, "verify_fail")
        return Result(text, tuple(recs), verify_fail=True)
    saved = lk.est_tokens(len(text)) - lk.est_tokens(len(new_text))
    if saved < 1:
        _mark(recs, cands, "no_net_gain")
        return Result(text, tuple(recs))
    return Result(new_text, tuple(recs), applied=len(cands), tokens_avoided=saved)


def unroll(text: Any, *, max_iter: int = MAX_ITER, kinds: Optional[frozenset] = None) -> Result:
    """Unroll the small constant loops of Python source `text`. Pure and total: any fault, a
    syntax error or an unsafe text returns the caller's own text with a flag set."""
    if not isinstance(text, str):
        return Result("", fault=True)
    try:
        return _unroll(text, max_iter, kinds)
    except Exception:                      # a layer fault must never reach the request
        return Result(text, fault=True)


# ---------------------------------------------------------------------------------- memo

_MEMO: "OrderedDict[str, Result]" = OrderedDict()
_MEMO_LOCK = threading.Lock()
_MEMO_MAX_ENTRIES = 256
_MEMO_MAX_CHARS = 4_000_000
_memo_chars = 0


def memo_clear() -> None:
    global _memo_chars
    with _MEMO_LOCK:
        _MEMO.clear()
        _memo_chars = 0


def memo_size() -> tuple:
    with _MEMO_LOCK:
        return len(_MEMO), _memo_chars


def unroll_cached(text: str, *, max_iter: int = MAX_ITER) -> Result:
    """`unroll` memoized by content hash. A CPU saving only: the answer never depends on the memo."""
    global _memo_chars
    key = "%d:%s" % (max_iter, hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()) \
        if isinstance(text, str) else ""
    if not key:
        return unroll(text, max_iter=max_iter)
    with _MEMO_LOCK:
        hit = _MEMO.get(key)
        if hit is not None:
            _MEMO.move_to_end(key)
            return hit
    res = unroll(text, max_iter=max_iter)
    if not res.fault:
        with _MEMO_LOCK:
            if key not in _MEMO:
                _MEMO[key] = res
                _memo_chars += len(res.text)
            while _MEMO and (len(_MEMO) > _MEMO_MAX_ENTRIES or _memo_chars > _MEMO_MAX_CHARS):
                _, old = _MEMO.popitem(last=False)
                _memo_chars -= len(old.text)
    return res


# --------------------------------------------------------------------------- request seam
# Only python-tagged fences in user `text` blocks are ever rewritten, and only in a user message whose
# own words classify as explain, summarize or review (the code is not about to be edited by a model that
# quotes it back). A `tool_result` is never changed in any mode: a harness edits a file by exact string
# match on what the model was shown. Tool results are counted (chars of .py reads) so the reach is known.

_FENCE = re.compile(r"^(?P<tick>`{3,}|~{3,})[ \t]*(?P<tag>[A-Za-z0-9_+.-]*)[^\n]*\n"
                    r"(?P<code>.*?)^(?P=tick)[ \t]*$", re.M | re.S)
_PY_TAGS = frozenset({"python", "py", "python3", "py3"})
_CLASSES = frozenset({"summarize", "explain", "review"})


@dataclass
class LoopCtx:
    mode: str
    applied: bool
    tokens_avoided: int
    session: str
    detail: dict = field(default_factory=dict)


def _bump(acc: dict, key: str, n: int = 1) -> None:
    acc[key] = acc.get(key, 0) + n


def _scan_block(text: str, acc: dict, gate_ok: bool, apply: bool) -> tuple:
    """(new text, estimated tokens avoided). Counts every python fence; rewrites only when allowed."""
    spans = []
    for m in _FENCE.finditer(text):
        if m.group("tag").lower() not in _PY_TAGS:
            continue
        code = m.group("code")
        _bump(acc, "py_fences")
        _bump(acc, "py_fence_chars", len(code))
        if LITERAL_HEADER in code:
            _bump(acc, "literal_block")
            continue
        res = unroll_cached(code)
        for k, flag in (("parse_fail", res.parse_fail), ("unsafe_text", res.unsafe_text),
                        ("verify_fail", res.verify_fail), ("fault", res.fault)):
            if flag:
                _bump(acc, k)
        for lp in res.loops:
            _bump(acc, "loops")
            if lp.after:
                _bump(acc, "bounded")
            if lp.shrinks:
                _bump(acc, "shrinking")
            _bump(acc, "skip:" + lp.skip if lp.skip else "unrolled")
        if res.applied:
            if gate_ok:
                _bump(acc, "would_save_tokens", res.tokens_avoided)
                spans.append((m.start("code"), m.end("code"), res.text))
            else:
                _bump(acc, "class_gated")
    if not (apply and gate_ok and spans):
        return text, 0
    out = text
    for a, b, new in sorted(spans, reverse=True):
        out = out[:a] + new + out[b:]
    return out, max(0, lk.est_tokens(len(text)) - lk.est_tokens(len(out)))


def _py_reads(msgs: list) -> set:
    """tool_use ids whose input names a .py file: the tool_result that answers is Python source."""
    ids = set()
    for m in msgs:
        c = m.get("content") if isinstance(m, dict) else None
        for b in (c if isinstance(c, list) else ()):
            if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("input"), dict):
                p = b["input"].get("file_path") or b["input"].get("path")
                if isinstance(p, str) and p.endswith(".py") and isinstance(b.get("id"), str):
                    ids.add(b["id"])
    return ids


def _tool_result_chars(blk: dict) -> int:
    c = blk.get("content")
    if isinstance(c, str):
        return len(c)
    return sum(len(x["text"]) for x in c if isinstance(x, dict) and isinstance(x.get("text"), str)) \
        if isinstance(c, list) else 0


def _plan(body: dict, *, apply: bool) -> tuple:
    import task_class
    msgs = body["messages"]
    py_reads = _py_reads(msgs)
    acc: dict = {}
    new_msgs: Optional[list] = None
    saved = 0
    for i, m in enumerate(msgs):
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        content = m.get("content")
        gate_ok = task_class.classify_text(lk.content_text(content)).name in _CLASSES
        if isinstance(content, str):
            new_content, s = _scan_block(content, acc, gate_ok, apply)
        elif isinstance(content, list):
            new_blocks, changed, s = list(content), False, 0
            for j, b in enumerate(content):
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text" and isinstance(b.get("text"), str):
                    t, d = _scan_block(b["text"], acc, gate_ok, apply)
                    if t != b["text"]:
                        new_blocks[j], changed, s = {**b, "text": t}, True, s + d
                elif b.get("type") == "tool_result" and b.get("tool_use_id") in py_reads:
                    _bump(acc, "tool_result_py_blocks")
                    _bump(acc, "tool_result_py_chars", _tool_result_chars(b))
            new_content = new_blocks if changed else content
        else:
            continue
        if new_content is not content:
            new_msgs = list(msgs) if new_msgs is None else new_msgs
            new_msgs[i] = {**m, "content": new_content}
            saved += s
    if new_msgs is None:
        return body, acc, 0
    out = dict(body)
    out["messages"] = new_msgs
    return out, acc, saved


def _literal_header(headers: Any) -> bool:
    v = lk.header(headers, LITERAL_HEADER)
    return v is not None and v.strip().lower() not in ("", "0", "false", "off", "no")


def run(body: Any, *, mode: str, provider: str = "anthropic", headers: Any = None,
        session: str = "", sink: Any = None) -> tuple:
    """Returns (body, ctx). `off` reads nothing. `shadow` counts what `on` would do and returns the
    caller's own body. `on` returns a body whose only changed objects are the path to the rewritten
    messages. Any fault returns the caller's body."""
    if mode not in ("shadow", "on") or provider != "anthropic" or not lk.is_anthropic_messages(body):
        return body, None
    literal = _literal_header(headers)
    with lk.timed() as t:
        try:
            new_body, acc, saved = _plan(body, apply=(mode == "on" and not literal))
        except Exception:
            new_body, acc, saved = body, {"fault": 1}, 0
    if literal:
        acc["literal_header"] = 1
    applied = new_body is not body
    action = "apply" if applied else ("shadow" if mode == "shadow" else "skip:no_candidate")
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=action,
        est_tokens_avoided=saved if applied and saved > 0 else None,
        est_basis=BASIS if applied and saved > 0 else None, overhead_ms=t.ms, detail=dict(acc)))
    return new_body, LoopCtx(mode, applied, saved if applied else 0, session, acc)


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None) -> tuple:
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    return run(body, mode=mode, provider=provider, headers=headers, session=session, sink=sink)


def post_usage(ctx: Optional[LoopCtx], usage: Any, *, sink: Any = None, record_event: Any = None,
               model: str = "", request_id: Optional[str] = None) -> None:
    """Observe provider-reported input tokens (the denominator for the shadow counters) and, only in
    `on` and only when the provider reported usage, write one ledger row. Never a price: the writer
    values the tokens from the served model's own rate."""
    if ctx is None or not isinstance(usage, Mapping):
        return
    if usage.get("status") not in (None, 200) or usage.get("usage_source") != "body":
        return
    inp = usage.get("input_tokens")
    inp = inp if isinstance(inp, int) and not isinstance(inp, bool) else None
    lk.emit(sink, lk.LayerEvent(
        LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
        observed={"input_tokens": inp}, detail={"applied": ctx.applied}))
    if ctx.mode == "on" and ctx.applied and ctx.tokens_avoided > 0 and callable(record_event):
        try:
            record_event(LAYER, tokens_avoided=ctx.tokens_avoided, tokens_spent=0, model=model,
                         token_class="cache_read", request_id=request_id, session=ctx.session,
                         basis=BASIS, detail={k: v for k, v in ctx.detail.items()
                                              if k in ("py_fences", "loops", "unrolled")})
        except Exception:
            pass
