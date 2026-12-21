"""Layer: type_strip (code-and-text set, layer 1). A library; nothing in the gateway calls it yet.

WHAT IT DOES
------------
Removes `: T` from `name: T = <literal>` and `self.name: T = <literal>` inside a function when `T`
is the bare name int, str, float, bool or bytes and equals the type of the literal. Every other
annotation is kept. The edit is a pure deletion inside one line: no line is added or removed, so a
numbered Read listing keeps every number, and comments and layout are untouched (`ast.unparse` is
never used).

WHY IT ENDS AT A SHADOW LIBRARY
-------------------------------
docs/infra-savings/2026-12-21-type-strip.md: on three Python corpora the strict rule finds 0, 16 and
19 sites (at most 0.001% of characters) and the loosest reading is at most 0.13%. The risk side is a
failed exact-match `Edit` when the model quotes a stripped line back; that rate is unmeasured. So the
layer ships off, is not wired into `apply_more`, and `shadow` is the only mode worth running.

HOW IT STAYS SAFE
-----------------
* `ast` picks the candidate statement; `tokenize` on that one physical line gives the character
  columns, so UTF-8 byte offsets never matter and a statement that is not first on its line is kept.
* The output is re-parsed and its tree must equal the input tree with exactly the chosen AnnAssign
  nodes turned into Assign. Any difference returns the input unchanged (reason `verify`).
* Output is a pure function of the block text (memoized by SHA-256), so the history a client re-sends
  every turn maps to the same bytes and the provider's cached prefix does not move. In `on` mode every
  eligible block in the history is rewritten on every request, never only the newest.
* A block under 1,000 characters is skipped: the spec's 200 tokens at characters / 5, a deliberate
  under-estimate (`layer_kit.est_tokens` over-counts, the unsafe direction for a minimum-size gate).
* Only `user` messages are touched: tool_result listings of a Read, and fenced python in user text.
  Assistant blocks, `system`, `tools` and every key but the rewritten text are the caller's objects.
* Events hold counts only. The memo holds text in process memory, never on disk.
"""

from __future__ import annotations

import ast
import hashlib
import io
import re
import threading
import tokenize
import warnings
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Iterator, Mapping, Optional

import layer_kit as lk

LAYER = "type_strip"
RULES_VERSION = 1                       # part of every memo key
MIN_BLOCK_CHARS = 1000
MAX_BLOCK_CHARS = 400_000               # a size cap, never a time abort (time is not a pure function)
EST_BASIS = "removed_chars_div_5_first_send"
KEEP_RE = re.compile(r"#\s*cheaper:\s*keep-types\b")
OLD_KEYS = frozenset(("old_string", "old_str", "old_text", "oldText", "search", "find"))
MIN_QUOTE_LINE = 8
MAX_QUOTE_LINES = 2000

MAX_HINTS = 500                         # more candidate lines than this in one block: skipped, bounds the work
_SITE_HINT = re.compile(
    r"^[ \t]*(?:self[ \t]*\.[ \t]*)?[^\W\d]\w*[ \t]*:[ \t]*(?:int|str|float|bool|bytes)[ \t]*=", re.M)

_LIT = {int: "int", str: "str", float: "float", bool: "bool", bytes: "bytes"}
_TYPE_NAMES = frozenset(_LIT.values())


@dataclass(frozen=True)
class Analysis:
    out: Optional[str]                  # the rewritten source; None when nothing changed or skipped
    sites: int
    removed_chars: int
    reason: str                         # "ok", "no_sites" or the skip reason
    lines: tuple = ()                   # trimmed ORIGINAL lines of the sites (memory only, never logged)


def _skip(reason: str) -> Analysis:
    return Analysis(None, 0, 0, reason)


def _literal_type(v: ast.AST) -> Optional[str]:
    """The exact type name of a literal right-hand side, else None. `type()` is exact on purpose:
    True is bool, never int, and 0 is int, never float."""
    if isinstance(v, ast.Constant):
        return _LIT.get(type(v.value))
    if isinstance(v, ast.JoinedStr):
        return "str"
    if (isinstance(v, ast.UnaryOp) and isinstance(v.op, (ast.USub, ast.UAdd))
            and isinstance(v.operand, ast.Constant) and type(v.operand.value) in (int, float)):
        return _LIT[type(v.operand.value)]
    return None


def _rebinds_a_type_name(tree: ast.AST) -> bool:
    """True when the module binds int, str, float, bool or bytes itself: a bare annotation might then
    not mean the builtin, so nothing is stripped."""
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)) and n.id in _TYPE_NAMES:
            return True
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name in _TYPE_NAMES:
            return True
        if isinstance(n, ast.arg) and n.arg in _TYPE_NAMES:
            return True
        if isinstance(n, ast.alias) and (n.asname or n.name.split(".")[0]) in _TYPE_NAMES:
            return True
        if isinstance(n, ast.ExceptHandler) and n.name in _TYPE_NAMES:
            return True
    return False


def _candidates(node: ast.AST, in_func: bool = False) -> Iterator[ast.AnnAssign]:
    """AnnAssign statements whose nearest enclosing scope is a function. A class body is a field
    declaration (dataclass, pydantic, NamedTuple), never strippable, and a lambda has no statements."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield from _candidates(child, True)
        elif isinstance(child, (ast.ClassDef, ast.Lambda)):
            yield from _candidates(child, False)
        else:
            if in_func and isinstance(child, ast.AnnAssign):
                yield child
            yield from _candidates(child, in_func)


def _target(node: ast.AnnAssign) -> Optional[tuple]:
    t = node.target
    if isinstance(t, ast.Name):
        return ("name", t.id)
    if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
        return ("self", t.attr)
    return None


def _site_span(line: str, target: tuple, typ: str, col: int) -> Optional[tuple]:
    """(start, end) character columns of `: T` (with any space before the colon) on one physical
    line, or None. tokenize reads only as far as the `=`: it must see exactly the target, `:`, `T`, `=`
    as the line's first tokens, starting at `col`, so a parenthesised target, a split annotation or a
    statement after `;` or after a compound header never matches."""
    kind, name = target
    want = [(tokenize.NAME, name)] if kind == "name" else [
        (tokenize.NAME, "self"), (tokenize.OP, "."), (tokenize.NAME, name)]
    want += [(tokenize.OP, ":"), (tokenize.NAME, typ), (tokenize.OP, "=")]
    got = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(line + "\n").readline):
            if tok.type in (tokenize.INDENT, tokenize.DEDENT):
                continue
            got.append(tok)
            if len(got) == len(want):
                break
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None
    if len(got) != len(want) or got[0].start[1] != col:
        return None
    for tok, (ty, s) in zip(got, want):
        if tok.type != ty or tok.string != s or tok.start[0] != 1:
            return None
    return got[-4].end[1], got[-2].end[1]


class _ToAssign(ast.NodeTransformer):
    """The expected result of the edit, as a tree: the chosen AnnAssign nodes become plain Assign."""

    def __init__(self, ids: set) -> None:
        self.ids = ids

    def visit_AnnAssign(self, node: ast.AnnAssign):
        if id(node) in self.ids:
            return ast.copy_location(
                ast.Assign(targets=[node.target], value=node.value, type_comment=None), node)
        return node


def _parse(src: str) -> ast.AST:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ast.parse(src)


def _verify(tree: ast.AST, chosen: list, out: str) -> bool:
    """The fail-closed check: the output parses and equals the input tree with only the chosen
    AnnAssign nodes turned into Assign. Anything else means the edit was not a pure deletion."""
    try:
        reparsed = _parse(out)
        expected = _ToAssign({id(n) for n in chosen}).visit(tree)
        return ast.dump(expected) == ast.dump(reparsed)
    except Exception:
        return False


def _analyze(src: str, gates: bool) -> Analysis:
    if gates:
        if len(src) < MIN_BLOCK_CHARS:
            return _skip("small")
        if len(src) > MAX_BLOCK_CHARS:
            return _skip("too_big")
        if KEEP_RE.search(src):
            return _skip("keep")
    if "\r" in src:
        return _skip("cr")
    # A cheap necessary condition, so a block with no possible site is never parsed: _site_span only
    # accepts a line that starts with `target : T =`, and this matches every such line. A pure
    # function of the text, which also bounds the work per block (MAX_HINTS).
    hints = len(_SITE_HINT.findall(src))
    if hints == 0:
        return _skip("no_sites")
    if hints > MAX_HINTS:
        return _skip("too_many")
    try:
        tree = _parse(src)
    except (SyntaxError, ValueError):
        return _skip("parse")
    if _rebinds_a_type_name(tree):
        return _skip("shadowed")
    lines = src.split("\n")
    edits: dict = {}
    chosen: list = []
    for node in _candidates(tree):
        target, typ = _target(node), _literal_type(node.value) if node.value is not None else None
        ann = node.annotation
        if target is None or typ is None or not isinstance(ann, ast.Name) or ann.id != typ:
            continue
        ln = node.lineno
        if ln in edits or not 1 <= ln <= len(lines):
            continue
        span = _site_span(lines[ln - 1], target, typ, node.col_offset)
        if span is None:
            continue
        edits[ln] = span
        chosen.append(node)
    if not edits:
        return _skip("no_sites")
    out_lines = list(lines)
    for ln, (a, b) in edits.items():
        out_lines[ln - 1] = lines[ln - 1][:a] + lines[ln - 1][b:]
    out = "\n".join(out_lines)
    if not _verify(tree, chosen, out):
        return _skip("verify")
    return Analysis(out, len(edits), len(src) - len(out), "ok",
                    tuple(lines[ln - 1].strip() for ln in sorted(edits)))


def analyze_code(src: str, *, gates: bool = True) -> Analysis:
    """Pure: the same source gives the same Analysis. `gates=False` drops the size and keep-marker
    gates (the ceiling script counts sites in every file); the safety checks always apply."""
    try:
        return _analyze(src, gates)
    except Exception as exc:              # RecursionError and friends: skip, never raise
        return _skip("error:" + type(exc).__name__)


# ------------------------------------------------------------------------------------ memo

_MEMO: "OrderedDict[str, Analysis]" = OrderedDict()
_MEMO_LOCK = threading.Lock()
_MEMO_MAX_ENTRIES = 1024
_MEMO_MAX_CHARS = 8_000_000
_memo_chars = [0]


def _cost(a: Analysis) -> int:
    return 64 + (len(a.out) if a.out else 0) + sum(len(x) for x in a.lines)


def clear_memo() -> None:
    with _MEMO_LOCK:
        _MEMO.clear()
        _memo_chars[0] = 0


def analyze_cached(src: str) -> Analysis:
    """analyze_code, memoized by SHA-256 of the text and the rule version: the same block gives the
    same bytes on every request of a session, which is what keeps the provider's cached prefix still."""
    if len(src) < MIN_BLOCK_CHARS:
        return _skip("small")
    key = hashlib.sha256(b"%d\n" % RULES_VERSION + src.encode("utf-8", "surrogatepass")).hexdigest()
    with _MEMO_LOCK:
        hit = _MEMO.get(key)
        if hit is not None:
            _MEMO.move_to_end(key)
            return hit
    a = analyze_code(src)
    with _MEMO_LOCK:
        if key not in _MEMO:
            _MEMO[key] = a
            _memo_chars[0] += _cost(a)
        while _MEMO and (len(_MEMO) > _MEMO_MAX_ENTRIES or _memo_chars[0] > _MEMO_MAX_CHARS):
            _, old = _MEMO.popitem(last=False)
            _memo_chars[0] -= _cost(old)
    return a


# ----------------------------------------------------------------------- code containers


@dataclass(frozen=True)
class Unit:
    text: Optional[str]                 # the replacement text for the whole container, or None
    sites: int = 0
    chars: int = 0
    reason: str = "no_sites"
    lines: tuple = ()


def _no_unit(reason: str) -> Unit:
    return Unit(None, 0, 0, reason)


_NUM = re.compile(r"[ \t]*(\d+)(?:\t|\u2192)")
_FENCE = re.compile(r"^(```[ \t]*(?:python3?|py)[ \t]*\n)(.*?)(\n```[ \t]*)$", re.I | re.M | re.S)


def strip_listing(text: str) -> Unit:
    """A tool_result that is a numbered Read listing (`N<TAB>text` or `N->text`, consecutive
    numbers). Only the leading run of numbered lines is code; a trailer after it is kept as is. The
    prefixes are kept byte for byte, so line numbers are unchanged."""
    if len(text) < MIN_BLOCK_CHARS:
        return _no_unit("small")
    lines = text.split("\n")
    prefixes, code, prev = [], [], None
    for ln in lines:
        m = _NUM.match(ln)
        if m is None or (prev is not None and int(m.group(1)) != prev + 1):
            break
        prev = int(m.group(1))
        prefixes.append(ln[:m.end()])
        code.append(ln[m.end():])
    if len(prefixes) < 3:
        return _no_unit("not_listing")
    a = analyze_cached("\n".join(code))
    if a.out is None:
        return _no_unit(a.reason)
    new_code = a.out.split("\n")
    if len(new_code) != len(code):
        return _no_unit("lines")
    out = [p + c for p, c in zip(prefixes, new_code)] + lines[len(prefixes):]
    return Unit("\n".join(out), a.sites, a.removed_chars, "ok", a.lines)


def strip_fences(text: str) -> Unit:
    """Fenced python blocks in user text. Text outside the fences is untouched."""
    if "```" not in text:
        return _no_unit("no_fence")
    out, pos, sites, chars, kept, reason = [], 0, 0, 0, [], "no_fence"
    for m in _FENCE.finditer(text):
        a = analyze_cached(m.group(2))
        if a.out is None:
            reason = a.reason if reason in ("no_fence", "small") else reason
            continue
        out += [text[pos:m.start(2)], a.out]
        pos, sites, chars = m.end(2), sites + a.sites, chars + a.removed_chars
        kept.extend(a.lines)
    if not sites:
        return _no_unit(reason)
    out.append(text[pos:])
    return Unit("".join(out), sites, chars, "ok", tuple(kept))


def _units(msgs: list) -> Iterator[tuple]:
    """(key, text, kind) for every container that may hold code, in user messages only. The key is
    (message index, block index, inner index) with None where a level does not exist."""
    for mi, msg in enumerate(msgs):
        if not isinstance(msg, dict) or msg.get("role") != "user":
            continue
        c = msg.get("content")
        if isinstance(c, str):
            yield (mi, None, None), c, "fence"
        elif isinstance(c, list):
            for bi, blk in enumerate(c):
                if not isinstance(blk, dict):
                    continue
                t = blk.get("type")
                if t == "text" and isinstance(blk.get("text"), str):
                    yield (mi, bi, None), blk["text"], "fence"
                elif t == "tool_result" and not blk.get("is_error"):
                    inner = blk.get("content")
                    if isinstance(inner, str):
                        yield (mi, bi, None), inner, "listing"
                    elif isinstance(inner, list):
                        for ci, sub in enumerate(inner):
                            if isinstance(sub, dict) and sub.get("type") == "text" \
                                    and isinstance(sub.get("text"), str):
                                yield (mi, bi, ci), sub["text"], "listing"


# ------------------------------------------------------------------------------ the plan


@dataclass
class Plan:
    replacements: dict = field(default_factory=dict)   # unit key -> new text
    units: int = 0                      # code-shaped containers analysed (not every text block)
    units_with_sites: int = 0
    sites: int = 0                      # the whole history, which is re-sent every turn
    sites_new: int = 0                  # the newest user message only: counted once
    chars_new: int = 0
    quote_old: int = 0                  # newest assistant tool_use quoted original-only text where it must match the disk
    quote_other: int = 0                # ... elsewhere (Write content, new_string): not harm
    skips: dict = field(default_factory=dict)


def _leaves(v: Any, key: Any = None, depth: int = 0) -> Iterator[tuple]:
    """(top-level key, string) for every string in a tool_use input."""
    if depth > 6:
        return
    if isinstance(v, str):
        yield key, v
    elif isinstance(v, dict):
        for k, x in v.items():
            yield from _leaves(x, k if key is None else key, depth + 1)
    elif isinstance(v, list):
        for x in v:
            yield from _leaves(x, key, depth + 1)


def _count_quotes(blocks: Any, site_lines: list, plan: Plan) -> None:
    """Each leaf of a tool_use input counts once if it holds the trimmed original line of any site."""
    if not isinstance(blocks, list) or not site_lines:
        return
    wanted = sorted({x for x in site_lines if len(x) >= MIN_QUOTE_LINE})[:MAX_QUOTE_LINES]
    for blk in blocks:
        if not isinstance(blk, dict) or blk.get("type") != "tool_use":
            continue
        for key, leaf in _leaves(blk.get("input")):
            if any(x in leaf for x in wanted):
                if key in OLD_KEYS:
                    plan.quote_old += 1
                else:
                    plan.quote_other += 1


def plan_strip(body: dict) -> Plan:
    """Analyse the whole history. Counting is stateless: the client re-sends its history every turn,
    so a site counts only in the newest user message and a quote only in the newest assistant message;
    anything else would be counted once per later turn."""
    plan = Plan()
    msgs = body["messages"]
    newest_user = lk.last_user_index(body)
    asst = [i for i, m in enumerate(msgs) if isinstance(m, dict) and m.get("role") == "assistant"]
    newest_asst = asst[-1] if asst else None
    site_lines: list = []
    for key, text, kind in _units(msgs):
        u = strip_listing(text) if kind == "listing" else strip_fences(text)
        if u.reason in ("not_listing", "no_fence"):
            continue
        plan.units += 1
        if u.text is None:
            plan.skips[u.reason] = plan.skips.get(u.reason, 0) + 1
            continue
        plan.units_with_sites += 1
        plan.sites += u.sites
        plan.replacements[key] = u.text
        if key[0] == newest_user:
            plan.sites_new += u.sites
            plan.chars_new += u.chars
        if newest_asst is not None and key[0] < newest_asst:
            site_lines.extend(u.lines)
    if newest_asst is not None:
        _count_quotes(msgs[newest_asst].get("content"), site_lines, plan)
    return plan


def apply_strip(body: dict, replacements: dict) -> dict:
    """A copy of `body` with the planned texts swapped in. Only the path to each changed block is
    copied: `system`, `tools`, assistant messages, every other key and every untouched message stay
    the caller's own objects, and a block's other keys (cache_control, tool_use_id) are kept."""
    if not replacements:
        return body
    msgs = list(body["messages"])
    order = sorted(replacements.items(), key=lambda kv: tuple(-1 if x is None else x for x in kv[0]))
    for (mi, bi, ci), text in order:
        msg = msgs[mi]
        if bi is None:
            msgs[mi] = {**msg, "content": text}
            continue
        blocks = list(msg["content"])
        blk = blocks[bi]
        if blk.get("type") == "text":
            blocks[bi] = {**blk, "text": text}
        elif ci is None:
            blocks[bi] = {**blk, "content": text}
        else:
            inner = list(blk["content"])
            inner[ci] = {**inner[ci], "text": text}
            blocks[bi] = {**blk, "content": inner}
        msgs[mi] = {**msg, "content": blocks}
    out = dict(body)
    out["messages"] = msgs
    return out


@dataclass
class StripCtx:
    mode: str
    plan: Plan
    session: str
    applied: bool


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None) -> tuple:
    """Returns (body, ctx). ctx is None when the layer is off: nothing is read or recorded. In
    `shadow` the body is returned as given; in `on` the planned rewrite is applied. A fault leaves
    the caller's own body unchanged."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    new_body, plan, reason = body, Plan(), "no_sites"
    with lk.timed() as t:
        try:
            if provider != "anthropic":
                reason = "provider"
            elif not lk.is_anthropic_messages(body):
                reason = "shape"
            else:
                plan = plan_strip(body)
                reason = "ok" if plan.sites else "no_sites"
                if mode == "on" and plan.replacements:
                    new_body = apply_strip(body, plan.replacements)
        except Exception as exc:          # a layer fault must never reach the request
            new_body, plan, reason = body, Plan(), "error:" + type(exc).__name__
    applied = new_body is not body
    est = plan.chars_new // 5 if plan.sites_new else 0
    action = "apply" if applied else ("shadow" if (mode == "shadow" and plan.sites) else "skip:" + reason)
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=reason,
        est_tokens_avoided=est or None, est_basis=EST_BASIS if est else None, overhead_ms=t.ms,
        detail={"units": plan.units, "units_with_sites": plan.units_with_sites, "sites": plan.sites,
                "sites_new": plan.sites_new, "chars_new": plan.chars_new,
                "quote_old": plan.quote_old, "quote_other": plan.quote_other,
                "skips": dict(plan.skips)}))
    return new_body, StripCtx(mode, plan, session, applied)
