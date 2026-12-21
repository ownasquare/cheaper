"""Layer: AST code-diff minimisation (`ast_diff`), spec section 1 of the AST-diff set.

WHAT IT DOES
------------
A model that re-reads a Python file it already read gets the second copy as a `tool_result`. Most of
that copy is byte-identical to the first. This layer replaces a later copy with a short header, the
definitions that changed (shown in full, with their real line numbers) and one marker line for each run
of unchanged lines. The marker says which lines of the EARLIER read hold the same text, so the model
reads them there. The earlier read is in the same request, so the model can see it; a base that lived
only in a gateway cache would be invisible to it, and is never used.

WHAT MAKES IT SAFE (each is a test)
-----------------------------------
* LOSSLESS. `reconstruct(base, reduced)` rebuilds the real block byte for byte, and `reduce_text` runs
  that check on every rewrite and refuses (`verify_failed`) when it does not hold. "Unchanged" is a
  byte-identical source span, not an equal syntax tree: a comment or whitespace edit is a change.
* PURE. The output for block k is a function of the request up to k. No clock, no session state and no
  memo is needed for it to be right (the caches below only save time). So the client's re-sent history
  reproduces the same bytes every turn and the provider's cached prefix is not moved by this layer. The
  wall-clock budget can only stop a NEW computation from starting, and a stopped one is pinned as "left
  in full" for the life of the process, so a block never times out on one turn and succeeds on the next.
* A base is only a block the model sees IN FULL. A reduced block is never a base: no chains.
* Python only, through the stdlib `ast`. tree-sitter is a new dependency (phase two, the owner's call).
  Anything that is not a numbered `.py` file read is left alone.
* The caller's body is never mutated; `shadow` returns the very same object.

WHEN IT STANDS DOWN (each is a counter `ast_diff.<reason>`)
  mode off / literal           CHEAPER_LAYER_AST_DIFF unset, the kill switches, or `x-cheaper-literal`
  context_management           the provider may clear the base the model is meant to read
  no_base / too_small          first read of the file, or a block under 300 tokens (1,200 chars at 4/token)
  unparseable_view             not a numbered `.py` read, a parse error, or a numbering that cannot be reproduced
  no_unchanged_run / below_gain  nothing worth omitting (at least 100 tokens and 15% must be saved)
  too_large / too_many         over the size caps (deterministic), `timeout` after the backstop budget

ACCOUNTING
----------
Tokens are chars/4, deliberately LOW (layer_kit's 3.5 is "deliberately high", right for a size gate and
wrong for a saving). One ledger row per request (the table is unique on (request_id, layer)) is valued at
the CACHE-READ rate: after its first turn a block is re-sent on every request and is a cache read there.
The row carries `tokens_spent` when this request provably moved a warm prefix (the layer was switched on
under a live session): the estimated suffix that stopped being a cache read. With no record of the
session it says `prefix_move: unknown` instead of guessing. No path or code is stored: counts and sizes.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import threading
import time
import warnings
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import layer_kit as lk
import layers

LAYER = "ast_diff"
BASIS = "est_chars_div_4"
SHADOW_BASIS = "shadow_estimate"

CHARS_PER_TOKEN = 4                       # deliberately low: this is a saving, not a size gate
MIN_BLOCK_TOKENS = 300                    # spec 1.3
MIN_BLOCK_CHARS = MIN_BLOCK_TOKENS * CHARS_PER_TOKEN
MIN_GAIN_TOKENS = 100
MIN_GAIN_RATIO = 0.15
MIN_RUN_SAVING_CHARS = 240                # a run is omitted only when the marker saves this much
MAX_BLOCK_CHARS = 400_000                 # deterministic caps: a block over them is left alone
MAX_BLOCK_LINES = 8_000
MAX_CANDIDATES = 200                      # eligible file reads considered per request, in order
MAX_DEPTH = 3                             # class nesting that is split into members
BUDGET_MS = 150.0                         # backstop only; the hard ceiling is lk.LATENCY_BUDGET_MS
CACHE_TTL_S = 300.0                       # the provider's default prompt-cache lifetime

LITERAL_HEADER = "x-cheaper-literal"      # PROPOSED full-fidelity marker (no sibling had landed one)
_FALSY = ("0", "false", "off", "no")
_TRUTHY = ("1", "true", "yes", "on", "all")

# Tools whose `tool_result` is a file read. Edit-style tools carry a path too but their result is a
# confirmation, not the file.
_READ_TOOLS = {"read", "read_file", "readfile", "view", "view_file", "open_file"}
_EDITOR_TOOLS = {"str_replace_based_edit_tool", "str_replace_editor"}

HEADER_PREFIX = "[ast_diff: partial re-read of "
_NUM = re.compile(r"^( *)(\d+)([\t\u2192])")
_MARKER = re.compile(
    r"^\[ast_diff: lines (\d+)-(\d+) unchanged, identical to lines (\d+)-(\d+) of the earlier read"
    r"(?:: .*)?\]$")

COUNTERS = layers.Counters()


# --------------------------------------------------------------------------------------- caches

_MISS = object()


class _Lru:
    """A bounded, thread-safe cache. It only ever saves time; no decision reads its state."""

    def __init__(self, max_entries: int, max_bytes: int) -> None:
        self._d: "OrderedDict[Any, tuple]" = OrderedDict()
        self._bytes = 0
        self._max_entries, self._max_bytes = max_entries, max_bytes
        self._lock = threading.Lock()

    def get(self, key: Any) -> Any:
        with self._lock:
            hit = self._d.get(key)
            if hit is None:
                return _MISS
            self._d.move_to_end(key)
            return hit[0]

    def put(self, key: Any, value: Any, size: int) -> None:
        with self._lock:
            old = self._d.pop(key, None)
            if old is not None:
                self._bytes -= old[1]
            self._d[key] = (value, size)
            self._bytes += size
            while self._d and (len(self._d) > self._max_entries or self._bytes > self._max_bytes):
                _, (_, s) = self._d.popitem(last=False)
                self._bytes -= s

    def clear(self) -> None:
        with self._lock:
            self._d.clear()
            self._bytes = 0


_RESULTS = _Lru(1024, 24_000_000)         # (base hash, block hash, path, anchor) -> Reduction | reason
_VIEWS = _Lru(96, 24_000_000)             # text hash -> (View, segments) | None
_PINNED: set = set()                      # keys whose new computation was refused by the backstop
_PINNED_MAX = 8192
_SESSIONS: "OrderedDict[str, tuple]" = OrderedDict()   # accounting only: session -> (ts, n_messages, {hash: wire_reduced})
_SESSIONS_MAX = 256
_STATE_LOCK = threading.Lock()


def reset_state() -> None:
    """Forget every cache and the accounting record (tests; a process restart does the same)."""
    _RESULTS.clear()
    _VIEWS.clear()
    with _STATE_LOCK:
        _PINNED.clear()
        _SESSIONS.clear()
    COUNTERS.reset()


def _digest(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8", "surrogatepass"), digest_size=16).hexdigest()


# ---------------------------------------------------------------------------------- numbered view


@dataclass(frozen=True)
class View:
    """A file read as a tool prints it: a number, a separator, then the line's own text."""
    first_no: int
    width: int
    sep: str
    code: tuple          # each line's text, prefix removed
    tail: tuple          # the lines after the last numbered one, verbatim (e.g. a reminder block)

    @property
    def last_no(self) -> int:
        return self.first_no + len(self.code) - 1

    def prefix(self, n: int) -> str:
        return f"{n:>{self.width}}{self.sep}"


def parse_numbered(text: str) -> Optional[View]:
    """The view for a numbered file read, or None. Every numbered line must reproduce exactly from
    one template (field width, separator, consecutive numbers), or this is not a view it can edit."""
    if not isinstance(text, str) or not text:
        return None
    lines = text.split("\n")
    m = _NUM.match(lines[0])
    if m is None:
        return None
    pad, digits, sep = m.groups()
    width, first = len(pad) + len(digits), int(digits)
    if first < 1:
        return None
    code, n, i = [], first, 0
    while i < len(lines):
        pfx = f"{n:>{width}}{sep}"
        if not lines[i].startswith(pfx):
            break
        code.append(lines[i][len(pfx):])
        n += 1
        i += 1
    if not code:
        return None
    for line in code:
        # a bare carriage return inside a line would make Python count more lines than we do
        j = line.find("\r")
        if j != -1 and j != len(line) - 1:
            return None
    return View(first, width, sep, tuple(code), tuple(lines[i:]))


# ------------------------------------------------------------------------------- segmentation


@dataclass(frozen=True)
class Seg:
    key: tuple
    start: int           # index into View.code, inclusive
    end: int             # exclusive
    name: str


_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _span_start(st: ast.stmt) -> int:
    first = st.lineno
    for d in getattr(st, "decorator_list", None) or ():
        first = min(first, d.lineno)
    return first - 1


def _kind(st: ast.stmt) -> tuple:
    if isinstance(st, _DEFS):
        return "def", st.name
    if isinstance(st, ast.ClassDef):
        return "class", st.name
    if isinstance(st, (ast.Import, ast.ImportFrom)):
        return "imports", ""
    if isinstance(st, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        tgt = st.targets[0] if isinstance(st, ast.Assign) and st.targets else getattr(st, "target", None)
        return "assign", tgt.id if isinstance(tgt, ast.Name) else ""
    return "stmt", type(st).__name__


def _split(stmts: list, lo: int, hi: int, scope: tuple, qual: str, depth: int, out: list) -> int:
    """Partition [lo, hi) among `stmts`. A statement's segment runs from the end of the previous one, so
    the comments and blank lines above it, and its decorators, travel with it. Returns the cursor."""
    cursor, seen = lo, {}
    for st in stmts:
        kind, name = _kind(st)
        occ = seen.get((kind, name), 0)
        seen[(kind, name)] = occ + 1
        key = scope + ((kind, name, occ),)
        qname = (f"{qual}.{name}" if qual else name) if name else kind
        end = max(cursor, min(hi, st.end_lineno))
        if isinstance(st, ast.ClassDef) and depth < MAX_DEPTH:
            first = next((i for i, b in enumerate(st.body) if isinstance(b, _DEFS + (ast.ClassDef,))), None)
            if first is not None:
                members_at = max(cursor, _span_start(st.body[first]))
                if members_at > cursor:
                    out.append(Seg(key + (("header",),), cursor, members_at, f"class {qname}"))
                c2 = _split(st.body[first:], members_at, end, key, qname, depth + 1, out)
                if c2 < end:
                    out.append(Seg(key + (("rest",),), c2, end, f"class {qname}"))
                cursor = end
                continue
        if end > cursor:
            out.append(Seg(key, cursor, end, qname if kind in ("def", "class") else (name or kind)))
        cursor = end
    return cursor


def segment(view: View) -> Optional[list]:
    """Segments that cover every line of the view exactly once, or None when it will not parse."""
    if len(view.code) > MAX_BLOCK_LINES:
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse("\n".join(view.code))
    except Exception:
        return None
    segs: list = []
    cursor = _split(tree.body, 0, len(view.code), (), "", 0, segs)
    if cursor < len(view.code):
        segs.append(Seg(("eof",), cursor, len(view.code), "end of file"))
    pos = 0
    for s in segs:                      # the partition is the whole safety argument: prove it
        if s.start != pos or s.end <= s.start:
            return None
        pos = s.end
    return segs if pos == len(view.code) else None


def _view_and_segs(text: str) -> Optional[tuple]:
    h = _digest(text)
    hit = _VIEWS.get(h)
    if hit is not _MISS:
        return hit
    v = parse_numbered(text)
    out = None
    if v is not None:
        segs = segment(v)
        out = (v, segs) if segs is not None else None
    _VIEWS.put(h, out, len(text) * 2 if out else 64)
    return out


# ------------------------------------------------------------------------------- the reduction


@dataclass(frozen=True)
class Reduction:
    text: str
    chars_before: int
    chars_after: int
    omitted_runs: int
    omitted_lines: int
    total_lines: int

    @property
    def saved_chars(self) -> int:
        return self.chars_before - self.chars_after


def _marker(a: int, b: int, c: int, d: int, names: list) -> str:
    shown, seen = [], set()
    for n in names:
        if n not in seen:
            seen.add(n)
            shown.append(n)
    label = ", ".join(shown)
    if len(label) > 70:
        label = label[:67].rstrip(", ") + "..."
    label = label.replace("]", "").replace("\n", " ")
    tail = f": {label}" if label else ""
    return f"[ast_diff: lines {a}-{b} unchanged, identical to lines {c}-{d} of the earlier read{tail}]"


def _header(path: str, anchor: str) -> str:
    return (f"{HEADER_PREFIX}{path}. Marked ranges are unchanged: identical to the same lines of the "
            f"earlier read {anchor}. Every other line is shown in full with its real line number. "
            f"This is not the whole file; do not write the file from this view alone.]")


def reconstruct(base_text: str, reduced_text: str) -> Optional[str]:
    """The block a reduced view stands for, from the earlier read it points at. None when the view
    does not parse as one. This is both the test oracle and the runtime guard of `reduce_text`."""
    bv = parse_numbered(base_text)
    if bv is None or not isinstance(reduced_text, str):
        return None
    lines = reduced_text.split("\n")
    if not lines or not lines[0].startswith(HEADER_PREFIX):
        return None
    out: list = []
    nxt: Optional[int] = None
    i = 1
    while i < len(lines):
        ln = lines[i]
        m = _MARKER.match(ln)
        if m:
            a, b, c, d = (int(x) for x in m.groups())
            if b < a or b - a != d - c or c < bv.first_no or d > bv.last_no:
                return None
            if nxt is not None and a != nxt:
                return None
            for off in range(b - a + 1):
                out.append(bv.prefix(a + off) + bv.code[c - bv.first_no + off])
            nxt = b + 1
            i += 1
            continue
        if nxt is None:
            nm = _NUM.match(ln)
            if nm is None:
                break
            nxt = int(nm.group(2))
        if not ln.startswith(bv.prefix(nxt)):
            break
        out.append(ln)
        nxt += 1
        i += 1
    out.extend(lines[i:])
    return "\n".join(out)


def reduce_text(base_text: str, block_text: str, *, path: str, anchor: str) -> Any:
    """A `Reduction`, or a short reason string (`unparseable_view`, `no_unchanged_run`, ...).

    Pure: it depends on these four strings only."""
    nb, nn = _view_and_segs(base_text), _view_and_segs(block_text)
    if nb is None or nn is None:
        return "unparseable_view"
    (bv, bsegs), (nv, nsegs) = nb, nn
    if (bv.width, bv.sep) != (nv.width, nv.sep):
        return "fmt_mismatch"
    base_by_key = {s.key: s for s in bsegs}

    # classify: each new segment is unchanged (same key, same exact text in the base) or sent
    runs: list = []                     # ("keep", s, e) | ("omit", s, e, bs, be, names)
    for s in nsegs:
        b = base_by_key.get(s.key)
        same = (b is not None and (b.end - b.start) == (s.end - s.start)
                and bv.code[b.start:b.end] == nv.code[s.start:s.end])
        if same:
            last = runs[-1] if runs else None
            if last and last[0] == "omit" and last[2] == s.start and last[4] == b.start:
                runs[-1] = ("omit", last[1], s.end, last[3], b.end, last[5] + [s.name])
            else:
                runs.append(("omit", s.start, s.end, b.start, b.end, [s.name]))
        else:
            last = runs[-1] if runs else None
            if last and last[0] == "keep":
                runs[-1] = ("keep", last[1], s.end)
            else:
                runs.append(("keep", s.start, s.end))

    # an unchanged run is worth a marker only when the marker is much shorter than the run
    lines_out: list = []
    omitted_runs = omitted_lines = 0

    def prefixed(s: int, e: int) -> list:
        return [nv.prefix(nv.first_no + i) + nv.code[i] for i in range(s, e)]

    for r in runs:
        if r[0] == "omit":
            _, s, e, bs, be, names = r
            mk = _marker(nv.first_no + s, nv.first_no + e - 1, bv.first_no + bs, bv.first_no + be - 1, names)
            run_chars = sum(len(x) + 1 for x in prefixed(s, e))
            if run_chars - len(mk) >= MIN_RUN_SAVING_CHARS:
                lines_out.append(mk)
                omitted_runs += 1
                omitted_lines += e - s
                continue
            lines_out.extend(prefixed(s, e))
        else:
            lines_out.extend(prefixed(r[1], r[2]))
    if not omitted_runs:
        return "no_unchanged_run"

    text = "\n".join([_header(path, anchor)] + lines_out + list(nv.tail))
    saved = len(block_text) - len(text)
    if saved // CHARS_PER_TOKEN < MIN_GAIN_TOKENS or saved < MIN_GAIN_RATIO * len(block_text):
        return "below_gain"
    if reconstruct(base_text, text) != block_text:        # the guard: a lossy view is never sent
        return "verify_failed"
    return Reduction(text, len(block_text), len(text), omitted_runs, omitted_lines, len(nv.code))


# ----------------------------------------------------------------------------- request scanning


def literal_requested(headers: Any) -> bool:
    """`x-cheaper-literal`: the caller needs this request's code exactly as written. Proposed here
    because no sibling layer had landed a full-fidelity marker; a sibling's, if it lands first, is the
    same name. Any value except 0/false/off/no counts; a list of names counts when it names this layer."""
    v = lk.header(headers, LITERAL_HEADER)
    if v is None:
        return False
    parts = {p.strip().lower() for p in v.split(",") if p.strip()}
    if not parts:
        return True
    if parts <= set(_FALSY):
        return False
    return bool(parts & (set(_TRUTHY) | {LAYER}))


def _read_path(use: Any) -> Optional[str]:
    """The `.py` path of a file-read tool call, or None."""
    if not isinstance(use, tuple) or len(use) != 2:
        return None
    name, inp = use
    if not isinstance(name, str) or not isinstance(inp, dict):
        return None
    low = name.strip().lower()
    if low in _EDITOR_TOOLS:
        if inp.get("command") != "view":
            return None
    elif low not in _READ_TOOLS:
        return None
    for k in ("file_path", "path", "filepath"):
        p = inp.get(k)
        if isinstance(p, str) and p.strip().lower().endswith(".py"):
            return p.strip()
    return None


def _candidates(messages: list) -> tuple:
    """(tool_use id -> (name, input), [(msg, block, sub, tool_use_id, text)]) in message order."""
    uses: dict = {}
    cands: list = []
    for mi, m in enumerate(messages):
        c = m.get("content") if isinstance(m, dict) else None
        if not isinstance(c, list):
            continue
        for bi, b in enumerate(c):
            if not isinstance(b, dict):
                continue
            t = b.get("type")
            if t == "tool_use" and isinstance(b.get("id"), str):
                uses[b["id"]] = (b.get("name"), b.get("input"))
            elif t == "tool_result" and not b.get("is_error") and isinstance(b.get("tool_use_id"), str):
                content = b.get("content")
                if isinstance(content, str):
                    cands.append((mi, bi, None, b["tool_use_id"], content))
                elif (isinstance(content, list) and len(content) == 1 and isinstance(content[0], dict)
                      and content[0].get("type") == "text" and isinstance(content[0].get("text"), str)):
                    cands.append((mi, bi, 0, b["tool_use_id"], content[0]["text"]))
    return uses, cands


@dataclass
class Rep:
    msg: int
    blk: int
    sub: Optional[int]
    new_text: str
    chars_before: int
    chars_after: int
    block_hash: str


def _plan(messages: list, t0: float, budget_ms: float) -> tuple:
    """Decide every eligible block. Returns (replacements, considered, {block hash: (reduced, msg)})."""
    uses, cands = _candidates(messages)
    latest_full: dict = {}              # path -> (text, hash, tool_use_id): the latest block shown in FULL
    reps: list = []
    wire: dict = {}                     # accounting only
    considered = 0
    for mi, bi, si, tid, text in cands:
        path = _read_path(uses.get(tid))
        if path is None:
            continue
        if len(text) > MAX_BLOCK_CHARS or text.count("\n") + 1 > MAX_BLOCK_LINES + 64:
            COUNTERS.bump("ast_diff.too_large")
            continue
        if considered >= MAX_CANDIDATES:
            COUNTERS.bump("ast_diff.too_many")
            break
        considered += 1
        h = _digest(text)
        base = latest_full.get(path)
        if base is None or len(text) < MIN_BLOCK_CHARS:
            COUNTERS.bump("ast_diff.no_base" if base is None else "ast_diff.too_small")
            latest_full[path] = (text, h, tid)
            continue
        key = (base[1], h, path, base[2])
        res = _RESULTS.get(key)
        if res is _MISS:
            with _STATE_LOCK:
                pinned = key in _PINNED
            if pinned:
                res = "timeout"
            elif (time.perf_counter() - t0) * 1000.0 > budget_ms:
                with _STATE_LOCK:
                    if len(_PINNED) < _PINNED_MAX:
                        _PINNED.add(key)
                COUNTERS.bump("ast_diff.timeout")
                res = "timeout"
            else:
                try:
                    res = reduce_text(base[0], text, path=path, anchor=base[2])
                except Exception:
                    res = "error"
                    COUNTERS.bump("ast_diff.error")
                _RESULTS.put(key, res, (len(res.text) if isinstance(res, Reduction) else 16) + 200)
        if isinstance(res, Reduction):
            reps.append(Rep(mi, bi, si, res.text, res.chars_before, res.chars_after, h))
            wire[h] = (True, mi)
        else:
            COUNTERS.bump(f"ast_diff.{res}")
            latest_full[path] = (text, h, tid)
            wire[h] = (False, mi)
    return reps, considered, wire


def _apply(body: dict, reps: list) -> dict:
    """A copy of `body` with the replacements made. Only the path to each changed block is copied."""
    msgs = list(body["messages"])
    for mi in sorted({r.msg for r in reps}):
        m = dict(msgs[mi])
        content = list(m["content"])
        for r in (x for x in reps if x.msg == mi):
            blk = dict(content[r.blk])
            if r.sub is None:
                blk["content"] = r.new_text
            else:
                inner = list(blk["content"])
                sub = dict(inner[r.sub])
                sub["text"] = r.new_text
                inner[r.sub] = sub
                blk["content"] = inner
            content[r.blk] = blk          # every other key (cache_control, ...) is kept
        m["content"] = content
        msgs[mi] = m
    out = dict(body)
    out["messages"] = msgs
    return out


# --------------------------------------------------------------------------------- accounting


def _prefix_move(session: str, messages: list, wire: dict, mode: str, now: float) -> tuple:
    """(tokens_spent, state). A warm prefix moved when a block this process sent last time in full
    is sent reduced now (or the reverse): everything after it stops being a cache read once.

    Accounting only; nothing here decides what is sent. The record is per session and per process,
    so a restart, or a session with no id, reports `unknown` rather than a guess."""
    cur = {h: (mode == "on" and w[0], w[1]) for h, w in wire.items()}
    reduced_any = any(v[0] for v in cur.values())
    if not session:
        return 0, "unknown" if reduced_any else "none"
    with _STATE_LOCK:
        prev = _SESSIONS.get(session)
        _SESSIONS[session] = (now, len(messages), cur)
        _SESSIONS.move_to_end(session)
        while len(_SESSIONS) > _SESSIONS_MAX:
            _SESSIONS.popitem(last=False)
    if prev is None:
        return 0, "unknown" if reduced_any else "none"
    ts, n_prev, before = prev
    if now - ts > CACHE_TTL_S:
        return 0, "cold"
    flips = [cur[h][1] for h in cur if h in before and before[h][0] != cur[h][0]]
    if not flips:
        return 0, "none"
    try:
        suffix_chars = len(json.dumps(messages[min(flips):n_prev], separators=(",", ":")))
    except Exception:
        return 0, "unknown"
    return suffix_chars // CHARS_PER_TOKEN, "moved"


@dataclass
class Ctx:
    layer: str = LAYER
    mode: str = "off"
    applied: bool = False
    session: str = ""
    model: str = ""
    record_event: Any = None
    candidates: int = 0
    blocks: int = 0
    chars_before: int = 0
    chars_after: int = 0
    saved_tokens: int = 0
    tail_tokens: int = 0
    history_tokens: int = 0
    spent_tokens: int = 0
    prefix_move: str = "none"
    overhead_ms: float = 0.0


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None, record_event: Any = None,
                model: str = "", budget_ms: float = BUDGET_MS) -> tuple:
    """`(body, ctx)`. `ctx` is None when the layer did not run; `body` is the caller's own object
    unless the layer rewrote a block, and in `shadow` it never is. Never raises."""
    try:
        mode = lk.layer_mode(LAYER, headers, env)
        if mode == "off":
            return body, None
        if provider != "anthropic" or not lk.is_anthropic_messages(body):
            return body, None
        if literal_requested(headers):
            COUNTERS.bump("ast_diff.literal")
            return body, None
        if isinstance(body.get("context_management"), dict):
            COUNTERS.bump("ast_diff.context_management")
            return body, None
    except Exception:
        COUNTERS.bump("ast_diff.error")
        return body, None
    ctx = Ctx(mode=mode, session=session or "", model=model or "", record_event=record_event)
    try:
        with lk.timed() as tm:
            t0 = time.perf_counter()
            reps, considered, wire = _plan(body["messages"], t0, budget_ms)
            ctx.candidates = considered
            if reps:
                last_msg = len(body["messages"]) - 1
                ctx.blocks = len(reps)
                ctx.chars_before = sum(r.chars_before for r in reps)
                ctx.chars_after = sum(r.chars_after for r in reps)
                ctx.saved_tokens = (ctx.chars_before - ctx.chars_after) // CHARS_PER_TOKEN
                ctx.tail_tokens = sum((r.chars_before - r.chars_after) for r in reps
                                      if r.msg == last_msg) // CHARS_PER_TOKEN
                ctx.history_tokens = max(0, ctx.saved_tokens - ctx.tail_tokens)
            if mode == "on":
                ctx.spent_tokens, ctx.prefix_move = _prefix_move(
                    ctx.session, body["messages"], wire, mode, time.time())
            new_body = body
            if mode == "on" and reps:
                new_body = _apply(body, reps)
                ctx.applied = True
        ctx.overhead_ms = round(tm.ms, 3)
        if reps:
            COUNTERS.bump(f"ast_diff.{'applied' if ctx.applied else 'shadow'}")
            COUNTERS.bump("ast_diff.blocks", len(reps))
            lk.emit(sink, lk.LayerEvent(
                layer=LAYER, mode=mode, action="apply" if ctx.applied else "shadow", applied=ctx.applied,
                session=ctx.session, est_tokens_avoided=ctx.saved_tokens, est_basis=BASIS,
                overhead_ms=ctx.overhead_ms,
                detail={"blocks": ctx.blocks, "candidates": ctx.candidates,
                        "tail_tokens": ctx.tail_tokens, "history_tokens": ctx.history_tokens}))
        return new_body, (ctx if (reps or ctx.spent_tokens) else None)
    except Exception:
        COUNTERS.bump("ast_diff.error")
        return body, None


def post_usage(ctx: Optional[Ctx], usage: Any, *, request_id: Optional[str] = None) -> None:
    """Write this request's one ledger row, once the provider has answered. Never raises.

    `on`: tokens avoided (valued at the cache-read rate) and, when it provably moved a warm prefix,
    tokens spent. `shadow`: a row with 0 avoided; what it would have saved is in `detail`."""
    try:
        if ctx is None or ctx.record_event is None:
            return
        u = usage if isinstance(usage, Mapping) else {}
        if u.get("status") not in (None, 200) or u.get("usage_source") not in (None, "body"):
            COUNTERS.bump("ast_diff.usage_unreported")
            return
        rid = request_id or u.get("request_id")
        on = ctx.mode == "on"
        detail = {"mode": ctx.mode, "blocks": ctx.blocks, "candidates": ctx.candidates,
                  "chars_before": ctx.chars_before, "chars_after": ctx.chars_after,
                  "tail_tokens": ctx.tail_tokens, "history_tokens": ctx.history_tokens,
                  "prefix_move": ctx.prefix_move, "overhead_ms": ctx.overhead_ms}
        if not on:
            detail["would_avoid_tokens"] = ctx.saved_tokens
        ctx.record_event(
            LAYER, tokens_avoided=ctx.saved_tokens if on else 0,
            tokens_spent=ctx.spent_tokens if on else 0, model=ctx.model or None,
            token_class="cache_read", request_id=rid, session=ctx.session,
            basis=BASIS if on else SHADOW_BASIS, detail=detail)
        COUNTERS.bump("ast_diff.recorded")
    except Exception:
        COUNTERS.bump("ast_diff.record_error")
