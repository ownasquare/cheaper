"""Layer `result_hash` (concat 5): an identical tool result sent again becomes a short back-reference.

WHAT IT DOES
------------
A tool result of at least 100 estimated tokens (the owner's floor) whose text is byte-identical to an EARLIER
tool result in the same request is replaced by one line: "[Cheaper: identical to the result of tool call <id>
above (<n> characters); content unchanged.]". The model reads the label; the first result stays in full. The
rewrite is a body rewrite, so it follows nonllm_compress.py's rule exactly:

ONE DECISION PER BLOCK, KEPT. A result is DECIDED only when it is in the LAST user message. The decision is kept
under a digest of its tool_use_id AND text (`ref id` or "not a duplicate"), so every later request reproduces it
byte for byte: the reference line is a pure function of the first result's id and the block's length. A result
first seen in the history is never rewritten. Decisions are STAGED while the request is planned and committed
only after the new body is built. The store is process memory (digests, ids and counts, never text); after a
restart the next request sends full text once.

REPRODUCTION GUARD. A kept reference is reproduced only if the earlier result it names is still in the request
with the same text digest; otherwise that block is sent in full and counted (`unstable`), never guessed.

SELF-DISABLE (the miss rate is the owner's 10 percent, nonllm_compress's definition). A MISS is the model
re-issuing the identical call (same tool, same input) in the very next assistant turn after it received a
back-reference. A tool with at least MIN_SAMPLE references and a miss rate above MISS_LIMIT decides no new
reference until restart; references already decided keep being reproduced so the bytes stay stable.

STANDS DOWN (counted, never an error): not Anthropic; not a Messages body; `context_management` on the body; a
thinking-checked model (nonllm_compress.stand_down_reason); more than MAX_SCAN_CHARS of result text.
NEVER REWRITTEN: an error result; non-plain content; a block with cache_control; a tool_use; a user text block
(never read); an unknown tool name; a result under 100 tokens.

Savings are a labelled GROSS estimate (chars / 3.5): a block decided now at weight 1.0, one decided earlier and
re-sent at 0.1 (assumed cached; no usage is observable in a catalog layer's pre_forward). `shadow` runs the
same decisions against its own state and never changes the body.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import layer_kit as lk
import nonllm_compress as nc
import tool_layer_core as core

LAYER = "result_hash"
MIN_TOKENS = 100            # the owner's floor
MISS_LIMIT = 0.10
MIN_SAMPLE = 20
LEDGER_MAX = 20000
MISSED_MAX = 20000
STATS_MAX = 256
MAX_SCAN_CHARS = 3_000_000
HIST_WEIGHT = 0.1
BASIS = "gross_est_chars_over_3.5_hist_weighted_0.1"


def reference_text(ref_id: str, chars: int) -> str:
    return "[Cheaper: identical to the result of tool call %s above (%d characters); content unchanged.]" % (ref_id, chars)


def _key(tid: str, text: str) -> str:
    return core.digest(tid + "\x00" + text, 16)


class State:
    """key -> (ref id or None, tool, call digest, chars); per-tool [references, misses]; counted misses."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ledger: OrderedDict = OrderedDict()
        self._stats: dict = {}
        self._missed: OrderedDict = OrderedDict()
        self.evictions = 0

    def get(self, key: str):
        with self._lock:
            e = self._ledger.get(key)
            if e is not None:
                self._ledger.move_to_end(key)
            return e

    def admits(self, tool: str) -> bool:
        with self._lock:
            return tool in self._stats or len(self._stats) < STATS_MAX

    def disabled(self, tool: str) -> bool:
        with self._lock:
            c, m = self._stats.get(tool, (0, 0))
        return c >= MIN_SAMPLE and m / c > MISS_LIMIT

    def was_missed(self, key: str) -> bool:
        with self._lock:
            return key in self._missed

    def commit(self, plan: "Plan") -> list:
        with self._lock:
            was = {t for t, (c, m) in self._stats.items() if c >= MIN_SAMPLE and m / c > MISS_LIMIT}
            for key, entry in plan.puts:
                self._ledger[key] = entry
                self._ledger.move_to_end(key)
                if entry[0] is not None:
                    self._stats.setdefault(entry[1], [0, 0])[0] += 1
            for key, tool in plan.misses:
                self._missed[key] = True
                self._stats.setdefault(tool, [0, 0])[1] += 1
            for od, cap in ((self._ledger, LEDGER_MAX), (self._missed, MISSED_MAX)):
                while len(od) > cap:
                    od.popitem(last=False)
                    self.evictions += 1
            return sorted(t for t, (c, m) in self._stats.items()
                          if c >= MIN_SAMPLE and m / c > MISS_LIMIT and t not in was)


ON_STATE = State()
SHADOW_STATE = State()


@dataclass
class Plan:
    reason: str
    changes: dict = field(default_factory=dict)    # (mi, bi) -> (reference text, content was a str)
    puts: list = field(default_factory=list)
    misses: list = field(default_factory=list)
    new_saved: int = 0
    hist_saved: int = 0
    n_new: int = 0
    n_hist: int = 0
    unstable: int = 0
    exempt: int = 0
    disabled_now: list = field(default_factory=list)


def _eligible(r: Any) -> bool:
    return (r.kind == "tool_result" and not r.protected and r.text is not None
            and core.est_tokens(r.chars) >= MIN_TOKENS and r.name != "unknown")


def plan_request(body: dict, state: State, recs: list) -> Plan:
    """Decide without touching `state`: every change is staged on the Plan."""
    if sum(r.chars for r in recs if r.kind == "tool_result") > MAX_SCAN_CHARS:
        return Plan("too_large")
    msgs, last, plan = body["messages"], lk.last_user_index(body), Plan("ok")
    first: dict = {}          # text digest -> (id, mi, bi) of the earliest eligible full-text result
    for r in recs:
        if r.kind != "tool_result":
            continue
        pos = (r.mi, r.bi)
        if not _eligible(r):
            continue
        d, key = core.digest(r.text, 16), _key(r.id, r.text)
        e = state.get(key)
        if e is not None:
            if e[0] is not None:
                src = first.get(d)
                if src is not None and src[0] == e[0] and (src[1], src[2]) < pos:
                    plan.changes[pos] = (reference_text(e[0], r.chars), isinstance(
                        msgs[r.mi]["content"][r.bi].get("content"), str))
                    plan.hist_saved += core.est_tokens(r.chars) - core.est_tokens(len(plan.changes[pos][0]))
                    plan.n_hist += 1
                    nxt = msgs[r.mi + 1] if r.mi + 1 < len(msgs) else None
                    c = nxt.get("content") if isinstance(nxt, dict) and nxt.get("role") == "assistant" else None
                    if (isinstance(c, list) and r.ik and not state.was_missed(key)
                            and any(isinstance(b, dict) and b.get("type") == "tool_use" and
                                    core.digest(str(b.get("name")) + "\x00" + (core.canon(b.get("input")) or "")) == r.ik
                                    for b in c)):
                        plan.misses.append((key, e[1]))
                else:
                    plan.unstable += 1
                    first.setdefault(d, (r.id, r.mi, r.bi))
            else:
                first.setdefault(d, (r.id, r.mi, r.bi))
            continue
        src = first.get(d)
        if r.mi == last and state.admits(r.name):
            if src is not None and src[0] != r.id and not state.disabled(r.name):
                ref = reference_text(src[0], r.chars)
                plan.puts.append((key, (src[0], r.name, r.ik, r.chars)))
                plan.changes[(r.mi, r.bi)] = (ref, isinstance(msgs[r.mi]["content"][r.bi].get("content"), str))
                plan.new_saved += core.est_tokens(r.chars) - core.est_tokens(len(ref))
                plan.n_new += 1
                continue
            plan.puts.append((key, (None, r.name, r.ik, r.chars)))
            if src is not None and state.disabled(r.name):
                plan.exempt += 1
        if src is None:
            first[d] = (r.id, r.mi, r.bi)
    return plan


def apply_changes(body: dict, plan: Plan) -> dict:
    """A copy of `body` with the planned reference lines; only the path to a changed block is copied."""
    msgs = list(body["messages"])
    for i in sorted({k[0] for k in plan.changes}):
        blocks = list(msgs[i]["content"])
        for (mi, j), (ref, as_str) in plan.changes.items():
            if mi == i:
                blocks[j] = {**blocks[j], "content": ref if as_str else [{"type": "text", "text": ref}]}
        msgs[i] = {**msgs[i], "content": blocks}
    new = dict(body)
    new["messages"] = msgs
    return new


@dataclass
class HashCtx:
    mode: str
    plan: Plan
    applied: bool


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None, model: Any = None,
                state: Optional[State] = None) -> tuple:
    """`(body, ctx)`; ctx is None when the layer is off. `shadow` decides against its own State and never
    changes the body; `on` rewrites only decided, reproducible blocks."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    st = state or (ON_STATE if mode == "on" else SHADOW_STATE)
    with lk.timed() as t:
        try:
            reason = "provider" if provider != "anthropic" else nc.stand_down_reason(body, model)
            plan = Plan(reason) if reason else plan_request(body, st, core.walk(body))
            new_body = apply_changes(body, plan) if (mode == "on" and plan.changes) else body
            plan.disabled_now = st.commit(plan)       # only now: the body above was built without a fault
        except Exception as exc:                      # a layer fault must never reach the request
            plan, new_body = Plan("error:" + type(exc).__name__), body
    applied = new_body is not body
    would = plan.n_new + plan.n_hist
    why = "nothing_eligible" if plan.reason == "ok" else plan.reason
    est = plan.new_saved + int(plan.hist_saved * HIST_WEIGHT)
    action = "apply" if applied else ("shadow" if mode == "shadow" and would else "skip:" + why)
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=why, overhead_ms=t.ms,
        est_tokens_avoided=est if (applied and est > 0) else None,
        est_basis=BASIS if (applied and est > 0) else None,
        detail={"blocks_new": plan.n_new, "blocks_hist": plan.n_hist, "misses": len(plan.misses),
                "unstable": plan.unstable, "exempt": plan.exempt, "disabled_now": plan.disabled_now,
                "evictions": st.evictions,
                "sums": {"blocks_new": plan.n_new, "blocks_hist": plan.n_hist, "unstable": plan.unstable,
                         "est_tokens_" + ("avoided" if applied else "would_avoid"): est}}))
    return new_body, HashCtx(mode, plan, applied)
