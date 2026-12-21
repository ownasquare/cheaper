"""Layer 5, v1: the deterministic pattern cache, MEMORY ONLY and SHADOW ONLY.

Design and the owner's decision: docs/infra-savings/2026-12-20-pattern-cache-privacy-design.md
(section "As decided and built"). Nothing here changes a request, writes a file, opens a socket,
calls a model or touches routing.

WHAT IT MEASURES
For each human turn it builds a SKELETON with a fixed rule set, then counts three things the ledger
cannot give: how often the same skeleton core recurs, how many tokens of a turn are removable filler,
and how much shorter the shortest filler seen for the same core was. A "core" is the turn with its
politeness and article filler taken out; a hit can differ from the turn ONLY in filler, so intent
words (negations, quantifiers, directions, the question mark) and every private detail are the same.

DETERMINISTIC
No model, no embedding, no learned weight. The same text gives the same skeleton in every process.
Hashes are blake2b over a per-process random salt (never builtin `hash()`).

PRIVACY, AS ENFORCED BY THE CODE
* An ALLOWLIST: a word survives only if it is in the shipped vocabulary below; every other word,
  and every path, id, number, quoted string, URL, code span and error line, becomes a placeholder.
  `strip()` returns only vocabulary words and placeholders, for any input.
* Slot values are never kept: the stripper returns their LENGTHS and the values leave scope.
* The table holds, per core, a salted hash, counts and public vocabulary words: no text of the user.
* Nothing is persisted: no file, no database, no export. It is lost when the gateway restarts.
* Counter keys are fixed names. A fault is counted by exception class and its message is dropped.
* The model, tier and effort of a turn are advisory counts, read only by `report()`.

SHAPE
`observe(body, ...)` returns `on_complete(usage)`, like the other layers. It is a pure library until a
separate wiring change calls it from `more_layers.apply_more`.
"""

from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import learning_store as ls
import task_class as tc

LAYER = "pattern"
MAX_CHARS = 2000            # cut before any regex runs (same cap as learning_store)
MAX_CORE = 64               # tokens kept in a core
MIN_CORE_WORDS = 1          # at least one vocabulary word besides placeholders
MIN_SAVE_TOKENS = 8         # a shorter variant must save at least this many estimated tokens ...
MIN_SAVE_FRACTION = 0.15    # ... and this fraction of the turn
MAX_ENTRIES = 2000          # cores held in memory (least recently seen evicted)
MAX_SEEN = 20000            # (conversation, turn) pairs remembered, so a turn counts once
MAX_CONVS = 16              # distinct conversation hashes kept per core
TTL_S = 7 * 86400
USABLE_CONVS = 5            # unvalidated defaults, see the design doc section 5
USABLE_RATE = 0.8
REASK_SIM = ls.DEFAULT_REASK_SIM

PLACEHOLDERS = ("<PATH>", "<ID>", "<ERR>", "<NUM>", "<STR>", "<CODE>", "<URL>", "<EMAIL>", "<W>")
QMARK = "?"

# --- the shipped vocabulary: the whole privacy guarantee ---------------------------------
# Three disjoint sets of lowercase ASCII words. Nothing else can appear in a skeleton.
# A word is added only by a reviewed code change. No proper noun, no domain term, no digit.

# Words that can flip or bind an intent. They stay in the core, so two turns that differ in one
# of them never share a core.
GUARD = frozenset("""
not no never only all any every each also without must should shall unless if else but except
to from into onto before after instead than versus vs while until between and or
in on of by at as over under above below using via about per for with
""".split())

# Politeness, hedges, articles and auxiliaries. Removed from the core; their characters are what
# a shorter variant could save.
FILLER = frozenset("""
a an the this that these those it its me my we our us you your please kindly just really
basically actually simply thanks thank hey hi hello okay ok so well now then there here
is are was were be been being am do does did have has had will would can could may might let lets
""".split())

# Verbs and generic nouns that carry the task. They stay in the core.
VERBS = frozenset("""
fix add remove delete create write rewrite refactor rename move update change implement explain
describe summarize review check test run debug find search list show print read open build install
deploy merge revert commit push pull make convert extract generate improve optimize simplify clean
format document compare calculate analyze investigate verify validate migrate replace split
combine sort translate handle support
""".split())
NOUNS = frozenset("""
test tests bug bugs error errors file files function functions method methods class classes code
script module package config setting settings variable type api endpoint request response result
output input log logs data database query table column row value name path directory folder repo
branch diff changes issue doc docs readme comment comments import loop condition case feature option
flag parameter argument return exception stack trace message string number list array object
dependency version command line failing failure broken slow missing unused duplicate new old
""".split())
VOCAB = GUARD | FILLER | VERBS | NOUNS

# Multi-word filler, removed before tokenizing. Fixed, lowercase, reviewed.
FILLER_PHRASES = tuple(re.compile(p) for p in (
    r"\b(?:could|can|would|will) you(?: please)?\b",
    r"\bi (?:would like|need|want) you to\b",
    r"\b(?:take|have) a (?:quick )?look at\b",
    r"\bgo ahead and\b",
    r"\bwhen you (?:get|have) a chance\b",
    r"\bif you (?:can|could)\b",
    r"\bplease\b",
))

# --- the stripper ------------------------------------------------------------------------
# Applied to the LOWER-CASED text, so the upper-case placeholders below can only be ours.
_MASKS = (
    (re.compile(r"```.*?```", re.S), " <CODE> "),
    (re.compile(r"`[^`\n]{1,200}`"), " <CODE> "),
    (re.compile(r"\"[^\"\n]{1,200}\"|(?<![a-z])'[^'\n]{1,200}'(?![a-z])"), " <STR> "),
    (re.compile(r"\bhttps?://\S+"), " <URL> "),
    (re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"), " <EMAIL> "),
    (re.compile(r"\b[a-z_.]*(?:error|exception)\s*:[^\n]{0,200}"), " <ERR> "),
    (re.compile(r"(?:~|\.{1,2})?[\w.\-]*(?:[/\\][\w.\-~]+)+/?|\b[\w\-]+\.[a-z]{1,6}\b"), " <PATH> "),
    (re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b|\b[0-9a-f]{8,}\b"
                r"|\b(?:\d{1,3}\.){3}\d{1,3}\b|\b[a-z0-9_\-]{20,}\b"), " <ID> "),
    (re.compile(r"\b\d[\d,._]*\b"), " <NUM> "),
)
_TOKEN = re.compile(r"<[A-Z]+>|[a-z]+(?:'[a-z]+)*|\?")
_CLITIC = frozenset(("s", "re", "ll", "d", "ve", "m"))


@dataclass(frozen=True)
class Skel:
    core: tuple          # vocabulary words and placeholders, filler left out
    tokens: tuple        # the same with the filler words in place (all public vocabulary)
    total_chars: int     # length of the capped, normalised text
    filler_chars: int    # characters of filler removed from it
    vocab_chars: int     # characters of core vocabulary words
    slot_chars: int      # everything else: the private details, by LENGTH only


def strip(text: Any) -> Optional[Skel]:
    """The skeleton of one human turn, or None when nothing structural is left. Pure, deterministic,
    never raises, and its output holds only VOCAB words, PLACEHOLDERS and the question mark."""
    try:
        if not isinstance(text, str):
            return None
        t = " ".join(text[:MAX_CHARS].lower().split())        # cap BEFORE any regex runs
        if not t:
            return None
        total = len(t)
        for rx, ph in _MASKS:
            t = rx.sub(ph, t)
        filler = 0
        for rx in FILLER_PHRASES:
            for m in rx.finditer(t):
                filler += len(m.group(0)) + 1
            t = rx.sub(" ", t)
        core, toks, vocab = [], [], 0
        for w in _TOKEN.findall(t):
            if w[0] == "<" or w == QMARK:
                core.append(w)
                toks.append(w)
                continue
            if "'" in w:
                base, _, suf = w.partition("'")
                if suf == "t" and base.endswith("n"):
                    w = "not"
                elif suf in _CLITIC:
                    w = base
            if w in FILLER:
                filler += len(w) + 1
                toks.append(w)
            elif w in GUARD or w in VERBS or w in NOUNS:
                vocab += len(w) + 1
                core.append(w)
                toks.append(w)
            else:
                core.append("<W>")
                toks.append("<W>")
        if len(core) > MAX_CORE:
            core = core[:MAX_CORE]
        if len(core) < 2 or not any(c in VOCAB for c in core):
            return None
        filler = min(filler, total)
        vocab = min(vocab, total - filler)
        return Skel(tuple(core), tuple(toks), total, filler, vocab, total - filler - vocab)
    except Exception:
        return None


# --- human turns -------------------------------------------------------------------------
_HARNESS = ("<system-reminder", "<command-name", "<command-message", "<command-args",
            "<local-command", "<user-prompt-submit-hook", "<ide_", "caveat: the messages below")
_TEXT_TYPES = (None, "text", "input_text")


def _typed_text(content: Any) -> str:
    """The words a person typed in one user message: its text blocks, minus any block the harness
    wrote (reminders, command wrappers, hook output). Tool results contribute nothing."""
    parts = []
    blocks = [content] if isinstance(content, str) else content if isinstance(content, list) else []
    for b in blocks:
        t = b if isinstance(b, str) else (b.get("text") if isinstance(b, dict)
                                          and b.get("type") in _TEXT_TYPES else None)
        if isinstance(t, str) and t.strip():
            head = t[:200].lower()
            if not any(mk in head for mk in _HARNESS):
                parts.append(t)
    return "\n".join(parts)


def human_turns(body: Any) -> list:
    """`[[index, text, tool_errors_after_it], ...]` for every human turn of a Messages body."""
    msgs = body.get("messages") if isinstance(body, dict) else None
    if not isinstance(msgs, list):
        return []
    turns: list = []
    for m in msgs:
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        c = m.get("content")
        txt = _typed_text(c)
        if txt:
            turns.append([len(turns), txt, 0])
        elif turns and isinstance(c, list):
            turns[-1][2] += sum(1 for b in c if isinstance(b, dict)
                                and b.get("type") == "tool_result" and b.get("is_error"))
    return turns


def _tok(chars: int) -> int:
    """Estimated tokens from characters (3.5 per token, floored): an ESTIMATE, never a provider
    count. Floored so the removable-filler figure is not inflated by a rounding up."""
    return int(max(0, chars) / 3.5)


_LABELS = frozenset("haiku sonnet opus passthrough low medium high xhigh max minimal none default".split())
_MODEL = re.compile(r"^(?:claude|gpt|gemini|kimi|qwen|deepseek|mistral|grok|muse|llama)[a-z0-9._\-]{0,40}$")
_ERR_CLASSES = ("TypeError", "ValueError", "KeyError", "AttributeError", "IndexError", "RuntimeError",
                "RecursionError", "MemoryError", "OSError", "UnicodeError", "AssertionError")


def _safe_label(v: Any) -> str:
    """A model, tier or effort label for the advisory counts: a short lowercase token or 'other'.
    The model string comes from the request, so it is never trusted to be free of text."""
    s = v.strip().lower() if isinstance(v, str) else ""
    return s if s in _LABELS or _MODEL.match(s) else "other"


class _Counters:
    """Fixed-name counters. A name is chosen by this module, never built from request text."""

    def __init__(self) -> None:
        self._d: dict = {}
        self._lock = threading.Lock()

    def bump(self, name: str, n: int = 1) -> None:
        with self._lock:
            self._d[name] = self._d.get(name, 0) + int(n)

    def snapshot(self) -> dict:
        with self._lock:
            return dict(sorted(self._d.items()))

# --- the in-memory table -----------------------------------------------------------------
class _Entry:
    """What is kept per core: counts and a number. No text, no hash of text beyond the table key."""
    __slots__ = ("n", "min_filler", "convs", "moved_convs", "moved", "reasked", "failed",
                 "adv_tier", "adv_effort", "last")

    def __init__(self, now: float, filler: int) -> None:
        self.n, self.min_filler, self.last = 0, filler, now
        self.convs: set = set()
        self.moved_convs: set = set()
        self.moved = self.reasked = self.failed = 0
        self.adv_tier: dict = {}       # ADVISORY: written here, read only by report()
        self.adv_effort: dict = {}


class PatternTable:
    def __init__(self, salt: Optional[bytes] = None) -> None:
        self._salt = salt if salt is not None else os.urandom(16)      # per process, never stored
        self._lock = threading.Lock()
        self.entries: "OrderedDict[str, _Entry]" = OrderedDict()
        self.seen: "OrderedDict[tuple, list]" = OrderedDict()           # (conv, idx) -> state
        self.counters = _Counters()
        self.hits: deque = deque(maxlen=256)                            # (seq, kind, tokens) only
        self.latency_ms: deque = deque(maxlen=256)
        self._seq = 0

    def _h(self, *parts: str, size: int = 16) -> str:
        m = hashlib.blake2b(self._salt, digest_size=size)
        for p in parts:
            m.update(b"\x1f" + p.encode("utf-8", "replace"))
        return m.hexdigest()

    def conv_key(self, turns: list, session: str) -> str:
        return self._h("conv", str(session or ""), turns[0][1][:MAX_CHARS], size=4)

    def _entry(self, ch: str, filler: int, now: float) -> tuple:
        e = self.entries.get(ch)
        if e is not None and now - e.last > TTL_S:
            del self.entries[ch]
            e = None
        fresh = e is None
        if fresh:
            e = self.entries[ch] = _Entry(now, filler)
            while len(self.entries) > MAX_ENTRIES:
                self.entries.popitem(last=False)
        self.entries.move_to_end(ch)
        e.last = now
        return e, fresh

    def _hit(self, kind: str, tokens: int) -> None:
        self._seq += 1
        self.hits.append((self._seq, kind, int(tokens)))

    def note(self, sk: Skel, conv: str, state_key: tuple, adv: tuple, now: float, cls: str) -> None:
        """Count one newly seen human turn. The caller holds the lock."""
        c = self.counters
        ch = self._h("core", "\x1e".join(sk.core))
        e, fresh = self._entry(ch, sk.filler_chars, now)
        c.bump("turns_stripped")
        c.bump("class." + (cls if cls in tc.CLASSES else "default"))
        c.bump("tok_total", _tok(sk.total_chars))
        c.bump("tok_filler", _tok(sk.filler_chars))
        c.bump("tok_slots", _tok(sk.slot_chars))
        floor = max(MIN_SAVE_TOKENS, MIN_SAVE_FRACTION * _tok(sk.total_chars))
        zero = _tok(sk.filler_chars)
        if zero >= floor:
            c.bump("zero_filler_turns")
            c.bump("tok_save_zero_filler", zero)
            self._hit("zero_filler", zero)
        if fresh:
            c.bump("core_new")
        else:
            c.bump("core_repeat")
            if conv not in e.convs:
                c.bump("core_repeat_cross_conv")
            save = zero - _tok(e.min_filler)
            if save >= floor:
                c.bump("repeat_shorter_known")
                c.bump("tok_save_known", save)
                self._hit("known_shorter", save)
            else:
                c.bump("repeat_not_shorter")
        e.n += 1
        if len(e.convs) < MAX_CONVS:
            e.convs.add(conv)
        e.min_filler = min(e.min_filler, sk.filler_chars)
        t, f = _safe_label(adv[0]), _safe_label(adv[1])
        e.adv_tier[t] = e.adv_tier.get(t, 0) + 1
        e.adv_effort[f] = e.adv_effort.get(f, 0) + 1
        self.seen[state_key] = [ch, ls.sketch(" ".join(sk.core)), False, False]

    def _decide(self, prev_key: tuple, errs: int, cur_sketch: bytes, conv: str) -> None:
        """Label the PREVIOUS turn once the next one arrives. Silence is never a success."""
        st = self.seen.get(prev_key)
        if st is None or st[2]:
            return
        st[2] = True
        sim = ls.similarity(st[1], cur_sketch)
        if errs > 0 or st[3]:
            name = "failed"
        elif sim is not None and sim >= REASK_SIM:
            name = "reasked"
        else:
            name = "moved_on"
        self.counters.bump("outcome." + name)
        e = self.entries.get(st[0])
        if e is None:
            return
        if name == "failed":
            e.failed += 1
        elif name == "reasked":
            e.reasked += 1
        else:
            e.moved += 1
            if len(e.moved_convs) < MAX_CONVS:
                e.moved_convs.add(conv)

    def observe_body(self, body: Any, session: str, adv: tuple, now: float) -> Optional[tuple]:
        """Count the last two human turns of this request that were not counted before.
        Returns the (conversation, index) key of the current turn, or None when there is none."""
        turns = human_turns(body)
        if not turns:
            self.counters.bump("skip.no_turns")
            return None
        conv = self.conv_key(turns, session)
        cur = len(turns) - 1
        with self._lock:
            for idx in (cur - 1, cur):
                key = (conv, idx)
                if idx < 0 or key in self.seen:
                    continue
                self.counters.bump("turns_seen")
                sk = strip(turns[idx][1])
                if sk is None:
                    self.counters.bump("turns_short")
                    self.seen[key] = None
                    continue
                self.note(sk, conv, key, adv, now, tc.classify_text(turns[idx][1]).name)
                if idx > 0:
                    self._decide((conv, idx - 1), turns[idx - 1][2], self.seen[key][1], conv)
            while len(self.seen) > MAX_SEEN:
                self.seen.popitem(last=False)
        return (conv, cur)

    def note_status(self, key: tuple, usage: Any) -> None:
        s = usage.get("status") if isinstance(usage, Mapping) else None
        if isinstance(s, int) and not isinstance(s, bool) and not 200 <= s < 300:
            with self._lock:
                st = self.seen.get(key)
                if st is not None:
                    st[3] = True
            self.counters.bump("status.non2xx")

    def fault(self, exc: BaseException) -> None:
        """Count a fault by exception CLASS. The message can hold request text, so it is dropped."""
        n = type(exc).__name__
        self.counters.bump("error." + (n if n in _ERR_CLASSES else "other"))

    def reset(self) -> None:
        with self._lock:
            self.entries.clear()
            self.seen.clear()
            self.hits.clear()
            self.latency_ms.clear()
            self.counters = _Counters()


# --- the request-path entry point and the readers -----------------------------------------
LITERAL_HEADER = "x-cheaper-literal"
_TABLE = PatternTable()


def _noop(_usage: Any = None) -> None:
    return None


def _literal(headers: Any) -> bool:
    v = lk.header(headers, LITERAL_HEADER)
    return v is not None and v.strip().lower() not in ("0", "false", "no", "off")


def observe(body: Any, *, session: str = "", family: str = "anthropic", model: str = "",
            tier: Optional[str] = None, effort: Optional[str] = None, req_headers: Any = None,
            env: Optional[Mapping[str, str]] = None, table: Optional[PatternTable] = None,
            now: Optional[float] = None) -> Callable[[Any], None]:
    """Count this request's new human turns and return `on_complete(usage)`.

    It never changes `body` or any header and returns only a callback. `off` (the default) does
    nothing at all. `shadow` counts. `on` is CLAMPED to `shadow` in v1 and counted as `on_clamped`.
    `x-cheaper-literal` skips the layer. Never raises."""
    tb = table if table is not None else _TABLE
    try:
        mode = lk.layer_mode(LAYER, req_headers, env)
        if mode == "off":
            return _noop
        if family != "anthropic" or not isinstance(body, dict):
            tb.counters.bump("skip.family")
            return _noop
        if _literal(req_headers):
            tb.counters.bump("skip.literal")
            return _noop
        if mode == "on":
            tb.counters.bump("on_clamped")
        with lk.timed() as t:
            key = tb.observe_body(body, session, (tier or model, effort),
                                  now if now is not None else time.time())
        tb.latency_ms.append(t.ms)
        tb.counters.bump("requests")
        if key is None:
            return _noop

        def _done(usage: Any = None) -> None:
            try:
                tb.note_status(key, usage)
            except Exception as exc:
                tb.fault(exc)
        return _done
    except Exception as exc:
        tb.fault(exc)
        return _noop


def _usable(e: _Entry) -> bool:
    done = e.moved + e.reasked + e.failed
    return len(e.moved_convs) >= USABLE_CONVS and done > 0 and e.moved / done >= USABLE_RATE


def summary(table: Optional[PatternTable] = None) -> dict:
    """Counters plus derived ratios. Numbers only; no key, hash or text."""
    tb = table if table is not None else _TABLE
    c = tb.counters.snapshot()
    with tb._lock:
        usable = sum(1 for e in tb.entries.values() if _usable(e))
        n_entries, n_seen = len(tb.entries), len(tb.seen)
    turns = c.get("turns_stripped", 0)

    def ratio(a: str, b: str) -> Optional[float]:
        return round(c.get(a, 0) / c[b], 4) if c.get(b) else None
    return {
        "counters": c, "entries": n_entries, "turns_remembered": n_seen, "usable_cores": usable,
        "filler_fraction_of_typed_tokens": ratio("tok_filler", "tok_total"),
        "zero_filler_saving_tokens_per_turn": round(c.get("tok_save_zero_filler", 0) / turns, 3) if turns else None,
        "known_shorter_saving_tokens_per_turn": round(c.get("tok_save_known", 0) / turns, 3) if turns else None,
        "latency_ms_p95": lk.p95(list(tb.latency_ms)),
        "basis": "estimated tokens = characters / 3.5, floored; shadow only; nothing was sent or saved",
        "persisted": False,
    }


def report(table: Optional[PatternTable] = None, top: int = 50) -> list:
    """Per-core counts for a human reader: how often seen, how it ended, the advisory model and
    effort counts. No key, no hash, no text. This is the ONLY reader of the advisory counts."""
    tb = table if table is not None else _TABLE
    with tb._lock:
        rows = [{"seen": e.n, "conversations": len(e.convs), "moved_on": e.moved, "reasked": e.reasked,
                 "failed": e.failed, "usable": _usable(e), "advisory_tier": dict(e.adv_tier),
                 "advisory_effort": dict(e.adv_effort)} for e in tb.entries.values()]
    return sorted(rows, key=lambda r: -r["seen"])[:top]
