"""`depth_limit`: an adaptive ceiling on tool-call depth, as a pure decision library.

WHAT IT DECIDES, AND WHO CAN READ IT
------------------------------------
The agent loop and the tool execution live in the CLIENT. The gateway sees one request at a time:
the history so far, ending in the results of the tools the client just ran. So at request N the
gateway cannot stop a tool; the call the model made has already run. Two things follow, and
the doc (docs/infra-savings/2026-12-21-layers-c-depth-limit.md) spells them out:

  * "Advisory to the tool-execution path" has NO reader in this repository today. This module
    computes the advice (an `Advice`: depth, a ceiling, a reason) and a verdict on a given
    additional call (`Advice.assess`). Nothing consumes either. In every mode the request body
    is returned UNCHANGED, the very same object, because acting on a request is a handler seam
    (board hard rule 1) and because removing `tools` or setting `tool_choice` moves the cached
    prefix (the provider's own table: editing tool definitions invalidates the whole cache and
    changing `tool_choice` invalidates the message cache).
  * What `shadow` does instead is MEASURE the advice. At request N the last round (call k and its
    result) is already in the history, so the module recomputes what it would have advised
    before call k, from rounds 1..k-1 and the words sent with call k only, and then looks at what
    call k actually returned. That is a retrospective precision count: "would have rejected, and
    the result really was stale" against "would have rejected, and it was new".

`on` is reserved for a future reader and behaves exactly like `shadow` (counted as
`depth_limit.on_is_shadow`). It never claims a saving: no ledger row is written, because a row
with tokens_avoided > 0 is valued in dollars by `Metrics.record_layer_event` and a shadow figure
would then read as a real one. The would-be figure travels in `LayerEvent.detail`, with the
token class and the model, so a reader can value it with the catalog.

THE DEFINITIONS (each is a heuristic, none is validated on real tool results)
-----------------------------------------------------------------------------
turn      the messages from the last HUMAN user message: a user message with no `tool_result`.
          Client compaction restarts it, so depth is a LOWER BOUND.
round     one assistant message with at least one `tool_use` plus the user message that carries
          the `tool_result` blocks. Parallel calls are one round. `role: "system"` messages
          inside the turn are transparent.
depth     the number of complete rounds in the turn.
novelty   per round, the share of the result's distinct non-trivial lines (12+ characters, with
          whitespace collapsed) not seen in an earlier round of the turn. An empty result is 0.
          Hashes only; nothing derived from text is returned or stored.
progress  0.6 * completion + 0.4 * stall, in whole percents, where completion is the number of
          completion signals (phrases in the latest assistant words, or a todo list that is all
          completed) capped at 2 and halved, and stall is one minus the mean novelty of the last
          two rounds. It is capped at 25% while anything is open: a tool error in the last round,
          an open-item phrase, or a todo item that is not completed.
slack     floor(SLACK[class] * (100 - progress) / 100) more rounds beyond the current depth.
limit     max(FLOOR[class], depth + slack), so the ceiling never drops below the minimum viable
          depth for the task class. No signal at all means no limit (`limit=None`).
low value an additional call is low-value only when ALL hold: every tool in it is on the
          read-only allowlist, the ceiling is already reached (depth + 1 > limit), and nothing is
          open. A mutating or unknown tool is never judged: it may be the fix.

The task class comes from `task_class.classify_text` over the HUMAN message that opened the turn,
not from `task_class.classify(body)`: deep in a loop the last user message is a `tool_result`
message and `classify` would read its (empty) text and return `default` every time. `default`
keeps the code floor, the conservative choice.

OVERRIDES
---------
`x-cheaper-layers-off: depth_limit` (the kill switch every layer has) and `x-router-bypass` (the
gateway forwards the raw body before any layer runs) already switch the layer off for a request.
The one new flag, `x-cheaper-depth-limit: <N>`, RAISES the floor to N rounds (1 to 200); it can
never lower a ceiling, so it cannot make a request worse. A malformed value is ignored and
counted. The header is read from the caller's request headers: `_fwd_headers` strips it before the
upstream call.

NEVER RAISES, NO TEXT STORED
----------------------------
Any fault returns "no advice" and bumps `depth_limit.error`. Work is bounded (last 200 rounds,
60,000 characters and 2,000 lines per round). Events and counters hold counts, class names,
reasons, sizes and ratios, never a line, a phrase or a hash.
"""

from __future__ import annotations

import hashlib
import re
from collections import deque
from dataclasses import dataclass
from typing import Any, Mapping, Optional

import layer_kit as lk
import layers
import task_class as tc

LAYER = "depth_limit"
OVERRIDE_HEADER = "x-cheaper-depth-limit"
OVERRIDE_MIN, OVERRIDE_MAX = 1, 200

# Minimum viable depth, and how many further rounds a task with no progress may still take.
FLOOR = {tc.CODE_FIX: 8, tc.CODE_GEN: 8, tc.REVIEW: 4, tc.SUMMARIZE: 3, tc.EXPLAIN: 3, tc.DEFAULT: 8}
SLACK = {tc.CODE_FIX: 10, tc.CODE_GEN: 10, tc.REVIEW: 6, tc.SUMMARIZE: 4, tc.EXPLAIN: 4, tc.DEFAULT: 10}

# The only tools a verdict may call low-value: local, read-only inspection.
READ_ONLY_TOOLS = frozenset({"Read", "Grep", "Glob", "LS", "NotebookRead"})
TODO_TOOL = "TodoWrite"

MIN_ROUNDS = 2            # fewer rounds than this and there is nothing to judge
STALL_WINDOW = 2          # rounds whose novelty makes up the stall signal
NOVEL_LOW = 0.2           # a round below this is "stale" when scoring a verdict afterwards
OPEN_CAP = 25             # progress ceiling, in percent, while anything is open
MAX_ROUNDS = 200
MAX_RESULT_CHARS = 60_000
MAX_LINES = 2_000
MAX_SEEN = 100_000
MIN_LINE = 12
TEXT_HEAD, TEXT_TAIL = 2_000, 2_000
CHARS_PER_TOKEN_LOW = 4   # a LOW tokens-per-character ratio makes a would-be figure conservative
BASIS = "shadow_result_chars_div4"
TOKEN_CLASS = "in_tok"

COUNTERS = layers.Counters()
_LATENCY_MS: deque = deque(maxlen=512)

_DONE = tuple(re.compile(p, re.I) for p in (
    r"\b(?:all|every)\s+(?:\w+\s+){0,3}(?:tests?|checks?|specs?)\s+(?:\w+\s+){0,2}(?:pass(?:ed|es|ing)?|green)\b",
    r"\b(?:is|are)\s+(?:now\s+)?(?:complete|completed|done|finished|fixed|resolved)\b",
    r"\bsuccessfully\s+(?:completed|implemented|fixed|updated|created|added)\b",
    r"\bnothing\s+(?:left|else|more)\s+to\b|\bno\s+(?:further|more|remaining)\s+(?:changes|work|issues|tasks)\b",
    r"\bthat(?:'s|\s+is)\s+(?:everything|all)\b",
    r"\bready\s+(?:for|to)\s+(?:review|merge|ship|commit|use)\b",
))
_OPEN = tuple(re.compile(p, re.I) for p in (
    r"\b(?:still|yet)\s+(?:need|needs|have|has)\s+to\b",
    r"\bnext,?\s+(?:i(?:'ll|\s+will)|step|up)\b",
    r"\bTODO\b",
    r"\b(?:not|isn't|aren't|wasn't|haven't)\s+(?:yet\s+)?(?:working|passing|fixed|done|finished|implemented)\b",
    r"\bfailing\s+tests?\b|\btests?\s+(?:are\s+|is\s+)?(?:still\s+)?fail(?:ing|ed)\b",
))
_NEGATION = re.compile(r"(?:\bnot|n't|\bnever)\W*$", re.I)


# ----------------------------------------------------------------------------- data


@dataclass(frozen=True)
class Verdict:
    low_value: bool
    reason: str


@dataclass(frozen=True)
class Advice:
    """What the layer would advise for the NEXT tool call. Counts and reasons only."""
    limit: Optional[int]           # None: no signal, no ceiling
    depth: int
    calls: int
    task_class: str
    floor: int
    slack: Optional[int]
    progress: Optional[int]        # percent, None when there was no signal
    reason: str
    open_items: Optional[int] = None
    completion_signals: int = 0
    open_phrases: int = 0
    stall: Optional[int] = None    # percent, None below two rounds with a known result
    blocked: bool = False
    override: Optional[int] = None

    def assess(self, names) -> Verdict:
        """Is an additional call to these tools low-value under this advice?"""
        names = tuple(names or ())
        if not names:
            return Verdict(False, "no_call")
        if any(n not in READ_ONLY_TOOLS for n in names):
            return Verdict(False, "not_read_only")
        if self.limit is None:
            return Verdict(False, "no_advice")
        if self.blocked:
            return Verdict(False, "open_items")
        if self.depth + 1 <= self.limit:
            return Verdict(False, "within_limit")
        return Verdict(True, "over_limit_read_only")

    def detail(self) -> dict:
        return {"depth": self.depth, "calls": self.calls, "task_class": self.task_class,
                "floor": self.floor, "limit": self.limit, "slack": self.slack,
                "progress_pct": self.progress, "stall_pct": self.stall,
                "completion_signals": self.completion_signals, "open_phrases": self.open_phrases,
                "open_items": self.open_items, "blocked": self.blocked, "reason": self.reason,
                "override": self.override}


@dataclass(frozen=True)
class Round:
    names: tuple
    result_chars: int
    novelty: Optional[float]       # share of new lines; None when the result had no text at all
    errors: int
    done: int                      # completion phrases in the words sent with the calls
    open: int                      # open-item phrases in the same words
    todo_open: Optional[int]       # not-completed items if this round wrote a todo list


@dataclass(frozen=True)
class Turn:
    start_text: str
    rounds: tuple
    truncated: bool = False

    @property
    def calls(self) -> int:
        return sum(len(r.names) for r in self.rounds)


@dataclass(frozen=True)
class Retro:
    """The advice as it stood BEFORE the last round, judged against what that round returned."""
    before: Advice
    verdict: Verdict
    outcome: str                   # stale | novel | unknown
    result_chars: int
    names: tuple


# ------------------------------------------------------------------------- parsing


def _blocks(content: Any) -> list:
    if isinstance(content, list):
        return [b for b in content if isinstance(b, dict)]
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return []


def _has_tool_result(msg: Any) -> bool:
    return isinstance(msg, dict) and any(b.get("type") == "tool_result" for b in _blocks(msg.get("content")))


def _result_text(block: dict) -> tuple:
    """(text, has_media). An image or document in a result is content this module cannot read."""
    c = block.get("content")
    if isinstance(c, str):
        return c, False
    if isinstance(c, list):
        text = "\n".join(b["text"] for b in c
                         if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))
        media = any(isinstance(b, dict) and b.get("type") not in (None, "text") for b in c)
        return text, media
    return "", False


def _h(s: str) -> bytes:
    return hashlib.blake2b(s.encode("utf-8", "replace"), digest_size=8).digest()


def _novelty(texts: list, seen_lines: set, seen_whole: set) -> Optional[float]:
    hashes = []
    for t in texts:
        for ln in t[:MAX_RESULT_CHARS].splitlines()[:MAX_LINES]:
            s = " ".join(ln.split())
            if len(s) >= MIN_LINE:
                hashes.append(_h(s))
    if hashes:
        uniq = set(hashes)
        nov = len(uniq - seen_lines) / len(uniq)
        if len(seen_lines) < MAX_SEEN:
            seen_lines |= uniq
        return nov
    joined = "\n".join(texts).strip()
    if not joined:
        return 0.0                  # an empty result adds nothing new
    whole = _h(joined[:MAX_RESULT_CHARS])
    nov = 0.0 if whole in seen_whole else 1.0
    seen_whole.add(whole)
    return nov


def _signals(text: str) -> tuple:
    """(completion phrases, open-item phrases) in the words an assistant sent with its calls."""
    if len(text) > TEXT_HEAD + TEXT_TAIL:
        text = text[:TEXT_HEAD] + "\n" + text[-TEXT_TAIL:]
    done = 0
    for rgx in _DONE:
        m = rgx.search(text)
        if m and not _NEGATION.search(text[max(0, m.start() - 12):m.start()]):
            done += 1
    return done, sum(1 for rgx in _OPEN if rgx.search(text))


def _round(assistant: dict, user: dict, seen_lines: set, seen_whole: set) -> Optional[Round]:
    names, words, todo_open = [], [], None
    for b in _blocks(assistant.get("content")):
        t = b.get("type")
        if t == "tool_use" and isinstance(b.get("name"), str):
            names.append(b["name"])
            if b["name"] == TODO_TOOL and isinstance(b.get("input"), dict):
                items = b["input"].get("todos")
                if isinstance(items, list) and items:
                    todo_open = sum(1 for i in items if not (isinstance(i, dict) and i.get("status") == "completed"))
        elif t == "text" and isinstance(b.get("text"), str):
            words.append(b["text"])
    if not names:
        return None
    texts, errors, chars, media = [], 0, 0, False
    for b in _blocks(user.get("content")):
        if b.get("type") == "tool_result":
            txt, has_media = _result_text(b)
            texts.append(txt)
            chars += len(txt)
            media = media or has_media
            errors += 1 if b.get("is_error") is True else 0
    done, opn = _signals("\n".join(words))
    # A result that is only an image or a document has no readable text: its novelty is unknown,
    # not zero, so it neither raises nor lowers the stall signal.
    nov = None if media and not "".join(texts).strip() else _novelty(texts, seen_lines, seen_whole)
    return Round(tuple(names), chars, nov, errors, done, opn, todo_open)


def read_turn(body: Any) -> Optional[Turn]:
    """The trailing loop of a Messages body, or None when there is no body to read."""
    msgs = body.get("messages") if isinstance(body, dict) else None
    if not isinstance(msgs, list) or not msgs:
        return None
    start = None
    for i in range(len(msgs) - 1, -1, -1):
        m = msgs[i]
        if isinstance(m, dict) and m.get("role") == "user" and not _has_tool_result(m):
            start = i
            break
    if start is None:
        return None
    pairs, pending = [], None
    for m in msgs[start + 1:]:
        role = m.get("role") if isinstance(m, dict) else None
        if role == "assistant":
            pending = m
        elif role == "user" and pending is not None and _has_tool_result(m):
            pairs.append((pending, m))
            pending = None
    truncated = len(pairs) > MAX_ROUNDS
    seen_lines, seen_whole, rounds = set(), set(), []
    for a, u in pairs[-MAX_ROUNDS:]:
        r = _round(a, u, seen_lines, seen_whole)
        if r is not None:
            rounds.append(r)
    return Turn(lk.content_text(msgs[start].get("content")), tuple(rounds), truncated)


# ------------------------------------------------------------------------ deciding


def _advise(done_rounds: tuple, text_window: tuple, cls: str, floor_override: Optional[int],
            calls: int) -> Advice:
    depth = len(done_rounds)
    floor = max(FLOOR[cls], floor_override or 0)
    base = dict(depth=depth, calls=calls, task_class=cls, floor=floor, override=floor_override)
    if depth < MIN_ROUNDS:
        return Advice(limit=None, slack=None, progress=None, reason="too_shallow", **base)
    done = sum(d for d, _ in text_window)
    open_phrases = sum(o for _, o in text_window)
    todo_open = next((r.todo_open for r in reversed(done_rounds) if r.todo_open is not None), None)
    errors = done_rounds[-1].errors
    known = [r.novelty for r in done_rounds[-STALL_WINDOW:] if r.novelty is not None]
    stall = int(round(100 * (1 - sum(known) / len(known)))) if len(known) == STALL_WINDOW else None
    signals = min(2, done + (1 if todo_open == 0 else 0))
    if signals == 0 and stall is None:
        return Advice(limit=None, slack=None, progress=None, reason="no_signal",
                      open_items=todo_open, open_phrases=open_phrases, **base)
    raw = (60 * signals // 2) + (40 * (stall or 0) // 100)
    blocked = bool(errors) or open_phrases > 0 or bool(todo_open)
    progress = min(raw, OPEN_CAP) if blocked else raw
    slack = SLACK[cls] * (100 - progress) // 100
    limit = max(floor, depth + slack)
    why = "blocked" if blocked else "progress"
    return Advice(limit=limit, slack=slack, progress=progress, reason=why, open_items=todo_open,
                  completion_signals=signals, open_phrases=open_phrases, stall=stall,
                  blocked=blocked, **base)


def _override(headers: Any) -> tuple:
    """(value or None, malformed). The value only ever raises the floor."""
    raw = lk.header(headers, OVERRIDE_HEADER)
    if raw is None:
        return None, False
    try:
        n = int(raw.strip())
    except (TypeError, ValueError):
        return None, True
    if OVERRIDE_MIN <= n <= OVERRIDE_MAX:
        return n, False
    return None, True


def _class_of(turn: Turn) -> str:
    return tc.classify_text(turn.start_text).name


def _window(rounds: tuple, extra: Optional[Round] = None) -> tuple:
    """The (completion, open) counts of the latest two assistant messages, newest first."""
    seq = ([extra] if extra is not None else []) + list(reversed(rounds))
    return tuple((r.done, r.open) for r in seq[:2])


def advise_turn(turn: Turn, floor_override: Optional[int] = None) -> Advice:
    return _advise(turn.rounds, _window(turn.rounds), _class_of(turn), floor_override, turn.calls)


def advise(body: Any, headers: Any = None) -> Optional[Advice]:
    """The advice for the next tool call, or None when there is no loop or on any fault."""
    try:
        turn = read_turn(body)
        if turn is None or not turn.rounds:
            return None
        return advise_turn(turn, _override(headers)[0])
    except Exception:
        COUNTERS.bump(f"{LAYER}.error")
        return None


def evaluate_last_round(turn: Turn, floor_override: Optional[int] = None) -> Optional[Retro]:
    """Judge the last round with only what was known BEFORE its call ran: rounds 1..k-1 and the
    words the assistant sent with call k. Its own result is used only to score the verdict."""
    if not turn.rounds:
        return None
    last, earlier = turn.rounds[-1], turn.rounds[:-1]
    cls = _class_of(turn)
    before = _advise(earlier, _window(earlier, extra=last), cls, floor_override, turn.calls - len(last.names))
    nov = last.novelty
    outcome = "unknown" if nov is None else ("stale" if nov < NOVEL_LOW else "novel")
    return Retro(before, before.assess(last.names), outcome, last.result_chars, last.names)


# --------------------------------------------------------------------- the shadow seam


def _noop(_usage) -> None:
    return None


def latency_p95() -> Optional[float]:
    return lk.p95(list(_LATENCY_MS))


def _emit(sink: Any, ev: lk.LayerEvent) -> None:
    COUNTERS.bump(f"{LAYER}.{ev.action}")
    outcome = ev.detail.get("outcome")
    if outcome:
        COUNTERS.bump(f"{LAYER}.{ev.action}.{outcome}")
    lk.emit(sink, ev)


def apply_depth(body: Any, headers: Any, *, req_headers: Any = None, session: str = "",
                model: str = "", family: str = "anthropic",
                env: Optional[Mapping[str, str]] = None, sink: Any = None,
                mode: Optional[str] = None) -> tuple:
    """Seam-shaped: `(body, headers, on_complete)`, the caller's own objects, always unchanged.

    It records what the layer would advise and how that advice scored against the round that
    just ran. It acts on nothing in any mode (see the module docstring)."""
    try:
        if family != "anthropic" or not isinstance(body, dict):
            return body, headers, _noop
        m = mode if mode is not None else lk.layer_mode(LAYER, req_headers, env)
        if m == "off":
            return body, headers, _noop
        with lk.timed() as t:
            _observe(body, req_headers, session, model, m, sink)
        _LATENCY_MS.append(t.ms)
    except Exception:
        COUNTERS.bump(f"{LAYER}.error")
    return body, headers, _noop


def _observe(body: dict, req_headers: Any, session: str, model: str, mode: str, sink: Any) -> None:
    def ev(action: str, reason: str, detail: dict) -> None:
        _emit(sink, lk.LayerEvent(layer=LAYER, mode=mode, action=action, applied=False,
                                  session=session, reason=reason, detail=detail))

    if mode == "on":
        COUNTERS.bump(f"{LAYER}.on_is_shadow")
    override, malformed = _override(req_headers)
    if malformed:
        COUNTERS.bump(f"{LAYER}.override_ignored")
    turn = read_turn(body)
    if turn is None or not turn.rounds:
        ev("skip:no_loop", "no tool round in the trailing turn", {})
        return
    now = advise_turn(turn, override)
    ev("advise", now.reason, now.detail())
    retro = evaluate_last_round(turn, override)
    if retro is None:
        return
    if retro.before.limit != now.limit:
        ev("limit_change", f"{retro.before.limit}->{now.limit}",
           {"from": retro.before.limit, "to": now.limit, "depth": now.depth,
            "task_class": now.task_class, "reason": now.reason})
    detail = {"outcome": retro.outcome, "task_class": now.task_class, "depth": retro.before.depth,
              "limit": retro.before.limit, "verdict": retro.verdict.reason, "claims_saving": False}
    if retro.verdict.low_value:
        detail.update({"model": model, "token_class": TOKEN_CLASS, "est_basis": BASIS,
                       "would_avoid_tokens_est": retro.result_chars // CHARS_PER_TOKEN_LOW})
        ev("would_reject", retro.verdict.reason, detail)
    else:
        ev("allowed", retro.verdict.reason, detail)
