"""Layer: docstring compression (code-and-text set, spec section 2), Python docstrings only.

WHAT IT DOES
------------
A function, class or module docstring that is not essential and is not about anything the
conversation just mentioned is cut to its first sentence. Every output line is a line of the
input, so this is extractive: kept lines are verbatim, dropped lines are gone, and one marker
line inside the docstring says how many were dropped (`[docstring trimmed: N lines]`), so a
model that needs exact text knows to read the file again. The code outside the docstrings is
never edited. Comments are NOT touched: `comment_strip` owns them (agreed in chat with that
layer's thread; spec section 2 gives them to this layer, so the owner may overrule).

WHAT "ESSENTIAL" MEANS WITHOUT A MODEL (a protect list, `PROTECT_RULES`)
------------------------------------------------------------------------
A docstring is kept whole when it has an Args/Returns/Raises section or a Sphinx field, a
directive word (must, never, always, required, deprecated, warning, invariant, ...), a contract
or error-handling word (raises, error, fail, timeout, fallback, contract, schema, status code),
a doctest, a URL, or a keep marker (`cheaper: keep`, `[keep]`, `@keep`, `nocompress`) in the
docstring or on the def line or the line above it. This list is deliberately wide: a wrong keep
costs a few tokens, a wrong cut costs a failed edit and a retry.

WHAT "RECENTLY REFERENCED" MEANS WITHOUT A MODEL
------------------------------------------------
The block is judged against the prompt-side text of the WINDOW_MSGS messages at or before it
(user text, assistant text, `tool_use` inputs; never `tool_result` bodies, which hold the code
itself). A docstring is referenced when its def/class name, or every word of a snake or camel
name, appears there; a name too short to judge is treated as referenced. The module docstring is
referenced when the file's stem appears. When the user's text in the window asks about
documentation (doc, comment, explain, review, describe, ...) the whole block is left alone.

THREE RULES THAT KEEP IT SAFE (each has a test and a mutant)
------------------------------------------------------------
1. PREFIX STABILITY. A block's output is a pure function of its own text and of messages[0..i].
   Appending turns never changes an earlier block, there is no age rule and no timing-dependent
   skip, so a client that re-sends its history gets the same bytes and the provider's cached
   prefix does not move. The memo is a speed-up only; a restart cannot change a result.
2. THE CODE IS UNTOUCHED. The output must parse and its AST, with docstrings removed, must equal
   the input's, or the block is left whole (`skip:ast_changed`).
3. SKIP, DO NOT GUESS. Only user-role `tool_result` text whose tool_use names a `.py` or `.pyi`
   file, and fenced ```python blocks in user text, are read. The text must parse with `ast.parse`
   (a partial read usually does not). Assistant blocks, thinking and `system` are never edited.

The Read tool returns `N<TAB>line` (or `N->line`). Those prefixes are split off, the source is
parsed, and the original numbers are put back on the lines that stay, so a gap shows the cut.

QUOTE-BACK (the survey's premise 4.1), measured inside one request
------------------------------------------------------------------
The model cannot fetch the original, so a dropped docstring line that a later `tool_use` input
quotes (an Edit's `old_string`) would fail on disk. `quote_scan` counts, per new `tool_use`,
whether it quotes any line of a compressed block and whether it quotes a line that exists only in
the dropped text, with its own count for match-anchor keys. Only 8-byte digests of lines are held,
in memory, never text. In `shadow` that is the whole point: the model saw the original, so a hit
is an edit that `on` would have broken.

OFF BY DEFAULT. `layer_mode('docstring_compress')` is off | shadow | on. Shadow plans the same
edits and returns the SAME body object. Savings are an estimate (chars over 3.5), not cache-adjusted.
"""

from __future__ import annotations

import ast
import hashlib
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import layer_kit as lk

LAYER = "docstring_compress"
EST_BASIS = "chars_over_3.5_not_cache_adjusted"

MIN_BLOCK_CHARS = 1200          # below this a block is not worth a parse
MAX_BLOCK_CHARS = 80_000        # a pure size cap (about 30 ms to parse), so a huge block is skipped identically every turn
WINDOW_MSGS = 6                 # messages at or before the block that count as "recent"
MAX_SUMMARY_LINES = 3           # a first sentence longer than this is not cut
MIN_SAVE_CHARS = 120            # an edit must remove this much, net of the marker
MIN_NAME_CHARS = 3              # shorter names cannot be judged and are kept
MIN_LINE_CHARS = 16             # quote-back lines shorter than this are too common to count
MEMO_MAX_CHARS = 32_000_000

KEEP_RE = re.compile(r"cheaper:\s*keep|\[keep\]|keep-docstring|@keep\b|nocompress", re.I)

PROTECT_RULES: tuple = (
    ("section", re.compile(
        r"^\s*(args?|arguments|parameters?|params?|returns?|yields?|raises?|throws?|attributes|"
        r"see also|examples?|notes?|warnings?)\s*:\s*$", re.I | re.M)),
    ("numpy_section", re.compile(
        r"^\s*(parameters|returns|yields|raises|attributes|notes|warnings|examples)\s*\n\s*-{3,}\s*$",
        re.I | re.M)),
    ("field", re.compile(r"^\s*(:param|:type|:returns?|:rtype|:raises?|@param|@return|@raise)\b",
                         re.I | re.M)),
    ("directive", re.compile(
        r"\b(must|never|always|shall|required?|requires|forbidden|deprecated|do not|don't|should not|"
        r"shouldn't|warning|caution|danger|unsafe|invariants?|idempotent|thread[- ]safe|not thread|"
        r"side[- ]effects?)\b", re.I)),
    ("contract", re.compile(
        r"\b(contract|precondition|postcondition|guarantee[sd]?|schema|endpoint|status[- ]codes?|"
        r"http\s*[1-5]\d\d)\b", re.I)),
    ("error", re.compile(
        r"\b(raises?|raised|exceptions?|errors?|fail|fails|failed|failure|failures|fail[- ]closed|"
        r"timeouts?|retry|retries|fallback)\b", re.I)),
    ("doctest", re.compile(r">>>")),
    ("url", re.compile(r"https?://", re.I)),
    ("keep", KEEP_RE),
)
RULE_NAMES = tuple(n for n, _ in PROTECT_RULES)

DOC_INTENT_RE = re.compile(
    r"\b(docs?|docstrings?|documentation|document|comments?|explain|explanation|describe|"
    r"summari[sz]e|review|proofread|typos?|readme|translate|rewrite)\b", re.I)

_ABBREV = ("e.g.", "i.e.", "etc.", "vs.", "cf.", "approx.", "no.", "fig.", "dr.", "mr.", "mrs.")
_SENT_END_RE = re.compile(r"[.!?][\"')\]]*(\s|$)")
_NUM_RE = re.compile(r"^( *\d+)(?:[\t\u2192]|(?=\r?\n?$))")
_FENCE_RE = re.compile(r"^```[ \t]*(?:python3?|py)[ \t]*\r?\n(.*?)\r?\n```[ \t]*$", re.S | re.I | re.M)
_PY_HINT_RE = re.compile(r"([\w\-]+)\.pyi?\b")
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_PARTS_RE = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
ANCHOR_KEYS = ("old_string", "old_str", "old_text", "old", "search", "find", "match", "pattern", "target")


def protect_reasons(text: str, rules: Optional[tuple] = None) -> list:
    """Names of every protect rule that `text` triggers, in rule order."""
    return [n for n, rx in (PROTECT_RULES if rules is None else rules) if rx.search(text)]


def _digest(s: str) -> bytes:
    return hashlib.blake2b(s.encode("utf-8", "replace"), digest_size=8).digest()


def _norm(s: str) -> str:
    return " ".join(s.split())


def name_parts(name: str) -> list:
    return [p.lower() for p in _PARTS_RE.findall(name.replace("_", " "))]


def words_of(text: str) -> frozenset:
    """Lowercase identifier tokens of `text` plus the snake and camel parts of each."""
    out = set()
    for tok in _IDENT_RE.findall(text):
        out.add(tok.lower())
        for p in name_parts(tok):
            if len(p) >= MIN_NAME_CHARS:
                out.add(p)
    return frozenset(out)


def referenced(qualname: str, words: frozenset, stem: Optional[str]) -> Optional[bool]:
    """True when the conversation window mentions this docstring's owner, False when it does not,
    None when the owner's name is too short or generic to judge (the caller keeps the docstring)."""
    comps = [c for c in qualname.split(".") if c] if qualname else ([stem] if stem else [])
    comps = [c for c in comps if not (c.startswith("__") and c.endswith("__"))]
    comps = [c for c in comps if len(c.strip("_")) >= MIN_NAME_CHARS]
    if not comps:
        return None
    for c in comps:
        if c.lower() in words:
            return True
        req = [p for p in name_parts(c) if len(p) >= MIN_NAME_CHARS]
        if len(req) >= 2 and all(p in words for p in req):
            return True
    return False


# ---------------------------------------------------------------- discovery and planning

@dataclass(frozen=True)
class Doc:
    qualname: str        # "" for a module
    kind: str            # module | class | function
    first: int           # 1-based line holding the opening quotes
    last: int            # 1-based line holding the closing quotes
    value: str
    keep: bool           # keep marker on the def line, the line above it, or the line above the docstring


@dataclass(frozen=True)
class Edit:
    qualname: str
    drop_a: int          # 1-based, inclusive: lines drop_a..drop_b are replaced by the marker
    drop_b: int
    marker: str
    indent: str
    close: Optional[str]  # a synthesized closing quote, only when the real closing line carried text
    close_indent: str
    removed: int         # characters removed from the docstring, net of the marker


@dataclass
class BlockResult:
    text: str
    edits: tuple = ()
    skip: str = ""
    outcomes: tuple = ()          # (outcome, qualname, docstring chars) for every docstring seen
    chars_removed: int = 0
    dropped_only: frozenset = frozenset()   # digests of dropped lines that appear nowhere in what is kept
    kept: frozenset = frozenset()
    cost: int = 0


_DEF_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_STMT_LIKE = (ast.stmt, ast.excepthandler) + ((ast.match_case,) if hasattr(ast, "match_case") else ())
_OPEN_RE = re.compile(r"""^[rRuU]{0,2}(\"\"\"|''')""")


def find_docs(tree: ast.AST, lines: list) -> list:
    out: list = []

    def take(node, qual, kind):
        body = getattr(node, "body", None)
        s = body[0] if body else None
        v = getattr(s, "value", None)
        if not (isinstance(s, ast.Expr) and isinstance(v, ast.Constant) and isinstance(v.value, str)):
            return
        near = {s.lineno - 2}
        if kind != "module":
            near |= {node.lineno - 2, node.lineno - 1}
        keep = any(0 <= j < len(lines) and KEEP_RE.search(lines[j]) for j in near)
        out.append(Doc(qual, kind, s.lineno, s.end_lineno, v.value, keep))

    def visit(node, qual):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, _DEF_TYPES):
                q = f"{qual}.{ch.name}" if qual else ch.name
                take(ch, q, "class" if isinstance(ch, ast.ClassDef) else "function")
                visit(ch, q)
            elif isinstance(ch, _STMT_LIKE):
                visit(ch, qual)

    take(tree, "", "module")
    visit(tree, "")
    return out


def _ends_sentence(text: str) -> bool:
    low = text.rstrip().lower()
    for m in _SENT_END_RE.finditer(low):
        if low[: m.start() + 1].endswith(_ABBREV):
            continue
        return True
    return False


def _eol(line: str) -> str:
    return "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")


def edit_for(d: Doc, lines: list) -> tuple:
    """(Edit, 'ok') for a docstring cut to its first sentence, or (None, reason)."""
    first = lines[d.first - 1]
    m = _OPEN_RE.match(first.lstrip())
    q = m.group(1) if m else None
    last_txt = lines[d.last - 1].rstrip()
    if q is None or not last_txt.endswith(q):
        return None, "odd_shape"
    own_close = last_txt.strip() == q
    indent_doc = first[: len(first) - len(first.lstrip())]
    text_hi = d.last - 1 if own_close else d.last
    summary_end, started = None, False
    for j in range(d.first, text_hi + 1):
        raw = lines[j - 1].rstrip("\r\n")
        if j == d.first:
            raw = first.lstrip()[m.end():].rstrip("\r\n")
        if j == d.last and not own_close:
            raw = raw.rstrip()[: -len(q)]
        t = raw.strip()
        if not t:
            if started:
                summary_end = j - 1
                break
            continue
        started = True
        if _ends_sentence(t):
            summary_end = j
            break
    if summary_end is None:
        return None, "no_gain"
    if summary_end - d.first + 1 > MAX_SUMMARY_LINES:
        return None, "long_summary"
    drop_a, drop_b = summary_end + 1, (d.last - 1 if own_close else d.last)
    if drop_b < drop_a:
        return None, "no_gain"
    dropped = lines[drop_a - 1: drop_b]
    indent = next((ln[: len(ln) - len(ln.lstrip())] for ln in dropped if ln.strip()), indent_doc)
    n = drop_b - drop_a + 1
    marker = f"[docstring trimmed: {n} line{'s' if n != 1 else ''}]"
    close = None if own_close else q
    added = len(indent) + len(marker) + 1 + ((len(indent_doc) + len(q) + 1) if close else 0)
    removed = sum(len(x) for x in dropped) - added
    if removed < MIN_SAVE_CHARS:
        return None, "too_small"
    return Edit(d.qualname, drop_a, drop_b, marker, indent, close, indent_doc, removed), "ok"


def plan(lines: list, tree: ast.AST, words: frozenset, stem: Optional[str],
         rules: Optional[tuple] = None) -> tuple:
    """(edits, outcomes) for one parsed source. `words` is the conversation window's vocabulary.
    `rules` swaps the protect list and exists only for the ablation in scripts/docstring_ceiling.py."""
    edits, outcomes = [], []
    for d in find_docs(tree, lines):
        chars = sum(len(x) for x in lines[d.first - 1: d.last])
        if d.last <= d.first:
            outcomes.append(("single_line", d.qualname, chars))
            continue
        if d.keep or KEEP_RE.search(d.value):
            outcomes.append(("protected:keep", d.qualname, chars))
            continue
        ref = referenced(d.qualname, words, stem)
        if ref is None or ref:
            outcomes.append(("unjudgeable" if ref is None else "referenced", d.qualname, chars))
            continue
        e, reason = edit_for(d, lines)
        if e is None:
            outcomes.append((reason, d.qualname, chars))
            continue
        # The protect list reads the text that would be DROPPED. A directive in the kept first
        # sentence stays verbatim, so only what is about to disappear can be essential.
        why = protect_reasons("".join(lines[e.drop_a - 1: e.drop_b]), rules)
        if why:
            outcomes.append(("protected:" + "+".join(why), d.qualname, chars))
            continue
        outcomes.append(("compressed", d.qualname, chars))
        edits.append(e)
    return edits, outcomes


def _render(lines: list, prefixes: Optional[list], edits: list) -> str:
    by_start = {e.drop_a: e for e in edits}
    out, i = [], 1
    while i <= len(lines):
        e = by_start.get(i)
        pfx = prefixes[i - 1] if prefixes else ""
        if e is None:
            out.append(pfx + lines[i - 1])
            i += 1
            continue
        out.append(f"{pfx}{e.indent}{e.marker}{_eol(lines[i - 1]) or chr(10)}")
        if e.close is not None:
            pfx_b = prefixes[e.drop_b - 1] if prefixes else ""
            out.append(f"{pfx_b}{e.close_indent}{e.close}{_eol(lines[e.drop_b - 1])}")
        i = e.drop_b + 1
    return "".join(out)


class _StripDocs(ast.NodeTransformer):
    def _strip(self, node):
        self.generic_visit(node)
        b = getattr(node, "body", None)
        v = getattr(b[0], "value", None) if b else None
        if b and isinstance(b[0], ast.Expr) and isinstance(v, ast.Constant) and isinstance(v.value, str):
            node.body = b[1:] or [ast.Pass()]
        return node

    visit_Module = visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = _strip


def code_signature(tree: ast.AST) -> str:
    """The AST with every docstring removed: equal before and after means the code is untouched."""
    return ast.dump(_StripDocs().visit(tree))


def _split_lines(text: str) -> list:
    parts = text.split("\n")
    return [p + "\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def _split_listing(lines: list):
    """None when `lines` is not a numbered listing; 'bad' when the numbers are not consecutive;
    else (prefixes, contents, tail). The tail is whatever follows the numbered run, kept verbatim."""
    if not lines or not _NUM_RE.match(lines[0]):
        return None
    prefixes, body, prev = [], [], None
    for ln in lines:
        m = _NUM_RE.match(ln)
        if not m:
            break
        n = int(m.group(1))
        if prev is not None and n != prev + 1:
            return "bad"
        prev = n
        prefixes.append(m.group(0))
        body.append(ln[m.end():])
    return prefixes, body, lines[len(body):]


def _whole(text: str, skip: str, outcomes: tuple = ()) -> BlockResult:
    return BlockResult(text, skip=skip, outcomes=outcomes, cost=64 + 24 * len(outcomes))


def compress_text(text: str, words: frozenset = frozenset(), stem: Optional[str] = None,
                  rules: Optional[tuple] = None) -> BlockResult:
    """Compress the docstrings of one Python source or Read-style numbered listing.
    A pure function of (text, words, stem). Never raises: any trouble leaves the text whole."""
    try:
        if len(text) < MIN_BLOCK_CHARS or len(text) > MAX_BLOCK_CHARS:
            return _whole(text, "size")
        if "\r" in text.replace("\r\n", ""):
            return _whole(text, "odd_newlines")
        raw = _split_lines(text)
        lst = _split_listing(raw)
        if lst == "bad":
            return _whole(text, "bad_numbering")
        prefixes, body, tail = lst if lst else (None, raw, [])
        src = "".join(body)
        try:
            tree = ast.parse(src)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return _whole(text, "unparseable")
        edits, outcomes = plan(body, tree, words, stem, rules)
        if not edits:
            return _whole(text, "no_edit", tuple(outcomes))
        new_src = _render(body, None, edits)
        try:
            ok = code_signature(ast.parse(new_src)) == code_signature(tree)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return _whole(text, "invalid_output", tuple(outcomes))
        if not ok:
            return _whole(text, "ast_changed", tuple(outcomes))
        new_text = _render(body, prefixes, edits) + "".join(tail)
        gone = {j for e in edits for j in range(e.drop_a, e.drop_b + 1)}
        dropped, kept = set(), set()
        for idx, ln in enumerate(body, 1):
            t = _norm(ln)
            if len(t) >= MIN_LINE_CHARS:
                (dropped if idx in gone else kept).add(_digest(t))
        return BlockResult(new_text, tuple(edits), "", tuple(outcomes), len(text) - len(new_text),
                           frozenset(dropped - kept), frozenset(kept),
                           len(new_text) + 8 * (len(kept) + len(dropped)))
    except Exception as exc:                      # a layer fault must never reach the request
        return _whole(text, "error:" + type(exc).__name__)


# ------------------------------------------------------------------- the request window

_SYS_REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)


def _strings(obj: Any, out: list, limit: int = 4000) -> None:
    stack = [obj]
    while stack and len(out) < limit:
        o = stack.pop()
        if isinstance(o, str):
            out.append(o)
        elif isinstance(o, dict):
            stack.extend(o.values())
        elif isinstance(o, list):
            stack.extend(o)


def _clean(text: str, own: bool) -> str:
    text = _SYS_REMINDER_RE.sub("", text)
    return _FENCE_RE.sub("", text) if own else text


def prompt_text(msg: Any, own: bool = False, skip_id: Optional[str] = None) -> str:
    """The prompt side of one message: text blocks and tool_use inputs. Never a tool_result body
    (it holds the code itself), never thinking, and never an injected <system-reminder> block.
    `own` is for the message that holds the block being judged: its python fences ARE the block,
    so the names inside them cannot count as a mention of themselves. `skip_id` leaves out the one
    tool_use that fetched the block: its path names the file, which is a fetch and not a mention."""
    c = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(c, str):
        return _clean(c, own)
    if not isinstance(c, list):
        return ""
    parts: list = []
    for b in c:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text" and isinstance(b.get("text"), str):
            parts.append(_clean(b["text"], own))
        elif b.get("type") == "tool_use" and (skip_id is None or b.get("id") != skip_id):
            _strings(b.get("input"), parts)
    return "\n".join(parts)


class Window:
    """What the last WINDOW_MSGS messages at or before message i say. Every answer depends only
    on messages[0..i], which is what makes a block's output the same on every later turn."""

    def __init__(self, msgs: list) -> None:
        self.msgs = msgs
        self._text: dict = {}
        self._words: dict = {}
        self._dig: dict = {}

    def text(self, j: int, own: bool = False, skip_id: Optional[str] = None) -> str:
        k = (j, own, skip_id)
        if k not in self._text:
            self._text[k] = prompt_text(self.msgs[j], own, skip_id)
        return self._text[k]

    def _anchor(self, i: int) -> Optional[int]:
        """The latest user message at or before i that carries real prose: in an agent loop that is
        the request, many rounds back, and the last six messages alone would never see it."""
        for j in range(i, -1, -1):
            m = self.msgs[j]
            if isinstance(m, dict) and m.get("role") == "user" and self.text(j, j == i).strip():
                return j
        return None

    def _members(self, i: int, skip: Optional[tuple]) -> list:
        """(message index, own, skip_id) for every message that counts as recent for block i."""
        idx = set(range(max(0, i - WINDOW_MSGS), i + 1))
        a = self._anchor(i)
        if a is not None:
            idx.add(a)
        return [(j, j == i, skip[1] if skip and skip[0] == j else None) for j in sorted(idx)]

    def key(self, i: int, skip: Optional[tuple] = None) -> tuple:
        out = []
        for m in self._members(i, skip):
            if m not in self._dig:
                self._dig[m] = _digest(self.text(*m))
            out.append(self._dig[m])
        return tuple(out)

    def words(self, i: int, skip: Optional[tuple] = None) -> frozenset:
        acc: set = set()
        for m in self._members(i, skip):
            if m not in self._words:
                self._words[m] = words_of(self.text(*m))
            acc |= self._words[m]
        return frozenset(acc)

    def doc_intent(self, i: int, skip: Optional[tuple] = None) -> bool:
        return any(DOC_INTENT_RE.search(self.text(*m)) for m in self._members(i, skip)
                   if isinstance(self.msgs[m[0]], dict) and self.msgs[m[0]].get("role") == "user")


class Memo:
    """A bounded cache of block results. It only saves work: every entry is a pure function of its
    key, so evicting or losing it cannot change an output."""

    def __init__(self, max_chars: int = MEMO_MAX_CHARS) -> None:
        self._d: OrderedDict = OrderedDict()
        self._chars = 0
        self._max = max_chars
        self._lock = threading.Lock()

    def get(self, key: Any) -> Optional[BlockResult]:
        with self._lock:
            v = self._d.get(key)
            if v is not None:
                self._d.move_to_end(key)
            return v

    def put(self, key: Any, v: BlockResult) -> None:
        with self._lock:
            old = self._d.pop(key, None)
            if old is not None:
                self._chars -= old.cost
            self._d[key] = v
            self._chars += v.cost
            while self._chars > self._max and len(self._d) > 1:
                _, ev = self._d.popitem(last=False)
                self._chars -= ev.cost

    def __len__(self) -> int:
        return len(self._d)


MEMO = Memo()


@dataclass
class Stats:
    seen: int = 0
    compressed: int = 0
    edits: int = 0
    chars_removed: int = 0
    skips: dict = field(default_factory=dict)
    outcomes: dict = field(default_factory=dict)       # outcome -> docstring count

    def skip(self, why: str) -> None:
        self.skips[why] = self.skips.get(why, 0) + 1


def run_block(text: str, i: int, stem: Optional[str], win: Window, stats: Stats,
              memo: Memo, hits: list, skip: Optional[tuple] = None) -> Optional[str]:
    """Compress one candidate text at message i. Returns the new text, or None to leave it whole."""
    if len(text) < MIN_BLOCK_CHARS or not ('"""' in text or "'''" in text):
        return None                                   # not a candidate: not counted, not parsed
    stats.seen += 1
    if win.doc_intent(i, skip):
        stats.skip("doc_intent")
        return None
    key = (hashlib.blake2b(text.encode("utf-8", "replace"), digest_size=16).digest(),
           stem or "", win.key(i, skip))
    res = memo.get(key)
    if res is None:
        res = compress_text(text, win.words(i, skip), stem)
        if not res.edits:
            res.text = ""                             # do not keep an unchanged original alive
        memo.put(key, res)
    for o, _q, _c in res.outcomes:
        k = o.split(":")[0] if o.startswith("protected") else o
        stats.outcomes[k] = stats.outcomes.get(k, 0) + 1
    if not res.edits:
        stats.skip(res.skip)
        return None
    stats.compressed += 1
    stats.edits += len(res.edits)
    stats.chars_removed += res.chars_removed
    hits.append((i, res))
    return res.text


# ------------------------------------------------------------------- the body walk

def _fenced(text: str, i: int, win: Window, stats: Stats, memo: Memo, hits: list) -> Optional[str]:
    changed = []

    def sub(m):
        new = run_block(m.group(1), i, None, win, stats, memo, hits)
        if new is None:
            return m.group(0)
        changed.append(1)
        return m.group(0).replace(m.group(1), new, 1)

    out = _FENCE_RE.sub(sub, text)
    return out if changed else None


def _py_stem(strings: Optional[list]) -> Optional[str]:
    for s in strings or ():
        m = _PY_HINT_RE.search(s)
        if m:
            return m.group(1)
    return None


def _walk(body: dict, memo: Memo) -> tuple:
    """(new_messages or None, stats, hits). Only user-role tool_result and text content is read for
    editing; assistant blocks are never changed. `hits` is [(message index, BlockResult)]."""
    msgs, win, stats, hits = body["messages"], Window(body["messages"]), Stats(), []
    uses: dict = {}
    out = None
    for i, msg in enumerate(msgs):
        if not isinstance(msg, dict):
            continue
        c = msg.get("content")
        if msg.get("role") == "assistant" and isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("id"), str):
                    strs: list = []
                    _strings(b.get("input"), strs, 200)
                    uses[b["id"]] = (i, strs)
            continue
        if msg.get("role") != "user":
            continue
        new_c = None
        if isinstance(c, str):
            new_c = _fenced(c, i, win, stats, memo, hits)
        elif isinstance(c, list):
            blocks = list(c)
            for k, b in enumerate(c):
                nb = _block(b, i, uses, win, stats, memo, hits)
                if nb is not None:
                    blocks[k] = nb
            if any(x is not y for x, y in zip(blocks, c)):
                new_c = blocks
        if new_c is not None:
            if out is None:
                out = list(msgs)
            out[i] = {**msg, "content": new_c}
    return out, stats, hits


def _block(b: Any, i: int, uses: dict, win: Window, stats: Stats, memo: Memo, hits: list):
    if not isinstance(b, dict):
        return None
    if b.get("type") == "text" and isinstance(b.get("text"), str):
        new = _fenced(b["text"], i, win, stats, memo, hits)
        return None if new is None else {**b, "text": new}
    if b.get("type") != "tool_result" or b.get("is_error"):
        return None
    inner = b.get("content")
    pieces = [inner] if isinstance(inner, str) else (inner if isinstance(inner, list) else [])
    if not any((isinstance(p, str) and len(p) >= MIN_BLOCK_CHARS) or
               (isinstance(p, dict) and p.get("type") == "text" and len(p.get("text") or "") >= MIN_BLOCK_CHARS)
               for p in pieces):
        return None
    use = uses.get(b.get("tool_use_id"))
    skip = (use[0], b.get("tool_use_id")) if use else None
    stem = _py_stem(use[1] if use else None)
    if stem is None:
        stats.skip("no_py_hint")
        return None

    def one(t: str) -> Optional[str]:
        return run_block(t, i, stem, win, stats, memo, hits, skip)

    if isinstance(inner, str):
        new = one(inner)
        return None if new is None else {**b, "content": new}
    new_list, changed = [], False
    for p in inner:
        if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("text"), str):
            new = one(p["text"])
            if new is not None:
                p, changed = {**p, "text": new}, True
        new_list.append(p)
    return {**b, "content": new_list} if changed else None


# -------------------------------------------------------------------- quote-back scan

_SEEN: OrderedDict = OrderedDict()           # session -> OrderedDict of tool_use ids already counted
_SEEN_LOCK = threading.Lock()
_SEEN_SESSIONS, _SEEN_IDS = 256, 4096


def _seen_for(session: str) -> OrderedDict:
    with _SEEN_LOCK:
        s = _SEEN.get(session)
        if s is None:
            s = _SEEN[session] = OrderedDict()
            while len(_SEEN) > _SEEN_SESSIONS:
                _SEEN.popitem(last=False)
        else:
            _SEEN.move_to_end(session)
        return s


def _leaves(obj: Any) -> list:
    out, stack = [], [("", obj)]
    while stack and len(out) < 400:
        k, o = stack.pop()
        if isinstance(o, str):
            out.append((k, o))
        elif isinstance(o, dict):
            stack.extend((str(kk).lower(), v) for kk, v in o.items())
        elif isinstance(o, list):
            stack.extend((k, v) for v in o)
    return out


def quote_scan(msgs: list, hits: list, session: str = "") -> dict:
    """Count, for each NEW tool_use after a compressed block, whether it quotes a line of that block
    and whether it quotes a line that exists only in the dropped text. Digests only, in memory.
    A tool_use id is counted once per session however often the client re-sends its history."""
    zero = {"tool_use": 0, "quote_any": 0, "quote_dropped": 0, "quote_anchor": 0}
    if not hits:
        return zero
    seen, res, first = _seen_for(session), dict(zero), min(i for i, _ in hits)
    for m in range(first + 1, len(msgs)):
        msg = msgs[m]
        c = msg.get("content") if isinstance(msg, dict) else None
        if not (isinstance(msg, dict) and msg.get("role") == "assistant" and isinstance(c, list)):
            continue
        for b in c:
            tid = b.get("id") if isinstance(b, dict) and b.get("type") == "tool_use" else None
            if not isinstance(tid, str) or tid in seen:
                continue
            with _SEEN_LOCK:
                seen[tid] = 1
                while len(seen) > _SEEN_IDS:
                    seen.popitem(last=False)
            cand = [r for i, r in hits if i < m]
            if not cand:
                continue
            any_hit = drop_hit = anchor_hit = False
            for key, s in _leaves(b.get("input")):
                for line in s.split("\n")[:400]:
                    t = _norm(line)
                    if len(t) < MIN_LINE_CHARS:
                        continue
                    dg = _digest(t)
                    for r in cand:
                        if dg in r.dropped_only:
                            any_hit = drop_hit = True
                            anchor_hit = anchor_hit or key in ANCHOR_KEYS
                        elif dg in r.kept:
                            any_hit = True
            res["tool_use"] += 1
            res["quote_any"] += any_hit
            res["quote_dropped"] += drop_hit
            res["quote_anchor"] += anchor_hit
    return res


# ---------------------------------------------------------------------- the entry point

@dataclass
class DocCtx:
    mode: str
    applied: bool
    stats: Stats
    quote: dict


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None,
                memo: Optional[Memo] = None) -> tuple:
    """Returns (body, ctx), shaped like `output_budget.pre_forward`. ctx is None when the layer is
    off: nothing was read, nothing recorded. `shadow` plans everything and returns the SAME body
    object; `on` returns a new body that shares every message it did not change."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    stats, quote, new_body, reason = Stats(), {}, body, ""
    with lk.timed() as t:
        try:
            if provider != "anthropic" or not lk.is_anthropic_messages(body):
                reason = "provider" if provider != "anthropic" else "shape"
            else:
                new_msgs, stats, hits = _walk(body, MEMO if memo is None else memo)
                quote = quote_scan(body["messages"], hits, session)
                if new_msgs is not None and mode == "on":
                    new_body = {**body, "messages": new_msgs}
        except Exception as exc:                  # a layer fault must never reach the request
            reason, new_body = "error:" + type(exc).__name__, body
    applied = new_body is not body
    est = lk.est_tokens(stats.chars_removed) if stats.chars_removed > 0 else None
    if applied:
        action = "apply"
    elif mode == "shadow" and stats.compressed:
        action = "shadow"
    else:
        top = max(stats.skips, key=stats.skips.get) if stats.skips else ""
        action = "skip:" + (reason or top or "no_candidate")
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=reason or action,
        est_tokens_avoided=est, est_basis=EST_BASIS if est else None, overhead_ms=t.ms,
        detail={"seen": stats.seen, "compressed": stats.compressed, "edits": stats.edits,
                "chars_removed": stats.chars_removed, "skips": dict(stats.skips),
                "docstrings": dict(stats.outcomes)}))
    if quote.get("tool_use"):
        lk.emit(sink, lk.LayerEvent(LAYER, mode, "quote_scan", False, session=session,
                                    reason="quote_back", detail=dict(quote)))
    return new_body, DocCtx(mode, applied, stats, quote)
