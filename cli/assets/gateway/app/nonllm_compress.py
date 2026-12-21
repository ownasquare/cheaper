"""Layer: non-LLM tool-result compression (spec section 4). Default off; shadow is the control.

WHAT IT DOES
------------
Shortens a large, text-only tool result (a command's output, a listing, a search) with plain
text rules (`nonllm_text.compress_text`: head, tail and error-looking lines, with a marker that
says how to get the rest). No model, no network.

WHAT THE SPEC ASSUMED, AND WHAT THE WIRE ALLOWS (docs/infra-savings/2026-12-20-layer-nonllm-compress-feasibility.md)
  * "The full result stays in a local cache for the model to ask for": false. The model talks to
    the harness; the gateway runs no tools. The marker tells the model to re-run the call.
  * "A follow-up request for the full result is a miss": not observable. The inference used is a
    later `tool_use` with the same name and input digest as one whose result was shortened. That
    call's result is passed through in FULL and counted against the tool; above MISS_LIMIT (with
    MIN_SAMPLE compressions) the tool is switched off. A legitimate re-run counts too, so this
    errs toward switching off.
  * "The request can be rewritten": only once. The client re-sends the whole history every turn
    and the provider matches a byte-identical prefix; on a thinking-checked model it also checks
    the prefix itself, and a changed earlier message fails the request. So:

ONE DECISION PER BLOCK, KEPT. A result is decided only when it appears in the LAST user message,
and the decision is stored by `tool_use_id` plus a digest of its text, so every later request
reproduces it byte for byte (the shortening is a pure function). A result first seen in the
history is never shortened. The store is process memory: after a restart the first request
sends full text once (a cache rewrite on a model without the prefix check).

STANDS DOWN (each a counted reason, never an error)
  provider not Anthropic; body not a Messages request; a `context_management` edit on the body
  (the provider-native trim owns it); a thinking-checked model unless `thinking` is explicitly
  disabled and no thinking block is in the body. An unrecognised model id counts as checked.

NEVER SHORTENED: an error result; a result with a non-text block or a `cache_control` on an
inner block; under nonllm_text.MIN_CHARS; a tool on the full-fidelity list (Read, Edit, Write ...:
the harness's Edit needs exact text) or one the operator added via CHEAPER_NONLLM_FULL_TOOLS.

SAVINGS. An estimate, labelled: characters removed over four. A result decided now is valued at
the fresh-input rate; one decided earlier and re-sent in the history at 0.1 when the provider
reported a cache read, else 1.0. `shadow` writes no saving row; its numbers go to the counters.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import layer_kit as lk
import nonllm_text as nt

LAYER = "nonllm_compress"
BASIS = "compress_est_chars_div_4"
FULL_FIDELITY = ("Read", "Edit", "MultiEdit", "Write", "NotebookEdit", "TodoWrite")
FULL_TOOLS_ENV = "CHEAPER_NONLLM_FULL_TOOLS"
MISS_LIMIT = 0.10
MIN_SAMPLE = 20
LEDGER_MAX = 20000
HIST_CACHED_WEIGHT = 0.1

# Models that do NOT run the provider's thinking prefix check (prefix-checks page, "Which models
# run the prefix check"): Claude 3.x, 4.x, Opus 5 and Sonnet 5. Everything else, including every
# 5.1+ and 5.5 id and any id this pattern does not know, is treated as checked.
_UNCHECKED = re.compile(
    r"^claude-(?:(?:opus|sonnet|haiku)-(?:3(?:-\d)?|4(?:-\d+)?|5)|3-(?:5-)?(?:opus|sonnet|haiku))"
    r"(?:-\d{8})?(?:\[1m\])?$")


def prefix_check_applies(model: Any) -> bool:
    return not _UNCHECKED.match(str(model or "").strip().lower())


def has_thinking_blocks(body: dict) -> bool:
    for m in body.get("messages") or []:
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") in
                                       ("thinking", "redacted_thinking") for b in c):
            return True
    return False


def stand_down_reason(body: Any, model: Any) -> Optional[str]:
    if not lk.is_anthropic_messages(body):
        return "shape"
    if "context_management" in body:
        return "context_management"
    if prefix_check_applies(model):
        th = body.get("thinking")
        if not (isinstance(th, dict) and th.get("type") == "disabled") or has_thinking_blocks(body):
            return "thinking_checked_model"
    return None


def _dg(s: str) -> str:
    return hashlib.blake2b(s.encode("utf-8", "replace"), digest_size=8).hexdigest()


def full_tools(env: Optional[Mapping[str, str]] = None) -> frozenset:
    names = set(FULL_FIDELITY)
    raw = str((os.environ if env is None else env).get(FULL_TOOLS_ENV, ""))
    for p in raw.split(",")[:20]:
        p = p.strip()
        if p and len(p) <= 64:
            names.add(p)
    return frozenset(names)


class State:
    """What the layer remembers: decisions by tool_use id, the calls it shortened, per-tool
    counts. Ids, digests, tool names and counts only; never a result's text."""

    def __init__(self, cap: int = LEDGER_MAX) -> None:
        self.cap = cap
        self._lock = threading.Lock()
        self._ledger: OrderedDict = OrderedDict()   # id -> (digest, compressed, saved_chars)
        self._calls: OrderedDict = OrderedDict()    # (tool, input digest) -> True
        self._stats: dict = {}                      # tool -> [compressed, misses]

    def get(self, tid: str):
        with self._lock:
            e = self._ledger.get(tid)
            if e is not None:
                self._ledger.move_to_end(tid)
            return e

    def put(self, tid: str, digest: str, compressed: bool, saved: int, tool: str,
            ikey: Optional[str] = None) -> None:
        with self._lock:
            self._ledger[tid] = (digest, compressed, saved)
            self._ledger.move_to_end(tid)
            if compressed:
                self._stats.setdefault(tool, [0, 0])[0] += 1
                if ikey:
                    self._calls[(tool, ikey)] = True
            for od in (self._ledger, self._calls):
                while len(od) > self.cap:
                    od.popitem(last=False)

    def reissued(self, tool: str, ikey: Optional[str]) -> bool:
        with self._lock:
            return bool(ikey) and (tool, ikey) in self._calls

    def miss(self, tool: str) -> None:
        with self._lock:
            self._stats.setdefault(tool, [0, 0])[1] += 1

    def disabled(self, tool: str) -> bool:
        with self._lock:
            c, m = self._stats.get(tool, (0, 0))
        return c >= MIN_SAMPLE and (m / c) > MISS_LIMIT

    def tool_stats(self) -> dict:
        with self._lock:
            return {t: {"compressed": c, "misses": m,
                        "disabled": c >= MIN_SAMPLE and (m / c) > MISS_LIMIT}
                    for t, (c, m) in self._stats.items()}


ON_STATE = State()
SHADOW_STATE = State()


# ------------------------------------------------------------------------------- planning


@dataclass
class Plan:
    reason: str
    changes: dict = field(default_factory=dict)     # (message index, block index) -> new text
    shape: dict = field(default_factory=dict)       # (message index, block index) -> original was a str
    new_saved: int = 0                              # characters removed from blocks decided now
    hist_saved: int = 0                             # ... from blocks decided earlier, re-sent now
    n_new: int = 0
    n_hist: int = 0
    misses: int = 0
    exempt: int = 0
    unstable: int = 0
    by_tool: dict = field(default_factory=dict)


def _uses(msgs: list) -> dict:
    out: dict = {}
    for m in msgs:
        c = m.get("content") if isinstance(m, dict) and m.get("role") == "assistant" else None
        for b in c if isinstance(c, list) else ():
            if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("id"), str):
                try:
                    ik = _dg(json.dumps(b.get("input"), sort_keys=True, separators=(",", ":"), default=str))
                except (TypeError, ValueError):
                    ik = None
                out[b["id"]] = (str(b.get("name"))[:64], ik)
    return out


def _result_text(blk: dict) -> Optional[str]:
    c = blk.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list) and c and all(
            isinstance(x, dict) and x.get("type") == "text" and isinstance(x.get("text"), str)
            and "cache_control" not in x for x in c):
        return "\n".join(x["text"] for x in c)
    return None


def plan_request(body: dict, state: State, full: frozenset) -> Plan:
    msgs = body["messages"]
    last = lk.last_user_index(body)
    plan = Plan("ok")
    uses = _uses(msgs)
    for i, m in enumerate(msgs):
        c = m.get("content") if isinstance(m, dict) and m.get("role") == "user" else None
        if not isinstance(c, list):
            continue
        for j, blk in enumerate(c):
            if not (isinstance(blk, dict) and blk.get("type") == "tool_result"):
                continue
            tid, text = blk.get("tool_use_id"), _result_text(blk)
            if not isinstance(tid, str) or text is None or blk.get("is_error") or len(text) < nt.MIN_CHARS:
                continue
            dg, e = _dg(text), state.get(tid)
            tool, ik = uses.get(tid, ("unknown", None))
            if e is not None and e[0] == dg:
                if not e[1]:
                    continue
                out = nt.compress_text(text)
                if out is None:
                    plan.unstable += 1
                    continue
                plan.changes[(i, j)], plan.shape[(i, j)] = out, isinstance(blk.get("content"), str)
                plan.hist_saved += len(text) - len(out)
                plan.n_hist += 1
                continue
            if i != last or tool == "unknown":
                continue                         # first seen in the history: never decided
            if tool in full or state.disabled(tool):
                state.put(tid, dg, False, 0, tool)
                plan.exempt += 1
                continue
            if state.reissued(tool, ik):         # asked for again: serve it whole, count it
                state.miss(tool)
                state.put(tid, dg, False, 0, tool)
                plan.misses += 1
                continue
            out = nt.compress_text(text)
            if out is None:
                continue
            state.put(tid, dg, True, len(text) - len(out), tool, ik)
            plan.changes[(i, j)], plan.shape[(i, j)] = out, isinstance(blk.get("content"), str)
            plan.new_saved += len(text) - len(out)
            plan.n_new += 1
            plan.by_tool[tool] = plan.by_tool.get(tool, 0) + 1
    return plan


def apply_changes(body: dict, plan: Plan) -> dict:
    """A copy of `body` with the planned texts in place. Only the path to each changed block is
    copied; every other message, `system` and `tools` stay the same objects."""
    msgs = list(body["messages"])
    for i in sorted({k[0] for k in plan.changes}):
        blocks = list(msgs[i]["content"])
        for (mi, j), out in plan.changes.items():
            if mi == i:
                blocks[j] = {**blocks[j], "content": out if plan.shape[(mi, j)]
                             else [{"type": "text", "text": out}]}
        msgs[i] = {**msgs[i], "content": blocks}
    new = dict(body)
    new["messages"] = msgs
    return new


# ----------------------------------------------------------------------------- the seam


@dataclass
class CompressCtx:
    mode: str
    plan: Plan
    session: str
    applied: bool


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None,
                model: Any = None) -> tuple:
    """Returns `(body, ctx)`. ctx is None when the layer is off: nothing was read or recorded.
    `shadow` runs the whole decision against its own State and never changes the body."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    state = ON_STATE if mode == "on" else SHADOW_STATE
    with lk.timed() as t:
        try:
            reason = "provider" if provider != "anthropic" else stand_down_reason(body, model)
            plan = Plan(reason) if reason else plan_request(body, state, full_tools(env))
            new_body = apply_changes(body, plan) if (mode == "on" and plan.changes) else body
        except Exception as exc:                     # a layer fault must never reach the request
            plan, new_body = Plan("error:" + type(exc).__name__), body
    applied = new_body is not body
    would = plan.n_new + plan.n_hist
    action = "apply" if applied else ("shadow" if mode == "shadow" and would else "skip:" + plan.reason)
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=plan.reason, overhead_ms=t.ms,
        detail={"blocks_new": plan.n_new, "blocks_hist": plan.n_hist, "misses": plan.misses,
                "exempt": plan.exempt, "unstable": plan.unstable, "by_tool": plan.by_tool,
                "version": nt.VERSION}))
    return new_body, CompressCtx(mode, plan, session, applied)


def post_usage(ctx: Optional[CompressCtx], usage: Optional[Mapping[str, Any]], *,
               sink: Any = None) -> None:
    """One `observe` event per request that shortened (or, in shadow, would have shortened) a
    result. `on` carries a labelled estimate; `shadow` carries none, only counters."""
    if ctx is None or not (ctx.plan.n_new or ctx.plan.n_hist or ctx.plan.misses):
        return
    u = usage if isinstance(usage, Mapping) else {}
    cr = u.get("cache_read")
    cached = isinstance(cr, int) and not isinstance(cr, bool) and cr > 0
    p = ctx.plan
    new_t, hist_t = nt.est_tokens(p.new_saved), nt.est_tokens(p.hist_saved)
    est = new_t + int(hist_t * (HIST_CACHED_WEIGHT if cached else 1.0))
    sums = {"saved_chars_new": p.new_saved, "saved_chars_hist": p.hist_saved,
            "blocks_new": p.n_new, "blocks_hist": p.n_hist, "misses": p.misses,
            "est_tokens_" + ("avoided" if ctx.mode == "on" else "would_avoid"): est}
    lk.emit(sink, lk.LayerEvent(
        LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
        est_tokens_avoided=est if (ctx.mode == "on" and est > 0) else None,
        est_basis=BASIS if (ctx.mode == "on" and est > 0) else None,
        observed={"cache_read": cr, "input_tokens": u.get("input_tokens")},
        detail={"sums": sums,
                "row": {"by_tool": p.by_tool, "weight": HIST_CACHED_WEIGHT if cached else 1.0,
                        "version": nt.VERSION, "tokens_new": new_t, "tokens_hist": hist_t}}))
