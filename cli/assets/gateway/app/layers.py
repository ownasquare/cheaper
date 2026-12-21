"""Infrastructure token-saving layers: the pure core (phase 0 and the trimming layer).

Why this module exists, and why it looks the way it does.
=========================================================

The gateway is a pass-through proxy. The harness (Claude Code, Codex, ...) assembles the
context and resends the whole transcript every call. A layer that REWRITES earlier messages
is therefore unsafe on the models this product routes to: the provider's preserved-thinking
prefix check fails when `system`, `tools` or an earlier message changes after a thinking
block was produced (a 400 on some models, invalid thinking billed on others). Server-side
context management never counts as such a change. So the trimming layer does not edit the
history. It asks the provider to clear old tool results itself, with a
`context_management` edit on the request, and reads back what the provider says it cleared.
Design record: docs/infra-savings/2026-12-21-six-layer-feasibility.md (sections 4.5, 5, 7).

What is here
------------
* `TrimConfig` / `trim_config_from_env`: flag-gated configuration. EVERYTHING DEFAULTS OFF.
  A bad environment value falls back to the default rather than raising.
* `plan_trim`: decides whether a request gets the edit, and says why not when it does not.
* `apply_trim`: returns a NEW body and a NEW headers dict. The inputs are never mutated.
* `extract_applied_edits`: reads `context_management.applied_edits` from a response body or a
  streamed `message_delta`, clamping every field it keeps.
* `Counters`: in-process counts of how many requests each layer considered, applied or
  skipped, and for what reason. Coverage you cannot see is coverage you cannot trust.
* `ShadowSentinel` (layer 3, early termination): observe-only. It notes when a closing code
  fence and a stable tail would both have held in a streamed answer, and never cancels
  anything. Off by default (`CHEAPER_LAYER_TERMINATE_SHADOW`).

What is NOT here, on purpose
----------------------------
No import of `app`, `router`, `metrics` or `pricing`. Nothing here touches routing: `decide`,
the fingerprints and effort selection are not read or written. The seam that would call
`plan_trim` / `apply_trim` from `messages()` and `chat_completions()` is a separate change
that the owner of the router decide path must land or authorise (alignment board, rule 1).

Savings are GROSS. `cleared_input_tokens` is what the provider removed from the prompt on
that request. Clearing invalidates the cached prefix, so the first request after the cleared
set grows pays a cache write. This module does not claim a net figure; see the feasibility
doc, section 4.5, for the break-even arithmetic and the holdout needed to prove it.
"""

from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass
from typing import Mapping, Optional

BETA_CONTEXT_MANAGEMENT = "context-management-2025-06-27"
EDIT_CLEAR_TOOL_USES = "clear_tool_uses_20250919"
LAYER_TRIM = "trim"

_TRUE = ("1", "true", "yes", "on")

# Starting values, NOT measured optima. The provider's own defaults are a 100,000-token
# trigger and keeping 3 tool uses. `clear_at_least` is the guard that stops a small clear
# from breaking the cache for little gain; 20,000 is a first guess to be tuned from the
# layer_events rows once real traffic exists.
DEFAULT_TRIGGER_TOKENS = 100_000
DEFAULT_CLEAR_AT_LEAST_TOKENS = 20_000
KEEP_CONSERVATIVE = 3   # spec 5.2: keep full outputs for the recent ones
KEEP_AGGRESSIVE = 1     # spec 5.2: trim everything older than the latest

_MAX_EXCLUDE_NAMES = 64
_MAX_NAME_LEN = 128
_MAX_EDITS_KEPT = 8
_INT_CAP = 1 << 40      # a token count above this is corruption, not data


def _truthy(value) -> bool:
    return str(value or "").strip().lower() in _TRUE


def _int_env(env: Mapping[str, str], name: str, default: int, lo: int = 0) -> int:
    raw = env.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        v = int(str(raw).strip())
    except ValueError:
        return default
    return v if lo <= v <= _INT_CAP else default


@dataclass(frozen=True)
class TrimConfig:
    enabled: bool = False
    mode: str = "conservative"
    trigger_input_tokens: int = DEFAULT_TRIGGER_TOKENS
    clear_at_least_tokens: int = DEFAULT_CLEAR_AT_LEAST_TOKENS
    exclude_tools: tuple = ()

    @property
    def keep_tool_uses(self) -> int:
        return KEEP_AGGRESSIVE if self.mode == "aggressive" else KEEP_CONSERVATIVE


def trim_config_from_env(env: Optional[Mapping[str, str]] = None) -> TrimConfig:
    """Read the trimming configuration. Off unless CHEAPER_LAYER_TRIM is truthy."""
    env = os.environ if env is None else env
    mode = str(env.get("CHEAPER_LAYER_TRIM_MODE", "conservative")).strip().lower()
    if mode not in ("conservative", "aggressive"):
        mode = "conservative"
    names = []
    for part in str(env.get("CHEAPER_LAYER_TRIM_EXCLUDE", "")).split(","):
        name = part.strip()
        if name and len(name) <= _MAX_NAME_LEN and name not in names:
            names.append(name)
        if len(names) >= _MAX_EXCLUDE_NAMES:
            break
    return TrimConfig(
        enabled=_truthy(env.get("CHEAPER_LAYER_TRIM")),
        mode=mode,
        trigger_input_tokens=_int_env(env, "CHEAPER_LAYER_TRIM_TRIGGER",
                                      DEFAULT_TRIGGER_TOKENS, lo=1),
        clear_at_least_tokens=_int_env(env, "CHEAPER_LAYER_TRIM_AT_LEAST",
                                       DEFAULT_CLEAR_AT_LEAST_TOKENS, lo=0),
        exclude_tools=tuple(names),
    )


class Counters:
    """Thread-safe tallies of what each layer did with the requests it considered."""

    def __init__(self):
        self._lock = threading.Lock()
        self._c: dict[str, int] = {}

    def bump(self, key: str, n: int = 1) -> None:
        with self._lock:
            self._c[key] = self._c.get(key, 0) + n

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._c)

    def reset(self) -> None:
        with self._lock:
            self._c.clear()


COUNTERS = Counters()


@dataclass(frozen=True)
class TrimPlan:
    applied: bool
    reason: str
    edit: Optional[dict] = None


def build_edit(cfg: TrimConfig) -> dict:
    """The provider's `clear_tool_uses` edit, in the shape its docs show."""
    edit: dict = {
        "type": EDIT_CLEAR_TOOL_USES,
        "trigger": {"type": "input_tokens", "value": cfg.trigger_input_tokens},
        "keep": {"type": "tool_uses", "value": cfg.keep_tool_uses},
    }
    if cfg.clear_at_least_tokens > 0:
        edit["clear_at_least"] = {"type": "input_tokens", "value": cfg.clear_at_least_tokens}
    if cfg.exclude_tools:
        edit["exclude_tools"] = list(cfg.exclude_tools)
    return edit


def plan_trim(body, cfg: TrimConfig, *, family: str) -> TrimPlan:
    """Decide whether this request gets the trimming edit. Never raises.

    Skips, with a reason that is counted:
      disabled            the flag is off (the default)
      not_a_dict          the body is not a JSON object
      not_anthropic       the provider-native edit exists only on the Anthropic route; other
                          families are NOT assumed to have a counterpart (unverified)
      caller_owns_context the harness already sent its own `context_management`; the gateway
                          never overrides a choice the caller made
      no_tools            nothing to clear: the request carries no `tools`
    """
    try:
        if not cfg.enabled:
            return TrimPlan(False, "disabled")
        if not isinstance(body, dict):
            return TrimPlan(False, "not_a_dict")
        if family != "anthropic":
            return TrimPlan(False, "not_anthropic")
        if "context_management" in body:
            return TrimPlan(False, "caller_owns_context")
        if not body.get("tools"):
            return TrimPlan(False, "no_tools")
        return TrimPlan(True, "applied", build_edit(cfg))
    except Exception:  # a layer must never be able to break the proxied request
        return TrimPlan(False, "error")


def merge_beta(existing: Optional[str], wanted: str) -> str:
    """Append `wanted` to a comma-separated `anthropic-beta` value without losing the caller's."""
    parts = [p.strip() for p in str(existing or "").split(",") if p.strip()]
    if wanted.lower() not in (p.lower() for p in parts):
        parts.append(wanted)
    return ",".join(parts)


def _header_key(headers: Mapping[str, str], name: str) -> Optional[str]:
    low = name.lower()
    for k in headers:
        if str(k).lower() == low:
            return k
    return None


def apply_trim(body: dict, headers: Mapping[str, str], plan: TrimPlan):
    """Return `(new_body, new_headers)`. The inputs are never mutated."""
    if not plan.applied or plan.edit is None:
        return body, dict(headers)
    new_body = dict(body)
    new_body["context_management"] = {"edits": [plan.edit]}
    new_headers = dict(headers)
    key = _header_key(new_headers, "anthropic-beta") or "anthropic-beta"
    new_headers[key] = merge_beta(new_headers.get(key), BETA_CONTEXT_MANAGEMENT)
    return new_body, new_headers


def _nonneg_int(v) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return 0
    try:
        n = int(v)
    except (TypeError, ValueError, OverflowError):
        return 0
    return n if 0 <= n <= _INT_CAP else 0


def extract_applied_edits(container) -> list:
    """The provider's `context_management.applied_edits`, normalised, or `[]`.

    `container` is a buffered response body or a streamed `message_delta` object. Only the
    fields this layer prices are kept, each clamped to a non-negative integer; an absent or
    malformed block yields `[]`, never an exception and never a made-up zero entry.
    """
    try:
        cm = container.get("context_management") if isinstance(container, dict) else None
        edits = cm.get("applied_edits") if isinstance(cm, dict) else None
        if not isinstance(edits, list):
            return []
        out = []
        for e in edits[:_MAX_EDITS_KEPT]:
            if not isinstance(e, dict):
                continue
            out.append({
                "type": str(e.get("type") or "")[:64],
                "cleared_tool_uses": _nonneg_int(e.get("cleared_tool_uses")),
                "cleared_thinking_turns": _nonneg_int(e.get("cleared_thinking_turns")),
                "cleared_input_tokens": _nonneg_int(e.get("cleared_input_tokens")),
            })
        return out
    except Exception:
        return []


def trim_tokens_cleared(applied_edits) -> int:
    """Tokens the provider cleared by the tool-result strategy this layer sent."""
    total = 0
    for e in applied_edits or ():
        if isinstance(e, dict) and e.get("type") == EDIT_CLEAR_TOOL_USES:
            total += _nonneg_int(e.get("cleared_input_tokens"))
    return total


def _trim_tool_uses_cleared(applied_edits) -> int:
    total = 0
    for e in applied_edits or ():
        if isinstance(e, dict) and e.get("type") == EDIT_CLEAR_TOOL_USES:
            total += _nonneg_int(e.get("cleared_tool_uses"))
    return total


def _noop(_usage) -> None:
    return None


# ---------------------------------------------------------------------------------------------
# Layer 3, early termination: the SHADOW sentinel.
#
# It watches a streamed answer for the moment two independent signals both hold, and RECORDS
# that moment. It cannot cancel anything: there is no cancel method on it, nothing in this
# module touches the upstream call, and the sniffer that feeds it only observes the bytes it
# already relays. The point is to measure, before anyone is allowed to cut a stream, how many
# tokens follow that moment. Output is only about 8 to 10 % of spend, so the answer decides
# whether the layer is worth building at all.
#
# The two signals (spec 3.2 and 3.3):
#   1. a CLOSING CODE FENCE: the count of ``` fences is even and at least two;
#   2. STABILITY: the next `tail_chars` characters after that fence restate what came before
#      (at most `novelty_max` of their word trigrams are new), so nothing new was said.
# Either alone is not enough. A long valid answer with a fence in the middle, or a summary that
# follows a code block with new content, must not count.
#
# Never analysed, and recorded as skipped: any response with a block other than text or
# thinking (a tool_use cut mid-block would corrupt an agent step), a stream that did not reach
# message_stop (a disconnect, so "after" is unknowable), and text over MAX_TEXT_CHARS.
# ---------------------------------------------------------------------------------------------

LAYER_TERMINATE_SHADOW = "terminate_shadow"
MAX_TEXT_CHARS = 65536          # a longer answer is skipped, not analysed: memory stays bounded
_REFERENCE_CHARS = 20000        # how much earlier text the novelty check compares against
_FENCE = "```"
_CHARS_PER_TOKEN = 4            # an ESTIMATE, not a tokenizer; see the doc, section on the sentinel
_WORD = re.compile(r"\w+")


def _float_env(env: Mapping[str, str], name: str, default: float, lo: float, hi: float) -> float:
    raw = env.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        v = float(str(raw).strip())
    except ValueError:
        return default
    return v if lo <= v <= hi else default


@dataclass(frozen=True)
class ShadowConfig:
    enabled: bool = False
    tail_chars: int = 200
    novelty_max: float = 0.25


def shadow_config_from_env(env: Optional[Mapping[str, str]] = None) -> ShadowConfig:
    """Off unless CHEAPER_LAYER_TERMINATE_SHADOW is truthy. A bad value falls back, never raises."""
    env = os.environ if env is None else env
    return ShadowConfig(
        enabled=_truthy(env.get("CHEAPER_LAYER_TERMINATE_SHADOW")),
        tail_chars=_int_env(env, "CHEAPER_LAYER_TERMINATE_TAIL_CHARS", 200, lo=20),
        novelty_max=_float_env(env, "CHEAPER_LAYER_TERMINATE_NOVELTY", 0.25, 0.0, 1.0),
    )


# Read once at import, like LAYER_TRIM_CFG. Tests replace it with monkeypatch.
SHADOW_CFG = shadow_config_from_env()


def _trigrams(text: str):
    words = _WORD.findall(text.lower())
    return [(words[i], words[i + 1], words[i + 2]) for i in range(len(words) - 2)]


def _novelty(window: str, reference: str) -> float:
    """Share of the window's word trigrams that do not occur in the reference text.

    1.0 when the window is too short to judge (fewer than three words): "cannot tell" must
    count as "new information", so the sentinel never fires on a window it cannot assess.
    """
    win = _trigrams(window)
    if not win:
        return 1.0
    seen = set(_trigrams(reference[-_REFERENCE_CHARS:]))
    return sum(1 for t in win if t not in seen) / len(win)


class ShadowSentinel:
    """Observe a streamed answer's text and note when both signals would have fired.

    Feed it each `text_delta` in order. It is deterministic in the text alone: feeding the same
    text in one piece, one character at a time, or in any other chunking gives the same result,
    because fences are found by position and a candidate is judged on a fixed slice.
    """

    __slots__ = ("_tail", "_novelty_max", "_text", "_scan_from", "fences", "_cand_end",
                 "_evaluated", "fire_char", "skip", "complete")

    def __init__(self, tail_chars: int = 200, novelty_max: float = 0.25):
        self._tail = tail_chars
        self._novelty_max = novelty_max
        self._text = ""
        self._scan_from = 0
        self.fences = 0
        self._cand_end = None       # end index of the closing fence of the live candidate
        self._evaluated = False
        self.fire_char = None       # char offset at which both signals first held
        self.skip = None            # why this stream is not analysable, or None
        self.complete = False

    def note_unsafe_block(self) -> None:
        """A block that is not plain text or thinking appeared (e.g. tool_use)."""
        self.skip = self.skip or "tool_use"

    def mark_complete(self) -> None:
        self.complete = True

    def _maybe_evaluate(self, limit: int) -> None:
        if (self.fire_char is None and self._cand_end is not None and not self._evaluated
                and limit - self._cand_end >= self._tail):
            self._evaluated = True
            window = self._text[self._cand_end:self._cand_end + self._tail]
            if _novelty(window, self._text[:self._cand_end]) <= self._novelty_max:
                self.fire_char = self._cand_end + self._tail

    def feed(self, text: str) -> None:
        if self.skip or not text:
            return
        self._text += text
        n = len(self._text)
        if n > MAX_TEXT_CHARS:
            self.skip = "too_long"
            self._text = ""
            return
        pos = self._scan_from
        while True:
            j = self._text.find(_FENCE, pos)
            if j < 0:
                break
            # Judge the live candidate on the text BEFORE this fence, so the outcome does not
            # depend on whether a later fence arrived in the same chunk.
            self._maybe_evaluate(j)
            self.fences += 1
            pos = j + 3
            if self.fences % 2 == 0:
                self._cand_end, self._evaluated = pos, False     # a block just closed
            else:
                self._cand_end = None                            # a block opened: candidate void
        # A fence may straddle the next chunk, so re-scan the last two characters next time.
        self._scan_from = max(pos, n - 2)
        self._maybe_evaluate(n)

    def result(self, output_tokens=None) -> dict:
        """What was observed. `status` is one of would_fire, no_fire, skipped, incomplete."""
        out = {"status": None, "reason": None, "fences": self.fences,
               "chars_total": None, "fire_char": None, "chars_after": None,
               "tokens_after_est": None, "output_tokens": _nonneg_int(output_tokens) or None}
        if self.skip:
            out.update(status="skipped", reason=self.skip)
            return out
        out["chars_total"] = len(self._text)
        if not self.complete:
            out.update(status="incomplete", reason="stream_not_finished")
        elif self.fire_char is None:
            out.update(status="no_fire", reason="signals_not_both_met")
        else:
            after = max(0, len(self._text) - self.fire_char)
            out.update(status="would_fire", reason="fence_closed_and_tail_stable",
                       fire_char=self.fire_char, chars_after=after,
                       tokens_after_est=after // _CHARS_PER_TOKEN)
        return out


def new_sentinel() -> Optional[ShadowSentinel]:
    """A sentinel for one stream, or None while the layer is off (the default)."""
    cfg = SHADOW_CFG
    return ShadowSentinel(cfg.tail_chars, cfg.novelty_max) if cfg.enabled else None


def _make_trim_done(cfg: TrimConfig, model: str, session: str, record_event):
    def on_complete(usage) -> None:
        try:
            edits = (usage or {}).get("applied_edits")
            cleared = trim_tokens_cleared(edits)
            if cleared <= 0:
                COUNTERS.bump("trim.sent_nothing_cleared")
                return
            record_event(
                LAYER_TRIM, tokens_avoided=cleared, model=model, token_class="cache_read",
                request_id=(usage or {}).get("request_id"), session=session,
                basis="gross_cache_read",
                detail={"mode": cfg.mode, "keep": cfg.keep_tool_uses,
                        "trigger": cfg.trigger_input_tokens,
                        "at_least": cfg.clear_at_least_tokens,
                        "excluded_tools": len(cfg.exclude_tools),
                        "cleared_tool_uses": _trim_tool_uses_cleared(edits)})
            COUNTERS.bump("trim.recorded")
        except Exception:
            COUNTERS.bump("trim.record_error")
    return on_complete


def _make_shadow_done(body, family: str, model: str, session: str, record_event):
    """The shadow layer's completion hook, or `_noop` when it is off or does not apply."""
    if not SHADOW_CFG.enabled:
        return _noop
    if family != "anthropic" or not isinstance(body, dict) or not body.get("stream"):
        COUNTERS.bump("shadow.not_applicable")
        return _noop
    COUNTERS.bump("shadow.watching")

    def on_complete(usage) -> None:
        try:
            r = (usage or {}).get("shadow_terminate")
            if not isinstance(r, dict):
                COUNTERS.bump("shadow.no_result")
                return
            COUNTERS.bump("shadow." + str(r.get("status")))
            # tokens_avoided is 0 ON PURPOSE: nothing was avoided, the stream ran to the end.
            # The hypothetical figures live in `detail` and are read by layer_shadow_summary,
            # so a shadow row can never add a dollar to the layer savings.
            record_event(
                LAYER_TERMINATE_SHADOW, tokens_avoided=0, model=model,
                request_id=(usage or {}).get("request_id"), session=session,
                basis="shadow_estimate", detail=r)
        except Exception:
            COUNTERS.bump("shadow.record_error")
    return on_complete


def apply_request(body, headers, *, cfg: TrimConfig, family: str, session: str,
                  model: str, record_event):
    """The single entry point a handler calls. Returns `(body, headers, on_complete)`.

    * `cfg` is built once at import by the caller (`trim_config_from_env`), so a request pays
      no environment parsing.
    * `record_event` is `Metrics.record_layer_event`, passed in so this module never imports
      the ledger.
    * `on_complete(usage)` takes the `usage` dict `_forward` hands to its completion callback.
      It records ONE `layer_events` row when the provider reports it cleared tokens, and nothing
      when the edit was sent but nothing needed clearing (counted, not recorded). When the
      shadow sentinel is on and the request streams, it also records one `terminate_shadow` row.

    Never raises, and every outcome is counted. The returned body and headers are the caller's
    own objects when nothing was applied. The shadow layer never changes the request.
    """
    new_body, new_headers, trim_done = body, headers, _noop
    try:
        plan = plan_trim(body, cfg, family=family)
        COUNTERS.bump("trim." + plan.reason)
        if plan.applied:
            new_body, new_headers = apply_trim(body, headers, plan)
            trim_done = _make_trim_done(cfg, model, session, record_event)
    except Exception:
        COUNTERS.bump("trim.error")
        new_body, new_headers, trim_done = body, headers, _noop

    try:
        shadow_done = _make_shadow_done(body, family, model, session, record_event)
    except Exception:
        COUNTERS.bump("shadow.error")
        shadow_done = _noop

    if trim_done is _noop and shadow_done is _noop:
        return new_body, new_headers, _noop

    def on_complete(usage) -> None:
        trim_done(usage)
        shadow_done(usage)

    return new_body, new_headers, on_complete
