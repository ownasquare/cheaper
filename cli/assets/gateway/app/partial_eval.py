"""Layer: local constant folding of Python code in user messages (batch C spec section 1).

WHAT IT DOES
------------
Finds fenced Python in a USER message and replaces each maximal, pure integer-literal expression with
its value: `60 * 60 * 24` becomes `86400`. That is the only edit. The edit is made on the source span
(never by `ast.unparse`), so comments, docstrings, quoting and layout survive; every fold is checked by
re-parsing the result and comparing it with the original tree (section "VERIFICATION" below).

WHAT IT DELIBERATELY IS NOT
---------------------------
Not a tool-result folder. A `tool_result` is the file the model is about to edit: the harness copies
`old_string` from what the model was shown, so a folded read can break an exact-match edit. Tool results
are only COUNTED, as characters, so the shadow numbers say how large that ground is. Not a dead-branch
or import remover (sibling `dead_code` owns that), not an assignment eliminator, no names, no calls, no
attribute access, no floats, strings or comparisons in v1. Not an assistant-turn editor. Not a fold of
an untagged fence: the same text means something else in C or Java (`7 / 2`), so only fences tagged
python, py, python3 or py3 count.

WHERE IT STANDS (survey rule 1: prefix stability)
-------------------------------------------------
`fold(text)` is a pure function of the block; the class gate is a pure function of that one message's own
prose (fences removed). Nothing depends on later turns, a clock or a counter, so the client's re-sent
history folds to the same bytes on every turn and the provider's cached prefix does not move. The memo
below is a bounded in-memory CPU cache keyed by SHA-256; an eviction cannot change an output. Nothing
derived from a prompt is written to disk.

VERIFICATION
------------
After the edits the new text is parsed again; its `ast.dump` must equal the dump of the original tree
with exactly the folded nodes replaced by their constants. Any difference, parse error, recursion or
size problem returns the original text and is counted. Only single-line spans are edited, so no comment
and no line number can move.
"""

from __future__ import annotations

import ast
import hashlib
import re
import threading
import warnings
from collections import OrderedDict
from typing import Any, Optional

import layer_kit as lk
import layers
import task_class as tc

LAYER = "partial_eval"
LITERAL_HEADER = "x-cheaper-literal"      # per-request full-fidelity marker (no sibling has landed one)
LITERAL_MARK = "x-cheaper-literal"        # the same string inside a block (a comment) marks that block
PY_TAGS = ("python", "py", "python3", "py3")

MIN_BLOCK_CHARS = 2000                    # spec: not under 500 tokens; 4 chars per token, no tokenizer here
MAX_BLOCK_CHARS = 100_000                 # bound the parse; a larger block is left alone
MIN_GAIN_CHARS = 2                        # a fold must shrink its span by at least this many characters
CHARS_PER_TOKEN = 4                       # deliberately low, so an estimate understates a saving
_MAX_VALUE_BITS = 128                     # no intermediate or result wider than this
_MAX_OPERAND_BITS = 64
_MAX_SHIFT = 64
_MAX_EXP = 64

_NO = object()                            # "not a foldable integer"
_NEWLINE = re.compile(rb"\r\n|\r|\n")     # the tokenizer's line ends; str.splitlines also splits \f and \u2028
# (node type, field) pairs never entered: annotations stay observable under `from __future__ import
# annotations`, and a match pattern has its own grammar.
_SKIP_FIELDS = frozenset({("arg", "annotation"), ("AnnAssign", "annotation"),
                          ("FunctionDef", "returns"), ("AsyncFunctionDef", "returns"),
                          ("match_case", "pattern")})


def est_tokens_saved(chars_saved: int) -> int:
    """Characters saved over 4. An ESTIMATE (no tokenizer in the gateway); the basis is named on every row."""
    return max(0, int(chars_saved)) // CHARS_PER_TOKEN


# ------------------------------------------------------------------------------ evaluation

def _int(v: Any) -> bool:
    return type(v) is int          # excludes bool, which is an int subclass


def _bin(op: ast.AST, a: int, b: int) -> Any:
    """Exact integer arithmetic under hard bounds, or `_NO`. Every bound is checked BEFORE computing,
    so `2 ** 10**9` is refused rather than attempted."""
    if isinstance(op, ast.Add):
        r = a + b
    elif isinstance(op, ast.Sub):
        r = a - b
    elif isinstance(op, ast.Mult):
        if a.bit_length() > _MAX_OPERAND_BITS or b.bit_length() > _MAX_OPERAND_BITS:
            return _NO
        r = a * b
    elif isinstance(op, ast.FloorDiv):
        if b == 0:
            return _NO
        r = a // b
    elif isinstance(op, ast.Mod):
        if b == 0:
            return _NO
        r = a % b
    elif isinstance(op, ast.Pow):
        if b < 0 or b > _MAX_EXP or abs(a).bit_length() * b > _MAX_VALUE_BITS:
            return _NO
        r = a ** b
    elif isinstance(op, ast.LShift):
        if b < 0 or b > _MAX_SHIFT or a.bit_length() + b > _MAX_VALUE_BITS:
            return _NO
        r = a << b
    elif isinstance(op, ast.RShift):
        if b < 0 or b > _MAX_SHIFT:
            return _NO
        r = a >> b
    elif isinstance(op, ast.BitOr):
        r = a | b
    elif isinstance(op, ast.BitAnd):
        r = a & b
    elif isinstance(op, ast.BitXor):
        r = a ^ b
    else:                                   # Div (a float), MatMult
        return _NO
    return r if _int(r) and r.bit_length() <= _MAX_VALUE_BITS else _NO


def _ev(node: ast.AST, cache: dict) -> Any:
    """The integer value of a pure-literal expression tree, else `_NO`. Memoized by node identity."""
    key = id(node)
    if key in cache:
        return cache[key]
    v: Any = _NO
    if isinstance(node, ast.Constant):
        v = node.value if _int(node.value) else _NO
    elif isinstance(node, ast.UnaryOp):
        x = _ev(node.operand, cache)
        if x is not _NO:
            if isinstance(node.op, ast.USub):
                v = -x
            elif isinstance(node.op, ast.UAdd):
                v = x
            elif isinstance(node.op, ast.Invert):
                v = ~x
    elif isinstance(node, ast.BinOp):
        a = _ev(node.left, cache)
        if a is not _NO:
            b = _ev(node.right, cache)
            if b is not _NO:
                v = _bin(node.op, a, b)
    cache[key] = v
    return v


def _line_starts(src: bytes) -> list:
    starts = [0]
    for m in _NEWLINE.finditer(src):
        starts.append(m.end())
    return starts


def _collect(node: ast.AST, cache: dict, starts: list, out: list) -> None:
    """Top-down: the first (maximal) foldable subtree wins and is not entered. No state, no order effects."""
    if isinstance(node, ast.JoinedStr):                 # positions inside an f-string are not trusted
        return
    if isinstance(node, (ast.BinOp, ast.UnaryOp)):
        v = _ev(node, cache)
        if v is not _NO:
            if node.lineno == node.end_lineno:          # a multi-line span could hold a comment
                s = starts[node.lineno - 1] + node.col_offset
                e = starts[node.end_lineno - 1] + node.end_col_offset
                rep = str(v).encode("ascii")
                if (e - s) - len(rep) >= MIN_GAIN_CHARS:
                    out.append((s, e, rep, node, v))
            return
    for name, value in ast.iter_fields(node):
        if (type(node).__name__, name) in _SKIP_FIELDS:
            continue
        if isinstance(value, list):
            for item in value:
                if isinstance(item, ast.AST):
                    _collect(item, cache, starts, out)
        elif isinstance(value, ast.AST):
            _collect(value, cache, starts, out)


class _Substitute(ast.NodeTransformer):
    """The reference tree for verification: the folded nodes replaced by what `ast.parse` produces for
    their literal text (a negative is a `UnaryOp(USub, Constant)`, not a `Constant`)."""

    def __init__(self, repl: dict) -> None:
        self.repl = repl

    def visit(self, node: ast.AST) -> Any:
        v = self.repl.get(id(node), _NO)
        if v is not _NO:
            if v < 0:
                return ast.UnaryOp(op=ast.USub(), operand=ast.Constant(value=-v))
            return ast.Constant(value=v)
        return self.generic_visit(node)


def _parse(text: str) -> ast.AST:
    with warnings.catch_warnings():                     # an invalid escape in pasted code warns on parse
        warnings.simplefilter("ignore")
        return ast.parse(text)


def fold(text: str, *, min_chars: int = MIN_BLOCK_CHARS) -> tuple:
    """`(text, stats)`. Pure. Returns the SAME `str` object when nothing folded. Never raises.

    stats: `reason` ('ok', or why nothing changed), `folded` (nodes), `chars_in`, `chars_saved`."""
    stats = {"reason": "nothing", "folded": 0, "chars_in": 0, "chars_saved": 0}
    try:
        if not isinstance(text, str):
            stats["reason"] = "not_text"
            return text, stats
        stats["chars_in"] = len(text)
        if len(text) < min_chars:
            stats["reason"] = "short"
            return text, stats
        if len(text) > MAX_BLOCK_CHARS:
            stats["reason"] = "too_large"
            return text, stats
        if LITERAL_MARK in text.lower():
            stats["reason"] = "literal_marker"
            return text, stats
        src = text.encode("utf-8")
        try:
            tree = _parse(text)
        except RecursionError:
            stats["reason"] = "recursion"
            return text, stats
        except (SyntaxError, ValueError, MemoryError, OverflowError):
            stats["reason"] = "parse"
            return text, stats
        starts = _line_starts(src)
        edits: list = []
        _collect(tree, {}, starts, edits)
        if not edits:
            return text, stats
        edits.sort(key=lambda e: e[0])
        pieces, pos = [], 0
        for s, e, rep, _node, _v in edits:
            if s < pos:                                 # overlapping spans cannot happen; refuse if they do
                stats["reason"] = "verify_fail"
                return text, stats
            pieces.append(src[pos:s])
            pieces.append(rep)
            pos = e
        pieces.append(src[pos:])
        new_text = b"".join(pieces).decode("utf-8")
        if len(new_text) >= len(text):
            stats["reason"] = "no_gain"
            return text, stats
        repl = {id(n): v for _s, _e, _r, n, v in edits}
        want = ast.dump(_Substitute(repl).visit(tree))  # mutates `tree` in place; it is not used again
        if ast.dump(_parse(new_text)) != want:
            stats["reason"] = "verify_fail"
            return text, stats
        stats.update(reason="ok", folded=len(edits), chars_saved=len(text) - len(new_text))
        return new_text, stats
    except RecursionError:
        stats["reason"] = "recursion"
        return text, stats
    except Exception:                                   # a fault must leave the block as it was
        stats["reason"] = "error"
        return text, stats


# ----------------------------------------------------------------------------------- memo

MEMO_MAX_ENTRIES = 256
MEMO_MAX_CHARS = 4_000_000                # total characters of folded text held

_memo: "OrderedDict[str, tuple]" = OrderedDict()
_memo_chars = 0
_memo_lock = threading.Lock()


def memo_clear() -> None:
    global _memo_chars
    with _memo_lock:
        _memo.clear()
        _memo_chars = 0


def memo_size() -> tuple:
    with _memo_lock:
        return len(_memo), _memo_chars


def fold_cached(text: str) -> tuple:
    """`fold(text)` through a bounded LRU keyed by the SHA-256 of the block. A CPU cache for history the
    client re-sends every turn: `fold` is pure, so a miss recomputes the identical answer."""
    global _memo_chars
    try:
        key = hashlib.sha256(text.encode("utf-8")).hexdigest()
    except Exception:
        return fold(text)
    with _memo_lock:
        hit = _memo.get(key)
        if hit is not None:
            _memo.move_to_end(key)
    if hit is not None:
        new_text, stats = hit
        return (text if new_text is None else new_text), dict(stats)
    new_text, stats = fold(text)
    changed = new_text is not text
    with _memo_lock:
        _memo[key] = (new_text if changed else None, dict(stats))
        _memo.move_to_end(key)
        if changed:
            _memo_chars += len(new_text)
        while len(_memo) > MEMO_MAX_ENTRIES or _memo_chars > MEMO_MAX_CHARS:
            _k, (old, _s) = _memo.popitem(last=False)
            if old is not None:
                _memo_chars -= len(old)
    return new_text, stats


# ----------------------------------------------------------------------------- fences

_LINES = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")
_OPEN = re.compile(r"(`{3,}|~{3,})[ \t]*([^\s`]*)")
_NUMBERED = re.compile(r"^\s*\d+[\t\u2192]")           # a file read listing: "  12<TAB>code"

_TAG_BUCKET = {
    "python": "python", "py": "python", "python3": "python", "py3": "python",
    "javascript": "javascript", "js": "javascript", "jsx": "javascript",
    "typescript": "typescript", "ts": "typescript", "tsx": "typescript",
    "json": "json", "bash": "shell", "sh": "shell", "shell": "shell", "zsh": "shell", "console": "shell",
    "html": "markup", "xml": "markup", "css": "markup", "sql": "sql", "go": "go", "rust": "rust",
    "rs": "rust", "java": "java", "c": "c", "cpp": "c", "c++": "c", "csharp": "c", "cs": "c",
    "ruby": "ruby", "rb": "ruby", "yaml": "config", "yml": "config", "toml": "config",
    "diff": "diff", "text": "text", "txt": "text", "md": "text", "markdown": "text", "": "untagged",
}
_EXT_CODE = frozenset({"js", "ts", "tsx", "jsx", "go", "rs", "java", "c", "h", "cpp", "rb", "php", "sh",
                       "sql", "css", "html", "swift", "kt"})


def split_fences(text: str) -> tuple:
    """`(lines, fences)`: `fences` is `[(open_i, close_i, tag)]`, the code being `lines[open_i+1:close_i]`.
    Only a fence that starts in column 0 and is closed is returned; an unclosed one is left alone."""
    lines = _LINES.findall(text)
    fences, i, n = [], 0, len(lines)
    while i < n:
        m = _OPEN.match(lines[i])
        if m is None or (m.group(1)[0] == "`" and "`" in lines[i][m.end(2):]):
            i += 1
            continue
        mark, close = m.group(1), -1
        for j in range(i + 1, n):
            s = lines[j].strip()
            if len(s) >= len(mark) and set(s) == {mark[0]}:
                close = j
                break
        if close < 0:
            break
        fences.append((i, close, m.group(2).lower()))
        i = close + 1
    return lines, fences


def _bucket(tag: str) -> str:
    return _TAG_BUCKET.get(tag, "other")


def _tool_use_exts(msgs: list) -> dict:
    """tool_use id -> file extension bucket, from the assistant turns of THIS request."""
    out: dict = {}
    for m in msgs:
        c = m.get("content") if isinstance(m, dict) and m.get("role") == "assistant" else None
        if not isinstance(c, list):
            continue
        for b in c:
            if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("id"), str):
                inp = b.get("input")
                path = (inp.get("file_path") or inp.get("path")) if isinstance(inp, dict) else None
                if isinstance(path, str) and "." in path.rsplit("/", 1)[-1]:
                    ext = path.rsplit(".", 1)[-1].lower()
                    out[b["id"]] = "py" if ext == "py" else ("other_code" if ext in _EXT_CODE else "other")
    return out


def _tool_result_chars(blk: dict) -> tuple:
    """`(chars, numbered)` of one tool_result block's text, never the text itself."""
    c = blk.get("content")
    if isinstance(c, list):
        c = "\n".join(b["text"] for b in c if isinstance(b, dict) and isinstance(b.get("text"), str))
    if not isinstance(c, str):
        return 0, False
    head = c.lstrip("\r\n")[:80]
    return len(c), bool(_NUMBERED.match(head))


# -------------------------------------------------------------------------- one request

COUNTERS = layers.Counters()
GATE_CLASSES = (tc.EXPLAIN, tc.SUMMARIZE, tc.REVIEW)
BASIS = "chars_div_4_est"
_FALSE = ("0", "false", "off", "no")
_USAGE_IN = ("input_tokens", "cache_read", "cache_create_5m", "cache_create_1h")


def _literal_header(headers: Any) -> bool:
    v = lk.header(headers, LITERAL_HEADER)
    return v is not None and v.strip().lower() not in _FALSE


class _Acc:
    """Counts and sizes for one request. Never text, never a hash of text."""
    __slots__ = ("tag_chars", "tr_chars", "reasons", "class_skip", "blocks", "folded",
                 "chars_saved", "tail_chars", "hist_chars")

    def __init__(self) -> None:
        self.tag_chars, self.tr_chars, self.reasons, self.class_skip = {}, {}, {}, {}
        self.blocks = self.folded = self.chars_saved = self.tail_chars = self.hist_chars = 0


def _add(d: dict, k: str, n: int = 1) -> None:
    d[k] = d.get(k, 0) + n


def _scan_message(content: Any, is_tail: bool, tu_ext: dict, acc: _Acc, apply: bool) -> Any:
    """The message's new `content` when `apply` and something folded, else None. Tallies reach either way.

    The class gate reads THIS message's own prose (fences removed) and nothing else, so a block folds the
    same on every later turn (prefix stability)."""
    if isinstance(content, str):
        parts: list = [(None, content)]
    elif isinstance(content, list):
        parts = []
        for i, b in enumerate(content):
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text" and isinstance(b.get("text"), str):
                parts.append((i, b["text"]))
            elif b.get("type") == "tool_result":                  # counted, never folded
                chars, numbered = _tool_result_chars(b)
                if numbered and chars >= MIN_BLOCK_CHARS:
                    _add(acc.tr_chars, tu_ext.get(b.get("tool_use_id"), "unknown"), chars)
    else:
        return None
    scanned, prose, targets = [], [], []                          # targets: (part, fence)
    for pn, (_i, text) in enumerate(parts):
        lines, fences = split_fences(text)
        scanned.append((lines, fences))
        covered: set = set()
        for fn, (a, z, tag) in enumerate(fences):
            _add(acc.tag_chars, _bucket(tag), sum(len(x) for x in lines[a + 1:z]))
            covered.update(range(a, z + 1))
            if tag in PY_TAGS:
                targets.append((pn, fn))
        prose.append("".join(x for k, x in enumerate(lines) if k not in covered))
    if not targets:
        return None
    cls = tc.classify_text("\n".join(prose)).name
    if cls not in GATE_CLASSES:
        _add(acc.class_skip, cls, len(targets))
        return None
    new_lines = {pn: list(scanned[pn][0]) for pn, _fn in targets}
    changed: set = set()
    for pn, fn in targets:
        lines, fences = scanned[pn]
        a, z, _tag = fences[fn]
        acc.blocks += 1
        new_code, st = fold_cached("".join(lines[a + 1:z]))
        _add(acc.reasons, st["reason"])
        if st["reason"] != "ok" or z <= a + 1:
            continue
        acc.folded += st["folded"]
        acc.chars_saved += st["chars_saved"]
        if is_tail:
            acc.tail_chars += st["chars_saved"]
        else:
            acc.hist_chars += st["chars_saved"]
        nl = new_lines[pn]
        nl[a + 1] = new_code
        for k in range(a + 2, z):
            nl[k] = ""
        changed.add(pn)
    if not apply or not changed:
        return None
    new_text = {pn: "".join(new_lines[pn]) for pn in changed}
    if isinstance(content, str):
        return new_text[0]
    out = list(content)
    for pn in changed:
        i = parts[pn][0]
        out[i] = {**content[i], "text": new_text[pn]}
    return out


def _plan(body: dict, apply: bool) -> tuple:
    msgs = body["messages"]
    acc, tu_ext, last, new_msgs = _Acc(), _tool_use_exts(msgs), lk.last_user_index(body), None
    for idx, m in enumerate(msgs):
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        nc = _scan_message(m.get("content"), idx == last, tu_ext, acc, apply)
        if nc is not None:
            if new_msgs is None:
                new_msgs = list(msgs)
            new_msgs[idx] = {**m, "content": nc}
    if new_msgs is None:
        return body, acc
    nb = dict(body)                     # only the path to the changed message is new; system, tools and
    nb["messages"] = new_msgs           # every earlier message stay the same objects
    return nb, acc


class PartialEvalCtx:
    __slots__ = ("mode", "session", "applied", "blocks", "folded", "chars_saved", "tail_chars", "hist_chars")

    def __init__(self, mode: str, session: str, applied: bool, acc: _Acc) -> None:
        self.mode, self.session, self.applied = mode, session, applied
        self.blocks, self.folded, self.chars_saved = acc.blocks, acc.folded, acc.chars_saved
        self.tail_chars, self.hist_chars = acc.tail_chars, acc.hist_chars


def run(body: Any, *, mode: str, headers: Any = None, session: str = "", sink: Any = None) -> tuple:
    """`(body, ctx)` for an explicit `mode` ('off' | 'shadow' | 'on'). Never raises. Returns the CALLER'S OWN
    body object whenever nothing changed (off, shadow, no fence, a gate, a fault). `shadow` runs the whole
    decision and records what `on` would have saved; it never changes the body and writes no ledger row."""
    if mode not in ("shadow", "on"):
        return body, None
    try:
        if not lk.is_anthropic_messages(body):
            COUNTERS.bump("skip.shape")
            return body, None
        if _literal_header(headers):
            COUNTERS.bump("skip.literal_header")
            lk.emit(sink, lk.LayerEvent(LAYER, mode, "skip:literal_header", False, session=session,
                                        reason="literal_header"))
            return body, None
        with lk.timed() as t:
            new_body, acc = _plan(body, apply=(mode == "on"))
        applied = new_body is not body
        COUNTERS.bump("requests")
        for k, n in acc.tag_chars.items():
            COUNTERS.bump("reach.text_fence." + k, n)
        for k, n in acc.tr_chars.items():
            COUNTERS.bump("reach.tool_result." + k, n)
        for k, n in acc.reasons.items():
            COUNTERS.bump("fold." + k, n)
        for k, n in acc.class_skip.items():
            COUNTERS.bump("class_gate." + k, n)
        if acc.chars_saved:
            COUNTERS.bump(("saved_chars." if applied else "would_save_chars.") + mode, acc.chars_saved)
        if applied:
            action, reason = "apply", "ok"
        elif mode == "shadow" and acc.chars_saved:
            action, reason = "shadow", "ok"
        else:
            reason = ("class_gate" if acc.class_skip and not acc.blocks
                      else "no_python_fence" if not acc.blocks else "nothing_to_fold")
            action = "skip:" + reason
        lk.emit(sink, lk.LayerEvent(
            LAYER, mode, action, applied, session=session, reason=reason, overhead_ms=t.ms,
            detail={"blocks": acc.blocks, "folded": acc.folded, "chars_saved": acc.chars_saved,
                    "tail_chars": acc.tail_chars, "hist_chars": acc.hist_chars,
                    "text_fence_chars": acc.tag_chars, "tool_result_chars": acc.tr_chars,
                    "reasons": acc.reasons, "class_skipped": acc.class_skip}))
        return new_body, PartialEvalCtx(mode, session, applied, acc)
    except Exception as exc:                          # a layer fault must never reach the request
        COUNTERS.bump("error")
        lk.emit(sink, lk.LayerEvent(LAYER, mode, "skip:error", False, session=session,
                                    reason="error:" + type(exc).__name__))
        return body, None


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Any] = None) -> tuple:
    """The seam-shaped entry (same shape as `output_budget.pre_forward`): reads the mode from the kill
    switches, then `run`. `layer_mode` is 'off' until this layer's name is in `layer_kit.LAYERS`."""
    if provider != "anthropic":
        return body, None
    return run(body, mode=lk.layer_mode(LAYER, headers, env), headers=headers, session=session, sink=sink)


def post_usage(ctx: Optional[PartialEvalCtx], usage: Any, *, record_event: Any = None, model: str = "") -> None:
    """After the provider answered. Adds the provider-reported input tokens of a scanned request to the
    reach denominator and, in `on` only, writes ONE ledger row for the request: `tokens_avoided` is an
    ESTIMATE (`BASIS`), valued at the cache-read rate because folded history is re-read from the cache.
    `detail` keeps the tail and history split so a reader can re-value the tail at the fresh rate. The
    dollar figure is derived by the writer from the model and `token_class`; this layer stores none.
    An unreported usage, a missing request id or a missing writer records nothing."""
    if ctx is None:
        return
    try:
        u = usage if isinstance(usage, dict) or hasattr(usage, "get") else {}
        if u.get("status") not in (None, 200) or u.get("usage_source") != "body":
            COUNTERS.bump("usage_unreported")
            return
        total = sum(v for v in (u.get(k) for k in _USAGE_IN) if isinstance(v, int) and not isinstance(v, bool))
        COUNTERS.bump("reach.input_tokens", total)
        COUNTERS.bump("reach.requests_with_usage")
        rid = u.get("request_id")
        if not (ctx.applied and ctx.mode == "on" and ctx.chars_saved > 0):
            return
        if record_event is None or not isinstance(rid, str) or not rid:
            COUNTERS.bump("row.skipped_no_writer_or_id")
            return
        record_event(
            LAYER, tokens_avoided=est_tokens_saved(ctx.chars_saved), tokens_spent=0, model=model or None,
            token_class="cache_read", request_id=rid, session=ctx.session, basis=BASIS,
            detail={"tail_tokens": est_tokens_saved(ctx.tail_chars),
                    "history_tokens": est_tokens_saved(ctx.hist_chars),
                    "folded": ctx.folded, "blocks": ctx.blocks})
        COUNTERS.bump("row.recorded")
    except Exception:
        COUNTERS.bump("record_error")
