"""Layer: dead-code stripping (AST-diff set, spec section 4), for whole-file Python reads.

WHAT IT DOES
------------
In the `tool_result` of a `Read` of a whole `.py` file it hides (a) top-level imports that nothing in the
file uses and (b) statements that can never run (after `return`, `raise`, `continue`, `break`; `if False:` and
`if 0:` with no else), and adds one line saying so. The file on disk is never touched: only the copy the model is
shown. Everything is local (stdlib `ast`), pure, bounded by size, and never raises.

THE SPEC'S "ORIGINAL STAYS AVAILABLE IF THE MODEL ASKS", AND WHAT IS HONEST INSTEAD
-----------------------------------------------------------------------------------
A gateway cannot serve an original on request: a model has no way to call it. What v1 does is this: every
surviving line keeps its own number (a gap shows where lines went), one marker line says lines were omitted and to
read the file again, and the SECOND read of the same path in the request is never stripped. That is how a model
asks again, and the decision looks only at earlier messages, so it is the same on every later turn. See
docs/infra-savings/2026-12-21-dead-code-step-zero.md section 4.

WHY SO NARROW
-------------
An import is unused only inside a whole module. A fenced snippet, a partial read, or a user's pasted code cannot
prove it, and a user who pastes code is often asking about exactly that. So `on` touches one case only (see
`transform`); everything else is counted and left alone.

PREFIX STABILITY
----------------
The client re-sends its history every turn, so a changed block must come out identical every time or the cached
prefix moves. The output depends only on the block, its matching `tool_use` input and EARLIER messages: no clock,
no counters, no position from the end. Work is bounded by characters, never by time (a time abort would not be
a function of the block).

Kill switch: CHEAPER_LAYER_DEAD_CODE=off|shadow|on (default off), CHEAPER_LAYERS_DISABLE=1,
x-cheaper-layers-off: dead_code|all, and `x-cheaper-literal` (any value but 0/false/no/off) per request.
"""

from __future__ import annotations

import ast
import hashlib
import math
import os
import re
import threading
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import layer_kit as lk

LAYER = "dead_code"
LITERAL_HEADER = "x-cheaper-literal"
READ_TOOLS = ("Read",)
INELIGIBLE_BASENAMES = ("__init__.py", "conftest.py")   # re-export hubs and pytest fixture imports
MIN_BLOCK_CHARS = 800            # the spec's 200 tokens, at a deliberately low 4 characters per token
MAX_BLOCK_CHARS = 200_000
MAX_REQUEST_CHARS = 600_000      # total characters analysed per request, taken in message order
MAX_LISTING_LINES = 1999         # 2000 lines or more may have been cut by the harness: not a whole file
MIN_NET_TOKENS = 25              # below this the marker eats the saving
CHARS_PER_TOKEN_SAVED = 4.0      # low, so the saving is under-claimed
CHARS_PER_TOKEN_MARKER = 3.0     # high, so the marker cost is over-claimed
EST_BASIS = "chars_div_4_lower_bound"
MARKER = "[cheaper: {n} lines omitted (unused imports, unreachable code). Read this file again for the original.]"

# A name here anywhere in the module means names may be looked up by string: no import is provably unused.
DYNAMIC = frozenset({"getattr", "hasattr", "setattr", "delattr", "eval", "exec", "compile", "globals",
                     "locals", "vars", "dir", "__import__", "importlib", "import_module", "__dict__",
                     "__getattr__", "__all__"})
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_TYPE_COMMENT = re.compile(r"#\s*type:\s*(.*)")
_LONE_CR = re.compile(r"\r(?!\n)")
_LINE = re.compile(r"^([ \t]*)(\d+)([\t\u2192])(.*)$")


@dataclass(frozen=True)
class StripResult:
    reason: str                                   # ok | no_change | syntax | too_large | unsupported_text | reparse
    ranges: tuple = ()                            # 1-based inclusive (first, last) line ranges to delete
    imports: int = 0                              # whole import statements removed
    unreachable: int = 0                          # statements removed as unreachable
    partial: int = 0                              # imports with SOME unused names: left alone (ceiling data)
    hub: bool = False                             # looks like a re-export module: imports left alone

    @property
    def lines(self) -> int:
        return sum(b - a + 1 for a, b in self.ranges)


def _start(st: ast.stmt) -> int:
    return min([st.lineno] + [d.lineno for d in getattr(st, "decorator_list", ())])


def _is_false(test: ast.expr) -> bool:
    return isinstance(test, ast.Constant) and (
        test.value is False or (type(test.value) is int and test.value == 0))


_TERMINATORS = (ast.Return, ast.Raise, ast.Continue, ast.Break)
# Unreachable code holding one of these still changes its function: `yield` makes it a generator, and `global`
# and `nonlocal` rebind names. A run holding one is kept whole (the same five types as `dead_branch._BAD`).
_KEEP = (ast.Yield, ast.YieldFrom, ast.Await, ast.Global, ast.Nonlocal)


def _plan_list(stmts: list, lines: list, removed: set, out: list, recurse: list) -> None:
    """Decide one statement list: cut everything after the first terminator, drop `if False:` statements."""
    cut = len(stmts)
    for i, st in enumerate(stmts):
        if isinstance(st, _TERMINATORS):
            cut = i + 1
            break
    live = stmts[:cut]
    tail = stmts[cut:]
    drop = [st for st in live if isinstance(st, ast.If) and _is_false(st.test) and not st.orelse]
    if len(drop) == len(live):
        drop = drop[:-1]                      # never empty a body
    runs = [([st], _start(st), st.end_lineno) for st in drop]
    if tail:
        runs.append((tail, _start(tail[0]), tail[-1].end_lineno))
    for group, a, b in runs:
        if any(";" in lines[k - 1] for k in range(a, b + 1)):
            continue                          # a semicolon may hide a second statement on a line
        if any(isinstance(n, _KEEP) for st in group for n in ast.walk(st)):
            continue                          # removing it could turn a generator into a plain function
        out.append((a, b, group))
        for st in group:
            removed.add(id(st))
    for st in live:
        if id(st) not in removed:
            recurse.append(st)


def _walk(node: Any, lines: list, removed: set, out: list) -> None:
    stack = [node]
    while stack:
        cur = stack.pop()
        recurse: list = []
        for fname in ("body", "orelse", "finalbody"):
            lst = getattr(cur, fname, None)
            if isinstance(lst, list) and lst and isinstance(lst[0], ast.stmt):
                _plan_list(lst, lines, removed, out, recurse)
        stack.extend(recurse)
        stack.extend(getattr(cur, "handlers", ()))
        stack.extend(getattr(cur, "cases", ()))


def _mentions(tree: ast.Module, source: str, top_ids: set) -> tuple:
    """(names mentioned anywhere in any role, dynamic?). Over-inclusive on purpose: a name that is
    mentioned at all keeps its import."""
    names: set = set()
    docstrings: set = set()
    strings: list = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                docstrings.add(id(body[0].value))
            if not isinstance(node, ast.Module):
                names.add(node.name)
        elif isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.Attribute):
            if node.attr in DYNAMIC:
                names.add(node.attr)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            names.update(node.names)
        elif isinstance(node, ast.ExceptHandler):
            if node.name:
                names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for al in node.names:
                root = al.name.split(".")[0]
                if root == "importlib":
                    names.add("importlib")
                if id(node) not in top_ids:        # a nested import binds a name of its own: keep ours
                    names.add(al.asname or root)
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, str) and id(node) not in docstrings:
                strings.append(node.value)
        elif type(node).__name__.startswith("Match"):      # match-statement captures
            for attr in ("name", "rest"):
                v = getattr(node, attr, None)
                if isinstance(v, str):
                    names.add(v)
    for s in strings:
        names.update(_IDENT.findall(s))
    for m in _TYPE_COMMENT.findall(source):
        names.update(_IDENT.findall(m))
    return names, bool(names & DYNAMIC)


def _bound(s: ast.stmt) -> list:
    return [(al.asname or (al.name.split(".")[0] if isinstance(s, ast.Import) else al.name))
            for al in s.names]


def _import_ranges(tree: ast.Module, lines: list, removed: set, names: set) -> tuple:
    """(ranges, whole statements removed, statements left because only SOME names are unused, hub?)."""
    top = tree.body
    imports = [s for s in top if isinstance(s, (ast.Import, ast.ImportFrom))]
    if not imports:
        return [], 0, 0, False
    used = sum(1 for s in imports for b in _bound(s) if b in names)
    body = [s for s in top if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    if used == 0 and len(imports) * 2 >= len(body):
        return [], 0, 0, True                  # a re-export module: nothing in it is "unused"
    out: list = []
    whole = partial = 0
    for i, s in enumerate(top):
        if not isinstance(s, (ast.Import, ast.ImportFrom)) or id(s) in removed:
            continue
        if isinstance(s, ast.ImportFrom) and s.module == "__future__":
            continue
        if any(al.name == "*" for al in s.names):
            continue
        first, last = s.lineno, s.end_lineno
        if any("#" in ln or ";" in ln for ln in lines[first - 1:last]):
            continue                           # a comment (noqa, type:) or a semicolon: leave it
        if (i > 0 and top[i - 1].end_lineno >= first) or (i + 1 < len(top) and _start(top[i + 1]) <= last):
            continue                           # shares a line with another statement
        flags = [b in names for b in _bound(s)]
        if not any(flags):
            out.append((first, last))
            whole += 1
        elif not all(flags):
            partial += 1
    return out, whole, partial, False


def _analyse(source: str) -> StripResult:
    if len(source) > MAX_BLOCK_CHARS:
        return StripResult("too_large")
    if "\x00" in source or _LONE_CR.search(source):
        return StripResult("unsupported_text")
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return StripResult("syntax")
    lines = source.split("\n")
    removed: set = set()
    plan: list = []
    _walk(tree, lines, removed, plan)
    ranges = [(a, b) for a, b, _g in plan]
    n_unreachable = sum(len(g) for _a, _b, g in plan)
    names, dynamic = _mentions(tree, source, {id(s) for s in tree.body})
    n_imports = partial = 0
    hub = False
    if not dynamic:
        more, n_imports, partial, hub = _import_ranges(tree, lines, removed, names)
        ranges += more
    if not ranges:
        return StripResult("no_change", partial=partial, hub=hub)
    merged: list = []
    for a, b in sorted(ranges):
        if merged and a <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    gone = {k for a, b in merged for k in range(a, b + 1)}
    try:
        ast.parse("\n".join(ln for k, ln in enumerate(lines, 1) if k not in gone))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return StripResult("reparse", partial=partial, hub=hub)
    return StripResult("ok", tuple(merged), n_imports, n_unreachable, partial, hub)


_MEMO: "OrderedDict[str, StripResult]" = OrderedDict()
_MEMO_MAX = 512
_MEMO_LOCK = threading.Lock()


def strip_source(source: str) -> StripResult:
    """The strip plan for one whole Python module. Pure: the same text gives the same result, memoized
    by content hash (bounded, in memory, per process)."""
    key = hashlib.sha256(source.encode("utf-8", "surrogatepass")).hexdigest()
    with _MEMO_LOCK:
        hit = _MEMO.get(key)
        if hit is not None:
            _MEMO.move_to_end(key)
            return hit
    res = _analyse(source)
    with _MEMO_LOCK:
        _MEMO[key] = res
        while len(_MEMO) > _MEMO_MAX:
            _MEMO.popitem(last=False)
    return res


# ------------------------------------------------------------------------------ numbered listings


@dataclass(frozen=True)
class Listing:
    lines: tuple          # the numbered lines, as sent
    contents: tuple       # the same lines without their numbers
    rest: tuple           # whatever follows the run: a trailing newline, a reminder block


def parse_listing(text: str) -> Optional[Listing]:
    """A `cat -n` style listing (`N<TAB>text` or `N→text`) that counts 1, 2, 3, ... from the top. The
    run stops at the first line that is not the next number; the rest is passed through untouched."""
    parts = text.split("\n")
    run: list = []
    body: list = []
    for i, ln in enumerate(parts):
        m = _LINE.match(ln)
        if m is None or int(m.group(2)) != i + 1:
            break
        run.append(ln)
        body.append(m.group(4))
    if not run:
        return None
    return Listing(tuple(run), tuple(body), tuple(parts[len(run):]))


@dataclass(frozen=True)
class Stripped:
    text: str
    imports: int
    unreachable: int
    lines: int
    chars: int
    net_tokens: int
    partial: int


def strip_listing(text: str) -> tuple:
    """`(Stripped, "ok")` or `(None, reason)`. Surviving lines keep their own numbers; one marker line is
    added after the run. Applied only when the net saving clears MIN_NET_TOKENS."""
    lst = parse_listing(text)
    if lst is None:
        return None, "not_listing"
    if len(lst.contents) > MAX_LISTING_LINES:
        return None, "listing_cap"
    source = "\n".join(lst.contents)
    if len(source) < MIN_BLOCK_CHARS:
        return None, "too_small"
    res = strip_source(source)
    if not res.ranges:
        return None, ("hub" if res.hub else res.reason)
    gone = {k for a, b in res.ranges for k in range(a, b + 1)}
    kept = [ln for k, ln in enumerate(lst.lines, 1) if k not in gone]
    marker = MARKER.format(n=len(gone))
    chars = sum(len(lst.lines[k - 1]) + 1 for k in gone)
    net = int(chars / CHARS_PER_TOKEN_SAVED) - math.ceil((len(marker) + 1) / CHARS_PER_TOKEN_MARKER)
    if net < MIN_NET_TOKENS:
        return None, "below_net_gate"
    out = "\n".join(kept + [marker] + list(lst.rest))
    return Stripped(out, res.imports, res.unreachable, len(gone), chars, net, res.partial), "ok"


@dataclass
class Stats:
    results: int = 0              # tool_result blocks seen
    analysed: int = 0             # reached the analysis
    stripped: int = 0             # blocks that changed
    imports: int = 0
    unreachable: int = 0
    lines: int = 0
    chars: int = 0
    net_tokens: int = 0           # estimate, net of the marker, a lower bound
    partial: int = 0              # imports left alone because only some of their names are unused
    budget_chars: int = 0
    skips: Counter = field(default_factory=Counter)

    def detail(self) -> dict:
        """Counts only. No path, no text, no hash of either."""
        return {"results": self.results, "analysed": self.analysed, "stripped": self.stripped,
                "imports": self.imports, "unreachable": self.unreachable, "lines": self.lines,
                "chars": self.chars, "net_tokens": self.net_tokens, "partial_imports": self.partial,
                "skips": dict(sorted(self.skips.items()))}


def _register(blk: dict, uses: dict, seen_reads: set, touched: set) -> None:
    tid, name, inp = blk.get("id"), blk.get("name"), blk.get("input")
    if not isinstance(tid, str):
        return
    path = inp.get("file_path") if isinstance(inp, dict) else None
    if not isinstance(path, str) or not path:
        uses[tid] = (name, None, False, False)
        return
    key = os.path.normpath(path)
    if name in READ_TOOLS:
        whole = inp.get("offset") is None and inp.get("limit") is None
        uses[tid] = (name, key, key not in seen_reads and key not in touched, whole)
        seen_reads.add(key)
    else:
        touched.add(key)                  # an Edit or Write before a Read: the model knows this file
        uses[tid] = (name, key, False, False)


def _listing_text(blk: dict) -> Optional[str]:
    c = blk.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list) and c and isinstance(c[0], dict) and c[0].get("type") == "text" \
            and isinstance(c[0].get("text"), str):
        return c[0]["text"]
    return None


def _one(blk: dict, uses: dict, st: Stats) -> Optional[dict]:
    """The replacement for one tool_result block, or None (and the reason counted)."""
    tid = blk.get("tool_use_id")
    info = uses.get(tid) if isinstance(tid, str) else None
    if info is None:
        reason = "no_tool_use"
    else:
        name, key, first, whole = info
        if name not in READ_TOOLS or key is None:
            reason = "not_read"
        elif not key.endswith(".py"):
            reason = "not_python"
        elif os.path.basename(key) in INELIGIBLE_BASENAMES:
            reason = "ineligible_file"
        elif not whole:
            reason = "partial_read"
        elif not first:
            reason = "reread"             # a second read is how a model asks again: never stripped
        elif blk.get("is_error"):
            reason = "error_result"
        else:
            text = _listing_text(blk)
            if text is None:
                reason = "not_listing"
            elif st.budget_chars + len(text) > MAX_REQUEST_CHARS:
                reason = "request_budget"
            else:
                st.budget_chars += len(text)
                st.analysed += 1
                res, reason = strip_listing(text)
                if res is not None:
                    st.stripped += 1
                    st.imports += res.imports
                    st.unreachable += res.unreachable
                    st.lines += res.lines
                    st.chars += res.chars
                    st.net_tokens += res.net_tokens
                    st.partial += res.partial
                    c = blk["content"]
                    new = res.text if isinstance(c, str) else [{**c[0], "text": res.text}] + list(c[1:])
                    return {**blk, "content": new}
    st.skips[reason] += 1
    return None


def transform(body: dict) -> tuple:
    """`(body, Stats)`: a copy with the eligible results stripped, or the same object when none were.
    Only the path to a changed block is copied; every other message stays the same object."""
    st = Stats()
    msgs = body.get("messages")
    if not isinstance(msgs, list):
        return body, st
    uses: dict = {}
    seen_reads: set = set()
    touched: set = set()
    new_msgs: Optional[list] = None
    for mi, msg in enumerate(msgs):
        content = msg.get("content") if isinstance(msg, dict) else None
        if not isinstance(content, list):
            continue
        role = msg.get("role")
        new_blocks: Optional[list] = None
        for bi, blk in enumerate(content):
            if not isinstance(blk, dict):
                continue
            kind = blk.get("type")
            if role == "assistant" and kind == "tool_use":
                _register(blk, uses, seen_reads, touched)
            elif role == "user" and kind == "tool_result":
                st.results += 1
                rep = _one(blk, uses, st)
                if rep is not None:
                    if new_blocks is None:
                        new_blocks = list(content)
                    new_blocks[bi] = rep
        if new_blocks is not None:
            if new_msgs is None:
                new_msgs = list(msgs)
            new_msgs[mi] = {**msg, "content": new_blocks}
    if new_msgs is None:
        return body, st
    out = dict(body)
    out["messages"] = new_msgs
    return out, st


FAULTS = Counter()                     # faults swallowed by the layer; a test reads it


@dataclass
class DeadCodeCtx:
    mode: str
    session: str
    stats: Stats


def _literal(headers: Any) -> bool:
    v = lk.header(headers, LITERAL_HEADER)
    return v is not None and v.strip().lower() not in ("0", "false", "no", "off")


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None) -> tuple:
    """`(body, ctx)`. `ctx` is None unless the request was changed. Never raises; a fault leaves the
    caller's own body and is counted. `shadow` records what would change and returns the same object."""
    try:
        if provider != "anthropic" or not lk.is_anthropic_messages(body):
            return body, None
        mode = lk.layer_mode(LAYER, headers, env)
        if mode == "off":
            return body, None
        if _literal(headers):
            lk.emit(sink, lk.LayerEvent(layer=LAYER, mode=mode, action="skip:literal", applied=False,
                                        session=session, reason="literal"))
            return body, None
        with lk.timed() as t:
            out, st = transform(body)
        applied = mode == "on" and st.stripped > 0
        if st.stripped:
            action, reason = ("apply" if applied else "shadow"), "ok"
        else:
            reason = st.skips.most_common(1)[0][0] if st.skips else "no_results"
            action = "skip:" + reason
        lk.emit(sink, lk.LayerEvent(layer=LAYER, mode=mode, action=action, applied=applied, session=session,
                                    reason=reason, overhead_ms=round(t.ms, 3), detail=st.detail()))
        return (out, DeadCodeCtx(mode, session, st)) if applied else (body, None)
    except Exception:
        FAULTS["pre_forward"] += 1
        try:
            lk.emit(sink, lk.LayerEvent(layer=LAYER, mode="?", action="skip:error", applied=False,
                                        session=session, reason="error"))
        except Exception:
            pass
        return body, None


def post_usage(ctx: Optional[DeadCodeCtx], usage: Any, *, sink: Any = None) -> None:
    """After a reported answer: the one event that carries a saving, an estimate with its basis, a lower
    bound, net of the marker and NOT net of any cache effect (not measured)."""
    if ctx is None:
        return
    try:
        u = usage if isinstance(usage, Mapping) else {}
        seen = {k: u[k] for k in ("input_tokens", "cache_read", "cache_create_5m", "cache_create_1h")
                if u.get(k) is not None}
        lk.emit(sink, lk.LayerEvent(layer=LAYER, mode=ctx.mode, action="observe", applied=True,
                                    session=ctx.session, est_tokens_avoided=ctx.stats.net_tokens,
                                    est_basis=EST_BASIS, observed=seen or None, detail=ctx.stats.detail()))
    except Exception:
        FAULTS["post_usage"] += 1
