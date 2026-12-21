"""except_extract: find repeated exception handlers, and measure what extracting them would save.

STATUS: shadow measurement plus a pure planner. Nothing here is wired to a request path, and
`scan_request` never changes the body it is given. See
docs/infra-savings/2026-12-21-setnorm-set-except-extract.md for the premise checks, the measured
repeat rate and the recommendation (leave the layer off).

WHAT IT DOES
------------
Python only, `ast.ExceptHandler` only. Two handlers are the same handler when the `ast.dump` of
(exception type, body) is equal after the exception-name binding is renamed to one placeholder.
The planner proposes to replace the BODY of the second and later copies of a handler that
appears at least `MIN_COPIES` times in one block of text with a one-line pointer. Edits are
exact-span replacements on the original bytes: `ast` is used for positions only, and
`ast.unparse` is never called (it would reformat the block and drop its comments).

WHAT THE POINTER IS NOT
-----------------------
The spec's "short call to the shared handler" names a function that does not exist in the file.
The pointer is a comment on a `pass` line. It is not callable, it cannot be dereferenced by
the model, and the first full copy must be in the same request.

HONEST NUMBERS
--------------
Sizes are characters. Token figures use `layer_kit.est_tokens`, which is deliberately HIGH
(3.5 chars per token), so a token figure here overstates a saving and is labelled an estimate.
Nothing here stores prompt text: events carry counts, sizes and short hashes only.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import re
import textwrap
import threading
import time
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Optional

import layer_kit as lk

LAYER = "except_extract"
_TRUTHY = ("1", "true", "yes", "on")
MIN_COPIES = 3            # spec 2.3: only after the same handler appeared at least three times
MIN_BODY_CHARS = 80       # the pointer is 54 characters, so a copy of 80 saves 26 and a shorter one saves less
MAX_SOURCE_CHARS = 200_000  # a larger block is not parsed (parse cost is about 0.4 ms per KB)
SCAN_BUDGET_MS = 100.0      # a request scan stops starting new blocks after this long
_PLACEHOLDER = "__cheaper_exc__"


@dataclass(frozen=True)
class Handler:
    line: int         # 1-based line of the `except` keyword
    body_start: int   # byte offset of the first body statement in the UTF-8 source
    body_end: int     # byte offset just past the last body statement
    body_chars: int   # characters in that span
    ident: str        # 12 hex of sha1 over the normalized ast.dump (type + body)
    text_ident: str   # 12 hex of sha1 over the dedented body text (formatting-sensitive)


def _only_names(node: ast.AST, old: str) -> bool:
    """True when `old` is used inside `node` only as an `ast.Name`, so renaming every Name
    to one placeholder is a consistent alpha-rename. Any other binder or use of the same
    identifier (a parameter, a nested def or handler, `global`, an import, a match capture,
    a keyword argument) makes the rename unsafe, and the handler is then keyed by its real name."""
    for n in ast.walk(node):
        if n is node or isinstance(n, ast.Name):
            continue
        for attr in ("name", "asname", "rest", "arg"):
            if getattr(n, attr, None) == old:
                return False
        if old in (getattr(n, "names", None) or ()) and isinstance(n, (ast.Global, ast.Nonlocal)):
            return False
    return True


def _identity(h: ast.ExceptHandler) -> str:
    node = copy.deepcopy(h)
    old = node.name
    if old and _only_names(node, old):
        node.name = _PLACEHOLDER
        for n in ast.walk(node):
            if isinstance(n, ast.Name) and n.id == old:
                n.id = _PLACEHOLDER
    return hashlib.sha1(ast.dump(node).encode("utf-8")).hexdigest()[:12]


def find_handlers(text: str, min_body_chars: int = 1) -> list[Handler]:
    """Every handler in `text` whose body starts on a line after the `except` line.

    A handler with a body under `min_body_chars` is returned with empty `ident` and `text_ident`:
    hashing it costs about 70 microseconds and it can never be grouped. One-line handlers
    (`except E: pass`) have nothing worth replacing and are left out. `[]`
    when `text` is not Python, is over MAX_SOURCE_CHARS, mixes lone CR line ends (ast and a
    byte scan would disagree about lines) or on any error. Never raises."""
    try:
        if not isinstance(text, str) or len(text) > MAX_SOURCE_CHARS or "except" not in text:
            return []
        src = text.encode("utf-8")
        if re.search(rb"\r(?!\n)", src):
            return []
        tree = ast.parse(text)
        starts = [0] + [m.end() for m in re.finditer(rb"\n", src)]
        out: list[Handler] = []
        for h in ast.walk(tree):
            if not isinstance(h, ast.ExceptHandler) or not h.body:
                continue
            first, last = h.body[0], h.body[-1]
            if first.lineno <= h.lineno or getattr(first, "decorator_list", None):
                continue
            b0 = starts[first.lineno - 1] + first.col_offset
            b1 = starts[last.end_lineno - 1] + last.end_col_offset
            seg = src[b0:b1].decode("utf-8")
            ident = text_ident = ""
            if len(seg) >= min_body_chars:
                prefix = src[starts[first.lineno - 1]:b0].decode("utf-8")
                body_text = textwrap.dedent(prefix + seg).replace("\r\n", "\n")
                ident = _identity(h)
                text_ident = hashlib.sha1(body_text.encode("utf-8")).hexdigest()[:12]
            out.append(Handler(line=h.lineno, body_start=b0, body_end=b1, body_chars=len(seg),
                               ident=ident, text_ident=text_ident))
        out.sort(key=lambda x: x.body_start)
        return out
    except Exception:
        return []


@dataclass(frozen=True)
class Group:
    ident: str
    copies: int        # eligible copies of this handler in the block
    text_same: int     # copies whose dedented body text equals the first copy's
    body_chars: int    # size of the first copy's body


@dataclass(frozen=True)
class Plan:
    handlers: int                          # handlers with a multi-line body, any size
    groups: tuple[Group, ...]              # identities with at least `min_copies` eligible copies
    edits: tuple[tuple[int, int, str], ...]  # (byte_start, byte_end, replacement), ascending, disjoint
    chars_saved: int                       # sum of (body chars - pointer chars) over the edits


def pointer(first_line: Optional[int] = None) -> str:
    """The one-line replacement for a later copy. A comment on a `pass`: valid Python, not callable."""
    if first_line is None:
        return "pass  # same body as the first identical handler above"
    return f"pass  # same body as the handler at line {first_line}"


def plan(text: str, *, min_copies: int = MIN_COPIES, min_body_chars: int = MIN_BODY_CHARS,
         first_line_no: Optional[int] = None) -> Plan:
    """What would be replaced in `text`. `first_line_no` is the number printed beside the first
    line of `text` when it came from a numbered file view, else None. Never raises."""
    try:
        every = find_handlers(text, min_body_chars)
        by: dict[str, list[Handler]] = {}
        for h in every:
            if h.body_chars >= min_body_chars:
                by.setdefault(h.ident, []).append(h)
        groups: list[Group] = []
        cands: list[tuple[int, int, str, int, int]] = []   # start, end, text, target start, chars
        for ident, g in by.items():
            if len(g) < min_copies:
                continue
            first = g[0]
            groups.append(Group(ident, len(g), sum(1 for h in g if h.text_ident == first.text_ident),
                                first.body_chars))
            ptr = pointer(None if first_line_no is None else first.line + first_line_no - 1)
            for h in g[1:]:
                if h.body_chars > len(ptr):
                    cands.append((h.body_start, h.body_end, ptr, first.body_start, h.body_chars))
        chosen: list[tuple[int, int, str, int, int]] = []
        for c in sorted(cands, key=lambda c: -(c[1] - c[0])):      # larger spans win a nesting
            if all(c[1] <= a or c[0] >= b for a, b, *_ in chosen):
                chosen.append(c)
        while True:                       # a pointer must not target a body that is itself replaced
            keep = [c for c in chosen if not any(a <= c[3] < b for a, b, *_ in chosen)]
            if len(keep) == len(chosen):
                break
            chosen = keep
        chosen.sort()
        return Plan(len(every), tuple(groups), tuple((a, b, t) for a, b, t, _, _ in chosen),
                    sum(ch - len(t) for _, _, t, _, ch in chosen))
    except Exception:
        return Plan(0, (), (), 0)


def apply_plan(text: str, p: Plan) -> Optional[str]:
    """`text` with each planned span replaced, or None when the result does not parse.

    An exact-span replacement on the original bytes: every byte outside a span is untouched, so
    comments, blank lines and formatting survive. Fail closed: None means "send the original".
    With no edits the text comes back unchanged and is not parsed: there is nothing to validate."""
    try:
        if not p.edits:
            return text
        src = text.encode("utf-8")
        out = bytearray()
        pos = 0
        for a, b, t in p.edits:
            out += src[pos:a] + t.encode("utf-8")
            pos = b
        out += src[pos:]
        res = out.decode("utf-8")
        ast.parse(res)
        return res
    except Exception:
        return None


def mode(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """off | shadow | on. `layer_kit.layer_mode` once this layer is in `LAYERS`, and the same rules in
    the same order before that (registering it is the tiny last commit, survey section 3).
    Fail-closed: anything unknown is off. In v1 `on` behaves as `shadow`: nothing is rewritten."""
    if LAYER in lk.LAYERS:
        return lk.layer_mode(LAYER, headers, env)
    env = lk._default_env() if env is None else env
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in _TRUTHY:
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", LAYER}:
            return "off"
    raw = str(env.get(lk.ENV_PREFIX + LAYER.upper(), "off")).strip().lower()
    return raw if raw in lk.MODES else "off"


_NUMBERED = re.compile(r"^\s*(\d+)(?:\t|\u2192)(.*)$")


def strip_line_numbers(text: str) -> tuple[str, Optional[int]]:
    """A file-read result is `N<TAB>code` per line. Returns (code, number of the first line), or
    (text, None) when the text is not wholly in that form. Parsing the numbered form fails, so
    without this the layer is inert on the main source of code. Blank lines (a bare number) pass."""
    lines = text.split("\n")
    body: list[str] = []
    first: Optional[int] = None
    for ln in lines:
        m = _NUMBERED.match(ln)
        if m is None:
            if ln.strip() == "" and body:
                body.append("")
                continue
            return text, None
        first = int(m.group(1)) if first is None else first
        body.append(m.group(2))
    return ("\n".join(body), first) if first is not None else (text, None)


MAX_BLOCKS = 200            # a request with more text blocks than this is scanned only this far
MAX_REQUEST_CHARS = 1_500_000


@dataclass(frozen=True)
class Block:
    source: str                 # "system" | "user_text" | "tool_result"
    text: str                   # code view: line numbers stripped
    first_no: Optional[int]


def _texts(content: Any) -> list[str]:
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [b["text"] for b in content
                if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)]
    return []


def blocks(body: Any) -> list[Block]:
    """The text a layer may look at, in request order. Assistant turns are never scanned: they hold
    the model's own words and its `tool_use` input, which is what must keep matching the file."""
    out: list[Block] = []

    def add(src: str, t: str) -> None:
        clean, first = strip_line_numbers(t)
        out.append(Block(src, clean, first))

    if not isinstance(body, dict):
        return out
    for t in _texts(body.get("system")):
        add("system", t)
    for m in body.get("messages") or []:
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        c = m.get("content")
        for t in _texts(c):
            add("user_text", t)
        for b in (c if isinstance(c, list) else []):
            if isinstance(b, dict) and b.get("type") == "tool_result":
                for t in _texts(b.get("content")):
                    add("tool_result", t)
    return out


@dataclass(frozen=True)
class Scan:
    reason: str = ""            # "" when the scan ran to the end
    blocks: int = 0
    chars: int = 0
    handlers: int = 0           # multi-line handlers found, any size
    eligible: int = 0           # body at least `min_body_chars`
    groups: int = 0             # identities with at least `min_copies` eligible copies in the request
    copies: int = 0
    replaceable: int = 0        # copies after the first whose body is longer than the pointer
    chars_saved: int = 0        # UPPER BOUND: a nested copy inside a replaced body is counted too
    est_tokens_saveable: int = 0
    text_same_share: Optional[float] = None
    by_source: tuple = ()       # ((source, replaceable copies), ...)
    quote_back: int = 0         # replaceable copies whose text a later tool_use input quotes
    top_copies: int = 0
    top_body_chars: int = 0


def _tool_use_strings(body: dict) -> str:
    out: list[str] = []

    def walk(v: Any, depth: int) -> None:
        if isinstance(v, str):
            out.append(v)
        elif depth < 4 and isinstance(v, dict):
            for x in v.values():
                walk(x, depth + 1)
        elif depth < 4 and isinstance(v, list):
            for x in v:
                walk(x, depth + 1)

    for m in body.get("messages") or []:
        if isinstance(m, dict) and m.get("role") == "assistant" and isinstance(m.get("content"), list):
            for b in m["content"]:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    walk(b.get("input"), 0)
    return " ".join(" ".join(out).split())[:400_000]


def scan(body: Any, *, min_copies: int = MIN_COPIES, min_body_chars: int = MIN_BODY_CHARS) -> Scan:
    """What a rewrite of this request WOULD save: counts and sizes only, nothing written, nothing
    kept. Groups are request-wide, so a first copy in one block and later copies in another count.
    Never raises."""
    try:
        bl = blocks(body)
        if not bl:
            return Scan(reason="no_text")
        seen: list[tuple[str, str, int, str, str]] = []   # ident, source, chars, text_ident, norm text
        if sum(b.text.count("except") for b in bl[:MAX_BLOCKS]) < min_copies:
            return Scan(reason="few_except", blocks=min(len(bl), MAX_BLOCKS))   # three handlers need three words
        deadline = time.perf_counter() + SCAN_BUDGET_MS / 1000.0
        chars = handlers = used = 0
        for b in bl[:MAX_BLOCKS]:
            chars += len(b.text)
            if chars > MAX_REQUEST_CHARS or time.perf_counter() > deadline:
                break
            used += 1
            src = b.text.encode("utf-8")
            for h in find_handlers(b.text, min_body_chars):
                handlers += 1
                if h.body_chars >= min_body_chars:
                    t = src[h.body_start:h.body_end].decode("utf-8")
                    seen.append((h.ident, b.source, h.body_chars, h.text_ident, " ".join(t.split())))
        by: dict[str, list] = {}
        for s in seen:
            by.setdefault(s[0], []).append(s)
        groups = [g for g in by.values() if len(g) >= min_copies]
        ptr = len(pointer())
        cut = [c for g in groups for c in g[1:] if c[2] > ptr]
        saved = sum(c[2] - ptr for c in cut)
        joined = _tool_use_strings(body) if cut and isinstance(body, dict) else ""
        quoted = sum(1 for c in cut if c[4][:120] in joined) if joined else 0
        srcs: dict[str, int] = {}
        for c in cut:
            srcs[c[1]] = srcs.get(c[1], 0) + 1
        ncop = sum(len(g) for g in groups)
        top = max(groups, key=len) if groups else None
        return Scan("" if used == len(bl) else "truncated", used, chars, handlers, len(seen),
                    len(groups), ncop, len(cut), saved, lk.est_tokens(saved) if saved else 0,
                    round(sum(1 for g in groups for c in g if c[3] == g[0][3]) / ncop, 3) if ncop else None,
                    tuple(sorted(srcs.items())), quoted,
                    len(top) if top else 0, top[0][2] if top else 0)
    except Exception as exc:
        return Scan(reason="error:" + type(exc).__name__)


class Counters:
    """Process-wide counts and the last 500 scan times. Numbers only, no text."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._c: dict[str, int] = {}
        self._ms: list[float] = []

    def bump(self, key: str, n: int = 1) -> None:
        with self._lock:
            self._c[key] = self._c.get(key, 0) + n

    def timing(self, ms: float) -> None:
        with self._lock:
            self._ms = (self._ms + [float(ms)])[-500:]

    def snapshot(self) -> dict:
        with self._lock:
            return {**self._c, "p95_ms": lk.p95(self._ms)}

    def reset(self) -> None:
        with self._lock:
            self._c, self._ms = {}, []


COUNTERS = Counters()


def scan_request(body: Any, *, headers: Any = None, env: Optional[Mapping[str, str]] = None,
                 sink: Any = None, session: str = "") -> tuple:
    """SHADOW ONLY: `(body, Scan | None)`. `body` is always the caller's own object, in every mode
    (`on` is `shadow` in v1). `None` when the layer is off: one environment read, nothing else."""
    m = mode(headers, env)
    if m == "off":
        return body, None
    with lk.timed() as t:
        s = scan(body)
    COUNTERS.timing(t.ms)
    COUNTERS.bump("requests")
    if s.reason.startswith("error"):
        COUNTERS.bump("errors")
    for k, v in (("with_repeat", s.groups > 0), ("truncated", s.reason == "truncated")):
        if v:
            COUNTERS.bump(k)
    for k, v in (("handlers", s.handlers), ("replaceable", s.replaceable), ("chars_saveable", s.chars_saved),
                 ("quote_back", s.quote_back)):
        COUNTERS.bump(k, v)
    lk.emit(sink, lk.LayerEvent(
        LAYER, m, "shadow" if s.groups else "skip:" + (s.reason or "no_repeat"), False, session=session,
        reason=s.reason or ("repeat" if s.groups else "no_repeat"), overhead_ms=t.ms,
        detail={"blocks": s.blocks, "chars": s.chars, "handlers": s.handlers, "eligible": s.eligible,
                "groups": s.groups, "replaceable": s.replaceable, "chars_saveable": s.chars_saved,
                "est_tokens_saveable": s.est_tokens_saveable, "quote_back": s.quote_back,
                "by_source": dict(s.by_source), "on_is_shadow": m == "on"}))
    return body, s
