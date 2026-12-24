"""freq_reorder: system-prompt segments most often referenced for the task class are advised to come first.

A segment is a system text block, or a paragraph of a system string. The reference rate comes from the
injectable history provider (`ref_rate`, key `<task class>:seg:<segment sha>`), or, only when
CHEAPER_FREQ_REORDER_LOCAL_HISTORY=1 and no provider is given, from `LocalHistory` below. With neither it
records `skip:no_history`. Position-sensitive segments (an ordered step, or a [position], [keep] or [required]
marker anywhere in the segment) are never moved. The detail keeps the original order, and every advised reordering is logged.
ADVISORY: records which segments would change slot; never edits the request.
Docs: docs/infra-savings/2026-12-21-freq-reorder.md. Engine, keep-set, events: context_advice.py.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from typing import Any, Optional

import context_advice as ca

LAYER = "freq_reorder"
PARAMS: dict = {}                            # min_n (history observations required) is a shared PLACEHOLDER
LOCAL_HISTORY_ENV = "CHEAPER_FREQ_REORDER_LOCAL_HISTORY"
MAX_KEYS = 256                               # (task class, segment) pairs remembered (PLACEHOLDER bound)
MAX_CONVERSATIONS = 256                      # per pair (PLACEHOLDER bound); a MIN_N above it never qualifies
_LOG = logging.getLogger("cheaper.freq_reorder")


class LocalHistory:
    """In memory, this process only: per `<task class>:seg:<sha>`, which conversations carried the segment and
    whether a later message referenced it (the engine's lexical detector, a PROXY for "relevant"). A
    conversation is the hash of its first user text, so a resend of the same conversation is counted once.
    Hashes and booleans only, never text; both levels drop the least recently seen. Lost on restart."""

    def __init__(self) -> None:
        self._seen: "OrderedDict[str, OrderedDict[str, bool]]" = OrderedDict()
        self._lock = threading.Lock()

    def observe(self, key: str, conversation: str, referenced: bool) -> None:
        with self._lock:
            convs = self._seen.get(key)
            if convs is None:
                convs = self._seen[key] = OrderedDict()
            self._seen.move_to_end(key)
            convs[conversation] = referenced or convs.get(conversation, False)
            convs.move_to_end(conversation)
            while len(convs) > MAX_CONVERSATIONS:
                convs.popitem(last=False)
            while len(self._seen) > MAX_KEYS:
                self._seen.popitem(last=False)

    def __call__(self, kind: str, key: str) -> Optional[dict]:
        if kind != "ref_rate":
            return None
        with self._lock:
            convs = self._seen.get(key)
            if not convs:
                return None
            return {"n": len(convs), "rate": sum(convs.values()) / len(convs)}

    def clear(self) -> None:
        with self._lock:
            self._seen.clear()


LOCAL = LocalHistory()


def _local_wanted(cfg: ca.Config) -> bool:
    return str(cfg.env.get(LOCAL_HISTORY_ENV, "")).strip().lower() in ("1", "true", "yes", "on")


def _observe(blocks: list, cfg: ca.Config) -> None:
    """Record this request's segments, after the advice, so a request never ranks itself."""
    first = next((b for b in blocks if b.msg >= 0 and b.role == "user" and b.kind == "text"), None)
    if first is None:
        return
    for b in ca.candidates(blocks, cfg, roles=("system",)):
        if not b.position:
            LOCAL.observe("%s:seg:%s" % (cfg.task, b.sha), first.sha, b.ref_count > 0)


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    for b in blocks:                         # the engine probes only the two ends of a long block for these markers
        if b.role == "system" and (ca._POSITION.search(b.text) or ca._REQUIRED.search(b.text)):
            b.position = True
    local = cfg.history is None and _local_wanted(cfg)
    if local:
        cfg.history = LOCAL
    adv = ca.history_reorder(blocks, cfg, "ref_rate")
    if local:
        _observe(blocks, cfg)
        adv.detail["history"] = "local_lexical_reference"
    if adv.marked:
        first = min(i for i, _, _ in adv.marked)
        adv.detail["original_order"] = sorted(adv.detail["order"])
        adv.detail["est_prefix_tokens_invalidated"] = sum(b.tokens for b in blocks if b.index >= first)
    return adv


_L = ca.AdviceLayer(LAYER, score, PARAMS, allow_system=True)
advise = _L.advise
post_usage = _L.post_usage


class _LoggingSink:
    """Forwards every event, and writes one log line for an advised reordering: indexes, counts, no text."""

    def __init__(self, sink: Any) -> None:
        self.sink = sink

    def record(self, ev: Any) -> None:
        d = ev.detail
        if d.get("marked") and "original_order" in d:
            _LOG.warning("reorder advised (%s): task=%s original=%s advised=%s prefix_tokens_invalidated=%s",
                      ev.mode, d.get("task_class"), d["original_order"], d["order"],
                      d.get("est_prefix_tokens_invalidated"))
        if self.sink is not None:
            self.sink.record(ev)


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Any = None, model: Optional[str] = None,
                history_provider: Any = None, prices: Any = None) -> tuple:
    """`(body, ctx)`: the caller's own body, always. Same contract as `context_advice.AdviceLayer.pre_forward`."""
    return _L.pre_forward(body, provider=provider, headers=headers, session=session, sink=_LoggingSink(sink),
                          env=env, model=model, history_provider=history_provider, prices=prices)
