"""Layer 2, constrained decoding, as a SHADOW grammar-completion detector (`constrain`).

WHAT THE SPEC ASKED FOR, AND WHAT IS POSSIBLE
---------------------------------------------
The spec asked for a local decoder that suppresses invalid tokens or steers the stream back onto a
grammar. A proxy cannot do that: it relays a hosted model's text and never sees logits, and the
provider's request has no token-level control (docs/infra-savings/2026-12-21-constrain-step-zero.md,
section 1). The provider already does constrained decoding itself for callers who ask
(`output_config.format`, strict tools). What a proxy CAN do is watch the stream and notice the moment
a grammar-valid value has closed; the only thing it could then save is the text AFTER that moment,
by closing the stream. This module is that watcher, and it never closes anything.

SHADOW ONLY, AND WHY NOTHING IS WIRED
-------------------------------------
Measured on the owner's real traffic, text after the last grammar-valid token was 0 of 28,973
tool-call turns and about 0.0065 % of output tokens (step-zero doc, section 4). The owner asked for
the detector anyway, to measure gateway-served traffic, which that offline replay could not. So:
there is no `on` mode (a configured `on` is treated as `shadow` and counted), nothing in the gateway
calls this module until a seam patch is applied (docs/infra-savings/2026-12-21-constrain-seam-for-
the-decide-path-owner.md; board rule 1), and `constrain` is not in `layer_kit.LAYERS`.

WHAT IT WATCHES
---------------
Only a request that DECLARES a grammar: the header `x-cheaper-grammar` (`json`, or `label:a|b|c`) or
`output_config.format.type == "json_schema"`. `task_class.py` has no class with a grammar, so no
class is ever inferred. A request that declares none is counted and never observed.

THE GRAMMARS (pure, incremental, injectable)
--------------------------------------------
  json   the first JSON object (with a key) or array (of two or more), found while it streams: a
         depth stack that knows strings and escapes, validated by `json.loads` when it closes. A
         candidate that does not parse is dropped and scanning resumes after its first character, at
         most MAX_CANDIDATES times. If the live scan found nothing, `finish()` retries once over the
         whole text (`via = final_scan`): a cut could not have happened in-stream, so that is
         `no_fire`, never a saving.
  label  a closed set of words; the whole reply must be one of them.
  anything else -> `Unconstrained`, which observes nothing (the fallback path).

WHAT A ROW SAYS
---------------
`status`: `would_fire` (a value closed live and non-blank text followed it), `no_fire` (nothing
followed, no value, or the value was found only after the stream ended), `incomplete` (the stream did
not end) or `skipped` (a `tool_use` block, too long, or a fault). The field names match the terminate
sentinel's, so `Metrics.layer_shadow_summary("constrain")` reads a row with no change to metrics.py:
`chars_total`, `chars_after`, `tokens_after_est`, `output_tokens`.

`tokens_avoided` is 0 ON PURPOSE: in shadow nothing was avoided. The would-be figures are in `detail`:
`tokens_after_est` (characters over 4, an estimate) and `would_avoid_usd_est` (those tokens at the
served model's OUTPUT rate, or null when the model is not priced; unknown stays unknown). They are
gross. Closing a stream adds no cache write or miss to the call (inferred, not verified), and whether a
closed connection stops the provider billing is not verified either. `record_layer_event` has no
output-rate class (it values `cache_read` or `in_tok`), so a future `on` mode that PERSISTS a saving
needs one: a metrics.py decision.

NO PROMPT TEXT IS STORED. Counters and rows hold counts, offsets and the grammar name. Text is
buffered in memory only until the first value closes (or MAX_TEXT_CHARS), then dropped.

NEVER RAISES. Every public entry point is guarded; a fault leaves the stream alone and is counted.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import layers

LAYER = "constrain"
ENV = lk.ENV_PREFIX + "CONSTRAIN"
GRAMMAR_HEADER = "x-cheaper-grammar"
MAX_TEXT_CHARS = 65536            # an answer longer than this with no value yet is skipped
MAX_CANDIDATES = 8                # start positions tried per answer; bounds the work
CHARS_PER_TOKEN = 4               # an ESTIMATE, the same coarse figure the sentinel uses
MAX_LABELS = 16
MAX_LABEL_CHARS = 32

COUNTERS = layers.COUNTERS        # shown by GET /api/v1/layers once a seam calls this module

_OPEN = re.compile(r"[{\[]")
_STRUCT = re.compile(r'["{}\[\]]')
_STR = re.compile(r'["\\]')
_CLOSER = {"{": "}", "[": "]"}
_decoder = json.JSONDecoder()


def _noop(_usage: Any = None) -> None:
    return None


def _env(env: Optional[Mapping[str, str]]) -> Mapping[str, str]:
    return lk._default_env() if env is None else env


def mode(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """`off` or `shadow`. The same kill switches as every layer (`CHEAPER_LAYERS_DISABLE`, the
    `x-cheaper-layers-off` header); a typo is `off`. `on` is not built: it reads as `shadow`."""
    try:
        e = _env(env)
        if str(e.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in lk._TRUTHY:
            return "off"
        kill = lk.header(headers, lk.KILL_HEADER)
        if kill is not None:
            names = {p.strip().lower() for p in kill.split(",") if p.strip()}
            if names & {"all", "1", "true", "yes", LAYER}:
                return "off"
        return "shadow" if str(e.get(ENV, "off")).strip().lower() in ("shadow", "on") else "off"
    except Exception:
        return "off"


def _acceptable(value: Any) -> bool:
    """What counts as a grammar-valid JSON answer: an object with a key, or a list of two or more.
    A scalar, an empty object and a one-item list (a citation marker like `[1]`) do not."""
    return (isinstance(value, dict) and bool(value)) or (isinstance(value, list) and len(value) >= 2)


def find_span(text: str) -> Optional[tuple]:
    """`(start, end)` of the first acceptable JSON value in `text`, found by `raw_decode` at up to
    MAX_CANDIDATES candidate positions; None when there is none. Pure."""
    probes = 0
    i, n = 0, len(text)
    while i < n and probes < MAX_CANDIDATES:
        if text[i] in "{[":
            probes += 1
            try:
                val, end = _decoder.raw_decode(text, i)
            except ValueError:
                val = None
            if _acceptable(val):
                return (i, end)
        i += 1
    return None


class Unconstrained:
    """The fallback for an unknown grammar: it observes nothing and finds nothing."""

    name = "unconstrained"
    span = None
    via = None
    buf = ""

    def feed(self, text: str) -> None:
        return None

    def finish(self) -> None:
        return None


class JsonScanner:
    """Finds the first acceptable JSON value while text streams in. Pure and incremental: feeding a
    text in one piece, a character at a time or in any chunking gives the same span."""

    name = "json"

    def __init__(self) -> None:
        self.buf = ""
        self.span: Optional[tuple] = None       # (start, end) of a value that closed live
        self.via: Optional[str] = None          # "live" or "final_scan"
        self._pos = 0
        self._start: Optional[int] = None
        self._stack: list = []
        self._in_str = False
        self._cands = 0
        self._gave_up = False

    def feed(self, text: str) -> None:
        if self.span is not None or self._gave_up or not text:
            return
        self.buf += text
        self._scan()

    def _reject(self) -> None:
        self._pos = self._start + 1
        self._start, self._stack, self._in_str = None, [], False

    def finish(self) -> None:
        if self.span is None:
            sp = find_span(self.buf)
            if sp is not None:
                self.span, self.via = sp, "final_scan"

    def _scan(self) -> None:
        buf, n = self.buf, len(self.buf)
        while self.span is None and self._pos < n:
            if self._start is None:                       # seeking the next opener
                m = _OPEN.search(buf, self._pos)
                if m is None:
                    self._pos = n
                    return
                if self._cands >= MAX_CANDIDATES:
                    self._gave_up, self._pos = True, n
                    return
                self._cands += 1
                self._start, self._stack, self._in_str = m.start(), [_CLOSER[buf[m.start()]]], False
                self._pos = m.start() + 1
                continue
            if self._in_str:                              # inside a string: only `"` and `\` matter
                m = _STR.search(buf, self._pos)
                if m is None:
                    self._pos = n
                    return
                if buf[m.start()] == "\\":
                    if m.start() + 1 >= n:                # the escaped character is in the next chunk
                        self._pos = m.start()
                        return
                    self._pos = m.start() + 2
                else:
                    self._in_str, self._pos = False, m.start() + 1
                continue
            m = _STRUCT.search(buf, self._pos)            # inside a candidate, outside a string
            if m is None:
                self._pos = n
                return
            ch, self._pos = buf[m.start()], m.start() + 1
            if ch == '"':
                self._in_str = True
            elif ch in "{[":
                self._stack.append(_CLOSER[ch])
            elif ch != self._stack[-1]:                   # a closer that does not match: not JSON
                self._reject()
            else:
                self._stack.pop()
                if not self._stack:                       # the candidate closed: does it parse?
                    try:
                        ok = _acceptable(json.loads(buf[self._start:self._pos]))
                    except ValueError:
                        ok = False
                    if ok:
                        self.span, self.via = (self._start, self._pos), "live"
                    else:
                        self._reject()


class LabelScanner:
    """The whole reply must be one word of a closed set (case-insensitive). A word that is only a
    prefix of a longer one (`yes` inside `yesterday`) is not a match, so a match is confirmed by the
    character after it, or by the end of the stream."""

    name = "label"

    def __init__(self, labels) -> None:
        words = sorted({str(w).strip().lower() for w in labels if str(w).strip()},
                       key=len, reverse=True)
        self.labels = tuple(words)
        self._rx = (re.compile(r"\s*(" + "|".join(re.escape(w) for w in words) + r")(?!\w)", re.I)
                    if words else None)
        self.buf = ""
        self.span: Optional[tuple] = None
        self.via: Optional[str] = None
        self._dead = False

    def feed(self, text: str) -> None:
        if self.span is not None or self._dead or not text or self._rx is None:
            return
        self.buf += text
        m = self._rx.match(self.buf)
        if m is not None and m.end() < len(self.buf):
            self.span, self.via = (m.start(1), m.end(1)), "live"
        elif m is None and len(self.buf) > MAX_LABEL_CHARS + 8:
            self._dead = True                  # no label can still begin this reply

    def finish(self) -> None:
        if self.span is None and self._rx is not None:
            m = self._rx.match(self.buf)
            if m is not None:
                self.span, self.via = (m.start(1), m.end(1)), "final_scan"


def _labels(arg: str) -> list:
    out = [w.strip() for w in str(arg or "").split("|")]
    return [w for w in out if w and len(w) <= MAX_LABEL_CHARS][:MAX_LABELS]


def default_registry() -> dict:
    return {"json": lambda arg: JsonScanner(),
            "label": lambda arg: LabelScanner(_labels(arg))}


def make_grammar(spec: Any, registry: Optional[Mapping[str, Callable]] = None):
    """A grammar for `spec` (`json`, `label:a|b`), or `Unconstrained` for anything unknown or
    malformed (an unregistered name, a label grammar with no usable word). Never raises."""
    try:
        reg = default_registry() if registry is None else registry
        name, _, arg = str(spec or "").strip().partition(":")
        factory = reg.get(name.strip().lower())
        if factory is None:
            return Unconstrained()
        g = factory(arg)
        if isinstance(g, LabelScanner) and not g.labels:
            return Unconstrained()
        return g
    except Exception:
        return Unconstrained()


def declared_grammar(body: Any, headers: Any = None) -> tuple:
    """`(spec, source)` for a request that DECLARES a grammar, else `(None, "none")`. The header
    wins over the body. Nothing is inferred from the prompt text or from `task_class`."""
    try:
        h = lk.header(headers, GRAMMAR_HEADER)
        if h is not None:
            h = h.strip()
            if h.lower() in ("", "off", "none"):
                return None, "none"
            return h, "header"
        oc = body.get("output_config") if isinstance(body, dict) else None
        fmt = oc.get("format") if isinstance(oc, dict) else None
        if isinstance(fmt, dict) and fmt.get("type") == "json_schema":
            return "json", "output_config"
    except Exception:
        pass
    return None, "none"


def _nonspace(text: str) -> int:
    return sum(1 for c in text if not c.isspace())


def _nonneg(v: Any) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


class ConstrainShadow:
    """Watches ONE streamed answer. Feed it each `text_delta` in order, tell it about a block that is
    not text, tell it when the stream ended, then read `result()`. It has no way to alter or cancel
    anything: nothing here touches the upstream call."""

    __slots__ = ("grammar", "source", "_n", "_post", "skip", "complete", "errors", "feeds",
                 "feed_ms", "feed_ms_max")

    def __init__(self, grammar, source: str = "header") -> None:
        self.grammar, self.source = grammar, source
        self._n = 0                 # characters seen
        self._post = 0              # non-blank characters seen after a live value closed
        self.skip: Optional[str] = None
        self.complete = False
        self.errors = 0
        self.feeds = 0
        self.feed_ms = 0.0
        self.feed_ms_max = 0.0

    def note_unsafe_block(self) -> None:
        """A block that is not plain text or thinking appeared (a `tool_use`)."""
        self.skip = self.skip or "tool_use"

    def mark_complete(self) -> None:
        self.complete = True

    def feed(self, text: Any) -> None:
        if self.skip or not isinstance(text, str) or not text:
            return
        with lk.timed() as t:
            try:
                g, before = self.grammar, self._n
                self._n += len(text)
                if g.span is not None:
                    self._post += _nonspace(text)
                elif self._n > MAX_TEXT_CHARS:
                    self.skip, g.buf = "too_long", ""
                else:
                    g.feed(text)
                    if g.span is not None:        # it closed inside this chunk: count what follows
                        self._post += _nonspace(text[max(0, g.span[1] - before):])
            except Exception:
                self.errors += 1
                self.skip = "error"
        self.feeds += 1
        self.feed_ms += t.ms
        self.feed_ms_max = max(self.feed_ms_max, t.ms)

    def result(self, output_tokens: Any = None) -> dict:
        out = {"status": None, "reason": None, "grammar": getattr(self.grammar, "name", None),
               "source": self.source, "via": None, "chars_total": None, "pre_chars": None,
               "value_chars": None, "chars_after": None, "tokens_after_est": None,
               "output_tokens": _nonneg(output_tokens) or None, "errors": self.errors,
               "feeds": self.feeds, "feed_ms_total": round(self.feed_ms, 3),
               "feed_ms_max": round(self.feed_ms_max, 3)}
        try:
            if self.skip:
                out.update(status="skipped", reason=self.skip)
                return out
            if not self.complete:
                out.update(status="incomplete", reason="stream_not_finished")
                return out
            g = self.grammar
            g.finish()
            out["chars_total"] = self._n
            if g.span is None:
                out.update(status="no_fire", reason="no_value")
                return out
            start, end = g.span
            after = self._post if g.via == "live" else _nonspace(g.buf[end:])
            out.update(via=g.via, pre_chars=start, value_chars=end - start, chars_after=after,
                       tokens_after_est=after // CHARS_PER_TOKEN)
            if g.via != "live":                       # found only once the stream was over
                out.update(status="no_fire", reason="final_scan_only")
            elif after > 0:
                out.update(status="would_fire", reason="value_closed_then_text")
            else:
                out.update(status="no_fire", reason="value_closed_then_end")
        except Exception:
            self.errors += 1
            out.update(status="skipped", reason="error", errors=self.errors)
        return out


def would_avoid_usd(model: Any, tokens: int) -> Optional[float]:
    """What `tokens` of OUTPUT would cost on `model`, from the catalog; None when the model is not
    priced. Unknown is stored as unknown, never as 0."""
    try:
        if not model or tokens <= 0:
            return None
        import pricing
        v = pricing.cost_of_model(str(model), out_tok=tokens)
        return None if v is None else round(v, 6)
    except Exception:
        return None


def make_done(record_event: Optional[Callable], *, model: str = "", session: str = "") -> Callable:
    """The completion hook: reads `usage["constrain_shadow"]` (the observer's `result`, which the
    seam stores there) and writes ONE `layer_events` row with `tokens_avoided = 0`."""
    def on_complete(usage: Any) -> None:
        try:
            u = usage if isinstance(usage, Mapping) else {}
            r = u.get("constrain_shadow")
            if not isinstance(r, dict):
                COUNTERS.bump("constrain.no_result")
                return
            COUNTERS.bump("constrain." + str(r.get("status")))
            detail = dict(r)
            if r.get("tokens_after_est"):
                detail["would_avoid_usd_est"] = would_avoid_usd(model, int(r["tokens_after_est"]))
                detail["est_basis"] = ("chars_after/4 at the served model's output rate; gross; "
                                       "cancelling adds no cache write or miss (inferred, not verified)")
            if record_event is None:
                return
            record_event(LAYER, tokens_avoided=0, model=model, request_id=u.get("request_id"),
                         session=session, basis="shadow_estimate", detail=detail)
        except Exception:
            COUNTERS.bump("constrain.record_error")
    return on_complete


def plan(body: Any, headers: Any, *, stream: bool, session: str = "", model: str = "",
         record_event: Optional[Callable] = None,
         env: Optional[Mapping[str, str]] = None) -> tuple:
    """`(observer, on_complete)` for one request. `(None, _noop)` when the layer is off, the request
    is not streamed, or it declares no (known) grammar. Never raises; every outcome is counted."""
    try:
        if mode(headers, env) == "off":
            return None, _noop
        COUNTERS.bump("constrain.seen")
        if str(_env(env).get(ENV, "")).strip().lower() == "on":
            COUNTERS.bump("constrain.on_clamped_to_shadow")
        if not stream:
            COUNTERS.bump("constrain.not_streaming")
            return None, _noop
        spec, source = declared_grammar(body, headers)
        if spec is None:
            COUNTERS.bump("constrain.no_grammar")
            return None, _noop
        grammar = make_grammar(spec)
        if isinstance(grammar, Unconstrained):
            COUNTERS.bump("constrain.unknown_grammar")
            return None, _noop
        COUNTERS.bump("constrain.declared." + source)
        return ConstrainShadow(grammar, source), make_done(record_event, model=model, session=session)
    except Exception:
        COUNTERS.bump("constrain.error")
        return None, _noop
