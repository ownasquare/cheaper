"""Shared plumbing for the six "more" token-saving layers: prefetch, budget, delta,
cascade, hoist, decompose.

WHAT THIS MODULE IS, AND IS NOT
-------------------------------
It is the mode switch, the event record, the overhead timer and a few request-body
readers that every layer module needs. It imports nothing from `router.py`,
`fingerprints_*.py`, `store.py` or `metrics.py`, and it is imported by nothing that
sits on the routing decide path. It does not touch `app.py`: the gateway handlers call
`decide`, and board hard rule 1 (docs/alignment/2026-12-20-thread-alignment-board.md)
gives that path one owner. A layer reaches the wire only through the single seam that
owner lands or authorises. Until then every layer here is a pure library with no caller.

THE KILL SWITCH (spec section 0: "an environment variable or config flag that disables
it per-request without a code change")
    CHEAPER_LAYER_<NAME>   off | shadow | on        default: off (a catalog row may set another)
    CHEAPER_LAYERS_DISABLE 1                        forces every layer off
    x-cheaper-layers-off   all | <name>[,<name>]    per request, wins over the env

`shadow` runs the whole decision and records what the layer WOULD have done, but never
changes the request. That is also the only honest way to measure a layer: the shadow
group is the control for the `on` group (see output_budget.py).

HONEST NUMBERS
--------------
The house rule in this codebase (app.py `_record`, metrics.py `row_is_priceable`) is that
a figure the gateway did not measure is stored as unknown, never as a guess. A
`LayerEvent` therefore carries two separate fields: `observed`, which holds only what the
provider reported (or None), and `est_tokens_avoided`, which is an estimate and must name
its `est_basis`. A layer that cannot compute a counterfactual leaves both None.
"""

from __future__ import annotations

import gc
import json
import os
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, Mapping, Optional

LAYERS = (
    "prefetch",
    "budget",
    "delta",
    "cascade",
    "hoist",
    "decompose",
    "model_switch",
    "tool_subset",
    "prune",
    "array_trunc",
    "loop_unroll",
    "branch_prune",
    "error_template",
    "structured_output",
    "arg_elide",
    "block_merge",
    "topp_adapt",
    "nonllm_compress",
    "ast_diff",
    "depth_limit",
    "early_exit",
    "prefix_fork",
    "path_norm",
    "effort_downgrade",
    "var_elision",
    "dup_line",
    "local_test_gen",
    "docstring_compress",
    "relevance_decay",
    "partial_eval",
    "cluster",
    "resize",
    "substring_hoist",
    "parallelism_throttle",
    "pre_inject",
    "type_strip",
    "const_prop",
    "tokenizer_norm",
    "pattern",
    "multi_probe",
    "quota",
    "dead_code",
    "midstream_cap",
    "session_tool_share",
    "max_tokens_adapt",      # adopted: its Feature row existed, its name was never registered (adoption table)
)

import layer_catalog as _catalog      # imports nothing from the gateway: no cycle

LAYERS = LAYERS + _catalog.NAMES + _catalog.NEW_NAMES + _catalog.SEAM_NAMES   # one row per catalog layer, plus the adopted ids with no hand row
MODES = ("off", "shadow", "on")
ENV_PREFIX = "CHEAPER_LAYER_"
ENV_DISABLE_ALL = "CHEAPER_LAYERS_DISABLE"
KILL_HEADER = "x-cheaper-layers-off"

# Spec section 8: no layer may add more than this at p95 on the critical path.
LATENCY_BUDGET_MS = 200.0

_TRUTHY = ("1", "true", "yes", "on")


def header(headers: Any, name: str) -> Optional[str]:
    """Case-insensitive header read that works for a Starlette Headers object and a
    plain dict alike. Returns None when absent. Never raises."""
    if not headers:
        return None
    try:
        v = headers.get(name)
        if v is not None:
            return str(v)
    except Exception:
        pass
    low = name.lower()
    try:
        for k, v in headers.items():
            if str(k).lower() == low:
                return str(v)
    except Exception:
        pass
    return None


def _default_env() -> Mapping[str, str]:
    """The process environment with the operator's runtime overrides on top (features.py).

    This is the whole hook that makes the Features tab live for the layers that read their mode
    per request. Any problem reading the override store falls back to the plain environment,
    never to a more permissive state: an override can only be a valid mode, and the kill switch
    lives in the base environment, which the overlay does not touch."""
    try:
        import features
        return features.effective_env()
    except Exception:
        return os.environ


def layer_mode(layer: str, headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """The mode for one layer on one request: 'off', 'shadow' or 'on'. The switches say what a new conversation
    gets; the last step asks this conversation's plan, which may keep a layer on or keep it off.

    Fail-closed: an unknown layer, an unknown value or a typo in the environment is
    'off', never 'on'. (Compare ROUTER_MIN_TIER in app.py, where an unvalidated value
    turned into a 500 on every request; a layer must never be able to do that.)
    """
    env = _default_env() if env is None else env
    if layer not in LAYERS:
        return "off"
    if str(env.get(ENV_DISABLE_ALL, "")).strip().lower() in _TRUTHY:
        return _for_conversation(layer, "off", True)
    kill = header(headers, KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", layer}:
            return _for_conversation(layer, "off", True)
    raw = str(env.get(ENV_PREFIX + layer.upper(), _catalog.DEFAULTS.get(layer, "off"))).strip().lower()
    return _for_conversation(layer, raw if raw in MODES else "off", False)


def _for_conversation(layer: str, live: str, killed: bool) -> str:
    """`conversation_plan.mode_for`, never imported from here: a plan exists only once the gateway has imported that
    module and called `begin`, and it imports this one. A fault in it means no edit."""
    plans = sys.modules.get("conversation_plan")
    mode_for = getattr(plans, "mode_for", None)
    if mode_for is None:
        return "off" if killed else live
    try:
        return mode_for(layer, live, killed)
    except Exception:
        return "off"


# --------------------------------------------------------------------------- events


@dataclass
class LayerEvent:
    layer: str
    mode: str
    action: str                      # e.g. "apply", "shadow", "skip:has_tools"
    applied: bool                    # True only when the request body was changed
    session: str = ""
    reason: str = ""
    est_tokens_avoided: Optional[int] = None   # an ESTIMATE; None when unknowable
    est_basis: Optional[str] = None            # required whenever est_tokens_avoided is set
    observed: Optional[dict] = None            # provider-reported usage only, else None
    overhead_ms: Optional[float] = None
    detail: dict = field(default_factory=dict)
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        d = asdict(self)
        if d["est_tokens_avoided"] is not None and not d["est_basis"]:
            # An estimate with no stated basis is a claim; refuse to emit one.
            d["est_tokens_avoided"] = None
        return d


class MemorySink:
    """In-memory event sink (tests, and the default until a durable store is chosen)."""

    def __init__(self) -> None:
        self.events: list[LayerEvent] = []
        self._lock = threading.Lock()

    def record(self, ev: LayerEvent) -> None:
        with self._lock:
            self.events.append(ev)

    def by_layer(self, layer: str) -> list[LayerEvent]:
        with self._lock:
            return [e for e in self.events if e.layer == layer]


class JsonlSink:
    """Append-only JSON-lines sink. A write failure is counted, never raised."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.errors = 0
        self._lock = threading.Lock()

    def record(self, ev: LayerEvent) -> None:
        try:
            line = json.dumps(ev.to_dict(), separators=(",", ":"), sort_keys=True)
            with self._lock, open(self.path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:
            self.errors += 1


def emit(sink: Any, ev: LayerEvent) -> None:
    """Record an event. Observation must never be able to break the proxied request."""
    if sink is None:
        return
    try:
        sink.record(ev)
    except Exception:
        pass


# ----------------------------------------------------------------------- latency


class Timer:
    __slots__ = ("ms",)

    def __init__(self) -> None:
        self.ms = 0.0


@contextmanager
def timed():
    t = Timer()
    start = time.perf_counter()
    try:
        yield t
    finally:
        t.ms = (time.perf_counter() - start) * 1000.0


_gc_lock = threading.Lock()
_gc_depth = 0
_gc_resume = False


@contextmanager
def gc_paused():
    """No automatic garbage collection while a layer parses. A request makes hundreds of thousands of AST objects
    that reference counting frees; with the collector on, they age into the old generation and set off full
    collections of the whole process heap (over 100 ms in a large one). Process wide and counted, so overlapping
    requests share one pause and the last one out restores what the first one found."""
    global _gc_depth, _gc_resume
    with _gc_lock:
        if _gc_depth == 0:
            _gc_resume = gc.isenabled()
            gc.disable()
        _gc_depth += 1
    try:
        yield
    finally:
        with _gc_lock:
            _gc_depth -= 1
            if _gc_depth == 0 and _gc_resume:
                gc.enable()


def p95(values: Iterable[float]) -> Optional[float]:
    vals = sorted(float(v) for v in values)
    if not vals:
        return None
    return vals[min(len(vals) - 1, int(round(0.95 * (len(vals) - 1))))]


# ------------------------------------------------------------------ body readers


def is_anthropic_messages(body: Any) -> bool:
    return isinstance(body, dict) and isinstance(body.get("messages"), list) \
        and isinstance(body.get("model"), str)


def has_tools(body: dict) -> bool:
    return bool(body.get("tools"))


def has_thinking(body: dict) -> bool:
    """True when extended OR adaptive thinking is requested. `max_tokens` includes
    thinking, so a layer that touches output length must stand down."""
    th = body.get("thinking")
    if not th:
        return False
    if isinstance(th, dict):
        return th.get("type") not in (None, "disabled")
    return True


def content_text(content: Any) -> str:
    """Plain text of a message `content`: a str, or the `text` blocks of a block list.
    tool_result, image and thinking blocks contribute nothing."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    out = []
    for blk in content:
        if isinstance(blk, dict) and blk.get("type") == "text" and isinstance(blk.get("text"), str):
            out.append(blk["text"])
    return "\n".join(out)


def last_user_index(body: dict) -> Optional[int]:
    msgs = body.get("messages")
    if not isinstance(msgs, list):
        return None
    for i in range(len(msgs) - 1, -1, -1):
        m = msgs[i]
        if isinstance(m, dict) and m.get("role") == "user":
            return i
    return None


def last_user_text(body: dict) -> str:
    i = last_user_index(body)
    if i is None:
        return ""
    return content_text(body["messages"][i].get("content"))


def last_user_has_tool_result(body: dict) -> bool:
    i = last_user_index(body)
    if i is None:
        return False
    c = body["messages"][i].get("content")
    return isinstance(c, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in c)


def append_to_last_user(body: dict, text: str) -> Optional[dict]:
    """A copy of `body` with `text` appended to the last user turn, or None when that turn
    has no usable `content`. Only the path to the turn is copied; earlier messages, `system`
    and `tools` stay the same objects, so a provider cache prefix is untouched."""
    i = last_user_index(body)
    if i is None:
        return None
    msg = body["messages"][i]
    content = msg.get("content")
    if isinstance(content, str):
        new_content: Any = content + "\n\n" + text
    elif isinstance(content, list):
        new_content = list(content) + [{"type": "text", "text": text}]
    else:
        return None
    msgs = list(body["messages"])
    msgs[i] = {**msg, "content": new_content}
    out = dict(body)
    out["messages"] = msgs
    return out


def message_text(resp: Any) -> str:
    """The text blocks of a Messages API RESPONSE, joined. '' when there are none."""
    if not isinstance(resp, dict):
        return ""
    return content_text(resp.get("content"))


def est_tokens(chars: int) -> int:
    """A coarse, deliberately high token estimate (3.5 chars per token). Used only for
    size gates (minimum cacheable length, window fit), where over-counting is the safe
    direction. Never recorded as a measurement."""
    return int(max(0, chars) / 3.5) + 1
