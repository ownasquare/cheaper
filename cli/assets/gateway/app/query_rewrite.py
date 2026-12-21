"""Layer: local query rewriting (net-new spec section 1), version 1: a deterministic compressor.

WHAT THE SPEC ASKED FOR, AND WHAT THIS IS
-----------------------------------------
The spec asks for a small local model, with a rule-based compressor as the fallback, run over the
user-visible part of a prompt. The gateway has no local model runtime (and this change adds no
dependency), so version 1 is the fallback only. The model-backed rewrite is phase two: it needs a
runtime, an eval and the owner's call on shipping model weights, none of which exist yet.

THE USER'S OWN TEXT, AND NOTHING ELSE
-------------------------------------
In an Anthropic request the user's words are the `text` blocks (or the bare string) of messages with
`role: "user"`. Next to them sit blocks that are NOT the user's words and are never touched here:
`tool_result` (file reads, command output), images, and the harness-written text blocks that arrive in
the same message: `<system-reminder>`, command wrappers, hook output, a compaction summary. A text
block that contains any of those markers is skipped whole.

WHAT IS PROTECTED INSIDE A BLOCK
--------------------------------
Fenced and indented code, inline code, URLs, file paths, quoted strings, error and stack-trace
lines, diff and table lines, JSON-looking lines, over-long lines, and every token that holds a digit
or internal punctuation. The rules only delete or replace fixed lowercase phrases in the prose that
remains, so a constraint cannot be paraphrased away: there is no paraphrase step. After the rules
run, an independent check compares what must survive (protected spans, technical tokens, numbers,
negations and modals, ALL-CAPS words) before and after, and the whole block is returned UNCHANGED
if any of them differs. Failing closed is the contract; a missed saving is the cost.

WHY IT IS A PURE FUNCTION WITH A MEMO
-------------------------------------
Provider prompt caching is a PREFIX cache, and the client re-sends its ORIGINAL history on every
call. If this layer rewrote a turn today and sent the original tomorrow, every token after that turn
would be read from cache at 0.1x no longer, and written at 1.25x again. Measured on the real ledger,
the median prompt is 256,000 tokens, so one such break costs about 295,000 fresh-input-token
equivalents, which is the saving of hundreds of rewritten turns (docs/infra-savings/
2026-12-21-query-rewrite-feasibility.md, section 5). The design therefore has one rule:

    A turn is decided ONLY while it is the tail of the request (the last user message). Every
    later call REPLAYS that decision, and replays only decisions recorded as applied. A turn
    that already has turns after it, and was never recorded, is never rewritten.

`compress` is a pure function of the text, so a replay is byte-identical to what was sent the first
time. The memo holds only 16-byte digests of (version, conversation, block hash): no prompt text.
It is kept in a 0600 file so a gateway restart does not forget a decision, because a forgotten
decision sends the original text where the provider cached the rewritten one: a miss, and a failed
preserved-thinking prefix check on a request whose history holds thinking blocks.

PER-REQUEST SWITCHES
--------------------
    CHEAPER_LAYER_REWRITE  off | shadow | on    default off (layer_kit)
    x-cheaper-layers-off   all | rewrite        per request, wins over the env
    x-cheaper-literal      1                    this request is sent exactly as written: no new
                                                decision and no replay (one cache miss at most)
The conversation key is the `x-session-id` header when there is one. Claude Code and Codex do not
send it, so the fallback is a digest of the first user message of the ORIGINAL body.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import layer_kit as lk

LAYER = "rewrite"
VERSION = "r1"
MIN_TOKENS = 200                     # the spec's floor; below it the block is left alone
CHARS_PER_TOKEN = 4.0                # an ESTIMATE; every figure built on it says so
MIN_CHARS = int(MIN_TOKENS * CHARS_PER_TOKEN)
MIN_SAVING_TOKENS = 8                # a smaller saving is not worth the decision
MIN_SAVING_FRACTION = 0.02
MAX_BLOCK_CHARS = 200_000            # bounds the work per block
BUDGET_S = 0.08                      # a block still being compressed after this is left alone
MAX_LINE_CHARS = 8000                # a longer line is a paste (minified code, base64, a log): protected
MAX_BLOCKS = 32                      # blocks compressed per request (decided plus replayed)
MAX_PASSES = 4                       # fixed-point iterations; makes compress idempotent
LITERAL_HEADER = "x-cheaper-literal"
EST_BASIS = ("net of cache effect: removed text valued at the rate of the cache region its position "
             "falls in (read 0.1x, 5m write 1.25x, 1h write 2x, fresh 1x), chars scaled to tokens by "
             "the provider-reported prompt size; a suspected prefix break on an applied call is "
             "charged 1.15x the tokens that should have been read")
MEMO_ENV = "CHEAPER_REWRITE_MEMO"
MEMO_MAX = 50_000
CACHE_TTL_S = 300
READ_RATE, WRITE_5M_RATE, WRITE_1H_RATE, FRESH_RATE = 0.1, 1.25, 2.0, 1.0
BREAK_PENALTY = WRITE_5M_RATE - READ_RATE
POS_SLACK = 0.5


def est_tokens(chars: int) -> int:
    return (max(0, int(chars)) + 3) // 4


# ----------------------------------------------------------------------------- the user's text

_HARNESS = re.compile(
    r"<(?:system-reminder|command-(?:name|message|args)|local-command-[\w-]+|bash-(?:input|stdout|stderr)"
    r"|user-prompt-submit-hook|task-notification|ide_[\w]+|pasted_content|function_results|channel)\b",
    re.I)
_HARNESS_LEAD = (
    "This session is being continued from a previous conversation",
    "Caveat: The messages below were generated by the user while running local commands",
    "[Request interrupted by user",
)


def is_user_text(text: Any) -> bool:
    """True for a string that can be the user's own words. A harness-written block, a
    compaction summary, or anything holding a NUL (the masking sentinel) is not."""
    if not isinstance(text, str) or not text.strip() or "\x00" in text:
        return False
    if text.lstrip().startswith(_HARNESS_LEAD) or _HARNESS.search(text):
        return False
    return True


def user_text_blocks(msg: Any):
    """(j, text) for each block of one user message that can be the user's words. `j` is None for
    a bare-string `content`. `tool_result`, image, thinking and every other block type are never
    yielded."""
    if not isinstance(msg, dict) or msg.get("role") != "user":
        return
    c = msg.get("content")
    if isinstance(c, str):
        if is_user_text(c):
            yield None, c
    elif isinstance(c, list):
        for j, b in enumerate(c):
            if isinstance(b, dict) and b.get("type") == "text" and is_user_text(b.get("text")):
                yield j, b["text"]


# ----------------------------------------------------------------------------- line classes

_FENCE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")
_PROTECT_LINE = re.compile(
    r"^(?:[ ]{4,}|\t)\S"                  # indented code
    r"|^\s*\|"                            # table row
    r"|^\s*>"                             # quoted material
    r"|^(?:@@|diff |\+\+\+ |--- |[+-][^\s+-])"   # diff
    r"|^\s*\$ "                           # shell prompt
    r"|^\s*[\[\]{}]"                      # JSON-looking
    r"|^\s*\"[^\"]+\"\s*:"
    r"|\S{100,}")                         # a token this long is data, not prose
# A line that IS error output (it starts like one). An error merely MENTIONED inside a prose line is
# masked instead (the first `_MASK` alternative below), so one `ValueError` does not freeze a whole
# paragraph.
_ERRORISH = re.compile(
    r"^\s*(?:Traceback|File \".*\", line \d+|at \S+ ?\(|at \S+:\d+|[A-Za-z_.]*(?:Error|Exception)\b[:(\[ ]"
    r"|(?:error|Error|ERROR|warning|WARNING|FATAL|fatal)(?:\[\w+\])?:|npm ERR!|panic:|\[(?:ERROR|FATAL|WARN)\]"
    r"|E[A-Z]{3,}: |\d+:\d+\s+error)")

_MASK = re.compile("|".join((
    r"[A-Za-z_.]{0,40}(?:Error|Exception)\b:?[^.\n]{0,200}",
    r"`[^`\n]+`",
    r"https?://\S+|www\.\S+",
    r"[A-Za-z]:\\\S+",
    r"(?:~|\.{1,2})/\S+",
    r"/[\w.@+-]+(?:/[\w.@+-]*)+",
    r"\"[^\"\n]{2,400}\"|\u201c[^\u201d\n]{2,400}\u201d",
    r"(?<![\w])'[^'\n]{3,200}'(?![\w])",
    r"\S{0,80}\w[./\\:@#=_-]+\w\S{0,80}",
    r"\S{0,80}\d\S{0,80}",
    r"\w{1,60}\(\)",
)))
_SENT = re.compile(r"\x00(\d+)\x00")

# ----------------------------------------------------------------------------- the rules

_B = r"(?<![\w'\u2019-])"          # not inside a word
_SS = r"(?P<pre>^|[.!?:;]\s+)"      # sentence start

# Each is a phrase the user's meaning does not depend on. NONE of them touches a negation, a
# modal, a quantifier, a number or a name: the check after the rules proves that again per block.
# (Left out on purpose: "just", "only", "literally", "essentially", "actually", "completely":
# each can carry a constraint or an emphasis the user meant.)
_DROP = (
    r"please", r"kindly",
    r"I would like you to", r"I'd like you to", r"I want you to", r"I need you to",
    r"I was wondering if you could", r"I wonder if you could", r"I would appreciate it if you could",
    r"basically", r"honestly", r"obviously", r"really", r"very", r"quite", r"simply",
    r"needless to say", r"as a matter of fact",
    r"it is worth noting that", r"it should be noted that", r"it is important to note that",
)
_SUBS = (
    ("in order to", "to"), ("due to the fact that", "because"), ("owing to the fact that", "because"),
    ("in the event that", "if"), ("at this point in time", "now"), ("at the present time", "now"),
    ("for the purpose of", "for"), ("with regard to", "about"), ("with respect to", "about"),
    ("in regards to", "about"), ("a large number of", "many"), ("is able to", "can"),
    ("are able to", "can"), ("has the ability to", "can"), ("each and every", "every"),
    ("first and foremost", "first"), ("in the near future", "soon"), ("prior to", "before"),
    ("subsequent to", "after"), ("in spite of the fact that", "although"),
    ("on a regular basis", "regularly"), ("make use of", "use"), ("take into consideration", "consider"),
    ("give consideration to", "consider"), ("a majority of", "most"), ("the vast majority of", "most"),
    ("in close proximity to", "near"),
)
_ASK = re.compile(r"(?P<pre>^|[.!?:;]\s+)(?:[Cc]ould|[Cc]an|[Ww]ould) you(?: please)?\s+"
                  r"(?!not\b|never\b|n't\b)(?P<nx>\S)")
_OPEN = re.compile(r"\A\s*(?:(?:Hi|Hello|Hey)(?: there| team| Claude)?|Good (?:morning|afternoon|evening))"
                   r"[,!.]?\s+(?=\S)")
_CLOSE = re.compile(
    r"(?:(?<=[.!?])\s+|^\s*)(?:(?:Thanks|Thank you)(?: so much| very much| a lot)?"
    r"(?: in advance| for your help)?|Hope this helps|I appreciate your help"
    r"|Let me know if you have any (?:other |further )?questions)[.! ]*\Z")


def _up(m):
    return m.group("pre") + m.group("nx").upper()


def _rules() -> list:
    out = []
    for p in _DROP:
        out.append(("drop:" + p, re.compile(_SS + r"(?i:" + p + r")(?:,)?\s+(?P<nx>\S)"), _up))
        out.append(("drop:" + p, re.compile(_B + p + r",?\s+"), lambda m: ""))
    for a, b in _SUBS:
        cap = a[:1].upper() + a[1:]
        out.append(("sub:" + a, re.compile(_SS + re.escape(cap) + r"\b"),
                    (lambda b: lambda m: m.group("pre") + b[:1].upper() + b[1:])(b)))
        out.append(("sub:" + a, re.compile(_B + re.escape(a) + r"\b"), (lambda b: lambda m: b)(b)))
    out.append(("ask", _ASK, _up))
    return out


_RULES = _rules()

_NEG = frozenset((
    "not", "no", "never", "none", "nothing", "cannot", "can't", "cant", "don't", "dont", "doesn't",
    "didn't", "won't", "shouldn't", "mustn't", "isn't", "aren't", "wasn't", "weren't", "without",
    "except", "unless", "only", "must", "shall", "should", "always", "avoid", "instead"))
FACT_NAMES = ("tokens", "negations", "caps", "protected")   # the order `_facts` returns them in
_WORD = re.compile(r"[A-Za-z'\u2019]+")
_CAPS = re.compile(r"\b[A-Z]{2,}\b")
_STRIP = ".,;:!?()[]{}\"'\u201c\u201d\u2019"


@dataclass
class Rewrite:
    text: str
    applied: bool
    reason: str                       # "ok" or why the text was left alone
    chars_before: int
    chars_after: int
    rules: dict = field(default_factory=dict)
    fact: str = ""                    # for reason "invariant": which survival checks differed

    @property
    def tokens_before(self) -> int:
        return est_tokens(self.chars_before)

    @property
    def tokens_after(self) -> int:
        return est_tokens(self.chars_after)


def _split_lines(text: str) -> list:
    """(line, protected) for every line. Fence delimiters and everything between them are
    protected, as are indented, quoted, tabular, diff, JSON-looking, error and over-long lines."""
    out, fence = [], None
    for line in text.split("\n"):
        m = _FENCE.match(line)
        if fence is not None:
            out.append((line, True))
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                    and not line.strip().strip(fence[0]):
                fence = None
            continue
        if m:
            fence = m.group(1)
            out.append((line, True))
            continue
        out.append((line, len(line) > MAX_LINE_CHARS or bool(_PROTECT_LINE.search(line)
                                                              or _ERRORISH.search(line))))
    return out


def _apply_rules(line: str, counts: Counter) -> str:
    spans: list = []

    def hide(m):
        s = m.group(0)
        core = s.rstrip(".,;:!?") or s           # sentence punctuation stays visible to the rules
        spans.append(core)
        return "\x00%d\x00" % (len(spans) - 1) + s[len(core):]

    s = _MASK.sub(hide, line)
    for label, rx, fn in _RULES:
        s, n = rx.subn(fn, s)
        if n:
            counts[label] += n
    # Only a run of spaces is collapsed. Re-spacing punctuation ("x !== y" to "x!== y") or shortening
    # "!!" and "??" was tried first and removed: in a prose line that mentions code it changes the
    # code (`!!flag`, `a ?? b`, `r.status !== 200`), and the survival check refused those blocks.
    s = re.sub(r"(?<=\S)[ \t]{2,}", " ", s)
    return _SENT.sub(lambda m: spans[int(m.group(1))], s)


def _dedup(lines: list) -> list:
    """Drop a prose line that exactly repeats the line right before it."""
    out, prev = [], None
    for line, prot in lines:
        key = line.strip()
        if not prot and len(key) >= 20 and key == prev:
            continue
        out.append((line, prot))
        if key:
            prev = key
    return out


def _structure(lines: list) -> str:
    out, blanks = [], 0
    for line, prot in lines:
        if not prot:
            line = line.rstrip()
            if re.fullmatch(r"([-=*_~#])\1{7,}", line):
                line = line[:3]
        if not prot and line == "":
            blanks += 1
            if blanks > 1:
                continue
        else:
            blanks = 0
        out.append(line)
    return "\n".join(out).strip("\n")


def _prose_pass(text: str, counts: Counter) -> str:
    lines = _split_lines(text)
    prose = [i for i, (ln, p) in enumerate(lines) if not p and ln.strip()]
    first, last = (prose[0], prose[-1]) if prose else (None, None)
    out = []
    for i, (line, prot) in enumerate(lines):
        if not prot and line.strip():
            if i == first:
                l2 = _OPEN.sub("", line, count=1)
                if l2 != line and l2.strip():
                    counts["opener"] += 1
                    line = l2[:1].upper() + l2[1:]
            line = _apply_rules(line, counts)
            if i == last:
                l2 = _CLOSE.sub("", line)
                if l2 != line and (l2.strip() or i != first):
                    counts["closer"] += 1
                    line = l2.rstrip()
        out.append((line, prot))
    return _structure(_dedup(out))


def _facts(text: str) -> tuple:
    """What must survive, as multisets. Computed from the text alone, never from the rules."""
    toks, prot = Counter(), Counter()
    for line, p in _split_lines(text):
        if p:                                    # a protected line must survive whole
            if line.strip():
                prot[line.strip()] += 1
        else:                                    # tokens are read from prose lines only (bounded work)
            toks.update(t for t in (m.group(0).strip(_STRIP) for m in _MASK.finditer(line)) if t)
    words = Counter(w for w in (x.lower().replace("\u2019", "'") for x in _WORD.findall(text)) if w in _NEG)
    return toks, words, Counter(_CAPS.findall(text)), prot


def compress(text: Any) -> Rewrite:
    """Compress one block of the user's prose. Pure, deterministic, idempotent, never raises.

    Returns the ORIGINAL text with `applied=False` and a reason whenever there is nothing safe and
    worthwhile to do. `applied` is True only when the output is shorter by at least
    MIN_SAVING_TOKENS and MIN_SAVING_FRACTION and every survival check passed."""
    try:
        if not isinstance(text, str):
            return Rewrite("", False, "not_text", 0, 0)
        n = len(text)
        if "\x00" in text:
            return Rewrite(text, False, "nul", n, n)
        if n < MIN_CHARS:
            return Rewrite(text, False, "too_short", n, n)
        if n > MAX_BLOCK_CHARS:
            return Rewrite(text, False, "too_long", n, n)
        counts: Counter = Counter()
        t0 = time.perf_counter()
        base = _structure(_dedup(_split_lines(text)))
        cur = base
        for _ in range(MAX_PASSES):
            nxt = _prose_pass(cur, counts)
            if nxt == cur:
                break
            cur = nxt
            if time.perf_counter() - t0 > BUDGET_S:
                return Rewrite(text, False, "slow", n, n)
        if cur == text:
            return Rewrite(text, False, "negligible", n, n)
        after, before = _facts(cur), _facts(base)
        if after != before:
            which = "+".join(k for k, a, b in zip(FACT_NAMES, after, before) if a != b)
            return Rewrite(text, False, "invariant", n, n, dict(counts), which)
        saved = est_tokens(n) - est_tokens(len(cur))
        if saved < MIN_SAVING_TOKENS or saved < MIN_SAVING_FRACTION * est_tokens(n):
            return Rewrite(text, False, "negligible", n, n, dict(counts))
        return Rewrite(cur, True, "ok", n, len(cur), dict(counts))
    except Exception:                                  # a layer must never be able to raise
        n = len(text) if isinstance(text, str) else 0
        return Rewrite(text if isinstance(text, str) else "", False, "error", n, n)


# ----------------------------------------------------------------------------- the memo


def block_hash(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8", "replace"), digest_size=16).hexdigest()


def conv_key(body: Any, session: str = "") -> str:
    """The conversation this request belongs to: the session header when there is one, else a
    digest of the first user message's TEXT in the ORIGINAL body (no `cache_control`, no block
    types, so it is the same on every call of the conversation). '' when there is neither."""
    if session:
        return "s:" + str(session)[:200]
    for m in (body.get("messages") or []):
        if isinstance(m, dict) and m.get("role") == "user":
            t = lk.content_text(m.get("content"))
            if t.strip():
                return "f:" + hashlib.blake2b(t[:65536].encode("utf-8", "replace"),
                                              digest_size=16).hexdigest()
            return ""
    return ""


class Memo:
    """The decisions this layer has applied, as digests. No prompt text, ever.

    Bounded (MEMO_MAX, oldest evicted first). With a `path` it is also an append-only file of hex
    digests, mode 0600, so a restart replays what was sent before it. A file it cannot read or
    write is counted and the memo carries on in memory: the layer must never fail a request."""

    def __init__(self, path: Optional[str] = None, max_entries: int = MEMO_MAX) -> None:
        self.path = path or None
        self.max_entries = max_entries
        self._d: "OrderedDict[str, None]" = OrderedDict()
        self._lock = threading.Lock()
        self._loaded = self.path is None
        self.write_errors = 0
        self.read_errors = 0

    @staticmethod
    def key(conv: str, h: str) -> str:
        return hashlib.blake2b(("%s\0%s\0%s" % (VERSION, conv, h)).encode("utf-8", "replace"),
                               digest_size=16).hexdigest()

    @property
    def durable(self) -> bool:
        return bool(self.path) and self.write_errors == 0 and self.read_errors == 0

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            with open(self.path, "r", encoding="ascii", errors="replace") as fh:
                rows = fh.read().split("\n")
        except FileNotFoundError:
            return
        except Exception:
            self.read_errors += 1
            return
        for s in rows[-self.max_entries:]:
            s = s.strip()
            if len(s) == 32 and all(c in "0123456789abcdef" for c in s):
                self._d[s] = None
        if len(rows) > 2 * self.max_entries:
            try:
                tmp = self.path + ".tmp"
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w", encoding="ascii") as fh:
                    fh.write("\n".join(self._d) + "\n")
                os.replace(tmp, self.path)
            except Exception:
                self.write_errors += 1

    def has(self, conv: str, h: str) -> bool:
        with self._lock:
            self._load()
            k = self.key(conv, h)
            if k in self._d:
                self._d.move_to_end(k)
                return True
            return False

    def add(self, conv: str, h: str) -> bool:
        """Record one applied decision. True when it is also on disk (or the memo is memory-only
        by design); False when the write failed."""
        with self._lock:
            self._load()
            k = self.key(conv, h)
            fresh = k not in self._d
            self._d[k] = None
            self._d.move_to_end(k)
            while len(self._d) > self.max_entries:
                self._d.popitem(last=False)
            if not self.path or not fresh:
                return True
            try:
                d = os.path.dirname(self.path)
                if d:
                    os.makedirs(d, mode=0o700, exist_ok=True)
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                with os.fdopen(fd, "a", encoding="ascii") as fh:
                    fh.write(k + "\n")
                return True
            except Exception:
                self.write_errors += 1
                return False

    def __len__(self) -> int:
        return len(self._d)


_DEFAULT: dict = {"memo": None, "last": OrderedDict()}
_DEFAULT_LOCK = threading.Lock()
LAST_MAX = 512


def default_memo(env: Optional[Mapping[str, str]] = None) -> Memo:
    """The process-wide memo. `CHEAPER_REWRITE_MEMO` names its file; set to an empty string it
    is memory-only. Created once; a test that wants its own passes `memo=` instead."""
    with _DEFAULT_LOCK:
        if _DEFAULT["memo"] is None:
            e = os.environ if env is None else env
            if MEMO_ENV in e:
                path = e.get(MEMO_ENV) or None
            else:
                path = os.path.join(os.path.expanduser("~"), ".cheaper", "rewrite_memo")
            _DEFAULT["memo"] = Memo(path)
        return _DEFAULT["memo"]


def reset_default() -> None:
    with _DEFAULT_LOCK:
        _DEFAULT["memo"] = None
        _DEFAULT["last"].clear()


# ----------------------------------------------------------------------------- the layer


@dataclass
class Block:
    i: int
    j: Optional[int]
    chars_before: int
    chars_after: int
    replay: bool


@dataclass
class RewriteCtx:
    mode: str
    session: str
    conv: str = ""
    reason: str = ""
    applied: bool = False
    blocks: list = field(default_factory=list)
    skips: dict = field(default_factory=dict)
    rules: dict = field(default_factory=dict)
    capped: bool = False
    durable: bool = True
    overhead_ms: float = 0.0
    body: Any = None                   # the body this layer returned; read after the response only


def _literal(headers: Any) -> bool:
    v = lk.header(headers, LITERAL_HEADER)
    return v is not None and v.strip().lower() not in ("", "0", "false", "no", "off")


def _plan(body: Any, mode: str, headers: Any, session: str, memo: Memo) -> tuple:
    ctx = RewriteCtx(mode, session)
    if not lk.is_anthropic_messages(body):
        ctx.reason = "shape"
        return body, ctx
    if _literal(headers):
        ctx.reason = "literal"
        return body, ctx
    conv = conv_key(body, session)
    if not conv:
        ctx.reason = "no_conv"
        return body, ctx
    ctx.conv = conv
    msgs = body["messages"]
    tail = lk.last_user_index(body)
    edits: dict = {}
    decided: list = []
    skips: Counter = Counter()
    rules: Counter = Counter()
    n = 0
    for i, m in enumerate(msgs):
        for j, text in user_text_blocks(m):
            if len(text) < MIN_CHARS:
                if i == tail:
                    skips["too_short"] += 1
                continue                       # below the floor: it cannot have been rewritten
            h = block_hash(text)
            replay = mode == "on" and memo.has(conv, h)
            if not replay and i != tail:
                continue                       # already has turns after it, never decided: leave it
            if n >= MAX_BLOCKS:
                ctx.capped = True
                skips["cap"] += 1
                continue
            n += 1
            r = compress(text)
            if not r.applied:
                skips[r.reason] += 1
                continue
            edits[(i, j)] = r
            ctx.blocks.append(Block(i, j, r.chars_before, r.chars_after, replay))
            rules.update(r.rules)
            if not replay:
                decided.append(h)
    ctx.skips, ctx.rules = dict(skips), dict(rules)
    if not edits:
        ctx.reason = next(iter(skips), "no_tail_text")
        return body, ctx
    ctx.reason = "ok"
    if mode != "on":
        return body, ctx
    new_msgs = list(msgs)
    for (i, j), r in edits.items():
        msg = new_msgs[i]
        if j is None:
            new_msgs[i] = {**msg, "content": r.text}
        else:
            content = list(msg["content"])
            content[j] = {**content[j], "text": r.text}
            new_msgs[i] = {**msg, "content": content}
    out = dict(body)
    out["messages"] = new_msgs
    ctx.applied = True
    ctx.durable = all([memo.add(conv, h) for h in decided]) if decided else True
    return out, ctx


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None,
                memo: Optional[Memo] = None) -> tuple:
    """Returns (body, ctx). ctx is None when the layer is off: nothing was read, nothing recorded.
    Never raises; on any fault the caller's own body comes back and the event says so."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    with lk.timed() as t:
        try:
            if provider != "anthropic":
                new_body, ctx = body, RewriteCtx(mode, session, reason="provider")
            else:
                # `is not None`, never `or`: an EMPTY Memo has no length and is falsy, and would be
                # replaced by the process-wide file-backed one (found by the stability tests).
                new_body, ctx = _plan(body, mode, headers, session,
                                      memo if memo is not None else default_memo(env))
        except Exception as exc:
            new_body, ctx = body, RewriteCtx(mode, session, reason="error:" + type(exc).__name__)
    ctx.overhead_ms = t.ms
    ctx.body = new_body
    tail = [b for b in ctx.blocks if not b.replay]
    rep = [b for b in ctx.blocks if b.replay]
    action = "apply" if ctx.applied else ("shadow" if (mode == "shadow" and ctx.reason == "ok")
                                          else "skip:" + ctx.reason)
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, ctx.applied, session=session, reason=ctx.reason, overhead_ms=t.ms,
        detail={"version": VERSION, "conv": ctx.conv[:2], "durable": ctx.durable,
                "tail_blocks": len(tail), "replayed_blocks": len(rep),
                "tail_tokens_before": sum(est_tokens(b.chars_before) for b in tail),
                "tail_tokens_after": sum(est_tokens(b.chars_after) for b in tail),
                "replayed_tokens_before": sum(est_tokens(b.chars_before) for b in rep),
                "replayed_tokens_after": sum(est_tokens(b.chars_after) for b in rep),
                "token_basis": "chars/4 estimate", "skips": ctx.skips, "capped": ctx.capped,
                "rules": dict(Counter(ctx.rules).most_common(8))}))
    return new_body, ctx


def _num(usage: Any, k: str) -> Optional[int]:
    v = usage.get(k) if isinstance(usage, Mapping) else None
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def net_estimate(ctx: RewriteCtx, usage: Any, *, now: Optional[float] = None) -> Optional[dict]:
    """The net, cache-aware value of this call's rewrites, in fresh-input-token equivalents, from
    provider-reported usage. None when usage is missing. Also updates the per-conversation memory
    that the prefix-break check reads. Pure of the request path: it runs after the response."""
    inp, cr = _num(usage, "input_tokens"), _num(usage, "cache_read")
    c5, c1 = _num(usage, "cache_create_5m") or 0, _num(usage, "cache_create_1h") or 0
    if inp is None or cr is None or not isinstance(ctx.body, dict):
        return None
    now = time.time() if now is None else now
    prompt = inp + cr + c5 + c1
    msgs = ctx.body.get("messages") or []
    head = len(json.dumps({k: v for k, v in ctx.body.items() if k != "messages"},
                          separators=(",", ":"), ensure_ascii=False, default=str))
    cum, tot = [], head
    for m in msgs:
        tot += len(json.dumps(m, separators=(",", ":"), ensure_ascii=False, default=str))
        cum.append(tot)
    if not tot or prompt <= 0:
        return None
    tpc = prompt / float(tot)
    write_rate = WRITE_1H_RATE if c1 > c5 else WRITE_5M_RATE
    gain, regions = 0.0, Counter()
    for b in ctx.blocks:
        pos = cum[b.i] * tpc if 0 <= b.i < len(cum) else float(prompt)
        if pos <= cr + POS_SLACK:                  # a position is an estimate: half a token of slack
            rate, region = READ_RATE, "read"
        elif pos <= cr + c5 + c1 + POS_SLACK:
            rate, region = write_rate, "write"
        else:
            rate, region = FRESH_RATE, "fresh"
        gain += (b.chars_before - b.chars_after) * tpc * rate
        regions[region] += 1
    with _DEFAULT_LOCK:
        last = _DEFAULT["last"]
        prev = last.get(ctx.conv)
        last[ctx.conv] = (prompt, now)
        last.move_to_end(ctx.conv)
        while len(last) > LAST_MAX:
            last.popitem(last=False)
    broke, missing = False, 0
    if prev is not None and (now - prev[1]) <= CACHE_TTL_S and cr < 0.5 * prev[0]:
        broke, missing = True, max(0, prev[0] - cr)
    penalty = BREAK_PENALTY * missing if (broke and ctx.applied) else 0.0
    return {"gain": int(round(gain)), "penalty": int(round(penalty)), "net": int(round(gain - penalty)),
            "break_suspected": broke, "missing_read_tokens": missing, "regions": dict(regions),
            "prompt_tokens": prompt, "tokens_per_char": round(tpc, 4)}


def post_usage(ctx: Optional[RewriteCtx], usage: Any, *, sink: Any = None,
               now: Optional[float] = None) -> None:
    """Record provider-reported cache usage and the net estimate for a call this layer rewrote
    (`on`) or would have (`shadow`). In shadow the figure goes in `detail`, never as an avoided
    estimate: nothing was avoided."""
    if ctx is None or not ctx.blocks:
        return
    try:
        est = net_estimate(ctx, usage, now=now)
        if est is None:
            return
        observed = {"cache_read": _num(usage, "cache_read"), "cache_create_5m": _num(usage, "cache_create_5m"),
                    "cache_create_1h": _num(usage, "cache_create_1h"), "input_tokens": _num(usage, "input_tokens")}
        detail = {"version": VERSION, "marked": ctx.applied, **{k: est[k] for k in (
            "gain", "penalty", "break_suspected", "missing_read_tokens", "regions", "tokens_per_char")}}
        if ctx.applied:
            lk.emit(sink, lk.LayerEvent(
                LAYER, ctx.mode, "observe", True, session=ctx.session, reason="usage",
                observed=observed, est_tokens_avoided=est["net"], est_basis=EST_BASIS, detail=detail))
        else:
            detail["would_net_est"] = est["net"]
            lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "observe", False, session=ctx.session,
                                        reason="usage", observed=observed, detail=detail))
    except Exception:
        pass
