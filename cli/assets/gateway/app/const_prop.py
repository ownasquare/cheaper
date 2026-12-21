"""Layer: local constant propagation across statements (constprop set, spec section 1).

WHAT IT DOES
------------
In fenced Python in a USER message, a name that is bound exactly once, by `NAME = <literal>` directly in a module
or function body, is replaced by that literal at every later use, when the literal is shorter than the name by
`layer_kit.est_tokens`: `TIMEOUT` becomes `30`. The assignment is KEPT: a fragment cannot show that a name is
unreferenced outside the block, so the saving is per use only. The edit is made on source spans (never by
`ast.unparse`), so comments, layout and quoting survive; every result is re-parsed and compared with the original
tree (VERIFICATION). It evaluates nothing: the evaluator slot (`partial_eval`, else `const_fold`) runs after it
and folds `30 * 2`. Nothing from an unmerged sibling is imported.

WHAT IT IS NOT
--------------
Not a `tool_result` rewriter: a harness copies `old_string` from what the model was shown, so a folded file read
could break an exact-match edit. Not a deleter. Not for other languages. A use inside an f-string, an annotation
or a match pattern is left alone, and so is any use whose literal would change meaning (`-5 ** 2`, `30.real`).

WHERE IT STANDS (prefix stability)
----------------------------------
`propagate(text)` is a pure function of the block, and the class gate is a pure function of one message's own
prose, so the client's re-sent history gives the same bytes every turn and the cached prefix does not move. The
memo is a bounded in-memory CPU cache keyed by SHA-256; an eviction cannot change an output. Nothing derived from a
prompt is written to disk.

VERIFICATION
------------
The new text must parse, and its `ast.dump` must equal the original tree with exactly the replaced `Name` nodes
swapped for the parse of their literal. Any difference, parse error or recursion returns the original text.

THE ACCOUNTING IS TOKENS ONLY
-----------------------------
`est_tokens_avoided` is saved characters over 4 (deliberately low), only in `on`, with `est_basis`. `shadow`
puts the would-be figure in `detail`, never in a field a savings table reads. Dollars are valued by the ledger.
"""

from __future__ import annotations

import ast
import hashlib
import io
import re
import threading
import tokenize
import warnings
from collections import Counter, OrderedDict
from dataclasses import dataclass
from typing import Any, Mapping, Optional

import layer_kit as lk
import task_class as tc

LAYER = "const_prop"
LITERAL_HEADER = "x-cheaper-literal"      # per-request full-fidelity marker (nothing has landed on dev yet)
LITERAL_MARK = "x-cheaper-literal"        # the same string inside a block marks that block
PY_TAGS = ("python", "py", "python3", "py3")
GATE_CLASSES = (tc.EXPLAIN, tc.SUMMARIZE, tc.REVIEW)
MIN_BLOCK_CHARS = 2000                    # about 500 tokens at 4 chars a token; no tokenizer here
MAX_BLOCK_CHARS = 100_000
MIN_GAIN_CHARS = 2
CHARS_PER_TOKEN = 4
BASIS = "chars_over_4"
MEMO_ENTRIES = 256
MEMO_CHARS = 2_000_000


# --------------------------------------------------------------------------------------- scopes

_NEWLINE = re.compile(rb"\r\n|\r|\n")      # the tokenizer's line ends; str.splitlines also splits \f and \u2028
_FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)
_NESTED = _FUNCS + (ast.Lambda, ast.ClassDef)
_COMPS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_RISKY_CALLS = frozenset({"exec", "eval", "globals", "locals", "vars"})
# (node type, field) pairs never entered: annotations stay observable, and a match pattern has its own grammar.
_SKIP_FIELDS = frozenset({("arg", "annotation"), ("AnnAssign", "annotation"), ("FunctionDef", "returns"),
                          ("AsyncFunctionDef", "returns"), ("match_case", "pattern")})


def _own(scope: ast.AST):
    """Nodes of ONE scope: a nested function, lambda, class or comprehension is yielded, never entered."""
    stack = list(ast.iter_child_nodes(scope))
    while stack:
        n = stack.pop()
        yield n
        if not isinstance(n, _NESTED + _COMPS):
            stack.extend(ast.iter_child_nodes(n))


def _binds(n: ast.AST) -> list:
    """The names a node binds in its own scope. A Load binds nothing; a Store or Del does."""
    if isinstance(n, ast.Name):
        return [] if isinstance(n.ctx, ast.Load) else [n.id]
    if isinstance(n, _FUNCS + (ast.ClassDef,)):
        return [n.name]
    if isinstance(n, (ast.Import, ast.ImportFrom)):
        return [(a.asname or a.name.split(".")[0]) for a in n.names]
    if isinstance(n, ast.ExceptHandler):
        return [n.name] if n.name else []
    if isinstance(n, (ast.Global, ast.Nonlocal)):
        return list(n.names)
    if isinstance(n, (ast.MatchAs, ast.MatchStar)):
        return [n.name] if n.name else []
    if isinstance(n, ast.MatchMapping):
        return [n.rest] if n.rest else []
    return []


def _arg_names(f: ast.AST) -> list:
    a = f.args
    return [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs] + [x.arg for x in (a.vararg, a.kwarg) if x]


def _shadows(n: ast.AST, name: str) -> bool:
    """True when a nested scope binds `name` itself, so a use inside it is not a use of ours."""
    if isinstance(n, (ast.Lambda,) + _FUNCS):
        return name in _arg_names(n) or any(name in _binds(m) for m in _own(n))
    if isinstance(n, _COMPS):
        return any(isinstance(m, ast.Name) and isinstance(m.ctx, ast.Store) and m.id == name
                   for g in n.generators for m in ast.walk(g.target))
    return isinstance(n, ast.ClassDef) and any(name in _binds(m) for m in _own(n))


def _declared_names(scope: ast.AST) -> frozenset:
    """Names under `global` or `nonlocal` anywhere beneath `scope`, or bound by a walrus: rebindable out of sight.
    One walk per scope, not one per candidate."""
    out = set()
    for n in ast.walk(scope):
        if isinstance(n, (ast.Global, ast.Nonlocal)):
            out.update(n.names)
        elif isinstance(n, ast.NamedExpr) and isinstance(n.target, ast.Name):
            out.add(n.target.id)
    return frozenset(out)


# ------------------------------------------------------------------------------------ candidates

@dataclass
class _Cand:
    name: str
    scope: ast.AST
    assign: ast.Assign
    seg: str                  # the literal exactly as written, one line
    kind: str                 # "signed" | "num" | "str" | "const" (None, True, False)

    @property
    def pays(self) -> bool:
        """The literal must be shorter by `est_tokens` AND by at least MIN_GAIN_CHARS characters."""
        return (lk.est_tokens(len(self.name)) > lk.est_tokens(len(self.seg))
                and len(self.name) - len(self.seg) >= MIN_GAIN_CHARS)


def _line_starts(src: bytes) -> list:
    starts = [0]
    for m in _NEWLINE.finditer(src):
        starts.append(m.end())
    return starts


def _span(node: ast.AST, starts: list) -> tuple:
    return starts[node.lineno - 1] + node.col_offset, starts[node.end_lineno - 1] + node.end_col_offset


def _kind(v: ast.AST) -> Optional[str]:
    if isinstance(v, ast.Constant):
        x = v.value
        if x is None or isinstance(x, bool):
            return "const"
        if isinstance(x, (int, float)):
            return "num"
        return "str" if isinstance(x, str) else None
    if isinstance(v, ast.UnaryOp) and isinstance(v.op, (ast.USub, ast.UAdd)):
        o = v.operand
        if isinstance(o, ast.Constant) and isinstance(o.value, (int, float)) and not isinstance(o.value, bool):
            return "signed"
    return None


def _one_string_token(seg: str) -> bool:
    """Implicit concatenation (`"a" "b"`) is two tokens; only a single string token is inlined."""
    try:
        toks = [t for t in tokenize.generate_tokens(io.StringIO(seg).readline) if t.type == tokenize.STRING]
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return False
    return len(toks) == 1


def _candidates(tree: ast.AST, src: bytes, starts: list) -> list:
    out = []
    for sc in ast.walk(tree):
        if not isinstance(sc, (ast.Module,) + _FUNCS):
            continue
        counts: Counter = Counter()
        for n in _own(sc):
            counts.update(_binds(n))
        if isinstance(sc, _FUNCS):
            counts.update(_arg_names(sc))
        decl = _declared_names(sc)
        for st in sc.body:
            if not (isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name)):
                continue
            name, kind = st.targets[0].id, _kind(st.value)
            if kind is None or counts[name] != 1 or name == "_" or (name.startswith("__") and name.endswith("__")):
                continue
            if st.value.lineno != st.value.end_lineno or name in decl:
                continue
            s, e = _span(st.value, starts)
            seg = src[s:e].decode("utf-8", "replace")
            if kind == "str" and not _one_string_token(seg):
                continue
            out.append(_Cand(name, sc, st, seg, kind))
    return out


def _uses(c: _Cand) -> list:
    """`(Name, parent)` for every Load of the name after its assignment, outside any scope that rebinds it,
    outside f-strings, annotations and match patterns."""
    after = (c.assign.end_lineno, c.assign.end_col_offset)
    stack = [(k, c.scope) for k in ast.iter_child_nodes(c.scope)]
    out = []
    while stack:
        n, p = stack.pop()
        if isinstance(n, ast.JoinedStr) or (isinstance(n, _NESTED + _COMPS) and _shadows(n, c.name)):
            continue
        if isinstance(n, ast.Name):
            if n.id == c.name and isinstance(n.ctx, ast.Load) and (n.lineno, n.col_offset) > after:
                out.append((n, p))
            continue
        for fname, val in ast.iter_fields(n):
            if (type(n).__name__, fname) not in _SKIP_FIELDS:
                stack.extend((k, n) for k in (val if isinstance(val, list) else [val]) if isinstance(k, ast.AST))
    return out


def _site_ok(n: ast.Name, p: ast.AST, c: _Cand) -> bool:
    """False where the literal would change meaning or stop being valid syntax."""
    if isinstance(p, ast.Call) and p.func is n:
        return False
    if isinstance(p, ast.Attribute) and p.value is n:
        return c.kind in ("str", "const") and isinstance(p.ctx, ast.Load)
    if isinstance(p, ast.Subscript) and p.value is n:
        return c.kind == "str" and isinstance(p.ctx, ast.Load)
    if isinstance(p, ast.Compare) and c.kind != "const":
        # `x is N` compares identity: the name is one object, a literal may be another, and CPython warns.
        operands = [p.left] + p.comparators
        if any(isinstance(op, (ast.Is, ast.IsNot)) and n in (operands[i], operands[i + 1])
               for i, op in enumerate(p.ops)):
            return False
    return not (c.kind == "signed" and isinstance(p, ast.BinOp) and isinstance(p.op, ast.Pow) and p.left is n)


# ------------------------------------------------------------------------------------- one block

class _Sub(ast.NodeTransformer):
    """The reference tree for verification: each replaced Name swapped for the parse of its literal."""

    def __init__(self, repl: dict) -> None:
        self.repl = repl

    def visit(self, node: ast.AST) -> Any:
        seg = self.repl.get(id(node))
        return ast.parse(seg, mode="eval").body if seg is not None else self.generic_visit(node)


def _parse(text: str) -> ast.AST:
    with warnings.catch_warnings():                     # an invalid escape in pasted code warns on parse
        warnings.simplefilter("ignore")
        return ast.parse(text)


def _risky(tree: ast.AST) -> bool:
    """A name can be rebound where no assignment shows: exec, eval, globals(), locals(), vars(), `import *`."""
    return any((isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _RISKY_CALLS)
               or (isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names))
               for n in ast.walk(tree))


def _stats(chars: int = 0, reason: str = "nothing") -> dict:
    return {"reason": reason, "replaced": 0, "names": 0, "chars_in": chars, "chars_saved": 0,
            "est_tokens_saved": 0, "unprofitable": 0, "site_skipped": 0}


def _prop(text: str) -> tuple:
    st = _stats(len(text))
    if len(text) < MIN_BLOCK_CHARS or len(text) > MAX_BLOCK_CHARS or LITERAL_MARK in text.lower():
        st["reason"] = ("short" if len(text) < MIN_BLOCK_CHARS else
                        "too_large" if len(text) > MAX_BLOCK_CHARS else "literal_marker")
        return text, st
    try:
        tree = _parse(text)
    except RecursionError:
        st["reason"] = "recursion"
        return text, st
    except (SyntaxError, ValueError, MemoryError):
        st["reason"] = "unparseable"                   # a block that does not parse whole is never half-edited
        return text, st
    if _risky(tree):
        st["reason"] = "risky"
        return text, st
    src = text.encode("utf-8")
    starts = _line_starts(src)
    edits, repl, names = [], {}, set()
    for c in _candidates(tree, src, starts):
        if not c.pays:
            st["unprofitable"] += 1
            continue
        for n, p in _uses(c):
            if id(n) in repl:
                continue
            if not _site_ok(n, p, c):
                st["site_skipped"] += 1
                continue
            edits.append((*_span(n, starts), c.seg.encode("utf-8")))
            repl[id(n)] = c.seg
            names.add((c.name, id(c.scope)))
    if not edits:
        return text, st
    out = bytearray(src)
    for s, e, r in sorted(edits, reverse=True):
        out[s:e] = r
    new = bytes(out).decode("utf-8")
    try:
        ok = ast.dump(_parse(new)) == ast.dump(_Sub(repl).visit(tree))
    except (RecursionError, SyntaxError, ValueError, MemoryError):
        ok = False
    if not ok or len(new) >= len(text):
        st["reason"] = "verify_fail" if not ok else "no_gain"
        return text, st
    saved = len(text) - len(new)
    st.update(reason="ok", replaced=len(edits), names=len(names), chars_saved=saved,
              est_tokens_saved=saved // CHARS_PER_TOKEN)
    return new, st


_MEMO: "OrderedDict[bytes, tuple]" = OrderedDict()
_MEMO_LOCK = threading.Lock()
_memo_chars = 0


def propagate(text: Any) -> tuple:
    """`(text, stats)`. Pure: the same block gives the same bytes on every call. Returns the SAME `str`
    object when nothing was replaced. Never raises. stats: `reason` ('ok', or why nothing changed),
    `replaced` (uses), `names`, `chars_in`, `chars_saved`, `est_tokens_saved`, `unprofitable`, `site_skipped`."""
    global _memo_chars
    if not isinstance(text, str):
        return text, _stats(0, "not_text")
    try:
        key = hashlib.sha256(text.encode("utf-8", "surrogatepass")).digest()
    except Exception:
        return text, _stats(len(text), "not_text")
    with _MEMO_LOCK:
        hit = _MEMO.get(key)
        if hit is not None:
            _MEMO.move_to_end(key)
    if hit is None:
        try:
            new, st = _prop(text)
        except Exception as exc:                        # a layer fault must never reach the request
            new, st = text, _stats(len(text), "error:" + type(exc).__name__)
        hit = (None if new is text else new, st)
        with _MEMO_LOCK:
            if key not in _MEMO:
                _MEMO[key] = hit
                _memo_chars += len(text) + (len(hit[0]) if hit[0] else 0)
            while _MEMO and (len(_MEMO) > MEMO_ENTRIES or _memo_chars > MEMO_CHARS):
                _, old = _MEMO.popitem(last=False)
                _memo_chars -= old[1]["chars_in"] + (len(old[0]) if old[0] else 0)
    new, st = hit
    return (text if new is None else new), dict(st)


def clear_memo() -> None:
    global _memo_chars
    with _MEMO_LOCK:
        _MEMO.clear()
        _memo_chars = 0


# ---------------------------------------------------------------------------------- the request

_FENCE = re.compile(r"^(?P<fence>`{3,})(?P<info>[^\n`]*)\n(?P<body>.*?)^(?P=fence)[ \t\r]*$", re.M | re.S)
_OFF_VALUES = ("0", "false", "off", "no")


def _is_python(m: "re.Match") -> bool:
    words = m.group("info").strip().lower().split()
    return bool(words) and words[0] in PY_TAGS


def _fold_text(text: str, rewrite: bool, tot: Counter) -> str:
    """Propagate inside every python fence of one text. Counts every fence; returns new text only if `rewrite`."""
    fences = [m for m in _FENCE.finditer(text) if _is_python(m)]
    if not fences:
        return text
    if tc.classify_text(_FENCE.sub(" ", text)).name not in GATE_CLASSES:     # this message's own prose only
        tot["fences_gated_out"] += len(fences)
        return text
    out, last = [], 0
    for m in fences:
        block = m.group("body")
        new, st = propagate(block)
        tot["fences"] += 1
        tot["fence_chars"] += len(block)
        tot["skip." + st["reason"]] += st["reason"] != "ok"
        if st["reason"] == "ok":
            tot["fences_changed"] += 1
            for k in ("replaced", "names", "chars_saved", "est_tokens_saved"):
                tot[k] += st[k]
            if rewrite:
                out.append(text[last:m.start("body")])
                out.append(new)
                last = m.end("body")
    if not rewrite or last == 0:
        return text
    return "".join(out) + text[last:]


def rewrite_body(body: Any, *, rewrite: bool, headers: Any = None) -> tuple:
    """`(body, totals)`. USER text only (a str content or its `text` blocks); a `tool_result`, an assistant turn,
    `system` and `tools` are never read. The body is copied only along the path that changed."""
    tot: Counter = Counter()
    if not lk.is_anthropic_messages(body):
        tot["skip.shape"] += 1
        return body, tot
    h = lk.header(headers, LITERAL_HEADER)
    if h is not None and h.strip().lower() not in _OFF_VALUES:
        tot["skip.literal_header"] += 1
        return body, tot
    msgs, changed = body["messages"], {}
    for i, msg in enumerate(msgs):
        if not isinstance(msg, dict) or msg.get("role") != "user":
            continue
        c = msg.get("content")
        if isinstance(c, str):
            new = _fold_text(c, rewrite, tot)
            if new is not c:
                changed[i] = {**msg, "content": new}
        elif isinstance(c, list):
            blocks, hit = list(c), False
            for j, b in enumerate(c):
                if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
                    new = _fold_text(b["text"], rewrite, tot)
                    if new is not b["text"]:
                        blocks[j], hit = {**b, "text": new}, True
            if hit:
                changed[i] = {**msg, "content": blocks}
    if not (rewrite and changed):
        return body, tot
    out = dict(body)
    out["messages"] = [changed.get(i, m) for i, m in enumerate(msgs)]
    return out, tot


# ------------------------------------------------------------------------------------ the stage

@dataclass
class ConstPropCtx:
    mode: str
    session: str
    applied: bool
    est_tokens_saved: int
    totals: dict


def _why(tot: Counter) -> str:
    if tot.get("fences"):
        return "nothing"
    if tot.get("fences_gated_out"):
        return "class_gate"
    skips = [k[5:] for k in tot if k.startswith("skip.") and tot[k]]
    return skips[0] if skips else "no_fence"


def _killed(headers: Any, env: Optional[Mapping[str, str]]) -> bool:
    """`CHEAPER_LAYERS_DISABLE` or `x-cheaper-layers-off` (all, or this layer's name), as `layer_mode` reads them."""
    env = lk._default_env() if env is None else env
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in lk._TRUTHY:
        return True
    names = {p.strip().lower() for p in (lk.header(headers, lk.KILL_HEADER) or "").split(",") if p.strip()}
    return bool(names & {"all", "1", "true", "yes", LAYER})


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None,
                mode: Optional[str] = None) -> tuple:
    """`(body, ctx)`. ctx is None when the layer is off: nothing is read, nothing recorded. `mode` overrides the
    environment (tests, and the wiring PR before `LAYERS` carries the name; until then `layer_mode` says off)."""
    if _killed(headers, env):                          # the kill switches beat an explicit `mode` too
        mode = "off"
    elif mode not in lk.MODES:
        mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off" or provider != "anthropic":
        return body, None
    with lk.timed() as t:
        try:
            new, tot = rewrite_body(body, rewrite=(mode == "on"), headers=headers)
        except Exception as exc:                      # a layer fault must never reach the request
            new, tot = body, Counter({"skip.error:" + type(exc).__name__: 1})
    applied = new is not body
    saved = int(tot.get("est_tokens_saved", 0))
    credit = applied and saved > 0
    action = ("apply" if applied else "shadow" if (mode == "shadow" and tot.get("fences_changed"))
              else "skip:" + _why(tot))
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason="ok" if applied else "would_apply" if action == "shadow" else _why(tot),
        est_tokens_avoided=saved if credit else None, est_basis=BASIS if credit else None,
        overhead_ms=t.ms, detail=dict(tot)))
    return new, ConstPropCtx(mode, session, applied, saved if credit else 0, dict(tot))


def post_usage(ctx: Optional[ConstPropCtx], usage: Optional[Mapping[str, Any]], *, sink: Any = None) -> None:
    """One `observe` event, only for a request that was rewritten and only when the provider reported usage
    (status 200, `usage_source == "body"`). An unknown stays unknown: no row, never a guess."""
    if ctx is None or not ctx.applied or ctx.est_tokens_saved <= 0 or not isinstance(usage, Mapping):
        return
    if usage.get("status") not in (None, 200) or usage.get("usage_source") != "body":
        return
    lk.emit(sink, lk.LayerEvent(
        LAYER, ctx.mode, "observe", True, session=ctx.session, reason="usage",
        est_tokens_avoided=ctx.est_tokens_saved, est_basis=BASIS,
        observed={"input_tokens": usage.get("input_tokens")},
        detail={"replaced": ctx.totals.get("replaced", 0), "names": ctx.totals.get("names", 0)}))
