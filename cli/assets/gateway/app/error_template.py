"""error_template: a repeated error shape becomes a one-sentence reference to its first occurrence.

Layer 2 of the multi-line set (spec section 2). Shadow-first and unwired: nothing in `app/` calls it, the
Feature row says `wired=False`, and it is off by default. Boundary, premise checks and reasons:
docs/infra-savings/2026-12-21-multiline-set-error-template.md. Read it first.

WHAT IT DOES
A tool result that looks like an error is reduced to a skeleton: paths, ids, timestamps, quoted names and numbers
are the variable fields. When the third (or later) result with the same skeleton arrives in one request, its text
is replaced by one sentence naming the first result and the exact string substitutions that turn it into this one.
The first occurrence is never rewritten, so the reference points at text the model saw in full. Before a block is
rewritten the original is REBUILT from the first result and the substitutions and compared; a mismatch leaves it.

WHY IT CAN ACT ON SO LITTLE (docs section 4, premise 3)
The gateway sees a result first in the last user message. A block not rewritten there is part of the cached prefix,
and rewriting it later moves the prefix (and can fail a thinking-checked request). So each block has ONE decision
point, its first send. Policy A (default) keeps the newest error-shaped block in full and skips `is_error`
results, which leaves parallel results of one turn. Policy B (`CHEAPER_ERROR_TEMPLATE_KEEP_NEWEST=0`) may rewrite
the newest too. `shadow` counts both.

PREFIX STABILITY
A block's decision depends only on the ORIGINAL blocks before it and on a memo of the decision (never the text),
keyed on session, tool_use_id and a content digest, so a resent history rewrites to the same bytes. A block with no
memo (first seen in history, or after a restart) stays in full. `shadow` writes no memo.

THINKING (provider prefix-check page, read 2026-12-21): a thinking block records the prefix it was produced after, and
a later change to an earlier message makes it invalid (a 400 on some models). A rewrite this layer made and then does
not repeat (a restart, a mode flip, a client that compacts) is such a change. So in `on` the layer stands down when
the request enables thinking or the history holds a thinking block, unless ALLOW_THINKING is set; `shadow` still
counts what it would have done and says whether thinking was in play.

NEVER touches a tool_use, an assistant turn, `system`, `tools`, an image or document, a block with a credential-
shaped string, or a block that carries `citations`. Never raises. Writes nothing to disk. Event details hold
counts and sizes only. Every figure is an ESTIMATE (BASIS): the gateway has no tokenizer.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import re
import threading
from collections import OrderedDict, defaultdict
from typing import Any, Mapping, Optional

import layer_kit as lk

LAYER = "error_template"
MIN_SEEN = 3                  # spec 2.3: the third occurrence at the earliest
MIN_BLOCK_CHARS = 600
MAX_BLOCK_CHARS = 60_000      # a block this long is not an error line; also bounds the regex cost
MIN_NET_TOKENS = 80           # estimated tokens a rewrite must save, after the reference's own cost
MAX_PAIRS = 8
MAX_FIELDS = 400
CHARS_PER_TOKEN = 4.5         # credit side: a high ratio, so fewer tokens are credited
CHAR_BUDGET = 400_000         # cumulative characters scanned; later blocks stay literal (causal)
CACHE_MAX = 4096
BASIS = "est_cpt4.5_error_template"
ENV_KEEP_NEWEST = "CHEAPER_ERROR_TEMPLATE_KEEP_NEWEST"
ENV_SKIP_IS_ERROR = "CHEAPER_ERROR_TEMPLATE_SKIP_IS_ERROR"
ENV_ALLOW_THINKING = "CHEAPER_ERROR_TEMPLATE_ALLOW_THINKING"   # default off: see THINKING in the docstring

_ERROR_RE = re.compile(
    r"Traceback \(most recent|Error\b|Exception\b|\berror\b[:\[ ]|\bFAILED\b|\bfatal\b|\bpanic\b|npm ERR!"
    r"|ENOENT|EACCES|No such file or directory|Permission denied|command not found")
_SECRET_RE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bsk-[A-Za-z0-9_-]{16,}|\bAKIA[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{20,}"
    r"|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.|(?i:bearer\s+[A-Za-z0-9._~+/=-]{16,})"
    r"|(?i:authorization\s*:)|(?i:\bpassword\s*[=:])|(?i:\bapi[_-]?key\s*[=:])")
_FIELD_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
    r"|\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b"
    r"|\b0x[0-9a-fA-F]+\b"
    r"|'[^'\n]{1,80}'|\"[^\"\n]{1,80}\""
    r"|(?<![\w/\\.@+~-])(?:[A-Za-z]:\\|~/|\.{1,2}/|/)?[\w.@+~-]+(?:[/\\][\w.@+~-]+)+"
    r"|\b[0-9a-f]{12,}\b"
    r"|\b\d+(?:[.,:]\d+)*\b")


class _Lru:
    """A bounded, thread-safe, in-process map. Keys are digests; nothing is written to disk."""

    def __init__(self, cap: int) -> None:
        self.cap = cap
        self._d: "OrderedDict[str, Any]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, k: str) -> Any:
        with self._lock:
            v = self._d.get(k)
            if v is not None:
                self._d.move_to_end(k)
            return v

    def put(self, k: str, v: Any) -> None:
        with self._lock:
            self._d[k] = v
            self._d.move_to_end(k)
            while len(self._d) > self.cap:
                self._d.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()


_ANALYSIS = _Lru(CACHE_MAX)   # content digest -> Analysis
_MEMO = _Lru(CACHE_MAX * 2)   # (session, tool_use_id, content digest) -> target tool_use_id


def reset_state() -> None:
    """Forget every memo and analysis, as a gateway restart does (tests)."""
    _ANALYSIS.clear()
    _MEMO.clear()


def _digest(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8", "surrogatepass")).hexdigest()


class Analysis:
    __slots__ = ("skel", "fields", "ok", "why")

    def __init__(self, skel: str, fields: tuple, ok: bool, why: str = "") -> None:
        self.skel, self.fields, self.ok, self.why = skel, fields, ok, why


def analyze(text: str) -> Analysis:
    """Skeleton digest and the ordered variable fields of one block. Pure and memoized by content digest."""
    key = _digest(text)
    hit = _ANALYSIS.get(key)
    if hit is not None:
        return hit
    if "\x00" in text:
        res = Analysis("", (), False, "nul")
    elif _SECRET_RE.search(text):
        res = Analysis("", (), False, "credential_shaped")
    elif not _ERROR_RE.search(text):
        res = Analysis("", (), False, "not_error_shaped")
    else:
        fields = tuple(m.group(0) for m in itertools.islice(_FIELD_RE.finditer(text), MAX_FIELDS + 1))
        if len(fields) > MAX_FIELDS:
            res = Analysis("", (), False, "too_many_fields")
        else:
            res = Analysis(_digest(_FIELD_RE.sub("\x00", text)), fields, True)
    _ANALYSIS.put(key, res)
    return res


def apply_pairs(text: str, pairs: Mapping[str, str]) -> str:
    """One simultaneous pass: every occurrence of an old string becomes its new string, longest first.
    This is exactly the operation the reference sentence asks the model to perform."""
    if not pairs:
        return text
    olds = sorted(pairs, key=len, reverse=True)
    rx = re.compile("|".join(re.escape(o) for o in olds))
    return rx.sub(lambda m: pairs[m.group(0)], text)


def build_reference(target_id: str, target_text: str, this_text: str):
    """(reference_text, pairs) when `this_text` is the target with a few fields replaced, else (None, reason).

    The substitution list is derived from the aligned variable fields and then PROVEN by rebuilding."""
    ta, na = analyze(target_text), analyze(this_text)
    if not (ta.ok and na.ok) or ta.skel != na.skel or len(ta.fields) != len(na.fields):
        return None, "not_same_skeleton"
    if target_text == this_text:
        return None, "identical"
    pairs: dict = {}
    for old, new in zip(ta.fields, na.fields):
        if old == new:
            continue
        if pairs.get(old, new) != new:
            return None, "ambiguous_fields"
        pairs[old] = new
    if not pairs:
        return None, "identical"
    if len(pairs) > MAX_PAIRS:
        return None, "too_many_changes"
    if any(f in pairs and pairs[f] != f for f, g in zip(ta.fields, na.fields) if f == g):
        return None, "ambiguous_fields"
    if apply_pairs(target_text, pairs) != this_text:
        return None, "not_reconstructable"
    subs = "; ".join("%s -> %s" % (json.dumps(o, ensure_ascii=False), json.dumps(n, ensure_ascii=False))
                     for o, n in pairs.items())
    ref = ("[Same tool output as tool_result %s above, except that each of these strings is replaced wherever "
           "it appears: %s.]" % (target_id, subs))
    return ref, pairs


def _text_of(block: dict) -> Optional[str]:
    """The one text of a tool_result, or None when it is not a plain text result."""
    c = block.get("content")
    if isinstance(c, str):
        return c
    if (isinstance(c, list) and len(c) == 1 and isinstance(c[0], dict) and c[0].get("type") == "text"
            and isinstance(c[0].get("text"), str) and "citations" not in c[0]):
        return c[0]["text"]
    return None


def _with_text(block: dict, text: str) -> dict:
    c = block.get("content")
    if isinstance(c, str):
        return {**block, "content": text}
    return {**block, "content": [{**c[0], "text": text}]}     # cache_control stays on both levels


class _Blk:
    __slots__ = ("mi", "bi", "tid", "text", "is_error", "an", "key")

    def __init__(self, mi, bi, tid, text, is_error, an, key) -> None:
        self.mi, self.bi, self.tid, self.text, self.is_error, self.an, self.key = mi, bi, tid, text, is_error, an, key


def _collect(body: dict, session: str, stats: dict) -> list:
    """Every user tool_result with a plain text, in order, with its analysis. Causal char budget."""
    out, chars = [], 0
    for mi, m in enumerate(body["messages"]):
        c = m.get("content") if isinstance(m, dict) and m.get("role") == "user" else None
        if not isinstance(c, list):
            continue
        for bi, b in enumerate(c):
            if not (isinstance(b, dict) and b.get("type") == "tool_result"):
                continue
            stats["tool_results"] += 1
            t, tid = _text_of(b), b.get("tool_use_id")
            if t is None or not isinstance(tid, str) or not tid:
                stats["skip:shape"] += 1
                continue
            if len(t) < MIN_BLOCK_CHARS:
                stats["skip:below_min_chars"] += 1
                continue
            if len(t) > MAX_BLOCK_CHARS:
                stats["skip:too_long"] += 1
                continue
            chars += len(t)
            if chars > CHAR_BUDGET:
                stats["skip:char_budget"] += 1
                continue
            an = analyze(t)
            if not an.ok:
                stats["skip:" + an.why] += 1
                continue
            out.append(_Blk(mi, bi, tid, t, bool(b.get("is_error")), an, _digest("%s\x00%s\x00%s" % (session, tid, _digest(t)))))
    return out


def _thinking_in_play(body: dict) -> bool:
    """True when the request enables thinking or any assistant turn carries a thinking block."""
    if lk.has_thinking(body):
        return True
    for m in body["messages"]:
        c = m.get("content") if isinstance(m, dict) and m.get("role") == "assistant" else None
        if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") in ("thinking", "redacted_thinking") for b in c):
            return True
    return False


def _flag(env: Mapping[str, str], name: str) -> bool:
    return str(env.get(name, "1")).strip().lower() not in ("0", "false", "no", "off")


def _decide(blocks: list, last_idx: Optional[int], *, keep_newest: bool, skip_is_error: bool,
            use_memo: bool, stats: dict, news: list) -> dict:
    """{(message, block): (reference, source block)} for the blocks to rewrite. Block i depends on blocks 0..i only."""
    last_in_latest = max((i for i, b in enumerate(blocks) if b.mi == last_idx), default=-1)
    seen: dict = {}
    edits: dict = {}
    for i, b in enumerate(blocks):
        stats["eligible"] += 1
        entry = seen.get(b.an.skel)
        first = entry[0] if entry else None
        n_prior = entry[1] if entry else 0
        if b.mi != last_idx:                                  # history: only a remembered decision acts
            tgt = _MEMO.get(b.key) if use_memo else None
            if tgt and first is not None and first.tid == tgt:
                ref, _why = build_reference(first.tid, first.text, b.text)
                if ref:
                    edits[(b.mi, b.bi)] = (ref, b)
                    stats["memo_hits"] += 1
                else:
                    stats["memo_misses"] += 1
        elif n_prior + 1 < MIN_SEEN:
            stats["skip:below_threshold"] += 1
        else:
            ref, why = build_reference(first.tid, first.text, b.text)
            if ref is None:
                stats["skip:" + why] += 1
            elif (len(b.text) - len(ref)) / CHARS_PER_TOKEN < MIN_NET_TOKENS:
                stats["skip:below_net"] += 1
            else:
                net = int((len(b.text) - len(ref)) / CHARS_PER_TOKEN)
                stats["candidates"] += 1                      # policy B: both rules waived
                stats["candidate_est_tokens"] += net
                why_not = "is_error_latest" if (skip_is_error and b.is_error) else (
                    "keep_newest" if (keep_newest and i == last_in_latest) else "")
                if why_not:
                    stats["skip:" + why_not] += 1
                else:
                    edits[(b.mi, b.bi)] = (ref, b)
                    stats["would_template"] += 1
                    stats["would_template_est_tokens"] += net
                    stats["_chars_saved"] += len(b.text) - len(ref)
                    news.append((b, first.tid))
        if entry:
            entry[1] += 1
        else:
            seen[b.an.skel] = [b, 1]
    return edits


def _rewrite(body: dict, edits: dict) -> dict:
    """A copy of `body` with the edited blocks replaced. Only the path to a changed message is copied."""
    msgs = list(body["messages"])
    for mi in sorted({k[0] for k in edits}):
        m = msgs[mi]
        content = list(m["content"])
        for (emi, bi), (ref, _b) in edits.items():
            if emi == mi:
                content[bi] = _with_text(content[bi], ref)
        msgs[mi] = {**m, "content": content}
    out = dict(body)
    out["messages"] = msgs
    return out


def _resolve_mode(mode: Optional[str], headers: Any, env: Optional[Mapping[str, str]]) -> str:
    if mode is None:
        return lk.layer_mode(LAYER, headers, env)
    if mode not in lk.MODES:
        return "off"
    e = os.environ if env is None else env
    if str(e.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in ("1", "true", "yes", "on"):
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None and {p.strip().lower() for p in kill.split(",") if p.strip()} & {"all", "1", "true", "yes", LAYER}:
        return "off"
    return mode


def _event(mode: str, action: str, applied: bool, session: str, detail: dict, ms: Optional[float] = None,
           est: Optional[int] = None) -> lk.LayerEvent:
    return lk.LayerEvent(layer=LAYER, mode=mode, action=action, applied=applied, session=session,
                         est_tokens_avoided=est, est_basis=BASIS if est is not None else None,
                         overhead_ms=ms, detail=detail)


def apply(body: Any, *, headers: Any = None, env: Optional[Mapping[str, str]] = None, session: str = "",
          sink: Any = None, mode: Optional[str] = None) -> tuple:
    """(body, event). `body` is returned UNCHANGED (the same object) unless `mode` is `on` and a block was
    rewritten. `event` is None when the layer is off. Never raises. Counts and sizes only, never text."""
    try:
        return _apply(body, headers, env, session, sink, mode)
    except Exception as exc:                                  # a layer must never break the request
        ev = _event("on", "skip:error", False, session, {"error": type(exc).__name__})
        lk.emit(sink, ev)
        return body, ev


def _apply(body, headers, env, session, sink, mode):
    m = _resolve_mode(mode, headers, env)
    if m == "off":
        return body, None
    if not lk.is_anthropic_messages(body):
        ev = _event(m, "skip:not_anthropic_messages", False, session, {})
        lk.emit(sink, ev)
        return body, ev
    if body.get("context_management"):
        ev = _event(m, "skip:context_management", False, session, {})
        lk.emit(sink, ev)
        return body, ev
    e = os.environ if env is None else env
    keep_newest, skip_is_error = _flag(e, ENV_KEEP_NEWEST), _flag(e, ENV_SKIP_IS_ERROR)
    stats: dict = defaultdict(int, tool_results=0, eligible=0, candidates=0, candidate_est_tokens=0, would_template=0,
                              would_template_est_tokens=0, memo_hits=0, memo_misses=0)
    news: list = []
    thinking = _thinking_in_play(body)
    allow_thinking = str(e.get(ENV_ALLOW_THINKING, "")).strip().lower() in ("1", "true", "yes", "on")
    can_rewrite = (m == "on") and (allow_thinking or not thinking)
    with lk.timed() as t:
        blocks = _collect(body, session, stats)
        edits = _decide(blocks, lk.last_user_index(body), keep_newest=keep_newest, skip_is_error=skip_is_error,
                        use_memo=can_rewrite, stats=stats, news=news)
        new_body = _rewrite(body, edits) if (can_rewrite and edits) else body
    if can_rewrite:
        for b, tgt in news:
            _MEMO.put(b.key, tgt)
    detail = {k: v for k, v in stats.items() if not k.startswith("_")}
    detail["thinking_in_play"] = int(thinking)
    detail["policy"] = "keep_newest=%d,skip_is_error=%d" % (keep_newest, skip_is_error)
    applied = new_body is not body
    est = None
    if applied:
        saved = sum(len(b.text) - len(ref) for (ref, b) in edits.values())
        est = int(saved / CHARS_PER_TOKEN)
        detail["est_chars_saved"] = saved
    action = "apply" if applied else ("shadow" if m == "shadow" else (
        "skip:thinking_in_play" if (thinking and not allow_thinking) else "skip:nothing_to_template"))
    ev = _event(m, action, applied, session, detail, t.ms, est)
    lk.emit(sink, ev)
    return new_body, ev
