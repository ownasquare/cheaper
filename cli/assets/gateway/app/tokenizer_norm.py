"""Layer: tokenizer-aware text normalization (code-and-text set, layer 4), v1: whitespace only.

READ THIS FIRST: NOTHING HERE IS CLAIMED TO LOWER A PROVIDER'S TOKEN COUNT
--------------------------------------------------------------------------
The gateway ships no tokenizer (docs/infra-savings/2026-12-21-tokenizer-norm.md, section 1). The
only counts it can produce are `layer_kit.est_tokens` estimates (3.5 characters per token), and a
removed whitespace character is not worth 1/3.5 of a token to a BPE tokenizer, whose pre-tokenizer
treats a whitespace run as a piece of its own. So:

  * events carry characters, bytes and rule counts, plus an estimate whose basis is named
    (`est_chars_3.5`); no `layer_events` ledger row is written, so no tokens-saved figure exists;
  * `shadow` counts what the candidate rules WOULD remove and changes nothing;
  * `on` applies only rules the owner has approved for the exact tokenizer in use
    (`tokenizer_norm_approved.json`, which ships empty), after running `scripts/tokenizer_norm_measure.py`
    against the provider's own `count_tokens`. Until then `on` skips with `no_approved_rules`.

WHAT IT TOUCHES
---------------
Only the user's own prose: `role: "user"` messages, a bare string or `type: "text"` blocks. Never
`system`, `tools`, assistant turns, `tool_result`, images, or any text block that carries a harness
marker. Inside a block it leaves fenced code, indented code, tables, quotes, diffs, shell prompts,
JSON-looking lines, error lines, numbered listings, columnar lines, very long lines, inline code and
double-quoted strings byte for byte. A block that looks like code is skipped whole.

MEANING IS CHECKED, NOT ASSUMED
-------------------------------
Every applied rule is whitespace-only, and each changed block is checked against the invariant
    I1:  " ".join(before.split()) == " ".join(after.split())
and returned unchanged if the check fails. `space_before_punct` deletes a space, so I1 cannot vouch
for it; it is observe-only (counted in `shadow`, never applied, not even when an owner lists it).

PREFIX STABILITY
----------------
Provider caching is a prefix cache and the client re-sends its original history on every call.
`normalize` is a PURE function of (text, rules), applied to every user prose block on every call, so
the same history yields the same bytes and the cached prefix does not move between turns. The memo is
a speed-up only (keyed on a digest, bounded, in memory, never on disk). Turning the layer on or off, or
changing RULES_VERSION or the approved list, moves the prefix of a session in flight once.

NOT HERE: the `apply_more` stage (its own small change), a ledger row, a phrase-level rewrite (that is
`rewrite`), cache-breakpoint layout (that is `packing`).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional

import layer_kit as lk

LAYER = "tokenizer_norm"
RULES_VERSION = "tn1"                 # bump on purpose: it moves the cached prefix of live sessions
ON_FAMILIES = ("anthropic",)          # the only family that reaches `apply_more`; others are shadow only
EST_BASIS = "est_chars_3.5"           # layer_kit.est_tokens; an estimate, never a token count
MAX_BLOCK_CHARS = 200_000             # a longer block is a paste: skipped, and it bounds the work
MAX_LINE_CHARS = 1200                 # a longer line is a paste (minified code, a log): protected
CODE_MIN_LINES = 3                    # code-looking lines needed before a block is called code ...
CODE_MIN_FRACTION = 0.20              # ... and the share of its non-blank lines they must be
APPROVED_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tokenizer_norm_approved.json")
APPROVED_ENV = "CHEAPER_TOKENIZER_NORM_APPROVED"


# ----------------------------------------------------------------------------- the rules


@dataclass(frozen=True)
class Rule:
    name: str
    invariant: str            # "I1": whitespace-collapsed text is identical; "I2": whitespace-stripped is
    applies: bool             # False = observe-only: counted in shadow, never applied
    summary: str


RULES = (
    Rule("crlf", "I1", True, "CRLF line ends become LF"),
    Rule("nbsp", "I1", True, "non-ASCII horizontal spaces (NBSP, en/em, thin, narrow NBSP) become one ASCII space"),
    Rule("inline_ws", "I1", True, "a run of 2+ spaces or tabs, or a lone tab, inside a line becomes one space"),
    Rule("trailing_ws", "I1", True, "spaces and tabs at the end of a line are removed"),
    Rule("blank_lines", "I1", True, "2 or more consecutive blank lines become one"),
    Rule("edge_blank", "I1", True, "leading and trailing blank lines of the block are removed"),
    Rule("space_before_punct", "I2", False, "a space before , ; . ! ? (followed by whitespace or line end) is deleted"),
)
RULE_NAMES = tuple(r.name for r in RULES)
APPLICABLE = tuple(r.name for r in RULES if r.applies)
_BY_NAME = {r.name: r for r in RULES}

# What a family's shadow run counts. tiktoken's pre-tokenizer (tokenizer-norm doc, 1.1) gives a mechanism for
# the inline-run rule and none for the newline-bearing ones, so the openai family counts only those; every other
# family counts all seven and the evidence for each is "none".
CANDIDATES = {"openai": ("nbsp", "inline_ws", "space_before_punct")}
_MECHANISM = {("openai", "inline_ws"): "tiktoken pat_str: a run of k>=2 spaces before a word is its own pre-token",
              ("openai", "nbsp"): "tiktoken pat_str: U+00A0 is \\s; vocabulary effect unverified"}


def candidates(family: str) -> tuple:
    return CANDIDATES.get(family, RULE_NAMES)


def evidence(family: str, rule: str) -> str:
    """Why a rule is expected to help for a family: a mechanism read in a primary source, or "none"."""
    return _MECHANISM.get((family, rule), "none")


def canon(rules: Iterable[str]) -> tuple:
    """The rules as an ordered, de-duplicated tuple in pipeline order; unknown names are dropped."""
    want = set(rules)
    return tuple(n for n in RULE_NAMES if n in want)


_CLAUDE = re.compile(r"claude-(?:(?:opus|sonnet|haiku|fable|mythos)-)?(\d+)(?:-(\d{1,2})(?!\d))?")


def tokenizer_id(family: str, model: Any = "") -> str:
    """The tokenizer an approval is keyed on. Anthropic's docs say Claude 4.7 and later (and Mythos Preview) use
    a newer tokenizer that counts roughly 30 percent more tokens for the same text, so one vendor is two
    tokenizers. A model id this function cannot place is `anthropic:unknown`, which can never be approved."""
    if family != "anthropic":
        return str(family)
    m = str(model or "").lower()
    if "claude-mythos-preview" in m:
        return "anthropic:4.7+"
    hit = _CLAUDE.search(m)
    if not hit:
        return "anthropic:unknown"
    ver = (int(hit.group(1)), int(hit.group(2) or 0))
    return "anthropic:4.7+" if ver >= (4, 7) else "anthropic:pre-4.7"


# ------------------------------------------------------------------- what is left alone

_FENCE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")
_INDENT = re.compile(r"^(?: {4,}|\t)")
_DIFF_START = re.compile(r"^(?:diff --git |@@ |--- \S|\+\+\+ \S)")
_DIFF_CONT = re.compile(r"^(?:[ +\\-]|@@|diff |index )")
_PROTECT = re.compile("|".join((
    r"^\s*\|",                               # table row
    r"^\s*>",                                # quoted material
    r"^[+-]",                                # diff line, bullet, rule: left as written
    r"^\s*\$ ",                              # shell prompt
    r"^\s*[\[\]{}]",                         # JSON-looking
    r"^\s*\"[^\"]+\"\s*:",
    r"^\s*\d{1,6}(?:\t|\u2192|\|)",          # numbered listing (cat -n, 12|text)
)))
_ERRORISH = re.compile(
    r"^\s*(?:Traceback|File \".*\", line \d+|at \S+ ?\(|at \S+:\d+"
    r"|[A-Za-z_.]*(?:Error|Exception)\b[:(\[ ]|E[A-Z]{3,}: |\d+:\d+\s+error)")
_COLUMNAR = re.compile(r"\S {4,}\S.*\S {4,}\S")      # two wide gaps in one line: aligned columns, left as laid out
_SPAN = re.compile("`[^`\\n]+`|\u201c[^\u201d\\n]{0,300}\u201d|\"[^\"\\n]{0,300}\"")
_CODEISH = re.compile(
    r"[;{}]\s*$|\)\s*\{|=>"
    r"|^\s*(?:def|class|import|from|function|const|let|var|return|if|for|while|elif|else|try|except"
    r"|public|private|package|using|#include)\b[^.?!]*[:({;]"
    r"|^\s*[A-Za-z_][\w.\[\]]*\s*(?:[-+*/]?=)\s*\S")
# A text block that carries any of these is the harness's, not the user's.
_HARNESS = re.compile(
    r"<(?:/?system-reminder|command-(?:name|message|args)|local-command-\w+|user-prompt-submit-hook"
    r"|task-notification|bash-(?:input|stdout|stderr)|ide_\w+)\b"
    r"|This session is being continued from a previous conversation|\[Request interrupted by user")


def is_harness_text(text: str) -> bool:
    return bool(_HARNESS.search(text))


def _classify(lines: list) -> tuple:
    """(protected, fenced): per line, True when a rule must not touch it / when it is inside a fence."""
    n = len(lines)
    prot, fenced = [False] * n, [False] * n
    fence = None
    in_diff = False
    for i, ln in enumerate(lines):
        if fence is not None:
            prot[i] = fenced[i] = True
            m = _FENCE.match(ln)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] \
                    and ln.strip().strip(fence[0]) == "":
                fence = None
            continue
        m = _FENCE.match(ln)
        if m:
            prot[i] = fenced[i] = True
            fence = (m.group(1)[0], len(m.group(1)))
            in_diff = False
            continue
        if in_diff:
            if ln == "" or _DIFF_CONT.match(ln):
                prot[i] = True
                continue
            in_diff = False
        if _DIFF_START.match(ln):
            in_diff = prot[i] = True
            continue
        if not ln.strip():
            continue                                    # a blank line is not protected
        if (_INDENT.match(ln) or _PROTECT.match(ln) or _ERRORISH.match(ln) or len(ln) > MAX_LINE_CHARS
                or _COLUMNAR.search(ln) or "\x00" in ln):
            prot[i] = True
    return prot, fenced


def _looks_like_code(lines: list, fenced: list) -> bool:
    body = [ln for ln, f in zip(lines, fenced) if not f and ln.strip()]
    if len(body) < CODE_MIN_LINES:
        return False
    hits = sum(1 for ln in body if _CODEISH.search(ln))
    return hits >= CODE_MIN_LINES and hits / len(body) >= CODE_MIN_FRACTION


# ------------------------------------------------------------------------- the pipeline

_NBSP_CHARS = "\u00a0\u2002\u2003\u2004\u2005\u2006\u2008\u2009\u200a\u202f\u205f"
_NBSP_RE = re.compile("[" + _NBSP_CHARS + "]")
_INLINE = re.compile(r"[ \t]{2,}|\t")
_PUNCT = re.compile(r"(?<=\S) +(?=[,;.!?](?:\s|$))")
_UNHOLD = re.compile(r"\x00(\d+)\x00")
# A cheap superset of everything a rule could change. A block that matches none of these goes through
# `normalize` unchanged without being split into lines. The test suite pins fast path == full path.
_MAYBE = re.compile("|".join((
    r"\r", "[" + _NBSP_CHARS + "]", r"\t", r"[ \t]{2}", r"[ \t]$", r"\n[^\S\n]*\n[^\S\n]*\n",
    r"\A\s", r"\s\Z", r" [,;.!?](?=\s|$)")), re.M)


class _Skip(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _bump(st: dict, rule: str, changes: int, removed: int = 0) -> None:
    if changes:
        cur = st.setdefault(rule, [0, 0])
        cur[0] += changes
        cur[1] += removed


def _line(line: str, rules: frozenset, st: dict) -> str:
    """One unprotected, non-blank line. Spans (inline code, quoted strings) are held out and put back."""
    held: list = []

    def hold(m):
        held.append(m.group(0))
        return "\x00%d\x00" % (len(held) - 1)

    work = _SPAN.sub(hold, line) if ("`" in line or '"' in line or "\u201c" in line) else line
    k = 0
    while k < len(work) and work[k].isspace():
        k += 1
    lead, body = work[:k], work[k:]
    if "nbsp" in rules:
        lead, n = _NBSP_RE.subn(" ", lead)
        _bump(st, "nbsp", n)
        body, n = _NBSP_RE.subn(" ", body)
        _bump(st, "nbsp", n)
    if "inline_ws" in rules:
        new, n = _INLINE.subn(" ", body)
        _bump(st, "inline_ws", n, len(body) - len(new))
        body = new
    if "space_before_punct" in rules:
        new, n = _PUNCT.subn("", body)
        _bump(st, "space_before_punct", n, len(body) - len(new))
        body = new
    if "trailing_ws" in rules:
        new = body.rstrip(" \t")
        _bump(st, "trailing_ws", int(new != body), len(body) - len(new))
        body = new
    out = lead + body
    return _UNHOLD.sub(lambda m: held[int(m.group(1))], out) if held else out


def _run(text: str, rules: frozenset, st: dict) -> str:
    if "crlf" in rules and "\r\n" in text:
        n = text.count("\r\n")
        text = text.replace("\r\n", "\n")
        _bump(st, "crlf", n, n)
    lines = text.split("\n")
    prot, fenced = _classify(lines)
    if _looks_like_code(lines, fenced):
        raise _Skip("code_like")
    out: list = []
    out_prot: list = []
    blank_run = 0
    for ln, p in zip(lines, prot):
        if p:
            out.append(ln)
            out_prot.append(True)
            blank_run = 0
            continue
        if not ln.strip():
            if "trailing_ws" in rules and ln and not ln.strip(" \t"):
                _bump(st, "trailing_ws", 1, len(ln))
                ln = ""
            blank_run += 1
            if "blank_lines" in rules and blank_run > 1:
                _bump(st, "blank_lines", 1, len(ln) + 1)
                continue
            out.append(ln)
            out_prot.append(False)
            continue
        blank_run = 0
        out.append(_line(ln, rules, st))
        out_prot.append(False)
    if "edge_blank" in rules:
        while out and not out_prot[0] and not out[0].strip():
            _bump(st, "edge_blank", 1, len(out[0]) + 1)
            out.pop(0)
            out_prot.pop(0)
        while out and not out_prot[-1] and not out[-1].strip():
            _bump(st, "edge_blank", 1, len(out[-1]) + 1)
            out.pop()
            out_prot.pop()
    return "\n".join(out)


@dataclass
class NormResult:
    out: Any
    changed: bool
    skipped: str = ""                    # why the block was left alone ("" when it was processed)
    stats: dict = field(default_factory=dict)       # rule -> {"changes": n, "chars_removed": n}
    chars_removed: int = 0
    bytes_removed: int = 0


def normalize(text: Any, rules: Iterable[str] = APPLICABLE, *, _fast: bool = True) -> NormResult:
    """The pure function. Same (text, rules) in, same result out. Never raises; any problem returns the text
    unchanged with a `skipped` reason."""
    if not isinstance(text, str):
        return NormResult(text, False, "not_text")
    rset = frozenset(canon(rules))
    if not rset:
        return NormResult(text, False, "no_rules")
    if len(text) > MAX_BLOCK_CHARS:
        return NormResult(text, False, "too_long")
    if not text.strip():
        return NormResult(text, False, "blank")
    if "\x00" in text:
        return NormResult(text, False, "nul")
    if _fast and not _MAYBE.search(text):
        return NormResult(text, False, "")
    st: dict = {}
    try:
        out = _run(text, rset, st)
    except _Skip as sk:
        return NormResult(text, False, sk.reason)
    except Exception:
        return NormResult(text, False, "error")
    if out == text:
        return NormResult(text, False, "")
    if not out.strip():
        return NormResult(text, False, "emptied")
    if all(_BY_NAME[r].applies for r in rset):
        ok = " ".join(out.split()) == " ".join(text.split())          # I1
    else:
        ok = "".join(out.split()) == "".join(text.split())            # I2
    if not ok:
        return NormResult(text, False, "invariant_violation")
    return NormResult(
        out, True, "", {k: {"changes": v[0], "chars_removed": v[1]} for k, v in st.items()},
        len(text) - len(out), len(text.encode("utf-8", "replace")) - len(out.encode("utf-8", "replace")))


# --------------------------------------------------------------------------------- the memo


class Memo:
    """A speed-up, not a source of truth: results are recomputable. Keyed on (version, rules, digest of the text).
    A block with nothing to change keeps only its key. In memory only, bounded, thread-safe."""

    def __init__(self, max_entries: int = 4096, max_chars: int = 4_000_000) -> None:
        self.max_entries, self.max_chars = max_entries, max_chars
        self._d: OrderedDict = OrderedDict()
        self._chars = 0
        self._lock = threading.Lock()
        self.hits = self.misses = 0

    def get(self, key):
        with self._lock:
            v = self._d.get(key)
            if v is None:
                self.misses += 1
                return None
            self._d.move_to_end(key)
            self.hits += 1
            return v

    def put(self, key, value: NormResult) -> None:
        with self._lock:
            old = self._d.pop(key, None)
            if old is not None:
                self._chars -= len(old.out) if old.changed else 0
            self._d[key] = value
            self._chars += len(value.out) if value.changed else 0
            while self._d and (len(self._d) > self.max_entries or self._chars > self.max_chars):
                _, ev = self._d.popitem(last=False)
                self._chars -= len(ev.out) if ev.changed else 0

    def __len__(self) -> int:
        return len(self._d)


_DEFAULT_MEMO = Memo()


def normalize_cached(text: Any, rules: Iterable[str], memo: Optional[Memo] = None) -> NormResult:
    """`normalize` through the memo. A hit equals a recompute; the caller's `text` is returned for an unchanged block
    so no prompt text is stored for it."""
    memo = _DEFAULT_MEMO if memo is None else memo
    if not isinstance(text, str):
        return NormResult(text, False, "not_text")
    rules = canon(rules)
    key = (RULES_VERSION, rules, hashlib.blake2b(text.encode("utf-8", "replace"), digest_size=16).digest())
    hit = memo.get(key)
    if hit is not None:
        return hit if hit.changed else NormResult(text, False, hit.skipped, hit.stats)
    res = normalize(text, rules)
    memo.put(key, res if res.changed else NormResult("", False, res.skipped, res.stats))
    return res


# ---------------------------------------------------------------------------- the allowlist

_approved_cache: dict = {"key": None, "value": {}}
_TID = re.compile(r"^[a-z0-9_.+:-]{1,40}$")


def load_approved(path: Optional[str] = None, env: Optional[Mapping[str, str]] = None) -> dict:
    """{tokenizer_id: (rule, ...)} the owner approved after measuring. Never raises: any problem is `{}` (nothing
    approved). Only known applicable rules survive, `anthropic:unknown` is never approvable, and an observe-only
    rule listed by hand is dropped."""
    env = os.environ if env is None else env
    path = path or env.get(APPROVED_ENV) or APPROVED_FILE
    try:
        key = (path, os.stat(path).st_mtime_ns)
    except OSError:
        return {}
    if _approved_cache["key"] == key:
        return _approved_cache["value"]
    out: dict = {}
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        raw = doc.get("approved") if isinstance(doc, dict) and doc.get("version") == 1 else None
        if isinstance(raw, dict):
            for tid, names in raw.items():
                if isinstance(tid, str) and _TID.match(tid) and tid != "anthropic:unknown" \
                        and isinstance(names, list):
                    keep = canon(n for n in names if isinstance(n, str) and n in APPLICABLE)
                    if keep:
                        out[tid] = keep
    except Exception:
        out = {}
    _approved_cache["key"], _approved_cache["value"] = key, out
    return out


# ------------------------------------------------------------------------------- the stage


def _has_thinking_history(body: dict) -> bool:
    """Thinking requested, or any thinking block in the history. Anthropic's docs: a thinking block "can also be
    dropped after ... an edit to the history", and a dropped block is a cache miss from there on."""
    if lk.has_thinking(body):
        return True
    for m in body.get("messages") or ():
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") in ("thinking", "redacted_thinking"):
                    return True
    return False


def user_text_slots(body: dict):
    """(message index, block index or None, text) for each user prose slot. A block index of None means the
    message content is a bare string. Harness-written text blocks are not the user's words and are not yielded."""
    for i, m in enumerate(body.get("messages") or ()):
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        c = m.get("content")
        if isinstance(c, str):
            if not is_harness_text(c):
                yield i, None, c
        elif isinstance(c, list):
            for j, b in enumerate(c):
                if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str) \
                        and not is_harness_text(b["text"]):
                    yield i, j, b["text"]


@dataclass
class Plan:
    reason: str = "ok"                               # "ok" or the skip reason
    rules: tuple = ()
    tokenizer: str = ""
    edits: dict = field(default_factory=dict)       # message index -> {block index or None: new text}
    blocks: int = 0
    blocks_changed: int = 0
    skipped: dict = field(default_factory=dict)     # block-level skip reasons -> count
    chars: int = 0                                  # prose characters seen
    chars_removed: int = 0
    bytes_removed: int = 0
    per_rule: dict = field(default_factory=dict)


def plan_norm(body: Any, *, mode: str, family: str = "anthropic", model: Any = "",
              approved: Optional[Mapping[str, tuple]] = None, memo: Optional[Memo] = None) -> Plan:
    """What the layer would do to this request. Pure: reads `body`, builds new strings, changes nothing."""
    if not lk.is_anthropic_messages(body):
        return Plan("shape")
    tid = tokenizer_id(family, model or body.get("model"))
    if _has_thinking_history(body):
        return Plan("thinking", tokenizer=tid)
    cand = candidates(family)
    if mode == "on":
        if family not in ON_FAMILIES:
            return Plan("family", tokenizer=tid)
        appr = load_approved() if approved is None else approved
        rules = canon(r for r in appr.get(tid, ()) if r in APPLICABLE and r in cand)
        if not rules:
            return Plan("no_approved_rules", tokenizer=tid)
    else:
        rules = canon(cand)
    p = Plan("ok", rules, tid)
    for i, j, text in user_text_slots(body):
        p.blocks += 1
        p.chars += len(text)
        res = normalize_cached(text, rules, memo)
        if res.skipped:
            p.skipped[res.skipped] = p.skipped.get(res.skipped, 0) + 1
        if not res.changed:
            continue
        p.blocks_changed += 1
        p.chars_removed += res.chars_removed
        p.bytes_removed += res.bytes_removed
        for rule, s in res.stats.items():
            cur = p.per_rule.setdefault(rule, {"changes": 0, "chars_removed": 0})
            cur["changes"] += s["changes"]
            cur["chars_removed"] += s["chars_removed"]
        p.edits.setdefault(i, {})[j] = res.out
    if not p.blocks:
        p.reason = "no_text"
    return p


def apply_plan(body: dict, plan: Plan) -> dict:
    """A new body with the planned edits. Only the path to each changed message is copied; `system`, `tools`,
    every other message and every non-text block stay the same objects, so a provider cache prefix is untouched."""
    if not plan.edits:
        return body
    msgs = list(body["messages"])
    for i, blocks in plan.edits.items():
        msg = msgs[i]
        c = msg["content"]
        if isinstance(c, str):
            new_c: Any = blocks[None]
        else:
            new_c = list(c)
            for j, text in blocks.items():
                new_c[j] = {**c[j], "text": text}
        msgs[i] = {**msg, "content": new_c}
    out = dict(body)
    out["messages"] = msgs
    return out


@dataclass
class NormCtx:
    mode: str
    plan: Plan
    session: str
    applied: bool


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None, model: Any = "",
                approved: Optional[Mapping[str, tuple]] = None,
                memo: Optional[Memo] = None) -> tuple:
    """Returns (body, ctx). ctx is None when the layer is off: nothing was read, nothing recorded, one env lookup.
    `shadow` plans with every candidate rule and returns the caller's own body; `on` applies the approved rules.
    `model` is the model the request is routed to (its tokenizer decides the approval); the body's own model is
    the fallback."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    with lk.timed() as t:
        try:
            plan = plan_norm(body, mode=mode, family=provider, model=model, approved=approved, memo=memo)
            new_body = apply_plan(body, plan) if (mode == "on" and plan.reason == "ok") else body
        except Exception as exc:                  # a layer fault must never reach the request
            plan = Plan("error:" + type(exc).__name__)
            new_body = body
    applied = new_body is not body
    if applied:
        action = "apply"
    elif mode == "shadow" and plan.reason == "ok":
        action = "shadow"
    else:
        action = "skip:" + plan.reason
    est_before = lk.est_tokens(plan.chars) if plan.chars else 0
    est_after = lk.est_tokens(plan.chars - plan.chars_removed) if plan.chars else 0
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=plan.reason, overhead_ms=t.ms,
        detail={"tokenizer": plan.tokenizer, "rules": list(plan.rules), "blocks": plan.blocks,
                "blocks_changed": plan.blocks_changed, "block_skips": dict(plan.skipped),
                "chars": plan.chars, "chars_removed": plan.chars_removed,
                "bytes_removed": plan.bytes_removed, "per_rule": plan.per_rule,
                "est_tokens_before": est_before, "est_tokens_after": est_after,
                "est_basis": EST_BASIS, "est_is_not_a_token_count": True}))
    return new_body, NormCtx(mode, plan, session, applied)


def summarize(events: Iterable[Any]) -> dict:
    """Totals over this layer's events, for a reader of shadow data: blocks, characters, per-rule counts, and the
    skip reasons. Counts only. No tokens-saved figure exists to report (see the module header)."""
    out = {"events": 0, "shadow": 0, "apply": 0, "skips": {}, "blocks": 0, "blocks_changed": 0,
           "chars": 0, "chars_removed": 0, "bytes_removed": 0, "per_rule": {}}
    for e in events:
        if getattr(e, "layer", None) != LAYER:
            continue
        out["events"] += 1
        act = e.action
        if act.startswith("skip:"):
            out["skips"][act[5:]] = out["skips"].get(act[5:], 0) + 1
            continue
        if act in ("shadow", "apply"):
            out[act] += 1
        d = e.detail or {}
        for k in ("blocks", "blocks_changed", "chars", "chars_removed", "bytes_removed"):
            out[k] += int(d.get(k) or 0)
        for rule, s in (d.get("per_rule") or {}).items():
            cur = out["per_rule"].setdefault(rule, {"changes": 0, "chars_removed": 0})
            cur["changes"] += int(s.get("changes") or 0)
            cur["chars_removed"] += int(s.get("chars_removed") or 0)
    return out
